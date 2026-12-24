"""내 음반의 곡 정보·약력·앨범 글을 미리 받아 둔다(0.5.20). 처음 트는 곡도 곡 이야기가 바로 보이게 하려는 것이다.

곡을 틀 때 곡 서랍(songstore)이 하는 일을, 아직 받지 않은 보관함 곡에 뒤 스레드 하나가 차례로 해 준다. 새 원천도 새 요청 꼴도 없다:
story 의 함수를 그대로 부른다. 저장 열쇠·값의 꼴·서비스마다의 요청 간격·스위치도 그대로다. 보내는 것도 곡을 틀 때와 같다.

차례(많이 들었거나 최근에 넣은 음반부터, _order):
 1. 음반마다 한 곡(받아 둔 것이 있는 곡, 없으면 첫 곡): MusicBrainz → 아티스트 약력 → 앨범 글 → Discogs
 2. 음반 차례로 모든 곡: MusicBrainz → 가사 → 아티스트 → 앨범 글 → 작곡가 → Discogs
걸음마다 먼저 밖에 묻지 않고 해 본다(story.holding). 다 저장돼 있으면 그대로 넘어가고, 모자랄 때만 밖에 묻고 GAP 초 쉰다.
다 받은 것은 story_cache 의 'prefill' 줄에 적는다(그때 켜져 있던 서비스 on, 아직 옮기지 않은 글 ko). 서버를 다시 켜도 이어서 한다.
나중에 서비스를 켜면 그 서비스가 on 에 없는 곡만 다시 본다. «없음»은 며칠이 지나도 여기서는 다시 묻지 않는다(그 곡을 틀 때 묻는다).

외국어 글은 받을 때 옮기지 않고 모아 둔다. 곡 하나를 받을 때마다 그 가운데 하나만 옮긴다(사이는 KO_GAP 초). 받기가 끝나면 남은 것을 잇는다.
설정의 «AI 연결»로 보낸다 — 고르지 않았거나 AI 해설을 껐으면 원문만 둔다. 고른 연결의 사용량이나 요금이 든다.
옮기기가 두 번 잇달아 안 되면(사용량이 찼거나 로그인·키가 풀렸다) RETRY 초 동안 옮기지 않는다. 받기는 이어 간다. AI 연결을 바꾸면 곧바로 다시 해 본다.

가장 낮은 순위다. 아래 가운데 하나라도 해당하면 시작하지 않고 기다린다(_why): 곡 첫머리의 조용한 시간 · 곡이 곧 끝남 · 지금 곡과
다음 곡의 일 · 화면 요청 · 보관함 읽는 중 · 장치 레이트 맞추기 · ECM 받기 · 참여자 채우기 · 음량 재기. 이미 시작한 물음 하나는 끝까지 간다.
ECM 은 못 찾은 음반을 검색으로 찾는 걸음(2분에 한 번만 묻고 몇 시간이 걸린다)에서만 함께 돌고, 그때도 번역은 하지 않는다.
실패: 한 서비스가 FAILS 번 잇달아 안 되면 RETRY 초 동안 그 서비스를 쉰다. 위키백과면 바퀴를 그만두고 그만큼 뒤에 다시 한다.
MusicBrainz 가 답하지 않으면 story 의 차단기가 쉬게 한다(story.mb_resting). 그동안 곡 정보와 그 번호로 찾는 약력·앨범 글만 미루고 가사·Discogs 는
이어 받는다. 쉬는 시간이 끝나면 다음 곡의 물음이 떠 본다. 미룬 곡은 표를 적지 않으므로 RETRY 초 뒤의 바퀴에서 다시 한다.
한 곡만 거듭 안 되면 ITEM_WAIT 초 미루고, ITEM_TRIES 번이면 받은 데까지로 끝낸다.
"""
from __future__ import annotations

import json
import logging
import math
import os
import threading
import time
from typing import Callable

from . import db, songstore, story

log = logging.getLogger("1975.prefill")

