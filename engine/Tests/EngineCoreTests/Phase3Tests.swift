import Foundation
import CoreAudio
import Testing
@testable import EngineCore

/// s24le 바이트 → 24비트 부호 있는 값
func s24(_ d: Data) -> [Int32] {
    d.withUnsafeBytes { p in
        let b = p.bindMemory(to: UInt8.self)
        return stride(from: 0, to: b.count - 2, by: 3).map { i in
            Int32(bitPattern: UInt32(b[i]) << 8 | UInt32(b[i + 1]) << 16 | UInt32(b[i + 2]) << 24) >> 8
        }
    }
}

/// 24비트 값 v 에 이득 g 를 곱해 24비트로 반올림(짝수 쪽) — FadeCurve.apply(bits: 24) 와 같은 값
func gain24(_ v: Int32, _ g: Double) -> Int32 { Int32((Double(v) * g).rounded(.toNearestOrEven)) }

/// 3차 작업: 사용자 조작 페이드 · 소리 처리기 교차 페이드 · dsp_clear_clips · 일시정지 뒤 놓기 실행 중 변경 ·
/// 대역별 응답 · 키 규칙(null 없음).
@Suite(.enabled(if: Fixtures.hasFFmpeg, "ffmpeg 가 /opt/homebrew/bin 에 있어야 함"))
struct Phase3FadeTests {
    let a = Fixtures.path("gapless_a_16_44100.flac")
    let b = Fixtures.path("gapless_b_16_44100.flac")
    let long16 = Fixtures.path("noise_16_44100.flac")    // 154,350 프레임
    let F = 441                                          // 10ms @ 44.1k

    func genericFake(pacing: FakeOutputDevice.Pacing = .offline) -> FakeOutputDevice {
        var p = FakeOutputDevice.Profile()
        p.safetyOffsetFrames = 40
        p.latencyFrames = 30
        return FakeOutputDevice(profile: p, pacing: pacing)
    }

    func audioSegments(_ f: FakeOutputDevice) -> [CapturedSegment] { f.segments.filter { $0.audioFrames > 0 } }

    /// 일시정지: 마지막 10ms 를 줄여 끄고 멈춤 → 재생: 그다음 프레임부터 10ms 키움. 나머지는 비트 그대로.
    @Test func pauseFadesOutAndPlayFadesIn() throws {
        let fake = genericFake()
        let player = Player(device: fake)   // 페이드 기본값(켬, 10ms)
        try player.load([long16])
        fake.setCallbackBudget(10)
        try player.play()
        #expect(fake.waitBudgetSpent())
        fake.setCallbackBudget(8)
        try player.pause()
        #expect(player.status().state == "paused")
        fake.setCallbackBudget(nil)
        try player.play()
        try playToEnd(player)
        let segs = audioSegments(fake)
        try #require(segs.count == 2)
        let src = s24(try Fixtures.verifier.ffmpegPCM(files: [long16], format: "s24le").data ?? Data())
        let p0 = 10 * 512
        var exp1 = Array(src[0..<(p0 * 2)])
        for k in 0..<F { for c in 0..<2 { exp1.append(gain24(src[(p0 + k) * 2 + c], 1 - FadeCurve.fadeIn(k, of: F))) } }
        let out1 = s24(physicalBytes(segs[0]))
        #expect(out1 == exp1)
        var exp2: [Int32] = []
        let q0 = p0 + F
        for k in 0..<F { for c in 0..<2 { exp2.append(gain24(src[(q0 + k) * 2 + c], FadeCurve.fadeIn(k, of: F))) } }
        exp2 += src[((q0 + F) * 2)...]
        let out2 = s24(physicalBytes(segs[1]))
        #expect(out2.count == exp2.count)
        #expect(out2 == exp2)
        #expect(player.counters.fadedFrames.load(ordering: .relaxed) == 2 * F)
        let st = player.status()
        #expect(st.fade.onUserActions && st.fade.fadedFrames == 2 * F && st.fade.note.contains("원본과 다른 값"))
    }

