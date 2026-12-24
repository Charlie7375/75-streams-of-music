"""곡 서랍(2026-12-14): 한 번 들은 곡의 표지와 곡 이야기 자료를 저장해 두고, 두 번째부터는 바로 꺼낸다.

스트리밍 곡의 표지·곡 정보를 저장해 두었다가 두 번째 재생부터는 새로 불러오지 않고 바로 꺼내고,
꺼낸 뒤에 바뀐 부분이 있으면 반영한다.

하는 일 다섯:
 1. 표지 저장 — Apple Music 지금 곡의 표지를 곡 열쇠(아티스트·앨범·제목)로 디스크에 둔다(75 0.5.0 에서 다시 넣음 — 0.1.0 에서 뺐다).
    다음부터는 Music 앱에 묻지 않고 파일을 낸다(/api/applemusic/cover?k=sk-…). 서버를 다시 켜도 남는다.
    보관함 목록의 곡별 작은 표지(data/cache/am-art, 곡 번호로)는 그대로다 — 이것은 지금 곡 화면의 큰 표지다. 내 음반은 음원 폴더의 표지.
 2. 미리 받아 두기 — 새 곡이 4초(DWELL) 넘게 나오고 곡이 시작한 지 5초(QUIET)가 지나면 화면을 열지 않아도 곡 정보·가사·약력(첫 사람·첫 작곡가까지. 함께 적힌 나머지 사람은 탭을 열 때)·음반 글·
    MusicBrainz 에 없는 곡의 채울 값·Discogs 를 뒤에서 받아 둔다.
 3. 다음 곡(0.5.9) — 지금 곡의 일이 끝나면 바로 다음에 나올 곡 하나의 글도 같은 차례로 받아 둔다(_ahead). 그 곡이 시작하면 바로 보인다.
    무엇이 다음 곡인지는 main 이 알려 준다(next_tag·next_song). 하나만 앞서 받고, 곡이나 대기열이 바뀌면 그만둔다.
 4. 다시 확인 — 저장본을 쓴 곡은 하루에 한 번 뒤에서 원천에 다시 물어, 달라졌으면 저장본을 바꾸고 화면에 알린다(rev).
    찾아 둔 것을 «없음»으로 덮지 않고, 원문이 같으면 번역을 다시 하지 않는다(story.revalidate).
    AI 해설은 다시 쓰지 않는다.
 5. 나중에 채우기(0.5.20) — MusicBrainz 가 답하지 않아 빠진 몫을, 다시 답하면 받아 저장하고 화면에 알린다(_catch_up).
    지금 곡과 미리 받은 다음 곡만 한다. 빠진 것이 있는 곡은 «확인함»으로 적지 않는다.

화면이 /api/now 를 물을 때(seen)만 움직인다. 일은 작업 스레드 하나가 차례로 한다 — 요청을 붙잡지 않는다.
밖으로 나가는 것은 story 모듈이 원래 보내던 것과 같다(서비스 켜고 끄기도 그대로 따른다).
"""
from __future__ import annotations

import hashlib
import logging
import queue
import re
import threading
import time
from pathlib import Path
from typing import Callable

from . import db, story

log = logging.getLogger("1975.songstore")

DWELL = 4.0                 # 이만큼 이어서 나온 곡만 받는다(곡을 휙휙 넘길 때는 묻지 않는다). 0.5.9: 8초 → 4초(QUIET 보다 짧게 —
                            # 곡 처음부터 들으면 QUIET 가 정하고, 곡 중간에 처음 본 곡·되감은 곡에서만 이것이 정한다)
