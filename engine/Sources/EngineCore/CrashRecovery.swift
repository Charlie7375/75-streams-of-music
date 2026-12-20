import Foundation

/// 재생을 시작하며 장치를 바꾸기 «전에» 적어 두는 기록. 정상으로 장치를 놓으면(멈춤·종료·긴 일시정지) 지운다.
/// 다음에 엔진이 켜질 때 이 파일이 남아 있으면 지난번 엔진이 장치를 돌려놓지 못하고 끝났다(kill -9·충돌·전원)는 뜻이다.
///
/// touched* 는 이 엔진이 장치에 «요청한» 값들이다(요청 직전에 적는다 — 바꾸는 도중에 죽어도 남도록).
/// 되돌리기는 장치의 지금 값이 이 목록에 있을 때만 한다: 지금 값이 목록에 없으면 그 뒤에 다른 앱이나 사람이
/// 바꾼 것으로 보고 건드리지 않는다.
public struct DeviceHoldRecord: Codable, Sendable, Equatable {
    public var format = 1
    public var engineVersion: String
    public var pid: Int32
    public var writtenAt: String
    public var deviceUID: String
    public var deviceName: String
    public var savedRate: Double?
    public var savedPhysical: PCMFormat?
    public var savedVirtual: PCMFormat?
    public var savedMixing: Bool?
    public var mixingChanged = false
    public var hogRequested = false
    public var touchedRates: [Double] = []
    public var touchedPhysicals: [PCMFormat] = []
    public var touchedVirtuals: [PCMFormat] = []
}

/// 켤 때 되돌리기를 한 결과(status 의 recovery, 엔진 기록)
public struct RecoveryReport: Codable, Sendable {
    public var at: String
    public var stateFile: String
    public var previousPid: Int32?
    public var previousEngineVersion: String?
    public var recordWrittenAt: String?
    public var deviceUid: String?
    public var deviceName: String?
    /// 되돌린 것
    public var restored: [String] = []
    /// 일부러 두고 간 것(다른 앱이 바꿨거나 쓰는 중)
    public var leftAlone: [String] = []
    public var errors: [String] = []
    /// 참고(실패는 아님)
    public var notes: [String] = []
    /// 상태 파일을 지웠나(남겼으면 다음에 켤 때 다시 본다)
    public var fileRemoved = false
    public var summary = ""
}

public enum CrashRecovery {
    /// 상태 파일 기본 자리: 소켓 옆. /x/engine.sock → /x/engine.state.json
    public static func defaultStateFile(forSocket socket: String) -> URL {
        let u = URL(fileURLWithPath: socket)
        let base = u.pathExtension == "sock" ? u.deletingPathExtension() : u
        return base.deletingLastPathComponent().appendingPathComponent(base.lastPathComponent + ".state.json")
    }

    public static func load(_ url: URL) throws -> DeviceHoldRecord? {
        guard FileManager.default.fileExists(atPath: url.path) else { return nil }
        let d = try Data(contentsOf: url)
        return try JSONDecoder().decode(DeviceHoldRecord.self, from: d)
    }

    public static func write(_ rec: DeviceHoldRecord, to url: URL) throws {
        let e = JSONEncoder()
        e.outputFormatting = [.prettyPrinted, .sortedKeys, .withoutEscapingSlashes]
        let d = try e.encode(rec)
        try FileManager.default.createDirectory(at: url.deletingLastPathComponent(), withIntermediateDirectories: true)
        try d.write(to: url, options: .atomic)
        chmod(url.path, 0o600)
    }

    public static func remove(_ url: URL) {
        try? FileManager.default.removeItem(at: url)
    }

