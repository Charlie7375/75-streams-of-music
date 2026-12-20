"""곡 서랍(2026-12-14): 한 번 들은 곡의 표지와 곡 이야기 자료를 저장해 두고, 두 번째부터는 바로 꺼낸다.

스트리밍 곡의 표지·곡 정보를 저장해 두었다가 두 번째 재생부터는 새로 불러오지 않고 바로 꺼내고,
꺼낸 뒤에 바뀐 부분이 있으면 반영한다.

하는 일 셋:
 1. 표지 저장 — Apple Music 지금 곡의 표지를 곡 열쇠(아티스트·앨범·제목)로 디스크에 둔다(75 0.5.0 에서 다시 넣음 — 0.1.0 에서 뺐다).
    다음부터는 Music 앱에 묻지 않고 파일을 낸다(/api/applemusic/cover?k=sk-…). 서버를 다시 켜도 남는다.
    보관함 목록의 곡별 작은 표지(data/cache/am-art, 곡 번호로)는 그대로다 — 이것은 지금 곡 화면의 큰 표지다. 내 음반은 음원 폴더의 표지.
 2. 미리 받아 두기 — 새 곡이 8초 넘게 나오고 곡이 시작한 지 20초(QUIET)가 지나면 화면을 열지 않아도 곡 정보·가사·약력(첫 사람·첫 작곡가까지. 함께 적힌 나머지 사람은 탭을 열 때)·음반 글·
    MusicBrainz 에 없는 곡의 채울 값·Discogs 를 뒤에서 받아 둔다.
 3. 다시 확인 — 저장본을 쓴 곡은 하루에 한 번 뒤에서 원천에 다시 물어, 달라졌으면 저장본을 바꾸고 화면에 알린다(rev).
    찾아 둔 것을 «없음»으로 덮지 않고, 원문이 같으면 번역을 다시 하지 않는다(story.revalidate).
    AI 해설은 다시 쓰지 않는다.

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

DWELL = 8.0                 # 이만큼 이어서 나온 곡만 받는다(곡을 휙휙 넘길 때는 묻지 않는다)
# 곡이 시작하고 이 시간 동안은 밖에 묻지 않는다(2026-12-15). 소리가 자리 잡는 동안(엔진이 장치 레이트를 바꾸고 새 곡을 여는 사이)
# 맥에 일을 얹지 않으려는 것이다. 곡 이야기 화면이 저절로 부르는 요청도 이 시간을 따른다(main._story_quiet).
QUIET = 20.0
RECHECK = 24 * 3600         # 저장본은 하루에 한 번만 다시 확인한다
COVER_MAX = 10_000_000
_KEY = re.compile(r"sk-([0-9a-f]{16})-([0-9a-f]{6})")

_cfg = None
_am_cover: Callable[[str, Path], bool] | None = None      # Apple Music 지금 곡 표지를 파일에 적는 함수
_q: "queue.Queue[tuple[str, dict, dict]]" = queue.Queue(maxsize=50)
_lock = threading.Lock()
_watch = {"key": None, "since": 0.0, "start": 0.0}     # start: 곡이 시작한 때(QUIET 를 센다)
_done: dict[str, float] = {}        # 이번에 켠 뒤로 맡긴 곡 → 시각(monotonic)
_covers: dict[str, dict | None] = {}  # 곡 열쇠 → 표지 기록(없으면 None). 데이터베이스를 매초 읽지 않으려고 기억한다
_rev = 0
_started = False


def init(cfg, am_cover: Callable[[str, Path], bool] | None = None) -> None:
    global _cfg, _am_cover, _started
    _cfg, _am_cover = cfg, am_cover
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
    with _lock:
        if _watch["key"] != key:
            try:
                ago = max(0.0, float(position)) if position is not None else 0.0
            except (TypeError, ValueError):
                ago = 0.0
            _watch["key"], _watch["since"], _watch["start"] = key, t, t - ago
            return key
        if t - _watch["since"] < DWELL or t - _watch["start"] < QUIET or key in _done:
            return key
        if len(_done) > 5000:
            _done.clear()
        _done[key] = t
    try:
        _q.put_nowait((key, dict(song), dict(cover_src or {})))
    except queue.Full:
        with _lock:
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


def _work() -> None:
    global _rev
    story.set_background(True)      # 화면 요청이 도는 동안에는 새 조회를 시작하지 않는다(story._yield)
    while True:
        key, song, src = _q.get()
        try:
            if not _still(key):
                continue
            changed = False
            last = _checked_at(key)
            due = last is not None and time.time() - last > RECHECK
            # 1. 표지: 없으면 받고, 있으면 다시 확인할 때만 받아 견준다
            # (표지가 바뀌면 화면에 주는 표지 열쇠가 바뀌어 화면이 스스로 새로 받는다. rev 는 글이 바뀔 때만 올린다.)
            if src and (_cover_meta(key) is None or due):
                if _fetch_cover(key, src) and due:
                    log.info("표지 저장본이 바뀌어 고쳤습니다: %s · %s", song.get("artist") or "", song.get("title") or "")
            # 2. 미리 받아 두기(저장본이 있으면 바로 돌아온다)
            token = getattr(_cfg, "discogs_token", "") or ""
            story.gather(song)
            # 약력 탭은 함께 적힌 사람들·작곡가까지, MusicBrainz 에 없는 곡은 채울 값(파일 태그·Discogs, Apple Music 곡은 Apple 음반 정보)까지 받아 둔다(12-14).
            # Discogs 는 마지막에 둔다(시험이 그 끝을 기다린다).
            # 검토(12-14): 미리 받는 것은 첫 사람·첫 작곡가까지만. 함께 적힌 나머지 사람은 탭을 열 때 받는다 —
            # 영어 글을 Claude 로 옮기는 데 사람마다 구독 사용량이 들기 때문이다(곡마다 최대 5명이 될 수 있었다).
            for step in (lambda: story.artist(key), lambda: story.album(key),
                         lambda: story.composer(key), lambda: story.fill(key),
                         lambda: story.discogs(key, token)):
                story._yield()
                if not _still(key):
                    break
                step()
            if not _still(key):
                continue            # 넘긴 곡이다: «확인함»으로 적지 않는다
            # 3. 다시 확인: 전에 받아 둔 곡이고 하루가 지났을 때만
            if due:
                if story.revalidate(key, token):
                    changed = True
                    log.info("곡 이야기 저장본이 바뀌어 고쳤습니다: %s · %s", song.get("artist") or "", song.get("title") or "")
            if last is None or due:
                story._put("checked", key, {})
            if changed:
                _rev += 1
        except Exception:
            log.exception("곡 서랍 작업 실패: %s", key)