# 곡이 시작하고 이 시간 동안은 밖에 묻지 않는다(2026-12-15). 소리가 자리 잡는 동안(엔진이 장치 레이트를 바꾸고 새 곡을 여는 사이)
# 맥에 일을 얹지 않으려는 것이다. 곡 이야기 화면이 저절로 부르는 요청도 이 시간을 따른다(main._story_quiet).
# 0.5.9: 20초 → 5초. 곡마다 처음 20초 동안 곡 정보가 비어 보였다. 레이트 맞추기는 대개 곡 첫 1~4초에 끝난다(되감으면 그때부터 다시 센다).
QUIET = 5.0
RECHECK = 24 * 3600         # 저장본은 하루에 한 번만 다시 확인한다
AHEAD_END = 20.0            # 지금 곡이 이만큼(초) 안 남았으면 다음 곡의 일을 새로 시작하지 않는다(곡이 넘어가는 때에 일이 겹치지 않게)
AHEAD_TRIES = 3             # 받는 사이 다음 곡이 바뀌면(셔플·대기열) 새 다음 곡으로 다시 — 곡 하나에 이만큼까지
OWED_EVERY = 5.0            # 빠진 MusicBrainz 몫을 받을 때가 됐는지 이만큼(초)마다 본다(밖에 묻지 않는다)
OWED_GAP = 60.0             # 다시 받아 보는 사이(초). 안 될 때마다 두 배로, 30분까지. MusicBrainz 를 쉬는 동안(story.mb_resting)에는 하지 않는다
COVER_MAX = 10_000_000
_KEY = re.compile(r"sk-([0-9a-f]{16})-([0-9a-f]{6})")

_cfg = None
_am_cover: Callable[[str, Path], bool] | None = None      # Apple Music 지금 곡 표지를 파일에 적는 함수
_next_tag: Callable[[], str | None] | None = None         # 다음에 나올 곡의 표(밖에 묻지 않는다. 자주 불린다)
_next_song: Callable[[str], dict | None] | None = None    # 그 표의 곡 정보(Apple Music 이면 앱에 한 번 묻는다). 하나로 정해지지 않으면 None
_busy: Callable[[], bool] | None = None                   # 소리 쪽이 바쁜가(레이트 맞추기 등). 그동안 다음 곡의 일은 기다린다
_after: Callable[[str, dict], None] | None = None          # 곡 하나의 글을 다 저장한 뒤 부르는 함수(0.5.17: ECM 음반이면 공식 정보로 보강, main)
_q: "queue.Queue[tuple[str, dict, dict, bool]]" = queue.Queue(maxsize=50)
_lock = threading.Lock()
# start: 곡이 시작한 때(QUIET 를 센다) · sent: 이번에 작업 줄에 넣었나 · end: 곡이 끝날 때 어림(모르면 None)
_watch = {"key": None, "since": 0.0, "start": 0.0, "sent": False, "end": None}
_done: dict[str, float] = {}        # 이번에 켠 뒤로 맡긴 곡 → 시각(monotonic)
_covers: dict[str, dict | None] = {}  # 곡 열쇠 → 표지 기록(없으면 None). 데이터베이스를 매초 읽지 않으려고 기억한다
_rev = 0
_started = False
_owed: dict[str, tuple[dict, str, Callable[[], bool]]] = {}       # MusicBrainz 몫이 빠진 곡: 곡 열쇠 → (곡, 그때의 지금 곡, 이어서 해도 되나)
_owed_at, _owed_gap = 0.0, OWED_GAP   # 이때부터 다시 받아 본다(monotonic) · 또 안 되면 그다음까지의 사이
_working = False                      # 작업 스레드가 곡 하나를 다루는 중인가


def init(cfg, am_cover: Callable[[str, Path], bool] | None = None, next_tag=None, next_song=None, busy=None,
         after=None) -> None:
    global _cfg, _am_cover, _next_tag, _next_song, _busy, _after, _started
    _cfg, _am_cover, _next_tag, _next_song, _busy, _after = cfg, am_cover, next_tag, next_song, busy, after
    story.on_answer = _answered
    if not _started:
        _started = True
        threading.Thread(target=_work, name="songstore", daemon=True).start()


def rev() -> int:
    """저장본이 바뀔 때마다 하나씩 는다. 화면이 /api/now 에서 보고 곡 이야기를 다시 받는다."""
    return _rev


def bump() -> None:
    """화면이 곡 이야기를 다시 받게 한다(지금 곡에 보탤 아티스트가 늦게 온 Discogs 답으로 생겼을 때)."""
    global _rev
    _rev += 1


