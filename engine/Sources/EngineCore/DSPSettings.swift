import Foundation

/// EQ 대역 하나
public struct EQBand: Codable, Equatable, Sendable {
    public var type: EQFilterType
    public var freqHz: Double
    /// peak·셸프만 쓴다
    public var gainDb: Double
    public var q: Double
    public var enabled: Bool

    public init(type: EQFilterType, freqHz: Double, gainDb: Double = 0, q: Double = 1 / 2.0.squareRoot(), enabled: Bool = true) {
        self.type = type
        self.freqHz = freqHz
        self.gainDb = gainDb
        self.q = q
        self.enabled = enabled
    }

    enum CodingKeys: String, CodingKey { case type, freqHz, gainDb, q, enabled }
    public init(from d: Decoder) throws {
        let c = try d.container(keyedBy: CodingKeys.self)
        type = try c.decode(EQFilterType.self, forKey: .type)
        freqHz = try c.decode(Double.self, forKey: .freqHz)
        gainDb = try c.decodeIfPresent(Double.self, forKey: .gainDb) ?? 0
        q = try c.decodeIfPresent(Double.self, forKey: .q) ?? 1 / 2.0.squareRoot()
        enabled = try c.decodeIfPresent(Bool.self, forKey: .enabled) ?? true
    }
}

public struct EQSettings: Codable, Equatable, Sendable {
    public var enabled = false
    public var bands: [EQBand] = []
    public init(enabled: Bool = false, bands: [EQBand] = []) {
        self.enabled = enabled
        self.bands = bands
    }
    enum CodingKeys: String, CodingKey { case enabled, bands }
    public init(from d: Decoder) throws {
        let c = try d.container(keyedBy: CodingKeys.self)
        enabled = try c.decodeIfPresent(Bool.self, forKey: .enabled) ?? false
        bands = try c.decodeIfPresent([EQBand].self, forKey: .bands) ?? []
    }
    /// 실제로 소리를 바꾸는가
    public var active: Bool { enabled && bands.contains(where: \.enabled) }
}

/// bs2b 프리셋. 값은 libbs2b src/bs2b.h 의 BS2B_DEFAULT_CLEVEL·BS2B_CMOY_CLEVEL·BS2B_JMEIER_CLEVEL
/// (차단 주파수 Hz, 피드 레벨 0.1dB 단위)를 옮긴 것: 700Hz/4.5dB, 700Hz/6.0dB, 650Hz/9.5dB.
public enum CrossfeedPreset: String, Codable, Sendable, CaseIterable {
    case `default`
    case chuMoy = "chu_moy"
    case janMeier = "jan_meier"
    case custom

    public var values: (cutoffHz: Double, feedDb: Double)? {
        switch self {
        case .default: return (700, 4.5)
        case .chuMoy: return (700, 6.0)
        case .janMeier: return (650, 9.5)
        case .custom: return nil
        }
    }

    public var displayName: String {
        switch self {
        case .default: return "기본"
        case .chuMoy: return "Chu Moy"
        case .janMeier: return "Jan Meier"
        case .custom: return "직접"
        }
    }
}

