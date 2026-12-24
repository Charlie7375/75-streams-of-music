"""곡 이야기 — 지금 나오는 곡(75 대기열의 곡)의 정보·가사·해설.

1. 곡 정보 보태기: MusicBrainz(무료, 열쇠 없음). 첫 발매일·작곡·작사·연주자·장르.
2. 가사: LRCLIB(무료, 열쇠 없음). 없는 곡이 많다.
3. AI 해설: 설정 › 서비스 «AI 연결»에서 고른 길 하나(AI_BACKENDS — Claude·ChatGPT·Gemini, API 키 또는 이 맥의 CLI 로그인).
   고르지 않았으면 AI 해설을 하지 않는다. 요금은 그 회사의 각자 계정에 붙는다.

밖으로 보내는 것: 곡 제목·아티스트·앨범·길이(세 곳 모두), 가사 해설을 고르면 가사(고른 AI 회사만).
사용자 이름은 보내지 않는다. 연락처(설정 › 서비스)를 넣었으면 MusicBrainz 에만 밝힌다(user_agent).
받은 것은 데이터베이스(story_cache)에 남겨 같은 곡은 다시 묻지 않는다.

설정 2단계(2026-12-13): 서비스마다 켜고 끈다(설정 › 서비스, config 의 use_*). 끄면 그 서비스에는 아무것도 보내지 않고
화면에 «꺼 둠»을 보인다. 이미 받아 둔 것은 그대로 보여 준다. 막는 곳은 두 겹이다: 서비스를 쓰는 함수의 맨 앞(_off),
그리고 실제로 밖에 보내는 곳(_http_json·_dg_get·_write_cli·_write_api·_write_codex·_write_openai·_write_gemini)의 _guard — 앞에서 빠뜨려도 요청은 나가지 않는다.
"""
from __future__ import annotations

import difflib
import hashlib
import http.client
import json
import logging
import os
import queue
import re
import shutil
import subprocess
import tempfile
import threading
import time
import contextlib
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from . import config, db, media

log = logging.getLogger("1975.story")

# 설정(main 의 cfg). init() 이 받아 둔다. 설정 화면에서 «바로 적용»한 값이 이 객체에 들어오므로 부를 때마다 읽는다.
_CFG = None

SERVICES = {"musicbrainz": "MusicBrainz", "lyrics": "LRCLIB", "wikipedia": "위키백과", "discogs": "Discogs",
            "ecm": "ECM 공식 사이트", "ai": "AI 해설"}


class ServiceOff(ValueError):
    """설정 › 서비스에서 끈 서비스에 보내려 했다. 요청은 나가지 않았다."""


def _on(service: str) -> bool:
    return bool(getattr(_CFG, f"use_{service}", True)) if _CFG is not None else True


def _off(service: str) -> dict:
    """끈 서비스 자리에 보일 답(저장하지 않는다)."""
    return {"found": False, "off": True, "why": f"{SERVICES[service]} 꺼 둠 — 설정 › 서비스에서 켤 수 있습니다"}


# 곡이 시작하고 5초(songstore.QUIET) 동안 화면이 저절로 부른 요청은 받아 둔 것만 낸다(2026-12-15, main._story_quiet).
# holding() 안에서 밖에 물으려 하면 Held 가 난다. BaseException 이라 원천 함수들의 «잠깐 실패» 처리(except OSError·Exception)에
# 걸리지 않고 holding() 을 쓴 곳까지 곧장 올라간다 — 그래서 묻지 못한 것이 «없음»으로 저장되지 않는다.
WAIT_WHY = "곡이 자리 잡으면 불러옵니다"
_hold = threading.local()


class Held(BaseException):
    """곡이 막 시작해 밖에 묻지 않는 동안(holding) 밖으로 나가려 했다. 요청은 나가지 않았다."""


@contextlib.contextmanager
def holding():
    _hold.on, _hold.waited = True, False
    try:
        yield
    finally:
        _hold.on = False


def waited() -> bool:
    """마지막 holding() 안에서 밖에 묻지 못한 것이 있었나(gather 처럼 일부만 기다린 답을 가리는 데 쓴다)."""
    return getattr(_hold, "waited", False)


def _holding() -> bool:
    return getattr(_hold, "on", False)


def _check_hold() -> None:
    if _holding():
        _hold.waited = True
        raise Held()


def _or_wait(fn, song: dict) -> dict:
    """holding() 안이면 밖에 묻지 못한 자리를 «곡이 자리 잡으면 불러옵니다»로 채운다(저장하지 않는다)."""
    try:
        return fn(song)
    except Held:
        _hold.waited = True
        return {"found": False, "wait": True, "why": WAIT_WHY}


def _guard(service: str) -> None:
    """밖에 보내기 바로 앞의 마지막 확인. 꺼 두었으면 보내지 않는다. 곡이 막 시작했으면(holding) 보내지 않는다."""
    _check_hold()
    if not _on(service):
        raise ServiceOff(f"{SERVICES[service]} 꺼 둠 — 설정 › 서비스에서 켤 수 있습니다")


def user_agent(contact: bool = False) -> str:
    """밖의 서비스에 우리를 밝히는 이름: «75-streams-of-music/판». 부를 때마다 만든다(연락처를 바꾸면 바로 쓴다).
    MusicBrainz 는 연락처를 적은 이름을 권하고, 없으면 더 자주 막는다(12-08: 두세 번에 한 번꼴로 503).
    그래서 MusicBrainz 에만(contact=True) 설정 › 서비스의 연락처를 «이름/판 ( 연락처 )» 꼴로 붙인다. 비었으면 이름과 판만."""
    name = re.sub(r"[^A-Za-z0-9]+", "-", config.APP_NAME).strip("-")
    c = (getattr(_CFG, "contact", "") or "").strip() if contact else ""
    return f"{name}/{config.VERSION} ( {c} )" if c else f"{name}/{config.VERSION}"


MODEL = "claude-sonnet-5-5"    # Claude 길의 기본 모델(Sonnet 5.5), 노력 «높음»
EFFORT = "high"
MB_VERSION = 3                # 곡 정보 저장 형식. 2: 트랙 크레딧·아티스트 번호·음반 번호(12-08), 3: 작곡가 번호·크레딧 이름(12-14)
ARTIST_MISS_V = 4             # 아티스트 «없음» 기록의 판. 2: 위키백과 글 제목까지, 3: 원어 이름까지, 4: 다른 나라 위키백과까지 본 결과(12-14)
MBARTIST_V = 2                # MusicBrainz 아티스트 «없음» 기록의 판. 2: 원어 이름으로도 찾아본 결과(12-14)
DG_V = 2                      # Discogs 저장 형식. 2: 음반 아티스트를 한 사람씩(artists — 쉼표가 든 이름을 쪼개지 않게, 0.5.12)
APPLE_V = 2                   # Apple 공개 검색 저장 형식(origname·applealbum). 2: 동명이인 후보·음반으로 가려내기·US 스토어 보탬·
                              # 괄호 꼬리 규칙(0.5.13). 판이 다른 «없음»만 다시 본다. 찾아 둔 것(found True)은 그대로 쓴다
MISS_TTL = 3 * 86400          # «없음»은 사흘 뒤 다시 찾아본다

SCHEMA = """
CREATE TABLE IF NOT EXISTS story_cache (
    kind  TEXT NOT NULL,     -- song | mb | lyrics | ai:<종류>
    key   TEXT NOT NULL,
    value TEXT NOT NULL,     -- JSON
    at    REAL NOT NULL,
    PRIMARY KEY (kind, key)
);
"""

STYLES = {
    "guide": ("감상 안내", "처음 듣는 사람에게 이 곡을 어떻게 들으면 좋은지 안내한다. 들을 거리(악기, 흐름, 대목)를 곡이 흘러가는 순서대로 짚는다."),
    "essay": ("음악 에세이", "이 곡을 들으며 떠오르는 마음을 짧은 수필로 쓴다. 읽는 사람에게 위로와 기쁨을 준다."),
    "work": ("작품 해설", "곡과 앨범, 작곡가와 연주자에 대해 알려진 배경을 설명한다."),
    "audio": ("오디오 관점", "녹음과 소리의 특징을 오디오 애호가의 눈으로 짚는다. 공간감, 악기 배치, 다이내믹, 녹음 시기와 방식을 본다."),
    "lyrics": ("가사 번역·해설", "가사가 한국어가 아니면 먼저 한국어로 옮긴다. 원문의 줄 나눔을 따라 뜻을 옮기고, 원문은 다시 적지 않는다. "
                              "번역 뒤에 빈 줄을 두고 가사의 뜻과 흐름을 풀어 준다. 가사가 한국어면 번역 없이 해설만 쓴다. "
                              "600자 안팎이라는 길이는 해설에만 적용하고 번역에는 적용하지 않는다."),
}

SYSTEM = """너는 «75 streams of music»의 음악 해설가다. 듣는 사람이 지금 듣는 곡에 대해 한국어로 쓴다.

문체
- 한 문장에 뜻 하나만 담는다.
- 문장은 «~다», «~이다»로 끝낸다.
- 쉬운 말로 쓴다. 전문 용어가 필요하면 짧게 풀어 준다.
- 600자 안팎, 문단 2~4개로 쓴다. 제목, 머리말, 목록, 굵은 글씨는 쓰지 않는다.

사실
- «곡 자료»에 있는 것과 널리 확인된 것만 사실로 쓴다.
- 확실하지 않은 연도, 숫자, 인물, 일화는 쓰지 않는다. 지어내느니 그 부분을 건너뛴다.
- 이 곡을 잘 모르면 아는 척하지 않는다. 곡 자료(장르, 길이, 연주자)와 들리는 것 위주로 쓴다.
- 가사 원문은 두 줄을 넘게 그대로 옮기지 않는다. 한국어 번역은 «가사 번역·해설»을 쓸 때만 한다."""

_fetch_lock = threading.Lock()     # MusicBrainz 는 1초에 한 번까지만 묻는다. 나가는 요청도 한 번에 하나다

# 화면 요청 먼저(2026-12-14). 곡 서랍(songstore)의 미리 받기는 뒤 스레드에서 같은 조회 함수를 쓴다.
# 사용자가 곡을 넘기며 보는 곡의 조회가 미리 받기 뒤에 줄을 서지 않도록, 뒤 스레드는 화면 요청이 도는 동안
# 새 조회를 시작하지 않고 기다린다(_yield). 잠금을 쥔 채로는 기다리지 않는다 — 그러면 화면 요청이 그 잠금에 막힌다.
_bg = threading.local()            # 뒤 스레드면 on = True
_fg = 0                            # 지금 도는 화면 요청 수
_fg_lock = threading.Lock()


def set_background(on: bool = True) -> None:
    _bg.on = on


def _is_bg() -> bool:
    return getattr(_bg, "on", False)


def foreground_busy() -> bool:
    return _fg > 0


# 보관함 미리 받아 두기(0.5.20, app/prefill.py): 이 안에서 부른 원천 함수는 받아서 저장만 한다.
# - 옮길 글은 옮기지 않고 later 에 (종류, 열쇠)로 적는다. 번역은 미리 받기가 따로 하나씩 한다. 그래서 약력 잠금(_translate_lock)도 쥐지 않는다.
# - 사흘 지난 «없음»도 그대로 믿는다(다시 묻는 것은 그 곡을 틀 때).
# - 같은 음반의 곡마다 똑같은 Discogs 물음은 memo 에서 답한다.
# - 새 저장본 알림(on_put)은 puts 에 모은다. 알림마다 사람 묶기를 처음부터 다시 하기 때문에 미리 받기가 모아서 알린다.
@contextlib.contextmanager
def saving(memo: dict | None = None, puts: list | None = None):
    """이 스레드에서만. with 가 주는 목록에 옮길 글이 쌓인다."""
    _bg.later, _bg.memo, _bg.puts = [], memo, puts
    try:
        yield _bg.later
    finally:
        _bg.later = _bg.memo = _bg.puts = None


def _saving() -> bool:
    return getattr(_bg, "later", None) is not None


def _give_way() -> bool:
    """이 뒤 스레드가 화면 요청에 차례를 넘겨야 하나. 화면이 바로 이 일의 답을 기다리면(_Job.wanted) 넘기지 않는다."""
    return _is_bg() and _fg > 0 and not getattr(getattr(_bg, "job", None), "wanted", False)


def _yield(limit: float = 90.0) -> None:
    """뒤 스레드만: 화면 요청이 끝날 때까지 기다린다(길어도 limit 초).
    번역 잠금을 쥐었으면(_bg.locked) 기다리지 않는다 — 화면의 약력 탭이 그 잠금을 기다리고 있으면 서로 기다린다."""
    t = time.monotonic()
    while _give_way() and not getattr(_bg, "locked", False) and time.monotonic() - t < limit:
        time.sleep(0.2)


def _front(fn):
    """화면 요청으로 세는 함수. 뒤 스레드가 부르면 세지 않는다."""
    def wrapped(*a, **kw):
        global _fg
        if _is_bg():
            return fn(*a, **kw)
        with _fg_lock:
            _fg += 1
        if not getattr(_bg, "depth", 0):
            _bg.mb_used = 0.0           # 이 요청이 MusicBrainz 를 기다린 시간(_mb_job)을 처음부터 센다
        _bg.depth = getattr(_bg, "depth", 0) + 1
        try:
            return fn(*a, **kw)
        finally:
            _bg.depth -= 1
            with _fg_lock:
                _fg -= 1
    wrapped.__name__, wrapped.__doc__ = fn.__name__, fn.__doc__
    return wrapped


_last_mb = 0.0


def init(cfg=None) -> None:
    global _CFG
    if cfg is not None:
        _CFG = cfg
    _brk.update(score=0, until=0.0, rest=0.0, failed=0.0, probing=False, asked=None)
    _lacking.clear()
    _unsure.clear()
    con = db.conn()
    con.executescript(SCHEMA)
    con.commit()


# ------------------------------------------------------------ 보관

def _norm(s: str | None) -> str:
    s = unicodedata.normalize("NFC", s or "").casefold()
    return re.sub(r"\s+", " ", re.sub(r"[\"'’`.,!?()\[\]{}:;~\-–—/]", " ", s)).strip()


def song_key(song: dict) -> str:
    raw = "|".join(_norm(song.get(k)) for k in ("artist", "album", "title"))
    return hashlib.sha1(raw.encode()).hexdigest()[:16]


# 다시 확인(revalidate) 중인 스레드: kinds = 저장본을 못 본 척할 종류, old = 그때 가려 둔 저장본, final = 새로 적은 것.
_fresh = threading.local()


def _get(kind: str, key: str) -> dict | None:
    r = db.row("SELECT value, at FROM story_cache WHERE kind = ? AND key = ?", (kind, key))
    if not r:
        return None
    v = json.loads(r["value"])
    if kind in getattr(_fresh, "kinds", ()):
        _fresh.old[(kind, key)] = v          # 원천에 다시 묻게 한다. 저장본은 견줄 때 쓴다
        return None
    if isinstance(v, dict) and v.get("found") is False and time.time() - r["at"] > MISS_TTL and not _saving():
        return None
    return v


def _old(kind: str, key: str) -> dict | None:
    """다시 확인 중이면 그때 가려 둔 저장본. 다시 확인이 아니면 None."""
    return _fresh.old.get((kind, key)) if kind in getattr(_fresh, "kinds", ()) else None


def _put(kind: str, key: str, value) -> None:
    if kind in getattr(_fresh, "kinds", ()):
        old = _fresh.old.get((kind, key))
        if isinstance(old, dict) and old.get("found") and isinstance(value, dict) and not value.get("found"):
            return                           # 다시 확인에서 «없음»이 나와도 찾아 둔 것을 지우지 않는다
        _fresh.final[(kind, key)] = value
    con = db.conn()
    con.execute("INSERT OR REPLACE INTO story_cache(kind, key, value, at) VALUES (?, ?, ?, ?)",
                (kind, key, json.dumps(value, ensure_ascii=False), time.time()))
    con.commit()
    hook = on_put
    if kind in PUT_KINDS and getattr(_bg, "puts", None) is not None:
        _bg.puts.append((kind, key))
        return
    if hook is not None and kind in PUT_KINDS:
        try:
            hook(kind, key)
        except Exception:                    # 참여 정보 채우기(app/people.py)가 실패해도 저장은 그대로다
            log.exception("저장 뒤 알림 실패: %s", kind)


# 새 저장본 알림(0.6.0): 곡 이야기가 이 종류를 새로 저장하면 on_put(kind, key) 를 부른다. app/people.py 가 참여 정보를
# 조금씩 채우는 데 쓴다(줄에 넣기만 하고 곧바로 돌아온다 — 저장하는 쪽을 늦추지 않는다).
PUT_KINDS = ("mb", "discogs", "origname", "mbartist")
on_put = None


# 주소 → 서비스(끈 서비스로는 보내지 않는다)
_HOSTS = (("musicbrainz.org", "musicbrainz"), ("lrclib.net", "lyrics"), ("wikidata.org", "wikipedia"),
          ("wikipedia.org", "wikipedia"), ("discogs.com", "discogs"), ("ecmrecords.com", "ecm"))