def _answered(job: tuple) -> None:
    """화면이 못 받고 돌아간 MusicBrainz 일의 답이 왔다(story.on_answer): 화면이 다시 받게 한다. 지나간 곡이면 알리지 않는다."""
    if job[0] != "mb" or job[1] == _watch["key"]:
        bump()


def _dir() -> Path:
    return _cfg.data_dir / "cache" / "cover"


def _cover_meta(key: str) -> dict | None:
    if key not in _covers:
        if len(_covers) > 2000:
            _covers.clear()
        m = story._get("cover", key)
        _covers[key] = m if m and (_dir() / f"{key}.{m.get('ext')}").is_file() else None
    return _covers[key]


def cover_key(key: str) -> str | None:
    """저장해 둔 표지가 있으면 화면에 줄 열쇠(sk-<곡 열쇠>-<그림 지문>). 그림이 바뀌면 열쇠도 바뀌어 화면이 새로 받는다."""
    m = _cover_meta(key)
    return f"sk-{key}-{m['sha'][:6]}" if m else None


def cover_file(k: str) -> tuple[Path, str] | None:
    """/api/applemusic/cover?k=sk-… 가 낼 파일과 형식."""
    m = _KEY.fullmatch(k or "")
    meta = _cover_meta(m.group(1)) if m else None
    if not meta or not meta["sha"].startswith(m.group(2)):     # 옛 그림의 열쇠다: 화면이 곧 새 열쇠를 받는다
        return None
    return _dir() / f"{m.group(1)}.{meta['ext']}", "image/png" if meta["ext"] == "png" else "image/jpeg"


def _save_cover(key: str, data: bytes, src: str) -> bool:
    """표지를 저장한다. 전과 같은 그림이면 아무것도 안 한다. 바뀌었으면 True."""
    ext = "png" if data[:8] == b"\x89PNG\r\n\x1a\n" else "jpg" if data[:2] == b"\xff\xd8" else ""
    if not ext or len(data) > COVER_MAX:
        return False
    sha = hashlib.sha1(data).hexdigest()
    old = _cover_meta(key)
    if old and old.get("sha") == sha:
        return False
    d = _dir()
    d.mkdir(parents=True, exist_ok=True)
    tmp = d / f"{key}.tmp"
    tmp.write_bytes(data)
    tmp.replace(d / f"{key}.{ext}")
    if old and old.get("ext") != ext:
        (d / f"{key}.{old['ext']}").unlink(missing_ok=True)
    meta = {"ext": ext, "sha": sha, "src": src, "size": len(data)}
    story._put("cover", key, meta)
    _covers[key] = meta
    return True


def _fetch_cover(key: str, src: dict) -> bool:
    """표지를 Music 앱에서 받아 저장한다. src: {"am": 곡 번호}. (주소로 받는 표지는 없다: 밖에 묻지 않는다.)"""
    data = b""
    try:
        if src.get("am") and _am_cover:
            tmp = _dir() / f"am-{key}.bin"
            tmp.parent.mkdir(parents=True, exist_ok=True)
            try:
                if _am_cover(str(src["am"]), tmp):
                    data = tmp.read_bytes()
            finally:
                tmp.unlink(missing_ok=True)
    except (OSError, ValueError) as e:
        log.warning("표지를 저장하지 못했습니다(%s): %s", key, e)
        return False
    return bool(data) and _save_cover(key, data, "am")


