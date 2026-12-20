import Foundation
import CoreAudio

/// 장치가 IO 세션(시작~멈춤) 동안 받은 바이트.
public struct CapturedSegment: Sendable {
    public var sampleRate: Double
    public var virtualFormat: PCMFormat
    public var physicalFormat: PCMFormat
    /// 가상 형식 바이트(장치 채널 교차). 앞쪽 무음과 끝 무음은 빼고, 음원 사이에 끼어든 무음은 그대로 담는다.
    public var bytes = Data()
    public var audioFrames = 0
    public var leadingSilenceFrames = 0
    /// 음원 사이에 끼어든 무음(틈) 프레임
    public var gapFrames = 0
    public var trailingSilenceFrames = 0
    public var callbacks = 0
    /// 렌더러가 음원 뒤 칸을 0 으로 채우지 않은 적이 있으면 true(있어서는 안 됨)
    public var nonZeroFill = false
}

/// 가짜 장치의 물리 형식 후보 하나
public struct FakePhysical: Sendable, Equatable {
    public var encoding: SampleEncoding
    public var rates: [Double]
    /// 믹싱불가(kAudioFormatFlagIsNonMixable) 형식 — 고르면 IOProc 가 이 정수 형식으로 직접 쓴다(정수 모드)
    public var nonMixable: Bool
    public init(_ encoding: SampleEncoding, rates: [Double], nonMixable: Bool = false) {
        self.encoding = encoding
        self.rates = rates
        self.nonMixable = nonMixable
    }
}

/// 실제 장치를 열지 않는 가짜 장치. 시험과 `verify` 가 쓴다.
///
/// IO 스레드가 진짜 HAL 처럼 렌더러의 render() 를 되풀이해 부르고, 장치 버퍼에 쓰인 바이트를 붙잡는다.
/// 속도: `.offline` 은 렌더러가 채울 수 있을 때마다 바로(실시간 아님, 언더런 없음),
///       `.realtime` 은 버퍼 길이만큼 실제 시간을 기다린다.
///
/// HAL 흉내(실기에서 확인한 것이 아니라 Apple 문서에 적힌 동작을 옮긴 것):
///  - 물리 형식을 믹싱불가 정수로 두면 가상 형식도 같은 정수가 된다.
///  - nominal 레이트를 바꿨는데 지금 물리 형식이 그 레이트에 없으면 그 레이트의 첫 형식으로 바뀐다.
///  - 다른 레이트의 물리 형식을 고르면 nominal 레이트도 따라 바뀐다.
///
/// persistTo 를 주면 장치 상태(레이트·형식·믹싱·hog 소유 pid)를 파일에 적고 켤 때 읽는다 — 프로세스를 kill -9 로
/// 죽였다 다시 켜는 시험(비정상 종료 뒤 되돌리기)을 진짜 프로세스로 하기 위한 것. 이때 «hog 를 쥔 프로세스가
/// 죽었으면 HAL 이 hog 를 푼다»고 가정한다(실기에서 확인하지 않은 가정).
public final class FakeOutputDevice: OutputDevice, @unchecked Sendable {
    public enum Pacing: Sendable { case offline, realtime }

