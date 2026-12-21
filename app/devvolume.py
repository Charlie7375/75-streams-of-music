"""장치 볼륨(0.4.0): 화면의 볼륨 막대·음소거 단추가 쓰는 길.

장치 볼륨 = CoreAudio kAudioDevicePropertyVolumeScalar(출력). 재생 엔진이 장치에 쓰는 샘플은 볼륨과 상관없이 같다. 그러나 이 볼륨을
장치(헤드폰·DAC)가 안에서 줄이는지 macOS(드라이버)가 소리를 줄여 보내는지는 장치마다 다르고 알 수 없다(0.5.4 고쳐 적음 —
Apple Music 검사 칸 ⑦, engine DeviceVolume.swift 와 같은 말). 그래서 «보내는 데이터가 바뀌지 않는다»고 적지 않는다.
샘플에 곱하는 소프트 볼륨도, Music 앱 볼륨(AppleScript sound volume)도 쓰지 않는다.

두 길 — 어느 길을 탔는지는 화면·답의 "path" 에 적는다.
- engine: 재생 엔진(deskengine 0.4.0)이 그 장치를 열어 두었으면(엔진 status 에 device_volume, 장치 uid 가 설정의 출력 장치와 같음,
  엔진이 쥔 장치 번호가 낡지 않음 — 장치를 껐다 켜서 번호가 바뀌었으면 엔진의 번호는 죽었으니 coreaudio 길로(0.5.6). 번호는 프로세스마다
  달라 이 서버가 보는 번호와 견주지 않고 엔진에 묻는다(0.5.10, engine.DeviceIds))
  엔진의 volume·mute 명령으로. 엔진이 장치를 독점(hog)하는 동안에는 macOS(볼륨 키·헤드폰 단추·시스템 설정)가 볼륨을 못 바꾸므로
  이 길만 된다. 엔진은 장치를 놓은 뒤(Apple Music 을 듣는 동안·멈춘 뒤)에도 연 장치에 쓴다.
- coreaudio: 엔진이 그 장치를 열지 않았을 때(서버를 켠 뒤 내장 음원을 한 번도 틀지 않고 Apple Music 만 들음 등)의 뒷길(app/coreaudio.py).
  아무 프로세스도 그 장치를 독점하지 않았을 때만 쓴다. M1975_COREAUDIO_READONLY·DESKENGINE_READONLY 면 쓰지 않는다(시험).
엔진이 옛 판(0.4.0 전 — volume 명령이 없음)이면 어느 길도 쓰지 않고 까닭을 알린다(화면은 볼륨 막대를 끈다).

75 는 스스로 볼륨을 바꾸지 않는다: 사람이 화면에서 누른 요청(POST /api/volume · /api/volume/mute)에서만. 저장·복원·자동 조절 없음.
귀 보호: 한 번에 올리는 폭은 엔진의 max_step_up(기본 0.15)까지 — 서버가 먼저 막고(두 길 모두) 엔진도 막는다. 내리는 것은 제한 없음.
  (0.5.0 고침) 한도를 SNAP(0.005) 이하로 넘는 요청은 거절하지 않고 한도 바로 아래(한도 − EDGE)로 낮춰 쓴다(답 notes·sent).
음소거 풀기도 제한하지 않는다(풀면 그 전 볼륨 그대로 — 엔진과 같은 규칙).
"""
from __future__ import annotations

import logging
import math
import re
import threading
import time
from typing import Callable

from .engine import DeviceIds, EngineDown, EngineError, device_no

log = logging.getLogger("1975.devvolume")

MAX_STEP = 0.15              # 엔진의 기본 max_step_up 과 같다(coreaudio 길에서 쓴다)
SNAP = 0.005                 # 한도를 이만큼까지 넘는 올리기 요청은 거절하지 않고 한도로 낮춰 쓴다(0.5.0 고침, 화면의 % 반올림)
EDGE = 1e-6                  # 한도에 걸린 요청은 한도보다 이만큼 낮춰 보낸다(엔진의 부동소수 비교 여유)
MIN_ENGINE = (0, 4, 0)       # volume·mute 명령이 생긴 엔진 판
NOTE = "장치 볼륨 — 헤드폰·DAC 안에서 줄이는지 macOS 가 소리를 줄여 보내는지는 알 수 없음"
CA_TTL = 0.5                 # coreaudio 길의 읽기를 이만큼 묶어 둔다(/api/now 를 여러 기기가 1초마다 부른다)
_KEYS = ("present", "control", "scalar", "channels", "db", "db_range", "settable", "mute", "mute_settable", "max_step_up",
         "blocked_reason")