def seen(song: dict | None, cover_src: dict | None = None, position=None) -> str | None:
    """/api/now 가 지금 곡을 알려 준다. 같은 곡이 DWELL 초 이어지고 곡이 시작한 지 QUIET 초가 지나면 작업 줄에 넣는다. 곡 열쇠를 돌려준다.
    cover_src: Apple Music 곡의 표지 원천({"am": 번호}). 내 음반 곡은 None(표지는 음원 폴더에서 온다).
    position: 지금 재생 위치(초, 모르면 None). 곡 중간에 처음 보았으면 그만큼 앞에서 시작한 것으로 센다."""
    if _cfg is None or not song or not song.get("title"):
        return None
    key = story.song_key(song)
    t = time.monotonic()
    try:
        ago = max(0.0, float(position)) if position is not None else None
        end = t + float(song.get("length") or 0) - ago if ago is not None and song.get("length") else None
    except (TypeError, ValueError):
        ago = end = None
    with _lock:
        if _watch["key"] != key:
            _watch.update(key=key, since=t, start=t - (ago or 0.0), sent=False, end=end)
            story.forget_lacking()
            return key
        _watch["end"] = end
        if t - _watch["since"] < DWELL or t - _watch["start"] < QUIET or _watch["sent"]:
            return key
        _watch["sent"] = True
        fresh = key not in _done            # 이번에 켠 뒤로 이미 맡긴 곡이면 다음 곡만 본다
        if not fresh and not _next_tag:
            return key
        if len(_done) > 5000:
            _done.clear()
        if fresh:
            _done[key] = t
    try:
        _q.put_nowait((key, dict(song), dict(cover_src or {}), fresh))
    except queue.Full:
        with _lock:
            _watch["sent"] = False
            if fresh:
                _done.pop(key, None)
    return key


def quiet_left(key: str | None) -> float:
    """곡(key)이 시작하고 QUIET 초가 안 됐으면 남은 초. 지금 곡이 아니거나 지났으면 0."""
    with _lock:
        if not key or _watch["key"] != key:
            return 0.0
        return max(0.0, _watch["start"] + QUIET - time.monotonic())


def quiet_now() -> float:
    """지금 곡이 시작하고 QUIET 초가 안 됐으면 남은 초(곡이 없거나 지났으면 0). Apple Music 저장본의 뒤 확인이 기다린다(0.5.3)."""
    with _lock:
        return max(0.0, _watch["start"] + QUIET - time.monotonic()) if _watch["key"] else 0.0


def working() -> bool:
    """지금 곡·다음 곡의 일이 있거나 기다리는 중인가(0.5.20, app/prefill.py 가 비킨다)."""
    return _working or not _q.empty()


def sound_busy() -> bool:
    """소리 쪽이 바쁜가(레이트 맞추기·출력 바꾸기)."""
    return bool(_busy and _busy())


def ends_in() -> float | None:
    """지금 곡이 끝날 때까지 남은 초(어림). 모르거나 이미 지났으면(멈춘 채 두었다) None."""
    with _lock:
        end = _watch["end"] if _watch["key"] else None
    left = end - time.monotonic() if end is not None else -1.0
    return left if left > 0 else None


def restart(key: str) -> None:
    """곡을 처음부터 다시 틀었다(Apple Music 레이트 맞추기가 되감음 — main._am_rate_loop 가 amdirect 의 rewound_id 를 보고 부른다):
    QUIET 를 지금부터 다시 센다."""
    with _lock:
        if _watch["key"] == key:
            _watch["start"] = time.monotonic()


def _checked_at(key: str) -> float | None:
    r = db.row("SELECT at FROM story_cache WHERE kind = 'checked' AND key = ?", (key,))
    return r["at"] if r else None


def _still(key: str) -> bool:
    """아직 그 곡이 나오고 있나. 사용자가 곡을 넘겼으면 남은 일을 그만둔다(다음에 그 곡이 다시 나오면 이어서 한다)."""
    with _lock:
        if _watch["key"] == key:
            return True
        _done.pop(key, None)
    return False


