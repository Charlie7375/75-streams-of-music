"""AI 해설 연결(story 의 디스패처, 0.5.8): 고른 길 하나로만 보내는가, 보내는 꼴이 맞는가, 키를 내보내지 않는가.

모두 가짜다. 진짜 AI 회사·Claude Code·Codex CLI 에는 아무것도 보내지 않는다:
urllib.request.urlopen 은 시험마다 가짜로 바꾸거나 막고(_util.block_network), subprocess.run 은 가짜로 바꾼다.
"""
import io
import json
import os
import subprocess
import sys
import types
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

import _util
from app import story

SYS = "시험 지침"
PROMPT = "시험 곡 자료"
OPENAI_KEY = "sk-proj-TESTKEY0123456789abcdef"
GEMINI_KEY = "AIzaTESTKEY0123456789abcdefgh"
ANTHROPIC_KEY = "sk-ant-TESTKEY0123456789abcdef"


class FakeHTTP:
    """urllib.request.urlopen 자리. 받은 요청을 적고 정해 둔 답(dict 또는 HTTPError)을 낸다."""

    def __init__(self, answer):
        self.answer = answer
        self.requests: list = []

    def __call__(self, req, timeout=None):
        self.requests.append(req)
        if isinstance(self.answer, Exception):
            raise self.answer
        return io.BytesIO(json.dumps(self.answer).encode("utf-8"))

    @property
    def body(self) -> dict:
        return json.loads(self.requests[-1].data.decode("utf-8"))

    def header(self, name: str) -> str | None:
        return self.requests[-1].get_header(name.capitalize())


def http_error(code: int, body: dict) -> urllib.error.HTTPError:
    return urllib.error.HTTPError("https://example.invalid", code, "error", {}, io.BytesIO(json.dumps(body).encode()))


class AIBase(unittest.TestCase):
    backend = ""

    def setUp(self):
        self.tmp = _util.tmpdir(self)
        _util.fresh_db(self.tmp / "library.db")
        self.cfg = types.SimpleNamespace(
            use_musicbrainz=False, use_lyrics=False, use_wikipedia=False, use_discogs=False, use_ai=True,
            use_apple_music=False, contact="", data_dir=self.tmp, discogs_token="", ai_backend=self.backend,
            anthropic_api_key="", openai_api_key="", gemini_api_key="",
            claude_model="", openai_model="", gemini_model="", codex_model="")
        old_cfg = story._CFG
        self.addCleanup(setattr, story, "_CFG", old_cfg)
        story.init(self.cfg)
        env = mock.patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        for k in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "OPENAI_API_KEY", "GEMINI_API_KEY", "CODEX_API_KEY"):
            os.environ.pop(k, None)
        for name in ("_cli_seen", "_codex_seen"):
            p = mock.patch.object(story, name, None)
            p.start()
            self.addCleanup(p.stop)
        net = _util.block_network()
        self.blocked = net.__enter__()
        self.addCleanup(net.__exit__, None, None, None)
        self.runs: list = []

        def no_run(cmd, *a, **kw):
            self.runs.append(cmd)
            raise AssertionError(f"시험: 바깥 프로그램을 부르면 안 됩니다({cmd[:3]})")
        p = mock.patch.object(story.subprocess, "run", no_run)
        p.start()
        self.addCleanup(p.stop)

    def tearDown(self):
        self.assertEqual(self.blocked, [], "막힌 요청이 있었습니다(가짜 답 없이 밖으로 나가려 함)")

    def http(self, answer) -> FakeHTTP:
        fake = FakeHTTP(answer)
        p = mock.patch("urllib.request.urlopen", fake)
        p.start()
        self.addCleanup(p.stop)
        return fake


class NoBackend(AIBase):
    def test_nothing_is_sent_and_the_reason_says_where_to_choose(self):
        with self.assertRaises(ValueError) as cm:
            story._ai_write(PROMPT, SYS)
        self.assertEqual(str(cm.exception), story.NO_BACKEND)
        self.assertIn("설정 › 서비스", story.NO_BACKEND)
        r = story.ai_ready()
        self.assertEqual((r["backend"], r["ready"], r["why"]), ("", False, story.NO_BACKEND))
        self.assertEqual(self.runs, [])

    def test_test_button_reports_it(self):
        with self.assertRaises(ValueError) as cm:
            story.test_backend()
        self.assertEqual(str(cm.exception), story.NO_BACKEND)


