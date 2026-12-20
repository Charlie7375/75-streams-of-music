import Foundation
import CoreAudio

/// AudioStreamBasicDescription 을 사람이 읽기 쉬운 꼴로 옮긴 것.
/// 장치의 물리 형식·가상 형식, 디코더의 클라이언트 형식을 모두 이것으로 다룬다.
public struct PCMFormat: Codable, Hashable, Sendable {
    public var sampleRate: Double
    public var formatID: String
    public var formatFlags: UInt32
    public var isFloat: Bool
    public var isSignedInteger: Bool
    public var isBigEndian: Bool
    public var isPacked: Bool
    public var isAlignedHigh: Bool
    public var isNonInterleaved: Bool
    public var isNonMixable: Bool
    public var bitsPerChannel: Int
    public var bytesPerFrame: Int
    public var bytesPerPacket: Int
    public var framesPerPacket: Int
    public var channels: Int
    public var label: String

    public init(asbd a: AudioStreamBasicDescription) {
        sampleRate = a.mSampleRate
        formatID = fourCCString(a.mFormatID)
        formatFlags = a.mFormatFlags
        isFloat = a.mFormatFlags & kAudioFormatFlagIsFloat != 0
        isSignedInteger = a.mFormatFlags & kAudioFormatFlagIsSignedInteger != 0
        isBigEndian = a.mFormatFlags & kAudioFormatFlagIsBigEndian != 0
        isPacked = a.mFormatFlags & kAudioFormatFlagIsPacked != 0
        isAlignedHigh = a.mFormatFlags & kAudioFormatFlagIsAlignedHigh != 0
        isNonInterleaved = a.mFormatFlags & kAudioFormatFlagIsNonInterleaved != 0
        isNonMixable = a.mFormatFlags & kAudioFormatFlagIsNonMixable != 0
        bitsPerChannel = Int(a.mBitsPerChannel)
        bytesPerFrame = Int(a.mBytesPerFrame)
        bytesPerPacket = Int(a.mBytesPerPacket)
        framesPerPacket = Int(a.mFramesPerPacket)
        channels = Int(a.mChannelsPerFrame)
        label = ""
        label = Self.makeLabel(self)
    }

    public var asbd: AudioStreamBasicDescription {
        AudioStreamBasicDescription(
            mSampleRate: sampleRate,
            mFormatID: fourCC(formatID),
            mFormatFlags: formatFlags,
            mBytesPerPacket: UInt32(bytesPerPacket),
            mFramesPerPacket: UInt32(framesPerPacket),
            mBytesPerFrame: UInt32(bytesPerFrame),
            mChannelsPerFrame: UInt32(channels),
            mBitsPerChannel: UInt32(bitsPerChannel),
            mReserved: 0)
    }

    public var isLinearPCM: Bool { formatID == "lpcm" }

    /// 한 채널 한 샘플이 차지하는 바이트
    public var bytesPerSample: Int {
        guard channels > 0 else { return 0 }
        return isNonInterleaved ? bytesPerFrame : bytesPerFrame / channels
    }

    /// 레이트만 바꾼 사본
    public func withRate(_ r: Double) -> PCMFormat {
        var a = asbd
        a.mSampleRate = r
        return PCMFormat(asbd: a)
    }

    /// 레이트를 빼고 같은 꼴인가
    public func sameLayout(as o: PCMFormat) -> Bool {
        formatID == o.formatID && formatFlags == o.formatFlags && bitsPerChannel == o.bitsPerChannel
            && bytesPerFrame == o.bytesPerFrame && channels == o.channels
    }

    /// 손실 없이 실어 나를 수 있는 정수 비트 수(부동 32비트는 가수 24비트)
    public var exactIntegerBits: Int {
        if isFloat { return bitsPerChannel >= 64 ? 53 : 24 }
        return bitsPerChannel
    }

