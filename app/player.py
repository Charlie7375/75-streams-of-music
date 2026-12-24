"""재생 대기열과 재생 엔진(deskengine) 연결.

대기열은 이 서버가 갖는다. 엔진에는 지금 곡과 다음 곡 하나만 넣는다(엔진 0.2.0 명령을 쓴다, engine/README.md).
- 곡을 틀 때: 엔진 대기열을 그 곡 하나로 바꾸고 튼다 — load {keep_device:true, play:true, start_sec} 한 번.
  엔진이 장치를 쥐고 있으면(재생·일시정지) 놓지 않고 넘어간다(같은 레이트면 장치를 건드리지 않고, 다르면 레이트만 바꾼다).
- 이전 곡·곡 고르기·다음 곡: 그 곡이 엔진 대기열에 있으면 jump(장치를 놓지 않는다), 없으면 위의 keep_device load.
- 지금 곡이 LEAD 초보다 적게 남으면 다음 곡을 엔진에 더한다(enqueue). 엔진은 같은 고리 버퍼에 이어 넣어 틈 없이 넘어간다
  (레이트가 다르면 엔진이 장치 레이트를 바꾼 뒤 잇는다).
- 대기열을 손질해서(빼기·다음에 재생·섞기·지우기) 엔진에 미리 넣어 둔 다음 곡이 달라지면 replace_next 로 바꾼다(_sync_next).
  엔진이 «next_started»(다음 곡 샘플이 이미 장치로 감)로 거절하면 넘어간 뒤 바른 곡으로 다시 넣고(_correct, «다시 넣음»),
  «index_mismatch»(그사이 곡이 넘어감)면 엔진 상태를 다시 읽고 한 번 더 보낸다.
지금 곡은 곡 번호가 아니라 엔진 status 의 곡 자리(track.index)와, 엔진에 넣은 차례대로 적어 둔 대기열 항목 열쇠(_eng)로 안다.
엔진이 죽으면 다시 띄우고, 지금 곡을 마지막 위치부터 다시 넣는다(재생 중이었으면 다시 튼다).
출력 장치를 껐다 켜면 macOS 가 같은 uid 에 새 장치 번호를 준다(0.5.6). 곡을 넣기 전에 엔진이 쥔 번호를 엔진이 지금 보는 번호와 맞춰 보고
(번호는 프로세스마다 달라 이 서버가 보는 번호와는 견주지 않는다 — 0.5.10, engine.DeviceIds) 다르면 open 을 다시 보낸다(_ensure_device).
그래도 엔진이 '!obj'(죽은 번호)로 거절하면 다시 열고 한 번만 다시 해 본다(곡 탓으로 적지 않는다).
엔진을 띄울 때만 정하는 값(긴 일시정지 뒤 장치 놓기·상태 파일 자리)이 설정과 다르면, 엔진이 멈춰 있을 때 다시 띄운다.
들은 기록(0.5.15): 곡이 새로 시작될 때마다 _Heard 하나를 두고, 엔진 상태를 읽을 때마다 위치가 이어진 만큼만 «들은 초»로 쌓는다(_hear —
위치를 옮긴 만큼은 세지 않는다). 그 곡이 끝나거나 떠날 때 plays 줄의 listened·ended 를 채우고, 세기 전에(COUNT_AFTER) 넘겼으면
skips 에 적는다. 데이터베이스에는 감시 스레드가 적는다(_flush_notes) — 곡 넘기기가 훑기의 쓰기를 기다리지 않게.
음량 맞추기(0.5.15, gain_of): 곡마다의 이득(dB)을 곡을 엔진에 넣을 때 함께 보낸다(load·replace_next 의 gains_db, enqueue 의 gain_db).
이득이 0 이면 그 칸을 보내지 않는다 — 설정이 꺼져 있으면 보내는 명령이 예전과 같다. 설정을 바꾸면 다음에 새로 넣는 곡부터 걸린다(사람이 고른 곡이
옛 이득으로 이미 들어 있으면 새로 넣는다). 음반 값으로 정한 이득은 그 음반이 이어지는 동안 그대로 둔다(듣는 도중에 설정을 바꾸거나 다시 재도 음반 안의 크기 차이가 흔들리지 않게).
대기열은 data/queue.json 에 적어 두고 서버를 다시 켜면 되살린다. 서버를 «다시 켜기»로 껐다 켜는 동안 엔진은 그대로 돌고,
다시 켜진 서버가 엔진이 틀고 있는 곡을 대기열에서 찾아 이어받는다.
"""
from __future__ import annotations

import itertools
import json
import logging
import os
import random
import threading
import time
import unicodedata
from pathlib import Path
from typing import Callable

from . import db
from .engine import Engine, EngineDown, EngineError, bad_object, device_no

log = logging.getLogger("1975.player")

LEAD = 12.0            # 지금 곡이 이만큼(초)보다 적게 남으면 다음 곡을 엔진에 넣는다
COUNT_AFTER = 30.0     # 이만큼(초) 들으면 «들었다»로 센다(짧은 곡은 절반)
AUTO_NOTICE = "대기열이 끝나 추천 곡을 이어 틉니다"     # 0.5.14 추천 이어 듣기(on_queue_end)
POLL = 0.5             # 엔진 상태를 읽는 간격(초)
POLL_FAST = 0.1        # 곡 끝이 가깝거나 바로잡을 곡이 있을 때
POLL_IDLE = 1.0        # 멈춰 있을 때
HEAR_SLACK = 0.5       # 들은 초: 위치가 흐른 시간보다 이만큼(초)까지 더 갔어도 이어 들은 것으로 본다(넘으면 위치를 옮긴 것)
SAVE_EVERY = 5.0       # 위치만 바뀌었을 때 대기열 파일을 다시 쓰는 간격(초)
# 엔진이 받는 형식(engine/README.md: FLAC·ALAC·WAV·AIFF 의 정수 PCM). 나머지는 보관함에는 보이되 틀지 않는다.
PLAYABLE_CODECS = frozenset({"FLAC", "ALAC", "WAV", "AIFF"})
NOT_THIS_VERSION = "이 판에서는 못 틉니다"


class PlayerError(Exception):
    """사람에게 보일 한국어 문장."""


class _BadDevice(Exception):
    """_feed 안에서 엔진이 '!obj'(죽은 장치 번호)로 거절했다. index·pos: 그때 넣으려던 곡 자리와 위치, loaded: 그 곡은 엔진에 들어갔다."""

    def __init__(self, err: EngineError, index: int, pos: float, loaded: bool = False):
        super().__init__(str(err))
        self.err, self.index, self.pos, self.loaded = err, index, pos, loaded


def nfc(p: str) -> str:
    return unicodedata.normalize("NFC", p or "")


def codec_note(codec: str | None) -> str | None:
    """형식 때문에 못 트는 곡이면 그 까닭(«DSD — 이 판에서는 못 틉니다»), 틀 수 있으면 None."""
    if (codec or "") in PLAYABLE_CODECS:
        return None
    label = {"AAC": "AAC(손실 압축)", "MP3": "MP3(손실 압축)", "OGG": "OGG(손실 압축)"}.get(codec or "", codec or "이 형식")
    return f"{label} — {NOT_THIS_VERSION}"


class _Heard:
    """지금 곡을 한 번 트는 동안의 들은 기록(0.5.15). inst: Player._inst. row: plays 줄 번호(세기 전이면 None)."""
    __slots__ = ("inst", "tid", "auto", "secs", "length", "row", "mark", "closed")

    def __init__(self, inst: int, tid: int, auto: bool):
        self.inst, self.tid, self.auto = inst, tid, auto
        self.secs = 0.0                      # 쌓인 들은 초
        self.length: float | None = None     # 곡 길이(엔진이 알려 준 것)
        self.row: int | None = None
        self.mark: tuple[int, float, float] | None = None     # 마지막으로 본 (엔진 곡 자리, 위치, 시각)
        self.closed = False


def _fmt(t: dict | None) -> dict | None:
    if not t:
        return None
    return {"rate": t.get("sample_rate") or None, "bits": t.get("bit_depth") or None, "codec": t.get("codec") or ""}