    public struct Profile: Sendable {
        public var name = "가짜 장치"
        public var uid = "fake"
        public var physicals: [FakePhysical] = [
            FakePhysical(.int16, rates: [44100, 48000, 96000]),
            FakePhysical(.int24Packed, rates: [44100, 48000, 96000]),
        ]
        public var channels = 2
        public var initialRate: Double = 48000
        public var initialPhysical: SampleEncoding = .int16
        /// 볼륨 흉내(volume·mute 명령 시험용). volumeScalar 를 주면 주 볼륨(요소 0), 없고 channelVolumes 를 주면 채널 1·2.
        /// 둘 다 없으면 볼륨 조절이 없는 장치.
        public var volumeScalar: Float? = nil
        public var channelVolumes: [Float]? = nil
        public var volumeSettable = true
        /// 장치가 값을 이 간격의 단계로 반올림하는 흉내(예: 1/16). nil 이면 그대로
        public var volumeStep: Float? = nil
        /// dB 범위. 주면 dB = 최소 + 값 × (최대 − 최소) 로 흉내(실제 장치의 곡선이 아님)
        public var volumeDbRange: [Float]? = nil
        public var hasMute = false
        public var muteSettable = true
        public var initialMute = false
        /// 볼륨·음소거를 쓴 뒤 읽은 값이 바뀌기까지 걸리는 시간(HAL 이 늦게 반영하는 흉내)
        public var volumeApplyDelay: TimeInterval = 0
        /// kAudioDevicePropertySupportsMixing 속성이 있는가(실기 Px8 S2 USB 에는 없었다)
        public var hasMixingProperty = false
        public var mixingSettable = true
        /// 믹싱 속성으로 믹싱을 끄면 가상 형식을 물리 정수 형식으로 둘 수 있는가
        public var integerVirtualWhenMixingOff = false
        /// 다른 프로세스가 이미 독점 중인 상황 흉내
        public var foreignHogPID: pid_t? = nil
        public var hogSettable = true
        /// 레이트 요청 뒤 실제로 바뀌기까지 걸리는 시간
        public var rateSwitchDelay: TimeInterval = 0
        /// false 면 HAL 변경 알림(리스너)을 보내지 않는 장치 흉내
        public var sendsChangeNotifications = true
        public var bufferFrames = 512
        public var safetyOffsetFrames = 0
        public var latencyFrames = 0
        public init() {}

        public var rates: [Double] { Array(Set(physicals.flatMap(\.rates))).sorted() }

        /// 2026-12-16 이 맥에서 `deskengine devices --json` 으로 읽은 B&W «Px8 S2 USB» 의 값을 옮긴 프로필.
        /// 읽은 값: 레이트 8k~96k, 24비트(3바이트)는 48k·96k 에만, 16비트는 8k~48k, 각각 믹싱불가 변형 있음,
        /// 믹싱 속성 없음, 볼륨 스칼라 0.16, 버퍼 512·안전 50·지연 50 프레임.
        /// 설정이 실제로 먹는지(hog·형식 전환·전환 시간)는 이 프로필로 알 수 없다.
        public static var px8Like: Profile {
            var p = Profile()
            p.name = "가짜 Px8"
            p.uid = "fake-px8"
            let r24: [Double] = [48000, 96000]
            let r16: [Double] = [8000, 16000, 22050, 32000, 44100, 48000]
            p.physicals = [
                FakePhysical(.int24Packed, rates: r24), FakePhysical(.int16, rates: r16),
                FakePhysical(.int24Packed, rates: r24, nonMixable: true), FakePhysical(.int16, rates: r16, nonMixable: true),
            ]
            p.initialRate = 48000
            p.initialPhysical = .int24Packed
            p.volumeScalar = 0.16
            // 2026-12-18 `devices --json`(읽기만)으로 읽은 Px8 S2 USB: 주 볼륨(요소 0)·dB 범위 −45…0·음소거 있음, 모두 설정 가능.
            // dB 곡선은 흉내(선형)이고 실제 장치의 곡선이 아니다(실기: 값 0.284 ↔ −21 dB).
            p.volumeDbRange = [-45, 0]
            p.hasMute = true
            p.hasMixingProperty = false
            p.safetyOffsetFrames = 50
            p.latencyFrames = 50
            return p
        }
    }

    public let profile: Profile
    public let pacing: Pacing
    public let captureAudio: Bool
    public let identity: DeviceIdentity

    private let lock = NSLock()
    private var rate: Double
    private var pendingRate: (rate: Double, at: Date)?
    private var physEnc: SampleEncoding
    private var physNonMixable = false
    private var virtualOverride: SampleEncoding?   // 믹싱 속성 경로의 정수 가상 형식
    private var mixingOn = true
    private var hogPID: pid_t = -1
    private var volMain: Float?
    private var volCh: [Float]?
    private var muteOn = false
    private var pendingVolume: [(element: Int, value: Float?, mute: Bool?, at: Date)] = []
    private let persistURL: URL?
    private var _events: [String] = []
    private var _segments: [CapturedSegment] = []
    private var callbackBudget: Int?   // nil = 제한 없음
    private let changes = ChangeCounters()

