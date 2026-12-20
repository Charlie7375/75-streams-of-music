"""macOS 오디오 장치 읽기·맞추기(CoreAudio, 추가 프로그램 없이 ctypes 로). Apple Music 직결(app/amdirect.py)이 쓴다.

이름 찾기·레이트 읽기·맞추기·독점·소리 내는 프로세스에 더해(2026-12-16, 0.2.0):
- 장치 UID·연결 방식(USB·블루투스…)
- macOS 기본 출력·경고음 출력 읽기, 기본 출력 바꾸기
- 출력 스트림의 물리 형식(지금 것·받는 것 전부) 읽기, 물리 형식 바꾸기
- 장치 볼륨 스칼라·음소거 읽기

바꾸는 함수(set_rate·set_default_output·set_physical_format)는 사람이 화면에서 누른 일과 Apple Music 레이트 맞추기만 부른다.
DESKENGINE_READONLY=1 또는 M1975_COREAUDIO_READONLY=1 이면 바꾸는 함수는 아무것도 하지 않고 OSError 를 낸다(시험이 실제 장치를 못 바꾸게).
"""
from __future__ import annotations

import ctypes
import ctypes.util
import math
import os
import struct
import sys


def _fourcc(s: str) -> int:
    return struct.unpack(">I", s.encode("ascii"))[0]


def _cc(v: int) -> str:
    try:
        return struct.pack(">I", v).decode("ascii")
    except (UnicodeDecodeError, struct.error):
        return str(v)


SYSTEM_OBJECT = 1
SCOPE_GLOBAL = _fourcc("glob")
SCOPE_OUTPUT = _fourcc("outp")
ELEMENT_MAIN = 0
P_DEVICES = _fourcc("dev#")
P_DEFAULT_OUT = _fourcc("dOut")
P_SYSTEM_OUT = _fourcc("sOut")
P_NAME = _fourcc("lnam")
P_UID = _fourcc("uid ")
P_TRANSPORT = _fourcc("tran")
P_RATE = _fourcc("nsrt")
P_RATES = _fourcc("nsr#")
P_HOG = _fourcc("oink")
P_RUNNING_ANY = _fourcc("gone")
P_STREAMS = _fourcc("stm#")
P_PHYS = _fourcc("pft ")
P_PHYS_ALL = _fourcc("pfta")
P_VOLUME = _fourcc("volm")
P_VOLUME_DB = _fourcc("vold")          # kAudioDevicePropertyVolumeDecibels(SDK AudioHardware.h 에서 확인, 0.4.0)
P_VOLUME_DB_RANGE = _fourcc("vdb#")    # kAudioDevicePropertyVolumeRangeDecibels
P_MUTE = _fourcc("mute")
P_PROCESSES = _fourcc("prs#")
P_PID = _fourcc("ppid")
P_RUN_OUT = _fourcc("piro")
P_PDEVS = _fourcc("pdv#")
UTF8 = 0x08000100
LPCM = _fourcc("lpcm")
FLAG_FLOAT = 0x1
FLAG_NONMIXABLE = 0x40

TRANSPORT_KO = {"usb ": "USB", "blue": "블루투스", "blea": "블루투스", "bltn": "내장", "hdmi": "HDMI", "dprt": "DisplayPort",
                "airp": "AirPlay", "virt": "가상", "aggr": "묶음", "thun": "Thunderbolt", "pci ": "PCI", "fwre": "FireWire",
                "avb ": "AVB", "cont": "연속성", "grup": "묶음"}
COMMON_RATES = (44100, 48000, 88200, 96000, 176400, 192000, 352800, 384000, 705600, 768000)


class _Addr(ctypes.Structure):
    _fields_ = [("selector", ctypes.c_uint32), ("scope", ctypes.c_uint32), ("element", ctypes.c_uint32)]


class _Range(ctypes.Structure):
    _fields_ = [("lo", ctypes.c_double), ("hi", ctypes.c_double)]


