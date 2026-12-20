import Foundation
import Synchronization

// 소리 처리(DSP) — 4단계(EQ) 자리의 첫 블록들.
//
// 렌더 경로: 고리 버퍼(왼쪽 정렬 Int32)
//   → [처리기(DSPProcessor)가 끼워져 있을 때만: Double 로 바꿔 단계들을 차례로 → 장치 비트 깊이로 줄이기(TPDF 디더)]
//   → 장치 형식.
// 처리기가 없으면(설정이 모두 꺼짐) 샘플은 부동소수로 바뀌지도 않고 정수 그대로 장치 형식으로 간다 —
// 디더도 변환도 없다(Tests/EngineCoreTests/RenderPathTests·DSPTests 가 바이트 동일을 본다).
// 처리기가 끼워져 있으면 status 의 bit_perfect 는 false, 까닭은 «소리 처리 켜짐: Parametric EQ, Headroom −3dB» 꼴.

/// DSP 체인에 끼우는 한 단계. 내부 연산은 Double(배정밀도), 값 ±1.0 = 0dBFS.
public protocol DSPStage: AnyObject {
    /// status 의 «소리 처리 켜짐: …» 에 쓰는 이름
    var label: String { get }
    /// 세션(레이트·채널)이 정해질 때 실시간 스레드 밖에서 한 번. 계수를 셈하고 상태를 0 으로.
    func prepare(sampleRate: Double, channels: Int)
    /// IOProc 안에서 불린다. 채널 교차 배치, 제자리 처리. 할당·잠금 금지.
    func process(_ x: UnsafeMutablePointer<Double>, frames: Int, channels: Int)
}

// MARK: - 바이쿼드(RBJ)

public enum EQFilterType: String, Codable, Sendable, CaseIterable {
    case peak
    case lowShelf = "low_shelf"
    case highShelf = "high_shelf"
    case highPass = "high_pass"
    case lowPass = "low_pass"
    case notch

    /// 게인(dB)을 쓰는 종류인가(HP·LP·노치는 게인을 쓰지 않는다)
    public var usesGain: Bool { self == .peak || self == .lowShelf || self == .highShelf }
}

/// a0 로 나눈 바이쿼드 계수. H(z) = (b0 + b1 z⁻¹ + b2 z⁻²) / (1 + a1 z⁻¹ + a2 z⁻²)
public struct BiquadCoefficients: Sendable, Equatable {
    public var b0: Double, b1: Double, b2: Double, a1: Double, a2: Double

