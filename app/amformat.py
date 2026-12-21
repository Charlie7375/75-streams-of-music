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

누구의 줄인가(0.5.9, 실제 기록으로 확인): 줄에 붙은 «곡 번호»로 가른다.
 - activeFormat 줄 바로 앞에는 언제나 «AUDIO CHANGE <대기열 번호> <곡 번호>» 줄이 같은 시각으로 있다(432/432).
 - 곡이 시작하면 «ITEM BEGIN <대기열 번호> <곡 번호>» 줄과 그 곡의 «title:»·«identifiers: (… persistentID=…)» 줄이 찍힌다.
   이 번호는 AppleScript 의 database ID 가 아니다. persistentID(부호 있는 64비트 수)를 16진수로 바꾸면 AppleScript 의
   persistent ID 와 같다 — 그것으로 앱이 알려 주는 곡과 잇고, 없으면 제목과 시작 시각으로 잇는다(Tracker._item).
 - 번호가 지금 곡이면 언제 찍혔든 지금 곡의 형식이다. 다른 번호면 그 곡의 것으로 두었다가 그 곡이 시작할 때 쓴다.
   Music 은 다음 곡을 한참(1~2분) 앞서 열기도 하고, 곡이 시작하고 1~2초 만에 열기도 한다. 때만 보고는 가를 수 없다.
 - ampplay 줄에는 번호가 없다. 0.25초 안에 짝인 PlaybackEvents 줄이 있으면 그 번호, 없으면 2초 안에 앞서 찍힌
   «ITEM CONFIG BEGIN <번호>»(Music 이 그 곡을 여는 줄)의 번호로 본다(Watcher._owner). 번호 있는 줄이 언제나 이긴다.
 - 번호를 모르면 예전처럼 때로 가른다(amdirect.stream_format). 다른 곡의 번호가 붙은 줄은 이때도 빼고 본다.
 - PlaybackEvents 줄의 색 표시(🟩·🟧·⬜️·🟥)는 재생기의 상태(재생 중·기다리는 중·멈춤·모름)다. 누구의 줄인지 말해 주지 않으므로 읽지 않는다.
 - PlaybackEvents 줄은 새로 틀 때 몇 초(길면 8초) 늦게 한꺼번에 나오기도 한다. 그래서 줄 머리에 적힌 시각을 쓴다.

Watcher 는 Apple Music 이 소스일 때만 `/usr/bin/log stream` 을 자식 프로세스로 띄워 위의 줄만 받는다(PREDICATE — Music 의
다른 기록은 받지 않는다). 켤 때 `log show --last 20m` 으로 방금 것을 한 번 채운다. 죽으면 다시 띄운다.
형식 값과, 누구의 줄인지 가르는 데 쓰는 것(곡 번호·제목·persistentID)만 메모리에 둔다 — 저장하지 않고 persistentID 는 기록에도
남기지 않는다. 그 밖의 식별자(mus:…·stableVariantID·'<private>')는 읽자마자 버린다. zsh 에서는 `log` 가 셸 내장이라 늘 전체 경로를 쓴다.
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import re
import subprocess
import threading
import time
import unicodedata
from collections import OrderedDict
from typing import Callable

log = logging.getLogger("1975.amformat")

LOG_BIN = "/usr/bin/log"
# 좁게 받는다: Music 은 20초에 1만 줄 남짓을 찍는다. 아래 줄은 곡마다 열 줄 안팎이다(실제 3시간에 160줄)
_EVENTS = ("activeFormat:", "AUDIO CHANGE", "ITEM BEGIN", "ITEM CONFIG BEGIN", " title: ", "identifiers: (")
PREDICATE = ('process == "Music" AND ((subsystem == "com.apple.Music" AND category == "ampplay" AND eventMessage CONTAINS "asbdFormatID")'
             ' OR (subsystem == "com.apple.amp.mediaplaybackcore" AND ((category == "PlaybackEvents" AND ('
             + " OR ".join(f'eventMessage CONTAINS "{x}"' for x in _EVENTS)
             + ')) OR (category == "Playback" AND eventMessage CONTAINS "receive queue item"))))')
