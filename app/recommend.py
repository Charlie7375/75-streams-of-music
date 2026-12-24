"""추천(0.5.14) — 들은 기록과 보관함에서 «다음에 들을 것»을 고른다. AI 없이, 자료에 있는 사실로만 까닭을 적는다.

재료:
- Apple Music 보관함 요약(rec_am 표): 곡마다 재생 횟수·즐겨찾기·추가한 때·마지막으로 들은 때·아티스트·앨범 아티스트·앨범·작곡가·장르.
  Music 앱에 한꺼번에 묻는 일이라 오래 걸릴 수 있어 뒤 스레드(Snapshotter)가 하루 한 번, 또는 «새로 읽기»를 누르면 읽어 DB 에 둔다.
  화면 요청은 읽기를 기다리지 않는다 — 가진 요약으로 답하고, 없으면 그 칸을 비운다.
- 내 음반(tracks·albums·plays·credits·credits_ext): 곡마다 재생 횟수·마지막으로 들은 때, 참여한 사람.
- 사람 노트(app/notes.py): 노트가 있는 사람이면 까닭 끝에 «내 노트»를 붙인다(has_note 로 넣는다).
- 독서 요약(app/books.py): 책이 권한 음반(책 제목·아티스트·음반·번호·쪽만).

후보(칸):
1. am     — Apple Music 보관함에서 덜 들은 곡. 많이 들었거나 즐겨찾기한 곡과 아티스트·앨범 아티스트·작곡가·장르가 같다. 바로 튼다.
2. lib    — 내 음반에서 덜 들은 음반. 많이 들은 음반과 아티스트·작곡가·장르가 같다. 바로 튼다.
3. people — 많이 들은 음반에 참여한 연주자(태그·Discogs·MusicBrainz)가 함께한 다른 음반(내 음반).
4. book   — 책이 권한 음반. 내 음반(번호, 없으면 제목 + 아티스트)·Apple Music 보관함(제목 + 아티스트)에 있으면 바로 튼다.
            없으면 Apple 공개 검색 저장본(apple 로 넣는다 — 여기서는 묻지 않는다)의 주소로 «Music 앱에서 열기».
규칙: 최근 RECENT_DAYS 일에 들은 것은 뺀다. 한 칸에 한 아티스트는 PER_ARTIST 개까지, 한 음반은 한 번. 같은 음반이 여러 칸에 맞으면
_CLAIM 차례로 먼저 고른 칸만 낸다 — 읽은 책이 권한 음반이 먼저다(책 > Apple Music > 내 음반 > 함께한 연주자).
같은 음반은 디스크 표시(«, Disc 2»·«(Disc 2)»·«CD2»)를 뗀 제목 + 앨범 아티스트로 알아본다(_real_key) —
디스크마다 폴더가 따로 있어도, 내 음반과 Apple Music 보관함에 다 있어도 한 음반이다. «닮은 음반»·«함께한 연주자» 칸은 까닭으로 든
많이 들은 음반(씨앗) 하나에 PER_SEED 개까지 — 넘치면 그다음 씨앗으로 까닭을 바꿔 채운다. 보인 횟수(rec_seen.shown)만큼 점수를 깎아 목록이 바뀌고, «다른 것»을 누른 것은 SKIP_DAYS 일 동안 내지 않는다.
넘긴 음반(0.5.15): 최근 SKIP_DAYS 일에 그 음반의 곡을 TIRED_SKIPS 번 이상 넘기고 끝까지 들은 곡이 없으면(_tired_albums) 내 음반 칸·
함께한 연주자 칸에서 뒤로 밀고, 끝나면 이어 듣기에서는 고르지 않는다. 이어 듣기는 방금 끝난 음반과 크기(LUFS, app/loudness.py)가 비슷한 음반을 조금 앞세운다. 이어 튼 추천 곡을 넘기면 «다른 것»을 누른 것과 같다(skip_auto).
같은 자료·같은 시각이면 같은 답이다(시각·자료는 넣을 수 있다 — 시험용). 소리·Music 앱은 만지지 않는다(읽기만).
"""
from __future__ import annotations

import hashlib
import logging
import math
import re
import threading
import time
from collections import Counter, defaultdict
from functools import lru_cache
from typing import Callable, Iterable

from . import db, loudness, people
from .books import album_norm, catalog_keys, names as book_names, names_meet, page_text

log = logging.getLogger("1975.recommend")

DAY = 86400.0
RECENT_DAYS = 14          # 이 안에 들은 것은 추천하지 않는다
SKIP_DAYS = 90            # «다른 것»을 누른 것은 이만큼 내지 않는다
TIRED_SKIPS = 2           # SKIP_DAYS 일 안에 이만큼 이상 넘기고 끝까지 들은 곡이 없는 음반은 뒤로 민다(0.5.15)
LEVEL_BONUS = 1.15        # 이어 듣기: 방금 끝난 음반과 크기(LUFS)가 비슷한 음반의 점수에 곱하는 값(0.5.15)
TIRED_DECAY = 0.1         # 그런 음반의 점수에 곱하는 값
SHOWN_GAP = 6 * 3600.0    # 같은 것을 거듭 보여도 이 간격 안이면 한 번으로 센다
SHOWN_DECAY = 0.7         # 한 번 보일 때마다 점수에 곱한다
PER_ARTIST = 2            # 한 칸에 한 아티스트는 이만큼까지
PER_SEED = 2              # 한 칸에서 까닭으로 드는 많이 들은 음반(씨앗) 하나는 이만큼까지
SEED_ALTS = 6             # 후보마다 까닭으로 들 수 있는 씨앗을 이만큼까지 견준다(앞 씨앗이 차면 다음 씨앗)
PER_LIST = 8              # 한 칸의 목록 길이
AUTO_TRACKS = 5           # 대기열이 끝나면 더할 곡 수
SEED_PLAYS = 10           # Apple Music: 이만큼 이상 들은 곡(또는 즐겨찾기)이 취향의 씨앗
SEED_MIN = 10             # 씨앗이 이보다 적으면 3번 이상 들은 곡까지 씨앗으로 본다
LOW_PLAYS = 1             # Apple Music: 이만큼 이하로 들은 곡이 후보
LIB_SEED_PLAYS = 3        # 내 음반: 음반의 곡 재생 횟수 합이 이만큼 이상이면 씨앗
LIB_SEEDS = 60            # 내 음반 씨앗은 많이 들은 차례로 이만큼까지
LIB_LOW_PLAYS = 2         # 내 음반: 곡 재생 횟수 합이 이만큼 이하인 음반이 후보
SNAPSHOT_EVERY = DAY      # Apple Music 보관함 요약을 다시 읽는 간격(초)
SNAPSHOT_RETRY = 1800.0   # 못 읽었으면 이만큼 뒤에 다시
FIRST_DELAY = 120.0       # 켠 뒤 이만큼은 저절로 읽지 않는다(켜는 동안 앱을 붙잡지 않게)

