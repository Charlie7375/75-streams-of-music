"""음원 폴더를 읽어 라이브러리 데이터베이스를 만든다.

폴더 구조는 설정 › 저장장치 «폴더 구조»(library_layout, 설정 3단계)로 고른다:
- genre_artist_album  <장르>/<아티스트>/<앨범>. 예전부터 쓰던 구조이고 기본값이다. 이 구조의 결과는 설정 3단계 전과
                      한 글자도 다르지 않아야 한다(ECM·NEW ECM 장르 폴더의 레이블 규칙도 이 구조에서만 쓴다).
- artist_album        <아티스트>/<앨범>. 장르는 파일 태그에서 읽는다.
- tags                폴더 깊이와 상관없이 태그로. 한 폴더에서 앨범 태그가 같은 곡이 한 앨범이다. 태그가 없으면 폴더 이름.
어느 구조든 앨범이 디스크별 폴더(«…, Disc 2», «[disc 1]»)로 나뉘어 있으면 한 앨범으로 묶는다
(새 두 구조는 «CD1»·«Disc 2» 처럼 이름 전체가 디스크인 하위 폴더도 묶는다).
곡은 파일 경로로 알아본다(tracks.path). 구조를 바꿔 다시 읽어도 경로가 같은 곡은 번호·들은 기록이 그대로다.
한글 파일명은 macOS 에서 NFD 이므로 화면·비교용 글자는 모두 NFC 로 바꾼다. 파일을 열 때는 디스크에 적힌 원래 경로를 그대로 쓴다.
"""
from __future__ import annotations

import json
import os
import re
import statistics
import threading
import time
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

import mutagen
from mutagen._vorbis import VComment
from mutagen.aiff import AIFF
from mutagen.dsdiff import DSDIFF
from mutagen.dsf import DSF
from mutagen.id3 import ID3
from mutagen.wave import WAVE

from . import db

AUDIO_EXT = {".flac", ".dsf", ".dff", ".m4a", ".ape", ".wav", ".aif", ".aiff", ".mp3", ".ogg", ".wv"}
IMAGE_EXT = {".jpg", ".jpeg", ".png"}
COVER_NAMES = ("cover", "folder", "front", "albumart", "album")

DISC_RE = re.compile(r"[\s,_\-]*[\(\[]?\s*(?:disc|disk|cd)\s*0*(\d+)\s*[\)\]]?\s*$", re.I)
CATALOG_RE = re.compile(r"\[\s*(ECM(?:\s+New\s+Series)?\s*\d{3,4}(?:/\d+)?)\s*\]", re.I)
FOLDER_NOISE_RE = re.compile(r"\s*\[(?:APE|FLAC|WAV|DSD\d*|24bit[^\]]*|Hi-?Res[^\]]*)\]\s*", re.I)
SPLIT_RE = re.compile(r"\s*(?:;|\x00| / )\s*")
SKIP_NAMES = {"various artists", "various", "unknown", "unknown artist", "[unknown]", ""}

DEFAULT_LAYOUT = "genre_artist_album"
LAYOUTS = (DEFAULT_LAYOUT, "artist_album", "tags")
NO_GENRE = "장르 없음"          # 새 두 구조에서 태그에 장르가 없는 앨범의 «장르 폴더»(장르 화면에서 이 이름으로 묶인다)
DISC_DIR_RE = re.compile(r"(?:cd|disc|disk)\s*0*(\d+)", re.I)          # 이름 전체가 디스크인 폴더(«CD1», «Disc 2»)
GENERIC_CAT_RE = re.compile(r"^\s*\[([^\]]{2,30})\]")                  # 폴더 이름 맨 앞의 [음반 번호]


def nfc(s: str | None) -> str:
    return unicodedata.normalize("NFC", s or "").strip()


# ---------------------------------------------------------------- 태그 읽기

def _text(v) -> list[str]:
    if v is None:
        return []
    if isinstance(v, (list, tuple)):
        out: list[str] = []
        for x in v:
            out.extend(_text(x))
        return out
    if isinstance(v, bytes):
        v = v.decode("utf-8", "replace")
    s = str(v)
    return [nfc(p) for p in s.split("\x00") if nfc(p)]


ID3_MAP = {
    "TIT2": "title", "TPE1": "artist", "TPE2": "albumartist", "TALB": "album", "TRCK": "tracknumber",
    "TPOS": "discnumber", "TDRC": "date", "TYER": "date", "TCON": "genre", "TCOM": "composer",
    "TPE3": "conductor", "TPUB": "label",
}
MP4_MAP = {
    "\xa9nam": "title", "\xa9ART": "artist", "aART": "albumartist", "\xa9alb": "album", "\xa9day": "date",
    "\xa9gen": "genre", "\xa9wrt": "composer",
}

# ID3 태그를 파일 안의 한 덩어리(chunk)로 담는 형식. mutagen 은 이 태그를 ID3 의 하위 클래스로 돌려준다
# (WAV _WaveID3 · AIFF _IFFID3 · DSF _DSFID3 · DFF _DSDIFFID3). 예전에는 태그 종류를 클래스 이름(«ID3»)으로 갈라
# 이 형식들의 태그(제목·아티스트·앨범·그림 …)를 말없이 버렸다. 이름이 아니라 ID3 의 하위 클래스인지로 본다.
# WAV·AIFF 는 0.5.2, DSF·DFF 는 0.5.3 에 더했다.
ID3_CHUNK_FORMATS = (WAVE, AIFF, DSF, DSDIFF)
# 예전 판이 넣은 이 형식의 곡을 다음 훑기에서 한 번 다시 읽었다는 표시(library_meta 열쇠). _scan 이 훑기를 다 마친 뒤 적는다.
# 0.5.2 의 «id3_chunk_tags_read»(WAV·AIFF 만)는 더 보지 않는다 — 그 표시가 있는 DB 에서도 DSD 를 포함해 모두 한 번 더 읽게 열쇠를 바꿨다(0.5.3).
REREAD_ID3_CHUNK_KEY = "id3_chunk_tags_read_2"
REREAD_ID3_CHUNK_CODECS = ("WAV", "AIFF", "DSD")


