"""가짜 Music 앱과 가짜 CoreAudio(시험·시험 서버용, 2026-12-16 · 0.2.0).

M1975_AM_FAKE=1 이면 main 이 app/applemusic.py·app/coreaudio.py 대신 이것을 쓴다. 진짜 Music 앱에 osascript 를 보내지 않고,
진짜 오디오 장치를 읽거나 바꾸지 않는다. 장치 형식 목록은 이 맥의 Px8 S2 USB 에서 읽은 것(2026-12-16, 읽기만)을 흉내 냈다:
44.1k 는 16비트만, 48k 는 16·24비트, 96k 는 24비트. 88.2k·176.4k·192k 는 받지 않는다.
"""
from __future__ import annotations

import os
import struct
import threading
import time
import zlib

QUEUE_NAME = "75 이어 듣기"


class Off(RuntimeError):
    pass


class Gone(LookupError):
    pass


# ---------------------------------------------------------------- 가짜 CoreAudio

PX8_LEVELS = [round((n / 15) ** 2, 4) for n in range(16)]     # 실제 Px8 의 볼륨 단계 흉내(0.5.0 고침, FakeCA.levels)

def _fmts(spec: list[tuple[int, int]], float_=False, channels=2) -> list[dict]:
    return [{"rate": r, "lo": r, "hi": r, "pcm": True, "float": float_, "bits": b, "channels": channels, "mixable": True,
             "label": f"{b}비트 {'부동소수' if float_ else '정수'}"} for r, b in spec]


