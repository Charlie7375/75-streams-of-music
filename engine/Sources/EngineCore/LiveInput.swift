import Foundation
import CoreAudio
import Synchronization

// MARK: - 입력 장치

/// 입력 장치 길(live input)의 입력 쪽. 실제 장치(CoreAudioInputDevice)와 시험용 가짜(FakeInputDevice)가 따른다.
public protocol InputDevice: AnyObject, Sendable {
    var identity: DeviceIdentity { get }
    func nominalSampleRate() throws -> Double
    /// 입력 장치의 레이트를 바꿔 달라고 요청한다(live_start 의 rate). 바뀐 것은 부른 쪽이 읽어 확인한다.
    func requestNominalSampleRate(_ rate: Double) throws
    func inputChannels() throws -> Int
    /// nominal 레이트 변경 알림을 받은 횟수(HAL 속성 리스너)
    func rateChangeCount() -> Int
    /// 입력 IOProc 를 시작해 받은 PCM(float32)을 bridge 로 넘긴다.
    func startInput(_ bridge: LiveBridge) throws
    func stopInput() throws
}

// MARK: - 입력 → 고리 버퍼 다리(드리프트 보정)

/// 입력 IOProc 에서 불린다(실시간 규칙: 할당·잠금·파일 입출력 없음).
///
/// 하는 일: float32 입력(앞 두 채널)을 왼쪽 정렬 Int32 로 바꿔 고리 버퍼에 넣는다. 24비트 이하 정수에서 온 float 는
/// 값이 그대로 간다(float32 가수가 24비트라 ×2³¹ 이 정확함).
///
/// 드리프트 보정: 입력 장치와 출력 장치는 서로 다른 클럭으로 돌아 고리 버퍼 수위가 천천히 늘거나 준다.
/// 수위는 «입력이 쓴 프레임 − (출력 콜백 도장의 읽기 위치 + 레이트 × 두 도장의 시각 차)» 로 잰다 —
/// 콜백 덩어리 크기에 따른 톱니가 없는 값이다. 이 값을 지수 평균(τ 1초)하고, 출력이 재생을 시작한 뒤 2초 지난
/// 값을 기준으로 삼는다. 기준과의 차가 데드밴드(0.25ms 와 4프레임 가운데 큰 것)를 넘으면 넘은 만큼에
/// 비례(시정수 5초)해 프레임을 하나씩 넣거나(앞뒤 프레임의 평균을 끼움) 뺀다(이웃 두 프레임을 평균 하나로).
/// 보정은 입력 500프레임마다 많아야 한 번(약 2000ppm 까지 따라감). 보정이 없으면 값은 그대로 간다.
/// 고리 버퍼가 목표의 두 배(목표 + 50ms 이상)를 넘으면(출력이 멈췄을 때 따위) 목표까지 줄 때까지 입력을 버린다.
public final class LiveBridge: @unchecked Sendable {
    public let ring: SampleRing
    public let renderer: Renderer
    public let sampleRate: Double
    /// 고리 버퍼 채널 수(입력의 앞 1~2 채널)
    public let channels: Int
    public let targetFrames: Int
    public let hardMaxFrames: Int
    public let deadbandFrames: Double
    public let emaTau: Double = 1.0
    public let settleSeconds: Double
    public let controlTimeConstant: Double = 5.0
    public let minSpacingFrames = 500

    // 상태 보고용(원자)
    public let inserted = Atomic<Int>(0)
    public let dropped = Atomic<Int>(0)
    public let overflowFrames = Atomic<Int>(0)
    public let inputFrames = Atomic<Int>(0)
    public let callbacks = Atomic<Int>(0)
    public let silentRunFrames = Atomic<Int>(0)
    public let referenceResets = Atomic<Int>(0)
    private let lastInputTimeBits = Atomic<Int>(0)
    private let errorBits = Atomic<Int>(Int(Int64(bitPattern: Double.nan.bitPattern)))
    private let ppmBits = Atomic<Int>(Int(Int64(bitPattern: Double.nan.bitPattern)))