FIRST = 300.0            # 켠 뒤 이만큼은 받지 않는다(초). ECM(2분 뒤)이 먼저 시작한다
GAP = 6.0                # 밖에 물은 걸음 뒤에 쉬는 시간. 서비스마다의 간격(1~1.1초)에 더해진다
KO_GAP = 20.0            # 번역 사이
RETRY = 1800.0           # 실패가 이어져 그만둔 바퀴는 이만큼 뒤에 다시
EVERY = 6 * 3600.0       # 다 받은 뒤에 다시 살피는 간격(보관함을 다시 읽거나 서비스를 켜면 곧바로)
FAILS = 3
ITEM_WAIT = 6 * 3600.0
ITEM_TRIES = 3
END_KO = 60.0            # 지금 곡이 이만큼 안 남았으면 번역을 시작하지 않는다(받기는 songstore.AHEAD_END)
PUT_EVERY = 900.0        # 새 저장본을 참여 정보(people)에 알리는 간격
NEW_DAYS = 30.0          # 새로 넣은 음반의 가산점이 줄어드는 빠르기(일)

_cfg = None
_songs: Callable[[], list[dict]] = list             # 보관함 곡 전부: [{id, album_id, song}] (음반 안의 차례대로)
_song: Callable[[int], dict | None] = lambda tid: None      # 곡 번호 → 곡 정보
_rep: Callable[[int], dict | None] = lambda aid: None       # 음반 번호 → 그 음반을 대신할 곡
_scanning: Callable[[], bool] = lambda: False
_scan_done: Callable[[], float | None] = lambda: None
_others: Callable[[], str] = str                    # 비켜야 할 다른 뒤 일: "" | "ecm" | "ecm-search" | "people" | "loudness"
_started = False

_lock = threading.Lock()
_plan: dict | None = None        # {scan, albums: [(표 열쇠, 음반 번호, 이름)], songs: [(표 열쇠, 곡 번호)], names}
_marks: dict[str, frozenset] | None = None          # 표 열쇠 → 받을 때 켜져 있던 서비스
_ko: dict[tuple[str, str], None] = {}               # 옮길 글(넣은 차례대로)
_wait_until: dict[str, float] = {}                  # 거듭 안 된 것: 표 열쇠 → 이때까지 미룬다(monotonic)
_tries: dict[str, int] = {}
_puts: list[tuple[str, str]] = []
_put_at = 0.0
_ko_at = -1e9
_ko_fails = 0
_ko_rest = 0.0                                      # 이때까지는 옮기지 않는다(monotonic)
_ko_ai = ""                                         # 그때의 AI 연결. 바뀌면 쉬던 것을 잊고 다시 해 본다
_run = {"running": False, "phase": "", "current": "", "rest": "", "last_error": "", "translated": 0}


MB_OFF = "MusicBrainz: 지금 답하지 않아 곡 정보를 미뤄 두었습니다. 가사와 Discogs 는 이어 받습니다"


class _Stop(Exception):
    """이번 바퀴를 그만둔다. again: 곧바로 새로 시작한다(보관함·설정이 바뀜). 아니면 RETRY 초 뒤."""

    def __init__(self, again: bool):
        self.again = again


# ------------------------------------------------------------ 무엇을 받을까

def _services() -> frozenset:
    """지금 받을 수 있는 서비스. 약력·앨범 글은 MusicBrainz 번호로 고르므로 둘 다 켜져 있을 때만."""
    if not getattr(_cfg, "use_prefill", True):
        return frozenset()
    on = {s for s in ("musicbrainz", "lyrics") if story._on(s)}
    if "musicbrainz" in on and story._on("wikipedia"):
        on.add("wikipedia")
    if story._on("discogs") and getattr(_cfg, "discogs_token", ""):
        on.add("discogs")
    return frozenset(on)


def _ai() -> str:
    """번역을 보낼 AI 연결. AI 해설을 껐거나 연결을 고르지 않았으면 빈 글."""
    return story.backend() if story._on("ai") else ""


def _order(rows: list[dict], now: float) -> list[dict]:
    """많이 들은 음반과 최근에 넣은 음반이 앞. 열 번 들은 음반과 막 넣은 음반이 비슷하다."""
    def score(a: dict) -> float:
        days = max(0.0, now - (a["added_at"] or 0)) / 86400
        return math.log1p(a["plays"]) + 3 * math.exp(-days / NEW_DAYS)
    return sorted(rows, key=lambda a: (-round(score(a), 6), -(a["added_at"] or 0), a["id"]))