# 아티스트로 보지 않는 이름(열쇠 — people.pkey)
_SKIP_NAMES = {"variousartists", "various", "unknown", "unknownartist", "va", "여러아티스트", "다양한아티스트", "장르없음"}
_SPLIT = re.compile(r"\s*(?:,|;|/|&|＆|\band\b|\bwith\b|\bfeat\.?|\bft\.|\bfeaturing\b)\s*", re.I)
_SIDE_ROLES = ("performer", "soloist", "conductor", "ensemble", "featured", "artist")   # «함께한 연주자»로 따라갈 역할
_KIND_TITLE = {"am": "Apple Music 보관함에서", "lib": "내 음반에서", "people": "함께한 연주자를 따라", "book": "책이 권한 음반"}
_KIND_SUB = {"am": "많이 듣거나 즐겨찾기한 곡과 아티스트·작곡가·장르가 같은, 덜 들은 곡",
             "lib": "많이 들은 음반과 아티스트·작곡가·장르가 같은, 덜 들은 음반",
             "people": "많이 들은 음반에 참여한 연주자가 함께한 다른 음반",
             "book": "독서 요약 노트에 적힌 책의 추천 음반"}
KINDS = ("am", "lib", "people", "book")          # 화면 차례
_CLAIM = ("book", "am", "lib", "people")         # 고르는 차례: 같은 음반이 여러 칸에 맞으면 앞 것이 갖는다(읽은 책이 먼저)


# 0.5.20: 이름·제목을 열쇠로 다듬는 셈을 기억한다. 한 번 고를 때 같은 이름을 수십만 번 다듬는 것이 걸린 시간의 거의 전부였다.
# 글자만 보고 정해지는 셈이라 낡지 않는다(보관함이 바뀌어도 그대로 쓴다).
_MEMO = 1 << 16


@lru_cache(_MEMO)
def _key(name: str | None) -> str:
    return people.pkey(name)


def split_names(s: str | None) -> list[str]:
    """«A, B & C» → [A, B, C]. 빈 것·이름이 아닌 것(«Various Artists»)은 뺀다."""
    return list(_split_names(s))


@lru_cache(_MEMO)
def _split_names(s: str | None) -> tuple[str, ...]:
    out = []
    for p in _SPLIT.split(s or ""):
        p = p.strip()
        if p and _key(p) and _key(p) not in _SKIP_NAMES and p not in out:
            out.append(p)
    return tuple(out)


def _stable(s: str) -> int:
    return int(hashlib.sha1(s.encode("utf-8")).hexdigest()[:8], 16)


# 음악이 아닌 말(해설·인터뷰 등) 트랙: 제목으로 알아본다. 영문은 낱말 경계, 한글은 앞이 한글이 아닐 때(«작품 해설», «해설과»)
_SPOKEN = re.compile(r"\b(?:commentar(?:y|ies)|interviews?|track[\s-]+by[\s-]+track|spoken(?:\s+word)?|in\s+conversation|liner\s+notes|"
                     r"narrated\s+introduction)\b|(?<![가-힣])(?:해설|인터뷰|코멘터리)", re.I)     # «대담»은 «대담한»(굵은)과 겹쳐 뺀다


def spoken(title: str | None) -> bool:
    """«Commentary»·«Interview»·«Introduction (Spoken)»·«Track by Track»·«해설» 같은 말 트랙인가."""
    return bool(_SPOKEN.search(title or ""))


# 제목 끝의 디스크 표시: «, Disc 2» «- CD 2» «(Disc 2)» «[CD2]» «Disc 1 of 2» «디스크 2»
_DISC = re.compile(r"[\s,.:;\-–—_]*[(\[]?\s*(?<![0-9A-Za-z])(?:disc|disk|cd|디스크)\s*[-_.#]?\s*\d+(?:\s*(?:of|/)\s*\d+)?\s*[)\]]?\s*$",
                   re.I)


@lru_cache(_MEMO)
def real_title(title: str | None) -> str:
    """디스크 표시를 뗀 음반 이름(견주기용, album_norm)."""
    t = (title or "").strip()
    while True:
        u = _DISC.sub("", t).strip()
        if u == t or not u:
            break
        t = u
    return album_norm(t)


def _real_key(title: str | None, who: str | None) -> str | None:
    """같은 음반인가를 보는 열쇠: 디스크 표시를 뗀 제목 + 첫 아티스트. 내 음반·Apple Music·책이 같은 열쇠를 쓴다. 제목이 없으면 None."""
    t = real_title(title)
    if not t:
        return None
    names = split_names(who)
    return "alb:" + t + "|" + (_key(names[0]) if names else "")


# ------------------------------------------------------------ 보인 것·넘긴 것(rec_seen)

def seen_rows() -> dict[str, dict]:
    return {r["item"]: dict(r) for r in db.rows("SELECT item, shown, last_shown, skipped_at, played_at FROM rec_seen")}


def note_shown(items: Iterable[str], now: float, force: bool = False) -> None:
    """보였다. 같은 것을 SHOWN_GAP 안에 거듭 보이면 한 번으로 센다(force: «다른 추천»을 눌렀다 — 간격과 상관없이 센다)."""
    con = db.conn()
    for it in items:
        r = con.execute("SELECT last_shown FROM rec_seen WHERE item = ?", (it,)).fetchone()
        if r is None:
            con.execute("INSERT INTO rec_seen(item, shown, last_shown) VALUES (?, 1, ?)", (it, now))
        elif force or r["last_shown"] is None or now - r["last_shown"] >= SHOWN_GAP:
            con.execute("UPDATE rec_seen SET shown = shown + 1, last_shown = ? WHERE item = ?", (now, it))
    con.commit()


def skip(item: str, now: float | None = None) -> None:
    """«다른 것»: SKIP_DAYS 일 동안 내지 않는다."""
    now = time.time() if now is None else now
    con = db.conn()
    con.execute("INSERT INTO rec_seen(item, shown, skipped_at) VALUES (?, 0, ?) "
                "ON CONFLICT(item) DO UPDATE SET skipped_at = excluded.skipped_at", (item, now))
    con.commit()


_auto_items: dict[int, str] = {}      # 이어 튼 곡 번호 → 그 곡을 고른 추천 항목(autoplay_local, 이번 실행 동안)


def skip_auto(tid: int, now: float | None = None) -> None:
    """이어 튼 추천 곡(내 음반)을 사람이 넘겼다(0.5.15): 그 음반을, 책이 권해서 고른 것이면 그 책 항목도 «다른 것»처럼 한동안 내지 않는다."""
    r = db.row("SELECT album_id FROM tracks WHERE id = ?", (tid,))
    items = {_auto_items.get(tid)} | ({f"lib:{r['album_id']}"} if r and r["album_id"] is not None else set())
    for it in sorted(x for x in items if x):
        skip(it, now)


def _tired_albums(now: float) -> set[int]:
    """최근 SKIP_DAYS 일에 TIRED_SKIPS 번 이상 넘기고(세기 전에 넘긴 것 + 듣다가 넘긴 것) 한 곡도 끝까지 듣지 않은 음반 번호."""
    since = now - SKIP_DAYS * DAY
    return {r["aid"] for r in db.rows(
        "SELECT t.album_id aid FROM (SELECT track_id, 1 sk, 0 fin FROM skips WHERE at >= ? "
        "UNION ALL SELECT track_id, ended = 'skip', ended = 'end' FROM plays WHERE played_at >= ? AND ended IN ('skip', 'end')) x "
        "JOIN tracks t ON t.id = x.track_id WHERE t.album_id IS NOT NULL GROUP BY t.album_id HAVING SUM(sk) >= ? AND SUM(fin) = 0",
        (since, since, TIRED_SKIPS))}


