import Foundation
import CoreAudio
import Synchronization

public struct DeviceIdentity: Codable, Sendable, Equatable {
    public var id: String       // CoreAudio 객체 번호(가짜 장치는 "fake")
    public var uid: String
    public var name: String
}

/// 물리 형식 후보 하나와 그것이 받는 레이트 범위
public struct PhysicalFormatOption: Codable, Sendable, Equatable {
    public var format: PCMFormat
    public var minRate: Double
    public var maxRate: Double
    public func accepts(rate: Double) -> Bool { rate >= minRate - 0.5 && rate <= maxRate + 0.5 }
}

public struct DeviceCapabilities: Codable, Sendable, Equatable {
    /// 장치가 받는 nominal 레이트(범위로 주는 장치는 흔한 값 가운데 범위 안의 것)
    public var nominalRates: [Double]
    /// 첫 출력 스트림의 물리 형식 후보
    public var physicalFormats: [PhysicalFormatOption]
    /// 첫 출력 스트림의 채널 수
    public var streamChannels: Int
    public var outputStreams: Int
}

public struct VolumeChannel: Codable, Sendable, Equatable {
    public var element: Int       // 0 = 주 볼륨, 1… = 채널
    public var scalar: Float
    public var settable: Bool
}

public struct MixingState: Codable, Sendable, Equatable {
    public var present: Bool
    public var value: Bool?
    public var settable: Bool
}

public struct IOTiming: Codable, Sendable, Equatable {
    public var bufferFrames: Int
    public var safetyOffsetFrames: Int
    public var latencyFrames: Int
    public var streamLatencyFrames: Int
    /// IOProc 가 쓴 마지막 샘플이 장치 밖으로 나가기까지 대략의 프레임
    public var tailFrames: Int { bufferFrames * 2 + safetyOffsetFrames + latencyFrames + streamLatencyFrames }
}

/// HAL 이 «바뀌었다»고 알려 주는 속성들
public enum WatchedProperty: Int, Sendable, CaseIterable {
    case nominalRate = 0, physicalFormat = 1, virtualFormat = 2
}

/// 속성 변경 알림 횟수(리스너가 센다)
public final class ChangeCounters: Sendable {
    private let rate = Atomic<Int>(0)
    private let physical = Atomic<Int>(0)
    private let virtual = Atomic<Int>(0)
    public init() {}
    public func bump(_ p: WatchedProperty) {
        switch p {
        case .nominalRate: rate.wrappingAdd(1, ordering: .releasing)
        case .physicalFormat: physical.wrappingAdd(1, ordering: .releasing)
        case .virtualFormat: virtual.wrappingAdd(1, ordering: .releasing)
        }
    }
    public func count(_ p: WatchedProperty) -> Int {
        switch p {
        case .nominalRate: return rate.load(ordering: .acquiring)
        case .physicalFormat: return physical.load(ordering: .acquiring)
        case .virtualFormat: return virtual.load(ordering: .acquiring)
        }
    }
}

public enum DeviceOps {
    /// 설정을 요청하고 «값이 맞고 HAL 변경 알림도 왔는지» 확인한다. (걸린 초, 알림이 왔나)를 돌려준다.
    /// 값은 맞는데 알림이 1초 넘게 오지 않으면 notified=false 로 돌려준다. 값이 끝내 안 맞으면 오류.
    public static func requestAndConfirm(_ dev: any OutputDevice, _ kind: WatchedProperty, what: String, timeout: TimeInterval,
                                         request: () throws -> Void, matches: () throws -> Bool) throws -> (seconds: TimeInterval, notified: Bool) {
        let before = dev.changeCount(kind)
        let t0 = Date()
        try request()
        var matchedAt: Date?
        while true {
            let ok = try matches()
            if ok && dev.changeCount(kind) > before { return (Date().timeIntervalSince(t0), true) }
            if ok {
                if matchedAt == nil { matchedAt = Date() }
                if Date().timeIntervalSince(matchedAt!) > 1.0 { return (Date().timeIntervalSince(t0), false) }
            } else {
                matchedAt = nil
            }
            if Date().timeIntervalSince(t0) > timeout {
                throw EngineError("\(what): \(Int(timeout.rounded(.up)))초 안에 바뀌지 않음")
            }
            Thread.sleep(forTimeInterval: 0.002)
        }
    }
}

/// 재생 엔진이 장치에 요구하는 것. 진짜(CoreAudio HAL)와 가짜(시험·verify) 두 가지가 있다.
///
/// 설정 함수들은 «요청»만 한다. Apple 헤더(AudioObjectSetPropertyData)는 «HAL 이 리스너를 부르기 전까지는
/// 바뀌었다고 보지 말라»고 한다. 그래서 Player 는 값을 다시 읽어 맞고, 리스너 알림(changeCount)도 늘었을 때
/// 바뀐 것으로 본다.
/// 볼륨: 재생 시작·멈춤·레이트 전환·놓기·되돌리기는 볼륨을 읽기만 한다(저장·복원하지 않는다).
/// 볼륨·음소거를 쓰는 함수(setVolumeScalar·setMute)는 Player 가 volume·mute 명령을 받았을 때만 부른다.
public protocol OutputDevice: AnyObject, Sendable {
    var identity: DeviceIdentity { get }
    func capabilities() throws -> DeviceCapabilities

    func nominalSampleRate() throws -> Double
    func requestNominalSampleRate(_ rate: Double) throws

    func physicalFormat() throws -> PCMFormat
    func requestPhysicalFormat(_ f: PCMFormat) throws

    func virtualFormat() throws -> PCMFormat
    func availableVirtualFormats() throws -> [PhysicalFormatOption]
    func requestVirtualFormat(_ f: PCMFormat) throws

    /// 독점 소유 프로세스. 없으면 -1.
    func hogOwner() throws -> pid_t
    /// 독점을 얻는다. 얻은 뒤의 소유자를 돌려준다.
    func acquireHog() throws -> pid_t
    func releaseHog() throws

    func mixing() -> MixingState
    func setMixing(_ on: Bool) throws

    /// 리스너가 센 변경 알림 횟수
    func changeCount(_ p: WatchedProperty) -> Int

    func volumes() -> [VolumeChannel]
    /// 볼륨·음소거 요소(요소 0 과 채널 1·2) 읽기 — 읽을 때마다 장치에서 새로 읽는다
    func volumeElements() -> [VolumeElementInfo]
    /// 장치 볼륨 쓰기(kAudioDevicePropertyVolumeScalar). volume 명령에서만 부른다.
    func setVolumeScalar(_ value: Float, element: Int) throws
    /// 음소거 쓰기(kAudioDevicePropertyMute). mute 명령에서만 부른다.
    func setMute(_ on: Bool, element: Int) throws
    func ioTiming() -> IOTiming

    func startIO(_ renderer: Renderer) throws
    func stopIO() throws
}
