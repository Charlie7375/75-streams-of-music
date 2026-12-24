"""책이 권한 음반(0.5.14, «추천»의 한 칸) — 옵시디언 볼트의 독서 요약 노트에서 음반 이름만 뽑는다.

설정의 독서 요약 폴더(books_dir) 아래 .md 가운데 머리말 type 이 «독서요약»인 노트만 읽는다. 읽기만 한다. 밖에는 묻지 않는다.
뽑는 것은 참고 표시뿐이다: 책 제목, 아티스트, 음반 이름, 음반 번호(ECM 1064 등), 쪽. 책의 글(요약·설명)은 읽어 두지도 보이지도 않는다.

노트 꼴(«## 묶음» 아래 «### 항목», 항목마다 «- 이름: 값» 줄):
- 음반: «### 아티스트 — 음반» + «- 음반: ECM 1022 · …»(첫 조각만 번호로 본다) + «- 쪽: 12»
- 묶음 머리의 굵은 줄: «- **아티스트 — 음반** (ECM 1060) — …». 쪽은 그 묶음의 «- 쪽:»
- 추천 목록: «- 추천 음반(27~28쪽): 음반 (ECM 1035) · 음반 (ECM 1040)». 번호가 있는 것만 쓴다(아티스트는 모른다)
- 곡의 추천 녹음: «### 곡 이름» + «- 추천 녹음: 아티스트 — 음반 (1959) · …» + «- 쪽: 40»
작품 꼴(«- 작곡가·작품:» + «1. 연주자 · 연도 · 레이블»)은 연주자 이름이 한글이라 보관함과 견줄 수 없어 쓰지 않는다.

1973 music 의 app/books.py 에서 이 일에 필요한 만큼만 옮겼다. 읽기는 사람 노트(app/notes.py)와 같은 방식이다:
노트마다 (수정 시각, 크기) 지문을 두고 바뀐 노트만 다시 읽는다. 읽기는 뒤 스레드가 하고 요청은 WAIT 초까지만 기다린다.
"""
from __future__ import annotations

import logging
import os
import re
import stat
import threading
import time
import unicodedata
from pathlib import Path

from .notes import _SKIP_DIRS
from .obsidian import _frontmatter, nfc, norm

log = logging.getLogger("1975.books")

TYPE = "독서요약"
WAIT = 2.0               # 노트를 새로 읽을 때 요청이 기다리는 최대 시간(초). 넘으면 가진 것을 쓰고 다음 요청부터 보인다
RETRY = 60.0             # 못 읽은 노트를 다시 읽어 보는 간격(초)
FILE_MAX = 4 * 1024 * 1024
NAME_MAX = 200           # 이름 한 칸의 최대 길이(글자). 넘으면 노트 꼴이 아닌 줄로 보고 버린다


def safe_folder(root: Path, rel: str) -> Path | None:
    """설정값 → 읽을 폴더. 비었거나 볼트 맨 위·바깥(..)·민감정보 이름이 든 길이면 None(책 추천만 끈다)."""
    parts = [p for p in Path(nfc(rel).strip("/")).parts if p not in (".", "")]
    if not parts or ".." in parts or any(s in p for p in parts for s in _SKIP_DIRS):
        if rel:
            log.warning("독서 요약 폴더를 쓰지 않습니다(볼트 맨 위이거나 읽지 않는 폴더입니다): %s", rel)
        return None
    return root.joinpath(*parts)


# ---------------------------------------------------------------- 음반 번호
# ECM 계열(ECM·ECM New Series·JAPO·WATT·XtraWATT)은 «ECM1064» 같은 열쇠로 바꾸고 «/41»·«–32»는 번호 여럿으로 편다.
# ECM New Series 는 ECM 과 번호를 함께 쓰므로 같은 열쇠다. 그 밖의 레이블은 글자·숫자만 남긴 번호 전체를 «#» 붙여 견준다.
_SERIES = re.compile(r"(?<![A-Za-z])(ECM|JAPO|XtraWATT|WATT)(?:\s*(?:NS|New\s+Series)(?![A-Za-z]))?\s*[/:]?\s*(\d{1,5})"
                     r"((?:\s*[/–—-]\s*\d{1,5}(?!\d))?)", re.I)