    private var ioThread: Thread?
    private var ioStop = false
    private var ioDone: DispatchSemaphore?
    private var pendingSilence = 0

    public init(profile: Profile = Profile(), pacing: Pacing = .offline, captureAudio: Bool = true, persistTo: URL? = nil) {
        self.profile = profile
        self.pacing = pacing
        self.captureAudio = captureAudio
        identity = DeviceIdentity(id: "fake", uid: profile.uid, name: profile.name)
        rate = profile.initialRate
        physEnc = profile.initialPhysical
        volMain = profile.volumeScalar
        volCh = profile.volumeScalar == nil ? profile.channelVolumes : nil
        muteOn = profile.initialMute
        persistURL = persistTo
        if let u = persistTo, let d = try? Data(contentsOf: u), let st = try? JSONDecoder().decode(Persisted.self, from: d) {
            rate = st.rate
            physEnc = st.physical
            physNonMixable = st.physicalNonMixable
            virtualOverride = st.virtualOverride
            mixingOn = st.mixingOn
            hogPID = st.hogPID
            if hogPID != -1 && hogPID != getpid() && !processAlive(hogPID) {
                hogPID = -1   // 쥔 프로세스가 죽었다 → HAL 이 hog 를 푼다고 가정(실기 미확인)
            }
        }
    }

    private struct Persisted: Codable {
        var rate: Double
        var physical: SampleEncoding
        var physicalNonMixable: Bool
        var virtualOverride: SampleEncoding?
        var mixingOn: Bool
        var hogPID: Int32
    }

    /// lock 을 쥔 채 부른다
    private func persistLocked() {
        guard let u = persistURL else { return }
        let st = Persisted(rate: rate, physical: physEnc, physicalNonMixable: physNonMixable, virtualOverride: virtualOverride,
                           mixingOn: mixingOn, hogPID: hogPID)
        if let d = try? JSONEncoder().encode(st) { try? d.write(to: u, options: .atomic) }
    }

    /// 시험용: 장치를 쥔 프로세스가 갑자기 죽은 것처럼 — IO 가 멈추고, hog 는 (HAL 이 푼다는 가정 아래) 풀린다.
    /// 레이트·형식은 바뀐 그대로 남는다.
    public func simulateOwnerDeath() {
        try? stopIO()
        lock.withLock {
            hogPID = -1
            log("owner died")
            persistLocked()
        }
    }

    // MARK: 시험용 관찰

    public var events: [String] { lock.withLock { _events } }
    public var segments: [CapturedSegment] { lock.withLock { _segments } }
    public var isIORunning: Bool { lock.withLock { ioThread != nil } }
    public var hogHeldByUs: Bool { lock.withLock { hogPID == getpid() } }
    public var mixingIsOn: Bool { lock.withLock { mixingOn } }
    public var inIntegerMode: Bool { lock.withLock { physNonMixable || virtualOverride != nil } }

    /// 오프라인 펌프가 앞으로 부를 수 있는 콜백 수. nil 이면 제한 없음.
    public func setCallbackBudget(_ n: Int?) { lock.withLock { callbackBudget = n } }

    /// 예산을 다 쓸 때까지 기다린다.
    public func waitBudgetSpent(timeout: TimeInterval = 10) -> Bool {
        waitUntil(timeout: timeout, interval: 0.001) { lock.withLock { (callbackBudget ?? 1) == 0 } } != nil
    }

    private func log(_ s: String) { _events.append(s) }

    private func offered(_ e: SampleEncoding, nonMixable: Bool, at r: Double) -> Bool {
        profile.physicals.contains { $0.encoding == e && $0.nonMixable == nonMixable && $0.rates.contains(where: { ratesEqual($0, r) }) }
    }

    // MARK: OutputDevice