def _http_json(url: str, timeout: float = 10.0, ua: str | None = None):
    _check_hold()
    host = (urllib.parse.urlsplit(url).hostname or "").lower()
    for suffix, service in _HOSTS:
        if host == suffix or host.endswith("." + suffix):
            _guard(service)
    req = urllib.request.Request(url, headers={"User-Agent": ua or user_agent(), "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


# ------------------------------------------------------------ 곡 정보(MusicBrainz)

_MB = "https://musicbrainz.org/ws/2"
_BRACKETS = r"\s*[(\[（【][^)\]）】]*[)\]）】]"


# MusicBrainz 가 답하지 않을 때(0.5.20). 2026-12-24: 검색은 10~27초 뒤 503, 번호 조회는 15초 동안 답이 없어 곡 이야기가 몇 분씩 막혔다.
# - 차단기(_brk): 잇달아 답하지 않으면(503·시간 초과·연결 실패) 한동안 쉰다. 그동안 물음은 밖에 나가지 않고 바로 MBResting 으로 끝난다.
#   쉬는 시간이 끝나면 물음 하나만 떠 본다. 답하면 풀고, 안 되면 쉬는 시간을 두 배로 한다.
# - 화면 요청은 MusicBrainz 를 MB_WAIT 초까지만 기다린다(_mb_job). 일은 뒤에서 이어지고, 답이 오면 songstore 가 화면에 알린다(on_answer).
# - 답을 못 받은 것은 «없음»으로 저장하지 않는다. MBResting·MBSlow 는 OSError 라 원천 함수들이 «잠깐 실패»로 다룬다.
MB_TRIP = 4                     # 실패 점수가 이만큼이면 쉰다. 늦은 실패(MB_SLOW 초 넘게 걸림·시간 초과·연결 실패)는 2점, 빠른 503 은 1점
MB_SLOW = 5.0
MB_REST, MB_REST_MAX = 300.0, 1800.0        # 쉬는 시간(초): 5분 → 10분 → 20분 → 30분
MB_FORGET = 600.0               # 마지막 실패에서 이만큼 지났으면 점수를 처음부터 센다(잇달은 것이 아니다)
MB_TRY_FRONT = ((1.1, 2.0), 8.0)            # 화면이 부른 물음: (요청 앞의 간격들 = 시도 횟수, 한 번에 기다리는 초)
MB_TRY_BACK = ((1.1, 2.0, 3.0, 4.0), 10.0)  # 뒤 작업의 물음. 빠른 503 은 네 번까지 묻는다
MB_WAIT = 4.0                   # 화면 요청 하나가 MusicBrainz 를 기다리는 시간의 합
MB_WAIT_LATE = 0.5              # 방금 늦었거나(늦은 실패) 이미 MB_WAIT 초 넘게 답을 기다리는 중이면 화면은 이만큼만 기다린다
MB_WAIT_ASKED = 10.0            # 사람이 «곡 정보 추가 찾기»를 눌렀을 때
MB_WHY = "MusicBrainz가 지금 답하지 않습니다. 나중에 다시 받습니다"
MB_LATE = "MusicBrainz가 늦게 답하고 있습니다. 답이 오면 여기에 채웁니다"
MB_KEPT = "MusicBrainz가 지금 답하지 않습니다. 전에 받아 둔 정보를 그대로 둡니다"


class MBResting(OSError):
    """MusicBrainz 를 쉬는 중이다. 요청은 나가지 않았다."""


class MBSlow(OSError):
    """화면이 기다릴 시간이 다 됐다. 일은 뒤에서 이어지고 있다."""


# score 실패 점수 · rest 지금 쉬는 길이(0 이면 쉬지 않는다) · until 이때까지 쉰다 · failed 마지막 실패 · probing 떠 보는 물음이 나가 있다
_brk = {"score": 0, "until": 0.0, "rest": 0.0, "failed": 0.0, "probing": False, "asked": None}
_brk_lock = threading.Lock()


def mb_resting() -> float:
    """MusicBrainz 를 쉬는 중이면 남은 초(누가 떠 보는 중이면 1). 0 이면 물어도 된다."""
    with _brk_lock:
        if not _brk["rest"]:
            return 0.0
        return max(_brk["until"] - time.monotonic(), 1.0 if _brk["probing"] else 0.0, 0.0)


def _mb_why() -> str:
    """MusicBrainz 몫이 비었을 때 화면에 적을 까닭."""
    return MB_WHY if mb_resting() or _brk["score"] or _brk["rest"] else MB_LATE


def _mb_late() -> bool:
    """MusicBrainz 가 지금 늦는가: 묻고 있는 것이 MB_WAIT 초를 넘겼거나, 바로 앞의 물음이 늦게 실패했다."""
    now, t = time.monotonic(), _brk["asked"]
    return bool(t is not None and now - t >= MB_WAIT) or (_brk["score"] >= 2 and now - _brk["failed"] < MB_FORGET)


def _mb_failed(slow: bool) -> None:
    now = time.monotonic()
    with _brk_lock:
        if _brk["rest"]:                            # 떠 본 것이 안 됐다. 사람이 쉬는 중에 떠 본 것이면 쉬는 시간을 늘리지 않는다
            if now >= _brk["until"]:
                _brk["rest"] = min(_brk["rest"] * 2, MB_REST_MAX)
                _brk["until"] = now + _brk["rest"]
                log.warning("MusicBrainz 가 아직 답하지 않습니다. %d분 더 쉽니다", _brk["rest"] // 60)
            return
        if now - _brk["failed"] > MB_FORGET:
            _brk["score"] = 0
        _brk["score"] += 2 if slow else 1
        _brk["failed"] = now
        if _brk["score"] >= MB_TRIP:
            _brk.update(rest=MB_REST, until=now + MB_REST)
            log.warning("MusicBrainz 가 잇달아 답하지 않습니다. %d분 쉽니다", MB_REST // 60)


def _mb_worked() -> None:
    with _brk_lock:
        if _brk["rest"]:
            log.info("MusicBrainz 가 다시 답합니다")
        _brk.update(score=0, rest=0.0, until=0.0)


def _mb_get(path: str, **params) -> dict:
    """MusicBrainz 는 1초에 한 번까지만 받고, 넘으면 503 을 준다.
    12-08 시험에서는 1.2~1.5초 간격에도 두세 번에 한 번꼴로 503 이 왔다. 빠른 503 은 간격을 늘려 가며 다시 묻는다.
    늦은 실패(MB_SLOW 초 넘게 걸린 503·시간 초과·연결 실패)는 다시 묻지 않는다. 쉬는 중이면 묻지 않고 MBResting 을 낸다."""
    global _last_mb
    _guard("musicbrainz")
    force = getattr(getattr(_bg, "job", None), "force", False)      # 사람이 눌렀다: 쉬는 중이어도 한 번은 떠 본다
    if mb_resting() and not force:
        raise MBResting(MB_WHY)
    url = f"{_MB}/{path}?" + urllib.parse.urlencode({**params, "fmt": "json"})
    _yield()
    # 번역 잠금을 쥔 뒤 작업도 짧게 묻는다: 화면의 약력 탭이 그 잠금을 기다릴 수 있다
    gaps, timeout = MB_TRY_BACK if _is_bg() and not getattr(_bg, "locked", False) else MB_TRY_FRONT
    with _fetch_lock:
        for attempt, gap in enumerate(gaps, 1):
            if attempt > 1 and _give_way():
                raise OSError("화면 요청에 차례를 넘겼습니다")     # 다시 묻기를 그만두고 잠금을 놓는다(«잠깐 실패»로 처리되어 저장되지 않는다)
            if mb_resting() and not force:          # 잠금을 기다리는 사이 쉬기 시작했다
                raise MBResting(MB_WHY)
            probe = bool(_brk["rest"])
            _brk["probing"] = probe
            wait = gap - (time.monotonic() - _last_mb)
            if wait > 0:
                time.sleep(wait)
            t = _brk["asked"] = time.monotonic()
            try:
                out = _http_json(url, timeout=timeout, ua=user_agent(contact=True))
                _mb_worked()
                return out
            except ServiceOff:
                raise
            except urllib.error.HTTPError as e:
                if e.code < 500 and e.code != 429:          # 답은 했다(그 번호가 없다 등)
                    _mb_worked()
                    raise
                slow = time.monotonic() - t >= MB_SLOW
                _mb_failed(slow)
                if slow or probe or attempt == len(gaps) or mb_resting():
                    raise
            except (OSError, ValueError) as e:              # 시간 초과·연결 실패·알아볼 수 없는 답
                _mb_failed(True)
                raise
            except http.client.HTTPException as e:          # 답을 주다 끊었다
                _mb_failed(True)
                raise OSError(f"답이 끊겼습니다: {e!r}") from e
            finally:
                _last_mb = time.monotonic()
                _brk["probing"], _brk["asked"] = False, None
    raise RuntimeError("unreachable")


# MusicBrainz 에 기대는 일 하나: 곡 찾기 ("mb", 곡 열쇠) · 아티스트 찾기 ("mbartist", 이름) · 밴드의 주인 ("mbleader", 번호).
# 같은 일은 한 번만 한다. 화면과 곡 서랍이 같은 곡을 함께 찾으면 먼저 시작한 쪽의 답을 나눠 쓴다.
# 화면이 부른 일은 작업 스레드(_mb_worker)가 하고, 화면은 MB_WAIT 초까지만 기다린다.

class _Job:
    def __init__(self, key: tuple, fn):
        self.key, self.fn, self.done = key, fn, threading.Event()
        self.out = self.err = None
        self.wanted = self.force = False            # 화면이 답을 기다린다 · 쉬는 중이어도 떠 본다


_jobs: dict[tuple, _Job] = {}
_jobs_lock = threading.Lock()
_job_q: "queue.LifoQueue[_Job]" = queue.LifoQueue()         # 나중에 부른 것(지금 보는 곡)이 먼저다
_worker_up = False
_lacking: dict[tuple, object] = {}          # 화면이 받지 못하고 돌아간 일 → 그 함수. 답이 오면 on_answer(일의 열쇠)를 부른다
on_answer = None                            # songstore 가 넣는다(화면에 알리기)


def missed() -> int:
    """이 스레드가 지금까지 MusicBrainz 의 답을 못 받은 일의 수. 앞뒤를 견줘 그사이 빠진 것이 있는지 본다."""
    return getattr(_bg, "missed", 0)


def lacking(key: tuple) -> bool:
    return key in _lacking


def forget_lacking(key: tuple | None = None) -> None:
    """화면에 채울 것을 잊는다(key 가 없으면 모두 — 곡이 바뀌었다)."""
    with _jobs_lock:
        _lacking.clear() if key is None else _lacking.pop(key, None)


def retry_lacking() -> None:
    """화면이 받지 못한 일을 뒤에서 다시 한다(songstore 의 나중에 채우기)."""
    for key, fn in list(_lacking.items()):
        if mb_resting():
            return
        try:
            _mb_job(key, fn)
        except (OSError, ValueError):
            pass


def _run_job(job: _Job) -> None:
    _bg.job = job
    try:
        job.out = job.fn()
    except Exception as e:
        job.err = e
    finally:
        _bg.job = None
        with _jobs_lock:
            _jobs.pop(job.key, None)
            job.done.set()
            told = job.err is None and _lacking.pop(job.key, None) is not None
        if told and on_answer is not None:
            on_answer(job.key)


def _mb_worker() -> None:
    """화면이 부른 일을 하나씩 한다. 도는 동안 뒤 작업은 화면 요청이 있는 것으로 보고 비킨다."""
    global _fg
    while True:
        job = _job_q.get()
        with _fg_lock:
            _fg += 1
        try:
            _run_job(job)
        except Exception:
            log.exception("MusicBrainz 작업 실패")
        finally:
            with _fg_lock:
                _fg -= 1


def _mb_job(key: tuple, fn, force: bool = False, limit: float | None = None):
    """fn()(MusicBrainz 에 묻고 저장하는 일)의 답. 저장본이 있는지는 부르는 쪽이 먼저 본다. 화면 요청이면 이 요청에 남은 시간까지만 기다리고 MBSlow 를 낸다.
    limit: 기다릴 시간(초). 없으면 MB_WAIT 에서 이 요청이 이미 쓴 만큼을 뺀다."""
    global _worker_up
    if not _on("musicbrainz") or _holding() or getattr(_fresh, "kinds", ()) or getattr(_bg, "job", None) is not None:
        return fn()             # 묻지 않는 때 · 다시 확인(revalidate) · 이미 이런 일의 안이다
    back = _is_bg()
    try:
        if mb_resting() and not force:
            raise MBResting(MB_WHY)
        with _jobs_lock:
            job = _jobs.get(key)
            mine = job is None
            if mine:
                job = _jobs[key] = _Job(key, fn)
            job.force |= force
            job.wanted |= not back
            if mine and not back:
                _job_q.put(job)
                if not _worker_up:
                    _worker_up = True
                    threading.Thread(target=_mb_worker, name="musicbrainz", daemon=True).start()
        if back and mine:
            _run_job(job)
        elif back:
            job.done.wait(60)
        else:
            t = time.monotonic()
            used = _bg.mb_used if getattr(_bg, "depth", 0) else 0.0        # 이 요청(_front)이 이미 기다린 시간
            job.done.wait(max(0.0, min(MB_WAIT_LATE if _mb_late() else MB_WAIT, MB_WAIT - used)) if limit is None else limit)
            _bg.mb_used = used + time.monotonic() - t
        with _jobs_lock:
            if not job.done.is_set():
                if not back:
                    _lacking[key] = fn
                raise MBSlow(MB_LATE)
        if job.err is not None:
            raise job.err
        return job.out
    except ServiceOff:
        raise
    except (OSError, ValueError) as e:
        _bg.missed = missed() + 1
        if not back and not isinstance(e, MBSlow):          # MBSlow 는 위에서 적었다(그사이 끝났을 수 있어 여기서 또 적지 않는다)
            with _jobs_lock:
                _lacking[key] = fn
        raise


def _q(s: str) -> str:
    return '"' + re.sub(r'["\\]', " ", s).strip() + '"'


def _cmp(s: str | None) -> str:
    """맞춰 보기용 글자: 문장부호·기호를 모두 지운다(«…»·«–»·«·» 포함).
    저장 열쇠를 만드는 _norm 은 그대로 둔다. 바꾸면 이미 저장한 해설을 못 찾는다."""
    s = unicodedata.normalize("NFKC", s or "").casefold()
    return " ".join("".join(" " if unicodedata.category(c)[0] in "PS" else c for c in s).split())


def _cmp_core(s: str | None) -> str:
    """괄호 속 덧말을 뺀 제목. «이방인(異邦人)» → «이방인», «Goodbye (Live)» → «goodbye»."""
    return _cmp(re.sub(_BRACKETS, " ", s or "")) or _cmp(s)


def _same_album(a: str | None, b: str | None) -> bool:
    """같은 앨범인지. «吐露 (토로)»와 «토로 (吐露)»처럼 말 순서만 다른 것도 같다고 본다."""
    x, y = _cmp(a), _cmp(b)
    if not x or not y:
        return False
    return x == y or _cmp_core(a) == _cmp_core(b) or sorted(x.split()) == sorted(y.split())


def _title_fit(want: str, got: str | None) -> int:
    """제목이 얼마나 맞는지. 3: 같음, 2: 괄호 덧말만 다름, 1: 거의 같음, 0: 다름.
    1은 «have»와 «has»처럼 한두 글자만 다른 경우다. 1로는 혼자 고르지 않고, 같은 앨범에서 길이까지 맞아야 쓴다.
    숫자가 다르면(«No. 1»과 «No. 2») 거의 같아도 다른 곡이다."""
    a, b = _cmp(want), _cmp(got)
    if not a or not b:
        return 0
    if a == b:
        return 3
    if _cmp_core(want) == _cmp_core(got):
        return 2
    # 클래식: TIDAL 은 작곡가·막·편곡자를 붙여 준다. «Falla: La vida breve, Act II: Danse espagnole No. 1
    # (Arr. Kreisler for Violin & Piano)»가 MusicBrainz 에서는 «La vida breve: Danse Espagnole»다(12-08 확인).
    # 한쪽 제목의 낱말이 모두 다른 쪽에 들어 있으면 «거의 같음»(1)이다. 1이라서 길이까지 맞아야 쓴다.
    ta, tb = set(a.split()), set(b.split())
    for part, whole in ((_cmp_core(got), ta), (_cmp_core(want), tb)):
        words = set(part.split())
        if words and len(part.replace(" ", "")) >= 4 and words <= whole:
            return 1
    if re.findall(r"\d+", a) != re.findall(r"\d+", b):
        return 0
    return 1 if difflib.SequenceMatcher(None, a, b).ratio() >= 0.85 else 0


def _artist_ids(name: str) -> list[str]:
    """이름으로 MusicBrainz 아티스트를 찾는다. 별칭·로마자 표기도 본다.
    TIDAL 은 한국 가수를 «Park Hyo Shin»처럼 로마자로 준다. MusicBrainz 녹음 검색의 artist 칸은 별칭을 보지 않아서 못 찾았다.
    아티스트 검색은 별칭을 본다(12-08 확인: Park Hyo Shin → 박효신, Kim Dong Ryul → 김동률)."""
    key = _norm(name)
    hit = _get("mbartist", key)
    if hit is not None and hit.get("alt") and multi_name(name):
        hit = None          # 여러 사람 이름의 «원어 이름»으로 찾은 번호는 엉뚱한 음악가의 것이다(0.6.1): 원어 이름 없이 다시 찾는다
    if hit is not None and (hit.get("found") or hit.get("v") == MBARTIST_V):
        return hit.get("ids") or []       # 옛 판의 «없음»은 원어 이름으로 한 번 다시 찾는다
    return _mb_job(("mbartist", key), lambda: _ask_artist(name, key))


def _ask_artist(name: str, key: str) -> list[str]:
    def search(n: str) -> list[str]:
        want, ids = _cmp(n), []
        for a in _mb_get("artist", query=_q(n), limit="5").get("artists", []):
            names = [a.get("name"), a.get("sort-name")]
            for al in a.get("aliases") or []:
                names += [al.get("name"), al.get("sort-name")]
            # «Bonaventura, Daniele Di» 같은 정렬용 이름도 낱말 순서만 다르면 같은 이름이다
            if (a.get("score") or 0) >= 90 and any(
                    x and (_cmp(x) == want or sorted(_cmp(x).split()) == sorted(want.split())) for x in names):
                ids.append(a["id"])
        return ids

    ids, alt = search(name), None
    if not ids:
        alt = original_name(name)         # Apple Music 이 한글로 적어 준 이름의 원어 이름(«안드라스 쉬프» → «András Schiff»)
        if alt:
            ids = search(alt)
    out = {"found": bool(ids), "ids": ids[:3], "v": MBARTIST_V} | ({"alt": alt} if alt else {})
    _put("mbartist", key, out)
    return out["ids"]


# ------------------------------------------------------------ 원어 이름(Apple 공개 검색)
#
# Apple Music 앱은 이 나라 스토어의 표기로 이름을 준다(한국: «안드라스 쉬프», «페넬라 험프리스»). MusicBrainz·위키데이터에는
# 그 한글 표기가 없는 음악가가 많아 곡 정보도 약력도 못 찾았다(예: 안드라스 쉬프).
# Apple 의 공개 검색(itunes.apple.com/search, 열쇠 없음)에 그 이름을 물으면 같은 음악가의 원어 이름을 준다(12-14 시험:
# András Schiff · Fenella Humphreys · Plínio Fernandes · Novus Quartet). 음악가가 하나만 나올 때만 쓴다(«존 윌리엄스»는 다섯이라 안 쓴다).
# 밖으로 보내는 것: 아티스트 이름 하나(Apple). «Apple Music 앱» 연결을 켠 사람만, MusicBrainz 에서 그 이름을 못 찾았을 때만 묻는다.

_apple_lock = threading.Lock()
_last_apple = 0.0
_store: str | None = None
APPLE_GAP = 2.0                 # Apple 공개 검색 요청 사이 간격(초)
APPLE_CANDS = 3                 # 같은 이름의 음악가가 여럿일 때 음반 목록을 볼 후보 수(검색 결과 순서대로)


def _store_country() -> str:
    """이 맥의 지역(AppleLocale «ko_KR» → KR). 모르면 US."""
    global _store
    if _store is None:
        try:
            loc = subprocess.run(["/usr/bin/defaults", "read", "-g", "AppleLocale"], capture_output=True, text=True, timeout=3).stdout
        except (OSError, subprocess.SubprocessError):
            loc = ""
        m = re.search(r"_([A-Z]{2})", loc)
        _store = m.group(1) if m else "US"
    return _store


def _apple_hit(kind: str, key: str) -> dict | None:
    """Apple 저장본(origname·applealbum). 판(APPLE_V)이 다른 «없음»은 없는 것으로 본다 — 새 규칙으로 다시 찾는다."""
    hit = _get(kind, key)
    if hit is not None and not hit.get("found") and hit.get("v") != APPLE_V:
        return None
    return hit


def _apple_get(path: str, params: dict, what: str, timeout: float = 10.0) -> dict | None:
    """Apple 공개 검색 한 번. 요청 사이 APPLE_GAP 초. 실패하면 None(잠깐의 실패는 저장하지 않게 부른 쪽이 그냥 물러난다)."""
    global _last_apple
    _yield()
    _check_hold()                       # 간격 기다리기 전에(holding 이면 기다리지 않고 물러난다)
    with _apple_lock:
        wait = APPLE_GAP - (time.monotonic() - _last_apple)
        if wait > 0:
            time.sleep(wait)
        try:
            return _http_json(f"https://itunes.apple.com/{path}?" + urllib.parse.urlencode(params), timeout=timeout)
        except (urllib.error.URLError, OSError, ValueError) as e:
            log.warning("%s 실패 (%s)", what, e)
            return None
        finally:
            _last_apple = time.monotonic()


# 여러 사람을 한 줄에 적은 이름(«A, B & C», «A feat. B», «A with B», «A x B»). 0.6.1: 이런 이름을 Apple 에 물으면 우연히 한 명만 나온
# 엉뚱한 음악가(«Bobo Stenson, Anders Jormin, Jon Fält» → French Montana, «Chick Corea, Miroslav Vitous & Roy Haynes» →
# Jack DeJohnette)를 원어 이름으로 저장했다(12-17 실제 보관함). «·»는 넣지 않는다 — 한글·일본어 음역은 한 사람을 «·»로 잇기도 한다.
_MULTI_NAME = re.compile(r"[,，、;；/&＆+]|\s(?:and|with|feat\.?|ft\.|featuring|x|×|vs\.?)\s", re.I)


def multi_name(name: str | None) -> bool:
    """여러 사람 이름인가(구분자가 하나라도 있으면). 원어 이름을 묻지도, 저장본을 믿지도 않는다. people 의 묶기 규칙도 이것을 쓴다."""
    return bool(_MULTI_NAME.search(unicodedata.normalize("NFC", name or "")))


def original_name(name: str) -> str | None:
    """이 나라 표기로 적힌 음악가 이름의 원어 이름. 모르거나 여럿이면 None. 결과는 저장한다(«없음»은 사흘 뒤 다시 묻는다).
    여럿이면 앞의 APPLE_CANDS 명을 후보(cands)로 적어 둔다 — apple_album 이 음반으로 가려낸다(0.5.13).
    여러 사람 이름(multi_name)이면 묻지 않고 None — 예전에 저장한 답도 읽지 않는다(0.6.1)."""
    key = _norm(name)
    if not key or multi_name(name) or not (_CFG and getattr(_CFG, "use_apple_music", False)):
        return None
    hit = _apple_hit("origname", key)
    if hit is not None:
        return hit.get("name") or None
    d = _apple_get("search", {"term": name, "country": _store_country(), "entity": "musicArtist", "limit": "5"},
                   f"원어 이름 찾기: {name}")
    if d is None:
        return None
    hits = [x for x in d.get("results") or [] if x.get("artistName")]
    one = hits[0] if len(hits) == 1 else None
    alt = one["artistName"] if one and _norm(one["artistName"]) != key else None
    cands = [{"id": x["artistId"], "name": x["artistName"]} for x in hits if x.get("artistId")][:APPLE_CANDS]
    _put("origname", key, {"found": bool(one), "name": alt, "id": one.get("artistId") if one else None,
                           "cands": cands, "v": APPLE_V})
    return alt


# 음반 제목 견주기. Apple 은 싱글·EP 제목 끝에 « - Single»을, 다시 낸 음반에 «(Remastered)»·«[2012 Remastered]»·«(Deluxe Edition)»
# 같은 괄호 꼬리를 붙인다. 정확히 같은 제목(exact)을 먼저 보고, 없을 때만 괄호 꼬리를 뗀 제목(tail)이 같은 음반이 하나뿐이면 쓴다.
_SINGLE_TAIL = re.compile(r"\s*-\s*(single|ep)\s*$", re.I)
_PAREN_TAIL = re.compile(r"\s*[(\[][^()\[\]]*[)\]]\s*$")


def _album_title(s: str | None, tail: bool = False) -> str:
    s = _SINGLE_TAIL.sub("", s or "")
    if tail:
        while (t := _SINGLE_TAIL.sub("", _PAREN_TAIL.sub("", s))) != s:
            s = t
    return _norm(s)


def _pick_album(rows: list, album: str) -> tuple[dict | None, str]:
    """음반 목록에서 album 과 맞는 것: (음반, «exact»|«tail»). 없으면 (None, «»), 꼬리를 뗀 제목이 같은 것이 여럿이면 (None, «many»)."""
    rows = [x for x in rows if x.get("wrapperType") == "collection" and x.get("collectionName")]
    want = _album_title(album)
    exact = [x for x in rows if want and _album_title(x["collectionName"]) == want]
    if exact:
        return exact[0], "exact"
    want = _album_title(album, tail=True)
    tails = list({x.get("collectionId") or x["collectionName"]: x for x in rows
                  if want and _album_title(x["collectionName"], tail=True) == want}.values())
    if len(tails) == 1:
        return tails[0], "tail"
    return None, "many" if tails else ""


def _album_out(x: dict, how: str, by: str, store: str) -> dict:
    """맞은 음반을 화면용으로. 이름·제목은 Apple 이 준 그대로(KR 스토어면 «김광석»처럼 한글)."""
    label = re.sub(r"^\s*[℗©]\s*\d{4}\s*", "", x.get("copyright") or "").strip()
    return {"found": True, "title": x.get("collectionName") or "", "artist": x.get("artistName") or "",
            "date": (x.get("releaseDate") or "")[:10], "tracks": x.get("trackCount") or 0, "label": label,
            "genre": x.get("primaryGenreName") or "", "url": (x.get("collectionViewUrl") or "").split("?")[0],
            "match": how, "by": by, "store": store, "v": APPLE_V}


def _albums_of(aid, album: str) -> list | None:
    d = _apple_get("lookup", {"id": str(aid), "entity": "album", "limit": "200", "country": _store_country()},
                   f"Apple 음반 정보 찾기: {album}", timeout=12.0)
    return None if d is None else d.get("results") or []


def _album_by_cands(who: str, album: str, on: dict) -> dict | None:
    """같은 이름의 음악가가 여럿(«김광석» 셋, 12-17): 앞의 APPLE_CANDS 명의 음반 목록을 차례로 보고, 이 음반을 가진 후보가
    정확히 하나일 때만 쓴다. 정확히 같은 제목을 가진 후보를 먼저 세고, 없을 때만 꼬리를 뗀 제목으로 센다. 둘 이상이면 고르지 않는다.
    고른 후보는 origname 에 적어(by «album») 다음부터 이름 검색을 다시 하지 않는다. 실패하면 None(저장하지 않는다)."""
    got = []
    for c in (on.get("cands") or [])[:APPLE_CANDS]:
        rows = _albums_of(c["id"], album)
        if rows is None:
            return None
        x, how = _pick_album(rows, album)
        if x:
            got.append((c, x, how))
    pool = [g for g in got if g[2] == "exact"] or got
    if len(pool) != 1:
        why = (f"같은 이름의 음악가 {len(pool)}명이 이 음반 제목을 가지고 있어 고르지 않았습니다" if pool
               else f"같은 이름의 음악가 {len(on.get('cands') or [])}명의 음반 목록에 이 음반이 없습니다")
        log.info("Apple 음반 정보 «%s — %s»: %s", who, album, why)
        return {"found": False, "why": why, "v": APPLE_V}
    c, x, how = pool[0]
    key = _norm(who)
    if not on.get("found") or on.get("by") == "album":            # «하나만 나온» 음악가의 저장본은 건드리지 않는다
        alt = c["name"] if _norm(c["name"]) != key else None
        _put("origname", key, on | {"found": True, "id": c["id"], "name": alt, "by": "album", "v": APPLE_V})
    log.info("Apple 음반 정보 «%s — %s»: 같은 이름 %d명 가운데 음반으로 가려냄(번호 %s, %s)",
             who, album, len(on.get("cands") or []), c["id"], how)
    return _album_out(x, how, "album", _store_country())


def _album_us(who: str, album: str, on: dict) -> dict | None:
    """이 나라 스토어에 그 이름의 음악가가 없을 때의 보탬: US 스토어 음반 검색(KR 스토어는 음반·곡 검색이 늘 0건이다, 12-17 실측).
    제목이 맞고, 음반 아티스트 이름이 소스 이름이나 이미 아는 원어 이름과 같을 때만 쓴다(제목만 같다고 고르지 않는다)."""
    d = _apple_get("search", {"term": f"{who} {album}", "country": "US", "entity": "album", "limit": "5"},
                   f"Apple 음반 찾기(US): {album}")
    if d is None:
        return None
    names = {_name_key(n) for n in (who, on.get("name")) if n}
    rows = [x for x in d.get("results") or [] if _name_key(x.get("artistName")) in names]
    x, how = _pick_album(rows, album)
    if not x:
        return {"found": False, "why": "Apple(US)에서 이름과 제목이 함께 맞는 음반을 찾지 못했습니다", "v": APPLE_V}
    return _album_out(x, how, "us", "US")


def apple_album(song: dict) -> dict:
    """Apple 공개 검색에 적힌 음반 정보(발매일·곡 수·레이블·장르). MusicBrainz·위키백과에 없는 음반(새 음반·클래식)에 쓴다
    그 음악가의 음반 목록에서 제목이 같은 것을 고른다.
    - 이름 검색에 음악가가 하나: 그 음악가의 음반 목록(전과 같다). 요청 1+1번.
    - 여럿(동명이인): 앞의 3명의 음반 목록으로 가려낸다(_album_by_cands). 요청 최대 1+3번.
    - 없음: US 스토어 음반 검색(_album_us). 요청 1+1번.
    밖으로 보내는 것: 아티스트 이름, 음반 제목(US 검색만), Apple 의 아티스트 번호(Apple). «Apple Music 앱» 연결을 켠 사람만 묻는다."""
    album = song.get("album") or ""
    who = _first_artist(song.get("album_artist") or song.get("artist") or "")
    # 첫 사람으로 줄였는데도 여러 사람 이름(«A x B»·«A + B» 따위)이면 묻지도, 예전 원어 이름 저장본을 읽지도 않는다(0.6.1)
    if not album or not who or multi_name(who) or not (_CFG and getattr(_CFG, "use_apple_music", False)):
        return {"found": False}
    ckey = f"{_norm(who)}|{_norm(album)}"
    hit = _apple_hit("applealbum", ckey)
    if hit is not None:
        return hit
    original_name(who)                                   # 아티스트 번호·후보를 받아 둔다(저장돼 있으면 묻지 않는다)
    on = _apple_hit("origname", _norm(who))
    if on is None:                                       # 이름 검색이 잠깐 실패했다: 저장하지 않고 물러난다
        return {"found": False}
    if on.get("found") and on.get("by") != "album" and on.get("id"):
        rows = _albums_of(on["id"], album)
        if rows is None:
            return {"found": False}
        x, how = _pick_album(rows, album)
        out = _album_out(x, how, "one", _store_country()) if x else {"found": False, "v": APPLE_V}
    else:
        out = (_album_by_cands if on.get("cands") else _album_us)(who, album, on)
        if out is None:
            return {"found": False}
    _put("applealbum", ckey, out)
    return out


def _from_album(title: str, album: str, length: float, ids: list[str]) -> tuple[dict | None, str]:
    """앨범의 트랙 목록에서 고른다. 녹음 이름이 화면 제목과 달라도 찾는다.
    예: TIDAL «Wild Flower»는 MusicBrainz 에서 트랙 이름은 «Wild Flower», 녹음 이름은 «야생화»다.
    예: 파일 제목 «...and the Darkness have not overcome it...», MusicBrainz «… and the Darkness has not overcome it…»."""
    who = " OR ".join(f"arid:{i}" for i in ids)
    core_album = re.sub(_BRACKETS, " ", album).strip() or album
    rels = _mb_get("release", query=f"release:{_q(core_album)} AND ({who})", limit="10").get("releases", [])
    rels = [r for r in rels if _same_album(album, r.get("title"))][:2]
    if not rels:
        return None, f"MusicBrainz에서 «{album}» 앨범을 찾지 못했습니다. 아티스트는 등록되어 있습니다"
    for r in rels:
        picks: dict[str, tuple[int, bool, dict]] = {}
        for m in _mb_get(f"release/{r['id']}", inc="recordings").get("media") or []:
            for t in m.get("tracks") or []:
                rec = t.get("recording") or {}
                fit = max(_title_fit(title, t.get("title")), _title_fit(title, rec.get("title")))
                ms = t.get("length") or rec.get("length")
                close = bool(length and ms and abs(ms / 1000 - length) <= 3)
                if rec.get("id") and (fit >= 2 or (fit == 1 and close)):
                    picks[rec["id"]] = max(picks.get(rec["id"], (0, False, rec)), (fit, close, rec), key=lambda p: p[:2])
        if picks:
            top = max(p[:2] for p in picks.values())
            same = [p[2] for p in picks.values() if p[:2] == top]
            if len(same) == 1:
                return same[0], ""
            return None, f"MusicBrainz «{album}» 앨범에서 이 곡과 맞는 트랙이 여럿이라 고르지 않았습니다"
    return None, f"MusicBrainz «{album}» 앨범에서 이 곡과 맞는 트랙을 찾지 못했습니다"


def _first_artist(artist: str) -> str:
    """«Keith Jarrett, Charlie Haden»처럼 여럿이면 첫 사람으로 찾고, 앨범·길이로 고른다."""
    return re.split(r"\s*(?:,|&|/|;| and | feat\.? | with )\s*", artist, maxsplit=1)[0] or artist


_MB_INC = "artist-credits+releases+release-groups+work-rels+work-level-rels+artist-rels+genres+tags"


def musicbrainz(song: dict, force: bool = False) -> dict:
    """곡 하나를 MusicBrainz 에서 찾는다(_find_song). 답을 못 받았으면 temporary=True 와 까닭을 주고 저장하지 않는다.
    화면이 부른 것이면 MB_WAIT 초까지만 기다린다. force: 사람이 눌렀다 — 쉬는 중이어도 한 번은 떠 보고, 조금 더 기다린다."""
    key = song_key(song)
    hit = _song_hit(key)
    if hit is not None:
        return hit
    if not song.get("title") or not (song.get("artist") or song.get("album_artist")):
        return {"found": False, "why": "제목이나 아티스트가 없음"} if _on("musicbrainz") else _off("musicbrainz")
    try:
        return _mb_job(("mb", key), lambda: _find_song(song, key), force, MB_WAIT_ASKED if force else None)
    except (OSError, ValueError) as e:
        old = _get("mb", key)
        return old if old and old.get("found") else _mb_busy(e)


def _song_hit(key: str) -> dict | None:
    """곡의 저장본 가운데 그대로 쓸 것. 옛 판(크레딧·음반 번호 없음)으로 저장된 곡은 한 번 다시 묻는다(None)."""
    hit = _get("mb", key)
    if hit is None or (hit.get("found") and hit.get("v") != MB_VERSION):
        return None
    if not hit.get("found") and "도 찾지 못했습니다" in (hit.get("why") or "") and hit.get("av") != MBARTIST_V:
        return None         # 아티스트를 못 찾아 «없음»이던 곡: 원어 이름으로 찾게 된 뒤 한 번 다시 묻는다(12-14)
    return hit


def _find_song(song: dict, key: str) -> dict:
    """확신이 없으면 found=False. 답을 못 받으면 던진다.

    순서: 아티스트(별칭 포함)를 먼저 찾고, 그 아티스트의 녹음을 제목으로 찾는다.
    없거나 다른 앨범 것뿐이면 앨범의 트랙 목록에서 고른다. 중간에 MusicBrainz 가 답하지 않으면 «없음»으로 저장하지 않는다."""
    hit = _song_hit(key)
    if hit is not None:
        return hit              # 줄을 서는 사이 다른 쪽이 받았다
    hit = _get("mb", key)
    if hit is not None and hit.get("found") and hit.get("v") == 2 and hit.get("id") and _on("musicbrainz"):
        # 판 2 → 3(작곡가 번호, 12-14): 곡은 이미 골랐으니 그 녹음만 한 번 다시 받는다. 못 받으면 옛 것을 그대로 보여 준다.
        rec = _mb_get(f"recording/{hit['id']}", inc=_MB_INC)
        out = _mb_summary(rec) | {k: hit[k] for k in ("album_match", "album") if k in hit}
        _put("mb", key, out)
        return out
    if not _on("musicbrainz"):
        return hit if hit and hit.get("found") else _off("musicbrainz")   # 받아 둔 것(옛 판이라도)은 보여 준다
    title, artist = song.get("title") or "", song.get("artist") or song.get("album_artist") or ""
    core_title = re.sub(_BRACKETS, " ", title).strip() or title
    first = _first_artist(artist)
    album, length = song.get("album") or "", song.get("length") or 0

    def on_album(r: dict) -> bool:
        return bool(album) and any(_same_album(album, x.get("title")) for x in r.get("releases") or [])

    def rank(r: dict) -> float:
        s = float(r.get("score") or 0) + _title_fit(title, r.get("title"))   # 같은 제목이 덧말 붙은 제목보다 앞선다
        if on_album(r):
            s += 20
        if length and r.get("length") and abs(r["length"] / 1000 - length) <= 5:
            s += 10
        return s

    # «Simon & Garfunkel»·«Earth, Wind & Fire»처럼 «&»·쉼표가 든 진짜 이름이 있다. 그 이름의 아티스트가 MusicBrainz 에
    # 있으면 전체 이름으로 찾는다(12-14 실측: 첫 사람 «Simon»으로 찾다가 Paul Simon 의 다른 녹음을 집었고, 약력도 Paul Simon 이
    # «확실»로 나왔다). 없으면(«Keith Jarrett, Charlie Haden») 지금처럼 첫 사람으로 찾는다.
    ids = _artist_ids(artist) if first != artist else []
    if ids:
        first = artist
    else:
        ids = _artist_ids(first)
    who = "(" + " OR ".join(f"arid:{i}" for i in ids) + ")" if ids else f"artist:{_q(first)}"
    found = _mb_get("recording", query=f"recording:{_q(core_title)} AND {who}", limit="25").get("recordings", [])
    good = [r for r in found if (r.get("score") or 0) >= 85 and _title_fit(title, r.get("title")) >= 2]
    best = max(good, key=rank) if good else None
    why = ""
    if ids and album and not (best and on_album(best)):
        # 이 앨범의 녹음을 못 찾았으면 앨범의 트랙 목록에서 고른다. 거기도 없으면 다른 음반의 같은 곡을 쓴다.
        from_album, why = _from_album(title, album, length, ids)
        best = from_album or best
    if not best:
        if not ids:
            why = f"MusicBrainz에서 이 곡을 찾지 못했습니다. 아티스트 «{first}»도 찾지 못했습니다"
        elif not album:
            why = "MusicBrainz에서 이 곡을 찾지 못했습니다. 아티스트는 등록되어 있습니다"
        out = {"found": False, "why": why or "맞는 곡을 찾지 못함", "av": MBARTIST_V}
        _put("mb", key, out)
        return out
    rec = _mb_get(f"recording/{best['id']}", inc=_MB_INC)
    out = _mb_summary(rec)
    # 같은 앨범에 실린 녹음을 못 찾았으면 다른 음반(편집 음반·실황)의 같은 곡일 수 있다.
    # 작곡·작사(작품 정보)는 그대로 맞지만, 발매일·연주자는 다른 녹음의 것일 수 있다.
    out["album_match"] = on_album(rec)
    mine = [r for r in rec.get("releases") or [] if album and _same_album(album, r.get("title"))]
    mine.sort(key=lambda r: r.get("date") or "9999")
    if mine:
        rg = mine[0].get("release-group") or {}
        out["album"] = {"title": mine[0].get("title"), "date": mine[0].get("date") or "", "rg": rg.get("id"),
                        "first": rg.get("first-release-date") or "", "type": rg.get("primary-type") or ""}
    _put("mb", key, out)
    return out


def _mb_busy(e: Exception) -> dict:
    """답을 못 받았다. 저장하지 않는다. MusicBrainz 가 다시 답하면 곡 서랍이 채운다(songstore._catch_up)."""
    return {"found": False, "temporary": True, "why": str(e) if isinstance(e, ServiceOff) else _mb_why()}


_ROLE = {"composer": "작곡", "lyricist": "작사", "writer": "작사·작곡", "arranger": "편곡",
         "producer": "프로듀서", "engineer": "엔지니어", "recording": "녹음", "mix": "믹스",
         "mastering": "마스터링", "conductor": "지휘", "orchestrator": "관현악 편곡"}


_INSTR = {"piano": "피아노", "violin": "바이올린", "viola": "비올라", "cello": "첼로", "double bass": "더블베이스",
          "bass": "베이스", "bass guitar": "베이스 기타", "electric bass guitar": "베이스 기타", "guitar": "기타",
          "acoustic guitar": "어쿠스틱 기타", "electric guitar": "일렉트릭 기타", "drums (drum set)": "드럼", "drums": "드럼",
          "percussion": "타악기", "synthesizer": "신시사이저", "keyboard": "건반", "organ": "오르간", "saxophone": "색소폰",
          "tenor saxophone": "테너 색소폰", "alto saxophone": "알토 색소폰", "soprano saxophone": "소프라노 색소폰",
          "trumpet": "트럼펫", "trombone": "트롬본", "flute": "플루트", "clarinet": "클라리넷", "oboe": "오보에",
          "harp": "하프", "accordion": "아코디언", "bandoneon": "반도네온", "vibraphone": "비브라폰", "strings": "현악",
          "lead vocals": "리드 보컬", "background vocals": "코러스", "vocals": "보컬", "harmonica": "하모니카"}
_MADE = ("producer", "engineer", "recording", "mix", "mastering")     # 트랙 크레딧에서 «제작»으로 묶는 역할


def _mb_summary(rec: dict) -> dict:
    credits: dict[str, list[str]] = {}

    def add(role: str, name: str) -> None:
        if name and name not in credits.setdefault(role, []):
            credits[role].append(name)

    performers: list[str] = []
    played: dict[str, list[str]] = {}      # 트랙 크레딧: 역할 → 이름들
    made: dict[str, list[str]] = {}

    def credit(group: dict, role: str, name: str) -> None:
        if name and name not in group.setdefault(role, []):
            group[role].append(name)

    for c in rec.get("artist-credit") or []:
        credit(played, "아티스트", (c.get("artist") or {}).get("name") or c.get("name") or "")
    for rel in rec.get("relations") or []:
        t, a = rel.get("type") or "", (rel.get("artist") or {}).get("name") or ""
        if rel.get("target-type") == "artist":
            if t in ("instrument", "vocal", "performer"):
                for what in rel.get("attributes") or [("보컬" if t == "vocal" else "연주")]:
                    credit(played, _INSTR.get(what, what), a)
            elif t in _MADE:
                credit(made, _ROLE.get(t, t), a)
            elif t in _ROLE:
                credit(played, _ROLE[t], a)
            elif t in ("performing orchestra", "orchestra"):
                credit(played, "오케스트라", a)
        elif rel.get("target-type") == "work" and t == "performance":
            for wr in (rel.get("work") or {}).get("relations") or []:
                if wr.get("target-type") == "artist" and wr.get("type") in _ROLE:
                    credit(played, _ROLE[wr["type"]], (wr.get("artist") or {}).get("name") or "")
    for rel in rec.get("relations") or []:
        t, a = rel.get("type") or "", (rel.get("artist") or {}).get("name") or ""
        if rel.get("target-type") == "artist":
            if t in ("instrument", "vocal", "performer"):
                what = ", ".join(rel.get("attributes") or []) or ("보컬" if t == "vocal" else "")
                p = f"{a} ({what})" if what else a
                if p not in performers:
                    performers.append(p)
            elif t in _ROLE:
                add(_ROLE[t], a)
            elif t in ("performing orchestra", "orchestra"):
                add("오케스트라", a)
        elif rel.get("target-type") == "work" and t == "performance":
            work = rel.get("work") or {}
            add("작품", work.get("title") or "")
            for wr in work.get("relations") or []:
                if wr.get("target-type") == "artist" and wr.get("type") in _ROLE:
                    add(_ROLE[wr["type"]], (wr.get("artist") or {}).get("name") or "")
    releases = sorted((r for r in rec.get("releases") or [] if r.get("date")), key=lambda r: r["date"])
    genres = [g["name"] for g in sorted(rec.get("genres") or [], key=lambda g: -g.get("count", 0))][:5]
    # 작곡가 약력(12-14)에 쓸 작곡가의 MusicBrainz 번호. 작품(work)에 적힌 «composer», 없으면 «writer»(작사·작곡).
    by_role: dict[str, list[dict]] = {"composer": [], "writer": []}
    for rel in rec.get("relations") or []:
        if rel.get("target-type") == "work" and rel.get("type") == "performance":
            for wr in (rel.get("work") or {}).get("relations") or []:
                a = wr.get("artist") or {}
                if wr.get("target-type") == "artist" and wr.get("type") in by_role and a.get("id") \
                        and all(x["id"] != a["id"] for x in by_role[wr["type"]]):
                    by_role[wr["type"]].append({"name": a.get("name") or "", "id": a["id"]})
    ac = [c for c in rec.get("artist-credit") or [] if (c.get("artist") or {}).get("id")]
    return {
        "found": True,
        "id": rec.get("id"),
        "url": f"https://musicbrainz.org/recording/{rec.get('id')}",
        "title": rec.get("title"),
        "artist": "".join(c.get("name", "") + c.get("joinphrase", "") for c in rec.get("artist-credit") or []),
        "artist_ids": [c["artist"]["id"] for c in ac],
        "artist_names": [c.get("name") or c["artist"].get("name") or "" for c in ac],   # 번호와 짝을 이룬 크레딧 이름
        "composers": by_role["composer"] or by_role["writer"],
        "first_release": rec.get("first-release-date") or (releases[0]["date"] if releases else ""),
        "releases": [{"title": r.get("title"), "date": r.get("date"), "country": r.get("country")} for r in releases[:5]],
        "credits": credits,
        "v": MB_VERSION,
        "track_credits": {"played": [[k, v] for k, v in played.items()], "made": [[k, v] for k, v in made.items()]},
        "performers": performers[:20],
        "genres": genres,
    }


# ------------------------------------------------------------ 가사(LRCLIB)

def lyrics(song: dict) -> dict:
    key = song_key(song)
    hit = _get("lyrics", key)
    if hit is not None:
        return hit
    if not _on("lyrics"):
        return _off("lyrics")
    title, artist = song.get("title") or "", song.get("artist") or song.get("album_artist") or ""
    if not title or not artist:
        return {"found": False, "why": "제목이나 아티스트가 없음"}
    params = {"track_name": title, "artist_name": artist}
    if song.get("album"):
        params["album_name"] = song["album"]
    if song.get("length"):
        params["duration"] = str(int(round(song["length"])))
    got = None
    try:
        got = _http_json("https://lrclib.net/api/get?" + urllib.parse.urlencode(params))
    except urllib.error.HTTPError as e:
        if e.code != 404:
            return {"found": False, "why": f"LRCLIB 오류 {e.code}", "temporary": True}
    except (urllib.error.URLError, OSError, ValueError) as e:
        return {"found": False, "why": f"LRCLIB 연결 실패: {e}", "temporary": True}
    if not got:
        try:   # 앨범·길이가 달라도 제목과 아티스트가 같은 곡을 찾아본다
            core_title = re.sub(r"\s*[(\[（【][^)\]）】]*[)\]）】]", " ", title).strip() or title
            cands = _http_json("https://lrclib.net/api/search?" + urllib.parse.urlencode(
                {"track_name": core_title, "artist_name": artist}))
        except (urllib.error.URLError, OSError, ValueError):
            cands = []
        length = song.get("length") or 0
        cands = [c for c in cands or [] if c.get("plainLyrics") or c.get("instrumental")]
        if length:
            cands = [c for c in cands if not c.get("duration") or abs(c["duration"] - length) <= 5]
        got = cands[0] if cands else None
    if not got or not (got.get("plainLyrics") or got.get("instrumental")):
        out = {"found": False, "why": "가사를 찾지 못함"}
    else:
        out = {"found": True, "instrumental": bool(got.get("instrumental")),
               "plain": got.get("plainLyrics") or "", "synced": got.get("syncedLyrics") or "",
               "source": "LRCLIB"}
    _put("lyrics", key, out)
    return out


# ------------------------------------------------------------ 아티스트 약력·앨범 정보(위키백과)
#
# 아티스트 정보를 위키백과에서 가져온다. 한국어 글이 있으면 그대로, 영어판뿐이면 한국어로 옮긴다.
# «아티스트 약력 · 앨범 정보 · 트랙 크레딧»으로 보여 준다.
# - 아티스트 약력: 한국어 위키백과는 글 전체(소제목 포함), 영어판은 머리글만 가져와 AI 로 옮긴다(해설과 같은 길).
# - 앨범 정보: 위키백과에 그 음반 글이 있으면 같은 방식으로 보여 준다.
# 같은 이름의 다른 것(Whale → 고래·스웨덴 밴드)을 집지 않으려고 위키데이터에서 MusicBrainz 번호(아티스트 P434, 음반 P436)가
# 달린 항목만 받는다.
# 아티스트 약력은 한국어·영어 글이 없으면 다른 나라 위키백과의 머리글을 옮겨 보여 준다(예: Giovanni Guidi 는
# 이탈리아어·독일어·프랑스어 글만 있다). 앨범 정보는 그대로 한국어·영어 글만 본다.
# 아티스트·작곡가의 한국어 글이 짧으면(SHORT_KO) 영어판 머리글을 옮겨 대신 보여 준다(0.5.11). 저장본은 영어판의 꼴이고 짧은
# 한국어 글은 short 칸에 남긴다. 아직 옮기지 못했으면 그 한국어 글을 보여 준다 — 어느 쪽을 보일지는 _shown 한 곳이 정한다.
# 밖으로 보내는 것: 아티스트 이름·MusicBrainz 번호(위키데이터·위키백과), 외국어 글(고른 AI, 번역할 때만).

_WD = "https://www.wikidata.org/w/api.php"
WIKI_MAX = 9000             # 한국어 글 전체는 이만큼(글자)까지
INTRO_MAX = 2400            # 외국어 머리글은 이만큼까지(번역할 분량)
SHORT_KO = 200              # 한국어 약력이 이만큼(공백 포함 글자 수)이 안 되면 영어판을 본다
KO_RATE = 0.5               # 영어 글을 옮기면 글자 수가 절반은 된다고 본다(173건 실측 0.47~0.88배, 가운데 0.66). 그래도 더 길어질 때만 옮긴다
OTHER_LANGS = ("it", "de", "fr", "es", "ja", "no", "sv", "da", "nl", "pt", "pl", "fi")   # 한국어·영어 다음에 볼 위키백과
OTHER_TRY = 3               # 그 가운데 글이 있는 곳을 셋까지 읽어 머리글이 가장 긴 것을 쓴다
LANG_NAME = {"ko": "한국어", "en": "영어", "it": "이탈리아어", "de": "독일어", "fr": "프랑스어", "es": "스페인어", "ja": "일본어",
             "no": "노르웨이어", "sv": "스웨덴어", "da": "덴마크어", "nl": "네덜란드어", "pt": "포르투갈어", "pl": "폴란드어",
             "fi": "핀란드어"}
_SKIP_SECTIONS = ("각주", "외부 링크", "같이 보기", "참고 문헌", "참고 자료", "주석", "출처", "음반 목록", "음반", "디스코그래피",
                  "수상", "수상 및 후보", "필모그래피", "출연 작품", "출연", "출연작", "저서", "공연", "콘서트")

TRANSLATE_SYSTEM = """너는 번역가다. 외국어(영어·이탈리아어·독일어 등) 위키백과·음반사의 음악가·음반 소개글을 한국어로 옮긴다.

- 원문에 있는 내용만 옮긴다. 보태거나 빼지 않는다. 평을 달지 않는다.
- 한 문장에 뜻 하나만 담는다. 긴 문장은 나눈다. 문장은 «~다», «~이다»로 끝낸다.
- 사람·악단·음반·곡 이름은 원어 그대로 둔다. 널리 쓰는 한글 표기가 있는 이름만 한글로 적는다.
- 문단 나눔은 원문을 따른다. 제목, 머리말, 목록, 굵은 글씨, 각주 번호는 쓰지 않는다.
- 번역문만 내놓는다."""

_wiki_lock = threading.Lock()      # 위키데이터·위키백과는 잇달아 물으면 429 를 준다(12-08 시험: 연달아 20번쯤에서 막힘)
_last_wiki = 0.0


def _wiki_get(url: str) -> dict:
    global _last_wiki
    _check_hold()                       # 간격 기다리기 전에(holding 이면 기다리지 않고 물러난다)
    with _wiki_lock:
        for attempt in (1, 2, 3):
            wait = 1.0 - (time.monotonic() - _last_wiki)
            if wait > 0:
                time.sleep(wait)
            try:
                return _http_json(url, timeout=12.0)
            except urllib.error.HTTPError as e:
                if e.code != 429 or attempt == 3:
                    raise
                time.sleep(min(float(e.headers.get("Retry-After") or 5), 20))
            finally:
                _last_wiki = time.monotonic()
    raise RuntimeError("unreachable")


def _wd(**params) -> dict:
    return _wiki_get(_WD + "?" + urllib.parse.urlencode({**params, "format": "json"}))


def _claim(entity: dict, prop: str) -> list:
    out = []
    for c in (entity.get("claims") or {}).get(prop) or []:
        v = ((c.get("mainsnak") or {}).get("datavalue") or {}).get("value")
        if v is not None:
            out.append(v)
    return out


def _wiki_qid(lang: str, title: str) -> str | None:
    """그 제목의 위키백과 글(넘겨주기를 따라간다)이 가리키는 위키데이터 항목 번호. 동음이의 문서는 받지 않는다."""
    d = _wiki_get(f"https://{lang}.wikipedia.org/w/api.php?" + urllib.parse.urlencode(
        {"action": "query", "titles": title, "redirects": "1", "prop": "pageprops", "format": "json"}))
    for page in ((d.get("query") or {}).get("pages") or {}).values():
        pp = page.get("pageprops") or {}
        if "disambiguation" not in pp and pp.get("wikibase_item"):
            return pp["wikibase_item"]
    return None


def _wd_entity(name: str, mbids: list[str], prop: str = "P434", others: bool = False) -> dict | None:
    """위키데이터 항목(한국어·영어 위키백과 글 제목이 들어 있다. others 면 OTHER_LANGS 의 글 제목도).
    MusicBrainz 번호가 있으면 그 번호가 달린 항목만 받는다. 없으면 이름으로 찾되, 음악가 항목이 하나뿐일 때만 받는다.
    한국어·영어 글이 있는 항목을 먼저 보고, 하나도 없을 때만 다른 나라 글만 있는 항목을 본다(그전 결과를 바꾸지 않는다)."""
    qids: list[str] = []
    for mbid in mbids:
        hits = _wd(action="query", list="search", srsearch=f"haswbstatement:{prop}={mbid}", srlimit="2")
        qids += [h["title"] for h in (hits.get("query") or {}).get("search") or []]
    if not mbids and name:
        for lang in ("ko", "en"):
            hits = _wd(action="wbsearchentities", search=name, language=lang, uselang=lang, type="item", limit="6")
            qids += [h["id"] for h in hits.get("search") or [] if h.get("id") not in qids]
    if not mbids and name and not qids:
        # 위키데이터 이름표에 없는 표기다(2026-12-14: Apple Music 이 준 «안드라스 쉬프»는 한국어 위키백과 글 제목인데
        # 위키데이터 이름 찾기에는 안 나왔다). 그 이름의 위키백과 글(넘겨주기 포함)이 가리키는 항목을 보고,
        # 아래의 «MusicBrainz 번호가 달린 음악가 항목이 하나뿐» 조건은 그대로 건다.
        # (위키데이터 전체 글 찾기는 쓰지 않는다 — 이름이 비슷한 다른 사람을 집을 수 있다.)
        for lang in ("ko", "en"):
            q = _wiki_qid(lang, name)
            if q and q not in qids:
                qids.append(q)
    if not qids:
        return None
    sites = ["kowiki", "enwiki"] + ([f"{lang}wiki" for lang in OTHER_LANGS] if others else [])
    ents = _wd(action="wbgetentities", ids="|".join(qids[:10]), props="sitelinks|claims",
               sitefilter="|".join(sites)).get("entities") or {}
    good, more = [], []
    for q in qids[:10]:
        e = ents.get(q) or {}
        ids = [v for v in _claim(e, prop) if isinstance(v, str)]
        if ids and (not mbids or set(ids) & set(mbids)) and e.get("sitelinks"):
            (good if set(e["sitelinks"]) & {"kowiki", "enwiki"} else more).append(e)
    good = good or more
    if not good or (not mbids and len(good) > 1):
        return None
    return good[0]


def _wd_date(v) -> str:
    """위키데이터 날짜 → «1986-11-03»(정밀도에 따라 «1986-11», «1986»)."""
    if not isinstance(v, dict) or not v.get("time"):
        return ""
    m = re.match(r"[+-](\d{4})-(\d{2})-(\d{2})", v["time"])
    if not m:
        return ""
    prec = v.get("precision") or 11
    return m.group(1) if prec <= 9 else f"{m.group(1)}-{m.group(2)}" if prec == 10 else "-".join(m.groups())


def _wd_facts(e: dict) -> list[list[str]]:
    """출생·사망(사람), 결성·해체(악단). 장소 이름은 한국어 → 영어 순으로 찾는다."""
    rows = [("출생", "P569", "P19"), ("사망", "P570", "P20"), ("결성", "P571", "P740"), ("해체", "P576", None)]
    places = {}
    want = []
    for _, _, pp in rows:
        for v in _claim(e, pp)[:1] if pp else []:
            if isinstance(v, dict) and v.get("id"):
                want.append(v["id"])
    if want:
        labels = _wd(action="wbgetentities", ids="|".join(want), props="labels", languages="ko|en").get("entities") or {}
        for q, ent in labels.items():
            lb = ent.get("labels") or {}
            places[q] = (lb.get("ko") or lb.get("en") or {}).get("value") or ""
    out = []
    for label, dp, pp in rows:
        date = next((d for d in map(_wd_date, _claim(e, dp)) if d), "")
        place = next((places.get(v.get("id"), "") for v in (_claim(e, pp) if pp else []) if isinstance(v, dict)), "")
        if date or (place and label in ("출생", "결성")):
            out.append([label, " · ".join(x for x in (date, place) if x)])
    return out


def _clip(text: str, limit: int) -> str:
    text = re.sub(r"\n{3,}", "\n\n", (text or "").strip())
    if len(text) <= limit:
        return text
    cut = text[:limit]
    end = max(cut.rfind("다.\n"), cut.rfind("다. "), cut.rfind(". "), cut.rfind(".\n"), cut.rfind("\n"))
    return (cut[:end + 1] if end > limit * 0.5 else cut).rstrip() + " …"


def _wiki_text(lang: str, title: str, whole: bool) -> str:
    """위키백과 글. whole 이면 글 전체(소제목은 «== 제목 ==» 줄로 남는다), 아니면 머리글만."""
    params = {"action": "query", "prop": "extracts", "explaintext": "1", "redirects": "1", "titles": title, "format": "json"}
    if whole:
        params["exsectionformat"] = "wiki"
    else:
        params["exintro"] = "1"
    d = _wiki_get(f"https://{lang}.wikipedia.org/w/api.php?" + urllib.parse.urlencode(params))
    text = next(iter(((d.get("query") or {}).get("pages") or {}).values()), {}).get("extract") or ""
    if not whole:
        return _clip(text, INTRO_MAX)
    # 목록뿐인 절(각주·음반 목록 등)은 뺀다. 평문으로는 읽을 수 없다.
    keep, skip_level = [], 0
    for line in text.split("\n"):
        m = re.match(r"^(={2,})\s*(.+?)\s*=+\s*$", line)
        if m:
            level = len(m.group(1))
            if skip_level and level > skip_level:
                continue
            skip_level = level if m.group(2) in _SKIP_SECTIONS else 0
            if skip_level:
                continue
            line = "\n" + line
        elif skip_level:
            continue
        keep.append(line)
    # 본문도 아래 소제목도 없는 소제목은 뺀다(«음악 활동» 아래 «2007~2008»처럼 아래 소제목이 있으면 둔다).
    lines = [ln for ln in keep if ln.strip()]
    out = []
    for i, ln in enumerate(lines):
        m = re.match(r"^\s*(={2,})", ln)
        if m:
            nxt = re.match(r"^\s*(={2,})", lines[i + 1]) if i + 1 < len(lines) else None
            if i + 1 >= len(lines) or (nxt and len(nxt.group(1)) <= len(m.group(1))):
                continue
        out.append(ln)
    return _clip("\n".join(out), WIKI_MAX)


def _wiki_url(lang: str, title: str) -> str:
    return f"https://{lang}.wikipedia.org/wiki/" + urllib.parse.quote(title.replace(" ", "_"))


def _wiki_page(e: dict, name: str, sure: bool, others: bool = False) -> dict:
    """위키데이터 항목 → 보여 줄 글. 한국어 글이 있으면 전체, 없으면 영어 머리글(번역은 나중에).
    others 면 둘 다 없을 때 다른 나라 글의 머리글을 쓴다(글이 있는 곳을 OTHER_TRY 곳까지 읽어 가장 긴 것)."""
    links = e.get("sitelinks") or {}
    urls = {lang: _wiki_url(lang, links[site]["title"])
            for lang, site in (("ko", "kowiki"), ("en", "enwiki")) if (links.get(site) or {}).get("title")}

    def page(lang: str, title: str, text: str, urls: dict) -> dict:
        return {"found": True, "name": name or re.sub(r"\s*\([^)]*\)$", "", title),   # 이름을 모르면 글 제목(«… (musician)»은 뗀다)
                "lang": lang, "title": title, "text": text, "at": time.time(), "url": urls[lang], "urls": urls, "sure": sure}

    for lang, site in (("ko", "kowiki"), ("en", "enwiki")):
        title = (links.get(site) or {}).get("title")
        if not title:
            continue
        text = _wiki_text(lang, title, whole=lang == "ko")
        if len(text) < 40:
            continue
        return page(lang, title, text, urls)
    if others:
        best = None
        for lang in [x for x in OTHER_LANGS if (links.get(f"{x}wiki") or {}).get("title")][:OTHER_TRY]:
            title = links[f"{lang}wiki"]["title"]
            text = _wiki_text(lang, title, whole=False)
            if len(text) >= 40 and (best is None or len(text) > len(best[2])):
                best = (lang, title, text)
        if best:
            return page(best[0], best[1], best[2], urls | {best[0]: _wiki_url(best[0], best[1])})
    return {"found": False}


def _short_ko(info: dict) -> bool:
    return bool(info.get("found")) and info.get("lang") == "ko" and len(info.get("text") or "") < SHORT_KO


def _fuller(info: dict) -> dict:
    """짧은 한국어 약력을 영어판 머리글로 바꾼 값(번역은 _in_korean 이 한다). 한국어 글은 short 칸에 남긴다.
    영어판이 없거나 옮겨도 더 길어지지 않으면 한국어 글 그대로, «영어판을 보았다»는 표시(en_seen)만 붙인다."""
    url = (info.get("urls") or {}).get("en")
    if url:
        title = urllib.parse.unquote(url.split("/wiki/", 1)[-1]).replace("_", " ")        # _wiki_url 의 거꾸로
        text = _wiki_text("en", title, whole=False)
        if len(text) * KO_RATE > len(info["text"]):
            return info | {"lang": "en", "title": title, "text": text, "url": url, "at": time.time(),
                           "short": {k: info[k] for k in ("title", "text", "url")}}
    return info | {"en_seen": True}


def _shown(info: dict) -> dict:
    """약력 저장본에서 지금 보여 줄 글. 영어판으로 바꾼 약력인데 번역이 아직 없으면 짧은 한국어 글(제목·주소·말도 한국어판).
    저장본을 바로 읽는 곳도 이것을 지난다(saved_bio)."""
    out = {k: v for k, v in info.items() if k not in ("short", "en_seen")}
    return out | {"lang": "ko"} | info["short"] if info.get("short") and not info.get("text_ko") else out


def saved_bio(akey: str) -> dict | None:
    """받아 둔 약력에서 보여 줄 글. 밖에 묻지 않는다. 없으면 None. 위키백과를 꺼 두었을 때와 app/people.py 가 쓴다."""
    info = _get("artist", akey)
    return _shown(info) if info and info.get("found") else None


_JOIN = re.compile(r"\s*(?:,|;|/|&| feat\.? | with )\s*")
ARTIST_MAX = 4                # 함께 적힌 사람은 앞에서 넷까지 본다(12-14: 셋 → 넷, 사람마다 따로 보여 준다)
COMPOSER_MAX = 2              # 작곡가는 앞에서 둘까지(12-14)


def _artist_names(song: dict) -> list[str]:
    """찾아볼 이름들. 여럿이 함께한 곡(«A, B», «A & B»)은 전체 이름 다음에 한 사람씩 차례로 본다.
    (예: «Daniele di Bonaventura & Giovanni Guidi» — 앞사람 글이 없으면 뒷사람이라도 보여 준다)"""
    out = []
    for raw in (song.get("artist"), song.get("album_artist")):
        raw = (raw or "").strip()
        if not raw or _norm(raw) in ("various artists", "va", "여러 아티스트"):
            continue
        for n in [raw] + [p for p in _JOIN.split(raw) if p][:ARTIST_MAX]:
            if n and n not in out:
                out.append(n)
    return out[:2 + ARTIST_MAX]


def _one_person(name: str) -> bool:
    """«A & B»처럼 여럿을 이은 이름이 아니라 한 사람(한 악단)의 이름인가."""
    return bool(name) and len([p for p in _JOIN.split(name) if p]) == 1


# 약력 탭(아티스트·작곡가)이 볼 사람들(2026-12-14).
# «계획»은 밖에 묻지 않고 만든다: 차례로 볼 대상 (이름, MusicBrainz 번호 또는 None, 사람 자리)과 사람들 [(이름, 번호)].
# 사람 자리는 «사람들» 목록의 몇 번째인지다. 전체 이름(«A & B»)·앨범 아티스트처럼 한 사람이 아닌 대상은 자리가 없다(None).
# 같은 이름의 음악가가 여럿이다(Whale: 한국 가수·스웨덴 밴드, MALO: 한국 재즈 가수·미국 밴드 — 12-08 시험에서 틀린 쪽이 나왔다).
# 그래서 곡을 MusicBrainz 에서 찾았을 때는 그 곡에 적힌 번호를 쓰고(확실), 못 찾았을 때는 그 이름의 음악가가
# MusicBrainz 에 하나뿐일 때만 쓴다(이름으로 찾음 → 화면에 «확인 필요»).

def _plan_artists(song: dict, mb: dict, extra=()) -> tuple[list, list]:
    """아티스트 약력의 계획. 전체 이름을 먼저 보고(진짜 듀오·그룹 이름 «Simon & Garfunkel»은 그 글이 있다),
    없으면 한 사람씩. MusicBrainz 에서 곡을 찾았으면 크레딧의 사람별 번호를 쓴다. 크레딧이 하나면 적힌 이름 그대로
    («Earth, Wind & Fire»를 쪼개지 않는다).
    extra: 소스에 빠진 공동 연주자(Discogs 음반 아티스트, _artist_more — 0.5.12). 사람들 끝에 이름으로 보탠다(번호 없음)."""
    names = _artist_names(song)
    ids = (mb.get("artist_ids") or [])[:ARTIST_MAX] if mb.get("found") else []
    if ids and names:
        whole = mb.get("artist") or names[0]
        credited = mb.get("artist_names") or []
        if len(credited) != len(mb.get("artist_ids") or []):
            # 판 2 저장본(크레딧 이름 없음): 이름을 쪼개 짝이 맞을 때만 쓰고, 아니면 비워 두어 위키백과 글 제목을 쓴다
            parts = [p for p in _JOIN.split(whole) if p]
            credited = parts if len(parts) == len(mb.get("artist_ids") or []) else []
        people = [(whole if len(ids) == 1 else credited[n] if n < len(credited) else "", i) for n, i in enumerate(ids)]
        people += [(n, None) for n in extra]
        return [(n, i, s) for s, (n, i) in enumerate(people)], people
    first = names[0] if names else ""
    parts = [p for p in _JOIN.split(first) if p][:ARTIST_MAX]
    people = [(p, None) for p in parts] if len(parts) > 1 else [(first, None)] if first else []
    plan = [(n, None, next((s for s, (p, _) in enumerate(people) if p == n), None)) for n in names]
    for n in extra:
        people.append((n, None))
        plan.append((n, None, len(people) - 1))
    return plan, people


_CJOIN = re.compile(r"\s*(?:,|;|/|&|＆|、| and | und | et )\s*")


def _latin(s: str) -> bool:
    return all("LATIN" in unicodedata.name(c, "") for c in s if c.isalpha())


def _composer_split(raw: str) -> list[str]:
    """작곡가 태그를 사람들로 나눈다. «Brahms, Johannes»(성, 이름: 라틴 글자, 쉼표 하나, 앞이 한 낱말)는 한 사람이다.
    쪼개면 «Brahms»라는 이름의 다른 음악가를 집을 수 있다. «김동률, 이적»처럼 한글은 사람들로 본다."""
    if raw.count(",") == 1 and not re.search(r";|/|&|＆|、| and | und | et ", raw):
        last, first = (x.strip() for x in raw.split(","))
        if last and first and " " not in last and len(first.split()) <= 3 and _latin(raw):
            return [raw]
    return [p for p in _CJOIN.split(raw) if p]


def _same_name(a: str | None, b: str | None) -> bool:
    """같은 이름인가: 문장부호·괄호 덧말(«András Schiff (piano)»)을 빼고, 낱말 순서만 다른 것도 같다고 본다."""
    x, y = _cmp_core(a), _cmp_core(b)
    return bool(x) and (x == y or sorted(x.split()) == sorted(y.split()))


def _performer_names(song: dict, mb: dict) -> list[str]:
    """작곡가와 견줄 연주자 이름들: 곡의 아티스트·연주자 태그와 MusicBrainz 크레딧. 앨범 아티스트는 넣지 않는다
    (작곡가를 앨범 아티스트로 적는 음반이 있다 — 넣으면 작곡가 탭이 사라진다)."""
    out: list[str] = []
    for raw in (song.get("artist") or song.get("album_artist"), song.get("performer"), mb.get("artist") if mb.get("found") else ""):
        raw = (raw or "").strip()
        if raw:
            out += [raw] + [p for p in _JOIN.split(raw) if p]
    return out + (list(mb.get("artist_names") or []) if mb.get("found") else [])


def _plan_composers(song: dict, mb: dict) -> tuple[list, list]:
    """작곡가 약력의 계획. 연주자와 같은 사람은 뺀다(싱어송라이터의 곡에는 작곡가 탭이 없다).
    MusicBrainz 에서 곡을 찾았고 작곡 크레딧이 있으면 그 번호(확실), 아니면 곡 정보의 작곡가 이름(파일 태그·Apple Music).
    한글 이름(Apple Music «요하네스 브람스»)은 아티스트와 같은 길로 원어 이름을 찾는다(_artist_ids → original_name)."""
    performers = _performer_names(song, mb)
    if mb.get("found") and mb.get("composers"):
        ids = set(mb.get("artist_ids") or [])
        people = [(c.get("name") or "", c["id"]) for c in mb["composers"]
                  if c.get("id") and c["id"] not in ids and not any(_same_name(c.get("name"), p) for p in performers)]
        people = people[:COMPOSER_MAX]
        return [(n, i, s) for s, (n, i) in enumerate(people)], people
    raw = re.sub(r"\s+", " ", re.sub(_BRACKETS, " ", song.get("composer") or "")).strip()   # «Brahms (1833-1897)»
    if not raw or any(_same_name(raw, p) for p in performers):
        return [], []
    parts = _composer_split(raw)
    keep = [p for p in parts if not any(_same_name(p, q) for q in performers)]
    people = [(p, None) for p in keep[:COMPOSER_MAX]]
    if len(parts) == 1:
        return [(raw, None, 0)], [(raw, None)]
    # 연주자가 섞여 있으면(«A & 연주자») 전체 이름으로는 찾지 않는다
    plan = ([(raw, None, None)] if len(keep) == len(parts) else []) + [(n, None, s) for s, (n, _) in enumerate(people)]
    return plan, people


def _resolve(name: str, mbid: str | None):
    """찾을 열쇠: (보관 열쇠, 이름, MusicBrainz 번호들, 확실한가). 같은 이름이 여럿이라 고르지 않으면 None."""
    if mbid:
        return f"mb:{mbid}", name, [mbid], True
    try:
        found = _artist_ids(name)
    except Exception:           # MusicBrainz 가 답하지 않거나 꺼 두었다: 위키데이터에 이름으로 묻는다(후보가 하나일 때만 받는다)
        found = []              # 그렇게 못 찾은 것은 «없음»이 아니다(_artist_info 가 저장하지 않는다)
    if len(found) > 1:
        return None
    return _norm(name), name, found, False


def _find(akey: str, name: str, mbids: list[str], sure: bool, note) -> tuple[dict, str, str, dict | None]:
    """한 사람(한 악단)의 글: (글, 보관 열쇠, 밴드 이름 또는 "", 밴드 주인의 노트 또는 None). 밴드 글이 없으면 밴드 이름의 주인
    (MusicBrainz 구성원 가운데 «eponymous»)의 글을 쓴다(예: Nik Bärtsch's Ronin — 위키백과에는 Nik Bärtsch 글만 있다).
    그 주인의 사람 노트(note, 0.5.12)가 있으면 노트를 함께 주고, 책만 보이는 노트면 위키백과에 묻지 않는다."""
    info = _artist_info(akey, name, mbids, sure)
    if info.get("found") or not (sure and mbids):
        return info, akey, "", None
    try:
        lead = _band_leader(mbids[0])
        if lead:
            n = note(lead["name"], lead["id"])
            lead_info = {} if n and not n["wiki"] else _artist_info(f"mb:{lead['id']}", lead["name"], [lead["id"]], True)
            if n or lead_info.get("found"):
                return lead_info if lead_info.get("found") else {"found": True, "name": lead["name"]}, f"mb:{lead['id']}", name, n
    except (urllib.error.URLError, OSError, ValueError) as ex:
        log.warning("밴드 주인 약력 조회 실패: %s (%s)", name, ex)
    return info, akey, "", None


class _TranslateLock:
    """같은 글을 두 번 번역하지 않게 하는 잠금. 미리 받아 두기(saving)는 옮기지 않으므로 쥐지 않는다 — 화면이 연 약력 탭이 기다리지 않게."""

    def __init__(self):
        self._lock = threading.Lock()

    def __enter__(self):
        if not _saving():
            self._lock.acquire()
            _bg.locked = True

    def __exit__(self, *a):
        if not _saving():
            _bg.locked = False
            self._lock.release()


_translate_lock = _TranslateLock()
_KO = ("text_ko", "model", "via")       # 번역에 딸린 칸


def _same_page_ko(akey: str, info: dict) -> dict:
    """같은 글(말·제목·원문이 같음)이 다른 열쇠에 이미 옮겨져 있으면 그 번역. 한 사람의 글이 이름과 «mb:번호»에 따로 저장된다.
    옮기기 바로 앞에서만 찾는다(글 주소가 든 줄만 읽는다 — 약력 600건에 3ms)."""
    for r in db.rows("SELECT value FROM story_cache WHERE kind = 'artist' AND key != ? AND instr(value, ?)",
                     (akey, f'"{info.get("url") or ""}"')):
        v = json.loads(r["value"])
        if v.get("text_ko") and all(v.get(k) == info.get(k) for k in ("lang", "title", "text")):
            return {k: v[k] for k in _KO if k in v}
    return {}


def _in_korean(kind: str, ckey: str, info: dict) -> dict:
    """외국어(영어·이탈리아어 등) 글이면 한국어로 옮겨 저장한다. 옮기지 못하면 원문과 까닭을 돌려준다."""
    if info.get("lang") in (None, "", "ko") or info.get("text_ko"):
        return info
    src = "영어 글 대신 짧은 한국어 글" if info.get("short") else f"{LANG_NAME.get(info['lang'], '외국어')} 원문"
    old = _old(kind, ckey)
    if old and old.get("text_ko") and old.get("text") == info.get("text"):
        # 다시 확인: 원문이 그대로면 번역을 다시 하지 않고 전의 번역을 쓴다
        ready = {k: old[k] for k in _KO if k in old}
    else:
        ready = _same_page_ko(ckey, info) if kind == "artist" else {}
    if ready:
        info = info | ready
        _put(kind, ckey, info)
        return info
    if _saving():
        _bg.later.append((kind, ckey))
        return info                     # 미리 받아 두기: 옮기기는 나중에 하나씩
    if info.get("short") and _holding():
        return info                     # 곡이 막 시작했다: 옮기기는 미루고 받아 둔 짧은 한국어 글을 보여 준다
    if not _on("ai"):
        return info | {"why_en": f"AI 해설을 꺼 두어 {src}을 보여 줍니다(설정 › 서비스)"}
    if not ai_status().get("ready"):
        return info | {"why_en": f"AI 연결이 준비되지 않아 {src}을 보여 줍니다(설정 › 서비스)"}
    _check_hold()                       # 곡이 막 시작했으면(holding) 옮기기도 미룬다
    try:
        prompt = f"아래 글을 한국어로 옮겨라.\n\n{info['text']}"
        text, model, used, via = _ai_write(prompt, TRANSLATE_SYSTEM)
    except ValueError as e:
        return info | {"why_en": f"한국어로 옮기지 못해 {src}을 보여 줍니다: {e}"}
    info = info | {"text_ko": text, "model": model, "via": via}
    _put(kind, ckey, info)
    log.info("%s 글 번역: %s · %s (%s)", "ECM 소개" if kind == "ecm" else "위키백과", info.get("title"), model, used)
    return info


@_front
def artist(key: str, who: int | None = None) -> dict:
    """곡(key)의 아티스트 약력. 여럿이 함께한 곡이면 첫 사람의 글 + others(나머지 사람들의 자리와 이름).
    who 가 있으면 그 자리의 한 사람 글(화면이 others 를 하나씩 받는다, 12-14)."""
    song = _get("song", key)
    if not song:
        return {"found": False, "why": "곡 정보를 먼저 읽어야 합니다"}
    if not _artist_names(song):
        return {"found": False, "why": "아티스트 이름이 없습니다"}
    mb = _get("mb", key) or {}
    plan, people = _plan_artists(song, mb, _artist_more(song, _get("discogs", key), mb))
    return _people_tab("아티스트", plan, people, who, _artist_names(song), song)


@_front
def composer(key: str, who: int | None = None) -> dict:
    """곡(key)의 작곡가 약력(클래식은 작곡가 글도 본다). 아티스트 약력과 같은 길·같은 안전장치.
    작곡가가 없거나 모두 연주자와 같으면 none=True(화면에 작곡가 탭을 만들지 않는다)."""
    song = _get("song", key)
    if not song:
        return {"found": False, "why": "곡 정보를 먼저 읽어야 합니다"}
    mb = _get("mb", key) or {}
    plan, people = _plan_composers(song, mb)
    if not people:
        return {"found": False, "none": True, "why": "이 곡에는 연주자와 다른 작곡가 정보가 없습니다"}
    src = "mb" if people[0][1] else "tag"           # 작곡가를 어디서 알았나: MusicBrainz 작곡 크레딧 | 곡 정보의 작곡가 이름
    return _people_tab("작곡가", plan, people, who, [], song) | {"from": src, "from_tag": _tag_from(song) if src == "tag" else ""}


def everyone(fn, key: str, still=lambda: True) -> dict:
    """약력 탭 하나를 다 받아 둔다: 첫 사람, 그리고 함께 적힌 사람마다(곡 서랍의 미리 받기·다시 확인이 쓴다)."""
    d = fn(key)
    for o in d.get("others") or []:
        _yield()
        if not still():
            break
        fn(key, o["i"])
    return d


# 사람 노트(0.5.12, app/notes.py): 내가 읽은 책에서 모은 노트가 있는 사람은 그 글을 먼저 보인다.
# 노트에 wiki 표시가 없으면 책만 보인다 — 위키백과에 묻지도 옮기지도 않고, 받아 둔 약력도 내지 않는다. 탭을 열 때, 곡 서랍의
# 미리 받기(지금 곡·다음 곡), 하루 한 번의 다시 확인이 모두 _people_tab 을 지나므로 여기 한 곳에서 가른다.
# main 이 people.Finder 를 넣는다. None 이거나 볼트를 읽을 수 없거나 노트가 없으면 예전 길 그대로다. 노트를 못 찾은 것은 저장하지 않는다.
finder = None
OFFLINE_WHY = "위키백과에 연결하지 못했습니다. 잠시 뒤 다시 열어 보세요"


def _noter(what: str, song: dict | None):
    """이 탭의 «이름 → 노트»(note(이름, MusicBrainz 번호) → {name, wiki, notes} 또는 None)."""
    if finder is None:
        return lambda *a, **kw: None
    return finder("composer" if what == "작곡가" else "artist", song, _is_bg())


def _noted_tab(rows: list, people: list, alone: bool, note) -> dict:
    """노트가 있는 사람이 낀 약력 탭. rows: 계획 차례의 (이름, 번호, 자리, 노트). alone: 이 한 사람만(others 없음).
    차례대로 보다 노트나 글이 있는 첫 사람을 보인다. 함께 적힌 이름 전체(«A & B»)로는 위키백과에 묻지 않는다(책만 보일 사람이 끼어 있다). 지금 묻지 못한 사람(곡이 막 시작함·연결 실패·
    꺼 둠)은 건너뛰어 others 에 자리를 둔다 — 화면이 따로 받는다."""
    out, slot, passed, gone = {}, None, [], set()
    for name, mbid, slot, n in rows:
        if n:
            out = {"found": True, "name": name or n["name"], "notes": n["notes"]}
            if n["wiki"]:
                d = _wiki_of(name, mbid, note)
                if n["notes"][0]["of"]:         # 이끄는 사람의 노트로 보이는 밴드: 그 말은 노트 쪽이 한다(notesHTML)
                    d.pop("of", None)
                    if not d.get("found"):      # 밴드의 글이 없으면 노트의 그 사람 글(0.5.13: MusicBrainz 에 밴드 주인 표시가 없는 밴드가 많다)
                        lead = _wiki_of(n["name"], n["mbid"], note)
                        d = lead if lead.get("found") or d["why"] in _WIKI_WHY else d
                out = d | out if d.get("found") else out | {"wiki_why": _WIKI_WHY.get(d["why"], d["why"])}
            break
        if slot is None and not _one_person(name):
            continue
        d = _wiki_of(name, mbid, note)
        if d.get("found"):
            out = d
            break
        if d["why"] in _WIKI_WHY and _one_person(name):
            passed.append({"name": name, "why": d["why"]})
            gone.add(slot)
    if alone:
        return out
    others = [{"i": j, "name": p} for j, (p, _) in enumerate(people) if j != slot and j not in gone]
    return out | ({"passed": passed} if passed else {}) | ({"others": others} if others else {})


_WIKI_WHY = {"many": "같은 이름의 음악가가 여럿이라 위키백과 글은 고르지 않았습니다", "none": "위키백과에는 이 사람의 글이 없습니다"}


def _wiki_of(name: str, mbid: str | None, note) -> dict:
    """한 사람의 위키백과 약력(_noted_tab 용). 못 내면 found False 와 why: many | none | 까닭 글. 던지지 않는다."""
    if not _on("wikipedia"):
        info = saved_bio(f"mb:{mbid}" if mbid else _norm(name))
        return info | {"name": name or info.get("name") or ""} if info else _off("wikipedia")
    _yield()
    try:
        with _translate_lock:
            return _one_page(name, mbid, note)
    except Held:
        return {"found": False, "why": WAIT_WHY}       # waited() 가 남아 화면이 곡이 자리 잡은 뒤 다시 묻는다(main._story_quiet)
    except (urllib.error.URLError, OSError, ValueError) as ex:
        log.warning("위키백과 조회 실패: %s (%s)", name, ex)
        return {"found": False, "why": OFFLINE_WHY}


def _people_tab(what: str, plan: list, people: list, who: int | None, names: list[str], song: dict | None = None) -> dict:
    """약력 탭 한 칸의 답. who 가 None 이면 계획 차례로 보다 글이 있는 첫 대상(첫 사람) + 그 뒤의 사람들(others, 자리만).
    전체 이름이나 앨범 아티스트에서 글을 찾았으면 others 는 없다(진짜 듀오·그룹의 글이다).
    names: 위키백과를 꺼 두었을 때 받아 둔 글을 찾아볼 이름들(아티스트만). song: 노트에서 «지금 듣는 곡»을 고를 곡."""
    one = who is not None
    if one and not 0 <= who < len(people):
        return {"found": False, "why": "그 자리에는 사람이 없습니다"}
    here = {"i": who, "name": people[who][0]} if one else {}
    note = _noter(what, song)
    # 여럿을 적은 이름 줄 전체와 이름이 똑같은 노트(«Chick Corea & Gary Burton»)가 먼저다
    credit = "" if one else names[0] if names else plan[0][0] if plan else ""
    n = note(credit, whole=True) if credit else None
    if n and not (n["one"] and people[0][1]):          # «성, 이름» 한 사람으로 읽는 것은 MusicBrainz 크레딧이 없을 때만
        return _noted_tab([(credit, None, None, n)], people, n["one"], note)
    rows = [(m, i, s, note(m, i)) for m, i, s in ([(*people[who], who)] if one else plan)]
    if any(r[3] for r in rows):
        return _noted_tab(rows, people, one, note) | here
    if not _on("wikipedia"):
        # 꺼 두었으면 아무 데도 묻지 않고, 받아 둔 글만 찾는다(열쇠: 곡에 적힌 MusicBrainz 번호, 또는 이름)
        rows = [people[who]] if one else [(n, i) for n, i, _ in plan] + [(n, None) for n in names]
        for name, mbid in rows:
            info = saved_bio(f"mb:{mbid}" if mbid else _norm(name))
            if info:
                return info | ({"i": who, "name": people[who][0] or info.get("name") or ""} if one else {})
        return _off("wikipedia") | here
    _yield()
    with _translate_lock:
        try:
            if one:
                return _one_page(people[who][0], people[who][1], note) | here
            return _first_page(what, plan, people, note)
        except (urllib.error.URLError, OSError, ValueError) as ex:
            log.warning("위키백과 조회 실패: %s (%s)", what, ex)
            return {"found": False, "why": OFFLINE_WHY} | here


def _one_page(name: str, mbid: str | None, note) -> dict:
    """함께 적힌 사람 한 명의 글. 못 찾으면 why: many(같은 이름이 여럿) | none(글 없음) | MusicBrainz 가 답하지 않는다는 글."""
    before = missed()
    t = _resolve(name, mbid)
    if t is None:
        return {"found": False, "why": "many"}
    info, akey, of, lead = _find(*t, note)
    if not info.get("found"):
        return {"found": False, "why": "none" if missed() == before else _mb_why()}
    out = _shown(_in_korean("artist", akey, info))
    return out | {"name": name or out.get("name") or ""} | ({"of": of} if of else {}) | ({"notes": lead["notes"]} if lead else {})


def _first_page(what: str, plan: list, people: list, note) -> dict:
    main, tried, passed, before = None, False, [], missed()
    for name, mbid, slot in plan:
        t = _resolve(name, mbid)
        if t is None:
            if _one_person(name):
                passed.append({"name": name, "why": "many"})
            continue
        tried = True
        info, akey, of, lead = _find(*t, note)
        if info.get("found"):
            main = (info, akey, of, slot)
            break
        if _one_person(name) and missed() == before:        # MusicBrainz 가 답하지 않아 못 찾은 사람을 «글이 없다»고 하지 않는다
            passed.append({"name": name, "why": "none"})
    if not tried:
        return {"found": False, "why": f"같은 이름의 {what}가 여럿이라 고르지 못했습니다. 곡을 MusicBrainz에서 찾으면 그 {what}로 보여 줍니다"}
    if not main:
        return {"found": False, "why": f"위키백과에서 이 {what}를 찾지 못했습니다" if missed() == before else _mb_why()}
    info, akey, of, slot = main
    # 앞사람 글이 없어 뒷사람 글을 보여 줄 때는 화면에 그 까닭을 적는다(passed: 건너뛴 앞사람들).
    # 첫 사람 뒤의 사람들은 자리만 알려 주고, 화면이 하나씩 받는다(한 사람에 몇 초, 번역하면 1분쯤 걸린다).
    others = [{"i": j, "name": n} for j, (n, _) in enumerate(people) if slot is not None and j > slot]
    out = _shown(_in_korean("artist", akey, info)) | ({"notes": lead["notes"]} if lead else {})
    return out | ({"of": of} if of else {}) | ({"passed": passed} if passed else {}) | ({"others": others} if others else {})


_unsure: dict[str, float] = {}          # 보관 열쇠 → MusicBrainz 의 답 없이 찾아보고 못 찾은 때(monotonic)


def _artist_info(akey: str, name: str, mbids: list[str], sure: bool) -> dict:
    """한 아티스트의 위키백과 글. 받아 둔 것이 있으면 그것을 쓰고, 없으면 찾아서 저장한다(«없음»도 저장한다).
    한국어 글이 짧으면 영어판을 한 번 본다(_fuller). 영어판을 가져오다 실패하면 한국어 글을 표시 없이 두어 다음에 다시 본다."""
    info = _get("artist", akey)
    if info is not None and not info.get("found") and info.get("v") != ARTIST_MISS_V:
        info = None                     # 찾는 길이 늘기 전에 적어 둔 «없음»이다: 한 번 다시 찾는다
    # 이름으로 찾았는데 MusicBrainz 가 그 이름에 아직 답하지 않았다(저장본이 없다): 여기서 못 찾은 것은 «없음»이 아니다 —
    # 번호를 알면 찾을 수 있다. 저장하지 않고 5분만 기억해 위키백과에 거듭 묻지 않는다
    unsure = not mbids and not sure and _on("musicbrainz") and _get("mbartist", _norm(name)) is None
    if info is None and unsure and not _holding() and time.monotonic() - _unsure.get(akey, -1e9) < MB_REST:
        return {"found": False}
    if info is not None:
        if _short_ko(info) and not info.get("en_seen") and not _holding():     # 영어판을 보기 전에 저장한 짧은 글
            try:
                info = _fuller(info)
                _put("artist", akey, info)
            except (urllib.error.URLError, OSError, ValueError) as ex:
                log.warning("영어판 약력 조회 실패: %s (%s)", info.get("title"), ex)
        return info
    e = _wd_entity(name, mbids, others=True)
    info = _wiki_page(e, name, sure, others=True) if e else {"found": False}
    if not info.get("found"):
        info["v"] = ARTIST_MISS_V
        if unsure:
            _unsure[akey] = time.monotonic()
        else:
            _put("artist", akey, info)
        return info
    info["facts"] = _wd_facts(e)
    old = _old("artist", akey) or {}
    if _short_ko(info):
        try:
            info = _fuller(info)
        except (urllib.error.URLError, OSError, ValueError) as ex:
            if old.get("found"):
                raise                   # 다시 확인: 원천이 답하지 않으면 저장본을 그대로 둔다
            log.warning("영어판 약력 조회 실패: %s (%s)", info.get("title"), ex)
    if old.get("text_ko"):
        # 다시 확인: 번역 있는 약력을 번역 없는 것으로 덮지 않는다
        if _short_ko(info):
            return old                  # 영어판이 없어졌거나 너무 짧아졌다
        if info["lang"] != "ko":
            if info["text"] != old.get("text"):
                return info             # 원문이 바뀌었다: 옮긴 뒤에 _in_korean 이 저장한다. 못 옮기면 전의 것이 남는다
            info |= {k: old[k] for k in _KO if k in old}
    _put("artist", akey, info)
    return info


def _band_leader(mbid: str) -> dict | None:
    """밴드(MusicBrainz 번호)의 이름 주인: 구성원 관계에 «eponymous»가 붙은 한 사람. 없거나 여럿이면 None."""
    hit = _get("mbleader", mbid)
    if hit is None:
        hit = _mb_job(("mbleader", mbid), lambda: _ask_leader(mbid))
    return hit if hit.get("found") else None


def _ask_leader(mbid: str) -> dict:
    d = _mb_get(f"artist/{mbid}", inc="artist-rels")
    who = [r["artist"] for r in d.get("relations") or [] if r.get("type") == "member of band"
           and "eponymous" in (r.get("attributes") or []) and (r.get("artist") or {}).get("id")]
    hit = {"found": len(who) == 1} | ({"id": who[0]["id"], "name": who[0].get("name") or ""} if len(who) == 1 else {})
    _put("mbleader", mbid, hit)
    return hit


@_front
def album(key: str) -> dict:
    """곡(key)이 실린 음반의 위키백과 글. MusicBrainz 에서 음반을 찾은 곡만 된다."""
    if _get("mb", key) is None:
        _check_hold()                   # 곡이 막 시작해 MusicBrainz 에 아직 묻지 않았다: «찾지 못함»이라 하지 않고 미룬다
    mb = _get("mb", key) or {}
    al = mb.get("album") or {}
    out = {"found": False, "release": {k: al.get(k) or "" for k in ("title", "date", "first", "type")}}
    if not al.get("rg"):
        if not _on("wikipedia"):
            return out | _off("wikipedia")
        if not _on("musicbrainz") and not mb.get("found"):     # 음반 글은 MusicBrainz 음반 번호로 고른다
            return out | _off("musicbrainz")
        song = _get("song", key) or {}
        if not mb and song.get("title") and (song.get("artist") or song.get("album_artist")):       # 아직 답을 못 받았다: «찾지 못함»이 아니다
            return out | {"why": _mb_why()}
        return out | {"why": "MusicBrainz에서 이 음반을 찾지 못해 위키백과 글을 고를 수 없습니다"}
    ckey = f"rg:{al['rg']}"
    if not _on("wikipedia"):
        info = _get("album", ckey)
        return info | {"release": out["release"]} if info and info.get("found") else out | _off("wikipedia")
    _yield()
    with _translate_lock:
        info = _get("album", ckey)
        if info is None:
            try:
                e = _wd_entity("", [al["rg"]], "P436")
                info = _wiki_page(e, al.get("title") or "", True) if e else {"found": False}
            except (urllib.error.URLError, OSError, ValueError) as ex:
                log.warning("위키백과 조회 실패: %s (%s)", al.get("title"), ex)
                return out | {"why": "위키백과에 연결하지 못했습니다. 잠시 뒤 다시 열어 보세요"}
            _put("album", ckey, info)
        if not info.get("found"):
            return out | {"why": "위키백과에 이 음반의 글이 없습니다"}
        return _in_korean("album", ckey, info) | {"release": out["release"]}


# ------------------------------------------------------------ 모으기

# ------------------------------------------------------------ Discogs(음반 크레딧·레이블)
#
# MusicBrainz 말고도 곡 정보를 찾는다. dBpoweramp 도 Discogs 를 쓴다.
# Discogs 는 음반 단위다. 음반을 아티스트+앨범 제목으로 찾고, 그 음반의 곡 목록에서 지금 곡을 고른다.
# 검색은 개인 토큰이 있어야 된다(없으면 401 — 12-08 확인). 토큰은 설정 › 서비스에서 넣는다(키체인에 둔다, 12-13).
# 밖으로 보내는 것: 아티스트 이름·앨범 제목(Discogs). 토큰은 Discogs 에만 보낸다.

_DG = "https://api.discogs.com"
_dg_lock = threading.Lock()
_last_dg = 0.0
_DG_MADE = re.compile(r"produc|engineer|mix|master|record|design|photo|artwork|art direction|liner|lacquer|a&r|"
                      r"management|coordinat|layout|typograph|illustrat|executive|supervis|edited|remaster|transfer", re.I)
_DG_ROLE = {"producer": "프로듀서", "executive producer": "총괄 프로듀서", "engineer": "엔지니어", "mixed by": "믹스",
            "mastered by": "마스터링", "recorded by": "녹음", "written-by": "작사·작곡", "written by": "작사·작곡",
            "composed by": "작곡", "lyrics by": "작사", "arranged by": "편곡", "conductor": "지휘", "orchestra": "오케스트라",
            "design": "디자인", "photography by": "사진", "liner notes": "해설지", "vocals": "보컬", "lead vocals": "리드 보컬",
            "backing vocals": "코러스", "performer": "연주", "featuring": "피처링", "remastered by": "리마스터링"}


def _dg_get(path: str, token: str, **params) -> dict:
    global _last_dg
    url = f"{_DG}/{path}" + ("?" + urllib.parse.urlencode(params) if params else "")
    memo = getattr(_bg, "memo", None)
    if memo is not None:                     # 미리 받아 두기(saving): 같은 음반의 곡이 이어진다
        if url not in memo:
            _bg.memo = None
            try:
                memo[url] = json.dumps(_dg_get(path, token, **params))
            finally:
                _bg.memo = memo
        return json.loads(memo[url])
    _guard("discogs")
    with _dg_lock:
        wait = 1.1 - (time.monotonic() - _last_dg)      # 토큰이 있으면 1분에 60번까지
        if wait > 0:
            time.sleep(wait)
        try:
            req = urllib.request.Request(url, headers={"User-Agent": user_agent(), "Accept": "application/json",
                                                       "Authorization": f"Discogs token={token}"})
            with urllib.request.urlopen(req, timeout=12.0) as r:
                return json.load(r)
        finally:
            _last_dg = time.monotonic()


def _dg_name(a: dict) -> str:
    return re.sub(r"\s*\(\d+\)$", "", (a.get("anv") or a.get("name") or "").strip()).rstrip("*")


def _dg_credits(people: list, played: dict, made: dict, raw: list | None = None, scope: str = "album") -> None:
    """raw(0.6.0): 원문 역할을 그대로 [보이는 이름, 원문 역할, scope(track|album), Discogs 번호, Discogs 이름] 으로도 적는다
    (app/people.py 가 우리 역할로 옮기고 같은 사람을 묶는 데 쓴다). 화면에 보이는 played·made 는 예전 그대로다."""
    for a in people or []:
        name = _dg_name(a)
        for role in re.split(r",\s*(?![^\[]*\])", a.get("role") or ""):
            role = role.strip()
            if not role or not name:
                continue
            base = re.sub(r"\s*\[.*?\]", "", role).strip()
            note = re.search(r"\[(.*?)\]", role)
            label = _DG_ROLE.get(base.lower()) or _INSTR.get(base.lower()) or base
            if note and base.lower() in ("performer", "instruments", "other"):
                label = note.group(1)
            group = made if _DG_MADE.search(base) else played
            if name not in group.setdefault(label, []):
                group[label].append(name)
            if raw is not None and len(raw) < 400:
                raw.append([name, role, scope, a.get("id"), re.sub(r"\s*\(\d+\)$", "", (a.get("name") or "").strip())])


def _dg_summary(rel: dict, song: dict) -> dict:
    played: dict[str, list[str]] = {}
    made: dict[str, list[str]] = {}
    title = song.get("title") or ""
    tracks = [t for t in rel.get("tracklist") or [] if t.get("type_", "track") == "track"]
    best = max(tracks, key=lambda t: _title_fit(title, t.get("title")), default=None)
    track = best if best and _title_fit(title, best.get("title")) >= 1 else None
    raw: list = []
    if track:
        _dg_credits(track.get("extraartists"), played, made, raw, "track")
    on_track = bool(played or made)
    _dg_credits(rel.get("extraartists"), played, made, raw, "album")          # 음반 전체에 적힌 크레딧
    labels = []
    for lb in rel.get("labels") or []:
        s = " ".join(x for x in (re.sub(r"\s*\(\d+\)$", "", lb.get("name") or ""), lb.get("catno") or "") if x and x != "none")
        if s and s not in labels:
            labels.append(s)
    catnos = []
    for lb in rel.get("labels") or []:
        c = (lb.get("catno") or "").strip()
        if c and c.lower() != "none" and c not in catnos:
            catnos.append(c)
    formats = [", ".join([f.get("name") or ""] + (f.get("descriptions") or [])) for f in rel.get("formats") or []]
    return {
        "found": True, "id": rel.get("id"), "url": rel.get("uri") or f"https://www.discogs.com/release/{rel.get('id')}",
        "title": rel.get("title") or "", "artist": ", ".join(_dg_name(a) for a in rel.get("artists") or []),
        "artists": list(dict.fromkeys(n for n in (_dg_name(a) for a in rel.get("artists") or []) if n)), "v": DG_V,
        "year": str(rel.get("year") or "") if rel.get("year") else "", "released": rel.get("released") or "",
        "country": rel.get("country") or "", "labels": labels[:3], "catnos": catnos[:3], "formats": formats[:2],
        "genres": (rel.get("genres") or []) + (rel.get("styles") or []),
        "track": track and {"title": track.get("title"), "position": track.get("position"), "duration": track.get("duration")},
        "track_credits": {"played": [[k, v] for k, v in played.items()], "made": [[k, v] for k, v in made.items()]},
        "on_track": on_track, "notes": _clip(rel.get("notes") or "", 1200), "at": time.time(),
        # 0.6.0: 참여 정보용 원문(app/people.py). 음반 아티스트 [보이는 이름, Discogs 번호, Discogs 이름]
        "credits_raw": raw, "artist_ids": [[_dg_name(a), a.get("id"), re.sub(r"\s*\(\d+\)$", "", (a.get("name") or "").strip())]
                                           for a in rel.get("artists") or [] if _dg_name(a)],
    }


@_front
def discogs(key: str, token: str) -> dict:
    """곡(key)이 실린 음반을 Discogs 에서 찾는다. 토큰이 없으면 묻지 않는다."""
    if not _on("discogs"):
        hit = _get("discogs", key)
        return hit if hit and hit.get("found") else _off("discogs")
    if not token:
        return {"found": False, "off": True,
                "why": "Discogs 토큰이 없습니다. 설정 › 서비스에 넣으면 Discogs 에서도 찾습니다"}
    hit = _get("discogs", key)
    # 음반 번호를 따로 적기 전(12-09)·음반 아티스트를 한 사람씩 적기 전(DG_V 2, 0.5.12)의 결과는 다시 받는다
    if hit is not None and not (hit.get("found") and ("catnos" not in hit or hit.get("v") != DG_V)):
        return hit
    song = _get("song", key)
    if not song:
        return {"found": False, "why": "곡 정보를 먼저 읽어야 합니다"}
    album = song.get("album") or ""
    artist = _first_artist(song.get("album_artist") or song.get("artist") or "")
    if not album:
        return {"found": False, "why": "앨범 이름이 없어 Discogs 에서 찾을 수 없습니다"}
    core = re.sub(_BRACKETS, " ", album).strip() or album
    try:
        found = []
        for q in ({"artist": artist, "release_title": core}, {"q": f"{artist} {core}"}):
            if not artist and "artist" in q:
                continue
            res = _dg_get("database/search", token, type="release", per_page="10", **q).get("results") or []
            # Discogs 제목은 «아티스트 - 앨범» 꼴이다
            found = [r for r in res if _same_album(core, (r.get("title") or "").split(" - ", 1)[-1])]
            if found:
                break
        if not found:
            out = {"found": False, "why": f"Discogs 에서 «{album}» 음반을 찾지 못했습니다"}
            _put("discogs", key, out)
            return out
        # 같은 음반의 여러 판 가운데 CD·파일 판을 앞세우고, 그다음은 사람들이 많이 가진 판
        def rank(r: dict) -> tuple:
            fmt = " ".join(r.get("format") or []).lower()
            return (("cd" in fmt or "file" in fmt), (r.get("community") or {}).get("have") or 0)
        best = max(found, key=rank)
        out = _dg_summary(_dg_get(f"releases/{best['id']}", token), song)
    except urllib.error.HTTPError as e:
        if e.code == 401:
            return {"found": False, "why": "Discogs 가 토큰을 받지 않았습니다. 설정 › 서비스의 Discogs 토큰을 확인하세요"}
        if e.code == 429:
            return {"found": False, "why": "Discogs 요청이 많아 잠시 막혔습니다. 조금 뒤 다시 열어 보세요"}
        log.warning("Discogs 조회 실패: %s", e)
        return {"found": False, "why": f"Discogs 오류 {e.code}"}
    except (urllib.error.URLError, OSError, ValueError) as e:
        log.warning("Discogs 조회 실패: %s", e)
        return {"found": False, "why": "Discogs 에 연결하지 못했습니다. 잠시 뒤 다시 열어 보세요"}
    _put("discogs", key, out)
    return out


def _but_at(v):
    return {k: x for k, x in v.items() if k != "at"} if isinstance(v, dict) else v


# ECM 저장본의 다시 확인(0.5.17): main 이 넣는다(app/ecm.py recheck — 곡의 앨범을 알아야 해서 여기서 바로 부르지 못한다). 인자는 곡 정보.
ecm_recheck = None


def revalidate(key: str, token: str = "") -> bool:
    """저장해 둔 곡 이야기 자료(곡 정보·가사·약력·음반 글·Discogs·ECM)를 원천에 다시 물어 달라졌으면 저장본을 바꾼다(2026-12-14).
    달라진 것이 있으면 True. 원천이 답하지 않거나 «없음»이면 저장본을 그대로 둔다. AI 해설은 건드리지 않는다.
    부르는 쪽(songstore)이 뒤 스레드에서, 곡마다 하루에 한 번만 부른다."""
    song = _get("song", key)
    if not song:
        return False
    changed = False
    # 작곡가 글도 «artist»에 저장한다(같은 사람은 같은 글이다). 첫 사람·첫 작곡가만 다시 확인한다(12-14 검토: 나머지는 탭을 열 때).
    steps = (("mb", lambda: musicbrainz(song)), ("lyrics", lambda: lyrics(song)), ("artist", lambda: artist(key)),
             ("album", lambda: album(key)), ("artist", lambda: composer(key)), ("discogs", lambda: discogs(key, token)))
    if ecm_recheck is not None:
        steps += (("ecm", lambda: ecm_recheck(song)),)
    for kind, fn in steps:
        _fresh.kinds, _fresh.old, _fresh.final = (kind,), {}, {}
        try:
            fn()
            # 받은 때(at)는 빼고 견준다. 위키백과 글·Discogs 는 받은 때를 값에 적어 그대로여도 매일 «바뀜»이 되었다
            changed |= any(_but_at(_fresh.old.get(k)) != _but_at(v) for k, v in _fresh.final.items())
        except Exception:
            log.exception("다시 확인 실패: %s %s", kind, key)
        finally:
            _fresh.kinds = ()
    return changed


def _forget(song: dict, key: str) -> bool:
    """«곡 정보 추가 찾기»: 저장해 둔 MusicBrainz 결과를 버린다. 못 찾았다고 적어 둔 가사·아티스트도 버린다.
    찾아 둔 가사와 써 둔 AI 해설은 그대로 둔다. 전에 곡을 찾았었는지 돌려준다."""
    before = bool((_get("mb", key) or {}).get("found"))
    con = db.conn()
    con.execute("DELETE FROM story_cache WHERE kind = 'mb' AND key = ?", (key,))
    if not (_get("discogs", key) or {}).get("found"):
        con.execute("DELETE FROM story_cache WHERE kind = 'discogs' AND key = ?", (key,))
    if not (_get("lyrics", key) or {}).get("found"):
        con.execute("DELETE FROM story_cache WHERE kind = 'lyrics' AND key = ?", (key,))
    raw = song.get("artist") or song.get("album_artist") or ""
    for who in {_norm(_first_artist(raw)), _norm(raw)}:      # 전체 이름(«Simon & Garfunkel»)으로도 찾는다(12-14)
        if not (_get("mbartist", who) or {"found": True}).get("found"):
            con.execute("DELETE FROM story_cache WHERE kind = 'mbartist' AND key = ?", (who,))
    con.commit()
    return before


@_front
def gather(song: dict, refresh: bool = False) -> dict:
    """화면에 보여 줄 것 전부: 곡 기본 정보 + MusicBrainz + 가사 + 이미 써 둔 해설.
    refresh=True 는 «곡 정보 추가 찾기» 단추: 저장해 둔 곡 정보를 버리고 MusicBrainz·LRCLIB 에 다시 묻는다."""
    key = song_key(song)
    _put("song", key, song)
    # MusicBrainz 를 꺼 두었으면 «다시 찾기»가 받아 둔 것만 버리고 새로 찾지 못한다. 그래서 그때는 버리지 않는다.
    again = refresh and _on("musicbrainz")
    kept = db.row("SELECT value, at FROM story_cache WHERE kind = 'mb' AND key = ?", (key,)) if again else None
    before = _forget(song, key) if again else None
    # 곡이 막 시작했으면(holding, main._story_quiet) 받아 둔 것만 쓰고, 밖에 물어야 할 자리는 wait 로 비워 둔다
    mb = musicbrainz(song, force=True) if again else _or_wait(musicbrainz, song)
    after = bool(mb.get("found"))
    if again and mb.get("temporary") and before:
        # 답을 못 받았다: 버린 것을 되돌린다. 그사이 뒤에서 새로 받았으면 새것을 둔다
        con = db.conn()
        con.execute("INSERT OR IGNORE INTO story_cache(kind, key, value, at) VALUES ('mb', ?, ?, ?)", (key, kept["value"], kept["at"]))
        con.commit()
        mb = (_get("mb", key) or {}) | {"why": MB_KEPT}
    ly = _or_wait(lyrics, song)
    done = {}
    for style in STYLES:
        v = _get(f"ai:{style}", key)
        if v:
            done[style] = v
    out_refresh = {"before": before, "after": after} if refresh else None
    more = _artist_more(song, _get("discogs", key), strict=True)        # 곡 이야기 머리의 아티스트 표기(0.5.12)
    return {"key": key, "song": song, "mb": mb, "lyrics": ly, "stories": done, "refreshed": out_refresh,
            "artist_more": more, "artist_full": ", ".join([song.get("artist") or song.get("album_artist") or ""] + more) if more else None,
            "styles": [{"key": k, "name": v[0], "needs_lyrics": k == "lyrics"} for k, v in STYLES.items()],
            "ai": ai_status(), "services": {k: _on(k) for k in SERVICES},
            # 작곡가 탭(연주자와 다른 작곡가가 있을 때만)·MusicBrainz 에 없는 곡의 채운 값(12-14). 둘 다 밖에 묻지 않고 만든다.
            "composers": [n for n, _ in _plan_composers(song, mb)[1]],
            "fill": None if mb.get("found") or mb.get("wait") else fill(key, fetch=False)}


# ------------------------------------------------------------ MusicBrainz 에 없는 곡 채우기
#
# 새 음반·클래식은 MusicBrainz 에 음반이 없어 [곡 정보]와 [트랙 크레딧]이 통째로 비었다(예: 안드라스 쉬프
# «Johannes Brahms: Klavierstücke», 2026). 그럴 때 가진 것으로 채운다: 재생기가 준 곡 정보(파일 태그·Apple Music 앱),
# Apple 공개 검색의 음반 정보(발매일·레이블), 받아 둔 Discogs. 줄마다 출처를 적는다. MusicBrainz 에서 찾은 곡은 섞지 않는다.
# Apple 공개 검색의 곡 목록(lookup?id=<음반>&entity=song)은 쓰지 않는다. 12-14 확인: 한국 스토어는 곡 목록을 주지 않고
# (음반 한 줄만), 미국 스토어는 곡 목록을 주지만 작곡가 칸이 없다(곡 이름·연주자·번호·길이·곡별 발매일·장르뿐).

def _tag_from(song: dict) -> str:
    """곡 정보(태그)가 어디서 왔는지: 75 보관함의 파일 태그, 또는 Apple Music 앱이 알려 준 곡 정보(0.2.0)."""
    s = song.get("source") or ""
    return "파일 태그" if s in ("1975", "file", "") else "Apple Music 곡 정보" if s == "Apple Music" else "재생기 정보"


@_front
def fill(key: str, fetch: bool = True) -> dict:
    """MusicBrainz 에서 찾지 못한 곡의 [곡 정보](facts)·[트랙 크레딧](credits) 줄: [이름, 값, 출처].
    fetch=False 면 밖에 묻지 않고 받아 둔 것만 쓴다(곡 이야기 첫 화면). more=True 면 Apple 음반 정보를 아직 받지 않아서
    fetch 로 다시 부르면 더 채울 수 있다(화면이 /api/story/fill 로 한 번 더 묻는다)."""
    out = {"facts": [], "credits": [], "more": False}
    song, mb = _get("song", key) or {}, _get("mb", key) or {}
    if not song or mb.get("found"):
        return out
    tag = _tag_from(song)
    # Apple 공개 검색의 음반 정보는 라이브러리에 없는 음반(스트리밍)만 본다(main._album_alt 와 같은 규칙)
    ap: dict = {}
    if song.get("album") and not song.get("album_id") and _CFG and getattr(_CFG, "use_apple_music", False):
        who = _first_artist(song.get("album_artist") or song.get("artist") or "")
        ap = _apple_hit("applealbum", f"{_norm(who)}|{_norm(song['album'])}")
        if ap is None and fetch:
            try:
                ap = apple_album(song)
            except Exception:
                log.exception("Apple 음반 정보 실패")
                ap = {}
        elif ap is None:
            out["more"], ap = True, {}
    ap = ap if ap.get("found") else {}
    dg = _get("discogs", key) or {}
    dg = dg if dg.get("found") else {}
    # Discogs 는 음반 단위다. 작곡은 이 곡에 적힌 크레딧(on_track)일 때만 쓴다(음반 전체 크레딧은 다른 곡의 것일 수 있다).
    dplayed = dict(map(tuple, (dg.get("track_credits") or {}).get("played") or [])) if dg.get("on_track") else {}
    dcomp = ", ".join(dplayed.get("작곡") or dplayed.get("작사·작곡") or [])

    def pick(*cands) -> list:
        return next(([str(v).strip(), src] for v, src in cands if v and str(v).strip()), [])

    comp = pick((song.get("composer"), tag), (dcomp, "Discogs"))
    rows = [("작곡", comp),
            ("연주", pick((song.get("performer"), tag))),
            ("장르", pick((song.get("genre"), tag), (ap.get("genre"), "Apple Music"), (", ".join((dg.get("genres") or [])[:3]), "Discogs"))),
            ("발매", pick((ap.get("date"), "Apple Music"), (song.get("year"), tag), (dg.get("released") or dg.get("year"), "Discogs"))),
            ("레이블", pick((ap.get("label"), "Apple Music"), (((dg.get("labels") or [""])[0]), "Discogs")))]
    out["facts"] = [[k] + v for k, v in rows if v]
    artist_name = song.get("artist") or song.get("album_artist") or ""
    rows = [("아티스트", pick((artist_name, tag)))]
    # 소스가 준 아티스트에 없는 공동 연주자를 Discogs 음반 아티스트로 보탠다(0.5.12 — TIDAL 이 «Daniele Di Bonaventura»만 준
    # «Reminiscenze»의 Giovanni Guidi). 소스 이름 뒤에, 출처 Discogs 로.
    rows += [("아티스트", [n, "Discogs"]) for n in _artist_more(song, dg)]
    rows += [("앨범 아티스트", pick((song.get("album_artist") if not _same_name(song.get("album_artist"), artist_name) else "", tag))),
             ("작곡", comp),
             ("연주", pick((song.get("performer"), tag)))]
    out["credits"] = [[k] + v for k, v in rows if v]
    return out


# ------------------------------------------------------------ 빠진 공동 연주자(Discogs 음반 아티스트, 0.5.12)
#
# 곡의 아티스트가 한 사람만 오는 일이 있다(예: 공동 연주자 Giovanni Guidi 가 빠짐). Apple Music 등 재생 원천은 곡의 아티스트를
# 한 사람만 주기도 한다. Discogs 음반이 이 곡과 맞았으면 그 음반 아티스트 가운데 소스가 말하지 않은 이름을 보탠다.
# - 파일 태그가 있는 곡(75 보관함의 파일, 75 0.5.0: 원천 "1975")은 태그가 기준이라 보태지 않는다.
# - 저장 열쇠(song_key)·청취 기록·검색은 소스 값 그대로다. 보탠 이름은 보이는 자리(재생 막대·곡 이야기)와 약력 탭에만 쓴다.
# - 음반 메모(notes)를 악기로 읽어 크레딧을 지어내지 않는다.

_VARIOUS = {"various", "various artists", "va", "여러 아티스트", "unknown artist", "no artist"}


def _name_key(s: str | None) -> str:
    """이름 견주기용: 악센트·대소문자·문장부호를 지운다(«Daniele di Bonaventura» = «Daniele Di Bonaventura», «Dvořák» = «Dvorak»)."""
    s = "".join(c for c in unicodedata.normalize("NFKD", s or "") if not unicodedata.combining(c))
    return _norm(_cmp(s))


def _same_person(a: str, b: str) -> bool:
    return bool(a) and (a == b or sorted(a.split()) == sorted(b.split()))


def _dg_sure(dg: dict | None, strict: bool = False) -> bool:
    """Discogs 음반이 이 곡과 맞았나: 이 곡에 적힌 크레딧이 있다(on_track). strict 가 아니면 곡 목록에서 제목이 맞은 것도."""
    return bool(dg and dg.get("found") and (dg.get("on_track") or (not strict and dg.get("track"))))


def _artist_more(song: dict | None, dg: dict | None, mb: dict | None = None, strict: bool = False) -> list[str]:
    """Discogs 음반 아티스트 가운데 소스(아티스트·앨범 아티스트·연주자 태그, MusicBrainz 가 찾았으면 그 크레딧)에 없는 이름들.
    밖에 묻지 않는다(받아 둔 Discogs 만). DG_V 전의 저장본(artists 칸 없음)은 쓰지 않는다 — 다음에 Discogs 를 볼 때 다시 받는다."""
    if not song or (song.get("source") or "") in ("1975", "file", "") or not _dg_sure(dg, strict):
        return []
    have: list[str] = []
    raws = [song.get("artist"), song.get("album_artist"), song.get("performer")]
    raws += list((mb or {}).get("artist_names") or []) + [(mb or {}).get("artist")] if (mb or {}).get("found") else []
    for raw in raws:
        raw = (raw or "").strip()
        if raw:
            have += [_name_key(n) for n in [raw] + [p for p in _JOIN.split(raw) if p]]
    out: list[str] = []
    for n in dg.get("artists") or []:
        k = _name_key(n)
        if not k or k in _VARIOUS or any(_same_person(k, h) for h in have) or any(_same_person(k, _name_key(o)) for o in out):
            continue
        out.append(n)
    return out[:ARTIST_MAX]


_more_memo: dict = {}


def artist_more(key: str, song: dict | None) -> list[str]:
    """지금 곡(key)의 아티스트 표기에 보탤 이름(재생 막대·지금 곡 화면, main.now). Discogs 음반이 이 곡에 적힌 크레딧까지 맞았을 때만
    (strict). /api/now 가 매초 부르므로 2초 동안 기억한다."""
    if not key or not song:
        return []
    t, mk = time.monotonic(), (key, song.get("source") or "")
    hit = _more_memo.get(mk)
    if hit and t - hit[0] < 2.0:
        return hit[1]
    try:
        more = _artist_more(song, _get("discogs", key), strict=True)     # 곡 이야기 머리(gather)와 같은 규칙
    except Exception:
        log.exception("보탤 아티스트를 읽지 못했습니다")
        more = []
    if len(_more_memo) > 200:
        _more_memo.clear()
    _more_memo[mk] = (t, more)
    return more


# ------------------------------------------------------------ AI 해설(설정 › 서비스 «AI 연결»에서 고른 길 하나)
#
# 곡 이야기의 AI 호출(해설 write · 위키백과 글 옮기기 _in_korean · 연결 시험 test_backend)은 모두 _ai_write() 한 곳을 지난다.
# 거기서 설정의 ai_backend 하나로만 보낸다. 밖으로 보내기 바로 앞에서 늘 _guard("ai")(use_ai 꺼짐·곡 첫머리 holding)를 본다.
#   claude_api   Anthropic API(anthropic 패키지). 키: 설정(키체인) → 환경변수 ANTHROPIC_API_KEY → `ant auth login`
#   claude_code  이 맥의 Claude Code(`claude -p`). 그 프로그램에 로그인한 구독이 있으면 그것, 없으면 Anthropic API(환경변수·ant 로그인)
#   openai_api   OpenAI Chat Completions(패키지 없이 urllib). 키: 설정 → 환경변수 OPENAI_API_KEY. 모델 이름이 있어야 한다
#   codex        이 맥의 OpenAI Codex CLI(`codex exec`), 그 프로그램에 로그인한 계정
#   gemini_api   Google AI Studio generateContent(urllib). 키: 설정 → 환경변수 GEMINI_API_KEY. 모델 이름이 있어야 한다
# Gemini 는 API 키로만 잇는다. Gemini CLI(구글 계정 로그인)를 다른 프로그램이 부려 쓰는 것은 그 약관이 계정 정지 사유로 적고 있다.
# 키 값은 기록·응답·오류 문장에 넣지 않는다(_mask).

AI_BACKENDS = {
    "claude_api": "Claude — Anthropic API 키",
    "claude_code": "Claude — 이 맥의 Claude Code",
    "openai_api": "ChatGPT — OpenAI API 키",
    "codex": "ChatGPT — 이 맥의 Codex CLI",
    "gemini_api": "Gemini — Google AI Studio API 키",
}
NO_BACKEND = "AI 연결을 고르지 않았습니다 — 설정 › 서비스에서 AI 연결을 고르세요"
OPENAI_URL = "https://api.openai.com/v1/chat/completions"
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
AI_TIMEOUT = 180.0
# Anthropic 의 서버 쪽 대체 모델(refusal 때 다른 모델로 다시 씀)을 받는 모델. 다른 모델 이름을 고르면 그 인자를 보내지 않는다.
_FALLBACK_MODELS = {"claude-sonnet-5-5", "claude-opus-5-5", "claude-opus-5", "claude-fable-5-1", "claude-fable-5-2"}
_KEYS = {"anthropic": ("anthropic_api_key", "ANTHROPIC_API_KEY"), "openai": ("openai_api_key", "OPENAI_API_KEY"),
         "gemini": ("gemini_api_key", "GEMINI_API_KEY")}
TEST_PROMPT = "연결 시험이다. «연결됨» 한 마디로만 답하라."
TEST_SYSTEM = "너는 연결 시험에 짧게 답한다."


def backend() -> str:
    """고른 AI 연결(설정 ai_backend). 예전 이름 "api" 는 claude_api. 고르지 않았으면 ""."""
    b = (getattr(_CFG, "ai_backend", "") or "") if _CFG is not None else ""
    return "claude_api" if b == "api" else b


def _cfg_str(name: str) -> str:
    return str(getattr(_CFG, name, "") or "").strip() if _CFG is not None else ""


def _key(service: str) -> tuple[str, str]:
    """(키, 어디서 왔나) — 설정(키체인) 먼저, 없으면 환경변수. 둘 다 없으면 ("", "")."""
    name, env = _KEYS[service]
    v = _cfg_str(name)
    if v:
        return v, "설정"
    v = os.environ.get(env, "").strip()
    return (v, "환경변수") if v else ("", "")


def _mask(text: str) -> str:
    """오류 문장에 키 값이 섞여 있으면 가린다(밖의 서비스가 답에 키를 되돌려 보내는 일에 대비)."""
    for name, env in _KEYS.values():
        for v in (_cfg_str(name), os.environ.get(env, "").strip()):
            if v and len(v) >= 6:
                text = text.replace(v, "(비밀값)")
    return text


def _has_credentials() -> bool:
    """Anthropic 인증 수단이 있어 보이는지(있기만 한지). 파일 내용은 열지 않는다. 진짜로 되는지는 첫 해설에서 안다."""
    if os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"):
        return True
    return (Path.home() / ".config/anthropic/credentials").is_dir()   # `ant auth login` 이 남기는 곳


# ---- claude_code: 이 맥의 Claude Code 에 맡긴다

_cli_seen: tuple[float, dict] | None = None


def _cli_path() -> str | None:
    """Claude Code 프로그램. launchd 의 PATH 에는 ~/.local/bin 이 없어서 직접도 찾아본다."""
    p = shutil.which("claude") or str(Path.home() / ".local/bin/claude")
    return p if os.access(p, os.X_OK) else None


def _cli_env() -> dict:
    """API 열쇠·주소는 넘기지 않는다. 넘기면 Claude Code 가 구독 대신 API(크레딧)로 쓴다."""
    return {k: v for k, v in os.environ.items()
            if not k.startswith(("ANTHROPIC_", "CLAUDECODE", "CLAUDE_CODE_")) or k == "CLAUDE_CODE_OAUTH_TOKEN"}


def _cli_status() -> dict:
    """`claude auth status` 를 읽는다(로그인 여부와 방식만, 열쇠는 보지 않는다). 1분 동안 기억한다."""
    global _cli_seen
    if _cli_seen and time.monotonic() - _cli_seen[0] < 60:
        return _cli_seen[1]
    cli, st = _cli_path(), {"logged_in": False}
    if cli:
        try:
            r = subprocess.run([cli, "auth", "status"], capture_output=True, text=True, timeout=20, env=_cli_env())
            d = json.loads(r.stdout or "{}")
            method = d.get("authMethod") or ""
            # 구독 로그인일 때만 쓴다. 구독 로그인이 없으면 Claude Code 가 `ant auth login`(Console) 로그인을
            # «oauth_token» 으로 집어 쓰고, 그러면 구독이 아니라 Console 크레딧으로 나간다(크레딧이 없으면 400).
            sub = bool(d.get("loggedIn")) and (method in ("claude.ai", "claudeai", "claude_ai") or bool(d.get("subscriptionType")))
            st = {"logged_in": sub, "method": method, "subscription": d.get("subscriptionType") or ""}
        except (OSError, subprocess.SubprocessError, ValueError) as e:
            st = {"logged_in": False, "error": str(e)}
    _cli_seen = (time.monotonic(), st)
    return st


def _write_cli(prompt: str, system: str = SYSTEM) -> tuple[str, str, str]:
    """Claude Code 를 한 번 부른다: 도구 없이, 사용자 설정(훅)·대화 기록 없이, 해설 지침만 주고."""
    _guard("ai")
    cli = _cli_path()
    work = Path(tempfile.gettempdir()) / "75music-claude"   # 빈 폴더. 위로 올라가도 CLAUDE.md 가 없다
    work.mkdir(exist_ok=True)
    cmd = [cli, "-p", "--model", MODEL, "--effort", EFFORT, "--system-prompt", system,
           "--tools", "", "--restricted", "--strict-mcp-config", "--no-session-persistence",
           "--output-format", "json"]
    try:
        # 효율 코어로(media.low_priority): 재생 엔진이 쓰는 성능 코어를 비켜 간다
        r = subprocess.run(media.low_priority(cmd), input=prompt, capture_output=True, text=True, timeout=300,
                           cwd=work, env=_cli_env())
    except subprocess.TimeoutExpired:
        raise ValueError("Claude 가 5분 안에 해설을 끝내지 못했습니다. 다시 눌러 보세요")
    except OSError as e:
        raise ValueError(f"Claude Code 를 실행하지 못했습니다: {e}")
    try:
        d = json.loads(r.stdout)
    except ValueError:
        raise ValueError(f"Claude Code 가 알 수 없는 답을 했습니다: {(r.stderr or r.stdout).strip()[:300]}")
    text = (d.get("result") or "").strip()
    if d.get("is_error") or r.returncode != 0 or not text:
        global _cli_seen
        _cli_seen = None            # 로그인이 풀렸을 수 있다. 다음에 다시 확인한다
        raise ValueError(f"Claude(구독) 오류: {text or d.get('subtype') or r.returncode}")
    used = d.get("usage") or {}
    mu = d.get("modelUsage") or {}
    # 보조 모델(작은 모델)도 함께 적혀 온다. 글을 쓴 모델은 출력이 가장 많은 쪽이다.
    models = sorted(mu, key=lambda k: -((mu[k] or {}).get("outputTokens") or 0))
    return text, (models[0] if models else MODEL), f"입력 {used.get('input_tokens')}, 출력 {used.get('output_tokens')} 토큰, 구독"


# ---- codex: 이 맥의 OpenAI Codex CLI 에 맡긴다

_codex_seen: tuple[float, dict] | None = None


def _codex_path() -> str | None:
    """Codex CLI 프로그램. launchd 의 PATH 에는 Homebrew 자리가 없을 수 있어 흔한 자리도 찾아본다."""
    for p in (shutil.which("codex"), "/opt/homebrew/bin/codex", "/usr/local/bin/codex", str(Path.home() / ".local/bin/codex")):
        if p and os.access(p, os.X_OK):
            return p
    return None


def _codex_env() -> dict:
    """API 키·주소 환경변수는 넘기지 않는다 — `codex login` 으로 정한 그 프로그램의 로그인을 쓰게."""
    return {k: v for k, v in os.environ.items() if k not in ("OPENAI_API_KEY", "CODEX_API_KEY", "OPENAI_BASE_URL")}


def _codex_status() -> dict:
    """`codex login status` 를 읽는다(로그인 여부와 방식만 — 출력 글은 내보내지 않는다). 1분 동안 기억한다."""
    global _codex_seen
    if _codex_seen and time.monotonic() - _codex_seen[0] < 60:
        return _codex_seen[1]
    cli = _codex_path()
    st: dict = {"installed": bool(cli), "logged_in": False}
    if cli:
        try:
            r = subprocess.run([cli, "login", "status"], capture_output=True, text=True, timeout=20, env=_codex_env())
            out = ((r.stdout or "") + "\n" + (r.stderr or "")).lower()
            ok = r.returncode == 0 and "logged in" in out and "not logged in" not in out
            method = "ChatGPT" if "chatgpt" in out else ("API 키" if "api key" in out else "")
            st = {"installed": True, "logged_in": ok, "method": method}
        except (OSError, subprocess.SubprocessError) as e:
            st = {"installed": True, "logged_in": False, "error": type(e).__name__}
    _codex_seen = (time.monotonic(), st)
    return st


def _write_codex(prompt: str, system: str = SYSTEM) -> tuple[str, str, str]:
    """Codex CLI 를 한 번 부른다: 빈 작업 폴더, 읽기 전용, 세션을 남기지 않고, 마지막 답만 파일(-o)로 받는다."""
    global _codex_seen
    _guard("ai")
    cli = _codex_path()
    if not cli:
        raise ValueError("Codex CLI 가 없습니다. 설치한 뒤 터미널에서 codex login 을 하세요")
    work = Path(tempfile.gettempdir()) / "75music-codex"    # 빈 폴더(-C). 답 파일은 이 밖에 둔다
    work.mkdir(exist_ok=True)
    model = _cfg_str("codex_model")
    fd, out_path = tempfile.mkstemp(prefix="75music-codex-", suffix=".txt")
    os.close(fd)
    cmd = [cli, "exec", "--skip-git-repo-check", "--ephemeral", "-s", "read-only", "--color", "never",
           "-C", str(work), "-o", out_path, *(["-m", model] if model else []), "-"]
    try:
        try:
            r = subprocess.run(media.low_priority(cmd), input=f"{system}\n\n---\n\n{prompt}", capture_output=True,
                               text=True, timeout=300, cwd=work, env=_codex_env())
        except subprocess.TimeoutExpired:
            raise ValueError("Codex 가 5분 안에 끝내지 못했습니다. 다시 눌러 보세요")
        except OSError as e:
            raise ValueError(f"Codex CLI 를 실행하지 못했습니다({type(e).__name__})")
        try:
            text = Path(out_path).read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            text = ""
    finally:
        with contextlib.suppress(OSError):
            os.unlink(out_path)
    if r.returncode != 0 or not text:
        _codex_seen = None            # 로그인이 풀렸을 수 있다. 다음에 다시 확인한다
        tail = _mask(" ".join((r.stderr or r.stdout or "").split())[-300:])
        raise ValueError(f"Codex 오류: {tail or r.returncode}")
    return text, model or "Codex 기본 모델", "Codex"


# ---- API 키 길(urllib): OpenAI · Gemini

def _api_error(e: urllib.error.HTTPError, who: str) -> str:
    """HTTP 오류 답을 사람이 읽을 한 문장으로(키 값은 가린다)."""
    try:
        d = json.loads(e.read().decode("utf-8", "replace") or "{}")
        err = d.get("error") if isinstance(d, dict) else None
        msg = (err.get("message") if isinstance(err, dict) else err) or ""
    except (OSError, ValueError, AttributeError):
        msg = ""
    msg = _mask(" ".join(str(msg).split()))[:200]
    if e.code in (401, 403):
        why = f"{who} API 키가 맞지 않거나 권한이 없습니다 — 설정 › 서비스에서 키를 확인하세요"
    elif e.code == 404:
        why = f"{who} 가 모델을 찾지 못했습니다 — 설정 › 서비스의 모델 이름을 확인하세요"
    elif e.code == 429:
        why = f"{who} 요청이 많거나 사용 한도·크레딧이 모자랍니다. 조금 뒤에 다시 하거나 계정을 확인하세요"
    else:
        why = f"{who} 오류 {e.code}"
    return f"{why}{f' ({msg})' if msg else ''}"


def _post_json(url: str, body: dict, headers: dict, who: str) -> dict:
    req = urllib.request.Request(url, data=json.dumps(body, ensure_ascii=False).encode("utf-8"), method="POST",
                                 headers={"Content-Type": "application/json", "User-Agent": user_agent(), **headers})
    try:
        with urllib.request.urlopen(req, timeout=AI_TIMEOUT) as r:
            d = json.load(r)
    except urllib.error.HTTPError as e:
        raise ValueError(_api_error(e, who)) from None
    except (OSError, TimeoutError):
        raise ValueError(f"{who} 에 연결하지 못했습니다(인터넷 확인)") from None
    except ValueError:
        raise ValueError(f"{who} 가 알 수 없는 답을 했습니다") from None
    if not isinstance(d, dict):
        raise ValueError(f"{who} 가 알 수 없는 답을 했습니다")
    return d


def _write_openai(prompt: str, system: str = SYSTEM) -> tuple[str, str, str]:
    """OpenAI Chat Completions. 표본 추출 인자(temperature 등)는 보내지 않는다."""
    _guard("ai")
    key, _ = _key("openai")
    model = _cfg_str("openai_model")
    if not key:
        raise ValueError("OpenAI API 키가 없습니다 — 설정 › 서비스 «OpenAI API 키»에 넣으세요(또는 환경변수 OPENAI_API_KEY)")
    if not model:
        raise ValueError("OpenAI 모델 이름을 넣으세요(설정 › 서비스)")
    d = _post_json(OPENAI_URL, {"model": model, "messages": [{"role": "system", "content": system},
                                                             {"role": "user", "content": prompt}]},
                   {"Authorization": f"Bearer {key}"}, "OpenAI")
    try:
        msg = d["choices"][0]["message"]
    except (KeyError, IndexError, TypeError):
        raise ValueError("OpenAI 가 알 수 없는 답을 했습니다") from None
    text = (msg.get("content") or "").strip() if isinstance(msg, dict) and isinstance(msg.get("content"), str) else ""
    if not text:
        if isinstance(msg, dict) and msg.get("refusal"):
            raise ValueError("OpenAI 모델이 이 요청을 거절했습니다")
        raise ValueError("해설이 비어 있습니다. 다시 눌러 보세요")
    u = d.get("usage") or {}
    return text, d.get("model") or model, f"입력 {u.get('prompt_tokens')}, 출력 {u.get('completion_tokens')} 토큰, OpenAI API"


def _write_gemini(prompt: str, system: str = SYSTEM) -> tuple[str, str, str]:
    """Gemini generateContent. 표본 추출 인자(temperature·top_p·top_k)는 보내지 않는다. 마지막 차례는 user 다."""
    _guard("ai")
    key, _ = _key("gemini")
    model = _cfg_str("gemini_model").removeprefix("models/")
    if not key:
        raise ValueError("Gemini API 키가 없습니다 — 설정 › 서비스 «Gemini API 키»에 넣으세요(또는 환경변수 GEMINI_API_KEY)")
    if not model:
        raise ValueError("Gemini 모델 이름을 넣으세요(설정 › 서비스)")
    body = {"system_instruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": prompt}]}]}
    d = _post_json(GEMINI_URL.format(model=urllib.parse.quote(model, safe="-._~")), body, {"x-goog-api-key": key}, "Gemini")
    cands = d.get("candidates") or []
    if not cands:
        block = (d.get("promptFeedback") or {}).get("blockReason")
        raise ValueError(f"Gemini 가 이 요청을 막았습니다({block})" if block else "해설이 비어 있습니다. 다시 눌러 보세요")
    c0 = cands[0] if isinstance(cands[0], dict) else {}
    parts = (c0.get("content") or {}).get("parts") or []
    text = "".join(p.get("text") or "" for p in parts if isinstance(p, dict) and not p.get("thought")).strip()
    if not text:
        if c0.get("finishReason") in ("SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST", "RECITATION"):
            raise ValueError(f"Gemini 가 이 요청을 거절했습니다({c0['finishReason']})")
        raise ValueError("해설이 비어 있습니다. 다시 눌러 보세요")
    u = d.get("usageMetadata") or {}
    return (text, d.get("modelVersion") or model,
            f"입력 {u.get('promptTokenCount')}, 출력 {u.get('candidatesTokenCount')} 토큰, Gemini API")