_RANGE_MAX = 12          # «ECM 2030–32» 같은 범위를 펼 때 최대 장 수(이보다 벌어지면 범위로 보지 않는다)


def _series_keys(s: str) -> set[str]:
    out: set[str] = set()
    for m in _SERIES.finditer(s):
        series, first = m.group(1).upper(), m.group(2)
        a = int(first)
        nums = [a]
        rest = re.sub(r"\D", "", m.group(3) or "")
        if rest:
            last = first[:len(first) - len(rest)] + rest if len(rest) < len(first) else rest
            b = int(last)
            if a < b <= a + _RANGE_MAX:
                nums = list(range(a, b + 1))
        out |= {f"{series}{n}" for n in nums}
    return out


def _catalog_other(part: str) -> str:
    """ECM 계열이 아닌 번호 하나 → 열쇠(대문자·숫자만). 숫자가 4개 미만이거나 짧으면 ""(우연히 겹치지 않게)."""
    k = re.sub(r"[^0-9A-Z]", "", unicodedata.normalize("NFKD", part).upper())
    return k if len(k) >= 5 and sum(c.isdigit() for c in k) >= 4 else ""


def catalog_keys(catalog: str | None) -> set[str]:
    """음반 번호 글(«ECM 1940 · ECM 1941»·«[ECM 2849]»·«CK 65122») → 견줄 열쇠. 여러 번호는 « · »·«;»로 나뉘어 있다."""
    s = re.sub(r"\([^)]*\)", " ", nfc(catalog))
    keys = _series_keys(s)
    if keys:
        return keys
    return {"#" + k for k in (_catalog_other(p) for p in re.split(r"\s*[·;]\s*", s)) if k}


# ---------------------------------------------------------------- 견주기용 정리

def _strip_brackets(s: str) -> str:
    return re.sub(r"\s*[\(\[][^\)\]]*[\)\]]", " ", s or "")


def album_norm(s: str | None) -> str:
    """음반 이름 견주기: 괄호 안(연도·판 표시)을 빼고 글자·숫자만."""
    return norm(_strip_brackets(nfc(s)))


def names(s: str | None) -> list[str]:
    """«A, B & C» · «A / B» · «A and B» → 사람마다 norm. 괄호(악기 등)는 뺀다. 세 글자 미만은 버린다."""
    parts = re.split(r"\s*(?:,|/|&|·|;|\band\b|\bwith\b|\bfeat\.?)\s*", _strip_brackets(nfc(s)), flags=re.I)
    return [n for n in (norm(p) for p in parts) if len(n) >= 3]


def names_meet(a: list[str], b: list[str]) -> bool:
    return any(x == y or (min(len(x), len(y)) >= 5 and (x in y or y in x)) for x in a for y in b)


def _plain(s: str) -> str:
    s = re.sub(r"\[\[[^\]|]*\|([^\]]*)\]\]", r"\1", s or "")
    s = re.sub(r"\[\[([^\]#]*)(?:#[^\]]*)?\]\]", r"\1", s)
    s = re.sub(r"\*\*|__|`", "", s)
    return re.sub(r"\s+", " ", s).strip()


def _page(v: str) -> str:
    """«13–20쪽 (본문 15–18 · …)» → «13–20쪽». 모르면(«미확인»·빈칸) ""."""
    v = re.split(r"\s+\(", _plain(v), maxsplit=1)[0].strip()
    return "" if not v or "미확인" in v or len(v) > 40 else v


def page_text(page: str) -> str:
    """화면용 쪽: «12» → «12쪽», «13–20쪽» → 그대로."""
    if not page:
        return ""
    return page if "쪽" in page or not re.search(r"\d", page) else f"{page}쪽"


# ---------------------------------------------------------------- 노트 읽기

