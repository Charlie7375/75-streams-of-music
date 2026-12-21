"""사람 노트(0.5.12): 내가 읽은 책에서 모은 아티스트·작곡가 노트를 약력 자리에 보인다.

노트가 있는 사람은 책의 글이 먼저고, 없을 때만 위키백과를 본다. 노트의 꼴은 README «옵시디언 사람 노트».

읽는 곳: 설정의 사람 노트 폴더(people_notes_dir) 안의 «아티스트»·«작곡가»·«책 속 인물» 세 폴더의 .md 만,
머리말 type 이 아티스트·작곡가·책인물인 것만. 읽기만 한다. 볼트 맨 위와 민감정보 폴더를 가리키면 끈다(safe_folder).
읽는 법: 노트마다 이름·수정 시각·크기만 보고 바뀐 것만 뒤 스레드가 다시 읽는다. 부르는 쪽은 잠깐만 기다린다.

이 파일이 하는 일:
- 노트 → 글 조각(parse): 책마다 묶인 설명·앨범·곡 줄, 작곡가의 «한눈에»와 접힌 묶음, 내 메모. HTML 이 아니라 자료로 낸다.
- 이름 → 노트(Index): 노트마다 이름 열쇠를 만들어 두고, 부르는 쪽이 준 표기들로 찾는다. 틀린 짝보다 없는 짝이 낫다.
- 보일 자료(show): 보관함 앨범·지금 듣는 곡과 견주어 링크와 «지금 듣는 곡» 표시를 붙인다.
사람의 표기를 모으는 일(묶음·원어 이름·MusicBrainz 번호)은 app/people.py 가 한다. 이 파일은 데이터베이스를 모른다.
"""
from __future__ import annotations

import logging
import os
import re
import stat
import threading
import time
import unicodedata
from collections import defaultdict
from pathlib import Path
from typing import Callable
from urllib.parse import quote

log = logging.getLogger("1975.notes")

WAIT = 2.0               # 화면 요청이 노트 읽기를 기다리는 한도(초). 넘으면 가진 것으로 답하고 읽기는 뒤에서 마저 한다
FIRST_WAIT = 60.0        # 뒤 일(곡 서랍)이 켠 뒤 첫 읽기를 기다리는 한도(초): 다 읽기 전에 위키백과에 묻지 않게
RETRY = 60.0             # 못 읽은 노트(iCloud «내려받지 않음» 등)를 다시 읽어 보는 간격(초)
FILE_MAX = 4 * 1024 * 1024
MEMO_MAX = 4000          # 내 메모 글의 한도(글자)

DIRS = ("아티스트", "작곡가", "책 속 인물")
TYPES = {"아티스트": "artist", "작곡가": "composer", "책인물": "person"}
_SKIP_DIRS = ("취미", "비밀번호", "민감정보")
FOLDS = ("생애", "음악의 특징", "저자의 시선", "작품", "추천 음반", "그 밖의 언급")     # 작곡가 노트의 접힌 묶음(보이는 차례)
_SECTIONS = {"한눈에", "책에서", "곡 감상", "내 음반", "함께 읽기", *FOLDS}


# ------------------------------------------------------------ 글자 도우미
# 이 파일은 다른 모듈을 부르지 않는다(자매 앱에도 그대로 옮긴다). app/books.py·obsidian.py·people.py 의 같은 이름과 같은 규칙이고,
# pkey 가 people.pkey 와 같은 답을 내는지는 시험이 지킨다.

def nfc(s: str | None) -> str:
    return unicodedata.normalize("NFC", s or "").strip()


def norm(s: str | None) -> str:
    """비교용: 소문자, 악센트·문장부호·공백 제거. 한글은 남긴다."""
    s = unicodedata.normalize("NFKD", nfc(s).casefold())
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[\W_]+", "", unicodedata.normalize("NFC", s))


def pkey(name: str | None) -> str:
    """이름 열쇠(people.pkey 와 같다): Discogs 의 «(2)»·끝의 «*»를 떼고 악센트·대소문자·띄어쓰기·문장부호를 지운다."""
    return norm(re.sub(r"\s*\(\d+\)\s*$", "", nfc(name)).rstrip("*").strip())


def _strip_brackets(s: str) -> str:
    return re.sub(r"\s*[\(\[][^\)\]]*[\)\]]", " ", s or "")


def song_norm(s: str | None) -> str:
    """곡 제목 견주기: 괄호·앞 관사·« - Take 2» 같은 꼬리를 떼고 글자만."""
    s = _strip_brackets(nfc(s).replace("✅", "").replace("★", ""))
    s = re.split(r"\s+[-–—/]\s+", s.strip())[0]
    s = re.sub(r"^\s*(?:the|a)\s+", "", s, flags=re.I)
    return norm(s)


def album_norm(s: str | None) -> str:
    return norm(_strip_brackets(nfc(s)))


def safe_folder(root: Path, rel: str) -> Path | None:
    """설정값 → 읽을 폴더. 볼트 맨 위·바깥(..)·민감정보 이름이 든 길이면 None(이 기능만 끈다)."""
    parts = [p for p in Path(nfc(rel).strip("/")).parts if p not in (".", "")]
    if not parts or ".." in parts or any(s in p for p in parts for s in _SKIP_DIRS):
        log.warning("사람 노트 폴더를 쓰지 않습니다(볼트 맨 위이거나 읽지 않는 폴더입니다): %s", rel)
        return None
    return root.joinpath(*parts)


def _unquote(s: str) -> str:
    s = s.strip()
    return s[1:-1] if len(s) > 1 and s[0] == s[-1] and s[0] in "\"'" else s


_LIST = re.compile(r"""\s*("[^"]*"|'[^']*'(?=\s*(?:,|$))|[^,\[\]]+)""")


