"""비밀값 보관: macOS 로그인 키체인, 안 되면 secrets.json(권한 0600).

비밀값은 config.json 에 두지 않는다. 키체인 항목 이름(서비스)은 «75 streams of music», 계정은 아래 이름이다.
- discogs_token: Discogs 개인 토큰.
- anthropic_api_key · openai_api_key · gemini_api_key: AI 해설에 쓰는 API 키(설정 › 서비스, 고른 AI 연결 하나만 쓴다).
- access_password: 접속 비밀번호 그 자체가 아니라 되돌릴 수 없게 바꾼 값(소금 친 해시, app/access.py)만 둔다.
  해시는 «scrypt.n.r.p.소금.해시» 꼴(base64url)이라 아래 SAFE 글자만 쓴다.
- session_secret: 로그인 쿠키에 서명하는 서버 열쇠. «모든 기기 로그아웃»은 이 값을 새로 만든다.
키체인은 /usr/bin/security 로만 다룬다(새 패키지 없이).
- 쓰기: `security -i` 에 명령을 표준입력으로 보낸다. 명령줄에 값을 올리면 `ps` 로 남이 볼 수 있다.
- 읽기: `find-generic-password -w` 는 값을 표준출력으로만 준다.
값·명령 출력은 어디에도 기록하지 않는다. 오류 메시지에도 넣지 않는다.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

SERVICE = "75 streams of music"
SECURITY = "/usr/bin/security"
KEYS = ("discogs_token", "access_password", "session_secret", "anthropic_api_key", "openai_api_key", "gemini_api_key")
LABEL = {"keychain": "키체인", "file": "파일"}
# `security -i` 줄에 따옴표로 감싸 넣어도 뜻이 바뀌지 않는 글자만 받는다.
# 따옴표·역슬래시·공백·줄바꿈은 security 가 따로 풀어 읽어서 값이 바뀔 수 있다(12-13 확인).
SAFE = re.compile(r"[A-Za-z0-9._~+/=-]{1,256}")


class SecretError(Exception):
    """보관소를 읽거나 쓰지 못했다. 메시지에 비밀값을 넣지 않는다."""


class FileStore:
    """키체인을 못 쓸 때: 설정 폴더의 secrets.json. 파일 주인(이 맥 사용자)만 읽고 쓴다(0600)."""
    kind = "file"

    def __init__(self, path: Path):
        self.path = path

    def _read(self) -> dict[str, str]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as e:
            raise SecretError(f"secrets.json 을 읽지 못했습니다({type(e).__name__})") from None
        if not isinstance(data, dict):
            return {}
        return {k: v for k, v in data.items() if isinstance(v, str) and v}

    def get(self, key: str) -> str | None:
        return self._read().get(key)

    def set(self, key: str, value: str) -> None:
        d = self._read()
        d[key] = value
        self._write(d)

    def delete(self, key: str) -> None:
        d = self._read()
        if key in d:
            d.pop(key)
            self._write(d)

    def _write(self, d: dict[str, str]) -> None:
        if not d:
            try:
                self.path.unlink()
            except FileNotFoundError:
                pass
            except OSError as e:
                raise SecretError(f"secrets.json 을 지우지 못했습니다({type(e).__name__})") from None
            return
        tmp = self.path.with_name(self.path.name + ".tmp")
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            # 처음부터 0600 으로 만든다(만든 뒤 권한을 바꾸면 그 사이에 남이 읽을 수 있다)
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                os.fchmod(fh.fileno(), 0o600)
                json.dump(d, fh, ensure_ascii=False, indent=2)
                fh.write("\n")
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp, self.path)
            os.chmod(self.path, 0o600)
        except OSError as e:
            raise SecretError(f"secrets.json 에 쓰지 못했습니다({type(e).__name__})") from None


class KeychainStore:
    """macOS 로그인 키체인. 항목 이름(서비스)은 «75 streams of music», 계정은 설정 이름이다."""
    kind = "keychain"

    def _run(self, args: list[str], stdin: str | None = None, timeout: float = 10) -> subprocess.CompletedProcess:
        try:
            return subprocess.run([SECURITY, *args], input=stdin, capture_output=True, text=True, timeout=timeout)
        except (OSError, subprocess.SubprocessError) as e:
            # 잠긴 키체인이 잠금 해제 창을 띄우고 기다리면 여기서 시간이 다 된다
            raise SecretError(f"키체인을 열지 못했습니다({type(e).__name__})") from None

    def get(self, key: str) -> str | None:
        r = self._run(["find-generic-password", "-s", SERVICE, "-a", key, "-w"])
        if r.returncode == 0:
            return r.stdout.rstrip("\n") or None
        if r.returncode == 44:          # 항목 없음(errSecItemNotFound)
            return None
        raise SecretError(f"키체인을 열지 못했습니다(security 종료 코드 {r.returncode})")

    def set(self, key: str, value: str) -> None:
        if key not in KEYS:
            raise SecretError("모르는 비밀값 이름입니다")
        if not SAFE.fullmatch(value):
            raise SecretError("키체인에 넣을 수 없는 글자가 있습니다")
        line = f'add-generic-password -U -s "{SERVICE}" -a "{key}" -w "{value}"\n'
        r = self._run(["-i"], stdin=line, timeout=15)
        # security -i 는 명령이 실패해도 0 으로 끝나고 «… returned -숫자» 만 적는다. 출력 내용은 남기지 않는다.
        m = re.search(r"returned (-?\d+)", (r.stdout or "") + (r.stderr or ""))
        if r.returncode != 0 or m:
            raise SecretError(f"키체인에 쓰지 못했습니다(코드 {m.group(1) if m else r.returncode})")
        if self.get(key) != value:      # 쓴 값을 다시 읽어 맞춰 본다
            raise SecretError("키체인에 쓴 값을 다시 읽지 못했습니다")

    def delete(self, key: str) -> None:
        r = self._run(["delete-generic-password", "-s", SERVICE, "-a", key])
        if r.returncode not in (0, 44):
            raise SecretError(f"키체인에서 지우지 못했습니다(security 종료 코드 {r.returncode})")


def choose(home: Path) -> tuple[KeychainStore | FileStore, str]:
    """쓸 보관소와, 파일을 고른 까닭(키체인이면 빈칸). 키체인이 정말 열리는지는 처음 읽을 때 안다.
    M1975_SECRET_STORE=file 이면 늘 파일을 쓴다(시험할 때 진짜 키체인을 건드리지 않게)."""
    file = FileStore(home / "secrets.json")
    if os.environ.get("M1975_SECRET_STORE", "").strip().lower() == "file":
        return file, "M1975_SECRET_STORE=file"
    if sys.platform != "darwin" or not os.access(SECURITY, os.X_OK):
        return file, "이 컴퓨터에는 macOS 키체인이 없습니다"
    return KeychainStore(), ""