def _make_plan() -> dict:
    global _marks
    if _marks is None:
        marks, ko = {}, {}
        for r in db.rows("SELECT key, value FROM story_cache WHERE kind = 'prefill' ORDER BY at"):
            v = json.loads(r["value"])
            marks[r["key"]] = frozenset(v.get("on") or ())
            ko.update(dict.fromkeys((k, c) for k, c in v.get("ko") or ()))
        left = {(r["kind"], r["key"]) for r in db.rows(
            "SELECT kind, key FROM story_cache WHERE kind IN ('artist', 'album') AND instr(value, '\"text_ko\"') = 0")}
        _ko.update(dict.fromkeys(k for k in ko if k in left))
        _marks = marks
    scan = _scan_done()
    albums = _order([dict(r) for r in db.rows(
        "SELECT a.id, a.key, a.title, a.added_at, COALESCE(SUM(t.play_count), 0) plays "
        "FROM albums a JOIN tracks t ON t.album_id = a.id GROUP BY a.id")], time.time())
    by: dict[int, list] = {}
    names: dict[str, tuple] = {}         # 곡마다 약력을 볼 첫 아티스트·첫 작곡가(번역 어림에 쓴다)
    for r in _songs():
        s = r["song"]
        if not s.get("title"):
            continue
        k = "s:" + story.song_key(s)
        by.setdefault(r["album_id"], []).append((k, r["id"]))
        who = story._composer_split(s.get("composer") or "")
        names[k] = tuple({story._norm(n) for n in (story._first_artist(s.get("artist") or ""), who[0] if who else "") if n})
    songs = {k: tid for a in albums for k, tid in by.get(a["id"], ())}      # 열쇠가 같은 곡(디스크만 다른 같은 제목)은 한 번
    return {"scan": scan, "albums": [("a:" + a["key"], a["id"], a["title"]) for a in albums], "songs": list(songs.items()), "names": names}


def _due(key: str, on: frozenset) -> bool:
    """아직 받을 것이 있나(미뤄 둔 것도 남은 것이다)."""
    had = (_marks or {}).get(key)
    return bool(on) and (had is None or bool(on - had))


# ------------------------------------------------------------ 언제 쉴까

def _why(ko: bool = False) -> str:
    """지금 쉬어야 하는 까닭. 없으면 빈 글. ko: 번역을 시작하려 한다."""
    if _scanning():
        return "보관함을 읽는 중"
    if songstore.quiet_now() > 0:
        return "곡이 막 시작했음"
    if songstore.sound_busy():
        return "장치 레이트를 맞추는 중"
    left = songstore.ends_in()
    if left is not None and left < (END_KO if ko else songstore.AHEAD_END):
        return "곡이 곧 끝남"
    if songstore.working():
        return "지금 곡의 정보를 받는 중"
    if story.foreground_busy():
        return "화면이 묻는 중"
    other = _others()
    if other and (ko or other != "ecm-search"):
        return {"people": "보관함 참여자를 채우는 중", "loudness": "음량을 재는 중"}.get(other, "ECM 정보를 받는 중")
    return ""


def _calm(sig: tuple, ko: bool = False) -> None:
    """쉴 까닭이 없어질 때까지 기다린다. 그사이 설정이나 보관함이 바뀌었으면 바퀴를 새로 시작한다."""
    while True:
        if _sig() != sig:
            raise _Stop(True)
        _run["rest"] = _why(ko)
        if not _run["rest"]:
            return
        time.sleep(2.0)


def _sig() -> tuple:
    return _services(), _scan_done(), _ai()      # _ai: 나중에 켜거나 고르면 모아 둔 글을 곧바로 옮기기 시작한다


# ------------------------------------------------------------ 하나 받기

def _steps(key: str, song: dict, whole: bool) -> list[tuple[str, Callable[[], dict]]]:
    token = getattr(_cfg, "discogs_token", "") or ""
    mb = ("musicbrainz", lambda: story.musicbrainz(song))
    bio, page = ("wikipedia", lambda: story.artist(key)), ("wikipedia", lambda: story.album(key))
    dg = ("discogs", lambda: story.discogs(key, token))
    if not whole:
        return [mb, bio, page, dg]
    return [mb, ("lyrics", lambda: story.lyrics(song)), bio, page, ("wikipedia", lambda: story.composer(key)), dg]