    public func capabilities() throws -> DeviceCapabilities {
        var opts: [PhysicalFormatOption] = []
        for p in profile.physicals {
            for r in p.rates {
                opts.append(PhysicalFormatOption(format: PCMFormat.make(p.encoding, rate: r, channels: profile.channels, nonMixable: p.nonMixable),
                                                 minRate: r, maxRate: r))
            }
        }
        return DeviceCapabilities(nominalRates: profile.rates, physicalFormats: opts, streamChannels: profile.channels, outputStreams: 1)
    }

    private func settleLocked() {
        if let p = pendingRate, Date() >= p.at {
            applyRateLocked(p.rate)
            pendingRate = nil
        }
    }

    public func changeCount(_ p: WatchedProperty) -> Int {
        lock.withLock { settleLocked() }
        return profile.sendsChangeNotifications ? changes.count(p) : 0
    }

    private func applyRateLocked(_ r: Double) {
        defer { persistLocked() }
        rate = r
        changes.bump(.nominalRate)
        changes.bump(.physicalFormat)
        changes.bump(.virtualFormat)
        if !offered(physEnc, nonMixable: physNonMixable, at: r) {
            // HAL 이 그 레이트의 형식으로 바꾼다(믹싱 가능한 것 먼저)
            if let p = profile.physicals.first(where: { !$0.nonMixable && $0.rates.contains(where: { ratesEqual($0, r) }) })
                ?? profile.physicals.first(where: { $0.rates.contains(where: { ratesEqual($0, r) }) }) {
                physEnc = p.encoding
                physNonMixable = p.nonMixable
            }
        }
    }

    public func nominalSampleRate() throws -> Double {
        lock.withLock { settleLocked(); return rate }
    }

    public func requestNominalSampleRate(_ r: Double) throws {
        try lock.withLock {
            guard profile.rates.contains(where: { ratesEqual($0, r) }) else {
                throw EngineError("가짜 장치: \(rateLabel(r)) 지원 안 함")
            }
            if profile.foreignHogPID != nil { throw EngineError("가짜 장치: 다른 프로세스가 독점 중") }
            log("rate \(Int(r))")
            if profile.rateSwitchDelay > 0 {
                pendingRate = (r, Date().addingTimeInterval(profile.rateSwitchDelay))
            } else {
                applyRateLocked(r)
            }
        }
    }

    public func physicalFormat() throws -> PCMFormat {
        lock.withLock {
            settleLocked()
            return PCMFormat.make(physEnc, rate: rate, channels: profile.channels, nonMixable: physNonMixable)
        }
    }

    public func requestPhysicalFormat(_ f: PCMFormat) throws {
        try lock.withLock {
            settleLocked()
            let r = f.sampleRate > 0 ? f.sampleRate : rate
            guard let e = SampleEncoding(f), offered(e, nonMixable: f.isNonMixable, at: r) else {
                throw EngineError("가짜 장치: 물리 형식 \(f.label) 지원 안 함")
            }
            log("physical \(e.rawValue)\(f.isNonMixable ? " nonmixable" : "")")
            physEnc = e
            physNonMixable = f.isNonMixable
            if !ratesEqual(r, rate) { rate = r; changes.bump(.nominalRate) }
            if physNonMixable { virtualOverride = nil }
            persistLocked()
            changes.bump(.physicalFormat)
            changes.bump(.virtualFormat)
        }
    }

    private func virtualEncodingLocked() -> (SampleEncoding, Bool) {
        if physNonMixable { return (physEnc, true) }
        if let v = virtualOverride { return (v, true) }
        return (.float32, false)
    }

    public func virtualFormat() throws -> PCMFormat {
        lock.withLock {
            settleLocked()
            let (e, nm) = virtualEncodingLocked()
            return PCMFormat.make(e, rate: rate, channels: profile.channels, nonMixable: nm)
        }
    }