class _ASBD(ctypes.Structure):
    _fields_ = [("rate", ctypes.c_double), ("format_id", ctypes.c_uint32), ("flags", ctypes.c_uint32),
                ("bytes_per_packet", ctypes.c_uint32), ("frames_per_packet", ctypes.c_uint32),
                ("bytes_per_frame", ctypes.c_uint32), ("channels", ctypes.c_uint32), ("bits", ctypes.c_uint32),
                ("reserved", ctypes.c_uint32)]


class _Ranged(ctypes.Structure):
    _fields_ = [("asbd", _ASBD), ("range", _Range)]


_ca = _cf = None


def readonly() -> bool:
    return os.environ.get("DESKENGINE_READONLY") == "1" or os.environ.get("M1975_COREAUDIO_READONLY") == "1"


def _guard(what: str) -> None:
    if readonly():
        raise OSError(f"읽기 전용이라 {what}을(를) 하지 않았습니다(DESKENGINE_READONLY·M1975_COREAUDIO_READONLY)")


def _libs():
    global _ca, _cf
    if _ca is None:
        if sys.platform != "darwin":
            raise OSError("macOS 가 아닙니다")
        _ca = ctypes.CDLL(ctypes.util.find_library("CoreAudio"))
        _cf = ctypes.CDLL(ctypes.util.find_library("CoreFoundation"))
        u32, vp = ctypes.c_uint32, ctypes.c_void_p
        _ca.AudioObjectGetPropertyDataSize.argtypes = [u32, ctypes.POINTER(_Addr), u32, vp, ctypes.POINTER(u32)]
        _ca.AudioObjectGetPropertyData.argtypes = [u32, ctypes.POINTER(_Addr), u32, vp, ctypes.POINTER(u32), vp]
        _ca.AudioObjectSetPropertyData.argtypes = [u32, ctypes.POINTER(_Addr), u32, vp, u32, vp]
        _ca.AudioObjectHasProperty.argtypes = [u32, ctypes.POINTER(_Addr)]
        _ca.AudioObjectHasProperty.restype = ctypes.c_bool
        _ca.AudioObjectIsPropertySettable.argtypes = [u32, ctypes.POINTER(_Addr), ctypes.POINTER(ctypes.c_ubyte)]
        for f in (_ca.AudioObjectGetPropertyDataSize, _ca.AudioObjectGetPropertyData, _ca.AudioObjectSetPropertyData,
                  _ca.AudioObjectIsPropertySettable):
            f.restype = ctypes.c_int32
        _cf.CFStringGetCString.argtypes = [vp, ctypes.c_char_p, ctypes.c_long, u32]
        _cf.CFStringGetCString.restype = ctypes.c_bool
        _cf.CFRelease.argtypes = [vp]
    return _ca, _cf


def _get(obj: int, selector: int, buf, size: int, scope: int = SCOPE_GLOBAL, element: int = ELEMENT_MAIN) -> int:
    ca, _ = _libs()
    addr, n = _Addr(selector, scope, element), ctypes.c_uint32(size)
    err = ca.AudioObjectGetPropertyData(obj, ctypes.byref(addr), 0, None, ctypes.byref(n), ctypes.byref(buf))
    if err:
        raise OSError(f"CoreAudio 읽기 실패({_cc(selector)} {err})")
    return n.value


def _set(obj: int, selector: int, buf, size: int, scope: int = SCOPE_GLOBAL, element: int = ELEMENT_MAIN) -> None:
    ca, _ = _libs()
    addr = _Addr(selector, scope, element)
    err = ca.AudioObjectSetPropertyData(obj, ctypes.byref(addr), 0, None, size, ctypes.byref(buf))
    if err:
        raise OSError(f"CoreAudio 바꾸기 실패({_cc(selector)} {err})")


def _has(obj: int, selector: int, scope: int = SCOPE_GLOBAL, element: int = ELEMENT_MAIN) -> bool:
    ca, _ = _libs()
    return bool(ca.AudioObjectHasProperty(obj, ctypes.byref(_Addr(selector, scope, element))))