def note_played(item: str, now: float) -> None:
    """75 가 이어 틀어 주었다: 최근에 들은 것으로 친다(Apple Music 요약은 하루 한 번만 새로 읽으므로)."""
    con = db.conn()
    con.execute("INSERT INTO rec_seen(item, shown, last_shown, played_at) VALUES (?, 1, ?, ?) "
                "ON CONFLICT(item) DO UPDATE SET played_at = excluded.played_at", (item, now, now))
    con.commit()


# ------------------------------------------------------------ Apple Music 보관함 요약(rec_am)

def save_am(rows: list[dict], at: float) -> int:
    """요약을 통째로 바꾼다(한 번에). 영상(video)은 넣지 않는다. 넣은 곡 수를 돌려준다."""
    rows = [r for r in rows if r.get("id") and not r.get("video")]
    con = db.conn()
    with con:
        con.execute("DELETE FROM rec_am")
        con.executemany("INSERT OR REPLACE INTO rec_am(id, title, artist, album_artist, album, composer, genre, plays, fav, added, played) "
                        "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                        [(str(r["id"]), r.get("title") or "", r.get("artist") or "", r.get("album_artist") or "", r.get("album") or "",
                          r.get("composer") or "", r.get("genre") or "", int(r.get("plays") or 0), 1 if r.get("fav") else 0,
                          r.get("added"), r.get("played")) for r in rows])
        con.execute("INSERT INTO library_meta(key, value) VALUES ('rec_am_at', ?) "
                    "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (str(at),))
    return len(rows)


def am_rows() -> list[dict]:
    return [dict(r) for r in db.rows("SELECT * FROM rec_am")]


def am_at() -> float | None:
    r = db.row("SELECT value FROM library_meta WHERE key = 'rec_am_at'")
    try:
        return float(r["value"]) if r else None
    except (TypeError, ValueError):
        return None


class Snapshotter:
    """Apple Music 보관함 요약을 뒤에서 읽는다. 하루 한 번(SNAPSHOT_EVERY) 또는 request() 뒤에, may_read() 가 참일 때만.
    read: 요약을 읽는 함수(applemusic.library_snapshot — 시험은 가짜). may_read: 지금 읽어도 되나(Apple Music 연결이 켜져 있고
    75 가 Apple Music 으로 소리를 내는 중이 아니고 앱이 켜져 있다 — 읽는 동안 앱이 다른 질문에 늦게 답해 레이트 맞추기가 밀리지 않게)."""

    def __init__(self, read: Callable[[], list[dict]], may_read: Callable[[], bool], clock: Callable[[], float] = time.time):
        self.read = read
        self.may_read = may_read
        self.clock = clock
        self.lock = threading.Lock()
        self.wanted = False
        self.reading = False
        self.error: str | None = None
        self.tried_at: float | None = None
        self.took: float | None = None
        self.started = clock()
        self._wake = threading.Event()

    def state(self) -> dict:
        at = am_at()
        n = db.row("SELECT COUNT(*) n FROM rec_am")["n"]
        return {"at": at, "count": n, "reading": self.reading, "queued": self.wanted, "error": self.error, "took": self.took}

    def request(self) -> None:
        self.wanted = True
        self._wake.set()

    def due(self) -> bool:
        now = self.clock()
        if self.wanted:
            return True
        if now - self.started < FIRST_DELAY:
            return False
        if self.tried_at is not None and self.error and now - self.tried_at < SNAPSHOT_RETRY:
            return False
        at = am_at()
        return at is None or now - at >= SNAPSHOT_EVERY

    def tick(self) -> bool:
        """할 때가 됐고 읽어도 되면 한 번 읽는다. 읽었으면 True."""
        if not self.due():
            return False
        try:
            ok = self.may_read()
        except Exception:
            ok = False
        if not ok:
            return False
        with self.lock:
            self.reading, self.tried_at = True, self.clock()
            t0 = time.monotonic()
            try:
                rows = self.read()
                save_am(rows, self.clock())
                self.error, self.took = None, round(time.monotonic() - t0, 1)
                log.info("추천: Apple Music 보관함 요약을 읽었습니다(%d곡, %.1f초)", len(rows), self.took)
            except Exception as e:
                self.error = str(e)[:200] or e.__class__.__name__
                log.warning("추천: Apple Music 보관함 요약을 읽지 못했습니다: %s", self.error)
            finally:
                self.reading, self.wanted = False, False
        return True

    def wait(self, seconds: float) -> None:
        self._wake.wait(seconds)
        self._wake.clear()


# ------------------------------------------------------------ 점수

def _feature_score(kind: str, w: float) -> float:
    """특징이 맞을 때 점수. 장르는 넓어서 아무리 많이 들어도 아티스트 하나만 못하게 묶는다."""
    if kind == "genre":
        return 0.15 * min(w, 5.0)
    return {"artist": 1.0, "album_artist": 0.9, "composer": 0.8}.get(kind, 0.5) * w


def _best(matches: list[tuple[float, str, str]]) -> tuple[float, tuple[float, str, str]] | None:
    """[(점수, 종류, 열쇠)] → (합친 점수, 가장 큰 것). 가장 큰 것에 나머지의 일부를 더한다(같은 점수면 열쇠 차례)."""
    if not matches:
        return None
    ms = sorted(matches, key=lambda m: (-m[0], m[1], m[2]))
    return ms[0][0] + 0.2 * sum(m[0] for m in ms[1:4]), ms[0]


def _penalty(item: str, seen: dict[str, dict], now: float) -> float:
    """보인 횟수만큼 깎는다. 막 보인 것(SHOWN_GAP 안)은 그 한 번을 아직 세지 않는다 — 화면을 다시 열어도 목록이 그대로다."""
    s = seen.get(item)
    if not s:
        return 1.0
    n = int(s["shown"] or 0)
    if s.get("last_shown") and now - s["last_shown"] < SHOWN_GAP:
        n -= 1
    return SHOWN_DECAY ** max(0, n)


def _blocked(item: str, seen: dict[str, dict], now: float) -> bool:
    s = seen.get(item)
    if not s:
        return False
    if s.get("skipped_at") and now - s["skipped_at"] < SKIP_DAYS * DAY:
        return True
    return bool(s.get("played_at") and now - s["played_at"] < RECENT_DAYS * DAY)


def _pick(cands: list[dict], n: int, used: set[str]) -> list[dict]:
    """점수 차례로, 한 아티스트 PER_ARTIST 개·한 음반 한 번·한 씨앗 PER_SEED 개까지. used: 먼저 고른 칸에 나온 음반(겹치지 않게, 고른 것을 더한다).
    _alts 가 있는 후보는 [(점수, 씨앗 열쇠, 까닭)] 가운데 아직 차지 않은 씨앗으로 들어간다(앞 씨앗이 차면 다음 씨앗의 까닭으로)."""
    entries = []
    for c in cands:
        alts = c.get("_alts") or [(c["_score"], None, c.get("reason"))]
        for j, (score, seed, reason) in enumerate(alts):
            entries.append((-score, _stable(c["id"]), j, c, seed, reason))
    entries.sort(key=lambda e: e[:3])
    out, per, per_seed, done = [], Counter(), Counter(), set()
    for neg, _, _, c, seed, reason in entries:
        if c["id"] in done:
            continue
        a, alb = c.get("_artist") or "", c.get("_album") or c["id"]
        if alb in used or (a and per[a] >= PER_ARTIST):
            done.add(c["id"])
            continue
        if seed is not None and per_seed[seed] >= PER_SEED:
            continue
        it = {k: v for k, v in c.items() if k != "_alts"} | {"reason": reason, "_score": -neg, "_seed": seed}
        out.append(it)
        done.add(c["id"])
        used.add(alb)
        if a:
            per[a] += 1
        if seed is not None:
            per_seed[seed] += 1
        if len(out) >= n:
            break
    return out


def _with_note(text: str, name: str, role: str, has_note: Callable[[str, str], bool] | None) -> str:
    try:
        return text + " · 내 노트" if has_note and name and has_note(name, role) else text
    except Exception:
        return text


# ------------------------------------------------------------ 1. Apple Music 보관함

def _am_features(r: dict) -> tuple[tuple[str, str, str], ...]:
    """곡 → [(종류, 열쇠, 보일 이름)]. 앨범 아티스트·작곡가가 아티스트와 같은 사람이면 한 번만."""
    return _features(r.get("artist"), r.get("album_artist"), r.get("composer"), r.get("genre"))


@lru_cache(_MEMO)
def _features(artist: str | None, album_artist: str | None, composer: str | None, genre: str | None) -> tuple[tuple[str, str, str], ...]:
    out, seen = [], set()
    for kind, names in (("artist", artist), ("album_artist", album_artist), ("composer", composer)):
        for name in _split_names(names):
            k = _key(name)
            if k and k not in seen:
                seen.add(k)
                out.append((kind, k, name))
    g = (genre or "").strip()
    if g and _key(g) not in _SKIP_NAMES:
        out.append(("genre", "g:" + _key(g), g))
    return tuple(out)


def _am_album(r: dict) -> str:
    """앨범 아티스트가 비면 곡마다 다른 아티스트로 갈리지 않게 제목만으로 본다(«Various Artists»와 같다)."""
    return _real_key(r.get("album"), r.get("album_artist") or "") or f"am:{r.get('id')}"


def am_candidates(rows: list[dict], now: float, seen: dict[str, dict], has_note=None) -> list[dict]:
    recent = now - RECENT_DAYS * DAY
    seeds = [r for r in rows if r.get("fav") or int(r.get("plays") or 0) >= SEED_PLAYS]
    if len(seeds) < SEED_MIN:
        seeds = [r for r in rows if r.get("fav") or int(r.get("plays") or 0) >= 3]
    weight: dict[tuple[str, str], float] = defaultdict(float)
    for r in seeds:
        w = math.log1p(int(r.get("plays") or 0)) + (1.5 if r.get("fav") else 0.0)
        for kind, k, _ in _am_features(r):
            weight[(kind, k)] += w
    if not weight:
        return []
    total_plays: Counter = Counter()          # 까닭에 적을 사실: 그 이름의 곡을 모두 몇 번 들었나, 즐겨찾기 몇 곡인가
    favs: Counter = Counter()
    names: dict[tuple[str, str], Counter] = defaultdict(Counter)
    for r in rows:
        for kind, k, name in _am_features(r):
            total_plays[(kind, k)] += int(r.get("plays") or 0)
            favs[(kind, k)] += 1 if r.get("fav") else 0
            names[(kind, k)][name] += 1
    out = []
    order = {"artist": 0, "album_artist": 1, "composer": 2, "genre": 3}
    for r in rows:
        plays = int(r.get("plays") or 0)
        item = f"am:{r['id']}"
        if plays > LOW_PLAYS or (r.get("played") and r["played"] >= recent) or _blocked(item, seen, now) or spoken(r.get("title")):
            continue
        ms = [(_feature_score(kind, weight[(kind, k)]), kind, k) for kind, k, _ in _am_features(r) if (kind, k) in weight]
        b = _best(ms)
        if not b:
            continue
        score = b[0] * (1.0 - 0.1 * plays)          # 같은 까닭이면 아직 안 들은 곡이 먼저
        # 특징(사람·장르) 하나가 씨앗 하나다: 센 차례로 까닭을 늘어놓고, 앞 것이 칸에서 PER_SEED 개를 채우면 다음 것으로(_pick)
        ranked = sorted(ms, key=lambda m: (-m[0], order.get(m[1], 9), m[2]))[:SEED_ALTS]
        top = ranked[0][0] or 1.0
        pen = _penalty(item, seen, now)
        alts = []
        for fs, kind, k in ranked:
            name = names[(kind, k)].most_common(1)[0][0]
            p, f = total_plays[(kind, k)], favs[(kind, k)]
            lead = {"artist": f"{name} 곡을 {p}번 들음", "album_artist": f"앨범 아티스트 {name}의 곡을 {p}번 들음",
                    "composer": f"작곡 {name}의 곡을 {p}번 들음", "genre": f"장르 {name} 곡을 {p}번 들음"}[kind]
            if f and kind != "genre":
                lead += f" · 즐겨찾기 {f}곡"
            lead += " · 이 곡은 처음" if plays == 0 else f" · 이 곡은 {plays}번"
            text = _with_note(lead, name if kind != "genre" else "", "composer" if kind == "composer" else "artist", has_note)
            alts.append((score * fs / top * pen, "am-seed:" + k, text))
        out.append({"id": item, "kind": "am", "title": r.get("title") or "제목 없음", "artist": r.get("artist") or "",
                    "album": r.get("album") or "", "reason": alts[0][2],
                    "play": {"am_track": str(r["id"])}, "cover": {"am": str(r["id"])},
                    "_score": alts[0][0], "_artist": _key(split_names(r.get("artist"))[0]) if split_names(r.get("artist")) else "",
                    "_album": _am_album(r), "_alts": alts})
    return out


# ------------------------------------------------------------ 내 음반: 공통 재료

class _Lib:
    """내 음반 재료를 한 번에 읽는다(음반마다 재생 횟수·최근 들음·아티스트·작곡가·장르)."""

    def __init__(self, now: float):
        recent = now - RECENT_DAYS * DAY
        self.albums: dict[int, dict] = {}
        for r in db.rows("SELECT a.id, a.title, a.album_artist, a.genre_folder, a.genres, a.catalog, a.year, "
                         "COALESCE(SUM(t.play_count), 0) plays, MAX(t.last_played) last, COUNT(t.id) n "
                         "FROM albums a JOIN tracks t ON t.album_id = a.id GROUP BY a.id"):
            self.albums[r["id"]] = dict(r)
        self.recent: set[int] = {r["album_id"] for r in db.rows(
            "SELECT DISTINCT t.album_id FROM plays p JOIN tracks t ON t.id = p.track_id WHERE p.played_at >= ?", (recent,))
            if r["album_id"] is not None}
        self.recent |= {aid for aid, a in self.albums.items() if a["last"] and a["last"] >= recent}
        self.feats: dict[int, list[tuple[str, str, str]]] = defaultdict(list)
        art: dict[int, dict[str, str]] = defaultdict(dict)
        comp: dict[int, dict[str, str]] = defaultdict(dict)
        first_artist: dict[int, str] = {}
        for r in db.rows("SELECT album_id, artist, composer FROM tracks WHERE album_id IS NOT NULL ORDER BY album_id, disc, track_no, path"):
            first_artist.setdefault(r["album_id"], r["artist"] or "")
            for n in split_names(r["artist"]):
                art[r["album_id"]].setdefault(_key(n), n)
            for n in split_names(r["composer"]):
                comp[r["album_id"]].setdefault(_key(n), n)
        self.leaders: dict[int, set[str]] = {}
        for aid, a in self.albums.items():
            seen = set()
            lead = {_key(n): n for n in split_names(a["album_artist"])}
            self.leaders[aid] = set(lead)
            for k, n in list(lead.items()) + list(art[aid].items()):
                if k not in seen:
                    seen.add(k)
                    self.feats[aid].append(("artist", k, n))
            for k, n in comp[aid].items():
                if k not in seen:
                    seen.add(k)
                    self.feats[aid].append(("composer", k, n))
            genres = [g.strip() for g in (a["genres"] or "").split(";") if g.strip()]
            if a["genre_folder"]:
                genres.append(a["genre_folder"])
            gs = set()
            for g in genres:
                gk = _key(g)
                if gk and gk not in _SKIP_NAMES and gk not in gs:
                    gs.add(gk)
                    self.feats[aid].append(("genre", "g:" + gk, g))
        # 같은 음반(디스크마다 따로 있는 폴더): 재생 횟수·최근 들음을 합쳐 본다
        self.real: dict[int, str] = {aid: _real_key(a["title"], a["album_artist"] or first_artist.get(aid)) or f"lib:{aid}"
                                     for aid, a in self.albums.items()}
        self.real_plays: Counter = Counter()
        for aid, a in self.albums.items():
            self.real_plays[self.real[aid]] += a["plays"]
        self.tired = _tired_albums(now)          # 거듭 넘긴 음반(0.5.15): 뒤로 민다
        self.recent_real = {self.real[aid] for aid in self.recent if aid in self.real}
        self.seeds = sorted((aid for aid, a in self.albums.items() if a["plays"] >= LIB_SEED_PLAYS),
                            key=lambda aid: (-self.albums[aid]["plays"], aid))[:LIB_SEEDS]

    def low(self, aid: int) -> bool:
        """덜 들은 음반: 같은 음반(다른 디스크 폴더)까지 합쳐 LIB_LOW_PLAYS 번 이하이고 최근에 듣지 않았다."""
        k = self.real[aid]
        return self.real_plays[k] <= LIB_LOW_PLAYS and aid not in self.recent and k not in self.recent_real

    def artist_key(self, aid: int) -> str:
        names = split_names(self.albums[aid]["album_artist"])
        return _key(names[0]) if names else ""

    def tail(self, aid: int) -> str:
        n = self.real_plays[self.real[aid]]
        return " · 이 음반은 처음" if n == 0 else f" · 이 음반은 {n}번"

    def item(self, aid: int, kind: str, alts: list[tuple[float, int, str]], seen: dict[str, dict], now: float) -> dict:
        """alts: [(점수, 씨앗 음반 번호, 까닭)] — 센 차례. 첫 것이 기본 까닭, 나머지는 앞 씨앗이 찼을 때 쓴다(_pick)."""
        a = self.albums[aid]
        item = f"lib:{aid}"
        pen = _penalty(item, seen, now) * (TIRED_DECAY if aid in self.tired else 1.0)
        tail = self.tail(aid)
        return {"id": item, "kind": kind, "title": a["title"], "artist": a["album_artist"] or "", "album": a["title"],
                "year": a["year"] or "", "reason": alts[0][2] + tail, "play": {"album": aid}, "cover": {"album": aid},
                "_score": alts[0][0] * pen, "_artist": self.artist_key(aid), "_album": self.real[aid],
                "_alts": [(sc * pen, self.real[sid], text + tail) for sc, sid, text in alts]}


def _seed_text(a: dict) -> str:
    return f"«{a['title']}»({a['plays']}번)"


# ------------------------------------------------------------ 2. 내 음반: 닮은 음반

def lib_candidates(lib: _Lib, now: float, seen: dict[str, dict], has_note=None) -> list[dict]:
    weight: dict[tuple[str, str], float] = defaultdict(float)
    by_feat: dict[tuple[str, str], list[int]] = defaultdict(list)     # 특징 → 그 특징이 있는 씨앗(많이 들은 차례)
    for aid in lib.seeds:
        w = math.log1p(lib.albums[aid]["plays"])
        for kind, k, _ in lib.feats[aid]:
            weight[(kind, k)] += w
            by_feat[(kind, k)].append(aid)
    out = []
    for aid in lib.albums:
        item = f"lib:{aid}"
        if not lib.low(aid) or _blocked(item, seen, now):        # 씨앗(과 그 다른 디스크)은 많이 들어서 여기서 빠진다
            continue
        names = {(kind, k): n for kind, k, n in lib.feats[aid]}
        ms = [(_feature_score(kind, weight[(kind, k)]), kind, k) for kind, k, _ in lib.feats[aid] if (kind, k) in weight]
        b = _best(ms)
        if not b:
            continue
        score = b[0]
        # 씨앗마다 가장 센 까닭(특징 차례가 아티스트 > 작곡가 > 장르라 같은 점수면 앞 것)
        per: dict[int, tuple[float, str, str]] = {}
        for kind, k, _ in lib.feats[aid]:
            for sid in by_feat.get((kind, k), ())[:SEED_ALTS]:
                if lib.real[sid] == lib.real[aid]:
                    continue
                sc = _feature_score(kind, math.log1p(lib.albums[sid]["plays"]))
                if sid not in per or sc > per[sid][0]:
                    per[sid] = (sc, kind, k)
        if not per:
            continue
        ranked = sorted(per.items(), key=lambda x: (-x[1][0], -lib.albums[x[0]]["plays"], x[0]))[:SEED_ALTS]
        top = ranked[0][1][0] or 1.0
        alts = []
        for sid, (sc, kind, k) in ranked:
            name, seed = names[(kind, k)], lib.albums[sid]
            text = {"artist": f"{name} — 많이 들은 {_seed_text(seed)}의 아티스트",
                    "composer": f"작곡 {name} — 많이 들은 {_seed_text(seed)}에도",
                    "genre": f"장르 {name} — 많이 들은 {_seed_text(seed)}와 같은 장르"}[kind]
            if kind != "genre":
                text = _with_note(text, name, "composer" if kind == "composer" else "artist", has_note)
            alts.append((score * sc / top, sid, text))
        out.append(lib.item(aid, "lib", alts, seen, now))
    return out


# ------------------------------------------------------------ 3. 함께한 연주자를 따라

def people_candidates(lib: _Lib, now: float, seen: dict[str, dict], has_note=None) -> list[dict]:
    if not lib.seeds:
        return []
    idx = people.index()
    q = ",".join("?" * len(_SIDE_ROLES))
    rows = db.rows(f"SELECT t.album_id aid, p.name, c.role, '' detail FROM credits c JOIN tracks t ON t.id = c.track_id "
                   f"JOIN people p ON p.id = c.person_id WHERE c.role IN ({q}) AND t.album_id IS NOT NULL "
                   f"UNION ALL SELECT a.id aid, e.name, e.role, e.detail FROM credits_ext e JOIN albums a ON a.key = e.album_key "
                   f"WHERE e.role IN ({q})", (*_SIDE_ROLES, *_SIDE_ROLES))
    on: dict[str, dict[int, tuple[str, str]]] = defaultdict(dict)       # 사람(묶음) → 음반 → (역할, 세부)
    of_album: dict[int, set[str]] = defaultdict(set)                     # 음반 → 사람(묶음)
    shown: dict[str, Counter] = defaultdict(Counter)
    for r in rows:
        k = _key(r["name"])
        if not k or k in _SKIP_NAMES or r["aid"] not in lib.albums:
            continue
        root = idx.root_of(k)
        if root in lib.leaders.get(r["aid"], ()) or k in lib.leaders.get(r["aid"], ()):
            continue                              # 그 음반의 앨범 아티스트 — «닮은 음반» 칸이 다룬다
        on[root].setdefault(r["aid"], (r["role"], r["detail"] or ""))
        of_album[r["aid"]].add(root)
        shown[root][r["name"]] += 1
    best: dict[int, dict[int, tuple[float, str]]] = defaultdict(dict)    # 후보 음반 → 씨앗 → (무게, 사람)
    for sid in lib.seeds:
        sw = math.log1p(lib.albums[sid]["plays"])
        for root in sorted(of_album.get(sid, ())):
            albums = on[root]
            if len(albums) < 2:
                continue
            w = sw / math.log(2 + len(albums))       # 음반이 많은 사람(악단 등)은 덜 친다
            for aid in albums:
                if lib.real[aid] == lib.real[sid] or not lib.low(aid) or _blocked(f"lib:{aid}", seen, now):
                    continue
                cur = best[aid].get(sid)
                if cur is None or w > cur[0] or (w == cur[0] and root < cur[1]):
                    best[aid][sid] = (w, root)
    out = []
    for aid, by_seed in best.items():
        ranked = sorted(by_seed.items(), key=lambda x: (-x[1][0], x[1][1], x[0]))[:SEED_ALTS]
        alts = []
        for sid, (w, root) in ranked:
            role, detail = on[root][sid]
            name = idx.rep(root)[1] if idx.rep(root)[1] else shown[root].most_common(1)[0][0]
            what = detail or people.ROLE_KO.get(role, role)
            alts.append((w, sid, _with_note(f"{name}({what}) — 많이 들은 {_seed_text(lib.albums[sid])}에 참여", name, "artist", has_note)))
        out.append(lib.item(aid, "people", alts, seen, now))
    return out


# ------------------------------------------------------------ 4. 책이 권한 음반

def _book_item_id(e: dict) -> str:
    raw = "|".join((",".join(e.get("cat") or []), album_norm(e.get("album")), _key(e.get("artist"))))
    return "book:" + hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]