public struct CrossfeedSettings: Codable, Equatable, Sendable {
    public var enabled = false
    public var preset: CrossfeedPreset = .default
    /// preset 이 custom 일 때만 쓴다(다른 프리셋이면 프리셋 값으로 바뀐다)
    public var cutoffHz: Double = 700
    public var feedDb: Double = 4.5
    public init(enabled: Bool = false, preset: CrossfeedPreset = .default, cutoffHz: Double = 700, feedDb: Double = 4.5) {
        self.enabled = enabled
        self.preset = preset
        self.cutoffHz = cutoffHz
        self.feedDb = feedDb
    }
    enum CodingKeys: String, CodingKey { case enabled, preset, cutoffHz, feedDb }
    public init(from d: Decoder) throws {
        let c = try d.container(keyedBy: CodingKeys.self)
        enabled = try c.decodeIfPresent(Bool.self, forKey: .enabled) ?? false
        let cut = try c.decodeIfPresent(Double.self, forKey: .cutoffHz)
        let feed = try c.decodeIfPresent(Double.self, forKey: .feedDb)
        // 값만 주고 프리셋을 안 주면 «직접»
        preset = try c.decodeIfPresent(CrossfeedPreset.self, forKey: .preset) ?? ((cut != nil || feed != nil) ? .custom : .default)
        cutoffHz = cut ?? 700
        feedDb = feed ?? 4.5
    }
    /// 프리셋을 적용한 실제 값
    public var effective: (cutoffHz: Double, feedDb: Double) { preset.values ?? (cutoffHz, feedDb) }
    public var label: String {
        let e = effective
        let v = "\(String(format: "%g", e.cutoffHz))Hz·\(String(format: "%g", e.feedDb))dB"
        return preset == .custom ? v : "\(preset.displayName)(\(v))"
    }
}

public struct HeadroomSettings: Codable, Equatable, Sendable {
    public var enabled = false
    /// 감쇠(dB, 0 이하)
    public var db: Double = 0
    public init(enabled: Bool = false, db: Double = 0) {
        self.enabled = enabled
        self.db = db
    }
    enum CodingKeys: String, CodingKey { case enabled, db }
    public init(from d: Decoder) throws {
        let c = try d.container(keyedBy: CodingKeys.self)
        enabled = try c.decodeIfPresent(Bool.self, forKey: .enabled) ?? false
        db = try c.decodeIfPresent(Double.self, forKey: .db) ?? 0
    }
    public var active: Bool { enabled && db < 0 }
}

/// 소리 처리 전체 설정. 기본값은 모두 꺼짐(= 비트 그대로). dither 는 «처리가 켜졌을 때 출력 단에서 TPDF 디더를 쓸지».
public struct DSPSettings: Codable, Equatable, Sendable {
    public var eq = EQSettings()
    public var crossfeed = CrossfeedSettings()
    public var headroom = HeadroomSettings()
    public var dither = true

    public init(eq: EQSettings = EQSettings(), crossfeed: CrossfeedSettings = CrossfeedSettings(),
                headroom: HeadroomSettings = HeadroomSettings(), dither: Bool = true) {
        self.eq = eq
        self.crossfeed = crossfeed
        self.headroom = headroom
        self.dither = dither
    }

    enum CodingKeys: String, CodingKey { case eq, crossfeed, headroom, dither }
    public init(from d: Decoder) throws {
        let c = try d.container(keyedBy: CodingKeys.self)
        eq = try c.decodeIfPresent(EQSettings.self, forKey: .eq) ?? EQSettings()
        crossfeed = try c.decodeIfPresent(CrossfeedSettings.self, forKey: .crossfeed) ?? CrossfeedSettings()
        headroom = try c.decodeIfPresent(HeadroomSettings.self, forKey: .headroom) ?? HeadroomSettings()
        dither = try c.decodeIfPresent(Bool.self, forKey: .dither) ?? true
    }

    /// 소리를 바꾸는 블록이 하나라도 켜져 있나
    public var anyActive: Bool { eq.active || crossfeed.enabled || headroom.active }

    /// 처리 차례: EQ → 크로스피드 → 헤드룸. (모두 Double 선형 연산이라 차례가 클립에 영향을 주지 않는다.
    /// 클립은 맨 끝 출력 단에서만 센다.)
    func makeStages() -> [any DSPStage] {
        var s: [any DSPStage] = []
        if eq.active { s.append(ParametricEQStage(bands: eq.bands)) }
        if crossfeed.enabled {
            let e = crossfeed.effective
            s.append(BauerCrossfeedStage(cutoffHz: e.cutoffHz, feedDb: e.feedDb, presetLabel: crossfeed.label))
        }
        if headroom.active { s.append(HeadroomStage(db: headroom.db)) }
        return s
    }

