"""settings(설정 표): 여는 범위·비밀번호 규칙, AI 연결 칸, 비밀값을 내보내지 않음, 음원 폴더 확인·바로 가기(0.5.8).

임시 설정 자리(M1975_HOME)·파일 비밀값 보관소·임시 DB 만 쓴다. 밖으로 나가는 요청은 막는다.
"""
import json
import os
import unittest
from pathlib import Path
from unittest import mock

import _util
from app import config, settings


class SettingsBase(unittest.TestCase):
    config_obj: dict | None = None

    def setUp(self):
        self.home = _util.tmpdir(self)
        ctx = _util.use_home(self.home)
        ctx.__enter__()
        self.addCleanup(ctx.__exit__, None, None, None)
        if self.config_obj is not None:
            (self.home / "config.json").write_text(json.dumps(self.config_obj, ensure_ascii=False), encoding="utf-8")
        self.cfg = config.load()
        _util.fresh_db(self.home / "data" / "library.db")
        net = _util.block_network()
        self.blocked = net.__enter__()
        self.addCleanup(net.__exit__, None, None, None)

    def tearDown(self):
        self.assertEqual(self.blocked, [], "밖으로 나가려던 요청이 있었습니다")

    def put(self, values: dict, ctx: dict | None = None):
        return settings.write(self.cfg, values, {}, ctx or {"local": True, "who": "127.0.0.1"})


class OpenRange(SettingsBase):
    """새 설치: 이 맥에서만. 집 안에 새로 열려면 비밀번호가 있어야 한다."""

    def test_new_install_reads_local_only(self):
        r = settings.read(self.cfg, {"local": True})
        self.assertFalse(r["access"]["lan"])
        f = next(f for t in r["tabs"] for f in t["fields"] if f["key"] == "listen_host")
        self.assertEqual(f["value"], "127.0.0.1")
        self.assertEqual([o["value"] for o in f["options"]], ["127.0.0.1", "0.0.0.0"])
        self.assertEqual(f["apply"], "restart")

    def test_lan_without_password_is_refused(self):
        code, r = self.put({"listen_host": "0.0.0.0"})
        self.assertEqual(code, 400)
        self.assertIn("listen_host", r["errors"])
        self.assertIn("비밀번호", r["errors"]["listen_host"])
        self.assertEqual(config.saved()["listen_host"], "127.0.0.1", "아무것도 저장하지 않아야 합니다")

    def test_lan_with_password_in_the_same_save(self):
        code, r = self.put({"listen_host": "0.0.0.0", "access_password": "abcd1234"})
        self.assertEqual(code, 200, r)
        self.assertEqual(r["session"], "issue")
        self.assertIn("listen_host", r["restart_needed"])
        self.assertEqual(config.saved()["listen_host"], "0.0.0.0")
        self.assertTrue(self.cfg.access_password)
        self.assertNotEqual(self.cfg.access_password, "abcd1234", "비밀번호는 해시로만 둔다")

    def test_lan_when_password_already_set(self):
        self.assertEqual(self.put({"access_password": "abcd1234"})[0], 200)
        code, r = self.put({"listen_host": "0.0.0.0"})
        self.assertEqual(code, 200, r)

    def test_back_to_local_is_always_allowed(self):
        self.assertEqual(self.put({"listen_host": "127.0.0.1"})[0], 200)

    def test_unknown_host_is_refused(self):
        code, r = self.put({"listen_host": "10.0.0.5"})
        self.assertEqual(code, 400)
        self.assertIn("listen_host", r["errors"])

    def test_port_is_still_not_editable(self):
        code, r = self.put({"listen_port": 2000})
        self.assertEqual(code, 400)
        self.assertIn("listen_port", r["errors"])


class OpenRangeExistingInstall(SettingsBase):
    """예전 판부터 쓰던 설치(집 안에 열림·비밀번호 없음): 막지 않는다. 다만 비밀번호를 지우면 알린다."""
    config_obj = {"listen_port": 19000, "library_root": "/음원", "use_ai": True}

    def test_old_install_is_open_and_saving_it_again_is_not_refused(self):
        self.assertEqual(self.cfg.listen_host, "0.0.0.0")
        self.assertTrue(settings.open_to_lan(self.cfg))
        code, r = self.put({"listen_host": "0.0.0.0", "user_name": "민지"})
        self.assertEqual(code, 200, r)
        self.assertNotIn("warnings", r)

    def test_removing_the_password_while_open_warns(self):
        self.assertEqual(self.put({"access_password": "abcd1234"})[0], 200)
        code, r = self.put({"access_password": ""})
        self.assertEqual(code, 200, r)
        self.assertEqual(r["session"], "clear")
        self.assertEqual(len(r["warnings"]), 1)
        self.assertIn("누구나", r["warnings"][0])


