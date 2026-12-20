"""Apple Music 저장본(75 0.2.0): 보관함 앨범 화면·앨범 목록·홈 숫자 칸을 디스크에 두고 재활용한다.
0.5.6: 플레이리스트 목록(amlist·playlists)과 플레이리스트 곡 목록(종류 ampl·열쇠 플레이리스트 번호)도 같은 틀로 둔다(6번).

Apple Music 앨범 화면도 저장해서 다시 쓴다 — 곡 서랍(app/songstore.py)과 같은 생각이다.
 1. 한 번 읽은 것은 두 번째부터 음악 앱에 묻지 않고 저장본을 바로 준다. 저장본은 library.db 의 story_cache 표에 둔다
    (앨범 화면: 종류 amalbum·열쇠 음반 이름 / 앨범 목록·홈 숫자 칸: 종류 amlist·열쇠 albums·overview). 서버를 다시 켜도 남고 백업에도 든다.
 2. 저장본을 준 뒤, 앱에서 마지막으로 읽은 지 간격(앨범 GAP·목록 LIST_GAP)이 지났으면 뒤 스레드가 앱에 한 번 다시 묻는다.
    요청은 붙잡지 않는다. 화면이 열 때만 묻는다 — 앱을 주기적으로 깨우지 않는다(보관함이 바뀌었다는 신호는 75 에 오지 않는다).
    달라졌으면 저장본을 바꾸고 rev 를 올린다. 화면은 /api/now 의 am_album_rev(앨범 화면)·am_list_rev(앨범 목록·홈)를 보고 스스로 다시 받는다.
    곡이 시작하고 20초(songstore.QUIET) 동안은 미룬다.
 3. 앱이 꺼졌거나·답이 없거나·틀린 꼴로 답하면(«실패») 저장본을 그대로 둔다. 앱이 «이 음반의 곡은 0곡»이라고 답한 것은
    확인된 변화다(보관함에서 지웠다) — 그 음반의 저장본을 버린다. 보관함 전체가 0장이라는 답만은 믿지 않는다(실패로 본다):
    2천여 장이 한꺼번에 사라지는 것보다 앱이 보관함을 아직 다 못 읽은 것일 때가 많다고 보았다(미확인 — 실제로 본 적은 없다).
 4. 앨범 목록이 달라지면(추가·삭제·이름이나 곡 수가 바뀜) 그 이름의 앨범 화면 저장본을 버린다(다음에 열 때 앱에서 새로 읽는다).
 5. 75 에서 바꾼 즐겨찾기는 저장본에도 바로 적는다(다시 열었을 때 옛 값으로 되돌아 보이지 않게).
재생(main._am_album_ids)은 저장본을 믿지 않고 앱에서 새로 읽는다. 그렇게 읽은 목록으로 저장본을 고친다.
 6. 플레이리스트: 목록은 앨범 목록과 같다(5분, 0개라는 답은 실패). 곡 목록은 통째로 두고 화면이 원하는 만큼 잘라 준다.
    뒤 확인(10분)은 먼저 곡 번호 목록만 읽어(질의 하나) 저장본과 같으면 곡 정보를 다시 읽지 않는다 — 곡이 수천인 플레이리스트에서
    앱을 오래 붙잡지 않게. 번호가 다르면(추가·삭제·차례 바뀜) 곡 정보를 다시 읽는다. 곡 이름만 고친 것은 번호가 같아 «새로 고침»에서 들어온다.
    앱이 «그런 플레이리스트 없음»이라고 답하면(가져오는 함수가 None) 곡 목록 저장본을 버리고 목록에서도 뺀다.
    «75 이어 듣기»처럼 목록에 없는 플레이리스트는 저장하지 않는다(main 이 가른다 — 75 가 자주 바꾼다).
들은 횟수·CD 노트는 저장하지 않는다(응답 때마다 main 이 새로 붙인다).
앱에는 원래 쓰던 읽기 질의(applemusic.album 실측 0.4초 · albums 1.2초 · overview)만 보낸다. 소리·설정은 건드리지 않는다.
"""
from __future__ import annotations

import json
import logging
import queue
import threading
import time
from typing import Callable

