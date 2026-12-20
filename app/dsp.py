"""소리 처리(4단계, 0.3.0): 헤드룸 · 파라메트릭 EQ · 크로스피드 · 디더.

계산은 엔진이 한다(engine/README.md «소리 처리»: dsp_get · dsp_set · dsp_response). 이 모듈이 하는 일:
- 체인(설정)을 검사하고 화면 범위로 다듬는다. 화면 범위는 엔진 범위보다 좁다:
  주파수 20~20000Hz, 게인 ±24dB(0.1 단위), Q 0.1~10, 헤드룸 0~−12dB(0.5 단위), 대역 MAX_BANDS 개까지.
- 출력 장치마다 따로 둔다(M1975_HOME/data/dsp.json, 장치 uid 가 열쇠): 큰 스위치·지금 체인·마지막 프리셋·이름 붙인 프리셋.
  출력 장치를 바꾸면 그 장치의 마지막 상태가 따라오고, 그 장치에 적어 둔 것이 없으면 꺼짐이다.
- 엔진에 보낼 체인을 만든다. 큰 스위치가 꺼져 있거나 «처리 끄고 듣기»(A/B) 중이면 빈 체인 = 처리기 없음 = 비트 퍼펙트.
  블록 설정은 그대로 남겨 둔다.
- 엔진이 새로 뜨면(engine_pid·engine_started_at 이 바뀌면) 지금 체인을 다시 보낸다(sync). 엔진이 이미 같은 체인을 갖고
  있으면(서버만 다시 켠 때) 보내지 않는다 — dsp_set 은 처리기를 바꿔 끼워 딸깍 소리가 날 수 있다.
- 가져오기: 이 앱이 내보낸 JSON, 체인 JSON 하나, 그리고 널리 쓰이는 «Filter 1: ON PK Fc 1000 Hz Gain -3.0 dB Q 1.41» 꼴 텍스트
  (Preamp 줄은 헤드룸으로). 읽지 못한 줄은 건너뛰고 몇 줄인지 알린다. 보정 데이터는 들어 있지 않다(빈 상태로 시작).
Apple Music 길(Music 앱 → macOS 기본 출력)에는 이 처리가 걸리지 않는다 — 엔진을 지나지 않는다.
"""
from __future__ import annotations

import copy
import json
import logging
import math
import os
import re
import threading
import time
from pathlib import Path
from typing import Callable

from .engine import Engine, EngineDown, EngineError

log = logging.getLogger("1975.dsp")

TYPES = ("peak", "low_shelf", "high_shelf", "high_pass", "low_pass", "notch")
TYPE_KO = {"peak": "피크", "low_shelf": "로 셸프", "high_shelf": "하이 셸프", "high_pass": "하이 패스", "low_pass": "로 패스",
           "notch": "노치"}
GAIN_TYPES = ("peak", "low_shelf", "high_shelf")       # 게인을 쓰는 종류(나머지는 게인이 없다)
# 엔진의 크로스피드 프리셋(engine/README.md, libbs2b 의 값). 이름은 우리말로.
CROSSFEED = {"default": {"name": "기본", "cutoff_hz": 700, "feed_db": 4.5},
             "chu_moy": {"name": "Chu Moy", "cutoff_hz": 700, "feed_db": 6.0},
             "jan_meier": {"name": "Jan Meier", "cutoff_hz": 650, "feed_db": 9.5}}
LIMITS = {"freq": (20.0, 20000.0), "gain": (-24.0, 24.0), "q": (0.1, 10.0), "headroom": (-12.0, 0.0),
          "cutoff": (300, 2000), "feed": (1.0, 15.0), "bands": 20, "name": 40, "presets": 50}
MAX_BANDS = LIMITS["bands"]
DEFAULT_Q = 0.71


class Bad(ValueError):
    """값이 틀렸다. 메시지는 화면에 그대로 나간다."""


def default_chain() -> dict:
    return {"eq": {"enabled": True, "bands": []},
            "crossfeed": {"enabled": False, "preset": "default", "cutoff_hz": 700, "feed_db": 4.5},
            "headroom": {"enabled": True, "db": 0.0},
            "dither": True}


# ---------------------------------------------------------------- 검사

def _num(v, what: str) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise Bad(f"{what}: 숫자가 아닙니다")
    return float(v)


