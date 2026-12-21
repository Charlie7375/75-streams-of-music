"""장치 볼륨(app/devvolume.py, 0.4.0): 어느 길(재생 엔진·CoreAudio)로 가나, 귀 보호(한 번에 +0.15), 거절 까닭, 음소거.

엔진은 가짜 명령 함수(deskengine 0.4.0 의 volume·mute 답 꼴을 흉내), CoreAudio 는 amfake.FakeCA — 진짜 장치는 건드리지 않는다.
"""
from __future__ import annotations

import unittest

import _util  # noqa: F401  (경로)
from app import amfake, devvolume
from app.devvolume import DeviceVolume, Refused
from app.engine import DeviceIds, EngineDown, EngineError

PX8 = 101            # 서버가 보는 번호(FakeCA)
ENG_PX8 = 859        # 엔진이 보는 같은 장치의 번호 — 장치 번호는 프로세스마다 다르다(0.5.10, 실측 859 vs 117)


class FakeEngine:
    """엔진의 volume·mute 명령(engine/README.md «장치 볼륨»)을 흉내: 0.15 넘게 올리면 거절, 쓴 뒤 다시 읽은 값을 답한다."""

    def __init__(self, scalar=0.16, version="0.4.0", opened="fake-px8"):
        self.dv = {"present": True, "control": "main", "elements": [0], "scalar": scalar, "db": -37.8, "db_range": [-45, 0],
                   "settable": True, "mute": False, "mute_settable": True, "max_step_up": 0.15, "note": "장치 쪽 볼륨"}
        self.version, self.opened = version, opened
        self.calls: list[tuple] = []
        self.down = False
        self.lost_device = False
        self.dev_id = None      # 엔진이 쥔 CoreAudio 장치 번호(status.device.id, 문자열). None 이면 싣지 않는다(예전 시험)
        self.sees = ENG_PX8     # 엔진이 지금 그 uid 에서 보는 번호(devices 답)
        self.asked = 0          # devices 를 물은 횟수
        self.true = None        # 엔진이 비교에 쓰는 실제 값(Float 을 그대로 Double 로 — 답의 scalar 는 6자리로 반올림한 것). None 이면 scalar

    def status(self) -> dict:
        st = {"engine_version": self.version}
        if self.opened:
            st["device"] = {"uid": self.opened, "name": "가짜 Px8"} | ({"id": self.dev_id} if self.dev_id is not None else {})
            if self.version >= "0.4.0":
                st["device_volume"] = dict(self.dv)
        return st

    def devices(self, wait):
        self.asked += 1
        return [{"id": 90, "uid": "fake-builtin"}, {"id": self.sees, "uid": "fake-px8"}]

    def call(self, cmd, timeout=10.0, **args):
        self.calls.append((cmd, args))
        if self.down:
            raise EngineDown("엔진에 닿지 않음")
        if self.version < "0.4.0":
            raise EngineError(f"모르는 명령: {cmd}", data={"ok": False, "error": f"모르는 명령: {cmd}"})
        if self.lost_device:
            raise EngineError("장치를 먼저 open 하세요", data={"ok": False})
        before = dict(self.dv)
        if cmd == "volume" and "value" in args:
            v = args["value"]
            cur = self.dv["scalar"] if self.true is None else self.true
            if v - cur > 0.15 + 1e-6:
                allowed = min(1, round(cur + 0.15, 6))
                raise EngineError("한 번에 올릴 수 있는 폭은 0.150", code="volume_step_too_large",
                                  data={"ok": False, "code": "volume_step_too_large", "current": self.dv["scalar"],
                                        "max_allowed": allowed, "max_step_up": 0.15})
            self.dv["scalar"], self.true = v, None
            return {"ok": True, "requested": v, "before": before, "volume": dict(self.dv), "changed": before != self.dv, "notes": []}
        if cmd == "mute" and "on" in args:
            self.dv["mute"] = args["on"]
            return {"ok": True, "requested_mute": args["on"], "before": before, "volume": dict(self.dv),
                    "changed": before != self.dv, "notes": [] if args["on"] else [f"지금 볼륨 {self.dv['scalar']:.3f} 로 소리가 난다"]}
        return {"ok": True, "volume": dict(self.dv)}


class Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t

    def sleep(self, s):
        self.t += s


