import Foundation
import Testing
@testable import EngineCore

/// macOS 디코더(ExtAudioFile)가 정수 PCM 을 값 그대로 내는지 ffmpeg 와 견준다.
@Suite(.enabled(if: Fixtures.hasFFmpeg, "ffmpeg 가 /opt/homebrew/bin 에 있어야 함"))
struct DecoderTests {
    func decodeAll(_ name: String, seekTo: Int64 = 0) throws -> (Data, SourceFormat) {
        let d = try TrackDecoder(url: URL(fileURLWithPath: Fixtures.path(name)))
        if seekTo > 0 { try d.seek(toSourceFrame: seekTo) }
        let ch = d.source.channels
        let chunk = 3001
        let buf = UnsafeMutablePointer<Int32>.allocate(capacity: chunk * ch)
        defer { buf.deallocate() }
        var out = Data()
        while true {
            let n = try d.read(into: buf, maxFrames: chunk)
            if n == 0 { break }
            out.append(UnsafeBufferPointer(start: buf, count: n * ch))
        }
        #expect(!d.resampling)
        return (out, d.source)
    }

    @Test(arguments: [
        ("noise_16_44100.flac", "flac", 16, 44100.0),
        ("noise_24_96000.flac", "flac", 24, 96000.0),
        ("noise_24_48000.m4a", "alac", 24, 48000.0),
        ("noise_16_44100.wav", "lpcm", 16, 44100.0),
        ("noise_24_96000.wav", "lpcm", 24, 96000.0),
        ("noise_24_48000.aiff", "lpcm", 24, 48000.0),
        ("noise_32_44100.wav", "lpcm", 32, 44100.0),
        ("noise_16_44100_mono.flac", "flac", 16, 44100.0),
    ])
    func decodedIntegersEqualFFmpeg(name: String, codec: String, bits: Int, rate: Double) throws {
        let (ours, src) = try decodeAll(name)
        #expect(src.codec == codec)
        #expect(src.bitsPerSample == bits)
        #expect(src.sampleRate == rate)
        let ref = try Fixtures.ffmpegPCM([name], "s32le")   // 왼쪽 정렬 32비트 = 엔진의 표준 샘플
        #expect(ours.count == ref.count)
        #expect(firstDifference(ours, ref) == nil)
        #expect(Int64(ours.count / (4 * src.channels)) == src.lengthFrames)
    }

    @Test(arguments: ["noise_16_44100.flac", "noise_24_96000.flac", "noise_24_48000.m4a", "noise_16_44100.wav"])
    func seekIsSampleAccurate(name: String) throws {
        let src = try TrackDecoder.probe(URL(fileURLWithPath: Fixtures.path(name)))
        let frame: Int64 = 12_345
        let (ours, _) = try decodeAll(name, seekTo: frame)
        let ref = try Fixtures.ffmpegPCM([name], "s32le")
        let tail = ref.subdata(in: Int(frame) * 4 * src.channels ..< ref.count)
        #expect(firstDifference(ours, tail) == nil)
    }

    @Test func rejectsDSDByExtension() {
        #expect {
            _ = try TrackDecoder.probe(URL(fileURLWithPath: Fixtures.path("fake.dsf")))
        } throws: { e in "\(e)".contains("지원 안 함: DSD") }
    }

    @Test func rejectsLossyAAC() {
        #expect {
            _ = try TrackDecoder.probe(URL(fileURLWithPath: Fixtures.path("lossy_aac.m4a")))
        } throws: { e in "\(e)".contains("지원 안 함: AAC") }
    }

    @Test func rejectsMissingFile() {
        #expect(throws: EngineError.self) {
            _ = try TrackDecoder.probe(URL(fileURLWithPath: "/nonexistent/x.flac"))
        }
    }

    @Test func resamplingPathReportsMaxQuality() throws {
        let d = try TrackDecoder(url: URL(fileURLWithPath: Fixtures.path("noise_24_88200.flac")), outputRate: 44100)
        #expect(d.resampling)
        #expect(d.resamplerNote.contains("bats"))   // kAudioConverterSampleRateConverterComplexity_Mastering
        #expect(d.resamplerNote.contains("품질 127"))
        let buf = UnsafeMutablePointer<Int32>.allocate(capacity: 4096 * 2)
        defer { buf.deallocate() }
        var total = 0
        while true {
            let n = try d.read(into: buf, maxFrames: 4096)
            if n == 0 { break }
            total += n
        }
        // 88.2k → 44.1k 는 길이가 절반쯤
        #expect(abs(total - Int(d.source.lengthFrames / 2)) < 64)
    }

    /// 올려 보내는 방향(88.2k → 96k, 비정수비)도 같은 최고 품질 설정이 먹는다.
    @Test func upsamplingToNonIntegerRatioReportsMaxQuality() throws {
        let d = try TrackDecoder(url: URL(fileURLWithPath: Fixtures.path("noise_24_88200.flac")), outputRate: 96000)
        #expect(d.resampling && d.outputRate == 96000)
        #expect(d.resamplerNote.contains("bats") && d.resamplerNote.contains("품질 127") && !d.resamplerNote.contains("실패"))
        let buf = UnsafeMutablePointer<Int32>.allocate(capacity: 4096 * 2)
        defer { buf.deallocate() }
        var total = 0
        while true {
            let n = try d.read(into: buf, maxFrames: 4096)
            if n == 0 { break }
            total += n
        }
        #expect(abs(total - Int(d.source.lengthFrames) * 96_000 / 88_200) < 64)
    }
}

