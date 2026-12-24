import Foundation
import Synchronization

public struct PlayerOptions: Sendable {
    public var ringSeconds = 2.0
    public var prefillSeconds = 0.25
    public var rateSwitchTimeout: TimeInterval = 5
    public var formatSwitchTimeout: TimeInterval = 3
    public var monitorInterval: TimeInterval = 0.005
    public var chunkFrames = 4096
    /// 가능하면 믹싱불가(정수 모드) 물리 형식을 고른다. false 면 믹싱 가능한 형식(IOProc 는 float32).
    public var preferIntegerMode = true
    /// 일시정지가 이만큼(초) 이어지면 hog 를 놓고 장치를 처음 값으로 돌린다(재생 위치는 기억). nil 이면 놓지 않음.
    public var releaseAfterPause: TimeInterval? = 30
    /// 장치를 바꾸기 전에 원래 값을 적어 두는 상태 파일(비정상 종료 뒤 되돌리기용). nil 이면 쓰지 않음.
    public var stateFile: URL? = nil
    /// 사용자 조작(seek·jump·next·pause·play·stop·장치를 쥔 load) 앞뒤 페이드 길이(ms). 0 이면 페이드 없음.
    public var fadeMs: Double = 10
    /// 소리 처리 없이 비트 그대로 재생할 때도 사용자 조작 페이드를 넣나. 소리 처리가 켜져 있거나 입력 장치 길이면 늘 넣는다.
    public var fadeOnUserActions = true
    /// 소리 처리기를 바꿔 끼울 때 옛것·새것 교차 페이드 길이(ms). 0 이면 바로 바꿈.
    public var dspCrossfadeMs: Double = 20
    /// 필터 상태가 있는 새 처리기(EQ·크로스피드)를 소리 없이 먼저 돌리는 길이(ms)
    public var dspWarmupMs: Double = 20
    /// 입력 장치 길의 목표 지연(고리 버퍼 목표 수위, ms)
    public var liveLatencyMs: Double = 100
    /// volume 명령 한 번으로 장치 볼륨(0~1)을 올릴 수 있는 폭(귀 보호). 내리는 것은 제한 없음.
    public var volumeMaxStepUp: Double = 0.15
    public init() {}
}

/// 재생 길: 파일(대기열) 또는 입력 장치(live)
public enum PlayerMode: String, Codable, Sendable {
    case file, live
}

/// load 의 선택 항목
public struct LoadOptions: Sendable {
    /// true 이고 지금 장치를 쥐고 있으면(재생·일시정지 중) hog 를 풀지 않고 새 목록으로 넘어간다.
    /// 첫 곡의 장치 레이트가 같으면 장치를 건드리지 않고, 다르면 레이트만 바꾼다(hog 는 계속 쥠).
    public var keepDevice = false
    /// true 면 load 뒤 바로 재생. keepDevice 로 장치를 쥔 채 넘어가는데 play 가 false 면 state 는 paused(첫 곡 첫머리에서 대기).
    public var play = false
    /// 첫 곡을 이 위치(초)부터
    public var startSec: Double = 0
    /// 곡마다의 이득(dB, −60…0). 비어 있으면 모두 0dB(비트 그대로). 아니면 paths 와 개수가 같아야 한다.
    public var gainsDb: [Double] = []
    public init(keepDevice: Bool = false, play: Bool = false, startSec: Double = 0, gainsDb: [Double] = []) {
        self.gainsDb = gainsDb
        self.keepDevice = keepDevice
        self.play = play
        self.startSec = startSec
    }
}

public struct LoadResult: Sendable {
    public var tracks: [SourceFormat]
    /// 장치를 놓지 않고 넘어갔나
    public var keptDevice: Bool
    public var state: String
}

public struct ReplaceNextResult: Codable, Sendable {
    /// 엔진의 지금 곡(이 곡 뒤를 바꿨다)
    public var currentIndex: Int
    public var replaced: Int
    /// 미리 풀어 둔 다음 곡 샘플을 버린 프레임 수
    public var discardedFrames: Int
    public var queue: [String]
}

public enum PlayState: String, Codable, Sendable {
    case stopped, playing, paused
}

public struct DeviceFormatStatus: Codable, Sendable {
    public var nominalRate: Double?
    public var physical: PCMFormat?
    public var virtual: PCMFormat?
    /// IOProc 가 장치 버퍼에 쓰는 형식
    public var ioprocEncoding: String
    public var hogOwnedByUs: Bool
    public var mixing: Bool?
    public var volume: [VolumeChannel]
    public var tailFrames: Int
}

public struct TrackStatus: Codable, Sendable {
    public var index: Int
    public var path: String
    public var positionSec: Double
    public var durationSec: Double
    public var positionFrames: Int
    public var outputRate: Double
    public var resampled: Bool
    public var resamplerNote: String?
    /// 이 곡에 걸린 이득(dB, 음량 맞추기). 0dB(비트 그대로)면 없다
    public var gainDb: Double?
}

/// 소리 처리 상태(dsp_get 응답, status 의 dsp_detail)
public struct DSPStatus: Codable, Sendable {
    public var settings: DSPSettings
    /// 켜진 블록 이름. 비어 있으면 비트 그대로.
    public var active: [String]
    /// 지금 세션의 IOProc 에 처리기가 끼워져 있나
    public var installed: Bool
    public var sampleRate: Double?
    /// 출력 단이 줄이는 비트 깊이(처리기가 끼워져 있을 때)
    public var outputBits: Int?
    public var ditherActive: Bool
    /// 처리 뒤 0dBFS 를 넘어 잘린 샘플 수(마지막 dsp_set 뒤로)
    public var clippedSamples: Int
    public var maxEqGainDb: Double
    public var suggestedHeadroomDb: Double
    public var notes: [String]
}

/// 페이드 상태(status 의 fade)
public struct FadeStatus: Codable, Sendable {
    public var fadeMs: Double
    /// 비트 그대로 재생에서도 사용자 조작 페이드를 넣나(--fade-on-user-actions)
    public var onUserActions: Bool
    /// 지금 세션에서 사용자 조작 페이드가 실제로 걸리나(소리 처리·입력 장치 길이면 늘 true)
    public var activeNow: Bool
    public var dspCrossfadeMs: Double
    public var dspWarmupMs: Double
    /// 페이드로 값이 바뀐 프레임 수(엔진을 켠 뒤 누적) — 이 프레임들은 원본과 다르다
    public var fadedFrames: Int
    /// 소리 처리기 교체 때 옛것·새것을 섞은 프레임 수(누적)
    public var dspCrossfadeFrames: Int
    public var note: String
}

/// 입력 장치 길 상태(status 의 live)
public struct LiveStatus: Codable, Sendable {
    public var inputUid: String
    public var inputName: String
    public var inputRate: Double
    /// 입력 장치의 채널 수와 그 가운데 쓰는 채널 수(앞 1~2 채널)
    public var inputChannels: Int
    public var usedChannels: Int
    public var targetLatencyMs: Double
    /// 지금 고리 버퍼에 쌓인 양(ms)
    public var bufferedMs: Double
    /// 드리프트 기준을 잡았나(출력이 재생을 시작하고 2초 뒤)
    public var driftLocked: Bool
    /// 기준과의 차(ms, 양수 = 쌓임 → 빼는 쪽). 기준이 없으면 키를 뺀다.
    public var driftErrorMs: Double?
    /// 드리프트 보정 횟수(넣기 + 빼기, 한 번에 한 프레임)
    public var driftCorrections: Int
    public var driftInsertedFrames: Int
    public var driftDroppedFrames: Int
    /// 보정량으로 어림한 입력·출력 클럭 차(ppm, 양수 = 입력이 빠름). 기준 뒤 10초가 지나야 생긴다.
    public var driftPpmEstimate: Double?
    /// 고리 버퍼가 넘쳐(출력이 멈춤 따위) 버린 입력 프레임
    public var inputOverflowFrames: Int
    public var inputFrames: Int
    public var inputCallbacks: Int
    /// 입력이 0.5초 넘게 디지털 무음(값 0)
    public var inputSilent: Bool
    /// 입력 콜백이 0.2초 넘게 오지 않음(끊김)
    public var inputStalled: Bool
    /// 고리 버퍼가 말라 다시 채운 횟수(그때마다 짧게 줄여 끄고 다시 차면 키움)
    public var rebuffers: Int
    /// 입력 레이트가 바뀌어 출력 장치를 다시 맞춘 횟수
    public var rateChanges: Int
    public var notes: [String]
}

public struct PlayerStatus: Codable, Sendable {
    public var state: String
    /// file(대기열 재생) 또는 live(입력 장치 길)
    public var mode: String
    public var engineVersion: String
    public var enginePid: Int32
    public var engineStartedAt: String
    public var device: DeviceIdentity?
    /// 지금 장치를 쥐고 있나(hog·레이트·형식을 엔진이 맞춰 둔 상태)
    public var deviceHeld: Bool
    /// 일시정지가 길어져 장치를 놓은 상태인가(state 는 paused 그대로, play 하면 다시 잡고 그 자리부터)
    public var released: Bool
    public var releaseAfterPauseSec: Double?
    public var queue: [String]
    public var track: TrackStatus?
    public var sourceFormat: SourceFormat?
    public var deviceFormat: DeviceFormatStatus?
    public var bitPerfect: Bool?
    public var notBitPerfectReasons: [String]
    public var warnings: [String]
    public var notes: [String]
    public var underruns: Int
    public var underrunFrames: Int
    /// IOProc 로 나간 전체 프레임(무음 포함)
    public var framesOut: Int
    /// 그 가운데 음원 프레임
    public var audioFramesOut: Int
    public var ioCallbacks: Int
    public var bufferedFrames: Int
    /// 디코드 스레드 상태: idle · running · finished_queue · awaiting_reconfigure · failed
    public var decoderState: String?
    public var lastRateSwitchMs: Double?
    public var skipped: [SkippedTrack]
    public var lastError: String?
    /// 켜진 소리 처리 블록 이름(비었으면 처리 없음)
    public var dsp: [String]
    public var dspDetail: DSPStatus
    public var stateFile: String?
    /// 켤 때 지난번 비정상 종료의 흔적을 되돌린 결과
    public var recovery: RecoveryReport?
    public var fade: FadeStatus
    /// 입력 장치 길일 때만
    public var live: LiveStatus?
    /// open 한 장치의 볼륨·음소거(장치를 쥐고 있지 않아도, status 때마다 장치에서 새로 읽음). 장치가 없으면 키 없음
    public var deviceVolume: DeviceVolumeStatus? = nil
}