    /// 상태 파일이 남아 있으면 그 장치를 처음 값으로 되돌린다. 파일이 없으면 nil.
    /// resolve: 장치 UID → 장치(진짜는 CoreAudio 에서 찾고, 가짜는 가짜 장치)
    public static func recover(stateFile url: URL, resolve: (String) throws -> any OutputDevice,
                               rateTimeout: TimeInterval = 3, formatTimeout: TimeInterval = 2) -> RecoveryReport? {
        guard FileManager.default.fileExists(atPath: url.path) else { return nil }
        var r = RecoveryReport(at: isoTime(Date()), stateFile: url.path)
        let rec: DeviceHoldRecord
        do {
            guard let x = try load(url) else { return nil }
            rec = x
        } catch {
            let bad = url.appendingPathExtension("unreadable")
            try? FileManager.default.removeItem(at: bad)
            try? FileManager.default.moveItem(at: url, to: bad)
            r.errors.append("상태 파일을 읽지 못함(\(error)) → \(bad.lastPathComponent) 로 옮김. 장치는 건드리지 않음")
            r.summary = "상태 파일을 읽지 못해 되돌리지 않음"
            return r
        }
        r.previousPid = rec.pid
        r.previousEngineVersion = rec.engineVersion
        r.recordWrittenAt = rec.writtenAt
        r.deviceUid = rec.deviceUID
        r.deviceName = rec.deviceName

        // 지난 엔진이 아직 살아 있으면(같은 상태 파일을 쓰는 엔진이 둘) 아무것도 하지 않는다.
        if rec.pid != getpid(), processAlive(rec.pid), HAL.processName(rec.pid) == "deskengine" {
            r.leftAlone.append("이 상태 파일을 쓴 엔진(pid \(rec.pid))이 아직 살아 있음 — 장치를 건드리지 않고 파일도 남김")
            r.summary = "지난 엔진이 살아 있어 되돌리지 않음"
            return r
        }

        let dev: any OutputDevice
        do { dev = try resolve(rec.deviceUID) } catch {
            r.errors.append("장치 «\(rec.deviceName)»(uid \(rec.deviceUID))를 찾지 못함: \(error) — 파일을 남겨 다음에 다시 봄")
            r.summary = "장치가 없어 되돌리지 못함"
            return r
        }

        if let owner = try? dev.hogOwner(), owner != -1, owner != getpid() {
            if owner != rec.pid && processAlive(owner) {
                r.leftAlone.append("다른 프로세스(pid \(owner) \(HAL.processName(owner) ?? ""))가 장치를 독점 중 — 되돌리지 않음(파일을 남겨 다음에 다시 봄)")
                r.summary = "다른 앱이 장치를 독점 중이라 되돌리지 않음"
                return r
            }
            r.notes.append("hog 소유자가 이미 끝난 프로세스(pid \(owner))로 남아 있음 — 그래도 되돌리기를 시도")
        }

        // 레이트
        if let saved = rec.savedRate, let cur = try? dev.nominalSampleRate(), !ratesEqual(cur, saved) {
            if rec.touchedRates.contains(where: { ratesEqual($0, cur) }) {
                do {
                    let res = try DeviceOps.requestAndConfirm(dev, .nominalRate, what: "레이트 되돌리기", timeout: rateTimeout,
                                                              request: { try dev.requestNominalSampleRate(saved) },
                                                              matches: { ratesEqual(try dev.nominalSampleRate(), saved) })
                    r.restored.append("레이트 \(rateLabel(cur)) → \(rateLabel(saved))\(res.notified ? "" : "(HAL 변경 알림은 오지 않음)")")
                } catch { r.errors.append("레이트 되돌리기 실패: \(error)") }
            } else {
                r.leftAlone.append("레이트가 지금 \(rateLabel(cur)) — 지난 엔진이 바꾼 값이 아님(다른 앱·사람이 바꾼 것으로 보고 둠)")
            }
        }

        // 물리 형식
        if let saved = rec.savedPhysical, let cur = try? dev.physicalFormat(), !cur.sameLayout(as: saved) {
            if rec.touchedPhysicals.contains(where: { $0.sameLayout(as: cur) }) {
                let want = saved.withRate((try? dev.nominalSampleRate()) ?? saved.sampleRate)
                do {
                    let res = try DeviceOps.requestAndConfirm(dev, .physicalFormat, what: "물리 형식 되돌리기", timeout: formatTimeout,
                                                              request: { try dev.requestPhysicalFormat(want) },
                                                              matches: { (try dev.physicalFormat()).sameLayout(as: saved) })
                    r.restored.append("물리 형식 «\(cur.label)» → «\(want.label)»\(res.notified ? "" : "(HAL 변경 알림은 오지 않음)")")
                } catch { r.errors.append("물리 형식 되돌리기 실패: \(error)") }
            } else {
                r.leftAlone.append("물리 형식이 지금 «\(cur.label)» — 지난 엔진이 바꾼 값이 아님(두고 감)")
            }
        }

        // 가상 형식(정수 모드였으면 보통 물리 형식을 되돌릴 때 함께 돌아온다)
        if let saved = rec.savedVirtual, let cur = try? dev.virtualFormat(), SampleEncoding(cur) != SampleEncoding(saved) {
            if rec.touchedVirtuals.contains(where: { SampleEncoding($0) == SampleEncoding(cur) }) || cur.isNonMixable {
                do {
                    try dev.requestVirtualFormat(saved.withRate((try? dev.nominalSampleRate()) ?? saved.sampleRate))
                    r.restored.append("가상 형식 «\(cur.label)» → «\(saved.label)»")
                } catch { r.errors.append("가상 형식 되돌리기 실패: \(error)") }
            } else {
                r.leftAlone.append("가상 형식이 지금 «\(cur.label)» — 지난 엔진이 바꾼 값이 아님(두고 감)")
            }
        }

        // 믹싱
        if rec.mixingChanged, let m = rec.savedMixing {
            let st = dev.mixing()
            if st.present, let v = st.value, v != m {
                do {
                    try dev.setMixing(m)
                    r.restored.append("믹싱 \(m ? "켜기" : "끄기")로 되돌림")
                } catch { r.errors.append("믹싱 되돌리기 실패: \(error)") }
            }
        }

        if r.errors.isEmpty {
            remove(url)
            r.fileRemoved = true
        }
        if r.restored.isEmpty && r.errors.isEmpty {
            r.summary = r.leftAlone.isEmpty ? "장치가 이미 처음 값이었음(되돌릴 것 없음)" : "되돌릴 것 없음(일부는 다른 앱이 바꾼 것으로 보고 둠)"
        } else if r.errors.isEmpty {
            r.summary = "지난번 비정상 종료 뒤 남은 설정을 되돌림: " + r.restored.joined(separator: ", ")
        } else {
            r.summary = "되돌리기 일부 실패(상태 파일을 남김): " + r.errors.joined(separator: "; ")
        }
        return r
    }
}
