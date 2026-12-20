import Foundation
import CoreAudio

/// `deskengine devices --json` 이 내보내는 장치 정보. 모두 읽기만 해서 얻는다.
public struct DeviceInfo: Codable, Sendable {
    public struct StreamInfo: Codable, Sendable {
        public var id: UInt32
        public var startingChannel: Int
        public var channels: Int
        public var terminalType: String?
        public var physicalFormat: PCMFormat?
        public var virtualFormat: PCMFormat?
        public var availablePhysicalFormats: [PhysicalFormatOption]
        public var availableVirtualFormats: [PhysicalFormatOption]
        public var physicalFormatSettable: Bool
        public var virtualFormatSettable: Bool
    }
    public struct Hog: Codable, Sendable {
        public var pid: Int32
        public var processName: String?
        public var settable: Bool
        public var free: Bool { pid == -1 }
    }
    public var id: UInt32
    public var uid: String
    public var name: String
    public var manufacturer: String?
    public var transport: String?
    public var isDefaultOutput: Bool
    public var isDefaultSystemOutput: Bool
    public var alive: Bool?
    public var runningSomewhere: Bool?
    public var nominalSampleRate: Double?
    public var nominalSampleRateSettable: Bool
    public var availableSampleRates: [Double]
    public var availableSampleRateRanges: [[Double]]
    public var outputChannels: Int
    public var streams: [StreamInfo]
    public var volume: [VolumeChannel]
    public var volumeNote: String
    public var mute: Bool?
    public var hog: Hog?
    public var mixing: MixingState
    public var timing: IOTiming
    /// 볼륨·음소거 요약(status 의 device_volume 과 같은 꼴, max_step_up·blocked_reason 없음)
    public var deviceVolume: DeviceVolumeStatus? = nil
}

/// 입력 스트림이 있는 장치(입력 장치 길의 후보). 모두 읽기만 해서 얻는다.
public struct InputDeviceInfo: Codable, Sendable {
    public var id: UInt32
    public var uid: String
    public var name: String
    public var manufacturer: String?
    public var transport: String?
    public var isDefaultInput: Bool
    public var alive: Bool?
    public var runningSomewhere: Bool?
    public var nominalSampleRate: Double?
    public var availableSampleRates: [Double]
    public var inputChannels: Int
    /// 첫 입력 스트림의 가상 형식(입력 IOProc 가 받는 형식)
    public var inputVirtualFormat: PCMFormat?
    /// 출력 스트림도 있나(루프백 장치는 보통 둘 다 있다)
    public var hasOutput: Bool
    /// 루프백(다른 앱의 출력을 입력으로 돌려주는 가상 장치)으로 보이나 — 전송 방식이 가상('virt')이거나 이름으로 판단
    public var likelyLoopback: Bool
    public var loopbackReason: String?
}

public enum DeviceInventory {
    public static func inputStreamIDs(_ dev: AudioObjectID) -> [AudioStreamID] {
        (try? HAL.getArray(dev, HAL.address(kAudioDevicePropertyStreams, kAudioObjectPropertyScopeInput), AudioStreamID(0))) ?? []
    }

