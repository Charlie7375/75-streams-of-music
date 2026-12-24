import Foundation
import Darwin

/// JSONSerialization 이 준 값이 true/false 인가(NSNumber 1·0 과 가르기 위해 CF 형으로 본다)
func isJSONBool(_ v: Any) -> Bool {
    CFGetTypeID(v as CFTypeRef) == CFBooleanGetTypeID()
}

/// 명령에 모르는 키가 있으면 거절한다(오타가 조용히 무시되지 않게).
private func onlyKeys(_ obj: [String: Any], _ known: Set<String>) throws {
    let extra = Set(obj.keys).subtracting(known).subtracting(["cmd"]).sorted()
    guard extra.isEmpty else { throw EngineError("모르는 키: \(extra.joined(separator: ", "))") }
}

/// 곡 이득 목록(dB) JSON → [Double]. 범위와 개수는 QueueItem.list 도 본다.
private func gainList(_ v: Any, count: Int) throws -> [Double] {
    guard let a = v as? [Any], a.count == count else { throw EngineError("gains_db 는 paths 와 개수가 같은 숫자 배열(dB)") }
    return try a.map {
        guard let n = $0 as? NSNumber, !isJSONBool($0) else { throw EngineError("곡 이득은 숫자(dB)") }
        return n.doubleValue
    }
}

/// 로컬 전용 제어: Unix 소켓에 한 줄 JSON 명령 → 한 줄 JSON 응답.
///
/// 명령 예:
///   {"cmd":"devices"}
///   {"cmd":"open","device":"<uid | 번호 | 이름>"}
///   {"cmd":"load","paths":["/a.flac","/b.flac"]}                       옛 동작(멈추고 장치를 놓은 뒤 바꿈, state stopped)
///   {"cmd":"load","paths":[...],"keep_device":true,"play":true,"start_sec":12.5}
///   {"cmd":"load","paths":["/a.flac","/b.flac"],"gains_db":[-6.2,0]}   곡마다의 이득(dB, −60…0. 음량 맞추기). 없으면 모두 0(비트 그대로)
///   {"cmd":"enqueue","path":"/c.flac"}                                  고르기: "gain_db":-6.2
///   {"cmd":"replace_next","paths":["/d.flac"],"after_index":0}         지금 곡 뒤를 통째로 바꿈(after_index·gains_db 는 고르기)
///   {"cmd":"jump","index":3}
///   {"cmd":"play"} {"cmd":"pause"} {"cmd":"stop"} {"cmd":"next"}
///   {"cmd":"seek","sec":12.5}
///   {"cmd":"status"}
///   {"cmd":"dsp_get"} {"cmd":"dsp_set","dsp":{...}} {"cmd":"dsp_response","freqs":[...]|"points":200,"rate":48000,"dsp":{...},"per_band":true}
///   {"cmd":"dsp_clear_clips"}                                           잘림 계수기만 0 으로(처리기는 그대로)
///   {"cmd":"set_release_after_pause","sec":30}  또는 "sec":"never"      일시정지 뒤 장치를 놓기까지(실행 중 변경)
///   {"cmd":"input_devices"}                                             입력 장치 목록(읽기만)
///   {"cmd":"live_start","input_uid":"<uid>","rate":48000,"latency_ms":100}   입력 장치 길 시작(rate·latency_ms 는 고르기)
///   {"cmd":"live_stop"}
///   {"cmd":"volume","value":0.25}                                       장치 볼륨(장치 쪽, 샘플은 그대로). value 가 없으면 읽기만
///   {"cmd":"mute","on":true}                                            장치 음소거. on 이 없으면 읽기만
///   {"cmd":"quit"}   서버를 끝낸다(멈추고 장치를 처음대로 돌린 뒤)
/// 응답: {"ok":true, ...} 또는 {"ok":false,"error":"..."}. 거절(EngineRejection)이면 "code" 와 "current_index"·숫자 칸(details)도 싣는다.
/// 응답과 status 의 키 규칙: 값이 없으면 키를 뺀다(null 을 보내지 않는다).
public final class ControlServer: @unchecked Sendable {
    public let socketPath: String
    public let player: Player
    /// 장치 이름표 → 장치
    let resolveDevice: @Sendable (String) throws -> any OutputDevice
    /// devices 명령에 줄 목록
    let listDevices: @Sendable () -> Any
    /// 입력 장치 이름표 → 입력 장치(live_start)
    let resolveInputDevice: (@Sendable (String) throws -> any InputDevice)?
    let listInputDevices: (@Sendable () -> Any)?
    private var listenFD: Int32 = -1
    private let stopped = DispatchSemaphore(value: 0)
    private let lock = NSLock()
    private var running = false

