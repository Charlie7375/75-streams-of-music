"""Apple Music 이 실제로 내보내는 형식 — macOS 시스템 기록(unified log)에서 읽는다(0.3.1, 2026-12-17).

AppleScript 가 알려 주는 곡의 kind·bit rate·sample rate 는 보관함에 적힌 값이라, 구독 곡은 Music 설정이 «무손실»이어도
«Apple Music AAC 오디오 파일 · 256»으로 나오고 sample rate 도 곡 첫머리 1~2초는 44100 이다. 실제로 흘러나오는 형식은
Music 이 시스템 기록에 남기는 두 줄에 있다(이 맥 macOS 26.6 에서 `/usr/bin/log show` 로 읽어 확인, 메시지 수준 Default):

 1. subsystem com.apple.Music · category ampplay
    «play> cm>> mediaFormatinfo '<private>' , songEnhanced, audioCapabilities: 0x0 -> 0x4, 0x0 -> 0x4, asbdFormatID = qlac,
     sdFormatID = alac, lossless, asbdNumChannels = 2, sdNumChannels = 2, sdBitDepth = 16 bit, asbdSampleRate = 44.1 kHz,
     is not rendering spatial audio»
    손실(AAC) 때: «… asbdFormatID = qaac, stereo (lossy), asbdNumChannels = 2, asbdSampleRate = 44.1 kHz, is not rendering spatial audio»
    (sd… 칸이 없는 무손실 줄도 있다: «asbdFormatID = qlac, lossless, asbdNumChannels = 2, asbdSampleRate = 44.1 kHz, …»)
 2. subsystem com.apple.amp.mediaplaybackcore · category PlaybackEvents
    «|2026-12-17 09:21:24.281+0900 mus:… activeFormat: tier: Lossless; groupID: audio-alac-stereo-44100-16; bitDepth: 16-bit;
     sampleRate: 44khz; codec: alac; channels: 2; layout: Stereo; stableVariantID: …»
    읽어 본 tier: Lossless(44100-16·44100-24·48000-24), HighResolutionLossless(96000-24·192000-24),
    HighQualityStereo(«bitrate: 256kbps; groupID: audio-stereo-256; codec: aac» — 레이트·비트 칸 없음).

아직 줄을 읽어 보지 못한 경우: 공간 음향(Dolby Atmos)으로 렌더할 때, 88.2k·176.4k, 보관함의 로컬 파일·내려받은 곡을 틀 때.
모양을 지어내지 않는다 — 못 가리는 칸은 None(알 수 없음). 공간 음향은 «is rendering spatial audio» 그대로일 때만 참으로 본다(미확인).

Watcher 는 Apple Music 이 소스일 때만 `/usr/bin/log stream` 을 자식 프로세스로 띄워 두 줄만 받는다(predicate 로 Music 의
그 두 줄만 — 다른 기록은 받지 않는다). 켤 때 `log show --last 20m` 으로 방금 것을 한 번 채운다. 죽으면 다시 띄운다.
곡 식별자(mus:…·stableVariantID·'<private>')는 읽자마자 버리고 형식 값만 둔다. zsh 에서는 `log` 가 셸 내장이라 늘 전체 경로를 쓴다.
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import re
import subprocess
import threading
import time
from collections import deque
from typing import Callable

log = logging.getLogger("1975.amformat")

LOG_BIN = "/usr/bin/log"
PREDICATE = ('process == "Music" AND ((subsystem == "com.apple.Music" AND category == "ampplay" AND eventMessage CONTAINS "asbdFormatID")'
             ' OR (subsystem == "com.apple.amp.mediaplaybackcore" AND category == "PlaybackEvents" AND eventMessage CONTAINS "activeFormat:"))')
BACKFILL = "20m"           # 켤 때 채우는 기간(지금 곡이 그 안에 시작했으면 형식을 안다)
PAIR = 1.0                 # 두 줄(ampplay·PlaybackEvents)을 한 곡의 것으로 묶는 시간(초). 실제로는 0.1초 안에 함께 찍힌다
KEEP = 64                  # 들고 있는 줄 수

_KHZ = {"44": 44100, "48": 48000, "88": 88200, "96": 96000, "176": 176400, "192": 192000}


def _hz(text: str) -> int | None:
    """«44.1 kHz»·«48.0 kHz» → 44100·48000. «44khz»(줄임)는 표에서 정확한 Hz 로."""
    m = re.fullmatch(r"\s*([\d.]+)\s*khz\s*", text or "", re.I)
    if not m:
        return None
    v = m.group(1)
    if "." in v:
        return int(round(float(v) * 1000)) or None
    return _KHZ.get(v)


def parse(msg: str) -> dict | None:
    """Music 기록 한 줄 → {src, lossless, codec, bits, rate, channels, spatial, kbps, tier}. 형식 줄이 아니면 None.
    모르는 칸은 None. 곡 식별자는 돌려주지 않는다."""
    if not msg:
        return None
    if "asbdFormatID" in msg:
        f = {"src": "ampplay", "tier": None, "kbps": None}
        fid = (re.search(r"asbdFormatID = (\w+)", msg) or [None, ""])[1]
        sd = (re.search(r"sdFormatID = (\w+)", msg) or [None, ""])[1]
        if re.search(r",\s*lossless\s*,", msg):
            f["lossless"] = True
        elif "(lossy)" in msg:
            f["lossless"] = False
        else:
            f["lossless"] = None
        f["codec"] = {"alac": "ALAC", "flac": "FLAC"}.get(sd.lower()) or {"qlac": "ALAC", "qaac": "AAC"}.get(fid.lower())
        m = re.search(r"sdBitDepth = (\d+) bit", msg)
        f["bits"] = int(m.group(1)) if m else None
        m = re.search(r"asbdSampleRate = ([\d.]+ kHz)", msg)
        f["rate"] = _hz(m.group(1)) if m else None
        m = re.search(r"asbdNumChannels = (\d+)", msg)
        f["channels"] = int(m.group(1)) if m else None
        f["spatial"] = False if "is not rendering spatial audio" in msg else (True if "is rendering spatial audio" in msg else None)
        return f
    if "activeFormat:" in msg:
        body = msg.split("activeFormat:", 1)[1]
        kv = {}
        for part in body.split(";"):
            k, sep, v = part.partition(":")
            if sep:
                kv[k.strip()] = v.strip()
        tier, codec, group = kv.get("tier") or "", (kv.get("codec") or "").lower(), kv.get("groupID") or ""
        f = {"src": "active", "tier": tier or None}
        f["lossless"] = (True if tier in ("Lossless", "HighResolutionLossless")
                         else False if tier == "HighQualityStereo" or codec == "aac" else None)
        f["codec"] = {"alac": "ALAC", "aac": "AAC", "flac": "FLAC"}.get(codec)
        g = re.search(r"-(\d{4,6})-(\d{1,2})$", group)
        m = re.fullmatch(r"(\d+)-bit", kv.get("bitDepth") or "")
        f["bits"] = int(g.group(2)) if g else (int(m.group(1)) if m else None)
        f["rate"] = int(g.group(1)) if g else _hz(kv.get("sampleRate") or "")
        m = re.fullmatch(r"(\d+)kbps", kv.get("bitrate") or "")
        f["kbps"] = int(m.group(1)) if m else None
        ch = kv.get("channels") or ""
        f["channels"] = int(ch) if ch.isdigit() else None
        f["spatial"] = False if kv.get("layout") == "Stereo" else None
        return f
    return None


def _k(hz) -> str:
    k = hz / 1000
    return f"{int(k)}k" if k == int(k) else f"{k:.3f}".rstrip("0").rstrip(".") + "k"


def text(f: dict | None) -> str:
    """사람이 읽는 한 토막: «무손실 16bit/44.1k ALAC» · «손실 압축 44.1k AAC 256kbps» · 공간 음향이면 « · 공간 음향»."""
    if not f:
        return ""
    rate_k = _k
    body = " ".join(x for x in ("/".join(x for x in (f"{f['bits']}bit" if f.get("bits") else "",
                                                       rate_k(f["rate"]) if f.get("rate") else "") if x),
                                f.get("codec") or "", f"{f['kbps']}kbps" if f.get("kbps") and f.get("lossless") is not True else "") if x)
    head = {True: "무손실", False: "손실 압축", None: "형식"}[f.get("lossless")]
    out = f"{head} {body}".strip()
    return out + (" · 공간 음향" if f.get("spatial") else "")


def _epoch(ts: str) -> float | None:
    try:
        return dt.datetime.strptime(ts, "%Y-%m-%d %H:%M:%S.%f%z").timestamp()
    except (TypeError, ValueError):
        return None


class Watcher:
    """Music 기록에서 형식 줄을 받아 시각과 함께 들고 있다. 시각은 서버의 time.monotonic 으로 바꿔 둔다(amdirect 와 같은 시계).
    want(True) 동안만 `log stream` 을 띄운다. 시험은 spawn·run 을 갈아 끼우거나 feed 로 줄을 넣는다."""

    def __init__(self, clock: Callable = time.monotonic, wall: Callable = time.time, spawn: Callable | None = None,
                 run: Callable | None = None, log_bin: str = LOG_BIN, retry: float = 5.0, live: bool = True):
        self.clock, self.wall = clock, wall
        self.spawn = spawn or (lambda args: subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                                             stdin=subprocess.DEVNULL, text=True, bufsize=1))
        self.run = run or (lambda args: subprocess.run(args, capture_output=True, text=True, timeout=20).stdout)
        self.log_bin, self.retry = log_bin, retry
        self.live = live                   # False: log 프로세스를 띄우지 않는다(가짜 Music 이 feed 로 줄을 넣는 시험 서버·시험)
        self.lock = threading.Lock()
        self.events: deque = deque(maxlen=KEEP)
        self._want = False
        self._gen = 0
        self._proc = None
        self.state = {"running": False, "starts": 0, "error": None, "last": None}

    # ---------------- 들어오는 줄
    def feed(self, t: float, msg: str, epoch: float | None = None) -> dict | None:
        """줄 하나(시각 t 는 monotonic). 형식 줄이면 담고 돌려준다. 같은 줄(같은 시각·같은 종류)은 한 번만."""
        f = parse(msg)
        if not f:
            return None
        f["t"] = float(t)
        f["epoch"] = epoch if epoch is not None else self.wall() - (self.clock() - float(t))
        with self.lock:
            if any(abs(e["t"] - f["t"]) < 0.002 and e["src"] == f["src"] for e in self.events):
                return None
            self.events.append(f)
            self.events = deque(sorted(self.events, key=lambda e: e["t"]), maxlen=KEEP)
            self.state["last"] = f["t"]
        return f

    def feed_ndjson(self, line: str) -> dict | None:
        """`log stream|show --style ndjson` 의 한 줄. JSON 이 아닌 줄(«Filtering the log data …»)·형식 아닌 줄은 None."""
        try:
            d = json.loads(line)
        except ValueError:
            return None
        if not isinstance(d, dict) or not d.get("eventMessage"):
            return None
        ep = _epoch(d.get("timestamp") or "")
        if ep is None:
            return None
        return self.feed(self.clock() - (self.wall() - ep), d["eventMessage"], ep)

    # ---------------- 고르기
    def find(self, lo: float, hi: float | None = None) -> dict | None:
        """lo ≤ 시각 ≤ hi 인 줄 가운데 마지막 것. 같은 때(PAIR 초 안)의 다른 종류 줄로 빈 칸을 채운다(무손실 여부가 맞을 때만).
        {lossless, codec, bits, rate, channels, spatial, kbps, tier, t, epoch, clock(HH:MM:SS), text} 또는 None."""
        hi = self.clock() if hi is None else hi
        with self.lock:
            cand = [e for e in self.events if lo <= e["t"] <= hi]
            if not cand:
                return None
            last = cand[-1]
            out = dict(last)
            for e in reversed(cand[:-1]):
                if e["src"] == last["src"] or last["t"] - e["t"] > PAIR:
                    continue
                if None not in (e.get("lossless"), last.get("lossless")) and e["lossless"] != last["lossless"]:
                    continue
                for k in ("lossless", "codec", "bits", "rate", "channels", "spatial", "kbps", "tier"):
                    if out.get(k) is None and e.get(k) is not None:
                        out[k] = e[k]
                break
        out.pop("src", None)
        out["clock"] = time.strftime("%H:%M:%S", time.localtime(out["epoch"])) if out.get("epoch") else ""
        out["text"] = text(out)
        return out

    # ---------------- log stream 자식 프로세스
    def want(self, on: bool) -> None:
        """Apple Music 이 소스가 되면 켜고, 아니면 끈다(amdirect.Direct.source 가 부른다)."""
        with self.lock:
            if on == self._want:
                return
            self._want = on
            self._gen += 1
            gen = self._gen
        if on and self.live:
            threading.Thread(target=self._loop, args=(gen,), name="am-format", daemon=True).start()
        else:
            self._kill()

    def stop(self) -> None:
        self.want(False)

    def _kill(self) -> None:
        p = self._proc
        if p is not None:
            try:
                p.terminate()
            except OSError:
                pass

    def _live(self, gen: int) -> bool:
        return self._want and self._gen == gen

    def _loop(self, gen: int) -> None:
        """한 번 켤 때 하나(gen). 끄거나 다시 켜면(gen 이 바뀌면) 자기 log 프로세스를 끄고 끝난다. 죽으면 retry 초 뒤 다시 띄운다."""
        first, fails = True, 0
        while self._live(gen):
            t_start = time.monotonic()
            try:
                proc = self.spawn([self.log_bin, "stream", "--style", "ndjson", "--predicate", PREDICATE])
            except OSError as e:
                self.state.update(running=False, error=f"log stream 을 띄우지 못했습니다: {e}")
                if not fails:
                    log.warning("Music 형식 기록: %s", self.state["error"])
                proc = None
            if proc is not None:
                self._proc = proc
                self.state.update(running=True, starts=self.state["starts"] + 1, error=None)
                if first:
                    log.info("Music 형식 기록 읽기 시작(log stream, pid %s)", getattr(proc, "pid", "?"))
                    first = False
                    self._backfill()       # 띄운 뒤에 채운다(그 사이 줄을 놓치지 않게 — 같은 줄은 feed 가 한 번만 담는다)
                try:
                    for line in proc.stdout:
                        if not self._live(gen):
                            break
                        self.feed_ndjson(line)
                except (OSError, ValueError):
                    pass
                try:
                    proc.terminate()
                except OSError:
                    pass
                try:
                    proc.wait(timeout=2)
                except Exception:
                    pass
                if self._proc is proc:
                    self._proc = None
                    self.state["running"] = False
            if self._live(gen):
                # 곧바로 다시 죽으면 기다림을 늘린다(최대 60초) — 기록이 경고로 넘치지 않게 첫 번째만 경고
                fails = 0 if time.monotonic() - t_start > 30 else fails + 1
                delay = min(self.retry * (2 ** min(max(fails - 1, 0), 4)), 60.0)
                self.state["error"] = self.state["error"] or "log stream 이 끝났습니다 — 다시 띄웁니다"
                (log.warning if fails <= 1 else log.debug)("Music 형식 기록: log stream 이 끝나 %g초 뒤 다시 띄웁니다", delay)
                end = time.monotonic() + delay
                while self._live(gen) and time.monotonic() < end:
                    time.sleep(0.05)
        if self._gen == gen:
            log.info("Music 형식 기록 읽기 멈춤")

    def _backfill(self) -> None:
        try:
            out = self.run([self.log_bin, "show", "--last", BACKFILL, "--style", "ndjson", "--predicate", PREDICATE])
        except (OSError, subprocess.SubprocessError) as e:
            log.warning("Music 형식 기록: 방금 것을 채우지 못했습니다: %s", str(e)[:200])
            return
        for line in (out or "").splitlines():
            self.feed_ndjson(line)

    def status(self) -> dict:
        return {"running": self.state["running"], "starts": self.state["starts"], "error": self.state["error"],
                "want": self._want, "events": len(self.events)}