/// 재생 제어. 모든 상태는 직렬 큐(ctl) 한 곳에서만 바뀐다.
///
/// 재생 시작 때: 상태 파일에 원래 값 적기 → (a) hog 독점 (b) nominal 레이트를 곡 레이트로(바뀐 것을 확인)
/// (c) 물리 형식을 가장 깊은 정수 형식으로 (d) 믹싱 끄기 시도(되면 정수 가상 형식 시도) (e) 볼륨 스칼라가 1.0 이 아니면 경고만.
/// 멈출 때: IO 멈춤 → 믹싱·레이트·물리 형식·가상 형식을 처음대로 → hog 놓기 → (다 되돌렸으면) 상태 파일 지우기.
public final class Player: @unchecked Sendable {
    public let options: PlayerOptions
    public let counters = EngineCounters()
    private let queue = PlayQueue()
    private let ctl = DispatchQueue(label: "deskengine.player.ctl")

    // 아래는 ctl 에서만 읽고 쓴다.
    private var device: (any OutputDevice)?
    private var state: PlayState = .stopped
    private var cursorIndex = 0
    private var cursorFrame: Int64 = 0
    private var held: Held?
    private var holdRecord: DeviceHoldRecord?
    private var session: Session?
    private var monitor: DispatchSourceTimer?
    private var pauseTimer: DispatchWorkItem?
    private var released = false
    private var skipped: [SkippedTrack] = []
    private var lastError: String?
    private var lastRateSwitchMs: Double?
    private var warnings: [String] = []
    private var notes: [String] = []
    private var dspSettings: DSPSettings
    private var recovery: RecoveryReport?
    private var mode: PlayerMode = .file
    private var releaseAfterPauseSec: TimeInterval?
    private var pausedAt: Date?
    private var liveInput: (any InputDevice)?
    private var liveLatencyMs: Double
    private var liveRateChanges = 0
    private var tickCount = 0

    struct Held {
        var savedRate: Double?
        var savedPhysical: PCMFormat?
        var savedVirtual: PCMFormat?
        var savedMixing: Bool?
        var mixingChanged = false
        var hogAcquired = false
    }

    final class Session {
        let ring: SampleRing
        let feed: FeedState
        let renderer: Renderer
        let markers = MarkerLog()
        var producer: Producer?
        let deviceRate: Double
        let channels: Int
        let encoding: SampleEncoding
        /// 소리 처리 출력 단이 줄이는 비트(IOProc 가 정수면 그 깊이, float32 면 물리 정수 깊이·최대 24)
        let quantBits: Int
        let caps: DeviceCapabilities
        let tailFrames: Int
        var ioRunning = false
        var drainMark: Int?
        var headIndex: Int
        var dspLabels: [String] = []
        var dspNotes: [String] = []
        /// 사용자 조작 페이드 아웃으로 렌더러를 무음으로 두었나(제어 쪽 기록)
        var muted = false
        /// 입력 장치 길 세션이면
        var live: LiveSession?

        init(ring: SampleRing, feed: FeedState, renderer: Renderer, deviceRate: Double, channels: Int,
             encoding: SampleEncoding, quantBits: Int, caps: DeviceCapabilities, tailFrames: Int, headIndex: Int) {
            self.ring = ring
            self.feed = feed
            self.renderer = renderer
            self.deviceRate = deviceRate
            self.channels = channels
            self.encoding = encoding
            self.quantBits = quantBits
            self.caps = caps
            self.tailFrames = tailFrames
            self.headIndex = headIndex
        }
    }

    final class LiveSession {
        let input: any InputDevice
        let bridge: LiveBridge
        let inputRate: Double
        let inputChannels: Int
        let targetFrames: Int
        var rateChangesSeen: Int
        var inputRunning = false
        let startedAt = MonoClock.now()

        init(input: any InputDevice, bridge: LiveBridge, inputRate: Double, inputChannels: Int, targetFrames: Int, rateChangesSeen: Int) {
            self.input = input
            self.bridge = bridge
            self.inputRate = inputRate
            self.inputChannels = inputChannels
            self.targetFrames = targetFrames
            self.rateChangesSeen = rateChangesSeen
        }
    }

    public init(device: (any OutputDevice)? = nil, dsp: DSPSettings = DSPSettings(), options: PlayerOptions = PlayerOptions()) {
        self.device = device
        self.dspSettings = dsp
        self.options = options
        self.releaseAfterPauseSec = options.releaseAfterPause
        self.liveLatencyMs = options.liveLatencyMs
        _ = MonoClock.now()
    }

    // MARK: - 공개 명령

    public func open(_ dev: any OutputDevice) throws {
        try ctl.sync {
            try stopLocked()
            device = dev
            warnings = []
            notes = []
            lastRateSwitchMs = nil
        }
    }

    public var currentDevice: (any OutputDevice)? { ctl.sync { device } }

    /// 켤 때 되돌리기 결과를 status 에 싣는다.
    public func setRecoveryReport(_ r: RecoveryReport?) { ctl.sync { recovery = r } }

    /// 대기열을 바꾼다(옛 동작: 멈추고 장치를 놓은 뒤 바꾸고 state 는 stopped).
    /// 하나라도 열 수 없거나 지원 안 하는 파일이면 아무것도 바꾸지 않고 거절한다.
    @discardableResult
    public func load(_ paths: [String]) throws -> [SourceFormat] {
        try load(paths, options: LoadOptions()).tracks
    }

    /// 대기열을 바꾼다. options.keepDevice 면 장치를 쥔 채 넘어간다(LoadOptions 참조).
    public func load(_ paths: [String], options o: LoadOptions) throws -> LoadResult {
        let items = try QueueItem.list(paths, gainsDb: o.gainsDb)
        var formats: [SourceFormat] = []
        var errors: [String] = []
        for p in paths {
            do { formats.append(try TrackDecoder.probe(URL(fileURLWithPath: p))) } catch { errors.append("\(error)") }
        }
        if !errors.isEmpty { throw EngineError(errors.joined(separator: "\n")) }
        guard let first = formats.first else { throw EngineError("load 할 파일이 없음") }
        guard o.startSec.isFinite, o.startSec >= 0 else { throw EngineError("start_sec 값이 잘못됨: \(o.startSec)") }
        let startFrame = Int64((o.startSec * first.sampleRate).rounded())
        guard startFrame == 0 || startFrame < first.lengthFrames else {
            throw EngineError("start_sec 가 첫 곡 길이(\(String(format: "%.2f", first.durationSec))초)를 넘음")
        }
        return try ctl.sync {
            try requireFileMode()
            cancelPauseRelease()
            if o.keepDevice, held != nil, let s = session, let dev = device {
                queue.replace(items)
                cursorIndex = 0
                cursorFrame = 0
                skipped = []
                lastError = nil
                released = false
                if !o.play && s.ioRunning {
                    fadeOutForUserAction(s, beforeStop: true)
                    try? dev.stopIO()
                    s.ioRunning = false
                }
                state = o.play ? .playing : .paused
                do {
                    try restart(at: 0, sourceFrame: startFrame)
                } catch {
                    lastError = "\(error)"
                    try? stopLocked()
                    throw error
                }
                if let s2 = session {
                    if o.play {
                        if !s2.ioRunning {
                            resumeAfterCut(s2, midTrack: startFrame > 0)
                            try dev.startIO(s2.renderer)
                            s2.ioRunning = true
                        }
                        startMonitor()
                    } else {
                        schedulePauseRelease()
                    }
                }
                return LoadResult(tracks: formats, keptDevice: true, state: state.rawValue)
            }
            try stopLocked()
            queue.replace(items)
            cursorIndex = 0
            cursorFrame = startFrame
            skipped = []
            lastError = nil
            if o.play { try startFresh(resuming: false) }
            return LoadResult(tracks: formats, keptDevice: false, state: state.rawValue)
        }
    }

    /// 대기열 끝에 더한다. 재생 중 이미 대기열을 다 넣은 상태라면 같은 고리 버퍼에 이어 넣는다(틈 없음).
    @discardableResult
    public func enqueue(_ path: String, gainDb: Double = 0) throws -> SourceFormat {
        let item = try QueueItem.list([path], gainsDb: [gainDb])[0]
        let f = try TrackDecoder.probe(URL(fileURLWithPath: path))
        try ctl.sync {
            try requireFileMode()
            queue.append(item)
            guard let s = session, s.feed.state == .finishedQueue, let p = s.producer else { return }
            p.cancelAndJoin()
            collectSkipped(p)
            launchProducer(s, start: .after(index: p.lastIndex))
        }
        return f
    }

