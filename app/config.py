"""75 streams of music 설정.

설정과 자료는 macOS 표준 자리 ~/Library/Application Support/75 streams of music/ 에 둔다(config.json, data/).
시험할 때는 M1975_HOME 으로 다른 폴더를 쓴다.
비밀값(secret_store.KEYS: 토큰·API 키·접속 비밀번호 해시·서명 열쇠)은 config.json 에 두지 않고 키체인에 둔다(app/secret_store.py).
기본값에는 누구의 경로·주소·이름도 넣지 않는다. 쓰는 사람이 설정 화면에서 채운다.
새로 설치한 사람의 기본값과 이미 있던 설정 파일의 기본값이 다른 항목이 있다(LEGACY_DEFAULTS): 설정 파일이 이미 있는데
그 항목이 적혀 있지 않으면 예전 판의 기본값으로 켠다. 기본값을 바꿔도 이미 쓰던 설치의 동작은 바뀌지 않게 하려는 것이다.
config.json 이 깨져도 서버는 켜진다. 깨진 파일은 옆에 config.broken-<날짜시각>.json 으로 남기고,
마지막으로 잘 읽힌 설정의 사본(config.last-good.json, 비밀값은 없다)으로 켠다. 사본도 없으면 기본값으로 켠다.
무슨 일이 있었는지는 기록과 problem()(/api/system 의 config_problem)에 남는다.
"""
from __future__ import annotations

import copy
import datetime as dt
import json
import logging
import os
import re
import shutil
import socket
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

from . import secret_store
from .secret_store import SecretError

log = logging.getLogger("1975")

APP_NAME = "75 streams of music"
# 판 번호의 원본은 여기 한 곳이다. 서버(/api/system·설정 › 대하여·백업 manifest·밖에 밝히는 이름)가 이 값을 읽는다.
VERSION = "0.5.20"
# 코드 자리(web/·engine/ 도 여기 있다): 프로젝트 맨 위.
ROOT = Path(__file__).resolve().parent.parent
DEFAULT_HOME = Path.home() / "Library" / "Application Support" / APP_NAME
SECRET_KEYS = secret_store.KEYS
LAST_GOOD_NAME = "config.last-good.json"     # 마지막으로 잘 읽힌(또는 저장한) 설정의 사본. 비밀값은 넣지 않는다
# 값의 꼴은 맞아도 서버를 켤 수 없는 값(포트 번호 범위 밖이면 uvicorn 이 켜지다 죽는다). 이 범위 밖이면 기본값으로 켠다.
_RANGES = {"listen_port": (1, 65535), "am_rate_settle": (0, 30), "engine_release_after": (0, 3600)}
# 고를 수 있는 값만 받는 항목. 이 밖의 값이면 그 항목만 기본값으로 켠다.
AI_BACKENDS = ("", "claude_api", "claude_code", "openai_api", "codex", "gemini_api")
_CHOICES = {"ai_backend": AI_BACKENDS}
_ALIASES = {"ai_backend": {"api": "claude_api"}}       # 예전 이름 → 지금 이름
# 설정 파일이 이미 있는데 항목이 적혀 있지 않을 때 쓰는 값(예전 판의 기본값). 새로 설치(설정 파일 없음)에는 쓰지 않는다.
# listen_host: 예전 판은 집 안 네트워크에 열었다. ai_backend: 예전 판은 이 맥의 Claude Code 를 먼저 썼다(없으면 API).
LEGACY_DEFAULTS = {"listen_host": "0.0.0.0", "ai_backend": "claude_code"}

# load() 가 정한다.
HOME: Path = DEFAULT_HOME
CONFIG_PATH: Path = HOME / "config.json"


def resource(*parts: str) -> Path:
    """코드와 함께 다니는 파일(web/ 등)의 자리."""
    return ROOT.joinpath(*parts)


def program_dir() -> Path:
    """화면(설정 › 대하여)에 보일 프로그램 자리: 프로젝트 폴더."""
    return ROOT