    /// seek: 그 자리 10ms 줄여 끄고(무음 틈) 새 자리 10ms 키움. 같은 IO 조각 안.
    @Test func seekFadesOutThenFadesInAtNewPosition() throws {
        let fake = genericFake()
        let player = Player(device: fake)
        try player.load([long16])
        fake.setCallbackBudget(10)
        try player.play()
        #expect(fake.waitBudgetSpent())
        fake.setCallbackBudget(3)
        try player.seek(seconds: 2.0)
        fake.setCallbackBudget(nil)
        try playToEnd(player)
        let segs = audioSegments(fake)
        try #require(segs.count == 1)
        let seg = segs[0]
        let src = s24(try Fixtures.verifier.ffmpegPCM(files: [long16], format: "s24le").data ?? Data())
        let to = 88200
        // 페이드 아웃이 시작된 자리: seek 이 디코더를 여는 동안 IOProc 가 콜백을 더 돌았을 수 있어 자료에서 찾는다
        let out0 = s24(physicalBytes(seg))
        let firstDiff = zip(out0, src).enumerated().first { $0.element.0 != $0.element.1 }?.offset ?? 0
        let p0 = firstDiff / 2 / 512 * 512
        #expect(p0 >= 10 * 512 && p0 <= 13 * 512)
        var exp = Array(src[0..<(p0 * 2)])
        for k in 0..<F { for c in 0..<2 { exp.append(gain24(src[(p0 + k) * 2 + c], 1 - FadeCurve.fadeIn(k, of: F))) } }
        exp += [Int32](repeating: 0, count: seg.gapFrames * 2)
        for k in 0..<F { for c in 0..<2 { exp.append(gain24(src[(to + k) * 2 + c], FadeCurve.fadeIn(k, of: F))) } }
        exp += src[((to + F) * 2)...]
        let out = s24(physicalBytes(seg))
        #expect(seg.gapFrames > 0)
        #expect(out.count == exp.count)
        let bad = zip(out, exp).enumerated().first { $0.element.0 != $0.element.1 }?.offset
        #expect(bad == nil, "첫 어긋남 \(bad.map { "\($0 / 2) 프레임" } ?? "")")
    }

    /// 페이드를 켜 두어도 저절로 넘어가는 곡 경계(틈 없는 이음)와 대기열 끝에는 페이드가 없다: ffmpeg 이어 붙임과 바이트 동일.
    @Test func gaplessJoinAndQueueEndNeverFade() throws {
        let fake = genericFake()
        let player = Player(device: fake)
        try player.load([a, b])
        try player.play()
        try playToEnd(player)
        let segs = audioSegments(fake)
        try #require(segs.count == 1)
        let expected = try Fixtures.verifier.ffmpegPCM(files: [a, b], format: "s24le").data ?? Data()
        #expect(firstDifference(physicalBytes(segs[0]), expected) == nil)
        #expect(player.counters.fadedFrames.load(ordering: .relaxed) == 0)
    }

    /// --fade-on-user-actions off 여도 소리 처리가 켜져 있으면 seek 에 페이드를 넣는다. 끄면 넣지 않는다.
    @Test func dspForcesUserFadeEvenWhenOptionOff() throws {
        for dsp in [true, false] {
            let fake = genericFake()
            let player = Player(device: fake, dsp: dsp ? DSPSettings(headroom: HeadroomSettings(enabled: true, db: -6), dither: false) : DSPSettings(),
                                options: .bitExact)
            try player.load([long16])
            fake.setCallbackBudget(10)
            try player.play()
            #expect(fake.waitBudgetSpent())
            #expect(player.status().fade.activeNow == dsp)
            fake.setCallbackBudget(3)
            try player.seek(seconds: 1.0)
            fake.setCallbackBudget(nil)
            try playToEnd(player)
            #expect(player.counters.fadedFrames.load(ordering: .relaxed) == (dsp ? 2 * F : 0))
        }
    }