def book_candidates(entries: list[dict], lib: _Lib | None, am: list[dict], now: float, seen: dict[str, dict],
                    apple: Callable[[str, str], dict | None] | None = None) -> list[dict]:
    if not entries:
        return []
    recent = now - RECENT_DAYS * DAY
    by_cat: dict[str, list[int]] = defaultdict(list)
    by_title: dict[str, list[int]] = defaultdict(list)
    if lib is not None:
        for aid, a in lib.albums.items():
            for k in catalog_keys(a["catalog"]):
                by_cat[k].append(aid)
            by_title[real_title(a["title"])].append(aid)
    am_title: dict[str, list[dict]] = defaultdict(list)
    for r in am:
        am_title[real_title(r.get("album"))].append(r)
    grouped: dict[str, dict] = {}               # 같은 음반을 여러 책이 권하면 한 줄로(앞 책 + «외 N권»)
    order: list[str] = []
    for e in entries:
        item = _book_item_id(e)
        if _blocked(item, seen, now):
            continue
        g = grouped.get(item)
        if g is None:
            grouped[item] = {"e": e, "books": [e]}
            order.append(item)
        elif all(b["book"] != e["book"] for b in g["books"]):
            g["books"].append(e)
    out = []
    for item in order:
        e, books = grouped[item]["e"], grouped[item]["books"]
        first = books[0]
        pg = page_text(first.get("page") or "")
        why = f"『{first['book']}』" + (f" {pg}" if pg else "")
        if first.get("song"):
            why += f" · «{first['song']}» 추천 녹음"
        else:
            why += " 추천"
        if len(books) > 1:
            why += f" · 외 {len(books) - 1}권"
        artists = book_names(e.get("artist"))
        base = {"id": item, "kind": "book", "title": e.get("album") or e.get("cat_text") or "", "artist": e.get("artist") or "",
                "album": e.get("album") or "", "catalog": e.get("cat_text") or "", "reason": why,
                "_artist": _key(split_names(e.get("artist"))[0]) if split_names(e.get("artist")) else "",
                "_album": (_real_key(e.get("album"), e.get("artist")) if e.get("artist") else None) or item}
        n = len(books)
        # 내 음반: 번호가 같거나, 번호가 없을 때 제목 + 아티스트가 같다
        aids = sorted({a for k in e.get("cat") or [] for a in by_cat.get(k, [])}) if lib is not None else []
        if not aids and lib is not None and artists:
            aids = [a for a in by_title.get(real_title(e.get("album")), [])
                    if names_meet(artists, book_names(lib.albums[a]["album_artist"]))]
        if aids:
            aid = aids[0]
            if aid in lib.recent or lib.real[aid] in lib.recent_real:
                continue
            a = lib.albums[aid]
            out.append(base | {"title": a["title"], "artist": a["album_artist"] or base["artist"], "album": a["title"],
                               "reason": why + " · 내 음반", "play": {"album": aid}, "cover": {"album": aid},
                               "_score": (3.0 + n) * _penalty(item, seen, now), "_album": lib.real[aid]})
            continue
        # Apple Music 보관함: 제목 + 아티스트가 같다(보관함에는 음반 번호가 없다)
        hits = [r for r in am_title.get(real_title(e.get("album")), []) if artists and not spoken(r.get("title"))
                and names_meet(artists, book_names(r.get("album_artist") or r.get("artist")))]
        if hits:
            if any(r.get("played") and r["played"] >= recent for r in hits):
                continue
            first_t = min(hits, key=lambda r: (int(r["id"]) if str(r["id"]).isdigit() else 0, str(r["id"])))
            out.append(base | {"title": first_t.get("album") or base["title"], "reason": why + " · Apple Music 보관함",
                               "play": {"am_track": str(first_t["id"])}, "cover": {"am": str(first_t["id"])},
                               "_score": (2.0 + n) * _penalty(item, seen, now), "_album": _am_album(first_t)})
            continue
        found = None
        if apple and e.get("artist") and e.get("album"):
            try:
                found = apple(e["artist"], e["album"])
            except Exception:
                found = None
        if found and found.get("found") and str(found.get("url") or "").startswith("https://music.apple.com/"):
            out.append(base | {"reason": why + " · 보관함에 없음", "play": {"open": found["url"]}, "cover": None,
                               "_score": (1.0 + n) * _penalty(item, seen, now)})
        else:
            out.append(base | {"reason": why + " · 보관함에 없음", "play": None, "cover": None,
                               "_score": (0.5 + n) * _penalty(item, seen, now)})
    return out


