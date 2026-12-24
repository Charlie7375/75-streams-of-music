"""설정 › 점검: 처음 쓰는 사람이 확인할 것(읽기만).

화면이 «점검» 탭을 열 때만 돈다(/api/checkup). 서버가 저절로 되풀이해 돌리지 않는다.
무엇도 바꾸지 않는다: 설정·장치·Music 앱·권한 창을 건드리지 않고, 밖으로 요청을 보내지 않는다
(AI 연결은 로그인·키가 있는지만 본다 — 실제로 되는지는 설정 › 서비스의 «연결 시험»이 사람이 누를 때만 본다).

항목마다 status: ok(✓) · bad(✗) · skip(–, 쓰지 않기로 함) · manual(–, 75 가 읽을 수 없어 직접 확인).
fix: 고치는 방법 한 문장(✓ 면 비어 있을 수 있다).
무거운 것(음원 폴더 세기·프로세스 목록)은 잠깐 담아 둔다(CACHE_SECONDS).
"""
from __future__ import annotations

import os
import platform
import subprocess
import sys
import threading
import time
from typing import Callable

from . import amdirect, config, media, scanner, settings, story

MACOS_MIN = 15             # 재생 엔진(engine/Package.swift)이 요구하는 macOS
CACHE_SECONDS = 20.0
SWITCHERS = ("LosslessSwitcher",)     # 장치 레이트를 바꾸는 다른 앱(함께 돌면 서로 부딪힌다)

_cache: dict[str, tuple[float, object]] = {}
_lock = threading.Lock()


def _cached(key: str, fn: Callable[[], object]):
    now = time.monotonic()
    with _lock:
        hit = _cache.get(key)
        if hit and now - hit[0] < CACHE_SECONDS:
            return hit[1]
    v = fn()
    with _lock:
        _cache[key] = (time.monotonic(), v)
    return v


def clear_cache() -> None:
    with _lock:
        _cache.clear()


def mac_version() -> str:
    return platform.mac_ver()[0] if sys.platform == "darwin" else ""


def process_names() -> list[str] | None:
    """돌고 있는 프로그램 이름(«ps -axo comm=», 읽기만). 못 읽으면 None."""
    try:
        r = subprocess.run(["/bin/ps", "-axo", "comm="], capture_output=True, text=True, timeout=3)
    except (OSError, subprocess.SubprocessError):
        return None
    if r.returncode != 0:
        return None
    return [ln.strip().rsplit("/", 1)[-1] for ln in r.stdout.splitlines() if ln.strip()]


def _item(i: str, n: int, label: str, status: str, value: str, fix: str = "") -> dict:
    return {"id": i, "n": n, "label": label, "status": status, "value": value, "fix": fix}


def _macos(n: int, ver: str) -> dict:
    label = "macOS 판"
    if not ver:
        return _item("macos", n, label, "bad", "macOS 가 아닙니다", "75 streams of music 은 macOS 에서만 돕니다.")
    try:
        major = int(ver.split(".")[0])
    except ValueError:
        major = 0
    if major >= MACOS_MIN:
        return _item("macos", n, label, "ok", f"macOS {ver}")
    return _item("macos", n, label, "bad", f"macOS {ver}", f"재생 엔진은 macOS {MACOS_MIN} 이상에서 돕니다. macOS 를 올리세요.")


def _engine(n: int, eng: dict) -> dict:
    label = "재생 엔진"
    if eng.get("fake"):
        return _item("engine", n, label, "ok", "가짜 장치로 시험 중(소리를 내지 않음)")
    if not eng.get("built"):
        return _item("engine", n, label, "bad", "빌드되지 않음",
                     "터미널에서 tools/run.sh 로 켜면 빌드합니다. Xcode Command Line Tools(swift)가 있어야 합니다: xcode-select --install")
    if not eng.get("connected"):
        return _item("engine", n, label, "bad", "빌드됨 · 돌고 있지 않음",
                     "설정 › 대하여의 서버 기록을 보고, 설정의 «서버 다시 켜기»나 tools/run.sh 로 다시 켜세요.")
    return _item("engine", n, label, "ok", "돌고 있음" + (f" · 판 {eng['version']}" if eng.get("version") else ""))


def _device(n: int, cfg, devices: dict) -> dict:
    label = "출력 장치"
    if not cfg.output_device:
        return _item("device", n, label, "bad", "고르지 않음", "설정 › 오디오 «출력 장치»에서 USB DAC 등을 고르세요.")
    name = cfg.output_device_name or cfg.output_device
    if not devices.get("ok"):
        return _item("device", n, label, "bad", f"«{name}» — 연결됐는지 알 수 없음",
                     devices.get("detail") or "재생 엔진이 돌고 있어야 장치를 볼 수 있습니다.")
    hit = next((d for d in devices.get("devices") or [] if d.get("uid") == cfg.output_device), None)
    if not hit:
        return _item("device", n, label, "bad", f"«{name}» — 지금 연결돼 있지 않음",
                     "장치를 켜거나 USB 를 연결하세요. 다른 장치를 쓰려면 설정 › 오디오에서 고르세요.")
    return _item("device", n, label, "ok", f"«{hit.get('name') or name}» 연결됨")