_FIELD = re.compile(r"^- ([^:：*\[\]\n]{1,24}?)\s*[:：]\s*(.*)$")
_BOLD_ITEM = re.compile(r"^- \*\*(.+?)\*\*\s*\(([^)]*)\)")
_LIST_ITEM = re.compile(r"^(.*?)\s*\(([^()]*\d[^()]*)\)\s*$")
_PAGE_IN_NAME = re.compile(r"\(([^()]*\d[^()]*)\)")


def book_name(fm: dict, path: Path) -> str:
    """«ECM Travels — 앨범별 요약» → «ECM Travels»."""
    t = nfc(fm.get("title") or path.stem)
    return re.split(r"\s+—\s+", t)[0].strip() or t


def _artist_album(head: str) -> tuple[str, str]:
    head = re.sub(r"\s*[✅★]+\s*$", "", _plain(head)).strip()
    if " — " in head:
        a, b = head.split(" — ", 1)
        return a.strip(), b.strip()
    return "", head


def _rec(book: str, page: str, artist: str, album: str, cat: str = "", song: str = "") -> dict | None:
    artist, album = _plain(artist)[:NAME_MAX], _plain(album)[:NAME_MAX]
    keys = catalog_keys(cat) if cat else set()
    if not (album or keys):
        return None
    return {"book": book, "page": page, "artist": artist, "album": album, "cat": sorted(keys),
            "cat_text": _plain(cat)[:40] if keys else "", "song": _plain(song)[:NAME_MAX]}


def parse(text: str, book: str = "") -> list[dict]:
    """독서 요약 노트 하나 → 책이 권한 음반 목록. 항목마다 {book, page, artist, album, cat(열쇠), cat_text, song}.
    꼴을 모르는 항목(서문·주제 글 등)은 건너뛴다. 줄 글은 담지 않는다."""
    text = unicodedata.normalize("NFC", text or "")
    if text.startswith("---"):
        end = text.find("\n---", 3)
        text = text[end + 4:] if end >= 0 else text
    out: list[dict] = []
    sec_page, cur = "", None

    def flush() -> None:
        if cur is None:
            return
        f = cur["fields"]
        page = _page(f.get("쪽", ""))
        if "음반" in f:
            first = re.split(r"\s+·\s+", f["음반"])[0]
            artist, album = _artist_album(cur["head"])
            r = _rec(book, page, artist, album, first)
            if r:
                out.append(r)
            return
        if "추천 녹음" in f:
            song = _artist_album(cur["head"])[1]
            for item in re.split(r"\s+·\s+", f["추천 녹음"]):
                if " — " in item:
                    a, b = item.split(" — ", 1)
                    r = _rec(book, page, a, re.sub(r"\s*\(\d{4}[^)]*\)\s*$", "", b.strip()), song=song)
                    if r:
                        out.append(r)
            return
        for name, value in f.items():
            if not name.startswith("추천 음반") or not value:
                continue
            m = _PAGE_IN_NAME.search(name)
            lpage = _page(m.group(1)) if m else page
            for item in re.split(r"\s+·\s+", value):
                mi = _LIST_ITEM.match(item.strip())
                if not mi:
                    continue
                keys = catalog_keys(mi.group(2))
                if keys and not all(k.startswith("#") for k in keys):
                    r = _rec(book, lpage, "", mi.group(1), mi.group(2))
                    if r:
                        out.append(r)

    for line in text.splitlines():
        if line.startswith("## ") or line.startswith("# "):
            flush()
            sec_page, cur = "", None
            continue
        if line.startswith("### "):
            flush()
            cur = {"head": line[4:].strip(), "fields": {}}
            continue
        if cur is None:                 # 묶음 머리(### 앞): «- 쪽:», 굵은 줄 항목
            m = _BOLD_ITEM.match(line)
            if m:
                artist, album = _artist_album(m.group(1))
                r = _rec(book, _page(sec_page), artist, album, m.group(2))
                if r:
                    out.append(r)
                continue
            m = _FIELD.match(line)
            if m and m.group(1).strip() == "쪽":
                sec_page = m.group(2).strip()
            continue
        m = _FIELD.match(line)
        if m:
            cur["fields"][m.group(1).strip()] = m.group(2).strip()
    flush()
    seen, uniq = set(), []
    for r in out:                       # 한 노트에 같은 음반이 두 번 나오면 앞의 것만
        k = (tuple(r["cat"]), album_norm(r["album"]), norm(r["artist"]))
        if k not in seen:
            seen.add(k)
            uniq.append(r)
    return uniq