# ------------------------------------------------------------ 모으기

def build(now: float | None = None, am: list[dict] | None = None, books: list[dict] | None = None,
          has_note: Callable[[str, str], bool] | None = None, apple: Callable[[str, str], dict | None] | None = None,
          kinds: tuple[str, ...] = KINDS, per_list: int = PER_LIST, mark: bool = True) -> dict:
    """추천 칸들. am: Apple Music 보관함 요약(없으면 DB 의 rec_am), books: 책이 권한 음반(app/books.py 항목, 없으면 칸을 비운다).
    mark: 보인 것으로 센다(화면에 보일 때만)."""
    now = time.time() if now is None else now
    seen = seen_rows()
    if has_note is not None:                     # 같은 이름을 여러 번 묻지 않게(까닭 후보마다 묻는다)
        ask, memo = has_note, {}

        def has_note(name: str, role: str) -> bool:
            if (name, role) not in memo:
                memo[(name, role)] = ask(name, role)
            return memo[(name, role)]
    if am is None:
        am = am_rows() if {"am", "book"} & set(kinds) else []
    lib = _Lib(now) if {"lib", "people", "book"} & set(kinds) else None
    used: set[str] = set()
    picked: dict[str, dict] = {}
    for kind in _CLAIM:
        if kind not in kinds:
            continue
        if kind == "am":
            cands = am_candidates(am, now, seen, has_note)
        elif kind == "lib":
            cands = lib_candidates(lib, now, seen, has_note)
        elif kind == "people":
            cands = people_candidates(lib, now, seen, has_note)
        elif kind == "book":
            cands = book_candidates(books or [], lib, am, now, seen, apple)
        else:
            continue
        picked[kind] = {"kind": kind, "title": _KIND_TITLE[kind], "sub": _KIND_SUB[kind], "items": _pick(cands, per_list, used)}
    sections = [picked[k] for k in KINDS if k in picked]
    if mark:
        note_shown([it["id"] for s in sections for it in s["items"]], now)
    return {"at": now, "sections": sections}


