"""화면 파일·JSON 줄여 보내기(0.5.20, app/gzipmw.py). ASGI 를 그대로 부른다 — 포트·네트워크를 쓰지 않는다. 진짜 서버로는 test_smoke 가 본다."""
import asyncio
import gzip
import json
import unittest

import _util
from fastapi import FastAPI
from fastapi.responses import FileResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles

from app import access, gzipmw

BIG = {"albums": [{"id": i, "title": f"Album {i}", "artist": "Mira Solvang"} for i in range(400)]}


class Web(StaticFiles):          # main.WebFiles 와 같은 꼴
    def file_response(self, *a, **kw):
        r = super().file_response(*a, **kw)
        r.headers["Cache-Control"] = "no-cache"
        return r


def ask(app, path, headers=None, method="GET"):
    """→ (상태, 헤더 사전, 본문, 메시지 수)."""
    sent = []
    raw = [(k.lower().encode(), v.encode()) for k, v in {"host": "x", **(headers or {})}.items()]
    scope = {"type": "http", "asgi": {"version": "3.0", "spec_version": "2.3"}, "http_version": "1.1", "method": method, "path": path,
             "raw_path": path.encode(), "root_path": "", "scheme": "http", "query_string": b"", "headers": raw,
             "client": ("10.0.0.9", 1), "server": ("x", 80)}

    async def go():
        first = [True]

        async def receive():
            if first:
                first.clear()
                return {"type": "http.request", "body": b"", "more_body": False}
            await asyncio.sleep(3600)

        async def send(m):
            sent.append(m)
        await app(scope, receive, send)
    asyncio.run(go())
    start = next(m for m in sent if m["type"] == "http.response.start")
    head = {k.decode().lower(): v.decode() for k, v in start["headers"]}
    return start["status"], head, b"".join(m.get("body", b"") for m in sent if m["type"] == "http.response.body"), len(sent)


GZ = {"Accept-Encoding": "gzip, deflate"}


