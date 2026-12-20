"""곡별 스펙트럼(화면 배경에 연하게 까는 31칸 막대, 2026-12-14).

브라우저에는 소리가 없다(소리는 재생 엔진이 장치로 바로 보낸다). 그래서 서버가 음원 파일을 따로 읽어 곡 전체의
스펙트럼을 한 번 계산해 저장하고, 화면이 그것을 받아 재생 위치에 맞춰 그린다. 재생 경로(엔진)와는 상관없다.
- 계산은 ffmpeg 의 showspectrumpic 한 번(5분 곡이 1.3초 안팎, 12-14 실측). ffmpeg 가 없으면 이 기능은 없다.
- 보관함의 파일만 된다. 원본 파일의 0~22kHz 를 본다.
- 실시간 스펙트럼(가상 오디오 기기 듣기)은 없다.
- 0.5.4(2026-12-19): 대역을 20Hz~20kHz 로 넓혔다(전에는 40Hz~20kHz). 맨 아래 몇 칸은 줄 하나(10.8Hz)보다 좁아 거칠다(_edges).
파일 모양: 머리 12바이트(«S73\\x01», 칸 수 uint32, 길이 float32 초) + 칸마다 31바이트(낮은 대역 → 높은 대역, 0=-70dBFS · 255=0dBFS).
대역은 20Hz~20kHz 로그 간격 31칸. 파일 이름 «{곡 번호}-{수정 시각}-{크기}-20hz.s73». 이름에 «-20hz»가 없는 파일은 40Hz 시절 것이라 읽지 않고 init() 이 지운다.
"""
from __future__ import annotations

import logging
import math
import os
import re
import struct
import subprocess
import threading
from itertools import chain
from pathlib import Path

from . import media

log = logging.getLogger("1975.spectrum")

BANDS = 31
LOW_HZ = 20.0               # 대역 아래 끝(0.5.4, 전에는 40Hz)
HIGH_HZ = 20000.0           # 대역 위 끝
LAYOUT = "20hz"             # 대역 배치 표시. 파일 이름 끝에 붙는다. 배치를 바꾸면 이 값을 바꿔 예전 파일을 읽지 않게 한다
FPS = 20
MAX_COLS = 12000            # 10분까지는 초당 20칸, 더 긴 곡은 칸을 넓힌다
ROWS = 2048                 # 0~22050Hz 를 2048줄로(줄당 10.8Hz)
KEEP = 1500                 # 저장해 두는 곡 수(곡당 190KB 안팎). 넘으면 오래된 것부터 지운다
MAGIC = b"S73\x01"
_OLD_NAME = re.compile(r"\d+--?\d+-\d+\.s73")      # 0.5.3 까지의 이름(40Hz~20kHz 배치, 배치 표시 없음)

_dir: Path | None = None
_lock = threading.Lock()
_busy: set[str] = set()
_failed: set[str] = set()


def init(cache_dir: Path) -> None:
    global _dir
    _dir = Path(cache_dir) / "spectrum"
    _dir.mkdir(parents=True, exist_ok=True)
    _drop_old()


def _drop_old() -> None:
    """40Hz 시절 파일(예전 이름 꼴)을 지운다. 이 폴더 바로 안의 보통 파일만. 다른 이름·바로가기·하위 폴더는 건드리지 않는다."""
    n = 0
    try:
        names = list(_dir.iterdir())
    except OSError:
        return
    for p in names:
        try:
            if _OLD_NAME.fullmatch(p.name) and not p.is_symlink() and p.is_file():
                p.unlink()
                n += 1
        except OSError:
            pass
    if n:
        log.info("예전 대역 배치(40Hz~20kHz)의 스펙트럼 %d곡을 지웠습니다. 곡을 틀 때 다시 계산합니다", n)