def _library(n: int, cfg, check: Callable[[str], tuple[int, dict]]) -> dict:
    label = "음원 폴더"
    if not cfg.library_root:
        return _item("library", n, label, "bad", "정하지 않음", "설정 › 저장장치 «음원 폴더»에서 «폴더 고르기»로 정하세요.")
    _, r = _cached(f"lib:{cfg.library_root}", lambda: check(cfg.library_root))
    shown = r.get("display") or cfg.library_root
    if not r.get("ok"):
        return _item("library", n, label, "bad", f"{shown} — {r.get('why') or '읽지 못함'}", r.get("fix") or "")
    cnt = f"음원 파일 {r['audio']:,}개{' 넘음' if r.get('more') else ''}"
    return _item("library", n, label, "ok", f"{shown} · 읽을 수 있음 · {cnt}" + (f" · {r['note']}" if r.get("note") else ""),
                 r.get("fix") or "")


def _scan(n: int, cfg, tracks: int) -> dict:
    label = "음원 목록 읽기"
    st = scanner.STATE
    if st.running:
        return _item("scan", n, label, "skip", f"읽는 중 — {st.done:,} / {st.total:,}개" if st.total else "읽는 중",
                     "다 읽을 때까지 기다리세요(재생은 그대로입니다).")
    if st.error:
        return _item("scan", n, label, "bad", f"실패: {st.error}", "설정 › 라이브러리에서 «다시 읽기»를 누르세요.")
    if tracks:
        return _item("scan", n, label, "ok", f"곡 {tracks:,}개" + (f" · 읽지 못한 파일 {st.skipped_total:,}개" if st.skipped_total else ""))
    if not cfg.library_root:
        return _item("scan", n, label, "bad", "아직 곡이 없음", "먼저 음원 폴더를 정하세요.")
    return _item("scan", n, label, "bad", "아직 곡이 없음", "설정 › 저장장치의 «읽기 시작»을 누르세요.")


def _ffmpeg(n: int, cfg) -> dict:
    label = "ffmpeg(선택)"
    if media.ffmpeg_path():
        return _item("ffmpeg", n, label, "ok", "있음 — 파일 스펙트럼과 음량 재기에 씁니다")
    if not cfg.show_spectrum:
        return _item("ffmpeg", n, label, "skip", "없음 · 스펙트럼을 꺼 둠",
                     "«음량 재기»(설정 › 라이브러리)를 쓰려면 Homebrew 로 설치하세요: brew install ffmpeg.")
    return _item("ffmpeg", n, label, "bad", "없음 — 스펙트럼을 그리지 못하고 음량을 재지 못합니다",
                 "Homebrew 로 설치하세요: brew install ffmpeg. 쓰지 않으려면 설정 › 오디오 «스펙트럼»을 끄세요. 재생에는 쓰지 않습니다.")


def _apple_music(n: int, cfg, ready: bool) -> dict:
    label = "Apple Music 앱 연결(선택)"
    if not cfg.use_apple_music:
        return _item("applemusic", n, label, "skip", "쓰지 않음", "쓰려면 설정 › 서비스 «Apple Music 앱»을 켜세요.")
    if not ready:
        return _item("applemusic", n, label, "bad", "켰지만 이 컴퓨터에서 쓸 수 없음", "Apple Music 앱은 macOS 에서만 씁니다.")
    return _item("applemusic", n, label, "ok", "켬",
                 "처음 쓸 때 macOS 가 «음악 앱 제어»(자동화) 허락을 묻습니다. 허락해야 75 가 Music 앱에 물을 수 있습니다. "
                 "거절했으면 시스템 설정 › 개인정보 보호 및 보안 › 자동화에서 켜세요.")