    /// 선형 PCM 꼴을 만든다(시험·가짜 장치용).
    public static func linear(rate: Double, channels: Int, bits: Int, bytesPerSample: Int,
                              float: Bool = false, alignedHigh: Bool = false, nonMixable: Bool = false) -> PCMFormat {
        var flags: UInt32 = 0
        if float {
            flags = kAudioFormatFlagIsFloat | kAudioFormatFlagIsPacked
        } else {
            flags = kAudioFormatFlagIsSignedInteger
            if bits == bytesPerSample * 8 { flags |= kAudioFormatFlagIsPacked } else if alignedHigh { flags |= kAudioFormatFlagIsAlignedHigh }
        }
        if nonMixable { flags |= kAudioFormatFlagIsNonMixable }
        let bpf = UInt32(bytesPerSample * channels)
        return PCMFormat(asbd: AudioStreamBasicDescription(
            mSampleRate: rate, mFormatID: kAudioFormatLinearPCM, mFormatFlags: flags,
            mBytesPerPacket: bpf, mFramesPerPacket: 1, mBytesPerFrame: bpf,
            mChannelsPerFrame: UInt32(channels), mBitsPerChannel: UInt32(bits), mReserved: 0))
    }

    public static func make(_ e: SampleEncoding, rate: Double, channels: Int, nonMixable: Bool = false) -> PCMFormat {
        switch e {
        case .float32: return linear(rate: rate, channels: channels, bits: 32, bytesPerSample: 4, float: true, nonMixable: nonMixable)
        case .int16: return linear(rate: rate, channels: channels, bits: 16, bytesPerSample: 2, nonMixable: nonMixable)
        case .int24Packed: return linear(rate: rate, channels: channels, bits: 24, bytesPerSample: 3, nonMixable: nonMixable)
        case .int24In32High: return linear(rate: rate, channels: channels, bits: 24, bytesPerSample: 4, alignedHigh: true, nonMixable: nonMixable)
        case .int24In32Low: return linear(rate: rate, channels: channels, bits: 24, bytesPerSample: 4, alignedHigh: false, nonMixable: nonMixable)
        case .int32: return linear(rate: rate, channels: channels, bits: 32, bytesPerSample: 4, nonMixable: nonMixable)
        }
    }

    static func makeLabel(_ f: PCMFormat) -> String {
        guard f.isLinearPCM else { return "'\(f.formatID)' \(rateLabel(f.sampleRate)) \(f.channels)ch" }
        var s: String
        if f.isFloat {
            s = "float\(f.bitsPerChannel)"
        } else {
            s = "\(f.bitsPerChannel)비트 \(f.isSignedInteger ? "정수" : "부호없는 정수")"
            let container = f.bytesPerSample * 8
            if container != f.bitsPerChannel && container > 0 {
                s += "(\(container)비트 칸, \(f.isAlignedHigh ? "위" : "아래") 정렬)"
            } else if f.bitsPerChannel == 24 {
                s += "(3바이트)"
            }
        }
        if f.isBigEndian { s += " BE" }
        if f.isNonInterleaved { s += " 채널별" }
        if f.isNonMixable { s += " 믹싱불가" }
        return "\(s) \(rateLabel(f.sampleRate)) \(f.channels)ch"
    }
}

/// IOProc 가 장치 버퍼(가상 형식)에 샘플을 쓰는 방식. 리틀 엔디언만.
public enum SampleEncoding: String, Codable, Sendable, CaseIterable {
    case float32
    case int16
    case int24Packed       // 3바이트
    case int24In32High     // 4바이트 칸, 위 정렬(왼쪽 정렬 Int32 와 같다)
    case int24In32Low      // 4바이트 칸, 아래 정렬(부호 확장)
    case int32