def _frontmatter(text: str) -> tuple[dict, str]:
    """(머리말, 본문). 목록은 한 줄 꼴([\"가\", \"나\"])과 옵시디언이 바꿔 적는 여러 줄 꼴(- 가)을 다 읽는다."""
    if not text.startswith("---"):
        return {}, text
    end = text.find("\n---", 3)
    if end < 0:
        return {}, text
    out: dict = {}
    last = None
    for line in text[3:end].splitlines():
        m = re.match(r"^([A-Za-z_]+):\s*(.*)$", line)
        if m:
            last, v = m.group(1), m.group(2).strip()
            if v.startswith("[") and v.endswith("]") and not v.startswith("[["):
                out[last] = [_unquote(x) for x in _LIST.findall(v[1:-1]) if x.strip()]
            else:
                out[last] = _unquote(v)
            continue
        m = re.match(r"^\s*-\s+(.*)$", line)
        if m and last and (out[last] == "" or isinstance(out[last], list)):
            out[last] = (out[last] or []) + [_unquote(m.group(1))]
    return out, text[end + 4:]


def _list(v) -> list[str]:
    """머리말 값 → 이름 목록(값이 하나든 목록이든). [[이름]] 으로 적었으면 이름만."""
    return [x for x in (nfc(re.sub(r"^\[\[|\]\]$", "", nfc(y))).split("|")[-1] for y in (v if isinstance(v, list) else [v])) if x]


# ------------------------------------------------------------ 이름

_MULTI = re.compile(r"[,，、;；/&＆+]|\s(?:and|with|feat\.?|ft\.|featuring|x|×|vs\.?|und|et)\s|\s[·–—-]\s", re.I)


def flip(name: str) -> str | None:
    """«성, 이름»(«Brahms, Johannes»: 라틴 글자, 쉼표 하나, 성이 한 낱말) → «이름 성». 그 꼴이 아니면 None."""
    m = re.fullmatch(r"\s*([^\W\d_]+(?:[-'’][^\W\d_]+)*)\s*,\s*([^,;/&＆+]+?)\s*", nfc(name))
    if not m or len(m.group(2).split()) > 3 or not all("LATIN" in unicodedata.name(c, "") for c in name if c.isalpha()):
        return None
    return f"{m.group(2)} {m.group(1)}"


def is_multi(name: str | None) -> bool:
    """여러 사람을 한 줄에 적은 이름인가(«A, B & C»·«A · B»·«A - B»). «성, 이름»은 한 사람이다."""
    return bool(_MULTI.search(nfc(name))) and not flip(name or "")


_ENSEMBLE = re.compile(r"(?:the\s+)?(?!the\s)(\S+\s+\S.*?)(?:['’]s)?\s+(?:big\s+band|trio|quartet|quintet|sextet|septet|octet|nonet|group|band|duo|"
                       r"ensemble|orchestra|빅\s*밴드|트리오|쿼텟|콰르텟|퀸텟|섹스텟|그룹|밴드|듀오|앙상블|오케스트라)", re.I)


def leader(name: str | None) -> str | None:
    """이끄는 사람의 이름을 딴 밴드 이름에서 그 사람: «Mira Solvang Quartet»·«The Mira Solvang's Big Band» → «Mira Solvang».
    끝의 악단 말 하나를 떼고 두 낱말 넘게 남을 때만(성 하나로는 잇지 않는다). 여럿을 적은 이름은 보지 않는다."""
    m = None if is_multi(name) else _ENSEMBLE.fullmatch(nfc(name))
    return m and m.group(1)


def _is_ko(s: str) -> bool:
    return any("가" <= c <= "힣" for c in s)


_HEAD = "ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ"
_SOUND = (("ch", "ㅈㅊㅉ"), ("wh", "ㅎㅇ"), ("j", "ㅈㅊㅉ"), ("z", "ㅈㅊㅉ"), ("k", "ㄱㅋㄲ"), ("g", "ㄱㅋㄲ"), ("c", "ㄱㅋㄲ"), ("q", "ㄱㅋㄲ"),
          ("t", "ㄷㅌㄸ"), ("d", "ㄷㅌㄸ"), ("b", "ㅂㅍㅃ"), ("p", "ㅂㅍㅃ"), ("s", "ㅅㅆ"), ("x", "ㅅㅆ"), ("h", "ㅎ"), ("n", "ㄴㄹ"),
          ("m", "ㅁ"), ("r", "ㄹㅇㄴ"), ("l", "ㄹㅇㄴ"), ("f", "ㅍㅎ"), ("v", "ㅂ"))


