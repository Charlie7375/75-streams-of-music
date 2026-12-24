"""나만의 재생목록(0.5.16): 내 음반의 곡과 Apple Music 보관함의 곡을 한 목록에 섞어 담고, 차례대로 이어 튼다.

두 부분이다.
1. 목록(playlists·playlist_items 표): 만들기·이름·담기·차례·빼기. 내 음반의 곡은 파일 경로로, Apple Music 의 곡은 보관함 번호로 적고
   보이거나 틀 때 지금 곡을 다시 찾는다(resolve).
2. 진행(Conductor): 내 음반은 재생 엔진이, Apple Music 은 Music 앱이 소리를 낸다. 한 대기열에 섞을 수 없으므로 같은 쪽의 곡이 이어지는
   만큼(토막)을 그쪽 대기열에 넣어 틀고, 그 토막이 저절로 끝나거나 마지막 곡에서 «다음»을 누르면 다음 토막을 튼다.

진행이 살아 있는지는 표(토막마다 하나뿐인 객체)로 안다: 토막을 틀 때 그쪽 대기열의 주인으로 적어 두고(player.owner·EndWatch.owner),
사람이 다른 것을 틀면 그 자리가 다른 값으로 바뀌므로 진행은 저절로 끝난 것이 된다. 시간을 재어 짐작하지 않는다.

소리·장치·Music 앱은 직접 건드리지 않는다. 모두 Ports(app/main.py 가 채운다)를 거친다 — 시험은 가짜 Ports 로 돈다.
"""
from __future__ import annotations

import json
import logging
import os
import random
import threading
import time
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable

from . import db, recommend

log = logging.getLogger("1975")

NAME_MAX = 80
ADD_MAX = 2000               # 한 번에 담는 곡 수
AM_SEG_MAX = 200             # Apple Music 토막 하나의 곡 수(«75 이어 듣기»에 한 곡씩 담는다 — 너무 길면 담는 데 오래 걸린다)
NOTICE_KEEP = 60.0           # 진행을 멈춘 까닭을 /api/now 의 notice 로 내는 초
FIRST_LOOK = 10.0            # Music 앱에 토막을 맡기고 이만큼(초) 안에는 앞 곡이 보여도 기다린다
COVERS = 4
GONE_LOCAL = "보관함에서 이 파일을 찾을 수 없습니다(옮기거나 지웠을 수 있습니다)"
GONE_AM = "찾을 수 없음 — Apple Music 보관함에 이 곡이 없습니다"
AM_OFF = "Apple Music 앱 연결이 꺼져 있습니다(설정 › 서비스)"


class Bad(ValueError):
    """받은 값이 이상하다(400)."""


class Missing(LookupError):
    """그런 재생목록·곡이 없다(404)."""


class Refused(RuntimeError):
    """지금은 할 수 없다(409)."""


# ================================================================ 목록

def clean_name(name) -> str:
    s = " ".join(unicodedata.normalize("NFC", name).split()) if isinstance(name, str) else ""
    if not s:
        raise Bad("재생목록 이름을 적어 주세요")
    if len(s) > NAME_MAX:
        raise Bad(f"재생목록 이름은 {NAME_MAX}자까지입니다")
    return s


def get(pid: int) -> dict:
    r = db.row("SELECT * FROM playlists WHERE id = ?", (pid,))
    if not r:
        raise Missing("없는 재생목록입니다(그사이 지워졌을 수 있습니다)")
    return dict(r)


def rows(pid: int) -> list[dict]:
    return [dict(r) for r in db.rows("SELECT * FROM playlist_items WHERE playlist_id = ? ORDER BY pos, id", (pid,))]


def create(name, now: float | None = None) -> dict:
    name, now = clean_name(name), now or time.time()
    con = db.conn()
    with con:
        pid = con.execute("INSERT INTO playlists(name, created, updated) VALUES (?,?,?)", (name, now, now)).lastrowid
    return get(pid)


def rename(pid: int, name) -> dict:
    name = clean_name(name)
    get(pid)
    con = db.conn()
    with con:
        con.execute("UPDATE playlists SET name = ?, updated = ? WHERE id = ?", (name, time.time(), pid))
    return get(pid)


def delete(pid: int) -> None:
    get(pid)
    con = db.conn()
    with con:
        con.execute("DELETE FROM playlist_items WHERE playlist_id = ?", (pid,))
        con.execute("DELETE FROM playlists WHERE id = ?", (pid,))


def _append(pid: int, items: list[tuple]) -> int:
    """목록 끝에 붙인다. items: (kind, path, am_id, title, artist, album, album_artist, duration)."""
    get(pid)
    now = time.time()
    con = db.conn()
    with con:
        at = con.execute("SELECT COALESCE(MAX(pos), -1) + 1 FROM playlist_items WHERE playlist_id = ?", (pid,)).fetchone()[0]
        con.executemany("INSERT INTO playlist_items(playlist_id, pos, kind, path, am_id, title, artist, album, album_artist, duration, added) "
                        "VALUES (?,?,?,?,?,?,?,?,?,?,?)", [(pid, at + i, *it, now) for i, it in enumerate(items)])
        if items:
            con.execute("UPDATE playlists SET updated = ? WHERE id = ?", (now, pid))
    return len(items)


