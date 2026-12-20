import Foundation
import CoreAudio
import Testing
@testable import EngineCore

/// 장치 형식별 바이트 배치, 채널 배치, 고리 버퍼, 빈 DSP 체인의 무변경을 본다.
@Suite struct RenderPathTests {
    // MARK: 형식별 바이트

    @Test func encodingByteLayouts() {
        func bytes(_ x: Int32, _ e: SampleEncoding) -> [UInt8] {
            var b = [UInt8](repeating: 0xEE, count: e.bytesPerSample)
            b.withUnsafeMutableBytes { storeSample(x, e, $0.baseAddress!) }
            return b
        }
        let v24: Int32 = 0x123456 << 8      // 24비트 원본 0x123456
        #expect(bytes(v24, .int24Packed) == [0x56, 0x34, 0x12])
        #expect(bytes(v24, .int24In32High) == [0x00, 0x56, 0x34, 0x12])
        #expect(bytes(v24, .int24In32Low) == [0x56, 0x34, 0x12, 0x00])
        #expect(bytes(v24, .int32) == [0x00, 0x56, 0x34, 0x12])
        let neg: Int32 = -2 << 8            // 24비트 -2 = 0xFFFFFE
        #expect(bytes(neg, .int24Packed) == [0xFE, 0xFF, 0xFF])
        #expect(bytes(neg, .int24In32Low) == [0xFE, 0xFF, 0xFF, 0xFF])
        let v16: Int32 = 0x1234 << 16
        #expect(bytes(v16, .int16) == [0x34, 0x12])
        #expect(bytes(v16, .int24Packed) == [0x00, 0x34, 0x12])
    }

    @Test func loadStoreRoundTripAllEncodings() {
        var rng = SystemRandomNumberGenerator()
        for e in SampleEncoding.allCases where e != .float32 {
            let keepBits = e.exactBits
            for _ in 0..<20000 {
                let raw = Int32(truncatingIfNeeded: rng.next() as UInt32)
                let x = keepBits == 32 ? raw : (raw >> (32 - keepBits)) << (32 - keepBits)
                var b = [UInt8](repeating: 0, count: 4)
                let back: Int32 = b.withUnsafeMutableBytes { p in
                    storeSample(x, e, p.baseAddress!)
                    return loadSample(e, p.baseAddress!)
                }
                #expect(back == x, "\(e)")
            }
        }
    }

    // MARK: 렌더러

    /// 렌더러 하나를 만들어 고리 버퍼에 samples 를 넣고 한 번 렌더한다.
    func renderOnce(samples: [Int32], srcChannels: Int, devChannels: Int, encoding: SampleEncoding,
                    processor: DSPProcessor? = nil) -> (Data, Int) {
        let frames = samples.count / srcChannels
        let ring = SampleRing(channels: srcChannels, capacityFrames: frames + 16)
        samples.withUnsafeBufferPointer { _ = ring.write($0.baseAddress!, frames: frames) }
        let feed = FeedState()
        feed.state = .finishedQueue
        let r = Renderer(ring: ring, feed: feed, counters: EngineCounters(), encoding: encoding,
                         deviceChannels: devChannels, prefillFrames: 1)
        r.installDSP(processor)
        r.gate = .playing
        let byteCount = frames * devChannels * encoding.bytesPerSample
        var out = Data(repeating: 0xA5, count: byteCount)
        let n = out.withUnsafeMutableBytes { p -> Int in
            var abl = AudioBufferList(mNumberBuffers: 1, mBuffers: AudioBuffer(
                mNumberChannels: UInt32(devChannels), mDataByteSize: UInt32(byteCount), mData: p.baseAddress!))
            return r.render(&abl)
        }
        return (out, n)
    }

