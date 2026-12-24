"""화면 파일과 JSON 을 줄여(gzip) 보낸다(0.5.20). app.js 는 390KB 쯤이고, 앨범 목록·들은 기록도 수십~수백 KB 다.

starlette 의 GZipMiddleware 를 쓰지 않는 까닭: 그것은 «뺄 것»을 적는 방식이라 모르는 종류(octet-stream·x-flac 같은 표기의 음원 등)와
길이를 모르는 흐름도 줄이고, ETag 를 그대로 두고, 같은 app.js 를 요청마다 다시 줄인다. 여기서는 «줄일 것»만 적는다.

줄이는 때(모두 맞을 때만. 하나라도 아니면 받은 그대로 넘긴다 — 붙잡아 두지도 않는다):
- GET 이고 200 이다. Range 요청이 아니다. 브라우저가 gzip 을 받는다고 했다.
- 종류가 js·css·html·json·svg 다(TYPES). 표지·사진(image/jpeg·png)과 스펙트럼(application/octet-stream)은 여기 없어 그대로 나간다.
  음원은 재생 엔진이 파일을 바로 읽는다 — 화면으로 음원을 내보내는 길은 없다.
- 길이가 적혀 있고(Content-Length) MIN 이상 MAX 이하다. 길이를 모르는 응답은 흐르는 것이라 손대지 않는다.
ETag 는 약한 것(W/"…")으로 바꾼다: 줄인 것과 안 줄인 것은 바이트가 다르다. 브라우저가 그 ETag 로 다시 물으면(If-None-Match)
StaticFiles 가 W/ 를 떼고 견주므로 예전처럼 304 다. Cache-Control 은 그대로 둔다.
ETag 가 있는 것(화면 파일)은 줄인 것을 기억한다(KEEP 개) — 파일이 바뀌면 ETag 가 바뀌어 새로 줄인다.
"""
from __future__ import annotations

import gzip
import threading

from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers, MutableHeaders

TYPES = {"text/javascript", "application/javascript", "text/css", "text/html", "application/json", "image/svg+xml"}
MIN = 4096                 # 이보다 작으면 줄이는 품이 아깝다(지금 곡 상태처럼 자주 묻는 작은 답이 여기 든다)
MAX = 32 * 1024 * 1024
THREAD = 64 * 1024         # 이만큼 크면 다른 스레드에서 줄인다(서버의 고리를 붙잡지 않게)
LEVEL, LEVEL_KEPT = 5, 9   # JSON 은 빨리, 기억해 두는 화면 파일은 작게
KEEP = 16


def takes_gzip(header: str) -> bool:
    """Accept-Encoding 이 gzip 을 받는가(«gzip;q=0» 은 아니다)."""
    for part in header.lower().split(","):
        name, _, q = part.strip().partition(";")
        if name.strip() in ("gzip", "*"):
            q = q.strip()
            try:
                return not q.startswith("q=") or float(q[2:]) > 0
            except ValueError:
                return False
    return False


class GzipText:
    def __init__(self, app):
        self.app = app
        self._kept: dict[tuple[str, str], bytes] = {}
        self._lock = threading.Lock()

    async def __call__(self, scope, receive, send):
        if (scope["type"] != "http" or scope["method"] != "GET"
                or "range" in (h := Headers(scope=scope))):
            await self.app(scope, receive, send)
            return
        wants = takes_gzip(h.get("accept-encoding", ""))
        start, body = None, []           # start 가 있으면 줄이려고 붙잡아 둔 응답이다

        async def out(message):
            nonlocal start
            if message["type"] == "http.response.start":
                r = Headers(raw=message.get("headers") or [])
                if not _fits(message["status"], r):
                    await send(message)
                    return
                message = {**message, "headers": list(message["headers"])}
                MutableHeaders(raw=message["headers"]).add_vary_header("Accept-Encoding")
                if not wants:
                    await send(message)
                    return
                start = message
                return
            if start is None:
                await send(message)
                return
            if message["type"] != "http.response.body":      # 파일을 통째로 넘기는 꼴(pathsend) 등: 그대로
                first, start = start, None
                await send(first)
                await send(message)
                return
            body.append(message.get("body", b""))
            if message.get("more_body"):
                return
            first, start = start, None
            raw = b"".join(body)
            r = MutableHeaders(raw=first["headers"])
            tag = r.get("etag", "")
            data = await self._pack(scope["path"], tag, raw)
            r["content-encoding"] = "gzip"
            r["content-length"] = str(len(data))
            if tag and not tag.startswith("W/"):
                r["etag"] = "W/" + tag
            await send(first)
            await send({"type": "http.response.body", "body": data, "more_body": False})

        await self.app(scope, receive, out)

    async def _pack(self, path: str, tag: str, raw: bytes) -> bytes:
        if not tag:
            return await self._zip(raw, LEVEL)
        key = (path, tag)
        data = self._kept.get(key)
        if data is None:
            data = await self._zip(raw, LEVEL_KEPT)
            with self._lock:
                for k in [k for k in self._kept if k[0] == path] + list(self._kept)[:max(0, len(self._kept) - KEEP + 1)]:
                    self._kept.pop(k, None)              # 같은 파일의 옛것과, 넘치면 오래된 것
                self._kept[key] = data
        return data

    @staticmethod
    async def _zip(raw: bytes, level: int) -> bytes:
        if len(raw) < THREAD:
            return gzip.compress(raw, level, mtime=0)
        return await run_in_threadpool(gzip.compress, raw, level, mtime=0)


def _fits(status: int, r: Headers) -> bool:
    if status != 200 or "content-encoding" in r or "content-range" in r:
        return False
    if r.get("content-type", "").partition(";")[0].strip().lower() not in TYPES:
        return False
    n = r.get("content-length", "")
    return n.isdigit() and MIN <= int(n) <= MAX