    /// 공식 출처: Robert Bristow-Johnson, «Cookbook formulae for audio EQ biquad filter coefficients»
    /// (W3C 판: Raymond Toy 편, «Audio EQ Cookbook», https://www.w3.org/TR/audio-eq-cookbook/ — 2026-12-16 원문과 대조).
    ///   A = 10^(dBgain/40),  ω0 = 2π f0/Fs,  α = sin(ω0)/(2Q)  (Q 꼴, 셸프에도 같은 α)
    public static func rbj(_ type: EQFilterType, freq f0: Double, gainDb: Double, q: Double, sampleRate fs: Double) -> BiquadCoefficients {
        let A = pow(10.0, gainDb / 40.0)
        let w0 = 2.0 * Double.pi * f0 / fs
        let c = cos(w0)
        let alpha = sin(w0) / (2.0 * q)
        let b0: Double, b1: Double, b2: Double, a0: Double, a1: Double, a2: Double
        switch type {
        case .lowPass:
            b0 = (1 - c) / 2; b1 = 1 - c; b2 = (1 - c) / 2
            a0 = 1 + alpha; a1 = -2 * c; a2 = 1 - alpha
        case .highPass:
            b0 = (1 + c) / 2; b1 = -(1 + c); b2 = (1 + c) / 2
            a0 = 1 + alpha; a1 = -2 * c; a2 = 1 - alpha
        case .notch:
            b0 = 1; b1 = -2 * c; b2 = 1
            a0 = 1 + alpha; a1 = -2 * c; a2 = 1 - alpha
        case .peak:
            b0 = 1 + alpha * A; b1 = -2 * c; b2 = 1 - alpha * A
            a0 = 1 + alpha / A; a1 = -2 * c; a2 = 1 - alpha / A
        case .lowShelf:
            let s = 2 * A.squareRoot() * alpha
            b0 = A * ((A + 1) - (A - 1) * c + s)
            b1 = 2 * A * ((A - 1) - (A + 1) * c)
            b2 = A * ((A + 1) - (A - 1) * c - s)
            a0 = (A + 1) + (A - 1) * c + s
            a1 = -2 * ((A - 1) + (A + 1) * c)
            a2 = (A + 1) + (A - 1) * c - s
        case .highShelf:
            let s = 2 * A.squareRoot() * alpha
            b0 = A * ((A + 1) + (A - 1) * c + s)
            b1 = -2 * A * ((A - 1) + (A + 1) * c)
            b2 = A * ((A + 1) + (A - 1) * c - s)
            a0 = (A + 1) - (A - 1) * c + s
            a1 = 2 * ((A - 1) - (A + 1) * c)
            a2 = (A + 1) - (A - 1) * c - s
        }
        return BiquadCoefficients(b0: b0 / a0, b1: b1 / a0, b2: b2 / a0, a1: a1 / a0, a2: a2 / a0)
    }

    /// 해석해 |H(e^{jω})|² (ω = 2π f/Fs)
    public func magnitudeSquared(at f: Double, sampleRate fs: Double) -> Double {
        let w = 2.0 * Double.pi * f / fs
        let c1 = cos(w), s1 = sin(w), c2 = cos(2 * w), s2 = sin(2 * w)
        let nr = b0 + b1 * c1 + b2 * c2, ni = -(b1 * s1 + b2 * s2)
        let dr = 1 + a1 * c1 + a2 * c2, di = -(a1 * s1 + a2 * s2)
        return (nr * nr + ni * ni) / (dr * dr + di * di)
    }

    public func magnitudeDb(at f: Double, sampleRate fs: Double) -> Double {
        10.0 * log10(magnitudeSquared(at: f, sampleRate: fs))
    }
}

// MARK: - Parametric EQ

/// 대역 수 제한 없는 파라메트릭 EQ. 대역마다 바이쿼드 하나(전치 직접형 II, Double).
/// 레이트가 바뀌면 prepare 가 계수를 다시 셈한다(세션마다 새 처리기를 만든다).
public final class ParametricEQStage: DSPStage {
    public let bands: [EQBand]
    /// prepare 뒤: 이 레이트에서 실제로 쓰는 대역의 계수
    public private(set) var coefficients: [BiquadCoefficients] = []
    /// 이 레이트에서 건너뛴 대역(나이퀴스트 이상 등)
    public private(set) var notes: [String] = []
    private var coef: UnsafeMutablePointer<BiquadCoefficients>?
    private var state: UnsafeMutablePointer<Double>?   // 대역 × 채널 × 2 (z1, z2)
    private var nBands = 0
    private var nCh = 0

    public init(bands: [EQBand]) { self.bands = bands.filter(\.enabled) }
    deinit {
        coef?.deallocate()
        state?.deallocate()
    }

    public var label: String { "Parametric EQ" }

    public func prepare(sampleRate: Double, channels: Int) {
        coef?.deallocate()
        state?.deallocate()
        var cs: [BiquadCoefficients] = []
        notes = []
        for b in bands {
            if b.freqHz >= sampleRate * 0.4999 {
                notes.append("EQ \(Self.bandLabel(b)): \(rateLabel(sampleRate)) 의 나이퀴스트 이상이라 건너뜀")
                continue
            }
            cs.append(.rbj(b.type, freq: b.freqHz, gainDb: b.gainDb, q: b.q, sampleRate: sampleRate))
        }
        coefficients = cs
        nBands = cs.count
        nCh = channels
        let c = UnsafeMutablePointer<BiquadCoefficients>.allocate(capacity: max(1, cs.count))
        for (i, x) in cs.enumerated() { (c + i).initialize(to: x) }
        coef = c
        let n = max(1, cs.count * channels * 2)
        let s = UnsafeMutablePointer<Double>.allocate(capacity: n)
        s.initialize(repeating: 0, count: n)
        state = s
    }