class Off(AIBase):
    backend = "openai_api"

    def test_ai_off_sends_nothing_on_any_path(self):
        self.cfg.use_ai = False
        self.cfg.openai_api_key, self.cfg.openai_model = OPENAI_KEY, "gpt-x"
        fake = self.http({"choices": [{"message": {"content": "x"}}]})
        for b in ("openai_api", "gemini_api", "codex", "claude_api", "claude_code"):
            self.cfg.ai_backend = b
            with mock.patch.object(story, "_cli_status", return_value={"logged_in": True}), \
                 mock.patch.object(story, "_codex_path", return_value="/fake/codex"):
                with self.assertRaises(story.ServiceOff, msg=b):
                    story._ai_write(PROMPT, SYS)
                with self.assertRaises(story.ServiceOff, msg=b):
                    story.test_backend()
        self.assertEqual(fake.requests, [])
        self.assertEqual(self.runs, [])
        self.assertTrue(story.ai_status()["off"])


class ClaudeCode(AIBase):
    """claude_code: 예전 판과 같은 길 — 구독 로그인이 있으면 Claude Code, 없으면 Anthropic API(환경변수·ant 로그인만)."""
    backend = "claude_code"

    def test_subscription_path(self):
        with mock.patch.object(story, "_cli_status", return_value={"logged_in": True, "method": "claude.ai"}), \
             mock.patch.object(story, "_write_cli", return_value=("글", "claude-sonnet-5-5", "구독")) as cli, \
             mock.patch.object(story, "_write_api", side_effect=AssertionError("API 로 가면 안 됨")):
            text, model, used, via = story._ai_write(PROMPT, SYS)
        self.assertEqual((text, via), ("글", "구독"))
        cli.assert_called_once_with(PROMPT, SYS)

    def test_api_fallback_uses_no_key_from_settings(self):
        self.cfg.anthropic_api_key = ANTHROPIC_KEY        # claude_code 길은 이 칸을 쓰지 않는다(예전 판과 같다)
        with mock.patch.object(story, "_cli_status", return_value={"logged_in": False}), \
             mock.patch.object(story, "_write_cli", side_effect=AssertionError("구독 길로 가면 안 됨")), \
             mock.patch.object(story, "_write_api", return_value=("글", "claude-sonnet-5-5", "API")) as api:
            *_, via = story._ai_write(PROMPT, SYS)
        self.assertEqual(via, "API")
        api.assert_called_once_with(PROMPT, SYS)

    def test_cli_command_is_unchanged(self):
        calls = []

        def run(cmd, input=None, **kw):
            calls.append((cmd, input, kw))
            return subprocess.CompletedProcess(cmd, 0, json.dumps({"result": "해설", "usage": {}, "modelUsage": {}}), "")
        with mock.patch.object(story, "_cli_path", return_value="/fake/claude"), \
             mock.patch.object(story.subprocess, "run", run):
            text, model, used = story._write_cli(PROMPT, SYS)
        self.assertEqual(text, "해설")
        cmd, inp, kw = calls[0]
        i = cmd.index("/fake/claude")
        self.assertEqual(cmd[i:], ["/fake/claude", "-p", "--model", story.MODEL, "--effort", story.EFFORT, "--system-prompt", SYS,
                                   "--tools", "", "--restricted", "--strict-mcp-config", "--no-session-persistence",
                                   "--output-format", "json"])
        self.assertEqual(inp, PROMPT)
        self.assertFalse(any(k.startswith("ANTHROPIC_") for k in kw["env"]))


def fake_anthropic(created: list, constructed: list) -> types.ModuleType:
    m = types.ModuleType("anthropic")
    for name in ("AuthenticationError", "PermissionDeniedError", "RateLimitError", "APIConnectionError"):
        setattr(m, name, type(name, (Exception,), {}))

    class APIStatusError(Exception):
        status_code, message = 500, ""
    m.APIStatusError = APIStatusError

    class Messages:
        def create(self, **kw):
            created.append(kw)
            return types.SimpleNamespace(stop_reason="end_turn", model=kw["model"],
                                         content=[types.SimpleNamespace(type="text", text=" 해설 ")],
                                         usage=types.SimpleNamespace(input_tokens=1, output_tokens=2))

    class Anthropic:
        def __init__(self, **kw):
            constructed.append(kw)
            self.beta = types.SimpleNamespace(messages=Messages())
    m.Anthropic = Anthropic
    return m


