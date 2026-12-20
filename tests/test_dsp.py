"""소리 처리(4단계, 0.3.0, app/dsp.py): 검사 · 엔진에 보내는 체인 · 장치마다 상태와 프리셋 · 가져오기 · 엔진 재시작 뒤 복원.

엔진은 이 파일의 StubEngine(파이썬)이다 — dsp_set 으로 받은 체인을 적어 둔다. 소리·장치와는 상관없다.
실제 엔진(가짜 장치)과 서버를 거치는 흐름은 test_smoke.test_dsp_flow 가 본다.
"""
import json
import unittest

import _util
from app import dsp
from app.engine import EngineDown, EngineError

BAND = {"type": "peak", "freq_hz": 1000, "gain_db": 3, "q": 1.41}
CHAIN = {"eq": {"enabled": True, "bands": [BAND]}, "headroom": {"enabled": True, "db": -3}}


class StubEngine:
    def __init__(self):
        self.sets: list[dict] = []
        self.down = False
        self.refuse = False
        self.pid, self.started = 100, "t0"
        self.settings: dict = {}
        self.info = {"engine_pid": self.pid, "engine_started_at": self.started}

    def call(self, cmd, timeout=10.0, **a):
        if self.down:
            raise EngineDown("엔진에 닿지 않음")
        if cmd == "dsp_set":
            if self.refuse:
                raise EngineError("소리 처리 설정 오류")
            self.sets.append(a["dsp"])
            self.settings = a["dsp"]
            return {"ok": True, "dsp": {"settings": a["dsp"], "active": ["Parametric EQ"] if a["dsp"] else [], "clipped_samples": 0}}
        if cmd == "dsp_get":
            return {"ok": True, "dsp": {"settings": self.settings, "clipped_samples": 7}}
        if cmd == "dsp_response":
            self.response_args = a
            return {"ok": True, "response": {"freqs": [20, 1000, 20000], "db": [-3, 0, -3], "eq_db": [0, 3, 0], "headroom_db": -3,
                                             "max_eq_gain_db": 3.04, "suggested_headroom_db": -3.1, "sample_rate": 48000, "notes": []}}
        raise AssertionError(cmd)

    def restart(self):
        """엔진이 새로 떴다: 처리는 비고 pid·시작 시각이 바뀐다."""
        self.pid += 1
        self.started = f"t{self.pid}"
        self.settings = {}
        self.info = {"engine_pid": self.pid, "engine_started_at": self.started}

    def status(self):
        return {"engine_pid": self.pid, "engine_started_at": self.started, "dsp_detail": {"settings": self.settings}}