from . import db

log = logging.getLogger("1975.amstore")

ALBUM, LIST, PL = "amalbum", "amlist", "ampl"
ALBUMS, OVERVIEW, PLS = (LIST, "albums"), (LIST, "overview"), (LIST, "playlists")
PL_IDS = "ampl_ids"                         # _fetch 열쇠: 플레이리스트 곡 번호만 읽는 싼 질의
# 앨범 화면 저장본을 앱에 다시 묻는 간격. 10분: 같은 음반을 오가며 여러 번 열어도(앨범 → 곡 이야기 → 뒤로 …) 앱에 묻지 않고,
# Music 앱에서 직접 고친 것(즐겨찾기·곡 추가·태그)은 늦어도 10분 뒤 다시 열 때 들어온다. 한 번 묻는 값은 실측 0.4초 안팎이다.
# 앨범 목록에서 추가·삭제가 보이면 그 음반의 저장본은 간격과 상관없이 버린다(4번).
GAP = 600.0
# 앨범 목록·홈 숫자 칸: 예전 메모리 기억(applemusic.albums·overview 의 5분)과 같다. 보관함 전체를 읽는 질의라 1초 넘게 걸린다.
LIST_GAP = 300.0

_fetch: dict = {}                          # ALBUM · PL · PL_IDS → fn(열쇠) / ALBUMS · OVERVIEW · PLS → fn()
_quiet: Callable[[], float] = lambda: 0.0   # 곡 시작 20초의 남은 초(songstore.quiet_now)
_q: "queue.Queue[tuple[str, str]]" = queue.Queue(maxsize=100)
_pending: set[tuple[str, str]] = set()
_tried: dict[tuple[str, str], float] = {}  # 마지막으로 앱에 물은 때(monotonic). 실패해도 간격 동안은 다시 묻지 않는다
_gen: dict[tuple[str, str], int] = {}      # 저장본을 고친 횟수. 뒤 확인이 묻는 사이 75 가 고쳤으면 그 답을 버린다
_lock = threading.RLock()
_rev = 0           # 앨범 화면·플레이리스트 곡 목록 저장본
_list_rev = 0      # 앨범 목록·홈 숫자 칸·플레이리스트 목록
_started = False


def init(quiet: Callable[[], float], fetch: dict) -> None:
    """fetch: {ALBUM, ALBUMS, OVERVIEW, PLS, PL, PL_IDS → 앱에서 새로 읽는 함수}. PL·PL_IDS 는 플레이리스트가 없으면 None 을 돌려준다."""
    global _quiet, _started
    _fetch.update(fetch)
    _quiet = quiet
    if not _started:
        _started = True
        threading.Thread(target=_work, name="amstore", daemon=True).start()


def rev() -> int:
    """앨범 화면·플레이리스트 곡 목록 저장본이 뒤 확인·재생·목록 변화로 바뀔 때마다 하나씩 는다(/api/now 의 am_album_rev)."""
    return _rev


def list_rev() -> int:
    """앨범 목록·홈 숫자 칸·플레이리스트 목록 저장본이 바뀔 때마다 하나씩 는다(/api/now 의 am_list_rev)."""
    return _list_rev


def _row(kind: str, key: str) -> tuple[object, float] | None:
    r = db.row("SELECT value, at FROM story_cache WHERE kind = ? AND key = ?", (kind, key))
    return (json.loads(r["value"]), r["at"]) if r else None


def _write(kind: str, key: str, value, at: float) -> None:
    con = db.conn()
    con.execute("INSERT OR REPLACE INTO story_cache(kind, key, value, at) VALUES (?, ?, ?, ?)",
                (kind, key, json.dumps(value, ensure_ascii=False), at))
    con.commit()


def _bump(item: tuple[str, str]) -> None:
    _gen[item] = _gen.get(item, 0) + 1


# ------------------------------------------------------------ 앨범 화면

def album(name: str) -> dict | None:
    """저장본 {total, items, at(앱에서 마지막으로 읽은 때, time.time)}. 없으면 None."""
    r = _row(ALBUM, name)
    items = r[0].get("items") if r and isinstance(r[0], dict) else None
    return {"total": len(items), "items": items, "at": r[1]} if items else None


