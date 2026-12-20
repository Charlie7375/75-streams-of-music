import Foundation
import CoreAudio

/// IOProc: HAL 의 실시간 스레드에서 불린다. 렌더러 포인터는 refcon 으로 받는다.
private func deskIOProc(_ device: AudioObjectID,
                        _ now: UnsafePointer<AudioTimeStamp>,
                        _ inputData: UnsafePointer<AudioBufferList>,
                        _ inputTime: UnsafePointer<AudioTimeStamp>,
                        _ outputData: UnsafeMutablePointer<AudioBufferList>,
                        _ outputTime: UnsafePointer<AudioTimeStamp>,
                        _ clientData: UnsafeMutableRawPointer?) -> OSStatus {
    guard let clientData else { return noErr }
    let ts = outputTime.pointee
    let t: Double? = ts.mFlags.contains(.hostTimeValid) ? MonoClock.seconds(hostTime: ts.mHostTime) : nil
    Unmanaged<Renderer>.fromOpaque(clientData).takeUnretainedValue().render(outputData, time: t)
    return noErr
}

/// 실제 CoreAudio 장치. 첫 출력 스트림 하나를 쓴다.
///
/// 이 클래스의 쓰기 함수(레이트·형식·hog·믹싱·IO 시작)는 Player 가 «재생 시작» 때만 부른다.
/// `devices` 명령은 DeviceInventory 를 거쳐 읽기만 한다.
public final class CoreAudioOutputDevice: OutputDevice, @unchecked Sendable {
    public let objectID: AudioObjectID
    public let streamID: AudioStreamID
    public let identity: DeviceIdentity
    private let lock = NSLock()
    private var procID: AudioDeviceIOProcID?
    private var renderer: Renderer?
    /// 멈춘 IOProc 의 렌더러를 한동안 붙잡아 둔다. 헤더는 AudioDeviceStop 이 돌아온 뒤 IOProc 가
    /// 다시 불리지 않는다고 약속하지 않으므로, 렌더러가 그 사이 해제되지 않게 한다.
    private var retired: [Renderer] = []
    private let changes = ChangeCounters()
    private let listenerQueue = DispatchQueue(label: "deskengine.hal-listeners")
    private var listeners: [(AudioObjectID, AudioObjectPropertyAddress, AudioObjectPropertyListenerBlock)] = []

    public init(objectID: AudioObjectID) throws {
        self.objectID = objectID
        guard let s = DeviceInventory.outputStreamIDs(objectID).first else {
            throw EngineError("출력 스트림이 없는 장치: \(objectID)")
        }
        streamID = s
        identity = DeviceIdentity(
            id: String(objectID),
            uid: HAL.getString(objectID, HAL.address(kAudioDevicePropertyDeviceUID)) ?? "",
            name: HAL.getString(objectID, HAL.address(kAudioObjectPropertyName)) ?? "?")
        // 변경 알림 리스너(읽기 동작 — 장치 상태를 바꾸지 않는다)
        let watch: [(AudioObjectID, AudioObjectPropertySelector, WatchedProperty)] = [
            (objectID, kAudioDevicePropertyNominalSampleRate, .nominalRate),
            (s, kAudioStreamPropertyPhysicalFormat, .physicalFormat),
            (s, kAudioStreamPropertyVirtualFormat, .virtualFormat),
        ]
        for (obj, sel, kind) in watch {
            var addr = HAL.address(sel)
            let c = changes
            let block: AudioObjectPropertyListenerBlock = { _, _ in c.bump(kind) }
            if AudioObjectAddPropertyListenerBlock(obj, &addr, listenerQueue, block) == noErr {
                listeners.append((obj, addr, block))
            }
        }
    }

    deinit {
        for (obj, addr, block) in listeners {
            var a = addr
            AudioObjectRemovePropertyListenerBlock(obj, &a, listenerQueue, block)
        }
    }

    public func changeCount(_ p: WatchedProperty) -> Int { changes.count(p) }

    public static func find(_ query: String) throws -> CoreAudioOutputDevice {
        try CoreAudioOutputDevice(objectID: DeviceInventory.find(query))
    }

    public func capabilities() throws -> DeviceCapabilities {
        let ranges = try HAL.getArray(objectID, HAL.address(kAudioDevicePropertyAvailableNominalSampleRates), AudioValueRange())
        let phys = try physicalFormat()
        return DeviceCapabilities(
            nominalRates: HAL.expand(ranges: ranges),
            physicalFormats: HAL.rangedFormats(streamID, kAudioStreamPropertyAvailablePhysicalFormats),
            streamChannels: phys.channels,
            outputStreams: DeviceInventory.outputStreamIDs(objectID).count)
    }

    public func nominalSampleRate() throws -> Double {
        try HAL.get(objectID, HAL.address(kAudioDevicePropertyNominalSampleRate), Float64(0))
    }

    public func requestNominalSampleRate(_ rate: Double) throws {
        try HAL.set(objectID, HAL.address(kAudioDevicePropertyNominalSampleRate), Float64(rate),
                    what: "장치 레이트를 \(rateLabel(rate)) 로 바꾸기")
    }

    public func physicalFormat() throws -> PCMFormat {
        PCMFormat(asbd: try HAL.get(streamID, HAL.address(kAudioStreamPropertyPhysicalFormat), AudioStreamBasicDescription()))
    }