BACKFILL = "20m"           # 켤 때 채우는 기간(지금 곡이 그 안에 시작했으면 형식을 안다)
PAIR = 1.0                 # 두 줄(ampplay·PlaybackEvents)의 빈 칸을 서로 채우는 시간(초). 실제로는 0.1초 안에 함께 찍힌다
TIGHT = 0.25               # 곡 번호를 물려받는 짝은 더 좁게(초). 짝은 3ms 안팎이고, 남남인 두 줄이 0.48초 사이로 찍힌 일이 있다(12-21)
OPENED = 2.0               # ITEM CONFIG BEGIN 뒤 이 초 안의 짝 없는 ampplay 줄은 그 곡을 연 줄이다(실측 0.24~0.77초)
KEEP = 200                 # 들고 있는 형식 줄 수
KEEP_ITEMS = 80            # 들고 있는 곡 번호 수
OWN = 1.5                  # 곡이 시작한 뒤 이 초 안에 찍힌 줄은 그 곡 자신의 형식이다(그 뒤의 줄은 미리 연 다음 곡의 것) — 번호를 모를 때
BEGIN_NEAR = 3.0           # ITEM BEGIN 이 앱 위치로 어림한 곡 시작에서 이 초 안이면 그 곡의 것으로 본다

_KHZ = {"44": 44100, "48": 48000, "88": 88200, "96": 96000, "176": 176400, "192": 192000}
_STAMP = re.compile(r"\|(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\.\d+[+-]\d{4}) ")        # PlaybackEvents 줄 머리의 시각
_HEAD = re.compile(r"\b(AUDIO CHANGE|ITEM BEGIN|ITEM CONFIG BEGIN)\s+(\d+)\s+(\d+)\b")
_HEADS = {"AUDIO CHANGE": "change", "ITEM BEGIN": "begin", "ITEM CONFIG BEGIN": "config"}
_QUEUED = re.compile(r"receive queue item .*?item=<[^>]*>\s*\((\d+)::(\d+)[^)]*\)\s?(.*)", re.S)
_TITLE = re.compile(r"\stitle: (.*)", re.S)
_PID = re.compile(r"\bpersistentID=(-?\d+)")
_FILL = ("lossless", "codec", "bits", "rate", "channels", "spatial", "kbps", "tier")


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
    모르는 칸은 None. 곡 식별자는 돌려주지 않는다(누구의 줄인지는 앞줄의 곡 번호로 — mark·Watcher.feed)."""
    if not msg:
        return None
    if "asbdFormatID" in msg:
        f = {"src": "ampplay", "tier": None, "kbps": None}
        fid = (re.search(r"asbdFormatID = (\w+)", msg) or [None, ""])[1]
        sd = (re.search(r"sdFormatID = (\w+)", msg) or [None, ""])[1]
        if re.search(r",\s*(?:high res )?lossless\s*,", msg):
            f["lossless"] = True
        elif "(lossy)" in msg:
            f["lossless"] = False
        else:
            f["lossless"] = None
        f["codec"] = {"alac": "ALAC", "flac": "FLAC"}.get(sd.lower()) or {"qlac": "ALAC", "qaac": "AAC"}.get(fid.lower())
        m = re.search(r"sdBitDepth = (\d+) bit", msg)
        f["bits"] = int(m.group(1)) if m else None
        m = re.search(r"asbdSampleRate = ([\d.]+ kHz)", msg)
        # asbd 는 아직 AAC 인데 sd 는 무손실: AAC 로 먼저 열었다 무손실로 바꾸는 순간의 줄이다. 레이트 칸은 앞 AAC 의 것이라 버린다
        # (12-21 실제 예: 이 줄은 48.0 kHz, 짝인 activeFormat 줄은 96kHz — 0.5.9)
        f["rate"] = _hz(m.group(1)) if m and not (fid.lower() == "qaac" and sd.lower() in ("alac", "flac")) else None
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


def mark(msg: str) -> dict | None:
    """곡 번호가 든 줄 → {kind, item, title, pid}(0.5.9). kind: change(AUDIO CHANGE — 바로 뒤 activeFormat 줄의 임자)·begin(ITEM BEGIN)·
    config(ITEM CONFIG BEGIN — 그 곡을 여는 중)·queued(다음에 틀 곡을 받음, 제목 포함)·title·ids(ITEM BEGIN 바로 뒤의 제목·식별자 줄).
    item 은 «대기열 번호:곡 번호». pid 는 AppleScript 의 persistent ID 와 같은 16진수 16자. 그 밖의 줄은 None."""
    m = _HEAD.search(msg or "")
    if m:
        return {"kind": _HEADS[m.group(1)], "item": f"{m.group(2)}:{m.group(3)}"}
    if "receive queue item" in (msg or ""):
        m = _QUEUED.search(msg)
        return {"kind": "queued", "item": f"{m.group(1)}:{m.group(2)}", "title": m.group(3).strip()} if m else None
    if "identifiers: (" in (msg or ""):
        m = _PID.search(msg)
        return {"kind": "ids", "pid": f"{int(m.group(1)) & 0xFFFFFFFFFFFFFFFF:016X}"} if m else None
    m = _TITLE.search(msg or "")
    return {"kind": "title", "title": m.group(1).strip()} if m else None


def _norm(title: str | None) -> str:
    return " ".join(unicodedata.normalize("NFC", title or "").split()).casefold()


def same_title(a: str | None, b: str | None) -> bool:
    """기록의 제목과 앱이 알려 준 제목이 같은가. 한쪽이 잘렸으면(«…» 로 끝나거나 60자가 넘는 앞토막) 앞부분만 견준다."""
    a, b = _norm(a), _norm(b)
    if not a or not b:
        return False
    if a == b:
        return True
    for x, y in ((a, b), (b, a)):
        cut = next((x[:-len(e)].rstrip() for e in ("…", "...") if x.endswith(e)), "")
        if (len(cut) >= 8 and y.startswith(cut)) or (len(x) >= 60 and y.startswith(x)):
            return True
    return False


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


def _agree(a: dict, b: dict) -> bool:
    """두 줄이 같은 형식을 말하나(모르는 칸은 따지지 않는다)."""
    return all(a.get(key) == b.get(key) for key in ("lossless", "rate") if None not in (a.get(key), b.get(key)))


def _fill(out: dict, e: dict) -> None:
    """out 의 빈 형식 칸을 짝 줄 e 의 값으로 채운다."""
    for key in _FILL:
        if out.get(key) is None and e.get(key) is not None:
            out[key] = e[key]


def _clock(ep: float | None) -> str:
    return time.strftime("%H:%M:%S", time.localtime(ep)) if ep else ""


class Watcher:
    """Music 기록에서 형식 줄과 곡 번호 줄을 받아 시각과 함께 들고 있다. 시각은 서버의 time.monotonic 으로 바꿔 둔다.
    events: 형식 줄(시각 차례. item 은 바로 앞 AUDIO CHANGE 줄의 곡 번호, 없으면 None) · items: 곡 번호 → {title, pid, begins, opened, …}.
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
        self.events: list[dict] = []
        self.items: OrderedDict[str, dict] = OrderedDict()
        self._heads: dict[str, dict] = {}  # 읽는 곳(via)마다 마지막 곡 번호 줄 — 바로 뒤 activeFormat·title·identifiers 줄의 임자
        self._want = False
        self._gen = 0
        self._proc = None
        self.state = {"running": False, "starts": 0, "error": None, "last": None}

    # ---------------- 들어오는 줄
    def feed(self, t: float, msg: str, epoch: float | None = None, via: str = "") -> dict | None:
        """줄 하나(시각 t 는 monotonic). 형식 줄이면 담고 돌려준다. 같은 줄(같은 시각·같은 종류)은 한 번만.
        곡 번호 줄(mark)은 items 에 적고 None. activeFormat 줄에는 바로 앞 AUDIO CHANGE 줄의 번호를 붙인다.
        via: 어디서 읽었나(«stream» 띄워 둔 log stream · «backfill» 켤 때 log show 로 채운 것) — 바로 앞줄은 같은 곳에서 읽은 것끼리만 본다."""
        t = float(t)
        f = parse(msg)
        if not f:
            m = mark(msg)
            if m:
                self._note(t, m, via)
            return None
        f["t"] = t
        f["epoch"] = epoch if epoch is not None else self.wall() - (self.clock() - t)
        with self.lock:
            h = self._heads.get(via)
            f["item"] = h["item"] if f["src"] == "active" and h and h["kind"] == "change" and abs(h["t"] - t) < 0.01 else None
            for e in self.events:
                if abs(e["t"] - t) < 0.002 and e["src"] == f["src"]:
                    e["item"] = e["item"] or f["item"]          # 번호 줄을 못 본 쪽(log show 의 첫 줄 등)이 먼저 담겼다
                    return None
            self.events.append(f)
            self.events.sort(key=lambda e: e["t"])
            del self.events[:-KEEP]
            self.state["last"] = t
        return f

    def _note(self, t: float, m: dict, via: str) -> None:
        """곡 번호 줄 하나를 items 에 적는다."""
        with self.lock:
            kind = m["kind"]
            if kind in ("title", "ids"):
                h = self._heads.get(via)            # ITEM BEGIN 바로 뒤, 같은 시각의 첫 제목·식별자만(플레이리스트 제목 줄도 있다)
                key = "pid" if kind == "ids" else "title"
                r = self.items.get(h["item"]) if h else None
                if not r or h["kind"] != "begin" or abs(h["t"] - t) >= 0.02 or h.get(key):
                    return
                h[key] = m[key]
                if r[key] and not (r[key] == m[key] if key == "pid" else same_title(r[key], m[key])):
                    r = self._item_new(h["item"], h["t"])      # Music 을 다시 켜면 번호가 되풀이된다(12-17 실측): 다른 곡이면 새로 센다
                    r.update(begins=[h["t"]], title=h.get("title") or "")
                r[key] = m[key]
                return
            if kind != "queued":
                self._heads[via] = {"kind": kind, "item": m["item"], "t": t}
            r = self.items.get(m["item"])
            name = r and (r["title"] or r["queued"])
            if r is None or (kind == "queued" and name and t - r["opened"] > 60 and not same_title(name, m["title"])):
                r = self._item_new(m["item"], t)
            self.items.move_to_end(m["item"])
            r["opened"] = max(r["opened"], t)
            if kind == "queued":
                r["queued"], r["queued_at"] = m["title"], max(r["queued_at"] or t, t)
            elif kind in ("begin", "config"):
                xs = r["begins" if kind == "begin" else "configs"]
                if any(abs(x - t) < 0.05 for x in xs):
                    return
                xs.append(t)
                xs.sort()
                del xs[:-8]

    def _item_new(self, item: str, t: float) -> dict:
        r = {"item": item, "born": t, "opened": t, "title": "", "pid": "", "queued": "", "queued_at": None, "begins": [], "configs": []}
        self.items[item] = r
        self.items.move_to_end(item)
        while len(self.items) > KEEP_ITEMS:
            self.items.popitem(last=False)
        return r

    def feed_ndjson(self, line: str, via: str = "") -> dict | None:
        """`log stream|show --style ndjson` 의 한 줄. JSON 이 아닌 줄(«Filtering the log data …»)·형식 아닌 줄은 None.
        PlaybackEvents 줄은 모아 두었다 늦게 나오기도 해서 줄 머리에 적힌 시각을 쓴다(0.5.9)."""
        try:
            d = json.loads(line)
        except ValueError:
            return None
        if not isinstance(d, dict) or not d.get("eventMessage"):
            return None
        ep = _epoch(d.get("timestamp") or "")
        if ep is None:
            return None
        m = _STAMP.match(d["eventMessage"])
        own = _epoch(m.group(1)) if m else None
        if own is not None and -1.0 <= ep - own <= 60.0:
            ep = own
        return self.feed(self.clock() - (self.wall() - ep), d["eventMessage"], ep, via)

    # ---------------- 누구의 줄인가 (아래는 모두 lock 을 쥔 채 부른다)
    def _mate(self, i: int, within: float) -> dict | None:
        """events[i] 와 한 쌍인 다른 종류 줄(ampplay ↔ PlaybackEvents): within 초 안에서 서로 가장 가까운 것."""
        ev = self.events

        def near(n):
            best = None
            for step in (-1, 1):
                x = n + step
                while 0 <= x < len(ev) and abs(ev[x]["t"] - ev[n]["t"]) <= within:
                    if ev[x]["src"] != ev[n]["src"]:
                        if best is None or abs(ev[x]["t"] - ev[n]["t"]) < abs(ev[best]["t"] - ev[n]["t"]):
                            best = x
                        break
                    x += step
            return best
        a = near(i)
        return ev[a] if a is not None and near(a) == i else None

    def _owner(self, i: int) -> tuple[str | None, str]:
        """events[i] 가 어느 곡의 줄인가: (곡 번호 또는 None, 어떻게 알았나).
        num: 번호가 붙은 줄이거나 0.25초 안의 짝(형식이 맞는 것)에 번호가 있다.
        open: 짝 없는 ampplay 줄 — 2초 안에 앞서 Music 이 연 곡(ITEM CONFIG BEGIN), 또는 마지막으로 연 곡이 그때 나오던 곡이면 그 곡."""
        e = self.events[i]
        if e["item"]:
            return e["item"], "num"
        if e["src"] != "ampplay":
            return None, ""
        m = self._mate(i, TIGHT)
        if m and m["item"] and _agree(e, m):
            return m["item"], "num"
        conf = cur = None
        for r in self.items.values():
            for t in r["configs"]:
                if t <= e["t"] + 0.05 and (conf is None or t > conf[0]):
                    conf = (t, r["item"])
            for t in r["begins"]:
                if t <= e["t"] + 0.05 and (cur is None or t > cur[0]):
                    cur = (t, r["item"])
        if conf and (e["t"] - conf[0] <= OPENED or (cur and cur[1] == conf[1])):
            return conf[1], "open"
        return None, ""

    def _out(self, i: int, item: str | None, how: str) -> dict:
        """events[i] 를 바깥에 줄 모양으로: 같은 때(PAIR 초 안)의 다른 종류 줄로 빈 칸을 채운다(무손실 여부·임자가 맞을 때만)."""
        last, ev = self.events[i], self.events
        out = dict(last)
        near = sorted((x for x in range(len(ev)) if ev[x]["src"] != last["src"] and abs(ev[x]["t"] - last["t"]) <= PAIR),
                      key=lambda x: abs(ev[x]["t"] - last["t"]))
        for x in near:
            if None not in (ev[x].get("lossless"), last.get("lossless")) and ev[x]["lossless"] != last["lossless"]:
                continue
            o = self._owner(x)[0]
            if item and o and o != item:
                continue
            _fill(out, ev[x])
            break
        out.pop("src", None)
        out.pop("told", None)
        out.update(item=item, how=how, clock=_clock(out.get("epoch")), text=text(out))
        return out

    # ---------------- 고르기
    def find(self, lo: float, hi: float | None = None, drop=None, told: str = "") -> dict | None:
        """때로 고르기: lo ≤ 시각 ≤ hi 인 줄 가운데 마지막 것.
        drop(번호, 곡 기록) 이 참인 줄은 뺀다(다른 곡의 번호가 붙은 줄). told 가 있으면 뺀 줄마다 한 번 그 말로 기록에 남긴다.
        {lossless, codec, bits, rate, channels, spatial, kbps, tier, item, how, t, epoch, clock(HH:MM:SS), text} 또는 None."""
        hi = self.clock() if hi is None else hi
        notes, out = [], None
        with self.lock:
            for i in range(len(self.events) - 1, -1, -1):
                e = self.events[i]
                if not lo <= e["t"] <= hi:
                    continue
                item, how = self._owner(i)
                if item and drop and drop(item, self.items.get(item) or {}):
                    if told and not e.get("told"):
                        m = self._mate(i, TIGHT)
                        for x in (e, m or e):
                            x["told"] = True
                        o = self._out(i, item, how)
                        notes.append(f"Music 기록 {text(o)}({o['clock']}, 곡 번호 {item})")
                    continue
                if out is None:
                    out = self._out(i, item, how)
                if not told:
                    break
        for n in reversed(notes):
            log.info("%s — %s", n, told)
        return out

    def of_item(self, item: str | None, hi: float | None = None) -> dict | None:
        """번호로 고르기(0.5.9): 그 곡의 줄 가운데 마지막 것 — 곡이 시작하기 한참 전에 미리 열며 찍힌 줄도.
        번호가 붙은 줄(num)이 여는 때로 짐작한 줄(open)을 이긴다. 곡 첫머리에 손실(AAC) 줄이 먼저 찍히고 곧 무손실 줄이 오면
        무손실 줄이 마지막이다(실제 기록에서 늘 이 차례)."""
        if not item:
            return None
        hi = self.clock() if hi is None else hi
        with self.lock:
            r = self.items.get(item)
            born = (r["born"] if r else 0.0) - 5.0        # 번호가 되풀이됐으면 옛 곡의 줄은 보지 않는다
            got = {"num": [], "open": []}
            for i, e in enumerate(self.events):
                if born <= e["t"] <= hi:
                    o, how = self._owner(i)
                    if o == item:
                        got[how].append(i)
            i, how = (got["num"] or [None])[-1], "num"
            j = (got["open"] or [None])[-1]
            if i is None or (j is not None and self.events[i].get("lossless") is False and self.events[j].get("lossless") is True):
                i, how = j, "open"
            if i is None:
                return None
            out = self._out(i, item, how)
            if not out.get("rate"):                    # AAC 의 PlaybackEvents 줄에는 레이트가 없다: 같은 곡의 다른 줄에서
                for x in reversed(got["num"] + got["open"]):
                    if self.events[x].get("lossless") == out.get("lossless") and self.events[x].get("rate"):
                        out["rate"] = self.events[x]["rate"]
                        out["text"] = text(out)
                        break
        return out

    def locate(self, sid: str, title: str, pid: str, start: float, lo: float, taken: dict | None = None) -> str | None:
        """앱이 알려 준 곡(번호 sid·제목·persistent ID, 어림한 시작 start)이 기록의 어느 곡 번호인가. 모르면 None.
        persistent ID 가 양쪽에 있으면 그것만 본다. 없으면 제목 — 제목이 같은 다른 곡이 이어질 수 있어, 이미 다른 곡에 매어 둔
        번호(taken)는 빼고 시작 시각이 가까운 것을 고른다. 시작이 멀면(일시정지한 채 넘겨 둔 곡 등) 기록에서 마지막으로 시작한 곡일 때만."""
        with self.lock:
            begun = [r for r in self.items.values() if r["begins"]]
            if not begun:
                return None
            newest = max(begun, key=lambda r: r["begins"][-1])
            best = None
            for r in begun:
                if pid and r["pid"]:
                    if pid != r["pid"]:
                        continue
                    exact = True
                elif same_title(r["title"] or r["queued"], title) and (taken or {}).get(r["item"], sid) == sid:
                    exact = False
                else:
                    continue
                near = [abs(b - start) for b in r["begins"] if lo - BEGIN_NEAR <= b <= start + BEGIN_NEAR]
                if not near and not (r is newest and (exact or r["begins"][-1] <= start)):
                    continue
                key = (exact, bool(near), -min(near) if near else 0.0, r["begins"][-1])
                if best is None or key > best[0]:
                    best = (key, r["item"])
            return best[1] if best else None

    def next_item(self, item: str | None) -> dict | None:
        """item 이 나오는 동안 Music 이 다음에 틀 곡으로 받아 둔·미리 연 마지막 곡: {item, title, pid} 또는 None."""
        with self.lock:
            cur = self.items.get(item or "")
            if not cur or not cur["begins"]:
                return None
            t = cur["begins"][-1]
            rest = [r for r in self.items.values() if r is not cur and r["opened"] >= t - 5.0 and not (r["begins"] and r["begins"][-1] <= t)]
            begun = [r for r in rest if r["begins"]]           # 기록이 앱의 답보다 앞섰다: 이미 다음 곡이 시작했다
            best = (min(begun, key=lambda r: r["begins"][-1]) if begun else max(rest, key=lambda r: r["opened"], default=None))
            return {"item": best["item"], "title": best["queued"] or best["title"], "pid": best["pid"]} if best else None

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
                        self.feed_ndjson(line, "stream")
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
            self.feed_ndjson(line, "backfill")

    def status(self) -> dict:
        return {"running": self.state["running"], "starts": self.state["starts"], "error": self.state["error"],
                "want": self._want, "events": len(self.events)}