def _whole_ko(ko: str, latin: str) -> bool:
    """띄어 쓰지 않은 한글 이름이 온 이름인가, 성만인가. «조성진»(Seong-Jin Cho)·«요요마»(Yo-Yo Ma)는 온 이름,
    «바흐»(Johann Sebastian Bach)·«코리아»(Chick Corea)는 성이다. 원어의 음절 수가 한글 글자 수와 같고,
    원어의 토막마다 첫소리가 맞는 한글 글자가 따로 있어야 온 이름으로 본다. 원어를 모르면 성으로 본다(안전한 쪽)."""
    fold = "".join(c for c in unicodedata.normalize("NFKD", latin.casefold()) if not unicodedata.combining(c))
    parts = [p for p in re.split(r"[^a-z]+", fold) if p]
    if not parts or not all("가" <= c <= "힣" for c in ko):
        return False
    n = 0
    for p in parts:
        p = re.sub(r"(?<=[^aeiouy])e$", "", p) if len(re.findall(r"[aeiouy]+", p)) > 1 else p     # 소리 없는 끝 e(Cage)
        n += len(re.findall(r"[aeiou]+|y+", re.sub(r"y(?=[aeiou])", "-", p))) or 1
    if n != len(ko):
        return False
    heads = [_HEAD[(ord(c) - 0xAC00) // 588] for c in ko]

    def fit(i: int, left: list[str]) -> bool:
        if i == len(parts):
            return True
        ok = next((k for s, k in _SOUND if parts[i].startswith(s)), "ㅇ")
        return any(h in ok and fit(i + 1, left[:j] + left[j + 1:]) for j, h in enumerate(left))
    return fit(0, heads)


_BAND = re.compile(r"단체|오케스트라|합창|앙상블|악단|밴드|중주|트리오|듀오")


def _names(note: dict, own: list[str], more: list[str]) -> None:
    """노트에 이름 열쇠를 단다. own: 노트의 제 이름들, more: 다른 표기.
    keys(온 이름) · sur(성만 적은 한 낱말 — 작곡가 자리에서만 쓴다) · own(제 이름의 열쇠) · last(온 이름의 성) ·
    whole(쉼표나 & 가 든 이름 — 곡에 적힌 이름 줄 전체가 똑같을 때만 쓴다) · duo(여러 사람을 한 줄에 적은 노트인가) · band(단체인가 — 책 속 인물만)."""
    note.update(keys=set(), sur=set(), own=set(), last=set(), whole=set())
    main = own[0]
    person = note["type"] == "person"       # 책 속 인물: 한 묶음이 한 사람(한 단체)이다. «A & B»가 단체의 제 이름이고 다른 표기도 다 그의 것이다
    note["duo"] = is_multi(main) and not person
    note["band"] = person and (is_multi(main) or bool(_BAND.search(note["role"])))
    # «여럿을 적은 노트»의 다른 표기 가운데 여럿을 적은 것(«B & A»)도 그 줄 전체의 이름이다. 한 사람만 적은 표기는 쓰지 않는다
    # 한 사람의 노트에서는 뒤집은 제 이름(«재럿, 키스»)만 받는다
    all_keys = {pkey(n) for n in own + more if not is_multi(n)}
    for n in own + more:
        if is_multi(n) and (note["duo"] or person or n.count(",") == 1 and pkey("".join(reversed(n.split(",")))) in all_keys):
            note["whole"].add(pkey(n))
            if n in own:
                note["own"].add(pkey(n))
    if note["duo"]:
        return
    band = note["band"] or person and len(re.sub(r"^the\s+", "", main, flags=re.I).split()) == 1
    latin = next((n for n in own + more if not _is_ko(n) and not is_multi(n) and " " in (flip(n) or n)),
                 next((n for n in own if not _is_ko(n)), ""))
    for name in dict.fromkeys(own + more):
        mine = name in own
        for n in (name, flip(name)):
            k = pkey(n) if n and not is_multi(n) else ""
            if not k:
                continue
            one = len(n.split()) == 1
            if (not one or band or n == main or n == latin or pkey(main) == k or (_is_ko(n) and _whole_ko(n, latin))
                    or len(n) > 2 and all("一" <= c <= "鿿" for c in n)):          # 단체·한 낱말 이름(예명)·한자 석 자는 온 이름이다
                note["keys"].add(k)
                if mine:
                    note["own"].add(k)
                if not one and not flip(n):
                    note["last"].add(pkey(n.split()[-1]))
            else:
                note["sur"].add(k)


# ------------------------------------------------------------ 줄 읽기

_TAIL = re.compile(r"\s*→\s*(?:\[\[[^\[\]]*\]\]\s*[·,]?\s*)+$")
_PAGE = re.compile(r"\((쪽\s*[^()]*)\)")
_BARE = re.compile(r"^(?:책의\s*)?추천 녹음(?:에 오른다)?\.?$")
_NAV = re.compile(r"\s*(?:[^.\[\]]*정리는 \[\[[^\[\]]*\]\] 노트에 모았다|구성원에 대한 책의 서술은 .*?노트에 있다|"
                  r"개별 노트: \[\[[^\[\]]*\]\](?:\s*·\s*\[\[[^\[\]]*\]\])*|내 라이브러리의 아티스트 노트: \[\[[^\[\]]*\]\])\.?")


def _plain(s: str) -> str:
    """옵시디언 표시를 글로: [[a|b]]→b, [[a#h]]→a, 그림(![[…]])은 뺀다. **굵게**는 남긴다(화면이 굵게 그린다)."""
    s = re.sub(r"!\[\[[^\[\]]*\]\]", "", s)
    s = re.sub(r"\[\[([^\[\]|]*)\|([^\[\]]*)\]\]", r"\2", s)
    s = re.sub(r"\[\[([^\[\]]*)\]\]", lambda m: m.group(1).split("#")[0] or m.group(1).lstrip("#"), s)
    return s.replace("✅", "").strip()


def _flat(s: str) -> str:
    return re.sub(r"\s*★\s*$", "", _plain(s).replace("**", "")).strip()


def _split_page(s: str) -> tuple[str, str]:
    """글 끝의 «(쪽 12, 40)»을 떼어 (글, 쪽)."""
    m = re.search(r"\s*\((쪽\s*[^()]*)\)\s*$", s)
    return (s[:m.start()].strip(), nfc(m.group(1))) if m else (s.strip(), "")


_NONE: frozenset = frozenset()       # 빈 칸은 하나를 같이 쓴다(항목이 수천 개다)


def _blank(kind: str = "text") -> dict:
    return {"kind": kind, "title": "", "sub": "", "book": "", "text": "", "page": "", "rec": False, "bare": False, "albums": (), "list": (),
            "songs": _NONE, "on": _NONE}      # songs·on: 견줄 곡·앨범 열쇠(밖으로 내지 않는다). list: 한 줄에 늘어놓은 곡들 [{title, page}]


def _titles(it: dict, title: str) -> None:
    """작품 이름에서 견줄 열쇠를 뽑는다: 《앨범》·«곡», 둘 다 없으면 이름 그대로와 괄호 안의 원어."""
    al, so = re.findall(r"《([^》]+)》", title), re.findall(r"«([^»]+)»", title)
    if not al and not so:
        so = [title] + [x for x in re.findall(r"\(([^()]+)\)", title) if re.search(r"[A-Za-z]", x)]
    it["on"] |= {album_norm(x) for x in al} - {""}
    it["songs"] |= {song_norm(x) for x in so} - {""}


def _item(s: str, work: bool = False) -> dict:
    """불릿 한 줄 → 항목. 《앨범》 / [[…곡별 요약#곡|곡]] / **작품·이름** 이 머리에 있으면 제목으로, 쪽은 따로 뗀다."""
    s = _TAIL.sub("", s.strip())
    it = _blank()
    m = re.match(r"\(([^()]{1,40} 항목)\)\s*", s)
    if m:
        it["sub"], s = _plain(m.group(1)), s[m.end():]
    m = re.match(r"([^:\[\]]{1,40}곡)\s*:\s*(\[\[.*)$", s)                  # «작사로 이름이 오른 곡: [[…#곡|곡]] (쪽 N) · [[…]] (쪽 M)»
    one = r"\[\[([^\[\]]*#[^\[\]]*)\]\]\s*(?:\((쪽\s*[^()]*)\))?"
    if m and not re.sub(one, "", m.group(2)).strip(" ·,."):
        it["text"] = m.group(1)
        it["list"] = [{"title": _flat(f"[[{x}]]"), "page": nfc(p)} for x, p in re.findall(one, m.group(2))]
        it["songs"] = {song_norm(x["title"]) for x in it["list"]} - {""}
        return it
    rest = None
    for pat, kind in ((r"《([^》]+)》\s*", "album"), (r"\[\[([^\[\]]*)\]\]\s*", "song"), (r"\*\*(.+?)\*\*\s*", "work")):
        m = re.match(pat, s)
        if m and re.match(r"$|[—–(:]|-\s" + (r"|[^—]{1,160}\(쪽" if kind == "work" else ""), s[m.end():]):
            rest = s[m.end():]
            break
    if rest is None:
        it["text"], it["page"] = _split_page(_plain(s))
        return it
    if kind == "album":
        it.update(kind="album", title=_flat(m.group(1)))
        it["on"] = {album_norm(x) for x in [it["title"]] + re.split(r"\s+/\s+", it["title"])} - {""}
    elif kind == "song":
        it["title"] = _flat(m.group(0))
        if "#" in m.group(1):                 # 곡별 요약의 그 곡으로 가는 링크. «#» 없는 링크는 다른 노트(사람) 이름이다
            it["kind"] = "song"
            it["songs"] = {song_norm(it["title"])} - {""}
    else:
        it["title"] = _flat(m.group(1))
        if work:
            it["kind"] = "work"
            _titles(it, it["title"])
    m = re.match(r"\(『([^』]+)』\)\s*", rest)
    if m:
        it["book"], rest = nfc(m.group(1)), rest[m.end():]
    m = re.match(r"\(《([^》]+)》\s*,\s*(쪽\s*[^()]*)\)", rest)             # **곡** (《앨범》, 쪽 N)
    if m:
        it.update(sub=f"《{_flat(m.group(1))}》", page=nfc(m.group(2)))
        it["on"] = it["on"] | {album_norm(m.group(1))} - {""}
        rest = rest[m.end():]
    m = re.match(r"([^—]{1,160}?)\s*(?=\(쪽)", rest) if kind == "work" and not it["page"] else None
    if m:                                                                   # **작품** 연주자 · 1997년 · 레이블 (쪽 N)
        it["sub"], rest = _plain(m.group(1)), rest[m.end():]
    m = _PAGE.match(rest)
    if m:
        it["page"], rest = nfc(m.group(1)), rest[m.end():]
    text = _plain(re.sub(r"^\s*(?:[—–:]|-\s)\s*", "", rest))
    if not it["page"]:
        text, it["page"] = _split_page(text)
    it["text"] = text
    if _BARE.match(text):
        it.update(text="", rec=True, bare=True)
    return it


def _heard(s: str) -> dict | None:
    """«곡 감상» 한 줄: «곡» (《앨범》 1983 · 《앨범》 1999) — 글 — 『책』 쪽 N."""
    m = re.match(r"«([^»]+)»\s*", s)
    if not m:
        return None
    it, rest = _blank("song"), s[m.end():]
    it["title"] = _flat(m.group(1))
    it["songs"] = {song_norm(it["title"])} - {""}
    if rest.startswith("("):
        depth = 0
        for i, c in enumerate(rest):
            depth += (c == "(") - (c == ")")
            if depth == 0:
                break
        inside, rest = rest[1:i], rest[i + 1:]
        it["albums"] = [{"title": _flat(a), "year": re.sub(r"[\s·,]+$", "", y).strip()} for a, y in re.findall(r"《([^》]+)》([^《]*)", inside)]
    m = re.search(r"\s*—\s*『([^』]+)』\s*(쪽\s*[\d–~, -]+)?\s*$", rest)
    if m:
        it["book"], it["page"], rest = nfc(m.group(1)), nfc(m.group(2)), rest[:m.start()]
    text = _plain(re.sub(r"^\s*—\s*", "", rest))
    m = re.match(r"책의 추천 녹음\s*(?:·\s*|$)", text)
    if m:
        it["rec"], text = True, text[m.end():]
    it.update(text=text, bare=not text)
    return it


def _para(lines: list[str]) -> dict | None:
    """문단 하나 → {text, page}. 다른 노트로 가라는 말뿐이거나 «…:» 이름표면 None."""
    s = _TAIL.sub("", " ".join(lines).strip())
    text, page = _split_page(_plain(_NAV.sub("", s)))
    if not text or re.fullmatch(r"[^.]{1,30}:", text):
        return None
    return {"text": text, "page": page}


def _blocks(lines: list[str]):
    """줄들 → ("p", 문단 줄들) · ("-", 불릿 글) · ("#", 소제목). 불릿 아래 들여 쓴 이어진 줄은 그 불릿에 붙인다."""
    para: list[str] = []
    bullet: str | None = None
    for raw in [*lines, ""]:
        line = re.sub(r"^>\s?(?:\[![^\]]*\][-+]?\s*)?", "", raw.rstrip())
        m = re.match(r"^\s*(?:[-*+]|\d{1,3}[.)])\s+(.*)$", line)
        if bullet is not None and line.startswith("  ") and line.strip() and not m:
            bullet += " " + line.strip()
            continue
        if bullet is not None and (m or not line.strip() or not line.startswith("  ")):
            yield "-", bullet
            bullet = None
        head = re.match(r"^###+\s+(.*)$", line)
        if para and (m or head or not line.strip()):
            yield "p", para
            para = []
        if m:
            bullet = m.group(1)
        elif head:
            yield "#", head.group(1).strip()
        elif line.strip() and not re.fullmatch(r"\s*(?:-{3,}|\*{3,}|#.*)\s*", line):
            para.append(line.strip())
    if bullet is not None:
        yield "-", bullet


def _sections(body: str) -> tuple[dict[str, list[str]], str]:
    """본문 → (## 제목 → 줄들, 내 메모). 메모는 «## 📝 메모»부터 끝까지다(안에 쓴 ## 도 메모로 본다. 아는 묶음 이름이 나오면 끝)."""
    body = re.sub(r"<!--.*?-->|%%.*?%%", "", body, flags=re.S)
    out: dict[str, list[str]] = {}
    cur: list[str] = []
    memo: list[str] | None = None
    for line in body.splitlines():
        if line.startswith("## "):
            name = line[3:].strip()
            if re.sub(r"[\W_]+", "", name) == "메모":
                memo = []
                continue
            if memo is None or name in _SECTIONS:
                cur = out.setdefault(name, [])
                if memo is not None:
                    out.setdefault("\0memo", []).extend(memo)
                    memo = None
                continue
        (cur if memo is None else memo).append(line)
    lines = out.pop("\0memo", []) + (memo or [])
    text = "\n".join(re.sub(r"^#+\s+", "", _plain(x.rstrip())) if x.strip() else "" for x in lines)
    return out, re.sub(r"\n{3,}", "\n\n", text).strip()[:MEMO_MAX]


# ------------------------------------------------------------ 노트 읽기

_BOOK = re.compile(r"^『(.+?)』\s*(?:—\s*(.*))?$")


def _book(books: list[dict], name: str, author: str = "") -> dict:
    for b in books:
        if norm(b["book"]) == norm(name):
            return b
    books.append({"book": name, "author": author, "desc": [], "items": []})
    return books[-1]


def _merge_heard(books: list[dict], it: dict) -> None:
    """«곡 감상»의 한 줄을 그 책의 같은 곡에 합친다(같은 글이면 한 번만). 그 곡이 없으면 새 항목."""
    b = _book(books, it["book"]) if it["book"] else books[0] if books else _book(books, "")
    old = next((x for x in b["items"] if x["kind"] == "song" and x["songs"] & it["songs"]), None)
    if old is None:
        b["items"].append(it | {"book": ""})
        return
    old["albums"] = old["albums"] or it["albums"]
    old["rec"] = old["rec"] or it["rec"]
    if it["text"]:
        a, c = norm(old["text"]), norm(it["text"])
        old["text"] = it["text"] if a in c else old["text"] if c in a else f"{old['text']} {it['text']}"
    old["bare"] = not old["text"]


def _parse_artist(sec: dict[str, list[str]]) -> dict:
    books: list[dict] = []
    cur = None
    for kind, x in _blocks(sec.get("책에서", [])):
        if kind == "#":
            m = _BOOK.match(x)
            cur = _book(books, nfc(m.group(1)), nfc(m.group(2))) if m else _book(books, _flat(x))
            continue
        cur = cur or _book(books, "")
        if kind == "-":
            cur["items"].append(_item(x, work=True))
        else:
            p = _para(x)
            if p:
                cur["desc"].append(p)
    for kind, x in _blocks(sec.get("곡 감상", [])):
        it = _heard(x) if kind == "-" else None
        if it:
            _merge_heard(books, it)
    return {"glance": [], "books": books, "folds": []}


def _parse_composer(sec: dict[str, list[str]]) -> dict:
    glance = [p for kind, x in _blocks(sec.get("한눈에", [])) for p in [_para(x) if kind == "p" else _item(x)] if p and p["text"]]
    folds = []
    for name in FOLDS:
        groups: list[dict] = []
        cur = None
        for kind, x in _blocks(sec.get(name, [])):
            if kind == "#":
                m = re.match(r"^(『.+?』)에서$", x)
                cur = {"title": m.group(1) if m else _flat(x), "items": []}
                groups.append(cur)
                continue
            if kind == "-":
                it = _item(x, work=name == "작품")
                if name == "추천 음반" and not it["title"] and " — " in it["text"]:
                    it["title"], it["text"] = (y.strip() for y in it["text"].split(" — ", 1))
            else:
                p = _para(x)
                if not p:
                    continue
                it = _blank() | p
            if cur is None:
                cur = {"title": "", "items": []}
                groups.append(cur)
            cur["items"].append(it)
        groups = [g for g in groups if g["items"]]
        if groups:
            folds.append({"title": name, "groups": groups})
    return {"glance": [{"text": p["text"], "page": p["page"]} for p in glance], "books": [], "folds": folds}


def _parse_people(body: str) -> list[dict]:
    """«책 속 인물» 파일 하나 → 사람마다 하나. 꼴은 «### 이름 (Latin Name)» 아래 이름·역할·위키백과 줄과 『책』 줄들."""
    out: list[dict] = []
    cur: dict | None = None
    cur_book: dict | None = None
    for raw in re.sub(r"<!--.*?-->|%%.*?%%", "", body, flags=re.S).splitlines():
        line = raw.rstrip()
        m = re.match(r"^(#{1,3})\s+(.*)$", line)
        if m:
            cur = cur_book = None
            if len(m.group(1)) == 3:
                cur = {"head": m.group(2).strip(), "names": [], "role": "", "wiki": False, "books": []}
                out.append(cur)
            continue
        if cur is None or not line.strip():
            continue
        m = re.match(r"^(\s*)[-*+]\s+(.*)$", line)
        if m and not m.group(1):
            s = m.group(2).strip()
            b = re.match(r"^『(.+?)』\s*(?:\((쪽\s*[^()]*)\))?\s*[:：]?\s*(.*)$", s)
            f = re.match(r"^(이름|역할|위키백과)\s*[:：]\s*(.*)$", s)
            if b:
                cur_book = _book(cur["books"], nfc(b.group(1)))
                page, text = nfc(b.group(2)), _plain(_TAIL.sub("", b.group(3)))
                if not page:
                    text, page = _split_page(text)
                cur_book["desc"].append({"text": text, "page": page})
            elif f and f.group(1) == "이름":
                cur["names"] += [nfc(_flat(x)) for x in re.split(r"\s+·\s+", f.group(2)) if x.strip()]
            elif f and f.group(1) == "역할":
                cur["role"] = _flat(f.group(2))
            elif f:
                cur["wiki"] = f.group(2).strip().startswith("함께")
            if not b:
                cur_book = None
        elif m and cur_book is not None:
            cur_book["items"].append(_item(m.group(2), work=True))
        elif cur_book is not None:                       # 이어 쓴 문단
            last = cur_book["items"][-1] if cur_book["items"] else cur_book["desc"][-1]
            last["text"] = f"{last['text']} {_plain(line)}".strip()
    return out


def _person_note(p: dict, path: Path) -> dict | None:
    m = re.match(r"^(.*?)\s*\(([^()]+)\)\s*$", p["head"])
    ko, latin = (nfc(m.group(1)), nfc(m.group(2))) if m else (nfc(p["head"]), "")
    latin = "" if _is_ko(latin) else latin               # 괄호 안이 원어가 아니면(«(소프라노)») 이름으로 쓰지 않는다
    names = [x for x in dict.fromkeys([latin, ko, *p["names"]]) if x]
    if not names:
        return None
    latin = latin or next((x for x in names if not _is_ko(x)), "")
    for b in p["books"]:
        b["desc"] = [d for d in b["desc"] if d["text"]] or ([{"text": "", "page": b["desc"][0]["page"]}] if b["desc"] and not b["items"] else [])
    note = {"type": "person", "name": latin or ko, "name_ko": ko if ko != latin else "", "role": p["role"], "era": "", "wiki": p["wiki"],
            "memo": "", "path": path, "head": p["head"], "glance": [], "books": [b for b in p["books"] if b["desc"] or b["items"]], "folds": []}
    _names(note, [x for x in (latin, ko) if x], names)
    return note


def parse(text: str, path: Path) -> list[dict]:
    """노트 파일 하나 → 사람 노트 목록(아티스트·작곡가는 하나, 책인물은 여럿). 아는 type 이 아니면 빈 목록."""
    fm, body = _frontmatter(unicodedata.normalize("NFC", text or "").lstrip("﻿"))
    kind = TYPES.get(nfc(fm.get("type")) if isinstance(fm.get("type"), str) else "")
    if not kind:
        return []
    if kind == "person":
        return [n for n in (_person_note(p, path) for p in _parse_people(body)) if n]
    sec, memo = _sections(body)
    ko = _list(fm.get("name_ko"))
    own = _list(fm.get("name")) or [nfc(path.stem)]
    note = {"type": kind, "name": own[0], "name_ko": ko[0] if ko else "", "role": "", "era": " · ".join(_list(fm.get("era"))),
            "wiki": str(fm.get("wiki") or "").strip().lower() in ("true", "yes", "1"), "memo": memo, "path": path, "head": ""}
    note.update(_parse_composer(sec) if kind == "composer" else _parse_artist(sec))
    _names(note, own + ko[:1], ko[1:] + _list(fm.get("aliases")) + _list(fm.get("library_artist")))
    return [note]


def _size(n: dict) -> int:
    return (len(n["glance"]) + sum(len(b["desc"]) + len(b["items"]) for b in n["books"]) +
            sum(len(g["items"]) for f in n["folds"] for g in f["groups"]))


# ------------------------------------------------------------ 이름 → 노트

class Person:
    """한 사람의 노트들(아티스트·작곡가 노트, 없으면 책 속 인물)."""

    def __init__(self, notes: list[dict], key: str, surname: bool = False):
        self.notes, self.key = notes, key
        self.surname = surname          # 성 하나(«바흐»)로 찾았다. 부르는 쪽이 보관함에 같은 성의 다른 작곡가가 있는지 본다

    def _of(self, kind: str) -> dict | None:
        c = [n for n in self.notes if n["type"] == kind]
        if not c:
            return None
        if kind == "person" and len(c) > 1:              # 두 파일에 나뉘어 적힌 같은 사람
            books: list[dict] = []
            for n in c:
                for b in n["books"]:
                    to = _book(books, b["book"], b["author"])
                    to["desc"], to["items"] = to["desc"] + b["desc"], to["items"] + b["items"]
            return c[0] | {"books": books, "wiki": all(n["wiki"] for n in c),
                           "role": " · ".join(dict.fromkeys(n["role"] for n in c if n["role"]))}
        # 같은 사람의 노트 파일이 둘이면(표기가 다른 파일): 제 이름이 찾은 이름과 같은 것, 그다음 내용이 많은 것
        return max(c, key=lambda n: (pkey(n["name"]) == self.key, self.key in n["own"], _size(n)))

    def both(self) -> list[dict]:
        """사람 화면: 작곡가·아티스트 노트가 다 있으면 다. 노트 파일이 없으면 책 속 인물.
        어느 자리에서나 작곡가 노트가 먼저다(내용이 많은데, 곡 태그가 작곡가를 아티스트로 적으면 작곡가 탭이 없어 볼 길이 없다)."""
        return [n for n in (self._of("composer"), self._of("artist")) if n] or [self._of("person")]

    def pick(self) -> dict:
        """한 탭에 보일 노트 하나."""
        return self.both()[0]


class Index:
    """노트들의 이름 색인. 서로 다른 사람의 노트가 같은 열쇠를 가지면 그 열쇠는 쓰지 않는다."""

    def __init__(self, notes: list[dict], said: set[str] | None = None):
        self.notes = notes
        by = {k: defaultdict(set) for k in ("keys", "sur", "own", "last", "last2", "whole")}
        for i, n in enumerate(notes):
            for k in ("keys", "sur", "own", "whole"):
                for x in n[k]:
                    by[k][x].add(i)
            for x in n["last"]:                  # 책 속 인물의 성은 따로 둔다(작곡가만): 책이 더 많이 다룬 사람일 때만 겨룬다(find)
                if n["type"] != "person":
                    by["last"][x].add(i)
                elif "작곡" in n["role"]:
                    by["last2"][x].add(i)
        self._by = by
        parent = list(range(len(notes)))

        def find(i: int) -> int:
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i
        for k, owners in by["own"].items():     # 한 노트의 제 이름을 다른 노트도 가지고 있으면 같은 사람이다(작곡가 노트 ↔ 아티스트 노트 등)
            first = min(owners)
            for j in owners | by["keys"].get(k, set()) | by["whole"].get(k, set()):
                parent[find(j)] = find(first)
        self._root = [find(i) for i in range(len(notes))]
        self._group: dict[int, list[dict]] = defaultdict(list)
        for i, n in enumerate(notes):
            self._group[self._root[i]].append(n)
        said = said if said is not None else set()
        for k in set(by["keys"]) | set(by["sur"]) | set(by["whole"]):
            who = self._claims(k, "composer") | {self._root[i] for i in by["whole"].get(k, ())}
            if len(who) > 1 and k not in said:
                said.add(k)
                log.info("사람 노트: 이름 «%s»를 서로 다른 노트가 함께 써서 이 이름으로는 잇지 않습니다: %s", k,
                         ", ".join(sorted(self._group[r][0]["name"] for r in who)))

    def _claims(self, k: str, role: str) -> set[int]:
        """이 열쇠를 가진 사람들. 성만 적은 열쇠(«바흐»)는 작곡가 자리에서만, 같은 성의 다른 노트가 없을 때만 한 사람이 된다."""
        who = {self._root[i] for i in self._by["keys"].get(k, ())}
        if role == "composer" and k in self._by["sur"]:
            who |= {self._root[i] for i in self._by["sur"][k] | self._by["last"].get(k, set())}
        return who

    def find(self, tiers: list[list[str]], role: str) -> Person | None:
        """이름 → 사람. tiers: 확실한 차례로 묶은 표기들(그 이름 → 같은 묶음의 표기 → 저장해 둔 원어 이름).
        앞 묶음에서 한 사람이 나오면 끝이다. 한 묶음에서 여러 사람이 나오면 고르지 않는다.
        성만 적은 이름(«바흐»·«Bach»)은 맨 나중에, 작곡가 자리에서만, 알고 있는 다른 표기가 모두 그 사람의 것일 때만 맞는다
        («몽크»의 원어 이름이 Thelonious Monk 로 저장돼 있으면 Meredith Monk 의 노트를 주지 않는다)."""
        for tier in tiers:
            hits: dict[int, str] = {}
            for name in tier:
                if is_multi(name):
                    continue
                for n in (name, flip(name)):
                    k = pkey(n) if n else ""
                    who = self._claims(k, role) if k in self._by["keys"] else set()
                    if len(who) == 1:
                        hits.setdefault(next(iter(who)), k)
            if len(hits) == 1:
                r, k = next(iter(hits.items()))
                return Person(self._group[r], k)
            if hits:
                return None
        names = [pkey(n) for tier in tiers for n in tier]
        if role == "composer" and names and names[0]:
            who = [self._claims(k, role) for k in names]
            if len(who[0]) == 1 and all(w == who[0] for w in who):
                r = next(iter(who[0]))
                size = sum(map(_size, self._group[r]))
                if not any(self._root[i] != r and _size(self.notes[i]) > size for i in self._by["last2"].get(names[0], ())):
                    return Person(self._group[r], names[0], surname=True)
        return None

    def whole(self, credit: str) -> Person | None:
        """쉼표나 & 가 든 이름 줄 전체와 제 이름이 똑같은 노트(«A & B» 듀오 노트, «A & Players»라는 단체, «재럿, 키스»)."""
        k = pkey(credit) if is_multi(credit) else ""
        who = {self._root[i] for i in self._by["whole"].get(k, ())} | (self._claims(k, "artist") if k in self._by["whole"] else set())
        return Person(self._group[next(iter(who))], k) if len(who) == 1 else None


# ------------------------------------------------------------ 보일 자료

def _library(lib: dict | None) -> tuple[dict, dict]:
    """보관함에서 이 사람이 적힌 앨범·곡 → (앨범 열쇠 → 번호, 곡 열쇠 → 앨범 번호들)."""
    al: dict[str, int] = {}
    so: dict[str, list[int]] = defaultdict(list)
    for aid, title in (lib or {}).get("albums", []):
        k = album_norm(title)
        if k:
            al.setdefault(k, aid)
    for aid, title in (lib or {}).get("tracks", []):
        k = song_norm(title)
        if k and aid not in so[k]:
            so[k].append(aid)
    return al, so


def show(n: dict, lib: dict | None = None, song: dict | None = None, open_url: Callable[[Path], str | None] | None = None, of: str = "") -> dict:
    """노트 하나 → 화면에 보낼 자료. lib: 보관함의 이 사람 앨범·곡(people.library_of), song: 지금 듣는 곡(제목·앨범).
    of: 제 노트가 없는 밴드 이름(그 밴드를 이끄는 이 사람의 노트를 대신 보일 때).
    제목과 사람이 다 맞는 것만 잇는다. 추천 녹음에 올랐다는 말뿐인 줄은 수(recs)만 낸다. 지금 듣는 곡·음반은 now 로 뺀다."""
    al, so = _library(lib)
    song = song or {}
    cur_song, cur_album = song_norm(song.get("title")), album_norm(song.get("album"))
    now: list[dict] = []

    def album_of(title: str) -> int | None:
        return al.get(album_norm(title))

    def out(it: dict, book: str = "") -> dict | None:
        """항목 하나. 지금 듣는 것이면 now 에 넣고 None."""
        mark = "song" if cur_song and cur_song in it["songs"] else "album" if cur_album and cur_album in it["on"] else ""
        o = {k: it[k] for k in ("kind", "title", "sub", "text", "page", "rec")} | {"book": it["book"]}
        o["albums"] = [a | {"album_id": album_of(a["title"])} for a in it["albums"]]
        ids = [al[k] for k in sorted(it["on"]) if k in al] or [i for k in sorted(it["songs"]) for i in so.get(k, [])]
        better = [a["album_id"] for a in o["albums"] if a["album_id"] in ids]
        o["album_id"] = (better or ids or [None])[0]
        o["songs"] = []
        if it["list"]:                              # 늘어놓은 곡들: 줄은 그대로 두고, 지금 듣는 곡만 위에 하나 더 보인다
            o["songs"] = [x | {"album_id": (so.get(song_norm(x["title"])) or [None])[0]} for x in it["list"]]
            o["album_id"] = None
            for x in o["songs"]:
                if mark == "song" and song_norm(x["title"]) == cur_song:
                    now.append(o | x | {"kind": "song", "songs": [], "mark": mark, "book": it["book"] or book})
            return o
        if not mark:
            return o
        if mark == "song" and song.get("album_id") in ids:
            o["album_id"] = song["album_id"]
        now.append(o | {"mark": mark, "book": it["book"] or book})
        return None

    books = []
    for b in n["books"]:
        rows, recs = [], 0
        for it in b["items"]:
            o = out(it, b["book"])
            if o and it["bare"]:
                recs += 1
            elif o:
                rows.append(o)
        books.append({"book": b["book"], "author": b["author"], "desc": b["desc"], "items": rows, "recs": recs})
    folds = []
    for f in n["folds"]:
        groups = [{"title": g["title"], "items": [o for o in (out(it, g["title"].strip("『』")) for it in g["items"]) if o]} for g in f["groups"]]
        folds.append({"title": f["title"], "groups": [g for g in groups if g["items"]]})
    now.sort(key=lambda o: o["mark"] != "song")
    url = open_url(n["path"]) if open_url else None
    if url and n["head"]:                     # 책 속 인물: 그 사람의 제목으로 연다(제목의 # | [ ] 는 옵시디언 링크에 쓸 수 없다)
        url += "%23" + quote(re.sub(r"[#|\[\]^]", " ", n["head"]).strip())
    return {"type": n["type"], "name": n["name"], "of": of, "name_ko": n["name_ko"], "role": n["role"], "era": n["era"], "wiki": n["wiki"],
            "url": url, "memo": n["memo"], "glance": n["glance"], "now": now,
            "books": [b for b in books if b["desc"] or b["items"] or b["recs"]], "folds": [f for f in folds if f["groups"]]}


# ------------------------------------------------------------ 폴더 읽기

class Shelf:
    """사람 노트 폴더. index() 가 읽어 둔 색인을 준다. 볼트나 폴더를 읽을 수 없으면 None(부르는 쪽은 노트가 없을 때와 똑같이 한다)."""

    def __init__(self, folder: Path, open_url: Callable[[Path], str | None] | None = None):
        self.dir = folder
        self.open_url = open_url
        self._files: dict[str, tuple] = {}       # 폴더/이름 → ((수정 시각, 크기), 노트 목록)
        self._cache: tuple[tuple, Index, float | None] | None = None     # (지문, 색인, 못 읽은 노트를 다시 볼 때 또는 None)
        self._lock = threading.Lock()
        self._reader: threading.Thread | None = None    # 시험이 기다릴 때 쓴다
        self._said: set[str] = set()             # 겹친 이름은 한 번만 적는다

    def index(self, patient: bool = False) -> Index | None:
        """지금 색인. 노트가 바뀌었으면 뒤 스레드가 바뀐 것만 읽고, 여기서는 WAIT 초까지만 기다린다.
        patient: 뒤 일이 부른 것 — 켠 뒤 첫 읽기가 끝날 때까지 더 기다린다(다 읽기 전에 «노트 없음»으로 알고 밖에 묻지 않게)."""
        stamp = self._stamp()
        if stamp is None:
            return None
        c = self._cache
        wait = FIRST_WAIT if patient and c is None else WAIT
        if c and c[0] == stamp and (c[2] is None or time.monotonic() < c[2]):
            return c[1]
        if not self._lock.acquire(blocking=False):      # 다른 요청이 읽는 중
            if c is None and self._reader is not None:   # 가진 것이 없을 때만 잠깐 기다린다
                self._reader.join(wait)
                c = self._cache
            return c[1] if c else None
        c = self._cache
        if c and c[0] == stamp and (c[2] is None or time.monotonic() < c[2]):
            self._lock.release()
            return c[1]

        def run() -> None:
            try:
                self._read(stamp)
            except Exception:
                log.exception("사람 노트 읽기 실패")
            finally:
                self._lock.release()
        try:
            self._reader = threading.Thread(target=run, name="people-notes", daemon=True)
            self._reader.start()
        except RuntimeError:
            self._lock.release()
            return c[1] if c else None
        self._reader.join(wait)
        c = self._cache
        return c[1] if c else None

    def _stamp(self) -> tuple | None:
        """폴더 지문: 세 폴더의 .md 마다 (폴더/이름, 수정 시각, 크기). 그 밖의 폴더와 더 깊은 폴더는 들어가지 않는다."""
        files = []
        try:
            with os.scandir(self.dir) as it:
                dirs = [e for e in it if nfc(e.name) in DIRS and e.is_dir(follow_symlinks=False)]
            for d in dirs:
                with os.scandir(d.path) as it:
                    for e in it:
                        if e.name.startswith(".") or not e.name.endswith(".md"):
                            continue
                        try:
                            st = e.stat(follow_symlinks=False)
                        except OSError:
                            continue
                        if stat.S_ISREG(st.st_mode) and st.st_size <= FILE_MAX:
                            files.append((f"{d.name}/{e.name}", st.st_mtime_ns, st.st_size))
        except OSError:
            return None
        return tuple(sorted(files))

    def _read(self, stamp: tuple) -> None:
        files, failed = {}, 0
        for rel, mtime_ns, size in stamp:
            sig, hit = (mtime_ns, size), self._files.get(rel)
            if hit and hit[0] == sig:
                files[rel] = hit
                continue
            p = self.dir / rel
            try:
                got = parse(p.read_text(encoding="utf-8"), p)
            except UnicodeDecodeError:
                got = []
            except OSError:                     # iCloud «내려받지 않음» 등: 전에 읽은 것을 그대로 두고 RETRY 뒤에 다시 읽는다
                failed += 1
                if hit:
                    files[rel] = hit
                continue
            except Exception:
                log.exception("사람 노트를 읽지 못했습니다: %s", rel)
                got = []
            files[rel] = (sig, got)
        self._files = files
        self._cache = (stamp, Index([n for rel in sorted(files) for n in files[rel][1]], self._said),
                       time.monotonic() + RETRY if failed else None)