class FakeCA:
    def __init__(self):
        self.lock = threading.Lock()
        self.calls: list[tuple] = []
        self.devs = {
            101: {"uid": "fake-px8", "name": "가짜 Px8 S2 USB", "transport": "usb ",
                  "rates": [8000, 16000, 22050, 32000, 44100, 48000, 96000],
                  "formats": _fmts([(96000, 24), (48000, 24), (48000, 16), (44100, 16), (32000, 16), (22050, 16), (16000, 16), (8000, 16)]),
                  "rate": 44100, "bits": 16, "volume": {"scalars": [0.4], "settable": True, "mute": False},
                  "db_range": [-45.0, 0.0]},
            102: {"uid": "fake-px8-bt", "name": "가짜 Px8 S2", "transport": "blue", "rates": [16000, 44100],
                  "formats": _fmts([(44100, 32)], float_=True), "rate": 44100, "bits": 32,
                  "volume": {"scalars": [1.0, 1.0], "settable": True, "mute": False}},
            103: {"uid": "fake-builtin", "name": "가짜 MacBook Pro 스피커", "transport": "bltn", "rates": [44100, 48000, 88200, 96000],
                  "formats": _fmts([(44100, 32), (48000, 32), (88200, 32), (96000, 32)], float_=True), "rate": 48000, "bits": 32,
                  "volume": {"scalars": [1.0], "settable": True, "mute": False}},
        }
        self.default = 102          # 처음에는 블루투스(안내·«기본 출력 바꾸기»를 시험하려고)
        self.system = 102
        self.sender_pids: list[int] = []
        self.names: dict[int, str] = {}
        self.fail_set = False       # 시험: 장치가 바꾸기를 거절
        self.lag = 0                # 시험: 바꾼 값이 몇 번 읽은 뒤에 보이나
        self.hog: dict[int, int] = {}   # 시험: 장치 → 독점(hog)한 pid
        self.hog_of = None          # 시험 서버(main): 장치 uid → 독점한 pid(-1 없음). 가짜 재생 엔진이 쥔 장치를 따른다
        # 시험: 장치가 볼륨을 단계로 반올림하는 흉내(장치 → 고를 수 있는 값들). 0.5.0 고침(12-18): 실제 Px8 S2 USB 는 값이
        # (n/15)² 단계(0.1111·0.16·0.2178·0.2844·0.36·0.4444·0.5378 …, server.log 에서 읽음)로만 움직인다.
        # 시험 서버에서는 M1975_FAKE_VOL_LEVELS=px8 이면 가짜 Px8(101)에 건다.
        self.levels: dict[int, list[float]] = {}
        if os.environ.get("M1975_FAKE_VOL_LEVELS") == "px8":
            self.levels[101] = PX8_LEVELS

    def _d(self, dev):
        if dev not in self.devs:
            raise OSError("없는 장치")
        return self.devs[dev]

    def device_ids(self):
        return list(self.devs)

    def devices(self):
        return {d["name"]: i for i, d in self.devs.items()}

    def find_uid(self, uid):
        return next((i for i, d in self.devs.items() if d["uid"] == uid), None)

    def uid(self, dev):
        return self._d(dev)["uid"]

    def name(self, dev):
        return self._d(dev)["name"]

    def transport(self, dev):
        return self._d(dev)["transport"]

    def describe(self, dev):
        if dev is None or dev not in self.devs:
            return None
        d = self.devs[dev]
        ko = {"usb ": "USB", "blue": "블루투스", "bltn": "내장"}.get(d["transport"], "")
        return {"id": dev, "uid": d["uid"], "name": d["name"], "transport": d["transport"], "transport_ko": ko}

    def default_output(self):
        return self.default

    def system_output(self):
        return self.system

    def set_default_output(self, dev):
        self._d(dev)
        self.calls.append(("set_default", dev))
        # 진짜 macOS 처럼(0.3.1): 어떤 프로세스가 독점(hog)한 장치는 기본 출력이 되지 않는다 — 오류 없이 그대로 둔다.
        # (2026-12-17 실제 사용: 재생 엔진이 Px8 을 독점한 동안 «기본 출력 바꾸기»가 오류 없이 돌아오고 1초 확인에서 그대로였다)
        if self.hog_pid(dev) not in (-1, None):
            return
        self.default = dev

    def rate(self, dev):
        d = self._d(dev)
        if self.lag and d.get("pending"):
            self.lag -= 1
            return d["old_rate"]
        return d["rate"]

    def rates(self, dev):
        return list(self._d(dev)["rates"])

    def set_rate(self, dev, hz):
        d = self._d(dev)
        self.calls.append(("set_rate", dev, hz))
        if self.fail_set:
            raise OSError("가짜 장치가 거절함")
        if hz not in d["rates"]:
            raise OSError(f"가짜 장치가 {hz} 를 받지 않음")
        d["old_rate"], d["pending"] = d["rate"], True
        d["rate"] = hz
        # macOS 처럼 그 레이트의 형식 가운데 하나로 바뀐다(여기서는 가장 얕은 것 — 75 가 깊은 것으로 다시 맞추는지 보려고)
        bits = sorted(f["bits"] for f in d["formats"] if f["rate"] == hz)
        d["bits"] = bits[0] if bits else d["bits"]

    def physical_format(self, dev):
        d = self._d(dev)
        f = next((f for f in d["formats"] if f["rate"] == d["rate"] and f["bits"] == d["bits"]), None)
        return dict(f) if f else None

    def physical_formats(self, dev):
        return [dict(f) for f in self._d(dev)["formats"]]

    def set_physical_format(self, dev, hz, bits, channels=2):
        d = self._d(dev)
        self.calls.append(("set_format", dev, hz, bits))
        if self.fail_set:
            raise OSError("가짜 장치가 거절함")
        if not any(f["rate"] == hz and f["bits"] == bits for f in d["formats"]):
            raise OSError(f"가짜 장치가 {hz}Hz {bits}비트를 받지 않음")
        d["rate"], d["bits"] = hz, bits
        return self.physical_format(dev)

    def volume(self, dev):
        d = self._d(dev)
        v = dict(d["volume"])
        v["scalars"] = list(v.get("scalars") or [])
        if v["scalars"] and d.get("db_range"):           # 0.4.0: 엔진의 가짜 장치처럼 dB 를 범위 안에서 선형으로 셈한다
            lo, hi = d["db_range"]
            v["db"], v["db_range"] = round(lo + (hi - lo) * min(v["scalars"]), 2), list(d["db_range"])
        if v.get("mute") is not None:
            v.setdefault("mute_settable", True)
        return v

    # 0.4.0: 장치 볼륨·음소거 쓰기(app/devvolume.py 의 뒷길 — 재생 엔진이 장치를 열지 않았을 때). 진짜처럼 주 볼륨 하나 또는 채널마다 같은 값
    def set_volume(self, dev, value):
        d = self._d(dev)
        with self.lock:
            self.calls.append(("set_volume", dev, round(float(value), 4)))
        if self.fail_set:
            raise OSError("가짜 장치가 거절함")
        if not d["volume"].get("scalars"):
            raise OSError("볼륨 조절이 없는 장치입니다")
        if self.levels.get(dev):
            value = min(self.levels[dev], key=lambda x: abs(x - float(value)))
        d["volume"] = {**d["volume"], "scalars": [round(float(value), 4)] * len(d["volume"]["scalars"])}

    def set_mute(self, dev, on):
        d = self._d(dev)
        with self.lock:
            self.calls.append(("set_mute", dev, bool(on)))
        if self.fail_set:
            raise OSError("가짜 장치가 거절함")
        if d["volume"].get("mute") is None:
            raise OSError("음소거가 없는 장치입니다")
        d["volume"] = {**d["volume"], "mute": bool(on)}

    def hog_pid(self, dev):
        d = self._d(dev)
        if dev in self.hog:
            return self.hog[dev]
        return self.hog_of(d["uid"]) if self.hog_of else -1

    def senders(self, dev):
        return list(self.sender_pids) if dev == self.default else []