def _services(n: int, cfg, ai: dict) -> list[dict]:
    out = []
    if not cfg.use_musicbrainz:
        out.append(_item("musicbrainz", n, "곡 이야기 — MusicBrainz", "skip", "꺼 둠"))
    elif cfg.contact:
        out.append(_item("musicbrainz", n, "곡 이야기 — MusicBrainz", "ok", "켬 · 연락처 있음"))
    else:
        out.append(_item("musicbrainz", n, "곡 이야기 — MusicBrainz", "ok", "켬 · 연락처 없음",
                         "설정 › 서비스 «MusicBrainz 연락처»에 이메일을 넣으면 MusicBrainz 가 요청을 덜 거절합니다(권장)."))
    if not cfg.use_discogs:
        out.append(_item("discogs", n, "곡 이야기 — Discogs", "skip", "꺼 둠"))
    elif cfg.discogs_token:
        out.append(_item("discogs", n, "곡 이야기 — Discogs", "ok", "켬 · 토큰 있음"))
    else:
        out.append(_item("discogs", n, "곡 이야기 — Discogs", "bad", "켬 · 토큰 없음 — Discogs 에 묻지 않습니다",
                         "설정 › 서비스 «Discogs 개인 토큰»에 넣으세요(discogs.com › Settings › Developers). 쓰지 않으려면 끄세요."))
    label = "곡 이야기 — AI 해설"
    if not cfg.use_ai:
        out.append(_item("ai", n, label, "skip", "꺼 둠"))
    elif not ai.get("backend"):
        out.append(_item("ai", n, label, "skip", "AI 연결을 고르지 않음", story.NO_BACKEND))
    elif ai.get("ready"):
        via = " · ".join(x for x in (ai.get("name"), ai.get("model"), ai.get("via")) if x)
        out.append(_item("ai", n, label, "ok", via,
                         "실제로 되는지는 설정 › 서비스의 «연결 시험»으로 확인하세요(요금이 조금 붙을 수 있습니다)."))
    else:
        out.append(_item("ai", n, label, "bad", ai.get("name") or "AI 연결", ai.get("why") or ""))
    return out


def _access(n: int, cfg) -> dict:
    label = "접속 범위·비밀번호"
    saved = config.saved().get("listen_host")
    later = " (저장한 «여는 범위»는 서버를 다시 켜야 적용됩니다)" if saved and saved != cfg.listen_host else ""
    if not settings.open_to_lan(cfg):
        return _item("access", n, label, "ok", "이 맥에서만 열림" + later)
    if cfg.access_password:
        return _item("access", n, label, "ok", "집 안 다른 기기에서도 열림 · 비밀번호 있음" + later)
    return _item("access", n, label, "bad", "집 안 다른 기기에서도 열림 · 비밀번호 없음 — 같은 네트워크의 누구나 열 수 있습니다" + later,
                 "설정 › 보안에서 «접속 비밀번호»를 정하거나 «여는 범위»를 «이 맥에서만»으로 바꾸세요.")


def _backup(n: int, cfg) -> dict:
    label = "자동 백업(권장)"
    if cfg.backup_auto:
        return _item("backup", n, label, "ok", f"켬 — {cfg.backup_every_days}일마다")
    return _item("backup", n, label, "bad", "꺼 둠",
                 "설정 › 백업에서 «자동 백업»을 켜 두면 설정·들은 기록·곡 이야기를 잃지 않습니다(음원 파일은 백업하지 않습니다).")


def _switchers(n: int, procs: list[str] | None) -> dict:
    label = "레이트를 바꾸는 다른 앱"
    if procs is None:
        return _item("switcher", n, label, "skip", "프로그램 목록을 읽지 못함")
    found = [s for s in SWITCHERS if any(p == s or p.startswith(s) for p in procs)]
    if found:
        return _item("switcher", n, label, "bad", f"{', '.join(found)} 가 돌고 있음",
                     "장치 레이트를 바꾸는 앱이 둘이면 서로 부딪힙니다. 75 를 쓰는 동안에는 끄세요.")
    return _item("switcher", n, label, "ok", "없음(LosslessSwitcher 가 돌고 있지 않음)")


def _music_prefs(n: int, cfg) -> dict:
    label = "Music 앱 재생 설정"
    if not cfg.use_apple_music:
        return _item("musicprefs", n, label, "skip", "Apple Music 앱을 쓰지 않음")
    return _item("musicprefs", n, label, "manual", "직접 확인 — Music › 설정 › 재생", amdirect.PREFS_FIX)


def run(cfg, *, engine: dict, devices: Callable[[], dict], tracks: int, apple_ready: bool,
        ai: Callable[[], dict] = story.ai_ready, procs: Callable[[], list[str] | None] = process_names,
        mac: Callable[[], str] = mac_version, check: Callable[[str], tuple[int, dict]] = settings.library_check) -> dict:
    """점검표 전부. engine: 설정 › 대하여의 엔진 줄(main._engine_about), devices: 출력 장치 목록(main.output_devices)."""
    items = [
        _macos(1, mac()),
        _engine(2, engine),
        _device(3, cfg, devices()),
        _library(4, cfg, check),
        _scan(5, cfg, tracks),
        _ffmpeg(6, cfg),
        _apple_music(7, cfg, apple_ready),
        *_services(8, cfg, ai() if cfg.use_ai else {}),
        _access(9, cfg),
        _backup(10, cfg),
        _switchers(11, _cached("procs", procs)),
        _music_prefs(12, cfg),
    ]
    count = {k: sum(1 for x in items if x["status"] == k) for k in ("ok", "bad", "skip", "manual")}
    return {"items": items, "count": count, "at": time.time()}