# ---- 상태와 한 곳(디스패처)

def ai_status() -> dict:
    """곡 이야기 화면이 쓰는 상태. 설정 › 서비스에서 꺼 두었으면 로그인을 알아보지도 않고 «꺼 둠»."""
    if not _on("ai"):
        return {"ready": False, "off": True, "why": "AI 해설 꺼 둠 — 설정 › 서비스에서 켤 수 있습니다"}
    return ai_ready()


def _anthropic_ok() -> bool:
    try:
        import anthropic  # noqa: F401
    except ImportError:
        return False
    return True


def ai_ready() -> dict:
    """켜고 끄기와 상관없이, 고른 AI 연결을 지금 쓸 수 있는지(설정 › 서비스·점검에 보인다).
    로그인 방식·키가 있는지만 보고 키 값은 내보내지 않는다. 밖으로 요청을 보내지 않는다."""
    b = backend()
    out: dict = {"backend": b, "name": AI_BACKENDS.get(b, "")}
    if b == "claude_code":
        cli = _cli_status()
        if cli.get("logged_in"):
            return out | {"ready": True, "model": MODEL, "via": "구독", "method": cli.get("method")}
        if not _anthropic_ok() or not _has_credentials():
            return out | {"ready": False, "why": "Claude 로그인이 아직 없습니다. 터미널에서 claude auth login(구독)을 하세요"}
        return out | {"ready": True, "model": MODEL, "via": "API"}
    if b == "claude_api":
        if not _anthropic_ok():
            return out | {"ready": False, "why": "anthropic 패키지가 없습니다 — 설치 필요: .venv/bin/pip install anthropic"}
        key, where = _key("anthropic")
        if not key and not _has_credentials():
            return out | {"ready": False, "why": "Anthropic API 키가 없습니다 — 설정 › 서비스 «Anthropic API 키»에 넣으세요"
                                                 "(또는 환경변수 ANTHROPIC_API_KEY · 터미널에서 ant auth login)"}
        return out | {"ready": True, "model": _cfg_str("claude_model") or MODEL, "via": "API",
                      "key_from": where or "환경변수·ant auth login"}
    if b in ("openai_api", "gemini_api"):
        who, svc = ("OpenAI", "openai") if b == "openai_api" else ("Gemini", "gemini")
        key, where = _key(svc)
        model = _cfg_str(f"{svc}_model")
        if not key:
            return out | {"ready": False, "why": f"{who} API 키가 없습니다 — 설정 › 서비스 «{who} API 키»에 넣으세요"
                                                 f"(또는 환경변수 {_KEYS[svc][1]})"}
        if not model:
            return out | {"ready": False, "why": f"모델 이름을 넣으세요 — 설정 › 서비스 «{who} 모델»", "need_model": True}
        return out | {"ready": True, "model": model, "via": f"{who} API", "key_from": where}
    if b == "codex":
        st = _codex_status()
        if not st.get("installed"):
            return out | {"ready": False, "why": "Codex CLI 가 없습니다 — 설치한 뒤 터미널에서 codex login 을 하세요"}
        if not st.get("logged_in"):
            return out | {"ready": False, "why": "Codex 로그인이 없습니다 — 터미널에서 codex login 을 하세요"}
        return out | {"ready": True, "model": _cfg_str("codex_model") or "Codex 기본 모델", "via": "Codex",
                      "method": st.get("method")}
    return out | {"ready": False, "why": NO_BACKEND}