def save_album(name: str, d: dict) -> bool:
    """앱에서 막 읽은 음반(applemusic.album 의 답)을 저장한다. 0곡이면 보관함에서 빠진 것이다: 저장본을 버린다.
    저장본이 있었고 달라졌으면(곡이 빠지거나 더해지거나 값이 바뀜) rev 를 올리고 True."""
    global _rev
    items = d.get("items") or []
    with _lock:
        old = album(name)
        if items:
            _write(ALBUM, name, {"items": items}, time.time())
        elif old is not None:
            db.conn().execute("DELETE FROM story_cache WHERE kind = ? AND key = ?", (ALBUM, name))
            db.conn().commit()
        _bump((ALBUM, name))
        changed = old is not None and old["items"] != items
        if changed:
            _rev += 1
    return changed


def drop_albums(names) -> int:
    """앨범 목록에서 추가·삭제·바뀜이 보인 이름들의 앨범 화면 저장본을 버린다(대소문자는 가리지 않는다). 버린 수."""
    global _rev
    want = {n.casefold() for n in names}
    if not want:
        return 0
    with _lock:
        keys = [r["key"] for r in db.rows("SELECT key FROM story_cache WHERE kind = ?", (ALBUM,)) if r["key"].casefold() in want]
        for k in keys:
            db.conn().execute("DELETE FROM story_cache WHERE kind = ? AND key = ?", (ALBUM, k))
            _bump((ALBUM, k))
        db.conn().commit()
        if keys:
            _rev += 1
    return len(keys)


def recheck_album(name: str) -> bool:
    """저장본을 준 뒤 부른다. 앱에서 마지막으로 읽은 지(물어본 지) GAP 이 지났으면 뒤에서 한 번 다시 묻게 맡긴다."""
    s = album(name)
    return bool(s) and _enqueue((ALBUM, name), s["at"], GAP)


def _patch(name: str, fn: Callable[[list[dict]], bool]) -> None:
    with _lock:
        r = _row(ALBUM, name)
        if r and isinstance(r[0], dict) and r[0].get("items") and fn(r[0]["items"]):
            _write(ALBUM, name, r[0], r[1])          # 앱에서 읽은 때는 그대로(다시 확인 간격을 바꾸지 않는다)
        _bump((ALBUM, name))


def favorite_album(name: str, ids: list[str], on: bool) -> None:
    """75 에서 앨범 ★ 를 바꿨다: 저장본에서 그 곡들의 album_favorite 를 바로 고친다."""
    want = set(ids)

    def fn(items):
        hit = [t for t in items if t.get("id") in want and t.get("album_favorite") != on]
        for t in hit:
            t["album_favorite"] = on
        return bool(hit)
    _patch(name, fn)


def favorite_track(track_id: str, on: bool) -> None:
    """75 에서 곡 ★ 를 바꿨다(앨범 화면의 ••• · 지금 곡 단추): 그 곡이 든 저장본마다 favorite 를 바로 고친다."""
    tid = str(track_id)
    names = [r["key"] for r in db.rows("SELECT key FROM story_cache WHERE kind = ? AND value LIKE ?",
                                       (ALBUM, f'%"id": {json.dumps(tid)}%'))]

    def fn(items):
        hit = [t for t in items if t.get("id") == tid and t.get("favorite") != on]
        for t in hit:
            t["favorite"] = on
        return bool(hit)
    for name in names:
        _patch(name, fn)


# ------------------------------------------------------------ 곡별 실제 형식(75 0.5.0)
# 시스템 기록 줄(app/amformat.py)로 알아낸 곡의 실제 형식을 곡 번호(앱의 database ID — 75 가 곡을 가리키는 번호)로 둔다.
# 75 는 레이트 맞추기(app/amdirect.py)에 이 값을 쓰지 않는다 — 앨범·플레이리스트 곡 목록에 «무손실 96k»처럼 보이는 데만 쓴다
# (main._am_after_tick 이 곡이 10초 넘게 흐른 뒤 그 곡의 기록 줄로 적는다). Apple Music 설정(무손실 끔·켬)이나 음원 교체로 틀릴 수 있어
# 다시 들으면 고친다. 다시 만들 수 있는 값이라 설정 › 라이브러리의 «캐시 지우기»가 함께 지운다.
FMT = "am_format"
_FMT_KEYS = ("rate", "bits", "codec", "tier", "lossless", "settled")