    public func process(_ x: UnsafeMutablePointer<Double>, frames: Int, channels: Int) {
        guard let coef, let state, channels == nCh else { return }
        for b in 0..<nBands {
            let k = coef[b]
            for ch in 0..<channels {
                let z = state + (b * channels + ch) * 2
                var z1 = z[0], z2 = z[1]
                var i = ch
                for _ in 0..<frames {
                    let xin = x[i]
                    let y = k.b0 * xin + z1
                    z1 = k.b1 * xin - k.a1 * y + z2
                    z2 = k.b2 * xin - k.a2 * y
                    x[i] = y
                    i += channels
                }
                z[0] = z1
                z[1] = z2
            }
        }
    }

    static func bandLabel(_ b: EQBand) -> String {
        let f = b.freqHz >= 1000 ? String(format: "%gkHz", b.freqHz / 1000) : String(format: "%gHz", b.freqHz)
        return b.type.usesGain ? "\(b.type.rawValue) \(f) \(dbLabel(b.gainDb))" : "\(b.type.rawValue) \(f)"
    }
}

// MARK: - Crossfeed (Bauer, bs2b)

/// Bauer 스테레오→바이노럴 크로스피드(bs2b 방식).
///
/// 공식 출처: Boris Mikhaylov 의 libbs2b(«Bauer stereophonic-to-binaural DSP», MIT 허가),
/// src/bs2b.c 의 init()·cross_feed_d() 와 src/bs2b.h 의 프리셋 정의 — 2026-12-16 GitHub 사본
/// (github.com/alexmarsev/libbs2b)과 대조해 옮겼다.
///   feed = 피드 레벨(dB), Fc_lo = 차단 주파수(Hz)
///   GB_lo = −feed·5/6 − 3,  GB_hi = feed/6 − 3                (dB)
///   G_lo = 10^(GB_lo/20),   G_hi = 1 − 10^(GB_hi/20)
///   Fc_hi = Fc_lo · 2^((GB_lo − 20·log10(G_hi)) / 12)
///   저역 통과(건너 채널):  lo[n] = a0_lo·x[n] + b1_lo·lo[n−1],  x = e^(−2π Fc_lo/Fs), a0_lo = G_lo(1−x), b1_lo = x
///   고역 올림(제 채널):    hi[n] = a0_hi·x[n] + a1_hi·x[n−1] + b1_hi·hi[n−1],
///                         x = e^(−2π Fc_hi/Fs), a0_hi = 1 − G_hi(1−x), a1_hi = −x, b1_hi = x
///   L' = (hi_L + lo_R)·gain,  R' = (hi_R + lo_L)·gain,  gain = 1/(1 − G_hi + G_lo)
/// 이 꼴이면 직류에서 모노(L=R) 이득이 정확히 1(0dB)이고, 건너 채널/제 채널 비가 −feed dB 다.
/// bs2b 의 출력 클립 단계는 옮기지 않았다(클립은 처리기 출력 단에서 세고 자른다).
public final class BauerCrossfeedStage: DSPStage {
    public struct Coefficients: Sendable, Equatable {
        public var a0Lo: Double, b1Lo: Double, a0Hi: Double, a1Hi: Double, b1Hi: Double, gain: Double
        public var fcHi: Double, gLo: Double, gHi: Double
    }