class Base(unittest.TestCase):
    def setUp(self):
        self.eng = FakeEngine()
        self.ca = amfake.FakeCA()
        self.clock = Clock()
        self.uid = "fake-px8"
        self.d = DeviceVolume(self.eng.call, self.eng.status, lambda: (self.uid, "가짜 Px8 S2 USB"), self.ca,
                              DeviceIds(self.eng.devices, clock=self.clock), names_of=lambda pids: {p: "Audirvana" for p in pids}, clock=self.clock, sleep=self.clock.sleep)

    def refused(self, fn, *a) -> Refused:
        with self.assertRaises(Refused) as c:
            fn(*a)
        return c.exception

    def writes(self):
        return [c for c in self.ca.calls if c[0] in ("set_volume", "set_mute")]


class EnginePath(Base):
    def test_view(self):
        v = self.d.view()
        self.assertEqual((v["path"], v["available"], v["scalar"], v["db"], v["max_step_up"]), ("engine", True, 0.16, -37.8, 0.15))
        self.assertEqual(v["note"], "장치 볼륨 — 헤드폰·DAC 안에서 줄이는지 macOS 가 소리를 줄여 보내는지는 알 수 없음")
        self.assertEqual(self.eng.calls, [], "화면 읽기는 엔진 status(플레이어가 읽어 둔 것)만 쓴다")

    def test_set(self):
        r = self.d.set(0.25)
        self.assertEqual((r["path"], r["requested"], r["before"]["scalar"], r["volume"]["scalar"], r["changed"]),
                         ("engine", 0.25, 0.16, 0.25, True))
        self.assertEqual(self.eng.calls, [("volume", {}), ("volume", {"value": 0.25})], "새로 읽고 → 쓴다")
        self.assertEqual(self.writes(), [], "엔진 길이면 CoreAudio 에 쓰지 않는다")

    def test_down_is_free(self):
        self.assertEqual(self.d.set(0.0)["volume"]["scalar"], 0.0)

    def test_step_too_large_server(self):
        e = self.refused(self.d.set, 0.9)
        self.assertEqual((e.code, e.status, e.extra["current"], e.extra["max_allowed"], e.extra["max_step_up"]),
                         ("volume_step_too_large", 409, 0.16, 0.31, 0.15))
        self.assertEqual(e.text, "한 번에 15%p 까지만 올라갑니다 — 지금 16%에서 90%로 올리려 함. 이번에는 31%까지(귀 보호, 내리는 것은 제한 없음)")
        self.assertEqual(self.eng.calls, [("volume", {})], "서버가 막으면 엔진에 쓰지 않는다")
        r = self.d.set(0.31)
        self.assertEqual((r["requested"], r["sent"], r["volume"]["scalar"], r["notes"]), (0.31, 0.309999, 0.309999, []),
                         "max_allowed 까지는 된다(한도에 딱 붙은 값은 엔진의 비교에 걸리지 않게 1e-6 낮춰 보낸다 — 0.5.0 고침)")

    def test_rounded_percent_over_limit_is_lowered(self):
        """0.5.0 고침(12-18 실제 기록): 장치 0.217778(22%)에서 화면이 % 로 반올림한 0.37 을 보내면 한도(0.367778)를 0.0022 넘어
        매번 409 였다. 이제 SNAP(0.005) 이하로 넘는 요청은 한도 바로 아래로 낮춰 쓴다. 엔진은 자기가 읽은 Float 값(0.21777777…)으로 비교한다."""
        self.eng.dv["scalar"], self.eng.true = 0.217778, (7 / 15) ** 2
        r = self.d.set(0.37)
        self.assertEqual((r["requested"], r["sent"], r["volume"]["scalar"], r["changed"]), (0.37, 0.367777, 0.367777, True))
        self.assertEqual(r["notes"], ["요청 0.3700 이 한 번에 올릴 수 있는 한도 0.3678(지금 0.2178 + 0.15)를 조금 넘어 0.3678 로 낮춤"])
        self.assertEqual(self.eng.calls[-1], ("volume", {"value": 0.367777}))

    def test_max_allowed_from_refusal_goes_through(self):
        """거절 답의 max_allowed(6자리 반올림이라 한도를 5e-7 넘을 수 있다)를 그대로 다시 보내면 된다 — 화면이 하는 일."""
        self.eng.dv["scalar"], self.eng.true = 0.217778, (7 / 15) ** 2
        e = self.refused(self.d.set, 0.43)
        self.assertEqual((e.code, e.extra["max_allowed"]), ("volume_step_too_large", 0.367778))
        r = self.d.set(e.extra["max_allowed"])
        self.assertEqual((r["sent"], r["volume"]["scalar"], r["notes"]), (0.367777, 0.367777, []))

    def test_far_over_limit_still_refused(self):
        self.eng.dv["scalar"] = 0.217778
        for v in (0.3728, 0.38, 0.9):
            self.assertEqual(self.refused(self.d.set, v).code, "volume_step_too_large", v)
        self.assertEqual(self.eng.calls, [("volume", {})] * 3, "크게 넘으면 엔진에 쓰지 않는다")

    def test_limit_at_full_scale_not_lowered(self):
        self.eng.dv["scalar"] = 0.9
        r = self.d.set(1.0)
        self.assertEqual((r["volume"]["scalar"], "sent" in r), (1.0, False), "한도가 1 이면(끝) 낮추지 않는다")

    def test_step_rejected_by_engine_is_passed_on(self):
        """서버가 본 값과 엔진이 본 값이 그사이 어긋나도(밖에서 내림) 엔진의 거절을 그대로 돌려준다."""
        real = self.eng.call

        def call(cmd, timeout=10.0, **a):
            if cmd == "volume" and not a:
                return {"ok": True, "volume": {**self.eng.dv, "scalar": 0.3}}     # 서버가 읽은 값(곧 밖에서 0.16 으로 내림)
            return real(cmd, timeout, **a)
        self.d.call = call
        e = self.refused(self.d.set, 0.4)
        self.assertEqual((e.code, e.extra["max_allowed"]), ("volume_step_too_large", 0.31))

    def test_channels_use_biggest_rise(self):
        self.eng.dv |= {"control": "channels", "scalar": 0.2, "channels": [0.2, 0.5]}
        e = self.refused(self.d.set, 0.4)
        self.assertEqual((e.code, e.extra["current"], e.extra["max_allowed"]), ("volume_step_too_large", 0.2, 0.35))

    def test_out_of_range(self):
        for bad in (1.5, -0.1, float("nan"), float("inf"), "0.5", True, None):
            e = self.refused(self.d.set, bad)
            self.assertEqual((e.code, e.status), ("volume_out_of_range", 400), bad)
        self.assertEqual(self.eng.calls, [])

    def test_unavailable_and_blocked(self):
        self.eng.dv = {"present": False, "max_step_up": 0.15}
        v = self.d.view()
        self.assertEqual((v["available"], v["why_code"]), (False, "volume_unavailable"))
        self.assertEqual(self.refused(self.d.set, 0.1).code, "volume_unavailable")
        self.eng.dv = {"present": True, "scalar": 0.5, "settable": False, "max_step_up": 0.15}
        self.assertEqual(self.refused(self.d.set, 0.1).code, "volume_not_settable")
        self.eng.dv = {"present": True, "scalar": 0.5, "settable": True, "mute": False, "mute_settable": True, "max_step_up": 0.15,
                       "blocked_reason": "다른 프로세스(pid 77 Audirvana)가 장치를 독점 중"}
        v = self.d.view()
        self.assertEqual((v["available"], v["why_code"], v["why"]), (False, "hogged_by_other", "다른 프로세스(pid 77 Audirvana)가 장치를 독점 중"))
        self.assertEqual(self.refused(self.d.set, 0.1).code, "hogged_by_other")
        self.assertEqual(self.refused(self.d.mute, True).code, "hogged_by_other")

    def test_mute(self):
        r = self.d.mute(True)
        self.assertEqual((r["path"], r["requested_mute"], r["volume"]["mute"]), ("engine", True, True))
        r = self.d.mute(False)
        self.assertEqual(r["notes"], ["지금 볼륨 0.160 로 소리가 난다"])
        self.assertEqual(self.refused(self.d.mute, "yes").code, "mute_bad")

    def test_old_engine(self):
        self.eng.version = "0.3.0"
        v = self.d.view()
        self.assertEqual((v["path"], v["available"], v["why_code"]), (None, False, "engine_too_old"))
        self.assertIn("옛 판(0.3.0)", v["why"])
        e = self.refused(self.d.set, 0.2)
        self.assertEqual((e.code, e.status), ("engine_too_old", 409))
        self.assertEqual(self.writes(), [], "옛 엔진이면 CoreAudio 로 돌아가 쓰지도 않는다")

    def test_engine_says_unknown_command(self):
        """status 는 새 판이었는데 그사이 옛 엔진으로 바뀐 경우: «모르는 명령» → engine_too_old."""
        st = self.eng.status()
        self.d.status = lambda: st
        self.eng.version = "0.3.0"
        self.assertEqual(self.refused(self.d.set, 0.2).code, "engine_too_old")

    def test_engine_down(self):
        self.eng.down = True
        e = self.refused(self.d.set, 0.2)
        self.assertEqual((e.code, e.status), ("engine_down", 503))

    def test_engine_closed_device_meanwhile_goes_to_coreaudio(self):
        self.eng.lost_device = True
        r = self.d.set(0.5)
        self.assertEqual((r["path"], r["volume"]["scalar"]), ("coreaudio", 0.5))
        self.assertEqual(self.writes(), [("set_volume", PX8, 0.5)])

    def test_numbers_differ_between_processes(self):
        """(0.5.10) 엔진은 859, 서버는 101 로 보는 같은 장치. 엔진이 독점하고 트는 중에도 엔진 길이고 볼륨·음소거를 쓸 수 있다.
        0.5.6~0.5.9 는 두 번호를 견줘 CoreAudio 길로 가서 «다른 프로세스(엔진 자신)가 독점 중»으로 막혔다."""
        self.eng.dev_id = str(ENG_PX8)
        self.ca.hog[PX8] = 4242                        # 엔진의 pid — 서버에게는 «다른 프로세스»
        v = self.d.view()
        self.assertEqual((v["path"], v["available"], v["why"], v["scalar"]), ("engine", True, None, 0.16))
        self.assertEqual(self.d.set(0.2)["path"], "engine")
        self.assertEqual(self.d.mute(True)["path"], "engine")
        self.assertEqual(self.writes(), [])

    def test_polling_and_dragging_ask_the_engine_once(self):
        """화면이 1초마다 읽고 막대를 끌어도 devices 는 처음 한 번만 묻는다."""
        self.eng.dev_id = str(ENG_PX8)
        for _ in range(120):
            self.assertEqual(self.d.view()["path"], "engine")
            self.clock.t += 1
        for i in range(20):
            self.assertEqual(self.d.set(0.1 + i / 100)["path"], "engine")
            self.clock.t += 0.05
        self.assertEqual(self.eng.asked, 1)

    def test_engine_holds_old_device_number(self):
        """(0.5.6) 헤드폰을 껐다 켬: 두 프로세스 모두 새 번호를 받았고 엔진은 죽은 번호를 쥐고 있다 → 엔진 길을 쓰지 않고 CoreAudio 로.
        귀 보호·사람이 누를 때만은 그대로. 엔진이 장치를 다시 열면 엔진 길로 돌아온다."""
        self.eng.dev_id = str(ENG_PX8)
        self.assertEqual(self.d.view()["path"], "engine")
        self.eng.sees, self.ca.devs[140] = 871, self.ca.devs.pop(PX8)
        self.clock.t += 1
        v = self.d.view()
        self.assertEqual((v["path"], v["available"], v["scalar"]), ("coreaudio", True, 0.4))
        self.assertEqual(self.refused(self.d.set, 0.9).code, "volume_step_too_large")
        r = self.d.set(0.5)
        self.assertEqual((r["path"], r["volume"]["scalar"]), ("coreaudio", 0.5))
        self.assertEqual(self.writes(), [("set_volume", 140, 0.5)])
        self.assertEqual(self.eng.calls, [], "낡은 번호를 쥔 엔진에는 volume 을 보내지 않는다")
        self.assertEqual(self.eng.asked, 2)
        self.eng.dev_id = "871"                        # 곡을 틀어 엔진이 장치를 다시 열었다
        self.assertEqual(self.d.view()["path"], "engine")

    def test_restarted_server_finds_dead_number(self):
        """서버를 다시 켜 붙은 엔진이 처음부터 죽은 번호를 쥐고 있어도 알아본다."""
        self.eng.dev_id = "859"
        self.eng.sees = 871
        self.assertEqual(self.d.view()["path"], "coreaudio")

    def test_unplugged_then_back(self):
        """빠지면 «연결되어 있지 않습니다». 다시 붙으면 서버가 보는 번호가 우연히 전과 같아도 엔진에 다시 묻는다."""
        self.eng.dev_id = str(ENG_PX8)
        self.d.view()
        px8 = self.ca.devs.pop(PX8)
        self.clock.t += 1
        v = self.d.view()
        self.assertEqual((v["path"], v["available"], v["why"]), ("coreaudio", False, "출력 장치가 연결되어 있지 않습니다"))
        self.ca.devs[PX8], self.eng.sees = px8, 871
        self.clock.t += 1
        self.assertEqual(self.d.view()["path"], "coreaudio")

    def test_number_unknown_stays_on_engine(self):
        """번호를 알 수 없으면(가짜 엔진 «fake» · 서버의 CoreAudio 읽기 실패) 엔진 길 — 엔진에 묻지도 않는다."""
        self.eng.dev_id = "fake"
        self.assertEqual((self.d.view()["path"], self.d.set(0.2)["path"]), ("engine", "engine"))
        self.eng.dev_id = str(ENG_PX8)

        def broken(uid):
            raise OSError("읽기 실패")
        self.ca.find_uid = broken
        self.clock.t += 1
        self.assertEqual((self.d.view()["path"], self.d.set(0.2)["path"]), ("engine", "engine"))
        self.assertEqual((self.eng.asked, self.writes()), (0, []))

    def test_engine_opened_another_device(self):
        """엔진이 연 장치가 설정의 출력 장치와 다르면(출력 장치를 바꾸고 아직 틀지 않음) 설정의 장치에 CoreAudio 로."""
        self.eng.opened = "fake-builtin"
        self.assertEqual(self.d.view()["path"], "coreaudio")