    /// 지금 곡 뒤의 대기열을 paths 로 통째로 바꾼다. 지금 곡 재생은 끊지 않는다.
    /// 다음 곡을 미리 풀어 고리 버퍼에 넣어 두었으면 그 샘플을 버린다.
    /// afterIndex 를 주면 엔진의 지금 곡이 그 번호일 때만 바꾼다.
    /// 거절(EngineRejection): 지금 곡이 끝나기 직전 — 다음 곡 샘플이 이미 장치 버퍼로 넘어가기 시작한 뒤(code next_started),
    /// 또는 afterIndex 가 엔진의 지금 곡과 다를 때(code index_mismatch). 거절하면 아무것도 바꾸지 않는다.
    /// gainsDb: 곡마다의 이득(LoadOptions.gainsDb 와 같다).
    public func replaceNext(_ paths: [String], afterIndex: Int? = nil, gainsDb: [Double] = []) throws -> ReplaceNextResult {
        let items = try QueueItem.list(paths, gainsDb: gainsDb)
        var errors: [String] = []
        for p in paths {
            do { _ = try TrackDecoder.probe(URL(fileURLWithPath: p)) } catch { errors.append("\(error)") }
        }
        if !errors.isEmpty { throw EngineError(errors.joined(separator: "\n")) }
        return try ctl.sync {
            try requireFileMode()
            guard let s = session else {
                let base = cursorIndex
                if let a = afterIndex, a != base {
                    throw EngineRejection("거절: 엔진의 지금 곡은 \(base)번인데 after_index 는 \(a)번 — 대기열을 바꾸지 않음",
                                          code: "index_mismatch", currentIndex: base)
                }
                queue.replaceTail(after: base, with: items)
                skipped.removeAll { $0.index > base }
                return ReplaceNextResult(currentIndex: base, replaced: paths.count, discardedFrames: 0, queue: queue.all)
            }
            let p = s.producer
            let alive = p.map { !$0.exited } ?? false
            if let p, alive, !p.park() {
                p.unpark()
                throw EngineError("디코드 스레드를 세우지 못함 — 대기열을 바꾸지 않음(다시 시도)")
            }
            // 여기부터 고리 버퍼에 새 샘플이 들어오지 않고 곡 표시도 그대로다.
            func resume() { if alive { p?.unpark() } }
            let pos = s.ring.framesRead
            let handed = s.markers.current(at: pos)                         // IOProc 로 넘어간 마지막 샘플의 곡
            let audible = s.markers.current(at: max(0, pos - s.tailFrames)) // 장치 버퍼를 지나 지금 들리는 곡(어림)
            let cur = audible?.queueIndex ?? s.headIndex
            if let h = handed, let a = audible, h.ringStart != a.ringStart {
                resume()
                throw EngineRejection("거절: 지금 곡(\(a.queueIndex)번)이 끝나기 직전 — 다음 곡(\(h.queueIndex)번) 샘플이 이미 장치 버퍼로 넘어가기 시작함. 대기열을 바꾸지 않음",
                                      code: "next_started", currentIndex: a.queueIndex)
            }
            if let want = afterIndex, want != cur {
                resume()
                throw EngineRejection("거절: 엔진의 지금 곡은 \(cur)번인데 after_index 는 \(want)번 — 대기열을 바꾸지 않음",
                                      code: "index_mismatch", currentIndex: cur)
            }
            let nextMarker = handed.flatMap { s.markers.next(after: $0) }
            var discarded = 0
            if let nm = nextMarker {
                let written = s.ring.framesWritten
                switch s.renderer.truncateRing(to: nm.ringStart, ioRunning: s.ioRunning) {
                case .done:
                    discarded = written - nm.ringStart
                    s.markers.truncate(from: nm.ringStart)
                case .tooLate:
                    resume()
                    throw EngineRejection("거절: 다음 곡(\(nm.queueIndex)번) 샘플이 방금 장치 버퍼로 넘어가기 시작함 — 대기열을 바꾸지 않음",
                                          code: "next_started", currentIndex: cur)
                }
            }
            queue.replaceTail(after: cur, with: items)
            skipped.removeAll { $0.index > cur }
            if nextMarker != nil || !alive {
                // 다음 곡을 넣던(또는 이미 끝난) 생산자는 버리고, 지금 곡 다음부터 새 대기열로 이어 넣는다
                if let p {
                    p.cancelAndJoin()
                    collectSkipped(p)
                }
                skipped.removeAll { $0.index > cur }
                launchProducer(s, start: .after(index: cur))
            } else {
                // 아직 지금 곡을 풀던 생산자: 다음 곡을 고를 때 새 대기열을 읽는다
                resume()
            }
            return ReplaceNextResult(currentIndex: cur, replaced: paths.count, discardedFrames: discarded, queue: queue.all)
        }
    }

    public func play() throws {
        try ctl.sync {
            try requireFileMode()
            cancelPauseRelease()
            switch state {
            case .playing:
                return
            case .paused:
                if let s = session, let dev = device {
                    if !s.ioRunning {
                        resumeAfterCut(s, midTrack: true)
                        try dev.startIO(s.renderer)
                        s.ioRunning = true
                    }
                    state = .playing
                    startMonitor()
                } else {
                    try startFresh(resuming: true)   // 오래 멈춰 장치를 놓았다 → 다시 잡고 기억한 자리부터
                }
            case .stopped:
                try startFresh(resuming: false)
            }
        }
    }

    public func pause() throws {
        try ctl.sync {
            try requireFileMode()
            guard state == .playing, let s = session, let dev = device else { return }
            fadeOutForUserAction(s, beforeStop: true)
            try dev.stopIO()
            s.ioRunning = false
            state = .paused
            schedulePauseRelease()
        }
    }

    public func stop() throws {
        try ctl.sync { try stopLocked() }
    }

    public func next() throws {
        try ctl.sync {
            try requireFileMode()
            let n = currentIndexLocked() + 1
            guard n < queue.count else {
                try stopLocked()
                cursorIndex = 0
                cursorFrame = 0
                return
            }
            try jumpLocked(n)
        }
    }

    /// 대기열 index 번 곡(열 수 없으면 그 뒤 첫 곡)으로 건너뛴다. 실제로 간 곡 번호를 돌려준다.
    /// 장치 레이트가 같으면 장치를 놓지 않고 고리 버퍼만 비우고 새로 채운다. 다르면 레이트 전환 절차(장치는 계속 쥠).
    @discardableResult
    public func jump(to index: Int) throws -> Int {
        try ctl.sync {
            try requireFileMode()
            guard index >= 0, index < queue.count else {
                throw EngineError("jump: \(index)번은 대기열 밖(곡 \(queue.count)개, 0…\(max(0, queue.count - 1)))")
            }
            try jumpLocked(index)
            return currentIndexLocked()
        }
    }

    private func jumpLocked(_ index: Int) throws {
        if session != nil {
            try restart(at: index, sourceFrame: 0)
        } else {
            cursorIndex = index
            cursorFrame = 0
        }
    }

    public func seek(seconds: Double) throws {
        try ctl.sync {
            try requireFileMode()
            guard seconds >= 0, seconds.isFinite else { throw EngineError("seek 값이 잘못됨: \(seconds)") }
            if let s = session {
                let idx: Int
                let src: SourceFormat
                if let m = s.markers.current(at: s.ring.framesRead) {
                    idx = m.queueIndex
                    src = m.source
                } else {
                    idx = s.headIndex
                    src = try TrackDecoder.probe(URL(fileURLWithPath: queue.path(at: idx) ?? ""))
                }
                let frame = Int64((seconds * src.sampleRate).rounded())
                guard frame < src.lengthFrames else { throw EngineError("곡 길이(\(String(format: "%.2f", src.durationSec))초)를 넘음") }
                try restart(at: idx, sourceFrame: frame)
            } else {
                guard let p = queue.path(at: cursorIndex) else { throw EngineError("대기열이 비었습니다") }
                let src = try TrackDecoder.probe(URL(fileURLWithPath: p))
                let frame = Int64((seconds * src.sampleRate).rounded())
                guard frame < src.lengthFrames else { throw EngineError("곡 길이(\(String(format: "%.2f", src.durationSec))초)를 넘음") }
                cursorFrame = frame
            }
        }
    }

    public func status() -> PlayerStatus {
        ctl.sync { statusLocked() }
    }

    /// 프로세스를 끝내기 전에 부른다: 멈추고 장치를 처음대로 돌린다.
    public func shutdown() {
        ctl.sync { try? stopLocked() }
    }

    // MARK: - 소리 처리

    /// 소리 처리 설정을 통째로 바꾼다. 재생 중이면 지금 세션의 IOProc 에 곧바로 바꿔 끼운다(장치는 건드리지 않음).
    @discardableResult
    public func setDSP(_ s: DSPSettings) throws -> DSPStatus {
        try s.validate()
        return ctl.sync {
            dspSettings = s
            counters.clippedSamples.store(0, ordering: .relaxed)
            if let ss = session { installDSP(ss) }
            return dspStatusLocked()
        }
    }

    public func dspStatus() -> DSPStatus { ctl.sync { dspStatusLocked() } }

    /// 잘림 계수기만 0 으로(처리기는 바꾸지 않음). 지우기 전 값을 돌려준다.
    @discardableResult
    public func clearClips() -> Int {
        ctl.sync { counters.clippedSamples.exchange(0, ordering: .relaxed) }
    }

    /// 일시정지 뒤 장치를 놓기까지의 시간을 실행 중에 바꾼다(nil = 놓지 않음).
    /// 지금 일시정지 중이면 일시정지를 시작한 때부터 다시 잰다 — 이미 지났으면 곧바로 놓는다.
    public func setReleaseAfterPause(_ t: TimeInterval?) throws {
        if let t, !(t.isFinite && t >= 0) { throw EngineError("release_after_pause 값이 잘못됨: \(t)") }
        ctl.sync {
            releaseAfterPauseSec = t
            guard state == .paused, session != nil else {
                cancelPauseRelease()
                return
            }
            armPauseRelease()
        }
    }

    // MARK: - 장치 볼륨(volume·mute 명령)
    //
    // 장치 볼륨(kAudioDevicePropertyVolumeScalar)·음소거(kAudioDevicePropertyMute)를 쓴다 — 장치 쪽 볼륨이라 엔진이 보내는
    // 샘플은 그대로다. 엔진은 샘플에 곱하는 소프트 볼륨을 두지 않는다.
    // 엔진이 볼륨을 쓰는 곳은 이 두 함수뿐이다(재생 시작·멈춤·레이트 전환·놓기·되돌리기는 읽기만, 저장·복원 없음).
    // 장치를 쥐고 있지 않아도(멈춤·놓은 뒤) open 한 장치에 쓴다. 다른 프로세스가 독점 중이면 거절한다.

