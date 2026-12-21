"""Apple Music 직결(app/amdirect.py, 0.2.0): 장치 레이트 맞추기 순서, 곡 첫머리의 임시 레이트, 장치가 받지 않는 레이트,
16비트 한계, 기본 출력 불일치, 비트 퍼펙트 검사 칸 10가지.

진짜 Music 앱·진짜 오디오 장치는 쓰지 않는다 — 가짜 Music 앱·가짜 CoreAudio(app/amfake.py)와 손으로 움직이는 시계를 쓴다.
"""
from __future__ import annotations

import os
import unittest
from types import SimpleNamespace
from unittest import mock

import _util
from app import amdirect, amfake, amformat, coreaudio
from app.amdirect import Direct, pick_rate
from test_amformat import ACT_16_44, ACT_24_44, ACT_24_96, ACT_AAC, AMP_16_44, AMP_24_48, AMP_24_96, AMP_AAC, AMP_LOSSLESS_NO_SD, Log

AMP_24_48_SPATIAL = AMP_24_48.replace("is not rendering spatial audio", "is rendering spatial audio")   # 긍정형은 미확인 모양

PX8 = 101          # 가짜 Px8 S2 USB
BT = 102           # 가짜 Px8 S2(블루투스)
PX8_RATES = [8000, 16000, 22050, 32000, 44100, 48000, 96000]


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t

    def sleep(self, s):
        self.t += s


def cfg(**kw):
    base = dict(output_device="fake-px8", output_device_name="가짜 Px8 S2 USB", use_apple_music=True, am_match_rate=True,
                am_restart_on_rate=True, am_rate_settle=4, am_restore_default=True)
    return SimpleNamespace(**(base | kw))