class AIFields(SettingsBase):
    def fields(self) -> dict:
        r = settings.read(self.cfg, {"local": True})
        return {f["key"]: f for t in r["tabs"] for f in t["fields"]}

    def test_backend_choices_and_new_install_value(self):
        f = self.fields()["ai_backend"]
        self.assertEqual(f["value"], "")
        self.assertEqual([o["value"] for o in f["options"]],
                         ["", "claude_api", "claude_code", "openai_api", "codex", "gemini_api"])
        self.assertIn("Gemini 는 API 키로만", f["help"])
        notes = {o["value"]: o["help"] for o in f["options"]}
        self.assertIn("허용되는지 분명하지 않습니다", notes["claude_code"])
        self.assertIn("API 키를 권합니다", notes["codex"])

    def test_old_name_api_is_accepted(self):
        code, r = self.put({"ai_backend": "api"})
        self.assertEqual(code, 200, r)
        self.assertEqual(config.saved()["ai_backend"], "claude_api")
        self.assertEqual(self.cfg.ai_backend, "claude_api")          # 바로 적용

    def test_unknown_backend_is_refused(self):
        code, r = self.put({"ai_backend": "gemini_cli"})
        self.assertEqual(code, 400)
        self.assertIn("ai_backend", r["errors"])

    def test_model_names(self):
        self.assertEqual(self.put({"openai_model": "gpt-6.2-sol", "gemini_model": "models/gemini-3.8-flash",
                                   "codex_model": "", "claude_model": "claude-sonnet-5-5"})[0], 200)
        for bad in ("gpt 6", "x;rm", "../a", "모델"):
            code, r = self.put({"openai_model": bad})
            self.assertEqual(code, 400, bad)
            self.assertIn("openai_model", r["errors"])

    def test_placeholders_and_when(self):
        f = self.fields()
        self.assertEqual(f["openai_model"]["placeholder"], "예: gpt-6.2-sol")
        self.assertEqual(f["gemini_model"]["placeholder"], "예: gemini-3.8-flash")
        self.assertEqual(f["openai_model"]["when"], {"key": "ai_backend", "values": ["openai_api"]})
        self.assertEqual(f["gemini_api_key"]["when"], {"key": "ai_backend", "values": ["gemini_api"]})
        self.assertEqual(f["anthropic_api_key"]["when"], {"key": "ai_backend", "values": ["claude_api"]})
        self.assertNotIn("when", f["ai_backend"])
        self.assertIn("자주 바뀝니다", f["openai_model"]["help"])

    def test_keys_are_stored_but_never_read_back(self):
        keys = {"openai_api_key": "sk-proj-AAAAAAAAAAAAAAAAAAAA", "gemini_api_key": "AIzaBBBBBBBBBBBBBBBBBBBBBBB",
                "anthropic_api_key": "sk-ant-CCCCCCCCCCCCCCCCCCCC"}
        code, r = self.put(keys)
        self.assertEqual(code, 200, r)
        for k, v in keys.items():
            self.assertEqual(getattr(self.cfg, k), v)
        out = json.dumps(settings.read(self.cfg, {"local": True}), ensure_ascii=False)
        for v in keys.values():
            self.assertNotIn(v, out)
        f = self.fields()
        for k in keys:
            self.assertEqual(f[k]["value"], {"set": True})
        on_disk = (self.home / "config.json").read_text(encoding="utf-8")
        for v in keys.values():
            self.assertNotIn(v, on_disk)

    def test_check_tab_exists_before_about(self):
        ids = [t["id"] for t in settings.read(self.cfg, {"local": True})["tabs"]]
        self.assertEqual(ids[-2:], ["check", "about"])