@dataclass
class Config:
    # 음원 폴더. 비어 있으면 훑지 않는다(설정 화면에서 정한다). 음원은 읽기만 하고 고치거나 옮기지 않는다.
    library_root: str = ""
    # 음원 폴더 안의 구조(app/scanner.py LAYOUTS): genre_artist_album(장르/아티스트/앨범) · artist_album(아티스트/앨범)
    # · tags(폴더 깊이 상관없이 태그로). 바꾸면 음원 폴더 전체를 다시 읽는다.
    library_layout: str = "genre_artist_album"
    # 이 서버가 듣는 주소. 1975번 포트. "127.0.0.1" = 이 맥에서만, "0.0.0.0" = 집 안 다른 기기(아이폰 등)에서도.
    # 새로 설치하면 이 맥에서만 연다. 집 안에 열려면 설정 › 보안에서 접속 비밀번호를 먼저 정한다(app/settings.py).
    listen_host: str = "127.0.0.1"
    listen_port: int = 1975
    # 재생 엔진이 소리를 보낼 출력 장치의 UID(엔진 devices 의 uid). 비어 있으면 재생하지 않고 설정에서 고르라고 알린다.
    output_device: str = ""
    # 고른 장치의 이름(화면에 적는 용도). 장치를 고를 때 엔진이 알려 준 이름을 함께 적어 둔다.
    output_device_name: str = ""
    # 일시정지가 이만큼(초) 이어지면 재생 엔진이 장치를 놓는다(serve --release-after-pause). 0 이면 놓지 않는다.
    engine_release_after: int = 30
    # 옵시디언 볼트. vault_root 가 비면 옵시디언 연동을 끈다. 아래 세 폴더는 볼트 안의 상대 경로다(비면 그 기능만 끈다).
    vault_root: str = ""
    vault_name: str = ""
    listening_log_dir: str = ""
    cd_notes_dir: str = ""
    people_notes_dir: str = ""       # 사람 노트(0.5.12, 약력 자리의 «내 노트 · 책에서»). 그 안의 아티스트·작곡가·책 속 인물 폴더만 읽는다
    books_dir: str = ""              # 독서 요약 노트(0.5.14, «추천»의 «책이 권한 음반»). 비우면 끈다. 이름·번호·쪽수만 읽는다
    user_name: str = ""
    # 화면에서 이 서버(이 컴퓨터)를 부르는 이름. 비우면 컴퓨터 이름(호스트 이름)을 쓴다.
    server_name: str = ""
    # MusicBrainz 가 요청하는 연락처(이메일이나 주소). MusicBrainz 에 보내는 프로그램 이름 뒤에만 붙인다. 비우면 붙이지 않는다.
    contact: str = ""
    # 밖의 서비스 켜고 끄기(설정 › 서비스). 끄면 그 서비스에는 아무것도 보내지 않는다. 받아 둔 것은 그대로 보여 준다.
    use_musicbrainz: bool = True
    use_lyrics: bool = True
    use_wikipedia: bool = True
    use_discogs: bool = True
    use_ecm: bool = True             # 0.5.17: ECM 음반의 공식 정보(app/ecm.py). 켜 두면 보관함의 ECM 음반을 뒤에서 미리 받는다
    use_ai: bool = True
    use_prefill: bool = True         # 0.5.20: 내 음반의 곡 정보·약력·앨범 글을 뒤에서 미리 받아 둔다(app/prefill.py). 위에서 켠 서비스만
    # AI 해설·번역을 보낼 곳(app/story.py AI_BACKENDS). "" = 아직 고르지 않음(새로 설치한 기본 — AI 해설을 하지 않는다).
    # claude_api(Anthropic API 키) · claude_code(이 맥의 Claude Code) · openai_api(OpenAI API 키) · codex(이 맥의 Codex CLI)
    # · gemini_api(Google AI Studio API 키). 예전 이름 "api" 는 claude_api 로 읽는다.
    ai_backend: str = ""
    # 모델 이름. 비어 있으면: claude_api 는 story.MODEL, codex 는 Codex 기본 모델, openai_api·gemini_api 는 «모델 이름 없음»
    # (모델 이름은 자주 바뀌어 기본값을 박지 않는다).
    claude_model: str = ""
    openai_model: str = ""
    gemini_model: str = ""
    codex_model: str = ""
    # Apple Music 직결(3단계, app/amdirect.py). use_apple_music: 이 맥의 Music 앱을 75 에서 조종한다(설정 › 서비스).
    use_apple_music: bool = True
    # 곡이 바뀌어 레이트가 달라지면 출력 장치의 레이트·물리 형식을 곡에 맞춘다.
    am_match_rate: bool = True
    # 레이트를 바꾸는 동안 Music 을 잠깐 세웠다가, 곡이 막 시작했으면(15초 안) 처음부터 다시 튼다.
    am_restart_on_rate: bool = True
    # 곡이 막 바뀐 뒤 지금보다 낮은 44.1·48kHz 가 읽히면 이 초 동안 그대로일 때만 맞춘다(앱이 처음 약 1초 보관함 값을 알린다). 0 이면 바로.
    am_rate_settle: int = 4
    # «기본 출력을 이 장치로 바꾸기»로 바꾼 macOS 기본 출력을, Apple Music 을 끝내면(내장 음원으로 돌아가면) 원래 장치로 되돌린다.
    am_restore_default: bool = True
    # 추천(0.5.14, app/recommend.py): 대기열이나 Music 앱에서 75 가 튼 곡이 저절로 끝나면 추천 곡을 이어 튼다. 처음에는 꺼 둔다.
    recommend_autoplay: bool = False
    # 음량 맞추기(0.5.15, app/loudness.py): 큰 음반을 −18 LUFS 까지 낮춰 튼다(올리지 않는다). 켜면 낮춘 곡은 비트 퍼펙트가 아니다. 처음에는 꺼 둔다.
    loudness_match: bool = False
    # 곡 이야기 화면 배경의 스펙트럼(app/spectrum.py). 서버가 음원 파일을 ffmpeg 로 한 번 읽어 계산한다. 소리와는 상관없다.
    show_spectrum: bool = True
    # 백업(app/backup.py). backup_dir 이 비면 <설정 폴더>/backups. 자동 백업은 처음에는 꺼 둔다.
    backup_dir: str = ""
    backup_auto: bool = False
    backup_every_days: int = 7
    backup_keep: int = 8
    # 접속 비밀번호(app/access.py)를 정했을 때, 이 컴퓨터 자신(127.0.0.1·::1)에서 온 요청은 묻지 않는다.
    access_local_free: bool = True
    # Discogs 개인 토큰(선택). 비밀값: config.json 이 아니라 키체인에 둔다. 화면·기록에 내보내지 않는다.
    discogs_token: str = field(default="", repr=False)
    # AI API 키(선택, 비밀값 — 키체인). 비어 있으면 환경변수(ANTHROPIC_API_KEY·OPENAI_API_KEY·GEMINI_API_KEY)를 본다.
    anthropic_api_key: str = field(default="", repr=False)
    openai_api_key: str = field(default="", repr=False)
    gemini_api_key: str = field(default="", repr=False)
    # 접속 비밀번호의 해시(비밀번호 그 자체는 어디에도 두지 않는다). 비면 비밀번호 없음 — 누구나 연다.
    access_password: str = field(default="", repr=False)
    # 로그인 쿠키 서명 열쇠. 비밀번호를 정할 때 만든다.
    session_secret: str = field(default="", repr=False)

    @property
    def data_dir(self) -> Path:
        return HOME / "data"

    @property
    def db_path(self) -> Path:
        return self.data_dir / "library.db"

    @property
    def cache_dir(self) -> Path:
        return self.data_dir / "cache"