def _chunks(xs: Iterable, n: int = 500) -> Iterable[list]:
    xs = list(xs)
    for i in range(0, len(xs), n):
        yield xs[i:i + n]


def _tracks(col: str, keys: Iterable) -> dict:
    """tracks 줄을 id 나 path 로 찾는다(앨범 제목·앨범 아티스트를 함께)."""
    out = {}
    for ks in _chunks(set(keys)):
        for r in db.rows(f"SELECT t.*, a.title AS a_title, a.album_artist AS a_artist FROM tracks t LEFT JOIN albums a ON a.id = t.album_id "
                         f"WHERE t.{col} IN ({','.join('?' * len(ks))})", ks):
            out[r[col]] = dict(r)
    return out


def add_local(pid: int, track_ids: list[int], why: Callable[[dict | None], str | None]) -> dict:
    """내 음반의 곡을 이 차례대로 끝에 담는다. why(tracks 줄) → 담지 않을 까닭(없으면 None)."""
    get(pid)
    if len(track_ids) > ADD_MAX:
        raise Bad(f"한 번에 {ADD_MAX}곡까지 담을 수 있습니다")
    by, ok, no = _tracks("id", track_ids), [], []
    for tid in track_ids:
        t = by.get(tid)
        said = why(t)
        if said or not t:
            no.append({"title": (t or {}).get("title") or "", "why": said or GONE_LOCAL})
        else:
            ok.append(("local", t["path"], None, t["title"], t["artist"] or t["a_artist"], t["a_title"] or t["album_title"],
                       t["a_artist"] or t["album_artist"], t["duration"]))
    return {"added": _append(pid, ok), "refused": no}


def add_am(pid: int, tracks: list[dict], missing: Iterable[str] = ()) -> dict:
    """Apple Music 보관함의 곡을 끝에 담는다. tracks: 서버가 앱·저장본에서 읽은 곡 {id, title, artist, album, album_artist, length}."""
    if len(tracks) > ADD_MAX:
        raise Bad(f"한 번에 {ADD_MAX}곡까지 담을 수 있습니다")
    n = _append(pid, [("am", None, str(t["id"]), t.get("title") or "", t.get("artist") or "", t.get("album") or "",
                       t.get("album_artist") or "", t.get("length") or None) for t in tracks])
    return {"added": n, "refused": [{"title": "", "why": GONE_AM} for _ in missing]}


def reorder(pid: int, item_ids) -> None:
    """item_ids 는 지금 목록에 있는 곡 번호 전부를 새 차례로 적은 것이어야 한다."""
    have = [r["id"] for r in rows(pid)]
    get(pid)
    if not isinstance(item_ids, list) or any(isinstance(i, bool) or not isinstance(i, int) for i in item_ids):
        raise Bad("곡 차례를 알 수 없습니다")
    if sorted(item_ids) != sorted(have):
        raise Refused("그사이 재생목록이 바뀌었습니다. 화면을 다시 열어 주세요")
    con = db.conn()
    with con:
        con.executemany("UPDATE playlist_items SET pos = ? WHERE id = ?", [(n, i) for n, i in enumerate(item_ids)])
        con.execute("UPDATE playlists SET updated = ? WHERE id = ?", (time.time(), pid))


def remove(pid: int, item_id: int) -> None:
    get(pid)
    con = db.conn()
    with con:
        n = con.execute("DELETE FROM playlist_items WHERE playlist_id = ? AND id = ?", (pid, item_id)).rowcount
        if n:
            con.execute("UPDATE playlists SET updated = ? WHERE id = ?", (time.time(), pid))
    if not n:
        raise Missing("이 재생목록에 없는 곡입니다")


# ---------------------------------------------------------------- 지금 곡 찾기

def _norm(s: str | None) -> str:
    s = " ".join(unicodedata.normalize("NFC", s or "").split()).casefold()
    return "" if s == "제목 없음" else s


def _am_key(r: dict) -> tuple[str, str, str]:
    return _norm(r.get("title")), _norm(r.get("artist")), _norm(r.get("album"))