    public init(socketPath: String, player: Player,
                resolveDevice: @escaping @Sendable (String) throws -> any OutputDevice,
                listDevices: @escaping @Sendable () -> Any,
                resolveInputDevice: (@Sendable (String) throws -> any InputDevice)? = nil,
                listInputDevices: (@Sendable () -> Any)? = nil) {
        self.socketPath = socketPath
        self.player = player
        self.resolveDevice = resolveDevice
        self.listDevices = listDevices
        self.resolveInputDevice = resolveInputDevice
        self.listInputDevices = listInputDevices
    }

    public func start() throws {
        // 남은 소켓 파일은 지운다. 소켓이 아닌 파일이면 건드리지 않고 거절.
        var st = stat()
        if lstat(socketPath, &st) == 0 {
            guard (st.st_mode & S_IFMT) == S_IFSOCK else {
                throw EngineError("소켓 경로에 다른 파일이 있음: \(socketPath)")
            }
            unlink(socketPath)
        }
        let fd = socket(AF_UNIX, SOCK_STREAM, 0)
        guard fd >= 0 else { throw EngineError("socket() 실패: errno \(errno)") }
        var addr = sockaddr_un()
        addr.sun_family = sa_family_t(AF_UNIX)
        let bytes = Array(socketPath.utf8)
        let cap = MemoryLayout.size(ofValue: addr.sun_path)
        guard bytes.count < cap else {
            close(fd)
            throw EngineError("소켓 경로가 너무 김(\(bytes.count)바이트, 최대 \(cap - 1))")
        }
        withUnsafeMutableBytes(of: &addr.sun_path) { raw in
            raw.copyBytes(from: bytes)
            raw[bytes.count] = 0
        }
        addr.sun_len = UInt8(MemoryLayout<sockaddr_un>.size)
        let r = withUnsafePointer(to: &addr) {
            $0.withMemoryRebound(to: sockaddr.self, capacity: 1) { bind(fd, $0, socklen_t(MemoryLayout<sockaddr_un>.size)) }
        }
        guard r == 0 else {
            close(fd)
            throw EngineError("bind 실패(\(socketPath)): errno \(errno)")
        }
        chmod(socketPath, 0o600)
        guard listen(fd, 8) == 0 else {
            close(fd)
            throw EngineError("listen 실패: errno \(errno)")
        }
        lock.withLock {
            listenFD = fd
            running = true
        }
        let t = Thread { [self] in acceptLoop(fd) }
        t.name = "deskengine-accept"
        t.start()
    }

    /// quit 명령이나 stop() 까지 기다린다.
    public func wait() { stopped.wait() }

    public func stop() {
        let fd: Int32 = lock.withLock {
            guard running else { return -1 }
            running = false
            let f = listenFD
            listenFD = -1
            return f
        }
        guard fd >= 0 else { return }
        Darwin.shutdown(fd, SHUT_RDWR)
        close(fd)
        unlink(socketPath)
        stopped.signal()
    }

    private func acceptLoop(_ fd: Int32) {
        while true {
            let c = accept(fd, nil, nil)
            if c < 0 {
                if lock.withLock({ !running }) { return }
                if errno == EINTR { continue }
                return
            }
            var one: Int32 = 1
            setsockopt(c, SOL_SOCKET, SO_NOSIGPIPE, &one, socklen_t(MemoryLayout<Int32>.size))
            let t = Thread { [self] in clientLoop(c) }
            t.name = "deskengine-client"
            t.start()
        }
    }

