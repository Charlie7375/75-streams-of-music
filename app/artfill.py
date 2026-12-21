"""앨범 표지(400px) 미리 만들기(0.5.9, 2026-12-21).

보관함 표지는 원본(음원 폴더의 그림·음원 속 그림)을 줄여 data/cache/art 에 두고 다음부터 그 파일을 낸다(app/media.image).
처음 보는 표지는 그 자리에서 원본을 읽어 줄이므로 늦을 때가 있었다(8~49초를 잰 적이 있다). 그래서 앨범 목록이 쓰는
크기(web/app.js artUrl 의 기본 400px) 하나를 미리 만들어 둔다. 다른 크기(재생 막대 160·앨범 화면 800 등)는 지금처럼 처음 볼 때 만든다.

 - 뒤 스레드 하나가 한 장씩, 사이를 두고(PAUSE, 재생 중이면 PLAYING) 만든다. 소리·화면이 먼저다: 곡이 막 시작한 조용한 시간
   (songstore.QUIET)·장치 레이트를 바꾸는 중·보관함을 훑는 중·화면이 표지나 곡 정보를 부르는 중에는 기다린다.
 - 이미 만든 것은 건너뛴다. 그래서 끄면 그 자리에서 멈추고, 켜면 남은 것부터 잇는다(따로 적어 두는 것은 없다).
 - 음원 디스크가 없으면 기다렸다 이어서 하고(NO_DISK), 원본이 없거나 못 읽는 표지는 건너뛰고 다음 훑기·다음에 켤 때 다시 본다.
 - 언제: 서버를 켜고 조금 뒤 한 번, 보관함 훑기가 끝날 때마다. 밖에 묻지 않는다. 음원 파일은 읽기만 한다.
"""
from __future__ import annotations

import logging
import threading
import time
from pathlib import Path
from typing import Callable

from . import db, media, story

log = logging.getLogger("1975.artfill")

SIZE = 400                  # 앨범 목록·카드의 크기(web/app.js artUrl)
START = 30.0                # 켜고 이만큼 뒤에 시작한다(켤 때의 훑기·엔진 띄우기가 먼저)
PAUSE = 1.0                 # 한 장 만들고 쉬는 시간(초)
PLAYING = 3.0               # 소리가 나는 동안에는 더 길게
NO_DISK = 60.0              # 음원 폴더가 보이지 않으면 이만큼마다 다시 본다
IDLE = 10.0                 # 할 일이 없을 때 새 훑기가 끝났는지 보는 간격

_cache_dir: Callable[[], Path] = lambda: Path()
_quiet: Callable[[], float] = lambda: 0.0           # 곡이 막 시작한 조용한 시간의 남은 초(songstore.quiet_now)
_busy: Callable[[], bool] = lambda: False           # 장치 레이트를 바꾸는 중·보관함을 훑는 중
_playing: Callable[[], bool] = lambda: False        # 소리가 나고 있나
_no_disk: Callable[[], bool] = lambda: False        # 음원 폴더가 보이지 않나(main.library_missing)
_scan_done: Callable[[], float | None] = lambda: None
_started = False
state = {"running": False, "total": 0, "made": 0, "failed": 0}


def _ready() -> bool:
    return _quiet() <= 0 and not _busy() and not story.foreground_busy() and not media.asked_lately()


def _wait(limit: float = 600.0) -> None:
    """소리와 화면이 한가해질 때까지 기다린다(길어도 limit 초 — 화면을 계속 넘기고 있어도 영영 멈추지는 않는다)."""
    t = time.monotonic()
    while not _ready() and time.monotonic() - t < limit:
        time.sleep(0.5)


def missing() -> list[str]:
    """아직 SIZE 표지가 없는 앨범의 그림 자리(최근에 넣은 앨범부터). 원본을 볼 수 없는 것도 든다(만들 때 가린다)."""
    out, seen = [], set()
    for r in db.rows("SELECT cover FROM albums WHERE cover IS NOT NULL AND cover != '' ORDER BY added_at DESC, id DESC"):
        src = r["cover"]
        if src not in seen and not media.cached(src, SIZE, _cache_dir()):
            out.append(src)
        seen.add(src)
    return out


def fill() -> dict:
    """한 바퀴: 없는 표지를 한 장씩 만든다. {total, made, failed}."""
    todo = missing()
    state.update(running=True, total=len(todo), made=0, failed=0)
    if todo:
        log.info("앨범 표지 미리 만들기: 없는 표지 %d장을 뒤에서 한 장씩 만듭니다(%dpx)", len(todo), SIZE)
    try:
        for src in todo:
            _wait()
            while _no_disk():               # 외장 디스크가 빠졌다: 못 만든 것으로 세지 않고 기다린다
                time.sleep(NO_DISK)
            try:
                ok = media.image(src, SIZE, _cache_dir()) is not None
            except Exception as e:          # 그림 하나 때문에 멈추지 않는다
                log.debug("표지를 만들지 못했습니다: %s", e)
                ok = False
            state["made" if ok else "failed"] += 1
            time.sleep(PLAYING if _playing() else PAUSE)
    finally:
        state["running"] = False
    if todo:
        log.info("앨범 표지 미리 만들기 끝: %d장 만듦%s", state["made"],
                 f" · {state['failed']}장은 원본이 없거나 읽지 못해 건너뜀" if state["failed"] else "")
    return {k: state[k] for k in ("total", "made", "failed")}


def _loop() -> None:
    time.sleep(START)
    last: object = _loop                    # 처음 한 번은 훑기가 끝난 적이 없어도 한다
    while True:
        try:
            while _busy() or _no_disk():
                time.sleep(IDLE)
            done = _scan_done()
            if done != last:
                last = done
                fill()
        except Exception:
            log.exception("앨범 표지 미리 만들기 중 오류")
        time.sleep(IDLE)


def start(cache_dir: Callable[[], Path], quiet: Callable[[], float], busy: Callable[[], bool], playing: Callable[[], bool],
          no_disk: Callable[[], bool], scan_done: Callable[[], float | None]) -> None:
    """서버를 켤 때(main._startup). 뒤 스레드 하나."""
    global _cache_dir, _quiet, _busy, _playing, _no_disk, _scan_done, _started
    _cache_dir, _quiet, _busy, _playing, _no_disk, _scan_done = cache_dir, quiet, busy, playing, no_disk, scan_done
    if not _started:
        _started = True
        threading.Thread(target=_loop, name="art-fill", daemon=True).start()
