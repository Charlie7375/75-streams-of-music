"""앨범 그림 줄이기·캐시·ffmpeg 찾기. 75 는 음원을 바꾸지 않는다(엔진이 파일을 그대로 읽는다)."""
from __future__ import annotations

import contextlib
import hashlib
import os
import re
import shutil
import stat
import subprocess
import threading
import time
from pathlib import Path

import mutagen

_locks: dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()


def _lock(key: str) -> threading.Lock:
    with _locks_guard:
        return _locks.setdefault(key, threading.Lock())


def _h(s: str) -> str:
    return hashlib.sha1(s.encode("utf-8")).hexdigest()[:12]


# ------------------------------------------------------------ 뒷일은 효율 코어로 (2026-12-15)
# 화면이 바로 기다리지 않는 무거운 바깥 프로그램(Claude CLI·파일 스펙트럼·표지 줄이기 sips)은 macOS 의 배경 등급으로 돌린다.
# 음량 재기(loudness.py)만 다르다: 소리가 나는 동안은 쉬므로 nice 만 쓴다.
# taskpolicy -b 는 프로그램을 PRIO_DARWIN_BG 로 띄운다: Apple 실리콘에서는 효율 코어에만 오르고 디스크·네트워크도 뒤로 양보한다.
# 재생 엔진이 쓰는 성능 코어를 덜 건드리려는 것이다. taskpolicy 가 없으면 nice 15 로 우선순위만 낮춘다.
TASKPOLICY = "/usr/sbin/taskpolicy"


def low_priority(cmd: list[str]) -> list[str]:
    """cmd 앞에 배경 등급으로 돌리는 말을 붙인다(taskpolicy -b, 없으면 nice -n 15). 둘 다 그 자리에서 cmd 를 실행한다(같은 프로세스)."""
    if os.path.exists(TASKPOLICY):
        return [TASKPOLICY, "-b", *cmd]
    return ["/usr/bin/nice", "-n", "15", *cmd]


# ------------------------------------------------------------ 그림

def _embedded_picture(path: str) -> bytes | None:
    try:
        m = mutagen.File(path)
    except Exception:
        return None
    if m is None:
        return None
    if getattr(m, "pictures", None):
        front = [p for p in m.pictures if p.type == 3] or list(m.pictures)
        return front[0].data
    tags = m.tags
    if tags is None:
        return None
    for k, v in tags.items():
        if str(k).startswith("APIC"):
            return v.data
        if k == "covr" and v:
            return bytes(v[0])
        if str(k).lower().startswith("cover art"):
            data = bytes(v.value) if hasattr(v, "value") else bytes(v)
            # APEv2 그림은 «파일이름\0그림» 형태
            i = data.find(b"\x00")
            return data[i + 1:] if 0 <= i < 256 else data
    return None


# 화면이 표지를 부르는 중인가(0.5.9). 표지 미리 만들기(app/artfill.py)가 화면에 차례를 넘기려고 본다.
_asking = 0
_asked_at = 0.0
_asking_lock = threading.Lock()
ASKED = 2.0                 # 마지막 요청이 끝나고 이만큼(초)은 화면이 더 부를 수 있다고 본다


@contextlib.contextmanager
def asking():
    """화면의 표지 요청 하나(main._art_response)."""
    global _asking, _asked_at
    with _asking_lock:
        _asking += 1
    try:
        yield
    finally:
        with _asking_lock:
            _asking -= 1
            _asked_at = time.monotonic()


def asked_lately() -> bool:
    return _asking > 0 or (_asked_at > 0 and time.monotonic() - _asked_at < ASKED)


def _out_path(source: str, size: int, cache_dir: Path) -> Path | None:
    """줄인 그림을 둘 자리. 원본을 볼 수 없으면 None."""
    try:
        mtime = os.stat(source.removeprefix("embedded:")).st_mtime
    except OSError:
        return None
    return cache_dir / "art" / f"{_h(source)}_{int(mtime)}_{size}.jpg"


def cached(source: str, size: int, cache_dir: Path) -> bool:
    """이미 만들어 둔 그림이 있나(만들지 않는다)."""
    out = _out_path(source, size, cache_dir)
    return bool(out and out.exists())