    /// open 한 장치의 볼륨·음소거(읽을 때마다 장치에서 새로).
    public func deviceVolume() throws -> DeviceVolumeStatus {
        try ctl.sync {
            guard let dev = device else { throw EngineError("장치를 먼저 open 하세요") }
            return volumeStatusLocked(dev)
        }
    }

    private func volumeBlockedReason(_ dev: any OutputDevice) -> String? {
        guard let owner = try? dev.hogOwner(), owner != -1, owner != getpid() else { return nil }
        let name = HAL.processName(owner).map { " \($0)" } ?? ""
        return "다른 프로세스(pid \(owner)\(name))가 장치를 독점 중 — 그동안 엔진은 볼륨·음소거를 바꾸지 않는다"
    }

    private func volumeStatusLocked(_ dev: any OutputDevice) -> DeviceVolumeStatus {
        DeviceVolumeStatus.summarize(dev.volumeElements(), maxStepUp: options.volumeMaxStepUp, blockedReason: volumeBlockedReason(dev))
    }

    private func volFmt(_ v: Double) -> String { String(format: "%.3f", v) }

    /// 장치 볼륨을 value(0…1)로. 주 볼륨(요소 0)이 있으면 그것, 없으면 채널 1·2 에 같은 값(좌우 차이는 버리고 notes 에 적는다).
    /// 한 번에 options.volumeMaxStepUp 넘게 올리는 요청은 거절(귀 보호 — 채널별이면 가장 많이 오르는 채널 기준). 내리는 것은 제한 없음.
    /// 쓴 뒤 다시 읽은 값을 돌려준다(장치가 단계로 반올림할 수 있다 — 바뀌거나 맞을 때까지 0.3초 기다린다).
    public func setDeviceVolume(_ value: Double) throws -> VolumeChangeResult {
        guard value.isFinite, value >= 0, value <= 1 else {
            throw EngineRejection("volume 의 value 는 0…1 사이 숫자여야 함: \(value)", code: "volume_out_of_range")
        }
        return try ctl.sync {
            guard let dev = device else { throw EngineError("장치를 먼저 open 하세요") }
            let els = dev.volumeElements()
            let before = DeviceVolumeStatus.summarize(els, maxStepUp: options.volumeMaxStepUp, blockedReason: volumeBlockedReason(dev))
            guard before.present, let used = before.elements else {
                throw EngineRejection("\(dev.identity.name) 에 볼륨 조절이 없음(kAudioDevicePropertyVolumeScalar 없음) — 소리 크기는 장치 쪽에서",
                                      code: "volume_unavailable")
            }
            guard before.settable else {
                throw EngineRejection("\(dev.identity.name) 가 볼륨을 바꿀 수 없다고 알림(settable false)", code: "volume_not_settable")
            }
            if let why = before.blockedReason { throw EngineRejection(why, code: "hogged_by_other") }
            let targets = els.filter { used.contains($0.element) && $0.scalar != nil }
            let cur = targets.map { Double($0.scalar!) }
            let lowest = cur.min() ?? 0
            let rise = cur.map { value - $0 }.max() ?? 0
            let step = options.volumeMaxStepUp
            if rise > step + 1e-6 {
                let allowed = min(1, lowest + step)
                throw EngineRejection(
                    "한 번에 올릴 수 있는 폭은 \(volFmt(step)) — 지금 \(volFmt(lowest)) 에서 \(volFmt(value)) 로(+\(volFmt(rise))) 올리려 함. "
                        + "이번에는 \(volFmt(allowed)) 까지(귀 보호, 내리는 것은 제한 없음)",
                    code: "volume_step_too_large",
                    details: ["current": DeviceVolumeStatus.round6(lowest), "max_allowed": DeviceVolumeStatus.round6(allowed), "max_step_up": step])
            }
            var notes: [String] = []
            if let ch = before.channels, ch.count == 2, abs(ch[0] - ch[1]) > 0.0005 {
                notes.append("좌우 차이(채널 1 \(volFmt(ch[0])) · 채널 2 \(volFmt(ch[1])))를 버리고 두 채널 모두 \(volFmt(value)) 로 맞춤")
            }
            for t in targets { try dev.setVolumeScalar(Float(value), element: t.element) }
            let old = Dictionary(uniqueKeysWithValues: targets.map { ($0.element, $0.scalar!) })
            var now = els
            _ = waitUntil(timeout: 0.3, interval: 0.005) {
                now = dev.volumeElements()
                return used.allSatisfy { e in
                    guard let v = now.first(where: { $0.element == e })?.scalar else { return false }
                    return abs(Double(v) - value) < 1e-4 || v != old[e]
                }
            }
            let after = DeviceVolumeStatus.summarize(now, maxStepUp: options.volumeMaxStepUp, blockedReason: volumeBlockedReason(dev))
            let readBack = used.compactMap { e in now.first(where: { $0.element == e })?.scalar.map(Double.init) }
            let changed = used.contains { e in now.first(where: { $0.element == e })?.scalar != old[e] }
            if changed, let off = readBack.first(where: { abs($0 - value) > 1e-4 }) {
                notes.append("장치가 값을 \(String(format: "%.4f", off)) 로 맞춤(장치의 단계로 반올림한 것으로 보임)")
            } else if !changed && cur.contains(where: { abs($0 - value) > 1e-4 }) {
                notes.append("0.3초 안에 장치 값이 바뀌지 않음 — 장치가 이 값을 받지 않았거나 같은 단계로 반올림했을 수 있음")
            }
            return VolumeChangeResult(requested: value, requestedMute: nil, before: before, volume: after, changed: changed, notes: notes)
        }
    }

    /// 음소거 걸기·풀기(kAudioDevicePropertyMute). 주 요소(0)에 있으면 그것, 없으면 채널 1·2.
    /// 풀 때는 지금 볼륨 그대로 소리가 난다(그 값은 응답 volume.scalar).
    public func setDeviceMute(_ on: Bool) throws -> VolumeChangeResult {
        try ctl.sync {
            guard let dev = device else { throw EngineError("장치를 먼저 open 하세요") }
            let els = dev.volumeElements()
            let before = DeviceVolumeStatus.summarize(els, maxStepUp: options.volumeMaxStepUp, blockedReason: volumeBlockedReason(dev))
            let targets = els.first(where: { $0.element == 0 && $0.mute != nil }).map { [$0] }
                ?? els.filter { ($0.element == 1 || $0.element == 2) && $0.mute != nil }
            guard !targets.isEmpty else {
                throw EngineRejection("\(dev.identity.name) 에 음소거(kAudioDevicePropertyMute)가 없음", code: "mute_unavailable")
            }
            guard targets.allSatisfy(\.muteSettable) else {
                throw EngineRejection("\(dev.identity.name) 가 음소거를 바꿀 수 없다고 알림(settable false)", code: "mute_not_settable")
            }
            if let why = before.blockedReason { throw EngineRejection(why, code: "hogged_by_other") }
            for t in targets { try dev.setMute(on, element: t.element) }
            var now = els
            _ = waitUntil(timeout: 0.3, interval: 0.005) {
                now = dev.volumeElements()
                return targets.allSatisfy { t in now.first(where: { $0.element == t.element })?.mute == on }
            }
            let after = DeviceVolumeStatus.summarize(now, maxStepUp: options.volumeMaxStepUp, blockedReason: volumeBlockedReason(dev))
            let changed = targets.contains { t in now.first(where: { $0.element == t.element })?.mute != t.mute }
            var notes: [String] = []
            if after.mute != on { notes.append("0.3초 안에 음소거가 \(on ? "걸리지" : "풀리지") 않음") }
            if !on, after.mute == false, let sc = after.scalar { notes.append("지금 볼륨 \(volFmt(sc)) 로 소리가 난다") }
            return VolumeChangeResult(requested: nil, requestedMute: on, before: before, volume: after, changed: changed, notes: notes)
        }
    }

    /// 주파수 응답(화면 그래프용). settings 를 주지 않으면 지금 설정, rate 를 주지 않으면 지금 장치 레이트(없으면 48k).
    public func dspResponse(settings: DSPSettings? = nil, sampleRate: Double? = nil, freqs: [Double]? = nil, points: Int = 200,
                            perBand: Bool = false) -> DSPResponse {
        let (s, r) = ctl.sync { (settings ?? dspSettings, sampleRate ?? session?.deviceRate ?? 48000) }
        let f = freqs ?? DSPAnalysis.logFrequencies(20, min(20_000, r * 0.4999), count: max(2, min(points, 4096)))
        return DSPAnalysis.response(s, sampleRate: r, freqs: f, perBand: perBand)
    }

    private func installDSP(_ s: Session) {
        let p = DSPProcessor.make(settings: dspSettings, sampleRate: s.deviceRate, channels: s.channels,
                                  outputBits: s.quantBits, counters: counters)
        s.renderer.installDSP(p)
        s.dspLabels = p?.labels ?? []
        s.dspNotes = p?.notes ?? []
    }

    private func dspStatusLocked() -> DSPStatus {
        let rate = session?.deviceRate ?? 48000
        let installed = session?.renderer.dspInstalled ?? false
        return DSPStatus(
            settings: dspSettings,
            active: session?.dspLabels ?? dspSettings.activeLabels(),
            installed: installed,
            sampleRate: session?.deviceRate,
            outputBits: installed ? session?.quantBits : nil,
            ditherActive: installed && dspSettings.dither,
            clippedSamples: counters.clippedSamples.load(ordering: .relaxed),
            maxEqGainDb: DSPAnalysis.maxEqGainDb(dspSettings.eq, sampleRate: rate),
            suggestedHeadroomDb: DSPAnalysis.suggestedHeadroomDb(dspSettings.eq, sampleRate: rate),
            notes: session?.dspNotes ?? [])
    }

    // MARK: - 페이드

    private func requireFileMode() throws {
        if mode == .live {
            throw EngineRejection("거절: 입력 장치 길(live) 중 — 파일 재생 명령은 live_stop 뒤에", code: "live_mode")
        }
    }

