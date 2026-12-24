"""ECM 공식 정보(0.5.17, 찾는 차례는 0.5.18, 부제 규칙은 0.5.19, 2026-12-24): ecmrecords.com 의 음반 페이지에서 한 장의 정보를 찾아 저장해 둔다.

앨범 정보의 맨 위에 이 정보를 둔다(web/app.js ecmHTML).

받는 것: 제목·아티스트·음반 번호·발매일·녹음·연주자(악기)·곡과 작곡가·소개 글(About 의 영어 글만).
받지 않는 것: 독일어 글·언론 평(Press Reactions)·Background·공연 일정·가격·표지 그림.
밖으로 보내는 것: 앨범 제목과 아티스트 이름뿐이다. 우리를 밝히는 이름도 평범한 브라우저 문자열이라 경로·기기·사용자 이름이 없다.

찾는 규칙 — 제목과 아티스트로 맞춘다.
- 제목: 연도·형식 꼬리·구분 기호·관사·단복수·Vol. 표기의 차이는 같은 것으로 본다(title_fit).
- 아티스트: 앨범 아티스트와 곡 아티스트 가운데 한 사람이라도 페이지의 아티스트 줄·연주자 목록에 있으면 맞다(who_fits). 하나도 안 겹치면
  제목이 같아도 붙이지 않는다.
- 음반 번호(ECM·JAPO·WATT)는 있을 때 확인에만 쓴다. 겹치면 제목이 조금 달라도 그 음반이고, 둘 다 있는데 다르면 버린다.
- 부제: 한쪽 제목이 다른 쪽 제목의 머리 부분(줄표·쌍점 앞)과 같으면 같은 음반으로 본다(head_fit). «Litania» = «Litania - Music of Krzysztof
  Komeda», «My Foolish Heart: Live at Montreux» = «My Foolish Heart». 제목이 통째로 맞는 음반이 먼저다. 머리가 같은 음반이 둘 이상이거나
  다 확인하지 못했으면 고르지 않는다(find 의 alone). 흔한 말뿐인 머리(«Solo»)·사람 이름인 머리(«Arvo Pärt: …»)·권수만 다른 제목은 쓰지 않는다.
- 제목·아티스트가 같은 음반이 여럿이면 연도로 하나가 될 때만 쓴다. 틀린 음반을 붙이느니 못 찾는 쪽을 고른다.
- 한 장에 검색 셋, 페이지 셋까지만 묻는다. 요청 사이는 3초 넘게, 미리 받기는 35초 넘게 띄운다(12-24: 10초 간격으로는 여덟 번째쯤에 429). 막히거나(429) 끊기면
  «잠깐 실패»라 저장하지 않는다.

찾는 차례 — 색인 → 페이지 → (없을 때만) 검색:
- 색인: 사이트맵에 있는 음반 주소 전체(slug 는 «제목-아티스트들» 꼴)를 7일에 한 번 받아 둔다(fetch_index). 제목의 낱말이 모두 있고
  아티스트 한 사람의 이름 낱말이 있는 주소를 골라(pick) 그 페이지로 위의 규칙을 확인한다. 하나도 없으면 우리 제목의 머리 부분으로
  시작하는 주소를 한 번 더 본다. 우리 쪽 정보를 밖에 보내지 않는다.
- 검색: 사이트의 검색은 제한이 심하다(12-24: 15초 간격인데도 둘째 음반에서 429. 페이지는 7초 간격 여섯 번이 괜찮았다).
  그래서 따로 센다: 미리 받기의 검색은 2분 넘게 띄우고, 검색의 429 는 검색만 30분 쉬게 한다(SearchRest).
  페이지·사이트맵의 429 는 전체를 10분 쉬게 하고 미리 받기의 간격을 두 배로 늘린다.

저장: story_cache 의 kind "ecm". 열쇠는 번호를 알면 «c:ECM2567»(여러 장이면 «c:ECM1819+ECM1820»), 모르면 «t:아티스트|제목».
«못 찾음»도 저장하고 다른 원천과 같이 사흘 뒤 다시 찾는다(story._get). 그 줄에는 찾는 규칙의 판(rule)을 적어, 옛 규칙으로 못 찾은 것은
바로 다시 찾는다. «받음» 줄에는 적지 않는다. 소개 글은 text(lang en)에 두고 한국어(text_ko)는
위키백과 글과 같은 함수(story._in_korean)가 같은 줄에 덧붙인다.
열쇠와 값의 꼴·판(V)은 자매 앱 1973 music 의 app/ecm.py 와 같아야 한다 — 두 앱은 이 저장본을 서로 나눠 쓴다. 한쪽만 바꾸지 않는다.

색인은 kind "ecmindex" 한 줄이다. 두 맥 나누기(73 의 tools/merge_story_cache.py)는 모르는 kind 라 건너뛴다 — 맥마다 따로 받는다.

미리 받기: 뒤 스레드 하나가 한 바퀴에 네 걸음을 걷는다(run_once). 색인 → 모든 ECM 앨범을 색인과 페이지만으로 → 소개 글 옮기기 →
남은 앨범만 검색으로. «못 찾음»은 마지막 걸음까지 가서야 저장한다.
보관함 밖의 곡(Apple Music): 쓰던 원천이 곡 정보를 다 저장한 뒤에, 그 저장본에 ECM 이 적혀 있으면 같은 스레드에 맡긴다(want).
"""
from __future__ import annotations

import http.client
import json
import logging
import os
import re
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from html import unescape
from html.parser import HTMLParser
from typing import Callable

from . import db, story
from .books import _series_keys

log = logging.getLogger("1975.ecm")

V = 1                       # 저장 형식의 판. 뽑는 칸을 바꾸면 올린다(옛 판은 다시 받는다. 원문이 같으면 번역은 이어 쓴다)
MISS_RULE = 2               # 찾는 규칙의 판. «못 찾음» 줄에만 적는다. 규칙을 넓히면 올린다(옛 규칙의 «못 찾음»은 아직 안 받은 것으로 센다). 2: 부제
HOST = "ecmrecords.com"
SITE = f"https://{HOST}"
GAP = 3.0                   # 요청 사이 간격(초)
GAP_BG = 35.0               # 미리 받기의 간격. 429 를 받을 때마다 두 배로 늘린다(GAP_MAX 까지, 서버를 다시 켜면 처음부터)
GAP_MAX = 120.0
COOL = 600.0                # 페이지·사이트맵에서 429 를 받은 뒤 쉬는 시간(초). Retry-After 가 더 길면 그만큼
SEARCH_GAP_BG = 120.0       # 미리 받기의 검색 사이 간격(초)
SEARCH_COOL = 1800.0        # 검색에서 429 를 받은 뒤 검색만 쉬는 시간(초)
INDEX_TTL = 7 * 86400       # 주소 목록(색인)은 7일에 한 번 새로 받는다
INDEX_PRESS = 86400         # «지금 받기»를 눌러도 하루가 안 지났으면 다시 받지 않는다
INDEX_FILES = 6             # 색인 한 번에 읽는 상품 사이트맵 수(12-24 에는 둘)
TIMEOUT = 15.0
SEARCH_MAX, PAGE_MAX = 3, 3 # 앨범 하나에 묻는 검색·페이지 수
PAGE_BYTES = 4_000_000
RECHECK = 24 * 3600         # 저장본은 하루에 한 번만 다시 확인한다(songstore.RECHECK 와 같다)
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) "
      "Version/17.6 Safari/605.1.15")
WHY_NONE = "ECM 사이트에서 이 음반을 찾지 못했습니다"
WHY_MANY = "ECM 사이트에 제목과 아티스트가 같은 음반이 여럿이라 고르지 않았습니다"
WHY_FAIL = "ECM 사이트에 연결하지 못했습니다. 잠시 뒤 다시 열어 보세요"

