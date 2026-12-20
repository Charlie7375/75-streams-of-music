import Foundation
import AudioToolbox

/// 원본 파일의 형식.
public struct SourceFormat: Codable, Sendable, Equatable {
    public var path: String
    public var codec: String          // flac · alac · lpcm
    public var sampleRate: Double
    public var bitsPerSample: Int
    public var channels: Int
    public var lengthFrames: Int64
    public var durationSec: Double
    public var label: String { "\(codec) \(bitsPerSample)비트 \(rateLabel(sampleRate)) \(channels)ch" }
}

/// macOS 기본 API(ExtAudioFile)로 FLAC·ALAC·WAV·AIFF 를 푼다.
///
/// 비트 퍼펙트 경로: 클라이언트 형식을 «32비트 부호 있는 정수, 원본과 같은 레이트»로 둔다.
/// AudioConverter 는 16/24비트 정수를 32비트 칸으로 넓힐 때 왼쪽 시프트만 한다(디더·게인 없음).
/// 이것이 실제로 그런지는 ffmpeg 로 푼 PCM 과 해시를 견주는 시험이 증명한다.
///
/// 리샘플 경로(장치가 곡 레이트를 받지 않을 때만): 클라이언트 형식을 float32·장치 레이트로 두고
/// 변환기 품질을 Max, 복잡도를 Mastering 으로 올린 뒤 받은 값을 Int32 로 반올림·클립한다.
public final class TrackDecoder: @unchecked Sendable {
    public let url: URL
    public let source: SourceFormat
    public let outputRate: Double
    public let resampling: Bool
    /// 리샘플러 설정이 실제로 먹었는지 적은 글
    public private(set) var resamplerNote: String = ""
    /// 리샘플 결과가 0dBFS 를 넘어 잘린 샘플 수
    public private(set) var clippedSamples: Int = 0

    private var file: ExtAudioFileRef?
    private var floatBuf: UnsafeMutablePointer<Float>?
    private var floatBufFrames = 0

    public static let dsdExtensions: Set<String> = ["dsf", "dff", "dsd"]

    /// 열어 보고 형식만 읽는다.
    public static func probe(_ url: URL) throws -> SourceFormat {
        let (ref, src) = try openAndInspect(url)
        ExtAudioFileDispose(ref)
        return src
    }

    /// outputRate 가 nil 이거나 원본 레이트와 같으면 비트 퍼펙트(정수) 경로.
    public init(url: URL, outputRate: Double? = nil) throws {
        self.url = url
        let (ref, src) = try Self.openAndInspect(url)
        self.file = ref
        self.source = src
        let target = outputRate ?? src.sampleRate
        self.outputRate = target
        self.resampling = !ratesEqual(target, src.sampleRate)
        let ch = UInt32(src.channels)
        var client: AudioStreamBasicDescription
        if resampling {
            client = AudioStreamBasicDescription(
                mSampleRate: target, mFormatID: kAudioFormatLinearPCM,
                mFormatFlags: kAudioFormatFlagIsFloat | kAudioFormatFlagIsPacked,
                mBytesPerPacket: 4 * ch, mFramesPerPacket: 1, mBytesPerFrame: 4 * ch,
                mChannelsPerFrame: ch, mBitsPerChannel: 32, mReserved: 0)
        } else {
            client = AudioStreamBasicDescription(
                mSampleRate: src.sampleRate, mFormatID: kAudioFormatLinearPCM,
                mFormatFlags: kAudioFormatFlagIsSignedInteger | kAudioFormatFlagIsPacked,
                mBytesPerPacket: 4 * ch, mFramesPerPacket: 1, mBytesPerFrame: 4 * ch,
                mChannelsPerFrame: ch, mBitsPerChannel: 32, mReserved: 0)
        }
        let st = ExtAudioFileSetProperty(ref, kExtAudioFileProperty_ClientDataFormat,
                                         UInt32(MemoryLayout<AudioStreamBasicDescription>.size), &client)
        guard st == noErr else {
            // 파일 닫기는 deinit 이 한다
            throw EngineError("디코더 출력 형식 설정 실패(\(osStatusText(st))): \(url.path)")
        }
        if resampling {
            resamplerNote = Self.configureHighQualitySRC(ref)
        }
    }

    deinit {
        if let f = file { ExtAudioFileDispose(f) }
        floatBuf?.deallocate()
    }

