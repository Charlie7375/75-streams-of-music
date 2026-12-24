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
    played_at REAL NOT NULL,
    listened  REAL,                       -- 실제로 들은 초(재생 중에 쌓은 것 — 건너뛴 구간은 세지 않는다, 75 0.5.15). NULL = 모름(예전 줄·아직 듣는 중)
    length    REAL,                       -- 그 곡의 길이(초)
    ended     TEXT,                       -- 'end' 끝까지 · 'skip' 사람이 다른 곡으로 넘김 · 'stop' 멈춤·대기열을 바꿈·서버를 끔 · NULL 모름
    auto      INTEGER                     -- 1 = «끝나면 추천 곡 이어 듣기»가 더한 곡, 0 = 사람이 고른 곡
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

-- 추천(75 0.5.14, app/recommend.py). 다시 훑어도 지우지 않는다. 예전 판의 데이터베이스는 켤 때 이 표들만 새로 생긴다.
-- rec_am: Apple Music 보관함 곡의 요약(뒤 스레드가 하루 한 번 읽는다). id 는 Music 의 database ID. added·played 는 유닉스 초.
CREATE TABLE IF NOT EXISTS rec_am (
    id           TEXT PRIMARY KEY,
    title        TEXT,
    artist       TEXT,
    album_artist TEXT,
    album        TEXT,
    composer     TEXT,
    genre        TEXT,
    plays        INTEGER,
    fav          INTEGER,
    added        REAL,
    played       REAL
);
-- rec_seen: 추천에 보인 것·«다른 것»을 누른 것·75 가 이어 틀어 준 것. item = 'am:<곡 번호>'·'lib:<앨범 번호>'·'book:<열쇠>'.
CREATE TABLE IF NOT EXISTS rec_seen (
    item       TEXT PRIMARY KEY,
    shown      INTEGER NOT NULL DEFAULT 0,
    last_shown REAL,
    skipped_at REAL,
    played_at  REAL
);

-- 넘긴 곡(75 0.5.15, app/player.py): «들었다»로 세기 전에(player.COUNT_AFTER) 사람이 다른 곡으로 넘긴 것. plays 에는 넣지 않는다 —
-- plays 의 줄은 앞으로도 «들은 곡»만이다. 소리가 난 적 없는 곡(대기열에서 건너뛴 곡)은 넣지 않는다.
CREATE TABLE IF NOT EXISTS skips (
    id        INTEGER PRIMARY KEY,
    track_id  INTEGER REFERENCES tracks(id) ON DELETE CASCADE,
    at        REAL NOT NULL,
    listened  REAL,
    length    REAL,
    auto      INTEGER
);
CREATE INDEX IF NOT EXISTS skips_time ON skips(at);

-- 음량 재기(75 0.5.15, app/loudness.py): ffmpeg 로 잰 라우드니스·트루 피크·DR. 태그의 DR(tracks.dr)과는 따로 둔다.
-- 열쇠가 경로라 다시 훑어도 남는다. mtime·size 가 tracks 와 다르면 낡은 값(다시 잰다).
CREATE TABLE IF NOT EXISTS loudness (
    path      TEXT PRIMARY KEY,
    mtime     REAL,
    size      INTEGER,
    lufs      REAL,                       -- 통합 라우드니스(LUFS)
    peak_dbtp REAL,                       -- 트루 피크(dBTP)
    lra       REAL,                       -- 라우드니스 폭(LU)
    dr        REAL,                       -- ffmpeg drmeter 의 Overall DR
    at        REAL,
    error     TEXT                        -- 못 쟀으면 까닭. «소리 없음»은 실패가 아니다(loudness.SILENT)
);

-- 나만의 재생목록(75 0.5.16, app/playlists.py): 내 음반의 곡(kind 'local')과 Apple Music 보관함의 곡('am')을 한 목록에 섞는다.
-- 내 음반의 곡은 경로로 적는다 — tracks.id 는 다시 훑으면 바뀔 수 있어, 보이거나 틀 때 경로로 지금 번호를 찾는다.
-- Apple Music 의 곡은 Music 의 database ID 로 적고, 번호가 달라졌으면 제목·아티스트·앨범으로 다시 찾는다. 같은 곡이 두 번 들어가도 된다.
CREATE TABLE IF NOT EXISTS playlists (
    id      INTEGER PRIMARY KEY,
    name    TEXT NOT NULL,
    created REAL,
    updated REAL
);
CREATE TABLE IF NOT EXISTS playlist_items (
    id           INTEGER PRIMARY KEY,
    playlist_id  INTEGER NOT NULL,
    pos          INTEGER NOT NULL,
    kind         TEXT NOT NULL,           -- 'local' | 'am'
    path         TEXT,                    -- local: 음원 파일 경로(tracks.path)
    am_id        TEXT,                    -- am: Music 의 database ID
    title        TEXT,
    artist       TEXT,
    album        TEXT,
    album_artist TEXT,
    duration     REAL,
    added        REAL
);
CREATE INDEX IF NOT EXISTS playlist_items_pos ON playlist_items(playlist_id, pos);
"""

_db_path: Path | None = None
_cons: dict[int, sqlite3.Connection] = {}   # 스레드 번호 → 연결
_cons_lock = threading.Lock()


# 예전 판의 표에 나중에 더한 칸: (표, 칸, 꼴). CREATE TABLE IF NOT EXISTS 는 이미 있는 표를 고치지 않으므로 켤 때 여기서 더한다.
# 더하기만 한다 — 옛 줄의 그 칸은 NULL(모름)로 남고, 다른 칸·줄은 건드리지 않는다.
ADDED_COLUMNS = (
    ("tracks", "first_seen", "REAL"),      # 0.5.1: 곡을 처음 본 때(앨범 «추가됨» 규칙, app/scanner.py _rebuild_albums)
    ("plays", "listened", "REAL"),         # 0.5.15: 얼마나 들었고 어떻게 끝났나(app/player.py). 옛 줄은 NULL(모름)
    ("plays", "length", "REAL"),
    ("plays", "ended", "TEXT"),
    ("plays", "auto", "INTEGER"),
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