def image(source: str, size: int, cache_dir: Path) -> Path | None:
    """source: 그림 파일 경로 또는 'embedded:<음원 경로>'. size 픽셀 정사각형 안으로 줄인 JPEG 를 돌려준다."""
    if not source:
        return None
    size = max(64, min(int(size), 2000))
    out_dir = cache_dir / "art"
    out_dir.mkdir(parents=True, exist_ok=True)
    out = _out_path(source, size, cache_dir)
    if out is None:
        return None
    if out.exists():
        return out
    with _lock(str(out)):
        if out.exists():
            return out
        if source.startswith("embedded:"):
            data = _embedded_picture(source.removeprefix("embedded:"))
            if not data:
                return None
            src = out_dir / f"{_h(source)}.src"
            src.write_bytes(data)
        else:
            src = Path(source)
        tmp = out.with_suffix(".tmp.jpg")
        # macOS 기본 도구 sips 로 줄인다(따로 설치할 것 없음). 효율 코어로 돌린다(low_priority).
        r = subprocess.run(low_priority(["sips", "-s", "format", "jpeg", "-s", "formatOptions", "85", "-Z", str(size),
                                         str(src), "--out", str(tmp)]), capture_output=True)
        if r.returncode != 0 or not tmp.exists():
            return None
        tmp.rename(out)
        return out


# ------------------------------------------------------------ 캐시 (설정 › 라이브러리)
#
# data/cache 아래에서 이 파일이 만드는 것은 표지 그림뿐이다. 원본(음원·그림)에서 언제든 다시 만든다.
#   art/       표지 줄인 그림(<열쇠>_<mtime>_<크기>.jpg)과 음원 속 그림을 꺼낸 것(<열쇠>.src). image() 가 없으면 다시 만든다.
# 음원 목록(library.db)·대기열(queue.json)·들은 기록·곡 이야기(story_cache, 데이터베이스 안)·곡 넘김 기록은
# data/ 바로 아래에 있고 다시 만들 수 없다. 여기서는 그 자리를 보지도 않는다.

CACHE_KINDS = {"art": "표지 그림"}


def _cache_files(cache_dir: Path, kind: str):
    """캐시 폴더 하나의 파일들(하위 폴더·바로가기는 빼고). 폴더가 없으면 없다."""
    d = cache_dir / kind
    try:
        with os.scandir(d) as it:
            for e in it:
                if e.is_file(follow_symlinks=False):
                    yield e
    except FileNotFoundError:
        return


def cache_usage(cache_dir: Path) -> dict:
    """{art: {files, bytes}}"""
    out = {}
    for kind in CACHE_KINDS:
        n = size = 0
        for e in _cache_files(cache_dir, kind):
            try:
                size += e.stat(follow_symlinks=False).st_size
                n += 1
            except OSError:
                continue
        out[kind] = {"name": CACHE_KINDS[kind], "files": n, "bytes": size}
    return out


def clear_cache(cache_dir: Path, kinds: tuple[str, ...]) -> dict:
    """다시 만들 수 있는 캐시만 지운다(art 폴더 안의 파일만). 지운 수와 크기를 돌려준다.
    만드는 중인 파일(«.tmp.» 가 든 이름)과, 지금 그 파일을 만드는 중(잠금이 잡힘)인 것은 건너뛴다."""
    done = {k: {"files": 0, "bytes": 0, "skipped": 0, "kept": 0} for k in kinds if k in CACHE_KINDS}
    for kind in done:
        for e in list(_cache_files(cache_dir, kind)):
            lk = _locks.get(e.path)
            if ".tmp." in e.name or (lk is not None and lk.locked()):
                done[kind]["skipped"] += 1
                continue
            try:
                size = e.stat(follow_symlinks=False).st_size
                os.unlink(e.path)
            except FileNotFoundError:
                continue
            except OSError:
                done[kind]["skipped"] += 1
                continue
            done[kind]["files"] += 1
            done[kind]["bytes"] += size
    return done


# ------------------------------------------------------------ ffmpeg
# 파일 스펙트럼(app/spectrum.py)만 쓴다. 소리를 내는 길에는 쓰지 않는다.
# Homebrew 자리 두 곳도 직접 본다(앱에서 켜면 터미널의 PATH 를 물려받지 않는다).
FFMPEG_DIRS = ("/opt/homebrew/bin", "/usr/local/bin")


def ffmpeg_path() -> str | None:
    """ffmpeg 자리: PATH → /opt/homebrew/bin → /usr/local/bin. 없으면 None.
    시험용 M1975_FFMPEG: 경로를 주면 그것만 보고, none 이면 없는 것으로 본다(ffmpeg 없는 맥 흉내)."""
    env = os.environ.get("M1975_FFMPEG", "").strip()
    if env:
        return None if env.lower() == "none" else (env if os.access(env, os.X_OK) else None)
    found = shutil.which("ffmpeg")
    if found:
        return found
    for d in FFMPEG_DIRS:
        p = os.path.join(d, "ffmpeg")
        if os.access(p, os.X_OK):
            return p
    return None