def _steps(key: str, song: dict, go: Callable[[], bool]) -> bool:
    """곡 하나의 글을 차례로 받아 둔다(저장본이 있으면 바로 돌아온다). 걸음마다 go() 가 거짓이면 그만둔다. 다 했으면 True."""
    token = getattr(_cfg, "discogs_token", "") or ""
    before = story.missed()
    story.gather(song)
    late = story.missed() > before
    if late:
        # MusicBrainz 가 답하지 않는다: 그것 없이 되는 음반 정보(Apple·Discogs·ECM)를 먼저 받는다. 아래에서는 저장본이 있어 바로 지나간다
        for step in (lambda: story.fill(key), lambda: story.discogs(key, token), lambda: _after and _after(key, song)):
            story._yield()
            if not go():
                return False
            step()
    # 약력 탭은 함께 적힌 사람들·작곡가까지, MusicBrainz 에 없는 곡은 채울 값(파일 태그·Discogs, Apple Music 곡은 Apple 음반 정보)까지 받아 둔다(12-14).
    # Discogs 는 마지막에 둔다(시험이 그 끝을 기다린다).
    # 검토(12-14): 미리 받는 것은 첫 사람·첫 작곡가까지만. 함께 적힌 나머지 사람은 탭을 열 때 받는다 —
    # 영어 글을 Claude 로 옮기는 데 사람마다 구독 사용량이 들기 때문이다(곡마다 최대 5명이 될 수 있었다).
    for step in (lambda: story.artist(key), lambda: story.album(key),
                 lambda: story.composer(key), lambda: story.fill(key),
                 lambda: story.discogs(key, token)):
        story._yield()
        if not go():
            return False
        step()
    if _after and not late:
        _after(key, song)       # 맡기고 바로 돌아온다. 위의 원천들을 늦추지 않는다
    return True


def _owe(key: str, song: dict, cur: str, go: Callable[[], bool]) -> None:
    """이 곡의 MusicBrainz 몫이 빠졌다. 지금 곡(cur)이 그대로인 동안 _catch_up 이 다시 받는다."""
    global _owed_at, _owed_gap
    _owed[key] = (song, cur, go)
    _owed_at, _owed_gap = time.monotonic() + OWED_GAP, OWED_GAP


def _catch_up() -> None:
    """MusicBrainz 가 답하지 않아 빠진 몫을 받는다: 지금 곡, 화면이 못 받고 돌아간 것, 다음 곡 차례로.
    쉬는 시간이 끝났으면 여기서 처음 묻는 것이 «떠 보기»다. 아직도 답하지 않으면 그만둔다."""
    global _owed_at, _owed_gap, _working
    with _lock:
        cur = _watch["key"]
    for k in [k for k, v in _owed.items() if cur not in (k, v[1])]:         # 지나간 곡이다. 다시 나오면 그때 받는다
        del _owed[k]
    if cur and cur not in _owed and story.lacking(("mb", cur)):             # 받아 둔 곡인데 사람이 다시 찾기를 눌렀다 등
        song = story._get("song", cur)
        if song:
            _owe(cur, song, cur, lambda: _still(cur))
    if not _owed or time.monotonic() < _owed_at or story.mb_resting() or quiet_now() > 0 or sound_busy():
        return
    _owed_gap = min(_owed_gap * 2, 1800.0)
    _owed_at = time.monotonic() + _owed_gap
    _working = True
    try:
        for key in sorted(_owed, key=lambda k: k != cur):
            song, _, go = _owed[key]
            before = story.missed()
            if not go():
                continue
            story.musicbrainz(song)                 # 답이 오면 화면이 바로 다시 받는다(_answered)
            if key == cur:
                story.retry_lacking()
            if story.missed() > before:
                return
            if _steps(key, song, go) and story.missed() == before:
                del _owed[key]
                if _checked_at(key) is None:
                    story._put("checked", key, {})
                log.info("빠졌던 MusicBrainz 정보를 받음: %s · %s", song.get("artist") or "", song.get("title") or "")
    finally:
        _working = False