class Base(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.music = amfake.FakeMusic(clock=self.clock)
        self.ca = amfake.FakeCA()
        self.ca.default = PX8
        self.ca.system = BT
        self.cfg = cfg()
        self.tmp = _util.tmpdir(self)
        self.d = Direct(self.music, self.ca, self.cfg, self.tmp, names_of=lambda pids: {p: self.ca.names.get(p, "") for p in pids},
                        sleep=self.clock.sleep, clock=self.clock, self_pids=lambda: (4242,))
        self.d.source = "applemusic"
        # 일어난 차례를 한 줄로 적는다(앱 세우기 → 장치 바꾸기 → 잇기)
        self.ev = []
        for obj, name, fmt in ((self.music, "hold", lambda a: "hold"),
                               (self.music, "resume", lambda a: f"resume rewind={a[1]}"),
                               (self.ca, "set_rate", lambda a: f"set_rate {a[1]}"),
                               (self.ca, "set_physical_format", lambda a: f"set_format {a[1]} {a[2]}")):
            orig = getattr(obj, name)

            def wrap(*a, _o=orig, _f=fmt, **kw):
                self.ev.append(_f(a))
                return _o(*a, **kw)
            setattr(obj, name, wrap)

    def dev(self, rate=None, bits=None):
        d = self.ca.devs[PX8]
        if rate:
            d["rate"] = rate
        if bits:
            d["bits"] = bits
        return d["rate"], d["bits"]

    def play(self, tid):
        self.music.play("", tid)

    def later(self, s):
        self.clock.t += s


class PickRate(unittest.TestCase):
    """0.4.0: 받으면 그대로, 아니면 곡 레이트 이상인 지원 레이트 가운데 가장 낮은 것, 없으면 가장 높은 것.
    정수비 우선 규칙은 없앴다(그전: Px8 에서 88.2k·176.4k → 44.1k)."""
    SONGS = (44100, 48000, 88200, 96000, 176400, 192000)

    def table(self, rates):
        return {w: pick_rate(w, rates) for w in self.SONGS}

    def test_px8(self):
        self.assertEqual(self.table(PX8_RATES),
                         {44100: 44100, 48000: 48000, 88200: 96000, 96000: 96000, 176400: 96000, 192000: 96000})

    def test_px8_only_three_rates(self):
        """44.1k·48k·96k 만 받는 장치(예: Px8 S2 USB)의 레이트 목록에서도 같다."""
        self.assertEqual(self.table([44100, 48000, 96000]),
                         {44100: 44100, 48000: 48000, 88200: 96000, 96000: 96000, 176400: 96000, 192000: 96000})

    def test_dac_that_takes_88_and_176(self):
        """88.2k·176.4k 를 받는 DAC 는 곡 레이트 그대로."""
        full = [44100, 48000, 88200, 96000, 176400, 192000]
        self.assertEqual(self.table(full), {w: w for w in self.SONGS})
        self.assertEqual(self.table([44100, 48000, 88200, 96000]),          # 가짜 MacBook 스피커 꼴: 176.4k·192k 는 가장 높은 96k
                         {44100: 44100, 48000: 48000, 88200: 88200, 96000: 96000, 176400: 96000, 192000: 96000})

    def test_other(self):
        self.assertEqual(pick_rate(22050, [44100, 48000]), 44100)   # 곡보다 높은 것 가운데 가장 낮은 것
        self.assertEqual(pick_rate(50000, [44100, 48000]), 48000)   # 높은 것이 없으면 가장 높은 것
        self.assertEqual(pick_rate(88200, [48000, 44100]), 48000)
        self.assertEqual(pick_rate(44100, [48000, 96000]), 48000)   # 곡보다 높은 것 가운데 가장 낮은 것(정수비 96k 아님)
        self.assertIsNone(pick_rate(0, PX8_RATES))
        self.assertIsNone(pick_rate(44100, []))

    def test_best_format_is_deepest_integer_mixable(self):
        fmts = amfake.FakeCA().physical_formats(PX8)
        self.assertEqual(amdirect.best_format(fmts, 48000)["bits"], 24)
        self.assertEqual(amdirect.best_format(fmts, 44100)["bits"], 16)
        self.assertIsNone(amdirect.best_format(fmts, 88200))
        fl = amfake.FakeCA().physical_formats(BT)
        self.assertIsNone(amdirect.best_format(fl, 44100))         # 부동소수만 있는 장치


class RateSwitch(Base):
    def test_order_hold_set_verify_resume(self):
        """48k 24비트 곡: 앱을 세우고 → 레이트 → 형식(24비트, macOS 가 16비트로 열었다) → 바뀐 걸 확인 → 처음으로 되감아 잇는다."""
        self.dev(44100, 16)
        self.play("7011")                     # Studio 48 · Blue Maqams, 48k 24bit
        self.later(0.5)
        self.ca.lag = 3                       # 장치가 바뀐 값을 세 번 읽은 뒤에야 알린다(확인을 기다리는지)
        t0 = self.clock()
        line = self.d.tick()
        self.assertEqual(self.ev, ["hold", "set_rate 48000", "set_format 48000 24", "resume rewind=True"])
        self.assertGreater(self.clock(), t0, "바뀐 값을 확인하느라 기다려야 합니다")
        self.assertEqual(self.dev(), (48000, 24))
        n = self.music.now()
        self.assertEqual((n["state"], n["id"]), ("playing", "7011"))
        self.assertLess(n["position"], 0.5)   # 처음부터 다시
        self.assertIn("44.1k → 48k 24비트", line)
        self.assertIn("처음으로 되감아 틂", line)
        # 레이트 판단 한 줄(0.3.1): 곡 id(persistent ID 끝 6자리)·종류·비트레이트·읽힌 값의 시간 순서·결정과 근거
        self.assertRegex(line, r"^\d\d:\d\d:\d\d «Blue Maqams» 곡 …[0-9A-F]{6} · Apple 무손실 오디오 파일 2100kbps · "
                               r"읽힌 값\(곡이 바뀐 걸 본 뒤\) 0\.0초 48k · Music 기록 없음 · 결정: 장치 44\.1k → 48k 24비트 — 앱이 알린 곡 레이트 48k · "
                               r"처음으로 되감아 틂$")
        self.assertTrue(line.split(" · ")[0].endswith(n["pid"][-6:]))
        self.assertEqual((self.d.status()["last"], self.d.status()["history"][0]), (line, line))
        self.assertEqual(self.d.tick(), None)  # 맞췄으니 더 하지 않는다
        self.assertEqual(len(self.ev), 4)

    def test_decision_keep_when_late_value_matches_device(self):
        """2026-12-17 09:03:37 과 같은 경우: 장치 48k, 구독 곡(«Apple Music AAC · 256»)이 처음에 44.1k 로 읽히다가 1~2초 뒤 48k.
        44.1k 로 낮추지 않고(지켜봄) 48k 그대로 — 그 근거를 한 줄로 기록과 팝오버(history)에 남긴다."""
        self.dev(48000, 24)
        self.play("7013")
        self.later(0.2)
        with self.assertLogs("1975.amdirect", "INFO") as lg:
            self.assertIsNone(self.d.tick())                # 44.1k: 곡이 막 바뀌어 지켜봄
            self.later(1.3)
            self.assertIsNone(self.d.tick())                # 48k = 장치 → 그대로, 판단 줄
            self.later(1.0)
            self.assertIsNone(self.d.tick())                # 한 곡에 한 줄만
        self.assertEqual(self.ev, [])
        lines = [x for x in lg.output if "레이트 판단" in x]
        self.assertEqual(len(lines), 1, lg.output)
        pid = self.music.now()["pid"]
        h = self.d.status()["history"][0]
        self.assertIn(h, lines[0])
        self.assertIn(f"«Stream 48» 곡 …{pid[-6:]} · Apple Music AAC 오디오 파일 256kbps · 읽힌 값(곡이 바뀐 걸 본 뒤) 0.0초 44.1k → 1.3초 48k", h)
        self.assertTrue(h.endswith("결정: 장치 48k 24비트 그대로 — 처음 읽힌 44.1k 는 곡이 막 바뀐 때라 따르지 않고 지켜봄, "
                                   "1.3초에 48k 로 바뀜 = 장치 레이트"), h)

    def test_decision_keep_after_window_goes_to_log_only(self):
        """값이 한 번도 바뀌지 않고 장치와 같으면: 지켜보는 시간(4초) 뒤 기록에만 한 줄(팝오버는 바꾼 일·바뀐 값만)."""
        self.dev(44100, 16)
        self.play("7001")
        with self.assertLogs("1975.amdirect", "INFO") as lg:
            self.later(0.5)
            self.d.tick()
            self.later(4.0)
            self.d.tick()
            self.d.tick()
        lines = [x for x in lg.output if "레이트 판단" in x]
        self.assertEqual(len(lines), 1, lg.output)
        self.assertTrue(lines[0].endswith("결정: 장치 44.1k 16비트 그대로 — 4초 동안 같은 값 44.1k = 장치 레이트"), lines[0])
        self.assertEqual(self.d.status()["history"], [])

    def test_decision_track_changed_before_deciding(self):
        self.dev(96000, 24)
        self.play("7001")                                    # 44.1k < 96k: 지켜보는 중
        self.later(0.5)
        self.d.tick()
        self.later(1.5)
        self.play("7004")                                    # 정하기 전에 다음 곡(96k)
        with self.assertLogs("1975.amdirect", "INFO") as lg:
            self.d.tick()
        self.assertIn("«So What»", lg.output[0])
        self.assertIn("결정: 정하기 전에 곡이 바뀜 — 1.5초 동안 지켜봄", lg.output[0])

    def test_96k(self):
        """96k 곡: Px8 은 96k 에서 24비트만 받는다 — 레이트만 바꾸면 형식도 따라온다."""
        self.dev(44100, 16)
        self.play("7004")                     # The Köln Concert Part I, 96k 24bit
        self.later(0.5)
        self.d.tick()
        self.assertEqual(self.ev, ["hold", "set_rate 96000", "resume rewind=True"])
        self.assertEqual(self.dev(), (96000, 24))

    def test_late_in_song_resumes_in_place(self):
        """곡 중간(15초 넘어)에서 맞추면 되감지 않고 세운 자리에서 잇는다."""
        self.dev(44100, 16)
        self.play("7004")
        self.later(30)
        self.d.s["am_id"], self.d.s["since"] = "7004", self.clock() - 30
        self.d.tick()
        self.assertEqual(self.ev[-1], "resume rewind=False")
        self.assertGreater(self.music.now()["position"], 29)

    def test_rewind_once_per_song(self):
        self.dev(44100, 16)
        self.play("7004")
        self.later(0.3)
        self.d.tick()
        self.assertEqual(self.ev[-1], "resume rewind=True")
        self.dev(44100, 16)                   # 누가 장치를 되돌렸다: 같은 곡에서 두 번째로 맞출 때는 되감지 않는다
        self.later(1)
        self.d.tick()
        self.assertEqual(self.ev[-1], "resume rewind=False")

    def test_unverified_change_does_not_rewind(self):
        self.dev(44100, 16)
        self.play("7004")
        self.later(0.3)
        self.ca.lag = 10_000                  # 장치가 끝내 알리지 않는다
        self.d.tick()
        self.assertEqual(self.ev[-1], "resume rewind=False")
        self.assertIn("알리지 않았습니다", self.d.s["why"])

    def test_device_refuses(self):
        self.dev(44100, 16)
        self.play("7004")
        self.ca.fail_set = True
        self.d.tick()
        self.assertEqual(self.ev, ["hold", "set_rate 96000", "resume rewind=False"])
        self.assertIn("바꾸지 못했습니다", self.d.s["why"])
        self.assertEqual(self.music.now()["state"], "playing")   # 세운 앱은 늘 다시 튼다

    def test_unsupported_rate_goes_up_to_96k(self):
        """88.2k 곡: Px8 은 받지 않는다 → 곡 레이트 이상에서 가장 낮은 96k(24비트)로 올려 둔다(0.4.0). 장치가 이미 96k 면 그대로."""
        self.dev(44100, 16)
        self.play("7007")                     # Fratres 88.2k(스트리밍 흉내)
        self.music.provisional = 0
        self.later(0.3)
        line = self.d.tick()
        self.assertEqual(self.ev, ["hold", "set_rate 96000", "resume rewind=True"])   # 96k 는 24비트뿐이라 형식도 24비트
        self.assertEqual(self.dev(), (96000, 24))
        self.assertIn("장치 44.1k → 96k 24비트", line)
        self.assertIn("장치가 88.2k 를 받지 않아 96k", line)
        self.ev.clear()
        self.assertIsNone(self.d.tick())
        self.assertEqual(self.ev, [])

    def test_unsupported_rate_already_at_96k_stays(self):
        self.dev(96000, 24)
        self.play("7007")
        self.music.provisional = 0
        self.later(0.3)
        self.assertIsNone(self.d.tick())
        self.assertEqual(self.ev, [], "장치가 이미 96k 24비트면 아무것도 바꾸지 않는다")
        self.later(5)
        with self.assertLogs("1975.amdirect", "INFO") as lg:          # 레이트 판단 기록: 그대로 둔 까닭
            self.assertIsNone(self.d.tick())
        self.assertIn("장치 96k 24비트 그대로", lg.output[-1])
        self.assertIn("(장치가 88.2k 를 받지 않아 96k) = 장치 레이트", lg.output[-1])

    def test_provisional_value_in_first_second(self):
        """스트리밍 곡: 곡이 바뀐 직후 약 1초는 44100(보관함 값)으로 읽힌다. 그 값으로 낮추지 않고, 실제 값이 오면 그때 맞춘다."""
        self.dev(96000, 24)
        self.play("7007")                     # 실제 88.2k, 처음 1초는 44.1k 로 읽힘
        self.later(0.2)
        self.assertEqual(self.music.now()["sample_rate"], 44100)
        self.assertIsNone(self.d.tick())
        self.assertEqual(self.ev, [], "임시 값(44.1k)으로 장치를 바꾸면 안 됩니다")
        self.later(1.2)
        self.assertEqual(self.music.now()["sample_rate"], 88200)
        self.assertIsNone(self.d.tick())       # 88.2k → 받지 않음 → 96k(0.4.0): 장치가 이미 96k 24비트라 그대로
        self.assertEqual(self.ev, [])
        self.assertEqual(self.dev(), (96000, 24))

    def test_real_low_rate_waits_settle_then_no_rewind(self):
        """정말 44.1k 인 곡이 96k 뒤에 오면: 지켜보는 시간(기본 4초)이 지나서 맞추고, 되감지 않고 그 자리에서 잇는다."""
        self.dev(96000, 24)
        self.play("7001")                      # So What 44.1k 16bit
        self.later(0.5)
        self.assertIsNone(self.d.tick())
        self.later(2.0)
        self.assertIsNone(self.d.tick())
        self.assertEqual(self.ev, [])
        self.later(2.0)                        # 곡이 바뀐 걸 본 지 4.5초
        line = self.d.tick()
        self.assertEqual(self.ev, ["hold", "set_rate 44100", "resume rewind=False"])
        self.assertIn("곡 시작 뒤 4초 동안 같은 값이라 맞춤", line)

    def test_settle_zero_switches_at_once(self):
        self.cfg.am_rate_settle = 0
        self.dev(96000, 24)
        self.play("7001")
        self.later(0.5)
        self.d.tick()
        self.assertEqual(self.ev, ["hold", "set_rate 44100", "resume rewind=True"])

    def test_bits_only(self):
        """레이트는 같은데 물리 형식이 얕으면(48k 16비트) 24비트로만 바꾼다."""
        t = self.music.by["7001"]
        t["rate"] = 48000
        self.dev(48000, 16)
        self.play("7001")
        self.later(0.3)
        self.d.tick()
        self.assertEqual(self.ev, ["hold", "set_format 48000 24", "resume rewind=True"])
        self.assertEqual(self.dev(), (48000, 24))

    def test_no_hold_when_restart_off(self):
        self.cfg.am_restart_on_rate = False
        self.dev(44100, 16)
        self.play("7004")
        self.d.tick()
        self.assertEqual(self.ev, ["set_rate 96000"])

    def test_changed_while_holding(self):
        """세우려는 사이 곡이 바뀌었다(앱이 «changed»): 아무것도 바꾸지 않고 다음 바퀴가 다시 본다."""
        self.dev(44100, 16)
        self.play("7004")
        with mock.patch.object(self.music, "hold", lambda tid: (self.ev.append("hold"), "changed")[1]):
            self.assertIsNone(self.d.tick())
        self.assertEqual(self.ev, ["hold"])
        self.assertEqual(self.dev(), (44100, 16))

    def test_hold_fails_changes_without_hold(self):
        self.dev(44100, 16)
        self.play("7004")

        def boom(tid):
            self.ev.append("hold")
            raise RuntimeError("osascript 시간 초과")
        with mock.patch.object(self.music, "hold", boom):
            self.d.tick()
        self.assertEqual(self.ev, ["hold", "set_rate 96000"])

    def test_user_pause_during_hold_is_kept(self):
        """세워 둔 사이 75 에서 일시정지를 눌렀다: 바꾸기가 끝나도 다시 틀지 않는다. 화면은 그동안 «재생 중»→«일시정지»로 보인다."""
        self.dev(44100, 16)
        self.play("7004")
        seen = {}
        orig = self.ca.set_rate

        def press_then_set(dev, hz):
            seen["before"] = self.d.now()["state"]
            self.assertTrue(self.d.press("toggle"))
            seen["after"] = self.d.now()["state"]
            return orig(dev, hz)
        with mock.patch.object(self.ca, "set_rate", press_then_set):
            self.d.tick()
        self.assertEqual(seen, {"before": "playing", "after": "paused"})
        self.assertNotIn("resume rewind=True", self.ev)
        self.assertEqual(self.music.now()["state"], "paused")
        self.assertFalse(self.d.press("toggle"), "바꾸기가 끝나면 단추는 다시 앱으로 간다")

    def test_only_when_source_is_apple_music(self):
        self.dev(44100, 16)
        self.play("7004")
        calls = []
        with mock.patch.object(self.music, "now", lambda force=False: calls.append(1)):
            self.d.source = "library"
            self.assertIsNone(self.d.tick())
            self.d.source = "applemusic"
            self.cfg.am_match_rate = False
            self.assertIsNone(self.d.tick())
        self.assertEqual(calls, [], "소스가 Apple Music 이 아니거나 맞추기가 꺼져 있으면 앱에 묻지 않습니다")

    def test_default_output_mismatch_does_not_switch(self):
        self.ca.default = BT
        self.dev(44100, 16)
        self.play("7004")
        self.d.tick()
        self.assertEqual(self.ev, [])
        self.assertIn("기본 출력", self.d.s["why"])


class DefaultOutput(Base):
    def test_state_and_text(self):
        self.ca.default = BT
        ds = self.d.default_state()
        self.assertIs(ds["ok"], False)
        self.assertEqual(ds["text"], "macOS 기본 출력이 «가짜 Px8 S2»(블루투스)입니다. «가짜 Px8 S2 USB»로 바꿔야 비트 퍼펙트로 들을 수 있습니다")
        self.ca.default = PX8
        self.assertIs(self.d.default_state()["ok"], True)

    def test_no_device(self):
        self.cfg.output_device = "nope"
        self.d.forget_device()
        ds = self.d.default_state()
        self.assertIsNone(ds["ok"])
        self.assertIn("찾지 못했습니다", ds["text"])
        with self.assertRaises(amdirect.DirectError):
            self.d.make_default()

    def test_make_and_restore(self):
        self.ca.default = BT
        ds = self.d.make_default()
        self.assertTrue(ds["ok"])
        self.assertEqual(self.ca.default, PX8)
        self.assertEqual(ds["orig"]["name"], "가짜 Px8 S2")
        self.assertTrue((self.tmp / "am_default.json").exists())
        # 다시 켜도 원래 장치를 기억한다
        d2 = Direct(self.music, self.ca, self.cfg, self.tmp, clock=self.clock, sleep=self.clock.sleep)
        self.assertEqual(d2.orig["uid"], "fake-px8-bt")
        said = d2.restore_default()
        self.assertEqual(self.ca.default, BT)
        self.assertIn("되돌렸습니다", said)
        self.assertFalse((self.tmp / "am_default.json").exists())
        self.assertIsNone(d2.restore_default())

    def test_restore_off(self):
        self.cfg.am_restore_default = False
        self.ca.default = BT
        self.d.make_default()
        self.assertIsNone(self.d.restore_default())
        self.assertEqual(self.ca.default, PX8)

    def test_restore_leaves_manual_change(self):
        self.ca.default = BT
        self.d.make_default()
        self.ca.default = 103                  # 사람이 그사이 직접 다른 장치로 바꿨다
        self.assertIsNone(self.d.restore_default())
        self.assertEqual(self.ca.default, 103)

    def test_already_default_remembers_nothing(self):
        self.d.make_default()
        self.assertIsNone(self.d.orig)
        self.assertEqual([c for c in self.ca.calls if c[0] == "set_default"], [])

    # 0.3.1: 장치를 독점(hog)한 프로세스가 있으면 macOS 는 기본 출력을 바꾸지 않는다(2026-12-17 실제 사용 — 409 1.08초)
    def sets(self):
        return [c for c in self.ca.calls if c[0] == "set_default"]

    def test_fake_ignores_default_change_while_hogged(self):
        """가짜 CoreAudio 도 진짜처럼: 독점 중인 장치로는 기본 출력이 바뀌지 않는다(오류 없이 그대로)."""
        self.ca.default = BT
        self.ca.hog[PX8] = 555
        self.ca.set_default_output(PX8)
        self.assertEqual(self.ca.default, BT)
        del self.ca.hog[PX8]
        self.ca.set_default_output(PX8)
        self.assertEqual(self.ca.default, PX8)

    def test_hogged_by_engine(self):
        self.ca.default = BT
        self.ca.hog[PX8] = 4242                # 75 재생 엔진(self_pids)
        with self.assertRaises(amdirect.DirectError) as cm:
            self.d.make_default()
        self.assertIn("75 재생 엔진(pid 4242)이 «가짜 Px8 S2 USB»을(를) 혼자 쓰고(독점) 있어", str(cm.exception))
        self.assertIn("«멈추고 장치 놓기»", str(cm.exception))
        self.assertEqual((self.ca.default, self.sets()), (BT, []), "독점 중이면 바꾸려 하지 않는다")
        self.assertIsNone(self.d.orig, "바꾸지 못했으면 원래 장치를 적지 않는다(나중에 엉뚱하게 «되돌리지» 않게)")
        self.assertFalse((self.tmp / "am_default.json").exists())

    def test_hogged_by_other_program(self):
        self.ca.default = BT
        self.ca.hog[PX8] = 555
        self.ca.names[555] = "Audirvana"
        with self.assertRaises(amdirect.DirectError) as cm:
            self.d.make_default()
        self.assertIn("«Audirvana»(pid 555)이(가) «가짜 Px8 S2 USB»을(를) 혼자 쓰고(독점) 있어 macOS 가 기본 출력을 바꾸지 못합니다",
                      str(cm.exception))
        self.assertEqual(self.d.hog_holder(PX8), (555, "Audirvana"))
        del self.ca.hog[PX8]
        self.assertTrue(self.d.make_default()["ok"])
        self.assertEqual(self.d.orig["name"], "가짜 Px8 S2")

    def test_hog_appears_while_changing(self):
        """바꾸려는 순간 다른 프로그램이 장치를 독점했다: 1초 다시 읽어 확인한 뒤 그 이름으로 알린다."""
        self.ca.default = BT
        orig = self.ca.set_default_output

        def grab(dev):
            self.ca.hog[PX8], self.ca.names[555] = 555, "OtherPlayer"
            orig(dev)
        with mock.patch.object(self.ca, "set_default_output", grab), self.assertRaises(amdirect.DirectError) as cm:
            self.d.make_default()
        self.assertIn("«OtherPlayer»(pid 555)", str(cm.exception))
        self.assertEqual(self.ca.default, BT)
        self.assertIsNone(self.d.orig)

    def test_not_changed_and_no_hog(self):
        self.ca.default = BT
        t0 = self.clock.t
        with mock.patch.object(self.ca, "set_default_output", lambda dev: None), self.assertRaises(amdirect.DirectError) as cm:
            self.d.make_default()
        self.assertIn("macOS 가 기본 출력을 바꾸지 않았습니다(1초 뒤에도 «가짜 Px8 S2»(블루투스))", str(cm.exception))
        self.assertIn("독점한 프로그램은 보이지 않습니다", str(cm.exception))
        self.assertAlmostEqual(self.clock.t - t0, 1.0, places=5)


class Checks(Base):
    def am(self, **kw):
        base = {"id": "9", "state": "playing", "title": "t", "sample_rate": 44100, "kind": "Apple 무손실 오디오 파일", "kbps": 900,
                "volume": 100, "eq": False, "mute": False, "adjust": 0, "path": None, "bits": 16,
                "file": {"codec": "ALAC", "lossless": True}}
        return base | kw

    def item(self, chk, i):
        return next(x for x in chk["items"] if x["id"] == i)

    def check(self, **kw):
        self.d._checks = (0.0, None, None)
        return self.d.checks(self.am(**kw))

    def test_all_good_is_shared_mode(self):
        self.dev(44100, 16)
        self.ca.devs[PX8]["volume"] = {"scalars": [1.0], "settable": True, "mute": False}
        c = self.check()
        self.assertEqual(c["kind"], "ok")
        self.assertEqual(len(c["items"]), 10)
        self.assertEqual([i["n"] for i in c["items"]], list(range(1, 11)))
        self.assertEqual(c["line"], "비트 퍼펙트 조건 충족(공유 모드) · 확인 못 한 항목 1개")   # ⑥ Music 설정은 늘 알 수 없음
        self.assertIsNone(self.item(c, "prefs")["ok"])
        self.assertIn("Music › 설정 › 재생에서 직접 확인", self.item(c, "prefs")["value"])

    def test_1_default(self):
        self.ca.default = BT
        c = self.check()
        self.assertIs(self.item(c, "default")["ok"], False)
        self.assertEqual(c["line"], "비트 퍼펙트 아님 · 기본 출력이 «가짜 Px8 S2»(블루투스)")

    def test_2_rate(self):
        self.dev(48000, 24)
        c = self.check()
        self.assertIs(self.item(c, "rate")["ok"], False)
        self.assertEqual(c["line"], "비트 퍼펙트 아님 · 장치 48k · 곡 44.1k (맞추는 중)")
        self.dev(96000, 24)
        c = self.check(sample_rate=88200, bits=24)
        self.assertIs(self.item(c, "rate")["ok"], False)
        self.assertEqual(self.item(c, "rate")["value"], "장치가 88.2k 를 받지 않음 → macOS 가 96k 로 바꿔 보냄")
        self.assertIn("이 장치가 받는 레이트: ", self.item(c, "rate")["fix"])
        self.assertTrue(c["line"].startswith("비트 퍼펙트 아님 · 장치가 88.2k 를 받지 않음 → macOS 가 96k"), c["line"])
        self.assertIs(self.item(c, "bits")["ok"], True, "96k 에서 24비트 — 24비트 곡을 줄이지 않는다")
        for song in (176400, 192000):
            self.assertEqual(self.item(self.check(sample_rate=song, bits=24), "rate")["value"],
                             f"장치가 {amdirect.rate_k(song)} 를 받지 않음 → macOS 가 96k 로 바꿔 보냄")

    def test_3_bits(self):
        self.dev(44100, 16)
        self.assertIs(self.item(self.check(bits=16), "bits")["ok"], True)
        c = self.check(bits=24)
        self.assertIs(self.item(c, "bits")["ok"], False)
        self.assertEqual(self.item(c, "bits")["value"], "24bit 곡을 16bit 로 줄여 보냄")
        self.assertEqual(c["line"], "비트 퍼펙트 아님 · 24bit 곡을 16bit 로 줄여 보냄")
        self.assertIsNone(self.item(self.check(bits=None), "bits")["ok"])        # 스트리밍 곡: 비트 깊이를 모른다
        self.dev(96000, 24)
        self.assertIs(self.item(self.check(sample_rate=96000, bits=None), "bits")["ok"], True)   # 24비트 장치면 충분
        self.dev(48000, 16)
        c = self.check(sample_rate=48000, bits=24)                                # 48k 는 24비트를 받는데 16비트로 열려 있다
        self.assertIs(self.item(c, "bits")["ok"], False)
        self.assertIn("받을 수 있는 것은 24bit", self.item(c, "bits")["value"])

    def test_3_bits_from_file(self):
        self.dev(44100, 16)
        seen = []
        self.d.bits_of = lambda p: (seen.append(p), 24)[1]
        c = self.check(bits=None, path="/x/y.m4a")
        self.assertEqual(self.item(c, "bits")["value"], "24bit 곡을 16bit 로 줄여 보냄")
        self.check(bits=None, path="/x/y.m4a")
        self.assertEqual(seen, ["/x/y.m4a"], "같은 곡의 파일은 한 번만 읽습니다")

    def test_4_app_volume(self):
        self.assertIs(self.item(self.check(volume=80), "volume")["ok"], False)
        self.assertEqual(self.check(volume=80)["line"], "비트 퍼펙트 아님 · Music 앱 볼륨 80%")
        self.assertIs(self.item(self.check(mute=True), "volume")["ok"], False)
        self.assertIs(self.item(self.check(adjust=10), "volume")["ok"], False)
        self.assertIs(self.item(self.check(), "volume")["ok"], True)
        self.assertIsNone(self.item(self.check(volume=None), "volume")["ok"])

    def test_5_eq(self):
        self.assertIs(self.item(self.check(eq=True), "eq")["ok"], False)
        self.assertIs(self.item(self.check(eq=False), "eq")["ok"], True)
        self.assertIsNone(self.item(self.check(eq=None), "eq")["ok"])

    def test_7_device_volume(self):
        self.ca.devs[PX8]["volume"] = {"scalars": [0.16], "settable": True, "mute": False}
        it = self.item(self.check(), "devvol")
        self.assertIsNone(it["ok"])
        self.assertIn("16%", it["value"])
        self.assertIn("알 수 없음", it["value"])
        self.ca.devs[PX8]["volume"] = {"scalars": [], "settable": False, "mute": False}
        self.assertIs(self.item(self.check(), "devvol")["ok"], True)
        self.ca.devs[PX8]["volume"] = {"scalars": [1.0], "settable": True, "mute": True}
        self.assertIs(self.item(self.check(), "devvol")["ok"], False)

    def test_8_alert_sound_is_warning_only(self):
        self.ca.system = PX8
        c = self.check()
        self.assertEqual(self.item(c, "alert")["ok"], "warn")
        self.assertEqual(c["kind"], "ok")
        self.assertEqual(len(c["warn"]), 1)
        self.ca.system = BT
        self.assertIs(self.item(self.check(), "alert")["ok"], True)

    def test_9_other_senders(self):
        self.ca.sender_pids = [4242, 77, 88]
        self.ca.names = {77: "Music", 88: "Spotify"}
        c = self.check()
        self.assertIs(self.item(c, "others")["ok"], False)
        self.assertIn("Spotify", self.item(c, "others")["value"])
        self.ca.sender_pids = [4242, 77]       # 75 자신과 Music 은 뺀다
        self.assertIs(self.item(self.check(), "others")["ok"], True)
        with mock.patch.object(self.ca, "senders", lambda dev: None):
            self.assertIsNone(self.item(self.check(), "others")["ok"])

    def test_10_lossless(self):
        """0.3.1: ✓/✗ 는 보관함 파일의 실제 코덱으로만. 파일이 없는 구독·클라우드 곡은 보관함 표기(AAC 256)로 ✗ 를 내지 않는다."""
        aac = {"codec": "AAC", "lossless": False}
        self.assertIs(self.item(self.check(), "lossless")["ok"], True)                      # 내려받은 ALAC 파일
        it = self.item(self.check(kind="AAC 오디오 파일", kbps=256, file=aac), "lossless")      # 내려받은 AAC 파일
        self.assertEqual((it["ok"], it["value"], it["short"]), (False, "보관함 파일이 손실 압축(AAC · 256kbps)", "손실 압축 파일(AAC)"))
        sub = dict(kind="Apple Music AAC 오디오 파일", kbps=256, file=None, bits=None)          # 구독 곡(파일 없음)
        it = self.item(self.check(**sub), "lossless")
        self.assertIsNone(it["ok"])
        self.assertEqual(it["value"], "알 수 없음 — 보관함 표기는 Apple Music AAC 오디오 파일 · 256kbps이지만 실제 스트림은 Music 설정을 "
                                      "따릅니다. Music 화면의 «무손실» 표시로 확인")
        self.dev(48000, 24)
        it = self.item(self.check(sample_rate=48000, **sub), "lossless")
        self.assertIsNone(it["ok"])
        self.assertTrue(it["value"].endswith(" · 무손실 스트림 정황: 48k 로 읽힘"), it["value"])
        # 표기가 무손실이어도 파일이 없으면 모른다(클라우드 곡은 AAC 로 흐를 수 있다)
        self.assertIsNone(self.item(self.check(file=None), "lossless")["ok"])

    def test_10_lossless_from_file(self):
        """파일 자리가 있으면 afinfo 로 실제 코덱을 읽는다(같은 곡은 한 번만). 못 가리면 알 수 없음."""
        seen = []
        self.d.codec_of = lambda p: (seen.append(p), {"codec": "AAC", "lossless": False})[1]
        am = self.am(id="31", path="/x/y.m4a", kind="Apple Music AAC 오디오 파일", kbps=256)
        del am["file"]
        self.d._checks = (0.0, None, None)
        self.assertIs(self.item(self.d.checks(am), "lossless")["ok"], False)
        self.d._checks = (0.0, None, None)
        self.d.checks(am)
        self.assertEqual(seen, ["/x/y.m4a"])
        self.d.codec_of = lambda p: None                                                     # 보호된 내려받기 등
        am = {**am, "id": "32"}
        self.d._checks = (0.0, None, None)
        self.assertIsNone(self.item(self.d.checks(am), "lossless")["ok"])

    def test_subscription_track_is_not_called_lossy(self):
        """가짜 Music 의 구독 곡(«Apple Music AAC 오디오 파일 · 256», 파일 없음, 44.1k 로 읽히다 48k): ✗ 없이 «조건 충족»."""
        self.dev(48000, 24)
        self.ca.devs[PX8]["volume"] = {"scalars": [1.0], "settable": True, "mute": False}
        self.play("7013")
        self.later(1.5)
        am = self.music.now()
        self.assertEqual((am["kind"], am["kbps"], am["sample_rate"], am["file"]), ("Apple Music AAC 오디오 파일", 256, 48000, None))
        c = self.d.checks(am)
        it = self.item(c, "lossless")
        self.assertIsNone(it["ok"])
        self.assertIn("무손실 스트림 정황: 48k 로 읽힘", it["value"])
        self.assertEqual((c["kind"], c["reasons"]), ("ok", []))
        self.assertEqual(c["line"], "비트 퍼펙트 조건 충족(공유 모드) · 확인 못 한 항목 2개")
        self.assertIsNone(c["song_file"])

    def test_reason_priority(self):
        self.ca.default = BT
        c = self.check(volume=50, kind="AAC 오디오 파일", kbps=256, file={"codec": "AAC", "lossless": False})
        self.assertEqual(c["reasons"][0], "기본 출력이 «가짜 Px8 S2»(블루투스)")
        self.assertEqual(len(c["reasons"]), 3)

    def test_idle(self):
        c = self.d.checks(None)
        self.assertEqual((c["kind"], c["line"]), ("idle", "Apple Music · 재생 중인 곡 없음"))


class StreamFormat(Base):
    """0.3.1 셋째: Music 이 시스템 기록에 남긴 실제 형식(app/amformat.py)을 먼저 믿는다. 가짜 Music 의 구독 곡(7013·7014)은
    곡이 바뀌면 실제와 같은 모양의 두 줄(무손실 ALAC 24bit/48k)을 남긴다."""

    def setUp(self):
        super().setUp()
        self.w = amformat.Watcher(clock=self.clock, wall=lambda: 1_765_000_000.0 + self.clock.t, live=False)
        self.music.fmt_sink = self.w.feed
        self.d.fmt = self.w

    def item(self, chk, i):
        return next(x for x in chk["items"] if x["id"] == i)

    def checks(self):
        self.d._checks = (0.0, None, None)
        return self.d.checks(self.music.now())

    def test_source_turns_watcher_on_and_off(self):
        seen = []
        self.d.fmt = SimpleNamespace(want=seen.append, find=lambda lo, hi=None: None)
        self.d.source = "applemusic"
        self.d.source = "library"
        self.d.source = None
        self.assertEqual(seen, [True, False, False])

    def test_rate_from_log_at_once(self):
        """앱은 곡 첫머리에 44.1k(보관함 값)를 알리지만 기록은 48k — 지켜보지 않고 곧바로 맞추고 처음으로 되감는다."""
        self.dev(96000, 24)
        self.play("7013")
        self.later(0.2)
        self.assertEqual(self.music.now()["sample_rate"], 44100)
        line = self.d.tick()
        self.assertEqual(self.ev, ["hold", "set_rate 48000", "set_format 48000 24", "resume rewind=True"])
        self.assertIn(" · Music 기록 무손실 24bit/48k ALAC(", line)
        self.assertIn("결정: 장치 96k → 48k 24비트 — Music 기록의 형식 무손실 24bit/48k ALAC(", line)

    def test_keep_from_log(self):
        """12-17 09:03 과 같은 곡(장치 48k): 기록이 48k 라 곡 첫머리에도 그대로 — 근거가 «Music 기록»."""
        self.dev(48000, 24)
        self.play("7013")
        self.later(0.2)
        self.assertIsNone(self.d.tick())
        self.assertEqual(self.ev, [])
        h = self.d.status()["history"][0]
        self.assertRegex(h, r"결정: 장치 48k 24비트 그대로 — Music 기록의 형식 무손실 24bit/48k ALAC\(\d\d:\d\d:\d\d\) = 장치 레이트$")

    def test_lossy_first_line_waits_for_lossless(self):
        """12-17 09:01:45 실제 예: 곡 첫 1초는 «qaac, stereo (lossy)» 44.1k, 1.2초 뒤 «qlac, lossless» — 손실 줄만으로 내려 맞추지 않는다."""
        self.dev(48000, 24)
        self.music.fmt_sink = None
        self.play("7013")
        self.w.feed(self.clock.t, AMP_AAC)
        self.later(0.2)
        self.assertIsNone(self.d.tick())
        self.assertEqual(self.ev, [])
        self.later(1.0)
        self.w.feed(self.clock.t, AMP_24_48)
        self.later(0.1)
        self.d.tick()
        self.assertEqual(self.ev, [], "장치 48k 그대로")
        self.assertRegex(self.d.status()["history"][0], r"결정: 장치 48k 24비트 그대로 — Music 기록의 형식 무손실 24bit/48k ALAC")

    def test_checks_from_log(self):
        self.dev(48000, 24)
        self.ca.devs[PX8]["volume"] = {"scalars": [1.0], "settable": True, "mute": False}
        self.play("7013")
        self.later(0.5)
        c = self.checks()
        self.assertRegex(self.item(c, "lossless")["value"], r"^무손실 24bit/48k ALAC \(Music 기록에서 읽음 · \d\d:\d\d:\d\d\)$")
        self.assertIs(self.item(c, "lossless")["ok"], True)
        self.assertEqual((self.item(c, "bits")["ok"], self.item(c, "bits")["value"]), (True, "곡 24bit · 장치 24bit"))
        self.assertEqual((self.item(c, "rate")["ok"], self.item(c, "rate")["value"]), (True, "48k"))
        self.assertIn("무손실·공간 음향 꺼짐은 Music 기록으로 확인", self.item(c, "prefs")["value"])
        self.assertEqual(c["line"], "비트 퍼펙트 조건 충족(공유 모드) · 무손실 24bit/48k ALAC · 확인 못 한 항목 1개")
        self.assertEqual((c["stream"]["text"], c["stream"]["rate"], c["stream"]["bits"]), ("무손실 24bit/48k ALAC", 48000, 24))

    def test_bits_from_log_against_device(self):
        """③: 기록의 비트 깊이(24)가 장치 물리 비트(16)보다 깊으면 ✗ 로 확정."""
        self.dev(44100, 16)
        self.play("7013")
        self.later(0.2)
        self.w.feed(self.clock.t, ACT_24_44)
        c = self.checks()
        self.assertEqual((self.item(c, "bits")["ok"], self.item(c, "bits")["value"]), (False, "24bit 곡을 16bit 로 줄여 보냄"))

    def test_aac_from_log(self):
        self.dev(44100, 16)
        self.play("7013")
        self.later(0.3)
        self.w.feed(self.clock.t, AMP_AAC)
        self.w.feed(self.clock.t + 0.05, ACT_AAC)
        self.later(0.1)
        c = self.checks()
        it = self.item(c, "lossless")
        self.assertIs(it["ok"], False)
        self.assertRegex(it["value"], r"^AAC 256kbps 로 나오는 중 \(Music 기록에서 읽음 · ")
        self.assertEqual(c["line"], "비트 퍼펙트 아님 · AAC 256kbps 로 나오는 중")

    def test_spatial_from_log(self):
        self.play("7013")
        self.later(0.3)
        self.w.feed(self.clock.t, AMP_24_48_SPATIAL)
        self.later(0.1)
        it = self.item(self.checks(), "lossless")
        self.assertEqual((it["ok"], it["short"]), (False, "공간 음향으로 렌더 중"))

    def test_previous_track_line_is_not_used(self):
        """구독 곡(기록 있음) 다음에 기록 줄이 없는 곡: 앞 곡의 줄을 붙이지 않는다 → 보관함 파일(ALAC)로 판정."""
        self.play("7013")
        self.later(10)
        self.play("7001")
        self.later(0.5)
        c = self.checks()
        self.assertIsNone(c["stream"])
        self.assertEqual(self.item(c, "lossless")["value"], "보관함 파일이 ALAC(무손실)")

    def test_line_near_track_end_belongs_to_next(self):
        """곡 끝 2초 안에 찍힌 줄은 다음 곡(이어 틀기 준비) 것으로 보고 지금 곡에 붙이지 않는다."""
        self.play("7013")
        self.later(0.5)
        self.assertTrue(self.checks()["stream"]["lossless"])
        self.later(5)
        self.music.seek(238.5)                                   # 곡 길이 240초
        self.w.feed(self.clock.t, AMP_AAC)
        self.assertIs(self.checks()["stream"]["lossless"], True)

    def test_rewind_keeps_the_line(self):
        """75 가 처음으로 되감아도(앱 위치 0) 곡 시작 때 찍힌 줄을 그대로 쓴다(곡을 처음 본 때로 시작 시각을 셈)."""
        self.play("7013")
        self.later(0.3)
        self.assertIsNotNone(self.d.stream_format(self.music.now()))
        self.later(12)
        self.music.seek(0)
        self.assertEqual(self.d.stream_format(self.music.now())["text"], "무손실 24bit/48k ALAC")

    def numbered(self, *songs):
        """곡 번호까지 실제 모양으로 찍는 Music: songs 의 곡 번호(가짜 Music 의 database ID)마다 (기록의 곡 번호, 제목, persistent ID)."""
        self.music.fmt_sink = None
        g = Log(self.w)
        by = {i: (n, self.music.by[i]["title"], f"FA4E{int(i):012X}") for n, i in enumerate(songs, 76001)}
        return g, by

    def test_previous_songs_line_is_not_judged(self):
        """0.5.9: 앞 곡을 틀자마자 넘겼다. 앞 곡의 줄(44.1k)이 새 곡 시작 2초 전에 있어, 전에는 44.1k 로 맞췄다가 자기 줄(96k)이 오면
        다시 맞췄다. 번호가 다른 곡이므로 이제 한 번만 맞춘다."""
        self.dev(44100, 16)
        g, by = self.numbered("7013", "7014")
        self.play("7013")
        g.begin(self.clock.t, *by["7013"])
        g.line(self.clock.t + 0.4, by["7013"][0], ACT_16_44, AMP_16_44)
        self.later(1.0)
        self.d.tick()
        self.later(1.0)
        self.ev.clear()
        self.play("7014")
        g.begin(self.clock.t, *by["7014"])
        self.later(0.3)
        self.assertIsNone(self.d.stream_format(self.music.now()), "앞 곡의 줄을 붙이지 않는다")
        self.d.tick()
        g.line(self.clock.t + 0.2, by["7014"][0], ACT_24_96, AMP_24_96)
        self.later(0.5)
        self.assertEqual(self.d.stream_format(self.music.now())["rate"], 96000)
        self.d.tick()
        self.assertEqual([e for e in self.ev if e.startswith("set_rate")], ["set_rate 96000"])

    def test_next_songs_line_does_not_change_the_rate(self):
        """0.5.9: 미리 열어 둔 곡(96k)이 시작하고 0.8초 뒤, 그다음 곡을 여는 44.1k 줄이 찍힌다. 전에는 96k 로 맞췄다가 44.1k 로 다시 바꿨다.
        번호 붙은 줄이든(⬜️·🟩) 짝 없는 ampplay 줄이든 같다. 그다음 곡이 되면 그 줄로 맞춘다."""
        for kind in ("⬜️", "🟩", "lone"):
            with self.subTest(kind=kind):
                self.setUp()
                self.dev(44100, 16)
                g, by = self.numbered("7013", "7014", "7001")
                self.play("7013")
                g.begin(self.clock.t, *by["7013"])
                g.line(self.clock.t + 0.4, by["7013"][0], ACT_16_44, AMP_16_44)
                g.queued(self.clock.t + 1.0, by["7014"][0], by["7014"][1])
                g.line(self.clock.t + 1.4, by["7014"][0], ACT_24_96, AMP_24_96)
                self.later(3.0)
                self.d.tick()
                self.assertEqual(self.ca.rate(PX8), 44100, "다음 곡의 줄로 지금 곡의 레이트를 바꾸지 않는다")
                self.later(60)
                self.ev.clear()
                self.play("7014")
                g.begin(self.clock.t, *by["7014"])
                g.config(self.clock.t + 0.5, by["7001"][0])
                if kind == "lone":
                    self.w.feed(self.clock.t + 0.8, AMP_LOSSLESS_NO_SD)
                else:
                    g.line(self.clock.t + 0.8, by["7001"][0], ACT_16_44, AMP_16_44, mark=kind)
                for dt in (0.3, 0.7, 1.0, 5.0, 10.0):
                    self.later(dt)
                    self.d.tick()
                self.assertEqual([e for e in self.ev if e.startswith("set_rate")], ["set_rate 96000"], "한 번만 맞춘다")
                self.assertEqual(self.d.stream_format(self.music.now())["text"], "무손실 24bit/96k ALAC")
                self.play("7001")
                g.begin(self.clock.t, *by["7001"])
                self.later(0.2)
                self.assertEqual(self.d.stream_format(self.music.now())["rate"], 44100, "그 곡이 되면 앞서 찍힌 그 줄로")

    def test_upcoming(self):
        """Music 이 다음에 틀 곡(곡 서랍이 미리 받는다): Apple Music 이 소스이고 재생 중일 때만."""
        g, by = self.numbered("7013", "7014")
        self.play("7013")
        g.begin(self.clock.t, *by["7013"])
        self.later(1.0)
        self.d.source = "applemusic"
        self.assertIsNone(self.d.upcoming(self.music.now()), "아직 이 곡을 따라가지 않는다")
        self.d.stream_format(self.music.now())
        self.assertIsNone(self.d.upcoming(self.music.now()), "Music 이 아직 다음 곡을 받지 않았다")
        g.queued(self.clock.t, by["7014"][0], by["7014"][1])
        n = self.d.upcoming(self.music.now())
        self.assertEqual((n["item"], n["title"]), (f"75928:{by['7014'][0]}", by["7014"][1]))
        self.music.command("pause")
        self.assertIsNone(self.d.upcoming(self.music.now()))
        self.music.command("play")
        self.d.source = "library"
        self.assertIsNone(self.d.upcoming(self.music.now()))
        self.assertIsNone(self.d.upcoming(None))

    def test_no_line_is_unknown(self):
        self.play("7004")                                        # 기록 줄이 없는 곡
        self.later(0.5)
        self.assertIsNone(self.d.stream_format(self.music.now()))


class NowParse(unittest.TestCase):
    def test_persistent_id_field(self):
        """Music 질의 결과의 27번째 칸이 곡의 persistent ID(0.3.1). 예전 26칸 답도 읽힌다(pid 없음)."""
        from app import applemusic
        base = ["playing", "1.5", "1", "t", "a", "al", "aa", "200", "48000", "256", "2020", "g", "c", "Apple Music AAC 오디오 파일",
                "25460", "false", "off", "false", "100", "false", "", "", "", "false", "0", ""]
        self.assertIsNone(applemusic._parse(applemusic.SEP.join(base))["pid"])
        n = applemusic._parse(applemusic.SEP.join(base + ["5ADE31143B29878E"]))
        self.assertEqual((n["pid"], n["id"], n["sample_rate"], n["kbps"]), ("5ADE31143B29878E", "25460", 48000, 256))


class FileBits(unittest.TestCase):
    def test_lossy_is_none_and_missing_is_none(self):
        self.assertIsNone(amdirect.file_bits(None))
        self.assertIsNone(amdirect.file_bits("/no/such/file.m4a"))
        self.assertIsNone(amdirect.file_codec(None))
        self.assertIsNone(amdirect.file_codec("/no/such/file.m4a"))

    def test_wav(self):
        tmp = _util.tmpdir(self)
        p = _util.make_wav(tmp / "a.wav")
        self.assertEqual(amdirect.file_bits(str(p)), 16)
        self.assertEqual(amdirect.file_codec(str(p)), {"codec": "WAV", "lossless": True})

    def test_codec_lines(self):
        """afinfo «Data format» 줄(2026-12-17 이 맥에서 afconvert 로 만든 파일에서 그대로 옮김)."""
        f = amdirect.codec_of_afinfo
        self.assertEqual(f("Data format:     2 ch,  48000 Hz, aac  (0x00000000) 0 bits/channel, 0 bytes/packet, 1024 frames/packet"),
                         {"codec": "AAC", "lossless": False})
        self.assertEqual(f("Data format:     2 ch,  48000 Hz, alac (0x00000001) from 16-bit source, 4096 frames/packet"),
                         {"codec": "ALAC", "lossless": True})
        self.assertEqual(f("Data format:     2 ch,  48000 Hz, lpcm (0x0000000E) 24-bit big-endian signed integer", ".aiff"),
                         {"codec": "AIFF", "lossless": True})
        self.assertEqual(f("Data format:     2 ch,  44100 Hz, .mp3 (0x00000000) 0 bits/channel"), {"codec": "MP3", "lossless": False})
        self.assertIsNone(f("Data format:     2 ch,  44100 Hz, drms (0x00000000)"))
        self.assertIsNone(f(""))


class CoreAudioGuard(unittest.TestCase):
    """진짜 app/coreaudio.py 의 쓰기 함수는 읽기 전용 표시가 있으면 장치에 닿기 전에 거절한다(진짜 장치에는 부르지 않는다 —
    CoreAudio 를 부르는 함수 자체를 가짜로 바꿔 두고 본다)."""

    def test_writes_refused_when_readonly(self):
        touched = []
        with mock.patch.dict(os.environ, {"M1975_COREAUDIO_READONLY": "1"}), \
                mock.patch.object(coreaudio, "_set", lambda *a, **kw: touched.append(a)):
            for fn, args in ((coreaudio.set_rate, (99999, 44100)), (coreaudio.set_default_output, (99999,)),
                             (coreaudio.set_physical_format, (99999, 44100, 16))):
                with self.assertRaises(OSError):
                    fn(*args)
        self.assertEqual(touched, [])

    def test_engine_readonly_flag_also_guards(self):
        with mock.patch.dict(os.environ, {"M1975_COREAUDIO_READONLY": "", "DESKENGINE_READONLY": "1"}):
            self.assertTrue(coreaudio.readonly())
        with mock.patch.dict(os.environ, {"M1975_COREAUDIO_READONLY": "", "DESKENGINE_READONLY": ""}):
            self.assertFalse(coreaudio.readonly())


if __name__ == "__main__":
    unittest.main()