def _have(fn: Callable[[], dict]) -> bool:
    """밖에 묻지 않고 답이 다 나오나."""
    try:
        with story.holding():
            fn()
    except story.Held:
        return False
    return not story.waited()


class _Round:
    """한 바퀴의 기억: 서비스마다 잇달아 안 된 수, 쉬는 서비스, 같은 음반의 Discogs 답."""

    def __init__(self, sig: tuple):
        self.sig, self.on = sig, sig[0]
        self.streak: dict[str, list[str]] = {}
        self.off: dict[str, float] = {}             # 쉬는 서비스 → 이때까지(monotonic)
        self.memo: dict[str, str] = {}
        self.album = None
        self.late = False                           # MusicBrainz 가 쉬어 미룬 것이 있다

    def failed(self, service: str, key: str) -> None:
        self.streak.setdefault(service, []).append(key)
        if len(self.streak[service]) < FAILS:
            return
        self.streak.pop(service)
        name = story.SERVICES[service]
        _run["last_error"] = f"{name}: 잇달아 답을 받지 못했습니다. 30분쯤 뒤에 다시 합니다"
        log.warning("미리 받아 두기: %s 가 %d번 잇달아 답하지 않았습니다", name, FAILS)
        if service in ("musicbrainz", "wikipedia"):
            raise _Stop(False)
        self.off[service] = time.monotonic() + RETRY

    def put_off(self) -> None:
        """MusicBrainz 가 쉬는 중이다. 앞서 안 된 것도 곡 탓이 아니니 다음 바퀴에 바로 다시 한다."""
        for k in self.streak.pop("musicbrainz", ()):
            _wait_until.pop(k, None)
        self.late, _run["last_error"] = True, MB_OFF

    def worked(self, service: str) -> None:
        """이 서비스는 답한다. 그러니 앞서 안 된 것은 서비스가 아니라 그 곡 탓이다."""
        if service == "musicbrainz" and _run["last_error"] == MB_OFF:
            _run["last_error"] = ""
        for k in self.streak.pop(service, ()):
            _tries[k] = _tries.get(k, 0) + 1
        if self.off.pop(service, None) is not None:
            _run["last_error"] = ""

    def item(self, mark: str, song: dict, whole: bool) -> None:
        """곡 하나. 다 받았으면 표를 적는다. 하나라도 못 받았으면 뒤로 미룬다."""
        key = story.song_key(song)
        if story._get("song", key) is None:
            story._put("song", key, song)           # 곡을 틀 때 gather 가 적는 것과 같은 줄(약력·앨범 글·Discogs 가 읽는다)
        ko: dict[tuple[str, str], None] = {}
        whole_ok, no_mb = True, False
        for service, fn in _steps(key, song, whole):
            if service not in self.on:
                continue
            with story.saving(self.memo, _puts) as later:
                ok = _have(fn)
            if not ok:
                if self.off.get(service, 0) > time.monotonic():
                    whole_ok = False
                    continue
                if (service == "musicbrainz" and story.mb_resting()) or (no_mb and service == "wikipedia"):
                    whole_ok, no_mb = False, True   # 약력·앨범 글은 MusicBrainz 번호로 고른다
                    self.put_off()
                    continue
                _calm(self.sig)
                missed = story.missed()
                with story.saving(self.memo, _puts) as later:
                    try:
                        fn()
                    except Exception:
                        log.exception("미리 받아 두기 실패: %s «%s»", service, song.get("title"))
                    ok = _have(fn)
                time.sleep(GAP)
                if ok:
                    self.worked(service)
                elif story.missed() > missed and (story.mb_resting() or service == "wikipedia"):
                    whole_ok = False                # 이 곡이 아니라 MusicBrainz 탓이다(약력을 찾다가 막힌 것도)
                    no_mb |= service == "musicbrainz"
                    self.put_off()
                else:
                    whole_ok = False
                    if not story.foreground_busy():     # 화면 요청에 차례를 넘긴 것(story._mb_get)은 실패로 치지 않는다
                        _wait_until[mark] = time.monotonic() + ITEM_WAIT
                        self.failed(service, mark)
                    if service == "musicbrainz":
                        break                       # 나머지는 MusicBrainz 번호로 찾는다
            ko.update(dict.fromkeys(later))
        for k in ko:
            if _untranslated(*k):
                _ko.setdefault(k)
        if whole_ok or _tries.get(mark, 0) >= ITEM_TRIES:
            left = [list(k) for k in ko if k in _ko]
            story._put("prefill", mark, {"on": sorted(self.on)} | ({"ko": left} if left else {}))
            _marks[mark] = self.on
            _wait_until.pop(mark, None)

    def translate(self, drain: bool = False) -> None:
        """모아 둔 글을 옮긴다. drain 이 아니면 하나만, 그것도 전의 번역에서 KO_GAP 초가 지났을 때만."""
        global _ko_at, _ko_fails, _ko_rest
        for k in list(_ko):
            wait = _ko_at + KO_GAP - time.monotonic()
            if time.monotonic() < _ko_rest or not _ai() or (wait > 0 and not drain):
                return
            if not _untranslated(*k):
                _ko.pop(k, None)
                continue
            if not drain and _why(True):
                return                              # 받기는 이어 간다. 번역은 다음 곡 뒤에
            time.sleep(max(0.0, wait))
            _calm(self.sig, True)
            if not story.ai_status().get("ready"):
                _ko_rest = time.monotonic() + RETRY     # 로그인이나 키가 없다. 볼 때마다 CLI 를 부르지 않게
                return
            info = story._get(*k)
            _run["current"], was = info.get("title") or "", (_run["phase"], _run["current"])
            _run["phase"] = "translate"
            r = story._in_korean(*k, info)
            _run["phase"], _run["current"] = was
            _ko_at = time.monotonic()
            if r.get("why_en"):
                _ko_fails += 1
                _run["last_error"] = r["why_en"]
                if _ko_fails >= 2:
                    _ko_rest = time.monotonic() + RETRY
                    return
            else:
                _ko_fails = 0
                _ko.pop(k, None)
                _run["translated"] += 1
            if not drain:
                return