def _range(v, lo: float, hi: float, what: str, unit: str = "") -> float:
    x = _num(v, what)
    if x < lo - 1e-9 or x > hi + 1e-9:
        raise Bad(f"{what}: {_fmt(lo)}~{_fmt(hi)}{unit} 사이여야 합니다(받은 값 {_fmt(x)})")
    return min(hi, max(lo, x))


def _fmt(x: float) -> str:
    return f"{x:g}".replace("-", "−")


def _bool(v, what: str, default: bool) -> bool:
    if v is None:
        return default
    if not isinstance(v, bool):
        raise Bad(f"{what}: 켬/끔(true·false)이어야 합니다")
    return v


def _keys(obj, allowed: tuple, what: str) -> dict:
    if not isinstance(obj, dict):
        raise Bad(f"{what}: 꼴이 맞지 않습니다")
    extra = [k for k in obj if k not in allowed]
    if extra:
        raise Bad(f"{what}: 모르는 항목 {', '.join(map(str, extra[:3]))}")
    return obj


def band(obj, i: int = 0) -> dict:
    what = f"EQ {i + 1}번 대역"
    b = _keys(obj, ("type", "freq_hz", "gain_db", "q", "enabled"), what)
    t = b.get("type", "peak")
    if t not in TYPES:
        raise Bad(f"{what}: 종류는 {', '.join(TYPE_KO[x] for x in TYPES)} 가운데 하나입니다")
    f = round(_range(b.get("freq_hz"), *LIMITS["freq"], f"{what} 주파수", "Hz"), 1)
    g = round(_range(b.get("gain_db", 0.0), *LIMITS["gain"], f"{what} 게인", "dB"), 1) if t in GAIN_TYPES else 0.0
    q = round(_range(b.get("q", DEFAULT_Q), *LIMITS["q"], f"{what} Q"), 2)
    return {"type": t, "freq_hz": f, "gain_db": g, "q": q, "enabled": _bool(b.get("enabled"), f"{what} 켬", True)}


def normalize(obj) -> dict:
    """화면·가져오기에서 온 체인을 검사해 늘 같은 꼴로. 틀리면 Bad(한국어 문장). 빠진 블록은 기본값(꺼짐)."""
    c = _keys(obj, ("eq", "crossfeed", "headroom", "dither"), "소리 처리 설정")
    out = default_chain()
    if "eq" in c:
        eq = _keys(c["eq"], ("enabled", "bands"), "파라메트릭 EQ")
        bands = eq.get("bands", [])
        if not isinstance(bands, list):
            raise Bad("파라메트릭 EQ: 대역 목록이 아닙니다")
        if len(bands) > MAX_BANDS:
            raise Bad(f"파라메트릭 EQ: 대역은 {MAX_BANDS}개까지입니다(받은 수 {len(bands)})")
        out["eq"] = {"enabled": _bool(eq.get("enabled"), "파라메트릭 EQ 켬", True), "bands": [band(b, i) for i, b in enumerate(bands)]}
    if "crossfeed" in c:
        cf = _keys(c["crossfeed"], ("enabled", "preset", "cutoff_hz", "feed_db"), "크로스피드")
        p = cf.get("preset", "default")
        if p not in (*CROSSFEED, "custom"):
            raise Bad("크로스피드: 프리셋은 기본·Chu Moy·Jan Meier·직접 값 가운데 하나입니다")
        if p == "custom":
            cut = int(round(_range(cf.get("cutoff_hz", 700), *LIMITS["cutoff"], "크로스피드 차단 주파수", "Hz")))
            feed = round(_range(cf.get("feed_db", 4.5), *LIMITS["feed"], "크로스피드 섞는 양", "dB"), 1)
        else:
            cut, feed = CROSSFEED[p]["cutoff_hz"], CROSSFEED[p]["feed_db"]
        out["crossfeed"] = {"enabled": _bool(cf.get("enabled"), "크로스피드 켬", False), "preset": p, "cutoff_hz": cut, "feed_db": feed}
    if "headroom" in c:
        h = _keys(c["headroom"], ("enabled", "db"), "헤드룸")
        db = _range(h.get("db", 0.0), *LIMITS["headroom"], "헤드룸", "dB")
        out["headroom"] = {"enabled": _bool(h.get("enabled"), "헤드룸 켬", True), "db": round(db * 2) / 2 or 0.0}
    out["dither"] = _bool(c.get("dither"), "디더", True)
    return out