    /// 렌더러 단위: 필터 상태가 있는 EQ 를 켜면 먼저 소리 없이 데우고(그동안 원래 값) 교차 페이드한 뒤 처리 값.
    @Test func eqSwitchWarmsUpThenCrossfadesExactly() {
        let rate = 48000.0, n = 4096, warm = 32, xf = 64, chunk = 128
        let ring = SampleRing(channels: 2, capacityFrames: 1 << 14)
        let feed = FeedState()
        feed.state = .running
        let counters = EngineCounters()
        let r = Renderer(ring: ring, feed: feed, counters: counters, encoding: .int32, deviceChannels: 2, prefillFrames: 1,
                         quantBits: 32, crossfadeFrames: xf, warmupFrames: warm)
        var src = [Int32](repeating: 0, count: n * 2)
        for i in 0..<src.count { src[i] = FakeInputDevice.sampleInt(i / 2, channel: i % 2, seed: 7) << 8 }
        src.withUnsafeBufferPointer { _ = ring.write($0.baseAddress!, frames: n) }
        r.gate = .playing
        var out: [Int32] = []
        func render() {
            var buf = [Int32](repeating: 0, count: chunk * 2)
            buf.withUnsafeMutableBytes { p in
                var abl = AudioBufferList(mNumberBuffers: 1, mBuffers: AudioBuffer(mNumberChannels: 2, mDataByteSize: UInt32(p.count), mData: p.baseAddress!))
                _ = r.render(&abl)
            }
            out += buf
        }
        render(); render()
        let sw = 2 * chunk
        let settings = DSPSettings(eq: EQSettings(enabled: true, bands: [EQBand(type: .peak, freqHz: 2000, gainDb: -6, q: 2)]), dither: false)
        r.installDSP(DSPProcessor.make(settings: settings, sampleRate: rate, channels: 2, outputBits: 32))
        while out.count < n * 2 { render() }
        // 기대값: 같은 설정의 처리기를 sw 부터 돌린 y
        let ref = DSPProcessor.make(settings: settings, sampleRate: rate, channels: 2, outputBits: 32)!
        var y = src[(sw * 2)...].map { Double($0) * 0x1.0p-31 }
        y.withUnsafeMutableBufferPointer { ref.processStagesOnly($0.baseAddress!, frames: $0.count / 2) }
        var q = Quantizer(bits: 32)
        var clip = 0
        var expected = Array(src[0..<(sw * 2)])
        for f in sw..<n {
            for c in 0..<2 {
                let x = Double(src[f * 2 + c]) * 0x1.0p-31
                let yy = y[(f - sw) * 2 + c]
                let v: Double
                if f < sw + warm { v = x } else if f < sw + warm + xf {
                    let w = FadeCurve.fadeIn(f - sw - warm, of: xf)
                    v = x * (1 - w) + yy * w
                } else { v = yy }
                expected.append(q.quantize(v, dither: false, clipped: &clip))
            }
        }
        #expect(out.count == expected.count)
        let bad = zip(out, expected).enumerated().first { $0.element.0 != $0.element.1 }?.offset
        #expect(bad == nil, "첫 어긋남 \(bad.map { "\($0 / 2) 프레임" } ?? "")")
        #expect(counters.dspCrossfadeFrames.load(ordering: .relaxed) == xf)
        // 데우는 동안은 원래 값 그대로
        #expect(Array(out[(sw * 2)..<((sw + warm) * 2)]) == Array(src[(sw * 2)..<((sw + warm) * 2)]))
    }

    @Test func clearClipsResetsOnlyTheCounter() throws {
        let player = Player(device: genericFake(), dsp: DSPSettings(headroom: HeadroomSettings(enabled: true, db: -3)))
        player.counters.clippedSamples.store(17, ordering: .relaxed)
        #expect(player.clearClips() == 17)
        #expect(player.dspStatus().clippedSamples == 0)
        #expect(player.dspStatus().active == ["Headroom −3dB"])
    }

    /// 일시정지 뒤 놓기를 실행 중에 바꾼다: never 면 놓지 않고, 일시정지 시작에서 이미 지난 값이면 곧바로 놓는다.
    @Test func releaseAfterPauseCanBeChangedWhilePaused() throws {
        let fake = genericFake()
        var o = PlayerOptions.bitExact
        o.releaseAfterPause = 60
        let player = Player(device: fake, options: o)
        try player.load([long16])
        fake.setCallbackBudget(5)
        try player.play()
        #expect(fake.waitBudgetSpent())
        try player.pause()
        try player.setReleaseAfterPause(nil)
        #expect(player.status().releaseAfterPauseSec == nil)
        Thread.sleep(forTimeInterval: 0.2)
        #expect(!player.status().released && fake.hogHeldByUs)
        try player.setReleaseAfterPause(0.1)   // 일시정지 0.2초 지남 → 곧바로 놓음
        let st = player.status()
        #expect(st.released && st.state == "paused" && st.releaseAfterPauseSec == 0.1)
        #expect(!fake.hogHeldByUs)
        // 다시 재생 → 일시정지 → 0.5초로: 일시정지 시작에서 다시 잰다
        fake.setCallbackBudget(nil)
        try player.play()
        try player.pause()
        try player.setReleaseAfterPause(0.5)
        Thread.sleep(forTimeInterval: 0.2)
        #expect(!player.status().released)
        #expect(waitFor(3) { player.status().released })
        #expect { try player.setReleaseAfterPause(-1) } throws: { _ in true }
        player.shutdown()
    }