    /// 이 세션에서 사용자 조작 페이드를 쓰나: 소리 처리가 끼워져 있거나 입력 장치 길이면 늘, 아니면 선택(--fade-on-user-actions)
    private func userFade(_ s: Session) -> Bool {
        s.renderer.fadeFrames > 0 && (options.fadeOnUserActions || s.renderer.dspInstalled || s.live != nil)
    }

    /// 사용자 조작 앞: 들리는 소리를 짧게 줄여 끄고 무음으로 둔다. beforeStop 이면(IO 를 멈추기 전)
    /// 줄인 끝이 장치 버퍼 밖으로 나갈 때까지(tailFrames) 더 기다린다.
    private func fadeOutForUserAction(_ s: Session, beforeStop: Bool) {
        guard s.ioRunning, userFade(s) else { return }
        s.muted = true
        let r = s.renderer.fadeOutAndMute(ioRunning: true, timeout: options.fadeMs / 1000 + 0.3)
        if r == .faded && beforeStop {
            let start = counters.framesOut.load(ordering: .acquiring)
            _ = waitUntil(timeout: Double(s.tailFrames) / s.deviceRate + 0.3, interval: 0.001) {
                counters.framesOut.load(ordering: .acquiring) - start >= s.tailFrames
            }
        }
    }

    /// 끊은 뒤 다시 소리를 낸다. 곡 중간에서 시작하면(seek·일시정지 뒤 재생 따위) 짧게 키우고,
    /// 곡 첫머리면 페이드 없이 원래 크기로(곡 첫머리는 원래 이어지는 자리가 아니므로).
    private func resumeAfterCut(_ s: Session, midTrack: Bool) {
        if midTrack && userFade(s) {
            s.renderer.resumeAudio(fade: true)
            s.muted = false
        } else if s.muted {
            s.renderer.resumeAudio(fade: false)
            s.muted = false
        }
    }

    private func makeRenderer(ring: SampleRing, feed: FeedState, encoding: SampleEncoding, deviceChannels: Int,
                              prefill: Int, quantBits: Int, rate: Double, live: Bool) -> Renderer {
        Renderer(ring: ring, feed: feed, counters: counters, encoding: encoding, deviceChannels: deviceChannels,
                 prefillFrames: prefill, quantBits: quantBits,
                 fadeFrames: max(0, Int((rate * options.fadeMs / 1000).rounded())),
                 crossfadeFrames: max(0, Int((rate * options.dspCrossfadeMs / 1000).rounded())),
                 warmupFrames: max(0, Int((rate * options.dspWarmupMs / 1000).rounded())),
                 rebufferOnUnderrun: live, roundToBits: live)
    }

    // MARK: - 세션

    private func currentIndexLocked() -> Int {
        if let s = session {
            return s.markers.current(at: s.ring.framesRead)?.queueIndex ?? s.headIndex
        }
        return cursorIndex
    }

    private func collectSkipped(_ p: Producer) {
        for t in p.skipped where !skipped.contains(where: { $0.index == t.index && $0.path == t.path }) {
            skipped.append(t)
        }
        if let e = p.lastError { lastError = e }
    }

    private func launchProducer(_ s: Session, start: Producer.Start) {
        let np = Producer(ring: s.ring, feed: s.feed, markers: s.markers, queue: queue, caps: s.caps,
                          deviceRate: s.deviceRate, chunk: options.chunkFrames, start: start,
                          preferNonMixable: options.preferIntegerMode)
        s.producer = np
        s.drainMark = nil
        np.launch()
    }

    /// index 부터 열 수 있는 첫 곡을 찾는다.
    private func firstPlayable(from index: Int, caps: DeviceCapabilities, currentPhysical: PCMFormat?)
        -> (index: Int, decoder: TrackDecoder, plan: OutputPlan)? {
        var i = index
        while let path = queue.path(at: i) {
            do {
                let url = URL(fileURLWithPath: path)
                let src = try TrackDecoder.probe(url)
                let plan = try OutputPlanner.plan(source: src, caps: caps, currentPhysical: currentPhysical,
                                                  preferNonMixable: options.preferIntegerMode)
                let d = try TrackDecoder(url: url, outputRate: plan.resample ? plan.deviceRate : nil)
                return (i, d, plan)
            } catch {
                if !skipped.contains(where: { $0.index == i }) {
                    skipped.append(SkippedTrack(index: i, path: path, reason: "\(error)"))
                }
                i += 1
            }
        }
        return nil
    }

    /// stopped(또는 오래 멈춰 장치를 놓은 paused)에서 재생을 시작한다.
    private func startFresh(resuming: Bool) throws {
        guard device != nil else { throw EngineError("장치를 먼저 open 하세요") }
        guard queue.count > 0 else { throw EngineError("대기열이 비었습니다(load 먼저)") }
        state = .playing
        do {
            try startSession(index: cursorIndex, sourceFrame: cursorFrame)
            released = false
        } catch {
            lastError = "\(error)"
            releaseDevice()
            state = resuming ? .paused : .stopped
            throw error
        }
        startMonitor()
    }

    /// 장치를 맞추고 새 세션을 연다. state 가 playing 이면 IO 도 시작한다.
    private func startSession(index: Int, sourceFrame: Int64) throws {
        guard let dev = device else { throw EngineError("장치 없음") }
        let caps = try dev.capabilities()
        guard let (idx, decoder, plan) = firstPlayable(from: index, caps: caps, currentPhysical: try? dev.physicalFormat()) else {
            throw EngineError("재생할 수 있는 곡이 없음")
        }
        if sourceFrame > 0 && idx == index { try decoder.seek(toSourceFrame: sourceFrame) }
        let effectiveFrame = idx == index ? sourceFrame : 0

        if held == nil { try acquire(dev) }
        try configure(dev, plan: plan)

        let virt = try dev.virtualFormat()
        guard let enc = SampleEncoding(virt) else {
            throw EngineError("장치 가상 형식 \(virt.label) 은 이번 판에서 쓸 수 없음")
        }
        let rate = plan.deviceRate
        let ch = decoder.source.channels
        let ring = SampleRing(channels: ch, capacityFrames: max(Int(rate * options.ringSeconds), options.chunkFrames * 4))
        let feed = FeedState()
        let quantBits = quantBitsFor(dev, enc)
        let renderer = makeRenderer(ring: ring, feed: feed, encoding: enc, deviceChannels: virt.channels,
                                    prefill: max(1, Int(rate * options.prefillSeconds)), quantBits: quantBits, rate: rate, live: false)
        let timing = dev.ioTiming()
        let s = Session(ring: ring, feed: feed, renderer: renderer, deviceRate: rate, channels: ch, encoding: enc,
                        quantBits: quantBits, caps: caps, tailFrames: timing.tailFrames + Int(rate * 0.02), headIndex: idx)
        installDSP(s)
        let startOut = Int((Double(effectiveFrame) * decoder.outputRate / decoder.source.sampleRate).rounded())
        renderer.gate = .buffering
        session = s
        launchProducer(s, start: .track(decoder, index: idx, startFrame: startOut))
        if effectiveFrame > 0 { resumeAfterCut(s, midTrack: true) }   // 곡 중간부터면 짧게 키운다
        if state == .playing {
            try dev.startIO(renderer)
            s.ioRunning = true
        }
    }

    /// 소리 처리·페이드 출력 단이 줄이는 비트: IOProc 가 정수면 그 깊이, float32 면 물리 정수 깊이(최대 24)
    private func quantBitsFor(_ dev: any OutputDevice, _ enc: SampleEncoding) -> Int {
        let physBits: Int = {
            guard let p = try? dev.physicalFormat(), p.isSignedInteger, !p.isFloat else { return 24 }
            return p.bitsPerChannel
        }()
        return enc == .float32 ? min(24, physBits) : enc.exactBits
    }

    /// 같은 장치 설정으로 이을 수 있으면 고리 버퍼만 비우고 새로 채운다. 아니면 장치를 다시 맞춘다.
    private func restart(at index: Int, sourceFrame: Int64) throws {
        guard let s = session, let dev = device else { return }
        guard let (idx, decoder, plan) = firstPlayable(from: index, caps: s.caps, currentPhysical: try? dev.physicalFormat()) else {
            try stopLocked()
            throw EngineError("재생할 수 있는 곡이 없음")
        }
        guard ratesEqual(plan.deviceRate, s.deviceRate), decoder.source.channels == s.channels else {
            try switchSession(to: idx, sourceFrame: idx == index ? sourceFrame : 0, userAction: true)
            return
        }
        let frame = idx == index ? sourceFrame : 0
        if frame > 0 { try decoder.seek(toSourceFrame: frame) }

        fadeOutForUserAction(s, beforeStop: false)
        s.renderer.gate = .silent
        if let p = s.producer {
            p.cancelAndJoin()
            collectSkipped(p)
        }
        s.renderer.consumeLock.withLock { _ in s.ring.reset() }
        s.markers.reset()
        s.feed.state = .idle
        let startOut = Int((Double(frame) * decoder.outputRate / decoder.source.sampleRate).rounded())
        s.headIndex = idx
        launchProducer(s, start: .track(decoder, index: idx, startFrame: startOut))
        s.renderer.gate = .buffering
        if s.ioRunning { resumeAfterCut(s, midTrack: frame > 0) }   // 일시정지 중이면 play 가 다시 켠다
    }

    /// 지금 세션을 닫고(장치는 쥔 채) 다른 레이트·채널로 새 세션을 연다.
    /// userAction 이면(jump·seek·load) 끊기 전에 페이드 아웃. 곡이 저절로 끝나 넘어갈 때는 고리 버퍼가 이미 비어 페이드가 없다.
    private func switchSession(to index: Int, sourceFrame: Int64, userAction: Bool) throws {
        if let s = session {
            if userAction { fadeOutForUserAction(s, beforeStop: true) }
            if s.ioRunning, let dev = device { try? dev.stopIO() }
            s.ioRunning = false
            if let p = s.producer {
                p.cancelAndJoin()
                collectSkipped(p)
            }
            session = nil
        }
        try startSession(index: index, sourceFrame: sourceFrame)
    }