    private func clientLoop(_ c: Int32) {
        defer { close(c) }
        var pending = Data()
        var buf = [UInt8](repeating: 0, count: 65536)
        while true {
            let n = read(c, &buf, buf.count)
            if n <= 0 { return }
            pending.append(contentsOf: buf[0..<n])
            while let nl = pending.firstIndex(of: 0x0A) {
                let lineData = pending[pending.startIndex..<nl]
                pending.removeSubrange(pending.startIndex...nl)
                let line = String(decoding: lineData, as: UTF8.self).trimmingCharacters(in: .whitespacesAndNewlines)
                if line.isEmpty { continue }
                let (resp, quit) = handle(line)
                var out = resp
                out.append(0x0A)
                let ok = out.withUnsafeBytes { p -> Bool in
                    var off = 0
                    while off < p.count {
                        let w = write(c, p.baseAddress! + off, p.count - off)
                        if w <= 0 { return false }
                        off += w
                    }
                    return true
                }
                if quit {
                    player.shutdown()
                    stop()
                    return
                }
                if !ok { return }
            }
        }
    }

    /// 명령 한 줄 처리. (응답 JSON 바이트, 서버를 끝낼지)
    public func handle(_ line: String) -> (Data, Bool) {
        func reply(_ o: [String: Any]) -> Data {
            (try? JSONSerialization.data(withJSONObject: o, options: [.sortedKeys, .withoutEscapingSlashes])) ?? Data("{\"ok\":false}".utf8)
        }
        guard let obj = (try? JSONSerialization.jsonObject(with: Data(line.utf8))) as? [String: Any],
              let cmd = obj["cmd"] as? String else {
            return (reply(["ok": false, "error": "JSON 한 줄과 \"cmd\" 가 필요함"]), false)
        }
        do {
            switch cmd {
            case "devices":
                return (reply(["ok": true, "devices": listDevices()]), false)
            case "open":
                guard let q = obj["device"] as? String ?? (obj["device"] as? Int).map(String.init) else {
                    throw EngineError("open 에는 \"device\" 가 필요함")
                }
                let dev = try resolveDevice(q)
                try player.open(dev)
                return (reply(["ok": true, "device": JSONOut.object(dev.identity)]), false)
            case "load":
                try onlyKeys(obj, ["paths", "keep_device", "play", "start_sec", "gains_db"])
                guard let paths = obj["paths"] as? [String], !paths.isEmpty else { throw EngineError("load 에는 \"paths\" 배열이 필요함") }
                var o = LoadOptions()
                if let v = obj["keep_device"] { guard isJSONBool(v), let b = v as? Bool else { throw EngineError("keep_device 는 true/false") }; o.keepDevice = b }
                if let v = obj["play"] { guard isJSONBool(v), let b = v as? Bool else { throw EngineError("play 는 true/false") }; o.play = b }
                if let v = obj["start_sec"] { guard let n = v as? NSNumber, !isJSONBool(v) else { throw EngineError("start_sec 는 숫자") }; o.startSec = n.doubleValue }
                if let v = obj["gains_db"] { o.gainsDb = try gainList(v, count: paths.count) }
                let r = try player.load(paths, options: o)
                return (reply(["ok": true, "tracks": JSONOut.object(r.tracks), "kept_device": r.keptDevice, "state": r.state]), false)
            case "replace_next":
                try onlyKeys(obj, ["paths", "after_index", "gains_db"])
                guard let paths = obj["paths"] as? [String] else { throw EngineError("replace_next 에는 \"paths\" 배열이 필요함(빈 배열이면 다음 곡들을 모두 뺌)") }
                var after: Int?
                if let v = obj["after_index"], !(v is NSNull) {
                    guard let n = v as? Int, !isJSONBool(v) else { throw EngineError("after_index 는 정수") }
                    after = n
                }
                let r = try player.replaceNext(paths, afterIndex: after,
                                               gainsDb: try obj["gains_db"].map { try gainList($0, count: paths.count) } ?? [])
                var o = (JSONOut.object(r) as? [String: Any]) ?? [:]
                o["ok"] = true
                return (reply(o), false)
            case "jump":
                guard let v = obj["index"], let n = v as? Int, !isJSONBool(v) else { throw EngineError("jump 에는 정수 \"index\" 가 필요함") }
                let at = try player.jump(to: n)
                return (reply(["ok": true, "index": at, "state": player.status().state]), false)
            case "dsp_get":
                return (reply(["ok": true, "dsp": JSONOut.object(player.dspStatus())]), false)
            case "dsp_set":
                guard let d = obj["dsp"] else { throw EngineError("dsp_set 에는 \"dsp\" 객체가 필요함(전체 설정)") }
                let st = try player.setDSP(try DSPSettings.parse(d))
                return (reply(["ok": true, "dsp": JSONOut.object(st)]), false)
            case "dsp_response":
                var settings: DSPSettings?
                if let d = obj["dsp"] { settings = try DSPSettings.parse(d) }
                var freqs: [Double]?
                if let v = obj["freqs"] {
                    guard let a = v as? [NSNumber], !a.isEmpty, a.count <= 8192 else { throw EngineError("freqs 는 숫자 배열(1…8192개)") }
                    freqs = a.map(\.doubleValue)
                    guard freqs!.allSatisfy({ $0.isFinite && $0 > 0 }) else { throw EngineError("freqs 는 0 보다 큰 주파수(Hz)") }
                }
                var rate: Double?
                if let v = obj["rate"] {
                    guard let n = v as? NSNumber, !isJSONBool(v), n.doubleValue >= 8000, n.doubleValue <= 1_536_000 else { throw EngineError("rate 는 8000…1536000") }
                    rate = n.doubleValue
                }
                let points = (obj["points"] as? Int) ?? 200
                var perBand = false
                if let v = obj["per_band"] { guard isJSONBool(v), let b = v as? Bool else { throw EngineError("per_band 는 true/false") }; perBand = b }
                let r = player.dspResponse(settings: settings, sampleRate: rate, freqs: freqs, points: points, perBand: perBand)
                return (reply(["ok": true, "response": JSONOut.object(r)]), false)
            case "dsp_clear_clips":
                let was = player.clearClips()
                return (reply(["ok": true, "cleared": was, "dsp": JSONOut.object(player.dspStatus())]), false)
            case "set_release_after_pause":
                guard let v = obj["sec"] else { throw EngineError("set_release_after_pause 에는 \"sec\"(초 또는 \"never\")가 필요함") }
                if let str = v as? String {
                    guard str == "never" else { throw EngineError("sec 는 0 이상 숫자 또는 \"never\"") }
                    try player.setReleaseAfterPause(nil)
                } else {
                    guard let n = v as? NSNumber, !isJSONBool(v) else { throw EngineError("sec 는 0 이상 숫자 또는 \"never\"") }
                    try player.setReleaseAfterPause(n.doubleValue)
                }
                let st = player.status()
                var o: [String: Any] = ["ok": true, "state": st.state, "released": st.released]
                if let t = st.releaseAfterPauseSec { o["release_after_pause_sec"] = t }
                return (reply(o), false)
            case "input_devices":
                guard let l = listInputDevices else { throw EngineError("이 서버는 입력 장치 목록을 주지 않음") }
                return (reply(["ok": true, "devices": l()]), false)
            case "live_start":
                guard let resolve = resolveInputDevice else { throw EngineError("이 서버는 입력 장치 길을 지원하지 않음") }
                guard let q = obj["input_uid"] as? String ?? obj["input"] as? String else {
                    throw EngineError("live_start 에는 \"input_uid\" 가 필요함")
                }
                var rate: Double?
                if let v = obj["rate"] {
                    guard let n = v as? NSNumber, !isJSONBool(v) else { throw EngineError("rate 는 숫자") }
                    rate = n.doubleValue
                }
                var lat: Double?
                if let v = obj["latency_ms"] {
                    guard let n = v as? NSNumber, !isJSONBool(v) else { throw EngineError("latency_ms 는 숫자") }
                    lat = n.doubleValue
                }
                let st = try player.liveStart(input: try resolve(q), rate: rate, latencyMs: lat)
                return (reply(["ok": true, "status": JSONOut.object(st)]), false)
            case "live_stop":
                try player.liveStop()
            case "volume":
                guard let v = obj["value"] else {
                    return (reply(["ok": true, "volume": JSONOut.object(try player.deviceVolume())]), false)
                }
                guard let n = v as? NSNumber, !isJSONBool(v) else {
                    throw EngineRejection("volume 의 value 는 0…1 사이 숫자여야 함", code: "volume_out_of_range")
                }
                var o = (JSONOut.object(try player.setDeviceVolume(n.doubleValue)) as? [String: Any]) ?? [:]
                o["ok"] = true
                return (reply(o), false)
            case "mute":
                guard let v = obj["on"] else {
                    return (reply(["ok": true, "volume": JSONOut.object(try player.deviceVolume())]), false)
                }
                guard isJSONBool(v), let b = v as? Bool else { throw EngineError("mute 의 on 은 true/false") }
                var o = (JSONOut.object(try player.setDeviceMute(b)) as? [String: Any]) ?? [:]
                o["ok"] = true
                return (reply(o), false)
            case "enqueue":
                guard let p = obj["path"] as? String else { throw EngineError("enqueue 에는 \"path\" 가 필요함") }
                try onlyKeys(obj, ["path", "gain_db"])
                let f = try player.enqueue(p, gainDb: try obj["gain_db"].map { try gainList([$0], count: 1)[0] } ?? 0)
                return (reply(["ok": true, "track": JSONOut.object(f)]), false)
            case "play": try player.play()
            case "pause": try player.pause()
            case "stop": try player.stop()
            case "next": try player.next()
            case "seek":
                guard let s = (obj["sec"] as? NSNumber)?.doubleValue else { throw EngineError("seek 에는 숫자 \"sec\" 가 필요함") }
                try player.seek(seconds: s)
            case "status":
                return (reply(["ok": true, "status": JSONOut.object(player.status())]), false)
            case "quit":
                return (reply(["ok": true, "bye": true]), true)
            default:
                throw EngineError("모르는 명령: \(cmd)")
            }
            return (reply(["ok": true, "state": player.status().state]), false)
        } catch let r as EngineRejection {
            var o: [String: Any] = ["ok": false, "error": r.message, "code": r.code]
            if let i = r.currentIndex { o["current_index"] = i }
            for (k, v) in r.details { o[k] = v }
            return (reply(o), false)
        } catch {
            return (reply(["ok": false, "error": "\(error)"]), false)
        }
    }