# ---------------------------------------------------------------- 가짜 Music 앱

def _bmp(color: tuple[int, int, int], size: int = 64) -> bytes:
    """한 빛깔로 칠한 작은 PNG(가짜 표지)."""
    raw = b"".join(b"\x00" + bytes(color) * size for _ in range(size))
    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def _file_of(kind: str) -> dict:
    """보관함 파일의 실제 코덱(진짜는 afinfo 로 읽는다 — amdirect.file_codec). 가짜는 종류 이름으로 정한다."""
    return {"codec": "ALAC", "lossless": True} if "무손실" in kind else {"codec": "AAC", "lossless": False}


# Music 이 시스템 기록에 남기는 형식 두 줄(app/amformat.py). 2026-12-17 09:03:34 이 맥에서 읽은 실제 줄과 같은 모양(곡 식별자만 바꿈)
FAKE_LOG_48_24 = (
    "play> cm>> mediaFormatinfo '<private>' , songEnhanced, audioCapabilities: 0x0 -> 0x4, 0x0 -> 0x4, asbdFormatID = qlac, "
    "sdFormatID = alac, lossless, asbdNumChannels = 2, sdNumChannels = 2, sdBitDepth = 24 bit, asbdSampleRate = 48.0 kHz, "
    "is not rendering spatial audio",
    "|2026-12-17 09:03:34.869+0900 mus:fake 46 activeFormat: tier: Lossless; groupID: audio-alac-stereo-48000-24; bitDepth: 24-bit; "
    "sampleRate: 48khz; codec: alac; channels: 2; layout: Stereo; stableVariantID: fake",
)