    private func stopLocked() throws {
        monitor?.cancel()
        monitor = nil
        cancelPauseRelease()
        if let s = session, let lv = s.live {
            fadeOutForUserAction(s, beforeStop: true)
            if lv.inputRunning { try? lv.input.stopInput() }
            lv.inputRunning = false
            if s.ioRunning, let dev = device { try? dev.stopIO() }
            s.ioRunning = false
            session = nil
        }
        if mode == .live {
            mode = .file
            liveInput = nil
        }
        if let s = session {
            let idx = s.markers.current(at: s.ring.framesRead)?.queueIndex ?? s.headIndex
            fadeOutForUserAction(s, beforeStop: true)
            if s.ioRunning, let dev = device { try? dev.stopIO() }
            s.ioRunning = false
            if let p = s.producer {
                p.cancelAndJoin()
                collectSkipped(p)
            }
            session = nil
            cursorIndex = idx
            cursorFrame = 0
        }
        releaseDevice()
        released = false
        state = .stopped
    }

    // MARK: - 오래 멈추면 장치 놓기

    /// 일시정지가 시작될 때 부른다.
    private func schedulePauseRelease() {
        pausedAt = Date()
        armPauseRelease()
    }

    /// pausedAt 에서 releaseAfterPauseSec 뒤에 장치를 놓도록 타이머를 건다(이미 지났으면 곧바로).
    private func armPauseRelease() {
        pauseTimer?.cancel()
        pauseTimer = nil
        guard let t = releaseAfterPauseSec, t >= 0 else { return }
        let remaining = t - Date().timeIntervalSince(pausedAt ?? Date())
        if remaining <= 0 {
            releaseAfterLongPause()
            return
        }
        let item = DispatchWorkItem { [weak self] in self?.releaseAfterLongPause() }
        pauseTimer = item
        ctl.asyncAfter(deadline: .now() + remaining, execute: item)
    }

    private func cancelPauseRelease() {
        pauseTimer?.cancel()
        pauseTimer = nil
    }

    /// ctl 에서 돈다. 일시정지 중이면 위치를 기억하고 세션을 닫은 뒤 장치를 처음대로 돌린다(state 는 paused 그대로).
    private func releaseAfterLongPause() {
        pauseTimer = nil
        guard state == .paused, let s = session else { return }
        let pos = s.ring.framesRead
        if let m = s.markers.current(at: pos) {
            let outFrames = m.startFrame + max(0, pos - m.ringStart)
            var src = Int64((Double(outFrames) * m.source.sampleRate / m.outputRate).rounded())
            if src >= m.source.lengthFrames { src = max(0, m.source.lengthFrames - 1) }
            cursorIndex = m.queueIndex
            cursorFrame = src
        } else {
            cursorIndex = s.headIndex
            cursorFrame = 0
        }
        if s.ioRunning, let dev = device { try? dev.stopIO() }
        s.ioRunning = false
        if let p = s.producer {
            p.cancelAndJoin()
            collectSkipped(p)
        }
        session = nil
        releaseDevice()
        released = true
        let t = releaseAfterPauseSec ?? 0
        notes.append("일시정지 \(String(format: "%g", t))초 → 장치를 놓음(hog 풀고 레이트·형식 되돌림). 위치 기억: \(cursorIndex)번 곡 \(cursorFrame) 프레임")
    }

    // MARK: - 장치 쥐기·맞추기·돌려놓기

    private func writeHoldRecord() {
        guard let url = options.stateFile, var r = holdRecord else { return }
        r.writtenAt = isoTime(Date())
        holdRecord = r
        do { try CrashRecovery.write(r, to: url) } catch {
            if !warnings.contains(where: { $0.hasPrefix("상태 파일") }) {
                warnings.append("상태 파일을 쓰지 못함(\(url.path)): \(error) — 비정상 종료 뒤 되돌리기가 안 됨")
            }
        }
    }

    private func acquire(_ dev: any OutputDevice) throws {
        var h = Held()
        h.savedRate = try? dev.nominalSampleRate()
        h.savedPhysical = try? dev.physicalFormat()
        h.savedVirtual = try? dev.virtualFormat()
        warnings = []
        notes = []

        if let owner = try? dev.hogOwner(), owner != -1, owner != getpid() {
            throw EngineError("장치를 다른 프로세스가 독점(hog) 중: pid \(owner) \(HAL.processName(owner) ?? "") — 그 앱을 멈춘 뒤 다시")
        }
        // 장치를 바꾸기 전에 원래 값을 적어 둔다(비정상 종료 뒤 되돌리기용)
        holdRecord = DeviceHoldRecord(engineVersion: EngineInfo.version, pid: getpid(), writtenAt: "",
                                      deviceUID: dev.identity.uid, deviceName: dev.identity.name,
                                      savedRate: h.savedRate, savedPhysical: h.savedPhysical, savedVirtual: h.savedVirtual,
                                      savedMixing: nil, mixingChanged: false, hogRequested: true)
        writeHoldRecord()
        do {
            h.hogAcquired = try dev.acquireHog() == getpid()
            if !h.hogAcquired { warnings.append("hog 를 요청했지만 소유자가 이 프로세스가 아님") }
        } catch {
            warnings.append("hog(독점) 실패: \(error)")
        }
        held = h   // 여기서부터는 실패해도 releaseDevice 가 돌려놓는다

        let m = dev.mixing()
        if m.present {
            held?.savedMixing = m.value
            if m.value == true {
                if m.settable {
                    holdRecord?.savedMixing = m.value
                    holdRecord?.mixingChanged = true
                    writeHoldRecord()
                    do {
                        try dev.setMixing(false)
                        held?.mixingChanged = true
                    } catch {
                        notes.append("믹싱 끄기 실패: \(error)")
                    }
                } else {
                    notes.append("장치가 믹싱 끄기를 허용하지 않음(hog 로 독점했으면 다른 소리는 섞이지 않음)")
                }
            }
        } else {
            notes.append(options.preferIntegerMode
                ? "장치에 믹싱 속성(kAudioDevicePropertySupportsMixing)이 없음 → 믹싱불가 물리 형식(정수 모드)으로 믹싱을 끔"
                : "장치에 믹싱 속성(kAudioDevicePropertySupportsMixing)이 없음")
        }

        for v in dev.volumes() where abs(v.scalar - 1.0) > 1e-6 {
            warnings.append("장치 볼륨 스칼라(요소 \(v.element))가 \(String(format: "%.3f", v.scalar)) — 1.0 이 아님. 장치 안에서 소리가 줄 수 있음(값은 바꾸지 않았음)")
        }
    }

    /// 설정을 요청하고 확인한다(DeviceOps.requestAndConfirm). 알림이 오지 않았으면 경고를 남긴다. 걸린 초를 돌려준다.
    @discardableResult
    private func requestAndConfirm(_ dev: any OutputDevice, _ kind: WatchedProperty, what: String, timeout: TimeInterval,
                                   request: () throws -> Void, matches: () throws -> Bool) throws -> TimeInterval {
        let r = try DeviceOps.requestAndConfirm(dev, kind, what: what, timeout: timeout, request: request, matches: matches)
        if !r.notified { warnings.append("\(what): 값은 바뀐 것으로 읽히나 HAL 변경 알림이 오지 않음") }
        return r.seconds
    }

    private func configure(_ dev: any OutputDevice, plan: OutputPlan) throws {
        let rate = plan.deviceRate
        if !ratesEqual(try dev.nominalSampleRate(), rate) {
            holdRecord?.touchedRates.append(rate)
            writeHoldRecord()
            let dt = try requestAndConfirm(dev, .nominalRate, what: "장치 레이트 → \(rateLabel(rate))", timeout: options.rateSwitchTimeout,
                                           request: { try dev.requestNominalSampleRate(rate) },
                                           matches: { ratesEqual(try dev.nominalSampleRate(), rate) })
            lastRateSwitchMs = dt * 1000
        }

        if let want = plan.physical {
            let curP = try dev.physicalFormat()
            if !curP.sameLayout(as: want) || !ratesEqual(curP.sampleRate, rate) {
                holdRecord?.touchedPhysicals.append(want.withRate(rate))
                writeHoldRecord()
                do {
                    try requestAndConfirm(dev, .physicalFormat, what: "물리 형식 → \(want.label)", timeout: options.formatSwitchTimeout,
                                          request: { try dev.requestPhysicalFormat(want.withRate(rate)) },
                                          matches: {
                                              let p = try dev.physicalFormat()
                                              return p.sameLayout(as: want) && ratesEqual(p.sampleRate, rate)
                                          })
                } catch {
                    warnings.append("물리 형식 바꾸기 실패: \(error)")
                }
            }
        } else {
            warnings.append("\(rateLabel(rate)) 에서 고를 물리 형식 후보가 없음 — 지금 형식 그대로")
        }

        // 믹싱불가 물리 형식을 골랐거나 믹싱 속성으로 믹싱을 껐으면, 가상 형식도 같은 정수로 맞춘다(정수 모드).
        // 안 되면 IOProc 는 float32 로 쓴다(24비트 이하 원본은 그래도 값 그대로).
        let phys = try dev.physicalFormat()
        let integerWanted = options.preferIntegerMode && (phys.isNonMixable || dev.mixing().value == false)
        if integerWanted, phys.isSignedInteger, let physEnc = SampleEncoding(phys) {
            let curV = try dev.virtualFormat()
            if SampleEncoding(curV) != physEnc {
                let opts = (try? dev.availableVirtualFormats()) ?? []
                if let o = opts.first(where: { SampleEncoding($0.format) == physEnc && $0.format.channels == phys.channels
                                             && $0.accepts(rate: rate) }) {
                    let want = o.format.withRate(rate)
                    holdRecord?.touchedVirtuals.append(want)
                    writeHoldRecord()
                    do {
                        try requestAndConfirm(dev, .virtualFormat, what: "가상 형식 → \(want.label)", timeout: options.formatSwitchTimeout,
                                              request: { try dev.requestVirtualFormat(want) },
                                              matches: { SampleEncoding(try dev.virtualFormat()) == physEnc })
                    } catch {
                        notes.append("정수 가상 형식(\(want.label)) 실패 → IOProc 는 float32 로 씀: \(error)")
                    }
                } else {
                    notes.append("장치가 정수 가상 형식을 내주지 않음 → IOProc 는 float32 로 씀")
                }
            }
        }
    }