    public func availableVirtualFormats() throws -> [PhysicalFormatOption] {
        lock.withLock {
            var list: [PhysicalFormatOption] = profile.rates.map {
                PhysicalFormatOption(format: PCMFormat.make(.float32, rate: $0, channels: profile.channels), minRate: $0, maxRate: $0)
            }
            for p in profile.physicals where p.nonMixable {
                for r in p.rates {
                    list.append(PhysicalFormatOption(format: PCMFormat.make(p.encoding, rate: r, channels: profile.channels, nonMixable: true),
                                                     minRate: r, maxRate: r))
                }
            }
            if profile.integerVirtualWhenMixingOff && !mixingOn {
                list.append(PhysicalFormatOption(format: PCMFormat.make(physEnc, rate: rate, channels: profile.channels, nonMixable: true),
                                                 minRate: rate, maxRate: rate))
            }
            return list
        }
    }

    public func requestVirtualFormat(_ f: PCMFormat) throws {
        try lock.withLock {
            settleLocked()
            guard let e = SampleEncoding(f) else { throw EngineError("가짜 장치: 가상 형식 \(f.label) 지원 안 함") }
            if e == .float32 {
                virtualOverride = nil
                if physNonMixable {
                    if offered(physEnc, nonMixable: false, at: rate) { physNonMixable = false } else {
                        throw EngineError("가짜 장치: 이 레이트에 믹싱 가능한 \(physEnc.rawValue) 없음")
                    }
                }
            } else if offered(e, nonMixable: true, at: rate) {
                physEnc = e
                physNonMixable = true
            } else if profile.integerVirtualWhenMixingOff, !mixingOn, e == physEnc {
                virtualOverride = e
            } else {
                throw EngineError("가짜 장치: 정수 가상 형식 \(f.label) 을 받지 않음")
            }
            changes.bump(.virtualFormat)
            log("virtual \(e.rawValue)")
            persistLocked()
        }
    }

    public func hogOwner() throws -> pid_t {
        lock.withLock {
            if let f = profile.foreignHogPID { return f }
            return hogPID
        }
    }

    public func acquireHog() throws -> pid_t {
        try lock.withLock {
            if let f = profile.foreignHogPID { throw EngineError("장치를 다른 프로세스가 독점 중: pid \(f)") }
            guard profile.hogSettable else { throw EngineError("가짜 장치: hog 설정 불가") }
            if hogPID != -1 && hogPID != getpid() { throw EngineError("장치를 다른 프로세스가 독점 중: pid \(hogPID)") }
            hogPID = getpid()
            log("hog on")
            persistLocked()
            return getpid()
        }
    }

    public func releaseHog() throws {
        lock.withLock {
            if hogPID == getpid() {
                log("hog off")
                hogPID = -1
                persistLocked()
            }
        }
    }

    public func mixing() -> MixingState {
        lock.withLock {
            guard profile.hasMixingProperty else { return MixingState(present: false, value: nil, settable: false) }
            return MixingState(present: true, value: mixingOn && !physNonMixable, settable: profile.mixingSettable)
        }
    }

    public func setMixing(_ on: Bool) throws {
        try lock.withLock {
            guard profile.hasMixingProperty, profile.mixingSettable else { throw EngineError("가짜 장치: 믹싱 설정 불가") }
            mixingOn = on
            if on { virtualOverride = nil }
            log("mixing \(on ? "on" : "off")")
            persistLocked()
        }
    }

    public func volumes() -> [VolumeChannel] {
        lock.withLock {
            settleVolumeLocked()
            if let v = volMain { return [VolumeChannel(element: 0, scalar: v, settable: profile.volumeSettable)] }
            return (volCh ?? []).enumerated().map { VolumeChannel(element: $0.offset + 1, scalar: $0.element, settable: profile.volumeSettable) }
        }
    }

    /// 시험용: 엔진 밖(시스템·다른 앱)에서 볼륨을 바꾼 것처럼
    public func externalSetVolume(_ v: Float, element: Int = 0) {
        lock.withLock {
            if element == 0, volMain != nil { volMain = v } else if var c = volCh, element >= 1, element <= c.count { c[element - 1] = v; volCh = c }
        }
    }

    /// lock 을 쥔 채 부른다
    private func settleVolumeLocked() {
        let now = Date()
        while let p = pendingVolume.first, p.at <= now {
            pendingVolume.removeFirst()
            if let v = p.value {
                if p.element == 0 { volMain = v } else if var c = volCh, p.element >= 1, p.element <= c.count { c[p.element - 1] = v; volCh = c }
            }
            if let m = p.mute { muteOn = m }
        }
    }

