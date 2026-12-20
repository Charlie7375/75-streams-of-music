import Foundation
import Testing
@testable import EngineCore

/// 시험 음원: ffmpeg lavfi 로 임시 폴더에 한 번 만들어 모든 시험이 같이 쓴다.
enum Fixtures {
    static let ffmpeg = "/opt/homebrew/bin/ffmpeg"
    static let hasFFmpeg = FileManager.default.isExecutableFile(atPath: ffmpeg)
    static let dir = FileManager.default.temporaryDirectory.appendingPathComponent("deskengine-test-signals-v3")
    static let files: [String: String] = {
        do { return try TestSignals.generate(into: dir, ffmpeg: ffmpeg) } catch {
            fatalError("시험 음원 만들기 실패: \(error)")
        }
    }()
    static func path(_ name: String) -> String {
        guard let p = files[name] else { fatalError("시험 음원 없음: \(name)") }
        return p
    }

    static let verifier = Verifier(ffmpeg: ffmpeg)

    static func ffmpegPCM(_ names: [String], _ format: String) throws -> Data {
        try verifier.ffmpegPCM(files: names.map(path), format: format).data ?? Data()
    }
}

/// 재생이 멈출 때까지 기다리며 도중의 status 를 모은다.
@discardableResult
func playToEnd(_ player: Player, timeout: TimeInterval = 60) throws -> [PlayerStatus] {
    var seen: [PlayerStatus] = []
    let deadline = Date().addingTimeInterval(timeout)
    while true {
        let st = player.status()
        seen.append(st)
        if st.state == "stopped" { return seen }
        if Date() > deadline {
            player.shutdown()
            throw EngineError("재생이 \(timeout)초 안에 끝나지 않음")
        }
        Thread.sleep(forTimeInterval: 0.002)
    }
}

/// 가짜 장치가 받은 조각을 물리 형식 바이트로
func physicalBytes(_ seg: CapturedSegment) -> Data {
    DriverSimulator.toPhysical(seg.bytes, virtual: SampleEncoding(seg.virtualFormat)!, physical: SampleEncoding(seg.physicalFormat)!)
}

func firstDifference(_ a: Data, _ b: Data) -> Int? {
    if a == b { return nil }
    return zip(a, b).enumerated().first(where: { $0.element.0 != $0.element.1 })?.offset ?? min(a.count, b.count)
}

func waitFor(_ timeout: TimeInterval = 10, _ cond: () -> Bool) -> Bool {
    let deadline = Date().addingTimeInterval(timeout)
    while Date() < deadline {
        if cond() { return true }
        Thread.sleep(forTimeInterval: 0.002)
    }
    return cond()
}

extension PlayerOptions {
    /// 시험용: 비트 그대로 재생에서 사용자 조작 페이드를 넣지 않는다(seek·jump·pause 뒤 바이트 동일 비교용)
    static var bitExact: PlayerOptions {
        var o = PlayerOptions()
        o.fadeOnUserActions = false
        return o
    }
}

/// 값 배열이 NSNull 을 품지 않았나(응답 키 규칙: 값이 없으면 키를 뺀다)
func containsNull(_ v: Any) -> Bool {
    if v is NSNull { return true }
    if let d = v as? [String: Any] { return d.values.contains(where: containsNull) }
    if let a = v as? [Any] { return a.contains(where: containsNull) }
    return false
}
