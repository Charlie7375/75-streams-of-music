"""Apple Music 직결(3단계, 0.2.0 — 2026-12-16).

길: Music 앱 → macOS 기본 출력 장치 → USB DAC 등. 가상 장치(BlackHole 등)를 거치지 않는다.
75 는 소리를 만지지 않는다. 하는 일은 셋이다.
 1. 장치 레이트를 곡에 맞춘다(tick → _switch): 곡이 바뀌어 레이트가 달라지면 Music 을 잠깐 세우고(hold) → 장치의 nominal sample rate 와
    물리 형식을 바꾸고 → 바뀐 것을 확인하고 → 곡이 막 시작했으면(15초 안) 처음으로 되감아 다시 튼다(resume)
    (RESTART_WITHIN · 한 곡에서 되감기는 한 번 · 세운 사이 사람이 누른 일시정지·정지를 따른다).
    곡이 바뀐 직후 약 1초 동안 앱은 레이트를 보관함 값(44100)으로 알리다가 실제 값으로 바꾼다(실측). 그래서 지금보다 낮아지는
    44.1·48kHz 는 곡이 바뀐 지 am_rate_settle 초(75 기본 4초)가 지나도 그대로일 때만 맞춘다(그때는 되감지 않고 그 자리에서 잇는다).
 2. 장치가 곡 레이트를 받지 않으면(Px8: 88.2k·176.4k·192k) 곡 레이트 이상인 지원 레이트 가운데 가장 낮은 것, 그런 것이 없으면
    가장 높은 지원 레이트로 둔다(pick_rate, 0.4.0 — Px8 에서 88.2k·176.4k·192k → 96k) — 비트 퍼펙트는 아니다.
    물리 형식은 그 레이트에서 가장 깊은 정수 형식으로 맞춘다(best_format). Px8 은 44.1k 에서 16비트만, 96k 에서 24비트를 받는다.
 3. 비트 퍼펙트 조건을 검사한다(checks, 10가지). Music 앱은 장치를 혼자 쓰지(독점) 못하므로 다 맞아도 «조건 충족(공유 모드)»이라고만 한다.

Music 앱은 macOS 기본 출력으로만 소리를 낸다. 기본 출력이 75 설정의 출력 장치가 아니면 main 이 재생을 시작하지 않는다.
기본 출력은 사람이 «기본 출력을 이 장치로 바꾸기»를 누를 때만 바꾼다(make_default). 그때 원래 장치를 적어 두고,
Apple Music 을 끝내면(내장 음원으로 돌아가면) 설정 am_restore_default 가 켜져 있을 때 되돌린다(restore_default).

music(app/applemusic.py)과 ca(app/coreaudio.py)는 갈아 끼울 수 있다(시험·시험 서버는 app/amfake.py).
"""
from __future__ import annotations

import json
import logging
import re
import subprocess
import threading
import time
from collections import deque
from pathlib import Path
from typing import Callable

from . import amformat

log = logging.getLogger("1975.amdirect")

RESTART_WITHIN = 15.0      # 세운 자리가 이 초 안이고, 곡이 바뀐 걸 본 뒤로 흐른 시간(+3초) 안이면 처음으로 되감는다
VERIFY_FOR = 2.0           # 장치가 바뀐 레이트·형식을 알릴 때까지 기다리는 시간
SETTLE_RATES = (44100, 48000)
SW_KO = {"rewound": "처음으로 되감아 틂", "resumed": "세운 자리에서 이어 틂", "moved": "옮긴 자리에서 이어 틂",
         "changed": "곡이 바뀌어 그 곡을 틂", "stopped": "앱이 정지라 그대로 둠", "playing": "이미 재생 중이라 그대로 둠",
         "off": "앱이 꺼져 있음"}
CHECK_TTL = 2.0            # 검사 칸은 이만큼 담아 둔다(화면 여러 개가 1초마다 물어도 장치·프로세스는 한 번만 읽는다)
# Music 형식 기록(app/amformat.py)의 줄은 곡 번호로 가른다(0.5.9). 아래 둘은 번호를 모를 때만 쓰는 때의 창이다
FMT_BEFORE = 3.0           # 곡이 시작하기 이만큼 전의 줄까지 그 곡의 것으로 본다(기록이 먼저 찍히거나 시계가 조금 어긋남)
FMT_TAIL = 2.0             # 곡 끝 이만큼 안에 찍힌 줄은 다음 곡의 것으로 본다(이어 틀기 준비 — 지금 곡에 붙이지 않는다)


class DirectError(RuntimeError):
    pass


def rate_k(hz) -> str:
    """44100 → «44.1k», 96000 → «96k»."""
    try:
        k = float(hz) / 1000
    except (TypeError, ValueError):
        return "?"
    if not k:
        return "?"
    return f"{int(k)}k" if k == int(k) else f"{k:.3f}".rstrip("0").rstrip(".") + "k"


def pick_rate(want: int, rates: list[int]) -> int | None:
    """장치가 받는 레이트 가운데 곡 레이트에 맞출 것. 그대로 있으면 그것. 없으면 곡 레이트 이상인 지원 레이트 가운데 가장 낮은 것,
    그런 것이 없으면 가장 높은 지원 레이트. 정수비는 따지지 않는다(0.4.0 — 그전에는
    정수비 우선이라 88.2k·176.4k 를 44.1k 16비트로 내려 보냈다). 예: 44.1·48·96k 만 받는 장치: 88.2k·176.4k·192k → 96k(24비트)."""
    rates = sorted({int(r) for r in rates or [] if r})
    if not want or not rates:
        return None
    if want in rates:
        return want
    higher = [r for r in rates if r > want]
    return min(higher) if higher else max(rates)


def _covers(f: dict, hz: int) -> bool:
    lo, hi = f.get("lo") or f.get("rate"), f.get("hi") or f.get("rate")
    return bool(lo and hi and lo <= hz <= hi)


def best_format(formats: list[dict], hz: int | None, channels: int = 2) -> dict | None:
    """hz 에서 쓸 물리 형식: 정수 PCM · 섞을 수 있는(공유 모드에서 쓸 수 있는) 것 가운데 가장 깊은 비트."""
    if not hz:
        return None
    cand = [f for f in formats or [] if f.get("pcm", True) and not f.get("float") and f.get("mixable", True) and _covers(f, hz)]
    if not cand:
        return None
    return max(cand, key=lambda f: (f.get("channels") == channels, f.get("bits") or 0))