def _ai_write(prompt: str, system: str = SYSTEM) -> tuple[str, str, str, str]:
    """AI 호출의 한 곳: 고른 연결 하나로 보낸다. (글, 모델, 쓴 양, 길 이름). 실패하면 ValueError(화면에 보일 문장)."""
    b = backend()
    if b == "claude_code":           # 예전 판과 같은 길: 구독 로그인이 있으면 Claude Code, 없으면 Anthropic API
        if _cli_status().get("logged_in"):
            return (*_write_cli(prompt, system), "구독")
        return (*_write_api(prompt, system), "API")
    if b == "claude_api":
        key, _ = _key("anthropic")
        return (*_write_api(prompt, system, api_key=key or None, model=_cfg_str("claude_model") or MODEL,
                            keyed=True), "API")
    if b == "openai_api":
        return (*_write_openai(prompt, system), "OpenAI API")
    if b == "codex":
        return (*_write_codex(prompt, system), "Codex")
    if b == "gemini_api":
        return (*_write_gemini(prompt, system), "Gemini API")
    _guard("ai")
    raise ValueError(NO_BACKEND)


def test_backend() -> dict:
    """설정 › 서비스의 «연결 시험»: 사람이 누를 때만, 고른 길로 아주 짧은 요청 하나. 실패하면 ValueError."""
    if not _on("ai"):
        raise ServiceOff("AI 해설 꺼 둠 — 설정 › 서비스에서 켤 수 있습니다")
    t0 = time.monotonic()
    try:
        text, model, used, via = _ai_write(TEST_PROMPT, TEST_SYSTEM)
    except ValueError as e:
        raise ValueError(_mask(str(e))) from None
    log.info("AI 연결 시험: %s · %s (%s)", backend(), model, used)
    return {"ok": True, "backend": backend(), "model": model, "via": via, "reply": _mask(text)[:200],
            "ms": round((time.monotonic() - t0) * 1000)}