    private func releaseDevice() {
        guard let h = held, let dev = device else {
            held = nil
            if holdRecord != nil, let url = options.stateFile { CrashRecovery.remove(url) }
            holdRecord = nil
            return
        }
        held = nil
        var failed = false
        if h.mixingChanged, let m = h.savedMixing {
            do { try dev.setMixing(m) } catch { warnings.append("믹싱 되돌리기 실패: \(error)"); failed = true }
        }
        if let r = h.savedRate, let cur = try? dev.nominalSampleRate(), !ratesEqual(cur, r) {
            do {
                try requestAndConfirm(dev, .nominalRate, what: "레이트 되돌리기 → \(rateLabel(r))", timeout: options.rateSwitchTimeout,
                                      request: { try dev.requestNominalSampleRate(r) },
                                      matches: { ratesEqual(try dev.nominalSampleRate(), r) })
            } catch { warnings.append("레이트 되돌리기 실패: \(error)"); failed = true }
        }
        if let p = h.savedPhysical, let cur = try? dev.physicalFormat(), !(cur.sameLayout(as: p) && ratesEqual(cur.sampleRate, p.sampleRate)) {
            do {
                try requestAndConfirm(dev, .physicalFormat, what: "물리 형식 되돌리기 → \(p.label)", timeout: options.formatSwitchTimeout,
                                      request: { try dev.requestPhysicalFormat(p) },
                                      matches: { (try dev.physicalFormat()).sameLayout(as: p) })
            } catch { warnings.append("물리 형식 되돌리기 실패: \(error)"); failed = true }
        }
        if let v = h.savedVirtual, let cur = try? dev.virtualFormat(), SampleEncoding(cur) != SampleEncoding(v) {
            do { try dev.requestVirtualFormat(v) } catch { notes.append("가상 형식 되돌리기 실패: \(error)") }
        }
        if h.hogAcquired {
            do { try dev.releaseHog() } catch { warnings.append("hog 놓기 실패: \(error)"); failed = true }
        }
        // 다 되돌렸으면 상태 파일을 지운다. 실패가 있으면 남겨 다음에 켤 때 다시 보게 한다.
        if let url = options.stateFile {
            if failed {
                warnings.append("장치를 다 되돌리지 못해 상태 파일을 남김(\(url.lastPathComponent)) — 다음에 켤 때 다시 되돌리기를 시도")
            } else {
                CrashRecovery.remove(url)
            }
        }
        holdRecord = nil
    }

    // MARK: - 감시(곡 끝·레이트 전환)

    private func startMonitor() {
        guard monitor == nil else { return }
        let t = DispatchSource.makeTimerSource(queue: ctl)
        t.schedule(deadline: .now(), repeating: options.monitorInterval)
        t.setEventHandler { [weak self] in self?.tick() }
        t.resume()
        monitor = t
    }

    private func tick() {
        tickCount &+= 1
        if tickCount % 200 == 0 { session?.renderer.drainDSPGarbage() }
        if mode == .live {
            liveTick()
            return
        }
        guard state == .playing, let s = session else { return }
        let fs = s.feed.state
        guard fs == .finishedQueue || fs == .awaitingReconfigure, s.ring.availableToRead == 0 else {
            s.drainMark = nil
            return
        }
        // 고리 버퍼가 비었다. IOProc 가 그 뒤로 tailFrames 만큼 무음을 더 내보내면
        // 마지막 음원 샘플이 장치 밖으로 다 나갔다고 본다.
        let out = counters.framesOut.load(ordering: .acquiring)
        guard let mark = s.drainMark else {
            s.drainMark = out
            return
        }
        guard out - mark >= s.tailFrames else { return }
        if let p = s.producer { collectSkipped(p) }
        if fs == .finishedQueue {
            try? stopLocked()
            cursorIndex = 0
            cursorFrame = 0
            notes.append("대기열 끝")
        } else if let next = s.producer?.pendingIndex {
            do {
                try switchSession(to: next, sourceFrame: 0, userAction: false)
            } catch {
                lastError = "\(error)"
                try? stopLocked()
            }
        }
    }

    // MARK: - 시험용

    /// kill -9 흉내(시험 전용): 장치를 돌려놓지 않고 상태 파일도 지우지 않은 채 이 Player 를 버린다.
    func abandonWithoutCleanupForTesting() {
        ctl.sync {
            monitor?.cancel()
            monitor = nil
            cancelPauseRelease()
            if let s = session {
                if let p = s.producer { p.cancelAndJoin() }
                s.ioRunning = false
            }
            session = nil
            held = nil
            holdRecord = nil
            state = .stopped
        }
    }

    // MARK: - 상태

    private func statusLocked() -> PlayerStatus {
        var st = PlayerStatus(
            state: state.rawValue, mode: mode.rawValue, engineVersion: EngineInfo.version, enginePid: EngineInfo.pid,
            engineStartedAt: EngineInfo.startedAtText, device: device?.identity, deviceHeld: held != nil,
            released: released, releaseAfterPauseSec: releaseAfterPauseSec,
            queue: queue.all, track: nil, sourceFormat: nil,
            deviceFormat: nil, bitPerfect: nil, notBitPerfectReasons: [], warnings: warnings, notes: notes,
            underruns: counters.underruns.load(ordering: .relaxed),
            underrunFrames: counters.underrunFrames.load(ordering: .relaxed),
            framesOut: counters.framesOut.load(ordering: .relaxed),
            audioFramesOut: counters.audioFramesOut.load(ordering: .relaxed),
            ioCallbacks: counters.callbacks.load(ordering: .relaxed),
            bufferedFrames: 0, decoderState: nil, lastRateSwitchMs: lastRateSwitchMs, skipped: skipped, lastError: lastError,
            dsp: session?.dspLabels ?? dspSettings.activeLabels(), dspDetail: dspStatusLocked(),
            stateFile: options.stateFile?.path, recovery: recovery, fade: fadeStatusLocked(), live: nil)
        guard let dev = device else { return st }
        st.deviceVolume = volumeStatusLocked(dev)
        if let s = session, let lv = s.live {
            st.bufferedFrames = s.ring.availableToRead
            let phys = try? dev.physicalFormat()
            let rate = try? dev.nominalSampleRate()
            st.deviceFormat = DeviceFormatStatus(
                nominalRate: rate, physical: phys, virtual: try? dev.virtualFormat(),
                ioprocEncoding: s.encoding.label, hogOwnedByUs: (try? dev.hogOwner()) == getpid(),
                mixing: dev.mixing().value, volume: dev.volumes(), tailFrames: s.tailFrames)
            var reasons = ["입력 장치 길(루프백)을 거침: 입력 장치가 내준 float32 를 정수로 바꿔 내보내고, 클럭 차는 프레임을 넣거나 빼서 맞춘다"]
            if !s.dspLabels.isEmpty { reasons.append("소리 처리 켜짐: \(s.dspLabels.joined(separator: ", "))") }
            if !(held?.hogAcquired ?? false) { reasons.append("hog(독점)를 얻지 못함: 다른 앱 소리가 섞이면 값이 바뀜") }
            st.notBitPerfectReasons = reasons
            st.bitPerfect = false
            st.live = liveStatus(s, lv)
            return st
        }
        if let s = session {
            st.bufferedFrames = s.ring.availableToRead
            st.decoderState = s.feed.label
            let phys = try? dev.physicalFormat()
            let rate = try? dev.nominalSampleRate()
            st.deviceFormat = DeviceFormatStatus(
                nominalRate: rate, physical: phys, virtual: try? dev.virtualFormat(),
                ioprocEncoding: s.encoding.label, hogOwnedByUs: (try? dev.hogOwner()) == getpid(),
                mixing: dev.mixing().value, volume: dev.volumes(), tailFrames: s.tailFrames)
            let pos = s.ring.framesRead
            if let m = s.markers.current(at: pos) {
                let posFrames = m.startFrame + max(0, pos - m.ringStart)
                st.track = TrackStatus(index: m.queueIndex, path: m.source.path,
                                       positionSec: Double(posFrames) / m.outputRate, durationSec: m.source.durationSec,
                                       positionFrames: posFrames, outputRate: m.outputRate, resampled: m.resampled,
                                       resamplerNote: m.resampled ? m.resamplerNote : nil,
                                       gainDb: m.gainDb == 0 ? nil : m.gainDb)
                st.sourceFormat = m.source
                let reasons = BitPerfect.reasons(source: m.source, outputRate: m.outputRate, resampled: m.resampled,
                                                 deviceRate: rate, physical: phys, encoding: s.encoding,
                                                 dspNames: s.dspLabels, exclusive: held?.hogAcquired ?? false,
                                                 trackGainDb: m.gainDb)
                st.notBitPerfectReasons = reasons
                st.bitPerfect = reasons.isEmpty
                if s.encoding != .float32 {
                    st.notes.append("정수 모드: IOProc 가 장치 정수 형식(\(s.encoding.label))으로 직접 씀(HAL 이 섞지 않음)")
                } else {
                    st.notes.append("IOProc 는 float32 로 쓰고 HAL·드라이버가 장치 정수 형식으로 바꿈(24비트 이하 원본은 값 그대로라는 것은 엔진 쪽 시험으로만 확인, 드라이버 변환은 실기 미검증)")
                }
            }
        } else if let p = queue.path(at: cursorIndex) {
            let src = try? TrackDecoder.probe(URL(fileURLWithPath: p))
            st.track = TrackStatus(index: cursorIndex, path: p,
                                   positionSec: src.map { Double(cursorFrame) / $0.sampleRate } ?? 0,
                                   durationSec: src?.durationSec ?? 0, positionFrames: Int(cursorFrame),
                                   outputRate: src?.sampleRate ?? 0, resampled: false, resamplerNote: nil)
            st.sourceFormat = src
        }
        return st
    }