def _untranslated(kind: str, ckey: str) -> bool:
    v = story._get(kind, ckey)
    return bool(v and v.get("text") and v.get("lang") not in (None, "", "ko") and not v.get("text_ko"))


def _tell(force: bool = False) -> None:
    """모아 둔 새 저장본을 참여 정보에 알린다. 알림마다 사람 묶기를 처음부터 다시 하므로 PUT_EVERY 초에 한 번만."""
    global _put_at
    if not _puts or (not force and time.monotonic() - _put_at < PUT_EVERY):
        return
    _put_at = time.monotonic()
    puts, hook = list(dict.fromkeys(_puts)), story.on_put
    _puts.clear()
    for kind, key in puts if hook else ():
        hook(kind, key)


def run_once() -> float:
    """한 바퀴. 다음 바퀴까지 기다릴 초를 돌려준다."""
    global _plan, _ko_ai, _ko_rest, _ko_fails
    sig = _sig()
    if not sig[0]:
        return EVERY
    if sig[2] != _ko_ai:
        _ko_ai, _ko_rest, _ko_fails = sig[2], 0.0, 0
    _run.update(running=True, last_error="", rest="")
    try:
        _plan = _make_plan()
        rnd = _Round(sig)
        for phase, items in (("album", _plan["albums"]), ("song", _plan["songs"])):
            _run["phase"] = phase
            for it in items:
                mark = it[0]
                if not _due(mark, rnd.on) or _wait_until.get(mark, 0) > time.monotonic():
                    continue
                if _sig() != sig:
                    raise _Stop(True)
                song = _rep(it[1]) if phase == "album" else _song(it[1])
                if not song:
                    continue
                if song.get("album_id") != rnd.album:
                    rnd.album = song.get("album_id")
                    rnd.memo.clear()
                _run["current"] = f"{song.get('album') or ''}" + (f" — {song.get('title')}" if phase == "song" else "")
                rnd.item(mark, song, phase == "song")
                rnd.translate()
                _tell()
                time.sleep(0.02)                    # 다 저장된 곡이 이어질 때 화면 요청에 틈을 준다
            rnd.translate(drain=True)
        return RETRY if rnd.late or _ko and _ai() else EVERY
    except _Stop as e:
        return 0.0 if e.again else RETRY
    finally:
        _tell(force=True)
        _run.update(running=False, phase="", current="", rest="")