    @Test func perBandResponseMatchesEachBiquadAndSumsToEQ() {
        let eq = EQSettings(enabled: true, bands: [
            EQBand(type: .peak, freqHz: 1000, gainDb: 6, q: 1),
            EQBand(type: .lowShelf, freqHz: 100, gainDb: 3, q: 0.7),
            EQBand(type: .peak, freqHz: 3000, gainDb: -4, q: 2, enabled: false),
            EQBand(type: .highShelf, freqHz: 30000, gainDb: 2, q: 0.7),
        ])
        let freqs = [20.0, 100, 1000, 3000, 10000, 20000]
        let r = DSPAnalysis.response(DSPSettings(eq: eq), sampleRate: 44100, freqs: freqs, perBand: true)
        let bands = r.bands ?? []
        #expect(bands.count == 4)
        for (i, b) in bands.enumerated() {
            #expect(b.index == i && b.db.count == freqs.count)
        }
        #expect(bands[0].active && bands[1].active && !bands[2].active && !bands[3].active)
        #expect(bands[2].skipped == nil && bands[3].skipped != nil)
        let k0 = BiquadCoefficients.rbj(.peak, freq: 1000, gainDb: 6, q: 1, sampleRate: 44100)
        #expect(abs(bands[0].db[2] - k0.magnitudeDb(at: 1000, sampleRate: 44100)) < 1e-9)
        #expect(bands[2].db[3] < -3.9)                 // 꺼진 대역도 «켰다면»의 응답
        #expect(bands[3].db.allSatisfy { $0 == 0 })    // 나이퀴스트 이상
        for j in freqs.indices {
            let sum = bands.filter(\.active).map { $0.db[j] }.reduce(0, +)
            #expect(abs(sum - r.eqDb[j]) < 1e-9)
        }
        #expect(DSPAnalysis.response(DSPSettings(eq: eq), sampleRate: 44100, freqs: freqs).bands == nil)
    }

    /// 키 규칙: 값이 없으면 키를 뺀다(null 을 보내지 않는다).
    @Test func statusNeverCarriesNull() throws {
        let idle = try #require(JSONOut.object(Player().status()) as? [String: Any])
        #expect(!containsNull(idle))
        for k in ["live", "track", "device", "bit_perfect", "source_format", "device_format", "last_error", "recovery"] {
            #expect(idle[k] == nil, "\(k) 는 값이 없으면 빠져야 함")
        }
        #expect(idle["mode"] as? String == "file" && idle["fade"] is [String: Any])
        let fake = genericFake()
        let player = Player(device: fake, options: .bitExact)
        try player.load([long16])
        fake.setCallbackBudget(5)
        try player.play()
        #expect(fake.waitBudgetSpent())
        let playing = try #require(JSONOut.object(player.status()) as? [String: Any])
        #expect(!containsNull(playing))
        #expect(playing["track"] is [String: Any] && playing["live"] == nil)
        let resp = try #require(JSONOut.object(player.dspResponse()) as? [String: Any])
        #expect(!containsNull(resp) && resp["bands"] == nil)
        fake.setCallbackBudget(nil)
        player.shutdown()
    }
}

// MARK: - 입력 장치 길

/// 입력 장치 길: 가짜 입력 장치(정해 둔 PCM·정해 둔 클럭 오차)와 가짜 출력 장치만 쓴다. 실제 장치는 열지 않는다.
@Suite struct LiveInputTests {
    /// 다리와 렌더러를 시각 순서대로 직접 돌리는 결정적 흉내(스레드 없음).
    struct SimResult {
        var outputAudio: [Int32] = []
        var minFill = Int.max
        var maxFill = 0
        var inserted = 0
        var dropped = 0
        var overflow = 0
        var underruns = 0
        var rebuffers = 0
        var ppmEstimate = Double.nan
        var locked = false
        var inputFrames = 0
        var target = 0
    }

