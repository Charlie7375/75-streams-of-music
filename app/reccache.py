"""추천 화면을 기다리지 않게(0.5.20): 고른 결과를 기억해 두고 바로 낸다. 다시 고르는 일은 뒤 스레드가 한다.

추천(recommend.build)은 보관함 전체를 견주는 셈이라 큰 보관함에서는 1초 넘게 걸린다. 화면이 물을 때마다 고르면 매번 그만큼 기다린다. 그래서:
- 켜자마자 뒤에서 한 번 고른다. 화면이 물으면 기억한 것을 곧바로 낸다. 기억이 아직 없을 때만(막 켬) 고르기를 기다린다.
- 재료가 바뀌면 뒤에서 다시 고른다. 재료의 지문은 둘로 나눈다.
  prompt(곧바로): 보관함을 다시 읽음 · Apple Music 보관함 요약 · «다른 것»과 이어 튼 것 · 책·사람 노트 · Apple Music 연결 켬/끔.
  often(자주 바뀌는 것 — EVERY 초에 한 번까지): 들은 기록(plays — 곡이 끝나 «끝까지·넘김»이 적힌 것도) · 넘긴 곡(skips) · 참여 정보 ·
    사람 묶음(people_alias) · Apple 공개 검색 저장본.
  화면이 물은 뒤에는 often 도 간격을 기다리지 않고 견준다. 아무것도 안 바뀌어도 MAX_AGE 초마다 다시 고른다(«최근 14일»·보인 횟수가 시간에 따라 바뀐다).
- 기억한 것이 낡았어도 사람이 방금 한 일은 바로 보인다: 낼 때마다 «다른 것»을 누른 것, 그 뒤로 들은 내 음반, 보관함에서 없어지거나
  번호가 바뀐 음반을 거른다(_fresh). 거른 자리는 다음에 고를 때 채워진다. 거듭 넘긴 음반(recommend._tired_albums)은 빼지 않는다 —
  뒤로 밀릴 뿐이라 다음에 고를 때 자리가 바뀐다.
- «다른 추천»(next)은 예전 그대로다: 보인 것을 한 번 더 세고, 그 자리에서 새로 고른 것을 낸다.
음량을 잰 값(loudness)은 이어 듣기에서만 쓰므로 여기의 재료가 아니다.
고르기는 한 번에 하나다(_lock). 지문은 고르기를 시작할 때 읽는다 — 고르는 동안 바뀐 것은 다음 바퀴에 다시 고르게 된다.
대기열·Apple Music 이 끝난 뒤의 «이어 듣기»는 이 기억을 쓰지 않는다(recommend.autoplay_local·autoplay_am 이 제 조건으로 직접 고른다).
"""
from __future__ import annotations

import logging
import sqlite3
import threading
import time
from typing import Callable

from . import db, recommend

log = logging.getLogger("1975.recommend")

TICK = 60.0           # 뒤 스레드가 지문을 보는 간격(초). 화면이 물으면 곧바로 본다
EVERY = 600.0         # 자주 바뀌는 재료 때문에 다시 고르는 간격(초)
MAX_AGE = 3600.0      # 바뀐 것이 없어도 이만큼 지나면 다시 고른다
SETTLE = 1.5          # 부른 뒤 이만큼 기다렸다 고른다(«다른 것»을 이어 누를 때 한 번만 고르게)


class Same:
    """지문에 넣는 물건(책 항목 목록·노트 색인): 바뀌지 않았으면 같은 물건을 다시 준다. 목록은 새로 읽었어도 내용이 같으면 같다."""
    __slots__ = ("it",)

    def __init__(self, it):
        self.it = it

    def __eq__(self, o):
        return isinstance(o, Same) and (self.it is o.it or (isinstance(self.it, list) and self.it == o.it))

    __hash__ = None


def _one(sql: str) -> tuple:
    try:
        return tuple(db.row(sql).values())
    except sqlite3.OperationalError:       # 곡 이야기 표(story_cache)는 story.init 이 만든다 — 그 전이면 아직 없다
        return ()


def prompt_sig() -> tuple:
    """바뀌면 곧바로 다시 고를 재료(DB 쪽)."""
    return (_one("SELECT COUNT(*), COALESCE(MAX(id), 0), COALESCE(MAX(added_at), 0) FROM albums"),
            _one("SELECT COUNT(*), COALESCE(MAX(id), 0), COALESCE(MAX(mtime), 0) FROM tracks"),
            _one("SELECT COUNT(*), COALESCE(MAX(value), '') FROM library_meta WHERE key IN ('rec_am_at')"),
            _one("SELECT COUNT(skipped_at), COALESCE(MAX(skipped_at), 0), COUNT(played_at), COALESCE(MAX(played_at), 0) FROM rec_seen"))


def often_sig() -> tuple:
    """자주 바뀌는 재료(DB 쪽)."""
    return (_one("SELECT COUNT(*), COALESCE(MAX(id), 0), COUNT(ended) FROM plays"),
            _one("SELECT COUNT(*), COALESCE(MAX(id), 0) FROM skips"),
            _one("SELECT COUNT(*), COALESCE(MAX(rowid), 0) FROM credits"),
            _one("SELECT COUNT(*), COALESCE(MAX(id), 0) FROM credits_ext"),
            _one("SELECT COUNT(*), COALESCE(SUM(manual), 0), COALESCE(MAX(rowid), 0) FROM people_alias"),
            _one("SELECT COUNT(*), COALESCE(MAX(at), 0) FROM story_cache WHERE kind = 'applealbum'"))