def format_of(track_id) -> dict | None:
    """{rate, bits, codec, tier, lossless, settled, at(time.time), src(log|script)} 또는 None(없거나 꼴이 틀림).
    settled(0.5.14): 곡이 10초 넘게 흐른 뒤의 최신 줄로 적었다(«마지막으로 확정된» 형식). 그 전 판의 저장값에는 없다."""
    if not track_id:
        return None
    r = _row(FMT, str(track_id))
    v = r[0] if r else None
    if not isinstance(v, dict) or not isinstance(v.get("rate"), int) or v["rate"] <= 0:
        return None
    return v


def save_format(track_id, f: dict, src: str) -> dict | None:
    """곡의 형식을 적는다(같은 값이면 쓰지 않는다). 그 전에 있던 값(없으면 None)을 돌려준다."""
    if not track_id or not f or not f.get("rate"):
        return None
    with _lock:
        old = format_of(track_id)
        new = {key: f.get(key) for key in _FMT_KEYS} | {"src": src}
        if old and all(old.get(key) == new.get(key) for key in _FMT_KEYS) and old.get("src") == src:
            return old
        _write(FMT, str(track_id), new | {"at": time.time()}, time.time())
    return old


def formats_of(track_ids: list) -> dict[str, dict]:
    """여러 곡의 형식을 한 번에(앨범·플레이리스트 곡 목록, 0.5.0). {곡 번호: format_of 와 같은 값} — 없는 곡은 빠진다."""
    ids = [str(t) for t in track_ids if t]
    out: dict[str, dict] = {}
    for i in range(0, len(ids), 500):
        part = ids[i:i + 500]
        for r in db.rows(f"SELECT key, value FROM story_cache WHERE kind = ? AND key IN ({','.join('?' * len(part))})", [FMT, *part]):
            try:
                v = json.loads(r["value"])
            except ValueError:
                continue
            if isinstance(v, dict) and isinstance(v.get("rate"), int) and v["rate"] > 0:
                out[r["key"]] = v
    return out


def format_stats() -> dict:
    r = db.row("SELECT COUNT(*) n, COALESCE(SUM(LENGTH(CAST(value AS BLOB))), 0) b FROM story_cache WHERE kind = ?", (FMT,))
    return {"name": "Apple Music 곡 형식", "files": r["n"], "bytes": r["b"]}


def clear_formats() -> dict:
    """«캐시 지우기»: 곡별 형식을 모두 버린다. {files, bytes}."""
    with _lock:
        st = format_stats()
        con = db.conn()
        con.execute("DELETE FROM story_cache WHERE kind = ?", (FMT,))
        con.commit()
    return {"files": st["files"], "bytes": st["bytes"]}


def stats() -> dict:
    """설정 › 라이브러리 › 캐시 칸: 앨범 화면·플레이리스트 곡 목록 저장본 수와 크기(바이트)."""
    r = db.row("SELECT COUNT(*) n, COALESCE(SUM(LENGTH(CAST(value AS BLOB))), 0) b FROM story_cache WHERE kind IN (?, ?)", (ALBUM, PL))
    return {"name": "Apple Music 저장본", "files": r["n"], "bytes": r["b"]}


# ------------------------------------------------------------ 앨범 목록·홈 숫자 칸

def _listed(item: tuple[str, str]) -> dict | None:
    r = _row(*item)
    return {"value": r[0], "at": r[1]} if r and r[0] else None


def albums_list() -> dict | None:
    """앨범 목록 저장본 {items, at}. 없으면 None."""
    s = _listed(ALBUMS)
    return {"items": s["value"], "at": s["at"]} if s and isinstance(s["value"], list) else None


