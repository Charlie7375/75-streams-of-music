import Foundation
import CoreAudio
import Synchronization

/// 시험용 가짜 입력 장치(루프백 흉내). 정해 둔 PCM 을 정해 둔 클럭 오차로 내놓는다. 실제 장치는 건드리지 않는다.
///
/// 신호: 프레임 번호·채널에서 해시로 만든 24비트 정수(±2²² 안, −6dB 여유)를 2²³ 으로 나눈 float32 — 값이 정확히 표현되므로
/// 엔진이 값을 그대로 넘기면 출력은 정확히 (값 << 8) 이다.
/// 클럭: 덩어리(chunkFrames) 하나를 chunkFrames / (레이트 × (1 + ppm·10⁻⁶)) 초마다 내놓는다(절대 마감 시각 기준,
/// ppm 이 양수면 입력이 빠름). 콜백에는 그 마감 시각을 도장으로 넘긴다.
public final class FakeInputDevice: InputDevice, @unchecked Sendable {
    public enum Pacing: Sendable {
        /// 실시간 스레드가 스스로 덩어리를 내놓는다
        case realtime
        /// 시험이 pull(time:) 으로 한 덩어리씩 내놓게 한다
        case manual
    }

    public let identity: DeviceIdentity
    public let channels: Int
    public let chunkFrames: Int
    public let pacing: Pacing
    public let seed: UInt64
    private let lock = NSLock()
    private var rate: Double
    private var ppm: Double
    private let rateChanges = Atomic<Int>(0)
    private var bridge: LiveBridge?
    private var thread: Thread?
    private var stopFlag = false
    private var done: DispatchSemaphore?
    private var frameIndex = 0
    private var dropoutUntil: Double = 0
    private var silentFlag = false
    private var buf: UnsafeMutablePointer<Float>
    /// 실제로 다리에 넘긴 프레임(끊김으로 버린 것 제외)
    public let deliveredFrames = Atomic<Int>(0)
    public let droppedByDropout = Atomic<Int>(0)

    public init(uid: String = "fake-loopback", name: String = "가짜 루프백", rate: Double = 44100, channels: Int = 2,
                ppm: Double = 0, chunkFrames: Int = 512, pacing: Pacing = .realtime, seed: UInt64 = 0x5EED_1234) {
        identity = DeviceIdentity(id: "fake-input", uid: uid, name: name)
        self.rate = rate
        self.channels = channels
        self.ppm = ppm
        self.chunkFrames = chunkFrames
        self.pacing = pacing
        self.seed = seed
        buf = .allocate(capacity: chunkFrames * channels)
    }

    deinit {
        try? stopInput()
        buf.deallocate()
    }

    /// 신호의 정수 값(24비트, ±2²² 안)
    public static func sampleInt(_ frame: Int, channel c: Int, seed: UInt64) -> Int32 {
        var z = seed &+ UInt64(bitPattern: Int64(frame)) &* 0x9E37_79B9_7F4A_7C15 &+ UInt64(c) &* 0xD1B5_4A32_D192_ED03
        z = (z ^ (z >> 30)) &* 0xBF58_476D_1CE4_E5B9
        z = (z ^ (z >> 27)) &* 0x94D0_49BB_1331_11EB
        z ^= z >> 31
        return Int32(truncatingIfNeeded: Int64(bitPattern: z) >> 41)   // 23비트 부호 있는 값(±2²²)
    }

    public func sample(_ frame: Int, channel c: Int) -> Float {
        Float(Self.sampleInt(frame, channel: c, seed: seed)) / 8_388_608
    }

    public var currentPPM: Double { lock.withLock { ppm } }
    public func setClockError(ppm p: Double) { lock.withLock { ppm = p } }

    /// 앱이 루프백 장치의 레이트를 바꾼 것을 흉내 낸다(알림 횟수가 는다).
    public func setNominalRate(_ r: Double) {
        lock.withLock { rate = r }
        rateChanges.wrappingAdd(1, ordering: .relaxed)
    }

    /// seconds 동안 콜백이 오지 않는다(그동안의 신호는 버려진다).
    public func simulateDropout(seconds: Double) {
        lock.withLock { dropoutUntil = MonoClock.now() + seconds }
    }

    /// 켜면 무음(0)을 내놓는다(앱이 재생을 멈춘 루프백).
    public func setSilent(_ on: Bool) { lock.withLock { silentFlag = on } }

    /// 지금까지 만든 신호 위치(프레임)
    public var position: Int { lock.withLock { frameIndex } }

    // MARK: InputDevice

    public func nominalSampleRate() throws -> Double { lock.withLock { rate } }
    public func requestNominalSampleRate(_ r: Double) throws { setNominalRate(r) }
    public func inputChannels() throws -> Int { channels }
    public func rateChangeCount() -> Int { rateChanges.load(ordering: .relaxed) }

    public func startInput(_ b: LiveBridge) throws {
        let sem = DispatchSemaphore(value: 0)
        try lock.withLock {
            guard bridge == nil else { throw EngineError("가짜 입력 장치: 이미 돌고 있음") }
            bridge = b
            stopFlag = false
            done = sem
        }
        guard pacing == .realtime else { return }
        let t = Thread { [self] in
            loop(b)
            sem.signal()
        }
        t.qualityOfService = .userInteractive
        t.name = "fake-input"
        lock.withLock { thread = t }
        t.start()
    }

    public func stopInput() throws {
        let (sem, rt): (DispatchSemaphore?, Bool) = lock.withLock {
            guard bridge != nil else { return (nil, false) }
            stopFlag = true
            return (done, thread != nil)
        }
        if rt { sem?.wait() }
        lock.withLock {
            bridge = nil
            thread = nil
            done = nil
        }
    }

    /// manual: 한 덩어리를 지금 다리에 넘긴다(time = 그 덩어리의 도장). 돌려주는 값은 넘긴 프레임 수.
    @discardableResult
    public func pull(time: Double) -> Int {
        guard let b = lock.withLock({ bridge }) else { return 0 }
        return deliver(b, time: time)
    }

    private func deliver(_ b: LiveBridge, time: Double) -> Int {
        let (start, silent) = lock.withLock { () -> (Int, Bool) in
            let s = frameIndex
            frameIndex += chunkFrames
            return (s, silentFlag)
        }
        for f in 0..<chunkFrames {
            for c in 0..<channels {
                buf[f * channels + c] = silent ? 0 : sample(start + f, channel: c)
            }
        }
        var abl = AudioBufferList(mNumberBuffers: 1, mBuffers: AudioBuffer(
            mNumberChannels: UInt32(channels), mDataByteSize: UInt32(chunkFrames * channels * 4), mData: buf))
        withUnsafePointer(to: &abl) { b.receive($0, time: time) }
        deliveredFrames.wrappingAdd(chunkFrames, ordering: .relaxed)
        return chunkFrames
    }

    private func loop(_ b: LiveBridge) {
        var next = MonoClock.now()
        while true {
            let (stop, r, p, until) = lock.withLock { (stopFlag, rate, ppm, dropoutUntil) }
            if stop { return }
            let period = Double(chunkFrames) / (r * (1 + p * 1e-6))
            next += period
            let wait = next - MonoClock.now()
            if wait > 0 { Thread.sleep(forTimeInterval: wait) } else if wait < -0.5 { next = MonoClock.now() }
            if lock.withLock({ stopFlag }) { return }
            if next < until {
                lock.withLock { frameIndex += chunkFrames }
                droppedByDropout.wrappingAdd(chunkFrames, ordering: .relaxed)
                continue
            }
            _ = deliver(b, time: next)
        }
    }
}
