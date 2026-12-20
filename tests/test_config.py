"""config: config.json 이 깨져도 켜지는가. 임시 설정 자리(M1975_HOME)와 파일 비밀값 보관소만 쓴다."""
import json
import unittest

import _util
from app import config


class ConfigRecovery(unittest.TestCase):
    def setUp(self):
        self.home = _util.tmpdir(self)
        ctx = _util.use_home(self.home)
        ctx.__enter__()
        self.addCleanup(ctx.__exit__, None, None, None)
        self.cfg_path = self.home / "config.json"
        self.last = self.home / config.LAST_GOOD_NAME

    def write(self, text: str) -> None:
        self.cfg_path.write_text(text, encoding="utf-8")

    def broken_copies(self):
        return sorted(self.home.glob("config.broken-*.json"))

    def test_good_file_keeps_values_and_leaves_last_good(self):
        self.write(json.dumps({"library_root": "/음원", "listen_port": 19999, "use_ai": False}))
        cfg = config.load()
        self.assertEqual((cfg.library_root, cfg.listen_port, cfg.use_ai), ("/음원", 19999, False))
        self.assertIsNone(config.problem())
        self.assertEqual(self.broken_copies(), [])
        lg = json.loads(self.last.read_text(encoding="utf-8"))
        self.assertEqual(lg["library_root"], "/음원")
        self.assertEqual(lg["listen_port"], 19999)
        self.assertIn("secrets_in", lg)
        for k in config.SECRET_KEYS:
            self.assertNotIn(k, lg, f"사본에 비밀값 {k} 가 들어갔습니다")

    def test_no_file_first_run(self):
        cfg = config.load()
        self.assertEqual(cfg.listen_port, 1975)
        # 75 는 빈 상태에서 시작한다: 음원 폴더·출력 장치·서비스 열쇠 모두 비어 있다
        self.assertEqual((cfg.library_root, cfg.output_device, cfg.output_device_name, cfg.discogs_token), ("", "", "", ""))
        self.assertEqual(config.HOME, self.home)
        self.assertIsNone(config.problem())
        self.assertTrue(self.cfg_path.exists())
        self.assertTrue(self.last.exists())

    def test_broken_json_uses_last_good(self):
        self.write(json.dumps({"library_root": "/좋은", "output_device": "dev-1"}))
        config.load()                                    # 잘 읽혀 사본이 남는다
        broken = '{"library_root": "/좋은", "output_device": "dev-1",,}'
        self.write(broken)
        cfg = config.load()
        self.assertEqual((cfg.library_root, cfg.output_device), ("/좋은", "dev-1"))
        copies = self.broken_copies()
        self.assertEqual(len(copies), 1)
        self.assertEqual(copies[0].read_text(encoding="utf-8"), broken, "깨진 파일을 그대로 남겨야 합니다")
        p = config.problem()
        self.assertIsNotNone(p)
        self.assertIn("마지막으로 잘 읽힌 설정", p)
        self.assertIn(copies[0].name, p)
        # config.json 은 다시 읽히는 파일로 바뀌어 다음에는 조용히 켜진다
        self.assertEqual(json.loads(self.cfg_path.read_text(encoding="utf-8"))["library_root"], "/좋은")
        config.load()
        self.assertIsNone(config.problem())
        self.assertEqual(len(self.broken_copies()), 1)

    def test_broken_json_without_last_good_uses_defaults(self):
        self.write('{"library_root": "/음원", "secrets_in": "file", ')
        cfg = config.load()
        self.assertEqual((cfg.library_root, cfg.listen_port, cfg.output_device), ("", 1975, ""))
        p = config.problem()
        self.assertIn("기본값", p)
        self.assertEqual(len(self.broken_copies()), 1)
        # 깨진 글에서 비밀값 자리 표시만은 건졌다
        self.assertEqual(json.loads(self.cfg_path.read_text(encoding="utf-8"))["secrets_in"], "file")

    def test_not_an_object(self):
        self.write("[1, 2, 3]")
        cfg = config.load()
        self.assertEqual(cfg.listen_port, 1975)
        self.assertIn("기본값", config.problem())

    def test_not_utf8(self):
        self.cfg_path.write_bytes(b'{"user_name": "\xff\xfe"}')
        config.load()
        self.assertIn("UTF-8", config.problem())

    def test_broken_last_good_too(self):
        self.write("{")
        self.last.write_text("{also broken", encoding="utf-8")
        cfg = config.load()
        self.assertEqual(cfg.listen_port, 1975)
        self.assertIn("사본도 읽지 못했습니다", config.problem())

    def test_wrong_types_only_that_field_defaults(self):
        orig = {"listen_port": 70000, "output_device": 5, "use_ai": "yes",
                "library_root": "/음원", "user_name": "민지", "show_spectrum": False}
        self.write(json.dumps(orig, ensure_ascii=False))
        cfg = config.load()
        self.assertEqual(cfg.listen_port, 1975)
        self.assertEqual(cfg.output_device, "")      # 꼴이 틀린 값
        self.assertIs(cfg.use_ai, True)
        self.assertEqual((cfg.library_root, cfg.user_name, cfg.show_spectrum), ("/음원", "민지", False))
        p = config.problem()
        for k in ("listen_port", "output_device", "use_ai"):
            self.assertIn(k, p)
        self.assertNotIn("library_root", p)
        copies = self.broken_copies()
        self.assertEqual(len(copies), 1)
        self.assertEqual(json.loads(copies[0].read_text(encoding="utf-8")), orig, "원래 값을 남겨야 합니다")

    def test_bool_is_not_int(self):
        self.write(json.dumps({"listen_port": True, "backup_keep": 3}))
        cfg = config.load()
        self.assertEqual(cfg.listen_port, 1975)
        self.assertEqual(cfg.backup_keep, 3)

    def test_save_refreshes_last_good_without_secrets(self):
        self.write(json.dumps({"library_root": "/a", "discogs_token": "tok123"}))
        cfg = config.load()
        self.assertEqual(cfg.discogs_token, "tok123")    # 예전 판처럼 config.json 에 든 비밀값은 보관소로 옮겨 쓴다
        config.save({"library_root": "/b"})
        lg = json.loads(self.last.read_text(encoding="utf-8"))
        self.assertEqual(lg["library_root"], "/b")
        self.assertNotIn("discogs_token", lg)
        self.assertNotIn("discogs_token", json.loads(self.cfg_path.read_text(encoding="utf-8")))
        # 깨진 뒤에도 비밀값은 보관소(여기서는 secrets.json)에서 그대로 온다
        self.write("not json")
        cfg2 = config.load()
        self.assertEqual(cfg2.library_root, "/b")
        self.assertEqual(cfg2.discogs_token, "tok123")

    def test_unknown_keys_are_ignored(self):
        """모르는 항목(다른 프로그램의 설정 등: 외부 재생기·방송·가상 기기 값)이 섞여 있어도 조용히 버린다.
        아는 항목(use_apple_music 등)은 그대로 읽는다."""
        self.write(json.dumps({"listen_port": 19000, "hqp_host": "127.0.0.1", "hqp_port": 4321, "radios": [],
                               "am_device": "BlackHole 2ch", "hqp_audio_input": "audio:default/44100/2", "use_apple_music": False}))
        cfg = config.load()
        self.assertEqual(cfg.listen_port, 19000)
        for k in ("hqp_host", "hqp_port", "radios", "am_device", "hqp_audio_input"):
            self.assertFalse(hasattr(cfg, k), k)
        self.assertFalse(cfg.use_apple_music)
        self.assertIsNone(config.problem())

    def test_apple_music_defaults(self):
        self.write(json.dumps({"listen_port": 19000}))
        cfg = config.load()
        self.assertTrue(cfg.use_apple_music and cfg.am_match_rate and cfg.am_restart_on_rate and cfg.am_restore_default)
        self.assertEqual(cfg.am_rate_settle, 4)

    def test_settle_out_of_range_falls_back(self):
        self.write(json.dumps({"am_rate_settle": 999}))
        cfg = config.load()
        self.assertEqual(cfg.am_rate_settle, 4)

    def test_unknown_keys_still_ignored(self):
        self.write(json.dumps({"listen_port": 19000, "no_such_setting": 1}))
        cfg = config.load()
        self.assertEqual(cfg.listen_port, 19000)
        self.assertIsNone(config.problem())