class Validate(unittest.TestCase):
    def test_normalize_fills_and_rounds(self):
        c = dsp.normalize({"eq": {"bands": [{"type": "peak", "freq_hz": 1000.04, "gain_db": 3.04, "q": 1.414}]},
                           "headroom": {"db": -3.3}})
        b = c["eq"]["bands"][0]
        self.assertEqual((b["freq_hz"], b["gain_db"], b["q"], b["enabled"]), (1000.0, 3.0, 1.41, True))
        self.assertEqual(c["headroom"], {"enabled": True, "db": -3.5})          # 0.5 단위
        self.assertEqual((c["crossfeed"]["enabled"], c["dither"]), (False, True))

    def test_normalize_rejects_out_of_range(self):
        bad = [({"eq": {"bands": [{"freq_hz": 10}]}}, "주파수"),
               ({"eq": {"bands": [{"freq_hz": 1000, "gain_db": 24.5}]}}, "게인"),
               ({"eq": {"bands": [{"freq_hz": 1000, "q": 11}]}}, "Q"),
               ({"eq": {"bands": [{"freq_hz": 1000, "type": "bandpass"}]}}, "종류"),
               ({"eq": {"bands": [{"freq_hz": 1000, "foo": 1}]}}, "모르는 항목"),
               ({"eq": {"bands": [BAND] * 21}}, "20개까지"),
               ({"headroom": {"db": -12.5}}, "헤드룸"),
               ({"headroom": {"db": 1}}, "헤드룸"),
               ({"crossfeed": {"preset": "custom", "cutoff_hz": 100}}, "차단 주파수"),
               ({"crossfeed": {"preset": "nope"}}, "프리셋"),
               ({"dither": "yes"}, "디더"),
               ({"surround": {}}, "모르는 항목")]
        for chain, word in bad:
            with self.subTest(chain=chain):
                with self.assertRaises(dsp.Bad) as cm:
                    dsp.normalize(chain)
                self.assertIn(word, str(cm.exception))

    def test_gainless_types_drop_gain_and_presets_use_table(self):
        c = dsp.normalize({"eq": {"bands": [{"type": "high_pass", "freq_hz": 25, "gain_db": 6}]},
                           "crossfeed": {"enabled": True, "preset": "jan_meier", "cutoff_hz": 999}})
        self.assertEqual(c["eq"]["bands"][0]["gain_db"], 0.0)
        self.assertEqual((c["crossfeed"]["cutoff_hz"], c["crossfeed"]["feed_db"]), (650, 9.5))
        self.assertNotIn("cutoff_hz", dsp.to_engine(c)["crossfeed"], "프리셋이면 값은 엔진의 표를 쓴다")

    def test_summary_and_effect_key(self):
        c = dsp.normalize({**CHAIN, "crossfeed": {"enabled": True, "preset": "chu_moy"}})
        self.assertEqual(dsp.summary(c), "EQ 1대역, 크로스피드 Chu Moy, 헤드룸 −3dB")
        self.assertEqual(dsp.effect_key(c), dsp.effect_key(dsp.to_engine(c)))
        # 꺼진 블록의 남은 값은 소리를 바꾸지 않는다: 빈 체인과 같다
        off = dsp.normalize({"eq": {"enabled": False, "bands": [BAND]}, "headroom": {"enabled": False, "db": -6}})
        self.assertEqual(dsp.effect_key(off), dsp.effect_key({}))
        self.assertEqual(dsp.summary(off), "")
        # 엔진이 돌려준 꼴(크로스피드 기본값이 남아 있는 등)도 같게 본다
        echo = {"eq": {"enabled": True, "bands": [{**BAND, "enabled": True}]}, "headroom": {"enabled": True, "db": -3},
                "crossfeed": {"enabled": False, "preset": "default", "cutoff_hz": 700, "feed_db": 4.5}, "dither": True}
        self.assertEqual(dsp.effect_key(echo), dsp.effect_key(dsp.normalize(CHAIN)))

    def test_suggest_headroom(self):
        self.assertEqual(dsp.suggest_headroom(2.9998), (-3.0, None))
        self.assertEqual(dsp.suggest_headroom(3.04), (-3.5, None))
        self.assertEqual(dsp.suggest_headroom(0), (0.0, None))
        db, note = dsp.suggest_headroom(13.2)
        self.assertEqual(db, -12.0)
        self.assertIn("모자랍니다", note)


