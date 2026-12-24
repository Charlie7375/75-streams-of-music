"""음량 재기(0.5.15): 보관함 곡의 라우드니스(LUFS)·트루 피크(dBTP)·라우드니스 폭(LU)·DR 을 파일에서 잰다.

ffmpeg(선택, media.ffmpeg_path)의 ebur128·drmeter 로 곡 전체를 한 번 읽어 표 loudness 에 적는다. 파일은 읽기만 하고 재생에는 끼어들지 않는다.
- 줄의 열쇠는 경로다(다시 훑어도 남는다). 파일의 수정 시각·크기가 그때와 다르면 낡은 값이라 없는 것으로 보고 다시 잰다(_FRESH).
- 태그의 DR(tracks.dr)과는 따로 둔다. 화면은 여기 값에 «잰 값»을 붙인다.
- 저절로 돌지 않는다. 설정 › 라이브러리의 «재기 시작»을 누를 때만 돌고, 멈추면 다음에 남은 곡부터 잇는다.
- 한 번에 한 곡, 우선순위만 낮춰(NICE)서. 소리가 나는 동안·장치 레이트를 맞추는 동안·음원 폴더를 훑는 동안은 쉰다
  (재던 곡은 버리고 나중에 처음부터 다시 잰다). 조용해지고 IDLE 초가 지나면 저절로 잇는다.
"""
from __future__ import annotations

import logging
import math
import os
import re
import subprocess
import threading
import time
from typing import Callable, Iterable

from . import db, media
from .player import PLAYABLE_CODECS

log = logging.getLogger("1975.loudness")

FILTER = "ebur128=peak=true:framelog=quiet,drmeter"
SILENT = "소리 없음"         # 끝까지 게이트(-70 LUFS) 아래이거나 너무 짧은 곡. 실패가 아니다 — 음반 값에서는 뺀다
FLOOR = -70.0               # ebur128 이 잴 것이 없을 때 내는 값
IDLE = 5.0                  # 조용해지고 이만큼(초) 지나야 다시 잰다(곡 사이의 짧은 틈에 끼어들지 않게)
TICK = 0.25                 # 재는 동안 멈춤·재생을 살피는 간격(초)
MIN_TIMEOUT = 60.0          # 한 곡을 기다리는 시간: 곡 길이만큼, 적어도 이만큼(초)
NEAR_LU = 3.0               # 이만큼(LU) 안이면 크기가 비슷한 음반으로 본다(recommend.autoplay_local)
TARGET = -18.0              # 음량 맞추기의 목표(LUFS). 이보다 큰 음반만 여기까지 낮춘다
GAIN_MIN = -60.0            # 재생 엔진이 받는 가장 큰 감쇠(dB)
# 배경 등급(media.low_priority, taskpolicy -b)은 쓰지 않는다: 효율 코어에만 올라 nice 보다 여러 배 느리고, 소리가 나는 동안은 어차피 쉰다
NICE = ("/usr/bin/nice", "-n", "15")
NO_FFMPEG = "ffmpeg 가 없습니다. Homebrew 로 설치하세요: brew install ffmpeg"

_CODECS = ", ".join(f"'{c}'" for c in sorted(PLAYABLE_CODECS))
_FRESH = "l.path = t.path AND l.size = t.size AND ABS(l.mtime - t.mtime) < 1e-6"

_job = {"running": False, "stop": False, "paused": "", "current": "", "done": 0, "todo": 0, "error": "", "why": "",
        "started_at": None, "finished_at": None}
_lock = threading.Lock()


# ------------------------------------------------------------ 한 곡 재기

def _num(pattern: str, text: str) -> float | None:
    m = re.search(pattern, text)
    if not m:
        return None
    try:
        v = float(m[1])
    except ValueError:
        return None
    return v if math.isfinite(v) else None