    @Test func emptyDSPChainLeavesEverySampleUntouched() {
        // 32비트 전부 무작위(아래 8비트 포함) — 정수 32비트 장치로는 바이트가 그대로여야 한다
        var rng = SystemRandomNumberGenerator()
        let samples = (0..<(8192 * 2)).map { _ in Int32(truncatingIfNeeded: rng.next() as UInt32) }
        let (out, n) = renderOnce(samples: samples, srcChannels: 2, devChannels: 2, encoding: .int32)
        #expect(n == 8192)
        let expected = samples.withUnsafeBufferPointer { Data(buffer: $0) }
        #expect(out == expected)

        // 24비트 원본은 float32 장치 버퍼 → 드라이버 흉내 → 24비트에서도 그대로
        let s24 = samples.map { ($0 >> 8) << 8 }
        let (fout, _) = renderOnce(samples: s24, srcChannels: 2, devChannels: 2, encoding: .float32)
        let phys = DriverSimulator.toPhysical(fout, virtual: .float32, physical: .int32)
        #expect(phys == s24.withUnsafeBufferPointer { Data(buffer: $0) })
    }

    @Test func nonEmptyDSPChainChangesSamples() {
        let samples: [Int32] = (0..<2048).map { Int32($0 - 1024) << 16 }
        let (plain, _) = renderOnce(samples: samples, srcChannels: 2, devChannels: 2, encoding: .int32)
        let proc = DSPProcessor(stages: [GainStage(gain: 0.5)], sampleRate: 48000, channels: 2, outputBits: 32, dither: false)
        let (gained, _) = renderOnce(samples: samples, srcChannels: 2, devChannels: 2, encoding: .int32, processor: proc)
        #expect(plain != gained)
        // 디더 없이 ×0.5 는 정확히 절반(16비트 원본을 32비트로 줄이니 반올림이 일어나지 않음)
        let half = gained.withUnsafeBytes { Array($0.bindMemory(to: Int32.self)) }
        #expect(half == samples.map { $0 / 2 })
    }

    /// 설정이 모두 꺼져 있으면 처리기 자체가 만들어지지 않는다 → 렌더러는 정수 경로(바이트 그대로)
    @Test func allDSPOffMakesNoProcessorAndBytesStayIdentical() {
        var s = DSPSettings()
        s.eq = EQSettings(enabled: false, bands: [EQBand(type: .peak, freqHz: 1000, gainDb: 6, q: 1)])
        s.crossfeed.enabled = false
        s.headroom = HeadroomSettings(enabled: true, db: 0)   // 0dB 는 아무것도 하지 않으니 꺼진 것
        #expect(DSPProcessor.make(settings: s, sampleRate: 44100, channels: 2, outputBits: 24) == nil)
        #expect(s.activeLabels().isEmpty)
        var rng = SystemRandomNumberGenerator()
        let samples = (0..<(4096 * 2)).map { _ in Int32(truncatingIfNeeded: rng.next() as UInt32) }
        let (out, _) = renderOnce(samples: samples, srcChannels: 2, devChannels: 2, encoding: .int32,
                                  processor: DSPProcessor.make(settings: s, sampleRate: 44100, channels: 2, outputBits: 32))
        #expect(out == samples.withUnsafeBufferPointer { Data(buffer: $0) })
    }

    @Test func monoSourceFeedsFirstTwoChannelsAndExtraChannelsAreSilent() {
        let samples: [Int32] = [1 << 16, 2 << 16, 3 << 16]
        let (out, n) = renderOnce(samples: samples, srcChannels: 1, devChannels: 4, encoding: .int16)
        #expect(n == 3)
        let s = out.withUnsafeBytes { Array($0.bindMemory(to: Int16.self)) }
        #expect(s == [1, 1, 0, 0, 2, 2, 0, 0, 3, 3, 0, 0])
    }