    public init?(_ f: PCMFormat) {
        guard f.isLinearPCM, !f.isBigEndian else { return nil }
        let bps = f.bytesPerSample
        if f.isFloat {
            guard f.bitsPerChannel == 32, bps == 4 else { return nil }
            self = .float32
            return
        }
        guard f.isSignedInteger else { return nil }
        switch (f.bitsPerChannel, bps) {
        case (16, 2): self = .int16
        case (24, 3): self = .int24Packed
        case (24, 4): self = f.isAlignedHigh ? .int24In32High : .int24In32Low
        case (32, 4): self = .int32
        default: return nil
        }
    }

    public var bytesPerSample: Int {
        switch self {
        case .int16: return 2
        case .int24Packed: return 3
        case .float32, .int24In32High, .int24In32Low, .int32: return 4
        }
    }

    /// 이 형식이 값 그대로 실어 나르는 정수 비트 수.
    /// float32 는 가수가 24비트(숨은 1비트 포함)라 24비트 정수까지 정확하다.
    public var exactBits: Int {
        switch self {
        case .int16: return 16
        case .float32, .int24Packed, .int24In32High, .int24In32Low: return 24
        case .int32: return 32
        }
    }

    public var isFloat: Bool { self == .float32 }

    /// ffmpeg 원시 PCM 형식 이름(같은 바이트 배열). 대응이 없으면 nil.
    public var ffmpegRawFormat: String? {
        switch self {
        case .int16: return "s16le"
        case .int24Packed: return "s24le"
        case .int24In32High, .int32: return "s32le"
        case .float32: return "f32le"
        case .int24In32Low: return nil
        }
    }

    public var label: String {
        switch self {
        case .float32: return "float32"
        case .int16: return "16비트 정수"
        case .int24Packed: return "24비트 정수(3바이트)"
        case .int24In32High: return "24비트 정수(32비트 칸, 위 정렬)"
        case .int24In32Low: return "24비트 정수(32비트 칸, 아래 정렬)"
        case .int32: return "32비트 정수"
        }
    }
}

// MARK: - 샘플 변환
//
// 엔진 안의 표준 샘플은 «왼쪽 정렬 Int32» 다. 16비트 원본 v 는 v << 16, 24비트 원본 v 는 v << 8.
// 그래서 정수 → 정수 변환은 시프트뿐이라 값이 바뀌지 않는다.
//
// float32 로 내보낼 때: f = Float(x) * 2^-31.
//  - x 가 24비트 이하 원본이면 x = k·2^8 (|k| ≤ 2^23) 이라 유효 비트가 24개 이하 → Float(x) 가 정확하다.
//  - 2^-31 곱은 지수만 바꾸므로 정확하다.
//  - 드라이버가 f·2^(n-1) 을 반올림해 n비트 정수로 바꾸면(n ≥ 원본 비트) k 가 그대로 나온다.
//  25비트 이상 원본(32비트 정수 WAV 등)은 float32 로 정확히 못 옮긴다 → 비트 퍼펙트 사유로 표시한다.
//  (전 범위 시험: Tests/DeskEngineTests/FloatExactnessTests.swift)

public let int32ToFloatScale: Float = 1.0 / 2147483648.0  // 2^-31

@inline(__always)
public func storeSample(_ x: Int32, _ e: SampleEncoding, _ p: UnsafeMutableRawPointer) {
    switch e {
    case .float32:
        p.storeBytes(of: Float(x) * int32ToFloatScale, as: Float.self)
    case .int16:
        p.storeBytes(of: Int16(truncatingIfNeeded: x >> 16), as: Int16.self)
    case .int24Packed:
        let v = x >> 8
        p.storeBytes(of: UInt8(truncatingIfNeeded: v), as: UInt8.self)
        p.storeBytes(of: UInt8(truncatingIfNeeded: v >> 8), toByteOffset: 1, as: UInt8.self)
        p.storeBytes(of: UInt8(truncatingIfNeeded: v >> 16), toByteOffset: 2, as: UInt8.self)
    case .int24In32High:
        p.storeBytes(of: x & Int32(bitPattern: 0xFFFF_FF00), as: Int32.self)
    case .int24In32Low:
        p.storeBytes(of: x >> 8, as: Int32.self)
    case .int32:
        p.storeBytes(of: x, as: Int32.self)
    }
}