def host_name() -> str:
    """이 컴퓨터 이름(호스트 이름). macOS 의 «.local» 꼬리는 뗀다."""
    name = socket.gethostname() or ""
    return name[:-6] if name.lower().endswith(".local") else name


def server_display_name(cfg: Config) -> str:
    """화면에서 이 서버를 부르는 이름: 설정 › 일반의 «이 서버 이름», 비었으면 컴퓨터 이름."""
    return (cfg.server_name or "").strip() or host_name() or "이 컴퓨터"


def env(name: str, default: str = "") -> str:
    """75 의 환경변수(M1975_…). 시험과 실행 스크립트(tools/run.sh)가 쓴다."""
    return os.environ.get(f"M1975_{name}", default).strip()


# 지금 상태. saved = config.json 에 적힌 값(비밀값 빼고), running = 이 서버가 지금 쓰는 값
# (켤 때 읽은 값 + 설정 화면에서 바로 적용한 값). 둘이 다르면 «다시 켜야 적용».
# problem = 켤 때 설정 파일에서 생긴 일(사람이 읽을 문장), 없으면 None.
_S: dict = {"store": None, "file": None, "note": "", "degraded": False, "saved": {}, "running": {}, "keep": {},
            "marker": "", "problem": None}


def _home_dir() -> Path:
    e = env("HOME")
    return Path(e).expanduser() if e else DEFAULT_HOME