class ParseText(unittest.TestCase):
    def test_filter_lines(self):
        p = dsp.parse_text("""# 머리말
Preamp: -6.2 dB
Filter 1: ON PK Fc 105 Hz Gain 6.5 dB Q 0.70
Filter 2: ON LSC Fc 105 Hz Gain -2.5 dB Q 0.70
Filter 3: OFF HS Fc 10 kHz Gain -2 dB
Filter 4: ON BP Fc 100 Hz
Filter 5: ON LS 6dB Fc 100 Hz Gain 3 dB
Filter 6: ON PK Fc 30000 Hz Gain 3 dB Q 1
Filter 7: ON HP Fc 20 Hz
Filter: ON NO Fc 60 Hz Q 30
Filter 9: ON PK Fc 1000 Hz Gain -3.0 dB BW Oct 1.0
Channel: L
""")
        self.assertEqual((p["read"], p["skipped"]), (5, 5))
        kinds = [(b["type"], b["freq_hz"], b["gain_db"], b["q"], b["enabled"]) for b in p["chain"]["eq"]["bands"]]
        self.assertEqual(kinds, [("peak", 105.0, 6.5, 0.7, True), ("low_shelf", 105.0, -2.5, 0.7, True),
                                 ("high_shelf", 10000.0, -2.0, 0.71, False), ("high_pass", 20.0, 0.0, 0.71, True),
                                 ("peak", 1000.0, -3.0, 1.41, True)])
        self.assertEqual(p["chain"]["headroom"], {"enabled": True, "db": -6.5})     # 더 줄이는 쪽 0.5dB
        self.assertTrue(any("Q 가 없는" in n for n in p["notes"]))
        self.assertIn("Filter 4: ON BP Fc 100 Hz", p["skipped_lines"])

    def test_preamp_out_of_range(self):
        p = dsp.parse_text("Preamp: -20 dB\nFilter 1: ON PK Fc 100 Hz Gain -1 dB Q 1")
        self.assertEqual(p["chain"]["headroom"]["db"], -12.0)
        self.assertTrue(any("−12dB" in n for n in p["notes"]))
        p = dsp.parse_text("Preamp: 2 dB\nFilter 1: ON PK Fc 100 Hz Gain -1 dB Q 1")
        self.assertEqual(p["chain"]["headroom"]["db"], 0.0)