class ClaudeAPI(AIBase):
    backend = "claude_api"

    def test_dispatch_passes_key_and_model(self):
        self.cfg.anthropic_api_key = ANTHROPIC_KEY
        with mock.patch.object(story, "_write_api", return_value=("글", story.MODEL, "API")) as api:
            story._ai_write(PROMPT, SYS)
        api.assert_called_once_with(PROMPT, SYS, api_key=ANTHROPIC_KEY, model=story.MODEL, keyed=True)
        self.cfg.claude_model, self.cfg.anthropic_api_key = "claude-opus-5-5", ""
        with mock.patch.object(story, "_write_api", return_value=("글", "claude-opus-5-5", "API")) as api:
            story._ai_write(PROMPT, SYS)
        api.assert_called_once_with(PROMPT, SYS, api_key=None, model="claude-opus-5-5", keyed=True)

    def test_sdk_call(self):
        created, constructed = [], []
        self.cfg.anthropic_api_key = ANTHROPIC_KEY
        with mock.patch.dict(sys.modules, {"anthropic": fake_anthropic(created, constructed)}):
            text, model, used, via = story._ai_write(PROMPT, SYS)
            self.assertEqual((text, model, via), ("해설", story.MODEL, "API"))
            self.assertEqual(constructed[-1]["api_key"], ANTHROPIC_KEY)
            kw = created[-1]
            self.assertEqual((kw["model"], kw["system"], kw["messages"]), (story.MODEL, SYS, [{"role": "user", "content": PROMPT}]))
            self.assertEqual((kw["betas"], kw["fallbacks"]), (["server-side-fallback-2026-07-01"], "default"))
            for k in ("temperature", "top_p", "top_k"):
                self.assertNotIn(k, kw)
            # 대체 모델을 받지 않는 모델이면 그 인자를 보내지 않는다
            self.cfg.claude_model = "claude-haiku-5-5"
            story._ai_write(PROMPT, SYS)
            self.assertNotIn("fallbacks", created[-1])
            self.assertNotIn("betas", created[-1])
            r = story.ai_ready()
        self.assertEqual((r["ready"], r["model"], r["key_from"]), (True, "claude-haiku-5-5", "설정"))
        self.assertNotIn(ANTHROPIC_KEY, json.dumps(r, ensure_ascii=False))

    def test_without_package(self):
        with mock.patch.dict(sys.modules, {"anthropic": None}):
            r = story.ai_ready()
            self.assertFalse(r["ready"])
            self.assertIn("pip install anthropic", r["why"])
            with self.assertRaises(ValueError) as cm:
                story._ai_write(PROMPT, SYS)
        self.assertIn("anthropic 패키지가 없습니다", str(cm.exception))


class OpenAI(AIBase):
    backend = "openai_api"
    answer = {"model": "gpt-x-2026", "choices": [{"message": {"role": "assistant", "content": " 해설 "}}],
              "usage": {"prompt_tokens": 3, "completion_tokens": 4}}

    def setUp(self):
        super().setUp()
        self.cfg.openai_api_key, self.cfg.openai_model = OPENAI_KEY, "gpt-x"

    def test_request_shape(self):
        fake = self.http(self.answer)
        text, model, used, via = story._ai_write(PROMPT, SYS)
        self.assertEqual((text, model, via), ("해설", "gpt-x-2026", "OpenAI API"))
        req = fake.requests[0]
        self.assertEqual((req.full_url, req.get_method()), (story.OPENAI_URL, "POST"))
        self.assertEqual(fake.header("Authorization"), f"Bearer {OPENAI_KEY}")
        self.assertEqual(fake.header("Content-type"), "application/json")
        self.assertEqual(fake.body, {"model": "gpt-x", "messages": [{"role": "system", "content": SYS},
                                                                    {"role": "user", "content": PROMPT}]})

    def test_key_from_environment(self):
        self.cfg.openai_api_key = ""
        os.environ["OPENAI_API_KEY"] = OPENAI_KEY
        fake = self.http(self.answer)
        self.assertEqual(story.ai_ready()["key_from"], "환경변수")
        story._ai_write(PROMPT, SYS)
        self.assertEqual(fake.header("Authorization"), f"Bearer {OPENAI_KEY}")

    def test_missing_key_or_model_sends_nothing(self):
        fake = self.http(self.answer)
        self.cfg.openai_model = ""
        r = story.ai_ready()
        self.assertEqual((r["ready"], r.get("need_model")), (False, True))
        with self.assertRaises(ValueError) as cm:
            story._ai_write(PROMPT, SYS)
        self.assertIn("모델 이름", str(cm.exception))
        self.cfg.openai_model, self.cfg.openai_api_key = "gpt-x", ""
        self.assertFalse(story.ai_ready()["ready"])
        with self.assertRaises(ValueError) as cm:
            story._ai_write(PROMPT, SYS)
        self.assertIn("OPENAI_API_KEY", str(cm.exception))
        self.assertEqual(fake.requests, [])

    def test_errors_never_carry_the_key(self):
        self.http(http_error(401, {"error": {"message": f"Incorrect API key provided: {OPENAI_KEY}"}}))
        with self.assertRaises(ValueError) as cm:
            story.test_backend()
        msg = str(cm.exception)
        self.assertIn("키가 맞지 않거나", msg)
        self.assertNotIn(OPENAI_KEY, msg)
        self.assertIn("(비밀값)", msg)

    def test_model_not_found_and_refusal(self):
        self.http(http_error(404, {"error": {"message": "no such model"}}))
        with self.assertRaises(ValueError) as cm:
            story._ai_write(PROMPT, SYS)
        self.assertIn("모델 이름을 확인", str(cm.exception))
        self.http({"choices": [{"message": {"content": None, "refusal": "no"}}]})
        with self.assertRaises(ValueError) as cm:
            story._ai_write(PROMPT, SYS)
        self.assertIn("거절", str(cm.exception))

    def test_connection_test_button(self):
        fake = self.http(self.answer)
        r = story.test_backend()
        self.assertEqual((r["ok"], r["backend"], r["model"], r["via"], r["reply"]), (True, "openai_api", "gpt-x-2026", "OpenAI API", "해설"))
        self.assertEqual(fake.body["messages"], [{"role": "system", "content": story.TEST_SYSTEM},
                                                 {"role": "user", "content": story.TEST_PROMPT}])
        self.assertNotIn(OPENAI_KEY, json.dumps(r, ensure_ascii=False))