def diff(old: list[dict], new: list[dict]) -> dict:
    """앨범 목록 두 판의 차이. 앨범 = 이름 + 목록에 보이는 아티스트(대소문자는 가리지 않는다).
    이름이 바뀌면 삭제 하나·추가 하나다. changed = 곡 수만 바뀐 앨범. names = 앨범 화면 저장본을 버릴 이름들."""
    key = lambda a: ((a.get("name") or "").casefold(), (a.get("artist") or "").casefold())
    o, n = {key(a): a for a in old}, {key(a): a for a in new}
    added = [n[k] for k in n.keys() - o.keys()]
    removed = [o[k] for k in o.keys() - n.keys()]
    changed = [n[k] for k in n.keys() & o.keys() if n[k].get("count") != o[k].get("count")]
    return {"added": len(added), "removed": len(removed), "changed": len(changed),
            "names": sorted({a["name"] for a in added + removed + changed if a.get("name")})}


def save_list(items: list[dict]) -> dict | None:
    """앱에서 막 읽은 앨범 목록을 저장하고 옛 저장본과의 차이(diff)를 돌려준다. 빈 목록은 두지 않는다(None — 3번).
    추가·삭제·곡 수가 바뀐 앨범의 앨범 화면 저장본은 버린다. 목록이 조금이라도 달라졌으면 list_rev 를 올린다."""
    global _list_rev
    if not items:
        return None
    with _lock:
        old = albums_list()
        _write(*ALBUMS, items, time.time())
        _bump(ALBUMS)
        d = diff(old["items"], items) if old else {"added": 0, "removed": 0, "changed": 0, "names": []}
        if old is not None and old["items"] != items:
            _list_rev += 1
    drop_albums(d["names"])
    return d


def recheck_list() -> bool:
    s = albums_list()
    return bool(s) and _enqueue(ALBUMS, s["at"], LIST_GAP)


def overview() -> dict | None:
    """홈 숫자 칸 저장본 {value: {stats, recent_played, recent_added}, at}. 없으면 None."""
    s = _listed(OVERVIEW)
    return s if s and isinstance(s["value"], dict) and s["value"].get("stats") else None


def _ov_sig(v: dict) -> list:
    """홈 칸이 달라졌는가를 볼 때 견주는 것: 숫자들과 최근 앨범 차례. 들은 때·추가한 때(초)는 읽을 때마다 1분 안쪽으로
    흔들려서(앱은 분으로 준다) 견주지 않는다 — 흔들림만으로 홈이 다시 그려지지 않게."""
    pick = lambda xs: [(a.get("name"), a.get("aa"), a.get("count")) for a in xs or []]
    return [v.get("stats"), pick(v.get("recent_played")), pick(v.get("recent_added"))]


def save_overview(v: dict) -> bool:
    """앱에서 막 읽은 홈 숫자 칸을 저장한다. 곡이 0곡이라는 답은 두지 않는다(3번). 달라졌으면 list_rev 를 올리고 True."""
    global _list_rev
    if not v or not (v.get("stats") or {}).get("tracks"):
        return False
    with _lock:
        old = overview()
        _write(*OVERVIEW, v, time.time())
        _bump(OVERVIEW)
        changed = old is not None and _ov_sig(old["value"]) != _ov_sig(v)
        if changed:
            _list_rev += 1
    return changed


def recheck_overview() -> bool:
    s = overview()
    return bool(s) and _enqueue(OVERVIEW, s["at"], LIST_GAP)


# ------------------------------------------------------------ 플레이리스트 (0.5.6)

def playlists_list() -> dict | None:
    """플레이리스트 목록 저장본 {items, at}. 없으면 None."""
    s = _listed(PLS)
    return {"items": s["value"], "at": s["at"]} if s and isinstance(s["value"], list) else None


def pl_diff(old: list[dict], new: list[dict]) -> dict:
    """플레이리스트 목록 두 판의 차이(번호로 견준다). changed = 곡 수가 바뀐 것. ids = 곡 목록 저장본을 버릴 번호들(삭제·곡 수 바뀜)."""
    o, n = {p["id"]: p for p in old}, {p["id"]: p for p in new}
    removed = [k for k in o.keys() - n.keys()]
    changed = [k for k in n.keys() & o.keys()
               if n[k].get("count") is not None and o[k].get("count") is not None and n[k]["count"] != o[k]["count"]]
    return {"added": len(n.keys() - o.keys()), "removed": len(removed), "changed": len(changed), "ids": sorted(removed + changed)}