def lenient(obj) -> dict:
    """엔진이 돌려준 설정처럼 범위를 다 지키는지 모르는 것을 요약용으로 읽는다(틀린 칸은 버린다)."""
    try:
        return normalize(obj)
    except Bad:
        pass
    out = default_chain()
    if not isinstance(obj, dict):
        return out
    eq = obj.get("eq") if isinstance(obj.get("eq"), dict) else {}
    bands = []
    for b in eq.get("bands") or []:
        if isinstance(b, dict):
            bands.append({"type": b.get("type", "peak"), "freq_hz": b.get("freq_hz", 1000), "gain_db": b.get("gain_db", 0),
                          "q": b.get("q", DEFAULT_Q), "enabled": b.get("enabled", True) is not False})
    out["eq"] = {"enabled": eq.get("enabled") is not False and bool(eq), "bands": bands}
    cf = obj.get("crossfeed") if isinstance(obj.get("crossfeed"), dict) else {}
    out["crossfeed"].update({"enabled": cf.get("enabled") is True, "preset": cf.get("preset", "default")})
    h = obj.get("headroom") if isinstance(obj.get("headroom"), dict) else {}
    out["headroom"] = {"enabled": h.get("enabled") is not False and bool(h), "db": h.get("db", 0) if isinstance(h.get("db"), (int, float)) else 0}
    out["dither"] = obj.get("dither") is not False
    return out


# ---------------------------------------------------------------- 엔진 쪽 꼴·요약

def to_engine(chain: dict) -> dict:
    """엔진 dsp_set 에 보낼 체인(engine/README.md «설정 JSON»). 꺼진 대역도 enabled:false 로 함께 보낸다."""
    c = chain
    cf = {"enabled": c["crossfeed"]["enabled"], "preset": c["crossfeed"]["preset"]}
    if cf["preset"] == "custom":
        cf |= {"cutoff_hz": c["crossfeed"]["cutoff_hz"], "feed_db": c["crossfeed"]["feed_db"]}
    return {"eq": {"enabled": c["eq"]["enabled"],
                   "bands": [{"type": b["type"], "freq_hz": b["freq_hz"], "gain_db": b["gain_db"], "q": b["q"],
                              "enabled": b["enabled"]} for b in c["eq"]["bands"]]},
            "crossfeed": cf,
            "headroom": {"enabled": c["headroom"]["enabled"], "db": c["headroom"]["db"]},
            "dither": c["dither"]}


OFF = {}      # 엔진에 보내는 빈 체인: 빠진 항목은 모두 꺼짐 = 처리기 없음(비트 퍼펙트)


def active_bands(chain: dict) -> list[dict]:
    eq = chain.get("eq") or {}
    return [b for b in eq.get("bands") or [] if b.get("enabled", True)] if eq.get("enabled") else []


def active_parts(chain: dict) -> list[str]:
    """켜져서 실제로 소리를 바꾸는 블록(체인 차례). 비면 처리기가 없다."""
    parts = []
    n = len(active_bands(chain))
    if n:
        parts.append(f"EQ {n}대역")
    cf = chain.get("crossfeed") or {}
    if cf.get("enabled"):
        p = cf.get("preset")
        parts.append(f"크로스피드 {CROSSFEED[p]['name']}" if p in CROSSFEED
                     else f"크로스피드 {_fmt(cf.get('cutoff_hz', 0))}Hz·{_fmt(cf.get('feed_db', 0))}dB")
    h = chain.get("headroom") or {}
    if h.get("enabled") and (h.get("db") or 0) < 0:
        parts.append(f"헤드룸 {_fmt(h['db'])}dB")
    return parts


def summary(chain: dict) -> str:
    """«EQ 5대역, 헤드룸 −3dB» — 재생 막대·결과 줄에 쓴다. 비면 빈 글."""
    return ", ".join(active_parts(chain))


def effect_key(chain: dict) -> tuple:
    """소리를 실제로 바꾸는 것만 모은 열쇠: 엔진이 가진 체인과 우리가 바라는 체인이 같은지 견준다(꺼진 블록의 남은 값은 보지 않는다)."""
    try:
        return _effect_key(lenient(chain))
    except (TypeError, ValueError):
        return ("?", id(chain))