class Gemini(AIBase):
    backend = "gemini_api"

    def setUp(self):
        super().setUp()
        self.cfg.gemini_api_key, self.cfg.gemini_model = GEMINI_KEY, "models/gemini-x-flash"

    def test_request_shape(self):
        fake = self.http({"modelVersion": "gemini-x-flash-001", "usageMetadata": {"promptTokenCount": 1},
                          "candidates": [{"content": {"role": "model", "parts": [
                              {"text": "생각", "thought": True}, {"text": "해설 "}, {"text": "둘째"}]}}]})
        text, model, used, via = story._ai_write(PROMPT, SYS)
        self.assertEqual((text, model, via), ("해설 둘째", "gemini-x-flash-001", "Gemini API"))
        req = fake.requests[0]
        self.assertEqual(req.full_url,
                         "https://generativelanguage.googleapis.com/v1beta/models/gemini-x-flash:generateContent")
        self.assertEqual(req.get_method(), "POST")
        self.assertEqual(fake.header("X-goog-api-key"), GEMINI_KEY)
        self.assertIsNone(fake.header("Authorization"))
        self.assertNotIn(GEMINI_KEY, req.full_url)
        body = fake.body
        self.assertEqual(body, {"system_instruction": {"parts": [{"text": SYS}]},
                                "contents": [{"role": "user", "parts": [{"text": PROMPT}]}]})
        self.assertEqual(body["contents"][-1]["role"], "user")

    def test_blocked_and_empty(self):
        self.http({"promptFeedback": {"blockReason": "SAFETY"}})
        with self.assertRaises(ValueError) as cm:
            story._ai_write(PROMPT, SYS)
        self.assertIn("SAFETY", str(cm.exception))
        self.http({"candidates": [{"finishReason": "RECITATION", "content": {"parts": []}}]})
        with self.assertRaises(ValueError) as cm:
            story._ai_write(PROMPT, SYS)
        self.assertIn("거절", str(cm.exception))

    def test_bad_key_message(self):
        self.http(http_error(400, {"error": {"message": f"API key not valid: {GEMINI_KEY}"}}))
        with self.assertRaises(ValueError) as cm:
            story.test_backend()
        self.assertNotIn(GEMINI_KEY, str(cm.exception))

    def test_ready_needs_model(self):
        self.cfg.gemini_model = ""
        r = story.ai_ready()
        self.assertEqual((r["ready"], r["need_model"]), (False, True))
        self.assertIn("Gemini 모델", r["why"])