def find_am(items: list[dict]) -> dict[int, str | None]:
    """Apple Music 곡마다 지금 보관함 번호(찾지 못하면 None). 받아 둔 보관함 요약(rec_am)만 본다 — 앱에 묻지 않는다.
    - 요약에 그 번호가 있고 제목이 같으면 그대로.
    - 아니면 제목·아티스트·앨범이 같은 곡을 찾아 적힌 번호를 고친다(보관함을 새로 만들면 번호가 모두 바뀐다).
    - 요약을 아직 읽지 않았거나, 요약을 읽은 뒤에 담은 곡이면 적힌 번호를 믿는다(요약은 하루 한 번 읽는다)."""
    at = recommend.am_at()
    out: dict[int, str | None] = {i["id"]: i["am_id"] for i in items}
    if at is None or not items:
        return out
    have = {}
    for ks in _chunks({i["am_id"] for i in items}):
        have |= {r["id"]: r for r in db.rows(f"SELECT id, title FROM rec_am WHERE id IN ({','.join('?' * len(ks))})", ks)}
    lost = [i for i in items if not (i["am_id"] in have and _norm(have[i["am_id"]]["title"]) == _norm(i["title"]))]
    lost = [i for i in lost if i["am_id"] in have or (i.get("added") or 0) < at]
    if not lost:
        return out
    want: dict[tuple, str] = {}
    keys = {_am_key(i) for i in lost}
    for r in db.rows("SELECT id, title, artist, album FROM rec_am ORDER BY id"):
        k = _am_key(r)
        if k in keys:
            want.setdefault(k, r["id"])
    fixed = []
    for i in lost:
        got = want.get(_am_key(i))
        out[i["id"]] = got
        if got and got != i["am_id"]:
            fixed.append((got, i["id"]))
    if fixed:
        con = db.conn()
        with con:
            con.executemany("UPDATE playlist_items SET am_id = ? WHERE id = ?", fixed)
        log.info("재생목록: 번호가 바뀐 Apple Music 곡 %d개를 다시 찾음", len(fixed))
    return out


def resolve(items: list[dict], why: Callable[[dict | None], str | None], am_on: bool) -> list[dict]:
    """목록의 곡(rows)마다 지금 틀 수 있는지. 돌려주는 값은 화면이 그대로 쓴다:
    {id, kind, title, artist, album, album_artist, duration, track_id, album_id, am_id, playable, why_not}."""
    local = _tracks("path", [i["path"] for i in items if i["kind"] == "local"])
    am = find_am([i for i in items if i["kind"] == "am"])
    out = []
    for i in items:
        d = {"id": i["id"], "kind": i["kind"], "title": i["title"] or "", "artist": i["artist"] or "", "album": i["album"] or "",
             "album_artist": i["album_artist"] or "", "duration": i["duration"], "track_id": None, "album_id": None, "am_id": None}
        if i["kind"] == "local":
            t = local.get(i["path"])
            if t:
                d |= {"track_id": t["id"], "album_id": t["album_id"], "title": t["title"] or d["title"], "artist": t["artist"] or d["artist"],
                      "album": t["a_title"] or d["album"], "album_artist": t["a_artist"] or d["album_artist"],
                      "duration": t["duration"] or d["duration"]}
            no = why(t) if t else GONE_LOCAL
        else:
            d["am_id"] = am.get(i["id"])
            no = AM_OFF if not am_on else None if d["am_id"] else GONE_AM
        out.append(d | {"playable": not no, "why_not": no})
    return out


def _cover(kind: str, album_id, am_id) -> str | None:
    if kind == "local":
        return f"/api/art/album/{album_id}?size=400" if album_id else None
    return f"/api/applemusic/art?id={am_id}" if am_id else None


def listing(am_on: bool = True) -> list[dict]:
    """재생목록 전부(최근에 바꾼 것부터): 곡 수·쪽마다의 곡 수·길이·표지 네 장까지."""
    sums: dict[int, dict] = {r["id"]: {"id": r["id"], "name": r["name"], "updated": r["updated"], "count": 0, "local": 0, "am": 0,
                                       "duration": 0.0, "covers": []}
                             for r in db.rows("SELECT * FROM playlists ORDER BY updated DESC, id DESC")}
    seen: dict[int, set] = {}
    for r in db.rows("SELECT i.playlist_id, i.kind, i.am_id, i.album, i.album_artist, COALESCE(t.duration, i.duration) AS duration, t.album_id "
                     "FROM playlist_items i LEFT JOIN tracks t ON i.kind = 'local' AND t.path = i.path ORDER BY i.playlist_id, i.pos, i.id"):
        s = sums.get(r["playlist_id"])
        if s is None:
            continue
        s["count"] += 1
        s[r["kind"]] += 1
        s["duration"] += r["duration"] or 0
        key = r["album_id"] if r["kind"] == "local" else (r["album"], r["album_artist"])
        src = _cover(r["kind"], r["album_id"], r["am_id"] if am_on else None)
        if src and len(s["covers"]) < COVERS and key not in seen.setdefault(s["id"], set()):
            seen[s["id"]].add(key)
            s["covers"].append(src)
    return list(sums.values())