_lock = threading.Lock()                # 요청은 한 번에 하나
_last = 0.0
_cool = 0.0                             # 이때(monotonic)까지 묻지 않는다
_last_search = 0.0
_cool_search = 0.0                      # 이때까지 검색만 하지 않는다
_gap_bg = GAP_BG
_ko_lock = threading.Lock()             # 소개 글 옮기기도 한 번에 하나. 위키백과의 잠금과 따로 둔다 — 200편을 옮기는 동안 약력 탭이 막히지 않게
KO_WAIT = 10.0                          # 화면 요청이 다른 음반의 옮기기를 기다리는 시간(초). 넘으면 영어 글을 먼저 보인다


# ------------------------------------------------------------ 이름 견주기

_PLAIN = str.maketrans({"ø": "o", "Ø": "O", "ł": "l", "Ł": "L", "đ": "d", "Đ": "D", "ß": "ss", "æ": "ae", "Æ": "AE", "œ": "oe", "Œ": "OE",
                        "ð": "d", "þ": "th", "ı": "i", "_": " ", "’": "'", "‘": "'"})
_VOL = re.compile(r"\b(?:volume|vol|vo)\b\.?\s*(\d+|[ivx]+\b)", re.I)
_ROMAN = {"i": "1", "ii": "2", "iii": "3", "iv": "4", "v": "5", "vi": "6", "vii": "7", "viii": "8", "ix": "9", "x": "10"}


def _fold(s: str | None) -> str:
    """악센트와 북유럽 글자를 지운다(«Tomasz Stańko» = «Tomasz Stanko», «Strønen» = «Stronen»). «Volume I»은 «vol 1»로 맞춘다."""
    s = unicodedata.normalize("NFKD", (s or "").translate(_PLAIN))
    s = "".join(c for c in s if not unicodedata.combining(c))
    return _VOL.sub(lambda m: f"vol {_ROMAN.get(m.group(1).lower(), m.group(1))} ", s)


_BAND = {"trio", "quartet", "quintet", "sextet", "septet", "octet", "nonet", "group", "ensemble", "band", "orchestra", "duo", "the"}
_AND = re.compile(r"\s*(?:,|;|/|&|\+)\s*|\s+(?:and|und|et|feat\.?|featuring|with)\s+", re.I)


def _words(name: str) -> set[str]:
    return set(story._cmp(_fold(name)).split())


def _one_who(a: set[str], b: set[str]) -> bool:
    """같은 사람(악단)인가. 낱말 차례는 보지 않는다(검색 답의 «winstone-norma»). «Jan Garbarek» = «Jan Garbarek Quartet»."""
    if not a or not b:
        return False
    if a == b:
        return True
    a, b = a - _BAND, b - _BAND
    small, big = sorted((a, b), key=len)
    return bool(small) and (small == big or (len(small) >= 2 and small <= big))


def who_fits(mine: list[str], names: list[str]) -> bool:
    """우리 쪽 아티스트(앨범·곡 아티스트) 가운데 한 사람이라도 names 에 있나."""
    mine = [_words(p) for a in mine if a and story._norm(a) not in story._VARIOUS for p in [a] + _AND.split(a) if p]
    theirs = [_words(p) for n in names if n for p in [n] + _AND.split(n) if p]
    return any(_one_who(a, b) for a in mine for b in theirs)


_BOX = re.compile(r"\s*(?:\[[^\]]*\]?|\{[^}]*\}?)")          # [24-96] · [ECM 2512] · {ECM} — 제목이 아니라 파일에 붙은 말
_PAREN = re.compile(r"\s*\((?:\s*(?:19|20)\d\d\s*(?:,[^()]*)?|[^()]*\b(?:APE|FLAC|DSD|DSF|SACD|WAV|MQA|\d+\s*CDs?|\d{2}[- /]?bit|\d{2}[-/]\d{2,3})\b[^()]*)\)", re.I)
_DISC = re.compile(r"[\s,_-]*\b(?:CD|Disc|Disk)\s*\d+(?:\s*of\s*\d+)?\s*$", re.I)
_LEAD = re.compile(r"^(?:\d{2,4}[.\s]+)?(.+?)(?:\s+[-–—]\s+|\s*:\s+)(.+)$")


def clean_title(title: str, artist: str = "") -> str:
    """앨범 제목에서 군더더기를 뗀다: «202 Chick Corea - Return To Forever (1972) [SACD DSF]» → «Return To Forever»."""
    raw = unicodedata.normalize("NFC", title or "").replace("_", " ")
    s = raw
    for pat in (_BOX, _PAREN, _DISC):
        s = pat.sub(" ", s)
    s = re.sub(r"\s+", " ", s).strip(" -–—,:")
    m = _LEAD.match(s)
    if m and artist and who_fits([artist], [m.group(1)]):       # 앞에 적힌 아티스트 이름
        s = m.group(2).strip()
    return s or re.sub(r"\s+", " ", raw).strip()


def _tail(s: str) -> str:
    """«J.S. Bach: Six Sonatas for Violin and Piano» → 쌍점 뒤(세 낱말이 넘을 때만). 작곡가 이름을 한쪽에만 적은 클래식 제목에 쓴다."""
    t = s.split(":", 1)[1].strip() if ":" in s else ""
    return t if len(t.split()) >= 3 else ""


def _loose(s: str) -> str:
    """앞의 관사와 낱말 끝의 복수 s 를 지운 꼴(«Songs For Films» = «Songs for Film»)."""
    ws = story._cmp(s).split()
    ws = ws[1:] if len(ws) > 1 and ws[0] in ("the", "a", "an") else ws
    return " ".join(w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w for w in ws)


def title_fit(mine: str, theirs: str, artist: str = "") -> int:
    """3: 같음, 2: 괄호 덧말·관사·단복수·앞의 작곡가 이름만 다름, 1: 비슷함, 0: 다름(story._title_fit). 2부터가 «같은 제목»이다.
    1은 쓰지 않는다: «The Sea»와 «The Sea II», «Trio Music»과 «Trio Music, Live in Europe»은 다른 음반이다."""
    names, b = list(dict.fromkeys((clean_title(mine, artist), mine or ""))), _fold(theirs)
    best = max(story._title_fit(_fold(n), b) for n in names)
    if best < 2:
        for a in map(_fold, names):
            x, y = _loose(a), _loose(b)
            if x and (x == y or (":" not in a and x == _loose(_tail(b))) or (":" not in b and y == _loose(_tail(a)))):
                return 2
    return best


_CUT = re.compile(r"\s+[-–—]\s+|\s*:\s+")                     # 제목과 부제를 가르는 표시
_COMMON = set("""a an the of for in at on to with from by and no op vol live solo duo duet trio quartet quintet sextet septet octet nonet
    group ensemble band orchestra concert recital session recording album collection music song work piece suite sonata symphony concerto
    prelude fugue etude variation improvisation standard ballad dance chant piano violin viola cello guitar organ harp string chamber choral vocal
    selected complete collected best new early late first second""".split())      # _loose 를 지난 꼴(복수 s 없음)
_NUMBERED = re.compile(r"(?:vol|vo|volume|part|pt|book|chapter|no|cd|disc)\b|(?:\d+|[ivx]+)$")


def _bare(title: str) -> str:
    """견줄 제목: 괄호 덧말·관사·단복수·문장부호를 뺀 꼴."""
    return _loose(_fold(re.sub(story._BRACKETS, " ", title or ""))) or _loose(_fold(title))


def _telling(title: str) -> bool:
    """한 음반을 가리킬 만한 말인가. 네 글자가 안 되거나 «Solo»·«Piano Works»처럼 흔한 말뿐이면 아니다."""
    ws = _bare(title).split()
    return len("".join(ws)) >= 4 and not all(w in _COMMON or w.isdigit() for w in ws)


def split_title(title: str) -> list[tuple[str, str]]:
    """제목 → [(머리 부분, 부제)]. 가름이 둘이면 두 쌍이다. 쓸 만하지 않은 머리와, 부제가 권수뿐인 것(«… - Volume II»)은 뺀다."""
    cuts = [(title[:m.start()].strip(), title[m.end():].strip()) for m in _CUT.finditer(title or "")]
    return [(h, r) for h, r in cuts if _telling(h) and not _NUMBERED.match(story._cmp(_fold(r)))]