# ---------------------------------------------------------------- 비밀값

def _put_secret(store, file, key: str, value: str) -> str:
    """비밀값 하나를 보관소에 둔다. 둔 곳("keychain"·"file", 못 두면 "")을 돌려준다. 값은 기록하지 않는다."""
    if store.kind == "keychain":
        try:
            store.set(key, value)
            return "keychain"
        except SecretError as e:
            log.warning("%s 를 키체인에 넣지 못해 파일(secrets.json)에 둡니다: %s", key, e)
    try:
        file.set(key, value)
        return "file"
    except SecretError as e:
        log.error("%s 를 보관하지 못해 config.json 에 그대로 둡니다: %s", key, e)
        return ""


def _load_secrets(home: Path, raw: dict) -> dict[str, str]:
    """비밀값을 읽는다. config.json 에 남은 값은 보관소로 옮긴다.
    값을 고르는 차례: config.json > secrets.json(키체인을 못 쓸 때 쓴 값) > 키체인."""
    store, note = secret_store.choose(home)
    file = secret_store.FileStore(home / "secrets.json")
    degraded = False
    kc: dict = {}
    if store.kind == "keychain":
        try:
            kc = {k: store.get(k) for k in SECRET_KEYS}
        except SecretError as e:
            degraded = raw.get("secrets_in") == "keychain"
            log.warning("키체인을 쓸 수 없어 이번에는 파일(secrets.json)을 씁니다: %s", e)
            store, note = file, "키체인을 열지 못했습니다"
    try:
        fv = {k: file.get(k) for k in SECRET_KEYS}
    except SecretError as e:
        log.error("%s", e)
        fv = {}
    cv = {k: raw[k].strip() for k in SECRET_KEYS if isinstance(raw.get(k), str) and raw[k].strip()}
    keep: dict[str, str] = {}
    values: dict[str, str] = {}
    for k in SECRET_KEYS:
        v = cv.get(k) or fv.get(k) or kc.get(k) or ""
        values[k] = v
        if not v or not (cv.get(k) or (store.kind == "keychain" and fv.get(k))):
            continue                           # 옮길 것이 없다
        where = _put_secret(store, file, k, v)
        if where == "file" and store.kind == "keychain" and secret_store.SAFE.fullmatch(v):
            store, note = file, "키체인에 쓰지 못했습니다"
        if not where:
            if cv.get(k):
                keep[k] = v
            continue
        if where == "keychain" and fv.get(k):
            try:
                file.delete(k)
            except SecretError:
                pass
        log.info("%s 를 %s 에서 %s(으)로 옮겼습니다", k, "config.json" if cv.get(k) else "secrets.json",
                 secret_store.LABEL[where])
    _S.update(store=store, file=file, note=note, degraded=degraded, keep=keep,
              marker="keychain" if (store.kind == "keychain" or degraded) else "file")
    return values