def parse(text: str) -> dict:
    """ffmpeg 가 stderr 에 낸 글 → {lufs, peak_dbtp, lra, dr, error}. 마지막 Summary 만 본다. 못 읽으면 ValueError."""
    at = text.rfind("Summary:")
    if at < 0:
        raise ValueError("ffmpeg 결과에 라우드니스 요약이 없습니다")
    s = text[at:]
    lufs = _num(r"\bI:\s*(\S+) LUFS", s)
    peak = _num(r"\bPeak:\s*(\S+) dBFS", s)          # peak=true 라 트루 피크다. 완전한 무음이면 -inf → None
    lra = _num(r"\bLRA:\s*(\S+) LU\b", s)
    dr = _num(r"Overall DR:\s*(\S+)", s)              # 너무 짧으면 nan → None
    out = {"lufs": lufs, "peak_dbtp": peak, "lra": lra, "dr": dr if dr is not None and dr >= 0 else None, "error": None}
    if not re.search(r"\bI:\s*\S+ LUFS", s):
        raise ValueError("ffmpeg 결과에서 LUFS 를 읽지 못했습니다")
    if lufs is None or lufs <= FLOOR:
        out |= {"lufs": None, "lra": None, "error": SILENT}
    return out


class Interrupted(Exception):
    """재는 사이에 멈춤을 눌렀거나 소리가 나기 시작했다. 적지 않고 나중에 다시 잰다."""


def _ffmpeg(path: str, timeout: float, cancel: Callable[[], bool]) -> str:
    """ffmpeg 한 번. stderr 를 돌려준다. cancel 이 참이 되면 죽이고 Interrupted."""
    exe = media.ffmpeg_path()
    if not exe:
        raise ValueError(NO_FFMPEG)
    cmd = [*NICE, exe, "-nostdin", "-hide_banner", "-i", path, "-map", "0:a:0", "-af", FILTER, "-f", "null", "-"]
    p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, errors="replace")
    end = time.monotonic() + timeout
    try:
        while True:
            try:
                err = p.communicate(timeout=TICK)[1]
                break
            except subprocess.TimeoutExpired:
                if cancel():
                    raise Interrupted from None
                if time.monotonic() > end:
                    raise ValueError(f"{timeout:.0f}초 안에 끝나지 않았습니다") from None
    finally:
        if p.poll() is None:
            p.kill()
            p.communicate()
    if p.returncode:
        last = next((x.strip() for x in reversed(err.splitlines()) if x.strip()), "")
        raise ValueError(f"ffmpeg 오류 {p.returncode}: {last.replace(path, os.path.basename(path))[:160]}")
    return err


def measure(t: dict, cancel: Callable[[], bool] = lambda: False, run: Callable[..., str] | None = None) -> dict:
    """곡 하나(tracks 줄: path·duration)를 재서 적는다. 실패도 error 로 적는다. 파일을 볼 수 없으면 OSError(적지 않는다)."""
    st = os.stat(t["path"])
    try:
        out = parse((run or _ffmpeg)(t["path"], max(MIN_TIMEOUT, float(t.get("duration") or 0)), cancel))
    except (ValueError, OSError, subprocess.SubprocessError) as e:
        os.stat(t["path"])                            # 재는 사이에 디스크가 빠졌으면 실패로 적지 않는다
        out = {"lufs": None, "peak_dbtp": None, "lra": None, "dr": None, "error": str(e)[:200] or type(e).__name__}
    con = db.conn()
    con.execute("INSERT OR REPLACE INTO loudness(path, mtime, size, lufs, peak_dbtp, lra, dr, at, error) VALUES (?,?,?,?,?,?,?,?,?)",
                (t["path"], st.st_mtime, st.st_size, out["lufs"], out["peak_dbtp"], out["lra"], out["dr"], time.time(), out["error"]))
    con.commit()
    return out


# ------------------------------------------------------------ 읽기

def _view(r: dict) -> dict | None:
    """화면에 보낼 값. 잰 것이 하나도 없으면 None."""
    out = {"lufs": r["lufs"], "peak": r["peak_dbtp"], "lra": r["lra"], "dr": r["dr"]}
    return out if any(v is not None for v in out.values()) else None