def file_bits(path: str | None) -> int | None:
    """보관함 파일(내려받은 곡·직접 넣은 파일)의 원본 비트 깊이. macOS 의 afinfo 로 읽는다(읽기만). 못 읽으면 None.
    Apple Music 앱은 곡의 비트 깊이를 알려 주지 않는다(AppleScript 에 없다)."""
    if not path or not Path(path).is_file():
        return None
    try:
        out = subprocess.run(["/usr/bin/afinfo", path], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    # 무손실만 믿는다: ALAC·FLAC·PCM(«lpcm», WAV·AIFF 는 «Int16»·«Int24»로도 적힌다). 손실 압축(AAC 등)도 afinfo 가
    # «source bit depth: I16»을 적지만 뜻이 없다(2026-12-16 이 맥에서 만든 시험 파일로 확인).
    if not re.search(r"Data format:.*(\b(alac|lpcm|flac)\b|\bInt\d+\b)", out):
        return None
    m = re.search(r"source bit depth:\s*I(\d+)", out) or re.search(r"from (\d+)-bit source", out) or re.search(r"(\d+)-bit", out)
    return int(m.group(1)) if m else None


def codec_of_afinfo(out: str, suffix: str = "") -> dict | None:
    """afinfo 의 «Data format» 줄에서 실제 코덱을 가린다: {codec: 사람이 읽는 이름, lossless: 참·거짓}. 모르는 형식이면 None.
    (2026-12-17 이 맥에서 afconvert 로 만든 시험 파일: WAV «Int16», AIFF «lpcm», ALAC «alac», AAC «aac »)"""
    m = re.search(r"Data format:\s*\d+ ch,\s*[\d.]+ Hz,\s*'?([^\s,(']+)", out or "")
    if not m:
        return None
    tok = m.group(1).strip().lower()
    if tok == "alac":
        return {"codec": "ALAC", "lossless": True}
    if tok == "flac":
        return {"codec": "FLAC", "lossless": True}
    if tok == "lpcm" or re.fullmatch(r"(int|float)\d+", tok):
        return {"codec": {".aif": "AIFF", ".aiff": "AIFF", ".wav": "WAV"}.get(suffix.lower(), "PCM"), "lossless": True}
    if tok.startswith("aac"):
        return {"codec": "AAC", "lossless": False}
    if tok in (".mp3", ".mp2", ".mp1", "opus", "ac-3", "ec-3"):
        return {"codec": tok.lstrip(".").upper(), "lossless": False}
    return None


def file_codec(path: str | None) -> dict | None:
    """보관함 파일(내려받은 곡·직접 넣은 파일)의 실제 코덱: macOS 의 afinfo 로 읽는다(읽기만). 파일이 없거나 못 가리면 None.
    앱이 알려 주는 kind·bit rate 는 보관함에 적힌 값이라 실제 형식이 아닐 수 있다(⑩ 무손실 검사 참고)."""
    if not path or not Path(path).is_file():
        return None
    try:
        out = subprocess.run(["/usr/bin/afinfo", path], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    return codec_of_afinfo(out, Path(path).suffix)


# ⑥ Music 재생 설정 — 75 가 읽지 못해 사람이 직접 본다. 설정 › 점검(app/checkup.py)도 같은 글을 쓴다.
PREFS_LABEL = "음량 자동 조절·크로스페이드·Dolby Atmos·무손실 설정"
PREFS_FIX = ("음량 자동 조절(Sound Check)·크로스페이드는 끄고, Dolby Atmos 는 «끔», 오디오 음질은 «무손실»(또는 «고해상도 무손실»)로 둡니다. "
             "macOS 가 이 설정을 다른 프로그램에 열어 주지 않아 75 는 읽지 못합니다.")


def _proc_names(pids: list[int]) -> dict[int, str]:
    """프로세스 번호 → 사람이 아는 앱 이름(«ps -o comm=», 읽기만)."""
    out = {}
    for pid in pids:
        try:
            comm = subprocess.run(["ps", "-o", "comm=", "-p", str(pid)], capture_output=True, text=True, timeout=2).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            comm = ""
        m = re.search(r"/([^/]+)\.app/", comm)
        base = m.group(1) if m else comm.rsplit("/", 1)[-1]
        out[pid] = "Music" if base == "Music" else base
    return out


class Direct:
    def __init__(self, music, ca, cfg, data_dir: Path | None = None, *, bits_of: Callable = file_bits,
                 codec_of: Callable = file_codec, names_of: Callable = _proc_names, sleep: Callable = time.sleep,
                 clock: Callable = time.monotonic, self_pids: Callable = lambda: (), fmt=None):
        self.music, self.ca, self.cfg = music, ca, cfg
        self.fmt = fmt                        # Music 이 실제로 내보내는 형식(app/amformat.py 의 Watcher). None 이면 쓰지 않는다
        self._track: amformat.Tracker | None = None    # 지금 곡 ↔ 기록의 곡 번호(_follow). fmt 가 바뀌면 새로 만든다
        self.bits_of, self.codec_of = bits_of, codec_of
        self.names_of, self.sleep, self.clock, self.self_pids = names_of, sleep, clock, self_pids
        self._source: str | None = None       # "applemusic" | "library" | None(이번 실행에서 아직 정하지 않음)
        self.s: dict = {"want": None, "why": "", "last": "", "am_id": None, "since": 0.0, "rewound_id": None, "settle_id": None,
                        "rd": None}
        self.sw: dict = {"on": False, "am": None, "user": None}
        self.sw_lock = threading.Lock()
        self.lock = threading.Lock()          # 레이트 바꾸기는 한 번에 하나
        self.history: deque = deque(maxlen=30)
        self._dev: tuple = (0.0, None, None)
        self._bits: dict[str, int | None] = {}
        self._codec: dict[str, dict | None] = {}
        self._checks: tuple = (0.0, None, None)
        self._path = (Path(data_dir) / "am_default.json") if data_dir else None
        self.orig: dict | None = self._load_orig()

    @property
    def source(self) -> str | None:
        return self._source

    @source.setter
    def source(self, v: str | None) -> None:
        """소스를 바꾼다. Music 형식 기록(log stream)은 Apple Music 이 소스인 동안만 읽는다."""
        self._source = v
        if self.fmt is not None:
            self.fmt.want(v == "applemusic")

    def _follow(self, am: dict) -> tuple[amformat.Tracker, float]:
        """앱이 말하는 지금 곡을 기록의 곡 번호와 잇는다. (Tracker, 앱 위치로 셈한 곡 시작 시각 — 지금 답으로)."""
        start = float(am.get("at") or self.clock()) - float(am.get("position") or 0)
        t = self._track
        if t is None or t.w is not self.fmt:
            t = self._track = amformat.Tracker(self.fmt)
        t.begin(str(am.get("id") or ""), start, am)        # 같은 곡이면 그대로(되감아도 처음 본 때의 시작 시각을 쓴다)
        return t, start

    def stream_format(self, am: dict | None) -> dict | None:
        """지금 곡에 Music 이 실제로 내보내는 형식(시스템 기록에서 읽음, app/amformat.py). 없거나 이 곡 것이 아니면 None.
        곡과 줄의 짝(0.5.9): 줄에 붙은 곡 번호가 지금 곡이면 언제 찍혔든 그 곡의 것, 다른 번호면 아니다(앞 곡의 줄, 곡이 막 시작한 때
        Music 이 미리 연 다음 곡의 줄). 번호를 모르면 때로 가른다: 곡을 처음 본 때 앱 위치로 곡이 시작한 시각을 셈해 두고(되감아도
        그대로), 그 3초 전부터 지금까지 찍힌 줄 가운데 마지막 것. 곡 끝 2초 안에 찍힌 줄은 다음 곡 것으로 보고 뺀다."""
        if self.fmt is None or not am:
            return None
        try:
            t, start_now = self._follow(am)
            hi = self.clock()
            if am.get("length"):
                hi = min(hi, start_now + float(am["length"]) - FMT_TAIL)
            return t.own(t.cur["start"] - FMT_BEFORE, hi)
        except Exception:
            log.exception("Music 형식 기록을 고르지 못했습니다")
            return None

    def upcoming(self, am: dict | None) -> dict | None:
        """Music 이 지금 곡 다음에 틀려고 받아 둔 곡 {item, title, pid}(기록에서. 셔플을 켰어도 Music 이 고른 그 곡). 모르면 None."""
        t = self._track                    # 곡을 따라가는 것은 stream_format 이 한다. 여기서는 읽기만 한다
        if (self.fmt is None or self.source != "applemusic" or not am or am.get("state") != "playing"
                or t is None or t.w is not self.fmt or not t.cur or t.cur["id"] != str(am.get("id") or "")):
            return None
        try:
            return t.upcoming()
        except Exception:
            log.exception("Music 기록에서 다음 곡을 읽지 못했습니다")
            return None

    # ------------------------------------------------------------ 장치

    def target(self) -> int | None:
        """75 설정의 출력 장치(재생 엔진과 같은 장치)의 CoreAudio 번호. 30초 담아 둔다."""
        uid = self.cfg.output_device or ""
        t, u, d = self._dev
        if u == uid and d is not None and self.clock() - t < 30:
            return d
        try:
            d = self.ca.find_uid(uid) if uid else None
        except OSError:
            d = None
        self._dev = (self.clock(), uid, d)
        return d

    def forget_device(self) -> None:
        self._dev = (0.0, None, None)
        self._checks = (0.0, None, None)

    @staticmethod
    def _label(info: dict | None) -> str:
        if not info:
            return "?"
        return f"«{info.get('name') or '?'}»" + (f"({info['transport_ko']})" if info.get("transport_ko") else "")

    def default_state(self) -> dict:
        """{ok: 기본 출력 = 설정 장치(True·False, 모르면 None), current, target, text(안내 한 줄), orig(되돌릴 장치)}."""
        tgt = self.target()
        try:
            cur = self.ca.default_output()
        except OSError:
            cur = None
        ti, ci = self.ca.describe(tgt), self.ca.describe(cur)
        ok = None if tgt is None or cur is None else cur == tgt
        if tgt is None:
            text = ("75 설정의 출력 장치를 찾지 못했습니다. 장치가 연결돼 있는지, 설정 › 오디오에서 고른 장치가 맞는지 봐 주세요"
                    if self.cfg.output_device else "출력 장치를 고르지 않았습니다 — 설정 › 오디오")
        elif ok is False:
            text = (f"macOS 기본 출력이 {self._label(ci)}입니다. «{ti['name'] if ti else '?'}»로 바꿔야 비트 퍼펙트로 들을 수 있습니다")
        elif ok is None:
            text = "macOS 기본 출력을 읽지 못했습니다"
        else:
            text = ""
        return {"ok": ok, "current": ci, "target": ti, "text": text,
                "orig": dict(self.orig) if self.orig else None, "restore": bool(self.cfg.am_restore_default)}

    ENGINE_NAME = "75 재생 엔진"

    def hog_holder(self, dev: int | None) -> tuple[int, str] | None:
        """dev 를 혼자 쓰는(독점, hog) 프로세스: (pid, 이름). 아무도 독점하지 않았거나 읽지 못하면 None.
        75 자신(서버·재생 엔진)이면 이름은 «75 재생 엔진»."""
        if dev is None:
            return None
        try:
            hp = self.ca.hog_pid(dev)
        except OSError:
            return None
        if hp is None or hp in (-1, 0):
            return None
        if hp in set(self.self_pids() or ()):
            return hp, self.ENGINE_NAME
        return hp, self.names_of([hp]).get(hp) or f"프로세스 {hp}"

    def _hog_text(self, dev: int, h: tuple[int, str]) -> str:
        pid, who = h
        tname = (self.ca.describe(dev) or {}).get("name") or "출력 장치"
        if who == self.ENGINE_NAME:
            return (f"75 재생 엔진(pid {pid})이 «{tname}»을(를) 혼자 쓰고(독점) 있어 macOS 가 기본 출력을 바꾸지 못합니다. "
                    "엔진 상태판의 «멈추고 장치 놓기»를 누른 뒤 다시 해 주세요")
        return (f"«{who}»(pid {pid})이(가) «{tname}»을(를) 혼자 쓰고(독점) 있어 macOS 가 기본 출력을 바꾸지 못합니다. "
                "그 프로그램을 멈추거나 그 프로그램의 출력을 다른 장치로 둔 뒤 다시 해 주세요")

    def make_default(self) -> dict:
        """사람이 «기본 출력을 이 장치로 바꾸기»를 눌렀다: macOS 기본 출력을 설정 장치로 바꾼다. 원래 장치를 적어 둔다(되돌리기용).
        어떤 프로세스가 그 장치를 독점(hog)하고 있으면 macOS 는 기본 출력을 바꾸지 않는다 — 오류 없이 그대로 둔다(2026-12-17 실제 사용:
        재생 엔진이 Px8 을 독점한 동안 «바꾸기»가 1.08초 만에 409). 그래서 main 이 먼저 재생 엔진을 멈춰 장치를 놓게 하고,
        여기서는 독점한 프로세스가 있으면 바꾸려 하지 않고 그 이름으로 알린다. 바꾼 뒤에는 다시 읽어 확인한다(1초)."""
        tgt = self.target()
        if tgt is None:
            raise DirectError(self.default_state()["text"] or "출력 장치를 찾지 못했습니다")
        cur = self.ca.default_output()
        if cur == tgt:
            return self.default_state()
        h = self.hog_holder(tgt)
        if h:
            raise DirectError(self._hog_text(tgt, h))
        before = self.ca.describe(cur) if cur is not None else None
        self.ca.set_default_output(tgt)
        for _ in range(20):
            if self.ca.default_output() == tgt:
                break
            self.sleep(0.05)
        else:
            h = self.hog_holder(tgt)
            if h:
                raise DirectError(self._hog_text(tgt, h))
            try:
                now = self._label(self.ca.describe(self.ca.default_output()))
            except OSError:
                now = "?"
            raise DirectError(f"macOS 가 기본 출력을 바꾸지 않았습니다(1초 뒤에도 {now}). 장치를 독점한 프로그램은 보이지 않습니다. "
                              f"시스템 설정 › 사운드 › 출력에서 «{(self.ca.describe(tgt) or {}).get('name') or '출력 장치'}»을(를) 직접 골라 주세요")
        # 원래 장치는 실제로 바꾼 뒤에만 적는다(바꾸지 못했는데 적어 두면, 나중에 사람이 직접 바꾼 기본 출력을 «되돌리게» 된다)
        if before and self.orig is None:
            self.orig = {"uid": before.get("uid") or "", "name": before.get("name") or ""}
            self._save_orig()
        self._checks = (0.0, None, None)
        log.info("macOS 기본 출력을 바꿈: %s → %s (사람이 누름)", (self.orig or {}).get("name") or "?", (self.ca.describe(tgt) or {}).get("name"))
        return self.default_state()

    def restore_default(self) -> str | None:
        """Apple Music 을 끝냈다(내장 음원으로 돌아감): 75 가 바꾼 기본 출력을 원래 장치로 되돌린다(설정 am_restore_default).
        그사이 사람이 기본 출력을 다른 장치로 직접 바꿨으면 건드리지 않는다. 한 일을 한 줄로 돌려준다(없으면 None)."""
        o = self.orig
        if not o:
            return None
        self.orig = None
        self._save_orig()
        if not self.cfg.am_restore_default:
            return None
        try:
            dev = self.ca.find_uid(o.get("uid") or "")
            cur, tgt = self.ca.default_output(), self.target()
            if cur != tgt:
                return None
            if dev is None:
                return f"원래 기본 출력 «{o.get('name')}»이(가) 지금 없어 되돌리지 않았습니다"
            self.ca.set_default_output(dev)
        except OSError as e:
            log.warning("기본 출력을 되돌리지 못했습니다: %s", e)
            return f"macOS 기본 출력을 «{o.get('name')}»(으)로 되돌리지 못했습니다: {e}"
        self._checks = (0.0, None, None)
        log.info("macOS 기본 출력을 되돌림: %s", o.get("name"))
        return f"macOS 기본 출력을 «{o.get('name')}»(으)로 되돌렸습니다"

    def _load_orig(self) -> dict | None:
        try:
            v = json.loads(self._path.read_text("utf-8")) if self._path and self._path.exists() else None
        except (OSError, ValueError):
            return None
        return v if isinstance(v, dict) and v.get("uid") else None

    def _save_orig(self) -> None:
        if not self._path:
            return
        try:
            if self.orig:
                self._path.parent.mkdir(parents=True, exist_ok=True)
                self._path.write_text(json.dumps(self.orig, ensure_ascii=False), "utf-8")
            else:
                self._path.unlink(missing_ok=True)
        except OSError as e:
            log.warning("원래 기본 출력을 적어 두지 못했습니다: %s", e)

    # ------------------------------------------------------------ 지금 곡

    def now(self, force: bool = False) -> dict | None:
        """화면에 보일 Apple Music 지금 곡. 레이트를 바꾸느라 세워 둔 동안은 세우기 전 곡을 «재생 중»으로 보인다
        (사람이 그 사이 일시정지·정지를 눌렀으면 일시정지로) — 그 멈춤을 사람이 멈춘 것으로 읽지 않게."""
        sw = self.sw
        if sw["am"] is not None:
            return {**sw["am"], "state": "paused" if sw["user"] else "playing", "at": self.clock(), "held": True}
        return self.music.now(force)

    def press(self, action: str) -> bool:
        """세워 둔 사이에 75 에서 재생/일시정지·정지를 눌렀다: 앱에 보내지 않고 바람만 적는다(바꾸기가 끝나면 _end 가 따른다)."""
        with self.sw_lock:
            if not self.sw["on"]:
                return False
            self.sw["user"] = "stop" if action == "stop" else (None if self.sw["user"] else "pause")
            return True

    def reset(self) -> None:
        """소스를 바꿨다: 곡·되감기 기억을 비운다."""
        self.s.update(want=None, why="", am_id=None, since=0.0, rewound_id=None, settle_id=None, rd=None)

    # ------------------------------------------------------------ 레이트 맞추기

    def tick(self) -> str | None:
        """1초마다(main 의 뒤 스레드). Apple Music 이 소스이고 «샘플레이트 맞추기»가 켜져 있을 때만 앱에 묻는다.
        레이트를 바꿨으면 기록에 남긴 말을 돌려준다."""
        cfg = self.cfg
        if self.source != "applemusic" or not cfg.use_apple_music or not cfg.am_match_rate:
            self.s["why"] = ""
            return None
        if not self.lock.acquire(blocking=False):
            return None
        try:
            return self._tick()
        finally:
            self.lock.release()

    def _tick(self) -> str | None:
        s = self.s
        am = self.music.now()
        if not am or am.get("state") != "playing":
            s["want"] = None
            return None
        now_t = self.clock()
        if am.get("id") != s["am_id"]:
            self._flush_rd(now_t)
            s.update(am_id=am.get("id"), since=now_t, rewound_id=None, settle_id=None)   # 곡이 바뀌었다
        self._note_rate(am, now_t)
        dev = self.target()
        if dev is None:
            s["why"] = "출력 장치를 찾지 못했습니다"
            return None
        try:
            cur = self.ca.default_output()
            have = self.ca.rate(dev)
            rates = self.ca.rates(dev)
            fmts = self.ca.physical_formats(dev)
            phys = self.ca.physical_format(dev)
        except OSError as e:
            s["why"] = f"장치를 읽지 못했습니다: {e}"
            return None
        if cur != dev:
            s["why"] = "macOS 기본 출력이 75 설정의 출력 장치가 아니라 맞추지 않습니다"
            s["want"] = None
            return None
        # 곡 레이트: Music 이 실제로 내보내는 형식(시스템 기록)이 있으면 그것을 먼저 믿고 곧바로 맞춘다.
        # 없을 때만 AppleScript 의 sample rate(곡 첫머리 1~2초는 보관함 값일 수 있어 «지켜보기»를 거친다)
        sf = self.stream_format(am)
        want = int(sf["rate"]) if sf and sf.get("rate") else int(am.get("sample_rate") or 0)
        pick = pick_rate(want, rates)
        if not pick:
            return None
        best = best_format(fmts, pick)
        bits = best.get("bits") if best else None
        need_rate = pick != have
        need_bits = bool(bits and phys and not phys.get("float") and phys.get("bits") != bits)
        if not need_rate and not need_bits:
            s["want"], s["why"] = None, ""
            self._keep(am, now_t, have, want, pick, phys, sf)
            return None
        s["want"] = (pick, bits)
        late = False
        settle = float(self.cfg.am_rate_settle or 0)
        # 기록이 무손실을 말할 때만 지켜보지 않는다. 곡 첫 1초쯤 «qaac, stereo (lossy)» 줄이 먼저 찍히고 1.2초 뒤 무손실 줄이
        # 오는 일이 있었다(12-17 09:01:45) — 손실 줄의 레이트로 곧바로 내려 맞추면 두 번 바꾸게 된다
        sure = bool(sf and sf.get("rate") and sf.get("lossless") is True)
        if settle and need_rate and have and want < have and want in SETTLE_RATES and not sure:
            # 곡이 막 바뀐 뒤 앱이 알려 온 낮은 44.1·48k 는 보관함 값(임시)일 수 있다: 그대로인지 지켜본다.
            # (앱이 알린 곡 레이트로 가린다 — 88.2k 곡을 장치가 못 받아 96k 로 두는 것은 기다리지 않는다)
            if now_t - s["since"] < settle:
                if s["settle_id"] != s["am_id"]:
                    s["settle_id"] = s["am_id"]
                    log.info("Apple Music 곡 레이트가 %s 로 읽혔지만 곡이 막 바뀌어 %g초까지 지켜봅니다(지금 장치 %s)",
                             rate_k(want), settle, rate_k(have))
                return None
            late = True
        how = self._switch(am, dev, pick if need_rate else None, bits, rewind=not late)
        if how is None:                         # 세우려는 사이 곡이 바뀌었거나 멈췄다: 다음 바퀴가 다시 본다
            s["want"] = None
            return None
        said = []
        if need_rate and sf and sf.get("rate"):
            said.append(f"Music 기록의 형식 {sf['text']}({sf.get('clock') or '?'})")
        elif need_rate:
            said.append(f"앱이 알린 곡 레이트 {rate_k(want)}")
        else:
            said.append(f"물리 형식 {(phys or {}).get('bits') or '?'}비트 → {bits}비트(이 레이트에서 받는 가장 깊은 정수)")
        if late:
            said.append(f"곡 시작 뒤 {settle:g}초 동안 같은 값이라 맞춤")
        if pick != want:
            said.append(f"장치가 {rate_k(want)} 를 받지 않아 {rate_k(pick)}")
        if how:
            said.append(SW_KO.get(how, how))
        line = self._rate_line(am, f"장치 {rate_k(have)} → {rate_k(pick)}" + (f" {bits}비트" if bits else ""), " · ".join(said), sf)
        if s.get("rd"):
            s["rd"]["said"] = True
        s["last"], s["want"] = line, None
        if not s["why"].startswith("장치가 바뀐") and not s["why"].startswith("장치 형식을"):
            s["why"] = ""
        self.history.appendleft(line)
        self._checks = (0.0, None, None)
        log.info("Apple Music 레이트 판단: %s", line)
        return line

    # 레이트 판단 기록(0.3.1): 곡마다 한 줄 — 곡 id(persistent ID 끝 6자리)·종류·비트레이트(보관함 표기)·앱이 알린 레이트의
    # 시간 순서·결정과 근거. server.log 에 남기고, 장치를 바꿨거나 읽힌 값이 곡 안에서 바뀐 줄은 신호 경로 팝오버의
    # «레이트 맞추기 기록»(history)에도 넣는다.
    def _rate_line(self, am: dict, what: str, why: str, sf: dict | None = None) -> str:
        r = self.s.get("rd") or {}
        pid = str(am.get("pid") or r.get("pid") or "")
        tid = f"곡 …{pid[-6:]}" if pid else f"곡 DB {am.get('id') or r.get('id') or '?'}"
        kind, kbps = am.get("kind") or r.get("kind") or "", am.get("kbps") or r.get("kbps")
        info = " ".join(x for x in (kind, f"{kbps}kbps" if kbps else "") if x) or "종류 모름"
        reads = " → ".join(f"{t:.1f}초 {rate_k(v)}" for t, v in r.get("reads") or []) or "?"
        heard = f"Music 기록 {sf['text']}({sf.get('clock') or '?'})" if sf else "Music 기록 없음"
        return (f"{time.strftime('%H:%M:%S')} «{am.get('title') or r.get('title') or ''}» {tid} · {info} · "
                f"읽힌 값(곡이 바뀐 걸 본 뒤) {reads} · {heard} · 결정: {what}" + (f" — {why}" if why else ""))

    def _keep(self, am: dict, now_t: float, have: int, want: int, pick: int, phys: dict | None, sf: dict | None = None) -> None:
        """장치를 바꿀 것이 없다: 곡마다 한 번 «그대로»를 근거와 함께 남긴다. 읽힌 값이 곡 안에서 바뀌었으면 바로,
        아니면 지켜보는 시간(am_rate_settle, 0 이면 4초)이 지난 뒤."""
        r = self.s.get("rd")
        if not r or r.get("said") or r["id"] != am.get("id"):
            return
        win = float(self.cfg.am_rate_settle or 0) or 4.0
        changed = len(r["reads"]) > 1
        known = bool(sf and sf.get("rate"))
        sure = known and sf.get("lossless") is True          # 손실 줄(곡 첫머리)만 있으면 곧바로 정하지 않고 지켜본다
        if not changed and not sure and now_t - r["t0"] < win:
            return
        r["said"] = True
        dbits = (phys or {}).get("bits")
        if known:
            why = f"Music 기록의 형식 {sf['text']}({sf.get('clock') or '?'})"
        elif changed:
            first, (t_last, _) = r["reads"][0][1], r["reads"][-1]
            why = (f"처음 읽힌 {rate_k(first)} 는 곡이 막 바뀐 때라 따르지 않고 지켜봄, {t_last:.1f}초에 {rate_k(want)} 로 바뀜")
        else:
            why = f"{win:g}초 동안 같은 값 {rate_k(want)}"
        if pick != want:
            why += f"(장치가 {rate_k(want)} 를 받지 않아 {rate_k(pick)})"
        line = self._rate_line(am, f"장치 {rate_k(have)}" + (f" {dbits}비트" if dbits else "") + " 그대로", why + " = 장치 레이트", sf)
        log.info("Apple Music 레이트 판단: %s", line)
        if changed or known:
            self.history.appendleft(line)

    def _flush_rd(self, now_t: float) -> None:
        """곡이 바뀌었는데 앞 곡의 판단 줄이 없다: 읽힌 값이 바뀌었거나 지켜보던 곡이면 «정하기 전에 곡이 바뀜»을 남긴다."""
        r = self.s.get("rd")
        if not r or r.get("said") or not (len(r["reads"]) > 1 or self.s.get("settle_id") == r["id"]):
            return
        r["said"] = True
        line = self._rate_line({}, "정하기 전에 곡이 바뀜", f"{now_t - r['t0']:.1f}초 동안 지켜봄")
        log.info("Apple Music 레이트 판단: %s", line)

    def _note_rate(self, am: dict, now_t: float) -> None:
        """진단: 곡마다 앱이 알려 주는 레이트를 시간 순서로 적어 둔다(레이트 판단 줄, 8개까지).
        같은 곡에서 값이 달라지면 «곡이 바뀐 뒤 몇 초에 X → Y»를 기록에도 남긴다(곡마다 3줄)."""
        rate, kind, kbps = am.get("sample_rate"), am.get("kind") or "", am.get("kbps")
        r = self.s.get("rd")
        if not r or r["id"] != am.get("id"):
            self.s["rd"] = {"id": am.get("id"), "pid": am.get("pid"), "title": am.get("title") or "", "rate": rate, "kind": kind,
                            "kbps": kbps, "t0": now_t, "lines": 0, "reads": [(0.0, rate)], "said": False}
            return
        if rate == r["rate"]:
            return
        if len(r["reads"]) < 8:
            r["reads"].append((now_t - r["t0"], rate))
        if r["lines"] < 3:
            log.info("Apple Music 곡 레이트: «%s» 곡이 바뀐 걸 본 뒤 %.1f초(앱 위치 %.1f초)에 %s → %s 로 읽힘 · 종류 %s · 비트레이트 %s",
                     am.get("title") or "", now_t - r["t0"], float(am.get("position") or 0), r["rate"], rate, kind, kbps)
            r["lines"] += 1
        r.update(rate=rate, kind=kind, kbps=kbps)

    def _switch(self, am: dict, dev: int, hz: int | None, bits: int | None, rewind: bool = True) -> str | None:
        """Music 을 세우고(hold) → 장치 레이트·물리 형식을 바꾸고 → 바뀐 것을 확인하고 → 잇는다(resume).
        곡이 막 시작했으면(세운 자리 ≤ 15초, 곡이 바뀐 걸 본 뒤 흐른 시간 + 3초 안) 처음으로 되감는다. 한 곡에서 되감기는 한 번만.
        설정 «레이트가 바뀌는 곡은 처음부터»(am_restart_on_rate)를 끄면 세우지 않고 바꾸기만 한다.
        세우려는 사이 곡이 바뀌었거나 멈췄으면 아무것도 하지 않고 None."""
        tid = str(am.get("id") or "")
        if not self.cfg.am_restart_on_rate:
            ok = self._apply(dev, hz, bits)
            return "세우지 않고 바꿈" if ok else "세우지 않고 바꾸려 했으나 확인하지 못함"
        with self.sw_lock:
            self.sw.update(on=True, am={**am}, user=None)
        try:
            try:
                at = self.music.hold(tid)
            except Exception as e:          # osascript 실패·시간 초과: 세우지 않고 바꾼다
                log.warning("레이트 맞추기: Apple Music 을 세우지 못해 세우지 않고 바꿉니다: %s", str(e)[:200])
                self._apply(dev, hz, bits)
                return "앱을 세우지 못해 세우지 않고 바꿈"
            if not isinstance(at, (int, float)) or isinstance(at, bool):
                return None
            self.sw["am"]["position"] = float(at)
            since = self.clock() - self.s["since"]
            ok = False
            try:
                ok = self._apply(dev, hz, bits)
            finally:
                rw = rewind and ok and tid != self.s["rewound_id"] and at <= RESTART_WITHIN and at <= since + 3.0
                how = self._end(tid, float(at), rw)
            if how == "rewound":
                self.s["rewound_id"] = tid
            return how
        finally:
            with self.sw_lock:
                self.sw.update(on=False, am=None, user=None)

    def _apply(self, dev: int, hz: int | None, bits: int | None) -> bool:
        """장치 레이트(hz)와 물리 형식(그 레이트에서 bits 비트 정수)을 바꾸고, 장치가 바뀐 값을 알릴 때까지(VERIFY_FOR 초) 확인한다."""
        ca = self.ca
        try:
            if hz and ca.rate(dev) != hz:
                ca.set_rate(dev, hz)
            if bits:
                r = hz or ca.rate(dev)
                pf = ca.physical_format(dev) or {}
                if pf.get("bits") != bits or (pf.get("rate") and pf.get("rate") != r):
                    ca.set_physical_format(dev, r, bits)
        except OSError as e:
            log.warning("장치 형식을 바꾸지 못했습니다: %s", e)
            self.s["why"] = f"장치 형식을 바꾸지 못했습니다: {e}"
            return False
        t0 = self.clock()
        while True:
            try:
                r, pf = ca.rate(dev), ca.physical_format(dev) or {}
            except OSError:
                r, pf = None, {}
            if (not hz or r == hz) and (not bits or pf.get("bits") == bits):
                return True
            if self.clock() - t0 >= VERIFY_FOR:
                break
            self.sleep(0.05)
        self.s["why"] = f"장치가 바뀐 형식을 알리지 않았습니다(지금 {rate_k(r)} {pf.get('bits') or '?'}비트)"
        log.warning("레이트 맞추기: %s", self.s["why"])
        return False

    def _end(self, tid: str, at: float, rewind: bool) -> str:
        """세운 곡을 잇는다. 그 사이 사람이 75 에서 일시정지·정지를 눌렀으면 잇지 않고 그대로 둔다.
        잇기가 실패하면 앱에 «재생»을 한 번 보낸다."""
        with self.sw_lock:
            user = self.sw["user"]
            if user == "stop":
                return "사람이 정지함"
            if user == "pause":
                return "사람이 일시정지함"
            try:
                return self.music.resume(tid, rewind, at)
            except Exception as e:
                log.warning("레이트 맞추기: Apple Music 을 잇지 못했습니다(«재생»을 보냅니다): %s", str(e)[:200])
                try:
                    self.music.command("play")
                except Exception:
                    pass
                return "잇지 못해 재생을 보냄"

    # ------------------------------------------------------------ 비트 퍼펙트 검사

    def song_bits(self, am: dict) -> int | None:
        """곡의 원본 비트 깊이: 앱이 준 값(시험) → 보관함 파일(afinfo). 스트리밍 곡은 알 수 없다(None)."""
        if am.get("bits"):
            return int(am["bits"])
        tid = str(am.get("id") or "")
        if tid not in self._bits:
            if len(self._bits) > 500:
                self._bits.clear()
            self._bits[tid] = self.bits_of(am.get("path")) if am.get("path") else None
        return self._bits[tid]

    def song_file(self, am: dict) -> dict | None:
        """곡의 보관함 파일 실제 코덱 {codec, lossless}: 앱이 준 값(시험: file) → 보관함 파일(afinfo). 파일이 없는 곡(구독·클라우드
        스트리밍)이나 afinfo 가 못 가린 파일(보호된 내려받기 등)은 None — 실제 형식을 알 수 없다."""
        if "file" in am:
            return am["file"]
        tid = str(am.get("id") or "")
        if tid not in self._codec:
            if len(self._codec) > 500:
                self._codec.clear()
            self._codec[tid] = self.codec_of(am.get("path")) if am.get("path") else None
        return self._codec[tid]

    def checks(self, am: dict | None) -> dict:
        """비트 퍼펙트 검사 칸 10가지. {kind: ok|warn|bad|idle, line(재생 막대의 한 줄), reasons(✗ 의 짧은 까닭),
        items: [{id, n, label, ok: True|False|None|"warn", value, fix}]}. CHECK_TTL 초 담아 둔다."""
        sf = self.stream_format(am)
        key = (str((am or {}).get("id")), (am or {}).get("sample_rate"), (am or {}).get("volume"), (am or {}).get("eq"),
               (am or {}).get("state"), (am or {}).get("mute"), (am or {}).get("adjust"), (sf or {}).get("t"))
        t, k, v = self._checks
        if v is not None and k == key and self.clock() - t < CHECK_TTL:
            return v
        v = self._check(am, sf)
        self._checks = (self.clock(), key, v)
        return v

    def _check(self, am: dict | None, sf: dict | None = None) -> dict:
        """sf: Music 이 실제로 내보내는 형식(시스템 기록, stream_format). 있으면 ②·③·⑩ 을 그것으로 판정한다."""
        ca, items = self.ca, []

        def add(i, n, label, ok, value, fix="", short=""):
            items.append({"id": i, "n": n, "label": label, "ok": ok, "value": value, "fix": fix, "short": short or value})

        dev = self.target()
        ds = self.default_state()
        tname = (ds["target"] or {}).get("name") or "출력 장치"
        # ① 기본 출력
        add("default", 1, "macOS 기본 출력 = 설정의 출력 장치", ds["ok"],
            f"{self._label(ds['current'])}" + ("" if ds["ok"] else f" · 설정 «{tname}»"),
            "Apple Music 화면의 «기본 출력을 이 장치로 바꾸기»를 누르거나 시스템 설정 › 사운드 › 출력에서 고릅니다.",
            f"기본 출력이 {self._label(ds['current'])}")
        rate = rates = phys = fmts = vol = sysout = senders = None
        if dev is not None:
            for name, fn in (("rate", lambda: ca.rate(dev)), ("rates", lambda: ca.rates(dev)),
                             ("phys", lambda: ca.physical_format(dev)), ("fmts", lambda: ca.physical_formats(dev)),
                             ("vol", lambda: ca.volume(dev)), ("sysout", ca.system_output), ("senders", lambda: ca.senders(dev))):
                try:
                    val = fn()
                except OSError:
                    val = None
                if name == "rate":
                    rate = val
                elif name == "rates":
                    rates = val
                elif name == "phys":
                    phys = val
                elif name == "fmts":
                    fmts = val
                elif name == "vol":
                    vol = val
                elif name == "sysout":
                    sysout = val
                else:
                    senders = val
        want = int((sf or {}).get("rate") or (am or {}).get("sample_rate") or 0)
        pick = pick_rate(want, rates or []) if want else None
        # ② 레이트
        if not want or rate is None:
            add("rate", 2, "장치 레이트 = 곡 레이트", None,
                "곡 레이트를 Music 이 알려 주지 않았습니다" if rate is not None else "장치 레이트를 읽지 못했습니다")
        elif pick and pick != want:
            add("rate", 2, "장치 레이트 = 곡 레이트", False,
                f"장치가 {rate_k(want)} 를 받지 않음 → macOS 가 {rate_k(pick)} 로 바꿔 보냄",
                f"이 장치가 받는 레이트: {', '.join(rate_k(r) for r in rates or [])}. 장치를 바꾸지 않으면 맞출 수 없습니다.")
        elif rate != want:
            add("rate", 2, "장치 레이트 = 곡 레이트", False, f"장치 {rate_k(rate)} · 곡 {rate_k(want)}",
                "곡이 막 바뀌었으면 75 가 몇 초 안에 맞춥니다." if self.cfg.am_match_rate
                else "설정 › 오디오의 «Apple Music 샘플레이트 맞추기»를 켜면 75 가 곡마다 맞춥니다.",
                f"장치 {rate_k(rate)} · 곡 {rate_k(want)}" + (" (맞추는 중)" if self.cfg.am_match_rate else ""))
        else:
            add("rate", 2, "장치 레이트 = 곡 레이트", True, f"{rate_k(rate)}")
        # ③ 비트 깊이
        sbits = ((am.get("bits") or (sf or {}).get("bits") or self.song_bits(am)) if am else None)
        dbits = (phys or {}).get("bits")
        best = best_format(fmts or [], rate) if rate else None
        at = rate_k(rate) if rate else "?"
        if not phys:
            add("bits", 3, "장치 물리 비트 깊이 ≥ 곡 비트 깊이", None, "장치 물리 형식을 읽지 못했습니다")
        elif phys.get("float"):
            add("bits", 3, "장치 물리 비트 깊이 ≥ 곡 비트 깊이", None,
                f"장치 물리 형식이 {phys.get('label')} — 정수로 그대로 가는지 알 수 없습니다")
        elif best and dbits and best.get("bits", 0) > dbits and not (sbits and sbits <= dbits):   # 곡 비트를 알고 장치가 넉넉하면 아래 ✓
            add("bits", 3, "장치 물리 비트 깊이 ≥ 곡 비트 깊이", False if (sbits or 24) > dbits else None,
                f"장치가 {at} 에서 {dbits}bit 로 열려 있음(받을 수 있는 것은 {best['bits']}bit)",
                "75 가 Apple Music 레이트를 맞출 때 가장 깊은 정수 형식으로 맞춥니다.", f"장치가 {dbits}bit 로 열려 있음")
        elif sbits and dbits and sbits > dbits:
            add("bits", 3, "장치 물리 비트 깊이 ≥ 곡 비트 깊이", False, f"{sbits}bit 곡을 {dbits}bit 로 줄여 보냄",
                f"이 장치는 {at} 에서 {dbits}bit 만 받습니다.")
        elif sbits and dbits:
            add("bits", 3, "장치 물리 비트 깊이 ≥ 곡 비트 깊이", True, f"곡 {sbits}bit · 장치 {dbits}bit")
        elif dbits and dbits >= 24:
            add("bits", 3, "장치 물리 비트 깊이 ≥ 곡 비트 깊이", True,
                f"장치 {dbits}bit (곡 비트 깊이는 Music 이 알려 주지 않지만 Apple Music 은 24bit 까지)")
        else:
            add("bits", 3, "장치 물리 비트 깊이 ≥ 곡 비트 깊이", None,
                f"장치가 {at} 에서 {dbits or '?'}bit 만 받음 — 곡이 24bit 면 줄여 보냅니다(곡 비트 깊이를 Music 이 알려 주지 않음)")
        # ④ Music 앱 볼륨(앱 볼륨·음소거·곡의 음량 조절)
        v, mute, adj = (am or {}).get("volume"), (am or {}).get("mute"), (am or {}).get("adjust")
        if mute:
            add("volume", 4, "Music 앱 볼륨 100%", False, "Music 앱이 음소거", "Music 앱의 음소거를 풉니다.", "Music 앱 음소거")
        elif v is None:
            add("volume", 4, "Music 앱 볼륨 100%", None, "알 수 없음")
        elif v < 100:
            add("volume", 4, "Music 앱 볼륨 100%", False, f"{v}%", "Music 앱의 볼륨을 끝까지 올립니다(소리 크기는 DAC·앰프에서).",
                f"Music 앱 볼륨 {v}%")
        elif adj:
            add("volume", 4, "Music 앱 볼륨 100%", False, f"100% · 이 곡에 음량 조절 {adj:+d}%",
                "곡 정보 › 옵션의 «음량 조절»을 0 으로 둡니다.", f"이 곡의 음량 조절 {adj:+d}%")
        else:
            add("volume", 4, "Music 앱 볼륨 100%", True, "100%" + (" · 곡 음량 조절 없음" if adj == 0 else ""))
        # ⑤ 이퀄라이저
        eq = (am or {}).get("eq")
        add("eq", 5, "Music 이퀄라이저 꺼짐", None if eq is None else not eq,
            "알 수 없음" if eq is None else ("켜짐" if eq else "꺼짐"), "Music › 윈도우 › 이퀄라이저에서 끕니다.", "Music 이퀄라이저 켜짐")
        # ⑥ Music 재생 설정: 이 맥에서 읽히지 않는다(2026-12-16 확인 — defaults read com.apple.Music: «Domain does not exist»,
        #    설정 파일은 다른 프로그램에 열리지 않는다). 읽히지 않는 것은 검사하지 않는다.
        add("prefs", 6, PREFS_LABEL, None,
            ("알 수 없음 — 무손실·공간 음향 꺼짐은 Music 기록으로 확인, 음량 자동 조절·크로스페이드는 Music › 설정 › 재생에서 직접 확인"
             if sf and sf.get("lossless") and sf.get("spatial") is False else "알 수 없음 — Music › 설정 › 재생에서 직접 확인"),
            PREFS_FIX)
        # ⑦ 장치 볼륨
        sc = (vol or {}).get("scalars")
        if vol is None:
            add("devvol", 7, "장치 볼륨", None, "읽지 못했습니다")
        elif vol.get("mute"):
            add("devvol", 7, "장치 볼륨", False, "장치가 음소거", "시스템 설정 › 사운드에서 음소거를 풉니다.", "장치 음소거")
        elif not sc:
            add("devvol", 7, "장치 볼륨", True, "볼륨 조절이 없는 장치(고정)")
        elif min(sc) >= 0.999:
            add("devvol", 7, "장치 볼륨", True, "100%")
        else:
            add("devvol", 7, "장치 볼륨", None, f"{round(min(sc) * 100)}% — 이 볼륨을 장치(DAC)가 하는지 macOS 가 소리를 줄여 보내는지는 알 수 없음",
                "확실히 하려면 장치 볼륨을 100% 로 두고 소리 크기는 앰프에서 줄입니다(헤드폰이면 귀를 조심하세요).")
        # ⑧ 경고음
        if sysout is None or dev is None:
            add("alert", 8, "경고음은 다른 장치로", None, "읽지 못했습니다")
        elif sysout == dev:
            add("alert", 8, "경고음은 다른 장치로", "warn", "경고음도 이 장치로 나감 — 알림 소리가 섞일 수 있음",
                "시스템 설정 › 사운드 › «사운드 효과 재생 위치»를 다른 장치로 둡니다.")
        else:
            add("alert", 8, "경고음은 다른 장치로", True, f"경고음은 {self._label(ca.describe(sysout))}")
        # ⑨ 같은 장치로 소리를 내는 다른 프로그램
        if senders is None:
            add("others", 9, "그 장치로 소리를 내는 다른 프로그램 없음", None, "읽지 못했습니다(macOS 14 이상에서만 읽힘)")
        else:
            mine = set(self.self_pids() or ())
            names = self.names_of([p for p in senders if p not in mine]) if senders else {}
            others = sorted({n or str(p) for p, n in names.items() if n != "Music"})
            if others:
                add("others", 9, "그 장치로 소리를 내는 다른 프로그램 없음", False, f"{', '.join(others)}도 소리를 냄 — 섞임",
                    "그 프로그램의 소리를 끄거나 출력을 다른 장치로 둡니다.", f"{', '.join(others)}도 이 장치로 소리를 냄")
            else:
                add("others", 9, "그 장치로 소리를 내는 다른 프로그램 없음", True, "없음")
        # ⑩ 무손실(0.3.1 에서 고침). 앱의 kind·bit rate 는 보관함에 적힌 값이다 — Apple Music 구독·클라우드 곡은 Music 설정이
        #    «무손실»이어도 «Apple Music AAC 오디오 파일 · 256»으로 적혀 있다(2026-12-17 실측).
        #    실제 스트림 형식은 Music 화면의 «무손실» 표시에만 나온다. 그래서 ✓/✗ 는 내려받은 파일을 afinfo 로 읽은 실제 코덱으로만
        #    내고, 파일이 없으면 «알 수 없음»으로 두고 정황(앱이 알린 레이트가 44.1k 가 아님)만 덧붙인다.
        sfile = self.song_file(am) if am else None
        kbps = (am or {}).get("kbps")
        tag = " · ".join(x for x in ((am or {}).get("kind") or "", f"{kbps}kbps" if kbps else "") if x)
        # 0.3.1 셋째: Music 이 시스템 기록에 남긴 실제 형식(app/amformat.py)이 있으면 그것이 먼저다(✓·✗ 확정).
        fixfmt = ("Music › 설정 › 재생 › 오디오 음질에서 무손실 오디오를 켜고 «무손실» 또는 «고해상도 무손실»을 고릅니다. "
                  "보관함 파일이면 무손실 파일(ALAC·AIFF·WAV)로 바꿉니다.")
        if not am:
            add("lossless", 10, "곡이 무손실", None, "재생 중인 곡 없음")
        elif sf and sf.get("spatial"):
            add("lossless", 10, "곡이 무손실", False, f"공간 음향으로 렌더 중({sf['text']}, Music 기록 {sf.get('clock') or '?'})",
                "Music › 설정 › 재생 › Dolby Atmos 를 «끔»으로 둡니다.", "공간 음향으로 렌더 중")
        elif sf and sf.get("lossless") is True:
            add("lossless", 10, "곡이 무손실", True, f"{sf['text']} (Music 기록에서 읽음 · {sf.get('clock') or '?'})")
        elif sf and sf.get("lossless") is False:
            what = " ".join(x for x in (sf.get("codec") or "손실 압축", f"{sf['kbps']}kbps" if sf.get("kbps") else "") if x)
            add("lossless", 10, "곡이 무손실", False, f"{what} 로 나오는 중 (Music 기록에서 읽음 · {sf.get('clock') or '?'})", fixfmt,
                f"{what} 로 나오는 중")
        elif sfile and sfile.get("lossless"):
            add("lossless", 10, "곡이 무손실", True, f"보관함 파일이 {sfile['codec']}(무손실)")
        elif sfile:
            add("lossless", 10, "곡이 무손실", False, f"보관함 파일이 손실 압축({sfile['codec']}" + (f" · {kbps}kbps)" if kbps else ")"),
                "무손실 파일(ALAC·AIFF·WAV)로 바꿉니다. 내려받은 Apple Music 곡이면 내려받기를 지우고 Music › 설정 › 재생 › "
                "오디오 음질의 «내려받기»를 무손실로 둔 뒤 다시 받습니다.", f"손실 압축 파일({sfile['codec']})")
        else:
            hint = f"무손실 스트림 정황: {rate_k(want)} 로 읽힘" if want and want != 44100 else ""
            add("lossless", 10, "곡이 무손실", None,
                "알 수 없음 — " + (f"보관함 표기는 {tag}이지만 " if tag else "") + "실제 스트림은 Music 설정을 따릅니다. "
                "Music 화면의 «무손실» 표시로 확인" + (f" · {hint}" if hint else ""),
                "Music › 설정 › 재생 › 오디오 음질(스트리밍)이 «무손실» 또는 «고해상도 무손실»이면 무손실로 흐릅니다. 재생 중 Music 화면의 "
                "«무손실»·«고해상도 무손실» 표시가 실제 형식입니다. 앱이 곡에 알려 주는 종류·비트레이트(AppleScript)는 보관함에 적힌 값이라 "
                "75 는 이것으로 손실 압축이라고 판정하지 않습니다.")
        out = self._sum(items, am, sf)
        out["device"] = {"rate": rate, "bits": dbits, "physical": (phys or {}).get("label"), "rates": rates or []}
        out["song_bits"] = sbits
        out["song_file"] = sfile
        out["stream"] = ({k: sf.get(k) for k in ("lossless", "codec", "bits", "rate", "channels", "spatial", "kbps", "tier",
                                                 "clock", "text")} if sf else None)
        return out

    @staticmethod
    def _sum(items: list[dict], am: dict | None, sf: dict | None = None) -> dict:
        bad = [i for i in items if i["ok"] is False]
        unknown = [i for i in items if i["ok"] is None]
        if not am:
            kind, line = "idle", "Apple Music · 재생 중인 곡 없음"
        elif bad:
            kind, line = "warn", f"비트 퍼펙트 아님 · {bad[0]['short']}"
        else:
            kind = "ok"
            line = ("비트 퍼펙트 조건 충족(공유 모드)" + (f" · {sf['text']}" if sf and sf.get("lossless") else "")
                    + (f" · 확인 못 한 항목 {len(unknown)}개" if unknown else ""))
        return {"kind": kind, "line": line, "reasons": [i["short"] for i in bad], "items": items,
                "unknown": len(unknown), "warn": [i["value"] for i in items if i["ok"] == "warn"]}

    def status(self) -> dict:
        """신호 경로 팝오버·설정 화면에 보일 레이트 맞추기 상태."""
        return {"source": self.source, "why": self.s["why"], "last": self.s["last"], "history": list(self.history)[:10],
                "holding": bool(self.sw["on"])}
