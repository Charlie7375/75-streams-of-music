import Foundation
import CoreAudio
import Darwin

/// CoreAudio HAL 속성 읽기·쓰기 도우미.
enum HAL {
    static func address(_ selector: AudioObjectPropertySelector,
                        _ scope: AudioObjectPropertyScope = kAudioObjectPropertyScopeGlobal,
                        _ element: AudioObjectPropertyElement = kAudioObjectPropertyElementMain) -> AudioObjectPropertyAddress {
        AudioObjectPropertyAddress(mSelector: selector, mScope: scope, mElement: element)
    }

    static func has(_ obj: AudioObjectID, _ a: AudioObjectPropertyAddress) -> Bool {
        var a = a
        return AudioObjectHasProperty(obj, &a)
    }

    static func isSettable(_ obj: AudioObjectID, _ a: AudioObjectPropertyAddress) -> Bool {
        var a = a
        var s: DarwinBoolean = false
        return AudioObjectIsPropertySettable(obj, &a, &s) == noErr && s.boolValue
    }

    static func get<T>(_ obj: AudioObjectID, _ a: AudioObjectPropertyAddress, _ initial: T) throws -> T {
        var a = a
        var v = initial
        var size = UInt32(MemoryLayout<T>.size)
        let st = withUnsafeMutablePointer(to: &v) { AudioObjectGetPropertyData(obj, &a, 0, nil, &size, $0) }
        guard st == noErr else { throw EngineError("CoreAudio 읽기 실패 '\(fourCCString(a.mSelector))' (\(osStatusText(st)))") }
        return v
    }

    static func getArray<T>(_ obj: AudioObjectID, _ a: AudioObjectPropertyAddress, _ zero: T) throws -> [T] {
        var a = a
        var size: UInt32 = 0
        var st = AudioObjectGetPropertyDataSize(obj, &a, 0, nil, &size)
        guard st == noErr else { throw EngineError("CoreAudio 크기 읽기 실패 '\(fourCCString(a.mSelector))' (\(osStatusText(st)))") }
        let stride = MemoryLayout<T>.stride
        let n = Int(size) / stride
        if n == 0 { return [] }
        var arr = [T](repeating: zero, count: n)
        st = arr.withUnsafeMutableBytes { AudioObjectGetPropertyData(obj, &a, 0, nil, &size, $0.baseAddress!) }
        guard st == noErr else { throw EngineError("CoreAudio 읽기 실패 '\(fourCCString(a.mSelector))' (\(osStatusText(st)))") }
        return Array(arr.prefix(Int(size) / stride))
    }

    static func getString(_ obj: AudioObjectID, _ a: AudioObjectPropertyAddress) -> String? {
        var a = a
        var ref: Unmanaged<CFString>? = nil
        var size = UInt32(MemoryLayout<Unmanaged<CFString>?>.size)
        let st = withUnsafeMutablePointer(to: &ref) { AudioObjectGetPropertyData(obj, &a, 0, nil, &size, $0) }
        guard st == noErr, let r = ref else { return nil }
        return r.takeRetainedValue() as String
    }

    /// 쓰기. DESKENGINE_READONLY=1 이면 막는다(개발 중 실제 장치 보호용).
    static func set<T>(_ obj: AudioObjectID, _ a: AudioObjectPropertyAddress, _ value: T, what: String) throws {
        try guardWrites(what)
        var a = a
        var v = value
        let st = withUnsafePointer(to: &v) { AudioObjectSetPropertyData(obj, &a, 0, nil, UInt32(MemoryLayout<T>.size), $0) }
        guard st == noErr else { throw EngineError("\(what) 실패(\(osStatusText(st)))") }
    }

    static var writesForbidden: Bool { ProcessInfo.processInfo.environment["DESKENGINE_READONLY"] == "1" }

    static func guardWrites(_ what: String) throws {
        if writesForbidden { throw EngineError("읽기 전용 모드(DESKENGINE_READONLY=1): \(what) 를 막음") }
    }

    static func rangedFormats(_ obj: AudioObjectID, _ sel: AudioObjectPropertySelector) -> [PhysicalFormatOption] {
        let list = (try? getArray(obj, address(sel), AudioStreamRangedDescription())) ?? []
        return list.map {
            PhysicalFormatOption(format: PCMFormat(asbd: $0.mFormat),
                                 minRate: $0.mSampleRateRange.mMinimum, maxRate: $0.mSampleRateRange.mMaximum)
        }
    }

    static let commonRates: [Double] = [8000, 11025, 16000, 22050, 32000, 44100, 48000, 64000, 88200, 96000,
                                        176400, 192000, 352800, 384000, 705600, 768000]

    static func expand(ranges: [AudioValueRange]) -> [Double] {
        var out = Set<Double>()
        for r in ranges {
            if abs(r.mMinimum - r.mMaximum) < 0.5 {
                out.insert(r.mMinimum)
            } else {
                for c in commonRates where c >= r.mMinimum - 0.5 && c <= r.mMaximum + 0.5 { out.insert(c) }
            }
        }
        return out.sorted()
    }

    static func processName(_ pid: pid_t) -> String? {
        guard pid > 0 else { return nil }
        var buf = [CChar](repeating: 0, count: 1024)
        let n = proc_name(pid, &buf, UInt32(buf.count))
        guard n > 0 else { return nil }
        return String(decoding: buf.prefix(while: { $0 != 0 }).map { UInt8(bitPattern: $0) }, as: UTF8.self)
    }
}
