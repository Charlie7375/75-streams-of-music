import Foundation
import Testing
@testable import EngineCore

/// 곡 이득(음량 맞추기): 곡의 첫 프레임부터 정확히 걸리나, 0dB 곡은 비트 그대로인가, 틈 없는 이음이 그대로인가.
@Suite(.enabled(if: Fixtures.hasFFmpeg, "ffmpeg 가 /opt/homebrew/bin 에 있어야 함"))
struct TrackGainTests {
    let a = Fixtures.path("gapless_a_16_44100.flac")     // 53,022 프레임
    let b = Fixtures.path("gapless_b_16_44100.flac")     // 49,020 프레임
    let long16 = Fixtures.path("noise_16_44100.flac")    // 154,350 프레임
    let n96 = Fixtures.path("noise_24_96000.flac")
    let fb = 6                                           // s24le 2채널 한 프레임 바이트

    func genericFake() -> FakeOutputDevice {
        var p = FakeOutputDevice.Profile()
        p.safetyOffsetFrames = 40
        p.latencyFrames = 30
        return FakeOutputDevice(profile: p, pacing: .offline)
    }

    /// 조각들(파일 또는 그 일부의 s24le 바이트, 이득 dB)을 한 양자화기로 차례로 셈한 바이트. 0dB 조각은 손대지 않는다(난수도 쓰지 않는다).
    func expected(_ parts: [(pcm: Data, gainDb: Double)], dither: Bool = true, extra: Double = 1) -> Data {
        var q = Quantizer(bits: 24)
        var clipped = 0
        var out = Data()
        for p in parts {
            if p.gainDb == 0 && extra == 1 { out.append(p.pcm); continue }
            let g = p.gainDb == 0 ? 1 : pow(10, p.gainDb / 20)
            var d = Data(count: p.pcm.count)
            p.pcm.withUnsafeBytes { src in
                d.withUnsafeMutableBytes { dst in
                    for i in 0..<(p.pcm.count / 3) {
                        var y = Double(loadSample(.int24Packed, src.baseAddress! + i * 3)) * 0x1.0p-31
                        y *= g
                        y *= extra
                        storeSample(q.quantize(y, dither: dither, clipped: &clipped), .int24Packed, dst.baseAddress! + i * 3)
                    }
                }
            }
            out.append(d)
        }
        return out
    }

    func pcm(_ path: String) throws -> Data { try Fixtures.verifier.ffmpegPCM(files: [path], format: "s24le").data ?? Data() }
    func audio(_ f: FakeOutputDevice) -> [CapturedSegment] { f.segments.filter { $0.audioFrames > 0 } }

    @Test func gainChangesOnTheFirstFrameOfATrackAndJoinStaysGapless() throws {
        let fake = genericFake()
        let player = Player(device: fake, options: .bitExact)
        _ = try player.load([a, b, a], options: LoadOptions(gainsDb: [-6.2, 0, -3]))
        fake.setCallbackBudget(10)
        try player.play()
        #expect(fake.waitBudgetSpent())
        let s0 = player.status()
        #expect(s0.track?.index == 0 && s0.track?.gainDb == -6.2)
        #expect(s0.bitPerfect == false)
        #expect(s0.notBitPerfectReasons == ["음량 맞추기 −6.2dB"])
        #expect(s0.dsp.isEmpty)
        fake.setCallbackBudget(110)
        #expect(fake.waitBudgetSpent())
        let s1 = player.status()                                     // 0dB 곡에 들어섰다
        #expect(s1.track?.index == 1 && s1.track?.gainDb == nil)
        #expect(s1.bitPerfect == true, "\(s1.notBitPerfectReasons)")
        fake.setCallbackBudget(nil)
        try playToEnd(player)
        let segs = audio(fake)
        try #require(segs.count == 1)
        #expect(segs[0].gapFrames == 0)
        #expect(player.status().underruns == 0)
        let want = expected([(try pcm(a), -6.2), (try pcm(b), 0), (try pcm(a), -3)])
        #expect(firstDifference(physicalBytes(segs[0]), want) == nil)
    }

    @Test(arguments: [[], [0.0, 0.0]])
    func zeroGainsAreByteIdentical(gains: [Double]) throws {
        let fake = genericFake()
        let player = Player(device: fake, options: .bitExact)
        _ = try player.load([a, b], options: LoadOptions(gainsDb: gains))
        try player.play()
        let seen = try playToEnd(player)
        #expect(seen.allSatisfy { $0.bitPerfect != false })
        let segs = audio(fake)
        try #require(segs.count == 1)
        #expect(firstDifference(physicalBytes(segs[0]), try Fixtures.ffmpegPCM(["gapless_a_16_44100.flac", "gapless_b_16_44100.flac"], "s24le")) == nil)
    }

    @Test func gainRunsThroughTheProcessingPathBeforeTheStages() throws {
        let fake = genericFake()
        let player = Player(device: fake, dsp: DSPSettings(headroom: HeadroomSettings(enabled: true, db: -6)), options: .bitExact)
        _ = try player.load([a, b], options: LoadOptions(gainsDb: [-4.5, 0]))
        fake.setCallbackBudget(5)
        try player.play()
        #expect(fake.waitBudgetSpent())
        #expect(player.status().notBitPerfectReasons == ["소리 처리 켜짐: Headroom −6dB", "음량 맞추기 −4.5dB"])
        fake.setCallbackBudget(nil)
        try playToEnd(player)
        let segs = audio(fake)
        try #require(segs.count == 1)
        let want = expected([(try pcm(a), -4.5), (try pcm(b), 0)], extra: pow(10, -6.0 / 20))
        #expect(firstDifference(physicalBytes(segs[0]), want) == nil)
    }