def _effect_key(c: dict) -> tuple:
    bands = tuple((b.get("type"), round(float(b.get("freq_hz") or 0), 1),
                   round(float(b.get("gain_db") or 0), 1) if b.get("type") in GAIN_TYPES else 0.0, round(float(b.get("q") or 0), 2))
                  for b in active_bands(c))
    cf = c.get("crossfeed") or {}
    cfk = None
    if cf.get("enabled"):
        cfk = (cf.get("preset"),) if cf.get("preset") in CROSSFEED else ("custom", round(float(cf.get("cutoff_hz") or 0)),
                                                                          round(float(cf.get("feed_db") or 0), 1))
    h = c.get("headroom") or {}
    hk = round(float(h.get("db") or 0), 2) if h.get("enabled") and (h.get("db") or 0) < 0 else 0.0
    anything = bool(bands or cfk or hk)
    return (bands, cfk, hk, bool(c.get("dither", True)) if anything else None)


def suggest_headroom(max_eq_gain_db) -> tuple[float, str | None]:
    """자동 제안: EQ 최대 이득만큼 줄이되 화면 단위(0.5dB)로 내림. 12dB 를 넘으면 −12dB 와 알림."""
    try:
        g = float(max_eq_gain_db)
    except (TypeError, ValueError):
        return 0.0, None
    if g <= 0.001:
        return 0.0, None
    db = -math.ceil(round(g, 2) / 0.5) * 0.5
    if db < LIMITS["headroom"][0]:
        return LIMITS["headroom"][0], f"EQ 최대 이득이 {g:.1f}dB 라 −12dB 로도 모자랍니다 — 올린 대역을 줄여 주세요"
    return db, None


# ---------------------------------------------------------------- 가져오기 (텍스트)

_FILTER = re.compile(
    r"^filter\s*\d*\s*:\s*(on|off)\s+([a-z]+)(?:\s+(\d+)\s*db)?\s+fc\s+([0-9.]+)\s*(k?hz)"
    r"(?:\s+gain\s+([-+]?[0-9.]+)\s*db)?(?:\s+(?:q\s+([0-9.]+)|bw\s+oct\s+([0-9.]+)))?\s*$", re.I)
_PREAMP = re.compile(r"^preamp\s*:\s*([-+]?[0-9.]+)\s*db\s*$", re.I)
_KIND = {"pk": "peak", "peq": "peak", "ls": "low_shelf", "lsc": "low_shelf", "hs": "high_shelf", "hsc": "high_shelf",
         "hp": "high_pass", "hpq": "high_pass", "lp": "low_pass", "lpq": "low_pass", "no": "notch"}


def parse_text(text: str) -> dict:
    """«Filter 1: ON PK Fc 1000 Hz Gain -3.0 dB Q 1.41» 꼴(한 줄에 필터 하나) + «Preamp: -6 dB».
    돌려줌: {chain, read(읽은 필터 수), skipped(읽지 못한 줄 수), skipped_lines(앞의 몇 줄), notes}"""
    chain = default_chain()
    bands, skipped, notes = [], [], []
    no_q = False
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line or line.startswith(("#", ";", "//")):
            continue
        if m := _PREAMP.match(line):
            pre = float(m.group(1))
            if pre > 0:
                notes.append(f"Preamp {_fmt(pre)}dB 는 올리는 값이라 헤드룸으로 쓰지 않았습니다")
            else:
                db = math.floor(pre * 2) / 2            # 0.5dB 단위로, 더 줄이는 쪽으로
                if db < LIMITS["headroom"][0]:
                    notes.append(f"Preamp {_fmt(pre)}dB 는 헤드룸 범위(−12dB)를 넘어 −12dB 로 두었습니다")
                    db = LIMITS["headroom"][0]
                chain["headroom"] = {"enabled": True, "db": db or 0.0}
            continue
        m = _FILTER.match(line)
        kind = _KIND.get((m.group(2) or "").lower()) if m else None
        if not m or not kind or m.group(3):          # 모르는 종류(BP·AP 등)·기울기 꼴(LS 6dB 등)
            skipped.append(line)
            continue
        f = float(m.group(4)) * (1000 if m.group(5).lower() == "khz" else 1)
        g = float(m.group(6)) if m.group(6) else 0.0
        if m.group(7):
            q = float(m.group(7))
        elif m.group(8):
            n = 2 ** float(m.group(8))
            q = math.sqrt(n) / (n - 1) if n > 1 else 0.0
        else:
            q, no_q = (DEFAULT_Q, True)
        if len(bands) >= MAX_BANDS:
            skipped.append(line)
            continue
        try:
            bands.append(band({"type": kind, "freq_hz": f, "gain_db": g, "q": round(q, 2), "enabled": m.group(1).lower() == "on"},
                              len(bands)))
        except Bad:
            skipped.append(line)              # 범위 밖(주파수 20~20k·게인 ±24·Q 0.1~10)
    if no_q:
        notes.append(f"Q 가 없는 필터는 Q {DEFAULT_Q} 로 읽었습니다")
    chain["eq"] = {"enabled": True, "bands": bands}
    return {"chain": chain, "read": len(bands), "skipped": len(skipped), "skipped_lines": skipped[:5], "notes": notes}