    func simulate(ppm: Double, seconds: Double, rate: Double = 44100, inChunk: Int = 512, outChunk: Int = 441,
                  keepAudio: Int = 0) throws -> SimResult {
        let target = Int(rate * 0.1)
        let ring = SampleRing(channels: 2, capacityFrames: max(4 * target, Int(rate)))
        let feed = FeedState()
        feed.state = .running
        let counters = EngineCounters()
        let r = Renderer(ring: ring, feed: feed, counters: counters, encoding: .int32, deviceChannels: 2, prefillFrames: target,
                         quantBits: 24, fadeFrames: Int(rate * 0.01), rebufferOnUnderrun: true, roundToBits: true)
        r.gate = .buffering
        let bridge = LiveBridge(ring: ring, renderer: r, sampleRate: rate, targetFrames: target)
        let input = FakeInputDevice(rate: rate, ppm: ppm, chunkFrames: inChunk, pacing: .manual)
        try input.startInput(bridge)
        let tIn = Double(inChunk) / (rate * (1 + ppm * 1e-6)), tOut = Double(outChunk) / rate
        var nextIn = 0.0013, nextOut = 0.0
        var res = SimResult(target: target)
        var buf = [Int32](repeating: 0, count: outChunk * 2)
        var t = 0.0
        while t < seconds {
            if nextIn <= nextOut {
                input.pull(time: nextIn)
                t = nextIn
                nextIn += tIn
            } else {
                let fill = ring.availableToRead
                let n = buf.withUnsafeMutableBytes { p -> Int in
                    var abl = AudioBufferList(mNumberBuffers: 1, mBuffers: AudioBuffer(mNumberChannels: 2, mDataByteSize: UInt32(p.count), mData: p.baseAddress!))
                    return r.render(&abl, time: nextOut)
                }
                if r.gate == .playing && nextOut > 3 {
                    res.minFill = min(res.minFill, fill)
                    res.maxFill = max(res.maxFill, fill)
                }
                if res.outputAudio.count < keepAudio * 2 { res.outputAudio += buf[0..<(n * 2)] }
                t = nextOut
                nextOut += tOut
            }
        }
        try input.stopInput()
        res.inserted = bridge.inserted.load(ordering: .relaxed)
        res.dropped = bridge.dropped.load(ordering: .relaxed)
        res.overflow = bridge.overflowFrames.load(ordering: .relaxed)
        res.underruns = counters.underruns.load(ordering: .relaxed)
        res.rebuffers = r.rebuffers.load(ordering: .relaxed)
        res.ppmEstimate = bridge.ppmEstimate
        res.locked = bridge.locked
        res.inputFrames = bridge.inputFrames.load(ordering: .relaxed)
        return res
    }

    /// 클럭 차 0: 보정 없음, 출력 값 = 입력 값(24비트 정수에서 온 float 가 그대로).
    @Test func zeroDriftPassesSamplesUnchanged() throws {
        let r = try simulate(ppm: 0, seconds: 60, keepAudio: 44100 * 20)
        #expect(r.locked)
        #expect(r.inserted == 0 && r.dropped == 0 && r.overflow == 0 && r.underruns == 0 && r.rebuffers == 0)
        let n = r.outputAudio.count / 2
        #expect(n == 44100 * 20)
        var expected = [Int32](repeating: 0, count: n * 2)
        for i in 0..<expected.count { expected[i] = FakeInputDevice.sampleInt(i / 2, channel: i % 2, seed: 0x5EED_1234) << 8 }
        #expect(r.outputAudio == expected)
    }

    /// ±100ppm(실제 장치 사이 흔한 크기)와 ±1000ppm: 오래 돌려도 버퍼가 넘치거나 마르지 않고, 보정량이 클럭 차와 맞는다.
    @Test(arguments: [(100.0, 300.0), (-100.0, 300.0), (1000.0, 120.0), (-1000.0, 120.0)])
    func driftIsTrackedWithoutOverflowOrUnderrun(ppm: Double, seconds: Double) throws {
        let r = try simulate(ppm: ppm, seconds: seconds)
        print("[드리프트 흉내] \(ppm)ppm \(Int(seconds))초: 넣기 \(r.inserted) 빼기 \(r.dropped) (클럭 차로 셈한 값 \(String(format: "%.0f", ppm * 1e-6 * Double(r.inputFrames)))), 어림 \(String(format: "%.1f", r.ppmEstimate))ppm, 수위 \(r.minFill)…\(r.maxFill) 프레임(목표 \(r.target))")
        #expect(r.locked)
        #expect(r.overflow == 0 && r.underruns == 0 && r.rebuffers == 0)
        // 고리 버퍼 수위: 목표(100ms) 둘레에서 머문다(콜백 덩어리 톱니 + 보정 오차)
        #expect(r.minFill > r.target / 2 && r.maxFill < r.target * 3 / 2, "수위 \(r.minFill)…\(r.maxFill), 목표 \(r.target)")
        let net = r.dropped - r.inserted
        let expectedNet = ppm * 1e-6 * Double(r.inputFrames) / (1 + ppm * 1e-6)
        #expect(abs(Double(net) - expectedNet) < abs(expectedNet) * 0.05 + 150, "보정 \(net), 클럭 차로 셈한 값 \(expectedNet)")
        #expect(ppm > 0 ? r.inserted == 0 : r.dropped == 0)   // 한 방향으로만
        #expect(!r.ppmEstimate.isNaN && abs(r.ppmEstimate - ppm) < abs(ppm) * 0.1, "어림 \(r.ppmEstimate)ppm")
    }

    func genericProfile() -> FakeOutputDevice.Profile {
        var p = FakeOutputDevice.Profile()
        p.safetyOffsetFrames = 40
        p.latencyFrames = 30
        return p
    }