def _settable(obj: int, selector: int, scope: int = SCOPE_GLOBAL, element: int = ELEMENT_MAIN) -> bool:
    ca, _ = _libs()
    v = ctypes.c_ubyte(0)
    if ca.AudioObjectIsPropertySettable(obj, ctypes.byref(_Addr(selector, scope, element)), ctypes.byref(v)):
        return False
    return bool(v.value)


def _size(obj: int, selector: int, scope: int = SCOPE_GLOBAL) -> int:
    ca, _ = _libs()
    addr, n = _Addr(selector, scope, ELEMENT_MAIN), ctypes.c_uint32(0)
    if ca.AudioObjectGetPropertyDataSize(obj, ctypes.byref(addr), 0, None, ctypes.byref(n)):
        raise OSError("CoreAudio 크기 읽기 실패")
    return n.value


def _string(obj: int, selector: int) -> str:
    _, cf = _libs()
    ref = ctypes.c_void_p()
    _get(obj, selector, ref, ctypes.sizeof(ref))
    if not ref.value:
        return ""
    buf = ctypes.create_string_buffer(1024)
    ok = cf.CFStringGetCString(ref, buf, 1024, UTF8)
    cf.CFRelease(ref)
    return buf.value.decode("utf-8", "replace") if ok else ""


# ---------------------------------------------------------------- 장치 찾기