class Player:
    def __init__(self, engine: Engine, device: Callable[[], str], on_played: Callable[[dict], None],
                 state_path: Path | None = None, transitions=None, find_uid: Callable[[str], int | None] | None = None,
                 device_name: Callable[[], str] | None = None):
        self.engine = engine
        self.device = device                 # 설정의 출력 장치 UID(비면 틀지 않는다)
        # uid → 이 서버가 보는 CoreAudio 장치 번호(app/coreaudio.py·amfake.FakeCA 의 find_uid). 장치가 빠졌나, 다시 붙었나를 아는 데만
        # 쓴다 — 엔진이 쥔 번호와 견주지 않는다(번호는 프로세스마다 다르다, 0.5.10). 없으면 번호를 맞춰 보지 않는다
        self.find_uid = find_uid
        self.device_name = device_name       # 설정의 출력 장치 이름(알림 글에만 쓴다)
        self.on_played = on_played
        self.state_path = state_path
        self.transitions = transitions
        self.lock = threading.RLock()        # 대기열 자료
        self._busy = threading.RLock()       # 엔진에 명령을 차례로 보내는 동안
        self._keyseq = itertools.count(1)
        self.queue: list[int] = []           # 곡 번호(tracks.id)
        self.keys: list[int] = []            # 대기열 항목마다 하나뿐인 열쇠(같은 곡이 두 번 들어가도 다르다)
        self.current: int | None = None
        self.session = 0                     # 대기열을 새로 짤 때마다 1씩 오른다
        self.owner: object | None = None     # 지금 대기열을 짠 쪽의 표(0.5.16 나만의 재생목록의 토막). 사람이 직접 튼 대기열이면 None
        self.want = "stopped"                # 사람이 바라는 상태: playing · paused · stopped (엔진이 죽었다 살아날 때 되살린다)
        self.status: dict | None = None      # 엔진 status 그대로
        self.status_at = 0.0
        self.connected = False
        self.error: str | None = None
        self.notice: str | None = None
        self.refused: dict[int, str] = {}    # 엔진이 열지 못한 곡 → 엔진이 적은 까닭(이번 실행 동안)
        self._eng: list[int | None] = []     # 엔진 대기열 차례대로, 그 자리에 넣은 대기열 항목 열쇠
        self._eng_idx: int | None = None     # 엔진이 마지막으로 알려 준 지금 곡 자리
        self._opened: str | None = None      # 이 엔진에 open 한 장치 UID
        self._ends = 0                       # 엔진 notes 의 «대기열 끝» 수(늘면 엔진이 대기열 끝에서 멈췄다)
        self._pos = 0.0                      # 지금 곡의 마지막 위치(초)
        self._inst = 0                       # 지금 곡이 새로 시작될 때마다 오른다(들은 곡 세기)
        self._counted = -1
        self._heard: _Heard | None = None    # 지금 곡의 들은 기록(0.5.15)
        self._auto: set[int] = set()         # «끝나면 추천 곡 이어 듣기»가 더한 대기열 항목 열쇠
        self._notes: list[Callable[[], None]] = []     # 데이터베이스에 적을 것(감시 스레드가 차례로 적는다)
        self._notes_lock = threading.Lock()
        self.clock: Callable[[], float] = time.monotonic      # 들은 초를 견주는 시계(시험용으로 바꿀 수 있다)
        # 음량 맞추기: tracks 줄 → (이득 dB, 음반 값인가). 없으면 늘 0dB(main 이 loudness.gain_for 와 설정으로 채운다)
        self.gain_of: Callable[[dict], tuple[float, bool]] | None = None
        self._gains: dict[int, tuple] = {}   # 엔진에 넣은 대기열 항목 열쇠 → (음반 번호, 이득 dB, 음반 값인가)
        self.on_auto_skip: Callable[[int], None] | None = None     # 이어 튼 추천 곡(곡 번호)을 사람이 넘겼다
        self._ur_start = 0                   # 지금 곡이 시작될 때의 엔진 언더런 수
        self._saved: dict | None = None
        self._saved_at = 0.0
        self._restored = False               # 켤 때 되살린 대기열을 아직 엔진과 맞춰 보지 않았다
        self._flags_tried: tuple | None = None   # 설정대로 다시 띄워 본 엔진 값(놓기 초·상태 파일). 같은 값으로 거듭 띄우지 않는다
        self._sync_failed: tuple | None = None   # replace_next 가 (곡 상황 말고) 거절한 (지금 자리, 바랄 곡, 엔진 뒤 곡) — 같은 것을 거듭 보내지 않는다
        self.on_status: Callable[[dict], None] | None = None   # 감시가 엔진 상태를 읽을 때마다(소리 처리 체인 맞추기)
        # 대기열이 마지막 곡까지 저절로 끝났을 때(0.5.14 추천 이어 듣기): 끝난 대기열의 곡 번호를 받아 이어 틀 곡 번호를 준다.
        # 빈 목록이면(설정이 꺼져 있거나 고를 것이 없다) 전과 같이 멈춘다. 멈춤·일시정지를 누른 뒤나 엔진 오류 뒤에는 부르지 않는다.
        self.on_queue_end: Callable[[list[int]], list[int]] | None = None
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._thread = threading.Thread(target=self._poll_loop, name="engine-poll", daemon=True)

    # ------------------------------------------------------------ 켜고 끄기

    def start(self) -> None:
        self._load_state()
        self._thread.start()

    def shutdown(self) -> None:
        self._stop.set()
        self._wake.set()
        self._finish("stop")
        self._flush_notes()
        self._save_state(force=True)

    def wake(self) -> None:
        self._wake.set()

    # ------------------------------------------------------------ 대기열 보존

    def _state(self) -> dict:
        with self.lock:
            auto = [i for i, k in enumerate(self.keys) if k in self._auto]
            return {"queue": list(self.queue), "current": self.current, "want": self.want,
                    "position": round(self._pos, 1)} | ({"auto": auto} if auto else {})

    def _save_state(self, force: bool = False) -> None:
        if not self.state_path:
            return
        state = self._state()
        if state == self._saved:
            return
        same_but_pos = self._saved and {k: v for k, v in state.items() if k != "position"} == \
            {k: v for k, v in self._saved.items() if k != "position"}
        if same_but_pos and not force and time.monotonic() - self._saved_at < SAVE_EVERY:
            return
        try:
            tmp = self.state_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, self.state_path)
            self._saved, self._saved_at = state, time.monotonic()
        except OSError:
            log.exception("대기열 저장 실패")

    def _load_state(self) -> None:
        if not self.state_path or not self.state_path.exists():
            return
        try:
            state = json.loads(self.state_path.read_text(encoding="utf-8"))
            queue = [int(i) for i in state.get("queue") or []]
        except (OSError, ValueError, TypeError, AttributeError):
            log.exception("대기열 파일을 읽지 못함")
            return
        if not queue:
            return
        have = {r["id"] for r in db.rows("SELECT id FROM tracks")}
        kept = [i for i in queue if i in have]
        cur = state.get("current")
        cur = cur if isinstance(cur, int) and 0 <= cur < len(queue) else None
        whole = len(kept) == len(queue)
        if not whole and cur is not None:
            cur = min(sum(1 for i in queue[:cur] if i in have), max(len(kept) - 1, 0)) if kept else None
        if not kept:
            return
        pos = state.get("position")
        with self.lock:
            self.queue, self.keys, self.current = kept, [next(self._keyseq) for _ in kept], cur
            auto = state.get("auto")
            if whole and isinstance(auto, list):
                self._auto = {self.keys[i] for i in auto if isinstance(i, int) and 0 <= i < len(kept)}
            self.session += 1
            self._pos = float(pos) if isinstance(pos, (int, float)) and whole else 0.0
            self.want = "stopped"
            self.notice = "서버를 다시 켜서 대기열을 되살렸습니다"
            self._restored = True
            self._saved = self._state()
        log.info("대기열 되살림: %d곡, 지금 %s번째", len(kept), None if cur is None else cur + 1)

    def _adopt(self, st: dict) -> None:
        """켠 뒤 처음 읽은 엔진 상태: 엔진이 (서버를 다시 켜기 전부터) 곡을 틀고 있으면 대기열에서 그 곡을 찾아 이어받는다."""
        self._restored = False
        tr = st.get("track") or {}
        if st.get("state") not in ("playing", "paused") or not tr.get("path"):
            return
        epaths = [nfc(p) for p in st.get("queue") or []]
        idx = tr.get("index")
        if not isinstance(idx, int) or not 0 <= idx < len(epaths):
            return
        with self.lock:
            paths = [nfc(self._path(i) or "") for i in range(len(self.queue))]
            order = ([self.current] if self.current is not None else []) + list(range(len(self.queue)))
            hit = next((i for i in order if paths[i] == nfc(tr["path"])), None)
            if hit is None:
                log.warning("엔진이 대기열에 없는 곡을 틀고 있어 멈춥니다: %s", os.path.basename(tr["path"]))
                adopt = False
            else:
                adopt = True
                self.current = hit
                self._eng = [None] * len(epaths)
                for k in range(idx, len(epaths)):
                    j = hit + (k - idx)
                    if j < len(self.queue) and paths[j] == epaths[k]:
                        self._eng[k] = self.keys[j]
                self._eng_idx = idx
                # 엔진이 이 곡에 이미 건 이득(음량 맞추기). 지금 셈한 값과 다르면 그 음반이 끝날 때까지 엔진의 값을 잇는다
                g, had = self._gain(self._track(self.queue[hit]) or {"id": self.queue[hit]}), float(tr.get("gain_db") or 0.0)
                self._gains = {self.keys[hit]: g if abs(g[1] - had) < 0.05 else (g[0], had, True)}
                self._opened = (st.get("device") or {}).get("uid")
                self.want = st["state"]
                self._inst += 1
                self._begin()
                self._ur_start = int(st.get("underruns") or 0)
                self._ends = (st.get("notes") or []).count("대기열 끝")
                self.notice = "서버를 다시 켜는 동안에도 재생이 이어졌습니다"
        if not adopt:
            try:
                self.engine.call("stop")
            except EngineError:
                pass
        else:
            log.info("엔진이 틀던 곡을 이어받음: 대기열 %d번째", hit + 1)

    # ------------------------------------------------------------ 곡 정보

    def _track(self, tid: int) -> dict | None:
        return db.row(
            "SELECT t.*, a.title AS a_title, a.album_artist AS a_artist FROM tracks t "
            "LEFT JOIN albums a ON a.id = t.album_id WHERE t.id = ?", (tid,))

    def _gain(self, t: dict, after: int | None = None) -> tuple:
        """곡을 엔진에 넣을 이득: (음반 번호, dB, 음반 값인가). after: 엔진에서 바로 앞 곡의 열쇠 — 같은 음반이고 음반 값으로
        정해졌으면 그 값을 그대로 잇는다."""
        prev = self._gains.get(after)
        if prev and prev[2] and prev[0] is not None and prev[0] == t.get("album_id"):
            return prev
        try:
            db_, whole = self.gain_of(t) if self.gain_of else (0.0, True)
        except Exception:
            log.exception("음량 맞추기 값을 셈하지 못했습니다 — 그대로 틉니다")
            db_, whole = 0.0, False
        return t.get("album_id"), db_, whole

    def _gain_changed(self, i: int) -> bool:
        """엔진에 넣어 둔 대기열 i 번 곡의 이득이 지금 설정·잰 값과 다른가. 사람이 곡을 고를 때만 본다."""
        had, t = self._gains.get(self.keys[i]), self._track(self.queue[i])
        return bool(had and t) and abs(had[1] - self._gain(t)[1]) >= 0.05

    def _path(self, i: int) -> str | None:
        t = self._track(self.queue[i]) if 0 <= i < len(self.queue) else None
        return t["path"] if t else None

    def why_not(self, t: dict | None, check_file: bool = True) -> str | None:
        """이 곡을 엔진에 넣을 수 없는 까닭. 넣을 수 있으면 None."""
        if not t:
            return "보관함에 없는 곡입니다"
        note = codec_note(t.get("codec"))
        if note:
            return note
        if t["id"] in self.refused:
            return self.refused[t["id"]]
        if check_file and not os.path.isfile(t["path"]):
            return "파일이 없습니다(음원 디스크가 빠졌을 수 있습니다)"
        return None

    def _playable(self, i: int) -> bool:
        return 0 <= i < len(self.queue) and self.why_not(self._track(self.queue[i])) is None

    def _next_playable(self, i: int) -> int | None:
        for j in range(i + 1, len(self.queue)):
            if self._playable(j):
                return j
        return None

    def _prev_playable(self, i: int) -> int | None:
        for j in range(i - 1, -1, -1):
            if self._playable(j):
                return j
        return None

    def _first_playable(self, i: int) -> int | None:
        return i if self._playable(i) else self._next_playable(i)

    # ------------------------------------------------------------ 엔진 쪽

    def _status(self) -> dict:
        st = self.engine.status()
        with self.lock:
            self.status, self.status_at = st, time.monotonic()
            if not self.connected:          # 다시 닿았다: 연결 오류만 지운다(재생 오류는 다음 재생까지 남긴다)
                self.connected, self.error = True, None
            self._hear(st)
        return st

    # ---- 들은 기록(0.5.15)

    def _begin(self) -> None:
        """지금 곡이 새로 시작됐다(_inst 가 오른 뒤 부른다). 앞 기록이 아직 열려 있으면 «멈춤»으로 닫는다."""
        with self.lock:
            self._finish("stop")
            c = self.current
            self._heard = (_Heard(self._inst, self.queue[c], self.keys[c] in self._auto)
                           if c is not None and c < len(self.queue) else None)

    def _hear(self, st: dict) -> None:
        """엔진 상태를 읽을 때마다: 앞에 본 자리에서 이어진 만큼 들은 초를 쌓는다. 위치가 흐른 시간보다 많이 갔거나(위치 옮김)
        되돌아갔으면 쌓지 않고 거기서 다시 잰다."""
        h = self._heard
        tr = st.get("track") or {}
        idx, pos = tr.get("index"), tr.get("position_sec")
        if h is None or h.inst != self._inst or st.get("state") not in ("playing", "paused") or pos is None \
                or not isinstance(idx, int) or idx != self._eng_idx or idx >= len(self._eng) or self._eng[idx] != self._cur_key():
            return
        if h.closed:
            if st["state"] != "playing":
                return
            h.closed, h.mark = False, None          # 멈췄다가 같은 곡을 다시 틀었다: 같은 기록에 잇는다
        now = self.clock()
        if h.mark is not None and h.mark[0] == idx:
            went = pos - h.mark[1]
            if 0 < went <= now - h.mark[2] + HEAR_SLACK:
                h.secs += went
        h.mark = (idx, float(pos), now)
        h.length = tr.get("duration_sec") or h.length

    def _finish(self, how: str, sounding: bool = False) -> None:
        """지금 곡의 이번 듣기가 끝났다. how: end(끝까지) · skip(사람이 다른 곡으로) · stop(멈춤·대기열을 바꿈·서버를 끔).
        sounding: 넘길 때 소리가 나고 있었나 — 세기 전에 넘긴 곡은 그때만 skips 에 적는다."""
        with self.lock:
            h = self._heard
            if h is None or h.closed:
                return
            h.closed = True
            if how == "end" and h.mark is not None and h.length:      # 마지막으로 본 자리부터 끝까지
                left = h.length - h.mark[1]
                if 0 < left <= self.clock() - h.mark[2] + HEAR_SLACK:
                    h.secs += left
            secs, length, counted = round(h.secs, 1), h.length, self._counted == h.inst
            skipped = how == "skip" and sounding and secs > 0
            at = time.time()
            with self._notes_lock:
                if h.row is not None:
                    self._notes.append(lambda: _note_play(h.row, secs, how))
                elif skipped and not counted:
                    self._notes.append(lambda: _note_skip(h.tid, at, secs, length, h.auto))
                if h.auto and how == "skip" and (counted or skipped) and self.on_auto_skip:
                    self._notes.append(lambda: self.on_auto_skip(h.tid))

    def _flush_notes(self) -> None:
        """모아 둔 들은 기록을 데이터베이스에 적는다(감시 스레드·끌 때)."""
        while True:
            with self._notes_lock:
                if not self._notes:
                    return
                fn = self._notes.pop(0)
            try:
                fn()
            except Exception:
                log.exception("들은 기록을 적지 못했습니다")

    def _live_id(self, uid: str) -> tuple[bool, int | None]:
        """(알아봤나, 이 서버가 보는 그 uid 의 장치 번호 — 장치가 빠졌으면 None). find_uid 가 없거나 읽지 못하면 (False, None)."""
        if self.find_uid is None:
            return False, None
        try:
            return True, self.find_uid(uid)
        except OSError as e:
            log.warning("출력 장치 번호를 읽지 못했습니다(%s) — 번호를 맞춰 보지 않고 넘어갑니다", e)
            return False, None

    def _dev_name(self, uid: str) -> str:
        name = ""
        if self.device_name:
            try:
                name = (self.device_name() or "").strip()
            except Exception:
                name = ""
        if not name:
            held = (self.status or {}).get("device") or {}
            name = (held.get("name") or "").strip() if held.get("uid") == uid else ""
        return name or uid

    def _ensure_device(self, why: str | None = None) -> None:
        """엔진이 설정의 출력 장치를 쥐고 있게 한다. 이미 open 했어도 엔진이 쥔 장치 번호(status.device.id)가 엔진이 지금 그 uid 에서
        보는 번호와 다르면(장치를 껐다 켜서 macOS 가 새 번호를 줌, 옛 번호는 '!obj' — engine.DeviceIds) open 을 다시 보낸다.
        엔진의 open 은 uid 로 장치를 새로 찾는다(장치를 놓고 다시 잡느라 5~6초 — 멀쩡할 때 보내면 안 된다).
        장치가 빠졌으면 open 을 보내지 않고 알린다.
        why: 다시 여는 까닭(기록용, '!obj' 로 거절된 뒤 다시 열 때)."""
        uid = (self.device() or "").strip()
        if not uid:
            raise PlayerError("출력 장치를 고르지 않았습니다. 설정 › 오디오에서 골라 주세요")
        st = self.status or {}
        held = st.get("device") or {}
        ids = self.engine.ids
        checked, seen = self._live_id(uid)
        if why or (checked and seen is None):
            ids.forget()                     # '!obj' 였거나 장치가 빠졌다: 저장해 둔 번호는 더 믿지 않는다
        if checked and seen is None:
            raise PlayerError(f"출력 장치 «{self._dev_name(uid)}»이(가) 연결되어 있지 않습니다(꺼졌거나 케이블이 빠졌을 수 있습니다)")
        new = ids.moved_to(uid, held, seen) if held.get("uid") == uid else None
        if self._opened == uid and held and new is None:
            return
        try:
            self.engine.call("open", device=uid)
        except EngineDown:
            raise
        except EngineError as e:
            raise PlayerError(f"출력 장치를 열지 못했습니다: {e}") from None
        self._opened = uid
        self._ends = 0                       # open 하면 엔진이 notes 를 비운다
        if new is not None:
            log.warning("출력 장치 번호가 바뀌어(%s → %s, 장치를 다시 연결한 것으로 보임) 다시 엶: %s", device_no(held), new,
                        self._dev_name(uid))
        elif why:
            log.warning("출력 장치를 다시 엶(%s): %s", why, self._dev_name(uid))
        if new is not None or why:
            self._status()                   # 엔진이 새로 쥔 번호를 곧바로 읽어 둔다(낡은 status 를 보고 또 다시 열지 않게)

    def _refuse(self, i: int, why: str) -> None:
        tid = self.queue[i]
        t = self._track(tid)
        self.refused[tid] = f"재생 엔진이 열지 못함: {why}"
        log.warning("엔진이 곡을 받지 않음(%s): %s", t and os.path.basename(t["path"]), why)

    def _start_at(self, index: int, pos: float = 0.0, play: bool = True, kind: str = "skip", why: str = "",
                  notice: str | None = None, keep: bool = True, retry_device: bool = True) -> None:
        """대기열 index 번째 곡(틀 수 없으면 그 뒤 첫 곡)부터 엔진에 새로 넣는다. play 면 튼다.
        keep: 엔진이 장치를 쥐고 있으면 놓지 않고 넘어간다(load keep_device). 출력 장치를 바꿀 때만 False.
        재생은 load {keep_device, play:true, start_sec} 한 번으로 보낸다. 그것이 거절되면 장치 탓인지 곡 탓인지 가르려고
        예전 길(load → seek → play)로 다시 해 본다 — 곡을 열지 못하면 그 곡을 못 트는 곡으로 적고 다음 곡으로 간다.
        0.5.6: 엔진이 '!obj'(죽은 장치 번호)로 거절하면 그 가름보다 먼저 — 곡을 못 트는 곡으로 적지 않고 장치를 다시 열어
        한 번만 다시 해 본다(retry_device). 또 '!obj' 면 그대로 알린다.
        notice: 화면에 띄울 알림(엔진을 다시 띄웠을 때). 곡이 엔진에 들어가는 순간 함께 바꾼다(앞 알림이 잠깐 남지 않게)."""
        with self._busy:
            old_key = self._cur_key()
            st0 = self.status or {}
            ur0 = self._ur_start
            self._ensure_device()
            for attempt in (1, 2):
                try:
                    j, start, kept, gain = self._feed(index, pos, play, keep)
                    break
                except _BadDevice as bad:
                    index, pos = bad.index, bad.pos
                    if attempt == 2 or not retry_device:
                        self.want = "stopped"
                        if bad.loaded:
                            self._eng, self._eng_idx, self._gains = [self.keys[bad.index]], 0, {}
                        raise PlayerError(f"재생을 시작하지 못했습니다: {bad.err}") from None
                    log.warning("재생 엔진이 출력 장치를 쓰지 못했습니다(%s) — 장치를 다시 열고 한 번 더 해 봅니다", bad.err)
                    self._opened = None
                    self._ensure_device(why="재생 엔진이 장치를 쓰지 못함 '!obj'")
            with self.lock:
                self.current = j
                self._eng = [self.keys[j]]
                self._gains = {self.keys[j]: gain}
                self._eng_idx = 0
                self._inst += 1
                self._begin()
                self._ur_start = int(st0.get("underruns") or 0)
                self.notice = notice
                self.error = None
                self._pos = start
                self.want = "playing" if play else "stopped"
            self._record(kind, old_key, self.keys[j], st0, why=why, ur0=ur0, kept_device=kept)
            st = self._status()
            self._top_up(st)
        self._save_state()

    def _feed(self, index: int, pos: float, play: bool, keep: bool) -> tuple[int, float, bool | None, tuple]:
        """_start_at 의 몸통: 곡을 엔진에 넣고(play 면 튼다) (곡 자리, 시작 위치, 장치를 놓지 않았나, 이득 _gain)을 돌려준다.
        엔진이 '!obj' 로 거절하면 _BadDevice — 곡 탓이 아니니 못 트는 곡으로 적지 않는다."""
        kept = None
        for _ in range(len(self.queue) + 1):
            with self.lock:
                j = self._first_playable(index)
                if j is None:
                    raise PlayerError("틀 수 있는 곡이 대기열에 없습니다" + (" (못 트는 형식이거나 파일이 없습니다)" if self.queue else ""))
                t = self._track(self.queue[j])
            gain = self._gain(t)
            g = {"gains_db": [gain[1]]} if gain[1] else {}
            start = round(pos, 3) if 0.5 < pos < (t.get("duration") or 0) - 0.5 else 0.0
            if play:
                try:
                    r = self.engine.call("load", paths=[t["path"]], keep_device=keep, play=True, start_sec=start, **g)
                    return j, start, bool(r.get("kept_device")), gain
                except EngineDown:
                    raise
                except EngineError as e:
                    if bad_object(e):
                        raise _BadDevice(e, j, pos) from None
                    log.warning("한 번에 넣고 틀기가 거절됨(%s) — 나눠서 다시 해 봅니다", e)
            try:
                self.engine.call("load", paths=[t["path"]], **g)
            except EngineDown:
                raise
            except EngineError as e:
                if bad_object(e):
                    raise _BadDevice(e, j, pos) from None
                self._refuse(j, str(e))
                index = j + 1
                pos = 0.0
                continue
            if start:
                try:
                    self.engine.call("seek", sec=start)
                except EngineDown:
                    raise
                except EngineError as e:
                    if bad_object(e):
                        raise _BadDevice(e, j, pos, loaded=True) from None
                    log.warning("위치를 되살리지 못함: %s", e)
                    start = 0.0
            if play:
                try:
                    self.engine.call("play")
                except EngineDown:
                    raise
                except EngineError as e:
                    if bad_object(e):
                        raise _BadDevice(e, j, pos, loaded=True) from None
                    self.want = "stopped"
                    self._eng, self._eng_idx, self._gains = [self.keys[j]], 0, {self.keys[j]: gain}
                    raise PlayerError(f"재생을 시작하지 못했습니다: {e}") from None
                kept = False
            return j, start, kept, gain
        raise PlayerError("틀 수 있는 곡을 찾지 못했습니다")

    def _redo_on_device(self, e: EngineError, play: bool, index: int | None = None, pos: float | None = None,
                        kind: str = "reload") -> None:
        """장치를 쓰는 엔진 명령(play·pause·jump·seek)이 '!obj'(죽은 장치 번호)로 거절됐다(0.5.6): 장치를 다시 열고
        그 곡(index, 없으면 지금 곡)을 그 자리(pos, 없으면 마지막 위치)부터 한 번만 다시 넣는다. play 가 거짓이면 넣기만 한다.
        '!obj' 가 아니면 e 를 그대로 다시 던진다."""
        if not bad_object(e):
            raise e
        with self.lock:
            i = self.current if index is None else index
            p = self._pos if pos is None else pos
        if i is None:
            raise PlayerError(f"재생을 시작하지 못했습니다: {e}") from None
        log.warning("재생 엔진이 출력 장치를 쓰지 못했습니다(%s) — 장치를 다시 열고 한 번 더 해 봅니다", e)
        self._opened = None
        self._ensure_device(why="재생 엔진이 장치를 쓰지 못함 '!obj'")
        self._start_at(i, pos=p, play=play, kind=kind, why="출력 장치를 다시 엶", retry_device=False)

    def _top_up(self, st: dict) -> None:
        """지금 곡이 LEAD 초보다 적게 남았고 엔진에 다음 곡이 없으면 다음 곡을 넣는다."""
        if st.get("state") not in ("playing", "paused"):
            return
        tr = st.get("track") or {}
        idx = tr.get("index")
        with self._busy:
            with self.lock:
                if not isinstance(idx, int) or idx != len(self._eng) - 1 or self.current is None:
                    return
                if self._eng[idx] != self._cur_key():
                    return                    # 지금 곡을 아직 모른다(바로잡는 중)
                left = (tr.get("duration_sec") or 0) - (tr.get("position_sec") or 0)
                if left > LEAD:
                    return
                start = self.current
            for _ in range(20):
                with self.lock:
                    n = self._next_playable(start)
                    if n is None:
                        return
                    t, key = self._track(self.queue[n]), self.keys[n]
                    path, gain = t["path"], self._gain(t, after=self._eng[-1])
                try:
                    self.engine.call("enqueue", path=path, **({"gain_db": gain[1]} if gain[1] else {}))
                except EngineDown:
                    raise
                except EngineError as e:
                    with self.lock:
                        self._refuse(n, str(e))
                    start = n
                    continue
                with self.lock:
                    self._eng.append(key)
                    self._gains[key] = gain
                log.debug("다음 곡을 엔진에 넣음: %s", os.path.basename(path or ""))
                return

    def _cur_key(self) -> int | None:
        with self.lock:
            c = self.current
            return self.keys[c] if c is not None and 0 <= c < len(self.keys) else None

    def _record(self, kind: str, old_key: int | None, new_key: int | None, st: dict, why: str = "",
                switch_ms: float | None = None, ur0: int | None = None, kept_device: bool | None = None) -> None:
        if not self.transitions or old_key is None or new_key is None or old_key == new_key:
            return
        with self.lock:
            def track_of(key):
                try:
                    return self._track(self.queue[self.keys.index(key)])
                except ValueError:
                    return None
            a, b = track_of(old_key), track_of(new_key)
        if not a or not b:
            return
        rec = {"at": round(time.time(), 1), "kind": kind, "from": a.get("title") or os.path.basename(a["path"]),
               "to": b.get("title") or os.path.basename(b["path"]), "from_artist": a.get("artist") or "",
               "to_artist": b.get("artist") or "", "from_fmt": _fmt(a), "to_fmt": _fmt(b),
               "underruns": max(0, int(st.get("underruns") or 0) - (self._ur_start if ur0 is None else ur0)) if st else 0}
        if switch_ms is not None:
            rec["rate_switch_ms"] = round(float(switch_ms), 1)
        if why:
            rec["why"] = why
        if kept_device is not None:
            rec["kept_device"] = kept_device       # 장치를 놓지 않고 넘어갔나(load keep_device · jump 는 늘 참)
        try:
            self.transitions.record(rec)
        except Exception:
            log.exception("넘김 기록 실패")

    # ------------------------------------------------------------ 조작

    def play_tracks(self, track_ids: list[int], start: int = 0, owner: object | None = None) -> list[int]:
        """대기열을 새로 짜서 튼다. owner: 누가 짰나(self.owner) — 재생목록 진행(app/playlists.py)만 표를 넘기고, 그 밖에는 None 이라
        사람이 다른 것을 틀면 앞 표가 저절로 지워진다. 새 대기열 항목의 열쇠들을 돌려준다."""
        if not track_ids:
            return []
        with self._busy:                     # 감시가 앞 대기열의 끝을 정리하는 사이에 끼어들지 않는다
            self._finish("stop")             # 대기열을 통째로 바꾼다
            with self.lock:
                self.queue = list(track_ids)
                self.keys = keys = [next(self._keyseq) for _ in track_ids]
                self._auto.clear()
                self.current = None
                self.session += 1
                self.owner = owner
                keys = list(keys)
            self._start_at(max(0, min(start, len(track_ids) - 1)))
        return keys

    def jump(self, index: int) -> None:
        """대기열 index 번째 곡으로(대기열 화면에서 곡 고르기)."""
        if not 0 <= index < len(self.queue):
            raise PlayerError("그 곡이 대기열에 없습니다. 화면을 다시 열어 보세요")
        self._go(index)

    def _eng_pos(self, st: dict, index: int) -> int | None:
        """대기열 index 번째 곡이 엔진 대기열의 몇 번째에 있나 — 엔진이 장치를 쥐고 지금 곡을 틀고 있을 때만(아니면 None)."""
        tr = st.get("track") or {}
        idx = tr.get("index")
        with self.lock:
            if (st.get("state") not in ("playing", "paused") or st.get("released") or not isinstance(idx, int)
                    or not 0 <= idx < len(self._eng) or self._eng[idx] != self._cur_key() or not 0 <= index < len(self.keys)):
                return None
            want = self.keys[index]
            hits = [k for k, key in enumerate(self._eng) if key == want]
        return min(hits, key=lambda k: abs(k - idx)) if hits else None

    def _go(self, index: int) -> None:
        """대기열 index 번째 곡으로 넘어간다. 엔진 대기열에 그 곡이 있으면 jump, 없으면 keep_device load — 어느 쪽이든
        엔진이 장치를 쥐고 있으면 놓지 않는다."""
        with self._busy:
            st = self._status()
            # 다른 곡으로 넘기면 «넘김», 같은 곡을 처음부터 다시 틀면 «멈춤»(넘긴 것이 아니다)
            other = 0 <= index < len(self.keys) and self.keys[index] != self._cur_key()
            self._finish("skip" if other else "stop", sounding=st.get("state") == "playing")
            k = self._eng_pos(st, index)
            if k is not None and self._gain_changed(index):
                k = None                     # 엔진에 옛 이득(음량 맞추기)으로 들어 있다: 새로 넣는다
            if k is not None:
                try:
                    self._engine_jump(st, k)
                    return
                except EngineDown:
                    raise
                except EngineError as e:
                    if bad_object(e):
                        self._redo_on_device(e, play=True, index=index, pos=0.0, kind="skip")
                        return
                    log.warning("엔진 jump 가 거절됨(%s) — 그 곡을 새로 넣습니다", e)
            self._start_at(index)

    def _engine_jump(self, st: dict, k: int) -> None:
        old, ur0 = self._cur_key(), self._ur_start
        r = self.engine.call("jump", index=k)
        got = r.get("index") if isinstance(r.get("index"), int) else k
        if r.get("state") == "paused":
            self.engine.call("play")       # 일시정지 중에 곡을 고르면 튼다(예전 load 길과 같게)
        with self.lock:
            key = self._eng[got] if 0 <= got < len(self._eng) else None
            if key in self.keys:
                self.current = self.keys.index(key)
            self._eng_idx = got
            self._inst += 1
            self._begin()
            self._ur_start = int(st.get("underruns") or 0)
            self._pos = 0.0
            self.want = "playing"
            self.error = None
            new = self._cur_key()
        self._record("skip", old, new, st, ur0=ur0, kept_device=True)
        st2 = self._status()
        self._sync_next(st2)
        self._top_up(self.status or st2)
        self._save_state()

    def next(self) -> None:
        with self._busy:
            self._status()
            with self.lock:
                cur = self.current
                n = self._next_playable(cur) if cur is not None else None
            if n is None:
                return
            self._go(n)

    def previous(self) -> None:
        """3초를 넘게 들었으면 곡 처음으로, 아니면 앞 곡으로."""
        with self._busy:
            st = self._status()
            tr = st.get("track") or {}
            with self.lock:
                cur = self.current
                p = self._prev_playable(cur) if cur is not None else None
            if cur is None:
                return
            if (tr.get("position_sec") or 0) > 3 or p is None:
                self.seek(0)
                return
            self._go(p)

    def toggle(self) -> None:
        with self._busy:
            st = self._status()
            state = st.get("state")
            if state == "playing":
                try:
                    self.engine.call("pause")
                except EngineError as e:
                    self._redo_on_device(e, play=False)      # '!obj' 면 장치를 다시 열고 그 자리에 넣어만 둔다(소리는 멈춘다)
                    return
                self.want = "paused"
            elif state == "paused":
                try:
                    self.engine.call("play")
                except EngineError as e:
                    self._redo_on_device(e, play=True)
                    return
                self.want = "playing"
            else:
                with self.lock:
                    if not self.queue:
                        return
                    cur = self.current if self.current is not None else 0
                    tr = st.get("track") or {}
                    ready = (tr.get("path") and self._path(cur) and nfc(tr["path"]) == nfc(self._path(cur))
                             and isinstance(tr.get("index"), int) and tr["index"] < len(self._eng)
                             and self._eng[tr["index"]] == self.keys[cur])
                if ready and self._opened:
                    try:
                        self.engine.call("play")
                    except EngineError as e:
                        if bad_object(e):
                            self._redo_on_device(e, play=True)
                            return
                        raise PlayerError(f"재생을 시작하지 못했습니다: {e}") from None
                    self.want = "playing"
                else:
                    self._start_at(cur, pos=self._pos)
                    return
            self._status()
        self._save_state()

    def device_changed(self) -> None:
        """설정에서 출력 장치를 바꿨다. 틀던 곡이 있으면 새 장치로 같은 자리부터 다시 튼다."""
        with self._busy:
            self._opened = None
            try:
                st = self._status()
            except EngineError:
                return
            with self.lock:
                cur, pos = self.current, self._pos
            if st.get("state") in ("playing", "paused") and cur is not None:
                playing = st.get("state") == "playing"
                try:
                    self._start_at(cur, pos=pos, play=playing, kind="reload", why="출력 장치를 바꿈", keep=False)
                except PlayerError as e:
                    self.error = str(e)
            elif st.get("device"):
                try:
                    self.engine.call("stop")
                except EngineError:
                    pass

    def stop(self) -> None:
        with self._busy:
            self._finish("stop")
            self.engine.call("stop")
            self.want = "stopped"
            self._pos = 0.0                  # 엔진은 멈추면 지금 곡의 처음으로 돌아간다
            self.error = None
            self._status()
        self._save_state()

    def seek(self, seconds: float) -> None:
        seconds = max(0.0, float(seconds))
        with self._busy:
            st = self._status()
            if st.get("state") in ("playing", "paused"):
                try:
                    self.engine.call("seek", sec=round(seconds, 3))
                except EngineDown:
                    raise
                except EngineError as e:
                    if bad_object(e):
                        self._redo_on_device(e, play=st.get("state") == "playing", pos=seconds)
                        return
                    raise PlayerError(f"위치를 옮기지 못했습니다: {e}") from None
                self._pos = seconds
                if self._heard is not None:
                    self._heard.mark = None  # 옮긴 자리부터 다시 잰다(건너뛴 만큼은 들은 것이 아니다)
                self._top_up(self._status())
            elif self.current is not None:
                self._start_at(self.current, pos=seconds, play=False, keep=False)
                self._pos = seconds
        self._save_state()

    def enqueue(self, track_ids: list[int], next_up: bool = False) -> None:
        with self.lock:
            empty = not self.queue
        if empty:
            self.play_tracks(track_ids)
            return
        with self.lock:
            new = [next(self._keyseq) for _ in track_ids]
            if next_up and self.current is not None:
                pos = self.current + 1
                self.queue[pos:pos] = track_ids
                self.keys[pos:pos] = new
            else:
                self.queue.extend(track_ids)
                self.keys.extend(new)
        self._after_edit()

    # 대기열 화면에서 쓰는 손질: 다음 곡 모두 지우기·한 곡 빼기·다음 곡 섞기. 지금 곡은 건드리지 않는다.
    # 엔진에 미리 넣어 둔 다음 곡이 이 손질로 달라지면 곧바로 replace_next 로 바꾼다(_after_edit → _sync_next).

    def _after_edit(self) -> None:
        """대기열을 손질한 뒤: 저장하고, 감시 한 바퀴를 곧바로 돌린다(엔진이 넘어간 것을 먼저 반영한 뒤 다음 곡을 맞춘다)."""
        self._save_state()
        try:
            with self._busy:
                self._refresh()
        except Exception:
            log.exception("대기열 손질 뒤 엔진과 맞추지 못했습니다 — 감시가 다시 해 봅니다")
            self.wake()
        self._save_state()

    def clear_upcoming(self) -> None:
        with self.lock:
            if self.current is None:
                self.queue, self.keys = [], []
            else:
                del self.queue[self.current + 1:]
                del self.keys[self.current + 1:]
        self._after_edit()

    def shuffle_upcoming(self) -> None:
        with self.lock:
            pos = 0 if self.current is None else self.current + 1
            tail = list(zip(self.queue[pos:], self.keys[pos:]))
            random.shuffle(tail)
            self.queue[pos:] = [t for t, _ in tail]
            self.keys[pos:] = [k for _, k in tail]
        self._after_edit()

    def remove(self, index: int) -> None:
        with self.lock:
            if not 0 <= index < len(self.queue):
                raise PlayerError("그 곡이 대기열에 없습니다. 화면을 다시 열어 보세요")
            cur = self.current
            active = (self.status or {}).get("state") in ("playing", "paused")
            if active and cur is not None and index <= cur:
                raise PlayerError("지금 나오는 곡과 지난 곡은 뺄 수 없습니다")
            del self.queue[index]
            del self.keys[index]
            if cur is not None and index < cur:
                self.current = cur - 1
            elif cur is not None and index == cur:
                self.current = min(cur, len(self.queue) - 1) if self.queue else None
        self._after_edit()

    # ------------------------------------------------------------ 감시

    def _refresh(self, sync: bool = True) -> None:
        try:
            st = self._status()
        except EngineDown as e:
            self._engine_lost(e)
            return
        if self.on_status:
            try:
                self.on_status(st)
            except Exception:
                log.exception("엔진 상태를 받아 할 일(소리 처리 맞추기)이 실패했습니다")
        if self._restored:
            self._adopt(st)
        state = st.get("state")
        tr = st.get("track") or {}
        idx = tr.get("index")
        correct: tuple | None = None
        moved: tuple | None = None
        # 엔진이 넘기다 건너뛴 곡(열지 못한 곡)은 못 트는 곡으로 적어 둔다
        for s in st.get("skipped") or []:
            k = s.get("index")
            with self.lock:
                key = self._eng[k] if isinstance(k, int) and 0 <= k < len(self._eng) else None
                if key in self.keys:
                    tid = self.queue[self.keys.index(key)]
                    if tid not in self.refused:
                        self.refused[tid] = f"재생 엔진이 열지 못함: {s.get('reason') or ''}".strip()
        with self.lock:
            if state in ("playing", "paused") and isinstance(idx, int) and idx < len(self._eng):
                key = self._eng[idx]
                if self._eng_idx is not None and idx > self._eng_idx:
                    # 엔진이 스스로 다음 곡으로 넘어갔다(틈 없이, 또는 레이트를 바꾸고)
                    old = self._cur_key()
                    cur = self.current
                    want_i = self._next_playable(cur) if cur is not None else None
                    want_key = self.keys[want_i] if want_i is not None else None
                    self._finish("end")
                    if key != want_key:
                        correct = (want_i, old)
                    else:
                        self.current = want_i
                        self._inst += 1
                        self._begin()
                        self._pos = 0.0
                        moved = (old, key, int(self._ur_start))
                        self._ur_start = int(st.get("underruns") or 0)
                elif key is not None and key in self.keys and self._eng_idx == idx:
                    self.current = self.keys.index(key)    # 대기열 손질로 자리가 옮겨졌을 수 있다
                self._eng_idx = idx
                if correct is None and tr.get("position_sec") is not None:
                    self._pos = float(tr["position_sec"])
                if moved and self._heard is not None:
                    self._hear(st)           # 새 곡은 처음부터 이어졌다: 지금 위치까지가 들은 초
                    self._heard.secs = self._pos
            cur = self.current
            inst = self._inst
        if moved:
            old, key, ur0 = moved
            with self.lock:
                a = self._track(self.queue[self.keys.index(old)]) if old in self.keys else None
                b = self._track(self.queue[self.keys.index(key)]) if key in self.keys else None
            same_rate = bool(a and b and a.get("sample_rate") == b.get("sample_rate"))
            self._record("gapless" if same_rate else "rate", old, key, st, ur0=ur0,
                         switch_ms=None if same_rate else st.get("last_rate_switch_ms"))
        if correct:
            self._correct(*correct)
            return
        # 엔진이 대기열 끝에서 멈췄다(다음 곡을 제때 넣지 못했거나, 정말 끝)
        ends = (st.get("notes") or []).count("대기열 끝")
        if state == "stopped" and self.want == "playing":
            if ends > self._ends:
                self._ends = ends
                self._finish("end" if not st.get("last_error") else "stop")
                with self.lock:
                    n = self._next_playable(self.current) if self.current is not None else None
                if n is not None:
                    try:
                        self._start_at(n, kind="reload", why="다음 곡을 엔진에 제때 넣지 못함")
                    except (PlayerError, EngineError) as e:
                        self.error = str(e)
                        self.want = "stopped"
                    return
                if not st.get("last_error") and self._continue_after_end():
                    return
                self.want = "stopped"
                self._pos = 0.0
                log.info("대기열 끝")
            elif st.get("last_error"):
                self._finish("stop")
                self.want = "stopped"
                self.error = f"재생 엔진이 멈춤: {st['last_error']}"
        self._ends = ends                    # 장치를 새로 잡으면 엔진이 notes 를 비운다: 줄어든 수도 따라간다(안 그러면 두 번째 끝을 놓친다, 0.5.16)
        if state == "stopped" and self.want == "stopped" and not self.engine.flags_ok(st):
            self._restart_for_flags()
            return
        # 들은 곡 세기
        if state == "playing" and cur is not None and self._counted != inst and isinstance(idx, int) \
                and idx < len(self._eng) and self._eng[idx] == self._cur_key():
            length = tr.get("duration_sec") or 0
            need = min(COUNT_AFTER, length * 0.5) if length else COUNT_AFTER
            if (tr.get("position_sec") or 0) >= need:
                self._counted = inst
                t = self._track(self.queue[cur]) if cur < len(self.queue) else None
                if t:
                    try:
                        row = self.on_played(t)
                        h = self._heard
                        if isinstance(row, int) and h is not None and h.inst == inst:
                            h.row = row
                            db.conn().execute("UPDATE plays SET length = ?, auto = ? WHERE id = ?",
                                              (length or None, int(h.auto), row))
                            db.conn().commit()
                    except Exception:
                        log.exception("청취 기록 실패")
        try:
            if sync:
                self._sync_next(st)
            self._top_up(st)
        except EngineDown as e:
            self._engine_lost(e)

    def _continue_after_end(self) -> bool:
        """대기열이 저절로 끝났다(엔진의 «대기열 끝», 오류 없음, 사람이 바라는 상태는 재생): on_queue_end 가 준 곡을 대기열 끝에
        더하고 그 첫 곡부터 튼다. 더할 곡이 없으면 False(부른 쪽이 전과 같이 멈춘다). 소리·볼륨 설정은 그대로다."""
        fn = self.on_queue_end
        if fn is None:
            return False
        with self.lock:
            done = list(self.queue)
        try:
            ids = [int(i) for i in (fn(done) or [])]
        except Exception:
            log.exception("대기열 끝: 이어 틀 추천 곡을 고르지 못했습니다")
            return False
        ids = [i for i in ids if self.why_not(self._track(i)) is None]
        if not ids:
            return False
        with self.lock:
            start = len(self.queue)
            keys = [next(self._keyseq) for _ in ids]
            self.queue.extend(ids)
            self.keys.extend(keys)
            self._auto.update(keys)
        log.info("대기열 끝: 추천 곡 %d곡을 더해 이어 틂", len(ids))
        try:
            self._start_at(start, kind="reload", why="대기열 끝 — 추천 곡 이어 듣기", notice=AUTO_NOTICE)
        except (PlayerError, EngineError) as e:
            self.error = str(e)
            self.want = "stopped"
        return True

    def _sync_next(self, st: dict, retry: bool = True) -> None:
        """엔진에 미리 넣어 둔 다음 곡(지금 곡 바로 뒤)이 지금 대기열의 다음 곡과 다르면 replace_next 로 바꾼다.
        아직 넣지 않았으면 할 일이 없다(_top_up 이 바른 곡을 넣는다). 그 뒤의 곡들은 엔진이 넘어간 뒤에 같은 식으로 본다.
        - next_started(다음 곡 샘플이 이미 장치로 감): 그대로 둔다. 넘어간 뒤 _refresh 가 바른 곡으로 다시 넣는다(_correct).
        - index_mismatch(그사이 곡이 넘어감): 엔진 상태를 다시 읽어 넘어간 것을 반영한 뒤 한 번 더 보낸다."""
        if st.get("state") not in ("playing", "paused") or st.get("released"):
            return
        idx = (st.get("track") or {}).get("index")
        with self.lock:
            if (not isinstance(idx, int) or not 0 <= idx < len(self._eng) or self._eng_idx != idx
                    or self._eng[idx] != self._cur_key()):
                return
            tail = self._eng[idx + 1:]
            if not tail:
                return
            n = self._next_playable(self.current) if self.current is not None else None
            want = self.keys[n] if n is not None else None
            if want is not None and tail[0] == want:
                return
            t = self._track(self.queue[n]) if n is not None else None
            paths = [t["path"]] if t else []
            gain = self._gain(t, after=self._eng[idx]) if t else None
            keys = [want] if want is not None else []
            if self._sync_failed == (idx, want, tuple(tail)):
                return
        try:
            r = self.engine.call("replace_next", paths=paths, after_index=idx, **({"gains_db": [gain[1]]} if gain and gain[1] else {}))
        except EngineDown:
            raise
        except EngineError as e:
            if e.code == "next_started":
                log.debug("다음 곡이 이미 장치로 가기 시작해 바꾸지 않음 — 넘어간 뒤 바로잡습니다")
                return
            if e.code == "index_mismatch" and retry:
                log.info("곡이 그사이 넘어갔습니다(엔진 %s번째) — 상태를 다시 읽고 다음 곡을 다시 맞춥니다", e.data.get("current_index"))
                self._refresh(sync=False)
                if self.status:
                    self._sync_next(self.status, retry=False)
                return
            with self.lock:
                self._sync_failed = (idx, want, tuple(tail))
                if e.code is None and n is not None:
                    self._refuse(n, str(e))      # 곡을 열지 못했다: 못 트는 곡으로 적고 다음 바퀴에 그다음 곡으로
            log.warning("미리 넣어 둔 다음 곡을 바꾸지 못했습니다: %s", e)
            return
        with self.lock:
            self._eng = self._eng[:idx + 1] + keys
            if gain:
                self._gains[keys[0]] = gain
            self._sync_failed = None
        log.info("미리 넣어 둔 다음 곡을 바꿈: %s (버린 프레임 %s)",
                 os.path.basename(paths[0]) if paths else "뒤 곡 모두 뺌", r.get("discarded_frames"))

    def _restart_for_flags(self) -> None:
        """엔진이 설정(일시정지 뒤 장치 놓기 초·상태 파일 자리)과 다른 값으로 떠 있다: 멈춰 있으니 다시 띄운다.
        같은 설정으로는 한 번만 해 본다(다시 띄워도 맞지 않으면 거듭하지 않는다)."""
        want = (self.engine.want_release(), str(self.engine.state_file))
        if self._flags_tried == want:
            return
        self._flags_tried = want
        self.restart_engine("설정과 다른 값으로 떠 있음(일시정지 뒤 장치 놓기·상태 파일 자리)")

    def restart_engine(self, why: str) -> None:
        with self._busy:
            with self.lock:
                self._opened = None
                self._eng, self._eng_idx = [], None
                self._ends = 0
                self.status = None
            try:
                self.engine.restart(why)
                self._status()
            except EngineError as e:
                log.warning("재생 엔진을 다시 띄우지 못했습니다: %s", e)
                self.wake()

    def _correct(self, want_i: int | None, old_key: int | None) -> None:
        """엔진이 넘어간 다음 곡이 지금 대기열의 다음 곡과 다르다(넣어 둔 뒤 대기열을 손질했다). 바른 곡으로 다시 넣는다."""
        if want_i is None:
            log.info("넣어 둔 다음 곡이 대기열에서 빠졌고 뒤에 곡이 없어 멈춥니다")
            try:
                self.engine.call("stop")
            except EngineError:
                pass
            self.want = "stopped"
            return
        with self.lock:
            # 앞 곡을 기준으로 다시 넣는다(넘김 기록의 «앞 곡»이 맞게)
            if old_key in self.keys:
                self.current = self.keys.index(old_key)
        try:
            self._start_at(want_i, kind="reload", why="미리 넣어 둔 다음 곡이 대기열 손질로 달라짐")
        except (PlayerError, EngineError) as e:
            self.error = str(e)

    def _engine_lost(self, e: Exception) -> None:
        """엔진에 닿지 않는다: 다시 띄우고, 틀던 곡을 마지막 위치부터 다시 넣는다."""
        with self.lock:
            self.connected, self.error = False, str(e)
            self.status = None                   # 죽은 엔진의 마지막 상태를 «재생 중»으로 보이지 않게
            self._opened = None
            self._eng, self._eng_idx = [], None
            self._ends = 0
        try:
            fresh = self.engine.ensure()
        except EngineDown as e2:
            self.error = str(e2)
            return
        self.connected = True
        if not fresh:
            return
        with self.lock:
            cur, want, pos = self.current, self.want, self._pos
        if cur is None or want == "stopped":
            self.error = None
            return
        log.warning("재생 엔진이 죽어서 다시 띄웠습니다. %s번째 곡 %.1f초부터 다시 넣습니다", cur + 1, pos)
        try:
            self._start_at(cur, pos=pos, play=want == "playing", kind="reload", why="재생 엔진을 다시 띄움",
                           notice="재생 엔진이 멈춰서 다시 띄웠습니다")
            if want == "paused":
                self.want = "stopped"
        except (PlayerError, EngineError) as e3:
            self.error = str(e3)

    def _delay(self) -> float:
        st = self.status or {}
        if not self.connected:
            return 2.0
        if st.get("state") == "playing":
            tr = st.get("track") or {}
            left = (tr.get("duration_sec") or 0) - (tr.get("position_sec") or 0)
            return POLL_FAST if 0 <= left < 1.5 or abs(left - LEAD) < 0.6 else POLL
        return POLL if st.get("state") == "paused" else POLL_IDLE

    def _poll_loop(self) -> None:
        fails = 0
        while not self._stop.is_set():
            # 이 스레드가 죽으면 다음 곡 넣기·청취 기록·대기열 저장이 모두 멈춘다. 한 바퀴에서 무슨 예외가 나도 기록하고 계속 돈다.
            try:
                with self._busy:
                    self._refresh()
                self._flush_notes()
                self._save_state()
                fails = 0
            except Exception:
                fails += 1
                if fails <= 3 or fails % 60 == 0:
                    log.exception("재생 감시 한 바퀴가 실패했습니다(%d번째). 계속 돕니다", fails)
            self._wake.wait(self._delay() if fails <= 3 else 2.0)
            self._wake.clear()

    # ------------------------------------------------------------ 상태

    def snapshot(self) -> dict:
        with self.lock:
            st = self.status or {}
            tr = st.get("track") or {}
            idx = tr.get("index")
            cur = self.current
            mine = (isinstance(idx, int) and idx < len(self._eng) and self._eng[idx] is not None
                    and self._eng[idx] == self._cur_key())
            state = st.get("state") if self.connected else "stopped"
            if state in ("playing", "paused") and not mine:
                state = "stopped"
            return {
                "connected": self.connected,
                "error": self.error,
                "notice": self.notice,
                "state": state or "stopped",
                "want": self.want,
                "position": tr.get("position_sec") if mine else (self._pos if cur is not None else None),
                "duration": tr.get("duration_sec") if mine else None,
                "engine_track": mine,
                "released": bool(st.get("released")) if self.connected else False,
                "status": st,
                "status_age": round(time.monotonic() - self.status_at, 3) if self.status else None,
                "queue_length": len(self.queue),
                "current_index": cur,
                "current_track_id": self.queue[cur] if cur is not None and cur < len(self.queue) else None,
                "device_set": bool((self.device() or "").strip()),
            }

    def next_id(self) -> int | None:
        """지금 곡 다음에 나올 곡의 번호(없으면 None). 셔플은 대기열을 섞는 방식이라 대기열 차례 그대로다. 못 트는 곡은 건너뛴다
        (0.5.9 — 곡 서랍이 다음 곡의 글을 미리 받는다)."""
        with self.lock:
            j = self._next_playable(self.current) if self.current is not None else None
            return self.queue[j] if j is not None else None

    def queue_ids(self) -> list[int]:
        with self.lock:
            return list(self.queue)

    def current_key(self) -> int | None:
        """지금 곡의 대기열 항목 열쇠(없으면 None)."""
        with self.lock:
            return self._cur_key()

    def claim(self, track_ids: list[int], owner: object) -> list[int] | None:
        """지금 대기열이 꼭 track_ids 이면 owner 의 것으로 적고 항목 열쇠들을 준다(서버를 다시 켠 뒤 재생목록 진행 되살리기). 다르면 None."""
        with self.lock:
            if self.queue != list(track_ids) or not self.queue:
                return None
            self.owner = owner
            return list(self.keys)

    def release(self, owner: object) -> None:
        """대기열이 owner 의 것이면 그 표만 뗀다. 대기열과 소리는 그대로다(재생목록 진행이 끝난 뒤, 0.5.16)."""
        with self.lock:
            if self.owner is owner:
                self.owner = None