def save_playlists(items: list[dict]) -> dict | None:
    """앱에서 막 읽은 플레이리스트 목록을 저장하고 차이를 돌려준다. 빈 목록은 두지 않는다(None — 3번과 같다).
    지워졌거나 곡 수가 바뀐 플레이리스트의 곡 목록 저장본은 버린다. 목록이 조금이라도 달라졌으면 list_rev 를 올린다."""
    global _list_rev
    if not items:
        return None
    with _lock:
        old = playlists_list()
        _write(*PLS, items, time.time())
        _bump(PLS)
        d = pl_diff(old["items"], items) if old else {"added": 0, "removed": 0, "changed": 0, "ids": []}
        if old is not None and old["items"] != items:
            _list_rev += 1
    for pid in d["ids"]:
        drop_playlist(pid)
    return d


def recheck_playlists() -> bool:
    s = playlists_list()
    return bool(s) and _enqueue(PLS, s["at"], LIST_GAP)


def playlist(pid: str) -> dict | None:
    """곡 목록 저장본 {total, items, at}. 빈 플레이리스트도 저장본이다(items []). 없으면 None."""
    r = _row(PL, pid)
    items = r[0].get("items") if r and isinstance(r[0], dict) else None
    return {"total": len(items), "items": items, "at": r[1]} if isinstance(items, list) else None


def track_diff(old: list[str], new: list[str]) -> dict:
    """곡 번호 목록 두 판의 차이: 추가·삭제(같은 곡이 두 번 든 것도 센다)·차례만 바뀜."""
    from collections import Counter
    a, b = Counter(old), Counter(new)
    added, removed = sum((b - a).values()), sum((a - b).values())
    return {"added": added, "removed": removed, "moved": not added and not removed and old != new}


def save_playlist(pid: str, items: list[dict]) -> bool:
    """앱에서 막 읽은 곡 목록 전부를 저장한다(빈 플레이리스트도). 저장본이 있었고 달라졌으면 rev 를 올리고 True."""
    global _rev
    with _lock:
        old = playlist(pid)
        _write(PL, pid, {"items": items}, time.time())
        _bump((PL, pid))
        changed = old is not None and old["items"] != items
        if changed:
            _rev += 1
    return changed


def drop_playlist(pid: str, gone: bool = False) -> None:
    """곡 목록 저장본을 버린다. gone(앱이 «없음»이라고 했다)이면 플레이리스트 목록 저장본에서도 뺀다. 열린 화면이 다시 받게 rev 를 올린다."""
    global _rev, _list_rev
    with _lock:
        had = playlist(pid) is not None
        if had:
            db.conn().execute("DELETE FROM story_cache WHERE kind = ? AND key = ?", (PL, pid))
            db.conn().commit()
        _bump((PL, pid))
        lst = playlists_list() if gone else None
        listed = bool(lst) and any(p["id"] == pid for p in lst["items"])
        if listed:
            _write(*PLS, [p for p in lst["items"] if p["id"] != pid], lst["at"])
            _bump(PLS)
            _list_rev += 1
        if had or listed:
            _rev += 1


def recheck_playlist(pid: str) -> bool:
    """곡 목록을 준 뒤 부른다. 저장본이 GAP 보다 오래됐으면 뒤 확인을, 저장본이 없으면 통째로 읽어 두기를 맡긴다."""
    s = playlist(pid)
    return _enqueue((PL, pid), s["at"] if s else 0.0, GAP)


def _touch(item: tuple[str, str]) -> None:
    """앱에서 다시 확인했는데 같았다: 저장본은 두고 읽은 때만 고친다(다시 확인 간격을 새로 센다)."""
    db.conn().execute("UPDATE story_cache SET at = ? WHERE kind = ? AND key = ?", (time.time(), *item))
    db.conn().commit()