    public let cutoffHz: Double
    public let feedDb: Double
    public let presetLabel: String
    public private(set) var coefficients: Coefficients?
    private var lo0 = 0.0, lo1 = 0.0, hi0 = 0.0, hi1 = 0.0, as0 = 0.0, as1 = 0.0
    private var active = false

    public init(cutoffHz: Double, feedDb: Double, presetLabel: String) {
        self.cutoffHz = cutoffHz
        self.feedDb = feedDb
        self.presetLabel = presetLabel
    }

    public var label: String { "Crossfeed \(presetLabel)" }

    public static func coefficients(cutoffHz fcLo: Double, feedDb level: Double, sampleRate fs: Double) -> Coefficients {
        let gbLo = level * -5.0 / 6.0 - 3.0
        let gbHi = level / 6.0 - 3.0
        let gLo = pow(10.0, gbLo / 20.0)
        let gHi = 1.0 - pow(10.0, gbHi / 20.0)
        let fcHi = fcLo * pow(2.0, (gbLo - 20.0 * log10(gHi)) / 12.0)
        var x = exp(-2.0 * Double.pi * fcLo / fs)
        let b1Lo = x
        let a0Lo = gLo * (1.0 - x)
        x = exp(-2.0 * Double.pi * fcHi / fs)
        let b1Hi = x
        let a0Hi = 1.0 - gHi * (1.0 - x)
        let a1Hi = -x
        let gain = 1.0 / (1.0 - gHi + gLo)
        return Coefficients(a0Lo: a0Lo, b1Lo: b1Lo, a0Hi: a0Hi, a1Hi: a1Hi, b1Hi: b1Hi, gain: gain, fcHi: fcHi, gLo: gLo, gHi: gHi)
    }

    /// 해석해: 제 채널 경로 H_d(e^{jω}) 와 건너 채널 경로 H_c(e^{jω}) (gain 포함), 복소수 (실수부, 허수부)
    public static func response(_ k: Coefficients, at f: Double, sampleRate fs: Double) -> (direct: (Double, Double), cross: (Double, Double)) {
        let w = 2.0 * Double.pi * f / fs
        let c = cos(w), s = -sin(w)            // z⁻¹ = c + j s
        func div(_ a: (Double, Double), _ b: (Double, Double)) -> (Double, Double) {
            let d = b.0 * b.0 + b.1 * b.1
            return ((a.0 * b.0 + a.1 * b.1) / d, (a.1 * b.0 - a.0 * b.1) / d)
        }
        // H_d = gain·(a0_hi + a1_hi z⁻¹)/(1 − b1_hi z⁻¹),  H_c = gain·a0_lo/(1 − b1_lo z⁻¹)
        let hd = div((k.gain * (k.a0Hi + k.a1Hi * c), k.gain * k.a1Hi * s), (1 - k.b1Hi * c, -k.b1Hi * s))
        let hc = div((k.gain * k.a0Lo, 0), (1 - k.b1Lo * c, -k.b1Lo * s))
        return (hd, hc)
    }

    public func prepare(sampleRate: Double, channels: Int) {
        coefficients = Self.coefficients(cutoffHz: cutoffHz, feedDb: feedDb, sampleRate: sampleRate)
        lo0 = 0; lo1 = 0; hi0 = 0; hi1 = 0; as0 = 0; as1 = 0
        active = channels == 2
    }

    public func process(_ x: UnsafeMutablePointer<Double>, frames: Int, channels: Int) {
        guard active, channels == 2, let k = coefficients else { return }
        var i = 0
        for _ in 0..<frames {
            let l = x[i], r = x[i + 1]
            lo0 = k.a0Lo * l + k.b1Lo * lo0
            lo1 = k.a0Lo * r + k.b1Lo * lo1
            hi0 = k.a0Hi * l + k.a1Hi * as0 + k.b1Hi * hi0
            hi1 = k.a0Hi * r + k.a1Hi * as1 + k.b1Hi * hi1
            as0 = l
            as1 = r
            x[i] = (hi0 + lo1) * k.gain
            x[i + 1] = (hi1 + lo0) * k.gain
            i += 2
        }
    }
}