    /// 원본 프레임 위치로 이동(파일 레이트 기준).
    public func seek(toSourceFrame frame: Int64) throws {
        guard let f = file else { return }
        let st = ExtAudioFileSeek(f, max(0, min(frame, source.lengthFrames)))
        guard st == noErr else { throw EngineError("탐색 실패(\(osStatusText(st)))") }
    }

    /// 최대 maxFrames 프레임을 왼쪽 정렬 Int32(채널 교차)로 채운다. 0 이면 끝.
    public func read(into dst: UnsafeMutablePointer<Int32>, maxFrames: Int) throws -> Int {
        guard let f = file, maxFrames > 0 else { return 0 }
        let ch = source.channels
        if !resampling {
            var abl = AudioBufferList(mNumberBuffers: 1, mBuffers: AudioBuffer(
                mNumberChannels: UInt32(ch), mDataByteSize: UInt32(maxFrames * ch * 4), mData: UnsafeMutableRawPointer(dst)))
            var n = UInt32(maxFrames)
            let st = ExtAudioFileRead(f, &n, &abl)
            guard st == noErr else { throw EngineError("디코드 실패(\(osStatusText(st))): \(url.lastPathComponent)") }
            return Int(n)
        }
        if floatBufFrames < maxFrames {
            floatBuf?.deallocate()
            floatBuf = .allocate(capacity: maxFrames * ch)
            floatBufFrames = maxFrames
        }
        let fb = floatBuf!
        var abl = AudioBufferList(mNumberBuffers: 1, mBuffers: AudioBuffer(
            mNumberChannels: UInt32(ch), mDataByteSize: UInt32(maxFrames * ch * 4), mData: UnsafeMutableRawPointer(fb)))
        var n = UInt32(maxFrames)
        let st = ExtAudioFileRead(f, &n, &abl)
        guard st == noErr else { throw EngineError("디코드·리샘플 실패(\(osStatusText(st))): \(url.lastPathComponent)") }
        let count = Int(n) * ch
        var clipped = 0
        for i in 0..<count {
            let v = Double(fb[i])
            if v >= 1.0 || v < -1.0 { clipped += 1 }
            dst[i] = floatToLeftJustified(v, bits: 32)
        }
        clippedSamples += clipped
        return Int(n)
    }

    // MARK: - 내부

    private static func openAndInspect(_ url: URL) throws -> (ExtAudioFileRef, SourceFormat) {
        let ext = url.pathExtension.lowercased()
        if dsdExtensions.contains(ext) {
            throw EngineError("지원 안 함: DSD(\(ext)) 는 이번 판에서 재생하지 않음 — \(url.lastPathComponent)")
        }
        guard FileManager.default.fileExists(atPath: url.path) else {
            throw EngineError("파일 없음: \(url.path)")
        }
        var ref: ExtAudioFileRef?
        var st = ExtAudioFileOpenURL(url as CFURL, &ref)
        guard st == noErr, let f = ref else {
            throw EngineError("지원 안 함 또는 열 수 없음(\(osStatusText(st))): \(url.lastPathComponent)")
        }
        var asbd = AudioStreamBasicDescription()
        var size = UInt32(MemoryLayout<AudioStreamBasicDescription>.size)
        st = ExtAudioFileGetProperty(f, kExtAudioFileProperty_FileDataFormat, &size, &asbd)
        guard st == noErr else {
            ExtAudioFileDispose(f)
            throw EngineError("형식 읽기 실패(\(osStatusText(st))): \(url.lastPathComponent)")
        }
        var frames: Int64 = 0
        size = UInt32(MemoryLayout<Int64>.size)
        st = ExtAudioFileGetProperty(f, kExtAudioFileProperty_FileLengthFrames, &size, &frames)
        if st != noErr { frames = 0 }

        let codec: String
        var bits = Int(asbd.mBitsPerChannel)
        switch asbd.mFormatID {
        case kAudioFormatFLAC, kAudioFormatAppleLossless:
            codec = asbd.mFormatID == kAudioFormatFLAC ? "flac" : "alac"
            if bits == 0 {
                // 무손실 압축은 원본 비트 깊이를 형식 플래그에 담는다(kAppleLosslessFormatFlag_*).
                switch asbd.mFormatFlags {
                case kAppleLosslessFormatFlag_16BitSourceData: bits = 16
                case kAppleLosslessFormatFlag_20BitSourceData: bits = 20
                case kAppleLosslessFormatFlag_24BitSourceData: bits = 24
                case kAppleLosslessFormatFlag_32BitSourceData: bits = 32
                default: bits = 0
                }
            }
        case kAudioFormatLinearPCM:
            if asbd.mFormatFlags & kAudioFormatFlagIsFloat != 0 {
                ExtAudioFileDispose(f)
                throw EngineError("지원 안 함: 부동소수 PCM(\(asbd.mBitsPerChannel)비트) — \(url.lastPathComponent)")
            }
            codec = "lpcm"
        case kAudioFormatMPEG4AAC, kAudioFormatMPEG4AAC_HE, kAudioFormatMPEG4AAC_HE_V2, kAudioFormatMPEG4AAC_LD, kAudioFormatMPEG4AAC_ELD:
            ExtAudioFileDispose(f)
            throw EngineError("지원 안 함: AAC(손실 압축) — \(url.lastPathComponent)")
        case kAudioFormatMPEGLayer3, kAudioFormatMPEGLayer2, kAudioFormatMPEGLayer1:
            ExtAudioFileDispose(f)
            throw EngineError("지원 안 함: MPEG 오디오(손실 압축) — \(url.lastPathComponent)")
        default:
            ExtAudioFileDispose(f)
            throw EngineError("지원 안 함: 형식 '\(fourCCString(asbd.mFormatID))' — \(url.lastPathComponent)")
        }
        guard bits > 0, bits <= 32 else {
            ExtAudioFileDispose(f)
            throw EngineError("지원 안 함: 비트 깊이를 알 수 없음 — \(url.lastPathComponent)")
        }
        guard asbd.mChannelsPerFrame > 0 else {
            ExtAudioFileDispose(f)
            throw EngineError("채널 수 0 — \(url.lastPathComponent)")
        }
        let src = SourceFormat(path: url.path, codec: codec, sampleRate: asbd.mSampleRate, bitsPerSample: bits,
                               channels: Int(asbd.mChannelsPerFrame), lengthFrames: frames,
                               durationSec: asbd.mSampleRate > 0 ? Double(frames) / asbd.mSampleRate : 0)
        return (f, src)
    }