def _is_id3(m, tags) -> bool:
    """MP3 의 ID3(예전 그대로 클래스 이름으로), 그리고 WAV·AIFF·DSF·DFF 안의 ID3(ID3 의 하위 클래스)."""
    return type(tags).__name__ == "ID3" or (isinstance(tags, ID3) and isinstance(m, ID3_CHUNK_FORMATS))


def read_tags(path: str, why: list | None = None) -> dict | None:
    """파일 하나의 태그와 음원 정보를 공통 형태로 돌려준다. 못 읽으면 None(why 를 주면 그 까닭을 덧붙인다)."""
    try:
        m = mutagen.File(path)
    except Exception as e:
        if why is not None:
            why.append(f"파일을 읽다가 오류가 났습니다({type(e).__name__})")
        return None
    if m is None:
        if why is not None:
            why.append("음원 형식을 알아보지 못했습니다(깨졌거나 다른 종류의 파일)")
        return None
    t: dict[str, list[str]] = defaultdict(list)
    has_picture = False
    tags = m.tags
    kind = type(m).__name__
    if tags is not None:
        tname = type(tags).__name__
        if isinstance(tags, VComment):
            for k, v in tags.items():
                t[k.lower()].extend(_text(v))
        elif _is_id3(m, tags):
            for frame in tags.values():
                fid = frame.FrameID
                if fid == "APIC":
                    has_picture = True
                elif fid == "TXXX":
                    t[frame.desc.lower()].extend(_text(frame.text))
                elif fid == "TMCL":
                    for role, name in getattr(frame, "people", []):
                        t["performer"].append(nfc(f"{name} ({role})"))
                elif fid in ID3_MAP:
                    vals = getattr(frame, "text", [])
                    t[ID3_MAP[fid]].extend(_text([str(x) for x in vals]))
        elif tname == "MP4Tags":
            for k, v in tags.items():
                if k == "covr":
                    has_picture = True
                elif k == "trkn" and v:
                    t["tracknumber"].append(str(v[0][0]))
                elif k == "disk" and v:
                    t["discnumber"].append(str(v[0][0]))
                elif k in MP4_MAP:
                    t[MP4_MAP[k]].extend(_text(v))
                elif k.startswith("----:"):
                    t[k.split(":", 2)[-1].lower()].extend(_text([bytes(x) for x in v]))
        elif tname == "APEv2":
            for k, v in tags.items():
                kl = k.lower()
                if kl.startswith("cover art"):
                    has_picture = True
                    continue
                try:
                    t[kl].extend(_text(str(v)))
                except Exception:
                    pass
            if "album artist" in t and "albumartist" not in t:
                t["albumartist"] = t["album artist"]
            if "track" in t:
                t["tracknumber"] = t["track"]
            if "year" in t:
                t["date"] = t["year"]
            if "disc" in t:
                t["discnumber"] = t["disc"]
    if getattr(m, "pictures", None):
        has_picture = True

    info = m.info
    ext = os.path.splitext(path)[1].lower()
    codec = {".flac": "FLAC", ".dsf": "DSD", ".dff": "DSD", ".ape": "APE", ".wav": "WAV", ".aif": "AIFF",
             ".aiff": "AIFF", ".mp3": "MP3", ".ogg": "OGG", ".wv": "WavPack"}.get(ext, ext[1:].upper())
    if ext == ".m4a":
        codec = "ALAC" if "alac" in str(getattr(info, "codec", "")).lower() else "AAC"

    def first(*keys: str) -> str:
        for k in keys:
            for v in t.get(k, []):
                if v:
                    return v
        return ""

    def many(*keys: str) -> list[str]:
        out: list[str] = []
        for k in keys:
            for v in t.get(k, []):
                out.extend(p for p in SPLIT_RE.split(v) if p.strip())
        seen, res = set(), []
        for p in (nfc(x) for x in out):
            if p and p.lower() not in seen:
                seen.add(p.lower())
                res.append(p)
        return res

    def num(s: str) -> int | None:
        m_ = re.match(r"\s*(\d+)", s or "")
        return int(m_.group(1)) if m_ else None

    genres = many("genre", "style")
    return {
        "title": first("title"),
        "artists": many("artist"),
        "albumartist": first("albumartist", "album artist"),
        "album": first("album"),
        "tracknumber": num(first("tracknumber")),
        "discnumber": num(first("discnumber")),
        "year": (re.search(r"\d{4}", first("date", "originaldate", "year")) or [None])[0] if first("date", "originaldate", "year") else None,
        "genres": genres,
        "composers": many("composer"),
        "conductors": many("conductor"),
        "ensembles": many("ensemble", "orchestra"),
        "soloists": many("soloists", "soloist"),
        "performers": [re.sub(r"\s*\([^)]*\)\s*$", "", p) for p in many("performer")],
        "label": first("label", "organization", "publisher"),
        "catalog": first("catalognumber", "catalog #", "catalog", "labelno"),
        "dr": first("dynamic range (dr)", "dynamic range", "album dynamic range"),
        "album_dr": first("album dynamic range"),
        "duration": float(getattr(info, "length", 0) or 0),
        "codec": codec,
        "sample_rate": int(getattr(info, "sample_rate", 0) or 0),
        "bit_depth": int(getattr(info, "bits_per_sample", 0) or 0),
        "channels": int(getattr(info, "channels", 0) or 0),
        "has_picture": has_picture,
        "kind": kind,
    }