def device_ids() -> list[int]:
    n = _size(SYSTEM_OBJECT, P_DEVICES)
    ids = (ctypes.c_uint32 * (n // 4))()
    if n:
        _get(SYSTEM_OBJECT, P_DEVICES, ids, n)
    return [int(i) for i in ids]


def devices() -> dict[str, int]:
    """장치 이름 → 번호."""
    out = {}
    for i in device_ids():
        try:
            name = _string(i, P_NAME)
        except OSError:
            continue
        if name:
            out[name] = i
    return out


def find(name: str) -> int | None:
    name = (name or "").strip()          # 장치 이름 끝에 빈칸이 붙은 것이 있다(«Eversolo USB AUDIO »)
    return next((i for n, i in devices().items() if n.strip() == name), None) if name else None


def uid(dev: int) -> str:
    return _string(dev, P_UID)


def name(dev: int) -> str:
    return _string(dev, P_NAME)


def find_uid(u: str) -> int | None:
    """UID(75 설정의 출력 장치·재생 엔진이 쓰는 이름표)로 장치 번호를 찾는다."""
    if not u:
        return None
    for i in device_ids():
        try:
            if uid(i) == u:
                return i
        except OSError:
            continue
    return None


def transport(dev: int) -> str:
    """연결 방식 네 글자(usb · blue · bltn …). 못 읽으면 ""."""
    v = ctypes.c_uint32(0)
    try:
        _get(dev, P_TRANSPORT, v, 4)
    except OSError:
        return ""
    return _cc(v.value)


def describe(dev: int | None) -> dict | None:
    """{id, uid, name, transport, transport_ko} — 화면에 보일 장치 정보. 못 읽으면 None."""
    if dev is None:
        return None
    try:
        t = transport(dev)
        return {"id": dev, "uid": uid(dev), "name": name(dev), "transport": t, "transport_ko": TRANSPORT_KO.get(t, "")}
    except OSError:
        return None


# ---------------------------------------------------------------- 기본 출력

def default_output() -> int | None:
    """macOS 기본 출력(소리 설정의 «출력»). Apple Music 은 이 장치로만 소리를 낸다."""
    v = ctypes.c_uint32(0)
    _get(SYSTEM_OBJECT, P_DEFAULT_OUT, v, 4)
    return int(v.value) or None


def system_output() -> int | None:
    """경고음·효과음이 나가는 장치(소리 설정 › 사운드 효과 › «사운드 효과 재생 위치»)."""
    v = ctypes.c_uint32(0)
    _get(SYSTEM_OBJECT, P_SYSTEM_OUT, v, 4)
    return int(v.value) or None


def set_default_output(dev: int) -> None:
    """macOS 기본 출력을 dev 로 바꾼다. 사람이 화면에서 «기본 출력을 이 장치로 바꾸기»를 누를 때와 되돌릴 때만 부른다."""
    _guard("기본 출력 바꾸기")
    v = ctypes.c_uint32(int(dev))
    _set(SYSTEM_OBJECT, P_DEFAULT_OUT, v, 4)


# ---------------------------------------------------------------- 레이트

def rate(dev: int) -> int:
    v = ctypes.c_double(0)
    _get(dev, P_RATE, v, 8)
    return int(round(v.value))


def rates(dev: int) -> list[int]:
    """장치가 받는 샘플레이트(범위로 주는 장치는 흔한 값 가운데 범위 안의 것)."""
    ca, _ = _libs()
    addr, n = _Addr(P_RATES, SCOPE_GLOBAL, ELEMENT_MAIN), ctypes.c_uint32(0)
    if ca.AudioObjectGetPropertyDataSize(dev, ctypes.byref(addr), 0, None, ctypes.byref(n)) or not n.value:
        return []
    arr = (_Range * (n.value // ctypes.sizeof(_Range)))()
    _get(dev, P_RATES, arr, n.value)
    out = set()
    for r in arr:
        if r.lo == r.hi:
            out.add(int(round(r.lo)))
        else:
            out.update(c for c in COMMON_RATES if r.lo <= c <= r.hi)
    return sorted(out)


def set_rate(dev: int, hz: int) -> None:
    _guard("샘플레이트 바꾸기")
    v = ctypes.c_double(float(hz))
    _set(dev, P_RATE, v, 8)


# ---------------------------------------------------------------- 물리 형식(출력 스트림)

def _out_stream(dev: int) -> int | None:
    n = _size(dev, P_STREAMS, SCOPE_OUTPUT)
    if not n:
        return None
    ids = (ctypes.c_uint32 * (n // 4))()
    ca, _ = _libs()
    addr, sz = _Addr(P_STREAMS, SCOPE_OUTPUT, ELEMENT_MAIN), ctypes.c_uint32(n)
    if ca.AudioObjectGetPropertyData(dev, ctypes.byref(addr), 0, None, ctypes.byref(sz), ctypes.byref(ids)):
        raise OSError("CoreAudio 출력 스트림을 읽지 못했습니다")
    return int(ids[0]) if sz.value >= 4 else None


def _fmt(a: _ASBD, lo: float | None = None, hi: float | None = None) -> dict:
    is_float = bool(a.flags & FLAG_FLOAT)
    return {"rate": int(round(a.rate)) if a.rate else None, "lo": int(round(lo)) if lo else None,
            "hi": int(round(hi)) if hi else None, "pcm": a.format_id == LPCM, "float": is_float,
            "bits": int(a.bits), "channels": int(a.channels), "mixable": not (a.flags & FLAG_NONMIXABLE),
            "label": f"{int(a.bits)}비트 {'부동소수' if is_float else '정수'}", "_asbd": bytes(a)}


def physical_format(dev: int) -> dict | None:
    """출력 스트림의 지금 물리 형식 {rate, bits, float, channels, mixable, label}."""
    s = _out_stream(dev)
    if s is None:
        return None
    a = _ASBD()
    _get(s, P_PHYS, a, ctypes.sizeof(a))
    return _public(_fmt(a))


def _all_formats(dev: int) -> list[dict]:
    s = _out_stream(dev)
    if s is None:
        return []
    n = _size(s, P_PHYS_ALL)
    if not n:
        return []
    arr = (_Ranged * (n // ctypes.sizeof(_Ranged)))()
    _get(s, P_PHYS_ALL, arr, n)
    return [_fmt(r.asbd, r.range.lo, r.range.hi) for r in arr]


def _public(f: dict) -> dict:
    return {k: v for k, v in f.items() if not k.startswith("_")}


def physical_formats(dev: int) -> list[dict]:
    """출력 스트림이 받는 물리 형식 전부(레이트 범위 lo~hi 포함)."""
    return [_public(f) for f in _all_formats(dev)]


def _covers(f: dict, hz: int) -> bool:
    lo, hi = f.get("lo") or f.get("rate"), f.get("hi") or f.get("rate")
    return bool(lo and hi and lo <= hz <= hi)


def best_format(formats: list[dict], hz: int, channels: int = 2) -> dict | None:
    """hz 에서 쓸 물리 형식: 정수 PCM · 섞을 수 있는(공유 모드에서 쓸 수 있는) 것 가운데 가장 깊은 비트. 채널은 같은 것을 먼저."""
    cand = [f for f in formats if f.get("pcm", True) and not f.get("float") and f.get("mixable", True) and _covers(f, hz)]
    if not cand:
        return None
    return max(cand, key=lambda f: (f.get("channels") == channels, f.get("bits") or 0))


def set_physical_format(dev: int, hz: int, bits: int, channels: int = 2) -> dict:
    """출력 스트림의 물리 형식을 hz·bits 정수로 바꾼다(받는 형식 가운데 그 조합의 것을 골라 그대로 넣는다). 넣은 형식을 돌려준다."""
    _guard("물리 형식 바꾸기")
    s = _out_stream(dev)
    if s is None:
        raise OSError("출력 스트림이 없습니다")
    cand = [f for f in _all_formats(dev) if f["pcm"] and not f["float"] and f["mixable"] and f["bits"] == bits and _covers(f, hz)]
    if not cand:
        raise OSError(f"장치가 {hz}Hz {bits}비트 정수 형식을 받지 않습니다")
    pick = max(cand, key=lambda f: f["channels"] == channels)
    a = _ASBD.from_buffer_copy(pick["_asbd"])
    a.rate = float(hz)
    _set(s, P_PHYS, a, ctypes.sizeof(a))
    return _public(_fmt(a))


# ---------------------------------------------------------------- 볼륨

def _volume_elements(dev: int) -> list[int]:
    return [0] if _has(dev, P_VOLUME, SCOPE_OUTPUT, 0) else [e for e in (1, 2) if _has(dev, P_VOLUME, SCOPE_OUTPUT, e)]


def volume(dev: int) -> dict:
    """장치 출력 볼륨 {"scalars": [0~1, …](주 볼륨이 있으면 그것 하나, 없으면 채널마다), "settable": bool, "mute": bool|None}.
    볼륨 조절이 없는 장치는 scalars 가 빈 목록이다. 그 볼륨을 장치(DAC)가 하는지 macOS 가 소리를 줄여 보내는지는 알 수 없다.
    0.4.0: 읽히면 "db"(첫 요소의 dB)·"db_range"([최소, 최대])·"mute_settable" 도 싣는다(읽기만)."""
    out = {"scalars": [], "settable": False, "mute": None}
    elems = _volume_elements(dev)
    for e in elems:
        v = ctypes.c_float(0)
        try:
            _get(dev, P_VOLUME, v, 4, SCOPE_OUTPUT, e)
        except OSError:
            continue
        out["scalars"].append(round(float(v.value), 4))
        out["settable"] = out["settable"] or _settable(dev, P_VOLUME, SCOPE_OUTPUT, e)
    if elems and out["scalars"]:
        db, rng = ctypes.c_float(0), _Range()
        try:
            _get(dev, P_VOLUME_DB, db, 4, SCOPE_OUTPUT, elems[0])
            if math.isfinite(db.value):
                out["db"] = round(float(db.value), 2)
        except OSError:
            pass
        try:
            _get(dev, P_VOLUME_DB_RANGE, rng, ctypes.sizeof(_Range), SCOPE_OUTPUT, elems[0])
            if math.isfinite(rng.lo) and math.isfinite(rng.hi):
                out["db_range"] = [round(rng.lo, 2), round(rng.hi, 2)]
        except OSError:
            pass
    if _has(dev, P_MUTE, SCOPE_OUTPUT, 0):
        m = ctypes.c_uint32(0)
        try:
            _get(dev, P_MUTE, m, 4, SCOPE_OUTPUT, 0)
            out["mute"] = bool(m.value)
            out["mute_settable"] = _settable(dev, P_MUTE, SCOPE_OUTPUT, 0)
        except OSError:
            pass
    return out


def set_volume(dev: int, value: float) -> None:
    """장치 출력 볼륨(kAudioDevicePropertyVolumeScalar)을 value(0~1)로. 주 볼륨(요소 0)이 있으면 그것, 없으면 채널 1·2 에 같은 값.
    이 볼륨을 장치(헤드폰·DAC)가 안에서 줄이는지 macOS 가 소리를 줄여 보내는지는 장치마다 다르고 알 수 없다(0.5.4 고쳐 적음).
    사람이 화면의 볼륨 막대를 움직일 때만 부른다(app/devvolume.py, 0.4.0) —
    재생 엔진이 그 장치를 열지 않았을 때의 뒷길이다. 독점 확인·한 번에 올리는 폭 제한은 부르는 쪽이 한다."""
    _guard("장치 볼륨 바꾸기")
    elems = _volume_elements(dev)
    if not elems:
        raise OSError("볼륨 조절이 없는 장치입니다")
    for e in elems:
        _set(dev, P_VOLUME, ctypes.c_float(float(value)), 4, SCOPE_OUTPUT, e)


def set_mute(dev: int, on: bool) -> None:
    """장치 음소거(kAudioDevicePropertyMute, 요소 0). set_volume 과 같은 때만 부른다."""
    _guard("장치 음소거 바꾸기")
    if not _has(dev, P_MUTE, SCOPE_OUTPUT, 0):
        raise OSError("음소거가 없는 장치입니다")
    _set(dev, P_MUTE, ctypes.c_uint32(1 if on else 0), 4, SCOPE_OUTPUT, 0)


# ---------------------------------------------------------------- 독점·사용 중

def hog_pid(dev: int) -> int | None:
    """장치를 독점(hog)한 프로세스 번호. 아무도 독점하지 않았으면 -1. 독점 속성이 없는 장치(묶음 장치 등)는 None
    (2026-12-16 이 맥에서 읽어 봄: 묶음 장치 «헤드폰 출력»은 hog 를 물으면 «모르는 속성» 오류)."""
    v = ctypes.c_int32(-1)
    try:
        _get(dev, P_HOG, v, 4)
    except OSError:
        return None
    return int(v.value)


def running_somewhere(dev: int) -> bool:
    """어느 프로그램이든 이 장치로 소리를 주고받는 중이면 True."""
    v = ctypes.c_uint32(0)
    _get(dev, P_RUNNING_ANY, v, 4)
    return bool(v.value)


def senders(dev: int) -> list[int] | None:
    """지금 이 장치로 소리를 내보내는 프로세스 번호들(macOS 14 이상이 주는 오디오 프로세스 목록). 목록을 못 읽으면 None.

    2026-12-14 실측(macOS 26): TIDAL 을 BlackHole 로 틀 때 TIDALPlayer 가 «출력 중 · 장치 BlackHole»로 잡혔다."""
    try:
        n = _size(SYSTEM_OBJECT, P_PROCESSES)
        ids = (ctypes.c_uint32 * (n // 4))()
        _get(SYSTEM_OBJECT, P_PROCESSES, ids, n)
    except OSError:
        return None
    out = []
    for p in ids:
        try:
            run = ctypes.c_uint32(0)
            _get(p, P_RUN_OUT, run, 4)
            if not run.value:
                continue
            k = _size(p, P_PDEVS, SCOPE_OUTPUT)
            devs = (ctypes.c_uint32 * max(k // 4, 1))()
            if k:
                _get(p, P_PDEVS, devs, k, SCOPE_OUTPUT)
            if dev in list(devs)[:k // 4]:
                pid = ctypes.c_int32(0)
                _get(p, P_PID, pid, 4)
                out.append(int(pid.value))
        except OSError:
            continue
    return out