    @Test func shortBufferIsZeroFilledAndCountedAsDrainNotUnderrun() {
        let ring = SampleRing(channels: 2, capacityFrames: 64)
        let src: [Int32] = Array(repeating: 7 << 16, count: 20)
        src.withUnsafeBufferPointer { _ = ring.write($0.baseAddress!, frames: 10) }
        let feed = FeedState()
        feed.state = .running
        let counters = EngineCounters()
        let r = Renderer(ring: ring, feed: feed, counters: counters, encoding: .int16, deviceChannels: 2, prefillFrames: 1)
        r.gate = .playing
        var out = Data(repeating: 0xA5, count: 32 * 2 * 2)
        _ = out.withUnsafeMutableBytes { p -> Int in
            var abl = AudioBufferList(mNumberBuffers: 1, mBuffers: AudioBuffer(mNumberChannels: 2, mDataByteSize: UInt32(p.count), mData: p.baseAddress!))
            return r.render(&abl)
        }
        #expect(out.suffix(22 * 4).allSatisfy { $0 == 0 })
        #expect(counters.underruns.load(ordering: .relaxed) == 1)   // 생산자가 아직 돌고 있었으니 언더런
        feed.state = .finishedQueue
        _ = out.withUnsafeMutableBytes { p -> Int in
            var abl = AudioBufferList(mNumberBuffers: 1, mBuffers: AudioBuffer(mNumberChannels: 2, mDataByteSize: UInt32(p.count), mData: p.baseAddress!))
            return r.render(&abl)
        }
        #expect(counters.underruns.load(ordering: .relaxed) == 1)   // 끝난 뒤의 무음은 언더런이 아님
        #expect(counters.framesOut.load(ordering: .relaxed) == 64)
        #expect(counters.audioFramesOut.load(ordering: .relaxed) == 10)
    }

    @Test func silentGateDoesNotConsume() {
        let ring = SampleRing(channels: 1, capacityFrames: 64)
        let src: [Int32] = Array(repeating: 5, count: 30)
        src.withUnsafeBufferPointer { _ = ring.write($0.baseAddress!, frames: 30) }
        let feed = FeedState()
        feed.state = .running
        let r = Renderer(ring: ring, feed: feed, counters: EngineCounters(), encoding: .int32, deviceChannels: 1, prefillFrames: 1)
        r.gate = .silent
        var out = Data(repeating: 0xA5, count: 16 * 4)
        let n = out.withUnsafeMutableBytes { p -> Int in
            var abl = AudioBufferList(mNumberBuffers: 1, mBuffers: AudioBuffer(mNumberChannels: 1, mDataByteSize: UInt32(p.count), mData: p.baseAddress!))
            return r.render(&abl)
        }
        #expect(n == 0)
        #expect(ring.availableToRead == 30)
        #expect(out.allSatisfy { $0 == 0 })
    }

    // MARK: 고리 버퍼

    @Test func ringBufferPreservesOrderAcrossThreadsAndWraps() async {
        let ring = SampleRing(channels: 2, capacityFrames: 1000)   // 일부러 작고 어중간한 크기
        let total = 2_000_000
        let producer = Thread {
            var buf = [Int32](repeating: 0, count: 2 * 777)
            var next = 0
            while next < total {
                let n = min(777, total - next)
                for i in 0..<n { buf[2 * i] = Int32(next + i); buf[2 * i + 1] = Int32(-(next + i)) }
                var off = 0
                while off < n {
                    off += buf.withUnsafeBufferPointer { ring.write($0.baseAddress! + 2 * off, frames: n - off) }
                }
                next += n
            }
        }
        producer.start()
        var dst = [Int32](repeating: 0, count: 2 * 513)
        var expect = 0
        var bad = 0
        while expect < total {
            let n = dst.withUnsafeMutableBufferPointer { ring.read(into: $0.baseAddress!, frames: 513) }
            for i in 0..<n {
                if dst[2 * i] != Int32(expect + i) || dst[2 * i + 1] != Int32(-(expect + i)) { bad += 1 }
            }
            expect += n
        }
        #expect(bad == 0)
        #expect(ring.framesRead == total)
    }
}