    /// 실시간(가짜 출력·가짜 입력 스레드) 끝까지: 앞 무음 뒤 출력 = 입력 신호, 마지막 10ms 만 줄여 끔(live_stop).
    @Test func liveEndToEndAtZeroDriftIsSampleExactExceptStopFade() throws {
        let fake = FakeOutputDevice(profile: genericProfile(), pacing: .realtime)
        let input = FakeInputDevice(rate: 44100, ppm: 0)
        let player = Player(device: fake)
        let st0 = try player.liveStart(input: input)
        #expect(st0.mode == "live" && st0.state == "playing")
        #expect(waitFor(10) { player.status().audioFramesOut > 44100 * 2 })
        let st = player.status()
        #expect(st.bitPerfect == false)
        #expect(st.notBitPerfectReasons.first?.hasPrefix("입력 장치 길(루프백)을 거침") == true)
        let lv = try #require(st.live)
        #expect(lv.inputRate == 44100 && lv.usedChannels == 2 && lv.rebuffers == 0 && lv.driftCorrections == 0)
        #expect(abs(lv.targetLatencyMs - 100) < 0.1 && lv.bufferedMs > 50 && lv.bufferedMs < 150)
        #expect(try fake.nominalSampleRate() == 44100 && fake.hogHeldByUs)
        try player.liveStop()
        let after = player.status()
        #expect(after.mode == "file" && after.state == "stopped" && after.live == nil)
        #expect(!fake.hogHeldByUs && !fake.isIORunning)
        #expect(player.counters.underruns.load(ordering: .relaxed) == 0)
        let segs = fake.segments.filter { $0.audioFrames > 0 }
        try #require(segs.count == 1)
        let out = s24(physicalBytes(segs[0]))
        let n = out.count / 2
        #expect(segs[0].gapFrames == 0 && n > 44100 * 2)
        let F = 441
        var expected = [Int32](repeating: 0, count: n * 2)
        for i in 0..<expected.count {
            let v = FakeInputDevice.sampleInt(i / 2, channel: i % 2, seed: input.seed)
            let f = i / 2
            expected[i] = f < n - F ? v : gain24(v, 1 - FadeCurve.fadeIn(f - (n - F), of: F))
        }
        let bad = zip(out, expected).enumerated().first { $0.element.0 != $0.element.1 }?.offset
        #expect(bad == nil, "첫 어긋남 \(bad.map { "\($0 / 2) 프레임 / \(n)" } ?? "")")
    }

    /// 실시간 스레드(가짜 입력 ±1000ppm)에서도 보정이 한 방향으로 일어나고 버퍼가 목표 둘레에 머문다.
    @Test(arguments: [1000.0, -1000.0])
    func realtimeDriftIsCorrected(ppm: Double) throws {
        let fake = FakeOutputDevice(profile: genericProfile(), pacing: .realtime, captureAudio: false)
        let input = FakeInputDevice(rate: 44100, ppm: ppm)
        let player = Player(device: fake)
        try player.liveStart(input: input)
        Thread.sleep(forTimeInterval: 7)
        let lv = try #require(player.status().live)
        print("[실시간 드리프트] \(ppm)ppm 7초: 넣기 \(lv.driftInsertedFrames) 빼기 \(lv.driftDroppedFrames), 버퍼 \(String(format: "%.1f", lv.bufferedMs))ms, 오차 \(lv.driftErrorMs.map { String(format: "%.2f", $0) } ?? "-")ms")
        #expect(lv.driftLocked && lv.rebuffers == 0 && lv.inputOverflowFrames == 0)
        #expect(ppm > 0 ? (lv.driftDroppedFrames > 0 && lv.driftInsertedFrames == 0) : (lv.driftInsertedFrames > 0 && lv.driftDroppedFrames == 0))
        #expect(lv.bufferedMs > 60 && lv.bufferedMs < 140)
        try player.liveStop()
        #expect(player.counters.underruns.load(ordering: .relaxed) == 0)
    }