// MARK: - Headroom

/// 고정 감쇠. 클립(0dBFS 초과) 수는 처리기 출력 단이 센다.
public final class HeadroomStage: DSPStage {
    public let db: Double
    public let gain: Double
    public init(db: Double) {
        self.db = db
        gain = pow(10.0, db / 20.0)
    }
    public var label: String { "Headroom \(dbLabel(db))" }
    public func prepare(sampleRate: Double, channels: Int) {}
    public func process(_ x: UnsafeMutablePointer<Double>, frames: Int, channels: Int) {
        let g = gain
        for i in 0..<(frames * channels) { x[i] *= g }
    }
}

/// 시험용 단순 이득 단. 기본 체인에는 들어가지 않는다.
public final class GainStage: DSPStage {
    public let gain: Double
    public init(gain: Double) { self.gain = gain }
    public var label: String { String(format: "gain %.3f", gain) }
    public func prepare(sampleRate: Double, channels: Int) {}
    public func process(_ x: UnsafeMutablePointer<Double>, frames: Int, channels: Int) {
        for i in 0..<(frames * channels) { x[i] *= gain }
    }
}

// MARK: - 처리기(단계들 + 출력 단)

/// Double → n비트 정수(왼쪽 정렬 Int32). 처리기와 렌더러가 같이 쓴다.
/// dither 면 TPDF(삼각 분포, 진폭 ±1 LSB: 독립 균등 [0,1) 두 개의 차)를 더한 뒤 가장 가까운 정수로,
/// 아니면 그냥 가장 가까운 정수로(짝수 쪽). 범위를 넘으면 자르고, |y| > 1.0(0dBFS 초과)이면 clipped 를 1 늘린다.
public struct Quantizer: Sendable {
    public let bits: Int
    private let scale: Double
    private let maxQ: Double
    private let minQ: Double
    private let shift: Int64
    private var rng: UInt64

    public init(bits: Int, seed: UInt64 = 0x9E37_79B9_7F4A_7C15) {
        precondition(bits >= 8 && bits <= 32)
        self.bits = bits
        scale = Double(sign: .plus, exponent: bits - 1, significand: 1)
        maxQ = scale - 1
        minQ = -scale
        shift = Int64(32 - bits)
        rng = seed == 0 ? 1 : seed
    }

    @inline(__always)
    private mutating func uniform() -> Double {
        // xorshift64* — 실시간 스레드용(할당·잠금 없음). 음향 디더용이지 암호용이 아니다.
        rng ^= rng >> 12
        rng ^= rng << 25
        rng ^= rng >> 27
        return Double((rng &* 2_685_821_657_736_338_717) >> 11) * 0x1.0p-53
    }

    /// n비트 정수 값(왼쪽 정렬 전)
    @inline(__always)
    public mutating func level(_ y: Double, dither: Bool, clipped: inout Int) -> Int64 {
        if y > 1.0 || y < -1.0 { clipped += 1 }
        var v = y * scale
        if dither { v += uniform() - uniform() }
        v = v.rounded(.toNearestOrEven)
        if v > maxQ { v = maxQ }
        if v < minQ { v = minQ }
        return Int64(v)
    }

    /// 왼쪽 정렬 Int32
    @inline(__always)
    public mutating func quantize(_ y: Double, dither: Bool, clipped: inout Int) -> Int32 {
        Int32(truncatingIfNeeded: level(y, dither: dither, clipped: &clipped) << shift)
    }
}