    /// 켜진 블록 이름(status 의 dsp, «소리 처리 켜짐: …»). channels 를 주면 그 채널 수에서 실제로 도는 것만.
    public func activeLabels(channels: Int? = nil) -> [String] {
        var l: [String] = []
        if eq.active { l.append("Parametric EQ") }
        if crossfeed.enabled && (channels == nil || channels == 2) { l.append("Crossfeed \(crossfeed.label)") }
        if headroom.active { l.append("Headroom \(dbLabel(headroom.db))") }
        return l
    }

    /// 값의 범위를 따진다. 틀린 것이 있으면 모두 모아 오류로.
    public func validate() throws {
        var e: [String] = []
        for (i, b) in eq.bands.enumerated() {
            if !(b.freqHz.isFinite && b.freqHz > 0 && b.freqHz <= 200_000) { e.append("eq.bands[\(i)].freq_hz 는 0 보다 크고 200000 이하(받은 값 \(b.freqHz))") }
            if !(b.q.isFinite && b.q > 0 && b.q <= 100) { e.append("eq.bands[\(i)].q 는 0 보다 크고 100 이하(받은 값 \(b.q))") }
            if !(b.gainDb.isFinite && abs(b.gainDb) <= 30) { e.append("eq.bands[\(i)].gain_db 는 −30…30(받은 값 \(b.gainDb))") }
        }
        let cf = crossfeed.effective
        // bs2b 의 허용 범위(BS2B_MINFCUT…MAXFCUT, MINFEED…MAXFEED)
        if !(cf.cutoffHz >= 300 && cf.cutoffHz <= 2000) { e.append("crossfeed.cutoff_hz 는 300…2000(받은 값 \(cf.cutoffHz))") }
        if !(cf.feedDb >= 1 && cf.feedDb <= 15) { e.append("crossfeed.feed_db 는 1…15(받은 값 \(cf.feedDb))") }
        if !(headroom.db.isFinite && headroom.db <= 0 && headroom.db >= -60) { e.append("headroom.db 는 −60…0(감쇠만, 받은 값 \(headroom.db))") }
        if !e.isEmpty { throw EngineError("소리 처리 설정 오류: " + e.joined(separator: "; ")) }
    }

    /// 제어 명령의 JSON(사전)에서 읽는다. 모르는 키가 있으면 거절한다(오타가 조용히 무시되지 않게).
    public static func parse(_ obj: Any) throws -> DSPSettings {
        guard let top = obj as? [String: Any] else { throw EngineError("dsp 는 JSON 객체여야 함") }
        var unknown: [String] = []
        func check(_ d: Any?, _ allowed: Set<String>, _ path: String) {
            guard let d = d as? [String: Any] else { return }
            for k in d.keys where !allowed.contains(k) { unknown.append(path.isEmpty ? k : "\(path).\(k)") }
        }
        check(top, ["eq", "crossfeed", "headroom", "dither"], "")
        check(top["eq"], ["enabled", "bands"], "eq")
        if let bands = (top["eq"] as? [String: Any])?["bands"] as? [Any] {
            for (i, b) in bands.enumerated() { check(b, ["type", "freq_hz", "gain_db", "q", "enabled"], "eq.bands[\(i)]") }
        }
        check(top["crossfeed"], ["enabled", "preset", "cutoff_hz", "feed_db"], "crossfeed")
        check(top["headroom"], ["enabled", "db"], "headroom")
        if !unknown.isEmpty { throw EngineError("소리 처리 설정에 모르는 키: \(unknown.sorted().joined(separator: ", "))") }
        let data = try JSONSerialization.data(withJSONObject: top)
        let dec = JSONDecoder()
        dec.keyDecodingStrategy = .convertFromSnakeCase
        let s: DSPSettings
        do { s = try dec.decode(DSPSettings.self, from: data) } catch {
            throw EngineError("소리 처리 설정을 읽지 못함: \(Self.describe(error))")
        }
        try s.validate()
        return s
    }