def _lib() -> list[dict]:
    rows = [
        # (앨범, 앨범 아티스트, 아티스트, [(제목, 길이)], 레이트, 비트, 종류, kbps, 해, 장르, 작곡가, 스트리밍)
        ("Kind of Blue", "Miles Davis", "Miles Davis", [("So What", 545), ("Freddie Freeloader", 589), ("Blue in Green", 337)],
         44100, 16, "Apple 무손실 오디오 파일", 870, 1959, "Jazz", "", False),
        ("The Köln Concert", "Keith Jarrett", "Keith Jarrett", [("Part I", 1560), ("Part IIa", 890), ("Part IIb", 1080)],
         96000, 24, "Apple 무손실 오디오 파일", 3100, 1975, "ECM", "Keith Jarrett", False),
        ("Hi-Res 88.2", "Arvo Pärt", "Tallinn Chamber Orchestra", [("Fratres", 690), ("Summa", 320)],
         88200, 24, "Apple 무손실 오디오 파일", 2900, 2019, "Classical", "Arvo Pärt", True),
        ("Lossy Mix", "여러 아티스트", "Someone", [("AAC Song", 210), ("Another AAC", 198)],
         44100, None, "AAC 오디오 파일", 256, 2010, "Pop", "", False),
        ("Studio 48", "Anouar Brahem", "Anouar Brahem", [("Blue Maqams", 480), ("Opening Day", 400)],
         48000, 24, "Apple 무손실 오디오 파일", 2100, 2017, "ECM", "Anouar Brahem", False),
        # Apple Music 구독 곡(0.3.1): 보관함에는 «Apple Music AAC 오디오 파일 · 256»으로 적혀 있고 파일이 없다(스트리밍).
        # 실제 사용(2026-12-17)처럼 곡이 바뀐 뒤 잠깐 44100 으로 읽히다가 48000 으로 읽힌다
        ("Subscribed", "구독 곡", "Someone Else", [("Stream 48", 240), ("Stream 48 b", 200)],
         48000, None, "Apple Music AAC 오디오 파일", 256, 2021, "Jazz", "", True),
    ]
    out, n = [], 7001
    for alb, aa, ar, tracks, rate, bits, kind, kbps, year, genre, comp, stream in rows:
        for no, (title, length) in enumerate(tracks, 1):
            out.append({"id": str(n), "title": title, "artist": ar, "album": alb, "album_artist": aa, "length": float(length),
                        "disc": 1, "no": no, "composer": comp, "year": year, "genre": genre, "kind": kind, "rate": rate,
                        "kbps": kbps, "favorite": no == 1, "album_favorite": False, "bits": bits, "stream": stream,
                        "log": FAKE_LOG_48_24 if alb == "Subscribed" else None,
                        # 추천 재료(0.5.14): 첫 곡은 많이 들은 곡, 나머지는 아직 안 들은 곡. 시험이 바꿔 쓴다
                        "plays": 12 if no == 1 else 0, "played": None, "added": None})
            n += 1
    return out