/// 한 세션(레이트·채널·출력 비트)에 맞춰 만든 처리 묶음. IOProc 한 스레드만 process 를 부른다.
///
/// 렌더러는 단계들만(processStagesOnly) 부르고, 교차 페이드·페이드·양자화는 렌더러가 한다.
/// process(Int32) 는 단계 + 양자화를 한 번에 하는 길(시험·단독 사용).
public final class DSPProcessor: @unchecked Sendable {
    public let stages: [any DSPStage]
    public let labels: [String]
    public let sampleRate: Double
    public let channels: Int
    public let outputBits: Int
    public let dither: Bool
    public let notes: [String]
    let counters: EngineCounters?
    private let capacityFrames: Int
    private let buf: UnsafeMutablePointer<Double>
    private var quantizer: Quantizer

    public init(stages: [any DSPStage], sampleRate: Double, channels: Int, outputBits: Int, dither: Bool,
                counters: EngineCounters? = nil, maxFrames: Int = 4096, seed: UInt64 = 0x9E37_79B9_7F4A_7C15) {
        precondition(outputBits >= 8 && outputBits <= 32)
        self.stages = stages
        self.sampleRate = sampleRate
        self.channels = channels
        self.outputBits = outputBits
        self.dither = dither
        self.counters = counters
        capacityFrames = maxFrames
        buf = .allocate(capacity: maxFrames * channels)
        quantizer = Quantizer(bits: outputBits, seed: seed)
        var notes: [String] = []
        for s in stages {
            s.prepare(sampleRate: sampleRate, channels: channels)
            if let eq = s as? ParametricEQStage { notes += eq.notes }
        }
        if channels != 2, stages.contains(where: { $0 is BauerCrossfeedStage }) {
            notes.append("크로스피드는 2채널에만 — \(channels)채널 원본이라 건너뜀")
        }
        self.notes = notes
        labels = stages.filter { !($0 is BauerCrossfeedStage) || channels == 2 }.map(\.label)
        hasState = stages.contains { $0 is ParametricEQStage || ($0 is BauerCrossfeedStage && channels == 2) }
    }

    /// 필터 상태가 있는 단계(EQ·크로스피드)가 있나 — 있으면 교체 때 먼저 소리 없이 돌려 상태를 데운다
    public let hasState: Bool

    deinit { buf.deallocate() }


    /// 설정에서 처리기를 만든다. 켜진 블록이 하나도 없으면 nil(= 비트 그대로 경로).
    public static func make(settings: DSPSettings, sampleRate: Double, channels: Int, outputBits: Int,
                            counters: EngineCounters? = nil) -> DSPProcessor? {
        let stages = settings.makeStages()
        guard !stages.isEmpty else { return nil }
        return DSPProcessor(stages: stages, sampleRate: sampleRate, channels: channels, outputBits: outputBits,
                            dither: settings.dither, counters: counters)
    }

    /// 왼쪽 정렬 Int32 샘플을 제자리에서 처리한다(채널 교차, frames 프레임).
    public func process(_ io: UnsafeMutablePointer<Int32>, frames: Int) {
        var done = 0
        var clipped = 0
        while done < frames {
            let n = min(capacityFrames, frames - done)
            let p = io + done * channels
            let count = n * channels
            for i in 0..<count { buf[i] = Double(p[i]) * 0x1.0p-31 }
            for s in stages { s.process(buf, frames: n, channels: channels) }
            for i in 0..<count { p[i] = quantizer.quantize(buf[i], dither: dither, clipped: &clipped) }
            done += n
        }
        if clipped > 0, let c = counters { c.clippedSamples.wrappingAdd(clipped, ordering: .relaxed) }
    }

    /// 단계들만(양자화 없이) Double 로 처리한다. 렌더러가 부른다.
    public func processStagesOnly(_ x: UnsafeMutablePointer<Double>, frames: Int) {
        var done = 0
        while done < frames {
            let n = min(capacityFrames, frames - done)
            for s in stages { s.process(x + done * channels, frames: n, channels: channels) }
            done += n
        }
    }
}

// MARK: - 실시간 교체 자리

