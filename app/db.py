"""SQLite 라이브러리 데이터베이스."""
from __future__ import annotations

import sqlite3
import threading
from pathlib import Path

SCHEMA = """
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS albums (
    id            INTEGER PRIMARY KEY,
    key           TEXT UNIQUE NOT NULL,   -- 장르/아티스트/앨범폴더(디스크 표시 뺀 것)
    title         TEXT NOT NULL,
    album_artist  TEXT NOT NULL,
    genre_folder  TEXT,
    artist_folder TEXT,
    year          TEXT,
    label         TEXT,
    catalog       TEXT,
    genres        TEXT,                   -- 태그 장르·스타일, 세미콜론으로 구분
    cover         TEXT,                   -- 그림 파일 경로 또는 'embedded:<트랙 경로>'
    added_at      REAL,
    track_count   INTEGER,
    disc_count    INTEGER,
    duration      REAL,
    format        TEXT,
    dr            TEXT
);

CREATE TABLE IF NOT EXISTS tracks (
    id          INTEGER PRIMARY KEY,
    path        TEXT UNIQUE NOT NULL,
    mtime       REAL,
    size        INTEGER,
    album_id    INTEGER REFERENCES albums(id) ON DELETE SET NULL,
    album_key   TEXT,
    disc        INTEGER,
    track_no    INTEGER,
    title       TEXT,
    artist      TEXT,
    album_artist TEXT,
    album_title TEXT,
    composer    TEXT,
    year        TEXT,
    label       TEXT,
    catalog     TEXT,
    genres      TEXT,
    duration    REAL,
    codec       TEXT,
    sample_rate INTEGER,
    bit_depth   INTEGER,
    channels    INTEGER,
    dr          TEXT,
    has_picture INTEGER DEFAULT 0,
    play_count  INTEGER DEFAULT 0,
    last_played REAL,
    first_seen  REAL                      -- 이 경로의 곡을 처음 목록에 넣은 훑기의 시각(75 0.5.1). 다시 훑어도 바꾸지 않는다. NULL = 0.5.0 까지 넣은 곡(모름)
);
CREATE INDEX IF NOT EXISTS tracks_album ON tracks(album_id);

CREATE TABLE IF NOT EXISTS people (
    id   INTEGER PRIMARY KEY,
    name TEXT UNIQUE NOT NULL
);

-- 누가 어떤 곡에 어떤 역할로 참여했나: albumartist, artist, composer, conductor, ensemble, soloist, performer
CREATE TABLE IF NOT EXISTS credits (
    track_id  INTEGER REFERENCES tracks(id) ON DELETE CASCADE,
    person_id INTEGER REFERENCES people(id) ON DELETE CASCADE,
    role      TEXT NOT NULL,
    PRIMARY KEY (track_id, person_id, role)
);
CREATE INDEX IF NOT EXISTS credits_person ON credits(person_id);

CREATE TABLE IF NOT EXISTS plays (
    id        INTEGER PRIMARY KEY,
    track_id  INTEGER REFERENCES tracks(id) ON DELETE CASCADE,
    played_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS plays_time ON plays(played_at);

-- 라이브러리 자체에 대한 짧은 기록(설정 3단계). layout = 이 목록을 만든 폴더 구조(app/scanner.py LAYOUTS).
-- 없으면 예전 판이 만든 목록이다(장르/아티스트/앨범).
-- albums_built_at = 앨범 목록을 마지막으로 다 만든 훑기의 시각(0.5.1, scanner._rebuild_albums). 없으면 0.5.0 까지의 목록이다.
-- id3_chunk_tags_read_2 = WAV·AIFF·DSD 태그를 읽는 판(0.5.3)으로 훑기를 다 마친 시각(scanner._scan). 없으면 다음 훑기가 WAV·AIFF·DSD 곡을 한 번 다시 읽는다.
--   (0.5.2 가 적은 id3_chunk_tags_read 는 WAV·AIFF 만 다시 읽은 표시다. 0.5.3 부터는 보지 않는다.)
CREATE TABLE IF NOT EXISTS library_meta (
    key   TEXT PRIMARY KEY,
    value TEXT
);

-- 사람 묶음·참여 정보(75 0.5.0, app/people.py). 다시 훑어도(scanner) 지우지 않는다 — 열쇠가 다시 훑어도 같은 값이다:
-- person_key 는 이름의 열쇠(people.pkey), album_key 는 albums.key, track_key 는 tracks.path(음반 단위면 '').
-- 예전 판(0.4.0 까지)의 데이터베이스는 켤 때 이 표들만 새로 생긴다(CREATE ... IF NOT EXISTS). 다른 표는 건드리지 않는다.
CREATE TABLE IF NOT EXISTS people_ext (
    person_key   TEXT PRIMARY KEY,
    mbid         TEXT,
    discogs_id   TEXT,
    apple_id     TEXT,
    wikidata     TEXT,
    sort_name    TEXT,
    updated_at   REAL
);
-- 다른 표기 → 한 사람. manual=1 은 사람이 손으로 정한 것(자동 묶기가 덮지 않는다). alias_key = person_key 인 manual 줄은 «묶지 않음».
CREATE TABLE IF NOT EXISTS people_alias (
    alias_key    TEXT PRIMARY KEY,
    person_key   TEXT NOT NULL,
    alias        TEXT NOT NULL DEFAULT '',
    source       TEXT NOT NULL DEFAULT '',
    manual       INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS people_alias_person ON people_alias(person_key);
-- 태그 밖에서 온 참여(Discogs·MusicBrainz). origin = 그 자료를 받은 곡 이야기 열쇠(같은 곡을 다시 채우면 그 줄들을 바꾼다).
CREATE TABLE IF NOT EXISTS credits_ext (
    id           INTEGER PRIMARY KEY,
    album_key    TEXT NOT NULL,
    track_key    TEXT NOT NULL DEFAULT '',
    person_key   TEXT NOT NULL,
    name         TEXT NOT NULL,
    role         TEXT NOT NULL,
    detail       TEXT NOT NULL DEFAULT '',
    source       TEXT NOT NULL,
    ext_id       TEXT NOT NULL DEFAULT '',
    origin       TEXT NOT NULL DEFAULT '',
    at           REAL,
    UNIQUE(origin, album_key, track_key, person_key, role, detail, source)
);
CREATE INDEX IF NOT EXISTS credits_ext_person ON credits_ext(person_key);
CREATE INDEX IF NOT EXISTS credits_ext_album ON credits_ext(album_key);
"""