def format_label(codec: str, sample_rate: int, bit_depth: int) -> str:
    if codec == "DSD" or bit_depth == 1:
        mult = round(sample_rate / 44100) if sample_rate else 0
        return f"DSD{mult}" if mult else "DSD"
    if not sample_rate:
        return codec
    khz = f"{sample_rate / 1000:g}"
    return f"{codec} {khz}kHz {bit_depth}bit" if bit_depth else f"{codec} {khz}kHz"


def quality_score(codec: str, sample_rate: int, bit_depth: int) -> float:
    if codec == "DSD":
        return 1e9 + sample_rate
    return sample_rate * max(bit_depth, 1) * (0.5 if codec in ("AAC", "MP3", "OGG") else 1)


# ---------------------------------------------------------------- 앨범 묶기

def album_key(rel_dir: str) -> tuple[str, int | None]:
    """«장르/아티스트/앨범, Disc 2» → («장르/아티스트/앨범», 2)."""
    rel_dir = nfc(rel_dir)
    head, _, leaf = rel_dir.rpartition("/")
    m = DISC_RE.search(leaf)
    disc = None
    if m and m.start() > 0:
        disc = int(m.group(1))
        # 디스크마다 ECM 번호가 다르게 붙은 세트(«[ECM 1940] …, Disc 1», «[ECM 1941] …, Disc 2»)를 한 앨범으로 묶는다.
        leaf = CATALOG_RE.sub("", leaf[: m.start()]).strip()
    return (f"{head}/{leaf}" if head else leaf), disc


def layout_key(rel_dir: str, layout: str) -> tuple[str, int | None]:
    """곡이 든 폴더(음원 폴더 기준) → (앨범 열쇠, 폴더 이름의 디스크 번호).
    기본 구조는 album_key 그대로(예전과 같다). 새 두 구조는 «앨범/CD2» 같은 디스크 하위 폴더도 앨범 폴더로 묶는다."""
    if layout == DEFAULT_LAYOUT:
        return album_key(rel_dir)
    n = nfc(rel_dir)
    head, _, leaf = n.rpartition("/")
    m = DISC_DIR_RE.fullmatch(leaf.strip())
    if head and m:
        return album_key(head)[0], int(m.group(1))
    return album_key(n)


def generic_catalog(folder: str) -> str:
    """새 두 구조에서 폴더 이름으로 음반 번호를 찾는다: [ECM 1234] 꼴, 또는 맨 앞 [ … ] 안에 숫자가 있고
    연도(«[2019]»)나 형식 표시(«[FLAC]»·«[24bit…]»)가 아닌 것. 없으면 빈칸."""
    name = nfc(folder)
    m = CATALOG_RE.search(name)
    if m:
        return re.sub(r"\s+", " ", m.group(1))
    g = GENERIC_CAT_RE.match(name)
    if g:
        c = g.group(1).strip()
        if any(ch.isdigit() for ch in c) and not re.fullmatch(r"\d{4}", c) and not FOLDER_NOISE_RE.fullmatch(f"[{c}]"):
            return c
    return ""


def strip_disc(s: str) -> str:
    """«앨범 (Disc 1)» → «앨범». 제목 전체가 «CD 1» 같은 것이면 그대로 둔다."""
    m = DISC_RE.search(s)
    return s[: m.start()] if m and m.start() > 0 else s


def clean_folder_title(leaf: str) -> str:
    s = CATALOG_RE.sub("", leaf)
    s = FOLDER_NOISE_RE.sub(" ", s)
    s = re.sub(r"\s+\(\d{4}\)\s*$", "", s)
    return nfc(re.sub(r"\s{2,}", " ", s))


def find_cover(dirs: list[str]) -> str | None:
    cands: list[tuple[int, str]] = []
    for d in dirs:
        try:
            names = os.listdir(d)
        except OSError:
            continue
        for n in names:
            if n.startswith("."):
                continue
            stem, ext = os.path.splitext(n)
            if ext.lower() not in IMAGE_EXT:
                continue
            sl = nfc(stem).lower()
            rank = next((i for i, c in enumerate(COVER_NAMES) if sl == c or sl.startswith(c)), 50)
            cands.append((rank, os.path.join(d, n)))
    if not cands:
        return None
    cands.sort()
    return cands[0][1]


# ---------------------------------------------------------------- 스캔

class ScanState:
    def __init__(self) -> None:
        self.running = False
        self.done = 0
        self.total = 0
        self.changed = 0
        self.removed = 0
        self.started_at: float | None = None
        self.finished_at: float | None = None
        self.error: str | None = None
        # 마지막 훑기에서 읽지 못한 파일·폴더(설정 2단계). [{path(음원 폴더 기준, NFC), reason}]. 메모리에만 둔다.
        # 못 읽은 파일은 목록(데이터베이스)에 들어가지 않아서, 바뀐 파일만 읽는 훑기에서도 매번 다시 시도하고 다시 적힌다.
        self.skipped: list[dict] = []
        self.skipped_total = 0
        self.lock = threading.Lock()

    def skip(self, root: Path, path: str, reason: str) -> None:
        self.skipped_total += 1
        if len(self.skipped) < SKIPPED_MAX:
            try:
                rel = os.path.relpath(path, root)
            except ValueError:
                rel = path
            self.skipped.append({"path": nfc(rel), "reason": reason})

    def as_dict(self) -> dict:
        return {k: getattr(self, k) for k in ("running", "done", "total", "changed", "removed", "started_at", "finished_at", "error",
                                              "skipped_total")}