def detail(pid: int, why: Callable[[dict | None], str | None], am_on: bool) -> dict:
    p = get(pid)
    items = resolve(rows(pid), why, am_on)
    for i in items:
        i["cover"] = _cover(i["kind"], i["album_id"], i["am_id"] if am_on else None)
    return {"id": p["id"], "name": p["name"], "updated": p["updated"], "count": len(items),
            "local": sum(i["kind"] == "local" for i in items), "am": sum(i["kind"] == "am" for i in items),
            "duration": sum(i["duration"] or 0 for i in items), "items": items}


# ================================================================ 진행

@dataclass(eq=False)
class Segment:
    """토막: 진행 차례(Run.order)에서 같은 쪽의 틀 수 있는 곡이 이어지는 만큼. 이 객체 자체가 그쪽 대기열의 주인 표다."""
    kind: str
    at: list[int]                        # 토막의 곡마다 진행 차례의 자리
    ids: list                            # 곡 번호(local: tracks.id · am: 보관함 번호)
    end: int                             # 이 토막 다음에 볼 진행 차례의 자리
    now: int = 0                         # 마지막으로 안 지금 곡의 진행 차례 자리
    keys: dict[int, int] = field(default_factory=dict)      # local: 대기열 항목 열쇠 → 자리
    queue: list[str] = field(default_factory=list)          # am: «75 이어 듣기»에 든 곡 번호(사람이 더 담은 곡까지)
    own: list[int | None] = field(default_factory=list)     # am: 그 곡의 자리(더 담은 곡은 None)
    cur: int = 0                         # am: queue 의 지금 자리
    look: dict | None = None             # am: 마지막으로 본 재생 상태 {id, pos, length, shuffle, repeat, at}
    began: float = 0.0


@dataclass(eq=False)
class Run:
    pid: int
    name: str
    order: list[dict]                    # playlist_items 줄(튼 때의 것 — 그 뒤 목록을 고쳐도 바뀌지 않는다)
    repeat: bool = False
    shuffle: bool = False
    seg: Segment | None = None
    starting: bool = False               # seg 를 틀러 가는 중(아직 주인 표가 걸리지 않았다)
    started: bool = False                # 한 토막이라도 나왔나
    gone: bool = False                   # 토막을 틀러 가는 사이에 목록이 지워졌다: 그 토막까지만 틀고 끝낸다


@dataclass
class Ports:
    """진행이 바깥에 시키는 일(app/main.py 가 채운다)."""
    resolve: Callable[[list[dict]], list[dict]]                 # rows → resolve() 의 답
    start_local: Callable[[list[int], Segment, bool], dict]     # (곡 번호, 표, 기본 출력을 그대로 둘까) → {keys, note}
    start_am: Callable[[list[str], Segment], dict]              # (곡 번호, 표) → {ids(실제로 담긴 곡), note}
    holds: Callable[[Segment], bool]                            # 그 토막이 아직 그쪽 대기열의 주인인가
    local_key: Callable[[], int | None]                         # 재생 엔진 쪽 지금 곡의 열쇠
    local_more: Callable[[], bool]                              # 재생 엔진 쪽 대기열에 다음 곡이 있나
    am_now: Callable[[], dict | None]                           # Music 앱의 지금 곡
    halt: Callable[[], None]                                    # 소리를 멈춘다
    release: Callable[[Segment], None]                          # 그 토막의 주인 표를 뗀다(소리와 대기열은 그대로 둔다)
    ended: Callable[[], None]                                   # 진행이 끝났다(뒷정리)


def _exists(pid: int) -> bool:
    return db.row("SELECT 1 FROM playlists WHERE id = ?", (pid,)) is not None


def why_text(e: Exception) -> str:
    d = getattr(e, "detail", None)
    if isinstance(d, dict):
        d = d.get("text")
    return str(d or e)