class CoreAudioPath(Base):
    def setUp(self):
        super().setUp()
        self.eng.opened = None            # 엔진이 장치를 열지 않음(서버를 켠 뒤 Apple Music 만 들음)

    def test_view(self):
        v = self.d.view()
        self.assertEqual((v["path"], v["available"], v["scalar"], v["db"], v["db_range"], v["mute"]),
                         ("coreaudio", True, 0.4, -27.0, [-45.0, 0.0], False))
        self.assertEqual(self.ca.calls, [], "읽기만")

    def test_set_and_read_back(self):
        r = self.d.set(0.5)
        self.assertEqual((r["path"], r["before"]["scalar"], r["volume"]["scalar"], r["changed"], r["notes"]),
                         ("coreaudio", 0.4, 0.5, True, []))
        self.assertEqual(self.d.view()["scalar"], 0.5, "쓴 뒤 읽기 묶음을 비운다")

    def test_step_limit_same_as_engine(self):
        e = self.refused(self.d.set, 0.9)
        self.assertEqual((e.code, e.extra["current"], e.extra["max_allowed"], e.extra["max_step_up"]),
                         ("volume_step_too_large", 0.4, 0.55, 0.15))
        self.assertEqual(self.writes(), [])

    def test_channels_set_same_value(self):
        self.ca.devs[PX8]["volume"] = {"scalars": [0.3, 0.35], "settable": True, "mute": False}
        r = self.d.set(0.4)
        self.assertEqual(r["volume"]["channels"], [0.4, 0.4])
        self.assertIn("좌우 차이", r["notes"][0])

    def test_no_volume_control(self):
        self.ca.devs[PX8]["volume"] = {"scalars": [], "settable": False, "mute": None}
        v = self.d.view()
        self.assertEqual((v["present"], v["available"], v["why"]), (False, False, "이 장치에는 볼륨 조절이 없습니다(소리 크기는 장치 쪽에서)"))
        self.assertEqual(self.refused(self.d.set, 0.1).code, "volume_unavailable")
        self.assertEqual(self.refused(self.d.mute, True).code, "mute_unavailable")
        self.assertEqual(self.writes(), [])

    def test_hogged_by_other_program(self):
        self.ca.hog[PX8] = 777
        v = self.d.view()
        self.assertEqual((v["available"], v["why_code"]), (False, "hogged_by_other"))
        self.assertIn("pid 777 Audirvana", v["why"])
        self.assertEqual(self.refused(self.d.set, 0.3).code, "hogged_by_other")
        self.assertEqual(self.writes(), [], "독점 중이면 쓰지 않는다")

    def test_device_missing(self):
        self.uid = "nowhere"
        v = self.d.view()
        self.assertEqual((v["available"], v["why"], v["why_code"]), (False, "출력 장치가 연결되어 있지 않습니다", "no_device"))
        self.assertEqual(self.refused(self.d.set, 0.3).code, "no_device")
        self.uid = ""
        self.assertEqual(self.d.view()["why"], "출력 장치를 고르지 않았습니다 — 설정 › 오디오")

    def test_device_steps_px8(self):
        """0.5.0 고침: 장치가 단계로 반올림(실제 Px8: (n/15)² — 0.2178·0.2844·0.36 …). 1%p 올리기는 같은 단계로 돌아와
        «바뀌지 않음»(changed False) — 화면은 이 답을 보고 폭을 넓혀 다시 보낸다(web/app.js volNudge). 서버는 그대로 알린다."""
        self.ca.levels[PX8] = amfake.PX8_LEVELS
        self.ca.devs[PX8]["volume"] = {"scalars": [0.2178], "settable": True, "mute": False}
        r = self.d.set(0.2278)
        self.assertEqual((r["changed"], r["volume"]["scalar"]), (False, 0.2178))
        self.assertIn("0.3초 안에 장치 값이 바뀌지 않음", r["notes"][0])
        r = self.d.set(0.2578)
        self.assertEqual((r["changed"], r["volume"]["scalar"]), (True, 0.2844))
        self.assertIn("장치가 값을 0.2844 로 맞춤", r["notes"][0])
        r = self.d.set(0.2844 + 0.15)            # 한도(0.4344) — 한도 아래로 낮춰 보내도 장치는 0.4444 단계로 반올림
        self.assertEqual((r["sent"], r["volume"]["scalar"]), (0.434399, 0.4444))
        steps = [b - a for a, b in zip(amfake.PX8_LEVELS, amfake.PX8_LEVELS[1:])]
        self.assertLess(max(steps), devvolume.MAX_STEP, "Px8 의 한 단계는 귀 보호 폭(0.15)보다 작다 — 한 번에 한 단계는 늘 오를 수 있다")

    def test_readonly_coreaudio_module(self):
        self.ca.readonly = lambda: True
        v = self.d.view()
        self.assertEqual((v["available"], v["why_code"], v["scalar"]), (False, "readonly", 0.4))
        self.assertEqual(self.refused(self.d.set, 0.3).code, "readonly")
        self.assertEqual(self.writes(), [])

    def test_write_fails(self):
        self.ca.fail_set = True
        e = self.refused(self.d.set, 0.3)
        self.assertEqual((e.code, e.status), ("volume_write_failed", 503))

    def test_device_rounds_value(self):
        real = self.ca.set_volume
        self.ca.set_volume = lambda dev, v: real(dev, 0.4444)
        r = self.d.set(0.45)
        self.assertEqual(r["notes"], ["장치가 값을 0.4444 로 맞춤(장치의 단계로 반올림한 것으로 보임)"])

    def test_mute(self):
        r = self.d.mute(True)
        self.assertEqual((r["path"], r["volume"]["mute"], r["changed"]), ("coreaudio", True, True))
        r = self.d.mute(False)
        self.assertEqual((r["volume"]["mute"], r["notes"]), (False, ["지금 볼륨 0.400 로 소리가 난다"]))
        self.assertEqual(self.writes(), [("set_mute", PX8, True), ("set_mute", PX8, False)])

    def test_never_writes_by_itself(self):
        for _ in range(5):
            self.d.view()
            self.clock.t += 1
        self.assertEqual(self.writes(), [])
        self.assertEqual(self.eng.calls, [])


class Helpers(unittest.TestCase):
    def test_version(self):
        self.assertLess(devvolume.version_tuple("0.3.0"), devvolume.MIN_ENGINE)
        self.assertGreaterEqual(devvolume.version_tuple("0.4.0"), devvolume.MIN_ENGINE)
        self.assertGreaterEqual(devvolume.version_tuple("0.10.1"), devvolume.MIN_ENGINE)


if __name__ == "__main__":
    unittest.main()