    private static func describe(_ e: Error) -> String {
        switch e as? DecodingError {
        case let .typeMismatch(_, c), let .valueNotFound(_, c):
            return "\(c.codingPath.map(\.stringValue).joined(separator: ".")): 꼴이 맞지 않음"
        case let .keyNotFound(k, c):
            return "\((c.codingPath + [k]).map(\.stringValue).joined(separator: ".")) 가 필요함"
        case let .dataCorrupted(c):
            return "\(c.codingPath.map(\.stringValue).joined(separator: ".")): \(c.debugDescription)"
        default:
            return "\(e)"
        }
    }
}

// MARK: - 주파수 응답(화면 그래프용)

public struct DSPResponse: Codable, Sendable {
    public var sampleRate: Double
    public var freqs: [Double]
    /// EQ + 헤드룸(제 채널 경로, 크로스피드 제외)
    public var db: [Double]
    public var eqDb: [Double]
    public var headroomDb: Double
    /// 크로스피드가 켜졌을 때: 제 채널 경로·건너 채널 경로(dB)
    public var crossfeedDirectDb: [Double]?
    public var crossfeedCrossDb: [Double]?
    /// EQ 응답의 최대 이득(dB, 20Hz…20kHz 와 대역 중심 주파수에서 셈)
    public var maxEqGainDb: Double
    /// 자동 헤드룸 제안값(dB, 0 이하): EQ 최대 이득만큼 내린다(0.1dB 단위로 올림)
    public var suggestedHeadroomDb: Double
    public var notes: [String]
    /// per_band:true 일 때만: 대역마다의 응답(dB, 그 대역 하나만 걸었을 때)
    public var bands: [BandResponse]?
}

/// EQ 대역 하나의 응답(dsp_response per_band)
public struct BandResponse: Codable, Sendable {
    public var index: Int
    public var type: EQFilterType
    public var freqHz: Double
    public var gainDb: Double
    public var q: Double
    public var enabled: Bool
    /// 합 응답(db)에 들어갔나: EQ 와 이 대역이 켜졌고 나이퀴스트 아래
    public var active: Bool
    /// 이 레이트에서 건너뛴 까닭(나이퀴스트 이상). 없으면 키를 뺀다.
    public var skipped: String?
    /// 이 대역만의 응답(dB, freqs 와 같은 자리). 꺼진 대역도 «켰다면»의 응답을 싣는다.
    public var db: [Double]
}

public enum DSPAnalysis {
    /// 로그 간격 주파수(lo…hi, n 개)
    public static func logFrequencies(_ lo: Double = 20, _ hi: Double = 20_000, count n: Int = 200) -> [Double] {
        guard n > 1 else { return [lo] }
        let a = log10(lo), b = log10(hi)
        return (0..<n).map { pow(10, a + (b - a) * Double($0) / Double(n - 1)) }
    }

    /// 켜진 EQ 대역들의 합 응답(dB). 나이퀴스트 이상 대역은 그 레이트에서 건너뛴다(처리 경로와 같게).
    public static func eqResponseDb(_ eq: EQSettings, sampleRate fs: Double, freqs: [Double]) -> [Double] {
        guard eq.active else { return freqs.map { _ in 0 } }
        let ks = eq.bands.filter { $0.enabled && $0.freqHz < fs * 0.4999 }
            .map { BiquadCoefficients.rbj($0.type, freq: $0.freqHz, gainDb: $0.gainDb, q: $0.q, sampleRate: fs) }
        return freqs.map { f in
            guard f > 0, f < fs / 2 else { return 0 }
            var m2 = 1.0
            for k in ks { m2 *= k.magnitudeSquared(at: f, sampleRate: fs) }
            return floorDb(10 * log10(m2))
        }
    }