    // 입력 IOProc 스레드만
    private var ema: Double?
    private var reference: Double?
    private var playingSince: Double?
    private var seenRebuffers = 0
    private var acc: Double = 0
    private var accSign = 0
    private var skipping = false
    private var framesSinceRef = 0
    private var corrAtRef = (ins: 0, drop: 0)

    private let maxPiece = 4096
    private let conv: UnsafeMutablePointer<Int32>
    private let out: UnsafeMutablePointer<Int32>

    public init(ring: SampleRing, renderer: Renderer, sampleRate: Double, targetFrames: Int, settleSeconds: Double = 2.0) {
        self.ring = ring
        self.renderer = renderer
        self.sampleRate = sampleRate
        self.channels = ring.channels
        self.targetFrames = targetFrames
        self.hardMaxFrames = min(ring.capacityFrames, max(2 * targetFrames, targetFrames + Int(sampleRate * 0.05)))
        self.deadbandFrames = max(4, sampleRate * 0.00025)
        self.settleSeconds = settleSeconds
        conv = .allocate(capacity: maxPiece * ring.channels)
        out = .allocate(capacity: (maxPiece + 16) * ring.channels)
    }

    deinit {
        conv.deallocate()
        out.deallocate()
    }

    /// 기준이 잡혀 보정 중인가
    public var locked: Bool { !errorMs.isNaN }
    /// 기준과의 차(ms, 양수 = 수위가 높음 → 빼는 쪽). 기준이 없으면 NaN.
    public var errorMs: Double { Double(bitPattern: UInt64(bitPattern: Int64(errorBits.load(ordering: .relaxed)))) }
    /// 기준을 잡은 뒤 보정량으로 어림한 클럭 차(ppm, 양수 = 입력이 빠름). 없으면 NaN.
    public var ppmEstimate: Double { Double(bitPattern: UInt64(bitPattern: Int64(ppmBits.load(ordering: .relaxed)))) }
    /// 마지막 입력 콜백 시각(MonoClock 초, 없으면 0)
    public var lastInputTime: Double { Double(bitPattern: UInt64(bitPattern: Int64(lastInputTimeBits.load(ordering: .relaxed)))) }

    @inline(__always) private func store(_ a: borrowing Atomic<Int>, _ v: Double) {
        a.store(Int(Int64(bitPattern: v.bitPattern)), ordering: .relaxed)
    }

    private func resetReference() {
        ema = nil
        reference = nil
        playingSince = nil
        acc = 0
        accSign = 0
        store(errorBits, Double.nan)
        store(ppmBits, Double.nan)
        referenceResets.wrappingAdd(1, ordering: .relaxed)
    }

