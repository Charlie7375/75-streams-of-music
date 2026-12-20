import Foundation
import Testing
@testable import EngineCore

/// 4차 작업: 장치 볼륨(volume·mute 명령). 모두 가짜 장치로만 — 실제 장치에는 쓰지 않는다.
private func rejection(_ f: () throws -> Void) -> EngineRejection? {
    do {
        try f()
        return nil
    } catch let r as EngineRejection {
        return r
    } catch {
        return nil
    }
}

private func volumeEvents(_ f: FakeOutputDevice) -> [String] {
    f.events.filter { $0.hasPrefix("volume ") || $0.hasPrefix("mute ") }
}

private func fake(_ edit: (inout FakeOutputDevice.Profile) -> Void = { _ in }) -> FakeOutputDevice {
    var p = FakeOutputDevice.Profile.px8Like
    edit(&p)
    return FakeOutputDevice(profile: p)
}

struct VolumeTests {
    @Test func summarizePicksMainVolumeElseChannelsAndOmitsMissingValues() throws {
        let main = DeviceVolumeStatus.summarize([
            VolumeElementInfo(element: 0, scalar: 0.25, scalarSettable: true, db: -20, dbRange: [-45, 0], mute: false, muteSettable: true),
            VolumeElementInfo(element: 1, scalar: 0.9, scalarSettable: true),
        ])
        #expect(main.present && main.control == "main" && main.elements == [0] && main.scalar == 0.25 && main.channels == nil)
        #expect(main.db == -20 && main.dbRange == [-45, 0] && main.settable && main.mute == false && main.muteSettable == true)

        let ch = DeviceVolumeStatus.summarize([
            VolumeElementInfo(element: 1, scalar: 0.4, scalarSettable: true, db: -10, mute: false, muteSettable: true),
            VolumeElementInfo(element: 2, scalar: 0.3, scalarSettable: true, db: -14, mute: true, muteSettable: true),
        ])
        #expect(ch.control == "channels" && ch.elements == [1, 2] && ch.scalar == 0.3 && ch.channels == [0.4, 0.3])
        #expect(ch.db == -14)   // 가장 작은 채널의 dB
        #expect(ch.mute == false && ch.muteChannels == [false, true] && ch.muteSettable == true)

        let none = DeviceVolumeStatus.summarize([])
        #expect(!none.present && !none.settable && none.control == nil && none.scalar == nil && none.mute == nil)

        let inf = DeviceVolumeStatus.summarize([VolumeElementInfo(element: 0, scalar: 0, scalarSettable: true, db: -.infinity)])
        #expect(inf.present && inf.db == nil)   // −∞ dB 는 키를 뺀다

        // JSON: 값이 없는 칸은 키가 없고 null 이 없다
        let o = try #require(JSONOut.object(none) as? [String: Any])
        #expect(!containsNull(o) && o["scalar"] == nil && o["present"] as? Bool == false)
    }

    @Test func volumeCommandWritesDeviceVolumeAndReturnsReadBack() throws {
        let f = fake()
        let player = Player(device: f)
        let st0 = try #require(player.status().deviceVolume)
        #expect(st0.present && st0.control == "main" && abs((st0.scalar ?? 0) - 0.16) < 1e-6 && st0.maxStepUp == 0.15)
        #expect(st0.mute == false && st0.dbRange == [-45, 0] && st0.blockedReason == nil)
        let r = try player.setDeviceVolume(0.25)
        #expect(r.requested == 0.25 && r.changed && abs((r.before.scalar ?? 0) - 0.16) < 1e-6)
        #expect(r.volume.scalar == 0.25 && r.notes.isEmpty)
        #expect(volumeEvents(f) == ["volume 0 0.2500"])
        #expect(player.status().deviceVolume?.scalar == 0.25)
        #expect(f.volumes().first?.scalar == 0.25)
    }