    private func dbFor(_ v: Float) -> Float? {
        guard let r = profile.volumeDbRange, r.count == 2 else { return nil }
        return r[0] + v * (r[1] - r[0])
    }

    public func volumeElements() -> [VolumeElementInfo] {
        lock.withLock {
            settleVolumeLocked()
            var out: [VolumeElementInfo] = []
            let range = profile.volumeDbRange
            if let v = volMain {
                out.append(VolumeElementInfo(element: 0, scalar: v, scalarSettable: profile.volumeSettable, db: dbFor(v), dbRange: range,
                                             mute: profile.hasMute ? muteOn : nil, muteSettable: profile.muteSettable))
            } else {
                if profile.hasMute { out.append(VolumeElementInfo(element: 0, mute: muteOn, muteSettable: profile.muteSettable)) }
                for (i, v) in (volCh ?? []).enumerated() {
                    out.append(VolumeElementInfo(element: i + 1, scalar: v, scalarSettable: profile.volumeSettable, db: dbFor(v), dbRange: range))
                }
            }
            return out
        }
    }

    private func checkVolumeWritableLocked(_ what: String) throws {
        let other = profile.foreignHogPID ?? (hogPID != -1 && hogPID != getpid() ? hogPID : nil)
        if let o = other { throw EngineError("가짜 장치: 다른 프로세스(pid \(o))가 독점 중이라 \(what) 를 바꿀 수 없음(흉내)") }
    }

    public func setVolumeScalar(_ value: Float, element: Int) throws {
        try lock.withLock {
            try checkVolumeWritableLocked("볼륨")
            guard profile.volumeSettable else { throw EngineError("가짜 장치: 볼륨을 바꿀 수 없음") }
            let has = element == 0 ? volMain != nil : (volCh.map { element >= 1 && element <= $0.count } ?? false)
            guard has else { throw EngineError("가짜 장치: 볼륨 요소 \(element) 없음") }
            var v = min(max(value, 0), 1)
            if let st = profile.volumeStep, st > 0 { v = min(1, (v / st).rounded() * st) }
            log("volume \(element) \(String(format: "%.4f", v))")
            pendingVolume.append((element, v, nil, Date().addingTimeInterval(profile.volumeApplyDelay)))
            settleVolumeLocked()
        }
    }

    public func setMute(_ on: Bool, element: Int) throws {
        try lock.withLock {
            try checkVolumeWritableLocked("음소거")
            guard profile.hasMute, element == 0 else { throw EngineError("가짜 장치: 음소거 요소 \(element) 없음") }
            guard profile.muteSettable else { throw EngineError("가짜 장치: 음소거를 바꿀 수 없음") }
            log("mute \(element) \(on ? "on" : "off")")
            pendingVolume.append((element, nil, on, Date().addingTimeInterval(profile.volumeApplyDelay)))
            settleVolumeLocked()
        }
    }

    public func ioTiming() -> IOTiming {
        IOTiming(bufferFrames: profile.bufferFrames, safetyOffsetFrames: profile.safetyOffsetFrames,
                 latencyFrames: profile.latencyFrames, streamLatencyFrames: 0)
    }

    public func startIO(_ r: Renderer) throws {
        let (virt, phys, sr): (PCMFormat, PCMFormat, Double) = try lock.withLock {
            guard ioThread == nil else { throw EngineError("가짜 장치: IO 가 이미 돌고 있음") }
            settleLocked()
            if pendingRate != nil { throw EngineError("가짜 장치: 레이트가 아직 바뀌는 중") }
            let (e, nm) = virtualEncodingLocked()
            return (PCMFormat.make(e, rate: rate, channels: profile.channels, nonMixable: nm),
                    PCMFormat.make(physEnc, rate: rate, channels: profile.channels, nonMixable: physNonMixable), rate)
        }
        guard let enc = SampleEncoding(virt), enc == r.encoding else {
            throw EngineError("가짜 장치: 렌더러 형식(\(r.encoding.rawValue))이 장치 가상 형식(\(virt.label))과 다름")
        }
        let done = DispatchSemaphore(value: 0)
        lock.withLock {
            ioStop = false
            ioDone = done
            pendingSilence = 0
            log("start \(Int(sr))")
            _segments.append(CapturedSegment(sampleRate: sr, virtualFormat: virt, physicalFormat: phys))
        }
        let t = Thread { [self] in
            ioLoop(r, encoding: enc, rate: sr)
            done.signal()
        }
        t.qualityOfService = .userInteractive
        t.name = "fake-io"
        lock.withLock { ioThread = t }
        t.start()
    }

