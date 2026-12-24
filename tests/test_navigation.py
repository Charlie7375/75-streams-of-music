"""뒤로 가기(0.5.15, web/app.js «길 찾기»·«서랍»): 탭은 기록을 쌓지 않고, 곡 이야기의 뒤로는 보던 화면으로, 열린 것(소리 처리 시트·떠 있는 창·
재생 확대·서랍)이 먼저 닫히고, 앞 화면이 없으면 한 단계 위로 간다(2026-12-23).

node 로 tests/nav_check.cjs 를 돌린다 — app.js 의 진짜 길 찾기 코드를 떼어 가짜 history·location·DOM 으로 시험한다.
화면·서버·네트워크를 쓰지 않는다. node 가 없으면 건너뛴다."""
from __future__ import annotations

import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NODE = shutil.which("node") or next((p for p in ("/opt/homebrew/bin/node", "/usr/local/bin/node") if Path(p).exists()), None)


class Navigation(unittest.TestCase):
    def test_navigation(self):
        if not NODE:
            self.skipTest("node 가 없습니다")
        r = subprocess.run([NODE, str(ROOT / "tests" / "nav_check.cjs")], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("모두 통과", r.stdout)
        self.assertNotIn("FAIL", r.stdout)


if __name__ == "__main__":
    unittest.main()
