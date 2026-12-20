"""설정 › 점검(app/checkup.py, 0.5.8): 항목 12개가 ✓·✗·– 와 고치는 법을 내는가. 읽기만 하는가.

입력(엔진·장치·macOS 판·프로그램 목록·AI 상태·음원 폴더 확인)은 모두 가짜로 넣는다. 밖으로 요청을 보내지 않는다.
"""
import json
import unittest
from unittest import mock

import _util
from app import checkup, config, scanner


def devices(*uids):
    return lambda: {"ok": True, "devices": [{"uid": u, "name": f"장치 {u}"} for u in uids]}


GOOD_ENGINE = {"built": True, "connected": True, "fake": False, "version": "0.4.0"}


class Checkup(unittest.TestCase):
    def setUp(self):
        self.home = _util.tmpdir(self)
        ctx = _util.use_home(self.home)
        ctx.__enter__()
        self.addCleanup(ctx.__exit__, None, None, None)
        self.cfg = config.load()
        checkup.clear_cache()
        self.addCleanup(checkup.clear_cache)
        net = _util.block_network()
        self.blocked = net.__enter__()
        self.addCleanup(net.__exit__, None, None, None)
        p = mock.patch.object(checkup.media, "ffmpeg_path", return_value="/fake/ffmpeg")
        p.start()
        self.addCleanup(p.stop)
        p = mock.patch.object(scanner, "STATE", scanner.ScanState())       # 훑지 않은 상태
        p.start()
        self.addCleanup(p.stop)
        self.ai_calls = 0

    def tearDown(self):
        self.assertEqual(self.blocked, [])

    def ai(self, **r):
        def f():
            self.ai_calls += 1
            return r
        return f

    def run_check(self, **kw):
        args = dict(engine=GOOD_ENGINE, devices=devices("dac-1"), tracks=0, apple_ready=True,
                    ai=self.ai(backend="", ready=False), procs=lambda: ["launchd", "Finder"], mac=lambda: "15.4",
                    check=lambda p: (200, {"ok": True, "display": p, "audio": 120, "more": False}))
        args |= kw
        out = checkup.run(self.cfg, **args)
        return out, {x["id"]: x for x in out["items"]}

    def test_shape_and_new_install(self):
        out, it = self.run_check()
        self.assertEqual([x["n"] for x in out["items"]], [1, 2, 3, 4, 5, 6, 7, 8, 8, 8, 9, 10, 11, 12])
        self.assertEqual(list(it), ["macos", "engine", "device", "library", "scan", "ffmpeg", "applemusic", "musicbrainz",
                                    "discogs", "ai", "access", "backup", "switcher", "musicprefs"])
        for x in out["items"]:
            self.assertIn(x["status"], ("ok", "bad", "skip", "manual"))
            if x["status"] == "bad":
                self.assertTrue(x["fix"], f"✗ 항목에는 고치는 법이 있어야 합니다: {x['id']}")
        self.assertEqual(sum(out["count"].values()), len(out["items"]))
        # 새 설치: 장치·음원 폴더를 정하지 않았다. 이 맥에서만 열림. AI 연결은 고르지 않음
        self.assertEqual(it["device"]["status"], "bad")
        self.assertEqual(it["library"]["status"], "bad")
        self.assertIn("폴더 고르기", it["library"]["fix"])
        self.assertEqual(it["access"]["status"], "ok")
        self.assertIn("이 맥에서만", it["access"]["value"])
        self.assertEqual(it["ai"]["status"], "skip")
        self.assertEqual(it["musicprefs"]["status"], "manual")
        self.assertIn("무손실", it["musicprefs"]["fix"])

    def test_macos_versions(self):
        self.assertEqual(self.run_check(mac=lambda: "26.1")[1]["macos"]["status"], "ok")
        bad = self.run_check(mac=lambda: "14.6")[1]["macos"]
        self.assertEqual(bad["status"], "bad")
        self.assertIn("15 이상", bad["fix"])
        self.assertEqual(self.run_check(mac=lambda: "")[1]["macos"]["status"], "bad")

    def test_engine(self):
        self.assertEqual(self.run_check()[1]["engine"]["status"], "ok")
        x = self.run_check(engine={"built": False})[1]["engine"]
        self.assertEqual(x["status"], "bad")
        self.assertIn("xcode-select --install", x["fix"])
        self.assertEqual(self.run_check(engine={"built": True, "connected": False})[1]["engine"]["status"], "bad")
        self.assertIn("가짜", self.run_check(engine={"fake": True})[1]["engine"]["value"])

    def test_device_and_library_when_set(self):
        self.cfg.output_device, self.cfg.output_device_name, self.cfg.library_root = "dac-1", "DAC", "/음원"
        out, it = self.run_check(tracks=1234)
        self.assertEqual(it["device"]["status"], "ok")
        self.assertEqual(it["library"]["status"], "ok")
        self.assertIn("음원 파일 120개", it["library"]["value"])
        self.assertEqual(it["scan"]["status"], "ok")
        self.assertIn("1,234", it["scan"]["value"])
        x = self.run_check(devices=devices("other"))[1]["device"]
        self.assertEqual(x["status"], "bad")
        self.assertIn("연결돼 있지 않음", x["value"])
        x = self.run_check(devices=lambda: {"ok": False, "detail": "엔진에 묻지 못함"})[1]["device"]
        self.assertEqual((x["status"], x["fix"]), ("bad", "엔진에 묻지 못함"))

    def test_library_problem_carries_fix_and_is_cached(self):
        self.cfg.library_root = "/Volumes/D/MUSIC"
        n = []

        def check(p):
            n.append(p)
            return 200, {"ok": False, "display": p, "why": "이 폴더를 읽을 수 없습니다(권한 없음)", "fix": "허락하세요"}
        it = self.run_check(check=check)[1]
        self.assertEqual(it["library"]["status"], "bad")
        self.assertEqual(it["library"]["fix"], "허락하세요")
        self.assertEqual(it["scan"]["status"], "bad")
        self.assertIn("읽기 시작", it["scan"]["fix"])
        self.run_check(check=check)
        self.assertEqual(len(n), 1, "음원 폴더 세기는 잠깐 담아 둔다")
        checkup.clear_cache()
        self.run_check(check=check)
        self.assertEqual(len(n), 2)

    def test_ffmpeg(self):
        with mock.patch.object(checkup.media, "ffmpeg_path", return_value=None):
            self.assertEqual(self.run_check()[1]["ffmpeg"]["status"], "bad")
            self.cfg.show_spectrum = False
            self.assertEqual(self.run_check()[1]["ffmpeg"]["status"], "skip")

    def test_apple_music(self):
        self.cfg.use_apple_music = True
        x = self.run_check()[1]["applemusic"]
        self.assertEqual(x["status"], "ok")
        self.assertIn("자동화", x["fix"])
        self.assertEqual(self.run_check(apple_ready=False)[1]["applemusic"]["status"], "bad")
        self.cfg.use_apple_music = False
        it = self.run_check()[1]
        self.assertEqual((it["applemusic"]["status"], it["musicprefs"]["status"]), ("skip", "skip"))

    def test_services(self):
        self.cfg.use_discogs, self.cfg.discogs_token = True, ""
        it = self.run_check()[1]
        self.assertEqual(it["discogs"]["status"], "bad")
        self.assertEqual(it["musicbrainz"]["status"], "ok")
        self.assertIn("연락처", it["musicbrainz"]["fix"])
        self.cfg.use_discogs = False
        self.assertEqual(self.run_check()[1]["discogs"]["status"], "skip")

    def test_ai_per_chosen_path(self):
        x = self.run_check(ai=self.ai(backend="openai_api", name="ChatGPT — OpenAI API 키", ready=False,
                                      why="모델 이름을 넣으세요 — 설정 › 서비스 «OpenAI 모델»", need_model=True))[1]["ai"]
        self.assertEqual(x["status"], "bad")
        self.assertIn("모델 이름을 넣으세요", x["fix"])
        x = self.run_check(ai=self.ai(backend="gemini_api", name="Gemini — Google AI Studio API 키", ready=True,
                                      model="gemini-x", via="Gemini API"))[1]["ai"]
        self.assertEqual(x["status"], "ok")
        self.assertIn("gemini-x", x["value"])
        self.assertIn("연결 시험", x["fix"])
        self.cfg.use_ai = False
        before = self.ai_calls
        self.assertEqual(self.run_check()[1]["ai"]["status"], "skip")
        self.assertEqual(self.ai_calls, before, "AI 해설을 꺼 두었으면 AI 연결 상태도 묻지 않는다")

    def test_access(self):
        self.cfg.listen_host = "0.0.0.0"
        x = self.run_check()[1]["access"]
        self.assertEqual(x["status"], "bad")
        self.assertIn("비밀번호 없음", x["value"])
        self.assertIn("설정 › 보안", x["fix"])
        self.cfg.access_password = "해시"
        self.assertEqual(self.run_check()[1]["access"]["status"], "ok")
        # 저장한 값과 지금 값이 다르면 «다시 켜야 적용»을 붙인다
        config.save({"listen_host": "127.0.0.1"})
        self.assertIn("다시 켜야", self.run_check()[1]["access"]["value"])

    def test_backup(self):
        self.cfg.backup_auto = False
        self.assertEqual(self.run_check()[1]["backup"]["status"], "bad")
        self.cfg.backup_auto = True
        self.assertEqual(self.run_check()[1]["backup"]["status"], "ok")

    def test_rate_switchers(self):
        x = self.run_check(procs=lambda: ["Finder", "LosslessSwitcher"])[1]["switcher"]
        self.assertEqual(x["status"], "bad")
        self.assertIn("LosslessSwitcher", x["value"])
        checkup.clear_cache()
        self.assertEqual(self.run_check(procs=lambda: None)[1]["switcher"]["status"], "skip")
        checkup.clear_cache()
        self.assertEqual(self.run_check(procs=lambda: ["Finder"])[1]["switcher"]["status"], "ok")

    def test_process_names_reads_ps_only(self):
        calls = []

        def run(cmd, **kw):
            calls.append(cmd)
            import subprocess
            return subprocess.CompletedProcess(cmd, 0, "/sbin/launchd\n/Applications/LosslessSwitcher.app/Contents/MacOS/LosslessSwitcher\n", "")
        with mock.patch.object(checkup.subprocess, "run", run):
            self.assertEqual(checkup.process_names(), ["launchd", "LosslessSwitcher"])
        self.assertEqual(calls, [["/bin/ps", "-axo", "comm="]])

    def test_nothing_changes(self):
        before = (self.home / "config.json").read_text(encoding="utf-8")
        self.run_check()
        self.assertEqual((self.home / "config.json").read_text(encoding="utf-8"), before)
        json.dumps(self.run_check()[0], ensure_ascii=False)      # 화면에 그대로 보낼 수 있는 꼴


if __name__ == "__main__":
    unittest.main()