    /// 입력 버퍼 목록(float32, 채널 교차 또는 채널별)을 받는다. time: 이 버퍼 첫 프레임의 시각(MonoClock 초, 없으면 지금).
    public func receive(_ abl: UnsafePointer<AudioBufferList>, time: Double? = nil) {
        let bufs = UnsafeMutableAudioBufferListPointer(UnsafeMutablePointer(mutating: abl))
        guard bufs.count > 0 else { return }
        let ch0 = Int(bufs[0].mNumberChannels)
        guard ch0 > 0, bufs[0].mData != nil else { return }
        let frames = Int(bufs[0].mDataByteSize) / (ch0 * MemoryLayout<Float>.size)
        guard frames > 0 else { return }
        // 고리 버퍼 채널 c ← 입력 전체에서 c 번째 채널
        var src: (UnsafePointer<Float>?, Int, UnsafePointer<Float>?, Int) = (nil, 1, nil, 1)
        var base = 0
        for b in bufs {
            let n = Int(b.mNumberChannels)
            if let d = b.mData?.assumingMemoryBound(to: Float.self) {
                if src.0 == nil && 0 >= base && 0 < base + n { src.0 = UnsafePointer(d) + (0 - base); src.1 = n }
                if src.2 == nil && 1 >= base && 1 < base + n { src.2 = UnsafePointer(d) + (1 - base); src.3 = n }
            }
            base += n
        }
        guard let s0 = src.0 else { return }
        let s1 = src.2 ?? s0
        let stride0 = src.1, stride1 = src.2 == nil ? src.1 : src.3
        let now = time ?? MonoClock.now()
        callbacks.wrappingAdd(1, ordering: .relaxed)
        store(lastInputTimeBits, now)

        // 출력 쪽 상태 → 드리프트 기준을 다시 잡아야 하나
        let reb = renderer.rebuffers.load(ordering: .relaxed)
        if reb != seenRebuffers {
            seenRebuffers = reb
            resetReference()
        }

        var done = 0
        var allZero = true
        while done < frames {
            let n = min(maxPiece, frames - done)
            // 바꾸기(float → 왼쪽 정렬 Int32)
            for f in 0..<n {
                let a = s0[(done + f) * stride0]
                if a != 0 { allZero = false }
                conv[f * channels] = Self.toInt32(a)
                if channels > 1 {
                    let b = s1[(done + f) * stride1]
                    if b != 0 { allZero = false }
                    conv[f * channels + 1] = Self.toInt32(b)
                }
            }
            inputFrames.wrappingAdd(n, ordering: .relaxed)
            done += n

            // 넘침 막기: 목표의 두 배를 넘으면 목표까지 줄 때까지 버린다
            let fill = ring.availableToRead
            if skipping && fill <= targetFrames { skipping = false }
            if !skipping && fill + n > hardMaxFrames {
                skipping = true
                resetReference()
            }
            if skipping {
                overflowFrames.wrappingAdd(n, ordering: .relaxed)
                continue
            }

            // 보정(넣기·빼기) 자리 정하기
            let allowed = max(1, n / minSpacingFrames)
            var k = 0
            if accSign != 0 && acc >= 1 && n >= 4 {
                k = min(allowed, Int(acc))
                acc -= Double(k)
            }
            let written: Int
            if k == 0 {
                written = ring.write(conv, frames: n)
            } else {
                let m = buildCorrected(n: n, k: k, insert: accSign < 0)
                written = ring.write(out, frames: m)
                if accSign < 0 {
                    inserted.wrappingAdd(k, ordering: .relaxed)
                } else {
                    dropped.wrappingAdd(k, ordering: .relaxed)
                }
            }
            let expected = k == 0 ? n : (accSign < 0 ? n + k : n - k)
            if written < expected { overflowFrames.wrappingAdd(expected - written, ordering: .relaxed) }
        }
        if allZero {
            silentRunFrames.wrappingAdd(frames, ordering: .relaxed)
        } else {
            silentRunFrames.store(0, ordering: .relaxed)
        }

        // 수위 재기·보정량 정하기(다음 콜백에 적용)
        guard renderer.gate == .playing, let oc = renderer.outputClock() else {
            if playingSince != nil { resetReference() }
            return
        }
        let tEnd = now + Double(frames) / sampleRate
        if abs(tEnd - oc.time) > 0.5 { return }   // 출력 도장이 너무 오래됨(멈춤 따위)
        let level = Double(ring.framesWritten - oc.frames) - sampleRate * (tEnd - oc.time)
        if playingSince == nil { playingSince = now }
        let a = 1 - exp(-Double(frames) / sampleRate / emaTau)
        ema = ema.map { $0 + a * (level - $0) } ?? level
        guard let e0 = ema, let since = playingSince else { return }
        guard let ref = reference else {
            if now - since >= settleSeconds {
                reference = e0
                framesSinceRef = 0
                corrAtRef = (inserted.load(ordering: .relaxed), dropped.load(ordering: .relaxed))
                store(errorBits, 0)
            }
            return
        }
        let err = e0 - ref
        framesSinceRef += frames
        store(errorBits, err / sampleRate * 1000)
        if framesSinceRef > Int(sampleRate * 10) {
            let net = (dropped.load(ordering: .relaxed) - corrAtRef.drop) - (inserted.load(ordering: .relaxed) - corrAtRef.ins)
            store(ppmBits, Double(net) / Double(framesSinceRef) * 1e6)
        }
        let mag = abs(err) - deadbandFrames
        if mag <= 0 {
            acc = 0
            accSign = 0
            return
        }
        let sign = err > 0 ? 1 : -1
        if sign != accSign {
            accSign = sign
            acc = 0
        }
        acc += mag / controlTimeConstant * Double(frames) / sampleRate
    }