    /// 한 줄 보내고 한 줄 받는 간단한 클라이언트(`deskengine ctl`, 시험용).
    public static func send(socketPath: String, line: String, timeout: TimeInterval = 30) throws -> String {
        let fd = socket(AF_UNIX, SOCK_STREAM, 0)
        guard fd >= 0 else { throw EngineError("socket() 실패") }
        defer { close(fd) }
        var tv = timeval(tv_sec: Int(timeout), tv_usec: 0)
        setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &tv, socklen_t(MemoryLayout<timeval>.size))
        var one: Int32 = 1
        setsockopt(fd, SOL_SOCKET, SO_NOSIGPIPE, &one, socklen_t(MemoryLayout<Int32>.size))
        var addr = sockaddr_un()
        addr.sun_family = sa_family_t(AF_UNIX)
        let bytes = Array(socketPath.utf8)
        guard bytes.count < MemoryLayout.size(ofValue: addr.sun_path) else { throw EngineError("소켓 경로가 너무 김") }
        withUnsafeMutableBytes(of: &addr.sun_path) { raw in
            raw.copyBytes(from: bytes)
            raw[bytes.count] = 0
        }
        addr.sun_len = UInt8(MemoryLayout<sockaddr_un>.size)
        let r = withUnsafePointer(to: &addr) {
            $0.withMemoryRebound(to: sockaddr.self, capacity: 1) { connect(fd, $0, socklen_t(MemoryLayout<sockaddr_un>.size)) }
        }
        guard r == 0 else { throw EngineError("연결 실패(\(socketPath)): errno \(errno) — serve 가 떠 있나요?") }
        let msg = Array((line.hasSuffix("\n") ? line : line + "\n").utf8)
        var off = 0
        while off < msg.count {
            let w = msg[off...].withUnsafeBytes { write(fd, $0.baseAddress!, $0.count) }
            guard w > 0 else { throw EngineError("보내기 실패") }
            off += w
        }
        var got = Data()
        var buf = [UInt8](repeating: 0, count: 65536)
        while true {
            let n = read(fd, &buf, buf.count)
            if n <= 0 { break }
            got.append(contentsOf: buf[0..<n])
            if got.last == 0x0A { break }
        }
        guard !got.isEmpty else { throw EngineError("응답 없음") }
        return String(decoding: got, as: UTF8.self).trimmingCharacters(in: .newlines)
    }
}