class Keeper:
    """make: 새로 고르는 함수(보인 것으로 세지 않는다 — mark=False). extra: 바뀌면 곧바로 다시 고를 DB 밖의 재료(책·노트·설정).
    quiet: 곡이 막 시작했거나 다른 바쁜 일이 있다(>0 이면 뒤에서 고르지 않고 기다린다)."""

    def __init__(self, make: Callable[[], dict], extra: Callable[[], tuple] = tuple, quiet: Callable[[], float] = lambda: 0.0,
                 clock: Callable[[], float] = time.time):
        self.make, self.extra, self.quiet, self.clock = make, extra, quiet, clock
        self.shown: dict = {}                  # 화면에 마지막으로 낸 것(«다른 추천»이 한 번 더 센다)
        self._lock = threading.Lock()          # 고르기는 한 번에 하나
        self._d: dict | None = None
        self._sig: tuple | None = None
        self._at = 0.0
        self._poke = threading.Event()

    # -- 고르기
    def _build(self) -> dict:
        """_lock 을 쥔 채 부른다."""
        at, sig = self.clock(), (self._extra(), prompt_sig(), often_sig())
        d = self.make()
        self._d, self._sig, self._at = d, sig, at
        return d

    def _extra(self) -> tuple:
        try:
            return self.extra()
        except Exception:
            log.exception("추천: 재료 살피기 실패")
            return ()

    def due(self, asked: bool = False) -> bool:
        """다시 고를 때인가. asked: 방금 화면이 물었다(자주 바뀌는 재료도 간격 없이 본다)."""
        if self._d is None or self._sig is None:
            return True
        age = self.clock() - self._at
        if age >= MAX_AGE or age < 0:
            return True
        ex, pr, of = self._sig
        if (self._extra(), prompt_sig()) != (ex, pr):
            return True
        return (asked or age >= EVERY) and often_sig() != of

    def refresh(self, asked: bool = False) -> bool:
        """때가 됐으면 다시 고른다(뒤 스레드). 골랐으면 True."""
        with self._lock:
            if not self.due(asked):
                return False
            self._build()
            return True

    def poke(self) -> None:
        self._poke.set()

    def loop(self) -> None:
        """뒤 스레드. 켜자마자 한 번 고르고, 그 뒤로는 바뀌었을 때만."""
        asked = True
        while True:
            try:
                while self._d is not None and self.quiet() > 0:      # 막 켰을 때의 첫 번은 기다리지 않는다
                    time.sleep(2)
                self.refresh(asked)
            except Exception:
                log.exception("추천: 뒤에서 고르는 중 오류")
            asked = self._poke.wait(TICK)
            if asked:
                time.sleep(SETTLE)
                self._poke.clear()

    # -- 화면
    def get(self) -> dict:
        d = self._d
        if d is None:                          # 막 켰다: 뒤에서 고르는 중이면 그것을 기다리고, 아니면 여기서 고른다
            with self._lock:
                d = self._d or self._build()
        out = self._give(self._fresh(d))
        self.poke()
        return out

    def next(self) -> dict:
        """«다른 추천»: 지금 보인 것을 한 번 더 본 것으로 세고 새로 고른다."""
        with self._lock:
            if self.shown:
                recommend.bump(self.shown, self.clock())
            d = self._build()
        return self._give(d)

    def _give(self, d: dict) -> dict:
        recommend.note_shown([it["id"] for s in d["sections"] for it in s["items"]], self.clock())
        self.shown = d
        return d

    def _fresh(self, d: dict) -> dict:
        """기억한 것에서 이제 내면 안 되는 것을 뺀다: «다른 것»·이어 튼 것, 고른 뒤로 들은 음반, 없어지거나 번호가 바뀐 음반."""
        now, seen, since = self.clock(), recommend.seen_rows(), self._at - 1.0
        ids = {it["play"]["album"] for s in d["sections"] for it in s["items"] if "album" in (it.get("play") or {})}
        q = ",".join("?" * len(ids))
        titles = {r["id"]: r["title"] for r in db.rows(f"SELECT id, title FROM albums WHERE id IN ({q})", tuple(ids))} if ids else {}
        albums, heard = set(), set()
        for r in db.rows("SELECT DISTINCT a.id, a.title, a.album_artist, (SELECT x.artist FROM tracks x WHERE x.album_id = a.id "
                         "ORDER BY x.disc, x.track_no, x.path LIMIT 1) first FROM plays p JOIN tracks t ON t.id = p.track_id "
                         "JOIN albums a ON a.id = t.album_id WHERE p.played_at >= ?", (since,)):
            albums.add(r["id"])
            heard.add(recommend._real_key(r["title"], r["album_artist"] or r["first"]))

        # 새로 고를 때 빼는 것과 같은 규칙이다(recommend 의 lib·people·book 칸). Apple Music 으로 들은 때는 하루 한 번 읽는 요약(rec_am)에만
        # 있어 여기서 더 볼 것이 없다 — 75 가 이어 튼 곡은 rec_seen 에 적혀 _blocked 가 거른다.
        def ok(it: dict) -> bool:
            p = it.get("play") or {}
            if recommend._blocked(it["id"], seen, now):
                return False
            if "album" in p:
                return p["album"] not in albums and it.get("_album") not in heard and titles.get(p["album"]) == it.get("title")
            return True
        return {**d, "sections": [{**s, "items": [it for it in s["items"] if ok(it)]} for s in d["sections"]]}