    @inline(__always)
    static func toInt32(_ x: Float) -> Int32 {
        let v = (Double(x) * 2147483648.0).rounded()
        if !(v == v) { return 0 }
        if v >= 2147483647 { return .max }
        if v <= -2147483648 { return .min }
        return Int32(v)
    }

    /// conv 의 n 프레임에 k 번 보정을 고르게 넣어 out 에 쓴다. 돌려주는 값은 out 프레임 수.
    private func buildCorrected(n: Int, k: Int, insert: Bool) -> Int {
        let ch = channels
        var o = 0
        var i = 0
        for j in 0..<k {
            // 보정 자리 p(1…n−2): 덩어리를 k+1 토막으로 나눈 경계
            let p = max(1, min(n - 2, (j + 1) * n / (k + 1)))
            while i < p {
                for c in 0..<ch { out[o * ch + c] = conv[i * ch + c] }
                o += 1
                i += 1
            }
            if insert {
                // p−1 과 p 사이에 두 값의 평균을 끼운다
                for c in 0..<ch { out[o * ch + c] = Self.mid(conv[(p - 1) * ch + c], conv[p * ch + c]) }
                o += 1
            } else {
                // p 와 p+1 을 평균 하나로
                for c in 0..<ch { out[o * ch + c] = Self.mid(conv[p * ch + c], conv[(p + 1) * ch + c]) }
                o += 1
                i = p + 2
            }
        }
        while i < n {
            for c in 0..<ch { out[o * ch + c] = conv[i * ch + c] }
            o += 1
            i += 1
        }
        return o
    }

    @inline(__always)
    static func mid(_ a: Int32, _ b: Int32) -> Int32 {
        Int32(truncatingIfNeeded: (Int64(a) + Int64(b)) >> 1)
    }
}

// MARK: - 실제 CoreAudio 입력 장치

private func deskInputIOProc(_ device: AudioObjectID,
                             _ now: UnsafePointer<AudioTimeStamp>,
                             _ inputData: UnsafePointer<AudioBufferList>,
                             _ inputTime: UnsafePointer<AudioTimeStamp>,
                             _ outputData: UnsafeMutablePointer<AudioBufferList>,
                             _ outputTime: UnsafePointer<AudioTimeStamp>,
                             _ clientData: UnsafeMutableRawPointer?) -> OSStatus {
    guard let clientData else { return noErr }
    let ts = inputTime.pointee
    let t: Double? = ts.mFlags.contains(.hostTimeValid) ? MonoClock.seconds(hostTime: ts.mHostTime) : nil
    Unmanaged<LiveBridge>.fromOpaque(clientData).takeUnretainedValue().receive(inputData, time: t)
    return noErr
}

/// 실제 CoreAudio 입력 장치(예: BlackHole 같은 루프백). 입력 IOProc 는 장치의 입력 가상 형식(보통 float32)을 받는다.
///
/// 쓰기(레이트 요청·IO 시작)는 HAL.guardWrites 를 거친다 — DESKENGINE_READONLY=1 이면 막힌다.
/// 마이크 같은 실제 입력 장치에서 IO 를 시작하면 macOS 가 마이크 권한을 묻는다(이 판의 시험은 가짜 입력 장치만 쓴다).
public final class CoreAudioInputDevice: InputDevice, @unchecked Sendable {
    public let objectID: AudioObjectID
    public let identity: DeviceIdentity
    private let lock = NSLock()
    private var procID: AudioDeviceIOProcID?
    private var bridge: LiveBridge?
    private var retired: [LiveBridge] = []
    private final class Counter: Sendable { let v = Atomic<Int>(0) }
    private let rateChanges = Counter()
    private let listenerQueue = DispatchQueue(label: "deskengine.input-listeners")
    private var listener: (AudioObjectPropertyAddress, AudioObjectPropertyListenerBlock)?