    /// 소리 처리(헤드룸 −6dB, 디더 끔)를 거친 값: 정확히 round(v·10^(−6/20)).
    @Test func liveAppliesDSP() throws {
        let fake = FakeOutputDevice(profile: genericProfile(), pacing: .realtime)
        let input = FakeInputDevice(rate: 48000, ppm: 0)
        let player = Player(device: fake, dsp: DSPSettings(headroom: HeadroomSettings(enabled: true, db: -6), dither: false))
        try player.liveStart(input: input)
        #expect(waitFor(10) { player.status().audioFramesOut > 48000 })
        #expect(player.status().notBitPerfectReasons.contains("소리 처리 켜짐: Headroom −6dB"))
        try player.liveStop()
        let seg = try #require(fake.segments.first { $0.audioFrames > 0 })
        let out = s24(physicalBytes(seg))
        let n = out.count / 2 - 480   // 마지막 페이드 빼고
        let g = pow(10.0, -6.0 / 20.0)
        var ok = true
        for i in 0..<(n * 2) where out[i] != gain24(FakeInputDevice.sampleInt(i / 2, channel: i % 2, seed: input.seed), g) {
            ok = false
            break
        }
        #expect(ok && n > 24000)
    }

    /// 앱이 루프백 레이트를 바꾸면(HAL 알림) 엔진이 출력 장치를 새 레이트로 다시 맞추고 소리를 이어 낸다.
    /// 출력 장치가 받지 않는 레이트면 멈추고 까닭을 남긴다.
    @Test func inputRateChangeReopensOutput() throws {
        let fake = FakeOutputDevice(profile: genericProfile(), pacing: .realtime, captureAudio: false)
        let input = FakeInputDevice(rate: 44100, ppm: 0)
        let player = Player(device: fake)
        try player.liveStart(input: input)
        #expect(waitFor(10) { player.status().audioFramesOut > 22050 })
        input.setNominalRate(48000)
        #expect(waitFor(10) { player.status().live?.inputRate == 48000 })
        let before = player.status().audioFramesOut
        #expect(waitFor(10) { player.status().audioFramesOut > before + 24000 && (player.status().live?.bufferedMs ?? 0) > 50 })
        let st = player.status()
        #expect(st.live?.rateChanges == 1 && st.mode == "live")
        #expect(try fake.nominalSampleRate() == 48000 && fake.hogHeldByUs)
        #expect(st.notes.contains { $0.contains("44.1k") && $0.contains("48k") } || st.notes.contains { $0.contains("다시 맞추고") })
        input.setNominalRate(88200)   // 가짜 출력 장치는 받지 않음
        #expect(waitFor(10) { player.status().mode == "file" })
        let end = player.status()
        #expect(end.state == "stopped" && (end.lastError ?? "").contains("받지 않음"))
        #expect(!fake.hogHeldByUs)
    }

    /// 입력이 끊기면(콜백이 오지 않음) 고리 버퍼가 마르기 직전 짧게 줄여 끄고, 다시 차면 짧게 키워 이어 간다.
    @Test func inputDropoutRebuffersWithFades() throws {
        let fake = FakeOutputDevice(profile: genericProfile(), pacing: .realtime, captureAudio: false)
        let input = FakeInputDevice(rate: 44100, ppm: 0)
        let player = Player(device: fake)
        try player.liveStart(input: input)
        #expect(waitFor(10) { player.status().audioFramesOut > 22050 })
        let faded0 = player.counters.fadedFrames.load(ordering: .relaxed)
        input.simulateDropout(seconds: 0.3)
        #expect(waitFor(5) { player.status().live?.inputStalled == true })
        #expect(waitFor(5) { (player.status().live?.rebuffers ?? 0) >= 1 })
        #expect(waitFor(5) { player.status().live?.inputStalled == false && (player.status().live?.bufferedMs ?? 0) > 50 })
        let st = player.status()
        #expect(st.mode == "live" && st.state == "playing")
        #expect(player.counters.fadedFrames.load(ordering: .relaxed) >= faded0 + 441)   // 마르기 전 줄여 끔(10ms)
        #expect(waitFor(5) { player.counters.fadedFrames.load(ordering: .relaxed) >= faded0 + 2 * 441 })   // 다시 차면 키움
        try player.liveStop()
    }