class Conductor:
    """재생목록 진행. 상태는 self.lock 안에서만 바꾸고, 그 안에서는 Ports 의 재생 명령을 부르지 않는다. 토막 틀기는 한 번에 하나(self.turn)."""

    def __init__(self, ports: Ports, path: Path | None = None, clock: Callable[[], float] = time.monotonic,
                 spawn: Callable[[Callable[[], None]], None] | None = None, rng: random.Random | None = None):
        self.ports = ports
        self.path = path
        self.clock = clock
        self.spawn = spawn or (lambda fn: threading.Thread(target=fn, name="playlist", daemon=True).start())
        self.rng = rng or random.Random()
        self.lock = threading.RLock()
        self.turn = threading.Lock()
        self.run: Run | None = None
        self.notice: tuple[float, str] | None = None

    # ------------------------------------------------------------ 토막 짜기

    def build(self, run: Run, pos: int) -> Segment | None:
        """진행 차례의 pos 번째부터 처음 나오는 토막. 틀 수 없는 곡은 건너뛴다. 남은 곡이 없으면 None."""
        rest = self.ports.resolve(run.order[pos:]) if pos < len(run.order) else []
        kind, at, ids, end = None, [], [], len(run.order)
        for n, r in enumerate(rest, pos):
            if not r["playable"]:
                continue
            if kind is None:
                kind = r["kind"]
            if r["kind"] != kind or (kind == "am" and len(ids) >= AM_SEG_MAX):
                end = n
                break
            at.append(n)
            ids.append(r["track_id"] if kind == "local" else r["am_id"])
        return Segment(kind, at, ids, end, now=at[0]) if kind else None

    def _follow_up(self, run: Run) -> Segment | None:
        """지금 토막 다음에 틀 토막. 끝이면 반복이 켜져 있을 때만 처음부터."""
        seg = run.seg
        pos = seg.end
        if seg.kind == "am" and not (seg.look or {}).get("shuffle"):
            # Music 앱이 토막을 다 틀지 못하고 멈췄다(플레이리스트로 잇지 못함 등): 마지막으로 나온 곡 다음부터
            pos = next((o for o in seg.own[seg.cur + 1:] if o is not None), seg.end)
        nxt = self.build(run, pos)
        return nxt or (self.build(run, 0) if run.repeat else None)

    # ------------------------------------------------------------ 살아 있나

    def _alive(self, run: Run | None) -> bool:
        return bool(run and (run.starting or (run.seg and self.ports.holds(run.seg))))

    def active(self) -> Run | None:
        """살아 있는 진행. 사람이 다른 것을 틀어 주인 표가 사라졌으면 여기서 정리한다."""
        with self.lock:
            run = self.run
            if run is None or self._alive(run):
                return run
        self._drop(run, "다른 것을 틀었습니다")
        return None

    def _drop(self, run: Run | None, why: str = "") -> bool:
        """run 을 끝내고 주인 표를 뗀다(그사이 다른 진행으로 바뀌었으면 그대로 둔다). 대기열에 남은 곡은 보통 대기열로 이어진다."""
        with self.lock:
            if run is None or self.run is not run:
                return False
            self.run = None
            self._forget()
            seg = run.seg
        if seg is not None:
            self.ports.release(seg)
        log.info("재생목록 «%s» 진행을 끝냄%s", run.name, f": {why}" if why else "")
        self.spawn(self.ports.ended)
        return True

    def clear(self, why: str = "") -> None:
        """진행을 끝낸다. 소리는 건드리지 않는다(지금 나오는 곡은 그대로 나온다)."""
        with self.lock:
            run = self.run
        self._drop(run, why)

    def removed(self, pid: int) -> None:
        """재생목록 pid 를 지웠다(지운 뒤에 부른다). 그 목록이 이어지는 중이면 진행을 끝낸다. 소리는 건드리지 않는다: 지금 토막은 보통
        대기열(Music 앱이면 보통 재생)로 끝까지 나온다. 다음 토막을 틀러 가는 중이면 그 토막을 튼 뒤에 끝낸다(_switch)."""
        with self.lock:
            run = self.run
            if run is None or run.pid != pid:
                return
            run.gone = True
            if run.starting:
                self._forget()
                return
        self._drop(run, "재생목록을 지움")

    def interrupt(self) -> None:
        """사람이 다른 것을 틀거나 멈추기 직전에: 토막을 틀러 가는 중이면 그 진행을 버리고, 하던 일이 물러날 때까지 기다린다.
        이미 나오고 있는 진행은 그대로 둔다 — 다른 것이 실제로 나오면 주인 표가 바뀌어 저절로 끝난다."""
        with self.lock:
            run = self.run if self.run and self.run.starting else None
        if run and self._drop(run, "틀러 가는 중에 멈춤"):
            self.wait()

    def wait(self) -> None:
        """토막을 틀고 있으면 다 틀 때까지 기다린다."""
        with self.turn:
            pass

    def starting(self) -> bool:
        with self.lock:
            return bool(self.run and self.run.starting)

    def notice_text(self) -> str | None:
        n = self.notice
        return n[1] if n and self.clock() - n[0] < NOTICE_KEEP else None

    def view(self) -> dict | None:
        """/api/now 의 list. index 는 진행 차례에서의 자리(1부터), next 는 «다음»으로 갈 곳이 있나."""
        run = self.active()
        if run is None or run.gone:
            return None
        with self.lock:
            seg = run.seg
            if seg.kind == "local" and not run.starting:
                seg.now = seg.keys.get(self.ports.local_key(), seg.now)
            n = seg.now
            more = seg.end < len(run.order) or run.repeat or n + 1 < seg.end
            return {"id": run.pid, "name": run.name, "index": n + 1, "total": len(run.order), "item_id": run.order[n]["id"],
                    "repeat": run.repeat, "shuffle": run.shuffle, "next": more, "starting": run.starting}

    # ------------------------------------------------------------ 틀기

    def play(self, pid: int, from_item: int | None = None, shuffle: bool = False) -> dict:
        """재생목록을 튼다. from_item 이 있으면 그 곡부터(섞으면 그 곡이 맨 앞). 틀지 못하면 던진다(Refused 는 까닭을 말로).
        기본 출력이 맞지 않아 시작도 못 했으면(need_default) 나오던 것은 그대로 둔다. 돌려주는 값: {note}."""
        p, order = get(pid), rows(pid)
        if not order:
            raise Refused("빈 재생목록입니다. 곡을 먼저 담아 주세요")
        first = 0
        if from_item is not None:
            first = next((n for n, r in enumerate(order) if r["id"] == from_item), None)
            if first is None:
                raise Missing("이 재생목록에 없는 곡입니다(그사이 빠졌을 수 있습니다). 화면을 다시 열어 주세요")
            one = self.ports.resolve([order[first]])[0]
            if not one["playable"]:
                raise Refused(f"이 곡은 틀 수 없습니다: {one['why_not']}")
        if shuffle:
            head = [order.pop(first)] if from_item is not None else []
            self.rng.shuffle(order)
            order, first = head + order, 0
        self.interrupt()
        old = self.active()
        run = Run(pid, p["name"], order, repeat=bool(old and old.pid == pid and old.repeat), shuffle=bool(shuffle))
        seg = self.build(run, first)
        if seg is None:
            why = next((r["why_not"] for r in self.ports.resolve(order[first:]) if r["why_not"]), "")
            raise Refused(f"틀 수 있는 곡이 없습니다: {why}" if why else "틀 수 있는 곡이 없습니다")
        with self.lock:
            run.seg, run.starting, self.run, self.notice = seg, True, run, None
        return self._switch(run, seg, old=old)

    def _switch(self, run: Run, seg: Segment, old: Run | None = None) -> dict:
        """run 의 토막 seg 를 튼다(run.starting 을 켜 둔 뒤 부른다). 틀지 못하면 진행을 끝내고 던진다 — 되풀이해 해 보지 않는다."""
        with self.turn:
            with self.lock:
                if self.run is not run:
                    return {}
            seg.began = self.clock()
            log.info("재생목록 «%s»: %s %d곡을 틂(%d번째부터)", run.name, "내 음반" if seg.kind == "local" else "Apple Music", len(seg.ids), seg.at[0] + 1)
            try:
                if seg.kind == "local":
                    got = self.ports.start_local(seg.ids, seg, any(r["kind"] == "am" for r in run.order))
                else:
                    got = self.ports.start_am(seg.ids, seg)
            except Exception as e:
                detail = getattr(e, "detail", None)
                if not run.started and isinstance(detail, dict) and "need_default" in detail:
                    # 시작도 못 했다: 나오던 것(앞 진행이면 그 진행)을 그대로 둔다
                    with self.lock:
                        if self.run is run and old is not None and self._alive(old) and _exists(old.pid):
                            self.run = old
                else:
                    self._halt()
                self._drop(run, f"틀지 못함 — {why_text(e)[:200]}")
                raise
            there = _exists(run.pid)
            with self.lock:
                mine = self.run is run
                if mine:
                    self._adopt(seg, got)
                    run.seg, run.starting, run.started = seg, False, True
                    run.gone = run.gone or not there
                    self._save(run)
            if mine and old is not None and old.seg is not None:
                self.ports.release(old.seg)      # 앞 진행의 표가 다른 쪽에 남았을 수 있다
            if mine and run.gone:                # 트는 사이에 목록이 지워졌다: 튼 토막은 그대로 나온다
                self._drop(run, "재생목록을 지움")
            if not mine:                         # 트는 사이에 사람이 멈추거나 다른 것을 골랐다
                self._halt()
                return {}
        return {"note": got.get("note")}

    @staticmethod
    def _adopt(seg: Segment, got: dict) -> None:
        """튼 뒤: 그쪽 대기열의 항목과 진행 차례의 자리를 짝짓는다."""
        if seg.kind == "local":
            seg.keys = dict(zip(got.get("keys") or [], seg.at))
            return
        have = got.get("ids")
        seg.queue, seg.own, j = [], [], 0
        for i, n in zip(seg.ids, seg.at):        # 앱이 담지 못한 곡은 뺀다(차례는 같다)
            if have is None or (j < len(have) and have[j] == i):
                seg.queue.append(i)
                seg.own.append(n)
                j += 1
        if not seg.queue:
            seg.queue, seg.own = list(seg.ids), list(seg.at)
        seg.cur, seg.now = 0, seg.own[0]

    def _halt(self) -> None:
        try:
            self.ports.halt()
        except Exception:
            log.exception("재생목록: 소리를 멈추지 못했습니다")

    def _later(self, run: Run, seg: Segment) -> None:
        """다음 토막을 다른 스레드에서 튼다(끝남을 알리는 스레드는 재생 감시 중이라 여기서 틀 수 없다)."""
        def go():
            try:
                self._switch(run, seg)
            except Exception as e:
                self.notice = (self.clock(), f"재생목록 «{run.name}»을(를) 멈췄습니다: {why_text(e)}")
                log.warning("재생목록 «%s»: 다음 토막을 틀지 못했습니다: %s", run.name, why_text(e)[:300])
        self.spawn(go)

    def _advance(self, run: Run, now: bool) -> bool:
        """다음 토막으로. 갈 곳이 없으면 False(진행은 부른 쪽이 정한다). now: 이 자리에서 틀고 실패를 던진다(사람이 «다음»을 누름)."""
        nxt = self._follow_up(run)
        with self.lock:
            if self.run is not run or run.starting:
                return True
            if nxt is None:
                return False
            was, run.seg, run.starting = run.seg, nxt, True
        self.ports.release(was)              # 끝난 토막의 표를 남기지 않는다(다음 토막은 다른 쪽일 수 있다)
        if now:
            self._switch(run, nxt)
        else:
            self._later(run, nxt)
        return True

    # ------------------------------------------------------------ 끝남

    def over(self, seg: Any) -> bool:
        """토막 seg 가 저절로 끝났다(player.on_queue_end·EndWatch). 이 진행이 맡았으면 True(다음 토막을 튼다),
        진행이 아니거나 다 끝났으면 False(추천 이어 듣기 차례다)."""
        with self.lock:
            run = self.run
            if run is None:
                return False
            if run.starting:
                return True
            if run.seg is not seg:
                return False
        if self._advance(run, now=False):
            return True
        self._drop(run, "끝까지 들음")
        return False

    def next(self) -> bool:
        """«다음»: 토막의 마지막 곡이면 다음 토막을 튼다. 맡았으면 True, 아니면 False(그쪽 대기열의 «다음»을 그대로 쓴다)."""
        run = self.active()
        if run is None:
            return False
        if run.starting:
            return True
        seg = run.seg
        if seg.kind == "local":
            return False if self.ports.local_more() else self._advance(run, now=True)
        info = self.ports.am_now()
        with self.lock:
            if info:
                self._see(seg, info)
            if (info or {}).get("shuffle") or seg.cur + 1 < len(seg.queue):
                if not (info or {}).get("shuffle") and seg.queue[seg.cur + 1] == seg.queue[seg.cur]:
                    self._move(run, seg, seg.cur + 1)        # 같은 곡이 잇따라 있으면 번호로는 넘어간 것을 알 수 없다
                return False
        if self._advance(run, now=True):
            return True
        self._drop(run, "마지막 곡을 넘김")
        return False

    def set_repeat(self, on: bool) -> None:
        run = self.active()
        if run is None or run.gone:
            raise Refused("나오고 있는 재생목록이 없습니다")
        with self.lock:
            run.repeat = bool(on)
            self._save(run)

    def renamed(self, pid: int, name: str) -> None:
        with self.lock:
            if self.run and self.run.pid == pid:
                self.run.name = name

    # ------------------------------------------------------------ Music 앱 따라가기

    def follows(self, seg: Any) -> bool:
        """EndWatch 가 지켜보는 것이 이 진행의 토막인가."""
        with self.lock:
            run = self.run
            return bool(seg is not None and run and not run.starting and run.seg is seg)

    def _move(self, run: Run | None, seg: Segment, k: int) -> None:
        if k == seg.cur:
            return
        seg.cur = k
        if seg.own[k] is not None:
            seg.now = seg.own[k]
        if run:
            self._save(run)

    @staticmethod
    def _near_end(look: dict | None, now: float) -> bool:
        if not look or not look["length"]:
            return False
        gone = now - look["at"]
        return gone <= recommend.SEEN_FRESH and look["length"] - look["pos"] <= gone + recommend.END_SLACK

    def _see(self, seg: Segment, info: dict) -> bool:
        """Music 앱의 지금 곡을 토막의 자리에 맞춘다. 토막에 없는 곡이면 False."""
        tid, pos, now = str(info.get("id") or ""), float(info.get("position") or 0), self.clock()
        q, c, was = seg.queue, seg.cur, seg.look
        if q[c] == tid:
            k = c
            if c + 1 < len(q) and q[c + 1] == tid and was and was["id"] == tid and pos < was["pos"] and self._near_end(was, now):
                k = c + 1                        # 같은 곡이 잇따라 있고, 끝까지 간 뒤 처음으로 돌아왔다
        else:
            k = next((j for j in range(c + 1, len(q)) if q[j] == tid), None)
            if k is None:
                k = next((j for j in range(c - 1, -1, -1) if q[j] == tid), None)
            if k is None:
                return False
        seg.look = {"id": tid, "pos": pos, "length": float(info.get("length") or 0), "shuffle": bool(info.get("shuffle")),
                    "repeat": info.get("repeat") in ("one", "all"), "at": now}
        self._move(self.run if self.run and self.run.seg is seg else None, seg, k)
        return True

    def see(self, seg: Any, info: dict) -> str:
        """EndWatch 가 1초마다 «재생 중»을 볼 때. ok: 이 토막의 곡이다(또는 아직 모른다) · over: 토막의 마지막 곡이 끝나고 앱이 스스로
        다른 곡으로 넘어갔다(Music 의 «자동 재생») — 진행이 이어받을 차례 · lost: 사람이 앱에서 다른 것을 틀었다."""
        with self.lock:
            if not self.follows(seg):
                return "ok"
            was = seg.look
            if self._see(seg, info):
                return "ok"
            if was is None:
                return "ok" if self.clock() - seg.began < FIRST_LOOK else "lost"
            last = seg.cur == len(seg.queue) - 1 and not was["shuffle"] and not was["repeat"]
            return "over" if last and self._near_end(was, self.clock()) else "lost"

    def lost(self, seg: Any) -> None:
        with self.lock:
            run = self.run if self.follows(seg) else None
        self._drop(run, "Music 앱에서 다른 것을 틀었습니다")

    def am_added(self, ids: list[str], next_: bool) -> None:
        """사람이 «75 이어 듣기»에 곡을 더 담았다: 그 곡들이 나온 뒤에도 진행은 이어진다."""
        with self.lock:
            seg = self.run.seg if self.run and not self.run.starting else None
            if seg is None or seg.kind != "am" or not ids:
                return
            k = seg.cur + 1 if next_ else len(seg.queue)
            seg.queue[k:k] = [str(i) for i in ids]
            seg.own[k:k] = [None] * len(ids)
            self._save(self.run)

    # ------------------------------------------------------------ 다시 켜도 잇기

    def _forget(self) -> None:
        if self.path:
            try:
                self.path.unlink(missing_ok=True)
            except OSError:
                log.exception("재생목록 진행 파일을 지우지 못했습니다")

    def _save(self, run: Run) -> None:
        """진행을 파일로(다시 켰을 때 되살리려고). 목록의 이름·곡 번호만 적는다."""
        seg = run.seg
        if not self.path or seg is None or self.run is not run or run.gone:
            return
        d = {"id": run.pid, "name": run.name, "order": run.order, "repeat": run.repeat, "shuffle": run.shuffle,
             "seg": {"kind": seg.kind, "at": seg.at, "ids": seg.ids, "end": seg.end, "now": seg.now, "queue": seg.queue, "own": seg.own,
                     "cur": seg.cur}}
        try:
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, self.path)
        except (OSError, TypeError, ValueError):
            log.exception("재생목록 진행 저장 실패")

    def saved_kind(self) -> str | None:
        """적어 둔 진행의 토막이 어느 쪽인가(없거나 읽지 못하면 None)."""
        r = self._read()
        return r.seg.kind if r else None

    def _read(self) -> Run | None:
        if not self.path or not self.path.exists():
            return None
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
            s, order = d["seg"], d["order"]
            seg = Segment(s["kind"], [int(i) for i in s["at"]], list(s["ids"]), int(s["end"]), int(s["now"]), queue=list(s["queue"]),
                          own=list(s["own"]), cur=int(s["cur"]))
            ok = (seg.kind in ("local", "am") and order and seg.at and len(seg.at) == len(seg.ids) and len(seg.queue) == len(seg.own)
                  and all(0 <= i < len(order) for i in (*seg.at, seg.now, *(o for o in seg.own if o is not None)))
                  and all(isinstance(r, dict) and r.get("kind") in ("local", "am") and "id" in r for r in order)
                  and (seg.kind == "local" or 0 <= seg.cur < len(seg.queue)))
            return Run(int(d["id"]), str(d["name"]), order, bool(d["repeat"]), bool(d["shuffle"]), seg) if ok else None
        except (OSError, ValueError, TypeError, KeyError):
            log.exception("재생목록 진행 파일을 읽지 못함")
            return None

    def restore(self, take: Callable[[Segment], dict | None]) -> bool:
        """서버를 켤 때 한 번. take(토막) 이 지금 그쪽에 있는 것과 맞춰 보고, 같으면 주인 표를 걸고 {keys?, id?} 를 준다(다르면 None).
        맞지 않으면 조용히 버린다."""
        run = self._read()
        got = None
        if run is not None:
            try:
                got = take(run.seg)
            except Exception:
                log.exception("재생목록 진행을 되살리지 못했습니다")
        with self.lock:
            if self.run is not None:             # 그사이 사람이 새로 틀었다
                return False
            if run is not None and got is not None and not _exists(run.pid):      # 켜는 사이에 지워졌다
                self.ports.release(run.seg)
                got = None
            if run is None or got is None:
                self._forget()
                return False
            seg = run.seg
            seg.began, run.started = self.clock(), True
            if seg.kind == "local":
                seg.keys = dict(zip(got["keys"], seg.at))
            self.run = run
        log.info("재생목록 «%s» 진행을 되살림(%d/%d)", run.name, run.seg.now + 1, len(run.order))
        return True