class Tracker:
    """지금 곡이 기록의 어느 곡 번호인지 쥐고, 그 곡의 줄을 고른다(0.5.9).
    - own(): 지금 곡의 번호가 붙은 줄 — 찍힌 때는 따지지 않는다. 없으면 때로(lo~hi) 고르되 다른 곡의 번호가 붙은 줄은 뺀다.
    - upcoming(): Music 이 다음에 틀 곡."""
    TOLD = "번호가 다른 곡의 줄이라 지금 곡 형식으로 쓰지 않음"

    def __init__(self, watcher: Watcher):
        self.w = watcher
        self.cur: dict | None = None
        self.lock = threading.Lock()
        self.taken: OrderedDict[str, str] = OrderedDict()      # 곡 번호 → 앱의 곡 번호(database ID). 제목이 같은 곡을 가른다

    def begin(self, sid: str, start: float, song: dict | None = None) -> None:
        """새 지금 곡(어림한 시작 start). song: 앱이 알려 준 곡({title, pid}) — 기록의 곡 번호와 잇는다.
        hint: 앞 곡이 도는 동안 Music 이 다음 곡으로 받아 둔 번호의 제목이 이 곡과 같으면, ITEM BEGIN 줄이 올 때까지 그 번호로 본다."""
        title, pid = (song or {}).get("title") or "", (song or {}).get("pid") or ""
        with self.lock:
            if self.cur and self.cur["id"] == str(sid):
                return
            up = self.w.next_item(self._item(self.cur)) if self.cur else None
            self.cur = {"id": str(sid), "start": float(start), "title": title, "pid": pid,
                        "hint": up["item"] if up and same_title(up["title"], title) else None}

    def _item(self, c: dict) -> str | None:
        """곡 c 의 곡 번호. 부를 때마다 다시 본다 — ITEM BEGIN 줄은 앱의 답보다 먼저 올 수도, 늦게 올 수도 있다."""
        if not (c["title"] or c["pid"]):
            return None
        got = self.w.locate(c["id"], c["title"], c["pid"], c["start"], c["start"], self.taken)
        if got and self.taken.get(got) != c["id"]:
            self.taken[got] = c["id"]
            while len(self.taken) > KEEP_ITEMS:
                self.taken.popitem(last=False)
        return got or c["hint"]

    def _others(self, c: dict, item: str | None):
        """때로 가를 때 뺄 줄: 번호가 다른 곡의 것. 지금 곡의 번호를 아직 모르면 다른 곡인 것이 확실한 것만."""
        def drop(it: str, r: dict) -> bool:
            if item:
                return it != item
            if self.taken.get(it, c["id"]) != c["id"] or (c["pid"] and r.get("pid") and r["pid"] != c["pid"]):
                return True
            name = r.get("title") or r.get("queued")
            return bool(name and c["title"] and not same_title(name, c["title"]))
        return drop

    def own(self, lo: float, hi: float) -> dict | None:
        """지금 곡의 줄. lo·hi: 번호를 모를 때 보는 때의 창(amdirect.stream_format). 번호를 아는데 번호 붙은 줄이 없으면
        곡이 시작한 직후(OWN 초 안)의 임자 모를 줄까지만 본다 — 그 뒤의 것은 미리 연 다음 곡의 줄이기 쉽다."""
        with self.lock:
            c = self.cur
            if not c:
                return None
            item = self._item(c)
            got = self.w.of_item(item)
            if got and (got["how"] == "num" or got.get("lossless") is not False):
                return got
            return self.w.find(lo, min(hi, c["start"] + OWN) if item else hi, drop=self._others(c, item), told=self.TOLD) or got

    def upcoming(self) -> dict | None:
        """Music 이 다음에 틀 곡으로 받아 둔 곡 {item, title, pid}(셔플을 켰어도 Music 이 고른 그 곡). 모르면 None."""
        with self.lock:
            n = self.w.next_item(self._item(self.cur)) if self.cur else None
        return n if n and n["title"] else None