    /// 입력 스트림이 있는 장치만(읽기만)
    public static func inputDevices() -> [InputDeviceInfo] {
        let sys = AudioObjectID(kAudioObjectSystemObject)
        let defIn = (try? HAL.get(sys, HAL.address(kAudioHardwarePropertyDefaultInputDevice), AudioObjectID(0))) ?? 0
        return allDeviceIDs().compactMap { id in
            let streams = inputStreamIDs(id)
            guard !streams.isEmpty else { return nil }
            let g = kAudioObjectPropertyScopeGlobal
            let name = HAL.getString(id, HAL.address(kAudioObjectPropertyName)) ?? "?"
            let transport = (try? HAL.get(id, HAL.address(kAudioDevicePropertyTransportType), UInt32(0))).map(fourCCString)
            let ranges = (try? HAL.getArray(id, HAL.address(kAudioDevicePropertyAvailableNominalSampleRates, g), AudioValueRange())) ?? []
            var ch = 0
            var firstVirt: PCMFormat?
            for s in streams {
                let v = try? HAL.get(s, HAL.address(kAudioStreamPropertyVirtualFormat), AudioStreamBasicDescription())
                if firstVirt == nil { firstVirt = v.map(PCMFormat.init(asbd:)) }
                ch += Int(v?.mChannelsPerFrame ?? 0)
            }
            let (loop, why) = loopbackGuess(name: name, transport: transport)
            return InputDeviceInfo(
                id: id, uid: HAL.getString(id, HAL.address(kAudioDevicePropertyDeviceUID)) ?? "", name: name,
                manufacturer: HAL.getString(id, HAL.address(kAudioObjectPropertyManufacturer)), transport: transport,
                isDefaultInput: id == defIn,
                alive: (try? HAL.get(id, HAL.address(kAudioDevicePropertyDeviceIsAlive), UInt32(0))).map { $0 != 0 },
                runningSomewhere: (try? HAL.get(id, HAL.address(kAudioDevicePropertyDeviceIsRunningSomewhere), UInt32(0))).map { $0 != 0 },
                nominalSampleRate: try? HAL.get(id, HAL.address(kAudioDevicePropertyNominalSampleRate, g), Float64(0)),
                availableSampleRates: HAL.expand(ranges: ranges), inputChannels: ch, inputVirtualFormat: firstVirt,
                hasOutput: !outputStreamIDs(id).isEmpty, likelyLoopback: loop, loopbackReason: why)
        }
    }

    /// 이름·전송 방식으로 루프백 장치인지 어림한다(확정이 아니다).
    public static func loopbackGuess(name: String, transport: String?) -> (Bool, String?) {
        for k in ["BlackHole", "Loopback", "Soundflower", "Background Music", "eqMac"] where name.localizedCaseInsensitiveContains(k) {
            return (true, "이름에 «\(k)»")
        }
        if let t = transport, t.trimmingCharacters(in: .whitespaces) == "virt" { return (true, "전송 방식이 가상('virt')") }
        return (false, nil)
    }

    /// 입력 장치 찾기: uid(정확히) → 번호 → 이름(정확히) → 이름 일부(하나뿐일 때)
    public static func findInput(_ query: String) throws -> AudioObjectID {
        let q = query.trimmingCharacters(in: .whitespaces)
        let devs = inputDevices()
        if let d = devs.first(where: { $0.uid == q }) { return d.id }
        if let n = UInt32(q), let d = devs.first(where: { $0.id == n }) { return d.id }
        if let d = devs.first(where: { $0.name.trimmingCharacters(in: .whitespaces) == q }) { return d.id }
        let partial = devs.filter { $0.name.localizedCaseInsensitiveContains(q) }
        if partial.count == 1 { return partial[0].id }
        if partial.count > 1 {
            throw EngineError("입력 장치 이름 '\(q)' 이 여럿과 맞음: " + partial.map { "\($0.name)(\($0.uid))" }.joined(separator: ", "))
        }
        throw EngineError("입력 장치를 찾지 못함: '\(q)'")
    }

    public static func allDeviceIDs() -> [AudioObjectID] {
        (try? HAL.getArray(AudioObjectID(kAudioObjectSystemObject), HAL.address(kAudioHardwarePropertyDevices), AudioObjectID(0))) ?? []
    }

    public static func outputStreamIDs(_ dev: AudioObjectID) -> [AudioStreamID] {
        (try? HAL.getArray(dev, HAL.address(kAudioDevicePropertyStreams, kAudioObjectPropertyScopeOutput), AudioStreamID(0))) ?? []
    }

    /// 출력 스트림이 있는 장치만
    public static func outputDevices() -> [DeviceInfo] {
        let sys = AudioObjectID(kAudioObjectSystemObject)
        let defOut = (try? HAL.get(sys, HAL.address(kAudioHardwarePropertyDefaultOutputDevice), AudioObjectID(0))) ?? 0
        let defSys = (try? HAL.get(sys, HAL.address(kAudioHardwarePropertyDefaultSystemOutputDevice), AudioObjectID(0))) ?? 0
        return allDeviceIDs().compactMap { id in
            let streams = outputStreamIDs(id)
            guard !streams.isEmpty else { return nil }
            return info(id, streams: streams, defaultOut: defOut, defaultSys: defSys)
        }
    }