def head_fit(title: str, heads: list[tuple[str, str]], theirs: str) -> tuple[int, str]:
    """머리 부분으로 견준다(title = 다듬은 우리 제목, heads = 그 split_title) → (정도, 맞은 머리).
    2: 한쪽 제목이 다른 쪽의 머리 부분과 같다. 1: 머리는 같은데 부제가 서로 다르다 — 다른 음반이고, 그 머리가 여럿의 것이라는 증거다. 0: 다름."""
    a, b = _bare(title), _bare(theirs)
    ours, others = [_bare(h) for h, _ in heads], [_bare(h) for h, _ in split_title(theirs)]
    if a in others or b in ours:
        return 2, a if a in others else b
    both = [h for h in ours if h in others]
    return (1, both[0]) if both else (0, "")


def _near(mine: str, theirs: str) -> float:
    """제목 낱말이 겹치는 정도(0~1). 후보의 차례에만 쓴다 — 여덟 장짜리 전집에서 «Vol. 5»를 앞세운다."""
    a, b = set(_loose(_fold(mine)).split()), set(_loose(_fold(theirs)).split())
    return len(a & b) / max(1, len(a | b))


# ------------------------------------------------------------ 열쇠

_ECM_WORD = re.compile(r"(?<![A-Za-z])(?:ECM|ecm|JAPO|(?:Xtra)?WATT)(?![A-Za-z])")


def is_ecm(label: str | None, genre_folder: str | None = "", catno: str | None = "") -> bool:
    """ECM 음반인가: 레이블이나 장르 폴더에 낱말 «ECM»(또는 한 식구인 JAPO·WATT)이 있거나, ECM 계열의 음반 번호가 있다."""
    return bool(_ECM_WORD.search(label or "") or _ECM_WORD.search(genre_folder or "") or _series_keys(catno or ""))


def cache_key(title: str, artist: str, catno: str = "") -> str:
    """저장 열쇠. 번호를 알면 번호로 — 같은 음반의 디스크별 폴더와 표기가 다른 제목이 한 줄을 나눠 쓴다."""
    ks = _series_keys(catno or "")
    if ks:
        return "c:" + "+".join(sorted(ks))
    t = story._norm(clean_title(title, artist))
    return f"t:{story._norm(story._first_artist(artist or ''))}|{t}" if t else ""


# ------------------------------------------------------------ 묻기