def public(d: dict) -> dict:
    """화면에 보낼 꼴: 안쪽 칸(_score 따위)을 뺀다."""
    return {**d, "sections": [{**s, "items": [{k: v for k, v in it.items() if not k.startswith("_")} for it in s["items"]]}
                              for s in d["sections"]]}


def bump(d: dict, now: float | None = None) -> None:
    """«다른 추천»: 지금 보인 것을 한 번 더 보인 것으로 센다(간격과 상관없이) — 다음 목록이 바뀐다."""
    now = time.time() if now is None else now
    note_shown([it["id"] for s in d.get("sections") or [] for it in s.get("items") or []], now, force=True)


# ------------------------------------------------------------ 끝나면 이어 듣기

def _album_track(aid: int, avoid: set[int], recent: float) -> int | None:
    """음반에서 이어 틀 곡 하나: 차례대로 처음 나오는, 최근에 듣지 않았고 대기열에 없던 곡."""
    for r in db.rows("SELECT id, last_played FROM tracks WHERE album_id = ? ORDER BY disc, track_no, path", (aid,)):
        if r["id"] in avoid or (r["last_played"] and r["last_played"] >= recent):
            continue
        return r["id"]
    return None


def autoplay_local(done: Iterable[int], now: float | None = None, n: int = AUTO_TRACKS, books: list[dict] | None = None,
                   playable: Callable[[int], bool] | None = None) -> list[int]:
    """내 음반 대기열이 저절로 끝났다: 이어 틀 곡 번호(음반마다 한 곡, 한 아티스트 PER_ARTIST 곡까지). 없으면 [].
    done: 방금 끝난 대기열의 곡(다시 넣지 않는다, 그 음반도 뺀다). playable: 엔진이 틀 수 있는 곡인가(형식·파일)."""
    now = time.time() if now is None else now
    order = [int(i) for i in done]
    done = set(order)
    last = db.row("SELECT album_id FROM tracks WHERE id = ?", (order[-1],)) if order else None
    ids = sorted(done)
    done_albums: set[int] = set()
    for i in range(0, len(ids), 500):
        part = ids[i:i + 500]
        done_albums |= {r["album_id"] for r in db.rows(
            f"SELECT DISTINCT album_id FROM tracks WHERE id IN ({','.join('?' * len(part))})", part)}
    done_albums.discard(None)
    done_real = set()                     # 방금 끝난 음반의 다른 디스크 폴더도 넣지 않는다
    for aid in done_albums:
        r = db.row("SELECT a.title, a.album_artist, (SELECT t.artist FROM tracks t WHERE t.album_id = a.id "
                   "ORDER BY t.disc, t.track_no, t.path LIMIT 1) first_artist FROM albums a WHERE a.id = ?", (aid,))
        if r:
            done_real.add(_real_key(r["title"], r["album_artist"] or r["first_artist"]) or f"lib:{aid}")
    d = build(now, am=[], books=books, kinds=("lib", "people", "book"), per_list=max(n * 4, 20), mark=False)
    items = [it for s in d["sections"] for it in s["items"] if it.get("play") and "album" in it["play"]]
    # 방금 끝난 음반과 크기가 비슷한 음반을 조금 앞에(0.5.15). 소리는 건드리지 않고 고르기만 한다. 어느 쪽이든 재지 않았으면 그대로
    here = last["album_id"] if last else None
    lv = loudness.albums([it["play"]["album"] for it in items] + ([here] if here is not None else []))
    base = (lv.get(here) or {}).get("lufs")
    near = {a for a, v in lv.items() if base is not None and abs(v["lufs"] - base) <= loudness.NEAR_LU}
    items.sort(key=lambda it: (-it["_score"] * (LEVEL_BONUS if it["play"]["album"] in near else 1.0), _stable(it["id"])))
    recent = now - RECENT_DAYS * DAY
    tired = _tired_albums(now)
    out, per, used = [], Counter(), []
    for it in items:
        aid = it["play"]["album"]
        if aid in done_albums or aid in tired or it.get("_album") in done_real or (it["_artist"] and per[it["_artist"]] >= PER_ARTIST):
            continue
        tid = _album_track(aid, done, recent)
        if tid is None or (playable and not playable(tid)):
            continue
        out.append(tid)
        used.append(it["id"])
        _auto_items[tid] = it["id"]
        if it["_artist"]:
            per[it["_artist"]] += 1
        if len(out) >= n:
            break
    for item in used:
        note_played(item, now)
    return out