def _material(song: dict, mb: dict, ly: dict | None) -> str:
    lines = ["곡 자료"]

    def put(label, v):
        if v:
            lines.append(f"- {label}: {v}")

    put("제목", song.get("title"))
    put("아티스트", song.get("artist"))
    put("앨범", song.get("album"))
    if song.get("album_artist") and song.get("album_artist") != song.get("artist"):
        put("앨범 아티스트", song.get("album_artist"))
    put("연도", song.get("year"))
    put("장르", song.get("genre"))
    put("작곡가(태그)", song.get("composer"))
    put("연주자(태그)", song.get("performer"))
    if song.get("length"):
        m, s = divmod(int(song["length"]), 60)
        put("길이", f"{m}분 {s}초")
    if mb and mb.get("found"):
        same = mb.get("album_match", True)
        if same:
            put("MusicBrainz 첫 발매", mb.get("first_release"))
        for role, names in (mb.get("credits") or {}).items():
            put(f"MusicBrainz {role}", ", ".join(names))
        if same:
            put("MusicBrainz 연주", ", ".join(mb.get("performers") or []))
        else:
            lines.append("- MusicBrainz: 이 앨범의 녹음은 찾지 못했다. 작곡·작사만 믿고, 발매일·연주자는 쓰지 않는다")
        put("MusicBrainz 장르", ", ".join(mb.get("genres") or []))
    else:
        lines.append("- MusicBrainz: 찾지 못함(곡에 대해 확인된 자료가 적다)")
    if ly is not None:
        if ly.get("instrumental"):
            lines.append("- 가사: 연주곡")
        elif ly.get("found"):
            lines.append("\n가사(해설용. 그대로 옮겨 적지 말 것)\n" + ly["plain"][:6000])
    return "\n".join(lines)