    @Test func enqueueReplaceNextSeekAndRateSwitchKeepTheRightGain() throws {
        let fake = genericFake()
        let player = Player(device: fake, options: .bitExact)
        _ = try player.load([a, long16], options: LoadOptions(gainsDb: [0, -10]))
        fake.setCallbackBudget(10)
        try player.play()
        #expect(fake.waitBudgetSpent())
        // 미리 풀어 둔 다음 곡(−10dB)을 버리고 다른 이득으로
        #expect(waitFor { player.status().bufferedFrames > 80_000 })
        let r = try player.replaceNext([b], afterIndex: 0, gainsDb: [-2])
        #expect(r.discardedFrames > 0)
        try player.enqueue(n96, gainDb: -8)                          // 레이트가 달라 장치를 다시 맞춘 뒤에도
        try player.seek(seconds: 1)                                  // 같은 곡(0dB) 안에서 옮김
        fake.setCallbackBudget(nil)
        try playToEnd(player)
        let segs = audio(fake)
        try #require(segs.count == 2 && segs[1].sampleRate == 96000)
        let pa = try pcm(a)
        let want = expected([(pa.prefix(10 * 512 * fb), 0), (Data(pa.suffix(from: 44_100 * fb)), 0), (try pcm(b), -2)])
        #expect(firstDifference(physicalBytes(segs[0]), want) == nil)
        #expect(firstDifference(physicalBytes(segs[1]), expected([(try pcm(n96), -8)])) == nil)
    }

    @Test func seekInsideAGainedTrackKeepsItsGain() throws {
        let fake = genericFake()
        let player = Player(device: fake, options: .bitExact)
        _ = try player.load([a], options: LoadOptions(startSec: 0.5, gainsDb: [-7]))
        try player.play()
        try playToEnd(player)
        let segs = audio(fake)
        try #require(segs.count == 1)
        #expect(firstDifference(physicalBytes(segs[0]), expected([(Data(try pcm(a).suffix(from: 22_050 * fb)), -7)])) == nil)
    }

    @Test func badGainsAreRefusedAndChangeNothing() throws {
        let player = Player(device: genericFake(), options: .bitExact)
        _ = try player.load([a], options: LoadOptions())
        for g in [[0.1], [-61], [.nan], [-1, -1]] as [[Double]] {
            #expect(throws: (any Error).self) { try player.load([b], options: LoadOptions(gainsDb: g)) }
            #expect(throws: (any Error).self) { try player.replaceNext([b], gainsDb: g) }
        }
        #expect(throws: (any Error).self) { try player.enqueue(b, gainDb: 3) }
        #expect(player.status().queue == [a])
    }

    @Test func ringSplitsReadsWhereTheGainChanges() {
        let ring = SampleRing(channels: 1, capacityFrames: 8)
        let src: [Int32] = Array(1...8)
        var dst = [Int32](repeating: 0, count: 8)
        func read(_ n: Int) -> (Int, Double, Bool) {
            dst.withUnsafeMutableBufferPointer { let r = ring.readRun(into: $0.baseAddress!, frames: n); return (r.frames, r.gain, r.edge) }
        }
        #expect(read(4) == (0, 1, false))
        ring.write(src, frames: 5, gain: 0.5)
        #expect(read(4) == (4, 0.5, false))
        ring.write(src, frames: 6)                                   // 끝을 돌아 앞으로 이어진다
        #expect(read(8) == (1, 0.5, true))                           // 이득이 바뀌는 자리에서 끊는다(모자란 것이 아님)
        #expect(dst[0] == 5)
        #expect(read(8) == (6, 1, false))
        #expect(Array(dst.prefix(6)) == [1, 2, 3, 4, 5, 6])
    }

    @Test func controlCommands() throws {
        let player = Player(device: genericFake(), options: .bitExact)
        let server = ControlServer(socketPath: "/tmp/unused", player: player, resolveDevice: { _ in throw EngineError("없음") }, listDevices: { [] })
        func send(_ o: [String: Any]) throws -> [String: Any] {
            let line = String(decoding: try JSONSerialization.data(withJSONObject: o), as: UTF8.self)
            return try #require(try JSONSerialization.jsonObject(with: server.handle(line).0) as? [String: Any])
        }
        func ok(_ o: [String: Any]) throws -> Bool { try send(o)["ok"] as? Bool == true }
        #expect(try ok(["cmd": "load", "paths": [a, b], "gains_db": [-6.2, 0]]))
        #expect(try ok(["cmd": "enqueue", "path": b, "gain_db": -3]))
        #expect(try ok(["cmd": "replace_next", "paths": [b], "after_index": 0, "gains_db": [-1.5]]))
        #expect(try ok(["cmd": "replace_next", "paths": [String]()]))
        #expect(try ok(["cmd": "load", "paths": [a, b], "gains_db": [-6.2]]) == false)
        #expect(try ok(["cmd": "load", "paths": [a], "gains_db": [1]]) == false)
        #expect(try ok(["cmd": "load", "paths": [a], "gains_db": [true]]) == false)
        #expect(try ok(["cmd": "enqueue", "path": b, "gain_db": "-3"]) == false)
        for bad in [["cmd": "load", "paths": [a], "gain_db": -1], ["cmd": "enqueue", "path": a, "gains_db": [-1]],
                    ["cmd": "replace_next", "paths": [a], "gian_db": -1]] as [[String: Any]] {
            let r = try send(bad)
            #expect(r["ok"] as? Bool == false && (r["error"] as? String)?.contains("모르는 키") == true)
        }
    }
}