class NewAndExistingDefaults(unittest.TestCase):
    """0.5.8: 새 설치는 이 맥에서만 열고(127.0.0.1) AI 연결을 고르지 않은 채 시작한다.
    이미 쓰던 설정 파일에 그 항목이 없으면 예전 판의 값(0.0.0.0 · claude_code)으로 켠다 — 동작이 바뀌지 않는다."""

    def setUp(self):
        self.home = _util.tmpdir(self)
        ctx = _util.use_home(self.home)
        ctx.__enter__()
        self.addCleanup(ctx.__exit__, None, None, None)
        self.cfg_path = self.home / "config.json"

    def write(self, obj) -> None:
        self.cfg_path.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")

    def written(self) -> dict:
        return json.loads(self.cfg_path.read_text(encoding="utf-8"))

    def test_new_install(self):
        cfg = config.load()
        self.assertEqual((cfg.listen_host, cfg.ai_backend), ("127.0.0.1", ""))
        self.assertEqual((cfg.openai_model, cfg.gemini_model, cfg.codex_model, cfg.claude_model), ("", "", "", ""))
        self.assertEqual((self.written()["listen_host"], self.written()["ai_backend"]), ("127.0.0.1", ""))

    def test_existing_file_without_the_new_items_keeps_old_behaviour(self):
        # 예전 판이 남긴 꼴: listen_host·ai_backend 가 없다
        self.write({"listen_port": 19000, "library_root": "/음원", "library_layout": "genre_artist_album", "use_ai": True})
        cfg = config.load()
        self.assertEqual((cfg.listen_host, cfg.ai_backend), ("0.0.0.0", "claude_code"))
        self.assertIsNone(config.problem())
        # 다시 써 둔 파일에도 그 값이 적혀, 다음에 켜도 같다
        self.assertEqual((self.written()["listen_host"], self.written()["ai_backend"]), ("0.0.0.0", "claude_code"))
        cfg2 = config.load()
        self.assertEqual((cfg2.listen_host, cfg2.ai_backend), ("0.0.0.0", "claude_code"))

    def test_written_values_win_over_old_defaults(self):
        self.write({"listen_host": "127.0.0.1", "ai_backend": "gemini_api", "gemini_model": "gemini-x"})
        cfg = config.load()
        self.assertEqual((cfg.listen_host, cfg.ai_backend, cfg.gemini_model), ("127.0.0.1", "gemini_api", "gemini-x"))

    def test_old_name_api_means_claude_api(self):
        self.write({"ai_backend": "api"})
        self.assertEqual(config.load().ai_backend, "claude_api")
        self.assertEqual(self.written()["ai_backend"], "claude_api")

    def test_unknown_backend_falls_back_and_is_reported(self):
        self.write({"ai_backend": "gemini_cli"})
        cfg = config.load()
        self.assertEqual(cfg.ai_backend, "")
        self.assertIn("ai_backend", config.problem() or "")

    def test_unreadable_file_without_copy_is_treated_as_new(self):
        """파일도 사본도 못 읽으면 예전 판의 값(집 안에 열기)을 쓰지 않는다."""
        self.cfg_path.write_text("{broken", encoding="utf-8")
        cfg = config.load()
        self.assertEqual((cfg.listen_host, cfg.ai_backend), ("127.0.0.1", ""))

    def test_api_keys_never_land_in_config_json(self):
        self.write({"ai_backend": "openai_api", "openai_api_key": "sk-proj-abcdefghijklmnop0123",
                    "gemini_api_key": "AIzaSyTestTestTestTestTest0", "anthropic_api_key": "sk-ant-abcdefghijklmnop"})
        cfg = config.load()
        self.assertEqual(cfg.openai_api_key, "sk-proj-abcdefghijklmnop0123")      # 보관소(시험에서는 secrets.json)로 옮겨 쓴다
        text = self.cfg_path.read_text(encoding="utf-8") + (self.home / config.LAST_GOOD_NAME).read_text(encoding="utf-8")
        for v in ("sk-proj-abcdefghijklmnop0123", "AIzaSyTestTestTestTestTest0", "sk-ant-abcdefghijklmnop"):
            self.assertNotIn(v, text)
        self.assertNotIn("sk-proj", repr(cfg))


if __name__ == "__main__":
    unittest.main()
