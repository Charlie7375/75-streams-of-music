"""느린 줄(0.5.7, web/app.js): 곡 이야기(/api/story…)처럼 오래 걸릴 수 있는 요청은 한 번에 2개까지만 나가고,
재생·조작·/api/now 는 곧바로 나간다(2026-12-20: 사파리 연결 6개를 번역 요청이 다 잡아 «바로 재생»이 1~2분 늦게 나갔다).

node 로 tests/slowlane_check.cjs 를 돌린다 — app.js 의 «느린 줄 시작»~«느린 줄 끝» 사이를 떼어 가짜 fetch 로 시험한다.
화면·서버·네트워크를 쓰지 않는다. node 가 없으면 건너뛴다."""
from __future__ import annotations

import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NODE = shutil.which("node") or next((p for p in ("/opt/homebrew/bin/node", "/usr/local/bin/node") if Path(p).exists()), None)


class SlowLane(unittest.TestCase):
    def setUp(self):
        if not NODE:
            self.skipTest("node 가 없습니다")

    def test_app_js_parses(self):
        r = subprocess.run([NODE, "--check", str(ROOT / "web" / "app.js")], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_slow_lane(self):
        """(a) 느린 요청 5개 → 동시에 2개까지, 위키백과 글은 1개 · (b) 그동안 play·control·now·queue 는 곧바로
        · (c) 실패(연결 끊김·HTTP 오류·곧바로 던짐)해도 자리가 풀린다 · 필요 없어진 요청(still 거짓)은 보내지 않는다."""
        r = subprocess.run([NODE, str(ROOT / "tests" / "slowlane_check.cjs")], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("모두 통과", r.stdout)
        self.assertNotIn("FAIL", r.stdout)


if __name__ == "__main__":
    unittest.main()