def write(key: str, style: str, refresh: bool = False) -> dict:
    """해설 한 편을 쓴다(이미 있으면 그대로 돌려준다). 실패하면 ValueError(화면에 보일 문장)."""
    if style not in STYLES:
        raise ValueError("모르는 해설 종류입니다")
    if not refresh:
        hit = _get(f"ai:{style}", key)
        if hit:
            return hit | {"cached": True}
    if not _on("ai"):
        raise ServiceOff("AI 해설 꺼 둠 — 설정 › 서비스에서 켤 수 있습니다")
    song = _get("song", key)
    if not song:
        raise ValueError("곡 정보를 먼저 읽어야 합니다. 곡 이야기 화면을 다시 여세요")
    mb = _get("mb", key) or {}
    ly = _get("lyrics", key) if style == "lyrics" else None
    if style == "lyrics" and not (ly and ly.get("found") and ly.get("plain")):
        raise ValueError("가사를 찾지 못한 곡이라 가사 번역·해설을 쓸 수 없습니다")
    name, how = STYLES[style]
    prompt = f"{_material(song, mb, ly)}\n\n해설 종류: {name}\n{how}"
    text, model, used, via = _ai_write(prompt)
    out = {"text": text, "model": model, "style": style, "name": name, "at": time.time(), "via": via}
    _put(f"ai:{style}", key, out)
    log.info("해설 씀: %s · %s · %s (%s)", song.get("title"), name, model, used)
    return out | {"cached": False}