    static func info(_ id: AudioObjectID, streams: [AudioStreamID], defaultOut: AudioObjectID, defaultSys: AudioObjectID) -> DeviceInfo {
        let g = kAudioObjectPropertyScopeGlobal
        let out = kAudioObjectPropertyScopeOutput
        let name = HAL.getString(id, HAL.address(kAudioObjectPropertyName)) ?? "?"
        let uid = HAL.getString(id, HAL.address(kAudioDevicePropertyDeviceUID)) ?? ""
        let maker = HAL.getString(id, HAL.address(kAudioObjectPropertyManufacturer))
        let transport = (try? HAL.get(id, HAL.address(kAudioDevicePropertyTransportType), UInt32(0))).map(fourCCString)
        let alive = (try? HAL.get(id, HAL.address(kAudioDevicePropertyDeviceIsAlive), UInt32(0))).map { $0 != 0 }
        let running = (try? HAL.get(id, HAL.address(kAudioDevicePropertyDeviceIsRunningSomewhere), UInt32(0))).map { $0 != 0 }
        let rateAddr = HAL.address(kAudioDevicePropertyNominalSampleRate, g)
        let rate = try? HAL.get(id, rateAddr, Float64(0))
        let ranges = (try? HAL.getArray(id, HAL.address(kAudioDevicePropertyAvailableNominalSampleRates, g), AudioValueRange())) ?? []

        var streamInfos: [DeviceInfo.StreamInfo] = []
        var totalCh = 0
        for s in streams {
            let phys = try? HAL.get(s, HAL.address(kAudioStreamPropertyPhysicalFormat), AudioStreamBasicDescription())
            let virt = try? HAL.get(s, HAL.address(kAudioStreamPropertyVirtualFormat), AudioStreamBasicDescription())
            let start = (try? HAL.get(s, HAL.address(kAudioStreamPropertyStartingChannel), UInt32(0))) ?? 0
            let term = (try? HAL.get(s, HAL.address(kAudioStreamPropertyTerminalType), UInt32(0))).map(fourCCString)
            let ch = Int(phys?.mChannelsPerFrame ?? virt?.mChannelsPerFrame ?? 0)
            totalCh += ch
            streamInfos.append(.init(
                id: s, startingChannel: Int(start), channels: ch, terminalType: term,
                physicalFormat: phys.map(PCMFormat.init(asbd:)), virtualFormat: virt.map(PCMFormat.init(asbd:)),
                availablePhysicalFormats: HAL.rangedFormats(s, kAudioStreamPropertyAvailablePhysicalFormats),
                availableVirtualFormats: HAL.rangedFormats(s, kAudioStreamPropertyAvailableVirtualFormats),
                physicalFormatSettable: HAL.isSettable(s, HAL.address(kAudioStreamPropertyPhysicalFormat)),
                virtualFormatSettable: HAL.isSettable(s, HAL.address(kAudioStreamPropertyVirtualFormat))))
        }

        let vols = readVolumes(id, channels: totalCh)
        let muteAddr = HAL.address(kAudioDevicePropertyMute, out)
        let mute = HAL.has(id, muteAddr) ? (try? HAL.get(id, muteAddr, UInt32(0))).map { $0 != 0 } : nil
        let hogAddr = HAL.address(kAudioDevicePropertyHogMode, g)
        var hog: DeviceInfo.Hog?
        if HAL.has(id, hogAddr), let pid = try? HAL.get(id, hogAddr, pid_t(-1)) {
            hog = .init(pid: pid, processName: HAL.processName(pid), settable: HAL.isSettable(id, hogAddr))
        }
        var info = DeviceInfo(
            id: id, uid: uid, name: name, manufacturer: maker, transport: transport,
            isDefaultOutput: id == defaultOut, isDefaultSystemOutput: id == defaultSys,
            alive: alive, runningSomewhere: running,
            nominalSampleRate: rate, nominalSampleRateSettable: HAL.isSettable(id, rateAddr),
            availableSampleRates: HAL.expand(ranges: ranges),
            availableSampleRateRanges: ranges.map { [$0.mMinimum, $0.mMaximum] },
            outputChannels: totalCh, streams: streamInfos,
            volume: vols, volumeNote: volumeNote(vols),
            mute: mute, hog: hog, mixing: readMixing(id), timing: readTiming(id, stream: streams.first))
        info.deviceVolume = DeviceVolumeStatus.summarize(readVolumeElements(id, channels: totalCh))
        return info
    }