    static func floorDb(_ v: Double) -> Double { v.isFinite ? max(v, -300) : (v > 0 ? 300 : -300) }

    public static func maxEqGainDb(_ eq: EQSettings, sampleRate fs: Double) -> Double {
        guard eq.active else { return 0 }
        let hi = min(20_000, fs * 0.4999)
        var fs0 = logFrequencies(20, hi, count: 1024)
        fs0 += eq.bands.filter { $0.enabled && $0.freqHz < hi }.map(\.freqHz)
        return eqResponseDb(eq, sampleRate: fs, freqs: fs0).max() ?? 0
    }

    public static func suggestedHeadroomDb(_ eq: EQSettings, sampleRate fs: Double) -> Double {
        let g = maxEqGainDb(eq, sampleRate: fs)
        guard g > 0 else { return 0 }
        return -((g * 10).rounded(.up) / 10)
    }

    /// 대역마다의 응답
    public static func bandResponses(_ eq: EQSettings, sampleRate fs: Double, freqs: [Double]) -> [BandResponse] {
        eq.bands.enumerated().map { i, b in
            let over = b.freqHz >= fs * 0.4999
            var db: [Double]
            if over {
                db = freqs.map { _ in 0 }
            } else {
                let k = BiquadCoefficients.rbj(b.type, freq: b.freqHz, gainDb: b.gainDb, q: b.q, sampleRate: fs)
                db = freqs.map { f in
                    guard f > 0, f < fs / 2 else { return 0 }
                    return floorDb(10 * log10(k.magnitudeSquared(at: f, sampleRate: fs)))
                }
            }
            return BandResponse(index: i, type: b.type, freqHz: b.freqHz, gainDb: b.gainDb, q: b.q, enabled: b.enabled,
                                active: eq.enabled && b.enabled && !over,
                                skipped: over ? "\(rateLabel(fs)) 의 나이퀴스트 이상이라 건너뜀" : nil, db: db)
        }
    }

    public static func response(_ s: DSPSettings, sampleRate fs: Double, freqs: [Double], perBand: Bool = false) -> DSPResponse {
        let eqDb = eqResponseDb(s.eq, sampleRate: fs, freqs: freqs)
        let hr = s.headroom.active ? s.headroom.db : 0
        var notes: [String] = []
        for b in s.eq.bands where b.enabled && s.eq.enabled && b.freqHz >= fs * 0.4999 {
            notes.append("EQ \(ParametricEQStage.bandLabel(b)): \(rateLabel(fs)) 의 나이퀴스트 이상이라 건너뜀")
        }
        var direct: [Double]?, cross: [Double]?
        if s.crossfeed.enabled {
            let e = s.crossfeed.effective
            let k = BauerCrossfeedStage.coefficients(cutoffHz: e.cutoffHz, feedDb: e.feedDb, sampleRate: fs)
            var d: [Double] = [], c: [Double] = []
            for f in freqs {
                let r = BauerCrossfeedStage.response(k, at: f, sampleRate: fs)
                d.append(floorDb(10 * log10(r.direct.0 * r.direct.0 + r.direct.1 * r.direct.1)))
                c.append(floorDb(10 * log10(r.cross.0 * r.cross.0 + r.cross.1 * r.cross.1)))
            }
            direct = d
            cross = c
        }
        let maxG = maxEqGainDb(s.eq, sampleRate: fs)
        return DSPResponse(sampleRate: fs, freqs: freqs, db: eqDb.map { $0 + hr }, eqDb: eqDb, headroomDb: hr,
                           crossfeedDirectDb: direct, crossfeedCrossDb: cross, maxEqGainDb: maxG,
                           suggestedHeadroomDb: suggestedHeadroomDb(s.eq, sampleRate: fs), notes: notes,
                           bands: perBand ? bandResponses(s.eq, sampleRate: fs, freqs: freqs) : nil)
    }
}