_db_path: Path | None = None
_cons: dict[int, sqlite3.Connection] = {}   # 스레드 번호 → 연결
_cons_lock = threading.Lock()


# 예전 판의 표에 나중에 더한 칸: (표, 칸, 꼴). CREATE TABLE IF NOT EXISTS 는 이미 있는 표를 고치지 않으므로 켤 때 여기서 더한다.
# 더하기만 한다 — 옛 줄의 그 칸은 NULL(모름)로 남고, 다른 칸·줄은 건드리지 않는다.
ADDED_COLUMNS = (
    ("tracks", "first_seen", "REAL"),      # 0.5.1: 곡을 처음 본 때(앨범 «추가됨» 규칙, app/scanner.py _rebuild_albums)
)


def _add_columns(con: sqlite3.Connection) -> None:
    for table, col, decl in ADDED_COLUMNS:
        have = {r[1] for r in con.execute(f"PRAGMA table_info({table})")}
        if col not in have:
            con.execute(f"ALTER TABLE {table} ADD COLUMN {col} {decl}")
    con.commit()


def init(path: Path) -> None:
    global _db_path
    _db_path = path
    con = sqlite3.connect(path)
    con.executescript(SCHEMA)
    _add_columns(con)
    con.close()


def conn() -> sqlite3.Connection:
    """스레드마다 연결 하나.

    웹 요청을 처리하는 스레드는 쉬면 사라지고 새로 생긴다. 사라진 스레드의 연결은
    저절로 닫히지 않아 쌓이다가 열 수 있는 파일 수(launchd 기본 256)를 넘긴다
    (2026-12-07 서버 먹통). 그래서 새 연결을 만들 때마다 끝난 스레드의 연결을 닫는다.
    """
    tid = threading.get_ident()
    c = _cons.get(tid)
    if c is None:
        assert _db_path is not None, "db.init() 먼저"
        c = sqlite3.connect(_db_path, timeout=30, check_same_thread=False)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys = ON")
        with _cons_lock:
            alive = {t.ident for t in threading.enumerate()}
            for dead in [k for k in _cons if k not in alive]:
                _cons.pop(dead).close()
            _cons[tid] = c
    return c


def open_connections() -> int:
    return len(_cons)


def rows(sql: str, args: tuple | list = ()) -> list[dict]:
    return [dict(r) for r in conn().execute(sql, args).fetchall()]


def row(sql: str, args: tuple | list = ()) -> dict | None:
    r = conn().execute(sql, args).fetchone()
    return dict(r) if r else None