    /// ExtAudioFile 안의 변환기를 최고 품질로. 실제로 읽어 확인한 값을 글로 돌려준다.
    private static func configureHighQualitySRC(_ f: ExtAudioFileRef) -> String {
        var conv: AudioConverterRef?
        var size = UInt32(MemoryLayout<AudioConverterRef?>.size)
        var st = ExtAudioFileGetProperty(f, kExtAudioFileProperty_AudioConverter, &size, &conv)
        guard st == noErr, let c = conv else { return "변환기 얻기 실패(\(osStatusText(st)))" }
        var complexity = kAudioConverterSampleRateConverterComplexity_Mastering
        let s1 = AudioConverterSetProperty(c, kAudioConverterSampleRateConverterComplexity,
                                           UInt32(MemoryLayout<UInt32>.size), &complexity)
        var quality = kAudioConverterQuality_Max
        let s2 = AudioConverterSetProperty(c, kAudioConverterSampleRateConverterQuality,
                                           UInt32(MemoryLayout<UInt32>.size), &quality)
        var nilConfig: CFArray? = nil
        st = withUnsafeMutablePointer(to: &nilConfig) {
            ExtAudioFileSetProperty(f, kExtAudioFileProperty_ConverterConfig,
                                    UInt32(MemoryLayout<CFArray?>.size), $0)
        }
        // 다시 읽어 확인
        var gotC: UInt32 = 0, gotQ: UInt32 = 0
        var sz = UInt32(MemoryLayout<UInt32>.size)
        var conv2: AudioConverterRef?
        var size2 = UInt32(MemoryLayout<AudioConverterRef?>.size)
        if ExtAudioFileGetProperty(f, kExtAudioFileProperty_AudioConverter, &size2, &conv2) == noErr, let c2 = conv2 {
            _ = AudioConverterGetProperty(c2, kAudioConverterSampleRateConverterComplexity, &sz, &gotC)
            sz = UInt32(MemoryLayout<UInt32>.size)
            _ = AudioConverterGetProperty(c2, kAudioConverterSampleRateConverterQuality, &sz, &gotQ)
        }
        let cText = gotC == 0 ? "?" : fourCCString(gotC)
        return "AudioConverter 복잡도 \(cText)·품질 \(gotQ)(최대 \(kAudioConverterQuality_Max))"
            + (s1 == noErr && s2 == noErr && st == noErr ? "" : " — 설정 일부 실패(\(osStatusText(s1))/\(osStatusText(s2))/\(osStatusText(st)))")
    }
}
