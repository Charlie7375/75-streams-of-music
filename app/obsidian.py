"""옵시디언 볼트 연동.

1. 내 CD 노트 찾기: 볼트 5_Records/music/CD/ 의 노트 머리말(artist, album, label)을 읽어 앨범과 짝짓는다.
2. 청취 기록: 곡을 들으면 5_Records/music/청취기록/YYYY-MM.md 에 한 줄씩 적는다.
3. 사람 노트(0.5.12, app/notes.py): 설정의 사람 노트 폴더 안의 «아티스트»·«작곡가»·«책 속 인물» 노트를 읽는다. 읽기만 한다.
세 가지는 저마다의 폴더 설정이 있을 때만 돈다. 볼트 폴더만 정하면 아무것도 읽거나 쓰지 않는다.

볼트의 다른 폴더는 읽지 않는다(특히 취미/ 민감정보 폴더).
"""
from __future__ import annotations

import datetime as dt
import os
import re
import threading
import unicodedata
from pathlib import Path
from urllib.parse import quote

WEEKDAYS = "월화수목금토일"
_write_lock = threading.Lock()


def nfc(s: str | None) -> str:
    return unicodedata.normalize("NFC", s or "").strip()


def norm(s: str | None) -> str:
    """비교용: 소문자, 악센트·문장부호·공백 제거. 한글은 남긴다."""
    s = unicodedata.normalize("NFKD", nfc(s).casefold())
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^0-9a-z가-힣぀-ヿ一-鿿]+", "", unicodedata.normalize("NFC", s))


def _frontmatter(text: str) -> dict[str, str]:
    if not text.startswith("---"):
        return {}
    end = text.find("\n---", 3)
    if end < 0:
        return {}
    out = {}
    for line in text[3:end].splitlines():
        m = re.match(r"^([A-Za-z_]+):\s*(.*)$", line)
        if m:
            out[m.group(1)] = m.group(2).strip().strip('"').strip("'")
    return out