class Shelf:
    """독서 요약 폴더. entries() 는 읽어 둔 항목(책이 권한 음반)."""

    def __init__(self, folder: Path):
        self.dir = folder
        self._files: dict[str, tuple] = {}     # 상대 경로 → ((수정 시각, 크기), 항목 목록 — 독서요약이 아니거나 못 쓰면 None)
        self._cache: tuple[tuple, list[dict], float | None] | None = None
        self._lock = threading.Lock()
        self._reader: threading.Thread | None = None    # 시험이 기다릴 때 쓴다

    def entries(self, wait: float = WAIT) -> list[dict]:
        stamp = self._stamp()
        if stamp is None:
            return []
        c = self._cache
        if c and c[0] == stamp and (c[2] is None or time.monotonic() < c[2]):
            return c[1]
        if not self._lock.acquire(blocking=False):      # 다른 요청이 읽는 중: 기다리지 않는다
            return c[1] if c else []
        c = self._cache
        if c and c[0] == stamp and (c[2] is None or time.monotonic() < c[2]):
            self._lock.release()
            return c[1]

        def run() -> None:
            try:
                self._read(stamp)
            except Exception:
                log.exception("독서 요약 읽기 실패")
            finally:
                self._lock.release()
        try:
            self._reader = threading.Thread(target=run, name="book-notes", daemon=True)
            self._reader.start()
        except RuntimeError:
            self._lock.release()
            return c[1] if c else []
        self._reader.join(max(0.0, wait))
        c = self._cache
        return c[1] if c else []

    def _stamp(self) -> tuple | None:
        """폴더 지문: .md 마다 (상대 경로, 수정 시각, 크기). 숨은 폴더·민감정보 이름의 폴더는 들어가지 않는다."""
        files = []

        def walk(d: Path, rel: str, depth: int) -> None:
            with os.scandir(d) as it:
                for e in it:
                    if e.name.startswith("."):
                        continue
                    try:
                        st = e.stat(follow_symlinks=False)
                    except OSError:
                        continue
                    if stat.S_ISDIR(st.st_mode):
                        if depth < 4 and not any(s in nfc(e.name) for s in _SKIP_DIRS):
                            try:
                                walk(Path(e.path), f"{rel}{e.name}/", depth + 1)
                            except OSError:
                                pass
                    elif stat.S_ISREG(st.st_mode) and e.name.endswith(".md") and st.st_size <= FILE_MAX:
                        files.append((f"{rel}{e.name}", st.st_mtime_ns, st.st_size))
        try:
            walk(self.dir, "", 0)
        except OSError:
            return None
        return tuple(sorted(files))

    def _read(self, stamp: tuple) -> list[dict]:
        entries, files, failed = [], {}, 0
        for rel, mtime_ns, size in stamp:
            sig = (mtime_ns, size)
            hit = self._files.get(rel)
            if hit and hit[0] == sig:
                files[rel] = hit
                entries.extend(hit[1] or [])
                continue
            p = self.dir / rel
            try:
                text = p.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                files[rel] = (sig, None)
                continue
            except OSError:                     # iCloud «내려받지 않음» 등: 기억하지 않고 나중에 다시
                failed += 1
                continue
            fm = _frontmatter(text)
            got = None
            if nfc(fm.get("type")) == TYPE:
                try:
                    got = parse(text, book_name(fm, p))
                except Exception:
                    log.exception("독서 요약 노트를 읽지 못했습니다: %s", rel)
                    got = None
            files[rel] = (sig, got)
            entries.extend(got or [])
        self._files = files
        self._cache = (stamp, entries, time.monotonic() + RETRY if failed else None)
        return entries