    @Test func raisingMoreThanTheStepIsRejectedButLoweringIsNot() throws {
        let f = fake()
        let player = Player(device: f)
        let r = try #require(rejection { _ = try player.setDeviceVolume(0.40) })
        #expect(r.code == "volume_step_too_large" && r.message.contains("0.150"))
        #expect(abs((r.details["current"] ?? 0) - 0.16) < 1e-6 && abs((r.details["max_allowed"] ?? 0) - 0.31) < 1e-6 && r.details["max_step_up"] == 0.15)
        #expect(volumeEvents(f).isEmpty)   // 거절이면 아무것도 쓰지 않음
        _ = try player.setDeviceVolume(0.31)   // 정확히 +0.15 는 됨
        _ = try player.setDeviceVolume(0.0)    // 내리는 것은 제한 없음
        _ = try player.setDeviceVolume(0.15)
        #expect(rejection { _ = try player.setDeviceVolume(0.31) }?.code == "volume_step_too_large")
        #expect(volumeEvents(f) == ["volume 0 0.3100", "volume 0 0.0000", "volume 0 0.1500"])

        var o = PlayerOptions()
        o.volumeMaxStepUp = 0.5
        let p2 = Player(device: fake(), options: o)
        #expect(try p2.setDeviceVolume(0.66).volume.scalar == 0.66)
    }

    @Test func outOfRangeAndNonFiniteValuesAreRejected() throws {
        let f = fake()
        let player = Player(device: f)
        for v in [-0.01, 1.01, Double.nan, Double.infinity, -Double.infinity] {
            #expect(rejection { _ = try player.setDeviceVolume(v) }?.code == "volume_out_of_range", "\(v)")
        }
        #expect(volumeEvents(f).isEmpty)
    }

    @Test func deviceWithoutVolumeOrNotSettableIsRejectedWithReason() throws {
        let plain = FakeOutputDevice(profile: FakeOutputDevice.Profile())   // 볼륨·음소거 없음
        let p1 = Player(device: plain)
        let st = try #require(p1.status().deviceVolume)
        #expect(!st.present && !st.settable && st.note.contains("볼륨 조절") && st.mute == nil)
        #expect(rejection { _ = try p1.setDeviceVolume(0.1) }?.code == "volume_unavailable")
        #expect(rejection { _ = try p1.setDeviceMute(true) }?.code == "mute_unavailable")

        let fixed = fake { $0.volumeSettable = false; $0.muteSettable = false }
        let p2 = Player(device: fixed)
        #expect(p2.status().deviceVolume?.settable == false)
        #expect(rejection { _ = try p2.setDeviceVolume(0.1) }?.code == "volume_not_settable")
        #expect(rejection { _ = try p2.setDeviceMute(true) }?.code == "mute_not_settable")
        #expect(volumeEvents(fixed).isEmpty && volumeEvents(plain).isEmpty)

        let none = Player()
        #expect(throws: EngineError.self) { _ = try none.setDeviceVolume(0.1) }   // open 전
        #expect(none.status().deviceVolume == nil)
    }

    @Test func channelVolumesAreSetEquallyAndTheLoudestRiseCounts() throws {
        let f = fake { $0.volumeScalar = nil; $0.channelVolumes = [0.2, 0.3] }
        let player = Player(device: f)
        let st = try #require(player.status().deviceVolume)
        #expect(st.control == "channels" && st.elements == [1, 2] && st.scalar == 0.2 && st.channels == [0.2, 0.3])
        let r = try player.setDeviceVolume(0.3)
        #expect(r.volume.channels == [0.3, 0.3] && r.volume.scalar == 0.3)
        #expect(r.notes.contains { $0.contains("좌우 차이") && $0.contains("0.200") && $0.contains("0.300") })
        #expect(volumeEvents(f) == ["volume 1 0.3000", "volume 2 0.3000"])
        #expect(rejection { _ = try player.setDeviceVolume(0.5) }?.code == "volume_step_too_large")

        // 한 채널만 낮았으면 그 채널이 오르는 폭으로 본다(귀 보호)
        let g = fake { $0.volumeScalar = nil; $0.channelVolumes = [0.1, 0.4] }
        let p2 = Player(device: g)
        let rj = try #require(rejection { _ = try p2.setDeviceVolume(0.3) })
        #expect(rj.code == "volume_step_too_large" && abs((rj.details["max_allowed"] ?? 0) - 0.25) < 1e-6)
        #expect(volumeEvents(g).isEmpty)
    }