class LibraryCheck(unittest.TestCase):
    def setUp(self):
        self.root = _util.tmpdir(self)

    def touch(self, rel: str) -> None:
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"")

    def test_empty_and_relative(self):
        self.assertEqual(settings.library_check("")[0], 400)
        self.assertEqual(settings.library_check("Music/a")[0], 400)

    def test_missing_and_file(self):
        code, r = settings.library_check(str(self.root / "없음"))
        self.assertEqual(code, 200)
        self.assertFalse(r["ok"])
        self.assertFalse(r["exists"])
        self.touch("a.flac")
        code, r = settings.library_check(str(self.root / "a.flac"))
        self.assertFalse(r["ok"])
        self.assertIn("폴더가 아닙니다", r["why"])

    def test_missing_disk_hint(self):
        code, r = settings.library_check("/Volumes/없는 디스크 75시험/MUSIC")
        self.assertFalse(r["ok"])
        self.assertIn("외장 디스크", r["why"])

    def test_counts_audio_only_and_skips_hidden_and_underscore(self):
        for rel in ("Jazz/A/Album/01.flac", "Jazz/A/Album/02.FLAC", "Jazz/A/Album/cover.jpg", "Rock/B/x.m4a",
                    ".hidden/z.flac", "_sync/y.flac", "Jazz/A/.cache/w.flac"):
            self.touch(rel)
        code, r = settings.library_check(str(self.root))
        self.assertEqual(code, 200)
        self.assertTrue(r["ok"], r)
        self.assertEqual((r["audio"], r["more"], r["readable"]), (3, False, True))
        self.assertEqual(r["display"], str(self.root))

    def test_tilde_is_expanded(self):
        with mock.patch.dict(os.environ, {"HOME": str(self.root)}):
            self.touch("Music/a.flac")
            code, r = settings.library_check("~/Music")
        self.assertTrue(r["ok"])
        self.assertEqual(r["path"], str(self.root / "Music"))

    def test_no_audio(self):
        self.touch("docs/readme.txt")
        code, r = settings.library_check(str(self.root))
        self.assertFalse(r["ok"])
        self.assertIn("음원 파일을 찾지 못했습니다", r["why"])

    def test_count_is_capped(self):
        for i in range(6):
            self.touch(f"A/{i}.wav")
        with mock.patch.object(settings, "COUNT_MAX", 3):
            code, r = settings.library_check(str(self.root))
        self.assertTrue(r["ok"])
        self.assertTrue(r["more"])
        self.assertGreaterEqual(r["audio"], 3)

    def test_unreadable_subfolder_and_root(self):
        self.touch("ok/a.flac")
        self.touch("locked/b.flac")
        locked = self.root / "locked"
        os.chmod(locked, 0)
        self.addCleanup(os.chmod, locked, 0o755)
        code, r = settings.library_check(str(self.root))
        self.assertTrue(r["ok"])
        self.assertEqual((r["audio"], r["denied"]), (1, 1))
        self.assertIn("읽을 수 없습니다", r["note"])
        self.assertEqual(r["fix"], settings.PERMISSION_FIX)
        code, r = settings.library_check(str(locked))
        self.assertFalse(r["ok"])
        self.assertIn("권한 없음", r["why"])
        self.assertEqual(r["fix"], settings.PERMISSION_FIX)


class DirRoots(unittest.TestCase):
    def test_home_music_disks_and_volumes(self):
        tmp = _util.tmpdir(self)
        home, vols = tmp / "home", tmp / "Volumes"
        (home / "Music").mkdir(parents=True)
        for d in ("Zeta", "alpha", ".hidden"):
            (vols / d).mkdir(parents=True)
        os.symlink("/", vols / "Macintosh HD")              # 시동 디스크로 가는 바로가기는 뺀다
        (vols / "file.txt").write_text("x")
        with mock.patch.object(Path, "home", return_value=home), mock.patch.object(settings, "VOLUMES", str(vols)):
            roots = settings.dir_roots()
        self.assertEqual([r["name"] for r in roots], ["홈 폴더", "음악", "alpha", "Zeta", "외장 디스크·공유 폴더"])
        self.assertEqual(roots[0]["path"], str(home))
        self.assertEqual(roots[2]["path"], str(vols / "alpha"))
        self.assertTrue(roots[2]["disk"])
        self.assertEqual(roots[-1]["path"], str(vols))

    def test_without_music_folder_and_volumes(self):
        tmp = _util.tmpdir(self)
        with mock.patch.object(Path, "home", return_value=tmp), mock.patch.object(settings, "VOLUMES", str(tmp / "없음")):
            roots = settings.dir_roots()
        self.assertEqual([r["name"] for r in roots], ["홈 폴더", "외장 디스크·공유 폴더"])


if __name__ == "__main__":
    unittest.main()