    private func fadeStatusLocked() -> FadeStatus {
        let active = session.map { userFade($0) } ?? (options.fadeMs > 0 && options.fadeOnUserActions)
        let ms = String(format: "%g", options.fadeMs)
        let note: String
        if options.fadeMs <= 0 {
            note = "페이드 끔(--fade-ms 0): 사용자 조작은 그 자리에서 바로 끊는다(딸깍이 날 수 있음)"
        } else if options.fadeOnUserActions {
            note = "사용자 조작(seek·jump·next·pause·play·stop·장치를 쥔 load) 앞뒤 약 \(ms)ms 를 줄이고 키운다 — 그 프레임(faded_frames)은 원본과 다른 값이다. 그 밖의 구간과 저절로 넘어가는 곡 경계(틈 없는 이음)는 그대로"
        } else {
            note = "비트 그대로 재생에서는 사용자 조작에도 페이드를 넣지 않는다(끊는 자리에서 딸깍이 날 수 있음). 소리 처리가 켜져 있거나 입력 장치 길이면 \(ms)ms 페이드를 넣는다"
        }
        return FadeStatus(fadeMs: options.fadeMs, onUserActions: options.fadeOnUserActions, activeNow: active,
                          dspCrossfadeMs: options.dspCrossfadeMs, dspWarmupMs: options.dspWarmupMs,
                          fadedFrames: counters.fadedFrames.load(ordering: .relaxed),
                          dspCrossfadeFrames: counters.dspCrossfadeFrames.load(ordering: .relaxed), note: note)
    }

    private func liveStatus(_ s: Session, _ lv: LiveSession) -> LiveStatus {
        let b = lv.bridge
        let ins = b.inserted.load(ordering: .relaxed)
        let drop = b.dropped.load(ordering: .relaxed)
        let err = b.errorMs
        let ppm = b.ppmEstimate
        let last = b.lastInputTime
        let stalled = lv.inputRunning && MonoClock.now() - (last == 0 ? lv.startedAt : last) > 0.2
        var notes: [String] = []
        if b.overflowFrames.load(ordering: .relaxed) > 0 {
            notes.append("고리 버퍼가 넘쳐 입력을 버린 적이 있음(출력이 멈췄거나 늦음)")
        }
        notes.append("드리프트 보정 자리 근처 값은 원본과 다르다(넣을 때 앞뒤 평균을 끼우고, 뺄 때 이웃 두 프레임을 평균 하나로)")
        return LiveStatus(
            inputUid: lv.input.identity.uid, inputName: lv.input.identity.name, inputRate: lv.inputRate,
            inputChannels: lv.inputChannels, usedChannels: s.channels,
            targetLatencyMs: Double(lv.targetFrames) / lv.inputRate * 1000,
            bufferedMs: Double(s.ring.availableToRead) / lv.inputRate * 1000,
            driftLocked: b.locked, driftErrorMs: err.isNaN ? nil : err,
            driftCorrections: ins + drop, driftInsertedFrames: ins, driftDroppedFrames: drop,
            driftPpmEstimate: ppm.isNaN ? nil : ppm,
            inputOverflowFrames: b.overflowFrames.load(ordering: .relaxed),
            inputFrames: b.inputFrames.load(ordering: .relaxed), inputCallbacks: b.callbacks.load(ordering: .relaxed),
            inputSilent: Double(b.silentRunFrames.load(ordering: .relaxed)) >= lv.inputRate * 0.5,
            inputStalled: stalled, rebuffers: s.renderer.rebuffers.load(ordering: .relaxed),
            rateChanges: liveRateChanges, notes: notes)
    }

    // MARK: - 입력 장치 길(live)

    /// 입력 장치에서 받은 PCM 을 소리 처리를 거쳐 지금 출력 장치로 내보낸다(파일 재생은 멈춘다, 대기열은 남는다).
    /// rate 를 주면 먼저 입력 장치 레이트를 그 값으로 바꿔 달라고 한다. 출력 장치 레이트는 입력 장치 레이트를 따른다.
    @discardableResult
    public func liveStart(input: any InputDevice, rate: Double? = nil, latencyMs: Double? = nil) throws -> PlayerStatus {
        if let r = rate, !(r.isFinite && r > 0) { throw EngineError("rate 값이 잘못됨: \(r)") }
        if let l = latencyMs, !(l.isFinite && l >= 10 && l <= 2000) { throw EngineError("latency_ms 는 10…2000: \(l)") }
        return try ctl.sync {
            guard device != nil else { throw EngineError("장치를 먼저 open 하세요") }
            try stopLocked()
            if let r = rate, let cur = try? input.nominalSampleRate(), !ratesEqual(cur, r) {
                try input.requestNominalSampleRate(r)
                guard waitUntil(timeout: options.rateSwitchTimeout, interval: 0.01, {
                    ratesEqual((try? input.nominalSampleRate()) ?? 0, r)
                }) != nil else {
                    throw EngineError("입력 장치 레이트가 \(rateLabel(r)) 로 바뀌지 않음")
                }
            }
            liveInput = input
            liveLatencyMs = latencyMs ?? options.liveLatencyMs
            liveRateChanges = 0
            warnings = []
            notes = []
            lastError = nil
            mode = .live
            state = .playing
            do {
                try openLiveSessionLocked(input)
            } catch {
                lastError = "\(error)"
                try? stopLocked()
                throw error
            }
            startMonitor()
            return statusLocked()
        }
    }

    /// 입력 장치 길을 멈추고 장치를 놓는다(state stopped, mode file). live 가 아니면 아무것도 하지 않는다.
    public func liveStop() throws {
        try ctl.sync {
            guard mode == .live else { return }
            try stopLocked()
        }
    }

    public var currentMode: PlayerMode { ctl.sync { mode } }

    private func openLiveSessionLocked(_ input: any InputDevice) throws {
        guard let dev = device else { throw EngineError("장치 없음") }
        let inRate = try input.nominalSampleRate()
        let inCh = try input.inputChannels()
        guard inCh >= 1 else { throw EngineError("입력 장치에 입력 채널이 없음") }
        let ch = min(inCh, 2)
        let caps = try dev.capabilities()
        let src = SourceFormat(path: "live:\(input.identity.uid)", codec: "live", sampleRate: inRate, bitsPerSample: 24,
                               channels: ch, lengthFrames: 0, durationSec: 0)
        let plan = try OutputPlanner.plan(source: src, caps: caps, currentPhysical: try? dev.physicalFormat(),
                                          preferNonMixable: options.preferIntegerMode)
        guard !plan.resample else {
            throw EngineError("출력 장치가 입력 레이트 \(rateLabel(inRate)) 를 받지 않음 — 입력 장치 길은 리샘플하지 않음(입력 장치 레이트를 출력 장치가 받는 값으로)")
        }
        if held == nil { try acquire(dev) }
        try configure(dev, plan: plan)
        let virt = try dev.virtualFormat()
        guard let enc = SampleEncoding(virt) else {
            throw EngineError("장치 가상 형식 \(virt.label) 은 이번 판에서 쓸 수 없음")
        }
        let target = max(256, Int((inRate * liveLatencyMs / 1000).rounded()))
        let ring = SampleRing(channels: ch, capacityFrames: max(4 * target, Int(inRate)))
        let feed = FeedState()
        feed.state = .running
        let quantBits = quantBitsFor(dev, enc)
        let renderer = makeRenderer(ring: ring, feed: feed, encoding: enc, deviceChannels: virt.channels,
                                    prefill: target, quantBits: quantBits, rate: inRate, live: true)
        let timing = dev.ioTiming()
        let s = Session(ring: ring, feed: feed, renderer: renderer, deviceRate: inRate, channels: ch, encoding: enc,
                        quantBits: quantBits, caps: caps, tailFrames: timing.tailFrames + Int(inRate * 0.02), headIndex: 0)
        installDSP(s)
        let bridge = LiveBridge(ring: ring, renderer: renderer, sampleRate: inRate, targetFrames: target)
        let lv = LiveSession(input: input, bridge: bridge, inputRate: inRate, inputChannels: inCh, targetFrames: target,
                             rateChangesSeen: input.rateChangeCount())
        s.live = lv
        renderer.gate = .buffering
        session = s
        try dev.startIO(renderer)
        s.ioRunning = true
        try input.startInput(bridge)
        lv.inputRunning = true
    }

    /// 감시 타이머(ctl)에서: 입력 장치 레이트가 바뀌었으면 출력 쪽을 새 레이트로 다시 연다.
    private func liveTick() {
        guard let s = session, let lv = s.live else { return }
        let c = lv.input.rateChangeCount()
        // 알림이 오지 않는 경우를 대비해 0.25초마다 한 번은 직접 읽는다
        guard c != lv.rateChangesSeen || tickCount % max(1, Int(0.25 / options.monitorInterval)) == 0 else { return }
        lv.rateChangesSeen = c
        guard let r = try? lv.input.nominalSampleRate(), r > 0, !ratesEqual(r, lv.inputRate) else { return }
        let old = lv.inputRate
        fadeOutForUserAction(s, beforeStop: true)
        if lv.inputRunning { try? lv.input.stopInput() }
        lv.inputRunning = false
        if s.ioRunning, let dev = device { try? dev.stopIO() }
        s.ioRunning = false
        session = nil
        liveRateChanges += 1
        do {
            try openLiveSessionLocked(lv.input)
            notes.append("입력 장치 레이트 \(rateLabel(old)) → \(rateLabel(r)): 출력 장치를 다시 맞추고 이어 감")
        } catch {
            lastError = "입력 레이트 \(rateLabel(r)) 로 다시 열기 실패: \(error)"
            try? stopLocked()
        }
    }
}