def autoplay_am(just: str | None, now: float | None = None, books: list[dict] | None = None) -> dict | None:
    """Apple Music 에서 75 가 튼 것이 저절로 끝났다: 이어 틀 보관함 곡 하나({id, title, artist, ...}). 없으면 None.
    방금 끝난 곡은 고르지 않는다. 고른 곡은 최근에 들은 것으로 적는다(요약을 다시 읽기 전에 또 고르지 않게)."""
    now = time.time() if now is None else now
    d = build(now, books=books, kinds=("am", "book"), per_list=20, mark=False)
    items = sorted((it for s in d["sections"] for it in s["items"] if it.get("play") and "am_track" in it["play"]),
                   key=lambda it: (-it["_score"], _stable(it["id"])))
    for it in items:
        if it["play"]["am_track"] == str(just or ""):
            continue
        note_played(it["id"], now)
        note_played(f"am:{it['play']['am_track']}", now)
        return it
    return None


# ------------------------------------------------------------ Apple Music: 저절로 끝났나 보기

END_SLACK = 3.0           # 마지막으로 본 «재생 중»에서 곡 끝까지 남은 시간이 지난 시간 + 이만큼(초) 안이어야 저절로 끝난 것
SEEN_FRESH = 5.0          # 마지막 «재생 중»을 본 지 이만큼(초) 안에 멈춤을 봐야 한다
TOUCH_QUIET = 8.0         # 75 에서 재생 막대·곡을 누른 뒤 이만큼(초)은 멈춤을 «저절로 끝남»으로 보지 않는다
ARM_SETTLE = 1.0          # 틀고 나서 이만큼(초) 안의 답은 맥락으로 삼지 않는다(앱이 아직 옛 곡을 알릴 수 있다)
NOTICE_KEEP = 60.0        # 이어 틀었다는 알림을 화면에 넘기는 시간(초)