class Refused(Exception):
    """볼륨을 바꾸지 않은 까닭. code 는 엔진의 거절 코드와 같은 이름(volume_step_too_large 등) + 서버 쪽 것
    (engine_too_old · no_device · readonly · engine_down · volume_write_failed · mute_bad)."""

    def __init__(self, text: str, code: str, status: int = 409, **extra):
        super().__init__(text)
        self.text, self.code, self.status, self.extra = text, code, status, extra

    def detail(self) -> dict:
        return {"text": self.text, "code": self.code, **self.extra}


def version_tuple(v) -> tuple:
    nums = re.findall(r"\d+", str(v or ""))
    return tuple(int(x) for x in nums[:3]) if nums else (0,)


def pct(x: float) -> str:
    return f"{round(float(x) * 100)}%"


def _from_engine(dv: dict | None) -> dict:
    return {k: dv[k] for k in _KEYS if isinstance(dv, dict) and k in dv}


def _scalars(v: dict) -> list[float]:
    ch = v.get("channels")
    if isinstance(ch, list) and ch:
        return [float(x) for x in ch]
    return [float(v["scalar"])] if isinstance(v.get("scalar"), (int, float)) else []


class DeviceVolume:
    def __init__(self, call: Callable[..., dict], status: Callable[[], dict], target: Callable[[], tuple[str, str]], ca,
                 ids: DeviceIds, names_of: Callable[[list[int]], dict] | None = None, clock=time.monotonic, sleep=time.sleep):
        self.call = call            # 엔진 명령 call(cmd, **args) → dict. 거절이면 EngineError(code·data), 닿지 않으면 EngineDown
        self.status = status        # 엔진 status(플레이어가 0.5~1초마다 읽어 둔 것). 엔진에 닿지 않으면 {}
        self.target = target        # 볼륨을 바꿀 장치 () → (uid, 이름) — 설정 › 오디오의 출력 장치(Apple Music 도 이 장치로 낸다)
        self.ca = ca                # app/coreaudio.py(진짜) 또는 amfake.FakeCA(시험)
        self.ids = ids              # 엔진이 쥔 장치 번호가 낡았나(engine.ids — 재생 길과 같은 것을 쓴다)
        self.names_of = names_of or (lambda pids: {})
        self.clock, self.sleep = clock, sleep
        self.lock = threading.Lock()        # 쓰기는 한 번에 하나
        self._ca_cache: tuple[float, str, tuple] = (0.0, "", (None, None, None))
        self._id_cache: tuple[float, str, tuple] = (0.0, "", (False, None))   # 엔진 길 고르기에 쓰는 (알아봤나, 이 서버가 보는 장치 번호)

    # ------------------------------------------------------------ 어느 길로

    def _engine_id_stale(self, held: dict, uid: str, fresh: bool = False) -> bool:
        """엔진이 쥔 장치 번호(status.device.id)를 쓸 수 없나: 장치가 빠졌거나, 껐다 켜서 엔진의 번호가 죽었다(engine.DeviceIds).
        알 수 없으면(가짜 장치 «fake»·읽기 실패·엔진이 바쁨) 낡지 않은 것으로 본다.
        fresh(쓰기 직전)는 이 서버가 보는 번호만 새로 읽는다. 그 번호가 그대로면 엔진에는 다시 묻지 않는다 — 막대를 끄는 동안 쓰기가
        잇달아 오고, 장치가 다시 붙었으면 그 번호도 바뀐다."""
        if device_no(held) is None:
            return False
        now = self.clock()
        t, cu, val = self._id_cache
        if fresh or cu != uid or now - t >= CA_TTL:
            try:
                val = (True, self.ca.find_uid(uid))
            except OSError:
                val = (False, None)
            self._id_cache = (now, uid, val)
        checked, cur = val
        if not checked:
            return False
        if cur is None:
            self.ids.forget()
            return True
        # 화면 읽기는 엔진이 다른 명령(open 은 몇 초)을 하는 동안 기다리지 않는다
        return self.ids.moved_to(uid, held, cur, wait=2.0 if fresh else 0.1) is not None

    def _route(self, st: dict, fresh: bool = False) -> tuple[str | None, str | None, str | None]:
        """(길, 까닭, 까닭 코드). 길이 None 이면 까닭이 있다.
        엔진 길은 엔진이 쥔 장치가 설정의 출력 장치(uid)이고 그 장치 번호가 낡지 않았을 때만(0.5.6). 낡았으면 CoreAudio 길로."""
        uid, _name = self.target()
        if not uid:
            return None, "출력 장치를 고르지 않았습니다 — 설정 › 오디오", "no_device"
        held = st.get("device") or {}
        if (isinstance(st.get("device_volume"), dict) and held.get("uid") == uid
                and not self._engine_id_stale(held, uid, fresh=fresh)):
            return "engine", None, None
        ver = st.get("engine_version")
        if ver and version_tuple(ver) < MIN_ENGINE:
            return None, (f"재생 엔진이 옛 판({ver})이라 장치 볼륨 명령이 없습니다 — 엔진을 새 판(0.4.0 이상)으로 다시 띄우면 "
                          "쓸 수 있습니다"), "engine_too_old"
        return "coreaudio", None, None

    # ------------------------------------------------------------ coreaudio 길

    def _ca_read(self, uid: str, fresh: bool = False) -> tuple[dict | None, int | None, str | None]:
        """(볼륨, 장치 번호, 못 읽은 까닭)."""
        now = self.clock()
        t, cu, val = self._ca_cache
        if not fresh and cu == uid and now - t < CA_TTL:
            return val
        try:
            dev = self.ca.find_uid(uid)
            if dev is None:
                val = (None, None, "출력 장치가 연결되어 있지 않습니다")
            else:
                raw = self.ca.volume(dev)
                sc = [float(x) for x in raw.get("scalars") or []]
                v = {"present": bool(sc), "settable": bool(raw.get("settable")), "max_step_up": MAX_STEP}
                if sc:
                    v |= {"control": "main" if len(sc) == 1 else "channels", "scalar": min(sc)}
                    if len(sc) > 1:
                        v["channels"] = sc
                for k in ("db", "db_range", "mute", "mute_settable"):
                    if raw.get(k) is not None:
                        v[k] = raw[k]
                hog = self.ca.hog_pid(dev)
                if hog not in (-1, None):
                    nm = (self.names_of([hog]) or {}).get(hog) or ""
                    v["blocked_reason"] = (f"다른 프로세스(pid {hog}{' ' + nm if nm else ''})가 장치를 독점 중 — "
                                           "그동안 75 는 볼륨·음소거를 바꾸지 않습니다")
                val = (v, dev, None)
        except OSError as e:
            val = (None, None, f"장치 볼륨을 읽지 못했습니다: {e}")
        self._ca_cache = (now, uid, val)
        return val

    def _readonly(self) -> bool:
        ro = getattr(self.ca, "readonly", None)
        return bool(ro()) if callable(ro) else False

    # ------------------------------------------------------------ 읽기(화면)

    def view(self) -> dict:
        """/api/now 의 "volume". available 이 거짓이면 why 에 까닭(화면은 막대를 끄고 툴팁에)."""
        st = self.status() or {}
        path, why, code = self._route(st)
        uid, name = self.target()
        out = {"path": path, "device": name or None, "note": NOTE}
        if path == "engine":
            out |= _from_engine(st.get("device_volume"))
        elif path == "coreaudio":
            v, _dev, err = self._ca_read(uid)
            if v is None:
                why, code = err, "no_device"
            else:
                out |= v
                if self._readonly():
                    why, code = "읽기 전용 모드라 장치 볼륨을 바꾸지 않습니다(M1975_COREAUDIO_READONLY)", "readonly"
        ok, why2, code2 = self._usable(out, why, code)
        out |= {"available": ok, "why": why2, "why_code": code2}
        return out

    @staticmethod
    def _usable(v: dict, why: str | None, code: str | None) -> tuple[bool, str | None, str | None]:
        if why:
            return False, why, code
        if not v.get("present"):
            return False, "이 장치에는 볼륨 조절이 없습니다(소리 크기는 장치 쪽에서)", "volume_unavailable"
        if not v.get("settable"):
            return False, "장치가 볼륨을 바꿀 수 없다고 알립니다", "volume_not_settable"
        if v.get("blocked_reason"):
            return False, v["blocked_reason"], "hogged_by_other"
        return True, None, None

    # ------------------------------------------------------------ 쓰기(사람이 누른 요청만)

    def _fresh(self) -> tuple[str, dict, int | None]:
        """쓰기 전에 지금 값을 새로 읽는다: (길, 볼륨, coreaudio 장치 번호). 못 쓰면 Refused."""
        st = self.status() or {}
        path, why, code = self._route(st, fresh=True)
        if path is None:
            raise Refused(why, code)
        if path == "engine":
            try:
                return "engine", _from_engine(self.call("volume", timeout=5.0).get("volume")), None
            except EngineDown as e:
                raise Refused(f"재생 엔진에 닿지 않습니다: {e}", "engine_down", 503) from None
            except EngineError as e:
                if "모르는 명령" in str(e):
                    raise Refused("재생 엔진이 옛 판이라 장치 볼륨 명령이 없습니다 — 엔진을 새 판(0.4.0 이상)으로 다시 띄우면 "
                                  "쓸 수 있습니다", "engine_too_old") from None
                if "open" not in str(e):
                    raise Refused(str(e), e.code or "engine_error") from None
                # 그사이 엔진이 장치를 닫았다: 뒷길로
        uid, _name = self.target()
        v, dev, err = self._ca_read(uid, fresh=True)
        if v is None:
            raise Refused(err, "no_device")
        if self._readonly():
            raise Refused("읽기 전용 모드라 장치 볼륨을 바꾸지 않습니다(M1975_COREAUDIO_READONLY)", "readonly")
        return "coreaudio", v, dev

    def set(self, value) -> dict:
        """장치 볼륨을 value(0~1)로. 답: {ok, path, requested, before, volume, changed, notes}. 못 바꾸면 Refused."""
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not 0 <= value <= 1:
            raise Refused("볼륨은 0…1 사이 숫자여야 합니다", "volume_out_of_range", 400)
        value = float(value)
        t0 = self.clock()
        with self.lock:
            path, cur, dev = self._fresh()
            ok, why, code = self._usable(cur, None, None)
            if not ok:
                raise Refused(why, code, volume=cur)
            sc = _scalars(cur)
            step = float(cur.get("max_step_up") or MAX_STEP)
            send, snapped = value, None
            if sc:
                low = min(sc)
                allowed = min(1.0, low + step)
                if value > allowed + SNAP:
                    raise Refused(f"한 번에 {pct(step)}p 까지만 올라갑니다 — 지금 {pct(low)}에서 {pct(value)}로 올리려 함. "
                                  f"이번에는 {pct(allowed)}까지(귀 보호, 내리는 것은 제한 없음)", "volume_step_too_large",
                                  current=round(low, 6), max_allowed=round(allowed, 6), max_step_up=step, volume=cur)
                if allowed < 1.0 and value > allowed - EDGE:
                    # 0.5.0 고침(12-18): 한도에 딱 붙거나 아주 조금(SNAP 이하) 넘는 요청은 한도 바로 아래로 낮춰 쓴다.
                    # 화면이 % 로 반올림한 값(0.217778 + 0.15 → 0.368)을 보내 매번 거절되던 것. 엔진도 자기가 읽은 값(Float)으로
                    # 같은 비교를 하므로 한도보다 EDGE 만큼 낮춰 보낸다(엔진의 비교에서 걸리지 않게).
                    send = math.floor((allowed - EDGE) * 1e6) / 1e6
                    if value > allowed + 1e-6:
                        snapped = (f"요청 {value:.4f} 이 한 번에 올릴 수 있는 한도 {allowed:.4f}(지금 {low:.4f} + {step:.2f})를 "
                                   f"조금 넘어 {send:.4f} 로 낮춤")
            res = self._engine("volume", value=send) if path == "engine" else self._ca_set(dev, cur, send)
            if snapped:
                res["notes"] = [snapped, *res.get("notes", [])]
            res["requested"] = value
            if send != value:
                res["sent"] = send
        after = res["volume"]
        log.info("장치 볼륨: %s → %s (%s, 사람이 누름, %.0fms)%s", pct(min(sc)) if sc else "?",
                 pct(after["scalar"]) if isinstance(after.get("scalar"), (int, float)) else "?",
                 "재생 엔진" if path == "engine" else "CoreAudio", (self.clock() - t0) * 1000,
                 f" — {' · '.join(res['notes'])}" if res.get("notes") else "")
        return res

    def mute(self, on) -> dict:
        """장치 음소거 걸기·풀기. 답은 set 과 같은 꼴(requested_mute)."""
        if not isinstance(on, bool):
            raise Refused("on 은 true 나 false 여야 합니다", "mute_bad", 400)
        with self.lock:
            path, cur, dev = self._fresh()
            if cur.get("mute") is None:
                raise Refused("이 장치에는 음소거가 없습니다", "mute_unavailable", volume=cur)
            if cur.get("mute_settable") is False:
                raise Refused("장치가 음소거를 바꿀 수 없다고 알립니다", "mute_not_settable", volume=cur)
            if cur.get("blocked_reason"):
                raise Refused(cur["blocked_reason"], "hogged_by_other", volume=cur)
            res = self._engine("mute", on=on) if path == "engine" else self._ca_mute(dev, cur, on)
        log.info("장치 음소거 %s (%s, 사람이 누름)", "걸기" if on else "풀기", "재생 엔진" if path == "engine" else "CoreAudio")
        return res

    def _engine(self, cmd: str, **args) -> dict:
        try:
            r = self.call(cmd, timeout=5.0, **args)
        except EngineDown as e:
            raise Refused(f"재생 엔진에 닿지 않습니다: {e}", "engine_down", 503) from None
        except EngineError as e:
            data = e.data or {}
            code = e.code or ("engine_too_old" if "모르는 명령" in str(e) else "engine_error")
            extra = {k: data[k] for k in ("current", "max_allowed", "max_step_up") if k in data}
            raise Refused(str(e), code, 400 if code == "volume_out_of_range" else 409, **extra) from None
        out = {"ok": True, "path": "engine", "before": _from_engine(r.get("before")), "volume": _from_engine(r.get("volume")),
               "changed": bool(r.get("changed")), "notes": [str(x) for x in r.get("notes") or []]}
        out |= {"requested": r["requested"]} if "requested" in r else {"requested_mute": r.get("requested_mute")}
        return out

    def _settle(self, dev: int, done: Callable[[dict], bool]) -> dict:
        """쓴 뒤 다시 읽기: 장치가 단계로 반올림하거나 늦게 반영할 수 있어 바뀌거나 맞을 때까지 0.3초(엔진과 같은 규칙)."""
        uid, _name = self.target()
        end = self.clock() + 0.3
        while True:
            v, _d, err = self._ca_read(uid, fresh=True)
            if v is None:
                raise Refused(err, "no_device")
            if done(v) or self.clock() >= end:
                return v
            self.sleep(0.01)

    def _ca_set(self, dev: int, before: dict, value: float) -> dict:
        try:
            self.ca.set_volume(dev, value)
        except OSError as e:
            raise Refused(f"장치 볼륨을 바꾸지 못했습니다: {e}", "volume_write_failed", 503) from None
        old = _scalars(before)
        after = self._settle(dev, lambda v: all(abs(c - value) < 1e-4 for c in _scalars(v)) or _scalars(v) != old)
        now = _scalars(after)
        changed = now != old
        notes = []
        if len(old) == 2 and abs(old[0] - old[1]) > 0.0005:
            notes.append(f"좌우 차이(채널 1 {old[0]:.3f} · 채널 2 {old[1]:.3f})를 버리고 두 채널 모두 {value:.3f} 로 맞춤")
        if changed and any(abs(c - value) > 1e-4 for c in now):
            notes.append(f"장치가 값을 {next(c for c in now if abs(c - value) > 1e-4):.4f} 로 맞춤(장치의 단계로 반올림한 것으로 보임)")
        elif not changed and any(abs(c - value) > 1e-4 for c in old):
            notes.append("0.3초 안에 장치 값이 바뀌지 않음 — 장치가 이 값을 받지 않았거나 같은 단계로 반올림했을 수 있음")
        return {"ok": True, "path": "coreaudio", "requested": value, "before": before, "volume": after, "changed": changed,
                "notes": notes}

    def _ca_mute(self, dev: int, before: dict, on: bool) -> dict:
        try:
            self.ca.set_mute(dev, on)
        except OSError as e:
            raise Refused(f"장치 음소거를 바꾸지 못했습니다: {e}", "volume_write_failed", 503) from None
        after = self._settle(dev, lambda v: v.get("mute") == on)
        notes = []
        if after.get("mute") != on:
            notes.append(f"0.3초 안에 음소거가 {'걸리지' if on else '풀리지'} 않음")
        if not on and after.get("mute") is False and isinstance(after.get("scalar"), (int, float)):
            notes.append(f"지금 볼륨 {after['scalar']:.3f} 로 소리가 난다")
        return {"ok": True, "path": "coreaudio", "requested_mute": on, "before": before, "volume": after,
                "changed": after.get("mute") != before.get("mute"), "notes": notes}