    public func requestPhysicalFormat(_ f: PCMFormat) throws {
        try HAL.set(streamID, HAL.address(kAudioStreamPropertyPhysicalFormat), f.asbd, what: "물리 형식을 \(f.label) 로 바꾸기")
    }

    public func virtualFormat() throws -> PCMFormat {
        PCMFormat(asbd: try HAL.get(streamID, HAL.address(kAudioStreamPropertyVirtualFormat), AudioStreamBasicDescription()))
    }

    public func availableVirtualFormats() throws -> [PhysicalFormatOption] {
        HAL.rangedFormats(streamID, kAudioStreamPropertyAvailableVirtualFormats)
    }

    public func requestVirtualFormat(_ f: PCMFormat) throws {
        try HAL.set(streamID, HAL.address(kAudioStreamPropertyVirtualFormat), f.asbd, what: "가상 형식을 \(f.label) 로 바꾸기")
    }

    public func hogOwner() throws -> pid_t {
        try HAL.get(objectID, HAL.address(kAudioDevicePropertyHogMode), pid_t(-1))
    }

    /// kAudioDevicePropertyHogMode 는 쓰는 값과 무관하게 «토글»이다
    /// (아무도 없으면 이 프로세스가 얻고, 이 프로세스가 가졌으면 놓는다). 그래서 먼저 읽고 쓴다.
    public func acquireHog() throws -> pid_t {
        let me = getpid()
        let owner = try hogOwner()
        if owner == me { return me }
        if owner != -1 {
            throw EngineError("장치를 다른 프로세스가 독점 중: pid \(owner) \(HAL.processName(owner) ?? "")")
        }
        try HAL.set(objectID, HAL.address(kAudioDevicePropertyHogMode), me, what: "hog(독점) 얻기")
        return try hogOwner()
    }

    public func releaseHog() throws {
        let me = getpid()
        guard try hogOwner() == me else { return }
        try HAL.set(objectID, HAL.address(kAudioDevicePropertyHogMode), pid_t(-1), what: "hog(독점) 놓기")
    }

    public func mixing() -> MixingState { DeviceInventory.readMixing(objectID) }

    public func setMixing(_ on: Bool) throws {
        try HAL.set(objectID, HAL.address(kAudioDevicePropertySupportsMixing), UInt32(on ? 1 : 0),
                    what: "믹싱 \(on ? "켜기" : "끄기")")
    }

    public func volumes() -> [VolumeChannel] {
        let ch = (try? physicalFormat().channels) ?? 2
        return DeviceInventory.readVolumes(objectID, channels: ch)
    }

    public func volumeElements() -> [VolumeElementInfo] {
        let ch = (try? physicalFormat().channels) ?? 2
        return DeviceInventory.readVolumeElements(objectID, channels: ch)
    }

    /// DESKENGINE_READONLY=1 이면 HAL.set 이 막는다.
    public func setVolumeScalar(_ value: Float, element: Int) throws {
        try HAL.set(objectID, HAL.address(kAudioDevicePropertyVolumeScalar, kAudioObjectPropertyScopeOutput, AudioObjectPropertyElement(element)),
                    Float32(value), what: "장치 볼륨(요소 \(element))을 \(String(format: "%.4f", value)) 로")
    }

    public func setMute(_ on: Bool, element: Int) throws {
        try HAL.set(objectID, HAL.address(kAudioDevicePropertyMute, kAudioObjectPropertyScopeOutput, AudioObjectPropertyElement(element)),
                    UInt32(on ? 1 : 0), what: "음소거(요소 \(element)) \(on ? "걸기" : "풀기")")
    }

    public func ioTiming() -> IOTiming { DeviceInventory.readTiming(objectID, stream: streamID) }

    public func startIO(_ r: Renderer) throws {
        try HAL.guardWrites("IOProc 시작")
        lock.lock(); defer { lock.unlock() }
        if procID != nil && renderer !== r {
            try stopIOLocked()
        }
        if procID == nil {
            var pid: AudioDeviceIOProcID?
            let st = AudioDeviceCreateIOProcID(objectID, deskIOProc, Unmanaged.passUnretained(r).toOpaque(), &pid)
            guard st == noErr, let p = pid else { throw EngineError("IOProc 만들기 실패(\(osStatusText(st)))") }
            procID = p
            renderer = r   // IOProc 가 쓰는 동안 붙잡아 둔다
        }
        let st = AudioDeviceStart(objectID, procID)
        guard st == noErr else { throw EngineError("IO 시작 실패(\(osStatusText(st)))") }
    }

    public func stopIO() throws {
        lock.lock(); defer { lock.unlock() }
        try stopIOLocked()
    }

    private func stopIOLocked() throws {
        guard let p = procID else { return }
        let s1 = AudioDeviceStop(objectID, p)
        let s2 = AudioDeviceDestroyIOProcID(objectID, p)
        procID = nil
        if let r = renderer {
            retired.append(r)
            if retired.count > 4 { retired.removeFirst(retired.count - 4) }
        }
        renderer = nil
        if s1 != noErr || s2 != noErr {
            throw EngineError("IO 멈추기 실패(\(osStatusText(s1)) / \(osStatusText(s2)))")
        }
    }
}
