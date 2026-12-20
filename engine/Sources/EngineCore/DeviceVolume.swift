import Foundation
import CoreAudio

/// 장치 볼륨 요소 하나(출력 범위). element 0 = 주 볼륨, 1·2 = 채널 1·2.
///
/// 장치 볼륨(kAudioDevicePropertyVolumeScalar)은 장치 쪽 볼륨이다. 엔진이 장치 버퍼에 쓰는 샘플은 볼륨과 상관없이 그대로다.
/// 그 값을 장치(헤드폰·DAC)가 안에서 쓰는지, 드라이버가 스트림에 곱하는지는 장치마다 다르고 엔진은 알 수 없다.
/// 엔진은 샘플에 곱하는 소프트 볼륨을 두지 않는다.
public struct VolumeElementInfo: Sendable, Equatable {
    public var element: Int
    public var scalar: Float?
    public var scalarSettable: Bool
    public var db: Float?
    /// [최소, 최대] dB
    public var dbRange: [Float]?
    public var mute: Bool?
    public var muteSettable: Bool

    public init(element: Int, scalar: Float? = nil, scalarSettable: Bool = false, db: Float? = nil, dbRange: [Float]? = nil,
                mute: Bool? = nil, muteSettable: Bool = false) {
        self.element = element
        self.scalar = scalar
        self.scalarSettable = scalarSettable
        self.db = db
        self.dbRange = dbRange
        self.mute = mute
        self.muteSettable = muteSettable
    }
}

/// status 의 device_volume, volume·mute 응답의 volume.
/// 키 규칙은 다른 칸과 같다: 값이 없으면 키를 뺀다.
public struct DeviceVolumeStatus: Codable, Sendable, Equatable {
    /// 볼륨 조절(VolumeScalar)이 있나
    public var present: Bool
    /// "main"(주 볼륨, 요소 0) 또는 "channels"(채널 1·2). 볼륨이 없으면 키 없음
    public var control: String?
    /// 쓰는 요소 번호: [0] 또는 [1, 2]
    public var elements: [Int]?
    /// 0~1. 채널별이면 가장 작은 값
    public var scalar: Double?
    /// 채널별일 때만: 채널 1·2 의 값
    public var channels: [Double]?
    /// kAudioDevicePropertyVolumeDecibels(주 볼륨, 채널별이면 가장 작은 채널). 장치가 주지 않거나 −∞ 면 키 없음
    public var db: Double?
    /// kAudioDevicePropertyVolumeRangeDecibels [최소, 최대]
    public var dbRange: [Double]?
    /// 장치가 «바꿀 수 있음»이라고 알리나(AudioObjectIsPropertySettable)
    public var settable: Bool
    /// 음소거(kAudioDevicePropertyMute). 장치에 없으면 키 없음. 채널별이면 모두 걸렸을 때 true
    public var mute: Bool?
    public var muteSettable: Bool?
    /// 채널별 음소거일 때만
    public var muteChannels: [Bool]?
    /// 한 번의 volume 명령으로 올릴 수 있는 폭(엔진 설정, devices 목록에는 없음)
    public var maxStepUp: Double?
    /// 지금 바꿀 수 없는 까닭(다른 프로세스가 독점 중 따위). 바꿀 수 있으면 키 없음
    public var blockedReason: String?
    public var note: String