def _http(url: str) -> bytes:
    """밖으로 나가는 자리는 여기 하나다(시험은 여기를 갈아 끼운다). M1975_NO_ECM 이 있으면 나가지 않는다 — 서버를 통째로 띄우는
    시험(다른 파이썬)이 진짜 사이트에 묻지 않게 tests/_util.py 가 정한다."""
    if os.environ.get("M1975_NO_ECM"):
        raise OSError("ECM 요청을 막아 두었습니다(M1975_NO_ECM)")
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html,application/json;q=0.9,*/*;q=0.8",
                                               "Accept-Language": "en"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            return r.read(PAGE_BYTES)
    except http.client.HTTPException as e:                    # 답이 중간에 끊긴 것도 «잠깐 실패»로 센다
        raise OSError(f"답이 끊겼습니다: {type(e).__name__}") from e


class SearchRest(OSError):
    """검색만 쉬는 중이다(검색에서 429 를 받았다). 페이지는 받아도 된다."""


def _resting(search: bool) -> None:
    now = time.monotonic()
    if now < _cool:
        raise OSError("ECM 사이트가 잠시 쉬라고 했습니다(429)")
    if search and now < _cool_search:
        raise SearchRest("ECM 사이트의 검색이 잠시 쉬라고 했습니다(429)")


def _bg_wait(search: bool) -> float:
    """미리 받기가 더 기다릴 초. 검색은 검색끼리의 간격도 지킨다. 지금 듣는 곡이 맡긴 음반(want)의 검색은 오래 기다리지 않는다."""
    now = time.monotonic()
    slow = _gap_bg if getattr(_mine, "asked", False) else SEARCH_GAP_BG
    return max(_gap_bg - (now - _last), slow - (now - _last_search) if search else 0.0)


def _fetch(url: str, search: bool = False) -> bytes:
    """요청 하나. 끈 서비스·곡이 막 시작한 때(holding)는 막고, 뒤 스레드는 화면 요청이 끝나기를 기다린 뒤 간격을 지켜 묻는다.
    search: 사이트 검색인가. 검색은 간격과 429 를 따로 센다."""
    global _last, _cool, _gap_bg, _last_search, _cool_search
    story._guard("ecm")
    _resting(search)
    if getattr(_mine, "on", False):
        while (wait := _bg_wait(search)) > 0:       # 잠금 밖에서 기다린다: 화면 요청이 이 시간에 막히지 않게
            if search and _asked and not getattr(_mine, "asked", False):
                _serve_asked()          # 검색 차례를 기다리는 동안 지금 듣는 곡의 음반을 먼저 받는다
                continue
            time.sleep(min(wait, 1.0))
        _may()                          # 미리 받기: 스캔·곡 시작 5초도 비킨다. 꺼졌으면 아래 _guard 가 막는다
    else:
        story._yield()
    with _lock:
        _resting(search)                # 기다리는 사이 다른 요청이 429 를 받았을 수 있다
        wait = GAP - (time.monotonic() - _last)
        if wait > 0:
            time.sleep(wait)
        story._guard("ecm")             # 기다리는 사이 껐을 수 있다
        try:
            return _http(url)
        except urllib.error.HTTPError as e:
            if e.code == 429:
                after = str((e.headers or {}).get("Retry-After") or "")
                rest = min(int(after), 6 * 3600) if after.isdigit() else 0
                if search:
                    _cool_search = time.monotonic() + max(SEARCH_COOL, rest)
                    raise SearchRest("ECM 사이트의 검색이 잠시 쉬라고 했습니다(429)") from e
                _cool = time.monotonic() + max(COOL, rest)
                _gap_bg = min(_gap_bg * 2, GAP_MAX)
            raise
        finally:
            _last = time.monotonic()
            if search:
                _last_search = _last


def _product_url(url: str) -> str:
    """검색 답의 주소. ECM 의 음반 페이지가 아니면 ""(남의 주소로는 묻지도, 화면에 걸지도 않는다)."""
    p = urllib.parse.urlsplit(url or "")
    ok = p.scheme == "https" and p.netloc in (HOST, "www." + HOST) and p.path.startswith("/product/")
    return urllib.parse.urlunsplit((p.scheme, p.netloc, p.path, "", "")) if ok else ""


def search(q: str, n: int = 20) -> list[dict]:
    """사이트 검색(WordPress 공개 API). 낱말이 모두 제목이나 소개 글에 있는 음반을 가까운 차례로 준다."""
    d = json.loads(_fetch(f"{SITE}/wp-json/wp/v2/product?" + urllib.parse.urlencode(
        {"search": q, "per_page": str(n), "orderby": "relevance", "_fields": "id,link,title,date,class_list"}), search=True))
    if not isinstance(d, list):
        raise ValueError("ECM 검색 답의 꼴이 다릅니다")
    out = []
    for r in d:
        url = _product_url(r.get("link")) if isinstance(r, dict) else ""
        if not url or not isinstance(r.get("id"), int):
            continue
        slugs = r.get("class_list") or []
        slugs = slugs.values() if isinstance(slugs, dict) else slugs
        out.append({"id": r["id"], "url": url, "title": _plain_text((r.get("title") or {}).get("rendered") or ""),
                    "date": str(r.get("date") or "")[:10],
                    "artists": [str(c)[len("cat_artists-"):].replace("-", " ") for c in slugs if str(c).startswith("cat_artists-")]})
    return out


def page(url: str, pid: int = 0) -> dict | None:
    """음반 페이지 하나. 없어진 페이지면 None. pid 는 상품 번호(모르면 0 — 페이지에서 읽는다)."""
    try:
        raw = _fetch(url)
    except urllib.error.HTTPError as e:
        if e.code in (404, 410):
            return None
        raise
    return parse_page(raw.decode("utf-8", "replace"), url, pid)


# ------------------------------------------------------------ 색인(사이트맵의 음반 주소 목록)

_INDEX = ("ecmindex", "product")                              # story_cache 의 kind·key. 값은 {"slugs": [...]}, 받은 때는 줄의 at
_PRODUCT_MAP = re.compile(re.escape(SITE) + r"/product-sitemap\d*\.xml")
_JOIN = {"and", "und"}                                       # slug 에서는 «&»가 사라진다. 우리 제목이 «and»로 적었어도 맞게
_idx: tuple[float, list[tuple[str, list[str]]]] = (0.0, [])   # (받은 때, [(slug, 낱말들)]) — 저장본을 풀어 둔 것


def _slug_words(s: str) -> list[str]:
    """제목·이름·slug 를 같은 낱말로 다듬는다. slug 는 작은따옴표를 지우고 붙여 쓴다(«Children's» → «childrens»)."""
    return [w for w in _loose(_fold(s).replace("'", "")).split() if w not in _JOIN]


def _locs(url: str) -> list[str]:
    """사이트맵 하나의 주소들(<image:loc> 은 그림이라 뺀다)."""
    return [unescape(u) for u in re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", _fetch(url).decode("utf-8", "replace"))]


def fetch_index() -> None:
    """음반 주소 목록을 새로 받아 저장한다(요청 셋쯤). 도중에 실패하면 전의 목록을 그대로 둔다."""
    slugs: dict[str, None] = {}
    for m in [u for u in _locs(SITE + "/sitemap_index.xml") if _PRODUCT_MAP.fullmatch(u)][:INDEX_FILES]:
        for u in _locs(m):
            parts = urllib.parse.urlsplit(_product_url(u)).path.strip("/").split("/")
            if len(parts) == 2:
                slugs[parts[1]] = None
    if not slugs:
        raise ValueError("ECM 사이트맵의 꼴이 다릅니다(음반 주소가 없음)")
    story._put(*_INDEX, {"slugs": list(slugs)})


def _index() -> tuple[float, list[tuple[str, list[str]]]]:
    """(받은 때, [(slug, 낱말들)]). 받은 적이 없으면 (0.0, []). 밖에 묻지 않는다."""
    global _idx
    r = db.row("SELECT at FROM story_cache WHERE kind = ? AND key = ?", _INDEX)
    if not r:
        return 0.0, []
    if r["at"] != _idx[0]:
        r = db.row("SELECT value, at FROM story_cache WHERE kind = ? AND key = ?", _INDEX)
        _idx = (r["at"], [(s, _slug_words(urllib.parse.unquote(s).replace("-", " "))) for s in json.loads(r["value"])["slugs"]])
    return _idx


def _slug_url(slug: str) -> str:
    return f"{SITE}/product/{slug}/"


def _who_words(artist: str, names: list[str] | None) -> set[str]:
    """우리 쪽 아티스트들의 이름 낱말(slug 와 견줄 꼴). «Trio» 같은 말은 뺀다."""
    return {w for a in [artist] + (names or []) if a and story._norm(a) not in story._VARIOUS
            for p in _AND.split(a) for w in _slug_words(p) if len(w) > 1} - _BAND


def _in_index(forms: list[list[str]], who: set[str], lead: bool = False) -> list[str]:
    """slug 들: forms 가운데 하나의 낱말이 모두 있고(lead 면 그 낱말로 시작하고) 이름 낱말이 하나라도 있는 주소."""
    out = []
    for slug, ws in _index()[1]:
        have = set(ws)
        form = next((f for f in forms if (ws[:len(f)] == f if lead else set(f) <= have)), None)
        if form and who & have:
            out.append(((len(have - set(form) - who), ws[:len(form)] != form, len(ws), slug), slug))
    return [slug for _, slug in sorted(out)]


def heads_of(title: str, artist: str, names: list[str] | None = None) -> list[tuple[str, str]]:
    """우리 제목에서 쓸 수 있는 (머리 부분, 부제). 부제로 시작하는 그 사람의 음반이 색인에 따로 있으면(«묶음 이름 - 음반 이름») 쓰지 않는다."""
    who = _who_words(artist, names)
    return [(h, r) for h, r in split_title(clean_title(title, artist))
            if not (_telling(r) and _in_index([_slug_words(r)], who, True))]


def _by_head(title: str, artist: str, names: list[str] | None = None) -> list[str]:
    """우리 제목의 머리 부분으로 시작하는 그 사람의 주소(slug)들."""
    return _in_index([_slug_words(h) for h, _ in heads_of(title, artist, names)], _who_words(artist, names), True)


def pick(title: str, artist: str, names: list[str] | None = None) -> list[dict]:
    """색인에서 고른 후보: 제목의 낱말이 slug 에 모두 있고, 우리 쪽 아티스트 한 사람의 이름 낱말이 하나라도 있는 것.
    하나도 없으면 우리 제목의 머리 부분으로 시작하는 것을 보고, 꼭 하나일 때만 낸다 — 여럿이면 어차피 고르지 못하니 페이지를 받지 않고
    검색에 맡긴다(«작곡가: 작품» 꼴의 제목이 페이지 몫을 다 쓰지 않게). 제목·아티스트로 설명되지 않는 낱말이 적은 쪽, 제목으로 시작하는 쪽이 앞이다.
    맞는지는 페이지를 받아 확인한다(find)."""
    t, who = clean_title(title, artist), _who_words(artist, names)
    hits = _in_index([w for w in map(_slug_words, dict.fromkeys((t, re.sub(story._BRACKETS, " ", t), _tail(t)))) if w], who)
    if not hits:
        hits = _by_head(title, artist, names)
        hits = hits if len(hits) == 1 else []
    return [{"id": 0, "url": _slug_url(slug), "fit": 2, "date": "", "artists": []} for slug in hits]


# ------------------------------------------------------------ 페이지 읽기

_VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
_BLOCK = {"p", "div", "li", "ul", "ol", "h1", "h2", "h3", "h4", "blockquote"}


class _Node:
    __slots__ = ("tag", "cls", "kids")

    def __init__(self, tag: str = "", cls: str = "") -> None:
        self.tag, self.cls, self.kids = tag, cls.split(), []

    def walk(self):
        for k in self.kids:
            if isinstance(k, _Node):
                yield k
                yield from k.walk()

    def all(self, cls: str) -> list["_Node"]:
        return [n for n in self.walk() if cls in n.cls]

    def first(self, cls: str) -> "_Node | None":
        return next((n for n in self.walk() if cls in n.cls), None)

    def text(self, skip: tuple[str, ...] = ()) -> str:
        """글자만. <br> 은 줄바꿈, 문단은 빈 줄로 남긴다. skip 의 클래스가 붙은 조각은 뺀다."""
        out: list[str] = []

        def go(n: "_Node") -> None:
            for k in n.kids:
                if isinstance(k, str):
                    out.append(re.sub(r"\s+", " ", k))
                elif k.tag == "br":
                    out.append("\n")
                elif not set(skip) & set(k.cls):
                    if k.tag in _BLOCK:
                        out.append("\n\n")
                    go(k)
                    if k.tag in _BLOCK:
                        out.append("\n\n")
        go(self)
        lines = [re.sub(r"[ \t\xa0]+", " ", x).strip() for x in "".join(out).split("\n")]
        return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


class _Tree(HTMLParser):
    """작은 나무로 읽는다. 짝이 안 맞는 닫는 꼬리표는 가장 가까운 짝까지만 닫고, 짝이 없으면 버린다."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = _Node()
        self.open = [self.root]

    def handle_starttag(self, tag, attrs):
        n = _Node(tag, next((v or "" for k, v in attrs if k == "class"), ""))
        self.open[-1].kids.append(n)
        if tag not in _VOID:
            self.open.append(n)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in _VOID:
            self.open.pop()

    def handle_endtag(self, tag):
        for i in range(len(self.open) - 1, 0, -1):
            if self.open[i].tag == tag:
                del self.open[i:]
                return

    def handle_data(self, data):
        if self.open[-1].tag not in ("script", "style"):
            self.open[-1].kids.append(data)


def _tree(html: str) -> _Node:
    t = _Tree()
    t.feed(html)
    t.close()
    return t.root


def _plain_text(html: str) -> str:
    return re.sub(r"\s+", " ", _tree(html).text()).strip()


def _date(s: str) -> str:
    """«16.02.2018» → «2018-02-16», «02.2018» → «2018-02», «1975» → «1975»."""
    m = re.search(r"(\d{1,2})\.(\d{1,2})\.(\d{4})", s or "")
    if m and 1 <= int(m.group(2)) <= 12 and 1 <= int(m.group(1)) <= 31:
        return f"{m.group(3)}-{int(m.group(2)):02d}-{int(m.group(1)):02d}"
    m = re.search(r"(?<!\d)(\d{1,2})\.(\d{4})", s or "")
    if m and 1 <= int(m.group(1)) <= 12:
        return f"{m.group(2)}-{int(m.group(1)):02d}"
    m = re.search(r"(?<!\d)((?:19|20)\d\d)(?!\d)", s or "")
    return m.group(1) if m else ""


def _line(n: _Node | None, skip: tuple[str, ...] = ()) -> str:
    return re.sub(r"\s+", " ", n.text(skip)).strip() if n else ""


def _by(n: _Node) -> str:
    s = _line(n.first("track_author"))
    return s[1:-1].strip() if s.startswith("(") and s.endswith(")") else s


def _tracks(root: _Node) -> list[dict]:
    """곡 목록. «CD 1» 줄(item_title)이 디스크를 가르고, 작품 제목 줄(hierarchy_title)의 이름·작곡가를 그 아래 악장이 물려받는다."""
    ul = root.first("tracks")
    out, disc, heads, work, by = [], 1, 0, "", ""
    for li in [n for n in ul.walk() if n.tag == "li"] if ul else []:
        if "item_title" in li.cls:
            heads += 1
            m = re.search(r"\d+", _line(li))
            disc, work, by = int(m.group()) if m else heads, "", ""
        elif "hierarchy_title" in li.cls:
            work, by = _line(li, ("track_author",)), _by(li)
        else:
            t = li.first("track_title")
            title = _line(t, ("track_author",))
            if not title:
                continue
            part = "hierarchy_track" in li.cls
            if not part:
                work, by = "", ""
            no = re.search(r"\d+", _line(li.first("track_no")))
            length = re.search(r"\d+(?::\d\d)+", _line(li.first("track_duration")))
            row = {"disc": disc, "no": int(no.group()) if no else None, "title": title, "by": _by(li) or by,
                   "length": length.group() if length else ""}
            out.append(row | ({"work": work} if part and work else {}))
    return out


_DE = re.compile(r"\b(?:und|der|die|das|ist|mit|von|ein|eine|auf|nicht)\b", re.I)
_EN = re.compile(r"\b(?:and|the|of|is|with|this|from|for|by|on)\b", re.I)


def _about(root: _Node) -> str:
    """About 탭의 영어 글. 말이 나뉘어 있으면(EN / DE) 영어 칸만, 나뉘어 있지 않으면 글 전체 — 독일어로 보이면 쓰지 않는다."""
    panel = root.first("product-tab-panel--description")
    box = panel and panel.first("content-wrapper")
    if not box:
        return ""
    langs = box.all("l-content")
    if langs:
        return "\n\n".join(t for t in (n.text() for n in langs if "en" in n.cls) if t)
    text = box.text(("l-switch",))
    return "" if len(_DE.findall(text)) > len(_EN.findall(text)) else text


_PID = re.compile(r"\bpostid-(\d+)|/wp-json/wp/v2/product/(\d+)")      # <body class> 또는 머리의 JSON 주소


def parse_page(html: str, url: str, pid: int = 0) -> dict | None:
    """음반 페이지 → 저장할 값. 음반이 아닌 상품(책·포스터)이면 None. 페이지의 틀이 다르면 ValueError(«잠깐 실패» — 저장하지 않는다)."""
    root = _tree(html)
    title = _line(root.first("album_tile"))
    if not title:
        raise ValueError("ECM 페이지의 꼴이 다릅니다(제목 칸이 없음)")
    catno, tracks = _line(root.first("ecm-no")), _tracks(root)
    if not catno and not tracks:
        return None
    m = None if pid else _PID.search(html)
    pid = pid or (int(m.group(1) or m.group(2)) if m else 0)
    if not pid:
        raise ValueError("ECM 페이지의 꼴이 다릅니다(상품 번호가 없음)")
    people = []
    for li in [n for n in (root.first("featured-artists") or _Node()).walk() if n.tag == "li"]:
        name = _line(li.first("artist"))
        if name:
            people.append({"name": name, "role": _line(li.first("role"))})
    recorded, after = "", False
    for n in (root.first("description_sidebar") or _Node()).walk():       # «Recorded» 이름표 바로 다음 <p>
        if "title" in n.cls:
            after = _line(n).lower() == "recorded"
        elif n.tag == "p" and after:
            recorded, after = _line(n), False
    out = {"found": True, "id": pid, "url": url, "title": title, "artist": _line(root.first("album_artist")), "catno": catno,
           "released": _date(_line(root.first("ecm-release-date"))),
           "original_release": _date(_line(root.first("original_release_date"))),
           "recorded": recorded, "people": people, "tracks": tracks}
    about = _about(root)
    return out | ({"lang": "en", "text": about} if about else {})


# ------------------------------------------------------------ 찾기

_SMALL = {"vol", "vo", "volume", "no", "op", "cd"}


def _qwords(s: str) -> list[str]:
    """검색에 쓸 낱말. 사이트 검색은 낱말이 모두 들어 있어야 답한다. 그래서 표기가 갈리는 조각(한 글자·숫자 하나·Vol.)은 뺀다."""
    return [w for w in re.findall(r"[^\W_]+", s) if len(w) > 1 and w.lower() not in _SMALL]


def queries(title: str, artist: str) -> list[str]:
    """물을 말. 제목 → «성 + 제목의 긴 낱말» → 아티스트 이름. 한 낱말 제목(«Rio»)은 흔해서 성을 먼저 붙인다."""
    t = [re.sub(r"(?<=[^\Ws]{3})s$", "", w) for w in _qwords(clean_title(title, artist))][:7]     # 복수 s 를 떼면 조각으로 둘 다 걸린다
    first = _qwords(story._first_artist(artist or ""))
    if story._norm(artist) in story._VARIOUS:
        first = []
    last = [w for w in first if w.lower() not in _BAND][-1:]
    qs = [" ".join(last + t), " ".join(t)] if len(t) == 1 else [" ".join(t), " ".join(last + sorted(t, key=len)[-1:])]
    return [q for q in dict.fromkeys(qs + [" ".join(first)]) if q][:SEARCH_MAX]


def _year(s: str | None) -> int:
    m = re.match(r"\d{4}", s or "")
    return int(m.group()) if m else 0


def find(title: str, artist: str, catno: str = "", year: str = "", names: list[str] | None = None,
         by_index: bool = True, by_search: bool = True, seen: set[str] | None = None) -> dict:
    """음반 한 장을 찾는다(names: 곡 아티스트들): 저장할 값, 또는 {"found": False, "why"}. 잠깐 실패(연결·429·5xx)는 OSError·ValueError 로 올린다.
    색인으로 찾고(by_index), 못 찾았을 때만 검색한다(by_search). seen: 받아 본 페이지의 주소 — 미리 받기가 두 걸음 사이에 이어 준다."""
    want, y, us = _series_keys(catno or ""), _year(year), [artist] + (names or [])
    pool: dict[int, dict] = {}
    seen = set() if seen is None else seen
    before = set(seen)                  # 전 걸음에서 받아 본 페이지. 무엇이었는지는 모른다
    whole, heads, cands = clean_title(title, artist), [], []
    half: dict[str, dict | None] = {}   # 머리 부분으로만 맞은 페이지: 주소 → 값(None = 부제가 서로 다른 음반)

    def rank(c: dict) -> tuple:
        return -c["fit"], not c["who"], -c["near"], abs(_year(c["date"]) - y) if y and _year(c["date"]) else 99

    def right(p: dict, c: dict) -> int:
        """3: 번호나 제목이 통째로 맞음, 2: 머리 부분으로만 맞음, 1: 머리만 같은 다른 음반, 0: 다름. 번호가 둘 다 있으면 번호만 본다."""
        keys = _series_keys(p["catno"])
        if want and keys:
            return 3 if want & keys else 0
        people = [p["artist"]] + [x["name"] for x in p["people"]] + c["artists"]
        if not who_fits(us, people):
            return 0
        if title_fit(title, p["title"], artist) >= 2:
            return 3
        n, head = head_fit(whole, heads, p["title"])
        named = any(set(head.split()) <= set(_loose(_fold(x)).split()) for x in people + [t["by"] for t in p["tracks"]])
        return 0 if named else n        # «Arvo Pärt: …»의 머리는 제목이 아니라 사람이다

    def look(cands: list[dict]) -> dict | None:
        """앞의 후보부터 페이지를 받아 확인한다. 번호로 맞으면 바로 그 음반이다. 제목으로 맞았으면 같은 제목의 다른 후보도 마저 본다."""
        ok: list[dict] = []
        for c in cands:
            if len(seen) >= PAGE_MAX or (ok and c["fit"] < ok[0]["fit"]):
                break
            seen.add(c["url"])
            p = page(c["url"], c["id"])
            how = right(p, c) if p else 0
            if how in (1, 2):
                half[c["url"]] = p if how == 2 else None
            elif how:
                if want & _series_keys(p["catno"]):
                    return p
                ok.append({"p": p, "fit": c["fit"], "keys": _series_keys(p["catno"]),
                           "years": {_year(p["released"]), _year(p["original_release"]), _year(c["date"])}})
        if not ok:
            return None
        if any(o["keys"] != ok[0]["keys"] for o in ok[1:]):          # 번호가 다른 음반이 둘: 연도가 하나만 맞으면 그것
            ok = [o for o in ok if y and y in o["years"]]
            if len(ok) != 1:
                return {"found": False, "why": WHY_MANY}
        return ok[0]["p"]

    def alone() -> dict | None:
        """머리 부분으로만 맞은 음반이 꼭 하나일 때 그것. 더 맞거나 똑같이 맞을 수 있는 다른 후보를 이번에 확인하지 못했으면 고르지 않는다."""
        url = next(iter(half), "")
        if len(half) != 1 or not half[url] or any(c["who"] and title_fit(r, c["title"]) >= 2 for _, r in heads for c in pool.values()):
            return None                 # 마지막 조건: 우리 제목의 부제가 그 사람의 다른 음반 이름이다
        told = {c["url"]: c["fit"] >= 2 or c["head"] == 2 or (c["head"] == 1 and c["who"]) for c in pool.values()}
        near = {c["url"] for c in cands} | {_slug_url(x) for x in _by_head(title, artist, names)}      # 색인에서 같은 머리로 시작하는 것
        rivals = {u for u in near if told.get(u, True)} | {u for u, x in told.items() if x}
        return None if rivals - (seen - before) else half[url]

    if by_index and not _index()[0]:
        fetch_index()
    heads, cands = heads_of(title, artist, names), pick(title, artist, names)
    if by_index:
        hit = look(cands) or alone()
        if hit:
            return hit
    for i, q in enumerate(queries(title, artist) if by_search else []):
        if len(seen) >= PAGE_MAX:       # 더 받을 페이지가 없으면 검색해도 확인하지 못한다
            break
        for c in search(q, 100 if i == SEARCH_MAX - 1 else 20):      # 마지막은 아티스트 이름뿐이라 넉넉히 받는다(답은 가볍다)
            if c["id"] not in pool:
                pool[c["id"]] = c | {"fit": title_fit(title, c["title"], artist), "near": _near(clean_title(title, artist), c["title"]),
                                     "who": who_fits(us, c["artists"]), "head": head_fit(whole, heads, c["title"])[0]}
        hit = look(sorted([c for c in pool.values() if c["url"] not in seen and c["who"] and c["fit"] >= (1 if want else 2)], key=rank))
        if hit:
            return hit
    # 남은 후보: 검색 답의 아티스트 칸에는 ECM 의 음악가만 적힌다. 거기 없어도 페이지의 연주자 목록에는 있을 수 있다
    # 머리 부분으로만 맞는 제목도 여기서 본다. 검색을 다 한 뒤라야 그 머리가 하나뿐인지 안다
    hit = look(sorted([c for c in pool.values() if c["url"] not in seen and (
        c["fit"] >= 2 or c["head"] == 2 or (want and (c["who"] or c["fit"] >= 1)))], key=rank)) or alone()
    return hit or {"found": False, "why": WHY_NONE}


# ------------------------------------------------------------ 저장·꺼내기

def _stored(ckey: str) -> tuple[dict | None, float]:
    """줄에 적힌 그대로(사흘 지난 «못 찾음»도)와 받은 때."""
    r = db.row("SELECT value, at FROM story_cache WHERE kind = 'ecm' AND key = ?", (ckey,))
    return (json.loads(r["value"]), r["at"]) if r else (None, 0.0)


def _current(v: dict | None) -> bool:
    """지금 쓸 수 있는 줄인가. 옛 판의 줄과 옛 규칙의 «못 찾음»은 아직 안 받은 것으로 센다."""
    return bool(v) and v.get("v") == V and (bool(v.get("found")) or v.get("rule") == MISS_RULE)


def _get(ckey: str) -> dict | None:
    v = story._get("ecm", ckey) if ckey else None
    return v if _current(v) else None


def _save(ckey: str, info: dict) -> dict:
    info = info | {"v": V} | ({} if info.get("found") else {"rule": MISS_RULE})      # rule 은 «못 찾음» 줄에만(«받음» 줄은 두 맥이 나눠 쓴다)
    # 받은 때는 줄의 at 에 있다. 값에 적으면 다시 확인할 때마다 «바뀜»이 된다
    old = _stored(ckey)[0] or {}
    if old.get("text_ko") and old.get("text") == info.get("text"):       # 원문이 그대로면 전의 번역을 이어 쓴다
        info |= {k: old[k] for k in story._KO if k in old}
    story._put("ecm", ckey, info)
    return info


def _shown(info: dict) -> dict:
    """화면에 줄 값. 아직 옮기지 않은 영어 글이면 까닭(why_en)을 붙인다 — 위키백과 글과 같은 방식이다."""
    if not info.get("text") or info.get("text_ko"):
        return info
    return info | {"why_en": "AI 해설을 꺼 두어 영어 원문을 보여 줍니다(설정 › 서비스)" if not story._on("ai")
                   else "아직 한국어로 옮기지 않아 영어 원문을 보여 줍니다"}


def _korean(ckey: str, info: dict | None = None, wait: float = -1) -> dict:
    """소개 글을 한국어로 옮겨 같은 줄에 덧붙인다(story._in_korean). wait: 다른 음반을 옮기는 중이면 기다릴 초(-1 = 끝까지)."""
    if not _ko_lock.acquire(timeout=wait):
        return _shown(_get(ckey) or {"found": False, "why": WHY_NONE})
    try:
        info = info or _get(ckey) or {}                       # 기다리는 사이 옮겨졌으면 그것을 쓴다
        return story._in_korean("ecm", ckey, info) if info.get("text") else info
    finally:
        _ko_lock.release()


_BOXED = re.compile(r"box|reissue", re.I)


def facts(title: str, artist: str, catno: str = "", year="", names=()) -> dict:
    """물을 앨범 하나. names = 곡 아티스트들. «2013 Boxset ECM 2316-20» 같은 번호는 이 음반의 번호가 아니라 묶음의 번호라 쓰지 않는다."""
    return {"title": title or "", "artist": artist or "", "catno": "" if _BOXED.search(catno or "") else catno or "",
            "year": str(year or ""), "names": [n for n in dict.fromkeys(names) if n and n != artist][:20]}


def album_facts(a: dict) -> dict:
    """보관함 앨범(albums 한 줄) → facts."""
    return facts(a["title"], a["album_artist"], catno_of(a), a["year"],
                 [r["artist"] for r in db.rows("SELECT DISTINCT artist FROM tracks WHERE album_id = ?", (a["id"],))])


def known(f: dict) -> dict | None:
    """받아 둔 ECM 음반 가운데 제목과 아티스트가 맞는 것 — 보관함 앨범으로 받아 둔 음반을 Apple Music 으로 틀 때 다시 묻지 않는다.
    번호가 다른 음반이 둘 맞으면 고르지 않는다."""
    mine = {_loose(_fold(clean_title(f["title"], f["artist"]))), _loose(_fold(story._cmp_core(f["title"])))} - {""}
    hits = {}
    for r in db.rows("SELECT value FROM story_cache WHERE kind = 'ecm'"):
        v = json.loads(r["value"])
        if v.get("found") and v.get("v") == V and {_loose(_fold(v["title"])), _loose(_fold(_tail(v["title"])))} & mine and who_fits(
                [f["artist"]] + f["names"], [v["artist"]] + [p["name"] for p in v["people"]]):
            if v["id"] not in hits or v.get("text_ko"):
                hits[v["id"]] = v
    return _shown(next(iter(hits.values()))) if len(hits) == 1 else None


@story._front
def lookup(f: dict, fetch: bool = True) -> dict | None:
    """앨범(facts) 하나의 ECM 정보: 저장 값 | {"found": False, "why"} | None(아직 모름·꺼 둠).
    fetch=False 면 받아 둔 것만 낸다. 아니면 없을 때 그 자리에서 찾고, 옮기지 않은 소개 글도 옮긴다(위키백과 음반 글과 같다)."""
    ckey = cache_key(f["title"], f["artist"], f["catno"])
    hit = _get(ckey)
    if not fetch or not ckey or not story._on("ecm"):
        return _shown(hit) if hit else None                   # 꺼 두어도 받아 둔 것은 보여 준다
    if hit is None:
        story._check_hold()             # 곡이 막 시작했다: 찾기를 미룬다(다른 원천과 같다)
        try:
            hit = _save(ckey, find(**f))
        except (OSError, ValueError) as e:                    # 저장하지 않는다. ServiceOff 도 ValueError 다
            log.warning("ECM 조회 실패: %s", e)
            return {"found": False, "why": WHY_FAIL}
    if not hit.get("found") or not hit.get("text") or hit.get("text_ko") or story._holding():
        return _shown(hit)              # 옮기는 일은 급하지 않다. 곡이 막 시작했으면 영어 글로 먼저 보인다
    return _korean(ckey, wait=KO_WAIT)


def recheck(f: dict) -> None:
    """받아 둔 음반을 하루에 한 번 다시 받아 본다(story.revalidate 의 한 걸음 — 그 음반의 곡이 다시 나올 때 songstore 가 부른다).
    적어 둔 주소의 페이지 하나만 받는다. 페이지가 없어졌거나 다른 음반이면 처음부터 찾는다. «못 찾음»은 사흘 규칙이 맡는다."""
    ckey = cache_key(f["title"], f["artist"], f["catno"])
    old, at = _stored(ckey) if ckey else (None, 0.0)
    if not old or not old.get("found") or time.time() - at < RECHECK or not story._on("ecm"):
        return
    story._get("ecm", ckey)             # 다시 확인 중이면 저장본을 견줄 자리(_fresh.old)에 적어 둔다
    try:
        p = page(_product_url(old["url"]), old["id"])
        if not p or (p["catno"], p["title"]) != (old["catno"], old["title"]):
            p = find(**f)
    except (OSError, ValueError) as e:
        log.warning("ECM 다시 확인 실패: %s", e)
        return
    if p.get("found"):
        info = _save(ckey, p)
        if info.get("text") and not info.get("text_ko"):
            _korean(ckey, info, KO_WAIT)


# ------------------------------------------------------------ 미리 받아 두기(뒤 스레드)

FIRST = 120.0               # 켠 뒤 처음 도는 때(초). 켤 때의 훑기·재생 이어받기와 겹치지 않게
EVERY = 6 * 3600.0
RETRY = 900.0               # 연결이 안 돼 그만둔 바퀴는 30분 뒤에 다시
KO_GAP = 20.0               # 소개 글 하나를 옮기고 쉬는 시간(초). AI 사용량을 한꺼번에 쓰지 않게
FAILS = 3                   # 잇달아 이만큼 실패하면 그 바퀴를 그만둔다(429 는 한 번에)

catno_of: Callable[[dict], str] = lambda a: a.get("catalog") or ""       # 앨범 → 음반 번호. main 이 _album_catno 를 넣는다
_quiet: Callable[[], float] = lambda: 0.0
_scanning: Callable[[], bool] = lambda: False
_scan_done: Callable[[], float | None] = lambda: None
_on_new: Callable[[], None] = lambda: None                                # 보관함 밖의 곡을 새로 받았을 때 화면에 알린다(songstore.bump)
_asked: dict[str, dict] = {}            # want 가 맡긴 것: 저장 열쇠 → facts
_mine = threading.local()               # 미리 받기 스레드면 on = True. asked = 맡긴 음반(want)을 받는 중
_left: dict[str, dict] = {}             # 색인으로 못 찾아 검색을 기다리는 앨범: 저장 열쇠 → {mark: (색인을 받은 때, facts), seen: 받아 본 페이지}
_kick = threading.Event()               # «지금 받기»
_run = {"running": False, "current": "", "phase": "", "last_error": ""}
_started = False


def library() -> dict[str, dict]:
    """보관함의 ECM 앨범: 저장 열쇠 → {facts, albums(그 열쇠를 쓰는 앨범 수)}. 새로 들인 것부터."""
    out: dict[str, dict] = {}
    for a in db.rows("SELECT * FROM albums ORDER BY added_at DESC, id"):
        catno = catno_of(a)
        if not is_ecm(a["label"], a["genre_folder"], catno):
            continue
        f = album_facts(a)
        ckey = cache_key(f["title"], f["artist"], f["catno"])
        if ckey:
            out.setdefault(ckey, {"facts": f, "albums": 0})["albums"] += 1
    return out


def status() -> dict:
    """설정 화면의 한 줄. 앨범 수로 센다(같은 음반의 디스크별 폴더는 저장본 하나를 함께 쓴다)."""
    n = {"total": 0, "found": 0, "missing": 0, "pending": 0, "translated": 0}
    rows = {r["key"]: json.loads(r["value"]) for r in db.rows("SELECT key, value FROM story_cache WHERE kind = 'ecm'")}
    for ckey, x in library().items():
        v = rows.get(ckey)
        n["total"] += x["albums"]
        if not _current(v):
            n["pending"] += x["albums"]
        elif not v.get("found"):
            n["missing"] += x["albums"]
        else:
            n["found"] += x["albums"]
            n["translated"] += x["albums"] if v.get("text_ko") else 0
    at, slugs = _index()
    return n | {"on": story._on("ecm"), "index": {"count": len(slugs), "at": at or None}} | _run


def _may() -> bool:
    """미리 받기를 한 걸음 더 해도 되나. 꺼 두었으면 False. 훑는 중·곡이 막 시작한 5초·화면 요청이 도는 동안은 기다린다."""
    while story._on("ecm"):
        left = _quiet()
        if left <= 0 and not _scanning() and not story.foreground_busy():
            return True
        time.sleep(min(max(left, 0.2), 5.0))
    return False


def want(f: dict) -> bool:
    """보관함 밖의 ECM 음반을 뒤에서 찾아 달라고 맡긴다(부르는 쪽이 ECM 음반임을 확인한 뒤). 바로 돌아온다. 저장본이 있으면 거짓."""
    ckey = cache_key(f["title"], f["artist"], f["catno"])
    if not ckey or not story._on("ecm") or _get(ckey) is not None:
        return False
    _asked[ckey] = f
    return True


def _serve_asked() -> None:
    """맡긴 음반을 받는다: 저장하면 화면에 알리고, 소개 글을 옮기면 한 번 더 알린다. 연결이 안 되면 버린다 — 그 곡이 다시 나올 때 또 맡긴다."""
    while _asked:
        ckey = next(iter(_asked))
        f = _asked.pop(ckey)
        _mine.asked = True              # 검색이 필요하면 2분을 기다리지 않고 바로 묻는다
        try:
            if _get(ckey) is not None or not _may():
                continue
            info = _save(ckey, find(**f))
        except (OSError, ValueError) as e:
            log.warning("ECM 조회 실패: «%s» %s", f["title"], e)
            continue
        finally:
            _mine.asked = False
        if info.get("found"):
            _on_new()
            if info.get("text") and not info.get("text_ko") and story._on("ai") and _may() and _korean(ckey, info).get("text_ko"):
                _on_new()


def _refresh_index(pressed: bool) -> bool:
    """색인이 없거나 7일(«지금 받기»면 하루)이 지났으면 새로 받는다. 이어서 앨범을 받아도 되면 True."""
    at = _index()[0]
    if at and time.time() - at < (INDEX_PRESS if pressed else INDEX_TTL):
        return True
    if not _may():
        return False
    try:
        fetch_index()
        return True
    except story.ServiceOff:
        return False
    except (OSError, ValueError) as e:
        log.warning("ECM 주소 목록 받기 실패: %s", e)
        _run["last_error"] = f"ECM 사이트의 음반 목록을 받지 못했습니다: {str(e)[:120]}"
        return bool(at) and getattr(e, "code", 0) != 429      # 전의 목록이 있으면 그것으로 찾는다


def _fetch_all(lib: dict[str, dict], search: bool = False, scan: float | None = None) -> bool:
    """저장본이 없는(사흘 지난 «못 찾음» 포함) 앨범을 하나씩 받는다. 끝까지 돌았으면 True.
    첫 걸음(search=False)은 색인과 페이지만 쓰고, 못 찾은 앨범은 저장하지 않고 _left 에 남긴다. 둘째 걸음(search=True)이 남은 앨범을
    검색으로 찾고 그때 «못 찾음»을 저장한다. 둘째 걸음은 오래 걸려서, 그사이 보관함을 다시 훑었거나 «지금 받기»를 누르면 물러난다."""
    fails, at = 0, _index()[0]
    for ckey, x in lib.items():
        _serve_asked()                  # 지금 듣는 곡의 음반이 먼저다
        if _get(ckey) is not None:
            _left.pop(ckey, None)
            continue
        f, left = x["facts"], _left.get(ckey)
        if not search and left and left["mark"] == (at, f):
            continue                    # 전 바퀴에 같은 색인으로 못 찾았다. 검색 차례를 기다린다
        if search and (_kick.is_set() or _scan_done() != scan):
            return True
        if not _may():
            return False
        _run["current"] = f["title"]
        seen = set(left["seen"]) if search and left else set()
        try:
            info = find(**f, by_index=not (search and left), by_search=search, seen=seen)      # 첫 걸음에서 끊긴 앨범은 색인부터
            if search or info["found"] or info["why"] != WHY_NONE:
                info = _save(ckey, info)
                _left.pop(ckey, None)
            else:
                _left[ckey] = {"mark": (at, f), "seen": seen}
            fails, _run["last_error"] = 0, ""
        except story.ServiceOff:
            return False
        except SearchRest:
            _run["last_error"] = "ECM 사이트의 검색이 잠시 막혔습니다. 30분쯤 뒤에 이어 찾습니다"
            return False
        except (OSError, ValueError) as e:
            fails += 1
            log.warning("ECM 미리 받기 실패: «%s» %s", f["title"], e)
            _run["last_error"] = f"ECM 사이트가 답하지 않았습니다: {str(e)[:120]}"
            if fails >= FAILS or getattr(e, "code", 0) == 429:
                return False
            continue
        if search and info.get("text") and not info.get("text_ko") and story._on("ai") and story.ai_status().get("ready") and _may():
            _korean(ckey, info)         # 옮기는 걸음은 이미 지났다
    return True


def _translate_all(lib: dict[str, dict], scan: float | None) -> None:
    """받아 둔 소개 글을 하나씩 옮긴다. 그사이 보관함을 다시 훑었거나 «지금 받기»를 누르면 물러난다 — 새 앨범부터 받고 이어서 옮긴다."""
    fails = 0
    for ckey, x in lib.items():
        _serve_asked()
        v = _get(ckey)
        if not v or not v.get("text") or v.get("text_ko"):
            continue
        if not _may() or not story._on("ai") or not story.ai_status().get("ready") or _kick.is_set() or _scan_done() != scan:
            return
        _run["current"] = x["facts"]["title"]
        r = _korean(ckey)
        if r.get("why_en"):
            fails += 1
            _run["last_error"] = r["why_en"]
            if fails >= 2:                  # 사용량이 찼거나 AI 연결이 풀렸다. 다음 바퀴에 다시
                return
        else:
            fails, _run["last_error"] = 0, ""
        _kick.wait(KO_GAP)


def run_once(scan: float | None = None, pressed: bool = False) -> bool:
    """한 바퀴: 색인 → 색인과 페이지로 받기 → 소개 글 옮기기 → 남은 앨범을 검색으로 찾기. 받기를 끝까지 돌았으면 True.
    검색은 몇 시간이 걸릴 수 있어 맨 뒤에 둔다. pressed: «지금 받기»로 시작했다."""
    if not story._on("ecm"):
        return True
    _run.update(running=True, phase="index", last_error="")
    try:
        lib = library()
        if not lib:
            return True
        if not _refresh_index(pressed):
            return False
        _run["phase"] = "fetch"
        if not _fetch_all(lib):
            return False
        _run["phase"] = "translate"
        _translate_all(lib, scan)
        _run.update(phase="search", current="")
        return _fetch_all(lib, True, scan)
    finally:
        _run.update(running=False, phase="", current="")


def _loop() -> None:
    story.set_background(True)
    _mine.on = True
    due, scan, first = time.monotonic() + FIRST, None, True
    while True:
        try:
            kicked = _kick.wait(5.0)
            _serve_asked()
            done = _scan_done()
            if not (kicked or time.monotonic() >= due or (not first and not _scanning() and done != scan)):
                continue
            _kick.clear()
            while _scanning():
                time.sleep(2.0)
            first, scan = False, _scan_done()
            ok = run_once(scan, kicked)
            due = time.monotonic() + (EVERY if ok else RETRY)
        except Exception:
            log.exception("ECM 미리 받기 실패")
            due = time.monotonic() + RETRY


def start(quiet: Callable[[], float], scanning: Callable[[], bool], scan_done: Callable[[], float | None],
          on_new: Callable[[], None] = lambda: None) -> None:
    """서버를 켤 때(main._startup). 뒤 스레드 하나: 켠 지 2분 뒤, 그 뒤로 6시간마다, 보관함을 다시 훑은 뒤, «지금 받기»를 눌렀을 때."""
    global _quiet, _scanning, _scan_done, _on_new, _started
    _quiet, _scanning, _scan_done, _on_new = quiet, scanning, scan_done, on_new
    if not _started:
        _started = True
        threading.Thread(target=_loop, name="ecm-fill", daemon=True).start()


def fetch_now() -> dict:
    """«지금 받기». 이미 돌고 있으면 그대로 둔다. 꺼 두었으면 ValueError."""
    if not story._on("ecm"):
        raise ValueError(story._off("ecm")["why"])
    if not _run["running"]:
        _run["last_error"] = ""
        _kick.set()
    return status() | {"running": True}
