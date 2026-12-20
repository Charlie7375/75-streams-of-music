"""접속 비밀번호 (설정 3단계, 2026-12-13).

지금까지는 같은 와이파이의 누구나 화면을 열고 재생·설정을 바꿀 수 있었다. 비밀번호를 정하면 모든 요청이
서명한 로그인 쿠키를 가져와야 한다. 정하지 않으면(처음 설치, 지금까지 쓰던 설치) 아무것도 바뀌지 않는다:
로그인 화면도 쿠키도 없고, 응답 머리도 예전과 같다(미들웨어가 요청을 그대로 넘긴다).

- 막기는 ASGI 미들웨어 하나(AccessMiddleware)에서 한다. 길(route)마다 따로 막으면 새 길을 만들 때 빠뜨린다.
- 비밀번호는 그대로 두지 않는다. 정할 때마다 새로 만든 소금으로 scrypt 해시를 만들어 비밀값 보관소(키체인)에 둔다.
  해시는 «scrypt.n.r.p.소금.해시»(base64url) 꼴이라 secret_store.SAFE 글자만 쓴다.
- 쿠키 = «v1.만든때.서명». 서명은 서버 열쇠(session_secret)로 HMAC-SHA256. 열쇠를 새로 만들면
  («모든 기기 로그아웃», 비밀번호를 바꾸거나 지움) 그전 쿠키는 모두 쓸 수 없게 된다.
- 로그인 없이 열어 두는 길(EXEMPT_*):
  /login     로그인 화면과 비밀번호 보내기.
  /manifest.webmanifest · /icon.svg · /icon-180.png · /icon-512.png · /icon-1024.png
             «홈 화면에 추가»할 때 브라우저가 쿠키 없이 가져가는 앱 이름·아이콘(비밀이 없는 그림·글).
- 이 컴퓨터 자신(127.0.0.1·::1)에서 온 요청은 access_local_free 가 켜져 있으면 묻지 않는다.
  같은 컴퓨터의 브라우저를 위한 것이다. 이 판단은 접속한 상대의 주소(scope["client"])로만 한다.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import ipaddress
import json
import secrets
import threading
import time
import urllib.parse
from html import escape
from typing import Callable

COOKIE = "m75_session"
MAX_AGE = 400 * 86400          # 브라우저가 받아 주는 가장 긴 쿠키 수명(400일)
LOGIN_HEADER = "x-75-login"    # 401 에 붙인다. 화면(app.js)이 이것을 보고 로그인 화면으로 간다
PW_MIN, PW_MAX = 4, 128

EXEMPT_EXACT = frozenset({"/login", "/manifest.webmanifest", "/icon.svg", "/icon-180.png", "/icon-512.png", "/icon-1024.png"})

# scrypt: 메모리 16MB·한 번에 수십 ms. 집 안 서버에서 로그인할 때만 돈다.
_N, _R, _P = 2 ** 14, 8, 1


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


# ---------------------------------------------------------------- 비밀번호

def check_password_text(pw) -> str | None:
    """새 비밀번호로 쓸 수 있는지. 못 쓰면 까닭(값은 넣지 않는다)."""
    if not isinstance(pw, str):
        return "글자로 넣어 주세요"
    if len(pw) < PW_MIN:
        return f"{PW_MIN}자 이상 넣어 주세요"
    if len(pw) > PW_MAX:
        return f"{PW_MAX}자까지 넣을 수 있습니다"
    if any(ord(c) < 32 or ord(c) == 127 for c in pw):
        return "줄바꿈 같은 특수 문자는 넣을 수 없습니다"
    return None


def hash_password(pw: str) -> str:
    """소금 친 해시. 소금은 정할 때마다 새로 만든다. scrypt 가 없는 파이썬이면 PBKDF2."""
    salt = secrets.token_bytes(16)
    if hasattr(hashlib, "scrypt"):
        h = hashlib.scrypt(pw.encode("utf-8"), salt=salt, n=_N, r=_R, p=_P, dklen=32, maxmem=64 * 1024 * 1024)
        return f"scrypt.{_N}.{_R}.{_P}.{_b64(salt)}.{_b64(h)}"
    it = 600_000
    h = hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8"), salt, it, dklen=32)
    return f"pbkdf2.{it}.{_b64(salt)}.{_b64(h)}"


def verify_password(pw, stored: str) -> bool:
    if not isinstance(pw, str) or not pw or not stored:
        return False
    try:
        parts = stored.split(".")
        if parts[0] == "scrypt" and len(parts) == 6:
            n, r, p = int(parts[1]), int(parts[2]), int(parts[3])
            salt, want = _unb64(parts[4]), _unb64(parts[5])
            got = hashlib.scrypt(pw.encode("utf-8"), salt=salt, n=n, r=r, p=p, dklen=len(want),
                                 maxmem=max(64 * 1024 * 1024, 256 * r * n))
        elif parts[0] == "pbkdf2" and len(parts) == 4:
            salt, want = _unb64(parts[2]), _unb64(parts[3])
            got = hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8"), salt, int(parts[1]), dklen=len(want))
        else:
            return False
    except (ValueError, TypeError, OverflowError, MemoryError):
        return False
    return hmac.compare_digest(got, want)


def new_secret() -> str:
    return secrets.token_urlsafe(32)


# ---------------------------------------------------------------- 쿠키

def _sign(secret: str, msg: str) -> str:
    return _b64(hmac.new(secret.encode("utf-8"), msg.encode("utf-8"), hashlib.sha256).digest())


def make_cookie(secret: str, now: float | None = None) -> str:
    issued = int(now if now is not None else time.time())
    return f"v1.{issued}.{_sign(secret, f'v1.{issued}')}"


def check_cookie(value: str | None, secret: str, now: float | None = None) -> bool:
    if not value or not secret:
        return False
    try:
        ver, issued_s, sig = value.split(".")
        issued = int(issued_s)
    except ValueError:
        return False
    now = now if now is not None else time.time()
    if ver != "v1" or issued > now + 86400 or now - issued > MAX_AGE:
        return False
    return hmac.compare_digest(sig, _sign(secret, f"v1.{issued}"))


def set_cookie_header(value: str) -> str:
    # Secure 는 붙이지 않는다: 이 서버는 집 안에서 http 로만 연다(HTTPS 는 이번 단계 밖)
    return f"{COOKIE}={value}; Max-Age={MAX_AGE}; Path=/; HttpOnly; SameSite=Lax"


def clear_cookie_header() -> str:
    return f"{COOKIE}=; Max-Age=0; Path=/; HttpOnly; SameSite=Lax"


def cookie_from(header: str | None) -> str | None:
    """Cookie 머리에서 우리 쿠키 값만 꺼낸다."""
    for part in (header or "").split(";"):
        k, _, v = part.strip().partition("=")
        if k == COOKIE:
            return v.strip().strip('"')
    return None


# ---------------------------------------------------------------- 누가 보냈나

def is_local_client(host: str | None) -> bool:
    """접속한 상대가 이 컴퓨터 자신(loopback)인가. 이름은 풀지 않는다 — uvicorn 이 주는 것은 늘 IP 다."""
    if not host:
        return False
    try:
        ip = ipaddress.ip_address(host.split("%", 1)[0])
    except ValueError:
        return False
    if ip.version == 6 and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_loopback


def exempt(path: str) -> bool:
    return path in EXEMPT_EXACT


# ---------------------------------------------------------------- 틀린 비밀번호 늦추기

class Limiter:
    """주소마다 틀린 횟수를 센다(메모리에만). FREE 번까지는 바로 다시 해 볼 수 있고,
    그 뒤로는 틀릴 때마다 기다리는 시간이 두 배로 는다(2·4·8…초, 많아야 MAX_WAIT 초). 맞히면 지운다.
    한 시간 동안 틀리지 않으면 잊는다. 서버를 다시 켜도 잊는다(집 안 서버라 이 정도로 둔다)."""
    FREE = 5
    MAX_WAIT = 300
    FORGET = 3600
    KEEP = 2000

    def __init__(self) -> None:
        self._d: dict[str, tuple[int, float, float]] = {}    # 주소 → (틀린 수, 기다릴 때까지, 마지막으로 틀린 때)
        self._lock = threading.Lock()

    def wait(self, who: str, now: float | None = None) -> int:
        """지금 해 볼 수 있으면 0, 아니면 기다릴 초."""
        now = now if now is not None else time.time()
        with self._lock:
            n, until, last = self._d.get(who, (0, 0.0, 0.0))
            if n and now - last > self.FORGET:
                self._d.pop(who, None)
                return 0
            return max(0, int(until - now + 0.999))

    def fail(self, who: str, now: float | None = None) -> int:
        now = now if now is not None else time.time()
        with self._lock:
            n, until, last = self._d.get(who, (0, 0.0, 0.0))
            if n and now - last > self.FORGET:
                n = 0
            n += 1
            until = now + min(self.MAX_WAIT, 2 ** (n - self.FREE)) if n >= self.FREE else 0.0
            self._d[who] = (n, until, now)
            if len(self._d) > self.KEEP:                 # 주소를 바꿔 가며 보내도 메모리가 늘지 않게
                for k in sorted(self._d, key=lambda k: self._d[k][2])[: len(self._d) - self.KEEP]:
                    self._d.pop(k, None)
            return max(0, int(until - now + 0.999))

    def ok(self, who: str) -> None:
        with self._lock:
            self._d.pop(who, None)


LIMITER = Limiter()


# ---------------------------------------------------------------- 막기

ALLOW, LOGIN_API, LOGIN_PAGE, LOGIN_OTHER = "allow", "api", "page", "other"


def decide(path: str, method: str, client: str | None, cookie: str | None, accept: str,
           pw_hash: str, secret: str, local_free: bool) -> str:
    """요청 하나를 들일지. 미들웨어와 시험이 함께 쓴다."""
    if not pw_hash:                      # 비밀번호가 없으면 예전 그대로
        return ALLOW
    if exempt(path):
        return ALLOW
    if local_free and is_local_client(client):
        return ALLOW
    if check_cookie(cookie, secret):
        return ALLOW
    if path.startswith("/api/"):
        return LOGIN_API
    if method in ("GET", "HEAD") and (path in ("/", "/index.html") or "text/html" in (accept or "")):
        return LOGIN_PAGE
    return LOGIN_OTHER


# 남의 웹 페이지가 브라우저를 시켜 보내는 «바꾸는 요청»(재생·정지·다시 읽기 등)을 막는다(2026-12-14).
# 비밀번호가 없어도, «이 컴퓨터는 묻지 않기»여도 건다. 브라우저는 다른 곳에서 보내는 POST 에 Origin 을 붙이고
# Sec-Fetch-Site 를 cross-site·same-site 로 적는다. 브라우저가 아닌 프로그램(curl·맥 앱)은 둘 다 안 보내므로 그대로 된다.
_SAFE_METHODS = ("GET", "HEAD", "OPTIONS")


def foreign_write(path: str, method: str, headers: dict[str, str]) -> bool:
    if method.upper() in _SAFE_METHODS:
        return False
    site = (headers.get("sec-fetch-site") or "").strip().lower()
    if site and site not in ("same-origin", "none"):
        return True
    origin = headers.get("origin")
    if origin is not None:
        host = (headers.get("host") or "").strip().lower()
        try:
            netloc = urllib.parse.urlsplit(origin.strip()).netloc.lower()
        except ValueError:
            netloc = ""
        if not host or netloc != host:
            return True
    return False


class AccessMiddleware:
    """모든 요청(화면 파일·/api/…·앞으로 생길 길)을 여기서 한 번에 거른다. state() → (비밀번호 해시, 서명 열쇠, 이 컴퓨터는 묻지 않기)."""

    def __init__(self, app, state: Callable[[], tuple[str, str, bool]]):
        self.app = app
        self.state = state

    async def __call__(self, scope, receive, send):
        if scope["type"] not in ("http", "websocket"):
            return await self.app(scope, receive, send)
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers") or []}
        if scope["type"] == "http" and foreign_write(scope.get("path", ""), scope.get("method", "GET"), headers):
            body = json.dumps({"detail": "다른 곳에서 온 요청이라 받지 않습니다"}, ensure_ascii=False).encode("utf-8")
            await send({"type": "http.response.start", "status": 403,
                        "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode()),
                                    (b"cache-control", b"no-store")]})
            await send({"type": "http.response.body", "body": body})
            return
        pw_hash, secret, local_free = self.state()
        if not pw_hash:
            return await self.app(scope, receive, send)
        client = (scope.get("client") or ("", 0))[0]
        verdict = decide(scope.get("path", ""), scope.get("method", "GET"), client, cookie_from(headers.get("cookie")),
                         headers.get("accept", ""), pw_hash, secret, local_free)
        if verdict == ALLOW:
            return await self.app(scope, receive, send)
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 4401})
            return
        if verdict == LOGIN_PAGE:
            status, ctype, body, extra = 303, "text/plain; charset=utf-8", b"", [(b"location", b"/login")]
        elif verdict == LOGIN_API:
            status, ctype, extra = 401, "application/json", []
            body = json.dumps({"detail": "로그인이 필요합니다", "login": True}, ensure_ascii=False).encode("utf-8")
        else:
            status, ctype, body, extra = 401, "text/plain; charset=utf-8", "로그인이 필요합니다".encode("utf-8"), []
        await send({"type": "http.response.start", "status": status,
                    "headers": [(b"content-type", ctype.encode()), (b"content-length", str(len(body)).encode()),
                                (b"cache-control", b"no-store"), (LOGIN_HEADER.encode(), b"1"), *extra]})
        await send({"type": "http.response.body", "body": body})


# ---------------------------------------------------------------- 로그인 화면

def safe_next(v: str | None) -> str:
    """로그인한 뒤 돌아갈 곳. 이 서버 안의 화면(«/» 나 «/#/…»)만 받는다 — 남의 사이트로 보내지 않는다."""
    v = (v or "").strip()
    if v == "/" or (v.startswith("/#/") and len(v) < 400 and not any(ord(c) < 33 or c in "\\\"'<>" for c in v)):
        return v
    return "/"


def parse_form(body: bytes) -> dict[str, str]:
    """application/x-www-form-urlencoded 몸통(새 패키지 없이)."""
    try:
        q = urllib.parse.parse_qs(body.decode("utf-8"), keep_blank_values=True, max_num_fields=10)
    except (UnicodeDecodeError, ValueError):
        return {}
    return {k: v[0] for k, v in q.items() if v}


def login_page(error: str = "", local_hint: bool = False) -> str:
    """혼자 서는 로그인 화면(바깥 파일은 /icon.svg 하나). 휴대폰에서도 쓰기 좋게 칸을 크게 둔다."""
    err = f'<p class="err" role="alert">{escape(error)}</p>' if error else ""
    hint = ("비밀번호를 잊었으면 서버 컴퓨터에서 직접 열어(주소 127.0.0.1) 설정 › 보안에서 바꿉니다."
            if local_hint else "비밀번호를 잊었으면 서버를 설치한 사람에게 물어봐 주세요(설명서 «접속 비밀번호를 잊었을 때»).")
    return f"""<!DOCTYPE html>
<html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="theme-color" content="#161616"><meta name="robots" content="noindex">
<title>75 streams of music — 로그인</title>
<link rel="icon" href="/icon.svg" type="image/svg+xml"><link rel="apple-touch-icon" href="/icon-180.png">
<style>
:root {{ color-scheme: dark; }}
* {{ box-sizing: border-box; }}
html, body {{ margin: 0; background: #161616; color: #f4f4f4; }}
body {{ min-height: 100vh; min-height: 100dvh; display: flex; align-items: center; justify-content: center; padding: 24px;
  font-family: -apple-system, BlinkMacSystemFont, "Apple SD Gothic Neo", "Pretendard", "Noto Sans KR", "Helvetica Neue", sans-serif;
  -webkit-font-smoothing: antialiased; }}
main {{ width: 100%; max-width: 360px; }}
.logo {{ display: flex; align-items: center; gap: 12px; margin: 0 0 28px; }}
.num {{ font-family: "Iowan Old Style", "New York", "Palatino", "Georgia", serif; font-size: 46px; line-height: 1; letter-spacing: .5px; }}
.word {{ font-size: 14px; line-height: 1.2; color: #a3a3a3; letter-spacing: 3px; }}
p {{ color: #a3a3a3; font-size: 14px; line-height: 1.6; margin: 0 0 18px; }}
label {{ display: block; font-size: 13px; font-weight: 600; margin-bottom: 6px; }}
input {{ width: 100%; font: inherit; font-size: 16px; color: #f4f4f4; background: #1d1d1d; border: 1px solid #2f2f2f;
  border-radius: 4px; padding: 11px 12px; outline: 0; }}
input:focus {{ border-color: #7376e3; }}
button {{ margin-top: 16px; width: 100%; height: 44px; border: 0; border-radius: 22px; background: #7376e3; color: #fff;
  font: inherit; font-size: 15px; font-weight: 600; cursor: pointer; }}
button:hover {{ background: #8a8df0; }}
.err {{ color: #e05a5a; font-size: 13px; margin: 12px 0 0; }}
.foot {{ font-size: 12px; color: #6f6f6f; margin-top: 26px; }}
</style></head>
<body><main>
<div class="logo"><span class="num">75</span><span class="word">streams<br>of music</span></div>
<p>이 음악 서버는 접속 비밀번호로 잠겨 있습니다. 비밀번호를 넣으면 이 기기는 다음부터 묻지 않습니다.</p>
<form method="post" action="/login">
<label for="pw">접속 비밀번호</label>
<input id="pw" name="password" type="password" autocomplete="current-password" autocapitalize="off" spellcheck="false" autofocus required>
<input type="hidden" name="next" id="next" value="/">
<button type="submit">들어가기</button>
{err}
</form>
<p class="foot">{escape(hint)}</p>
</main>
<script>document.getElementById("next").value = "/" + (location.hash || "");</script>
</body></html>
"""