class Codex(AIBase):
    backend = "codex"

    def fake_run(self, rc=0, text="해설", stderr=""):
        calls = []

        def run(cmd, input=None, **kw):
            calls.append((cmd, input, kw))
            if "-o" in cmd:
                Path(cmd[cmd.index("-o") + 1]).write_text(text, encoding="utf-8")
            return subprocess.CompletedProcess(cmd, rc, "", stderr)
        p = mock.patch.object(story.subprocess, "run", run)
        p.start()
        self.addCleanup(p.stop)
        q = mock.patch.object(story, "_codex_path", return_value="/fake/codex")
        q.start()
        self.addCleanup(q.stop)
        return calls

    def test_command(self):
        os.environ["OPENAI_API_KEY"] = OPENAI_KEY         # Codex 에는 넘기지 않는다(로그인한 그 프로그램의 계정을 쓴다)
        self.cfg.codex_model = "gpt-x-codex"
        calls = self.fake_run()
        text, model, used, via = story._ai_write(PROMPT, SYS)
        self.assertEqual((text, model, via), ("해설", "gpt-x-codex", "Codex"))
        cmd, inp, kw = calls[0]
        i = cmd.index("/fake/codex")
        self.assertGreater(i, 0, "낮은 우선순위(taskpolicy·nice)로 돌린다")
        work = cmd[cmd.index("-C") + 1]
        out = cmd[cmd.index("-o") + 1]
        self.assertEqual(cmd[i:], ["/fake/codex", "exec", "--skip-git-repo-check", "--ephemeral", "-s", "read-only",
                                   "--color", "never", "-C", work, "-o", out, "-m", "gpt-x-codex", "-"])
        self.assertTrue(Path(work).name.startswith("75music-codex"))
        self.assertEqual(str(kw["cwd"]), work)
        self.assertNotIn(os.path.dirname(out), (work,), "답 파일은 작업 폴더 밖에 둔다")
        self.assertFalse(os.path.exists(out), "답 파일은 읽은 뒤 지운다")
        self.assertIn(SYS, inp)
        self.assertIn(PROMPT, inp)
        self.assertNotIn("OPENAI_API_KEY", kw["env"])
        self.assertEqual(kw["timeout"], 300)

    def test_default_model(self):
        calls = self.fake_run()
        *_, model, used, via = story._ai_write(PROMPT, SYS)
        self.assertEqual(model, "Codex 기본 모델")
        self.assertNotIn("-m", calls[0][0])

    def test_failure_is_masked(self):
        os.environ["OPENAI_API_KEY"] = OPENAI_KEY
        self.fake_run(rc=1, text="", stderr=f"error: bad key {OPENAI_KEY}")
        with self.assertRaises(ValueError) as cm:
            story.test_backend()
        self.assertIn("Codex 오류", str(cm.exception))
        self.assertNotIn(OPENAI_KEY, str(cm.exception))

    def test_status(self):
        answers = []

        def run(cmd, **kw):
            self.assertEqual(cmd, ["/fake/codex", "login", "status"])
            return answers.pop(0)
        with mock.patch.object(story, "_codex_path", return_value="/fake/codex"), \
             mock.patch.object(story.subprocess, "run", run):
            answers.append(subprocess.CompletedProcess([], 0, "Logged in using ChatGPT\n", ""))
            r = story.ai_ready()
            self.assertEqual((r["ready"], r["method"], r["via"]), (True, "ChatGPT", "Codex"))
            story._codex_seen = None
            answers.append(subprocess.CompletedProcess([], 1, "", "Not logged in\n"))
            r = story.ai_ready()
            self.assertFalse(r["ready"])
            self.assertIn("codex login", r["why"])
        with mock.patch.object(story, "_codex_path", return_value=None):
            story._codex_seen = None
            r = story.ai_ready()
        self.assertFalse(r["ready"])
        self.assertIn("Codex CLI 가 없습니다", r["why"])


class OneDispatcher(AIBase):
    """해설과 위키백과 번역이 모두 같은 한 곳(_ai_write)을 거친다."""
    backend = "gemini_api"

    def test_commentary_and_translation_use_the_chosen_path(self):
        self.cfg.gemini_api_key, self.cfg.gemini_model = GEMINI_KEY, "gemini-x"
        seen = []

        def fake(prompt, system=story.SYSTEM):
            seen.append(system)
            return "글", "gemini-x", "쓴 양", "Gemini API"
        with mock.patch.object(story, "_ai_write", fake):
            story._put("song", "k1", {"title": "곡", "artist": "사람"})
            out = story.write("k1", "guide")
            self.assertEqual((out["text"], out["via"], out["model"]), ("글", "Gemini API", "gemini-x"))
            info = story._in_korean("artist", "a1", {"found": True, "lang": "en", "text": "Hello", "title": "x"})
        self.assertEqual(info["text_ko"], "글")
        self.assertEqual(seen, [story.SYSTEM, story.TRANSLATE_SYSTEM])

    def test_translation_waits_for_a_ready_connection(self):
        info = story._in_korean("artist", "a2", {"found": True, "lang": "en", "text": "Hello"})
        self.assertNotIn("text_ko", info)
        self.assertIn("AI 연결이 준비되지 않아", info["why_en"])


if __name__ == "__main__":
    unittest.main()