    @Test func deviceRoundingAndLateApplyAreReadBack() throws {
        let f = fake { $0.volumeStep = 1.0 / 16; $0.volumeApplyDelay = 0.05 }
        let player = Player(device: f)
        let r = try player.setDeviceVolume(0.2)   // 장치는 1/16 단계 → 0.1875
        #expect(r.changed && abs((r.volume.scalar ?? 0) - 0.1875) < 1e-6)
        #expect(r.notes.contains { $0.contains("0.1875") && $0.contains("단계") })
        // 같은 단계로 반올림되는 작은 변화 → 바뀌지 않았다고 알림
        let r2 = try player.setDeviceVolume(0.19)
        #expect(!r2.changed && r2.notes.contains { $0.contains("바뀌지 않음") })
    }

    @Test func muteCanBeSetAndCleared() throws {
        let f = fake()
        let player = Player(device: f)
        let on = try player.setDeviceMute(true)
        #expect(on.requestedMute == true && on.changed && on.volume.mute == true && on.before.mute == false)
        #expect(player.status().deviceVolume?.mute == true)
        let off = try player.setDeviceMute(false)
        #expect(off.volume.mute == false && off.notes.contains { $0.contains("지금 볼륨 0.160") })
        #expect(volumeEvents(f) == ["mute 0 on", "mute 0 off"])
    }

    @Test func anotherProcessHoldingTheDeviceBlocksVolumeAndMute() throws {
        let f = fake { $0.foreignHogPID = 1 }
        let player = Player(device: f)
        let st = try #require(player.status().deviceVolume)
        #expect(st.blockedReason?.contains("pid 1") == true)
        #expect(rejection { _ = try player.setDeviceVolume(0.1) }?.code == "hogged_by_other")
        #expect(rejection { _ = try player.setDeviceMute(true) }?.code == "hogged_by_other")
        #expect(volumeEvents(f).isEmpty)
    }

    @Test func statusRereadsVolumeChangedOutsideTheEngine() throws {
        let f = fake()
        let player = Player(device: f)
        #expect(abs((player.status().deviceVolume?.scalar ?? 0) - 0.16) < 1e-6)
        f.externalSetVolume(0.5)   // 장치를 놓은 동안 시스템에서 바꾼 것처럼
        #expect(player.status().deviceVolume?.scalar == 0.5)
        #expect(volumeEvents(f).isEmpty)
    }