def _current(key: str, song: dict, src: dict) -> bool:
    """지금 곡의 일: 표지 → 글 → (하루가 지났으면) 다시 확인. 도중에 곡을 넘겼으면 False."""
    global _rev
    if not _still(key):
        return False
    changed = False
    last = _checked_at(key)
    due = last is not None and time.time() - last > RECHECK
    # 1. 표지: 없으면 받고, 있으면 다시 확인할 때만 받아 견준다
    # (표지가 바뀌면 화면에 주는 표지 열쇠가 바뀌어 화면이 스스로 새로 받는다. rev 는 글이 바뀔 때만 올린다.)
    if src and (_cover_meta(key) is None or due):
        if _fetch_cover(key, src) and due:
            log.info("표지 저장본이 바뀌어 고쳤습니다: %s · %s", song.get("artist") or "", song.get("title") or "")
    # 2. 미리 받아 두기(저장본이 있으면 바로 돌아온다)
    before = story.missed()
    if not _steps(key, song, lambda: _still(key)) or not _still(key):
        return False                # 넘긴 곡이다: «확인함»으로 적지 않는다
    late = story.missed() > before
    if late:
        _owe(key, song, key, lambda: _still(key))
    # 3. 다시 확인: 전에 받아 둔 곡이고 하루가 지났을 때만
    if due:
        if story.revalidate(key, getattr(_cfg, "discogs_token", "") or ""):
            changed = True
            log.info("곡 이야기 저장본이 바뀌어 고쳤습니다: %s · %s", song.get("artist") or "", song.get("title") or "")
    if (last is None and not late) or due:
        story._put("checked", key, {})
    if changed:
        _rev += 1
    return True


def _tag() -> str | None:
    try:
        return _next_tag() if _next_tag else None
    except Exception:
        log.exception("다음 곡을 알지 못했습니다")
        return None


def _calm(cur: str, tag: str) -> bool:
    """다음 곡(tag)의 일을 한 걸음 더 해도 되나: 지금 곡(cur)도 다음 곡도 그대로이고 지금 곡이 AHEAD_END 초 넘게 남았을 때.
    조용한 시간(되감아 다시 시작함)이거나 소리 쪽이 바쁘면(_busy) 끝날 때까지 기다린다(길어도 2분)."""
    t0 = time.monotonic()
    while True:
        with _lock:
            same, end = _watch["key"] == cur, _watch["end"]
        t = time.monotonic()
        if not same or (end is not None and end - t < AHEAD_END) or _tag() != tag or t - t0 > 120:
            return False
        if quiet_now() <= 0 and not (_busy and _busy()):
            return True
        time.sleep(0.5)


def _ahead(cur: str) -> None:
    """지금 곡(cur)의 일이 끝났다: 바로 다음 곡 하나의 글을 같은 차례로 받아 둔다. 번역도 지금 곡과 같다(첫 사람·첫 작곡가까지).
    표지는 받지 않는다(앱은 지금 곡의 표지만 준다). 이미 받아 둔 곡이면 아무것도 하지 않는다 — 다시 확인은 그 곡이 나올 때 한다.
    곡 열쇠는 그 곡이 나올 때와 같아야 한다: main 이 같은 함수로 곡 정보를 만든다(시험 test_songstore Ahead·test_people)."""
    for _ in range(AHEAD_TRIES):
        tag = _tag()
        if not tag or not _calm(cur, tag):
            return
        song = _next_song(tag)
        if not song or not song.get("title"):
            return
        key = story.song_key(song)
        if key == cur or _checked_at(key) is not None:
            return
        before, go = story.missed(), lambda: _calm(cur, tag)
        if _steps(key, song, go):
            if story.missed() > before:
                _owe(key, song, cur, go)
                return
            story._put("checked", key, {})
            log.info("다음 곡 정보를 미리 받아 둠: %s · %s", song.get("artist") or "", song.get("title") or "")
            return


def _work() -> None:
    global _working
    story.set_background(True)      # 화면 요청이 도는 동안에는 새 조회를 시작하지 않는다(story._yield)
    while True:
        try:
            key, song, src, fresh = _q.get(timeout=OWED_EVERY)
        except queue.Empty:
            try:
                _catch_up()
            except Exception:
                log.exception("빠진 MusicBrainz 정보를 받지 못했습니다")
            continue
        _working = True
        try:
            if not fresh or _current(key, song, src):
                _ahead(key)
        except Exception:
            log.exception("곡 서랍 작업 실패: %s", key)
        finally:
            _working = False