def tracks_of(album_id: int) -> dict[int, dict]:
    """음반의 곡 번호 → {lufs, peak, lra, dr}(잰 곡만)."""
    return {r["id"]: v for r in db.rows(
        f"SELECT t.id, l.lufs, l.peak_dbtp, l.lra, l.dr FROM tracks t JOIN loudness l ON {_FRESH} WHERE t.album_id = ?", (album_id,))
        if (v := _view(r))}


def track(tid: int) -> dict | None:
    r = db.row(f"SELECT l.lufs, l.peak_dbtp, l.lra, l.dr FROM tracks t JOIN loudness l ON {_FRESH} WHERE t.id = ?", (tid,))
    return _view(r) if r else None


def albums(ids: Iterable[int]) -> dict[int, dict]:
    """음반 번호 → {lufs, peak, dr}. 이 판이 틀 수 있는 곡을 모두 잰 음반만 넣는다(하나라도 안 쟀거나 실패했으면 없다).

    lufs 는 곡 LUFS 를 곡 길이로 가중해 에너지로 평균한 것이다. EBU R128 의 음반 값(모든 곡을 이어 놓고 게이트를 한 번 거는 것)의
    근삿값이다 — 곡마다 따로 게이트를 걸었으므로, 아주 조용한 곡이 섞인 음반에서는 제대로 잰 값보다 조금 낮게 나올 수 있다.
    소리 없는 곡(SILENT)은 뺀다. peak 는 곡 가운데 가장 큰 트루 피크, dr 은 곡 DR 의 평균이다."""
    ids, by = list(dict.fromkeys(ids)), {}
    for i in range(0, len(ids), 500):
        part = ids[i:i + 500]
        for r in db.rows(f"SELECT t.album_id aid, t.duration, l.path, l.lufs, l.peak_dbtp, l.dr, l.error FROM tracks t "
                         f"LEFT JOIN loudness l ON {_FRESH} WHERE t.codec IN ({_CODECS}) AND t.album_id IN ({','.join('?' * len(part))})", part):
            by.setdefault(r["aid"], []).append(r)
    out = {}
    for aid, rs in by.items():
        if any(r["path"] is None or r["error"] not in (None, SILENT) for r in rs):
            continue
        loud = [(max(float(r["duration"] or 0), 0.001), r["lufs"]) for r in rs if r["lufs"] is not None]
        if not loud:
            continue
        lufs = 10 * math.log10(sum(d * 10 ** (v / 10) for d, v in loud) / sum(d for d, _ in loud))
        peaks, drs = [r["peak_dbtp"] for r in rs if r["peak_dbtp"] is not None], [r["dr"] for r in rs if r["dr"] is not None]
        out[aid] = {"lufs": round(lufs, 2), "peak": max(peaks) if peaks else None, "dr": sum(drs) / len(drs) if drs else None}
    return out


def album(aid: int | None) -> dict | None:
    return albums([aid]).get(aid) if aid is not None else None


# ------------------------------------------------------------ 음량 맞추기(설정 loudness_match, 처음에는 꺼짐)

def gain_for(t: dict) -> tuple[float, bool]:
    """곡(tracks 줄: id·album_id)을 TARGET 까지 낮출 이득 → (dB, 음반 값인가). 올리지는 않는다(0 이하). 재지 않았으면 0.
    음반을 모두 쟀으면 그 음반의 모든 곡이 같은 값을 쓴다 — 이어지는 곡 사이의 크기 차이를 지킨다. 아니면 그 곡 값."""
    a = album(t.get("album_id"))
    lufs = a["lufs"] if a else (track(t["id"]) or {}).get("lufs")
    if lufs is None:
        return 0.0, False
    return max(GAIN_MIN, min(0.0, round(TARGET - lufs, 1))) or 0.0, a is not None


# ------------------------------------------------------------ 뒷일(누를 때만)

def _pending() -> list[dict]:
    """아직 재지 않은 곡(파일이 바뀐 곡 포함), 그다음에 지난번에 실패한 곡. 음반 차례대로."""
    return db.rows(f"SELECT t.path, t.title, t.duration FROM tracks t LEFT JOIN loudness l ON {_FRESH} "
                   f"WHERE t.codec IN ({_CODECS}) AND (l.path IS NULL OR (l.error IS NOT NULL AND l.error != ?)) "
                   "ORDER BY l.path IS NOT NULL, t.album_key, t.disc, t.track_no, t.path", (SILENT,))