# ---------------------------------------------------------------- 저장·장치마다·엔진

def _name(v) -> str:
    if not isinstance(v, str):
        raise Bad("프리셋 이름이 없습니다")
    n = " ".join(v.split())
    if not n:
        raise Bad("프리셋 이름을 넣어 주세요")
    if len(n) > LIMITS["name"] or any(ord(ch) < 32 for ch in n):
        raise Bad(f"프리셋 이름은 {LIMITS['name']}자까지입니다")
    return n


class DSP:
    def __init__(self, engine: Engine, path: Path, device: Callable[[], str], device_name: Callable[[], str] = lambda: ""):
        self.engine = engine
        self.path = path
        self.device = device                    # 지금 출력 장치 uid(설정 › 오디오)
        self.device_name = device_name
        self.lock = threading.RLock()
        self.bypass = False                     # «처리 끄고 듣기»(A/B) — 저장하지 않는다
        self.error: str | None = None           # 엔진이 체인을 받지 않았으면 그 까닭
        self.last: dict | None = None           # 엔진이 마지막으로 돌려준 dsp(dsp_get·dsp_set 의 dsp)
        self._applied_on: tuple | None = None   # 체인을 맞춘 엔진(pid, 시작 시각)
        self._fail_at = 0.0
        self.data = self._load()

    # ---- 파일
    def _load(self) -> dict:
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(d, dict) and isinstance(d.get("devices"), dict):
                for uid, s in list(d["devices"].items()):
                    try:
                        d["devices"][uid] = self._clean_state(s)
                    except (Bad, TypeError, KeyError, AttributeError):
                        log.warning("소리 처리 파일의 장치 %s 칸을 읽지 못해 꺼짐으로 둡니다", uid)
                        d["devices"].pop(uid)
                return d
        except FileNotFoundError:
            pass
        except (OSError, ValueError):
            log.exception("소리 처리 파일(%s)을 읽지 못해 꺼짐으로 시작합니다", self.path)
            try:
                self.path.replace(self.path.with_name(f"dsp.broken-{time.strftime('%Y%m%d-%H%M%S')}.json"))
            except OSError:
                pass
        return {"version": 1, "devices": {}}

    @staticmethod
    def _clean_state(s: dict) -> dict:
        presets = {}
        for k, v in (s.get("presets") or {}).items():
            try:
                presets[_name(k)] = normalize(v)
            except Bad:
                continue
        chain = normalize(s.get("chain") or {})
        preset = s.get("preset") if s.get("preset") in presets else None
        return {"name": str(s.get("name") or ""), "on": s.get("on") is True, "chain": chain, "preset": preset, "presets": presets}

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, self.path)

    # ---- 지금 장치의 상태
    def uid(self) -> str:
        return (self.device() or "").strip()

    def state(self, create: bool = False) -> dict:
        """지금 출력 장치의 상태. 적어 둔 것이 없으면 꺼짐(기본 체인)."""
        uid = self.uid()
        s = self.data["devices"].get(uid)
        if s is None:
            s = {"name": "", "on": False, "chain": default_chain(), "preset": None, "presets": {}}
            if create and uid:
                self.data["devices"][uid] = s
        return s

    def _writable(self) -> dict:
        if not self.uid():
            raise Bad("출력 장치를 고르지 않았습니다. 설정 › 오디오에서 먼저 골라 주세요")
        s = self.state(create=True)
        s["name"] = self.device_name() or s.get("name") or ""
        return s

    def effective(self) -> dict:
        """엔진에 보낼 체인: 꺼짐·A/B 면 빈 체인."""
        s = self.state()
        if not s["on"] or self.bypass or not self.uid():
            return OFF
        return to_engine(s["chain"])

    def on(self) -> bool:
        """처리가 실제로 걸려 있어야 하나(큰 스위치 켬 + 바꾸는 블록이 있음 + A/B 아님)."""
        s = self.state()
        return bool(self.uid() and s["on"] and not self.bypass and active_parts(s["chain"]))

    # ---- 엔진
    def apply(self, why: str = "", force: bool = False) -> str | None:
        """지금 체인을 엔진에 보낸다. 엔진에 닿지 않으면 알림 문장을 돌려준다(엔진이 다시 뜨면 sync 가 보낸다).
        엔진이 이미 같은 처리를 갖고 있으면 보내지 않는다(dsp_set 마다 처리기를 바꿔 끼워 딸깍 소리가 날 수 있다 —
        큰 스위치가 꺼진 채 값을 고치거나 꺼진 블록을 고칠 때). force: 같아도 보낸다(클립 수 지우기·장치 바꿈)."""
        with self.lock:
            want = self.effective()
            info = self.engine.info or {}
            have = (self.last or {}).get("settings")
            if (not force and isinstance(have, dict) and self._applied_on
                    and self._applied_on == (info.get("engine_pid"), info.get("engine_started_at"))
                    and effect_key(have) == effect_key(want)):
                return None
            try:
                r = self.engine.call("dsp_set", timeout=5.0, dsp=want)
            except EngineDown:
                self._applied_on = None
                return "재생 엔진에 닿지 않아 아직 적용하지 못했습니다 — 엔진이 다시 뜨면 적용합니다"
            except EngineError as e:
                self.error = f"재생 엔진이 소리 처리 설정을 받지 않았습니다: {e}"
                log.warning("%s", self.error)
                raise Bad(self.error) from None
            self.error = None
            self.last = r.get("dsp") if isinstance(r.get("dsp"), dict) else self.last
            info = self.engine.info
            self._applied_on = (info.get("engine_pid"), info.get("engine_started_at")) if info else None
            log.info("소리 처리 → 엔진%s: %s", f"({why})" if why else "", summary(lenient(want)) or "없음(비트 퍼펙트)")
            return None

    def sync(self, st: dict) -> None:
        """감시가 엔진 상태를 읽을 때마다: 엔진이 새로 떴으면(pid·시작 시각이 바뀜) 지금 체인을 다시 보낸다.
        엔진이 이미 같은 처리를 갖고 있으면(서버만 다시 켰을 때) 보내지 않는다."""
        eid = (st.get("engine_pid"), st.get("engine_started_at"))
        if not eid[0] or eid == self._applied_on:
            return
        with self.lock:
            if eid == self._applied_on or time.monotonic() - self._fail_at < 10:
                return
            have = (st.get("dsp_detail") or {}).get("settings")
            self.last = st.get("dsp_detail") if isinstance(st.get("dsp_detail"), dict) else self.last
            want = self.effective()
            if isinstance(have, dict) and effect_key(have) == effect_key(want):
                self._applied_on = eid
                return
            try:
                self.apply("재생 엔진이 새로 떠서 다시 보냄")
            except Bad:
                self._fail_at = time.monotonic()
                return
            if self._applied_on is None or self._applied_on[0] != eid[0]:
                self._applied_on = eid

    def engine_dsp(self) -> dict | None:
        try:
            r = self.engine.call("dsp_get", timeout=3.0)
        except EngineError:
            return self.last
        self.last = r.get("dsp") if isinstance(r.get("dsp"), dict) else self.last
        return self.last

    def response(self, chain: dict | None, points: int = 160) -> dict:
        """주파수 응답(그래프): 고치는 중인 체인(적용하지 않고 미리 보기). 블록이 꺼져 있어도 그 블록의 모양을 보이려고
        EQ·헤드룸은 켠 것으로 보낸다(대역마다의 켬/끔은 그대로)."""
        c = normalize(chain) if chain is not None else self.state()["chain"]
        preview = copy.deepcopy(c)
        preview["eq"]["enabled"] = True
        preview["headroom"]["enabled"] = True
        preview["crossfeed"]["enabled"] = False
        r = self.engine.call("dsp_response", timeout=5.0, points=max(20, min(400, int(points))), dsp=to_engine(preview))
        resp = r.get("response") or {}
        sug, note = suggest_headroom(resp.get("max_eq_gain_db"))
        return {"freqs": resp.get("freqs") or [], "db": resp.get("db") or [], "eq_db": resp.get("eq_db") or [],
                "headroom_db": resp.get("headroom_db"), "sample_rate": resp.get("sample_rate"),
                "max_eq_gain_db": resp.get("max_eq_gain_db"), "suggested_headroom_db": sug, "suggest_note": note,
                "notes": resp.get("notes") or []}

    # ---- 바꾸기
    def set(self, on: bool | None = None, chain: dict | None = None) -> str | None:
        with self.lock:
            s = self._writable()
            if chain is not None:
                s["chain"] = normalize(chain)
            if on is not None:
                if not isinstance(on, bool):
                    raise Bad("소리 처리 켜기: 켬/끔(true·false)이어야 합니다")
                s["on"] = on
            self._save()
            return self.apply("설정을 바꿈")

    def set_bypass(self, on: bool) -> str | None:
        with self.lock:
            self.bypass = bool(on)
            return self.apply("처리 끄고 듣기" if on else "처리 다시 켬")

    def clear_clips(self) -> str | None:
        """클립 수를 0으로: 엔진에는 따로 지우는 명령이 없어 같은 체인을 다시 보낸다(dsp_set 이 클립 수를 0으로 둔다)."""
        return self.apply("클립 수 지우기", force=True)

    def device_changed(self) -> str | None:
        """출력 장치를 바꿨다: 그 장치의 마지막 상태(없으면 꺼짐)를 엔진에 보낸다. A/B 는 풀린다."""
        with self.lock:
            self.bypass = False
            return self.apply("출력 장치를 바꿈", force=True)

    def preset(self, action: str, name=None, new_name=None) -> str | None:
        """save(지금 체인을 그 이름으로) · load · delete · duplicate(new_name 이 없으면 «이름 사본»)."""
        with self.lock:
            s = self._writable()
            n = _name(name)
            if action == "save":
                if n not in s["presets"] and len(s["presets"]) >= LIMITS["presets"]:
                    raise Bad(f"프리셋은 장치마다 {LIMITS['presets']}개까지입니다")
                s["presets"][n] = copy.deepcopy(s["chain"])
                s["preset"] = n
                self._save()
                return None
            if n not in s["presets"]:
                raise Bad(f"«{n}» 프리셋이 없습니다")
            if action == "load":
                s["chain"] = copy.deepcopy(s["presets"][n])
                s["preset"] = n
                self._save()
                return self.apply(f"프리셋 «{n}»")
            if action == "delete":
                del s["presets"][n]
                if s["preset"] == n:
                    s["preset"] = None
                self._save()
                return None
            if action == "duplicate":
                if len(s["presets"]) >= LIMITS["presets"]:
                    raise Bad(f"프리셋은 장치마다 {LIMITS['presets']}개까지입니다")
                nn = self._unique(s, _name(new_name) if new_name else f"{n} 사본")
                s["presets"][nn] = copy.deepcopy(s["presets"][n])
                self._save()
                return None
            raise Bad("모르는 프리셋 명령입니다")

    @staticmethod
    def _unique(s: dict, n: str) -> str:
        if n not in s["presets"]:
            return n
        for i in range(2, 1000):
            c = f"{n} {i}"[:LIMITS["name"]]
            if c not in s["presets"]:
                return c
        raise Bad("같은 이름의 프리셋이 너무 많습니다")

    def export(self) -> dict:
        s = self.state()
        return {"format": "75-dsp", "version": 1, "exported_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
                "device": {"name": s.get("name") or self.device_name() or ""},
                "current": {"preset": s["preset"], "chain": s["chain"]}, "presets": s["presets"]}

    def import_any(self, text: str, name: str | None = None) -> dict:
        """JSON(이 앱의 내보내기 또는 체인 하나) 또는 «Filter …» 텍스트. 지금 체인을 바꾸고(큰 스위치는 그대로),
        name 이 있으면 그 이름의 프리셋으로도 둔다. 내보내기 JSON 의 프리셋은 더한다(이름이 겹치면 «이름 2»)."""
        if not isinstance(text, str) or not text.strip():
            raise Bad("가져올 내용이 비어 있습니다")
        if len(text) > 200_000:
            raise Bad("가져올 내용이 너무 큽니다(200KB 까지)")
        with self.lock:
            s = self._writable()
            out = {"read": 0, "skipped": 0, "skipped_lines": [], "notes": [], "presets_added": []}
            body = text.strip()
            if body.startswith("{"):
                try:
                    d = json.loads(body)
                except ValueError:
                    raise Bad("JSON 을 읽지 못했습니다") from None
                if isinstance(d, dict) and d.get("format") == "75-dsp":
                    for k, v in (d.get("presets") or {}).items():
                        try:
                            nn = self._unique(s, _name(k))
                            s["presets"][nn] = normalize(v)
                            out["presets_added"].append(nn)
                        except Bad:
                            out["skipped"] += 1
                    cur = (d.get("current") or {}).get("chain")
                    chain = normalize(cur) if isinstance(cur, dict) else s["chain"]
                else:
                    chain = normalize(d)
                out["read"] = len(chain["eq"]["bands"])
            else:
                p = parse_text(body)
                if not p["read"] and p["chain"]["headroom"]["db"] == 0:
                    raise Bad(f"읽을 수 있는 필터가 없습니다(읽지 못한 줄 {p['skipped']}개)")
                chain = p["chain"]
                out.update({k: p[k] for k in ("read", "skipped", "skipped_lines", "notes")})
            s["chain"] = chain
            s["preset"] = None
            if name:
                n = self._unique(s, _name(name))
                s["presets"][n] = copy.deepcopy(chain)
                s["preset"] = n
                out["preset"] = n
            self._save()
            out["note"] = self.apply("가져오기")
            return out

    # ---- 화면
    def result(self) -> dict:
        """스위치 옆 한 줄: «꺼짐 — 비트 퍼펙트» / «켜짐 — 비트 퍼펙트 아님(파라메트릭 EQ 5대역, 헤드룸 −3dB)»."""
        s = self.state()
        if not self.uid():
            return {"text": "출력 장치를 고르지 않았습니다", "kind": "idle", "bit_perfect": None}
        if not s["on"]:
            return {"text": "꺼짐 — 비트 퍼펙트", "kind": "ok", "bit_perfect": True}
        if self.bypass:
            return {"text": "처리 끄고 듣는 중 — 비트 퍼펙트", "kind": "ok", "bit_perfect": True}
        parts = active_parts(s["chain"])
        if not parts:
            return {"text": "켜짐 — 바꾸는 블록이 없어 비트 퍼펙트", "kind": "ok", "bit_perfect": True}
        parts = [("파라메트릭 " + x) if x.startswith("EQ ") else x for x in parts]
        return {"text": f"켜짐 — 비트 퍼펙트 아님({', '.join(parts)})", "kind": "warn", "bit_perfect": False}

    def view(self, engine_dsp: dict | None = None) -> dict:
        s = self.state()
        e = engine_dsp or self.last or {}
        dirty = bool(s["preset"]) and s["presets"].get(s["preset"]) != s["chain"]
        return {"device": {"uid": self.uid(), "name": self.device_name() or s.get("name") or "", "set": bool(self.uid())},
                "on": s["on"], "bypass": self.bypass, "chain": s["chain"], "preset": s["preset"], "dirty": dirty,
                "presets": sorted(s["presets"], key=str.casefold), "result": self.result(), "active": self.on(),
                "summary": summary(s["chain"]) if self.on() else "",
                "engine": {"active": e.get("active") or [], "installed": e.get("installed"), "sample_rate": e.get("sample_rate"),
                           "output_bits": e.get("output_bits"), "dither_active": e.get("dither_active"),
                           "clipped_samples": e.get("clipped_samples") or 0, "max_eq_gain_db": e.get("max_eq_gain_db"),
                           "notes": e.get("notes") or [],
                           "in_sync": effect_key(e["settings"]) == effect_key(self.effective())
                           if isinstance(e.get("settings"), dict) else None},
                "error": self.error,
                "limits": {k: list(v) if isinstance(v, tuple) else v for k, v in LIMITS.items()},
                "types": [{"id": t, "name": TYPE_KO[t], "gain": t in GAIN_TYPES} for t in TYPES],
                "crossfeed_presets": [{"id": k, **v} for k, v in CROSSFEED.items()]}