class FakeMusic:
    """applemusic 모듈과 같은 이름의 함수. 소리는 없고, 시계로 재생 위치를 센다."""
    QUEUE_NAME = QUEUE_NAME
    Off, Gone = Off, Gone

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.lock = threading.RLock()
        self.tracks = _lib()
        self.by = {t["id"]: t for t in self.tracks}
        self.pls = {
            "A1B2C3D4E5F60718": {"name": "밤에 듣기", "mine": True, "ids": ["7001", "7004", "7007", "7011", "7003"]},
            "B1B2C3D4E5F60718": {"name": "ECM 신보", "mine": False, "ids": ["7004", "7005", "7006"]},
        }
        self.queue_id = "C1B2C3D4E5F60718"
        self.running = True
        self.state = "stopped"
        self.ctx: list[str] = []
        self.ctx_pl: str | None = None
        self.idx = 0
        self.pos0, self.t0 = 0.0, clock()
        self.shuffle, self.repeat = False, "off"
        self.volume, self.eq, self.mute = 100, False, False
        self.provisional = 1.0      # 스트리밍 곡: 곡이 바뀐 뒤 이 초 동안 레이트를 44100(보관함 값)으로 알린다(실측)
        self.changed_at = clock()
        self.fmt_sink = None        # 시험: 곡이 바뀌면 Music 이 시스템 기록에 남기는 형식 줄을 여기로(amformat.Watcher.feed). 줄이 있는 곡만
        self.calls: list[tuple] = []
        self.why = None

    # ---------------- 재생 흉내
    def _pos(self) -> float:
        return self.pos0 + (self.clock() - self.t0 if self.state == "playing" else 0.0)

    def _advance(self) -> None:
        """재생 중 곡이 끝났으면 다음 곡으로(목록 끝이면 정지)."""
        while self.state == "playing" and self.ctx:
            cur = self.by[self.ctx[self.idx]]
            p = self._pos()
            if p < cur["length"]:
                return
            over = p - cur["length"]
            if self.idx + 1 < len(self.ctx):
                self.idx += 1
                self.pos0, self.t0, self.changed_at = 0.0, self.clock() - over, self.clock() - over
                self._logged()
            else:
                self.state, self.pos0 = "stopped", 0.0

    def _start(self, ids: list[str], i: int, pl: str | None) -> None:
        self.ctx, self.idx, self.ctx_pl = list(ids), i, pl
        self.state, self.pos0, self.t0, self.changed_at = "playing", 0.0, self.clock(), self.clock()
        self._logged()

    def _logged(self) -> None:
        """곡이 바뀌었다: 그 곡에 형식 줄이 있으면 바뀐 시각 0.1초 뒤에 찍힌 것으로 보낸다(실제처럼 두 줄)."""
        t = self.by[self.ctx[self.idx]] if self.ctx else None
        if self.fmt_sink and t and t.get("log"):
            for msg in t["log"]:
                self.fmt_sink(self.changed_at + 0.1, msg)

    def available(self) -> bool:
        return True

    def now(self, force: bool = False) -> dict | None:
        with self.lock:
            if not self.running:
                return None
            self._advance()
            if self.state == "stopped" or not self.ctx:
                return None
            t = self.by[self.ctx[self.idx]]
            rate = t["rate"]
            if t["stream"] and self.clock() - self.changed_at < self.provisional:
                rate = 44100
            pl = self.ctx_pl
            plinfo = None
            if pl == self.queue_id:
                plinfo = {"id": pl, "name": QUEUE_NAME, "from": "queue"}
            elif pl in self.pls:
                plinfo = {"id": pl, "name": self.pls[pl]["name"], "from": "playlist"}
            elif pl is None:
                plinfo = {"id": "LIBRARYPL0000000", "name": "음악", "from": "library"}
            return {"state": self.state, "position": self._pos(), "length": t["length"], "title": t["title"], "artist": t["artist"],
                    "album": t["album"], "album_artist": t["album_artist"], "sample_rate": rate, "kbps": t["kbps"],
                    "year": str(t["year"]), "genre": t["genre"], "composer": t["composer"], "kind": t["kind"], "id": t["id"],
                    "pid": f"FA4E{int(t['id']):012X}",
                    "has_cover": True, "shuffle": self.shuffle, "repeat": self.repeat, "favorite": t["favorite"],
                    "volume": self.volume, "eq": self.eq, "mute": self.mute, "adjust": 0, "path": None,
                    "bits": None if t["stream"] else t["bits"], "file": None if t["stream"] else _file_of(t["kind"]),
                    "playlist": plinfo, "at": self.clock()}

    def cached(self, max_age: float):
        return self.now()

    def forget(self) -> None:
        pass

    def command(self, action: str) -> None:
        with self.lock:
            self.calls.append(("command", action))
            self._advance()
            if action == "toggle":
                if self.state == "playing":
                    self.pos0, self.state = self._pos(), "paused"
                elif self.state == "paused":
                    self.state, self.t0 = "playing", self.clock()
            elif action == "pause" and self.state == "playing":
                self.pos0, self.state = self._pos(), "paused"
            elif action == "play" and self.state == "paused":
                self.state, self.t0 = "playing", self.clock()
            elif action == "next" and self.ctx:
                if self.idx + 1 < len(self.ctx):
                    self.idx += 1
                    self.pos0, self.t0, self.changed_at = 0.0, self.clock(), self.clock()
                    self._logged()
                else:
                    self.state = "stopped"
            elif action == "previous" and self.ctx:
                if self._pos() < 3 and self.idx > 0:
                    self.idx -= 1
                    self.changed_at = self.clock()
                    self._logged()
                self.pos0, self.t0 = 0.0, self.clock()
            elif action not in ("toggle", "pause", "play", "next", "previous"):
                raise ValueError(action)

    def seek(self, position: float) -> None:
        with self.lock:
            self.calls.append(("seek", position))
            self.pos0, self.t0 = max(0.0, float(position)), self.clock()

    def hold(self, track_id: str):
        with self.lock:
            self.calls.append(("hold", track_id))
            n = self.now()
            if not n:
                return "off" if not self.running else "notplaying"
            if n["state"] != "playing":
                return "notplaying"
            if n["id"] != str(track_id):
                return "changed"
            self.pos0, self.state = self._pos(), "paused"
            return round(self.pos0, 3)

    def resume(self, track_id: str, rewind: bool, paused_at: float) -> str:
        with self.lock:
            self.calls.append(("resume", track_id, rewind, round(paused_at, 3)))
            if self.state == "stopped" or not self.ctx:
                return "stopped"
            if self.state != "paused":
                return self.state
            if self.ctx[self.idx] != str(track_id):
                self.state, self.t0 = "playing", self.clock()
                return "changed"
            if abs(self.pos0 - paused_at) > 1.0:
                self.state, self.t0 = "playing", self.clock()
                return "moved"
            if rewind:
                self.pos0 = 0.0
            self.state, self.t0 = "playing", self.clock()
            return "rewound" if rewind else "resumed"

    def cover(self, track_id: str, dest) -> bool:
        return self.artwork(track_id, dest) == "ok"

    # ---------------- 보관함
    def _row(self, t: dict) -> dict:
        return {"id": t["id"], "title": t["title"], "artist": t["artist"], "album": t["album"], "length": t["length"]}

    def playlists(self, fresh: bool = False) -> list[dict]:
        return [{"id": k, "name": p["name"], "mine": p["mine"], "count": len(p["ids"]),
                 "seconds": int(sum(self.by[i]["length"] for i in p["ids"]))} for k, p in self.pls.items()]

    def _pl_ids(self, pid: str) -> list[str]:
        if pid == self.queue_id:
            return list(getattr(self, "queue_ids", []))
        if pid not in self.pls:
            raise Gone("이 플레이리스트가 Apple Music 보관함에 없습니다(지워졌을 수 있습니다)")
        return list(self.pls[pid]["ids"])

    def playlist_tracks(self, pid: str, offset: int = 0, limit: int = 200, timeout: float = 20.0) -> dict:
        ids = self._pl_ids(pid)
        return {"total": len(ids), "items": [self._row(self.by[i]) for i in ids[offset:offset + limit]]}

    def playlist_all(self, pid: str) -> dict:
        return self.playlist_tracks(pid, 0, 1_000_000)

    def playlist_ids(self, pid: str) -> list[str]:
        return self._pl_ids(pid)

    def search(self, q: str, limit: int = 400) -> dict:
        k = q.casefold()
        hits = [self._row(t) for t in self.tracks if k in (t["title"] + t["artist"] + t["album"] + t["composer"]).casefold()]
        return {"total": len(hits), "items": hits[:limit], "too_many": len(hits) > limit}

    def album(self, name: str) -> dict:
        items = [{k: v for k, v in t.items() if k not in ("bits", "stream", "log", "plays", "played", "added")}
                 for t in self.tracks if t["album"] == name]
        return {"total": len(items), "items": items}

    def albums(self, fresh: bool = False) -> list[dict]:
        out, seen = [], set()
        for t in self.tracks:
            if t["album"] in seen:
                continue
            seen.add(t["album"])
            same = [x for x in self.tracks if x["album"] == t["album"]]
            out.append({"name": t["album"], "artist": t["album_artist"], "aa": t["album_artist"], "count": len(same),
                        "year": t["year"], "cover": t["id"]})
        return sorted(out, key=lambda a: (a["artist"].casefold(), a["name"].casefold()))

    def overview(self, fresh: bool = False) -> dict:
        al = self.albums()
        cards = [{**a, "played_at": int(time.time()) - 3600 * (i + 1), "added_at": int(time.time()) - 86400 * (i + 1)} for i, a in enumerate(al)]
        return {"stats": {"artists": len({t["artist"] for t in self.tracks}), "albums": len(al), "tracks": len(self.tracks)},
                "recent_played": cards, "recent_added": list(reversed(cards))}

    def by_title(self, title: str) -> list[dict]:
        return [{**{k: t[k] for k in ("title", "artist", "album", "album_artist", "length", "genre", "composer")}, "year": str(t["year"])}
                for t in self.tracks if t["title"] == title]

    def player_state(self) -> str | None:
        """applemusic.player_state() 흉내: playing · paused · stopped · off."""
        with self.lock:
            if not self.running:
                return "off"
            self._advance()
            return self.state if self.ctx else "stopped"

    def library_snapshot(self) -> list[dict]:
        """applemusic.library_snapshot() 흉내(추천 재료)."""
        with self.lock:
            self.calls.append(("library_snapshot",))
            if not self.running:
                raise Off("Apple Music 앱이 꺼져 있습니다")
            return [{"id": t["id"], "title": t["title"], "artist": t["artist"], "album_artist": t["album_artist"],
                     "album": t["album"], "composer": t["composer"], "genre": t["genre"], "plays": int(t.get("plays") or 0),
                     "fav": bool(t["favorite"]), "added": t.get("added"), "played": t.get("played"), "video": False} for t in self.tracks]

    def artwork(self, track_id: str, dest) -> str:
        t = self.by.get(str(track_id))
        if not t:
            return "none"
        h = zlib.crc32(t["album"].encode())
        with open(dest, "wb") as f:
            f.write(_bmp((80 + h % 120, 60 + (h >> 8) % 120, 90 + (h >> 16) % 120)))
        return "ok"

    def play(self, playlist: str = "", track: str = "", shuffle: bool | None = None) -> str | None:
        with self.lock:
            self.calls.append(("play", playlist, track, shuffle))
            if shuffle is not None:
                self.shuffle = shuffle
            if not playlist:
                self._start([str(track)], 0, None)
                return None
            ids = self._pl_ids(playlist)
            if track and track not in ids:
                return "missing"
            self._start(ids, ids.index(track) if track else 0, playlist)
            return "ok"

    def play_album(self, album: str, ids: list[str], start: str, shuffle: bool = False) -> dict:
        with self.lock:
            if (start and start not in ids) or (not start and not shuffle):
                raise ValueError("그 곡이 이 앨범에 없습니다")
            send = ids[ids.index(start):] if start else ids
            want, send = len(send), [i for i in send if self.by[i]["album"] == album]      # 진짜처럼 그 앨범의 곡만 찾는다
            self.calls.append(("play_album", album, list(send), shuffle))
            self.queue_ids = list(send)
            self.shuffle = bool(shuffle)
            if not send:
                return {"shuffle": self.shuffle, "want": want, "added": 0, "ctx": "none", "seen": ""}
            self._start(send, 0, self.queue_id)
            return {"shuffle": self.shuffle, "want": want, "added": len(send), "ctx": "ok", "seen": ""}

    def play_queue(self, ids: list[str]) -> dict:
        """applemusic.play_queue() 흉내(0.5.16): 보관함에 없는 번호는 건너뛴다."""
        with self.lock:
            self.calls.append(("play_queue", list(ids)))
            if not self.running:
                raise Off("Apple Music 앱이 꺼져 있습니다. 이 맥에서 «음악» 앱을 켜 주세요.")
            send = [str(i) for i in ids if str(i) in self.by]
            self.queue_ids, self.shuffle = list(send), False
            if not send:
                return {"shuffle": False, "want": len(ids), "added": 0, "ctx": "none", "seen": "", "ids": []}
            self._start(send, 0, self.queue_id)
            return {"shuffle": False, "want": len(ids), "added": len(send), "ctx": "ok", "seen": "", "ids": list(send)}

    def tracks_info(self, ids: list[str]) -> list[dict]:
        with self.lock:
            if not self.running:
                raise Off("Apple Music 앱이 꺼져 있습니다. 이 맥에서 «음악» 앱을 켜 주세요.")
            return [{k: self.by[str(i)][k] for k in ("id", "title", "artist", "album", "length", "album_artist")}
                    for i in ids if str(i) in self.by]

    def enqueue(self, album: str, ids: list[str], next_: bool) -> dict:
        with self.lock:
            self.calls.append(("enqueue", album, list(ids), next_))
            if self.ctx_pl != self.queue_id or self.state == "stopped":
                return {"why": "notqueue", "added": 0, "total": None}
            if next_:
                self.ctx[self.idx + 1:self.idx + 1] = ids
            else:
                self.ctx.extend(ids)
            self.queue_ids = list(self.ctx)
            return {"why": None, "added": len(ids), "total": len(self.ctx)}

    def set_track_favorite(self, track_id: str, on: bool) -> None:
        self.by[str(track_id)]["favorite"] = on

    def set_album_favorite(self, album: str, ids: list[str], on: bool) -> int:
        n = 0
        for i in ids:
            if i in self.by:
                self.by[i]["album_favorite"] = on
                n += 1
        return n

    def set_mode(self, shuffle: bool | None = None, repeat: str | None = None) -> None:
        if shuffle is not None:
            self.shuffle = shuffle
        if repeat in ("off", "one", "all"):
            self.repeat = repeat

    def set_favorite(self, track_id: str, on: bool) -> bool:
        n = self.now()
        if not n or n["id"] != str(track_id):
            return False
        self.by[str(track_id)]["favorite"] = on
        return True
