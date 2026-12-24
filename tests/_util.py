"""시험 묶음의 공용 도구(2026-12-16).

    .venv/bin/python -m unittest discover -s tests -v

지키는 것: 진짜 설정(~/Library/Application Support/75 streams of music)·키체인·네트워크·진짜 오디오 장치를 쓰지 않는다.
- 이 모듈을 불러오면 M1975_SECRET_STORE=file 이 된다(키체인 대신 임시 폴더의 secrets.json).
- 설정을 읽는 시험은 M1975_HOME 을 임시 폴더로 바꾼 뒤에만 config.load() 를 부른다(use_home).
- 밖으로 나가는 요청은 block_network() 가 막는다(urllib.request.urlopen 을 바꿔 둔다).
- 재생 엔진은 언제나 가짜 장치(deskengine serve --fake)와 DESKENGINE_READONLY=1 로만 띄운다(소리를 내지 않는다).
- Apple Music 은 언제나 가짜 Music 앱·가짜 CoreAudio(M1975_AM_FAKE=1). 진짜 coreaudio 쓰기는 M1975_COREAUDIO_READONLY=1 로 막는다.
- 서버는 포트 19751 만 쓴다.
- ecmrecords.com 에는 아무것도 묻지 않는다(M1975_NO_ECM=1, app/ecm.py _http). 시험이 M1975_ 를 지우고 띄우는 파이썬에는 env 에 이 값을 꼭
  다시 넣는다 — use_ecm 의 기본값이 켜짐이라 빠뜨리면 켠 지 2분 뒤 진짜 사이트에 묻는다(tests/test_ecm.py Guard 가 살핀다).
- 내 음반 미리 받기의 뒤 스레드도 띄우지 않는다(M1975_NO_PREFILL=1, app/prefill.py start). 위와 같이 띄우는 파이썬의 env 에도 넣는다
  (tests/test_prefill.py Guard 가 살핀다).
"""
from __future__ import annotations

import contextlib
import logging
import os
import sys
import tempfile
import wave
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ["M1975_SECRET_STORE"] = "file"
# 시험 밖에서 넣어 둔 덮어쓰기 값이 시험 설정을 흔들지 않게 지운다. 엔진은 늘 가짜 장치·읽기 전용.
for _k in ("M1975_LISTEN_PORT", "M1975_PUBLIC_HOST", "M1975_LISTENING_LOG_DIR", "M1975_SUPERVISED", "M1975_SUPERVISOR_PID"):
    os.environ.pop(_k, None)
os.environ["M1975_ENGINE_FAKE"] = "1"
os.environ["DESKENGINE_READONLY"] = "1"
# Apple Music 직결(0.2.0): 서버는 가짜 Music 앱·가짜 CoreAudio(app/amfake.py)로만 띄운다 — 진짜 Music 앱에 osascript 를 보내지
# 않고 진짜 장치를 읽거나 바꾸지 않는다. 진짜 app/coreaudio.py 의 쓰기 함수는 이 값 때문에 늘 거절한다(시험에서 실수로 불러도).
os.environ["M1975_AM_FAKE"] = "1"
os.environ["M1975_COREAUDIO_READONLY"] = "1"
os.environ["M1975_NO_ECM"] = "1"           # 0.5.17: ECM 공식 사이트에 묻지 않는다(app/ecm.py _http)
os.environ["M1975_NO_PREFILL"] = "1"       # 0.5.20: 내 음반 미리 받기(app/prefill.py)의 뒤 스레드를 띄우지 않는다

# 서버 기록(«1975», «1975.story» …)은 시험 출력에 섞지 않는다. 보고 싶으면 M75_TEST_LOG=1.
if not os.environ.get("M75_TEST_LOG"):
    logging.getLogger("1975").addHandler(logging.NullHandler())
    logging.getLogger("1975").propagate = False

PY = str(ROOT / ".venv" / "bin" / "python") if (ROOT / ".venv" / "bin" / "python").exists() else sys.executable
SERVER_PORT = 19751
ENGINE_BIN = Path(os.environ.get("M1975_ENGINE_BIN") or ROOT / "engine" / ".build" / "release" / "deskengine")


class NetworkBlocked(OSError):
    pass


@contextlib.contextmanager
def block_network():
    """urllib.request.urlopen 을 막는다. 막힌 시도는 돌려주는 목록에 쌓인다(OSError 라 코드에서는 «잠깐 실패»로 처리된다)."""
    tried: list[str] = []

    def deny(req, *a, **kw):
        tried.append(getattr(req, "full_url", str(req)))
        raise NetworkBlocked(f"시험: 밖으로 나가는 요청을 막았습니다({tried[-1]})")

    with mock.patch("urllib.request.urlopen", deny):
        yield tried


@contextlib.contextmanager
def use_home(home: Path):
    """M1975_HOME 을 잠시 바꾼다(config.load() 가 진짜 설정 자리를 보지 않게)."""
    old = os.environ.get("M1975_HOME")
    os.environ["M1975_HOME"] = str(home)
    try:
        yield home
    finally:
        if old is None:
            os.environ.pop("M1975_HOME", None)
        else:
            os.environ["M1975_HOME"] = old


def fresh_db(path: Path) -> None:
    """app.db 를 새 파일로 다시 연다. db 는 스레드마다 연결을 기억하므로(전역) 옛 연결을 닫고 비운다."""
    from app import db
    with db._cons_lock:
        for c in list(db._cons.values()):
            try:
                c.close()
            except Exception:
                pass
        db._cons.clear()
    db.init(path)


def make_wav(path: Path, seconds: float = 0.2, rate: int = 8000, fill: int = 0) -> Path:
    """mutagen 이 읽는 작은 WAV(16비트, 기본 모노). fill 을 바꾸면 내용이 달라진다(크기는 같다). 소리는 거의 없다(값 0·fill)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(bytes([fill & 0xFF, 0]) * int(seconds * rate))
    return path


def tmpdir(test) -> Path:
    """시험이 끝나면 지워지는 임시 폴더."""
    d = tempfile.TemporaryDirectory(prefix="m75test-")
    test.addCleanup(d.cleanup)
    return Path(d.name)