    /// 요소 목록 → 요약. 주 볼륨(요소 0)이 있으면 그것, 없으면 채널 1·2.
    public static func summarize(_ els: [VolumeElementInfo], maxStepUp: Double? = nil, blockedReason: String? = nil) -> DeviceVolumeStatus {
        var st = DeviceVolumeStatus(present: false, settable: false, note: "")
        let chans = els.filter { ($0.element == 1 || $0.element == 2) && $0.scalar != nil }.sorted { $0.element < $1.element }
        if let m = els.first(where: { $0.element == 0 && $0.scalar != nil }) {
            st.present = true
            st.control = "main"
            st.elements = [0]
            st.scalar = round6(Double(m.scalar!))
            st.db = finiteDb(m.db)
            st.dbRange = m.dbRange.map { $0.map { round3(Double($0)) } }
            st.settable = m.scalarSettable
        } else if !chans.isEmpty {
            st.present = true
            st.control = "channels"
            st.elements = chans.map(\.element)
            let vals = chans.map { Double($0.scalar!) }
            let lo = vals.indices.min { vals[$0] < vals[$1] }!
            st.scalar = round6(vals[lo])
            st.channels = vals.map(round6)
            st.db = finiteDb(chans[lo].db)
            st.dbRange = chans[lo].dbRange.map { $0.map { round3(Double($0)) } }
            st.settable = chans.allSatisfy(\.scalarSettable)
        }
        let chMute = els.filter { ($0.element == 1 || $0.element == 2) && $0.mute != nil }.sorted { $0.element < $1.element }
        if let m = els.first(where: { $0.element == 0 && $0.mute != nil }) {
            st.mute = m.mute
            st.muteSettable = m.muteSettable
        } else if !chMute.isEmpty {
            st.mute = chMute.allSatisfy { $0.mute! }
            st.muteChannels = chMute.map { $0.mute! }
            st.muteSettable = chMute.allSatisfy(\.muteSettable)
        }
        st.maxStepUp = maxStepUp
        st.blockedReason = blockedReason
        if st.present {
            st.note = "장치 쪽 볼륨 — 엔진이 보내는 샘플은 그대로다(장치가 안에서 쓰는지 드라이버가 곱하는지는 장치마다 다르고 엔진은 모름). 엔진은 volume 명령이 올 때만 바꾼다"
        } else {
            st.note = "장치에 볼륨 조절(kAudioDevicePropertyVolumeScalar)이 없음 — 소리 크기는 장치 쪽에서 조절"
        }
        return st
    }

    static func round6(_ v: Double) -> Double { (v * 1e6).rounded() / 1e6 }
    static func round3(_ v: Double) -> Double { (v * 1e3).rounded() / 1e3 }
    static func finiteDb(_ v: Float?) -> Double? {
        guard let v, v.isFinite else { return nil }
        return round3(Double(v))
    }
}

/// volume·mute 명령의 응답
public struct VolumeChangeResult: Codable, Sendable {
    /// volume 명령이면 요청한 값
    public var requested: Double?
    /// mute 명령이면 요청한 음소거
    public var requestedMute: Bool?
    /// 쓰기 전에 읽은 값
    public var before: DeviceVolumeStatus
    /// 쓴 뒤 다시 읽은 실제 값(장치가 단계로 반올림할 수 있다)
    public var volume: DeviceVolumeStatus
    /// 다시 읽은 값이 쓰기 전과 다른가
    public var changed: Bool
    public var notes: [String]
}

extension DeviceInventory {
    /// 볼륨·음소거 요소 읽기(출력 범위, 요소 0 과 채널 1·2). 읽기만.
    static func readVolumeElements(_ id: AudioObjectID, channels: Int) -> [VolumeElementInfo] {
        let out = kAudioObjectPropertyScopeOutput
        var list: [VolumeElementInfo] = []
        for el in 0...min(max(channels, 1), 2) {
            let e = AudioObjectPropertyElement(el)
            var info = VolumeElementInfo(element: el)
            let sa = HAL.address(kAudioDevicePropertyVolumeScalar, out, e)
            if HAL.has(id, sa), let v = try? HAL.get(id, sa, Float32(0)) {
                info.scalar = v
                info.scalarSettable = HAL.isSettable(id, sa)
                let da = HAL.address(kAudioDevicePropertyVolumeDecibels, out, e)
                if HAL.has(id, da) { info.db = try? HAL.get(id, da, Float32(0)) }
                let ra = HAL.address(kAudioDevicePropertyVolumeRangeDecibels, out, e)
                if HAL.has(id, ra), let r = try? HAL.get(id, ra, AudioValueRange()) {
                    info.dbRange = [Float(r.mMinimum), Float(r.mMaximum)]
                }
            }
            let ma = HAL.address(kAudioDevicePropertyMute, out, e)
            if HAL.has(id, ma), let m = try? HAL.get(id, ma, UInt32(0)) {
                info.mute = m != 0
                info.muteSettable = HAL.isSettable(id, ma)
            }
            if info.scalar != nil || info.mute != nil { list.append(info) }
        }
        return list
    }
}