SKIPPED_MAX = 500        # 읽지 못한 파일은 이만큼까지만 적어 둔다(개수는 모두 센다)
STATE = ScanState()


def _person_id(con, name: str, cache: dict[str, int]) -> int | None:
    name = nfc(name)
    if name.lower() in SKIP_NAMES:
        return None
    pid = cache.get(name)
    if pid is None:
        con.execute("INSERT OR IGNORE INTO people(name) VALUES (?)", (name,))
        pid = con.execute("SELECT id FROM people WHERE name = ?", (name,)).fetchone()[0]
        cache[name] = pid
    return pid


def built_layout(con=None) -> str:
    """지금 데이터베이스의 목록을 만든 폴더 구조. 기록이 없으면 예전 판(장르/아티스트/앨범)이 만든 것이다."""
    con = con or db.conn()
    row = con.execute("SELECT value FROM library_meta WHERE key = 'layout'").fetchone()
    return row[0] if row and row[0] in LAYOUTS else DEFAULT_LAYOUT


def scan(library_root: str, full: bool = False, layout: str = DEFAULT_LAYOUT) -> dict:
    """라이브러리를 훑는다. 바뀐 파일만 다시 읽는다(full=True 면 전부).
    목록을 만든 폴더 구조(built_layout)가 layout 과 다르면 전부 다시 읽는다 — 디스크 번호 같은 곡 칸도 구조에 따라 달라서
    바뀐 파일만 읽으면 옛 구조로 읽은 곡이 남는다(다시 켜는 사이에 구조를 바꾼 경우도 여기서 잡힌다)."""
    if layout not in LAYOUTS:
        layout = DEFAULT_LAYOUT
    if not STATE.lock.acquire(blocking=False):
        return STATE.as_dict()
    try:
        STATE.running, STATE.error = True, None
        STATE.done = STATE.total = STATE.changed = STATE.removed = 0
        STATE.started_at, STATE.finished_at = time.time(), None
        STATE.skipped, STATE.skipped_total = [], 0
        _scan(library_root, full, layout)
    except Exception as e:  # 스캔이 죽어도 서버는 산다
        STATE.error = f"{type(e).__name__}: {e}"
    finally:
        STATE.running = False
        STATE.finished_at = time.time()
        STATE.lock.release()
    return STATE.as_dict()