/// IOProc 가 쓰는 처리기를 잠금 없이 넘겨주는 자리(소유권을 넘긴다).
///
/// 제어 쪽: publish(p) 가 자리에 새 요청을 놓는다(p 를 붙잡은 채). 자리에 아직 IOProc 가 가져가지 않은 옛 요청이 있으면
///   exchange 로 꺼낸 쪽이 제어 쪽이므로 곧바로 놓는다.
/// IOProc: take() 가 exchange(0) 으로 요청을 가져간다 — 가져간 처리기는 IOProc 소유가 된다. 다 쓴 처리기는 discard() 로
///   «버릴 것» 줄(생산자 IOProc 1·소비자 제어 1, 잠금 없음)에 넣고, 제어 쪽이 drain() 에서 놓는다.
/// 원자 교환이라 한 요청을 양쪽이 함께 갖는 일이 없다. IOProc 는 해제(free)를 하지 않는다.
final class DSPSlot: @unchecked Sendable {
    enum Request {
        case passthrough
        case processor(Unmanaged<DSPProcessor>)
    }

    private let requested = Atomic<Int>(0)   // 0 없음, 1 «처리 없음» 요청, 그 밖은 처리기 포인터
    private let gHead = Atomic<Int>(0)
    private let gTail = Atomic<Int>(0)
    private let gCap = 64
    private let gBuf: UnsafeMutablePointer<Int>
    /// 마지막으로 놓은 요청이 처리기였나(제어 쪽 기록)
    private(set) var lastPublishedActive = false

    init() {
        gBuf = .allocate(capacity: gCap)
        gBuf.initialize(repeating: 0, count: gCap)
    }

    deinit {
        drain()
        let b = requested.exchange(0, ordering: .sequentiallyConsistent)
        if b > 1, let raw = UnsafeRawPointer(bitPattern: b) { Unmanaged<DSPProcessor>.fromOpaque(raw).release() }
        gBuf.deallocate()
    }

    /// 제어 쪽 전용
    func publish(_ p: DSPProcessor?) {
        drain()
        let bits = p.map { Int(bitPattern: Unmanaged.passRetained($0).toOpaque()) } ?? 1
        let old = requested.exchange(bits, ordering: .sequentiallyConsistent)
        if old > 1, let raw = UnsafeRawPointer(bitPattern: old) { Unmanaged<DSPProcessor>.fromOpaque(raw).release() }
        lastPublishedActive = p != nil
    }

    /// 제어 쪽 전용: IOProc 가 버린 처리기를 놓는다.
    @discardableResult
    func drain() -> Int {
        var n = 0
        while true {
            let h = gHead.load(ordering: .relaxed)
            let t = gTail.load(ordering: .acquiring)
            if h == t { return n }
            let b = gBuf[h % gCap]
            gHead.store(h + 1, ordering: .releasing)
            if b > 1, let raw = UnsafeRawPointer(bitPattern: b) { Unmanaged<DSPProcessor>.fromOpaque(raw).release() }
            n += 1
        }
    }

    /// IOProc 전용: 새 요청을 가져간다(없으면 nil).
    @inline(__always)
    func take() -> Request? {
        guard requested.load(ordering: .relaxed) != 0 else { return nil }
        let b = requested.exchange(0, ordering: .sequentiallyConsistent)
        if b == 0 { return nil }
        if b == 1 { return .passthrough }
        guard let raw = UnsafeRawPointer(bitPattern: b) else { return nil }
        return .processor(Unmanaged<DSPProcessor>.fromOpaque(raw))
    }

    /// IOProc 전용: 다 쓴 처리기를 «버릴 것» 줄에 넣는다. 줄이 가득하면 false(부른 쪽이 붙잡아 둔다).
    @inline(__always)
    func discard(_ u: Unmanaged<DSPProcessor>) -> Bool {
        let t = gTail.load(ordering: .relaxed)
        let h = gHead.load(ordering: .acquiring)
        guard t - h < gCap else { return false }
        gBuf[t % gCap] = Int(bitPattern: u.toOpaque())
        gTail.store(t + 1, ordering: .releasing)
        return true
    }
}
