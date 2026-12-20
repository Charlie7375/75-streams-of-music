"""백업과 되돌리기 (설정 3단계, 2026-12-13).

백업 하나 = zip 파일 하나(75-backup-YYYYMMDD-HHMMSS.zip). 넣는 것:
- config.json      설정(config.saved() — 비밀값은 처음부터 없다)
- data/library.db  음원 목록·들은 기록·곡 이야기(story_cache)·폴더 구조 표시. SQLite 온라인 백업(Connection.backup)으로
                   떠서 서버가 돌며 쓰는 중에도(WAL) 한 시점의 온전한 사본이 된다. 사본은 WAL 없이 파일 하나로 둔다.
- data/queue.json · data/transitions.jsonl  대기열·곡 넘김 기록(STATE_FILES). 다시 만들 수 없는 작은 파일이다.
- manifest.json    판·만든 때·컴퓨터 이름·종류·파일마다 크기와 sha256·데이터베이스 숫자.
넣지 않는 것: 음원 파일, data/cache(표지 줄인 그림·스펙트럼 — 다시 만든다), secrets.json·키체인의 비밀값, 서버 기록.

되돌리기는 돌고 있는 서버 밑에서 파일을 바꾸지 않는다:
1. zip 을 모두 검사한다(이름·sha256·경로·바로가기·판·데이터베이스 integrity_check). 하나라도 틀리면 아무것도 건드리지 않는다.
2. 지금 상태를 «되돌리기 전 백업»(kind pre-restore)으로 남긴다. 자동 정리에서 지우지 않는다.
3. 풀어 놓은 파일을 <설정 폴더>/restore-pending/ 에 두고 표(restore.json)를 마지막에 쓴다.
4. 다음에 켤 때 config.load() 가 데이터베이스를 열기 전에 apply_pending() 으로 바꿔 놓는다(같은 디스크 안 이름 바꾸기).
   바뀌기 전 파일은 <설정 폴더>/restore-replaced-<때>/ 에 그대로 남긴다(손으로 되돌릴 수 있게).
   바꾸다 실패하면 옮긴 것을 되돌리고 지금 파일로 켠다.
비밀값은 백업에 없어서 되돌려도 지금 키체인의 값(Discogs 토큰·접속 비밀번호)을 그대로 쓴다.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import logging
import os
import re
import shutil
import sqlite3
import stat
import tempfile
import threading
import time
import zipfile
from pathlib import Path, PurePosixPath

from . import config

log = logging.getLogger("1975")

NAME_RE = re.compile(r"75-backup-(\d{8})-(\d{6})(?:-(\d{1,3}))?\.zip")
TMP_RE = re.compile(r"\.75-backup-\d{8}-\d{6}(?:-\d{1,3})?\.zip\.tmp")   # 쓰는 중인 백업(이름이 위 꼴과 달라 목록에 안 나온다)
FORMAT = 1
MANIFEST = "manifest.json"
STATE_FILES = ("queue.json", "transitions.jsonl")
MEMBERS = ("config.json", "data/library.db", *(f"data/{n}" for n in STATE_FILES))
REQUIRED = ("config.json", "data/library.db")
# 되돌릴 때 옆으로 치우는 지금 파일. 데이터베이스의 -wal·-shm 을 남겨 두면 SQLite 가 옛 기록을 새 파일에 덧입힌다.
LIVE_FILES = ("config.json", "data/library.db", "data/library.db-wal", "data/library.db-shm",
              *(f"data/{n}" for n in STATE_FILES))
KINDS = {"manual": "손으로 만든 백업", "auto": "자동 백업", "pre-restore": "되돌리기 전 백업"}
PENDING = "restore-pending"
MARKER = "restore.json"
MAX_MEMBER = 8 * 1024 ** 3       # 한 파일 8GB 까지(데이터베이스는 보통 수 MB)
NEED_TABLES = ("albums", "tracks", "people", "credits", "plays")


class BackupError(Exception):
    status = 500


class Busy(BackupError):
    status = 409


class Invalid(BackupError):
    status = 400


class BadName(BackupError):
    status = 400


class NotFound(BackupError):
    status = 404


_lock = threading.Lock()         # 백업 만들기·되돌리기 준비는 한 번에 하나
_wake = threading.Event()
_valid_cache: dict[tuple, dict] = {}
# 설정 › 백업에 보이는 상태. 메모리에만 둔다(«마지막 백업»은 폴더의 백업 파일에서 다시 안다).
STATUS: dict = {"running": False, "last_error": None, "last_made": None, "last_check": None, "next_check": None,
                "last_pruned": []}
LAST_RESTORE: dict | None = None     # 이번에 켤 때 되돌린 결과(apply_pending)


# ---------------------------------------------------------------- 자리·이름

def backup_dir(cfg) -> Path:
    return Path(cfg.backup_dir).expanduser() if cfg.backup_dir else config.HOME / "backups"


def _check_name(name: str) -> str:
    """백업 파일 이름은 이 꼴만 받는다(경로 조각·«..»·다른 파일은 안 된다)."""
    if not isinstance(name, str) or not NAME_RE.fullmatch(name):
        raise BadName("백업 파일 이름이 아닙니다")
    return name


def _path_of(cfg, name: str) -> Path:
    p = backup_dir(cfg) / _check_name(name)
    try:
        st = p.lstat()
    except FileNotFoundError:
        raise NotFound("그런 백업이 없습니다") from None
    if not stat.S_ISREG(st.st_mode):          # 바로가기·폴더는 백업으로 보지 않는다
        raise NotFound("그런 백업이 없습니다")
    return p


def _name_time(name: str) -> float | None:
    m = NAME_RE.fullmatch(name)
    try:
        return time.mktime(time.strptime(m.group(1) + m.group(2), "%Y%m%d%H%M%S")) if m else None
    except ValueError:
        return None


def _free_name(d: Path, ts: float) -> str:
    base = time.strftime("75-backup-%Y%m%d-%H%M%S", time.localtime(ts))
    for n in range(1, 1000):
        name = f"{base}.zip" if n == 1 else f"{base}-{n}.zip"
        if not (d / name).exists() and not (d / f".{name}.tmp").exists():
            return name
    raise BackupError("같은 때에 만든 백업이 너무 많습니다")


def _sha256(path: Path) -> tuple[str, int]:
    h, n = hashlib.sha256(), 0
    with open(path, "rb") as fh:
        while chunk := fh.read(1024 * 1024):
            h.update(chunk)
            n += len(chunk)
    return h.hexdigest(), n


def _ver(v) -> tuple[int, int] | None:
    m = re.match(r"(\d+)\.(\d+)", str(v or ""))
    return (int(m.group(1)), int(m.group(2))) if m else None


# ---------------------------------------------------------------- 만들기

def _db_copy(src: Path, dst: Path) -> dict:
    """서버가 쓰는 중에도 한 시점의 온전한 사본을 뜬다(SQLite 온라인 백업). 사본은 WAL 없이 파일 하나로 둔다."""
    s = sqlite3.connect(str(src), timeout=30)
    d = sqlite3.connect(str(dst))
    try:
        s.backup(d)
        d.execute("PRAGMA journal_mode = DELETE")
        ok = [r[0] for r in d.execute("PRAGMA integrity_check")]
        info = {"user_version": d.execute("PRAGMA user_version").fetchone()[0],
                "integrity": "ok" if ok == ["ok"] else "; ".join(ok[:3])}
        for t in ("tracks", "albums", "plays"):
            try:
                info[t] = d.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
            except sqlite3.Error:
                info[t] = None
        try:
            row = d.execute("SELECT value FROM library_meta WHERE key = 'layout'").fetchone()
            info["layout"] = row[0] if row else None
        except sqlite3.Error:
            info["layout"] = None
        return info
    finally:
        d.close()
        s.close()


def _clean_tmp(d: Path) -> None:
    """지난번에 쓰다 멈춘 이 프로그램의 임시 백업(.75-backup-….zip.tmp)만 치운다. 다른 파일은 보지 않는다."""
    try:
        for e in os.scandir(d):
            if TMP_RE.fullmatch(e.name) and e.is_file(follow_symlinks=False) and time.time() - e.stat().st_mtime > 3600:
                os.unlink(e.path)
    except OSError:
        pass


def _create(cfg, kind: str, now: float | None = None, extra: dict | None = None) -> dict:
    """_lock 을 쥔 채로 부른다."""
    if kind not in KINDS:
        raise BackupError("모르는 백업 종류입니다")
    d = backup_dir(cfg)
    if cfg.backup_dir and not d.is_dir():
        raise BackupError(f"백업 폴더가 보이지 않습니다: {d}")
    d.mkdir(parents=True, exist_ok=True)
    _clean_tmp(d)
    ts = time.time() if now is None else now
    name = _free_name(d, ts)
    tmpzip = d / f".{name}.tmp"
    with tempfile.TemporaryDirectory(prefix=".backup-", dir=config.HOME) as work:
        w = Path(work)
        (w / "data").mkdir()
        saved = {k: v for k, v in config.saved().items() if k not in config.SECRET_KEYS}
        (w / "config.json").write_text(json.dumps(saved, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        db_info = _db_copy(cfg.db_path, w / "data" / "library.db")
        for n in STATE_FILES:
            src = cfg.data_dir / n
            try:
                (w / "data" / n).write_bytes(src.read_bytes())
            except FileNotFoundError:
                continue
        files = []
        for arc in MEMBERS:
            p = w / arc
            if p.is_file():
                sha, size = _sha256(p)
                files.append({"name": arc, "size": size, "sha256": sha})
        manifest = {
            "app": config.APP_NAME, "format": FORMAT, "version": config.VERSION, "kind": kind,
            "created": dt.datetime.fromtimestamp(ts).astimezone().isoformat(timespec="seconds"), "created_ts": ts,
            "host": config.host_name(), "files": files, "db": db_info,
            "not_included": ["음원 파일", "data/cache (표지·변환 음원)", "비밀값(키체인·secrets.json)", "서버 기록"],
            **(extra or {})}
        try:
            with zipfile.ZipFile(tmpzip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
                zf.writestr(MANIFEST, json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
                for f in files:
                    zf.write(w / f["name"], f["name"])
            with open(tmpzip, "rb") as fh:
                os.fsync(fh.fileno())
            os.replace(tmpzip, d / name)          # 다 쓴 뒤에만 백업 이름이 생긴다
        except BaseException:
            tmpzip.unlink(missing_ok=True)
            raise
    size = (d / name).stat().st_size
    if db_info.get("integrity") != "ok":
        log.warning("백업 %s: 데이터베이스 검사 결과가 ok 가 아닙니다(%s)", name, db_info.get("integrity"))
    log.info("백업을 만들었습니다(%s): %s (%d바이트)", KINDS[kind], d / name, size)
    STATUS["last_made"] = {"name": name, "at": ts, "kind": kind, "size": size}
    return {"name": name, "size": size, "kind": kind, "created_ts": ts, "dir": str(d)}


def create(cfg, kind: str = "manual", now: float | None = None) -> dict:
    if not _lock.acquire(blocking=False):
        raise Busy("지금 다른 백업이나 되돌리기를 하는 중입니다. 잠시 뒤에 다시 해 주세요")
    STATUS["running"] = True
    try:
        return _create(cfg, kind, now)
    except BackupError as e:
        STATUS["last_error"] = {"at": time.time(), "why": str(e), "kind": kind}
        log.error("백업 실패(%s): %s", KINDS.get(kind, kind), e)
        raise
    except (OSError, sqlite3.Error, zipfile.BadZipFile) as e:
        why = f"{type(e).__name__}: {getattr(e, 'strerror', None) or e}"
        STATUS["last_error"] = {"at": time.time(), "why": why, "kind": kind}
        log.error("백업 실패(%s): %s", KINDS.get(kind, kind), why)
        raise BackupError(f"백업하지 못했습니다({why})") from None
    finally:
        STATUS["running"] = False
        _lock.release()


# ---------------------------------------------------------------- 검사

def _member_ok(info: zipfile.ZipInfo) -> str | None:
    """zip 안 항목 하나가 받아도 되는 것인지. 아니면 까닭."""
    n = info.filename
    if n.startswith("/") or "\\" in n or ":" in n or n.startswith("~"):
        return f"절대 경로가 든 항목이 있습니다({n[:80]})"
    parts = PurePosixPath(n).parts
    if ".." in parts or "." in parts or not parts:
        return f"«..» 가 든 항목이 있습니다({n[:80]})"
    # 유닉스 파일 종류(상위 16비트). writestr 로 넣은 항목은 권한만 있고 종류 칸이 0 이다 — 그것은 보통 파일로 본다.
    kind = stat.S_IFMT(info.external_attr >> 16)
    if kind == stat.S_IFLNK:
        return f"바로가기(심볼릭 링크) 항목이 있습니다({n[:80]})"
    if info.is_dir() or (kind and kind != stat.S_IFREG):
        return f"파일이 아닌 항목이 있습니다({n[:80]})"
    if n != MANIFEST and n not in MEMBERS:
        return f"모르는 항목이 있습니다({n[:80]})"
    if info.file_size > MAX_MEMBER:
        return f"너무 큰 항목이 있습니다({n[:80]})"
    return None


def _read_manifest(zf: zipfile.ZipFile) -> dict:
    infos = zf.infolist()
    names = [i.filename for i in infos]
    if len(set(names)) != len(names):
        raise Invalid("같은 이름의 항목이 두 번 들어 있습니다")
    for i in infos:
        why = _member_ok(i)
        if why:
            raise Invalid(why)
    if MANIFEST not in names:
        raise Invalid("manifest.json 이 없습니다(이 프로그램이 만든 백업이 아닙니다)")
    if zf.getinfo(MANIFEST).file_size > 1024 * 1024:
        raise Invalid("manifest.json 이 너무 큽니다")
    try:
        m = json.loads(zf.read(MANIFEST).decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        raise Invalid("manifest.json 을 읽지 못했습니다") from None
    if not isinstance(m, dict) or m.get("app") != config.APP_NAME or m.get("format") != FORMAT:
        raise Invalid("이 프로그램이 만든 백업 형식이 아닙니다")
    files = m.get("files")
    if not isinstance(files, list) or not all(isinstance(f, dict) for f in files):
        raise Invalid("manifest.json 의 파일 목록이 틀렸습니다")
    listed = [f.get("name") for f in files]
    if sorted(listed) != sorted(n for n in names if n != MANIFEST) or len(set(listed)) != len(listed):
        raise Invalid("manifest.json 의 파일 목록과 zip 안의 파일이 다릅니다")
    for r in REQUIRED:
        if r not in listed:
            raise Invalid(f"{r} 이(가) 없습니다")
    return m


def _check_hashes(zf: zipfile.ZipFile, m: dict) -> None:
    for f in m["files"]:
        h, n = hashlib.sha256(), 0
        with zf.open(f["name"]) as fh:
            while chunk := fh.read(1024 * 1024):
                n += len(chunk)
                if n > MAX_MEMBER:
                    raise Invalid(f"{f['name']} 이(가) 너무 큽니다")
                h.update(chunk)
        if n != f.get("size") or h.hexdigest() != f.get("sha256"):
            raise Invalid(f"{f['name']} 이(가) 백업할 때와 다릅니다(sha256 이 맞지 않음)")


def _check_version(m: dict) -> None:
    have, mine = _ver(m.get("version")), _ver(config.VERSION)
    if have is None:
        raise Invalid("백업을 만든 판을 알 수 없습니다")
    if have > mine:
        raise Invalid(f"더 새 판({m.get('version')})에서 만든 백업이라 지금 판({config.VERSION})에서는 되돌릴 수 없습니다. "
                      "75 streams of music 을 먼저 새 판으로 올려 주세요")


def validate(path: Path) -> dict:
    """zip 하나를 검사한다(풀지 않고): 항목 이름·바로가기·manifest·sha256·판. 맞으면 manifest, 틀리면 Invalid."""
    try:
        with zipfile.ZipFile(path) as zf:
            m = _read_manifest(zf)
            _check_hashes(zf, m)
    except zipfile.BadZipFile:
        raise Invalid("zip 파일이 깨졌습니다") from None
    except (OSError, RuntimeError, NotImplementedError, EOFError) as e:
        raise Invalid(f"zip 을 읽지 못했습니다({type(e).__name__})") from None
    _check_version(m)
    return m


def _cached_check(p: Path, st: os.stat_result) -> dict:
    key = (str(p), st.st_size, st.st_mtime_ns)
    hit = _valid_cache.get(key)
    if hit is None:
        try:
            hit = {"valid": True, "why": "", "manifest": validate(p)}
        except Invalid as e:
            hit = {"valid": False, "why": str(e), "manifest": None}
        if len(_valid_cache) > 500:
            _valid_cache.clear()
        _valid_cache[key] = hit
    return hit


# ---------------------------------------------------------------- 목록·지우기

def list_backups(cfg) -> list[dict]:
    """백업 폴더에서 이 프로그램 이름 꼴(75-backup-….zip)의 보통 파일만. 다른 파일은 보지도 지우지도 않는다."""
    d = backup_dir(cfg)
    out = []
    try:
        entries = list(os.scandir(d))
    except (FileNotFoundError, NotADirectoryError):
        return []
    for e in entries:
        if not NAME_RE.fullmatch(e.name):
            continue
        try:
            st = e.stat(follow_symlinks=False)
        except OSError:
            continue
        if not stat.S_ISREG(st.st_mode):
            continue
        c = _cached_check(Path(e.path), st)
        m = c["manifest"] or {}
        db = m.get("db") or {}
        kind = m.get("kind") if m.get("kind") in KINDS else ""
        out.append({"name": e.name, "size": st.st_size, "valid": c["valid"], "why": c["why"],
                    "created_ts": m.get("created_ts") or _name_time(e.name), "version": m.get("version") or "",
                    "kind": kind, "kind_label": KINDS.get(kind, ""), "host": m.get("host") or "",
                    "tracks": db.get("tracks"), "albums": db.get("albums"), "plays": db.get("plays"),
                    "restore_of": m.get("restore_of") or ""})
    out.sort(key=lambda x: (x["created_ts"] or 0, x["name"]), reverse=True)
    return out


def delete(cfg, name: str) -> None:
    p = _path_of(cfg, name)
    p.unlink()
    log.info("백업을 지웠습니다: %s", p)


def prune(cfg, keep: int, protect: set[str] = frozenset()) -> list[str]:
    """자동 백업을 keep 개만 남기고 오래된 것부터 지운다. 지우는 것은 이 프로그램 이름 꼴의, 검사를 통과한,
    manifest 종류가 «자동»인 파일뿐이다. 손으로 만든 백업·되돌리기 전 백업·깨진 파일·다른 파일은 건드리지 않는다."""
    autos = [b for b in list_backups(cfg) if b["valid"] and b["kind"] == "auto"]
    gone = []
    for b in autos[max(1, keep):]:
        if b["name"] in protect:
            continue
        try:
            _path_of(cfg, b["name"]).unlink()
            gone.append(b["name"])
        except (OSError, BackupError) as e:
            log.warning("오래된 자동 백업을 지우지 못했습니다: %s (%s)", b["name"], e)
    if gone:
        log.info("오래된 자동 백업 %d개를 지웠습니다: %s", len(gone), ", ".join(gone))
    return gone


# ---------------------------------------------------------------- 자동 백업

def restore_in_progress() -> bool:
    return (config.HOME / PENDING).exists()


def scheduled_check(cfg, now: float | None = None) -> str:
    """한 번 살펴본다. 돌려줌: off · restore(되돌리기 기다리는 중) · busy · fresh(아직 이름) · made · error.
    시험에서는 now 로 가짜 시각을 준다."""
    now = time.time() if now is None else now
    STATUS["last_check"] = now
    if not cfg.backup_auto:
        return "off"
    if restore_in_progress() or _lock.locked():
        # 되돌리기를 준비했거나 하는 중이면 만들지 않는다(되돌리기 전 상태와 섞이지 않게)
        return "restore" if restore_in_progress() else "busy"
    newest = max((b["created_ts"] for b in list_backups(cfg) if b["valid"] and b["created_ts"]), default=None)
    every = max(1, int(cfg.backup_every_days or 1)) * 86400
    if newest is not None and now - newest < every:
        return "fresh"
    try:
        made = create(cfg, "auto", now=now)
    except Busy:
        return "busy"
    except BackupError:
        return "error"              # create() 가 까닭을 STATUS·기록에 남겼다
    STATUS["last_pruned"] = prune(cfg, int(cfg.backup_keep or 1), {made["name"]})
    if (STATUS["last_error"] or {}).get("kind") == "auto":
        STATUS["last_error"] = None           # 지난번 자동 백업 실패는 이번에 됐으니 지운다
    return "made"


def wake() -> None:
    """자동 백업 설정을 바꾸면 한 시간을 기다리지 않고 곧 살펴본다."""
    _wake.set()


def start_scheduler(cfg, every: float = 3600, first: float = 120) -> None:
    """한 시간마다 살펴보는 가벼운 스레드. 무슨 일이 있어도 서버를 죽이지 않는다."""
    def loop() -> None:
        wait = first
        while True:
            STATUS["next_check"] = time.time() + wait
            _wake.wait(wait)
            woke = _wake.is_set()
            _wake.clear()
            if woke:
                time.sleep(3)           # 설정을 저장하는 중이면 끝날 틈
            try:
                r = scheduled_check(cfg)
                if r not in ("off", "fresh"):
                    log.info("자동 백업 살펴봄: %s", r)
            except Exception:
                log.exception("자동 백업 살펴보기 실패")
            wait = every
    threading.Thread(target=loop, name="backup-schedule", daemon=True).start()


# ---------------------------------------------------------------- 되돌리기 준비

def _check_staged_db(p: Path) -> None:
    try:
        con = sqlite3.connect(p.as_uri() + "?mode=ro&immutable=1", uri=True)
    except sqlite3.Error as e:
        raise Invalid(f"백업의 데이터베이스를 열지 못했습니다({e})") from None
    try:
        res = [r[0] for r in con.execute("PRAGMA integrity_check")]
        if res != ["ok"]:
            raise Invalid(f"백업의 데이터베이스가 깨졌습니다(integrity_check: {'; '.join(map(str, res[:2]))[:200]})")
        have = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        miss = [t for t in NEED_TABLES if t not in have]
        if miss:
            raise Invalid(f"백업의 데이터베이스에 표가 없습니다({', '.join(miss)})")
    except sqlite3.Error as e:
        raise Invalid(f"백업의 데이터베이스가 깨졌습니다({e})") from None
    finally:
        con.close()


def _check_staged_config(p: Path) -> None:
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeDecodeError):
        raise Invalid("백업의 config.json 을 읽지 못했습니다") from None
    if not isinstance(raw, dict):
        raise Invalid("백업의 config.json 이 설정 꼴이 아닙니다")
    # 비밀값은 되돌리지 않는다: 지금 키체인의 값을 그대로 쓴다. 혹시 들어 있으면 빼서 다시 쓴다
    # (config.load() 는 config.json 에 든 비밀값을 키체인 값보다 먼저 써서 키체인 값이 바뀔 수 있다).
    clean = {k: v for k, v in raw.items() if k not in config.SECRET_KEYS and k != "secrets_in"}
    if clean != raw:
        p.write_text(json.dumps(clean, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def stage_restore(cfg, name: str) -> dict:
    """되돌리기를 준비한다(실제로 바꾸는 것은 다음에 켤 때). 돌려줌: {backup, safety_backup}."""
    p = _path_of(cfg, name)
    if not _lock.acquire(blocking=False):
        raise Busy("지금 다른 백업이나 되돌리기를 하는 중입니다. 잠시 뒤에 다시 해 주세요")
    STATUS["running"] = True
    home = config.HOME
    work = Path(tempfile.mkdtemp(prefix=".restore-staging-", dir=home))
    try:
        # 1. 모두 검사한다. 여기까지는 지금 파일을 건드리지 않는다.
        try:
            with zipfile.ZipFile(p) as zf:
                m = _read_manifest(zf)
                _check_hashes(zf, m)
                _check_version(m)
                (work / "data").mkdir()
                for f in m["files"]:
                    with zf.open(f["name"]) as src, open(work / f["name"], "wb") as dst:
                        shutil.copyfileobj(src, dst, 1024 * 1024)
        except zipfile.BadZipFile:
            raise Invalid("zip 파일이 깨졌습니다") from None
        for f in m["files"]:                  # 푼 파일을 다시 맞춰 본다(검사와 풀기 사이에 zip 이 바뀌었을 수도 있다)
            sha, size = _sha256(work / f["name"])
            if sha != f["sha256"] or size != f["size"]:
                raise Invalid(f"{f['name']} 을(를) 풀었더니 백업할 때와 다릅니다")
        _check_staged_db(work / "data" / "library.db")
        _check_staged_config(work / "config.json")
        # 2. 지금 상태를 남긴다(«되돌리기 전 백업»). 못 남기면 되돌리지 않는다.
        safety = _create(cfg, "pre-restore", extra={"restore_of": name})
        # 3. 표를 마지막에 쓰고 자리를 옮긴다. 표가 있어야만 다음에 켤 때 바꾼다.
        files = {f["name"]: _sha256(work / f["name"])[0] for f in m["files"]}
        marker = {"backup": name, "backup_created": m.get("created"), "backup_version": m.get("version"),
                  "backup_host": m.get("host"), "staged_at": time.time(), "files": files,
                  "safety_backup": safety["name"]}
        (work / MARKER).write_text(json.dumps(marker, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        pend = home / PENDING
        if pend.exists():
            shutil.rmtree(pend)               # 앞서 준비한 다른 되돌리기는 버린다(사용자가 새로 골랐다)
        os.rename(work, pend)
        log.info("되돌리기를 준비했습니다: %s → 다음에 켤 때 바꿉니다(되돌리기 전 백업 %s)", name, safety["name"])
        return {"backup": name, "safety_backup": safety["name"]}
    except BackupError:
        raise
    except (OSError, sqlite3.Error) as e:
        raise BackupError(f"되돌리기를 준비하지 못했습니다({type(e).__name__}: {getattr(e, 'strerror', None) or e})") from None
    finally:
        if work.exists():
            shutil.rmtree(work, ignore_errors=True)
        STATUS["running"] = False
        _lock.release()


def pending_info(home: Path | None = None) -> dict | None:
    home = home or config.HOME
    try:
        m = json.loads((home / PENDING / MARKER).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return {k: m.get(k) for k in ("backup", "backup_created", "backup_version", "staged_at", "safety_backup")}


def cancel_pending(home: Path | None = None) -> bool:
    pend = (home or config.HOME) / PENDING
    if not pend.exists():
        return False
    if not _lock.acquire(blocking=False):
        raise Busy("지금 되돌리기를 준비하는 중입니다")
    try:
        shutil.rmtree(pend)
    finally:
        _lock.release()
    log.info("준비해 둔 되돌리기를 취소했습니다")
    return True


# ---------------------------------------------------------------- 켤 때 바꿔 놓기

def _aside(pend: Path, home: Path, ts: str) -> None:
    try:
        os.rename(pend, home / f"restore-failed-{ts}")
    except OSError:
        shutil.rmtree(pend, ignore_errors=True)


def apply_pending(home: Path) -> None:
    """config.load() 가 다른 무엇보다 먼저 부른다. 준비해 둔 되돌리기가 있으면 지금 파일과 바꿔 놓는다."""
    global LAST_RESTORE
    pend = home / PENDING
    if not pend.exists():
        return
    ts = time.strftime("%Y%m%d-%H%M%S")
    marker = pend / MARKER
    try:
        m = json.loads(marker.read_text(encoding="utf-8"))
        files = m["files"]
        if not isinstance(files, dict) or not files or any(k not in MEMBERS for k in files):
            raise ValueError("표의 파일 목록이 틀렸습니다")
        for rel, sha in files.items():
            if _sha256(pend / rel)[0] != sha:
                raise ValueError(f"{rel} 이(가) 준비할 때와 다릅니다")
    except (OSError, ValueError, KeyError, TypeError) as e:
        log.error("준비해 둔 되돌리기를 쓰지 못해 지금 파일로 켭니다: %s", e)
        _aside(pend, home, ts)
        LAST_RESTORE = {"ok": False, "backup": None, "why": str(e), "at": time.time()}
        return

    # 지금 config.json 의 «비밀값 자리» 표시는 되돌린 설정에도 이어 붙인다(키체인을 못 열 때의 판단에 쓴다).
    try:
        live = json.loads((home / "config.json").read_text(encoding="utf-8"))
        mark = live.get("secrets_in") if isinstance(live, dict) else None
    except (OSError, ValueError):
        mark = None
    if mark and "config.json" in files:
        cpath = pend / "config.json"
        try:
            data = json.loads(cpath.read_text(encoding="utf-8")) | {"secrets_in": mark}
            cpath.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        except (OSError, ValueError) as e:
            log.warning("되돌린 config.json 에 비밀값 자리 표시를 붙이지 못했습니다: %s", e)

    replaced = home / f"restore-replaced-{ts}"
    moved: list[tuple[Path, Path]] = []
    placed: list[tuple[Path, Path]] = []
    try:
        (replaced / "data").mkdir(parents=True)
        (home / "data").mkdir(exist_ok=True)
        for rel in LIVE_FILES:                     # 지금 파일을 옆으로(백업에 없는 것도 — 되돌린 상태가 백업과 같게)
            src = home / rel
            if src.exists() or src.is_symlink():
                os.rename(src, replaced / rel)
                moved.append((src, replaced / rel))
        for rel in files:
            os.rename(pend / rel, home / rel)
            placed.append((pend / rel, home / rel))
    except OSError as e:
        for staged, live_p in reversed(placed):
            try:
                os.rename(live_p, staged)
            except OSError as e2:
                log.error("되돌리기 취소 중 실패: %s (%s)", live_p, e2)
        for live_p, aside in reversed(moved):
            try:
                os.rename(aside, live_p)
            except OSError as e2:
                log.error("지금 파일을 제자리로 돌려놓지 못했습니다: %s → %s (%s)", aside, live_p, e2)
        log.error("되돌리기를 하지 못해 지금 파일로 켭니다: %s", e)
        _aside(pend, home, ts)
        try:      # 모두 제자리로 돌아갔으면 빈 «바꾸기 전» 폴더는 치운다
            if not any(x.is_file() or x.is_symlink() for x in replaced.rglob("*")):
                shutil.rmtree(replaced, ignore_errors=True)
        except OSError:
            pass
        LAST_RESTORE = {"ok": False, "backup": m.get("backup"), "why": f"{type(e).__name__}: {e.strerror or e}",
                        "at": time.time()}
        return
    shutil.rmtree(pend, ignore_errors=True)
    LAST_RESTORE = {"ok": True, "backup": m.get("backup"), "backup_created": m.get("backup_created"),
                    "safety_backup": m.get("safety_backup"), "replaced": str(replaced), "at": time.time()}
    log.info("백업 %s 에서 되돌렸습니다. 바꾸기 전 파일: %s", m.get("backup"), replaced)


# ---------------------------------------------------------------- 화면용

def overview(cfg) -> dict:
    items = list_backups(cfg)
    d = backup_dir(cfg)
    newest = next((b for b in items if b["valid"]), None)
    due = None
    if cfg.backup_auto:
        due = (newest["created_ts"] + max(1, int(cfg.backup_every_days)) * 86400) if newest else time.time()
    st = dict(STATUS)
    return {"dir": str(d), "dir_default": not cfg.backup_dir, "dir_ok": d.is_dir() or not cfg.backup_dir,
            "items": items, "status": st, "newest": newest, "due": due,
            "auto": {"on": bool(cfg.backup_auto), "every_days": cfg.backup_every_days, "keep": cfg.backup_keep},
            "pending": pending_info(), "restored": LAST_RESTORE, "kinds": KINDS}