def _check_playlist(item: tuple[str, str], gen: int) -> str:
    pid = item[1]
    s = playlist(pid)
    try:
        if s is not None:
            ids = _fetch[PL_IDS](pid)                    # 싼 질의: 번호만
            if ids is None:
                drop_playlist(pid, gone=True)
                return "changed"
            if ids == [t["id"] for t in s["items"]]:
                with _lock:
                    if _gen.get(item, 0) == gen:
                        _touch(item)
                return "same"
        got = _fetch[PL](pid)                            # 번호가 달랐거나 저장본이 없다: 곡 정보까지
    except Exception as e:
        log.info("Apple Music 저장본을 다시 확인하지 못했습니다(저장본은 그대로): 플레이리스트 %s — %s", pid, str(e)[:200])
        return "failed"
    if got is None:
        drop_playlist(pid, gone=True)
        return "changed"
    with _lock:
        if _gen.get(item, 0) != gen:
            return "skipped"
        changed = save_playlist(pid, got.get("items") or [])
    return "changed" if changed else "same"


# ------------------------------------------------------------ 뒤 확인

def _enqueue(item: tuple[str, str], at: float, gap: float) -> bool:
    with _lock:
        if item in _pending or time.time() - at < gap or time.monotonic() - _tried.get(item, float("-inf")) < gap:
            return False
        _pending.add(item)
    try:
        _q.put_nowait(item)
    except queue.Full:
        with _lock:
            _pending.discard(item)
        return False
    return True


def _what(item: tuple[str, str]) -> str:
    return {ALBUMS: "앨범 목록", OVERVIEW: "홈 숫자 칸", PLS: "플레이리스트 목록"}.get(item, item[1])


def check(item: tuple[str, str]) -> str:
    """뒤 확인 하나(작업 스레드가 부른다. 시험은 바로 부른다). changed | same | failed | skipped."""
    with _lock:
        gen = _gen.get(item, 0)
        _tried[item] = time.monotonic()
    if item[0] == PL:
        if PL not in _fetch or PL_IDS not in _fetch:
            return "skipped"
        r = _check_playlist(item, gen)
        if r == "changed":
            log.info("Apple Music 저장본이 바뀌어 고쳤습니다: 플레이리스트 %s", item[1])
        return r
    fetch = _fetch.get(item[0] if item[0] == ALBUM else item)
    if fetch is None:
        return "skipped"
    try:
        got = fetch(item[1]) if item[0] == ALBUM else fetch()
    except Exception as e:          # 앱 꺼짐(applemusic.Off)·시간 초과·권한 없음·틀린 꼴: 저장본은 그대로
        log.info("Apple Music 저장본을 다시 확인하지 못했습니다(저장본은 그대로): %s — %s", _what(item), str(e)[:200])
        return "failed"
    with _lock:
        if _gen.get(item, 0) != gen:
            return "skipped"        # 묻는 사이 75 가 즐겨찾기를 고쳤거나 재생하며 새로 읽었다: 옛 답으로 덮지 않는다
        if item[0] == ALBUM:
            changed = save_album(item[1], got or {})        # 0곡 = 보관함에서 빠짐(확인된 변화)
        elif item in (ALBUMS, PLS):
            d = (save_list if item == ALBUMS else save_playlists)(got or [])
            if d is None:
                log.info("Apple Music 이 %s이 비었다고 답했습니다. 저장본은 그대로 둡니다(앱이 아직 읽는 중일 수 있다)", _what(item))
                return "failed"
            changed = bool(d["added"] or d["removed"] or d["changed"])
        else:
            if not ((got or {}).get("stats") or {}).get("tracks"):
                return "failed"
            changed = save_overview(got)
    if changed:
        log.info("Apple Music 저장본이 바뀌어 고쳤습니다: %s", _what(item))
    return "changed" if changed else "same"


def _work() -> None:
    while True:
        item = _q.get()
        try:
            wait = _quiet()
            while wait > 0:                 # 곡 시작 20초에는 앱에 묻지 않는다(새 곡이 또 시작하면 또 기다린다)
                time.sleep(min(wait, 5.0) + 0.1)
                wait = _quiet()
            check(item)
        except Exception:
            log.exception("Apple Music 저장본 뒤 확인 실패: %s", item)
        finally:
            with _lock:
                _pending.discard(item)
