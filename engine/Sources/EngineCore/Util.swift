import Foundation

/// 엔진 전체에서 쓰는 오류. 사람이 읽을 한국어 문장을 그대로 담는다.
public struct EngineError: Error, CustomStringConvertible, LocalizedError, Sendable {
    public let message: String
    public init(_ message: String) { self.message = message }
    public var description: String { message }
    public var errorDescription: String? { message }
}

/// 명령을 «거절»했다는 뜻의 오류. 응답에 기계가 읽을 까닭 코드와 엔진의 지금 곡 번호를 함께 싣는다.
public struct EngineRejection: Error, CustomStringConvertible, LocalizedError, Sendable {
    public let message: String
    /// 예: "next_started"(다음 곡 샘플이 이미 장치로 넘어감), "index_mismatch"(after_index 가 엔진의 지금 곡과 다름)
    public let code: String
    public let currentIndex: Int?
    /// 응답에 함께 싣는 숫자 칸(예: volume_step_too_large 의 current·max_allowed·max_step_up)
    public let details: [String: Double]
    public init(_ message: String, code: String, currentIndex: Int? = nil, details: [String: Double] = [:]) {
        self.message = message
        self.code = code
        self.currentIndex = currentIndex
        self.details = details
    }
    public var description: String { message }
    public var errorDescription: String? { message }
}

/// 단조 시계(초). 입력·출력 IOProc 의 시각을 같은 잣대로 견주는 데 쓴다(mach_absolute_time 기준).
public enum MonoClock {
    private static let factor: Double = {
        var tb = mach_timebase_info_data_t()
        mach_timebase_info(&tb)
        return Double(tb.numer) / Double(tb.denom) / 1e9
    }()
    public static func now() -> Double { Double(mach_absolute_time()) * factor }
    public static func seconds(hostTime: UInt64) -> Double { Double(hostTime) * factor }
}

/// 엔진 프로세스 정보(status 에 싣는다).
public enum EngineInfo {
    /// 엔진 판 번호. 제어 명령이나 status 꼴이 바뀌면 올린다.
    public static let version = "0.5.0"
    public static let pid: Int32 = getpid()
    /// 프로세스 시작 시각(커널이 적어 둔 값). 읽지 못하면 이 값을 처음 읽은 때.
    public static let startedAt: Date = processStartTime(getpid()) ?? Date()

    public static var startedAtText: String { isoTime(startedAt) }
}

/// 커널의 프로세스 시작 시각(sysctl KERN_PROC_PID)
func processStartTime(_ pid: Int32) -> Date? {
    var info = kinfo_proc()
    var size = MemoryLayout<kinfo_proc>.stride
    var mib: [Int32] = [CTL_KERN, KERN_PROC, KERN_PROC_PID, pid]
    guard sysctl(&mib, u_int(mib.count), &info, &size, nil, 0) == 0, size > 0 else { return nil }
    let tv = info.kp_proc.p_un.__p_starttime
    guard tv.tv_sec > 0 else { return nil }
    return Date(timeIntervalSince1970: Double(tv.tv_sec) + Double(tv.tv_usec) / 1e6)
}

/// 프로세스가 살아 있나(신호 0 보내기). 권한이 없어도 살아 있으면 true.
func processAlive(_ pid: Int32) -> Bool {
    guard pid > 0 else { return false }
    if kill(pid, 0) == 0 { return true }
    return errno == EPERM
}

/// ISO 8601, 지역 시간대 오프셋 포함(예: 2026-12-16T21:30:05+09:00)
func isoTime(_ d: Date) -> String {
    let f = ISO8601DateFormatter()
    f.formatOptions = [.withInternetDateTime]
    f.timeZone = TimeZone.current
    return f.string(from: d)
}

/// dB → 배율. 0dB 는 정확히 1
func gainFactor(_ db: Double) -> Double { db == 0 ? 1 : pow(10, db / 20) }

/// dB 값을 사람이 읽을 꼴로: -3 → "−3dB", -3.5 → "−3.5dB" (음수 기호는 U+2212)
func dbLabel(_ v: Double) -> String {
    var s = String(format: "%.2f", v)
    while s.hasSuffix("0") { s.removeLast() }
    if s.hasSuffix(".") { s.removeLast() }
    if s == "-0" { s = "0" }
    return s.replacingOccurrences(of: "-", with: "−") + "dB"
}

/// OSStatus 를 네 글자 코드(있으면)와 숫자로 보여 준다.
public func osStatusText(_ status: Int32) -> String {
    let u = UInt32(bitPattern: status)
    let cc = fourCCString(u)
    return cc == String(u) ? "\(status)" : "\(status) '\(cc)'"
}

public func fourCCString(_ v: UInt32) -> String {
    let bytes = [UInt8((v >> 24) & 0xff), UInt8((v >> 16) & 0xff), UInt8((v >> 8) & 0xff), UInt8(v & 0xff)]
    if bytes.allSatisfy({ $0 >= 32 && $0 < 127 }) {
        return String(decoding: bytes, as: UTF8.self)
    }
    return String(v)
}

public func fourCC(_ s: String) -> UInt32 {
    var v: UInt32 = 0
    for b in s.utf8.prefix(4) { v = (v << 8) | UInt32(b) }
    return v
}

/// 44100 → "44.1k", 96000 → "96k", 11025 → "11.025k"
public func rateLabel(_ rate: Double) -> String {
    let k = rate / 1000
    if k == k.rounded() { return "\(Int(k))k" }
    var s = String(format: "%.3f", k)
    while s.hasSuffix("0") { s.removeLast() }
    if s.hasSuffix(".") { s.removeLast() }
    return s + "k"
}

func ratesEqual(_ a: Double, _ b: Double) -> Bool { abs(a - b) < 0.5 }

/// JSON 출력: 키는 snake_case, 정렬.
public enum JSONOut {
    public static func encoder(pretty: Bool) -> JSONEncoder {
        let e = JSONEncoder()
        e.keyEncodingStrategy = .convertToSnakeCase
        e.outputFormatting = pretty
            ? [.prettyPrinted, .sortedKeys, .withoutEscapingSlashes]
            : [.sortedKeys, .withoutEscapingSlashes]
        e.nonConformingFloatEncodingStrategy = .convertToString(positiveInfinity: "inf", negativeInfinity: "-inf", nan: "nan")
        return e
    }

    public static func string<T: Encodable>(_ value: T, pretty: Bool = false) -> String {
        guard let d = try? encoder(pretty: pretty).encode(value) else { return "{}" }
        return String(decoding: d, as: UTF8.self)
    }

    /// Encodable → JSONSerialization 객체(사전·배열). 명령 응답에 끼워 넣을 때 쓴다.
    public static func object<T: Encodable>(_ value: T) -> Any {
        guard let d = try? encoder(pretty: false).encode(value),
              let o = try? JSONSerialization.jsonObject(with: d, options: [.fragmentsAllowed]) else { return NSNull() }
        return o
    }
}

/// 조건이 참이 될 때까지 짧게 쉬며 기다린다. 시간 안에 참이 되면 걸린 초, 아니면 nil.
@discardableResult
func waitUntil(timeout: TimeInterval, interval: TimeInterval = 0.005, _ cond: () throws -> Bool) rethrows -> TimeInterval? {
    let start = Date()
    while true {
        if try cond() { return Date().timeIntervalSince(start) }
        if Date().timeIntervalSince(start) > timeout { return nil }
        Thread.sleep(forTimeInterval: interval)
    }
}