def set_secret(cfg: Config, key: str, value: str) -> None:
    """설정 화면에서 비밀값을 바꾼다(빈 값이면 지운다). 실패하면 SecretError — 메시지에 값은 없다."""
    store, file = _S["store"], _S["file"]
    if value:
        store.set(key, value)
    else:
        store.delete(key)
    if store.kind == "keychain":
        try:
            file.delete(key)               # 키체인을 못 쓸 때 남긴 옛 값이 다음에 켤 때 되살아나지 않게
        except SecretError:
            pass
    if key in _S["keep"]:
        _S["keep"].pop(key)
        _write_config(_S["saved"])
    setattr(cfg, key, value)


def secret_label() -> str:
    return secret_store.LABEL.get(getattr(_S["store"], "kind", ""), "")


def secret_note() -> str:
    """파일을 쓰는 까닭(키체인을 쓰면 빈칸)."""
    if _S["degraded"]:
        return "키체인을 열지 못해 이번에는 파일을 씁니다. 키체인이 열리면 다음에 켤 때 키체인으로 돌아갑니다"
    return _S["note"]


# ---------------------------------------------------------------- 읽기·쓰기

def _file_values(cfg: Config) -> dict:
    return {k: v for k, v in asdict(cfg).items() if k not in SECRET_KEYS}


def _write_config(values: dict) -> None:
    """config.json 을 통째로 다시 쓴다. 반쯤 쓴 파일이 남지 않게 임시 파일을 쓰고 바꿔 놓는다.
    다 쓰면 같은 값의 사본(config.last-good.json)도 남긴다 — config.json 이 깨졌을 때 이것으로 켠다."""
    data = dict(values) | _S["keep"] | {"secrets_in": _S["marker"]}
    tmp = CONFIG_PATH.with_name(CONFIG_PATH.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, CONFIG_PATH)
    _write_last_good(values)


def _write_last_good(values: dict) -> None:
    """마지막으로 잘 읽힌(저장한) 설정의 사본. 비밀값은 빼고 비밀값 자리 표시는 남긴다. 못 써도 서버 일은 계속한다."""
    data = {k: v for k, v in values.items() if k not in SECRET_KEYS} | {"secrets_in": _S["marker"]}
    path = CONFIG_PATH.with_name(LAST_GOOD_NAME)
    tmp = path.with_name(path.name + ".tmp")
    try:
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, path)
    except OSError as e:
        log.warning("설정 사본(%s)을 남기지 못했습니다: %s", LAST_GOOD_NAME, e)


def problem() -> str | None:
    """켤 때 설정 파일에 문제가 있었으면 사람이 읽을 한국어 문장(/api/system 의 config_problem, 화면 배너). 없으면 None."""
    return _S["problem"]


def _read_obj(path: Path) -> dict:
    """JSON 객체 파일 하나를 읽는다. 없거나 못 읽으면 OSError, JSON 이 아니거나 객체가 아니면 ValueError."""
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"설정 꼴(JSON 객체)이 아닙니다({type(data).__name__})")
    return data


def _why(e: Exception) -> str:
    """읽기 실패의 까닭(화면·기록용). JSON 오류면 몇째 줄인지까지."""
    if isinstance(e, json.JSONDecodeError):
        return f"JSON 문법 오류, {e.lineno}번째 줄 {e.colno}번째 글자"
    if isinstance(e, UnicodeDecodeError):
        return "UTF-8 글자가 아닌 것이 섞여 있습니다"
    if isinstance(e, OSError):
        return f"파일을 열지 못했습니다({type(e).__name__})"
    return str(e) or type(e).__name__