class Manager(unittest.TestCase):
    def setUp(self):
        self.dir = _util.tmpdir(self)
        self.eng = StubEngine()
        self.uid = "dev-a"
        self.m = dsp.DSP(self.eng, self.dir / "data" / "dsp.json", lambda: self.uid, lambda: f"장치 {self.uid}")

    def test_starts_off_and_bit_perfect(self):
        v = self.m.view()
        self.assertEqual((v["on"], v["result"]["text"], v["active"]), (False, "꺼짐 — 비트 퍼펙트", False))
        self.assertEqual(self.m.effective(), {})

    def test_set_on_sends_chain_and_off_sends_empty(self):
        self.m.set(on=True, chain=CHAIN)
        self.assertEqual(self.eng.sets[-1], dsp.to_engine(dsp.normalize(CHAIN)))
        self.assertEqual(self.m.result()["text"], "켜짐 — 비트 퍼펙트 아님(파라메트릭 EQ 1대역, 헤드룸 −3dB)")
        self.m.set(on=False)
        self.assertEqual(self.eng.sets[-1], {})
        self.assertEqual(self.m.state()["chain"]["eq"]["bands"][0]["freq_hz"], 1000.0, "꺼도 블록 설정은 남긴다")
        self.m.set(on=True, chain={"eq": {"enabled": True, "bands": []}})
        self.assertEqual(self.m.result()["text"], "켜짐 — 바꾸는 블록이 없어 비트 퍼펙트")

    def test_bad_value_is_not_saved(self):
        with self.assertRaises(dsp.Bad):
            self.m.set(on=True, chain={"eq": {"bands": [{"freq_hz": 1000, "gain_db": 40}]}})
        self.assertFalse(self.m.state()["on"])
        self.assertEqual(self.eng.sets, [])

    def test_bypass(self):
        self.m.set(on=True, chain=CHAIN)
        self.m.set_bypass(True)
        self.assertEqual(self.eng.sets[-1], {})
        self.assertEqual(self.m.result()["text"], "처리 끄고 듣는 중 — 비트 퍼펙트")
        self.assertFalse(self.m.on())
        self.m.set_bypass(False)
        self.assertEqual(self.eng.sets[-1], dsp.to_engine(dsp.normalize(CHAIN)))

    def test_presets_per_device_follow_device(self):
        self.m.set(on=True, chain=CHAIN)
        self.m.preset("save", "책상 헤드폰")
        self.uid = "dev-b"                                  # 다른 장치: 적어 둔 것이 없으면 꺼짐
        self.m.device_changed()
        self.assertEqual(self.eng.sets[-1], {})
        v = self.m.view()
        self.assertEqual((v["on"], v["presets"], v["preset"]), (False, [], None))
        self.m.set(on=True, chain={"headroom": {"db": -6}})
        self.uid = "dev-a"                                  # 돌아오면 그 장치의 마지막 상태가 따라온다
        self.m.device_changed()
        self.assertEqual(self.eng.sets[-1], dsp.to_engine(dsp.normalize(CHAIN)))
        v = self.m.view()
        self.assertEqual((v["presets"], v["preset"], v["dirty"]), (["책상 헤드폰"], "책상 헤드폰", False))
        saved = json.loads((self.dir / "data" / "dsp.json").read_text(encoding="utf-8"))
        self.assertEqual(sorted(saved["devices"]), ["dev-a", "dev-b"])

    def test_preset_load_duplicate_delete_dirty(self):
        self.m.set(on=True, chain=CHAIN)
        self.m.preset("save", "A")
        self.m.set(chain={"headroom": {"db": -1}})
        self.assertTrue(self.m.view()["dirty"])
        self.m.preset("load", "A")
        self.assertEqual(self.eng.sets[-1], dsp.to_engine(dsp.normalize(CHAIN)))
        self.assertFalse(self.m.view()["dirty"])
        self.m.preset("duplicate", "A")
        self.m.preset("duplicate", "A")
        self.assertEqual(self.m.view()["presets"], ["A", "A 사본", "A 사본 2"])
        self.m.preset("delete", "A")
        self.assertEqual((self.m.view()["preset"], self.m.view()["presets"]), (None, ["A 사본", "A 사본 2"]))
        for bad in ("", "   ", "x" * 41):
            with self.assertRaises(dsp.Bad):
                self.m.preset("save", bad)
        with self.assertRaises(dsp.Bad):
            self.m.preset("load", "없는 이름")

    def test_no_device_refuses_writes(self):
        self.uid = ""
        self.assertEqual(self.m.result()["text"], "출력 장치를 고르지 않았습니다")
        with self.assertRaises(dsp.Bad):
            self.m.set(on=True)

    def test_persisted_and_broken_file(self):
        self.m.set(on=True, chain=CHAIN)
        again = dsp.DSP(StubEngine(), self.dir / "data" / "dsp.json", lambda: "dev-a")
        self.assertTrue(again.state()["on"])
        self.assertEqual(again.state()["chain"], dsp.normalize(CHAIN))
        (self.dir / "data" / "dsp.json").write_text("{깨짐", encoding="utf-8")
        broken = dsp.DSP(StubEngine(), self.dir / "data" / "dsp.json", lambda: "dev-a")
        self.assertFalse(broken.state()["on"])
        self.assertEqual(len(list((self.dir / "data").glob("dsp.broken-*.json"))), 1)

    def test_sync_after_engine_restart(self):
        self.m.set(on=True, chain=CHAIN)
        n = len(self.eng.sets)
        self.m.sync(self.eng.status())                      # 같은 엔진: 보내지 않는다
        self.assertEqual(len(self.eng.sets), n)
        self.eng.restart()                                  # 새 엔진(처리 없음) → 다시 보낸다
        self.m.sync(self.eng.status())
        self.assertEqual(len(self.eng.sets), n + 1)
        self.assertEqual(self.eng.settings, dsp.to_engine(dsp.normalize(CHAIN)))
        self.m.sync(self.eng.status())
        self.assertEqual(len(self.eng.sets), n + 1)

    def test_sync_adopted_engine_with_same_chain_sends_nothing(self):
        """서버만 다시 켰다: 엔진은 이미 같은 처리를 갖고 있다 → 보내지 않는다(딸깍 소리 없게)."""
        self.m.set(on=True, chain=CHAIN)
        fresh = dsp.DSP(self.eng, self.dir / "data" / "dsp.json", lambda: "dev-a")
        n = len(self.eng.sets)
        fresh.sync(self.eng.status())
        self.assertEqual(len(self.eng.sets), n)

    def test_engine_down_then_sync(self):
        self.eng.down = True
        note = self.m.set(on=True, chain=CHAIN)
        self.assertIn("엔진이 다시 뜨면", note)
        self.eng.down = False
        self.eng.restart()
        self.m.sync(self.eng.status())
        self.assertEqual(self.eng.settings, dsp.to_engine(dsp.normalize(CHAIN)))

    def test_engine_refusal_is_reported(self):
        self.eng.refuse = True
        with self.assertRaises(dsp.Bad):
            self.m.set(on=True, chain=CHAIN)
        self.assertIn("받지 않았습니다", self.m.view()["error"])

    def test_clear_clips_resends_same_chain(self):
        self.m.set(on=True, chain=CHAIN)
        n = len(self.eng.sets)
        self.m.clear_clips()
        self.assertEqual(self.eng.sets[n:], [self.eng.sets[n - 1]])

    def test_same_effect_is_not_resent(self):
        """엔진이 이미 같은 처리를 갖고 있으면 dsp_set 을 다시 보내지 않는다(딸깍 소리를 줄인다)."""
        self.m.set(on=False, chain=CHAIN)                  # 꺼짐: 빈 체인을 한 번
        n = len(self.eng.sets)
        self.m.set(chain={**CHAIN, "headroom": {"enabled": True, "db": -6}})    # 꺼진 채 값만 고침
        self.assertEqual(len(self.eng.sets), n, "꺼진 동안 고친 값은 엔진에 보낼 것이 바뀌지 않는다")
        self.m.set(on=True)
        self.assertEqual(len(self.eng.sets), n + 1)
        self.m.set(chain=self.m.state()["chain"])             # 같은 값을 또 저장
        self.assertEqual(len(self.eng.sets), n + 1)
        self.eng.restart()                                     # 엔진이 새로 떴으면 같은 값이라도 보낸다
        self.m.sync(self.eng.status())
        self.assertEqual(len(self.eng.sets), n + 2)

    def test_response_preview_and_suggestion(self):
        self.m.set(on=True, chain={"eq": {"enabled": False, "bands": [BAND]}})
        r = self.m.response({"eq": {"enabled": False, "bands": [BAND]}, "crossfeed": {"enabled": True}}, points=50)
        sent = self.eng.response_args["dsp"]
        self.assertTrue(sent["eq"]["enabled"], "그래프는 꺼진 블록의 모양도 보인다")
        self.assertFalse(sent["crossfeed"]["enabled"])
        self.assertEqual(self.eng.response_args["points"], 50)
        self.assertEqual((r["suggested_headroom_db"], r["max_eq_gain_db"]), (-3.5, 3.04))
        with self.assertRaises(dsp.Bad):
            self.m.response({"eq": {"bands": [{"freq_hz": 5}]}})

    def test_export_import_roundtrip(self):
        self.m.set(on=True, chain=CHAIN)
        self.m.preset("save", "A")
        out = json.dumps(self.m.export(), ensure_ascii=False)
        self.uid = "dev-b"
        r = self.m.import_any(out)
        self.assertEqual(r["presets_added"], ["A"])
        self.assertEqual(self.m.state()["chain"], dsp.normalize(CHAIN))
        self.assertFalse(self.m.state()["on"], "가져오기는 큰 스위치를 건드리지 않는다")
        r = self.m.import_any(out)
        self.assertEqual(r["presets_added"], ["A 2"])

    def test_import_text_as_preset(self):
        r = self.m.import_any("Preamp: -4 dB\nFilter 1: ON PK Fc 200 Hz Gain -2 dB Q 1\nFilter 2: ON XX Fc 1 Hz\n", name="헤드폰 보정")
        self.assertEqual((r["read"], r["skipped"], r["preset"]), (1, 1, "헤드폰 보정"))
        v = self.m.view()
        self.assertEqual((v["preset"], v["chain"]["headroom"]["db"]), ("헤드폰 보정", -4.0))
        with self.assertRaises(dsp.Bad):
            self.m.import_any("아무 내용\n없음")
        with self.assertRaises(dsp.Bad):
            self.m.import_any("{깨진 json")


if __name__ == "__main__":
    unittest.main()