    public func stopIO() throws {
        let done: DispatchSemaphore? = lock.withLock {
            guard ioThread != nil else { return nil }
            ioStop = true
            return ioDone
        }
        guard let done else { return }
        done.wait()
        lock.withLock {
            ioThread = nil
            ioDone = nil
            if var s = _segments.popLast() {
                s.trailingSilenceFrames += pendingSilence
                pendingSilence = 0
                _segments.append(s)
            }
            log("stop")
        }
    }

    // MARK: IO 스레드

    private func ioLoop(_ r: Renderer, encoding: SampleEncoding, rate: Double) {
        let ch = profile.channels
        let frames = profile.bufferFrames
        let bpf = ch * encoding.bytesPerSample
        let byteCount = frames * bpf
        let buf = UnsafeMutableRawPointer.allocate(byteCount: byteCount, alignment: 16)
        defer { buf.deallocate() }
        let period = Double(frames) / rate
        var next = MonoClock.now()
        while true {
            var go = false
            while !go {
                let (stop, budget) = lock.withLock { (ioStop, callbackBudget) }
                if stop { return }
                if pacing == .offline {
                    if let b = budget, b <= 0 { Thread.sleep(forTimeInterval: 0.0005); continue }
                    if !r.offlineReady(frames: frames) { Thread.sleep(forTimeInterval: 0.0002); continue }
                }
                go = true
            }
            if pacing == .realtime {
                next += period
                let wait = next - MonoClock.now()
                if wait > 0 { Thread.sleep(forTimeInterval: wait) } else if wait < -0.5 { next = MonoClock.now() }
            }
            memset(buf, 0xA5, byteCount)   // 렌더러가 다 채우지 않으면 드러나도록 쓰레기 값
            var abl = AudioBufferList(mNumberBuffers: 1, mBuffers: AudioBuffer(
                mNumberChannels: UInt32(ch), mDataByteSize: UInt32(byteCount), mData: buf))
            let stamp: Double? = pacing == .realtime ? next : nil
            let n = withUnsafeMutablePointer(to: &abl) { r.render($0, time: stamp) }
            lock.withLock {
                if let b = callbackBudget { callbackBudget = b - 1 }
                guard var seg = _segments.popLast() else { return }
                seg.callbacks += 1
                if n > 0 {
                    if seg.audioFrames > 0 && pendingSilence > 0 {
                        seg.gapFrames += pendingSilence
                        if captureAudio { seg.bytes.append(Data(count: pendingSilence * bpf)) }
                    } else if seg.audioFrames == 0 {
                        seg.leadingSilenceFrames += pendingSilence
                    }
                    pendingSilence = 0
                    seg.audioFrames += n
                    if captureAudio { seg.bytes.append(buf.assumingMemoryBound(to: UInt8.self), count: n * bpf) }
                    if n < frames {
                        let tail = UnsafeRawBufferPointer(start: buf + n * bpf, count: (frames - n) * bpf)
                        if tail.contains(where: { $0 != 0 }) { seg.nonZeroFill = true }
                        pendingSilence += frames - n
                    }
                } else {
                    let all = UnsafeRawBufferPointer(start: buf, count: byteCount)
                    if all.contains(where: { $0 != 0 }) { seg.nonZeroFill = true }
                    pendingSilence += frames
                }
                _segments.append(seg)
            }
        }
    }
}