    static func readVolumes(_ id: AudioObjectID, channels: Int) -> [VolumeChannel] {
        var out: [VolumeChannel] = []
        for el in 0...max(channels, 0) {
            let a = HAL.address(kAudioDevicePropertyVolumeScalar, kAudioObjectPropertyScopeOutput, AudioObjectPropertyElement(el))
            guard HAL.has(id, a), let v = try? HAL.get(id, a, Float32(0)) else { continue }
            out.append(VolumeChannel(element: el, scalar: v, settable: HAL.isSettable(id, a)))
        }
        return out
    }

    static func volumeNote(_ vols: [VolumeChannel]) -> String {
        if vols.isEmpty { return "볼륨 스칼라 없음(장치 소프트웨어 볼륨 없음)" }
        let off = vols.filter { abs($0.scalar - 1.0) > 1e-6 }
        if off.isEmpty { return "볼륨 스칼라 모두 1.0" }
        return "볼륨 스칼라가 1.0 이 아님: " + off.map { "요소 \($0.element)=\(String(format: "%.3f", $0.scalar))" }.joined(separator: ", ")
    }

    static func readMixing(_ id: AudioObjectID) -> MixingState {
        let a = HAL.address(kAudioDevicePropertySupportsMixing)
        guard HAL.has(id, a) else { return MixingState(present: false, value: nil, settable: false) }
        let v = (try? HAL.get(id, a, UInt32(0))).map { $0 != 0 }
        return MixingState(present: true, value: v, settable: HAL.isSettable(id, a))
    }

    static func readTiming(_ id: AudioObjectID, stream: AudioStreamID?) -> IOTiming {
        let out = kAudioObjectPropertyScopeOutput
        let buf = (try? HAL.get(id, HAL.address(kAudioDevicePropertyBufferFrameSize, out), UInt32(0))) ?? 0
        let safety = (try? HAL.get(id, HAL.address(kAudioDevicePropertySafetyOffset, out), UInt32(0))) ?? 0
        let lat = (try? HAL.get(id, HAL.address(kAudioDevicePropertyLatency, out), UInt32(0))) ?? 0
        var sl: UInt32 = 0
        if let s = stream { sl = (try? HAL.get(s, HAL.address(kAudioStreamPropertyLatency), UInt32(0))) ?? 0 }
        return IOTiming(bufferFrames: Int(buf), safetyOffsetFrames: Int(safety), latencyFrames: Int(lat), streamLatencyFrames: Int(sl))
    }

    /// uid(정확히) → 번호 → 이름(앞뒤 빈칸 무시, 정확히) → 이름 일부(하나뿐일 때) 순서로 찾는다.
    public static func find(_ query: String) throws -> AudioObjectID {
        let q = query.trimmingCharacters(in: .whitespaces)
        let devs = outputDevices()
        if let d = devs.first(where: { $0.uid == q }) { return d.id }
        if let n = UInt32(q), let d = devs.first(where: { $0.id == n }) { return d.id }
        if let d = devs.first(where: { $0.name.trimmingCharacters(in: .whitespaces) == q }) { return d.id }
        let partial = devs.filter { $0.name.localizedCaseInsensitiveContains(q) }
        if partial.count == 1 { return partial[0].id }
        if partial.count > 1 {
            throw EngineError("장치 이름 '\(q)' 이 여럿과 맞음: " + partial.map { "\($0.name)(\($0.uid))" }.joined(separator: ", "))
        }
        throw EngineError("출력 장치를 찾지 못함: '\(q)'")
    }
}