class Vault:
    def __init__(self, root: str, name: str, log_dir: str, cd_dir: str, people_dir: str = ""):
        self.root = Path(root)
        self.name = name or self.root.name      # 볼트 이름을 안 적었으면 폴더 이름
        # 폴더를 비워 두면 그 기능만 끈다(볼트 맨 위를 읽거나 쓰지 않게).
        self.log_dir = self.root / log_dir if log_dir else None
        self.cd_dir = self.root / cd_dir if cd_dir else None
        # 사람 노트(0.5.12, app/notes.py). 볼트 맨 위·바깥·민감정보 폴더를 가리키면 끈다
        self.people_notes = None
        if people_dir:
            from . import notes
            folder = notes.safe_folder(self.root, people_dir)
            if folder is not None:
                self.people_notes = notes.Shelf(folder, self.open_url)
        self._cd_cache: tuple[float, list[dict]] | None = None
        self._cd_lock = threading.Lock()

    # ------------------------------------------------ 링크

    def open_url(self, path: Path) -> str | None:
        try:
            rel = nfc(str(path.relative_to(self.root)))
        except ValueError:
            return None
        if rel.endswith(".md"):
            rel = rel[:-3]
        return f"obsidian://open?vault={quote(self.name)}&file={quote(rel)}"

    # ------------------------------------------------ CD 노트

    def cd_notes(self) -> list[dict]:
        if self.cd_dir is None:
            return []
        try:
            mtime = os.stat(self.cd_dir).st_mtime
        except OSError:
            return []
        if self._cd_cache and self._cd_cache[0] == mtime:
            return self._cd_cache[1]
        # 볼트가 iCloud 에 있으면 노트가 «내려받지 않음» 상태일 수 있다(실측: 133개 읽는 데 3분).
        # 다른 요청이 읽는 중이면 기다리지 않고 가진 것(없으면 빈 목록)을 돌려준다. 화면이 멈추지 않게.
        if not self._cd_lock.acquire(blocking=False):
            return self._cd_cache[1] if self._cd_cache else []
        try:
            return self._read_cd_notes(mtime)
        finally:
            self._cd_lock.release()

    def _read_cd_notes(self, mtime: float) -> list[dict]:
        notes = []
        for p in sorted(self.cd_dir.glob("*.md")):
            try:
                text = p.read_text(encoding="utf-8")
            except OSError:
                continue
            fm = _frontmatter(text)
            body = text.split("\n---", 2)[-1] if text.startswith("---") else text
            notes.append({
                "path": p, "stem": nfc(p.stem), "artist": nfc(fm.get("artist")), "album": nfc(fm.get("album")),
                "year": fm.get("year", ""), "label": nfc(fm.get("label")), "shelf": nfc(fm.get("shelf")),
                "n_artist": norm(fm.get("artist")), "n_album": norm(fm.get("album")),
                "has_review": "## 전문가 리뷰" in body or "## 감상" in body,
            })
        self._cd_cache = (mtime, notes)
        return notes

    def _excerpt(self, path: Path, limit: int = 700) -> tuple[str, str]:
        """CD 노트에서 사용자가 쓴 «감상»(없으면 «전문가 리뷰») 앞부분. (소제목, 글)"""
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            return "", ""
        for head in ("감상", "전문가 리뷰"):
            m = re.search(rf"^##\s*{head}[^\n]*\n(.*?)(?=^##\s|\Z)", text, re.S | re.M)
            if not m:
                continue
            body = re.sub(r"!\[\[.*?\]\]|!\[.*?\]\(.*?\)", "", m.group(1))
            body = re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", body)
            body = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", body)
            body = re.sub(r"^[>#\-*\s]+", "", body, flags=re.M).replace("**", "")
            body = re.sub(r"\n{2,}", "\n", body).strip()
            if len(body) >= 20:
                if len(body) > limit:
                    body = body[:limit].rsplit(" ", 1)[0] + "…"
                return head, body
        return "", ""

    def find_cd_note(self, title: str, album_artist: str, people: list[str] | None = None,
                     with_text: bool = False) -> dict | None:
        nt, na = norm(title), norm(album_artist)
        names = {norm(x) for x in (people or [])} | {na}
        names.discard("")
        best, best_score = None, 0
        for n in self.cd_notes():
            if not n["n_album"] or not nt:
                continue
            if n["n_album"] == nt:
                s = 3
            elif min(len(n["n_album"]), len(nt)) >= 5 and (n["n_album"] in nt or nt in n["n_album"]):
                s = 2
            else:
                continue
            if n["n_artist"] and any(n["n_artist"] in x or x in n["n_artist"] for x in names if len(x) >= 3):
                s += 2
            elif n["n_artist"] and n["n_artist"] not in ("variousartists",):
                continue  # 제목만 같고 아티스트가 다르면 다른 음반
            if s > best_score:
                best, best_score = n, s
        if not best:
            return None
        out = {"title": best["stem"], "artist": best["artist"], "album": best["album"], "year": best["year"],
               "label": best["label"], "shelf": best["shelf"], "url": self.open_url(best["path"]),
               "has_review": best["has_review"]}
        if with_text:
            out["section"], out["excerpt"] = self._excerpt(best["path"])
        return out

    # ------------------------------------------------ 청취 기록

    def log_play(self, when: dt.datetime, title: str, artist: str, album: str, fmt: str,
                 cd_note: str | None = None) -> Path | None:
        if self.log_dir is None:
            return None
        month_file = self.log_dir / f"{when:%Y-%m}.md"
        day_head = f"## {when:%Y-%m-%d} ({WEEKDAYS[when.weekday()]})"
        line = f"- {when:%H:%M} **{_md(title)}** — {_md(artist)}"
        if album:       # 앨범을 모르는 스트리밍 곡(2026-12-14): 빈 «**»를 적지 않는다. 라이브러리 곡은 늘 앨범이 있어 예전과 같다
            line += f" · *{_md(album)}*"
        if fmt:
            line += f" · {fmt}"
        if cd_note:
            line += f" · [[{cd_note}]]"
        with _write_lock:
            self.log_dir.mkdir(parents=True, exist_ok=True)
            if not month_file.exists():
                month_file.write_text(
                    "---\n"
                    f"title: 청취 기록 {when:%Y-%m}\n"
                    "type: 청취기록\n"
                    f"created: {when:%Y-%m-%d}\n"
                    "tags:\n  - 음악\n  - 청취기록\n"
                    "---\n\n"
                    f"# 🎧 청취 기록 — {when.year}년 {when.month}월\n\n"
                    "> 75 streams of music이 곡을 30초 넘게 들으면 한 줄씩 적는다. 줄 끝에 감상을 덧붙여도 된다.\n",
                    encoding="utf-8")
            text = month_file.read_text(encoding="utf-8")
            heads = re.findall(r"^## .*$", text, flags=re.M)
            add = ""
            if not heads or heads[-1].strip() != day_head:
                add += f"\n{day_head}\n\n"
            elif not text.endswith("\n"):
                add += "\n"
            add += line + "\n"
            with month_file.open("a", encoding="utf-8") as fh:
                fh.write(add)
        return month_file


def _md(s: str) -> str:
    return (s or "").replace("*", "\\*").replace("[[", "[ [").replace("\n", " ")