    /// 입력 장치 길 중에는 파일 재생 명령을 거절(code live_mode), stop 은 입력 장치 길을 끝낸다.
    @Test func fileCommandsAreRejectedInLiveMode() throws {
        let fake = FakeOutputDevice(profile: genericProfile(), pacing: .realtime, captureAudio: false)
        let player = Player(device: fake)
        try player.liveStart(input: FakeInputDevice(rate: 44100))
        for (name, f) in [("play", { try player.play() }), ("pause", { try player.pause() }), ("seek", { try player.seek(seconds: 1) }),
                          ("next", { try player.next() })] as [(String, () throws -> Void)] {
            #expect(throws: EngineRejection.self, "\(name)") { try f() }
            do { try f() } catch let e as EngineRejection { #expect(e.code == "live_mode") } catch { Issue.record("\(error)") }
        }
        try player.stop()
        #expect(player.status().mode == "file" && !fake.hogHeldByUs)
    }

    /// 제어 소켓: input_devices · live_start · status(mode·live) · dsp_clear_clips · set_release_after_pause · dsp_response per_band ·
    /// live_stop. 모든 응답에 null 이 없다.
    @Test func liveCommandsRoundTrip() throws {
        let sock = FileManager.default.temporaryDirectory.appendingPathComponent("de3-\(getpid())-\(UInt32.random(in: 0...99999)).sock").path
        let fake = FakeOutputDevice(profile: genericProfile(), pacing: .realtime, captureAudio: false)
        let input = FakeInputDevice()
        let player = Player()
        let server = ControlServer(socketPath: sock, player: player, resolveDevice: { _ in fake }, listDevices: { [] },
                                   resolveInputDevice: { q in
                                       guard q == input.identity.uid else { throw EngineError("없음: \(q)") }
                                       return input
                                   },
                                   listInputDevices: { [["uid": input.identity.uid, "fake": true]] })
        try server.start()
        defer { server.stop() }
        func send(_ line: String) throws -> [String: Any] {
            let r = try ControlServer.send(socketPath: sock, line: line)
            let o = try #require(try JSONSerialization.jsonObject(with: Data(r.utf8)) as? [String: Any])
            #expect(!containsNull(o), "null 이 섞임: \(line)")
            return o
        }
        #expect(try send(#"{"cmd":"open","device":"fake"}"#)["ok"] as? Bool == true)
        #expect((try send(#"{"cmd":"input_devices"}"#)["devices"] as? [[String: Any]])?.first?["uid"] as? String == "fake-loopback")
        #expect(try send(#"{"cmd":"live_start","input_uid":"nope"}"#)["ok"] as? Bool == false)
        let ls = try send(#"{"cmd":"live_start","input_uid":"fake-loopback","latency_ms":80}"#)
        #expect(ls["ok"] as? Bool == true)
        let st0 = try #require(ls["status"] as? [String: Any])
        #expect(st0["mode"] as? String == "live")
        #expect(waitFor(10) {
            ((try? send(#"{"cmd":"status"}"#))?["status"] as? [String: Any]).flatMap { $0["audio_frames_out"] as? Int } ?? 0 > 22050
        })
        let st = try #require(try send(#"{"cmd":"status"}"#)["status"] as? [String: Any])
        let live = try #require(st["live"] as? [String: Any])
        for k in ["input_uid", "input_rate", "target_latency_ms", "buffered_ms", "drift_corrections", "drift_inserted_frames",
                  "drift_dropped_frames", "input_overflow_frames", "rebuffers", "rate_changes", "input_silent", "input_stalled"] {
            #expect(live[k] != nil, "live.\(k)")
        }
        #expect(abs((live["target_latency_ms"] as? Double ?? 0) - 80) < 0.1)
        #expect(st["bit_perfect"] as? Bool == false)
        let rej = try send(#"{"cmd":"play"}"#)
        #expect(rej["ok"] as? Bool == false && rej["code"] as? String == "live_mode")
        player.counters.clippedSamples.store(5, ordering: .relaxed)
        let cc = try send(#"{"cmd":"dsp_clear_clips"}"#)
        #expect(cc["cleared"] as? Int == 5 && (cc["dsp"] as? [String: Any])?["clipped_samples"] as? Int == 0)
        let ra = try send(#"{"cmd":"set_release_after_pause","sec":"never"}"#)
        #expect(ra["ok"] as? Bool == true && ra["release_after_pause_sec"] == nil)
        #expect(try send(#"{"cmd":"set_release_after_pause","sec":12}"#)["release_after_pause_sec"] as? Double == 12)
        #expect(try send(#"{"cmd":"set_release_after_pause","sec":"soon"}"#)["ok"] as? Bool == false)
        let pb = try #require(try send(#"{"cmd":"dsp_response","freqs":[100,1000],"per_band":true,"dsp":{"eq":{"enabled":true,"bands":[{"type":"peak","freq_hz":1000,"gain_db":3,"q":1}]}}}"#)["response"] as? [String: Any])
        let bands = try #require(pb["bands"] as? [[String: Any]])
        #expect(bands.count == 1 && (bands[0]["db"] as? [Double])?.count == 2 && bands[0]["active"] as? Bool == true)
        #expect(try send(#"{"cmd":"live_stop"}"#)["state"] as? String == "stopped")
        let fin = try #require(try send(#"{"cmd":"status"}"#)["status"] as? [String: Any])
        #expect(fin["mode"] as? String == "file" && fin["live"] == nil)
        #expect(!fake.hogHeldByUs)
    }
}