def state() -> dict:
    n = db.row(f"SELECT COUNT(*) total, COUNT(l.path) tried, COALESCE(SUM(l.error IS NOT NULL AND l.error != ?), 0) failed "
               f"FROM tracks t LEFT JOIN loudness l ON {_FRESH} WHERE t.codec IN ({_CODECS})", (SILENT,))
    ok = bool(media.ffmpeg_path())
    with _lock:
        st = {k: v for k, v in _job.items() if k != "stop"}
    return st | {"total": n["total"], "measured": n["tried"] - n["failed"], "failed": n["failed"], "left": n["total"] - n["tried"],
                 "ffmpeg": ok, "why_off": "" if ok else NO_FFMPEG}


def start(busy: Callable[[], str], run: Callable[..., str] | None = None) -> dict:
    """누를 때만. 이미 돌고 있으면 그대로 둔다. busy: 쉬어야 하는 까닭(없으면 ""). run: 시험이 가짜 ffmpeg 를 넣는 자리."""
    if run is None and not media.ffmpeg_path():
        raise ValueError(NO_FFMPEG)
    with _lock:
        if not _job["running"]:
            _job.update(running=True, stop=False, paused="", current="", done=0, todo=0, error="", why="",
                        started_at=time.time(), finished_at=None)
            threading.Thread(target=_run, args=(busy, run), name="loudness", daemon=True).start()
    return state()


def stop() -> None:
    """재던 곡은 버리고 선다(TICK 안에 ffmpeg 를 끈다). 잰 것은 남는다."""
    with _lock:
        _job["stop"] = True


def shutdown(wait: float = 3.0) -> None:
    """서버를 끈다: ffmpeg 를 남기지 않게 멈추고 잠깐 기다린다."""
    stop()
    end = time.monotonic() + wait
    while _job["running"] and time.monotonic() < end:
        time.sleep(0.05)


def _set(**kw) -> None:
    with _lock:
        _job.update(kw)


def _wait_idle(busy: Callable[[], str]) -> bool:
    """쉬어야 하면 조용해지고 IDLE 초가 지날 때까지 기다린다. 멈춤을 눌렀으면 False."""
    why = busy()
    if not why:
        return not _job["stop"]
    quiet = None
    while not _job["stop"]:
        if why:
            _set(paused=why, current="")
            quiet = None
        else:
            quiet = quiet or time.monotonic()
            if time.monotonic() - quiet >= IDLE:
                _set(paused="")
                return True
        time.sleep(TICK)
        why = busy()
    return False


def _run(busy: Callable[[], str], run: Callable[..., str] | None) -> None:
    why = "끝남"
    try:
        todo = _pending()
        _set(todo=len(todo))
        log.info("음량 재기: %d곡", len(todo))
        i = 0
        while i < len(todo):
            if not _wait_idle(busy):
                why = "멈춤"
                break
            t = todo[i]
            _set(current=t["title"] or os.path.basename(t["path"]))
            try:
                r = measure(t, lambda: _job["stop"] or bool(busy()), run)
            except Interrupted:
                continue                              # 같은 곡을 나중에 처음부터
            except OSError as e:                      # 파일이 없다: 적지 않고 넘어간다(다음에 누르면 다시 본다)
                r = {"error": f"파일을 볼 수 없습니다({type(e).__name__})"}
            if r["error"] and r["error"] != SILENT:
                _set(error=f"{t['title'] or os.path.basename(t['path'])}: {r['error']}")
                log.warning("음량 재기: «%s» 실패: %s", t["title"], r["error"])
            i += 1
            _set(done=i)
    except Exception as e:
        log.exception("음량 재기 실패")
        why = f"실패: {str(e)[:200]}"
    finally:
        _set(running=False, stop=False, paused="", current="", why=why, finished_at=time.time())
