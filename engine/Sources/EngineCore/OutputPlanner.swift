import Foundation

/// 곡 하나를 장치로 보낼 계획: 장치 레이트, 리샘플 여부, 물리 형식.
public struct OutputPlan: Sendable, Equatable {
    public var deviceRate: Double
    public var resample: Bool
    public var physical: PCMFormat?
}

public enum OutputPlanner {
    /// 장치 레이트 고르기(2026-12-18 규칙 — 받지 않는 레이트는 올려 보낸다).
    /// 1) 곡 레이트를 받으면 그대로(비트 퍼펙트).
    /// 2) 못 받으면 곡 레이트 이상인 지원 레이트 가운데 가장 낮은 것(올려 보냄, 정수비는 따지지 않음).
    /// 3) 그런 것이 없으면(곡 레이트가 장치 최고 레이트보다 높음) 가장 높은 지원 레이트.
    ///    예(Px8 S2 USB: 8k~48k·96k): 88.2k → 96k, 176.4k → 96k, 192k → 96k, 64k → 96k
    /// (옛 규칙은 정수비 레이트 우선이라 88.2k → 44.1k 였다.)
    public static func chooseRate(source: Double, supported: [Double]) -> (rate: Double, exact: Bool) {
        if let r = supported.first(where: { ratesEqual($0, source) }) { return (r, true) }
        guard let highest = supported.max() else { return (source, false) }
        if let up = supported.filter({ $0 > source }).min() { return (up, false) }
        return (highest, false)
    }

    /// 물리 형식 고르기: 그 레이트를 받는 것 가운데 가장 깊은 정수 형식.
    /// preferNonMixable 이면 같은 깊이의 «믹싱불가» 변형을 먼저 고른다 — Apple 문서상 믹싱불가 형식을 고르면
    /// HAL 이 섞지 않고 IOProc 가 그 정수 형식으로 직접 쓴다(정수 모드). 믹싱 속성이 없는 장치(실기 Px8 S2 USB)는
    /// 이 길로만 믹싱을 끌 수 있다.
    /// 같은 조건이 여럿이면 지금 형식과 같은 꼴을 먼저, 아니면 목록 앞의 것. 정수 형식이 없으면 가장 깊은 부동소수.
    public static func choosePhysical(rate: Double, channels: Int, options: [PhysicalFormatOption],
                                      current: PCMFormat? = nil, preferNonMixable: Bool = true) -> PCMFormat? {
        let cands = options.filter { $0.format.isLinearPCM && $0.accepts(rate: rate) && $0.format.channels == channels }
        func pick(_ xs: [PhysicalFormatOption]) -> PCMFormat? {
            guard let maxBits = xs.map(\.format.bitsPerChannel).max() else { return nil }
            var top = xs.filter { $0.format.bitsPerChannel == maxBits }
            let nm = top.filter { $0.format.isNonMixable == preferNonMixable }
            if !nm.isEmpty { top = nm }
            if let cur = current, let same = top.first(where: { $0.format.sameLayout(as: cur) }) {
                return same.format.withRate(rate)
            }
            return top.first?.format.withRate(rate)
        }
        let ints = cands.filter { $0.format.isSignedInteger && !$0.format.isFloat && !$0.format.isBigEndian
                                  && SampleEncoding($0.format) != nil }
        if let f = pick(ints) { return f }
        return pick(cands.filter { $0.format.isFloat })
    }

    public static func plan(source: SourceFormat, caps: DeviceCapabilities, currentPhysical: PCMFormat? = nil,
                            preferNonMixable: Bool = true) throws -> OutputPlan {
        if source.channels > caps.streamChannels {
            throw EngineError("지원 안 함: \(source.channels)채널 원본, 장치 스트림은 \(caps.streamChannels)채널 — \(URL(fileURLWithPath: source.path).lastPathComponent)")
        }
        let (rate, exact) = chooseRate(source: source.sampleRate, supported: caps.nominalRates)
        let phys = choosePhysical(rate: rate, channels: caps.streamChannels, options: caps.physicalFormats,
                                  current: currentPhysical, preferNonMixable: preferNonMixable)
        return OutputPlan(deviceRate: rate, resample: !exact, physical: phys)
    }
}

/// 비트 퍼펙트 판정. «원본 정수 샘플이 장치까지 값 그대로 가는가»를 엔진이 아는 범위에서 따진다.
public enum BitPerfect {
    public static func reasons(source: SourceFormat, outputRate: Double, resampled: Bool,
                               deviceRate: Double?, physical: PCMFormat?, encoding: SampleEncoding,
                               dspNames: [String], exclusive: Bool, trackGainDb: Double = 0) -> [String] {
        var r: [String] = []
        if resampled {
            r.append("비트 퍼펙트 아님: 장치가 \(rateLabel(source.sampleRate)) 를 받지 않음 → \(rateLabel(outputRate)) 로 리샘플")
        }
        if let d = deviceRate, !ratesEqual(d, outputRate) {
            r.append("장치 레이트 «\(rateLabel(d))»: 보내는 레이트 «\(rateLabel(outputRate))» 와 다름(HAL 이 레이트 변환)")
        }
        if !dspNames.isEmpty {
            r.append("소리 처리 켜짐: \(dspNames.joined(separator: ", "))")
        }
        if trackGainDb != 0 {
            r.append("음량 맞추기 \(dbLabel(trackGainDb))")
        }
        if encoding.exactBits < source.bitsPerSample {
            r.append("IOProc 형식 «\(encoding.label)»: \(encoding.exactBits)비트까지만 정확, 원본은 \(source.bitsPerSample)비트")
        }
        if let p = physical {
            if !p.isLinearPCM {
                r.append("장치 물리 형식이 선형 PCM 이 아님('\(p.formatID)')")
            } else if p.exactIntegerBits < source.bitsPerSample {
                r.append("장치 물리 형식 «\(p.label)»: 원본 \(source.bitsPerSample)비트를 다 싣지 못함")
            }
        } else {
            r.append("장치 물리 형식을 알 수 없음")
        }
        if !exclusive {
            r.append("hog(독점)를 얻지 못함: 다른 앱 소리가 섞이면 값이 바뀜")
        }
        return r
    }
}
