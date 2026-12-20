import Foundation
import Testing
@testable import EngineCore

/// Unix 소켓 한 줄 JSON 제어를 가짜 장치(실시간 속도, 소리 없음)로 끝까지 해 본다.
@Suite(.enabled(if: Fixtures.hasFFmpeg, "ffmpeg 가 /opt/homebrew/bin 에 있어야 함"))
struct ControlServerTests {
    func send(_ path: String, _ json: String) throws -> [String: Any] {
        let line = try ControlServer.send(socketPath: path, line: json)
        return try #require(try JSONSerialization.jsonObject(with: Data(line.utf8)) as? [String: Any])
    }

    @Test func fullCommandRoundTrip() throws {
        let sock = FileManager.default.temporaryDirectory.appendingPathComponent("de-\(getpid())-\(UInt32.random(in: 0...99999)).sock").path
        let fake = FakeOutputDevice(profile: .px8Like, pacing: .realtime, captureAudio: false)
        let player = Player()
        let server = ControlServer(socketPath: sock, player: player,
                                   resolveDevice: { _ in fake },
                                   listDevices: { [["id": "fake"]] })
        try server.start()
        defer { server.stop() }

        #expect(try send(sock, #"{"cmd":"devices"}"#)["ok"] as? Bool == true)
        #expect(try send(sock, #"{"cmd":"play"}"#)["ok"] as? Bool == false)    // 장치를 아직 안 열었음
        #expect(try send(sock, #"{"cmd":"open","device":"fake"}"#)["ok"] as? Bool == true)

        let bad = try send(sock, #"{"cmd":"load","paths":["\#(Fixtures.path("fake.dsf"))"]}"#)
        #expect(bad["ok"] as? Bool == false)
        #expect((bad["error"] as? String)?.contains("DSD") == true)

        let a = Fixtures.path("gapless_a_24_96000.flac"), b = Fixtures.path("gapless_b_24_96000.flac")
        let load = try send(sock, #"{"cmd":"load","paths":["\#(a)"]}"#)
        #expect(load["ok"] as? Bool == true)
        #expect(try send(sock, #"{"cmd":"enqueue","path":"\#(b)"}"#)["ok"] as? Bool == true)
        #expect(try send(sock, #"{"cmd":"play"}"#)["ok"] as? Bool == true)
        #expect(waitFor { ((try? send(sock, #"{"cmd":"status"}"#)["status"] as? [String: Any])?["track"] as? [String: Any])?["position_sec"] as? Double ?? 0 > 0.2 })

        let st = try #require(try send(sock, #"{"cmd":"status"}"#)["status"] as? [String: Any])
        #expect(st["state"] as? String == "playing")
        #expect(st["bit_perfect"] as? Bool == true)
        #expect((st["not_bit_perfect_reasons"] as? [Any])?.isEmpty == true)
        #expect((st["frames_out"] as? Int ?? 0) > 0)
        #expect(st["underruns"] as? Int == 0)
        let src = try #require(st["source_format"] as? [String: Any])
        #expect(src["bits_per_sample"] as? Int == 24)
        let df = try #require(st["device_format"] as? [String: Any])
        #expect(df["nominal_rate"] as? Double == 96000)
        #expect((st["warnings"] as? [String])?.contains(where: { $0.contains("0.160") }) == true)

        #expect(try send(sock, #"{"cmd":"pause"}"#)["state"] as? String == "paused")
        #expect(try send(sock, #"{"cmd":"seek","sec":0.5}"#)["ok"] as? Bool == true)
        let ps = try #require(try send(sock, #"{"cmd":"status"}"#)["status"] as? [String: Any])
        #expect((ps["track"] as? [String: Any])?["position_sec"] as? Double == 0.5)
        #expect(try send(sock, #"{"cmd":"play"}"#)["state"] as? String == "playing")
        #expect(try send(sock, #"{"cmd":"next"}"#)["ok"] as? Bool == true)
        let ns = try #require(try send(sock, #"{"cmd":"status"}"#)["status"] as? [String: Any])
        #expect((ns["track"] as? [String: Any])?["index"] as? Int == 1)
        #expect(try send(sock, #"{"cmd":"stop"}"#)["state"] as? String == "stopped")
        #expect(!fake.hogHeldByUs)
        #expect(try fake.nominalSampleRate() == 48000)

        #expect(try send(sock, #"{"cmd":"nope"}"#)["ok"] as? Bool == false)
        #expect(try send(sock, "not json")["ok"] as? Bool == false)
        #expect(try send(sock, #"{"cmd":"quit"}"#)["bye"] as? Bool == true)
    }

    /// 2차 명령: load 선택 항목 · jump · replace_next(거절 응답 형태 포함) · dsp_get/dsp_set/dsp_response · status 새 칸
    @Test func phase2CommandsRoundTrip() throws {
        let sock = FileManager.default.temporaryDirectory.appendingPathComponent("de2-\(getpid())-\(UInt32.random(in: 0...99999)).sock").path
        let fake = FakeOutputDevice(profile: .px8Like, pacing: .realtime, captureAudio: false)
        let player = Player()
        let server = ControlServer(socketPath: sock, player: player, resolveDevice: { _ in fake }, listDevices: { [] })
        try server.start()
        defer { server.stop() }
        #expect(try send(sock, #"{"cmd":"open","device":"fake"}"#)["ok"] as? Bool == true)

        let a = Fixtures.path("gapless_a_24_96000.flac"), b = Fixtures.path("gapless_b_24_96000.flac")
        let n = Fixtures.path("noise_24_96000.flac")
        // 옛 load 응답에도 새 칸이 붙지만 동작은 그대로(stopped)
        let l0 = try send(sock, #"{"cmd":"load","paths":["\#(n)","\#(a)"]}"#)
        #expect(l0["ok"] as? Bool == true && l0["kept_device"] as? Bool == false && l0["state"] as? String == "stopped")
        #expect(try send(sock, #"{"cmd":"load","paths":["\#(n)"],"keep_device":1}"#)["ok"] as? Bool == false)   // true/false 만
        #expect(try send(sock, #"{"cmd":"play"}"#)["ok"] as? Bool == true)
        #expect(fake.hogHeldByUs)

        // 장치를 쥔 채 새 목록, 1초부터 재생
        let l1 = try send(sock, #"{"cmd":"load","paths":["\#(n)","\#(a)","\#(b)"],"keep_device":true,"play":true,"start_sec":1}"#)
        #expect(l1["kept_device"] as? Bool == true && l1["state"] as? String == "playing")
        let j = try send(sock, #"{"cmd":"jump","index":1}"#)
        #expect(j["ok"] as? Bool == true && j["index"] as? Int == 1)
        #expect(try send(sock, #"{"cmd":"jump","index":1.5}"#)["ok"] as? Bool == false)
        #expect(try send(sock, #"{"cmd":"jump","index":9}"#)["ok"] as? Bool == false)

        // 지금 곡(1번)이 아닌 곡 뒤를 바꾸라고 하면 거절 + code + current_index
        let rej = try send(sock, #"{"cmd":"replace_next","paths":["\#(n)"],"after_index":0}"#)
        #expect(rej["ok"] as? Bool == false && rej["code"] as? String == "index_mismatch" && rej["current_index"] as? Int == 1)
        let rn = try send(sock, #"{"cmd":"replace_next","paths":["\#(n)"],"after_index":1}"#)
        #expect(rn["ok"] as? Bool == true && rn["current_index"] as? Int == 1 && rn["replaced"] as? Int == 1)
        #expect(rn["queue"] as? [String] == [n, a, n])
        #expect(rn["discarded_frames"] is Int)

        // 소리 처리
        let g0 = try #require(try send(sock, #"{"cmd":"dsp_get"}"#)["dsp"] as? [String: Any])
        #expect((g0["active"] as? [String])?.isEmpty == true && g0["installed"] as? Bool == false)
        #expect(try send(sock, #"{"cmd":"dsp_set","dsp":{"eq":{"enabled":true,"bands":[{"type":"peak","freq_hz":1000,"gain_db":40}]}}}"#)["ok"] as? Bool == false)
        let set = try send(sock, #"{"cmd":"dsp_set","dsp":{"eq":{"enabled":true,"bands":[{"type":"peak","freq_hz":1000,"gain_db":4,"q":1}]},"headroom":{"enabled":true,"db":-3}}}"#)
        let d1 = try #require(set["dsp"] as? [String: Any])
        #expect(d1["active"] as? [String] == ["Parametric EQ", "Headroom −3dB"])
        #expect(d1["installed"] as? Bool == true && d1["output_bits"] as? Int == 24)
        #expect((d1["suggested_headroom_db"] as? Double ?? 0) <= -4)
        let st = try #require(try send(sock, #"{"cmd":"status"}"#)["status"] as? [String: Any])
        #expect(st["bit_perfect"] as? Bool == false)
        #expect((st["not_bit_perfect_reasons"] as? [String])?.contains("소리 처리 켜짐: Parametric EQ, Headroom −3dB") == true)
        #expect(st["dsp"] as? [String] == ["Parametric EQ", "Headroom −3dB"])
        #expect(st["engine_pid"] as? Int == Int(getpid()))
        #expect(st["engine_version"] as? String == EngineInfo.version)
        #expect(st["engine_started_at"] is String)
        #expect(st["device_held"] as? Bool == true && st["released"] as? Bool == false)
        #expect(st["release_after_pause_sec"] as? Double == 30)

        let resp = try #require(try send(sock, #"{"cmd":"dsp_response","freqs":[100,1000,10000]}"#)["response"] as? [String: Any])
        #expect(resp["sample_rate"] as? Double == 96000)
        let dbs = try #require(resp["db"] as? [Double])
        #expect(dbs.count == 3 && abs(dbs[1] - 1.0) < 1e-9)   // 1kHz: +4dB − 3dB
        let prev = try #require(try send(sock, #"{"cmd":"dsp_response","points":50,"rate":44100,"dsp":{"headroom":{"enabled":true,"db":-6}}}"#)["response"] as? [String: Any])
        #expect((prev["freqs"] as? [Double])?.count == 50 && (prev["db"] as? [Double])?.allSatisfy { abs($0 + 6) < 1e-12 } == true)

        let off = try #require(try send(sock, #"{"cmd":"dsp_set","dsp":{}}"#)["dsp"] as? [String: Any])
        #expect(off["installed"] as? Bool == false)
        #expect(waitFor { (try? send(sock, #"{"cmd":"status"}"#)["status"] as? [String: Any])?["bit_perfect"] as? Bool == true })

        #expect(try send(sock, #"{"cmd":"stop"}"#)["state"] as? String == "stopped")
        #expect(!fake.hogHeldByUs)
        #expect(try fake.nominalSampleRate() == 48000)
    }
}