    public init(objectID: AudioObjectID) throws {
        guard !DeviceInventory.inputStreamIDs(objectID).isEmpty else { throw EngineError("입력 스트림이 없는 장치: \(objectID)") }
        self.objectID = objectID
        identity = DeviceIdentity(
            id: String(objectID),
            uid: HAL.getString(objectID, HAL.address(kAudioDevicePropertyDeviceUID)) ?? "",
            name: HAL.getString(objectID, HAL.address(kAudioObjectPropertyName)) ?? "?")
        var addr = HAL.address(kAudioDevicePropertyNominalSampleRate)
        let c = rateChanges
        let block: AudioObjectPropertyListenerBlock = { _, _ in c.v.wrappingAdd(1, ordering: .relaxed) }
        if AudioObjectAddPropertyListenerBlock(objectID, &addr, listenerQueue, block) == noErr {
            listener = (addr, block)
        }
    }

    deinit {
        if let (addr, block) = listener {
            var a = addr
            AudioObjectRemovePropertyListenerBlock(objectID, &a, listenerQueue, block)
        }
    }

    public static func find(_ query: String) throws -> CoreAudioInputDevice {
        try CoreAudioInputDevice(objectID: DeviceInventory.findInput(query))
    }

    public func nominalSampleRate() throws -> Double {
        try HAL.get(objectID, HAL.address(kAudioDevicePropertyNominalSampleRate), Float64(0))
    }

    public func requestNominalSampleRate(_ rate: Double) throws {
        try HAL.set(objectID, HAL.address(kAudioDevicePropertyNominalSampleRate), Float64(rate),
                    what: "입력 장치 레이트를 \(rateLabel(rate)) 로 바꾸기")
    }

    public func inputChannels() throws -> Int {
        var ch = 0
        for s in DeviceInventory.inputStreamIDs(objectID) {
            let v = try HAL.get(s, HAL.address(kAudioStreamPropertyVirtualFormat), AudioStreamBasicDescription())
            guard v.mFormatID == kAudioFormatLinearPCM, v.mFormatFlags & kAudioFormatFlagIsFloat != 0, v.mBitsPerChannel == 32 else {
                throw EngineError("입력 장치 \(identity.name) 의 입력 가상 형식이 float32 가 아님(\(PCMFormat(asbd: v).label)) — 이번 판은 float32 입력만")
            }
            ch += Int(v.mChannelsPerFrame)
        }
        return ch
    }

    public func rateChangeCount() -> Int { rateChanges.v.load(ordering: .relaxed) }

    public func startInput(_ b: LiveBridge) throws {
        try HAL.guardWrites("입력 IOProc 시작")
        lock.lock(); defer { lock.unlock() }
        if procID != nil { try stopLocked() }
        var pid: AudioDeviceIOProcID?
        let st = AudioDeviceCreateIOProcID(objectID, deskInputIOProc, Unmanaged.passUnretained(b).toOpaque(), &pid)
        guard st == noErr, let p = pid else { throw EngineError("입력 IOProc 만들기 실패(\(osStatusText(st)))") }
        procID = p
        bridge = b
        let s2 = AudioDeviceStart(objectID, p)
        guard s2 == noErr else {
            try? stopLocked()
            throw EngineError("입력 IO 시작 실패(\(osStatusText(s2)))")
        }
    }

    public func stopInput() throws {
        lock.lock(); defer { lock.unlock() }
        try stopLocked()
    }

    private func stopLocked() throws {
        guard let p = procID else { return }
        let s1 = AudioDeviceStop(objectID, p)
        let s2 = AudioDeviceDestroyIOProcID(objectID, p)
        procID = nil
        if let b = bridge {
            retired.append(b)
            if retired.count > 4 { retired.removeFirst(retired.count - 4) }
        }
        bridge = nil
        if s1 != noErr || s2 != noErr {
            throw EngineError("입력 IO 멈추기 실패(\(osStatusText(s1)) / \(osStatusText(s2)))")
        }
    }
}