    @Test func controlServerVolumeAndMuteCommands() throws {
        let f = fake()
        let player = Player(device: f)
        let server = ControlServer(socketPath: "/nonexistent/never-used.sock", player: player,
                                   resolveDevice: { _ in f }, listDevices: { [] })
        func send(_ line: String) throws -> [String: Any] {
            let d = server.handle(line).0
            let o = try #require(try JSONSerialization.jsonObject(with: d) as? [String: Any])
            #expect(!containsNull(o), "\(line)")
            return o
        }
        let read = try send(#"{"cmd":"volume"}"#)
        let rv = try #require(read["volume"] as? [String: Any])
        #expect(read["ok"] as? Bool == true && rv["control"] as? String == "main" && rv["max_step_up"] as? Double == 0.15)
        #expect(rv["db_range"] as? [Double] == [-45, 0] && rv["mute"] as? Bool == false && rv["channels"] == nil && rv["blocked_reason"] == nil)

        let set = try send(#"{"cmd":"volume","value":0.2}"#)
        #expect(set["ok"] as? Bool == true && set["requested"] as? Double == 0.2 && set["changed"] as? Bool == true)
        #expect((set["volume"] as? [String: Any])?["scalar"] as? Double == 0.2)
        #expect((set["before"] as? [String: Any])?["scalar"] as? Double == 0.16)
        #expect(set["requested_mute"] == nil && (set["notes"] as? [String]) == [])

        let big = try send(#"{"cmd":"volume","value":0.9}"#)
        #expect(big["ok"] as? Bool == false && big["code"] as? String == "volume_step_too_large")
        #expect(big["current"] as? Double == 0.2 && abs((big["max_allowed"] as? Double ?? 0) - 0.35) < 1e-6 && big["max_step_up"] as? Double == 0.15)
        #expect((big["error"] as? String)?.contains("귀 보호") == true)

        for bad in [#"{"cmd":"volume","value":"0.3"}"#, #"{"cmd":"volume","value":true}"#, #"{"cmd":"volume","value":null}"#,
                    #"{"cmd":"volume","value":1.5}"#, #"{"cmd":"volume","value":-0.1}"#] {
            let o = try send(bad)
            #expect(o["ok"] as? Bool == false && o["code"] as? String == "volume_out_of_range", "\(bad)")
        }
        let m = try send(#"{"cmd":"mute","on":true}"#)
        #expect(m["ok"] as? Bool == true && m["requested_mute"] as? Bool == true && (m["volume"] as? [String: Any])?["mute"] as? Bool == true)
        #expect(try send(#"{"cmd":"mute","on":1}"#)["ok"] as? Bool == false)
        #expect((try send(#"{"cmd":"mute"}"#)["volume"] as? [String: Any])?["mute"] as? Bool == true)
        #expect(try send(#"{"cmd":"mute","on":false}"#)["ok"] as? Bool == true)

        let st = try #require(try send(#"{"cmd":"status"}"#)["status"] as? [String: Any])
        let dv = try #require(st["device_volume"] as? [String: Any])
        #expect(dv["scalar"] as? Double == 0.2 && dv["present"] as? Bool == true && dv["settable"] as? Bool == true)
        #expect(volumeEvents(f) == ["volume 0 0.2000", "mute 0 on", "mute 0 off"])

        let empty = ControlServer(socketPath: "/nonexistent/x.sock", player: Player(), resolveDevice: { _ in f }, listDevices: { [] })
        let e = try #require(try JSONSerialization.jsonObject(with: empty.handle(#"{"cmd":"volume","value":0.1}"#).0) as? [String: Any])
        #expect(e["ok"] as? Bool == false && (e["error"] as? String)?.contains("open") == true)
        #expect(volumeEvents(f) == ["volume 0 0.2000", "mute 0 on", "mute 0 off"])
    }
}

/// 엔진은 스스로 볼륨을 바꾸지 않는다: 재생 시작(hog·레이트·형식)·레이트 전환·일시정지 뒤 놓기·다시 잡기·멈춤·되돌리기 어디서도
/// 볼륨·음소거를 쓰지 않는다. 장치를 쥐고 있을 때도, 놓은 뒤에도 volume 명령은 된다.
@Suite(.enabled(if: Fixtures.hasFFmpeg, "ffmpeg 가 /opt/homebrew/bin 에 있어야 함"))
struct VolumePlaybackTests {
    @Test func engineNeverWritesVolumeByItselfAndCommandsWorkHeldOrNot() throws {
        let f = FakeOutputDevice(profile: .px8Like)
        var o = PlayerOptions.bitExact
        o.releaseAfterPause = 0
        let player = Player(device: f, options: o)
        // 멈춤(장치를 쥐지 않음)에서 쓰기
        #expect(try player.setDeviceVolume(0.2).volume.scalar == 0.2)
        #expect(!f.hogHeldByUs)
        // 24/96 재생: hog·레이트 48k→96k·형식을 바꾸고 끝나면 되돌림
        try player.load([Fixtures.path("noise_24_96000.flac"), Fixtures.path("noise_16_44100.flac")])
        f.setCallbackBudget(20)
        try player.play()
        #expect(f.waitBudgetSpent())
        #expect(f.hogHeldByUs)
        // 쥐고 있을 때 쓰기
        let held = try player.setDeviceVolume(0.3)
        #expect(held.volume.scalar == 0.3 && held.volume.blockedReason == nil)
        #expect(player.status().deviceVolume?.scalar == 0.3 && player.status().deviceHeld)
        // 일시정지 → 곧바로 놓기 → 다시 재생(다시 잡음)
        try player.pause()
        #expect(waitFor { player.status().released })
        #expect(!f.hogHeldByUs && player.status().deviceVolume?.scalar == 0.3)
        #expect(try player.setDeviceVolume(0.25).volume.scalar == 0.25)   // 놓은 뒤 쓰기
        f.setCallbackBudget(nil)
        try player.play()
        try playToEnd(player)   // 96k → 44.1k 레이트 전환, 대기열 끝에서 되돌림
        #expect(!f.hogHeldByUs)
        #expect(try f.nominalSampleRate() == 48000)
        try player.stop()
        try player.open(f)
        #expect(volumeEvents(f) == ["volume 0 0.2000", "volume 0 0.3000", "volume 0 0.2500"])
        #expect(f.volumes().first?.scalar == 0.25)
        #expect(f.events.contains("hog on") && f.events.contains("hog off"))
    }
}