/// 부동소수 샘플(DSP·리샘플 경로)을 장치 형식으로. 정수 형식이면 반올림·클립.
@inline(__always)
public func storeFloatSample(_ f: Float, _ e: SampleEncoding, _ p: UnsafeMutableRawPointer) {
    if e == .float32 {
        p.storeBytes(of: f, as: Float.self)
        return
    }
    storeSample(floatToLeftJustified(Double(f), bits: e.exactBits), e, p)
}

/// [-1, 1) 부동소수 → bits 비트로 반올림·클립 → 왼쪽 정렬 Int32
@inline(__always)
public func floatToLeftJustified(_ f: Double, bits: Int) -> Int32 {
    let scale = Double(sign: .plus, exponent: bits - 1, significand: 1)
    var v = (f * scale).rounded(.toNearestOrEven)
    let maxV = scale - 1
    if v > maxV { v = maxV }
    if v < -scale { v = -scale }
    return Int32(truncatingIfNeeded: Int64(v) << (32 - bits))
}

/// 장치 형식 바이트 한 샘플 → 왼쪽 정렬 Int32 (float32 는 2^31 배 후 반올림·클립)
@inline(__always)
public func loadSample(_ e: SampleEncoding, _ p: UnsafeRawPointer) -> Int32 {
    switch e {
    case .float32:
        return floatToLeftJustified(Double(p.loadUnaligned(as: Float.self)), bits: 32)
    case .int16:
        return Int32(p.loadUnaligned(as: Int16.self)) << 16
    case .int24Packed:
        let b0 = UInt32(p.load(as: UInt8.self))
        let b1 = UInt32(p.load(fromByteOffset: 1, as: UInt8.self))
        let b2 = UInt32(p.load(fromByteOffset: 2, as: UInt8.self))
        return Int32(bitPattern: (b0 << 8) | (b1 << 16) | (b2 << 24))
    case .int24In32High:
        return p.loadUnaligned(as: Int32.self) & Int32(bitPattern: 0xFFFF_FF00)
    case .int24In32Low:
        return p.loadUnaligned(as: Int32.self) << 8
    case .int32:
        return p.loadUnaligned(as: Int32.self)
    }
}

/// 드라이버 흉내: IOProc 가 쓴 가상 형식 바이트 → 장치 물리 형식 바이트.
///
/// 가상 형식이 float32 이면 macOS HAL/드라이버가 정수로 바꾼다. 그 실제 코드는 볼 수 없으므로
/// 여기서는 «f × 2^(n-1) 반올림 후 클립»이라는 통상의 규약으로 흉내 낸다(실기 미검증).
/// 가상 형식이 정수(믹싱 끔·정수 모드)이면 같은 바이트가 그대로 간다.
public enum DriverSimulator {
    public static func toPhysical(_ bytes: Data, virtual v: SampleEncoding, physical p: SampleEncoding) -> Data {
        if v == p { return bytes }
        let n = bytes.count / v.bytesPerSample
        var out = Data(count: n * p.bytesPerSample)
        bytes.withUnsafeBytes { (src: UnsafeRawBufferPointer) in
            out.withUnsafeMutableBytes { (dst: UnsafeMutableRawBufferPointer) in
                guard let s = src.baseAddress, let d = dst.baseAddress else { return }
                for i in 0..<n {
                    let sp = s + i * v.bytesPerSample
                    let dp = d + i * p.bytesPerSample
                    if v == .float32 {
                        let f = Double(sp.loadUnaligned(as: Float.self))
                        if p == .float32 {
                            dp.storeBytes(of: Float(f), as: Float.self)
                        } else {
                            storeSample(floatToLeftJustified(f, bits: p.exactBits), p, dp)
                        }
                    } else {
                        storeSample(loadSample(v, sp), p, dp)
                    }
                }
            }
        }
        return out
    }
}