def _keep_broken(path: Path, stamp: str) -> Path | None:
    """깨진 설정 파일을 옆에 config.broken-<날짜시각>.json 으로 복사해 둔다(덮어쓰지 않는다). 둔 자리, 못 두면 None."""
    dst = path.with_name(f"config.broken-{stamp}.json")
    n = 1
    while dst.exists():
        n += 1
        dst = path.with_name(f"config.broken-{stamp}-{n}.json")
    try:
        shutil.copy2(path, dst)
        return dst
    except OSError as e:
        log.error("깨진 config.json 을 옆에 남기지 못했습니다: %s", e)
        return None


def _read_config() -> tuple[dict, list[str]]:
    """config.json 을 읽어 (값, 화면에 알릴 문장들)을 돌려준다. 파일이 없으면 ({}, [])(처음 켬).
    깨졌으면 옆에 보관하고 마지막으로 잘 읽힌 사본으로, 사본도 못 쓰면 기본값으로 켠다."""
    if not CONFIG_PATH.exists():
        return {}, []
    try:
        return _read_obj(CONFIG_PATH), []
    except (OSError, ValueError) as e:
        why = _why(e)
    kept = _keep_broken(CONFIG_PATH, dt.datetime.now().strftime("%Y%m%d-%H%M%S"))
    where = f"깨진 파일은 {kept.name} 으로 남겨 두었습니다" if kept else "깨진 파일을 옆에 남기지 못했습니다(기록 참조)"
    log.error("config.json 을 읽지 못했습니다(%s). %s", why, where)
    last = CONFIG_PATH.with_name(LAST_GOOD_NAME)
    try:
        raw = _read_obj(last)
        when = dt.datetime.fromtimestamp(last.stat().st_mtime).strftime("%Y-%m-%d %H:%M")
        log.warning("마지막으로 잘 읽힌 설정(%s, %s)으로 켭니다", last.name, when)
        return raw, [f"설정 파일(config.json)을 읽지 못해({why}) 마지막으로 잘 읽힌 설정({when})으로 켰습니다. {where}."]
    except FileNotFoundError:
        why_last = "사본이 없습니다"
    except (OSError, ValueError) as e:
        why_last = f"사본도 읽지 못했습니다({_why(e)})"
    log.warning("설정 사본으로도 켤 수 없어(%s) 기본값으로 켭니다", why_last)
    raw = {}
    # 비밀값 자리 표시만은 깨진 글에서 건져 둔다(키체인을 못 여는 날의 판단에 쓴다).
    try:
        m = re.search(r'"secrets_in"\s*:\s*"(keychain|file)"', CONFIG_PATH.read_bytes().decode("utf-8", "replace"))
        if m:
            raw["secrets_in"] = m.group(1)
    except OSError:
        pass
    return raw, [f"설정 파일(config.json)을 읽지 못해({why}) 기본값으로 켰습니다({why_last}). {where}. "
                 "설정 화면에서 다시 정해 주세요."]


def _check_values(known: dict) -> tuple[dict, list[str]]:
    """값의 꼴이 기본값과 다른 항목(예: listen_port 에 글자)과 범위 밖 포트는 빼고 그 이름들을 돌려준다.
    빠진 항목은 기본값으로 켠다 — 나머지 설정은 그대로 쓴다."""
    base = Config()
    good, bad = {}, []
    for k, v in known.items():
        d = getattr(base, k)
        if isinstance(d, bool):
            ok = isinstance(v, bool)
        elif isinstance(d, int):
            lo, hi = _RANGES.get(k, (None, None))
            ok = (isinstance(v, int) and not isinstance(v, bool)
                  and (lo is None or lo <= v <= hi))
        elif isinstance(d, str):
            ok = isinstance(v, str) and (k not in _CHOICES or v in _CHOICES[k])
        else:
            ok = True
        if ok:
            good[k] = v
        else:
            bad.append(k)
    return good, bad