@Suite struct PlannerTests {
    /// 2026-12-18 규칙: 받으면 그대로, 못 받으면 곡 레이트 이상인 가장 낮은 지원 레이트, 그런 것이 없으면 가장 높은 지원 레이트.
    @Test func rateChoice() {
        let px8: [Double] = [8000, 16000, 22050, 32000, 44100, 48000, 96000]   // 실기 Px8 S2 USB 가 알려 준 목록
        let table: [(Double, Double, Bool)] = [
            (44100, 44100, true), (48000, 48000, true), (88200, 96000, false),
            (96000, 96000, true), (176400, 96000, false), (192000, 96000, false),
        ]
        for (src, want, exact) in table {
            #expect(OutputPlanner.chooseRate(source: src, supported: px8) == (want, exact), "Px8 \(src)")
        }
        #expect(OutputPlanner.chooseRate(source: 64000, supported: px8) == (96000, false))    // 옛 규칙은 32k(÷2)
        #expect(OutputPlanner.chooseRate(source: 384000, supported: px8) == (96000, false))
        #expect(OutputPlanner.chooseRate(source: 11025, supported: px8) == (16000, false))
        #expect(OutputPlanner.chooseRate(source: 50000, supported: [44100, 48000]) == (48000, false))   // 위가 없음 → 가장 높은
        #expect(OutputPlanner.chooseRate(source: 44100, supported: []) == (44100, false))
        // 88.2k·176.4k 를 받는 DAC: 모두 그대로
        let dac: [Double] = [44100, 48000, 88200, 96000, 176400, 192000]
        for src in [44100.0, 48000, 88200, 96000, 176400, 192000] {
            #expect(OutputPlanner.chooseRate(source: src, supported: dac) == (src, true), "DAC \(src)")
        }
        // 96k 까지인 DAC(88.2k 는 받음): 88.2k 그대로, 176.4k·192k → 96k
        let dac96: [Double] = [44100, 48000, 88200, 96000]
        #expect(OutputPlanner.chooseRate(source: 88200, supported: dac96) == (88200, true))
        #expect(OutputPlanner.chooseRate(source: 176400, supported: dac96) == (96000, false))
        #expect(OutputPlanner.chooseRate(source: 192000, supported: dac96) == (96000, false))
    }

    /// Px8 프로필로 짠 계획: 올려 보낸 96k 에서는 가장 깊은 24비트(믹싱불가)를 고른다.
    @Test func planOnPx8ProfileGoesUpTo96kWith24Bits() throws {
        let caps = try FakeOutputDevice(profile: .px8Like).capabilities()
        func plan(_ rate: Double, _ bits: Int) throws -> OutputPlan {
            try OutputPlanner.plan(source: SourceFormat(path: "/x.flac", codec: "flac", sampleRate: rate, bitsPerSample: bits, channels: 2,
                                                         lengthFrames: 1, durationSec: 1), caps: caps)
        }
        for r in [88200.0, 176400, 192000] {
            let p = try plan(r, 24)
            #expect(p.deviceRate == 96000 && p.resample, "\(r)")
            #expect(p.physical.flatMap { SampleEncoding($0) } == .int24Packed && p.physical?.isNonMixable == true, "\(r)")
        }
        let p96 = try plan(96000, 24)
        #expect(p96.deviceRate == 96000 && !p96.resample && p96.physical.flatMap { SampleEncoding($0) } == .int24Packed)
        let p44 = try plan(44100, 16)
        #expect(p44.deviceRate == 44100 && !p44.resample && p44.physical.flatMap { SampleEncoding($0) } == .int16)
        let p48 = try plan(48000, 24)
        #expect(p48.deviceRate == 48000 && !p48.resample && p48.physical.flatMap { SampleEncoding($0) } == .int24Packed)
    }

    @Test func physicalChoiceOnPx8Profile() throws {
        let caps = try FakeOutputDevice(profile: .px8Like).capabilities()
        // 96k: 24비트, 믹싱불가(정수 모드) 먼저
        let f96 = try #require(OutputPlanner.choosePhysical(rate: 96000, channels: 2, options: caps.physicalFormats))
        #expect(SampleEncoding(f96) == .int24Packed)
        #expect(f96.isNonMixable)
        // 44.1k: Px8 은 16비트만
        let f44 = try #require(OutputPlanner.choosePhysical(rate: 44100, channels: 2, options: caps.physicalFormats))
        #expect(SampleEncoding(f44) == .int16)
        // 정수 모드를 원치 않으면 믹싱 가능한 형식
        let m96 = try #require(OutputPlanner.choosePhysical(rate: 96000, channels: 2, options: caps.physicalFormats, preferNonMixable: false))
        #expect(!m96.isNonMixable)
    }

    @Test func bitPerfectReasonsText() {
        let src = SourceFormat(path: "/x.flac", codec: "flac", sampleRate: 88200, bitsPerSample: 24, channels: 2, lengthFrames: 1, durationSec: 1)
        let r = BitPerfect.reasons(source: src, outputRate: 44100, resampled: true, deviceRate: 44100,
                                   physical: PCMFormat.make(.int16, rate: 44100, channels: 2), encoding: .int16,
                                   dspNames: [], exclusive: true)
        #expect(r.contains("비트 퍼펙트 아님: 장치가 88.2k 를 받지 않음 → 44.1k 로 리샘플"))
        #expect(r.contains(where: { $0.contains("16비트") }))
        // 올려 보내는 방향(88.2k → 96k, 24비트 장치): 까닭은 리샘플 하나뿐
        let up = BitPerfect.reasons(source: src, outputRate: 96000, resampled: true, deviceRate: 96000,
                                    physical: PCMFormat.make(.int24Packed, rate: 96000, channels: 2, nonMixable: true), encoding: .int24Packed,
                                    dspNames: [], exclusive: true)
        #expect(up == ["비트 퍼펙트 아님: 장치가 88.2k 를 받지 않음 → 96k 로 리샘플"])
    }
}