def _edges(ROWS: int = ROWS) -> list[tuple[int, int]]:
    """대역마다 (위 줄, 아래 줄+1). 줄 0 이 22050Hz, 마지막 줄이 0Hz — 아래에서 k 번째 줄이 k × 22050/ROWS Hz
    (2026-12-19 사인파로 확인). 20Hz~20kHz 를 로그 간격 31칸으로 나누고, 대역 [lo, hi) 안에 드는 줄을 모은다(겹치지 않는다).
    낮은 대역 몇 칸은 줄 사이(ROWS 2048 이면 10.8Hz)보다 좁아 안에 드는 줄이 없다. 그 칸은 가운데 주파수에 가장 가까운 줄 하나를 쓴다.
    그래서 맨 아래 칸들은 거칠다(2048줄: 25~31Hz 칸이 31~39Hz 칸과 같은 32.3Hz 줄). 어느 칸도 비지 않는다."""
    step = 22050 / ROWS
    out = []
    for b in range(BANDS):
        lo = LOW_HZ * (HIGH_HZ / LOW_HZ) ** (b / BANDS)
        hi = LOW_HZ * (HIGH_HZ / LOW_HZ) ** ((b + 1) / BANDS)
        k0, k1 = math.ceil(lo / step), math.ceil(hi / step) - 1        # 아래에서 센 줄 번호: lo 이상 · hi 미만
        if k1 < k0:
            k0 = k1 = round(math.sqrt(lo * hi) / step)
        k0, k1 = max(0, k0), min(ROWS - 1, k1)
        out.append((ROWS - 1 - k1, ROWS - k0))
    return out


def _name(track: dict) -> str | None:
    try:
        st = os.stat(track["path"])
    except OSError:
        return None
    return f"{track['id']}-{int(st.st_mtime)}-{st.st_size}-{LAYOUT}.s73"


def get(track: dict) -> tuple[str, Path | None]:
    """("ready", 파일) · ("pending", None)(뒤에서 계산 중) · ("none", None)(만들 수 없다)."""
    if _dir is None or not media.ffmpeg_path():
        return "none", None
    name = _name(track)
    if not name or name in _failed:
        return "none", None
    p = _dir / name
    if p.exists():
        return "ready", p
    with _lock:
        if name not in _busy:
            _busy.add(name)
            threading.Thread(target=_make, args=(dict(track), name), daemon=True, name="spectrum").start()
    return "pending", None


def _make(track: dict, name: str) -> None:
    try:
        dur = float(track.get("duration") or 0)
        if dur < 2:
            raise ValueError("길이를 모릅니다")
        cols = max(40, min(MAX_COLS, int(dur * FPS)))
        lavfi = (f"aformat=channel_layouts=mono,aresample=44100,showspectrumpic=s={cols}x{ROWS}:legend=0:mode=combined:"
                 "color=intensity:saturation=0:scale=log:fscale=lin:start=0:stop=22050:drange=70:limit=0,format=gray")
        # 효율 코어로(media.low_priority, 2026-12-15. 전에는 nice 15 만)
        cmd = media.low_priority([media.ffmpeg_path(), "-hide_banner", "-loglevel", "error", "-nostdin",
                                  "-i", track["path"], "-lavfi", lavfi, "-f", "rawvideo", "-"])
        with _one:                              # 한 번에 한 곡만(재생 엔진이 쓰는 CPU 를 덜 뺏는다)
            raw = subprocess.run(cmd, capture_output=True, timeout=180).stdout
        if len(raw) != cols * ROWS:
            raise ValueError(f"ffmpeg 출력 크기가 다릅니다({len(raw)})")
        bands = []
        for top, bottom in _edges():
            rows = [raw[r * cols:(r + 1) * cols] for r in range(top, bottom)]
            bands.append(rows[0] if len(rows) == 1 else bytes(map(max, *rows)))
        body = bytes(chain.from_iterable(zip(*bands)))
        tmp = _dir / (name + ".tmp")
        tmp.write_bytes(MAGIC + struct.pack("<If", cols, dur) + body)
        tmp.replace(_dir / name)
        log.info("스펙트럼 계산: %s (%d칸)", os.path.basename(track["path"]), cols)
        _prune()
    except Exception as e:
        _failed.add(name)
        log.warning("스펙트럼을 만들지 못했습니다: %s (%s)", track.get("path"), e)
    finally:
        with _lock:
            _busy.discard(name)


_one = threading.Lock()


def _prune() -> None:
    files = sorted(_dir.glob("*.s73"), key=lambda p: p.stat().st_mtime)
    for p in files[:max(0, len(files) - KEEP)]:
        try:
            p.unlink()
        except OSError:
            pass