def _write_api(prompt: str, system: str = SYSTEM, api_key: str | None = None, model: str = MODEL,
               keyed: bool = False) -> tuple[str, str, str]:
    """Anthropic API 로 쓴다(Console 크레딧). keyed: claude_api 길(설정의 키 → 환경변수 → ant 로그인).
    keyed 가 아니면 claude_code 길의 대체(구독 로그인이 없을 때) — 환경변수·ant 로그인만 쓴다."""
    _guard("ai")
    try:
        import anthropic
    except ImportError:
        raise ValueError("anthropic 패키지가 없습니다 — 설치 필요: .venv/bin/pip install anthropic" if keyed
                         else "Claude 로그인이 아직 없습니다. 터미널에서 claude auth login(구독)을 하세요")
    extra = ({"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}   # 안전 검사로 거절되면 서버가 다른 모델로 다시 쓴다
             if model in _FALLBACK_MODELS else {})
    try:
        client = anthropic.Anthropic(api_key=api_key, timeout=180.0) if api_key else anthropic.Anthropic(timeout=180.0)
        resp = client.beta.messages.create(
            model=model,
            max_tokens=16000,
            system=system,
            output_config={"effort": EFFORT},
            messages=[{"role": "user", "content": prompt}],
            **extra,
        )
    except anthropic.AuthenticationError:
        raise ValueError("Anthropic API 키가 맞지 않습니다 — 설정 › 서비스에서 다시 넣으세요" if keyed else
                         "Claude API가 로그인을 받지 않았습니다. 로그인이 끝났을 수 있습니다: 터미널에서 ant auth login 을 다시 하세요")
    except anthropic.PermissionDeniedError:
        raise ValueError("Claude API 권한이 없습니다. 계정·결제 상태를 확인하세요")
    except anthropic.RateLimitError:
        raise ValueError("Claude API 요청이 많아 잠시 막혔습니다. 조금 뒤에 다시 누르세요")
    except anthropic.APIStatusError as e:
        raise ValueError(_mask(f"Claude API 오류 {e.status_code}: {e.message}"))
    except anthropic.APIConnectionError:
        raise ValueError("Claude API 에 연결하지 못했습니다(인터넷 확인)")
    except TypeError as e:          # 인증 수단을 못 찾으면 SDK 가 요청 전에 TypeError 로 멈춘다
        if "authentication" not in str(e):
            raise
        raise ValueError("Anthropic API 키가 없습니다 — 설정 › 서비스 «Anthropic API 키»에 넣거나 터미널에서 ant auth login 을 하세요"
                         if keyed else "Claude API 로그인이 아직 없습니다. 터미널에서 ant auth login 을 하세요")
    if resp.stop_reason == "refusal":
        raise ValueError("Claude 가 이 곡의 해설을 거절했습니다")
    text = "\n\n".join(b.text.strip() for b in resp.content if b.type == "text" and b.text.strip())
    if not text:
        raise ValueError("해설이 비어 있습니다. 다시 눌러 보세요")
    return text, resp.model, f"입력 {resp.usage.input_tokens}, 출력 {resp.usage.output_tokens} 토큰, API"
