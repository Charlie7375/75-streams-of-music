"""공개 저장소에 올라갈 파일에 개인 흔적(이름·주소·기기 이름 등)이 없는지 본다.

금지어 목록은 공개하지 않는 _private/forbidden_terms.txt(UTF-8, 한 줄에 하나)에서 읽는다. 목록 자체가 개인 정보라
저장소에는 넣지 않는다 — 그래서 그 파일이 없으면(남이 받은 저장소) 이 시험은 건너뛴다.
살펴볼 파일 = git 이 올릴 파일(`git ls-files --cached --others --exclude-standard`, .gitignore 를 따른다). git 은 읽기만 한다.
macOS 는 한글 파일 이름·글을 NFD 로 줄 수 있어 글과 금지어를 모두 NFC 로 맞춰 견준다.
"""
from __future__ import annotations

import shutil
import subprocess
import unicodedata
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TERMS = ROOT / "_private" / "forbidden_terms.txt"
BINARY = {".png", ".jpg", ".jpeg", ".gif", ".ico", ".icns", ".pdf", ".zip", ".wav", ".flac", ".m4a", ".mp3", ".db"}


def _nfc(s: str) -> str:
    return unicodedata.normalize("NFC", s)


def terms() -> list[str]:
    return [t for t in (_nfc(x.strip()) for x in TERMS.read_text(encoding="utf-8").splitlines()) if t and not t.startswith("#")]


def published_files() -> list[Path]:
    git = shutil.which("git") or "/usr/bin/git"
    r = subprocess.run([git, "-C", str(ROOT), "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
                       capture_output=True, timeout=30, check=True)
    names = [n for n in r.stdout.decode("utf-8", "surrogateescape").split("\0") if n]
    return [ROOT / n for n in names if (ROOT / n).is_file()]


@unittest.skipUnless(TERMS.is_file(), "_private/forbidden_terms.txt 가 없다(공개 저장소를 받은 경우)")
class PublicClean(unittest.TestCase):
    def test_list_is_not_published(self):
        files = {p.relative_to(ROOT).as_posix() for p in published_files()}
        self.assertFalse([f for f in files if f.startswith("_private/")], "_private/ 는 올리지 않는다(.gitignore)")
        self.assertFalse([f for f in files if f.endswith(".log")], "서버 기록(*.log)은 올리지 않는다")

    def test_no_forbidden_terms(self):
        words = terms()
        self.assertTrue(words, "금지어 목록이 비어 있다")
        hits = []
        for p in published_files():
            rel = _nfc(p.relative_to(ROOT).as_posix())
            for w in words:
                if w in rel:
                    hits.append(f"{rel}: 파일 이름에 «{w}»")
            if p.suffix.lower() in BINARY:
                continue
            try:
                text = _nfc(p.read_bytes().decode("utf-8", "replace"))
            except OSError as e:
                self.fail(f"{rel} 을 읽지 못했다: {e}")
            for n, line in enumerate(text.splitlines(), 1):
                for w in words:
                    if w in line:
                        hits.append(f"{rel}:{n}: «{w}»")
        self.assertEqual(hits, [], "공개할 파일에 금지어가 있다:\n" + "\n".join(hits[:80]))


if __name__ == "__main__":
    unittest.main()