def _note_play(row: int, listened: float, ended: str) -> None:
    """들은 곡 한 줄(plays)에 실제로 들은 초와 어떻게 끝났는지를 채운다(0.5.15)."""
    con = db.conn()
    con.execute("UPDATE plays SET listened = ?, ended = ? WHERE id = ?", (listened, ended, row))
    con.commit()


def _note_skip(tid: int, at: float, listened: float, length: float | None, auto: bool) -> None:
    """«들었다»로 세기 전에 사람이 넘긴 곡(0.5.15). plays 와 따로 둔다. 그사이 보관함에서 빠진 곡이면 적지 않는다."""
    con = db.conn()
    con.execute("INSERT INTO skips(track_id, at, listened, length, auto) SELECT id, ?, ?, ?, ? FROM tracks WHERE id = ?",
                (at, listened, length, int(auto), tid))
    con.commit()


def record_play(track: dict, vault, fmt: str) -> int:
    """곡 하나를 «들었다»로 남긴다: 데이터베이스 + 옵시디언 청취 기록. plays 줄 번호를 돌려준다(들은 초·끝난 꼴은 나중에 채운다)."""
    import datetime as dt
    now = time.time()
    con = db.conn()
    row = con.execute("INSERT INTO plays(track_id, played_at) VALUES (?, ?)", (track["id"], now)).lastrowid
    con.execute("UPDATE tracks SET play_count = play_count + 1, last_played = ? WHERE id = ?", (now, track["id"]))
    con.commit()
    if vault is None:
        return row
    album = db.row("SELECT * FROM albums WHERE id = ?", (track["album_id"],)) or {}

    def write() -> None:
        # 따로 돌린다: 볼트 폴더 접근이 막혀 있으면 여기서 멈출 수 있다. 그때도 재생 감시는 멈추면 안 된다.
        try:
            note = vault.find_cd_note(album.get("title", ""), album.get("album_artist", ""))
            vault.log_play(dt.datetime.fromtimestamp(now), track["title"] or "", track["artist"] or album.get("album_artist", ""),
                           album.get("title", ""), fmt, note["title"] if note else None)
        except Exception:
            log.exception("옵시디언 청취 기록 실패")

    threading.Thread(target=write, name="vault-log", daemon=True).start()
    return row