class Gzip(unittest.TestCase):
    def setUp(self):
        self.tmp = _util.tmpdir(self)
        web = self.tmp / "web"
        web.mkdir()
        (web / "app.js").write_text("const a = '가나다';\n" * 6000, encoding="utf-8")
        (web / "index.html").write_text("<p>짧다</p>", encoding="utf-8")
        (web / "pic.png").write_bytes(b"\x89PNG" + bytes(20000))
        self.js = web / "app.js"
        self.spec = self.tmp / "1.spec"
        self.spec.write_bytes(b"SPEC" + bytes(50000))
        app = FastAPI()
        app.get("/api/albums")(lambda: BIG)
        app.get("/api/now")(lambda: {"active": False})
        app.post("/api/play")(lambda: BIG)
        app.get("/api/cover")(lambda: Response(bytes(20000), media_type="image/jpeg", headers={"ETag": '"c1"'}))
        app.get("/api/fail")(lambda: Response(json.dumps(BIG), status_code=404, media_type="application/json"))
        app.get("/api/packed")(lambda: Response(gzip.compress(bytes(90000)) + bytes(9000), media_type="application/json",
                                                headers={"Content-Encoding": "gzip"}))
        app.get("/api/spectrum/1")(lambda: FileResponse(self.spec, media_type="application/octet-stream"))      # main.spectrum_get 과 같은 꼴
        app.get("/api/art/album/1")(lambda: FileResponse(web / "pic.png", media_type="image/jpeg"))              # main._art_response 와 같은 꼴
        app.get("/song.flac")(lambda: FileResponse(self.spec, media_type="audio/flac"))
        app.get("/flow")(lambda: StreamingResponse((b"x" * 5000 for _ in range(4)), media_type="application/json"))
        app.get("/radio")(lambda: StreamingResponse((b"x" * 5000 for _ in range(4)), media_type="audio/aac"))
        app.mount("/", Web(directory=web, html=True))
        self.bare, self.app = app, gzipmw.GzipText(app)

    def same(self, path, headers=None, method="GET"):
        """줄이기가 켜져 있어도 앞뒤가 같은가: 줄이지 않는 답은 미들웨어가 없을 때와 헤더·본문·토막 수가 똑같아야 한다."""
        got = ask(self.app, path, {**GZ, **(headers or {})}, method)
        self.assertEqual(got, ask(self.bare, path, {**GZ, **(headers or {})}, method), path)
        self.assertNotIn("vary", got[1], path)
        return got

    def test_json(self):
        code, h, body, _ = ask(self.app, "/api/albums", GZ)
        self.assertEqual((code, h["content-encoding"], h["vary"], int(h["content-length"])), (200, "gzip", "Accept-Encoding", len(body)))
        self.assertEqual(json.loads(gzip.decompress(body)), BIG)
        plain = ask(self.app, "/api/albums")
        self.assertLess(len(body) * 4, len(plain[2]))
        self.assertEqual((json.loads(plain[2]), plain[1].get("content-encoding")), (BIG, None), "gzip 을 못 받으면 그대로")

    def test_static_file_and_304(self):
        code, h, body, _ = ask(self.app, "/app.js", GZ)
        self.assertEqual((code, h["content-encoding"], h["cache-control"]), (200, "gzip", "no-cache"))
        self.assertEqual(gzip.decompress(body), self.js.read_bytes())
        self.assertTrue(h["etag"].startswith('W/"'), h["etag"])
        for tag in (h["etag"], h["etag"][2:]):                    # 브라우저가 준 그대로 다시 묻는다(예전 판에서 받아 둔 강한 ETag 도)
            again = ask(self.app, "/app.js", {**GZ, "If-None-Match": tag})
            self.assertEqual((again[0], again[2], again[1]["cache-control"]), (304, b"", "no-cache"))
            self.assertNotIn("content-encoding", again[1])
        self.assertEqual(ask(self.app, "/app.js", {**GZ, "If-Modified-Since": h["last-modified"]})[0], 304)
        self.js.write_text("const b = 1;\n" * 6000, encoding="utf-8")
        new = ask(self.app, "/app.js", {**GZ, "If-None-Match": h["etag"]})
        self.assertEqual((new[0], gzip.decompress(new[2])), (200, self.js.read_bytes()), "파일이 바뀌면 옛것을 내지 않는다")

    def test_kept_once_per_file(self):
        mw = gzipmw.GzipText(None)
        run = lambda *a: asyncio.run(mw._pack(*a))
        a = run("/app.js", '"1"', b"a" * 9000)
        self.assertIs(run("/app.js", '"1"', b"a" * 9000), a)
        run("/app.js", '"2"', b"b" * 9000)
        self.assertEqual(list(mw._kept), [("/app.js", '"2"')])
        for i in range(40):
            run(f"/f{i}.css", '"1"', b"c" * 5000)
        self.assertLessEqual(len(mw._kept), gzipmw.KEEP)

    def test_left_alone(self):
        for path, headers, method in (
                ("/api/now", None, "GET"), ("/", None, "GET"),                            # 작다
                ("/api/cover", None, "GET"), ("/pic.png", None, "GET"),                   # 그림
                ("/api/art/album/1", None, "GET"), ("/api/spectrum/1", None, "GET"), ("/api/spectrum/1", None, "HEAD"),
                ("/api/spectrum/1", {"Range": "bytes=100-299"}, "GET"), ("/song.flac", None, "GET"),
                ("/app.js", {"Range": "bytes=0-99"}, "GET"),                              # 화면 파일도 Range 면 그대로
                ("/flow", None, "GET"), ("/radio", None, "GET"),                          # 길이를 모르는 흐름: 토막 그대로
                ("/api/fail", None, "GET"), ("/api/packed", None, "GET"), ("/api/play", None, "POST")):
            with self.subTest(path=path, headers=headers, method=method):
                self.same(path, headers, method)
        code, h, body, _ = ask(self.app, "/api/spectrum/1", {**GZ, "Range": "bytes=100-299"})
        self.assertEqual((code, h["content-range"], len(body)), (206, f"bytes 100-299/{50004}", 200))

    def test_accept_header(self):
        for h, ok in (("gzip", True), ("br, gzip;q=0.5", True), ("*", True), ("gzip;q=0", False), ("identity", False), ("", False), ("gzip;q=x", False)):
            self.assertEqual(gzipmw.takes_gzip(h), ok, h)

    def test_inside_access_control(self):
        """main 과 같은 차례: 줄이기를 먼저 붙이면 안쪽이다. 막힌 요청은 줄이기까지 오지 않는다."""
        app = FastAPI()
        app.add_middleware(gzipmw.GzipText)
        app.add_middleware(access.AccessMiddleware, state=lambda: ("비밀", "열쇠", True))
        app.get("/api/albums")(lambda: BIG)
        self.assertEqual([m.cls for m in app.user_middleware], [access.AccessMiddleware, gzipmw.GzipText])
        code, h, body, _ = ask(app, "/api/albums", GZ)
        self.assertEqual(code, 401)
        self.assertNotIn(b"Album", body)
        text = (_util.ROOT / "app" / "main.py").read_text(encoding="utf-8")
        self.assertLess(text.index("add_middleware(gzipmw.GzipText)"), text.index("add_middleware(access.AccessMiddleware"))


if __name__ == "__main__":
    unittest.main()