class EndWatch:
    """Apple Music: 75 가 Music 앱에서 튼 것이 저절로 끝났는가를 1초마다 본다(tick). 끝났으면 추천 곡 하나를 튼다.

    Music 앱은 곡이나 «75 이어 듣기»가 끝나면 멈춘다(보관함의 곡 하나만 틀면 그 곡이 끝나면 멈춘다 — app/applemusic.py).
    «저절로 끝남»으로 보는 것은 아래가 모두 맞을 때뿐이다:
    - 75 가 틀었다(arm). 그 뒤 앱의 맥락(지금 플레이리스트)이 바뀌면(사람이 Music 앱에서 다른 것을 틀었다) 그만 본다(disarm).
    - 바로 앞(SEEN_FRESH 초 안)에 «재생 중»을 봤고, 그때 곡 끝까지 남은 시간이 그 뒤 흐른 시간 + END_SLACK 초 안이다
      (곡 중간에 멈춘 것이 아니다). 일시정지를 보면 앞의 «재생 중»을 잊는다.
    - 반복(한 곡·전체)이 꺼져 있다. 75 에서 누른 것(touch)이 TOUCH_QUIET 초 안에 없다.
    - 지금 앱의 재생 상태가 «stopped»다(일시정지·앱 꺼짐·못 읽음이면 틀지 않는다).
    pick(방금 끝난 곡 번호) → 추천 항목(없으면 None), start(항목) → 틀었나. 볼륨·셔플·반복은 건드리지 않는다(start 가 한다).

    follow(0.5.16, app/playlists.py 의 Conductor): 재생목록의 토막을 틀면서 arm(토막) 하면, 같은 규칙으로 끝남을 보되 추천보다 먼저
    follow 에 알린다(follow.over). 재생목록이 이어지는 동안은 추천 설정이 꺼져 있어도 지켜본다(base 는 그때의 조건)."""

    def __init__(self, music, enabled: Callable[[], bool], pick: Callable[[str | None], dict | None],
                 start: Callable[[dict], bool], clock: Callable[[], float] = time.monotonic, follow=None,
                 base: Callable[[], bool] = lambda: True):
        self.follow = follow
        self.base = base
        self.owner: object | None = None     # 재생목록이 튼 토막이면 그 토막(app/playlists.py Segment)
        self.music = music
        self.enabled = enabled
        self.pick = pick
        self.start = start
        self.clock = clock
        self.lock = threading.Lock()
        self.armed = False
        self.armed_at = 0.0
        self.ctx: str | None = None          # 75 가 튼 뒤 처음 본 맥락(플레이리스트 번호, 없으면 "")
        self.last: tuple[dict, float] | None = None
        self.touched = -1e9
        self.notice: tuple[float, str] | None = None
        self.started: list[str] = []         # 이어 튼 곡 번호(기록·시험용)

    def arm(self, owner: object | None = None) -> None:
        with self.lock:
            self.armed, self.armed_at, self.ctx, self.last, self.owner = True, self.clock(), None, None, owner
            self.touched = self.clock() if owner is None else -1e9      # 재생목록의 토막은 짧은 곡 하나일 수 있다

    def disarm(self) -> None:
        with self.lock:
            self.armed, self.ctx, self.last, self.owner = False, None, None, None

    def release(self, owner: object) -> None:
        """재생목록의 진행이 끝났다: 그 표만 떼고 지켜보기는 이어 간다 — 이제부터 보통 재생이다(0.5.16)."""
        with self.lock:
            if self.owner is owner:
                self.owner, self.ctx = None, self.ctx or None      # 못 읽은 맥락("")은 다음에 처음 본 것으로 다시 정한다

    def touch(self, seek: float | None = None) -> None:
        """75 에서 재생 막대(재생·일시정지·앞뒤 곡·위치)를 눌렀다. seek: 옮긴 위치(초).
        재생목록이 이어지는 동안은 세지 않는다: 토막의 마지막 곡에서 누른 «다음»은 재생목록이 먼저 맡고(Conductor.next), 일시정지는 앱의
        상태로 안다. 남는 것은 위치를 끝 가까이 옮긴 일뿐인데, 그것은 멈추려는 것이 아니다 — 마지막으로 본 위치만 고친다."""
        if self.follow is not None and self.follow.follows(self.owner):
            last = self.last
            if seek is not None and last is not None:
                self.last = ({**last[0], "position": seek}, self.clock())
            return
        self.touched = self.clock()

    def notice_text(self) -> str | None:
        n = self.notice
        return n[1] if n and self.clock() - n[0] < NOTICE_KEEP else None

    def tick(self) -> str | None:
        """한 바퀴. 추천 곡을 틀었으면 그 곡 번호."""
        if not self.armed:
            return None
        owner = self.owner
        run = self.follow is not None and self.follow.follows(owner)
        if not (self.enabled() or run and self.base()):
            self.last = None
            return None
        now = self.clock()
        info = self.music.now()
        if info is not None:
            if info.get("state") != "playing":
                self.last = None
                return None
            if now - self.armed_at < ARM_SETTLE:
                return None
            if run:
                said = self.follow.see(owner, info)
                if said != "ok":
                    self.disarm()
                    if said == "lost":
                        self.follow.lost(owner)
                    else:
                        self.follow.over(owner)      # 다 끝난 재생목록이면 앱이 튼 것을 그대로 둔다
                    return None
            ctx = str((info.get("playlist") or {}).get("id") or "")
            if self.ctx is None or run and not self.ctx:
                self.ctx = ctx
            elif ctx != self.ctx and not (run and not ctx):      # 재생목록: 잠깐 못 읽은 맥락은 바뀐 것으로 보지 않는다
                log.info("추천 이어 듣기: Music 앱에서 다른 것을 틀어 지켜보기를 멈춤")
                self.disarm()
                if run:
                    self.follow.lost(owner)
                return None
            self.last = (info, now)
            return None
        last, self.last = self.last, None
        if last is None:
            return None
        li, lt = last
        gone = now - lt
        length, pos = li.get("length") or 0.0, li.get("position") or 0.0
        if gone > SEEN_FRESH or not length or length - pos > gone + END_SLACK:
            return None
        if li.get("repeat") in ("one", "all") or now - self.touched < TOUCH_QUIET:
            return None
        st = self.music.player_state()
        if st != "stopped":
            if st == "off":
                self.disarm()
                if run:
                    self.follow.lost(owner)
            return None
        if run:
            self.disarm()                    # 다음 토막이 다른 스레드에서 다시 arm 한다 — 그보다 먼저 푼다
            if self.follow.over(owner) or not self.enabled():
                return None
        it = self.pick(li.get("id"))
        if not it:
            log.info("추천 이어 듣기: Apple Music 이 끝났지만 이어 틀 보관함 곡이 없습니다")
            self.disarm()
            return None
        if not self.start(it):
            self.disarm()
            return None
        tid = it["play"]["am_track"]
        self.started.append(tid)
        self.arm()
        what = f"«{it.get('title') or ''}»" + (f" — {it['artist']}" if it.get("artist") else "")
        self.notice = (self.clock(), f"Apple Music 이 끝나 추천 곡을 이어 틉니다: {what}")
        log.info("추천 이어 듣기: Apple Music 이 저절로 끝나 보관함 곡 %s 를 틂 (%s)", tid, it.get("reason") or "")
        return tid