def _scan(library_root: str, full: bool, layout: str = DEFAULT_LAYOUT) -> dict:
    root = Path(library_root)
    if not root.is_dir():
        # 외장하드가 빠졌을 때 데이터베이스를 지우지 않도록 여기서 멈춘다.
        raise FileNotFoundError(f"음원 폴더가 없습니다: {library_root}")
    if built_layout() != layout:
        full = True
    # 이번 훑기에서 처음 본 곡의 first_seen(0.5.1). 한 번의 훑기에서 넣은 곡은 모두 같은 값이다 —
    # 앨범 «추가됨» 규칙(_rebuild_albums)이 이 값과 지난 훑기의 시각(albums_built_at)을 견준다.
    scan_at = time.time()

    files: list[tuple[str, str]] = []  # (실제 경로, 라이브러리 기준 상대 폴더)

    bad_dirs: list[str] = []                    # 열지 못한 폴더. 그 아래 곡은 «사라진 곡»으로 보지 않는다(2026-12-14)

    def unreadable_dir(e: OSError) -> None:     # os.walk 는 열지 못한 폴더를 말없이 건너뛴다. 적어 둔다
        STATE.skip(root, e.filename or "", f"폴더를 열지 못했습니다({type(e).__name__})")
        bad_dirs.append(os.path.join(e.filename or str(root), ""))

    for dp, dn, fn in os.walk(root, onerror=unreadable_dir):
        dn[:] = [d for d in dn if not d.startswith((".", "_"))]
        rel = os.path.relpath(dp, root)
        if rel == ".":
            continue
        for f in fn:
            if f.startswith("."):
                continue
            if os.path.splitext(f)[1].lower() in AUDIO_EXT:
                files.append((os.path.join(dp, f), rel))
    STATE.total = len(files)

    con = db.conn()
    known = {r["path"]: (r["mtime"], r["size"], r["id"]) for r in con.execute("SELECT id, path, mtime, size FROM tracks")}
    # 예전 판이 넣은 WAV·AIFF(0.5.1 까지)·DSD(0.5.2 까지) 곡은 태그를 못 읽은 채 들어 있다. 파일이 그대로여도 이번 훑기에서
    # 한 번 다시 읽는다(0.5.2 · 0.5.3). 경로가 같은 줄을 고치기만 하므로 first_seen·곡 번호·들은 기록은 그대로다 — 앨범 «추가됨»도 움직이지 않는다.
    reread: set[str] = set()
    if con.execute("SELECT 1 FROM library_meta WHERE key = ?", (REREAD_ID3_CHUNK_KEY,)).fetchone() is None:
        qs_ = ", ".join("?" for _ in REREAD_ID3_CHUNK_CODECS)
        reread = {r["path"] for r in con.execute(f"SELECT path FROM tracks WHERE codec IN ({qs_})", REREAD_ID3_CHUNK_CODECS)}
    if known and not files:
        # 폴더는 있는데 음원이 하나도 안 보인다(하드가 덜 붙었거나 읽을 권한이 없다). 목록과 들은 기록을 지우지 않고 멈춘다.
        raise RuntimeError(f"음원 폴더에서 음원을 하나도 찾지 못했습니다. 목록은 그대로 둡니다: {library_root}")
    fresh: dict[str, tuple[int, int]] = {}      # 이번에 처음 본 곡: 경로 → (크기, 곡 번호)
    seen: set[str] = set()
    people_cache: dict[str, int] = {r["name"]: r["id"] for r in con.execute("SELECT id, name FROM people")}

    for path, rel in files:
        seen.add(path)
        STATE.done += 1
        try:
            st = os.stat(path)
        except OSError as e:
            STATE.skip(root, path, f"파일 정보를 읽지 못했습니다({type(e).__name__})")
            continue
        k = known.get(path)
        if k and not full and path not in reread and abs((k[0] or 0) - st.st_mtime) < 1e-6 and k[1] == st.st_size:
            continue
        why: list[str] = []
        tg = read_tags(path, why)
        if tg is None:
            STATE.skip(root, path, why[0] if why else "읽지 못했습니다")
            continue
        akey, folder_disc = layout_key(rel, layout)
        disc = tg["discnumber"] or folder_disc or 1
        vals = dict(
            path=path, mtime=st.st_mtime, size=st.st_size, album_key=akey, disc=disc,
            track_no=tg["tracknumber"], title=tg["title"] or nfc(os.path.splitext(os.path.basename(path))[0]),
            artist="; ".join(tg["artists"]), album_artist=tg["albumartist"], album_title=tg["album"],
            composer="; ".join(tg["composers"]), year=tg["year"], label=tg["label"], catalog=tg["catalog"],
            genres="; ".join(tg["genres"]), duration=tg["duration"], codec=tg["codec"],
            sample_rate=tg["sample_rate"], bit_depth=tg["bit_depth"], channels=tg["channels"],
            dr=tg["dr"], has_picture=int(tg["has_picture"]), first_seen=scan_at,
        )
        cols = ", ".join(vals)
        qs = ", ".join("?" for _ in vals)
        # first_seen 은 처음 넣을 때만 적는다. 경로가 같은 곡을 다시 읽으면(태그 고침·전부 다시 읽기·구조 바꾸기) 그대로 둔다.
        upd = ", ".join(f"{c}=excluded.{c}" for c in vals if c not in ("path", "first_seen"))
        con.execute(f"INSERT INTO tracks({cols}) VALUES ({qs}) ON CONFLICT(path) DO UPDATE SET {upd}", list(vals.values()))
        tid = con.execute("SELECT id FROM tracks WHERE path = ?", (path,)).fetchone()[0]
        con.execute("DELETE FROM credits WHERE track_id = ?", (tid,))
        roles = [("artist", tg["artists"]), ("composer", tg["composers"]), ("conductor", tg["conductors"]),
                 ("ensemble", tg["ensembles"]), ("soloist", tg["soloists"]), ("performer", tg["performers"])]
        for role, names in roles:
            for n in names:
                pid = _person_id(con, n, people_cache)
                if pid:
                    con.execute("INSERT OR IGNORE INTO credits(track_id, person_id, role) VALUES (?,?,?)", (tid, pid, role))
        if not k:
            fresh[path] = (st.st_size, tid)
        STATE.changed += 1
        if STATE.changed % 200 == 0:
            con.commit()
    con.commit()

    # 사라진 곡을 지운다. 지우면 들은 기록(plays)도 함께 지워지므로 세 가지를 먼저 한다(2026-12-14).
    #  1) 열지 못한 폴더 아래 곡은 지우지 않는다 — 파일이 없는 것이 아니라 이번에 못 본 것이다.
    #  2) 폴더 이름을 바꾸거나 옮긴 곡(파일 이름·크기가 같고 짝이 하나뿐)은 새 곡으로 들은 기록을 옮긴다.
    #  3) 그래도 들은 기록을 안고 지워지는 곡은 removed_plays.jsonl 에 적어 둔다.
    gone = {p: v[2] for p, v in known.items() if p not in seen and not any(p.startswith(d) for d in bad_dirs)}
    gone_sized = {p: (known[p][1], tid) for p, tid in gone.items()}
    _carry_plays(con, gone_sized, fresh)
    _carry_first_seen(con, gone_sized, fresh)
    _carry_lists(con, gone_sized, fresh)
    _note_removed_plays(con, gone)
    for tid in gone.values():
        con.execute("DELETE FROM tracks WHERE id = ?", (tid,))
    STATE.removed = len(gone)
    con.commit()

    _rebuild_albums(con, root, people_cache, layout, scan_at)
    con.execute("DELETE FROM people WHERE id NOT IN (SELECT DISTINCT person_id FROM credits)")
    con.execute("INSERT INTO library_meta(key, value) VALUES ('layout', ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (layout,))
    # 훑기를 다 마쳤을 때만 적는다. 이 앞에서 죽으면 다음 훑기가 WAV·AIFF·DSD 곡을 다시 한 번 읽는다(해가 없다).
    con.execute("INSERT INTO library_meta(key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (REREAD_ID3_CHUNK_KEY, repr(time.time())))
    con.commit()


def _moved_pairs(gone: dict[str, tuple[int, int]], fresh: dict[str, tuple[int, int]]) -> list[tuple[int, int]]:
    """옮기거나 폴더 이름을 바꾼 곡의 짝 [(사라진 곡 번호, 새 곡 번호)]. gone·fresh: 경로 → (크기, 곡 번호).
    파일 이름과 크기가 같고, 사라진 쪽과 새로 생긴 쪽에 그런 곡이 하나씩뿐일 때만 같은 곡으로 본다.
    형식을 바꾼 곡(APE → FLAC)은 파일 이름(확장자)이 달라 짝이 되지 않는다 — 새 곡이다."""
    def by_key(d: dict[str, tuple[int, int]]) -> dict[tuple[str, int], list[int]]:
        out: dict[tuple[str, int], list[int]] = {}
        for p, (size, tid) in d.items():
            out.setdefault((nfc(os.path.basename(p)), size), []).append(tid)
        return out

    new = by_key(fresh)
    pairs = []
    for key, olds in by_key(gone).items():
        news = new.get(key, [])
        if len(olds) == 1 and len(news) == 1:
            pairs.append((olds[0], news[0]))
    return pairs


def _carry_first_seen(con, gone: dict[str, tuple[int, int]], fresh: dict[str, tuple[int, int]]) -> None:
    """옮기기만 한 곡(_moved_pairs)은 처음 본 때도 옛 곡의 것을 이어 받는다(0.5.1) — 앨범 안에서 디스크 폴더로 나눠 옮긴 것만으로
    «추가됨»이 바뀌지 않게. 옛 곡이 NULL(0.5.0 까지 넣은 곡)이면 새 곡도 NULL(오래된 곡)이 된다."""
    for old, tid in _moved_pairs(gone, fresh):
        con.execute("UPDATE tracks SET first_seen = (SELECT first_seen FROM tracks WHERE id = ?) WHERE id = ?", (old, tid))


def _carry_lists(con, gone: dict[str, tuple[int, int]], fresh: dict[str, tuple[int, int]]) -> None:
    """옮기기만 한 곡(_moved_pairs)은 나만의 재생목록(0.5.16)에 적힌 경로도 새 경로로 고친다."""
    old_path, new_path = {tid: p for p, (_, tid) in gone.items()}, {tid: p for p, (_, tid) in fresh.items()}
    for old, tid in _moved_pairs(gone, fresh):
        con.execute("UPDATE playlist_items SET path = ? WHERE kind = 'local' AND path = ?", (new_path[tid], old_path[old]))


def _carry_plays(con, gone: dict[str, tuple[int, int]], fresh: dict[str, tuple[int, int]]) -> int:
    """옮기거나 폴더 이름을 바꾼 곡의 들은 기록을 새 곡으로 옮긴다. gone·fresh: 경로 → (크기, 곡 번호).
    파일 이름과 크기가 같고, 사라진 쪽과 새로 생긴 쪽에 그런 곡이 하나씩뿐일 때만 같은 곡으로 본다(_moved_pairs)."""
    moved = 0
    for old, tid in _moved_pairs(gone, fresh):
        con.execute("UPDATE skips SET track_id = ? WHERE track_id = ?", (tid, old))      # 넘긴 기록(0.5.15)도 함께
        row = con.execute("SELECT play_count, last_played FROM tracks WHERE id = ?", (old,)).fetchone()
        if not row or not (row[0] or row[1]):
            continue
        con.execute("UPDATE plays SET track_id = ? WHERE track_id = ?", (tid, old))
        con.execute("UPDATE tracks SET play_count = COALESCE(play_count, 0) + ?, "
                    "last_played = MAX(COALESCE(last_played, 0), ?) WHERE id = ?", (row[0] or 0, row[1] or 0, tid))
        con.execute("UPDATE tracks SET play_count = 0, last_played = NULL WHERE id = ?", (old,))
        moved += 1
    return moved


def _note_removed_plays(con, gone: dict[str, int]) -> None:
    """들은 기록이 있는 곡을 지우기 전에 자료 폴더의 removed_plays.jsonl 에 한 줄씩 적어 둔다. 실패해도 훑기는 계속한다."""
    if not gone or db._db_path is None:
        return
    lines = []
    for path, tid in gone.items():
        row = con.execute("SELECT title, artist, album_title, play_count, last_played FROM tracks WHERE id = ?", (tid,)).fetchone()
        if not row or not row["play_count"]:
            continue
        played = [r[0] for r in con.execute("SELECT played_at FROM plays WHERE track_id = ? ORDER BY played_at", (tid,))]
        lines.append(json.dumps({"removed_at": time.time(), "path": nfc(path), "title": row["title"], "artist": row["artist"],
                                 "album": row["album_title"], "play_count": row["play_count"], "last_played": row["last_played"],
                                 "played_at": played}, ensure_ascii=False))
    if not lines:
        return
    try:
        with open(db._db_path.parent / "removed_plays.jsonl", "a", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
    except OSError:
        pass


def _most_common(values: list[str]) -> str:
    vals = [v for v in values if v]
    return Counter(vals).most_common(1)[0][0] if vals else ""


def _split_by_album_tag(groups: dict[str, list[dict]]) -> dict[str, list[dict]]:
    """«태그로» 구조: 한 폴더 안에 앨범 태그가 여럿이면 태그마다 앨범을 나눈다.
    곡이 가장 많은 태그(같으면 가나다 앞)가 폴더 열쇠를 그대로 쓰고(곡을 하나 더 넣어도 앨범 번호가 바뀌지 않게),
    나머지는 «폴더 · 앨범 태그» 열쇠를 쓴다. 앨범 태그가 없는 곡은 그 폴더의 첫 앨범에 붙는다."""
    out: dict[str, list[dict]] = {}
    for key, trs in groups.items():
        by: dict[str, list[dict]] = defaultdict(list)
        for t in trs:
            by[nfc(strip_disc(t["album_title"] or "")).casefold()].append(t)
        named = {k: v for k, v in by.items() if k}
        if len(named) <= 1:
            out[key] = trs
            continue
        order = sorted(named, key=lambda k: (-len(named[k]), k))
        out[key] = named[order[0]] + by.get("", [])
        for k in order[1:]:
            sub = f"{key} · {nfc(strip_disc(named[k][0]['album_title']))}"
            while sub in groups or sub in out:
                sub += " ·"
            out[sub] = named[k]
    return out


def _new_layout_fields(layout: str, kdir: str, trs: list[dict], dirs: list[str]) -> tuple[str, str, str, str, str, str]:
    """새 두 구조(artist_album·tags)의 앨범 칸: (장르 폴더, 아티스트 폴더, 제목, 앨범 아티스트, 레이블, 음반 번호).
    ECM·NEW ECM 레이블 규칙은 쓰지 않는다(그 규칙은 «장르/아티스트/앨범» 구조의 장르 폴더 이름에서 온다)."""
    parts = kdir.split("/")
    leaf = parts[-1]
    primary = _most_common([(t["genres"] or "").split("; ")[0] for t in trs])
    genre_folder = primary or NO_GENRE
    tag_artist = (nfc(_most_common([t["album_artist"] for t in trs]))
                  or nfc(_most_common([(t["artist"] or "").split("; ")[0] for t in trs])))
    if layout == "artist_album":
        # 맨 위 폴더가 아티스트다(«장르/아티스트/앨범»과 같은 원칙). 음원 폴더 바로 아래 앨범 폴더는 태그로.
        artist_folder = parts[0] if len(parts) >= 2 else ""
        album_artist = artist_folder or tag_artist
    else:
        # 태그가 기준. 태그가 하나도 없으면 앨범 폴더를 담은 폴더 이름.
        album_artist = tag_artist or (nfc(parts[-2]) if len(parts) >= 2 else "")
        artist_folder = album_artist
    title_tag = _most_common([strip_disc(t["album_title"] or "") for t in trs])
    title = nfc(title_tag)
    if not title:
        title = clean_folder_title(leaf)
        if generic_catalog(leaf) and not CATALOG_RE.search(nfc(leaf)):
            title = nfc(GENERIC_CAT_RE.sub("", title, count=1).strip()) or title
    label = nfc(_most_common([t["label"] for t in trs]))
    folder_cats = sorted({c for d in dirs for c in [generic_catalog(os.path.basename(d))] if c})
    catalog = _most_common([t["catalog"] for t in trs]) or " · ".join(folder_cats)
    return genre_folder, artist_folder, title, album_artist, label, catalog


def _built_at(con) -> float | None:
    """앨범 목록을 마지막으로 다 만든 훑기의 시각(library_meta albums_built_at). 없으면 None(새 목록, 또는 0.5.0 까지 만든 목록)."""
    row = con.execute("SELECT value FROM library_meta WHERE key = 'albums_built_at'").fetchone()
    try:
        return float(row[0]) if row else None
    except (TypeError, ValueError):
        return None


def _renewed_at(trs: list[dict], since: float | None) -> float | None:
    """이미 있던 앨범에 지난 훑기(since) 뒤 처음 본 곡이 있으면 그 가운데 가장 이른 first_seen, 없으면 None.
    first_seen 이 NULL 인 곡(0.5.0 까지 넣은 곡)은 오래된 곡으로 본다. since 가 None 이면(0.5.0 까지 만든 목록을 처음 다시 훑을 때)
    first_seen 이 적힌 곡이 곧 이번에 처음 본 곡이다(그 전의 곡은 모두 NULL)."""
    new = [t.get("first_seen") for t in trs]
    new = [f for f in new if f is not None and (since is None or f > since)]
    return min(new) if new else None


def _rebuild_albums(con, root: Path, people_cache: dict[str, int], layout: str = DEFAULT_LAYOUT,
                    scan_at: float | None = None) -> None:
    """앨범 표를 곡 표에서 다시 만든다. 앨범 번호는 열쇠(key)가 같으면 그대로다.

    «추가됨»(added_at, 앨범 목록·홈 «추가됨»의 차례):
    - 새 열쇠의 앨범: 앨범 폴더가 생긴 때(st_birthtime) 가운데 가장 이른 것. 못 읽으면 지금(예전 그대로).
    - 이미 있던 앨범: 그대로 둔다. 다만 지난 훑기 뒤 처음 본 곡(first_seen > albums_built_at)이 있으면 그 곡을 처음 본 때로 올린다(0.5.1).
      같은 자리에서 형식을 바꾼 앨범(APE·m4a → FLAC — 옛 곡 줄이 지워지고 새 경로로 새 줄이 생긴다)이 맨 앞에 온다.
      변환기가 파일 날짜를 옛 것으로 남겨 파일 날짜로는 알 수 없다(2026-12-19). 곡 하나를 더 넣어도 맨 앞에 온다.
      경로가 같은 곡(태그만 고침)은 줄이 그대로라 first_seen 이 바뀌지 않고, 전부 다시 읽기·폴더 구조 바꾸기도 같은 줄을 고치기만 한다.
      앨범 폴더가 생긴 때(added_at)와 견주지 않는 까닭: 그때는 몇 해 전일 수 있어, 새로 만든 목록의 두 번째 훑기에서 모든 앨범이 걸린다.
    scan_at 은 이번 훑기의 시각(_scan 이 곡의 first_seen 으로 적은 값). 다 만든 뒤 albums_built_at 으로 적는다(앨범 표와 한 묶음으로)."""
    if scan_at is None:
        scan_at = time.time()
    groups: dict[str, list[dict]] = defaultdict(list)
    for r in con.execute("SELECT * FROM tracks"):
        groups[r["album_key"]].append(dict(r))
    if layout == "tags":
        groups = _split_by_album_tag(groups)
    existing = {r["key"]: dict(r) for r in con.execute("SELECT key, id, added_at FROM albums")}
    since = _built_at(con)

    for key, trs in groups.items():
        dirs = sorted({os.path.dirname(t["path"]) for t in trs})
        if layout != DEFAULT_LAYOUT:
            genre_folder, artist_folder, title, album_artist, label, catalog = _new_layout_fields(
                layout, trs[0]["album_key"] or key, trs, dirs)
            years = sorted(y for y in (t["year"] for t in trs) if y)
        else:
            parts = key.split("/")
            genre_folder = parts[0] if len(parts) >= 1 else ""
            artist_folder = parts[1] if len(parts) >= 2 else ""
            leaf = parts[-1]

            title_tag = _most_common([strip_disc(t["album_title"] or "") for t in trs])
            title = nfc(title_tag) or clean_folder_title(leaf)
            # 아티스트 폴더가 기준이다(폴더 분류 원칙). 태그의 앨범 아티스트는 철자가 제각각이다.
            album_artist = artist_folder or nfc(_most_common([t["album_artist"] for t in trs]))
            years = sorted(y for y in (t["year"] for t in trs) if y)
            label = _most_common([t["label"] for t in trs])
            # 폴더 이름의 [ECM 번호]가 있으면 그것이 기준이다. 태그 번호는 «1825», «476 3155» 처럼 섞여 있다.
            folder_cats = sorted({re.sub(r"\s+", " ", m_.group(1)) for d in dirs
                                  for m_ in [CATALOG_RE.search(nfc(os.path.basename(d)))] if m_})
            catalog = " · ".join(folder_cats) or _most_common([t["catalog"] for t in trs])
            if genre_folder == "ECM":
                label = "ECM Records"
            elif genre_folder == "NEW ECM":
                label = "ECM New Series"
        genre_counter: Counter = Counter()
        for t in trs:
            for g in (t["genres"] or "").split("; "):
                if g:
                    genre_counter[g] += 1
        genres = "; ".join(g for g, _ in genre_counter.most_common(8))
        best = max(trs, key=lambda t: quality_score(t["codec"] or "", t["sample_rate"] or 0, t["bit_depth"] or 0))
        fmt = format_label(best["codec"] or "", best["sample_rate"] or 0, best["bit_depth"] or 0)
        drs = [int(re.sub(r"\D", "", t["dr"])) for t in trs if t["dr"] and re.sub(r"\D", "", t["dr"])]
        dr = f"DR{round(statistics.median(drs))}" if drs else ""
        cover = find_cover(dirs)
        if not cover:
            pic = next((t for t in sorted(trs, key=lambda t: (t["disc"] or 1, t["track_no"] or 0)) if t["has_picture"]), None)
            cover = f"embedded:{pic['path']}" if pic else None
        renewed = False
        if key in existing:
            added_at = existing[key]["added_at"]
            new_at = _renewed_at(trs, since)
            if new_at is not None and new_at > (added_at or 0):      # 앞당기지는 않는다
                added_at, renewed = new_at, True
        else:
            births = []
            for d in dirs:
                try:
                    births.append(os.stat(d).st_birthtime)
                except (OSError, AttributeError):
                    pass
            added_at = min(births) if births else time.time()
        vals = dict(
            key=key, title=title, album_artist=album_artist, genre_folder=genre_folder, artist_folder=artist_folder,
            year=years[0] if years else None, label=nfc(label), catalog=nfc(catalog), genres=genres, cover=cover,
            added_at=added_at, track_count=len(trs), disc_count=len({t["disc"] for t in trs}),
            duration=sum(t["duration"] or 0 for t in trs), format=fmt, dr=dr,
        )
        cols = ", ".join(vals)
        qs = ", ".join("?" for _ in vals)
        # added_at 은 처음 넣을 때만 적는다. 이미 있던 앨범은 위의 «처음 본 곡» 규칙이 걸렸을 때만 고친다.
        upd = ", ".join(f"{c}=excluded.{c}" for c in vals if c != "key" and (c != "added_at" or renewed))
        con.execute(f"INSERT INTO albums({cols}) VALUES ({qs}) ON CONFLICT(key) DO UPDATE SET {upd}", list(vals.values()))
        aid = con.execute("SELECT id FROM albums WHERE key = ?", (key,)).fetchone()[0]
        if layout == "tags":       # 한 폴더(album_key)가 앨범 여럿으로 나뉠 수 있어 곡마다 넣는다
            con.executemany("UPDATE tracks SET album_id = ? WHERE id = ?", [(aid, t["id"]) for t in trs])
        else:
            con.execute("UPDATE tracks SET album_id = ? WHERE album_key = ?", (aid, key))
        # 앨범 아티스트도 크레딧으로 남겨 아티스트 화면에서 찾게 한다.
        pid = _person_id(con, album_artist, people_cache)
        if pid:
            con.execute("DELETE FROM credits WHERE role = 'albumartist' AND track_id IN (SELECT id FROM tracks WHERE album_id = ?)", (aid,))
            con.executemany("INSERT OR IGNORE INTO credits(track_id, person_id, role) VALUES (?,?, 'albumartist')",
                            [(t["id"], pid) for t in trs])
    stale = [k for k in existing if k not in groups]
    for k in stale:
        con.execute("DELETE FROM albums WHERE key = ?", (k,))
    # 앨범 표와 같은 묶음으로 적는다. 훑기가 이 앞에서 죽으면 그대로 남아, 다음 훑기가 이번에 넣은 곡을 다시 «새 곡»으로 본다.
    con.execute("INSERT INTO library_meta(key, value) VALUES ('albums_built_at', ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (repr(scan_at),))
    con.commit()
