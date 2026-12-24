"""75 streams of music 서버.

실행: tools/run.sh  (엔진 빌드를 확인하고 서버를 켠다. «다시 켜기»를 하면 다시 켠다)
화면: http://<이 맥 주소>:1975
소리는 재생 엔진(engine/, deskengine)이 낸다. 이 서버는 보관함·대기열·화면을 맡고 엔진에 명령을 보낸다(app/engine.py·app/player.py).
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import os
import random
import re
import threading
import time
import unicodedata
from collections import defaultdict
from pathlib import Path

from fastapi import Body, FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

from . import access, amdirect, amformat, amstore, applemusic, artfill, backup, checkup, config, coreaudio, db, devvolume, loudness, media, scanner, settings, story
from . import dsp as dspmod
from . import ecm
from . import gzipmw
from . import people, prefill, songstore
from . import books as bookmod
from . import playlists, reccache, recommend
from . import spectrum
from . import quality as libquality
from .engine import Engine, EngineDown, EngineError
from .obsidian import Vault, norm
from .player import Player, PlayerError, codec_note, record_play
from .transitions import TransitionLog

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
log = logging.getLogger("1975")

cfg = config.load()
db.init(cfg.db_path)
# vault_root 가 비면 옵시디언 연동을 끈다. Path("") 는 «지금 폴더»라서 따로 막는다.
vault = (Vault(cfg.vault_root, cfg.vault_name, cfg.listening_log_dir, cfg.cd_notes_dir, cfg.people_notes_dir)
         if cfg.vault_root and Path(cfg.vault_root).is_dir() else None)
if vault and vault.people_notes:      # 사람 노트(0.5.12): 약력 탭·사람 화면이 내 노트를 먼저 본다. 없으면 두 자리 다 None 으로 남는다
    people.note_shelf, story.finder = vault.people_notes, people.Finder
# 독서 요약(0.5.14, app/books.py): «추천»의 «책이 권한 음반». 폴더를 정하지 않았거나 볼트 맨 위·민감정보 폴더를 가리키면 None(그 칸만 끈다)
_book_dir = bookmod.safe_folder(vault.root, cfg.books_dir) if vault and cfg.books_dir else None
book_shelf = bookmod.Shelf(_book_dir) if _book_dir is not None else None
WEB = config.resource("web")
STARTED_AT = time.time()   # 설정 화면이 «다시 켜기» 뒤 새 서버가 떴는지 알아보는 데 쓴다

# 역할 이름: 태그 역할 7개(앞 차례 그대로) + 0.5.0 바깥 참여의 역할(피처링·편곡·작사·프로듀서·엔지니어·그 밖). 표는 app/people.py 에 하나
ROLE_KO = people.ROLE_KO
DISK_MISSING = "음원 디스크가 연결돼 있지 않습니다"


def fmt_of(t: dict) -> str:
    return scanner.format_label(t.get("codec") or "", t.get("sample_rate") or 0, t.get("bit_depth") or 0)


def _sounding() -> bool:
    """지금 소리가 나고 있나(내 음반이든 Apple Music 이든, 아는 만큼만 — 앱에 묻지 않는다)."""
    if amd.source == "applemusic":
        return ((music.cached(30) or {}).get("state")) == "playing"
    return player.snapshot()["state"] == "playing"


def library_missing() -> bool:
    """음원 폴더를 정했는데 지금 보이지 않는다(외장 디스크가 빠짐 등). 보관함은 지우지 않고 «디스크 없음»으로 알린다."""
    return bool(cfg.library_root) and not os.path.isdir(cfg.library_root)


engine = Engine(config.HOME, release_after=lambda: cfg.engine_release_after)
transitions = TransitionLog(cfg.data_dir / "transitions.jsonl")
player = Player(engine, lambda: cfg.output_device, lambda t: record_play(t, vault, fmt_of(t)),
                state_path=cfg.data_dir / "queue.json", transitions=transitions,
                device_name=lambda: cfg.output_device_name or "")
# 소리 처리(4단계, app/dsp.py): 출력 장치마다 data/dsp.json. 엔진이 새로 뜨면(띄운 직후·감시가 본 새 pid) 지금 체인을 다시 보낸다.
# 음량 맞추기(0.5.15): 켜져 있을 때만 잰 값으로 낮출 만큼을 셈한다. 꺼져 있으면 0dB — 엔진 명령도 예전과 같다
player.gain_of = lambda t: loudness.gain_for(t) if cfg.loudness_match else (0.0, True)
dspm = dspmod.DSP(engine, cfg.data_dir / "dsp.json", lambda: cfg.output_device, lambda: cfg.output_device_name)
engine.after_spawn = lambda: dspm.sync(engine.status())
player.on_status = dspm.sync
_RESTARTING = threading.Event()     # «다시 켜기»로 끄는 중: 엔진은 끄지 않는다(다시 켜진 서버가 이어받는다)

# Apple Music 직결(3단계, 0.2.0, app/amdirect.py). M1975_AM_FAKE=1 이면 가짜 Music 앱·가짜 CoreAudio(app/amfake.py) —
# 시험과 시험 서버는 진짜 Music 앱에 osascript 를 보내지 않고 진짜 장치를 읽거나 바꾸지 않는다.
AM_FAKE = config.env("AM_FAKE") == "1"
# Music 이 실제로 내보내는 형식은 macOS 시스템 기록에서 읽는다(app/amformat.py, 0.3.1) — Apple Music 이 소스인 동안만 log stream.
# 가짜 Music 은 log 를 띄우지 않고, 형식 줄이 있는 곡(구독 곡)을 틀 때 같은 모양의 줄을 직접 넣는다.
if AM_FAKE:
    from . import amfake
    music, ca = amfake.FakeMusic(), amfake.FakeCA()
    _am_names = lambda pids: {p: ca.names.get(p, "") for p in pids}      # noqa: E731
    amfmt = amformat.Watcher(live=False)
    music.fmt_sink = amfmt.feed
else:
    music, ca = applemusic, coreaudio
    _am_names = amdirect._proc_names
    amfmt = amformat.Watcher()
# 곡을 틀기 전에 장치가 빠졌나, 껐다 켜졌나를 본다(0.5.6). 이 번호는 이 서버가 보는 것이라 엔진이 쥔 번호와 견주지 않는다(0.5.10,
# engine.DeviceIds). 가짜 모드는 가짜 CoreAudio 로
player.find_uid = ca.find_uid
amd = amdirect.Direct(music, ca, cfg, cfg.data_dir, names_of=_am_names,
                      self_pids=lambda: (os.getpid(), engine.pid() or 0), fmt=amfmt)
if AM_FAKE:
    def _fake_hog(uid: str) -> int:
        """가짜 CoreAudio 의 독점(hog): 재생 엔진이 그 장치를 쥐고 독점하고 있으면 엔진 pid — 진짜 macOS 처럼 그동안은
        기본 출력을 그 장치로 바꿀 수 없다(0.3.1)."""
        st = player.snapshot().get("status") or {}
        held = st.get("device_held") and (st.get("device_format") or {}).get("hog_owned_by_us")
        return (engine.pid() or -1) if held and (st.get("device") or {}).get("uid") == uid else -1
    ca.hog_of = _fake_hog

# 장치 볼륨(0.4.0, app/devvolume.py): 화면의 볼륨 막대. 재생 엔진이 출력 장치를 열어 두었으면 엔진의 volume·mute 명령,
# 아니면 CoreAudio(아무도 독점하지 않을 때만). 가짜 모드는 가짜 엔진·가짜 CoreAudio 로. 사람이 누른 요청에서만 바꾼다.
devvol = devvolume.DeviceVolume(
    engine.call, lambda: (player.status or {}) if player.connected else {},
    lambda: (cfg.output_device or "", cfg.output_device_name or ""), ca, engine.ids, names_of=_am_names)

app = FastAPI(title="75 streams of music")
app.add_middleware(gzipmw.GzipText)      # 화면 파일·JSON 을 줄여 보낸다(0.5.20). 맨 먼저 붙여 가장 안쪽에 둔다: 접근 제어가 먼저 거른다
# 접속 비밀번호(app/access.py). 모든 요청을 이 미들웨어 하나가 거른다 — 길마다 막으면 빠뜨린다.
# 비밀번호가 없으면 요청을 그대로 넘긴다. 값은 요청마다 cfg 에서 읽는다(설정 화면에서 바로 바뀐다).
# 아래 기록 미들웨어(@app.middleware)보다 먼저 붙여서 그 안쪽에 둔다: 막은 요청(401)도 기록에 남는다.
app.add_middleware(access.AccessMiddleware,
                   state=lambda: (cfg.access_password, cfg.session_secret, cfg.access_local_free))


def _secret_values() -> list[str]:
    """기록·응답에서 가릴 지금 비밀값: 설정의 비밀값 전부(secret_store.KEYS)와 AI API 키 환경변수."""
    vals = [getattr(cfg, k, "") or "" for k in config.SECRET_KEYS]
    vals += [os.environ.get(k, "") for k in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "OPENAI_API_KEY", "GEMINI_API_KEY")]
    return [v for v in vals if v]


def _ensure_session_secret() -> None:
    """비밀번호는 있는데 쿠키 서명 열쇠가 없으면(보관소에 못 썼던 경우 등) 새로 만든다. 못 두면 이번 실행에만 쓴다."""
    if cfg.access_password and not cfg.session_secret:
        new = access.new_secret()
        try:
            config.set_secret(cfg, "session_secret", new)
        except config.SecretError as e:
            cfg.session_secret = new
            log.warning("로그인 쿠키 서명 열쇠를 보관하지 못해 이번 실행에만 씁니다(다시 켜면 다시 로그인): %s", e)


@app.on_event("startup")
def _startup() -> None:
    story.init(cfg)      # 연락처·서비스 켜고 끄기를 부를 때마다 cfg 에서 읽는다(설정 화면에서 바로 바뀐다)
    # 곡 서랍: 곡 이야기 저장본·Apple Music 지금 곡 표지·다음 곡 미리 받기(app/songstore.py). busy: 장치 레이트를 바꾸는 중
    songstore.init(cfg, am_cover=_am_cover_fetch, next_tag=_next_tag, next_song=_next_song, busy=lambda: bool(amd.sw["on"]),
                   after=_ecm_after)
    spectrum.init(cfg.cache_dir)
    _ensure_session_secret()
    engine.start()       # 다시 켜기 전부터 돌던 엔진이 있으면 붙는다(소리가 끊기지 않는다). 없으면 띄운다
    player.start()
    if conductor.saved_kind() == "am":     # 재생목록 진행 되살리기(0.5.16). Music 앱에 묻는 것은 늦을 수 있어 따로
        threading.Thread(target=conductor.restore, args=(_list_take_back,), name="playlist-restore", daemon=True).start()
    else:
        conductor.restore(_list_take_back)
    # Apple Music 저장본(app/amstore.py): 뒤 확인은 앱에서 새로 읽는다. 장치 레이트 맞추기는 1초마다(Apple Music 이 소스일 때만 앱에 묻는다)
    amstore.init(songstore.quiet_now, {
        amstore.ALBUM: music.album, amstore.ALBUMS: lambda: music.albums(fresh=True),
        amstore.OVERVIEW: lambda: _am_overview_read(True), amstore.PLS: lambda: music.playlists(fresh=True),
        amstore.PL: _none_if_gone(music.playlist_all), amstore.PL_IDS: _none_if_gone(music.playlist_ids)})
    threading.Thread(target=_am_rate_loop, name="am-rate", daemon=True).start()
    # 추천(0.5.14, app/recommend.py): Apple Music 보관함 요약을 하루 한 번 읽고, 책이 권한 음반 가운데 보관함에 없는 것을 Apple 공개 검색에서 찾는다
    threading.Thread(target=_rec_loop, name="recommend", daemon=True).start()
    threading.Thread(target=rec_keep.loop, name="recommend-keep", daemon=True).start()       # 추천을 미리 골라 둔다(0.5.20)
    # 참여 정보(0.5.0, app/people.py): 받아 둔 곡 이야기(Discogs·MusicBrainz)를 보관함 음반에 잇고 같은 사람을 묶는다.
    # 뒤 스레드 하나(people-fill): 켤 때 한 번 전부(full_pass — 밖에 묻지 않는다), 훑기가 끝날 때마다, 곡 이야기가 새로 저장될 때마다
    # 조금씩. 훑는 동안·곡이 막 시작한 5초·화면 요청이 도는 동안은 기다린다. 서버 기동·재생 엔진을 막지 않는다.
    people.start(songstore.quiet_now, lambda: scanner.STATE.running, lambda: scanner.STATE.finished_at)
    # ECM 공식 정보(0.5.17, app/ecm.py): 보관함의 ECM 음반을 뒤 스레드 하나가 한 장씩 미리 받고, 다 받은 뒤 소개 글을 옮긴다
    ecm.start(songstore.quiet_now, lambda: scanner.STATE.running, lambda: scanner.STATE.finished_at, on_new=songstore.bump)
    # 내 음반 미리 받아 두기(0.5.20, app/prefill.py): 곡을 틀 때 받는 것을 아직 받지 않은 보관함 곡에 뒤에서 천천히 받아 둔다. 가장 낮은 순위
    prefill.start(cfg, _prefill_songs, _read_song, _prefill_rep, lambda: scanner.STATE.running, lambda: scanner.STATE.finished_at,
                  _prefill_others)
    # 앨범 표지(목록 크기 400px)를 뒤에서 한 장씩 미리 만든다(0.5.9, app/artfill.py)
    artfill.start(lambda: cfg.cache_dir, songstore.quiet_now, lambda: bool(amd.sw["on"]) or scanner.STATE.running, _sounding,
                  library_missing, lambda: scanner.STATE.finished_at)
    # 켤 때마다 바뀐 파일만 다시 읽는다(수 초). 음원 폴더가 아직 없으면(처음 켬) 훑지 않는다.
    # 외장 디스크가 빠져 있으면 훑지 않는다 — 목록을 지우지 않는다(scanner 도 폴더가 없으면 지우지 않는다).
    if cfg.library_root and not library_missing():
        threading.Thread(target=lambda: scanner.scan(cfg.library_root, layout=cfg.library_layout), daemon=True).start()
    elif library_missing():
        log.warning("음원 폴더가 보이지 않습니다(디스크 없음): %s — 보관함은 그대로 둡니다", cfg.library_root)
    backup.start_scheduler(cfg)       # 자동 백업은 꺼 두면 살펴보기만 하고 아무것도 하지 않는다
    if vault:   # CD 노트를 미리 읽어 둔다(iCloud 볼트는 처음 읽을 때 오래 걸린다)
        threading.Thread(target=vault.cd_notes, daemon=True).start()
        if vault.people_notes:
            threading.Thread(target=vault.people_notes.index, daemon=True).start()
    log.info("75 streams of music %s: http://127.0.0.1:%s  (재생 엔진 %s%s%s)", config.VERSION, cfg.listen_port,
             engine.sock, " · 가짜 장치" if engine.fake else "", " · 가짜 Music 앱·CoreAudio" if AM_FAKE else "")
    if settings.open_to_lan(cfg) and not cfg.access_password:
        log.warning("집 안 네트워크에 열려 있는데(listen_host %s) 접속 비밀번호가 없습니다 — 같은 네트워크의 누구나 열 수 있습니다. "
                    "설정 › 보안에서 비밀번호를 정하세요", cfg.listen_host)
    if backup.LAST_RESTORE:
        log.info("켤 때 되돌리기 결과: %s", "됨" if backup.LAST_RESTORE.get("ok") else "안 됨(지금 파일로 켬)")


@app.on_event("shutdown")
def _shutdown() -> None:
    loudness.shutdown()   # 재고 있던 ffmpeg 를 남기지 않는다
    amfmt.stop()          # Music 형식 기록(log stream) 자식 프로세스를 끈다
    player.shutdown()
    if not _RESTARTING.is_set():
        engine.quit()     # 엔진이 멈추고 장치를 처음대로 돌려놓는다


WHY_MAX = 200


def why_of(body: bytes, secrets=()) -> str:
    """4xx·5xx 답의 까닭 글 한 줄(0.3.1 — 2026-12-17 아침의 409 세 번은 기록에 까닭이 없었다).
    detail 이 글이면 그것, {text, …} 이면 text 만(need_default 같은 다른 칸은 읽지 않는다), 검증 오류(422) 목록이면 «칸: 까닭»만
    (보낸 값(input)·ctx 는 비밀값일 수 있어 읽지 않는다). 지금 비밀값(접속 비밀번호·쿠키 열쇠·토큰·API 키)이 들어 있으면 가리고,
    줄바꿈을 펴서 WHY_MAX(200)자로 자른다."""
    raw = body.decode("utf-8", "replace")
    try:
        d = json.loads(raw)
    except ValueError:
        text = raw
    else:
        d = d.get("detail") if isinstance(d, dict) else None
        if isinstance(d, str):
            text = d
        elif isinstance(d, dict):
            text = d.get("text") if isinstance(d.get("text"), str) else ""
        elif isinstance(d, list):
            text = "; ".join(f"{'.'.join(str(x) for x in (e.get('loc') or []) if x != 'body')}: {e.get('msg') or ''}"
                             for e in d if isinstance(e, dict))
        else:
            text = ""
    for s in secrets:
        if s and len(s) >= 4:
            text = text.replace(s, "(비밀값)")
    text = " ".join(text.split())
    return text if len(text) <= WHY_MAX else text[:WHY_MAX - 1] + "…"


# 재생 명령(POST /api/…)은 어느 기기에서 눌렀든 걸린 시간과 함께 남긴다. 4xx·5xx 로 답했으면 까닭 글을 같은 줄에(why_of).
@app.middleware("http")
async def _log_commands(request: Request, call_next):
    t0 = time.monotonic()
    resp = await call_next(request)
    # 장치 볼륨(끌기 동안 잦다)은 바꾼 값과 함께 app/devvolume.py 가 남기므로 성공한 답은 여기서 뺀다
    if (request.method == "POST" and request.url.path.startswith("/api/") and request.url.path != "/api/dsp/response"
            and not (request.url.path.startswith("/api/volume") and resp.status_code < 400)):
        why = ""
        if resp.status_code >= 400:
            body = b""
            async for chunk in resp.body_iterator:          # 오류 답은 짧다: 읽고 같은 답을 다시 만든다
                body += chunk if isinstance(chunk, bytes) else chunk.encode("utf-8")
            again = Response(content=body, status_code=resp.status_code)
            again.raw_headers = list(resp.raw_headers)
            resp = again
            why = why_of(body, _secret_values())
        log.info("명령 %s → %s (%.0fms, %s)%s", request.url.path[5:], resp.status_code,
                 (time.monotonic() - t0) * 1000, request.client.host if request.client else "", f" — {why}" if why else "")
    return resp


# ================================================================ 도우미

def album_card(a: dict) -> dict:
    return {"id": a["id"], "title": a["title"], "artist": a["album_artist"], "year": a["year"],
            "format": a["format"], "genre_folder": a["genre_folder"], "added_at": a["added_at"]}


def artist_photo(name: str) -> Path | None:
    if not cfg.library_root:
        return None
    root = Path(cfg.library_root)
    layout = scanner.built_layout()       # 지금 목록을 만든 폴더 구조(설정 3단계)
    if layout == "artist_album":
        dirs = [root / name]
    elif layout == "tags":
        # 아티스트가 폴더가 아니라 태그다. 그 아티스트 앨범 폴더의 바로 위 폴더에서 찾는다.
        dirs = []
        for r in db.rows("SELECT t.path FROM tracks t JOIN albums a ON a.id = t.album_id "
                         "WHERE a.artist_folder = ? GROUP BY a.id LIMIT 20", (name,)):
            d = Path(r["path"]).parent.parent
            if d != root and root in d.parents and d not in dirs:
                dirs.append(d)
    else:
        dirs = [root / a["genre_folder"] / name
                for a in db.rows("SELECT DISTINCT genre_folder FROM albums WHERE artist_folder = ?", (name,))]
    for d in dirs:
        for n in ("artist.jpg", "artist.png", "Artist.jpg"):
            p = d / n
            if p.exists():
                return p
    return None


def album_ids_played_recently(limit: int) -> list[int]:
    return [r["album_id"] for r in db.rows(
        "SELECT t.album_id, MAX(p.played_at) last FROM plays p JOIN tracks t ON t.id = p.track_id "
        "GROUP BY t.album_id ORDER BY last DESC LIMIT ?", (limit,))]


def albums_by_ids(ids: list[int]) -> list[dict]:
    if not ids:
        return []
    q = ",".join("?" * len(ids))
    by = {a["id"]: a for a in db.rows(f"SELECT * FROM albums WHERE id IN ({q})", ids)}
    return [album_card(by[i]) for i in ids if i in by]


# ================================================================ 라이브러리

@app.get("/api/home")
def home() -> dict:
    stats = {
        "artists": db.row("SELECT COUNT(DISTINCT person_id) n FROM credits WHERE role IN ('albumartist','artist')")["n"],
        "albums": db.row("SELECT COUNT(*) n FROM albums")["n"],
        "tracks": db.row("SELECT COUNT(*) n FROM tracks")["n"],
        "composers": db.row("SELECT COUNT(DISTINCT person_id) n FROM credits WHERE role = 'composer'")["n"],
    }
    added = [album_card(a) for a in db.rows("SELECT * FROM albums ORDER BY added_at DESC LIMIT 16")]
    played = albums_by_ids(album_ids_played_recently(16))
    most = albums_by_ids([r["album_id"] for r in db.rows(
        "SELECT album_id, SUM(play_count) n FROM tracks GROUP BY album_id HAVING n > 0 ORDER BY n DESC LIMIT 12")])
    all_ids = [r["id"] for r in db.rows("SELECT id FROM albums")]
    rnd = random.Random(dt.date.today().toordinal())
    picks = albums_by_ids(rnd.sample(all_ids, min(8, len(all_ids))))
    return {"user": cfg.user_name, "stats": stats, "recent_added": added, "recent_played": played,
            "most_played": most, "picks": picks, "scan": scanner.STATE.as_dict()}


@app.get("/api/albums")
def albums(sort: str = "added", genre: str = "", q: str = "", quality: str = "", label: str = "", genre_tag: str = "",
           year: str = "", decade: str = "") -> list[dict]:
    """genre 는 장르 폴더(예전 그대로). 0.5.0: label(레이블)·genre_tag(태그의 장르)·year(연도)·decade(연대, 1970·1970s)로
    거른다 — 음반 화면의 레이블·장르·연도를 누르면 여기로 온다. 없으면 예전 동작 그대로."""
    order = {"added": "added_at DESC", "title": "title COLLATE NOCASE", "artist": "album_artist COLLATE NOCASE, year",
             "year": "year DESC, album_artist COLLATE NOCASE"}.get(sort, "added_at DESC")
    rows = db.rows(f"SELECT * FROM albums {'WHERE genre_folder = ?' if genre else ''} ORDER BY {order}",
                   (genre,) if genre else ())
    if q:
        nq = norm(q)
        rows = [a for a in rows if nq in norm(a["title"]) or nq in norm(a["album_artist"]) or nq in norm(a["catalog"])]
    if label or genre_tag or year or decade:
        rows = people.album_filter(rows, label, genre_tag, year, decade)
    if quality:
        # 음질별 보기(2026-12-14, app/quality.py): 곡 음질이 섞인 앨범은 가장 많은 음질로 묶고 mixed 를 붙인다
        ids = libquality.album_ids(quality)
        return [album_card(a) | {"mixed": ids[a["id"]]} for a in rows if a["id"] in ids]
    return [album_card(a) for a in rows]


@app.get("/api/quality")
def quality_view() -> dict:
    """음질별 라이브러리(2026-12-14): 음질마다 앨범 수, 같은 앨범이 여러 음질로 있는 것. 보여 주기만 한다."""
    return {"groups": libquality.groups(), "duplicates": libquality.duplicates()}


@app.get("/api/genres")
def genres() -> list[dict]:
    out = []
    for g in db.rows("SELECT genre_folder name, COUNT(*) n FROM albums GROUP BY genre_folder ORDER BY n DESC"):
        covers = [r["id"] for r in db.rows(
            "SELECT id FROM albums WHERE genre_folder = ? AND cover IS NOT NULL ORDER BY added_at DESC LIMIT 4", (g["name"],))]
        out.append({"name": g["name"], "albums": g["n"], "covers": covers})
    return out


@app.get("/api/album/{album_id}")
def album(album_id: int) -> dict:
    a = db.row("SELECT * FROM albums WHERE id = ?", (album_id,))
    if not a:
        raise HTTPException(404, "앨범이 없습니다")
    tracks = db.rows("SELECT * FROM tracks WHERE album_id = ? ORDER BY disc, track_no, path", (album_id,))
    creds = db.rows(
        "SELECT c.track_id, c.role, p.id pid, p.name FROM credits c JOIN people p ON p.id = c.person_id "
        "JOIN tracks t ON t.id = c.track_id WHERE t.album_id = ?", (album_id,))
    by_track: dict[int, list] = defaultdict(list)
    album_people: dict[tuple, dict] = {}
    for c in creds:
        by_track[c["track_id"]].append({"role": c["role"], "id": c["pid"], "name": c["name"]})
        if c["role"] != "albumartist":
            k = (c["pid"], c["role"])
            album_people.setdefault(k, {"id": c["pid"], "name": c["name"], "role": c["role"],
                                        "role_ko": ROLE_KO.get(c["role"], c["role"]), "tracks": 0})
            album_people[k]["tracks"] += 1
    out_tracks = []
    loud = loudness.tracks_of(album_id)
    missing = library_missing()
    pidx = people.index()
    for t in tracks:
        cs = by_track.get(t["id"], [])
        why = DISK_MISSING if missing else player.why_not(t)
        out_tracks.append({
            "id": t["id"], "disc": t["disc"], "no": t["track_no"], "title": t["title"], "duration": t["duration"],
            "artist": t["artist"], "format": fmt_of(t), "play_count": t["play_count"], "dr": t["dr"],
            "loudness": loud.get(t["id"]),          # 잰 값(0.5.15, app/loudness.py). dr 은 태그 값 그대로
            "playable": why is None, "why": why,
            # 곡별 아티스트가 앨범 아티스트와 다를 때만: 사람마다 나눈 이름 조각(0.5.0, 화면의 이름 링크)
            "artist_parts": people.split_names(t["artist"], pidx) if t["artist"] and norm(t["artist"]) != norm(a["album_artist"]) else None,
            "composers": [c for c in cs if c["role"] == "composer"],
            "performers": [c for c in cs if c["role"] in ("artist", "soloist", "performer", "conductor", "ensemble")],
        })
    artist_pid = db.row("SELECT id FROM people WHERE name = ?", (a["album_artist"],))
    note = None
    if vault:
        names = sorted({c["name"] for c in creds})
        note = vault.find_cd_note(a["title"], a["album_artist"], names)
    official = _album_ecm("", a, {}, None, False)      # ECM 공식 정보(0.5.17): 받아 둔 것만 보인다. 받는 일은 미리 받기(ecm.start)가 맡는다
    plays = db.row("SELECT COUNT(*) n, MAX(p.played_at) last FROM plays p JOIN tracks t ON t.id = p.track_id "
                   "WHERE t.album_id = ?", (album_id,))
    more = [album_card(x) for x in db.rows(
        "SELECT * FROM albums WHERE album_artist = ? AND id != ? ORDER BY year", (a["album_artist"], album_id))]
    return {
        **album_card(a), "label": a["label"], "catalog": a["catalog"], "dr": a["dr"], "duration": a["duration"],
        "loudness": loudness.album(album_id),       # 모든 곡을 쟀을 때만
        "genres": [g for g in (a["genres"] or "").split("; ") if g], "disc_count": a["disc_count"],
        "track_count": a["track_count"], "artist_id": artist_pid["id"] if artist_pid else None,
        "folder": a["key"], "tracks": out_tracks,
        "credits": sorted(album_people.values(), key=lambda x: (list(ROLE_KO).index(x["role"]) if x["role"] in ROLE_KO else 99, -x["tracks"])),
        "cd_note": note, "ecm": official if official and official.get("found") else None, "plays": plays["n"], "last_played": plays["last"], "more_by_artist": more,
        # 0.5.0: 참여자(태그 + Discogs·MusicBrainz) — 사람(묶음)·역할마다 한 줄, 악기(details)·출처(source: 태그면 None).
        # 예전 credits(태그만, 곡 수)는 그대로 둔다. artist_parts: 앨범 아티스트를 사람마다 나눈 것(«A, B & C»)
        "participants": people.album_participants(album_id, pidx),
        "artist_parts": people.split_names(a["album_artist"], pidx),
    }


@app.get("/api/artists")
def artists(q: str = "") -> list[dict]:
    """같은 사람(묶음, 0.6.0)은 한 줄: 대표 이름(id 는 대표 표기의 사람 번호), 다른 표기는 names."""
    rows = people.groups_listing("'albumartist','artist'")
    if q:
        nq = norm(q)
        rows = [r for r in rows if nq in norm(r["name"]) or any(nq in norm(n) for n in r["names"])]
    rows.sort(key=lambda r: r["name"].casefold())
    folders = {r["artist_folder"] for r in db.rows("SELECT DISTINCT artist_folder FROM albums")}
    for r in rows:
        r["has_photo"] = any(n in folders and artist_photo(n) is not None for n in [r["name"], *r["names"]])
    return rows


@app.get("/api/composers")
def composers() -> list[dict]:
    rows = people.groups_listing("'composer'")
    rows.sort(key=lambda r: (-r["tracks"], r["name"]))
    return rows


def _person_photo(names: list[str]) -> Path | None:
    """사람(묶음)의 사진: 대표 이름부터 다른 표기 차례로 음원 폴더의 사진을 찾는다."""
    for n in names:
        ph = artist_photo(n)
        if ph is not None:
            return ph
    return None


@app.get("/api/person/by-name")
def person_by_name(name: str = Query(..., min_length=1, max_length=300)) -> dict:
    """이름(아무 표기)으로 사람을 찾는다(0.6.0) — 재생 화면·곡 이야기의 이름 링크가 쓴다(보관함 밖 곡 포함).
    보관함에 있으면 pid(태그 사람) 또는 person(Discogs·MusicBrainz 참여만 있는 사람의 화면 칸), 없으면 found False 와
    약력을 찾아볼 곡 이야기 열쇠(bio_key)·받아 둔 약력(bio). apple: 2단계(Apple Music 연계)가 채울 자리 — 지금은 늘 null."""
    out = people.by_name(name, album_card)
    if out.get("person"):
        out["person"]["has_photo"] = _person_photo([out["name"], *out["person"]["names"]]) is not None
    return out


@app.get("/api/people/links")
def people_links(t: list[str] = Query([])) -> dict:
    """화면의 이름 줄(«A, B & C»)을 사람마다 나눈다: {줄: [{text, sep, pid, key}]}. 밖에 묻지 않는다(0.6.0)."""
    return people.links([x[:300] for x in t[:30]])


@app.post("/api/people/merge")
def people_merge(request: Request, body: dict = Body(...)):
    """같은 사람으로 묶기(사람이 손으로, 0.6.0): body {key: 지금 사람(묶음) 열쇠, other: 고른 사람의 열쇠}.
    other 의 묶음 전체를 key 에 붙인다(대표 이름은 key 쪽). 다시 훑기·자동 묶기가 덮지 않는다."""
    if (bad := _guard(request)) is not None:
        return bad
    idx = people.index()
    key, other = str(body.get("key") or ""), str(body.get("other") or "")
    if key not in idx.root or other not in idx.root:
        raise HTTPException(400, "보관함에 없는 사람입니다")
    a, b = idx.root_of(key), idx.root_of(other)
    if a == b:
        raise HTTPException(400, "이미 같은 사람으로 묶여 있습니다")
    people.merge(b, a, idx.rep(b)[1])
    idx = people.index()
    pid, name = idx.rep(idx.root_of(a))
    log.info("사람 묶기(손으로): «%s» ← «%s»", name, body.get("other_name") or other)
    return {"ok": True, "key": idx.root_of(a), "pid": pid, "name": name}


@app.post("/api/people/unmerge")
def people_unmerge(request: Request, body: dict = Body(...)):
    """묶음 풀기(0.6.0): body {key: 떼어 낼 표기의 열쇠}. 그 표기를 지금 묶음에서 떼고 «묶지 않음»을 적는다(자동 묶기가 다시 잇지 않는다)."""
    if (bad := _guard(request)) is not None:
        return bad
    idx = people.index()
    key = str(body.get("key") or "")
    if key not in idx.root:
        raise HTTPException(400, "보관함에 없는 표기입니다")
    root = idx.root_of(key)
    if root == key and len(idx.keys_of(root)) < 2:
        raise HTTPException(400, "묶인 표기가 없습니다")
    if root == key:                       # 대표 열쇠를 떼려 하면: 나머지를 모두 떼는 것과 같다
        for k in idx.keys_of(root):
            if k != root:
                people.unmerge(k, idx.alias_text.get(k, ""))
    else:
        people.unmerge(key, idx.alias_text.get(key, ""))
    log.info("사람 묶음 풀기(손으로): %s", key)
    idx = people.index()
    return {"ok": True, "key": idx.root_of(root), "pid": idx.rep(idx.root_of(root))[0]}


@app.get("/api/person/{pid}")
def person(pid: int) -> dict:
    """사람 화면. 예전 칸(id·name·roles·albums·appears_on·compositions·has_photo·plays)은 그대로 두되 같은 사람(묶음)의
    모든 표기를 합쳐 센다. 0.6.0 새 칸은 app/people.py person_view: names(다른 표기)·members(묶인 표기)·ids·role_summary·
    sections(리더·참여·작곡·지휘·앙상블·제작)·collaborators·works·bio(받아 둔 약력만)·play_ids·apple(2단계 자리)."""
    p = db.row("SELECT * FROM people WHERE id = ?", (pid,))
    if not p:
        raise HTTPException(404, "사람이 없습니다")
    idx = people.index()
    root = people.root_of_pid(pid, idx)
    pids = idx.pids_of(root) if root else [pid]
    q = ",".join("?" * len(pids))
    rows = db.rows(
        "SELECT t.album_id, c.role, COUNT(*) n FROM credits c JOIN tracks t ON t.id = c.track_id "
        f"WHERE c.person_id IN ({q}) GROUP BY t.album_id, c.role", pids)
    roles: dict[str, int] = defaultdict(int)
    album_roles: dict[int, set] = defaultdict(set)
    for r in rows:
        roles[r["role"]] += r["n"]
        album_roles[r["album_id"]].add(r["role"])
    albs = db.rows(f"SELECT * FROM albums WHERE id IN ({','.join('?' * len(album_roles))}) ORDER BY year, title",
                   list(album_roles)) if album_roles else []
    main_albums, appears = [], []
    for a in albs:
        card = album_card(a) | {"roles": [ROLE_KO.get(x, x) for x in sorted(album_roles[a["id"]]) if x != "albumartist"]}
        (main_albums if "albumartist" in album_roles[a["id"]] else appears).append(card)
    works = db.rows(
        "SELECT DISTINCT t.id, t.title, t.duration, t.album_id, a.title album, a.album_artist artist FROM credits c "
        "JOIN tracks t ON t.id = c.track_id JOIN albums a ON a.id = t.album_id "
        f"WHERE c.person_id IN ({q}) AND c.role = 'composer' ORDER BY t.title COLLATE NOCASE LIMIT 300", pids)
    total_plays = db.row("SELECT COALESCE(SUM(t.play_count),0) n FROM tracks t WHERE t.id IN (SELECT c.track_id FROM credits c "
                         f"WHERE c.person_id IN ({q}))", pids)["n"]
    view = people.person_view(root, album_card, idx) if root else {}
    name = view.get("name") or p["name"]
    return {"id": pid, "name": name, "roles": [{"role": k, "role_ko": ROLE_KO.get(k, k), "count": v} for k, v in roles.items()],
            "albums": main_albums, "appears_on": appears, "compositions": works,
            "has_photo": _person_photo([name, *view.get("names", []), p["name"]]) is not None, "plays": total_plays} | \
        {k: v for k, v in view.items() if k != "name"}


def _track_rows(q: str, extra: str = "") -> list[dict]:
    """트랙 화면의 곡들(찾기 q 가 있으면 제목·아티스트·앨범에 든 것만). extra: 더 읽을 칸(«셔플 재생»의 경로, 0.5.7).
    형식 때문에 이 판에서 못 트는 곡에는 why 를 붙인다(화면이 흐리게 그린다)."""
    rows = db.rows("SELECT t.id, t.title, t.artist, t.duration, t.play_count, t.album_id, t.codec, a.title album, "
                   f"a.album_artist{extra} FROM tracks t JOIN albums a ON a.id = t.album_id ORDER BY t.title COLLATE NOCASE")
    if q:
        nq = norm(q)
        rows = [r for r in rows if nq in norm(r["title"]) or nq in norm(r["artist"]) or nq in norm(r["album"])]
    for r in rows:
        why = codec_note(r["codec"])
        if why:
            r["why"] = why
    return rows


@app.get("/api/tracks")
def tracks(q: str = "", offset: int = 0, limit: int = 200) -> dict:
    rows = _track_rows(q)
    return {"total": len(rows), "items": rows[offset: offset + limit]}


# 트랙 화면의 «셔플 재생»(0.5.7)이 대기열에 넣는 곡 수. 엔진에는 지금 곡과 다음 곡만 들어가지만,
# 대기열 화면은 곡을 다 그리고 대기열 파일(queue.json)에도 다 적는다. 100곡이면 7시간 안팎이라 한 번 듣기에 넉넉하다.
SHUFFLE_PICK = 100


def _library_pick(q: str, n: int | None = None) -> list[int]:
    """트랙 화면과 같은 기준(_track_rows)의 곡 가운데 틀 수 있는 것(형식·파일 — player.why_not)을 무작위로 n 곡 골라 곡 번호를 돌려준다.
    섞은 차례대로 보며 파일을 확인하므로 다 고르면 멈춘다(4천 곡을 다 열어 보지 않는다). 고른 뒤 같은 앨범·같은 아티스트가
    잇달아 나오지 않게 차례를 고친다(_spread)."""
    rows = _track_rows(q, ", t.path")
    random.shuffle(rows)
    n = n or SHUFFLE_PICK
    picked = []
    for r in rows:
        if not r.get("why") and player.why_not(r) is None:
            picked.append(r)
            if len(picked) >= n:
                break
    return [r["id"] for r in _spread(picked)]


def _spread(rows: list[dict]) -> list[dict]:
    """앞 곡과 앨범도 아티스트도 다른 곡을 남은 것 가운데 먼저 고른다. 그런 곡이 없으면 남은 차례 그대로(무작위) 잇는다."""
    who = lambda r: norm(r["artist"] or r["album_artist"] or "")
    out, left = [], list(rows)
    while left:
        last = out[-1] if out else None
        i = next((k for k, r in enumerate(left) if last is None or (
            r["album_id"] != last["album_id"] and (not who(r) or who(r) != who(last)))), 0)
        out.append(left.pop(i))
    return out


@app.get("/api/search")
def search(q: str = Query(..., min_length=1)) -> dict:
    nq = norm(q)
    if not nq:
        return {"albums": [], "people": [], "tracks": []}
    albs = [album_card(a) for a in db.rows("SELECT * FROM albums ORDER BY added_at DESC")
            if nq in norm(a["title"]) or nq in norm(a["album_artist"]) or nq in norm(a["catalog"]) or nq in norm(a["label"])]
    # 사람: 같은 사람(묶음)은 한 줄, 어느 표기로 찾아도 나온다. Discogs·MusicBrainz 참여만 있는 사람은 id 가 없다(0.5.0)
    ppl = people.search_people(lambda n: nq in norm(n))
    trs = tracks(q=q, limit=50)["items"]
    return {"albums": albs[:40], "people": ppl[:30], "tracks": trs}


@app.get("/api/history")
def history(limit: int = 300) -> list[dict]:
    """들은 곡. listened(실제로 들은 초)·length·ended('end'·'skip'·'stop')는 0.5.15 부터 — 예전 줄은 None."""
    rows = db.rows(
        "SELECT p.played_at, p.listened, p.length, p.ended, t.id, t.title, t.artist, t.album_id, a.title album, a.album_artist FROM plays p "
        "JOIN tracks t ON t.id = p.track_id JOIN albums a ON a.id = t.album_id ORDER BY p.played_at DESC LIMIT ?", (limit,))
    return rows


# ---------------------------------------------------------------- 보관함 참여자 채우기(0.6.0, 설정 › 라이브러리)
# 누를 때만 돈다. 아직 Discogs·MusicBrainz 저장본이 없는 음반을 곡 이야기 함수로 천천히 받는다(요청 간격·화면 먼저·5초 조용 구간 그대로).

@app.get("/api/people/harvest")
def people_harvest_state() -> dict:
    return people.harvest_state(cfg)


@app.post("/api/people/harvest")
def people_harvest_start(request: Request):
    if (bad := _guard(request)) is not None:
        return bad
    try:
        return people.harvest_start(cfg)
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.post("/api/people/harvest/stop")
def people_harvest_stop(request: Request):
    if (bad := _guard(request)) is not None:
        return bad
    people.harvest_stop()
    return people.harvest_state(cfg)


# ---------------------------------------------------------------- ECM 공식 정보 미리 받기(0.5.17, app/ecm.py)

@app.get("/api/ecm/status")
def ecm_status() -> dict:
    """설정 › 서비스의 한 줄: 보관함의 ECM 앨범 수와 받음·못 찾음·남음·한국어. 밖에 묻지 않는다."""
    return ecm.status()


@app.post("/api/ecm/fetch")
def ecm_fetch(request: Request):
    """«지금 받기»: 6시간을 기다리지 않고 한 바퀴 돈다(뒤 스레드). 이미 돌고 있으면 그대로 둔다."""
    if (bad := _guard(request)) is not None:
        return bad
    try:
        return ecm.fetch_now()
    except ValueError as e:
        raise HTTPException(400, str(e))


# ---------------------------------------------------------------- 내 음반 미리 받아 두기(0.5.20, app/prefill.py)

@app.get("/api/prefill/status")
def prefill_status() -> dict:
    """설정 › 서비스의 한 줄: 음반·곡마다 전체·받음·남음, 옮길 글의 수, 지금 하는 일. 밖에 묻지 않는다."""
    return prefill.status()


def _prefill_songs() -> list[dict]:
    """보관함 곡 전부, 음반 안의 차례대로. 곡 정보는 재생 때와 같은 꼴이다(_song_of — 저장 열쇠가 여기서 나온다)."""
    return [{"id": t["id"], "album_id": t["album_id"], "song": _song_of(t)}
            for t in db.rows(f"{_SONG_SQL} WHERE t.album_id IS NOT NULL ORDER BY t.album_id, t.disc, t.track_no, t.path")]


def _prefill_rep(album_id: int) -> dict | None:
    """음반 걸음에서 그 음반을 대신할 곡. 이미 들어 받아 둔 것이 있는 곡이면 다시 묻지 않아도 된다:
    위키백과 음반 번호(MusicBrainz)가 있는 곡 → 받아 둔 Discogs 가 있는 곡 → 첫 곡."""
    songs = [s for s in (_song_of(t) for t in db.rows(
        f"{_SONG_SQL} WHERE t.album_id = ? ORDER BY t.disc, t.track_no, t.path", (album_id,))) if s["title"]]
    keyed = [(s, story.song_key(s)) for s in songs]
    for has in (lambda k: ((story._get("mb", k) or {}).get("album") or {}).get("rg"),
                lambda k: (story._get("discogs", k) or {}).get("found")):
        for s, k in keyed:
            if has(k):
                return s
    return songs[0] if songs else None


def _prefill_others() -> str:
    """미리 받아 두기가 비켜야 할 다른 뒤 일. 음량 재기는 재생 중에 쉬므로(paused) 실제로 재는 동안만."""
    if people._harvest["running"]:
        return "people"
    if loudness._job["running"] and not loudness._job["paused"]:
        return "loudness"
    return "" if not ecm._run["running"] else "ecm-search" if ecm._run["phase"] == "search" else "ecm"


# 음량 재기(0.5.15, app/loudness.py): 누를 때만. 소리가 나는 동안·레이트를 맞추는 동안·훑는 동안은 쉰다
def _loudness_busy() -> str:
    if library_missing():
        return DISK_MISSING
    if scanner.STATE.running:
        return "음원 폴더를 읽는 중"
    if amd.sw["on"]:
        return "장치 레이트를 맞추는 중"
    return "재생 중" if _sounding() else ""


@app.get("/api/loudness")
def loudness_state() -> dict:
    return loudness.state()


@app.post("/api/loudness/start")
def loudness_start(request: Request):
    if (bad := _guard(request)) is not None:
        return bad
    try:
        return loudness.start(_loudness_busy)
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.post("/api/loudness/stop")
def loudness_stop(request: Request):
    if (bad := _guard(request)) is not None:
        return bad
    loudness.stop()
    return loudness.state()


@app.post("/api/rescan")
def rescan(full: bool = False) -> dict:
    if not cfg.library_root:   # 빈 경로를 훑으면 서버가 도는 폴더를 읽는다
        raise HTTPException(400, "음원 폴더가 아직 정해지지 않았습니다. 설정 › 저장장치에서 정합니다")
    if not scanner.STATE.running:
        threading.Thread(target=scanner.scan, args=(cfg.library_root, full, cfg.library_layout), daemon=True).start()
        time.sleep(0.2)
    return scanner.STATE.as_dict()


@app.get("/api/scan")
def scan_state() -> dict:
    return scanner.STATE.as_dict()


# ================================================================ 그림

def _art_response(src: str | Path | None, size: int):
    with media.asking():           # 표지 미리 만들기(app/artfill.py)가 차례를 넘긴다
        p = media.image(str(src), size, cfg.cache_dir) if src else None
    if not p:
        raise HTTPException(404, "그림 없음")
    return FileResponse(p, media_type="image/jpeg", headers={"Cache-Control": "public, max-age=604800"})


@app.get("/api/art/album/{album_id}")
def art_album(album_id: int, size: int = 400):
    a = db.row("SELECT cover FROM albums WHERE id = ?", (album_id,))
    return _art_response(a and a["cover"], size)


@app.get("/api/art/person/{pid}")
def art_person(pid: int, size: int = 1200):
    p = db.row("SELECT name FROM people WHERE id = ?", (pid,))
    if not p:
        return _art_response(None, size)
    idx = people.index()           # 같은 사람(묶음)의 다른 표기 폴더에 사진이 있을 수 있다(0.5.0)
    root = people.root_of_pid(pid, idx)
    return _art_response(_person_photo([p["name"], *(idx.names(root) if root else [])]), size)


# ================================================================ 재생

def rate_label(rate) -> str:
    """44100 → «44.1k», 96000 → «96k» (엔진의 rateLabel 과 같은 꼴)."""
    try:
        k = float(rate) / 1000
    except (TypeError, ValueError):
        return ""
    if not k:
        return ""
    return f"{int(k)}k" if k == int(k) else f"{k:.3f}".rstrip("0").rstrip(".") + "k"


def _short_name(name: str) -> str:
    """화면 한 줄에 쓸 장치 이름: 끝의 괄호 설명은 뗀다(«가짜 Px8 S2 USB(실기에서 읽은 형식 목록)» → «가짜 Px8 S2 USB»)."""
    return re.sub(r"\s*\([^()]*\)\s*$", "", name or "").strip() or (name or "")


_REASON_RESAMPLE = re.compile(r"장치가 (\S+) 를 받지 않음 → (\S+) 로 리샘플")
_REASON_BITS = re.compile(r"장치 물리 형식 «([^»]*)»: 원본 (\d+)비트를 다 싣지 못함")
_REASON_DEVRATE = re.compile(r"장치 레이트 «([^»]*)»: 보내는 레이트 «([^»]*)» 와 다름")
_REASON_ENC = re.compile(r"IOProc 형식 «([^»]*)»: (\d+)비트까지만 정확, 원본은 (\d+)비트")


def short_reason(reason: str, dev_bits: int | None = None) -> str:
    """엔진의 «비트 퍼펙트 아님» 까닭 한 줄을 재생 막대에 쓸 짧은 말로. 모르는 꼴이면 엔진 말 그대로."""
    r = reason.removeprefix("비트 퍼펙트 아님: ").strip()
    if m := _REASON_RESAMPLE.search(r):
        return f"장치가 {m.group(1)} 를 받지 않음 → {m.group(2)} 로 바꿔 보냄"
    if m := _REASON_BITS.search(r):
        bits = dev_bits or (re.search(r"(\d+)비트", m.group(1)) or [None, "?"])[1]
        at = re.search(r"(\d[\d.]*k)\b", m.group(1))
        return f"장치가 {at.group(1) + ' 에서 ' if at else ''}{bits}비트만 받음 → {m.group(2)}비트 원본을 {bits}비트로 보냄"
    if m := _REASON_DEVRATE.search(r):
        return f"장치 레이트가 {m.group(1)} → macOS 가 {m.group(2)} 를 바꿔 넣음"
    if m := _REASON_ENC.search(r):
        return f"엔진 출력 형식 {m.group(1)} → {m.group(2)}비트까지만 그대로"
    if r.startswith("소리 처리 켜짐"):
        return dsp_reason(r)
    if r.startswith("DSP 켜짐"):
        return "소리 처리(DSP)가 켜져 있음"
    if r.startswith("hog(독점)를 얻지 못함"):
        return "장치를 혼자 쓰지 못함(다른 앱 소리가 섞일 수 있음)"
    return r


_DSP_NAMES = ((re.compile(r"^Parametric EQ$"), "EQ"), (re.compile(r"^Crossfeed\s*(.*)$"), "크로스피드 {0}"),
              (re.compile(r"^Headroom\s*(.*)$"), "헤드룸 {0}"))


def dsp_reason(reason: str, settings_now: dict | None = None) -> str:
    """엔진의 «소리 처리 켜짐: Parametric EQ, Headroom −3dB» → «소리 처리 켜짐(EQ 5대역, 헤드룸 −3dB)».
    엔진이 지금 가진 설정(status 의 dsp_detail.settings)을 알면 대역 수까지 그것으로 쓴다. 모르면 엔진의 이름을 우리말로 옮긴다."""
    if settings_now:
        text = dspmod.summary(dspmod.lenient(settings_now))
        if text:
            return f"소리 처리 켜짐({text})"
    names = [x.strip() for x in reason.split(":", 1)[-1].split(",") if x.strip()]
    out = []
    for n in names:
        for pat, ko in _DSP_NAMES:
            if m := pat.match(n):
                out.append(ko.format(*m.groups()).strip())
                break
        else:
            out.append(n)
    return f"소리 처리 켜짐({', '.join(out)})" if out else "소리 처리 켜짐"


def main_reason(reasons: list[str]) -> str | None:
    """재생 막대 한 줄에 쓸 까닭 하나: 소리 처리·음량 맞추기(사람이 켠 것) > 리샘플 > 장치 물리 형식(비트) > 엔진 출력 형식 > 나머지 차례."""
    for mine in ("소리 처리 켜짐", "음량 맞추기"):
        if hit := next((r for r in reasons if r.startswith(mine)), None):
            return hit
    for pat in (_REASON_RESAMPLE, _REASON_BITS, _REASON_ENC):
        hit = next((r for r in reasons if pat.search(r)), None)
        if hit:
            return hit
    return reasons[0] if reasons else None


def signal_view(snap: dict, t: dict | None) -> dict:
    """신호 경로(소스 → 엔진 → 장치)와 재생 막대의 비트 퍼펙트 한 줄. 값은 모두 엔진 status 에서 온다."""
    st = snap.get("status") or {}
    dev = st.get("device") or {}
    src = st.get("source_format") or {}
    df = st.get("device_format") or {}
    phys = df.get("physical") or {}
    tr = st.get("track") or {}
    name = dev.get("name") or cfg.output_device_name or ""
    short = _short_name(name)
    mine = snap.get("engine_track")
    codec = {"flac": "FLAC", "alac": "ALAC"}.get(src.get("codec") or "", (t or {}).get("codec") or (src.get("codec") or "").upper())
    source = {"codec": codec, "rate": src.get("sample_rate"), "bits": src.get("bits_per_sample"),
              "channels": src.get("channels"),
              "label": " ".join(x for x in (rate_label(src.get("sample_rate")), f"{src['bits_per_sample']}bit"
                                            if src.get("bits_per_sample") else "", codec) if x)} if mine and src else None
    dev_bits = phys.get("bits_per_channel")
    device = {"name": name, "short": short, "uid": dev.get("uid"), "fake": engine.fake,
              "nominal_rate": df.get("nominal_rate"), "bits": dev_bits, "physical": phys.get("label"),
              "label": " ".join(x for x in (rate_label(df.get("nominal_rate") or phys.get("sample_rate")),
                                            f"{dev_bits}bit" if dev_bits else "") if x),
              "encoding": df.get("ioproc_encoding"), "hog": df.get("hog_owned_by_us"), "mixing": df.get("mixing"),
              "volume": df.get("volume") or []} if mine and df else ({"name": name, "short": short, "uid": dev.get("uid"),
                                                                       "fake": engine.fake} if name else None)
    bp = st.get("bit_perfect") if mine else None
    reasons = list(st.get("not_bit_perfect_reasons") or []) if mine else []
    state = snap.get("state")
    dsp_now = (st.get("dsp_detail") or {}).get("settings")

    def why_short(r: str) -> str:
        return dsp_reason(r, dsp_now) if r.startswith("소리 처리 켜짐") else short_reason(r, dev_bits)
    if not snap.get("device_set"):
        kind, line = "warn", "출력 장치를 고르지 않았습니다 — 설정 › 오디오"
    elif not snap.get("connected"):
        kind, line = "bad", "재생 엔진에 연결되지 않았습니다"
    elif mine and state == "paused" and st.get("released"):
        sec = st.get("release_after_pause_sec")
        kind, line = "idle", (f"일시정지가 {sec:g}초 넘어 장치를 놓았습니다 — 재생을 누르면 다시 잡습니다" if isinstance(sec, (int, float))
                              else "일시정지가 길어 장치를 놓았습니다 — 재생을 누르면 다시 잡습니다")
    elif mine and bp is True and source and device:
        kind, line = "ok", f"비트 퍼펙트 · {source['label']} → {short} {device['label']}".rstrip()
    elif mine and bp is False:
        why = main_reason(reasons)
        kind, line = "warn", f"비트 퍼펙트 아님 · {why_short(why) if why else '까닭을 모름'}"
    elif state in ("playing", "paused"):
        kind, line = "idle", f"→ {short}"
    else:
        kind, line = "idle", f"멈춤 · 출력 {short or cfg.output_device_name or '장치'}"
    return {"bit_perfect": bp, "reasons": reasons, "short_reasons": [why_short(r) for r in reasons],
            "line": line, "kind": kind, "source": source, "device": device,
            "resampled": bool(tr.get("resampled")) if mine else False, "output_rate": tr.get("output_rate") if mine else None,
            "resampler_note": tr.get("resampler_note") if mine else None,
            "warnings": list(st.get("warnings") or []), "notes": list(st.get("notes") or [])}


@app.get("/api/now")
def now() -> dict:
    """지금 상태. source: library(내장 음원 — 재생 엔진) · applemusic(Music 앱 → 기본 출력 장치, 0.2.0).
    Apple Music 이 소스면 state·position·duration·signal 이 Music 앱의 것이고, 엔진 상태는 engine.state 에 있다."""
    out = _now_lib()
    out["engine"]["state"] = out["state"]
    out["source"] = "library"
    out["am_ready"] = apple_music_ready()
    out["am_list_rev"], out["am_album_rev"] = amstore.list_rev(), amstore.rev()
    if amd.source == "applemusic" and out["am_ready"]:
        try:
            _now_am(out)
        except Exception:
            log.exception("Apple Music 지금 곡을 읽지 못했습니다")
        said = am_auto.notice_text()     # 추천 이어 듣기가 Music 앱에 추천 곡을 틀었다(0.5.14)
        if said:
            out["notice"] = said
    out["list"] = conductor.view()       # 나만의 재생목록(0.5.16)이 이어지는 동안: {id, name, index, total, item_id, repeat, shuffle, next}
    if said := conductor.notice_text():
        out["notice"] = said
    try:
        out["volume"] = devvol.view()          # 장치 볼륨(0.4.0): 화면의 볼륨 막대가 1초마다 따라간다
    except Exception:
        log.exception("장치 볼륨을 읽지 못했습니다")
        out["volume"] = {"available": False, "why": "장치 볼륨을 읽지 못했습니다", "path": None}
    return out


# ================================================================ 장치 볼륨 (0.4.0, app/devvolume.py)
# 장치 볼륨 — 헤드폰·DAC 안에서 줄이는지 macOS 가 소리를 줄여 보내는지는 알 수 없다(0.5.4 고쳐 적음). 바꾸는 요청은 이 화면에서 온 JSON 만 받는다(_guard, 소리 처리와 같은 방식).
# 거절하면 detail 에 {text, code, …}: 한 번에 올리는 폭을 넘으면 code volume_step_too_large 와 current·max_allowed·max_step_up.

def _vol_call(request: Request, fn, *a):
    if (blocked := _guard(request)) is not None:
        return blocked
    try:
        return fn(*a)
    except devvolume.Refused as e:
        raise HTTPException(e.status, e.detail()) from None


@app.get("/api/volume")
def volume_get() -> dict:
    return devvol.view()


@app.post("/api/volume")
def volume_set(request: Request, body: dict = Body(...)):
    """{value: 0~1} — 장치 볼륨. 답: {ok, path(engine|coreaudio), requested, before, volume(다시 읽은 실제 값), changed, notes}."""
    return _vol_call(request, devvol.set, body.get("value"))


@app.post("/api/volume/mute")
def volume_mute(request: Request, body: dict = Body(...)):
    """{on: true|false} — 장치 음소거. 답은 /api/volume 과 같은 꼴(requested_mute)."""
    return _vol_call(request, devvol.mute, body.get("on"))


def _now_lib() -> dict:
    snap = player.snapshot()
    tid = snap["current_track_id"]
    track = album = t = None
    if tid:
        t = db.row("SELECT * FROM tracks WHERE id = ?", (tid,))
        if t:
            track = {"id": t["id"], "title": t["title"], "artist": t["artist"], "duration": t["duration"],
                     "format": fmt_of(t), "codec": t["codec"], "sample_rate": t["sample_rate"],
                     "bit_depth": t["bit_depth"], "channels": t["channels"], "loudness": loudness.track(t["id"])}
            a = db.row("SELECT * FROM albums WHERE id = ?", (t["album_id"],))
            album = album_card(a) if a else None
    # 곡 서랍(app/songstore.py): 지금 곡을 알려 준다(곡이 시작하고 5초 동안은 밖에 묻지 않는다 — 위치도 함께 알린다).
    try:
        if track:
            songstore.seen(_track_song(track["id"]), position=snap.get("position"))
    except Exception:
        log.exception("곡 서랍에 알리지 못했습니다")
    st = snap.get("status") or {}
    sig = signal_view(snap, t)
    if track:       # 엔진이 이 곡에 건 이득(음량 맞추기, dB). 없으면 0
        track["gain_db"] = _gain_now(snap)
    snap.pop("status")
    if snap.get("duration") is None and track:
        snap["duration"] = track["duration"]     # 엔진에 아직(또는 이미) 없는 곡: 보관함의 길이
    devname = cfg.output_device_name or ((sig.get("device") or {}).get("name") or "")
    return {**snap, "track": track, "album": album, "signal": sig,
            "device": {"set": snap["device_set"], "uid": cfg.output_device, "name": devname, "short": _short_name(devname),
                       "fake": engine.fake},
            "engine": {"underruns": st.get("underruns"), "last_rate_switch_ms": st.get("last_rate_switch_ms"),
                       "decoder_state": st.get("decoder_state"), "buffered_frames": st.get("buffered_frames"),
                       "last_error": st.get("last_error"), "fake": engine.fake, "pid": st.get("engine_pid") or engine.pid(),
                       "version": st.get("engine_version"), "started_at": st.get("engine_started_at"),
                       "device_held": st.get("device_held"), "released": bool(st.get("released")),
                       "release_after": st.get("release_after_pause_sec"), "release_after_set": engine.want_release(),
                       "release_pending": bool(st) and not engine.flags_ok(st),
                       "recovery": recovery_view(st.get("recovery"), st.get("engine_pid")),
                       "gave_up": engine.gave_up},
            # 소리 처리(4단계, app/dsp.py). on: 처리가 걸려 있어야 하나(우리 설정), items: 엔진이 지금 켠 블록(엔진 status)
            "dsp": {"on": dspm.on(), "set": dspm.state()["on"], "bypass": dspm.bypass, "summary": summary_now(st),
                    "items": list(st.get("dsp") or []), "clipped": (st.get("dsp_detail") or {}).get("clipped_samples") or 0,
                    "applies": True},
            "library": {"root": cfg.library_root, "missing": library_missing()},
            "story_rev": songstore.rev(), "spectrum": bool(cfg.show_spectrum and media.ffmpeg_path())}


def summary_now(st: dict) -> str:
    """엔진이 지금 가진 체인의 요약(«EQ 5대역, 헤드룸 −3dB»). 처리기가 없으면 빈 글."""
    if not st.get("dsp"):
        return ""
    return dspmod.summary(dspmod.lenient((st.get("dsp_detail") or {}).get("settings") or {}))


def recovery_view(rec, pid=None) -> dict | None:
    """엔진이 켤 때 지난번 비정상 종료(kill -9·충돌)의 상태 파일을 보고 장치를 되돌린 결과(status 의 recovery).
    화면은 key 마다 한 번 알리고 엔진 창에는 접어 둔다."""
    if not isinstance(rec, dict):
        return None
    restored, errors = list(rec.get("restored") or []), list(rec.get("errors") or [])
    left = list(rec.get("left_alone") or [])
    if errors:
        text = f"지난번 비정상 종료 뒤 장치를 다 되돌리지 못했습니다: {'; '.join(map(str, errors))}"
    elif restored:
        text = f"지난번 비정상 종료 뒤 장치를 되돌렸습니다: {', '.join(map(str, restored))}"
    else:
        text = f"지난번 비정상 종료 뒤 장치를 살폈습니다: {rec.get('summary') or '되돌릴 것 없음'}"
    return {"key": f"{pid or ''}-{rec.get('previous_pid') or ''}-{rec.get('at') or ''}", "text": text, "ok": not errors,
            "device": rec.get("device_name") or rec.get("device_uid") or "", "at": rec.get("at"),
            "detail": [*map(str, restored), *map(str, left), *map(str, errors), *map(str, rec.get("notes") or [])]}


@app.get("/api/spectrum/{track_id}")
def spectrum_get(track_id: int):
    """곡의 스펙트럼(app/spectrum.py). 아직 계산 중이면 202, 만들 수 없으면 404."""
    t = db.row("SELECT id, path, duration FROM tracks WHERE id = ?", (track_id,)) if cfg.show_spectrum else None
    state, path = spectrum.get(dict(t)) if t else ("none", None)
    if state == "ready":
        return FileResponse(path, media_type="application/octet-stream", headers={"Cache-Control": "private, max-age=86400"})
    if state == "pending":
        return Response(status_code=202)
    raise HTTPException(404, "스펙트럼이 없습니다")


@app.get("/api/output/devices")
def output_devices() -> dict:
    """엔진이 아는 출력 장치(설정 › 오디오에서 고른다). 장치를 바꾸지 않고 읽기만 한다."""
    try:
        devs = engine.devices()
    except EngineError as e:
        return {"ok": False, "detail": f"재생 엔진에 묻지 못했습니다: {e}", "devices": [], "selected": cfg.output_device,
                "selected_name": cfg.output_device_name, "fake": engine.fake}
    out = []
    for d in devs:
        if not isinstance(d, dict) or not d.get("uid"):
            continue
        hog = d.get("hog") or {}
        out.append({"uid": d["uid"], "name": d.get("name") or d["uid"], "manufacturer": d.get("manufacturer") or "",
                    "transport": d.get("transport") or "", "rates": d.get("available_sample_rates") or [],
                    "channels": d.get("output_channels"), "is_default": bool(d.get("is_default_output")),
                    "hog_pid": hog.get("pid") if isinstance(hog, dict) and hog.get("pid", -1) not in (-1, None) else None,
                    "hog_by": hog.get("process_name") if isinstance(hog, dict) else None,
                    "fake": bool(d.get("fake"))})
    return {"ok": True, "devices": out, "selected": cfg.output_device, "selected_name": cfg.output_device_name,
            "fake": engine.fake}


def _set_output_device(uid: str) -> None:
    """설정 › 오디오에서 출력 장치를 골랐다: 이름을 함께 적어 두고, 틀던 곡이 있으면 새 장치로 같은 자리부터 잇는다."""
    name = ""
    if uid:
        try:
            name = next((d.get("name") or "" for d in engine.devices() if isinstance(d, dict) and d.get("uid") == uid), "")
        except EngineError:
            name = ""
    try:
        config.save({"output_device_name": name})
    except OSError as e:
        log.warning("출력 장치 이름을 적어 두지 못했습니다: %s", e)
    cfg.output_device_name = name
    config.mark_running("output_device_name", name)
    log.info("출력 장치: %s", name or uid or "고르지 않음")
    amd.forget_device()
    try:
        dspm.device_changed()        # 그 장치의 마지막 소리 처리(없으면 꺼짐)를 엔진에 — 곡을 다시 넣기 전에
    except dspmod.Bad as e:
        log.warning("%s", e)
    player.device_changed()


def _play_call(fn, *a):
    try:
        return fn(*a)
    except PlayerError as e:
        raise HTTPException(400, str(e))
    except EngineDown as e:
        player.wake()                 # 감시가 엔진을 다시 띄운다
        raise HTTPException(503, f"재생 엔진에 닿지 않습니다: {e}")
    except EngineError as e:
        raise HTTPException(503, f"재생 엔진이 거절했습니다: {e}")


@app.get("/api/queue")
def queue() -> dict:
    ids = player.queue_ids()
    if not ids:
        return {"items": [], "current_index": None}
    q = ",".join("?" * len(set(ids)))
    by = {r["id"]: r for r in db.rows(
        f"SELECT t.id, t.title, t.artist, t.duration, t.album_id, t.codec, t.path, a.title album, a.album_artist FROM tracks t "
        f"JOIN albums a ON a.id = t.album_id WHERE t.id IN ({q})", list(set(ids)))}
    missing = library_missing()
    items = []
    for n, i in enumerate(ids):
        if i not in by:
            continue
        r = dict(by[i])
        why = DISK_MISSING if missing else player.why_not(r, check_file=False)
        r.pop("path", None)
        r.pop("codec", None)
        items.append(r | {"index": n} | ({"why": why} if why else {}))
    return {"items": items, "current_index": player.current}


@app.post("/api/queue/{what}")
def queue_edit(what: str, body: dict = Body(default={})) -> dict:
    """대기열 손질: clear(다음 곡 모두 지우기) · shuffle(다음 곡 섞기) · remove(한 곡 빼기, body: {index}).
    지금 나오는 곡은 그대로 둔다."""
    if what == "clear":
        if amd.source != "applemusic":
            conductor.clear("대기열을 지움")
        player.clear_upcoming()
    elif what == "shuffle":
        player.shuffle_upcoming()
    elif what == "remove":
        _play_call(player.remove, int(body.get("index", -1)))
        if not player.queue_ids() and amd.source != "applemusic":
            conductor.clear("대기열이 비었음")
    else:
        raise HTTPException(404, "모르는 명령입니다")
    return queue()


def _playable_ids(ids: list[int]) -> tuple[list[int], dict[int, str]]:
    """틀 수 있는 곡만 남긴다(형식·파일). 뺀 곡과 그 까닭도 돌려준다."""
    if not ids:
        return [], {}
    rows = {r["id"]: r for r in db.rows(f"SELECT * FROM tracks WHERE id IN ({','.join('?' * len(set(ids)))})", list(set(ids)))}
    keep, out = [], {}
    for i in ids:
        why = player.why_not(rows.get(i))
        if why:
            out[i] = why
        else:
            keep.append(i)
    return keep, out


@app.post("/api/play")
def play(body: dict = Body(...)) -> dict:
    """body: {album_id | track_ids | person_id | library}, start_track_id?, mode: now|next|queue, shuffle?
    library(트랙 화면의 «셔플 재생»): 서버가 보관함에서(q 가 있으면 그 찾기 결과 안에서) 틀 수 있는 곡을 무작위로 고른다.
    이 판에서 못 트는 곡(DSD·APE·손실 압축 등)과 파일이 없는 곡은 대기열에 넣지 않는다."""
    if library_missing():
        raise HTTPException(400, f"{DISK_MISSING}. 디스크를 붙인 뒤 다시 눌러 주세요")
    ids: list[int] = []
    picked = False
    if body.get("album_id"):
        ids = [r["id"] for r in db.rows("SELECT id FROM tracks WHERE album_id = ? ORDER BY disc, track_no, path",
                                         (body["album_id"],))]
    elif body.get("person_id"):
        ids = [r["id"] for r in db.rows(
            "SELECT DISTINCT t.id FROM tracks t JOIN credits c ON c.track_id = t.id JOIN albums a ON a.id = t.album_id "
            "WHERE c.person_id = ? ORDER BY a.year, a.id, t.disc, t.track_no", (body["person_id"],))]
    elif body.get("track_ids"):
        ids = [int(x) for x in body["track_ids"]]
    elif body.get("library"):
        q = str(body.get("q") or "").strip()[:200]
        ids, picked = _library_pick(q), True
        if not ids:
            raise HTTPException(400, f"«{q}» 찾기 결과에 틀 수 있는 곡이 없습니다" if q else "보관함에 틀 수 있는 곡이 없습니다")
        log.info("트랙 셔플 재생: %s %d곡을 대기열에 넣음", f"«{q}» 찾기 결과에서" if q else "보관함 전체에서", len(ids))
    if not ids:
        raise HTTPException(400, "틀 곡이 없습니다")
    start_id = body.get("start_track_id")
    ids, skipped = _playable_ids(ids)
    if start_id in skipped:
        raise HTTPException(400, f"이 곡은 틀 수 없습니다: {skipped[start_id]}")
    if not ids:
        raise HTTPException(400, f"틀 수 있는 곡이 없습니다: {next(iter(skipped.values()))}" if skipped else "틀 곡이 없습니다")
    if skipped:
        log.info("못 트는 곡 %d개는 대기열에 넣지 않음", len(skipped))
    if body.get("shuffle") and not picked:          # 고른 곡은 이미 섞였고 앨범·아티스트를 흩어 두었다
        random.shuffle(ids)
    mode = body.get("mode", "now")
    note = None
    if mode == "now":
        start = ids.index(start_id) if start_id in ids else 0
        conductor.interrupt()
        note = _lib_take()
        _play_call(player.play_tracks, ids, start)
    else:
        conductor.wait()                  # 재생목록이 다음 토막을 넣는 중이면 그 뒤에 더한다
        _play_call(player.enqueue, ids, mode == "next")
    return now() | ({"skipped": len(skipped)} if skipped else {}) | ({"note": note} if note else {})


@app.post("/api/control/{action}")
def control(action: str) -> dict:
    """재생 막대의 단추. Apple Music 이 소스면 Music 앱에 보낸다. stop 은 늘 재생 엔진을 멈추고 장치를 놓는다(엔진 상태판의 단추)."""
    fn = {"toggle": player.toggle, "stop": player.stop, "next": player.next, "previous": player.previous}.get(action)
    if not fn:
        raise HTTPException(404)
    if action == "stop":
        conductor.interrupt()
    elif conductor.starting():            # 재생목록이 다음 토막을 틀러 가는 몇 초: 누른 것을 앞 토막에 보내지 않는다
        return now()
    elif action == "next" and _list_next():
        return now()
    if amd.source == "applemusic" and apple_music_ready():
        if action != "stop":
            return _am_control(action)
        am_auto.touch()
        if not amd.press("stop"):            # 멈춤: Apple Music 을 일시정지하고, 엔진도 멈춰 둔다(엔진 상태판의 단추)
            try:
                music.command("pause")
                music.forget()
            except Exception as e:
                log.warning("Apple Music 을 세우지 못했습니다: %s", str(e)[:200])
    note = None
    if action != "stop" and not (action == "toggle" and player.snapshot().get("state") == "playing"):
        note = _lib_take(_list_local())   # 엔진이 소리를 내기 시작한다: Music 이 나오고 있으면 세운다
    _play_call(fn)
    return now() | ({"note": note} if note else {})


@app.post("/api/seek")
def seek(body: dict = Body(...)) -> dict:
    if amd.source == "applemusic" and apple_music_ready():
        am_auto.touch(seek=float(body.get("position", 0)))
        _apple_music_call(music.seek, float(body.get("position", 0)))
        return now()
    _play_call(player.seek, float(body.get("position", 0)))
    return now()


@app.post("/api/jump")
def jump(body: dict = Body(...)) -> dict:
    conductor.interrupt()
    note = _lib_take(_list_local())
    _play_call(player.jump, int(body.get("index", 0)))
    return now() | ({"note": note} if note else {})


@app.get("/api/transitions")
def transition_log(n: int = 30) -> dict:
    """곡 넘김 기록: 곡 사이를 엔진이 어떻게 이었는지(틈 없이·레이트 바꿈·다시 넣음)와 언더런."""
    return {"summary": transitions.summary(), "items": transitions.recent(max(1, min(n, 300)))}


# ================================================================ 소리 처리 (4단계, 0.3.0, app/dsp.py)
# 설정 › «소리 처리» 탭과 재생 화면의 «소리 처리» 시트가 같은 길을 쓴다. 계산은 재생 엔진(dsp_set·dsp_response)이 한다.
# 출력 장치마다 따로(data/dsp.json). 바꾸는 요청은 이 화면에서 온 JSON 만 받는다(_guard).

DSP_AM_NOTE = "Apple Music 에는 아직 걸리지 않습니다 — 내장 음원에만"


def _gain_now(snap: dict | None = None) -> float:
    """엔진이 지금 곡에 건 이득(음량 맞추기, dB). 없으면 0."""
    snap = snap or player.snapshot()
    return float((((snap.get("status") or {}).get("track") or {}).get("gain_db") or 0) if snap.get("engine_track") else 0)


def _engine_has_gain() -> bool:
    """돌고 있는 엔진이 곡 이득을 아는 판(0.5.0)인가. «다시 켜기»는 돌던 엔진을 그대로 두므로 옛 판일 수 있다. 모르면 그렇다고 본다."""
    m = re.match(r"(\d+)\.(\d+)", str(engine.info.get("engine_version") or ""))
    return not m or (int(m[1]), int(m[2])) >= (0, 5)


def _dsp_view() -> dict:
    out = dspm.view(dspm.engine_dsp())
    am = amd.source == "applemusic" and apple_music_ready()
    gain = 0.0 if am else _gain_now()
    out["level"] = {"on": bool(cfg.loudness_match), "target": loudness.TARGET, "now_db": gain, "engine_ok": _engine_has_gain()}
    if gain and out["result"].get("bit_perfect"):       # 소리 처리는 꺼져 있어도 이 곡은 낮춰서 나간다
        out["result"] = {"text": out["result"]["text"].replace("비트 퍼펙트", f"음량 맞추기 {dspmod._fmt(gain)}dB만 걸림"),
                         "kind": "warn", "bit_perfect": False}
    out |= {"applies": not am, "am_note": DSP_AM_NOTE if am else None, "connected": player.connected, "fake": engine.fake}
    return out


def _dsp_call(request: Request, fn, *a, **kw):
    if (blocked := _guard(request)) is not None:
        return blocked
    try:
        res = fn(*a, **kw)
    except dspmod.Bad as e:
        raise HTTPException(400, str(e))
    out = _dsp_view()
    note = res.get("note") if isinstance(res, dict) else res
    if isinstance(res, dict):
        out["imported"] = res
    if note:
        out["note"] = note
    return out


def _dsp_body(body) -> dict:
    if not isinstance(body, dict):
        raise HTTPException(400, "JSON 객체를 보내 주세요")
    return body


@app.get("/api/dsp")
def dsp_get() -> dict:
    """지금 출력 장치의 소리 처리: 큰 스위치·체인·프리셋·결과 한 줄·엔진이 가진 처리(클립 수·자동 헤드룸 제안)."""
    return _dsp_view()


@app.post("/api/dsp")
def dsp_set(request: Request, body: dict = Body(...)):
    """{on?, chain?} — 체인은 통째로(app/dsp.py normalize 로 검사). 바로 엔진에 보낸다(꺼짐이면 빈 체인)."""
    b = _dsp_body(body)
    return _dsp_call(request, dspm.set, on=b.get("on"), chain=b.get("chain") if "chain" in b else None)


@app.post("/api/dsp/bypass")
def dsp_bypass(request: Request, body: dict = Body(...)):
    """«처리 끄고 듣기»(A/B): 켜 있는 동안 엔진에는 빈 체인(비트 퍼펙트). 설정은 그대로, 저장하지 않는다."""
    return _dsp_call(request, dspm.set_bypass, bool(_dsp_body(body).get("on")))


@app.post("/api/dsp/level")
def dsp_level(request: Request, body: dict = Body(...)):
    """{on} — «음량 맞추기»를 켜고 끈다(설정 › 오디오의 같은 칸). 다음에 새로 트는 곡부터 걸린다."""
    if (blocked := _guard(request)) is not None:
        return blocked
    if not isinstance(body.get("on"), bool):
        raise HTTPException(400, "켜고 끄기만 받습니다")
    ctx = {"local": access.is_local_client(_client(request)), "who": _client(request)}
    code, out = settings.write(cfg, {"loudness_match": body["on"]}, SETTING_HOOKS, ctx)
    return _dsp_view() if code == 200 else JSONResponse(out, status_code=code)


@app.post("/api/dsp/clips/clear")
def dsp_clips_clear(request: Request):
    """클립 수를 0으로(엔진은 같은 체인을 다시 받으면 0으로 둔다 — 처리기를 바꿔 끼워 딸깍 소리가 날 수 있다)."""
    return _dsp_call(request, dspm.clear_clips)


@app.post("/api/dsp/preset")
def dsp_preset(request: Request, body: dict = Body(...)):
    """{action: save|load|delete|duplicate, name, new_name?} — 지금 출력 장치의 프리셋."""
    b = _dsp_body(body)
    return _dsp_call(request, dspm.preset, str(b.get("action") or ""), b.get("name"), b.get("new_name"))


@app.post("/api/dsp/import")
def dsp_import(request: Request, body: dict = Body(...)):
    """{text, name?} — JSON(이 앱의 내보내기·체인) 또는 «Filter 1: ON PK Fc 1000 Hz Gain -3.0 dB Q 1.41» 꼴 텍스트."""
    b = _dsp_body(body)
    name = b.get("name")
    return _dsp_call(request, dspm.import_any, b.get("text"), name if isinstance(name, str) and name.strip() else None)


@app.get("/api/dsp/export")
def dsp_export(request: Request):
    """지금 출력 장치의 체인과 프리셋을 JSON 파일로(가져오기로 다시 넣을 수 있다)."""
    if (blocked := _guard_read(request)) is not None:
        return blocked
    from urllib.parse import quote
    name = f"75-소리처리-{dspm.state().get('name') or cfg.output_device_name or '장치'}.json"
    return JSONResponse(dspm.export(), headers={
        "Content-Disposition": f"attachment; filename=\"75-dsp.json\"; filename*=UTF-8''{quote(name)}"})


@app.post("/api/dsp/response")
def dsp_response(request: Request, body: dict = Body(default={})):
    """주파수 응답(그래프): {chain?, points?} — 고치는 중인 체인을 엔진이 계산한다(적용하지 않음)."""
    if (blocked := _guard(request)) is not None:
        return blocked
    b = _dsp_body(body)
    try:
        return dspm.response(b.get("chain") if isinstance(b.get("chain"), dict) else None, int(b.get("points") or 160))
    except dspmod.Bad as e:
        raise HTTPException(400, str(e))
    except (TypeError, ValueError):
        raise HTTPException(400, "points 는 숫자여야 합니다")
    except EngineDown as e:
        player.wake()
        raise HTTPException(503, f"재생 엔진에 닿지 않습니다: {e}")
    except EngineError as e:
        raise HTTPException(503, f"재생 엔진이 거절했습니다: {e}")


# ================================================================ Apple Music 직결 (3단계, 0.2.0)
# 소리: Music 앱 → macOS 기본 출력 장치(75 설정의 출력 장치) → DAC. 75 는 소리를 만지지 않는다.
# 75 가 하는 일: 장치 레이트를 곡에 맞추고(app/amdirect.py) 비트 퍼펙트 조건을 검사하고, Music 앱을 75 화면에서 조종한다(app/applemusic.py).
# 소스는 하나만: 내장 음원(재생 엔진)을 틀면 Music 을 일시정지하고, Apple Music 을 틀면 엔진을 멈춰 장치 독점을 푼다.

_AM_PID = re.compile(r"[0-9A-F]{16}")
_AM_TID = re.compile(r"\d{1,12}")
# 플레이리스트 안의 곡을 튼 뒤 앱이 그 플레이리스트로 잇지 않을 때(applemusic._PLAY_AT 의 lost) 화면에 보이는 한 줄
_AM_LOST = "Apple Music이 플레이리스트로 잇지 못했습니다."


def apple_music_ready() -> bool:
    return bool(cfg.use_apple_music and music.available())


def _am_same_origin(request: Request) -> None:
    """Apple Music 앱·기본 출력을 움직이는 요청은 이 화면에서 온 것만 받는다(다른 사이트가 브라우저를 시켜 보내는 요청을 막는다)."""
    if settings._foreign_origin(request.headers):
        raise HTTPException(403, "이 화면에서 보낸 요청만 받습니다")


def _am(fn, *a, **kw):
    if not apple_music_ready():
        raise HTTPException(404, "Apple Music 앱 연결이 꺼져 있습니다(설정 › 서비스)")
    try:
        return fn(*a, **kw)
    except music.Off as e:
        raise HTTPException(503, str(e))
    except music.Gone as e:          # 앱이 «그런 플레이리스트 없음»이라고 답했다
        raise HTTPException(404, str(e))
    except HTTPException:
        raise
    except Exception as e:      # osascript 실패·시간 초과·권한 없음
        msg = str(e)
        if "-1743" in msg:
            msg = "macOS 가 Apple Music 앱 제어를 허용하지 않았습니다(시스템 설정 › 개인정보 보호 및 보안 › 자동화)"
        elif "-1728" in msg or "-1719" in msg:
            msg = "Apple Music 앱에서 그 항목을 찾지 못했습니다(지워졌거나 바뀌었을 수 있습니다)"
        raise HTTPException(503, f"Apple Music 앱이 답하지 않았습니다: {msg[:200]}")


def _apple_music_call(fn, *a) -> None:
    try:
        fn(*a)
    except Exception as e:      # osascript 실패·시간 초과
        raise HTTPException(503, f"Apple Music 앱이 명령을 받지 못했습니다: {str(e)[:200]}")


def am_song(am: dict) -> dict:
    """Apple Music 곡 → 곡 이야기·곡 서랍이 쓰는 기본 정보(보관함 곡의 _track_song 과 같은 모양).
    지금 곡(/api/now)과 다음 곡(_next_song)이 같은 함수를 쓴다 — 곡 열쇠가 같게(0.5.9)."""
    return {"title": am.get("title") or "", "artist": am.get("artist") or "", "album": am.get("album") or "",
            "album_artist": am.get("album_artist") or "", "year": str(am.get("year") or "")[:4], "genre": am.get("genre") or "",
            "composer": am.get("composer") or "", "performer": "", "length": am.get("length") or 0,
            "source": "Apple Music", "album_id": None}


def _kind_short(kind: str) -> str:
    k = (kind or "").casefold()
    if "무손실" in k or "lossless" in k or "alac" in k:
        return "ALAC"
    if "aac" in k:
        return "AAC"
    if "mpeg" in k or "mp3" in k:
        return "MP3"
    if "aiff" in k:
        return "AIFF"
    if "wav" in k:
        return "WAV"
    return kind or ""


def am_signal(am: dict | None, chk: dict, ds: dict) -> dict:
    """Apple Music 의 신호 경로·비트 퍼펙트 한 줄. Music 앱은 장치를 혼자 쓰지 못하므로 bit_perfect 는 참이 되지 않는다
    (조건이 다 맞아도 None — «조건 충족(공유 모드)»)."""
    tgt = ds.get("target") or {}
    name = tgt.get("name") or cfg.output_device_name or ""
    dv = chk.get("device") or {}
    bits = chk.get("song_bits")
    rate = (am or {}).get("sample_rate")
    kind = _kind_short((am or {}).get("kind") or "")
    # 코덱은 보관함 파일을 읽어 안 것만 단정한다. 파일이 없는 곡(구독·클라우드)의 kind 는 보관함에 적힌 값이라
    # «44.1k · 보관함 표기 AAC»처럼 보인다(0.3.1 — Music 설정이 무손실이어도 «Apple Music AAC»로 적혀 있다)
    # Music 이 시스템 기록에 남긴 실제 형식(app/amformat.py)이 있으면 소스는 그 값으로 보인다(«44.1k 16bit ALAC»)
    sfile, st = chk.get("song_file") or {}, chk.get("stream") or {}
    codec = st.get("codec") or sfile.get("codec") or ""
    rate = st.get("rate") or rate
    kbps = st.get("kbps") if st else (am or {}).get("kbps")
    label = (" ".join(x for x in (rate_label(rate), f"{bits}bit" if bits else "", codec) if x) if codec
             else " · ".join(x for x in (" ".join(x for x in (rate_label(rate), f"{bits}bit" if bits else "") if x),
                                         f"보관함 표기 {kind}" if kind else "") if x))
    source = {"codec": codec or None, "codec_tag": kind, "rate": rate, "bits": bits, "channels": 2,
              "kbps": kbps, "label": label,
              "log": {"text": st.get("text"), "at": st.get("clock"), "lossless": st.get("lossless")} if st else None} if am else None
    device = {"name": name, "short": _short_name(name), "uid": tgt.get("uid"), "fake": AM_FAKE,
              "nominal_rate": dv.get("rate"), "bits": dv.get("bits"), "physical": dv.get("physical"),
              "label": " ".join(x for x in (rate_label(dv.get("rate")), f"{dv['bits']}bit" if dv.get("bits") else "") if x),
              "hog": False, "default": (ds.get("current") or {}).get("name")}
    bad = [i for i in chk.get("items") or [] if i["ok"] is False]
    return {"bit_perfect": False if bad else None, "reasons": [i["value"] for i in bad], "short_reasons": chk.get("reasons") or [],
            "line": chk.get("line") or "", "kind": chk.get("kind") or "idle", "source": source, "device": device,
            "resampled": False, "output_rate": None, "resampler_note": None,
            "warnings": list(chk.get("warn") or []), "notes": [], "am": True}


def _now_am(out: dict) -> None:
    """/api/now 를 Apple Music 지금 곡으로 채운다(Apple Music 이 소스일 때)."""
    am = amd.now()
    ds = amd.default_state()
    chk = amd.checks(am)
    out.update(source="applemusic", am_default=ds, am_checks=chk, am_rate=amd.status(),
               current_track_id=None, current_index=None, queue_length=0, album=None, engine_track=False, error=None)
    out["dsp"]["applies"] = False         # Music 앱 소리는 재생 엔진을 지나지 않는다 — 소리 처리가 걸리지 않는다
    out["signal"] = am_signal(am, chk, ds)
    if not am:
        out.update(state="stopped", position=0.0, duration=0.0, status_age=0.0, track=None, am=None)
        return
    playing = am.get("state") == "playing"
    out.update(state=am.get("state") or "stopped", position=float(am.get("position") or 0), duration=float(am.get("length") or 0),
               status_age=round(time.monotonic() - am["at"], 3) if playing and am.get("at") else 0.0)
    sig = out["signal"]
    out["track"] = {"id": None, "am_id": am.get("id"), "title": am.get("title") or "", "artist": am.get("artist") or "",
                    "album": am.get("album") or "", "duration": am.get("length") or 0,
                    "format": (sig.get("source") or {}).get("label") or "", "codec": (sig.get("source") or {}).get("codec"),
                    "sample_rate": am.get("sample_rate"), "bit_depth": chk.get("song_bits"), "channels": 2}
    out["am"] = {**{k: am.get(k) for k in ("id", "shuffle", "repeat", "favorite", "playlist", "album", "album_artist", "kind",
                                         "kbps", "held")},
                 "cover": f"/api/applemusic/cover?id={am['id']}" if am.get("has_cover") and am.get("id") else None}
    # 곡 서랍: 지금 곡을 알려 준다. 저장해 둔 표지가 있으면 그 열쇠로 바꿔 준다(Music 앱에 다시 묻지 않는다, 0.5.0).
    # 표지·글이 없거나 오래됐으면 뒤에서 받는다(곡이 시작하고 5초 뒤).
    try:
        src = {"am": am["id"]} if am.get("has_cover") and am.get("id") else None
        skey = songstore.seen(am_song(am), src, position=am.get("position"))
        saved = skey and songstore.cover_key(skey)
        if saved:
            out["am"]["cover"] = f"/api/applemusic/cover?k={saved}"
    except Exception:
        log.exception("곡 서랍에 알리지 못했습니다")


def _am_control(action: str) -> dict:
    """Apple Music 이 소스일 때의 재생 막대 단추. 레이트를 바꾸느라 세워 둔 사이면 앱에 보내지 않고 바람만 적는다(amdirect.press)."""
    am_auto.touch()
    if amd.press(action):
        return now()
    if action == "toggle":
        am = _am(music.now, True)
        if am and am.get("state") != "playing":
            _am_take()                          # 다시 틀기 전에: 엔진이 장치를 쥐고 있지 않은지, 기본 출력이 맞는지
    _am(music.command, action)
    music.forget()
    return now()


def _engine_release(timeout: float = 3.0) -> str | None:
    """Apple Music 을 틀기 전에·macOS 기본 출력을 바꾸기 전에: 재생 엔진을 멈춰 장치 독점(hog)을 풀고, 풀린 것을 확인한다.
    3초 안에 안 풀리면 409(다른 프로그램이 독점하고 있으면 그 이름으로). 멈춘 것이 있으면 알림 한 줄을 돌려준다(없으면 None)."""
    snap = player.snapshot()
    st = snap.get("status") or {}
    ours = bool((st.get("device_format") or {}).get("hog_owned_by_us"))
    playing = snap.get("state") in ("playing", "paused") or st.get("state") in ("playing", "paused")
    note = None
    if playing or ours:
        try:
            player.stop()
        except (PlayerError, EngineError) as e:
            log.warning("Apple Music 으로 바꾸며 재생 엔진을 멈추지 못했습니다: %s", e)
        log.info("Apple Music 으로 바꿈: 재생 엔진을 멈춰 장치를 놓음")
        note = "내장 음원을 멈추고 장치를 놓았습니다" if playing else "재생 엔진이 쥐고 있던 장치를 놓았습니다"
    dev, epid = amd.target(), engine.pid()
    t0 = time.monotonic()
    while True:
        try:
            hp = ca.hog_pid(dev) if dev is not None else -1
        except OSError:
            hp = None
        snap = player.snapshot()
        ours = bool(((snap.get("status") or {}).get("device_format") or {}).get("hog_owned_by_us"))
        if hp in (-1, None) and not ours:
            return note
        if time.monotonic() - t0 >= timeout:
            break
        time.sleep(0.1)
    if hp not in (-1, None) and hp != epid:
        who = amd.names_of([hp]).get(hp) or f"프로세스 {hp}"
        raise HTTPException(409, f"«{who}»(pid {hp})이(가) 출력 장치를 혼자 쓰고(독점) 있어 macOS 가 기본 출력으로 바꾸지 못하고 "
                                 "Apple Music 소리도 나오지 않습니다. 그 프로그램을 멈춰 주세요")
    raise HTTPException(409, "재생 엔진이 출력 장치를 놓지 않았습니다(3초). 엔진 상태판의 «멈추고 장치 놓기»를 누른 뒤 다시 해 주세요")


def _am_take() -> None:
    """Apple Music 을 틀기 전에(곡·플레이리스트·앨범을 누름, 일시정지에서 다시 틀기).
    macOS 기본 출력이 75 설정의 출력 장치가 아니면 틀지 않고 409 {need_default} — 화면이 안내와 «기본 출력을 이 장치로 바꾸기»를 보인다.
    맞으면 재생 엔진을 멈춰 장치 독점을 풀고, 소스를 Apple Music 으로 둔다."""
    ds = amd.default_state()
    if ds["ok"] is not True:
        raise HTTPException(409, {"need_default": ds, "text": ds["text"] or "macOS 기본 출력을 확인하지 못했습니다"})
    _engine_release()
    if amd.source != "applemusic":
        amd.reset()
    amd.source = "applemusic"


_kept_default = threading.Event()     # 재생목록이 이어지는 동안 기본 출력 되돌리기를 미뤄 두었다(_lib_take keep)


def _lib_take(keep: bool = False) -> str | None:
    """내장 음원을 튼다(재생 엔진이 소리를 내기 시작한다): Apple Music 이 나오고 있으면 일시정지하고, 75 가 바꾼
    macOS 기본 출력을 되돌린다(설정 am_restore_default). 한 일을 한 줄로 돌려준다(없으면 None).
    keep(0.5.16): 재생목록에 Apple Music 곡이 더 있다 — 지금 되돌리면 다음 토막을 틀 수 없으므로 재생목록이 끝날 때로 미룬다."""
    was = amd.source
    amd.source = "library"
    am_auto.disarm()                     # 추천 이어 듣기: Apple Music 쪽 지켜보기를 멈춘다
    if was == "applemusic":
        amd.reset()
    notes = []
    if apple_music_ready() and (was != "library" or player.snapshot().get("state") != "playing"):
        try:
            am = music.now(True)
            if am and am.get("state") == "playing" and not amd.press("pause"):
                music.command("pause")
                music.forget()
                notes.append("Apple Music 을 일시정지했습니다")
                log.info("내장 음원으로 바꿈: Apple Music 을 일시정지함")
        except Exception as e:
            log.warning("내장 음원으로 바꾸며 Apple Music 을 세우지 못했습니다: %s", str(e)[:200])
    if keep:
        if was == "applemusic":
            _kept_default.set()
    elif was == "applemusic" or _kept_default.is_set():
        _kept_default.clear()
        said = amd.restore_default()
        if said:
            notes.append(said)
    return " · ".join(notes) or None


def _am_adopt() -> None:
    """75 를 다시 켰거나 Music 앱에서 직접 틀었다: 소스를 아직 정하지 않았고 엔진이 쉬는데 Music 이 틀고 있으면 Apple Music 을 소스로 삼는다.
    Apple Music 화면·홈이 열 때만 본다(앱에 매초 묻지 않게)."""
    if amd.source is not None or not apple_music_ready() or player.snapshot().get("state") == "playing":
        return
    try:
        am = music.now()
    except Exception:
        return
    if am and am.get("state") in ("playing", "paused"):
        amd.source = "applemusic"
        log.info("Apple Music 이 틀고 있어 소스로 삼음")


def _am_after_play(ctx_note: str | None = None) -> dict:
    """Apple Music 에서 곡을 튼 뒤: 앱이 새 곡을 알릴 틈을 두고 지금 상태를 준다."""
    time.sleep(0.3)
    music.forget()
    out = now()
    if ctx_note:
        out["note"] = ctx_note
    return out


def _am_rate_loop() -> None:
    """뒤 스레드: 1초마다 장치 레이트 맞추기(Apple Music 이 소스이고 설정이 켜져 있을 때만 앱에 묻는다)."""
    while True:
        time.sleep(1.0)
        if conductor.follows(am_auto.owner):
            # 재생목록의 토막: 끝난 것을 레이트 맞추기보다 먼저도 본다(레이트를 바꾸는 몇 초 동안은 끝났는지 볼 수 없다)
            _am_auto_tick()
        try:
            amd.tick()
        except Exception:
            log.exception("Apple Music 레이트 맞추기 중 오류")
        try:
            _am_after_tick()
        except Exception:
            log.exception("Apple Music 곡 형식 저장 중 오류")
        _am_auto_tick()


def _am_auto_tick() -> None:
    """추천 이어 듣기(0.5.14)·재생목록(0.5.16): 75 가 튼 것이 저절로 끝났나(둘 다 아니면 앱에 묻지 않는다)."""
    try:
        am_auto.tick()
    except Exception:
        log.exception("Apple Music 이어 듣기 중 오류")


_am_tick_seen = {"rewound": None, "saved": None}
AM_FMT_SETTLE = 10.0     # 곡이 이만큼(초) 흐른 뒤의 Music 기록 줄을 그 곡의 형식으로 적는다


def _am_after_tick() -> None:
    """레이트 맞추기 한 바퀴 뒤(0.5.0). amdirect 는 고치지 않고 읽기만 한다.
    - 레이트를 맞추느라 곡을 처음부터 다시 틀었으면(amdirect 의 rewound_id) 곡 서랍의 조용한 5초를 지금부터 다시 센다.
    - 곡이 AM_FMT_SETTLE 초 넘게 흐른 뒤 그 곡의 Music 기록 줄(amd.stream_format)을 곡별 형식으로 적는다(곡마다 한 번,
      amstore.save_format). 앨범·플레이리스트 화면이 «무손실 96k» 처럼 보인다. 무손실로 적힌 곡을 손실 줄로 덮지 않는다."""
    if amd.source != "applemusic" or not cfg.use_apple_music or not cfg.am_match_rate:
        return              # 레이트 맞추기가 꺼져 있으면 앱에 따로 묻지 않는다(그때는 amd.tick 도 앱을 깨우지 않는다)
    rw = amd.s.get("rewound_id")
    if rw and rw != _am_tick_seen["rewound"]:
        _am_tick_seen["rewound"] = rw
        am = amd.now()
        if am and str(am.get("id")) == str(rw):
            songstore.restart(story.song_key(am_song(am)))
    am = amd.now()
    tid = str((am or {}).get("id") or "")
    if not tid or tid == _am_tick_seen["saved"] or am.get("held") or float(am.get("position") or 0) < AM_FMT_SETTLE:
        return
    sf = amd.stream_format(am)
    if not sf or not sf.get("rate"):
        return
    _am_tick_seen["saved"] = tid
    old = amstore.format_of(tid)
    if old and old.get("lossless") is True and sf.get("lossless") is not True:
        return
    f = {"rate": int(sf["rate"]), "bits": sf.get("bits"), "codec": sf.get("codec"), "tier": sf.get("tier"),
         "lossless": sf.get("lossless"), "settled": True}
    prev = amstore.save_format(tid, f, "log")
    if prev and prev.get("rate") != f["rate"]:
        log.info("Apple Music 곡 형식: 저장값 %s ≠ Music 기록 %s — 고침 (%s)", rate_label(prev["rate"]), rate_label(f["rate"]),
                 am.get("title") or tid)


def _none_if_gone(fn):
    """저장본 뒤 확인용: 앱이 «그런 플레이리스트 없음»이라고 하면 None(amstore 가 저장본을 버린다). 꺼짐·시간 초과는 그대로 던진다."""
    def f(pid):
        try:
            return fn(pid)
        except music.Gone:
            return None
    return f


@app.get("/api/applemusic")
def am_home(fresh: bool = False) -> dict:
    """플레이리스트 목록, 지금 재생 상태(셔플·반복), 기본 출력 상태(default).
    저장본(app/amstore.py)이 있으면 바로 주고, 5분이 지났으면 뒤에서 앱에 다시 묻는다(달라지면 am_list_rev 가 올라 화면이 다시 받는다).
    fresh(«새로 고침»)는 앱에서 바로 읽고 저장본과의 차이(diff)를 함께 준다."""
    if not apple_music_ready():
        return {"ready": False, "why": "설정 › 서비스에서 «Apple Music 앱»을 켜면 쓸 수 있습니다."}
    _am_adopt()
    s = None if fresh else amstore.playlists_list()
    d = None
    if s:
        amstore.recheck_playlists()
        items = s["items"]
    else:
        try:
            items = _am(music.playlists, fresh)
        except HTTPException as e:
            return {"ready": False, "why": e.detail, "default": amd.default_state()}
        d = amstore.save_playlists(items)
        if d is None and fresh and amstore.playlists_list():
            return {"ready": False, "why": "Apple Music 이 플레이리스트가 하나도 없다고 답했습니다. 앱이 아직 보관함을 읽는 중일 수 있어 저장본은 그대로 둡니다"}
    cur = music.now()
    out = {"ready": True, "playlists": items, "rev": amstore.list_rev(), "default": amd.default_state(), "source": amd.source,
           "now": cur and {k: cur.get(k) for k in ("id", "title", "state", "shuffle", "repeat", "favorite")}}
    if fresh and d is not None:
        out["diff"] = {k: d[k] for k in ("added", "removed", "changed")}
    return out


@app.get("/api/applemusic/checks")
def am_checks() -> dict:
    """비트 퍼펙트 검사 칸(10가지)과 기본 출력 상태. Apple Music 화면이 곡이 없을 때도 보인다."""
    if not apple_music_ready():
        raise HTTPException(404, "Apple Music 앱 연결이 꺼져 있습니다(설정 › 서비스)")
    am = amd.now() if amd.source == "applemusic" else None
    return {"default": amd.default_state(), "checks": amd.checks(am), "rate": amd.status(), "source": amd.source}


@app.post("/api/applemusic/default-output")
def am_default_output(request: Request) -> dict:
    """«기본 출력을 이 장치로 바꾸기»: 사람이 누를 때만 macOS 기본 출력을 75 설정의 출력 장치로 바꾼다(CoreAudio).
    원래 장치를 적어 두고, Apple Music 을 끝내면 되돌린다(설정 am_restore_default).
    재생 엔진이 그 장치를 독점(hog)하고 있으면 macOS 가 기본 출력을 바꾸지 않는다(2026-12-17 실제 사용) — 먼저 엔진을 멈춰
    장치를 놓고(내장 음원이 나오던 중이어도: 사람이 Apple Music 쪽 단추를 눌렀다) 그다음 바꾼다. 멈췄으면 note 로 알린다."""
    _am_same_origin(request)
    if not apple_music_ready():
        raise HTTPException(404, "Apple Music 앱 연결이 꺼져 있습니다(설정 › 서비스)")
    note = None
    ds0 = amd.default_state()
    if ds0["ok"] is not True and ds0["target"] is not None:
        note = _engine_release()
    try:
        ds = amd.make_default()
    except amdirect.DirectError as e:
        raise HTTPException(409, " ".join(x for x in (note and note + ".", str(e)) if x))
    except OSError as e:
        raise HTTPException(503, f"macOS 기본 출력을 바꾸지 못했습니다: {e}")
    return {"default": ds, "note": note}


def _am_pl_read(fn, pid: str, *a):
    """플레이리스트 곡 읽기. 앱이 «없음»이라고 하면 저장본을 버리고 목록에서도 뺀 뒤 그대로 던진다(_am 이 404 로 바꾼다)."""
    try:
        return fn(pid, *a)
    except music.Gone:
        amstore.drop_playlist(pid, gone=True)
        raise


def _am_heard(items: list[dict]) -> list[dict]:
    """곡 목록에 «들어 보니»(heard)를 붙인다(0.5.0): 75 에서 10초 넘게 들은 곡의 실제 형식(Music 기록 줄, amstore.format_of).
    {rate, bits, codec, lossless}. 앱의 보관함 값(kind·rate·kbps)과 다를 수 있다(스트리밍 무손실·Hi-Res). 저장본 목록은 고치지 않는다(복사)."""
    try:
        got = amstore.formats_of([t.get("id") for t in items])
    except Exception:
        log.exception("Apple Music 곡 형식을 읽지 못했습니다")
        return items
    if not got:
        return items
    out = []
    for t in items:
        f = got.get(str(t.get("id") or ""))
        out.append({**t, "heard": {k: f.get(k) for k in ("rate", "bits", "codec", "lossless")}} if f else t)
    return out


@app.get("/api/applemusic/playlist")
def am_playlist(id: str, offset: int = Query(0, ge=0), limit: int = Query(200, ge=1, le=500), fresh: bool = False) -> dict:
    """플레이리스트 곡 목록(200곡씩). 목록에 있는 플레이리스트는 곡 전부를 저장본으로 두고 잘라 준다.
    «75 이어 듣기»·붙박이 묶음처럼 목록에 없는 것은 저장하지 않고 늘 앱에서 읽는다(75 가 자주 바꾼다)."""
    if not _AM_PID.fullmatch(id):
        raise HTTPException(400, "플레이리스트 번호가 아닙니다")
    lst = amstore.playlists_list() if apple_music_ready() else None
    info = next((p for p in (lst["items"] if lst else _am(music.playlists)) if p["id"] == id), None)
    rev = amstore.rev
    if info is None:
        d = _am(_am_pl_read, music.playlist_tracks, id, offset, limit)
        return {**d, "items": _am_heard(d["items"]), "playlist": None, "rev": rev()}
    if fresh:
        old = amstore.playlist(id)
        d = _am(_am_pl_read, music.playlist_all, id)
        amstore.save_playlist(id, d["items"])
        diff = amstore.track_diff([t["id"] for t in old["items"]], [t["id"] for t in d["items"]]) if old else None
        return {"total": len(d["items"]), "items": _am_heard(d["items"][offset:offset + limit]), "playlist": info, "rev": rev(), "diff": diff}
    s = amstore.playlist(id)
    if s is not None:
        amstore.recheck_playlist(id)
        return {"total": s["total"], "items": _am_heard(s["items"][offset:offset + limit]), "playlist": info, "cached": True, "rev": rev()}
    d = _am(_am_pl_read, music.playlist_tracks, id, offset, limit)
    amstore.recheck_playlist(id)
    return {**d, "items": _am_heard(d["items"]), "playlist": info, "rev": rev()}


@app.get("/api/applemusic/search")
def am_search(q: str = "") -> dict:
    q = " ".join(q.split())[:100]
    if len(q) < 2:
        return {"total": 0, "items": [], "too_many": False, "q": q}
    return {**_am(music.search, q), "q": q}


@app.get("/api/applemusic/albums")
def am_albums(fresh: bool = False) -> dict:
    """보관함의 앨범 전부(한 번에 보내고 거르기는 화면이 한다). 저장본이 있으면 바로 주고 5분이 지났으면 뒤에서 다시 묻는다."""
    if not fresh and apple_music_ready():
        s = amstore.albums_list()
        if s:
            amstore.recheck_list()
            return {"total": len(s["items"]), "items": s["items"], "rev": amstore.list_rev()}
    items = _am(music.albums, fresh)
    d = amstore.save_list(items)
    if d is None and fresh and amstore.albums_list():
        raise HTTPException(503, "Apple Music 이 보관함에 앨범이 없다고 답했습니다. 앱이 아직 보관함을 읽는 중일 수 있어 저장본은 그대로 둡니다")
    out = {"total": len(items), "items": items, "rev": amstore.list_rev()}
    if fresh and d is not None:
        out["diff"] = {k: d[k] for k in ("added", "removed", "changed")}
    return out


def _am_overview_read(fresh: bool = False) -> dict:
    d = music.overview(fresh)
    return {"recent_played": d["recent_played"], "recent_added": d["recent_added"],
            "stats": {**d["stats"], "playlists": len(music.playlists())}}


@app.get("/api/applemusic/overview")
def am_overview(fresh: bool = False) -> dict:
    """홈 화면의 Apple Music 칸: 아티스트·앨범·트랙·플레이리스트 수와 최근 들은·추가한 앨범.
    Apple Music 연결을 끈 설치에서는 ready False(홈에 칸이 생기지 않는다)."""
    if not apple_music_ready():
        return {"ready": False}
    _am_adopt()
    if not fresh:
        s = amstore.overview()
        if s:
            amstore.recheck_overview()
            return {"ready": True, "ok": True, **s["value"], "rev": amstore.list_rev()}
    try:
        d = _am(_am_overview_read, fresh)
    except HTTPException as e:
        return {"ready": True, "ok": False, "why": e.detail}
    amstore.save_overview(d)
    return {"ready": True, "ok": True, **d, "rev": amstore.list_rev()}


_am_art_lock = threading.Lock()


def _img_side(path: Path) -> int:
    """그림의 긴 변(픽셀). 모르면 0."""
    import subprocess
    try:
        r = subprocess.run(["/usr/bin/sips", "-g", "pixelWidth", "-g", "pixelHeight", str(path)], capture_output=True,
                           text=True, timeout=10)
        return max((int(x) for x in re.findall(r"pixel(?:Width|Height):\s*(\d+)", r.stdout)), default=0)
    except (OSError, subprocess.SubprocessError, ValueError):
        return 0


@app.get("/api/applemusic/art")
def am_art(id: str, size: int = 360) -> Response:
    """보관함 곡 하나의 표지. 한 번 받은 것은 줄여 디스크(data/cache/am-art)에 둔다. 앱에는 한 번에 하나씩만 묻는다.
    목록용은 360px, 앨범 화면 머리는 size=800(원본이 그보다 작으면 키우지 않는다)."""
    if not _AM_TID.fullmatch(id) or size not in (360, 800) or not apple_music_ready():
        raise HTTPException(404, "표지 없음")
    d = cfg.data_dir / "cache" / "am-art"
    jpg, none = d / (f"{id}.jpg" if size == 360 else f"{id}-{size}.jpg"), d / f"{id}.none"
    if not jpg.exists() and not none.exists():
        with _am_art_lock:
            if not jpg.exists() and not none.exists():
                d.mkdir(parents=True, exist_ok=True)
                raw = d / f"tmp-{os.getpid()}.bin"
                try:
                    r = _am(music.artwork, id, raw)
                    if r == "ok" and raw.exists():
                        import subprocess
                        side = size if size == 360 else min(size, _img_side(raw) or size)
                        subprocess.run(media.low_priority(["/usr/bin/sips", "-Z", str(side), "-s", "format", "jpeg", str(raw),
                                                           "--out", str(jpg)]), capture_output=True, timeout=20)
                    if not jpg.exists():
                        none.touch()
                finally:
                    raw.unlink(missing_ok=True)
                files = sorted(d.glob("*.jpg"), key=lambda f: f.stat().st_mtime)
                for f in files[:max(0, len(files) - 4000)]:      # 4천 장(약 100MB)이 넘으면 오래된 것부터 지운다
                    f.unlink(missing_ok=True)
    if not jpg.exists():
        raise HTTPException(404, "표지 없음")
    return Response(jpg.read_bytes(), media_type="image/jpeg", headers={"Cache-Control": "private, max-age=604800"})


_am_covers: dict[str, tuple[bytes, str]] = {}    # 곡 번호 → (그림, 형식). 최근 것 몇 장만 둔다.
_am_cover_lock = threading.Lock()


def _am_cover_fetch(track_id: str, dest) -> bool:
    """곡 서랍(songstore)이 지금 곡 표지를 저장할 때 Music 앱에 묻는 길. 화면의 표지 요청과 같은 자물쇠로 한 번에 하나."""
    if not apple_music_ready():
        return False
    with _am_cover_lock:
        return bool(music.cover(track_id, dest))


@app.get("/api/applemusic/cover")
def am_cover(id: str = "", k: str = "") -> Response:
    """Apple Music 앱이 지금 트는 곡의 표지(재생 막대·재생 화면). 지금 곡의 것만 내준다(보관함에 없는 스트리밍 곡도 된다).
    k=sk-…(0.5.0): 곡 서랍이 곡 열쇠로 저장해 둔 표지 — Music 앱에 묻지 않고 파일을 낸다. 그림이 바뀌면 열쇠가 바뀐다."""
    if k:
        hit_file = songstore.cover_file(k)
        if not hit_file:
            raise HTTPException(404, "표지 없음")
        return FileResponse(hit_file[0], media_type=hit_file[1], headers={"Cache-Control": "private, max-age=31536000, immutable"})
    if not apple_music_ready() or not _AM_TID.fullmatch(id):
        raise HTTPException(404, "표지 없음")
    with _am_cover_lock:
        hit = _am_covers.get(id)
        if hit is None:
            tmp = cfg.data_dir / "cache" / f"am-cover-{os.getpid()}.bin"
            tmp.parent.mkdir(parents=True, exist_ok=True)
            try:
                if not music.cover(id, tmp):
                    raise HTTPException(404, "표지 없음")
                data = tmp.read_bytes()
            except OSError:
                raise HTTPException(404, "표지 없음")
            finally:
                tmp.unlink(missing_ok=True)
            ctype = "image/png" if data[:8] == b"\x89PNG\r\n\x1a\n" else "image/jpeg" if data[:2] == b"\xff\xd8" else ""
            if not ctype or len(data) > 10_000_000:
                raise HTTPException(404, "표지 없음")
            if len(_am_covers) >= 20:
                _am_covers.clear()
            hit = _am_covers[id] = (data, ctype)
    return Response(hit[0], media_type=hit[1], headers={"Cache-Control": "private, max-age=86400"})


@app.get("/api/applemusic/album")
def am_album(name: str = "", aa: str | None = None) -> dict:
    """보관함의 한 음반. 한 번 연 음반은 저장본을 바로 주고, 10분이 지났으면 뒤에서 앱에 다시 묻는다(cached 참).
    aa(앨범 아티스트)는 옵시디언 CD 노트를 찾는 데만 쓴다(곡 거르기는 화면이 한다).
    75 는 Apple Music 으로 들은 횟수를 아직 세지 않는다(plays 는 0)."""
    name = name.strip()[:300]
    if not name:
        raise HTTPException(400, "음반 이름이 없습니다")
    if not apple_music_ready():
        raise HTTPException(404, "Apple Music 앱 연결이 꺼져 있습니다(설정 › 서비스)")
    d = amstore.album(name)
    cached = d is not None
    if cached:
        amstore.recheck_album(name)
    else:
        d = _am(music.album, name)
        amstore.save_album(name, d)
    for t in d["items"]:
        t.setdefault("plays", 0)
        t.setdefault("last", None)
    note = None
    if vault and d["items"]:
        who = (aa or "").strip() or d["items"][0]["album_artist"] or d["items"][0]["artist"]
        try:
            note = vault.find_cd_note(name, who, sorted({t["artist"] for t in d["items"] if t["artist"]}))
        except OSError:
            note = None
    official = None                     # ECM 공식 정보(0.5.17): 받아 둔 것만 보인다. 없고 ECM 음반이면 뒤에서 찾는다
    if d["items"]:
        x = [t for t in d["items"] if not aa or aa.strip() in (t["album_artist"], t["artist"])] or d["items"]
        try:
            official = _ecm_stream(name, (aa or "").strip() or x[0]["album_artist"] or x[0]["artist"],
                                   sorted({t["artist"] for t in x if t["artist"]}), x[0].get("year"),
                                   [story.song_key({"artist": t["artist"], "album": name, "title": t["title"]}) for t in x], note)
        except Exception:
            log.exception("ECM 정보 실패")
    return {"total": d["total"], "items": _am_heard(d["items"]), "name": name, "cd_note": note, "cached": cached, "rev": amstore.rev(),
            "ecm": official if official and official.get("found") else None}


def _am_album_ids(body: dict) -> tuple[str, list[str]]:
    """앨범 화면이 보낸 {album, aa}: 보관함에서 그 음반의 곡 번호들(앨범 화면과 같은 이름·차례·aa 기준). 이상하면 400."""
    name, items = _am_album_items(body)
    return name, [t["id"] for t in items]


def _am_album_items(body: dict) -> tuple[str, list[dict]]:
    name, aa = body.get("album"), body.get("aa")
    if not isinstance(name, str) or not name.strip() or not (aa is None or isinstance(aa, str)):
        raise HTTPException(400, "틀 것을 알 수 없습니다")
    name = name.strip()[:300]
    d = _am(music.album, name)                   # 저장본은 믿지 않는다(보관함에서 곡이 빠졌을 수 있다). 읽은 것으로 저장본을 고친다
    amstore.save_album(name, d)
    return name, [t for t in d["items"] if aa is None or (t.get("album_artist") or "") == aa]


@app.post("/api/applemusic/play")
def am_play(request: Request, body: dict = Body(...)) -> dict:
    """{playlist?, track?, shuffle?} — 플레이리스트(처음부터·그 안의 곡부터)나 보관함의 한 곡을 튼다.
    {album, aa, track} — 앨범 화면에서 누른 곡: 그 곡부터 앨범 끝까지 화면과 같은 차례로 «75 이어 듣기»에 담아 잇는다.
    {album, aa, shuffle: true} — 앨범 화면의 «셔플»: 셔플을 켜고 앨범 전체를 담아 튼다.
    틀기 전에 macOS 기본 출력을 본다(설정의 출력 장치가 아니면 409 need_default). 맞으면 재생 엔진을 멈춰 장치를 놓는다."""
    _am_same_origin(request)
    pid, tid = str(body.get("playlist") or ""), str(body.get("track") or "")
    if (pid and not _AM_PID.fullmatch(pid)) or (tid and not _AM_TID.fullmatch(tid)):
        raise HTTPException(400, "틀 것을 알 수 없습니다")
    if not apple_music_ready():
        raise HTTPException(404, "Apple Music 앱 연결이 꺼져 있습니다(설정 › 서비스)")
    if "album" in body:
        shuffle = body.get("shuffle") is True
        if pid or not (tid or shuffle):
            raise HTTPException(400, "틀 것을 알 수 없습니다")
        name, ids = _am_album_ids(body)
        if (tid and tid not in ids) or not ids:
            raise HTTPException(409, "그 곡이 보관함의 이 음반에 없습니다(그사이 바뀌었을 수 있습니다). 화면을 다시 열어 주세요")
        conductor.interrupt()
        _am_take()
        r = _am(music.play_album, name, ids, tid, shuffle)
        added, ctx, want = r.get("added"), r.get("ctx"), r.get("want", len(ids))
        skip = len(ids) - want
        log.info("Apple Music 앨범 이어 듣기: «%s» %d곡 중 %s곡을 «%s»에 담고 %s 틂 (셔플 %s · 맥락 %s%s)", name, want,
                 "?" if added is None else added, music.QUEUE_NAME,
                 (f"{tid}번 곡부터" + (f"(앞 {skip}곡은 담지 않음)" if skip else "")) if tid else "처음부터",
                 "켬" if r.get("shuffle") else "끔", ctx or "?", f" · 앱: {r['seen']}" if r.get("seen") else "")
        notes = [_AM_LOST] if ctx == "lost" else []
        if added is not None and added < want:
            notes.append(f"«{music.QUEUE_NAME}»에 {want}곡 중 {added}곡만 담겼습니다. 뒤 곡이 이어지지 않을 수 있습니다.")
        am_auto.arm()                        # 추천 이어 듣기: 이 앨범이 저절로 끝나면(설정이 켜져 있으면) 추천 곡을 잇는다
        out = _am_after_play(" ".join(notes) or None)
        out["album_queue"] = {"want": want, "added": added, "ctx": ctx}
        return out
    if not (pid or tid):
        raise HTTPException(400, "틀 것을 알 수 없습니다")
    shuffle = body.get("shuffle")
    conductor.interrupt()
    _am_take()
    ctx = _am(music.play, pid, tid, shuffle if isinstance(shuffle, bool) else None)
    if ctx == "missing":
        raise HTTPException(409, "그 곡이 플레이리스트에 없습니다(그사이 바뀌었을 수 있습니다). 화면을 다시 열어 주세요")
    if pid:
        log.info("Apple Music 플레이리스트 %s를 %s 틂 (맥락 %s)", pid, f"{tid}번 곡부터" if tid else "처음부터", ctx or "?")
    am_auto.arm()
    return _am_after_play(_AM_LOST if ctx == "lost" else None)


@app.post("/api/applemusic/mode")
def am_mode(request: Request, body: dict = Body(...)) -> dict:
    """{shuffle?: bool, repeat?: off|one|all}"""
    _am_same_origin(request)
    shuffle, repeat = body.get("shuffle"), body.get("repeat")
    if not isinstance(shuffle, bool):
        shuffle = None
    if repeat not in ("off", "one", "all"):
        repeat = None
    if shuffle is None and repeat is None:
        raise HTTPException(400, "바꿀 것이 없습니다")
    _am(music.set_mode, shuffle, repeat)
    return now()


@app.post("/api/applemusic/enqueue")
def am_enqueue(request: Request, body: dict = Body(...)) -> dict:
    """{album, aa, track?, next} — 앨범 화면의 «다음에 재생»(next true)·«대기열 끝에 추가»(next false).
    Apple Music 앱이 «75 이어 듣기»로 이어 듣는 동안만 된다. 다른 곳에서 틀고 있으면 담아도 이어지지 않으므로 담지 않고 409."""
    _am_same_origin(request)
    tid = str(body.get("track") or "")
    if (tid and not _AM_TID.fullmatch(tid)) or not isinstance(body.get("next"), bool):
        raise HTTPException(400, "담을 것을 알 수 없습니다")
    name, ids = _am_album_ids(body)
    if tid:
        if tid not in ids:
            raise HTTPException(409, "그 곡이 보관함의 이 음반에 없습니다(그사이 바뀌었을 수 있습니다). 화면을 다시 열어 주세요")
        ids = [tid]
    if not ids:
        raise HTTPException(409, "보관함에 이 음반의 곡이 없습니다")
    nxt = body["next"]
    conductor.wait()
    am_auto.touch()
    r = _am(music.enqueue, name, ids, nxt)
    if r["why"] == "nocurrent":
        raise HTTPException(409, f"«{music.QUEUE_NAME}»에서 지금 곡의 자리를 하나로 정할 수 없습니다(같은 곡이 두 번 들어 있습니다). "
                                 "«대기열 끝에 추가»를 써 주세요")
    if r["why"]:
        raise HTTPException(409, f"지금 Apple Music 이 «{music.QUEUE_NAME}»로 이어 듣는 중이 아니라 담아도 이어지지 않습니다. "
                                 "앨범 화면의 «바로 재생»으로 먼저 틀어 주세요")
    conductor.am_added(ids[:r["added"]], nxt)       # 재생목록을 듣는 중이면 더 담은 곡이 나온 뒤에 이어진다
    log.info("Apple Music 대기열: «%s» %d곡을 %s — 담음 %d, 플레이리스트 %s곡", name, len(ids),
             "지금 곡 뒤에" if nxt else "끝에", r["added"], r["total"])
    what = "이 곡" if tid else f"{r['added']}곡"
    note = f"{'다음에 재생' if nxt else '대기열 끝에 추가'}: «{name}» {what}"
    warn = r["added"] < len(ids)
    if warn:
        note += f" — {len(ids)}곡 중 {r['added']}곡만 담겼습니다"
    elif nxt and (music.now() or {}).get("shuffle"):
        note += " (셔플이 켜져 있어 바로 다음 곡이 되지는 않습니다)"
    return {**now(), "note": note, "warn": warn}


@app.post("/api/applemusic/favorite")
def am_favorite(request: Request, body: dict = Body(...)) -> dict:
    """{track, on} — 지금 곡의 즐겨찾기. 곡이 이미 넘어갔으면 바꾸지 않는다.
    {track, on, any: true} — 보관함의 그 곡(지금 곡이 아니어도). {album, aa, on} — 그 앨범."""
    _am_same_origin(request)
    if not isinstance(body.get("on"), bool):
        raise HTTPException(400, "곡을 알 수 없습니다")
    if "album" in body:
        name, ids = _am_album_ids(body)
        if not ids:
            raise HTTPException(409, "보관함에 이 음반의 곡이 없습니다")
        n = _am(music.set_album_favorite, name, ids, body["on"])
        log.info("Apple Music 앨범 즐겨찾기 %s: «%s» %d곡 중 %d곡에 적음", "켬" if body["on"] else "끔", name, len(ids), n)
        if not n:
            raise HTTPException(409, "앨범 즐겨찾기를 적지 못했습니다(보관함의 곡이 바뀌었을 수 있습니다)")
        amstore.favorite_album(name, ids, body["on"])
        return now()
    tid = str(body.get("track") or "")
    if not _AM_TID.fullmatch(tid):
        raise HTTPException(400, "곡을 알 수 없습니다")
    if body.get("any") is True:
        _am(music.set_track_favorite, tid, body["on"])
        amstore.favorite_track(tid, body["on"])
        return now()
    if not _am(music.set_favorite, tid, body["on"]):
        raise HTTPException(409, "곡이 이미 바뀌었습니다")
    amstore.favorite_track(tid, body["on"])
    return now()


# ================================================================ 추천 (0.5.14, app/recommend.py)
# 화면 «추천»: Apple Music 보관함·내 음반·함께한 연주자·책이 권한 음반. 까닭은 자료에 있는 사실만 적는다(AI 없음).
# 끝나면 이어 듣기(설정 recommend_autoplay, 처음에는 꺼짐): 내 음반 대기열이 저절로 끝나면 추천 곡 몇 곡을 더해 잇고(player.on_queue_end),
# 75 가 Music 앱에서 튼 것이 저절로 끝나면 보관함의 추천 곡 하나를 튼다(recommend.EndWatch). 볼륨·셔플·반복은 건드리지 않는다.

REC_BOOK_EVERY = 600.0       # 책이 권한 음반 가운데 보관함에 없는 것을 Apple 공개 검색에서 찾아 보는 간격(초)
REC_BOOK_PER_ROUND = 3       # 한 번에 찾아 보는 수(요청 사이는 story.APPLE_GAP 초)
_REC_ID = re.compile(r"(?:am|lib|book):[0-9A-Za-z]{1,40}")
_AM_STORE_URL = re.compile(r"https://music\.apple\.com/[a-z]{2}/(?:album|artist|playlist|song)/[^\s?#\"'<>]{1,300}")


def _rec_books() -> list[dict]:
    return book_shelf.entries() if book_shelf is not None else []


def _rec_note_index():
    """사람 노트(0.5.12) 색인 — 까닭 끝의 «내 노트». 부를 때마다 노트 폴더를 훑으므로 한 번 고를 때 한 번만 부른다(0.5.20)."""
    shelf = vault.people_notes if vault else None
    return shelf.index() if shelf is not None else None


def _rec_apple(artist: str, album: str) -> dict | None:
    """책이 권한 음반의 Apple 공개 검색 저장본(story.apple_album 이 적은 것). 여기서는 묻지 않는다. 없으면 None."""
    if not cfg.use_apple_music or not artist or not album:
        return None
    who = story._first_artist(artist)
    return story._apple_hit("applealbum", f"{story._norm(who)}|{story._norm(album)}")


def _rec_may_read() -> bool:
    """Apple Music 보관함 요약을 지금 읽어도 되나: 연결이 켜져 있고, 레이트를 바꾸는 중이 아니고, 앱이 켜져 있되 재생 중이 아니다
    (읽는 동안 앱이 다른 질문에 늦게 답한다 — 재생 중이면 레이트 맞추기가 밀린다). 앱을 켜지 않는다."""
    if not apple_music_ready() or amd.sw["on"]:
        return False
    return music.player_state() in ("paused", "stopped")


rec_snap = recommend.Snapshotter(music.library_snapshot, _rec_may_read)


def _rec_find_books(limit: int = REC_BOOK_PER_ROUND) -> int:
    """책이 권한 음반 가운데 내 음반·Apple Music 보관함에 없고 아직 찾아 보지 않은 것을 Apple 공개 검색에서 찾는다(뒤 스레드).
    보내는 것: 아티스트 이름·음반 이름(README «자료가 있는 곳과 밖으로 나가는 것»의 Apple 공개 검색과 같다). 연결을 끄면 묻지 않는다."""
    if book_shelf is None or not cfg.use_apple_music or songstore.quiet_now() > 0 or scanner.STATE.running:
        return 0
    d = recommend.build(kinds=("book",), books=_rec_books(), apple=_rec_apple, per_list=10_000, mark=False)
    todo = [it for sec in d["sections"] for it in sec["items"]
            if it.get("play") is None and it.get("artist") and it.get("album") and _rec_apple(it["artist"], it["album"]) is None]
    story.set_background(True)
    n = 0
    for it in todo[:limit]:
        story.apple_album({"album": it["album"], "album_artist": it["artist"]})
        n += 1
    return n


def _rec_loop() -> None:
    """뒤 스레드: 1분마다(«새로 읽기»를 누르면 곧바로) Apple Music 보관함 요약을 읽을 때인가 보고, 10분마다 책이 권한 음반을 찾아 본다."""
    last_books = time.monotonic()
    while True:
        rec_snap.wait(60.0)
        try:
            rec_snap.tick()
        except Exception:
            log.exception("추천: Apple Music 보관함 요약 중 오류")
        if time.monotonic() - last_books >= REC_BOOK_EVERY:
            last_books = time.monotonic()
            try:
                _rec_find_books()
            except Exception:
                log.exception("추천: 책이 권한 음반 찾기 중 오류")


def _queue_end(done: list[int]) -> list[int]:
    """내 음반 대기열이 저절로 끝났다(player._continue_after_end): 설정이 켜져 있으면 이어 틀 추천 곡 번호.
    나만의 재생목록(0.5.16)의 토막이면 재생목록이 먼저다: 다음 토막을 틀고, 다 끝났을 때만 추천 차례가 온다."""
    if conductor.over(player.owner):
        return []
    if not cfg.recommend_autoplay or amd.source == "applemusic":
        return []
    return recommend.autoplay_local(done, books=_rec_books(), playable=lambda tid: player.why_not(player._track(tid)) is None)


player.on_queue_end = _queue_end
player.on_auto_skip = recommend.skip_auto       # 이어 튼 추천 곡을 넘기면 «다른 것»을 누른 것과 같다(0.5.15)


def _am_auto_start(it: dict) -> bool:
    """Apple Music 이 저절로 끝났다: 추천한 보관함 곡 하나를 튼다. 기본 출력이 설정의 장치가 아니거나, 레이트를 바꾸는 중이거나,
    재생 엔진이 소리를 내고 있으면 틀지 않는다. 셔플·반복·볼륨은 그대로 둔다(applemusic.play 의 shuffle=None)."""
    tid = str((it.get("play") or {}).get("am_track") or "")
    if not _AM_TID.fullmatch(tid) or not apple_music_ready() or amd.source != "applemusic" or amd.sw["on"]:
        return False
    if player.snapshot().get("state") == "playing":
        return False
    ds = amd.default_state()
    if ds.get("ok") is not True:
        log.info("추천 이어 듣기: macOS 기본 출력이 설정의 장치가 아니어서 틀지 않음")
        return False
    try:
        music.play("", tid, None)
    except Exception as e:
        log.warning("추천 이어 듣기: Apple Music 에 곡을 틀게 하지 못했습니다: %s", str(e)[:200])
        return False
    music.forget()
    return True


am_auto = recommend.EndWatch(
    music, lambda: bool(cfg.recommend_autoplay and apple_music_ready() and amd.source == "applemusic" and not amd.sw["on"]),
    lambda just: recommend.autoplay_am(just, books=_rec_books()), _am_auto_start,
    base=lambda: bool(apple_music_ready() and amd.source == "applemusic" and not amd.sw["on"]))


def _rec_view(d: dict) -> dict:
    return recommend.public(d) | {
        "am": {**rec_snap.state(), "on": apple_music_ready()},
        "books": {"on": book_shelf is not None, "set": bool(cfg.books_dir)},
        "autoplay": bool(cfg.recommend_autoplay)}


def _rec_build() -> dict:
    idx = _rec_note_index()          # 이름마다 물으면 한 번 고를 때 폴더를 수없이 훑는다
    return recommend.build(books=_rec_books(), has_note=lambda name, role: bool(idx and idx.find([[name]], role)),
                           apple=_rec_apple, mark=False)


# 추천을 기억해 두고 바로 낸다(0.5.20, app/reccache.py). 곡이 막 시작했거나, 보관함을 읽거나, 장치 레이트를 맞추는 중이면
# 뒤에서 다시 고르지 않고 기다린다
rec_keep = reccache.Keeper(_rec_build, quiet=lambda: songstore.quiet_now() or (1.0 if scanner.STATE.running or amd.sw["on"] else 0.0),
                           extra=lambda: (bool(cfg.use_apple_music), reccache.Same(_rec_books()), reccache.Same(_rec_note_index())))


@app.get("/api/recommend")
def recommend_get() -> dict:
    """추천 칸들. 미리 골라 둔 것을 바로 낸다(0.5.20). Apple Music 보관함은 받아 둔 요약으로만 답한다(앱에 묻지 않는다 — 읽기는 뒤 스레드가 한다)."""
    return _rec_view(rec_keep.get())


@app.post("/api/recommend/next")
def recommend_next(request: Request):
    """«다른 추천»: 지금 보인 것을 한 번 더 본 것으로 세고 다시 고른다."""
    if (blocked := _guard(request)) is not None:
        return blocked
    return _rec_view(rec_keep.next())


@app.post("/api/recommend/skip")
def recommend_skip(request: Request, body: dict = Body(...)):
    """{id} — «다른 것»: 이 추천을 한동안(recommend.SKIP_DAYS 일) 내지 않는다."""
    if (blocked := _guard(request)) is not None:
        return blocked
    item = str(body.get("id") or "")
    if not _REC_ID.fullmatch(item):
        raise HTTPException(400, "넘길 것을 알 수 없습니다")
    recommend.skip(item)
    rec_keep.poke()              # 빈자리는 뒤에서 다시 골라 채운다
    return {"ok": True}


@app.post("/api/recommend/snapshot")
def recommend_snapshot(request: Request):
    """Apple Music 보관함 요약을 새로 읽게 한다(뒤 스레드가 Music 앱이 재생 중이 아닐 때 읽는다). 기다리지 않는다."""
    if (blocked := _guard(request)) is not None:
        return blocked
    if not apple_music_ready():
        raise HTTPException(404, "Apple Music 앱 연결이 꺼져 있습니다(설정 › 서비스)")
    rec_snap.request()
    return {"am": {**rec_snap.state(), "on": True}}


def _open_music(url: str) -> None:
    """music.apple.com 주소를 이 맥의 Music 앱에서 연다(재생은 하지 않는다 — 사람이 앱에서 누른다). 가짜 모드는 기록만."""
    if AM_FAKE:
        log.info("가짜 모드: Music 앱에서 열기 %s", url)
        return
    import subprocess
    subprocess.run(["/usr/bin/open", "-a", "Music", "music://" + url[len("https://"):]], timeout=10, check=True,
                   capture_output=True)


@app.post("/api/recommend/open")
def recommend_open(request: Request, body: dict = Body(...)) -> dict:
    """{url} — 책이 권한 음반 가운데 보관함에 없는 것을 Music 앱에서 연다(Apple 공개 검색이 준 music.apple.com 주소만).
    보관함에 넣지 않고 틀지 않는다."""
    _am_same_origin(request)
    url = str(body.get("url") or "")
    if not _AM_STORE_URL.fullmatch(url):
        raise HTTPException(400, "열 수 있는 주소가 아닙니다")
    if not apple_music_ready():
        raise HTTPException(404, "Apple Music 앱 연결이 꺼져 있습니다(설정 › 서비스)")
    try:
        _open_music(url)
    except Exception as e:
        log.warning("Music 앱에서 열지 못했습니다: %s", str(e)[:200])
        raise HTTPException(502, "Music 앱에서 열지 못했습니다") from None
    return {"ok": True}


@app.post("/api/recommend/autoplay")
def recommend_autoplay(request: Request, body: dict = Body(...)):
    """{on} — «끝나면 추천 곡 이어 듣기»를 켜고 끈다(설정 › 오디오의 같은 칸)."""
    if (blocked := _guard(request)) is not None:
        return blocked
    on = body.get("on")
    if not isinstance(on, bool):
        raise HTTPException(400, "켜고 끄기만 받습니다")
    ctx = {"local": access.is_local_client(_client(request)), "who": _client(request)}
    code, out = settings.write(cfg, {"recommend_autoplay": on}, SETTING_HOOKS, ctx)
    if code != 200:
        return JSONResponse(out, status_code=code)
    return {"autoplay": bool(cfg.recommend_autoplay)}


# ================================================================ 나만의 재생목록 (0.5.16, app/playlists.py)
# 내 음반의 곡과 Apple Music 보관함의 곡을 섞은 목록. 바꾸는 요청은 이 화면에서 온 JSON 만 받는다(_guard).
# 진행(conductor)이 바깥에 시키는 일은 여기의 _list_* 함수들이다. 장치 볼륨과 Music 앱의 반복은 건드리지 않는다.

LIST_AM_ONCE = 200           # am_tracks 로 한 번에 담는 곡 수(번호로 하나씩 묻는다)


def _list_why(t: dict | None) -> str | None:
    if t and library_missing():
        return DISK_MISSING
    return player.why_not(t)


def _list_add_why(t: dict | None) -> str | None:
    """담지 않을 까닭: 이 판에서 못 트는 형식·보관함에 없는 곡. 디스크가 잠깐 빠진 것은 까닭이 아니다(파일은 틀 때 본다)."""
    return player.why_not(t, check_file=False)


def _list_resolve(items: list[dict]) -> list[dict]:
    return playlists.resolve(items, _list_why, apple_music_ready())


def _list_start_local(ids: list[int], seg, keep: bool) -> dict:
    note = _lib_take(keep)
    return {"keys": player.play_tracks(ids, 0, owner=seg), "note": note}


def _list_start_am(ids: list[str], seg) -> dict:
    """앨범을 트는 길(am_play)과 같다: 기본 출력 확인 → 엔진이 장치를 놓음 → «75 이어 듣기»에 담아 틀기 → 끝남 지켜보기."""
    if not apple_music_ready():
        raise HTTPException(404, playlists.AM_OFF)
    _am_take()
    am_auto.disarm()
    r = _am(music.play_queue, ids)
    if not r["ids"]:
        raise HTTPException(503, f"Apple Music 앱이 «{music.QUEUE_NAME}»에 곡을 담지 못했습니다")
    am_auto.arm(seg)
    log.info("재생목록 → Apple Music: %d곡 중 %d곡을 «%s»에 담아 틂 (맥락 %s%s)", len(ids), len(r["ids"]), music.QUEUE_NAME, r["ctx"] or "?",
             f" · 앱: {r['seen']}" if r["seen"] else "")
    notes = [_AM_LOST] if r["ctx"] == "lost" else []
    if len(r["ids"]) < len(ids):
        notes.append(f"Apple Music 곡 {len(ids)}개 중 {len(r['ids'])}개만 담겼습니다. 나머지는 건너뜁니다")
    return {"ids": r["ids"], "note": " ".join(notes) or None}


def _list_holds(seg) -> bool:
    if seg.kind == "local":
        return player.owner is seg and amd.source != "applemusic"
    return am_auto.owner is seg and amd.source == "applemusic" and apple_music_ready()


def _list_am_now() -> dict | None:
    try:
        return music.now(True)
    except Exception:
        return None


def _list_halt() -> None:
    """토막을 틀지 못했거나, 트는 사이에 사람이 멈췄다: 양쪽 소리를 모두 세운다."""
    snap = player.snapshot()
    if snap.get("state") in ("playing", "paused"):
        player.stop()
    am_auto.disarm()
    if apple_music_ready():
        am = _list_am_now()
        if am and am.get("state") == "playing" and not amd.press("pause"):
            music.command("pause")
            music.forget()


def _list_release(seg) -> None:
    """재생목록 진행이 끝났다: 대기열과 Apple Music 지켜보기에서 그 토막의 표를 뗀다. 소리는 그대로다."""
    player.release(seg)
    am_auto.release(seg)


def _list_local() -> bool:
    """재생목록의 내 음반 토막이 나오는 중인가(그동안은 기본 출력을 되돌리지 않는다)."""
    run = conductor.active()
    return bool(run and run.seg.kind == "local")


def _list_next() -> bool:
    """«다음»이 토막의 마지막 곡에서 눌렸으면 다음 토막을 튼다(맡았으면 True). 기본 출력이 맞지 않으면 앨범과 같은 409 {need_default}
    에 멈춘 자리({id, item})를 붙인다 — 화면이 기본 출력을 바꾼 뒤 그 곡부터 다시 튼다."""
    run = conductor.active()
    try:
        return _play_call(conductor.next)
    except HTTPException as e:
        if run and isinstance(e.detail, dict) and "need_default" in e.detail:
            e.detail["list"] = {"id": run.pid, "item": run.order[run.seg.now]["id"]}
        raise


def _list_ended() -> None:
    """재생목록이 끝났다: 미뤄 둔 기본 출력 되돌리기를 한다. Apple Music 이 소스면 내 음반을 틀 때(_lib_take) 되돌린다."""
    if _kept_default.is_set() and amd.source != "applemusic":
        _kept_default.clear()
        amd.restore_default()


conductor = playlists.Conductor(playlists.Ports(
    resolve=_list_resolve, start_local=_list_start_local, start_am=_list_start_am, holds=_list_holds, local_key=player.current_key,
    local_more=lambda: player.next_id() is not None, am_now=_list_am_now, halt=_list_halt,
    release=_list_release, ended=_list_ended),
    cfg.data_dir / "playlist_run.json")
am_auto.follow = conductor


def _list_take_back(seg) -> dict | None:
    """서버를 다시 켠 뒤(conductor.restore): 적어 둔 토막이 지금 그쪽에 있는 것과 같으면 다시 맡는다. 아니면 None."""
    if seg.kind == "local":
        keys = player.claim(seg.ids, seg)
        return {"keys": keys} if keys else None
    if not apple_music_ready() or amd.source is not None:
        return None
    am = _list_am_now()
    if not am or am.get("state") not in ("playing", "paused") or str(am.get("id") or "") not in seg.queue \
            or (am.get("playlist") or {}).get("name") != music.QUEUE_NAME:
        return None
    amd.source = "applemusic"
    am_auto.arm(seg)
    return {}


def _list_call(fn, *a, **kw):
    try:
        return fn(*a, **kw)
    except playlists.Bad as e:
        raise HTTPException(400, str(e)) from None
    except playlists.Missing as e:
        raise HTTPException(404, str(e)) from None
    except playlists.Refused as e:
        raise HTTPException(409, str(e)) from None


def _list_detail(pid: int) -> dict:
    return _list_call(playlists.detail, pid, _list_why, apple_music_ready())


def _list_am_lookup(ids: list[str]) -> list[dict]:
    """담을 Apple Music 곡의 제목·아티스트·앨범·길이. 화면이 보낸 글은 쓰지 않는다. Music 앱에 묻고, 앱이 꺼져 있으면
    받아 둔 보관함 요약(길이가 없다)으로 채운다. 어느 쪽에도 없는 곡은 빠진다."""
    try:
        got = {t["id"]: t for t in _am(music.tracks_info, sorted(set(ids)))}
    except HTTPException:
        q = ",".join("?" * len(set(ids)))
        got = {r["id"]: r for r in db.rows(f"SELECT id, title, artist, album, album_artist FROM rec_am WHERE id IN ({q})", list(set(ids)))}
        if not got:
            raise
    return [got[i] for i in ids if i in got]


@app.get("/api/playlists")
def playlists_get() -> dict:
    return {"playlists": playlists.listing(apple_music_ready())}


@app.post("/api/playlists")
def playlists_create(request: Request, body: dict = Body(...)):
    """{name} — 새 재생목록(같은 이름이 있어도 된다)."""
    if (blocked := _guard(request)) is not None:
        return blocked
    return _list_call(playlists.create, body.get("name"))


@app.post("/api/playlists/run")
def playlists_run(request: Request, body: dict = Body(...)):
    """{repeat} — 나오고 있는 재생목록의 반복(끝나면 처음부터). Music 앱의 반복은 건드리지 않는다."""
    if (blocked := _guard(request)) is not None:
        return blocked
    if not isinstance(body.get("repeat"), bool):
        raise HTTPException(400, "켜고 끄기만 받습니다")
    _list_call(conductor.set_repeat, body["repeat"])
    return now()


@app.get("/api/playlists/{pid}")
def playlist_get(pid: int) -> dict:
    return _list_detail(pid)


@app.put("/api/playlists/{pid}")
def playlist_rename(request: Request, pid: int, body: dict = Body(...)):
    if (blocked := _guard(request)) is not None:
        return blocked
    p = _list_call(playlists.rename, pid, body.get("name"))
    conductor.renamed(pid, p["name"])
    return p


@app.delete("/api/playlists/{pid}")
def playlist_delete(request: Request, pid: int):
    """목록만 지운다. 음원 파일·Apple Music 보관함·나오고 있는 곡은 그대로다. 이어지던 목록이면 진행만 끝난다."""
    if (blocked := _guard(request)) is not None:
        return blocked
    _list_call(playlists.delete, pid)
    conductor.removed(pid)
    return {"ok": True}


@app.post("/api/playlists/{pid}/items")
def playlist_add(request: Request, pid: int, body: dict = Body(...)):
    """끝에 담는다. {track_ids: [곡 번호…]} · {album_id}(앨범 차례로 모두) · {am_tracks: ["곡 번호"…]} · {am_album: {album, aa}} 가운데 하나.
    답: {added, refused: [{title, why}], playlist: {id, name}}. Apple Music 곡의 제목 등은 서버가 앱에 물어 적는다."""
    if (blocked := _guard(request)) is not None:
        return blocked
    kinds = [k for k in ("track_ids", "album_id", "am_tracks", "am_album") if k in body]
    if len(kinds) != 1:
        raise HTTPException(400, "담을 것을 알 수 없습니다")
    kind, val = kinds[0], body[kinds[0]]
    p = _list_call(playlists.get, pid)
    if kind in ("track_ids", "album_id"):
        if kind == "album_id":
            if isinstance(val, bool) or not isinstance(val, int):
                raise HTTPException(400, "담을 것을 알 수 없습니다")
            val = [r["id"] for r in db.rows("SELECT id FROM tracks WHERE album_id = ? ORDER BY disc, track_no, path", (val,))]
            if not val:
                raise HTTPException(404, "없는 앨범입니다")
        if not isinstance(val, list) or not val or any(isinstance(i, bool) or not isinstance(i, int) for i in val):
            raise HTTPException(400, "담을 것을 알 수 없습니다")
        out = _list_call(playlists.add_local, pid, val, _list_add_why)
    elif kind == "am_tracks":
        if not isinstance(val, list) or not val or not all(isinstance(i, str) and _AM_TID.fullmatch(i) for i in val):
            raise HTTPException(400, "담을 것을 알 수 없습니다")
        if len(val) > LIST_AM_ONCE:
            raise HTTPException(400, f"Apple Music 곡은 한 번에 {LIST_AM_ONCE}곡까지 담을 수 있습니다")
        got = _list_am_lookup(val)
        have = {t["id"] for t in got}
        out = _list_call(playlists.add_am, pid, got, [i for i in val if i not in have])
    else:
        if not isinstance(val, dict):
            raise HTTPException(400, "담을 것을 알 수 없습니다")
        _, got = _am_album_items(val)
        if not got:
            raise HTTPException(409, "보관함에 이 음반의 곡이 없습니다")
        out = _list_call(playlists.add_am, pid, got)
    if not out["added"]:
        why = out["refused"][0]["why"] if out["refused"] else "담을 곡이 없습니다"
        raise HTTPException(409, f"담지 못했습니다: {why}")
    return out | {"playlist": {"id": p["id"], "name": p["name"]}}


@app.put("/api/playlists/{pid}/order")
def playlist_order(request: Request, pid: int, body: dict = Body(...)):
    """{item_ids: [곡 번호 전부를 새 차례로]} — 나오고 있는 진행의 차례는 바뀌지 않는다(다음에 틀 때부터)."""
    if (blocked := _guard(request)) is not None:
        return blocked
    _list_call(playlists.reorder, pid, body.get("item_ids"))
    return _list_detail(pid)


@app.delete("/api/playlists/{pid}/items/{item_id}")
def playlist_remove(request: Request, pid: int, item_id: int):
    if (blocked := _guard(request)) is not None:
        return blocked
    _list_call(playlists.remove, pid, item_id)
    return _list_detail(pid)


@app.post("/api/playlists/{pid}/play")
def playlist_play(request: Request, pid: int, body: dict = Body(default={})):
    """{from_item?, shuffle?} — 재생목록을 튼다. Apple Music 곡으로 시작하는데 macOS 기본 출력이 설정의 장치가 아니면
    앨범과 같이 409 {need_default} 를 준다(나오던 것은 그대로 둔다)."""
    if (blocked := _guard(request)) is not None:
        return blocked
    item, shuffle = body.get("from_item"), body.get("shuffle", False)
    if (item is not None and (isinstance(item, bool) or not isinstance(item, int))) or not isinstance(shuffle, bool):
        raise HTTPException(400, "틀 것을 알 수 없습니다")
    r = _play_call(_list_call, conductor.play, pid, item, shuffle)
    run = conductor.active()
    notes = [r.get("note")]
    if run and run.seg.kind == "local" and any(i["kind"] == "am" for i in run.order) and apple_music_ready() \
            and amd.default_state()["ok"] is not True:
        notes.append("뒤에 Apple Music 곡이 있는데 macOS 기본 출력이 설정의 출력 장치가 아닙니다. 그대로면 그 곡에서 멈춥니다")
    if run and run.seg.kind == "am":
        return _am_after_play(" ".join(x for x in notes if x) or None)
    return now() | ({"note": " ".join(x for x in notes if x)} if any(notes) else {})


# ================================================================ 곡 이야기
# 지금 곡(75 대기열의 지금 곡)의 정보·가사·AI 해설. 자세한 것은 app/story.py.

def current_song() -> dict | None:
    """지금 곡의 기본 정보: 보관함 태그, Apple Music 이 소스면 Music 앱이 알려 준 곡 정보. 지금 곡이 없으면 None."""
    if amd.source == "applemusic" and apple_music_ready():
        am = amd.now()
        return am_song(am) if am else None
    tid = player.snapshot()["current_track_id"]
    return _track_song(tid) if tid else None


_SONG_KEYS = ("title", "artist", "album", "album_artist", "year", "genre", "composer", "performer", "length", "source", "album_id")
_track_song_memo: dict = {"id": None, "song": None}


def _track_song(tid: int) -> dict | None:
    """라이브러리 곡의 기본 정보(곡 이야기·곡 서랍이 쓴다). /api/now 가 매초 부르므로 같은 곡은 기억해 둔다."""
    if _track_song_memo["id"] == tid:
        return _track_song_memo["song"]
    song = _read_song(tid)
    _track_song_memo["id"], _track_song_memo["song"] = tid, song
    return song


_SONG_SQL = ("SELECT t.*, a.title AS a_title, a.album_artist AS a_artist, a.year AS a_year, a.genres AS a_genres "
             "FROM tracks t LEFT JOIN albums a ON a.id = t.album_id")


def _read_song(tid: int) -> dict | None:
    t = db.row(f"{_SONG_SQL} WHERE t.id = ?", (tid,))
    return _song_of(t) if t else None


def _song_of(t: dict) -> dict:
    """_SONG_SQL 한 줄 → 곡 이야기가 쓰는 곡 정보. 곡 열쇠(story.song_key)가 여기서 나온다(재생 때·미리 받아 둘 때 같은 열쇠, 0.5.20)."""
    return {"title": t["title"], "artist": t["artist"] or t["a_artist"], "album": t["a_title"] or t["album_title"],
            "album_artist": t["a_artist"] or t["album_artist"], "year": (t["year"] or t["a_year"] or "")[:4],
            "genre": (t["genres"] or t["a_genres"] or "").replace(";", ", "), "composer": t["composer"],
            "performer": "", "length": t["duration"], "source": "1975", "album_id": t["album_id"]}


def _next_tag() -> str | None:
    """곡 서랍이 묻는다(0.5.9): 지금 곡 다음에 나올 곡의 표. 이미 아는 것만 본다(Music 앱에 묻지 않는다 — 자주 불린다).
    내 음반이면 75 대기열의 다음 곡, Apple Music 이면 Music 이 다음에 틀 곡으로 받아 둔 곡(셔플을 켰어도 Music 이 고른 그 곡). 모르면 None."""
    if amd.source == "applemusic":
        up = amd.upcoming(music.cached(30)) if apple_music_ready() else None
        return f"am:{up['item']}" if up else None
    tid = player.next_id()
    return f"lib:{tid}" if tid else None


def _next_song(tag: str) -> dict | None:
    """그 표의 곡 정보. Apple Music 은 제목밖에 몰라 앱에 한 번 묻고(applemusic.by_title), 같은 제목의 다른 곡이 있으면 받지 않는다(None)."""
    kind, _, x = tag.partition(":")
    if kind == "lib":
        return _read_song(int(x))           # _track_song 의 기억(지금 곡 하나)은 건드리지 않는다
    up = amd.upcoming(music.cached(30))
    if not up or up["item"] != x:
        return None
    try:
        songs = [am_song(s) for s in music.by_title(up["title"]) if amformat.same_title(s["title"], up["title"])]
    except Exception as e:          # osascript 실패·시간 초과: 이번 곡은 미리 받지 않는다
        log.info("다음 곡 정보를 앱에서 읽지 못했습니다: %s", str(e)[:200])
        return None
    keys = {story.song_key(s) for s in songs}
    if len(keys) != 1:
        log.info("다음 곡 «%s»: %s — 미리 받지 않음", up["title"], f"제목이 같은 곡이 {len(keys)}곡" if keys else "보관함에서 찾지 못함")
        return None
    return songs[0]


def _story_quiet(key: str | None, auto: bool, fn, *a, **kw) -> dict:
    """곡 이야기 요청 하나. 화면이 저절로 부른 것(auto=1)이고 곡이 시작한 지 5초(songstore.QUIET)가 안 됐으면 밖에 묻지 않는다
    (2026-12-15: 소리가 자리 잡는 동안 컴퓨터를 조용히 둔다). 받아 둔 것(곡 서랍)은 바로 내고, 밖에 물어야 하는 자리가
    있으면 wait(남은 초)를 붙인다. 화면은 «곡이 자리 잡으면 불러옵니다»를 두고 그 뒤에 다시 묻는다. 사람이 누른 것은 기다리지 않는다."""
    left = songstore.quiet_left(key) if auto else 0.0
    if left <= 0:
        return fn(*a, **kw)
    try:
        with story.holding():
            out = fn(*a, **kw)
    except story.Held:
        return {"found": False, "wait": round(left, 1), "why": story.WAIT_WHY}
    return {**out, "wait": round(left, 1)} if story.waited() else out


@app.get("/api/story")
def story_now(refresh: bool = False, auto: bool = False) -> dict:
    """지금 곡의 이야기. 처음 여는 곡은 MusicBrainz·LRCLIB 에 물어서 2~3초 걸린다(다음부터는 저장해 둔 것).
    refresh=1 은 «곡 정보 추가 찾기»: 저장해 둔 곡 정보를 버리고 다시 찾는다.
    auto=1 은 화면이 저절로 부른 것: 곡이 시작하고 5초 동안은 받아 둔 것만 낸다(_story_quiet)."""
    song = current_song()
    if not song:
        return {"song": None, "why": "재생 중인 곡이 없습니다"}
    return _story_quiet(story.song_key(song), auto and not refresh, story.gather, song, refresh=refresh)


@app.get("/api/story/artist")
def story_artist(key: str, who: int | None = None, auto: bool = False) -> dict:
    """아티스트 약력(위키백과). 영어판뿐이면 한국어로 옮기느라 처음 한 번은 수십 초 걸린다.
    여럿이 함께한 곡은 첫 사람 글과 others(나머지 사람의 자리)를 주고, 화면이 who=자리 로 한 사람씩 받는다(12-14)."""
    return _story_quiet(key, auto, story.artist, key, who)


@app.get("/api/story/composer")
def story_composer(key: str, who: int | None = None, auto: bool = False) -> dict:
    """작곡가 약력(위키백과, 12-14). 연주자와 다른 작곡가가 있을 때만. 모양은 아티스트 약력과 같다."""
    return _story_quiet(key, auto, story.composer, key, who)


@app.get("/api/story/discogs")
def story_discogs(key: str, auto: bool = False) -> dict:
    """Discogs 에서 찾은 음반 정보·크레딧. Discogs 토큰(설정 › 서비스)이 있을 때만 묻는다."""
    return _story_quiet(key, auto, story.discogs, key, cfg.discogs_token)


@app.get("/api/story/fill")
def story_fill(key: str, auto: bool = False) -> dict:
    """MusicBrainz 에 없는 곡의 «채운 줄»(0.5.0): 파일 태그·Apple Music 곡 정보·받아 둔 Discogs + Apple 공개 검색의
    음반 정보(발매일·레이블 — 보관함 밖 Apple Music 곡만, «Apple Music 앱» 연결을 켰을 때만). 곡 이야기 첫 화면은 밖에 묻지 않고
    만들어 두고(fill.more), 화면이 이 길로 한 번 더 묻는다."""
    return _story_quiet(key, auto, story.fill, key)


@app.get("/api/story/album")
def story_album(key: str, auto: bool = False) -> dict:
    """앨범 정보: 위키백과 글(있으면)과 길이·형식·발매일·추가한 날. 뒤의 셋은 라이브러리에 있는 앨범만 안다."""
    return _story_quiet(key, auto, _story_album, key)


def _story_album(key: str) -> dict:
    out = story.album(key)
    song = story._get("song", key) or {}
    out["title"] = song.get("album") or (out.get("release") or {}).get("title") or ""
    a = db.row("SELECT * FROM albums WHERE id = ?", (song["album_id"],)) if song.get("album_id") else None
    if a:
        t = db.row("SELECT COUNT(*) AS n, SUM(duration) AS secs FROM tracks WHERE album_id = ?", (a["id"],)) or {}
        out["local"] = {"tracks": t.get("n") or 0, "seconds": t.get("secs") or 0, "format": a["format"],
                        "year": a["year"], "added_at": a["added_at"], "album_id": a["id"]}
    out["alt"] = _album_alt(key, song, a, bool(out.get("found")))
    return out


_FOLDER_CATNO = re.compile(r"^\s*\[([^\]]{2,30})\]")


def _album_catno(a: dict) -> tuple[str, str]:
    """라이브러리 앨범의 음반 번호와 출처: 태그 catalog, 없으면 폴더 이름의 «[ECM 2849] …»."""
    if a["catalog"]:
        return a["catalog"], "태그"
    folder = unicodedata.normalize("NFC", (a["key"] or "").rsplit("/", 1)[-1])
    m = _FOLDER_CATNO.match(folder)
    return (m.group(1).strip(), "폴더 이름") if m else ("", "")


ecm.catno_of = lambda a: _album_catno(a)[0]


def _is_ecm_album(a: dict) -> bool:
    return ecm.is_ecm(a["label"], a["genre_folder"], _album_catno(a)[0])


def _ecm_stream(album: str, artist: str, names: list[str], year, keys: list[str], note: dict | None = None) -> dict | None:
    """보관함 밖 음반(Apple Music)의 ECM 공식 정보(0.5.17). 밖에 묻지 않는다: 받아 둔 것을 주고, 없으면 뒤에서 찾게 맡긴다.
    쓰던 원천이 곡 정보를 저장한 뒤에 ECM 으로 보강한다(요청 12-24). 그래서 ECM 음반인지는 이미 저장한 정보로만 안다 —
    Apple 공개 검색의 레이블(저작권 줄), Discogs 의 레이블, 내 CD 노트의 레이블. 어디에도 ECM 이 없으면 묻지 않는다.
    보관함 앨범으로 받아 둔 음반이면 그 증거가 없어도 제목·아티스트로 찾아 쓴다."""
    if not album or not (artist or names):
        return None
    who = story._first_artist(artist)
    on = story._apple_hit("origname", story._norm(who)) or {}        # «키스 자렛» → Keith Jarrett(이미 알아 둔 원어 이름)
    f = ecm.facts(album, on.get("name") or artist, "", year, [artist] + names)
    hit = ecm.known(f) or ecm.lookup(f, fetch=False)
    if hit:
        return hit
    labels = [(note or {}).get("label"), (_rec_apple(artist, album) or {}).get("label")]
    for k in keys:
        labels += (story._get("discogs", k) or {}).get("labels") or []
    if any(ecm.is_ecm(str(x or "")) for x in labels) and ecm.want(f):
        return {"found": False, "why": "ECM 사이트에서 이 음반을 찾는 중입니다. 찾으면 여기 맨 위에 보입니다"}
    return None


def _album_ecm(key: str, a: dict | None, song: dict, note: dict | None, fetch: bool) -> dict | None:
    """앨범 정보에 붙일 ECM 공식 정보. 보관함 앨범은 없으면 그 자리에서 찾고(fetch), 보관함 밖은 뒤에 맡긴다."""
    try:
        if a:
            return ecm.lookup(ecm.album_facts(a), fetch) if _is_ecm_album(a) else None
        return _ecm_stream(song.get("album") or "", song.get("album_artist") or song.get("artist") or "",
                           [song.get("artist") or ""], song.get("year"), [key], note)
    except Exception:                       # 여기서 잘못돼도 앨범 정보의 다른 자리는 뜬다
        log.exception("ECM 정보 실패")
        return None


def _ecm_after(key: str, song: dict) -> None:
    """곡 서랍이 곡 하나의 글을 다 저장한 뒤(songstore._after): 보관함 밖의 ECM 음반이면 뒤에서 공식 정보를 찾게 맡긴다.
    보관함 앨범은 미리 받기(ecm.start)가 맡는다."""
    if not song.get("album_id"):
        _album_ecm(key, None, song, None, False)


def _ecm_recheck(song: dict) -> None:
    """story.revalidate 의 한 걸음: 이 곡의 앨범에 받아 둔 ECM 정보가 있으면 하루에 한 번 다시 확인한다(보관함 앨범만)."""
    a = db.row("SELECT * FROM albums WHERE id = ?", (song["album_id"],)) if song.get("album_id") else None
    if a:
        ecm.recheck(ecm.album_facts(a))


story.ecm_recheck = _ecm_recheck


def _album_alt(key: str, song: dict, a: dict | None, found: bool) -> dict:
    """MusicBrainz·위키백과 말고 앨범 정보를 얻는 곳. 어디서 왔는지 이름을 붙여 돌려준다.
    ecm = ECM 공식 정보(0.5.17, 화면은 맨 위에 둔다), tags = 파일 태그·폴더 이름, note = 옵시디언 CD 노트, discogs = Discogs 음반 정보.
    Discogs 는 위키백과 글이 없을 때만 새로 묻는다(이미 받아 둔 것이 있으면 그것은 쓴다)."""
    alt: dict = {}
    if a:
        catno, catno_from = _album_catno(a)
        tags = {"label": a["label"] or "", "catalog": catno, "catalog_from": catno_from,
                "genres": [g.strip() for g in (a["genres"] or "").split(";") if g.strip()], "year": a["year"] or ""}
        if tags["label"] or tags["catalog"] or tags["genres"]:
            alt["tags"] = tags
    if vault:
        title = (a["title"] if a else "") or song.get("album") or ""
        who = (a["album_artist"] if a else "") or song.get("album_artist") or song.get("artist") or ""
        try:
            note = vault.find_cd_note(title, who, [song.get("artist") or ""], with_text=True) if title else None
        except OSError:
            note = None
        if note:
            alt["note"] = note
    # 위키백과 글이 있어도 태그·폴더에 음반 번호가 없으면 Discogs 에 묻는다(음반 번호 줄을 채우려고)
    has_catno = bool((alt.get("tags") or {}).get("catalog"))
    g = story._get("discogs", key) if found and has_catno else story.discogs(key, cfg.discogs_token)
    if g and g.get("found") and "catnos" not in g:
        g = story.discogs(key, cfg.discogs_token)
    if g and g.get("found"):
        alt["discogs"] = {k: g.get(k) for k in ("title", "artist", "year", "released", "country", "labels",
                                                "catnos", "formats", "genres", "notes", "url")}
    elif g and not found and not g.get("off"):
        alt["discogs_why"] = g.get("why") or ""
    e = _album_ecm(key, a, song, alt.get("note"), True)
    if e and e.get("found"):
        alt["ecm"] = e
    elif e:
        alt["ecm_why"] = e.get("why") or ""
    return alt


@app.post("/api/story/write")
def story_write(body: dict = Body(...)) -> dict:
    """AI 해설 한 편. 같은 곡·같은 종류는 저장해 둔 것을 돌려준다(refresh=true 면 새로 쓴다)."""
    try:
        return story.write(str(body.get("key", "")), str(body.get("style", "")), bool(body.get("refresh")))
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get("/api/system")
def system() -> dict:
    snap = player.snapshot()
    log_url = None
    if vault and vault.log_dir:
        month = vault.log_dir / f"{dt.date.today():%Y-%m}.md"
        log_url = vault.open_url(month) if month.exists() else None
    return {"connected": snap["connected"], "error": snap["error"],
            "engine": {"fake": engine.fake, "socket": str(engine.sock), "pid": engine.pid(), "spawned": engine.spawned,
                       "adopted": engine.adopted, "gave_up": engine.gave_up, "binary": engine.binary.exists(),
                       "version": engine.info.get("engine_version"), "state_file": str(engine.state_file)},
            "output_device": cfg.output_device, "output_device_name": cfg.output_device_name,
            "library_root": cfg.library_root, "library_missing": library_missing(),
            "vault": cfg.vault_root if vault else None,
            "listening_log_dir": cfg.listening_log_dir if vault else None,
            "cd_notes_dir": cfg.cd_notes_dir if vault else None,
            "listening_log_url": log_url, "scan": scanner.STATE.as_dict(), "db_connections": db.open_connections(),
            "max_open_files": __import__("resource").getrlimit(__import__("resource").RLIMIT_NOFILE)[0],
            "user_name": cfg.user_name, "needs_setup": settings.needs_setup(cfg), "version": config.VERSION,
            "started_at": STARTED_AT, "first_run": settings.first_run(cfg),
            "server_name": config.server_display_name(cfg),
            "apple_music": {"ready": apple_music_ready(), "fake": AM_FAKE, "source": amd.source},
            # 켤 때 config.json 이 깨졌거나 값이 틀려 사본·기본값으로 켰으면 그 사정(한국어 문장), 없으면 None
            "config_problem": config.problem()}


# ================================================================ 설정
# 표·검사는 app/settings.py. 바꾸는 요청(PUT·다시 켜기)은 이 화면에서 온 JSON 만 받는다.

def _set_library_root(path: str) -> None:
    """라이브러리가 비어 있을 때(처음 설정) 음원 폴더를 바로 적용하면 곧바로 훑는다."""
    threading.Thread(target=scanner.scan, args=(path, False, cfg.library_layout), daemon=True).start()


def _set_library_layout(layout: str) -> None:
    """폴더 구조를 바꾸면 음원 폴더를 다시 읽는다. 목록을 만든 구조와 다르면 scanner 가 전부 다시 읽는다.
    훑는 중이면 끝나기를 기다린 뒤 한다. 디스크가 빠져 있으면 읽지 않는다(목록을 지우지 않는다)."""
    def run() -> None:
        while scanner.STATE.running:
            time.sleep(0.5)
        if cfg.library_root and cfg.library_layout == layout and not library_missing():
            scanner.scan(cfg.library_root, layout=layout)
    threading.Thread(target=run, name="layout-rescan", daemon=True).start()


def _set_use_apple_music(on: bool) -> None:
    """설정 › 서비스에서 Apple Music 앱을 껐다: 소스를 비우고 레이트 맞추기를 멈춘다(앱에 더 묻지 않는다)."""
    if not on and amd.source == "applemusic":
        amd.source = None
        amd.reset()


SETTING_HOOKS = {"library_root": _set_library_root, "library_layout": _set_library_layout,
                 "output_device": _set_output_device, "use_apple_music": _set_use_apple_music,
                 # 엔진을 띄울 때만 넘기는 값: 감시가 엔진이 멈춰 있을 때 다시 띄운다(player._restart_for_flags)
                 "engine_release_after": lambda _v: player.wake(),
                 "backup_auto": lambda _v: backup.wake(), "backup_every_days": lambda _v: backup.wake()}


def _guard(request: Request) -> JSONResponse | None:
    why = settings.same_origin_json(request.headers)
    if why:
        log.warning("설정 요청을 막음(%s): %s", request.url.path, why)
        return JSONResponse({"detail": why}, status_code=403)
    return None


def _guard_read(request: Request) -> JSONResponse | None:
    """읽기만 하지만 남의 페이지에 보이면 안 되는 GET(폴더 목록·서버 기록)."""
    why = settings.same_origin_read(request.headers)
    if why:
        log.warning("읽기 요청을 막음(%s): %s", request.url.path, why)
        return JSONResponse({"detail": why}, status_code=403)
    return None


async def _json_body(request: Request):
    try:
        return json.loads(await request.body() or b"null")
    except ValueError:
        return None


def _client(request: Request) -> str:
    return request.client.host if request.client else ""


def _access_ctx(request: Request) -> dict:
    """설정 화면이 알아야 할 이 요청의 처지: 이 컴퓨터 자신에서 왔는가, 로그인 쿠키가 맞는가."""
    return {"local": access.is_local_client(_client(request)),
            "logged_in": access.check_cookie(access.cookie_from(request.headers.get("cookie")), cfg.session_secret)}


def _engine_about() -> dict:
    """설정 › 대하여의 재생 엔진 줄."""
    return {"binary": str(engine.binary), "built": engine.binary.exists(), "socket": str(engine.sock),
            "fake": engine.fake, "pid": engine.pid(), "connected": player.connected,
            "version": engine.info.get("engine_version"), "state_file": str(engine.state_file)}


@app.get("/api/settings")
def settings_get(request: Request) -> dict:
    return settings.read(cfg, _access_ctx(request), _engine_about())


@app.put("/api/settings")
async def settings_put(request: Request):
    """{values: {설정: 값}, current_password} — 모두 검사한 뒤 저장한다. 틀린 곳이 있으면 400 과 errors.
    접속 비밀번호를 정하거나 바꾸면 보낸 기기에 새 로그인 쿠키를 준다(서명 열쇠가 바뀌어 옛 쿠키는 모두 못 쓴다)."""
    if (blocked := _guard(request)) is not None:
        return blocked
    body = await _json_body(request)
    values = body.get("values") if isinstance(body, dict) else None
    ctx = {"local": access.is_local_client(_client(request)), "who": _client(request),
           "current": body.get("current_password") if isinstance(body, dict) else None}
    code, out = await run_in_threadpool(settings.write, cfg, values, SETTING_HOOKS, ctx)
    session = out.pop("session", None)
    resp = JSONResponse(out, status_code=code)
    if session == "issue":
        resp.headers.append("set-cookie", access.set_cookie_header(access.make_cookie(cfg.session_secret)))
    elif session == "clear":
        resp.headers.append("set-cookie", access.clear_cookie_header())
    return resp


# ================================================================ 접속 비밀번호 (app/access.py)
# 막기는 AccessMiddleware 가 한다. 여기에는 로그인 화면과 «모든 기기 로그아웃»만 있다.

def _login_html(error: str = "", status: int = 200, retry: int = 0) -> HTMLResponse:
    headers = {"cache-control": "no-store"}
    if retry:
        headers["retry-after"] = str(retry)
    return HTMLResponse(access.login_page(error, bool(cfg.access_local_free)), status_code=status, headers=headers)


def _already_in(request: Request) -> bool:
    return ((cfg.access_local_free and access.is_local_client(_client(request)))
            or access.check_cookie(access.cookie_from(request.headers.get("cookie")), cfg.session_secret))


@app.get("/login")
def login_get(request: Request):
    """비밀번호가 없거나 이미 들어와 있으면 첫 화면으로."""
    if not cfg.access_password or _already_in(request):
        return RedirectResponse("/", status_code=303)
    return _login_html()


@app.post("/login")
async def login_post(request: Request):
    """양식(password, next). 맞으면 쿠키를 주고 next(이 서버 안의 화면만)로. 틀리면 주소마다 늦춘다(access.Limiter)."""
    if not cfg.access_password:
        return RedirectResponse("/", status_code=303)
    if settings._foreign_origin(request.headers):
        log.warning("로그인 요청을 막음: 다른 곳에서 온 요청")
        return _login_html("다른 곳에서 온 요청이라 받지 않습니다", 403)
    ctype = (request.headers.get("content-type") or "").split(";", 1)[0].strip().lower()
    body = await request.body()
    if ctype != "application/x-www-form-urlencoded" or len(body) > 4096:
        return _login_html("로그인 양식으로 보내 주세요", 400)
    form = access.parse_form(body)
    who = _client(request)
    if wait := access.LIMITER.wait(who):
        return _login_html(f"여러 번 틀려서 잠시 막았습니다. {wait}초 뒤에 다시 해 주세요", 429, wait)
    ok = await run_in_threadpool(access.verify_password, form.get("password"), cfg.access_password)
    if not ok:
        wait = access.LIMITER.fail(who)
        log.warning("로그인 실패(%s)%s", who, f" · {wait}초 막음" if wait else "")
        return _login_html("비밀번호가 맞지 않습니다" + (f". {wait}초 뒤에 다시 해 주세요" if wait else ""), 401, wait)
    access.LIMITER.ok(who)
    log.info("로그인(%s)", who)
    resp = RedirectResponse(access.safe_next(form.get("next")), status_code=303)
    resp.headers.append("set-cookie", access.set_cookie_header(access.make_cookie(cfg.session_secret)))
    return resp


@app.post("/api/access/logout-all")
async def access_logout_all(request: Request):
    """서명 열쇠를 새로 만들어 그동안 준 로그인 쿠키를 모두 못 쓰게 한다. 누른 기기에는 새 쿠키를 준다."""
    if (blocked := _guard(request)) is not None:
        return blocked
    if not cfg.access_password:
        return JSONResponse({"ok": False, "detail": "접속 비밀번호가 없어 로그아웃할 것이 없습니다"}, status_code=400)
    try:
        await run_in_threadpool(config.set_secret, cfg, "session_secret", access.new_secret())
    except config.SecretError as e:
        log.error("모든 기기 로그아웃 실패: %s", e)
        return JSONResponse({"ok": False, "detail": f"{config.secret_label()}에 저장하지 못했습니다: {e}"}, status_code=500)
    log.info("모든 기기 로그아웃(%s)", _client(request))
    resp = JSONResponse({"ok": True})
    resp.headers.append("set-cookie", access.set_cookie_header(access.make_cookie(cfg.session_secret)))
    return resp


# ================================================================ 백업 (app/backup.py)
# 만들기·지우기·되돌리기는 _guard(이 화면의 JSON 만), 목록은 _guard_read(백업 이름·크기가 남에게 보이지 않게).

def _backup_error(e: backup.BackupError) -> JSONResponse:
    return JSONResponse({"ok": False, "detail": str(e)}, status_code=e.status)


@app.post("/api/backup")
async def backup_create(request: Request):
    """지금 백업. 일꾼 스레드에서 만든다(데이터베이스가 크면 몇 초). 답: {ok, name, size}."""
    if (blocked := _guard(request)) is not None:
        return blocked
    try:
        made = await run_in_threadpool(backup.create, cfg, "manual")
    except backup.BackupError as e:
        return _backup_error(e)
    return {"ok": True, **made}


@app.get("/api/backups")
def backup_list(request: Request):
    """백업 폴더의 백업(이 프로그램 이름 꼴의 파일만)과 자동 백업 상태·되돌리기 상태."""
    if (blocked := _guard_read(request)) is not None:
        return blocked
    return backup.overview(cfg)


@app.delete("/api/backups/{name}")
async def backup_delete(name: str, request: Request):
    if (blocked := _guard(request)) is not None:
        return blocked
    try:
        await run_in_threadpool(backup.delete, cfg, name)
    except backup.BackupError as e:
        return _backup_error(e)
    except OSError as e:
        return JSONResponse({"ok": False, "detail": f"지우지 못했습니다({type(e).__name__})"}, status_code=500)
    return {"ok": True}


@app.post("/api/backups/{name}/restore")
async def backup_restore(name: str, request: Request):
    """{confirm: true, force} — 백업을 검사하고 «되돌리기 전 백업»을 만든 뒤, 다음에 켤 때 바꿔 놓도록 준비한다.
    재생 중이거나 대기열에 다음 곡이 있으면 force 없이는 409(되돌리면 대기열도 백업 때로 돌아간다)."""
    if (blocked := _guard(request)) is not None:
        return blocked
    body = await _json_body(request)
    body = body if isinstance(body, dict) else {}
    if body.get("confirm") is not True:
        return JSONResponse({"ok": False, "detail": "되돌리려면 confirm 을 true 로 보내야 합니다"}, status_code=400)
    if not body.get("force") and (busy := _playback_busy()):
        return JSONResponse({"ok": False, "detail": busy + " 되돌리면 대기열도 백업 때로 돌아갑니다."}, status_code=409)
    try:
        out = await run_in_threadpool(backup.stage_restore, cfg, name)
    except backup.BackupError as e:
        return _backup_error(e)
    return {"ok": True, "restart_needed": True, "can_restart": settings.supervised(), **out}


@app.delete("/api/backups-pending")
async def backup_restore_cancel(request: Request):
    """준비해 둔 되돌리기를 취소한다(다시 켜기 전이면). «되돌리기 전 백업»은 남는다."""
    if (blocked := _guard(request)) is not None:
        return blocked
    try:
        done = await run_in_threadpool(backup.cancel_pending)
    except backup.BackupError as e:
        return _backup_error(e)
    return {"ok": True, "cancelled": done}


def _playback_busy() -> str | None:
    """재생 중이거나 대기열에 다음 곡이 남아 있으면 까닭을 돌려준다."""
    snap = player.snapshot()
    with player.lock:
        upcoming = len(player.queue) - (player.current + 1 if player.current is not None else 0)
    if snap["state"] in ("playing", "paused") or upcoming > 0:
        return ("지금 재생 중이거나 대기열에 다음 곡이 남아 있습니다. 대기열은 그대로 남고, 다시 켜는 동안에도 "
                "재생 엔진은 계속 돕니다.")
    return None


def _exit_for_restart() -> None:
    time.sleep(0.8)                     # 답이 화면에 닿을 틈
    log.info("설정 화면에서 다시 켜기: 서버를 끕니다. tools/run.sh 가 다시 켭니다(재생 엔진은 그대로 둡니다)")
    _RESTARTING.set()
    try:
        player.shutdown()               # 대기열을 적어 둔다
    except Exception:
        log.exception("끄기 전 정리 실패")
    # tools/run.sh 는 이 3 을 «다시 켜 달라»로 읽고 바로 다시 켠다.
    os._exit(3)


@app.post("/api/restart")
async def restart(request: Request):
    """{force} — 서버를 끄고 tools/run.sh 가 다시 켜게 한다. 재생 중이면 force 없이는 409.
    재생 엔진은 끄지 않는다. 다시 켜진 서버가 엔진에 붙어 틀던 곡을 이어받는다."""
    if (blocked := _guard(request)) is not None:
        return blocked
    body = await _json_body(request)
    force = bool(body.get("force")) if isinstance(body, dict) else False
    if not force and (busy := _playback_busy()):
        return JSONResponse({"ok": False, "restarting": False, "detail": busy}, status_code=409)
    if not settings.supervised():        # 끄면 다시 켜 줄 것이 없다: 끄지 않는다
        return {"ok": False, "restarting": False,
                "detail": "이 서버는 tools/run.sh 로 켜지지 않아 스스로 다시 켤 수 없습니다. 끄고 tools/run.sh 로 다시 켜 주세요."}
    threading.Thread(target=_exit_for_restart, name="restart", daemon=True).start()
    return {"ok": True, "restarting": True, "started_at": STARTED_AT}


# ================================================================ 폴더 고르기·라이브러리 숫자·캐시·서버 기록·AI 해설 상태
# 바꾸는 요청(POST)은 _guard, 남에게 보이면 안 되는 읽기(폴더 목록·기록)는 _guard_read 로 막는다.


@app.get("/api/fs/dirs")
def fs_dirs(request: Request, path: str = ""):
    """폴더 고르기: path 안의 폴더만(파일·숨은 폴더 없이). 비우면 홈 폴더. 폴더 구조가 드러나서 다른 곳에서 온 요청은 막는다."""
    if (blocked := _guard_read(request)) is not None:
        return blocked
    code, out = settings.list_dirs(path)
    return JSONResponse(out, status_code=code)


@app.get("/api/library/check")
def library_check(request: Request, path: str = ""):
    """음원 폴더 확인(설정 › 저장장치): 있는지·읽을 수 있는지·음원 파일이 대강 몇 개인지. 파일 이름만 보고 내용은 열지 않는다.
    폴더 구조가 드러나서 다른 곳에서 온 요청은 막는다(폴더 고르기와 같은 규칙)."""
    if (blocked := _guard_read(request)) is not None:
        return blocked
    code, out = settings.library_check(path)
    return JSONResponse(out, status_code=code)


@app.get("/api/checkup")
def checkup_get(request: Request, fresh: bool = False):
    """설정 › 점검(읽기만): 처음 쓰는 사람이 확인할 것. 화면이 그 탭을 열 때만 부른다(서버가 되풀이해 돌리지 않는다).
    fresh=true 면 담아 둔 것(음원 폴더 세기·프로그램 목록)을 버리고 다시 본다."""
    if (blocked := _guard_read(request)) is not None:
        return blocked
    if fresh:
        checkup.clear_cache()
    tracks = db.row("SELECT COUNT(*) AS n FROM tracks")["n"]
    return checkup.run(cfg, engine=_engine_about(), devices=output_devices, tracks=tracks,
                       apple_ready=apple_music_ready(), ai=lambda: story.ai_ready())


@app.get("/api/library/stats")
def library_stats() -> dict:
    """설정 › 라이브러리: 앨범·트랙 수, 전체 길이·용량, 형식별 곡 수(이 판에서 못 트는 형식 표시), 마지막 훑기에서
    읽지 못한 파일, 캐시 크기."""
    t = db.row("SELECT COUNT(*) AS n, COALESCE(SUM(duration), 0) AS secs, COALESCE(SUM(size), 0) AS bytes FROM tracks")
    formats = db.rows("SELECT COALESCE(NULLIF(codec, ''), '알 수 없음') AS codec, COUNT(*) AS n FROM tracks "
                      "GROUP BY 1 ORDER BY n DESC, codec")
    for f in formats:
        f["playable"] = codec_note(f["codec"]) is None
    st = scanner.STATE
    return {"albums": db.row("SELECT COUNT(*) AS n FROM albums")["n"], "tracks": t["n"], "seconds": t["secs"],
            "bytes": t["bytes"], "formats": formats, "skipped": list(st.skipped), "skipped_total": st.skipped_total,
            "scan_finished_at": st.finished_at, "cache": _cache_usage(),
            "root": cfg.library_root, "missing": library_missing()}


def _cache_usage() -> dict:
    """설정 › 라이브러리의 캐시 줄. 0.5.0: Apple Music 곡별 형식(«캐시 지우기»가 함께 지운다)·참여 정보(지우지 않는다 — 다시 만들려면
    밖에 다시 물어야 한다)를 덧붙인다."""
    cache = media.cache_usage(cfg.cache_dir)
    for k, fn in (("am_format", amstore.format_stats), ("people", people.stats)):
        try:
            cache[k] = fn()
        except Exception:
            log.exception("캐시 줄을 읽지 못했습니다: %s", k)
    return cache


@app.post("/api/cache/clear")
async def cache_clear(request: Request):
    """다시 만들 수 있는 캐시만 지운다: data/cache/art(표지 줄인 그림)·Apple Music 곡별 형식(0.5.0, 다시 틀면 다시 안다).
    library.db·queue.json·들은 기록·곡 이야기·곡 넘김 기록은 건드리지 않는다(media.clear_cache 는 그 폴더 밖을 보지 않는다)."""
    if (blocked := _guard(request)) is not None:
        return blocked
    done = await run_in_threadpool(media.clear_cache, cfg.cache_dir, ("art",))
    done["am_format"] = await run_in_threadpool(amstore.clear_formats)    # Apple Music 곡별 형식(0.5.0) — 다시 틀면 다시 안다
    log.info("캐시 지움: %s", ", ".join(f"{k} {v['files']}개" for k, v in done.items()))
    return {"ok": True, "done": done, "cache": _cache_usage()}


@app.get("/api/log/tail")
def log_tail(request: Request, n: int = 200):
    """서버 기록 파일(settings.log_path() 한 곳)의 끝 n줄. 다른 파일은 열지 않는다.
    기록에는 비밀값을 남기지 않지만(설정 바꿈은 칸 이름만), 혹시 섞여도 보이지 않게 한 번 더 가린다."""
    if (blocked := _guard_read(request)) is not None:
        return blocked
    path = settings.log_path()
    if not path:
        return {"path": None, "lines": [],
                "why": "기록 파일을 알 수 없습니다. tools/run.sh 로 켜지 않았으면 기록은 켠 터미널에 나옵니다"}
    n, chunk = max(1, min(n, 1000)), 256 * 1024
    try:
        with open(path, "rb") as fh:
            size = fh.seek(0, os.SEEK_END)
            fh.seek(max(0, size - chunk))
            data = fh.read(chunk)
    except OSError as e:
        return {"path": path, "lines": [], "why": f"기록 파일을 읽지 못했습니다({type(e).__name__})"}
    lines = data.decode("utf-8", "replace").splitlines()
    if size > chunk:
        lines = lines[1:]                 # 잘린 첫 줄
    hide = [v for v in _secret_values() if len(v) >= 6]
    return {"path": path, "lines": [mask_secrets(x, hide) for x in lines[-n:]]}


# 비밀값처럼 보이는 글(API 키·토큰 꼴, «Bearer …», «api_key=…»): 지금 비밀값을 몰라도 가린다(서버 기록 보기).
_SECRET_LIKE = re.compile(
    r"(sk-(?:ant-|proj-)?[A-Za-z0-9_-]{16,}|AIza[0-9A-Za-z_-]{20,}|(?i:bearer)\s+[A-Za-z0-9._~+/=-]{12,}"
    r"|(?i:x-goog-api-key|x-api-key|api[_-]?key|token|password|secret)[\"']?\s*[:=]\s*[\"']?[A-Za-z0-9._~+/=-]{8,})")


def mask_secrets(line: str, known=()) -> str:
    """기록 한 줄에서 비밀값을 가린다: 지금 비밀값(known)은 그대로 찾아서, 모르는 것은 꼴(_SECRET_LIKE)로."""
    for v in known:
        line = line.replace(v, "…")
    return _SECRET_LIKE.sub(lambda m: m.group(0)[:min(6, len(m.group(0)) // 3)] + "…(가림)", line)


@app.get("/api/ai/status")
def ai_state() -> dict:
    """설정 › 서비스의 AI 해설 상태(읽기만): 켜고 끄기, 고른 연결, 쓸 수 있는지(로그인 방식·키가 있는지만 — 키 값·계정은 내보내지 않는다)."""
    return {"on": bool(cfg.use_ai), "backends": story.AI_BACKENDS, **story.ai_ready()}


@app.post("/api/ai/test")
def ai_test(request: Request):
    """설정 › 서비스의 «연결 시험»: 사람이 누를 때만, 고른 연결로 아주 짧은 요청 하나를 보낸다(요금이 조금 붙을 수 있다).
    AI 해설을 꺼 두었으면 보내지 않는다. 오류 문장에도 키 값은 넣지 않는다."""
    if (blocked := _guard(request)) is not None:
        return blocked
    try:
        return story.test_backend()
    except ValueError as e:
        return JSONResponse({"ok": False, "detail": mask_secrets(str(e), [v for v in _secret_values() if len(v) >= 6])},
                            status_code=400)


@app.exception_handler(PlayerError)
def _player_error(_, exc: PlayerError):
    return JSONResponse({"detail": str(exc)}, status_code=400)


@app.exception_handler(EngineError)
def _engine_error(_, exc: EngineError):
    return JSONResponse({"detail": f"재생 엔진: {exc}"}, status_code=503)


class WebFiles(StaticFiles):
    """화면 파일(index.html·app.js·app.css). 브라우저가 고치기 전 app.js 를 계속 쓰지 않도록
    열 때마다 바뀌었는지 묻게 한다(안 바뀌었으면 304 로 짧게 끝난다).
    2026-12-08: 사파리가 옛 app.js 로 «재생 중인 곡 없음»을 띄운 일이 있었다."""

    def file_response(self, *args, **kwargs):
        resp = super().file_response(*args, **kwargs)
        resp.headers["Cache-Control"] = "no-cache"
        return resp


app.mount("/", WebFiles(directory=WEB, html=True), name="web")


def main() -> None:
    import uvicorn
    uvicorn.run(app, host=cfg.listen_host, port=cfg.listen_port, log_level="warning")


if __name__ == "__main__":
    main()