def _loop() -> None:
    global _plan
    story.set_background(True)
    due, sig = time.monotonic() + FIRST, None
    while True:
        try:
            time.sleep(5.0)
            if _scanning():
                continue
            if _plan is None or _plan["scan"] != _scan_done():
                _plan = _make_plan()                # 받기 전에도 남은 수를 말할 수 있게
            now = _sig()
            if time.monotonic() < due and (sig is None or now == sig):
                continue                            # sig 가 None: 켠 뒤 첫 바퀴는 FIRST 초를 꼭 기다린다
            sig = now
            due = time.monotonic() + run_once()
        except Exception:
            log.exception("미리 받아 두기 실패")
            due = time.monotonic() + RETRY


def start(cfg, songs, song, rep, scanning, scan_done, others) -> None:
    """서버를 켤 때(main._startup). 시험이 띄운 서버(M1975_NO_PREFILL)에서는 뒤 스레드를 만들지 않는다."""
    global _cfg, _songs, _song, _rep, _scanning, _scan_done, _others, _started
    _cfg, _songs, _song, _rep, _scanning, _scan_done, _others = cfg, songs, song, rep, scanning, scan_done, others
    if not _started and not os.environ.get("M1975_NO_PREFILL"):
        _started = True
        threading.Thread(target=_loop, name="prefill", daemon=True).start()


# ------------------------------------------------------------ 상태

_guess_memo: tuple | None = None


def _guess(plan: dict, on: frozenset) -> dict:
    """아직 받지 않은 것 가운데 번역이 필요할 글의 어림: 처음 보는 사람 수·남은 음반 수에, 지금까지 받은 글에서 외국어 글이 나온 비율을 곱한다.
    받은 것이 20건이 안 되면 비율을 모른다(texts None)."""
    global _guess_memo
    if _guess_memo and time.monotonic() - _guess_memo[0] < 60 and _guess_memo[1] is plan:
        return _guess_memo[2]
    if "wikipedia" not in on:
        out = {"people": 0, "albums": 0, "texts": 0}
    else:
        new, seen = set(), {r["key"] for r in db.rows("SELECT key FROM story_cache WHERE kind = 'artist'")}
        for k, _ in plan["songs"]:
            (new if _due(k, on) else seen).update(plan["names"].get(k, ()))
        people, albums = len(new - seen), sum(_due(k, on) for k, _, _ in plan["albums"])
        rate = {}
        for kind in ("artist", "album"):
            r = db.row("SELECT COUNT(*) n, SUM(instr(value, '\"lang\"') > 0 AND instr(value, '\"lang\": \"ko\"') = 0) f FROM story_cache WHERE kind = ?", (kind,))
            rate[kind] = (r["f"] or 0) / r["n"] if r["n"] >= 20 else None
        texts = None if None in rate.values() else round(people * rate["artist"] + albums * rate["album"])
        out = {"people": people, "albums": albums, "texts": texts}
    _guess_memo = (time.monotonic(), plan, out)
    return out


def status() -> dict:
    """설정 › 서비스의 한 줄. 밖에 묻지 않는다. 켠 직후라 아직 세지 못했으면 ready=False 이고 수가 없다.
    translate: waiting 받아 두었고 옮길 글, done 이번에 켠 뒤로 옮긴 글, guess 아직 받지 않은 것에서 더 나올 어림."""
    on, plan = _services(), _plan
    out = {"on": bool(getattr(_cfg, "use_prefill", True)), "services": sorted(on), "ready": plan is not None and _marks is not None,
           **{k: _run[k] for k in ("running", "phase", "current", "rest", "last_error")}}
    if not out["ready"]:
        return out
    for name in ("albums", "songs"):
        total = len(plan[name])
        done = sum((_marks.get(it[0]) is not None) and not (on - _marks[it[0]]) for it in plan[name])
        out[name] = {"total": total, "done": done, "pending": total - done}
    return out | {"translate": {"on": bool(_ai()), "waiting": len(_ko), "done": _run["translated"], "guess": _guess(plan, on)}}