def saved() -> dict:
    return copy.deepcopy(_S["saved"])


def running() -> dict:
    return copy.deepcopy(_S["running"])


def save(changes: dict) -> None:
    """설정 화면에서 바꾼 값을 config.json 에 쓴다(비밀값 빼고). 실패하면 OSError."""
    new = dict(_S["saved"]) | copy.deepcopy(changes)
    _write_config(new)
    _S["saved"] = new


def mark_running(key: str, value) -> None:
    """바로 적용한 값: 이 서버가 이제 이 값을 쓴다."""
    _S["running"][key] = copy.deepcopy(value)


def load() -> Config:
    global HOME, CONFIG_PATH
    HOME = _home_dir()
    CONFIG_PATH = HOME / "config.json"
    HOME.mkdir(parents=True, exist_ok=True)
    # 백업에서 되돌리기는 돌고 있는 서버 밑에서 파일을 바꾸지 않고, 다음에 켤 때 여기서 바꿔 놓는다.
    # 데이터베이스·config.json 을 누가 열기 전이어야 한다(main 은 config.load() 다음에 db.init() 을 부른다).
    from .backup import apply_pending
    apply_pending(HOME)
    existed = CONFIG_PATH.exists()
    raw, problems = _read_config()
    names = {f.name for f in fields(Config)}
    known = {k: v for k, v in raw.items() if k in names and k not in SECRET_KEYS}
    # 이미 쓰던 설치(읽힌 설정이 있다): 적혀 있지 않은 항목은 예전 기본값으로(동작이 바뀌지 않게).
    # 파일도 사본도 못 읽어 아무 값이 없으면 새 설치와 같이 본다(집 안에 비밀번호 없이 열리지 않게).
    if existed and known:
        for k, v in LEGACY_DEFAULTS.items():
            known.setdefault(k, v)
    for k, alias in _ALIASES.items():
        if isinstance(known.get(k), str) and known[k] in alias:
            known[k] = alias[known[k]]
    known, bad = _check_values(known)
    if bad:
        kept = _keep_broken(CONFIG_PATH, dt.datetime.now().strftime("%Y%m%d-%H%M%S")) if not problems else None
        log.error("config.json 의 값이 맞지 않아 그 항목만 기본값으로 켭니다: %s%s", ", ".join(bad),
                  f" (원래 파일은 {kept.name})" if kept else "")
        problems.append(f"설정 파일(config.json)의 {', '.join(bad)} 값이 맞지 않아 그 항목만 기본값으로 켰습니다."
                        + (f" 원래 파일은 {kept.name} 으로 남겨 두었습니다." if kept else ""))
    cfg = Config(**known)
    for k, v in _load_secrets(HOME, raw).items():
        setattr(cfg, k, v)
    _S["saved"] = _file_values(cfg)
    _S["running"] = copy.deepcopy(_S["saved"])
    # 새 항목이 생겼거나 파일이 없으면 다시 써 둔다. 비밀값은 빼고 쓴다. 못 써도 서버는 켠다.
    try:
        _write_config(_S["saved"])
    except OSError as e:
        log.error("config.json 을 다시 쓰지 못했습니다: %s", e)
        problems.append(f"설정 파일(config.json)을 다시 쓰지 못했습니다({type(e).__name__}). 설정을 저장하지 못할 수 있습니다.")
    _S["problem"] = " ".join(problems) or None
    # 시험할 때만: 환경변수로 덮어쓴다(파일에는 남기지 않는다).
    for key, cast in (("listen_port", int), ("listening_log_dir", str)):
        v = env(key.upper())
        if v:
            setattr(cfg, key, cast(v))
    cfg.data_dir.mkdir(parents=True, exist_ok=True)
    cfg.cache_dir.mkdir(parents=True, exist_ok=True)
    log.info("설정 자리: %s · 비밀값 보관: %s", HOME, secret_label())
    return cfg
