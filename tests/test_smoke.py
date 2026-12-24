"""서버 연기 시험(75, 2026-12-16): 임시 설정 자리의 서버(포트 19751)를 진짜 재생 엔진의 가짜 장치로 띄워 본다.

엔진은 engine/.build/release/deskengine 을 `serve --fake`(가짜 Px8 S2 USB) + DESKENGINE_READONLY=1 로만 띄운다 —
진짜 오디오 장치는 열지도 바꾸지도 않는다. 시험 음원은 무음 WAV(0 값)를 임시 폴더에 만든다.
진짜 설정·키체인·밖의 서비스는 쓰지 않는다(M1975_HOME=임시 폴더, M1975_SECRET_STORE=file, 서비스 모두 끔).
띄운 서버·엔진은 시험이 끝나면 pid 로 끈다. 포트에 이미 누가 있거나 엔진이 빌드돼 있지 않으면 건너뛴다.
"""
import gzip
import json
import os
import signal
import socket
import sqlite3
import subprocess
import tempfile
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
import wave
from pathlib import Path

import _util

BASE = f"http://127.0.0.1:{_util.SERVER_PORT}"
_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def listening(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.3)
        return s.connect_ex(("127.0.0.1", port)) == 0


def call(method: str, path: str, body=None, headers: dict | None = None, timeout: float = 10):
    data = json.dumps(body).encode() if isinstance(body, (dict, list)) else body
    h = {"Content-Type": "application/json"} if isinstance(body, (dict, list)) else {}
    req = urllib.request.Request(BASE + path, data=data, method=method, headers=h | (headers or {}))
    try:
        with _OPENER.open(req, timeout=timeout) as r:
            raw = r.read()
            return r.status, json.loads(raw) if raw else None
    except urllib.error.HTTPError as e:
        with e:
            raw = e.read()
        try:
            return e.code, json.loads(raw)
        except ValueError:
            return e.code, raw.decode("utf-8", "replace")


def silent_wav(path: Path, seconds: float, rate: int, bits: int, channels: int = 2) -> Path:
    """무음(값 0) PCM WAV. 엔진이 받는 형식이고, 혹시 어디로 나가도 소리가 없다."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(bits // 8)
        w.setframerate(rate)
        w.writeframes(b"\x00" * (bits // 8) * channels * int(seconds * rate))
    return path


def server_config(lib: Path) -> dict:
    return {"listen_port": _util.SERVER_PORT, "listen_host": "127.0.0.1", "library_root": str(lib),
            "output_device": "fake-px8", "output_device_name": "가짜 Px8 S2 USB", "use_musicbrainz": False,
            "use_lyrics": False, "use_wikipedia": False, "use_discogs": False, "use_ecm": False, "use_ai": False}


def pid_alive(pid: int | None) -> bool:
    if not pid:
        return False
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


@unittest.skipUnless(_util.ENGINE_BIN.exists(), "재생 엔진이 빌드돼 있지 않습니다(cd engine && swift build -c release)")
class Smoke(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if listening(_util.SERVER_PORT):
            raise unittest.SkipTest(f"포트 {_util.SERVER_PORT} 에 이미 누가 있습니다 — 연기 시험을 건너뜁니다")
        cls._tmp = tempfile.TemporaryDirectory(prefix="m75smoke-")
        cls.root = Path(cls._tmp.name)
        cls.lib = cls.root / "lib"
        album = cls.lib / "Jazz" / "Tester" / "Smoke Album"
        silent_wav(album / "01 A.wav", 5, 44100, 16)
        silent_wav(album / "02 B.wav", 5, 44100, 16)
        silent_wav(album / "03 C.wav", 5, 96000, 24)
        silent_wav(album / "04 D.wav", 14, 88200, 24)
        cls.engine_pids: set[int] = set()

    @classmethod
    def tearDownClass(cls):
        for pid in cls.engine_pids:                 # 이 시험이 띄운 엔진만(서버가 끄지 못했을 때)
            if pid_alive(pid):
                os.kill(pid, signal.SIGTERM)
        cls._tmp.cleanup()

    @staticmethod
    def _stop(proc: subprocess.Popen) -> None:
        if proc.poll() is None:
            proc.terminate()                     # 우리가 띄운 pid 만 끈다
            try:
                proc.wait(15)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(5)

    def start_server(self, home: Path, expect_engine: bool = True) -> subprocess.Popen:
        env = {k: v for k, v in os.environ.items() if not k.startswith("M1975_")}
        env |= {"M1975_HOME": str(home), "M1975_SECRET_STORE": "file", "M1975_FFMPEG": "none",
                "M1975_ENGINE_FAKE": "1", "DESKENGINE_READONLY": "1", "M1975_ENGINE_BIN": str(_util.ENGINE_BIN),
                # Apple Music: 가짜 Music 앱·가짜 CoreAudio(진짜 앱·장치를 건드리지 않는다)
                "M1975_AM_FAKE": "1", "M1975_COREAUDIO_READONLY": "1", "M1975_NO_ECM": "1", "M1975_NO_PREFILL": "1",
                # 이 시험 프로세스가 tools/run.sh 노릇을 한다(«서버 다시 켜기» 시험)
                "M1975_SUPERVISED": "run", "M1975_SUPERVISOR_PID": str(os.getpid())}
        log_path = home / "server.log"
        log = open(log_path, "a")
        proc = subprocess.Popen([_util.PY, "-m", "app.main"], cwd=_util.ROOT, env=env, stdout=log, stderr=subprocess.STDOUT)
        self.log_path = log_path

        def stop():
            self._stop(proc)
            log.close()
        self.addCleanup(stop)
        t = time.monotonic()
        while True:
            if proc.poll() is not None:
                self.fail(f"서버가 꺼졌습니다(끝 코드 {proc.returncode}):\n{self.tail()}")
            if time.monotonic() - t > 40:
                self.fail(f"서버가 40초 안에 뜨지 않았습니다:\n{self.tail()}")
            try:
                code, s = call("GET", "/api/system", timeout=2)
                if code == 200 and (s["connected"] or not expect_engine):
                    if s["engine"].get("pid"):
                        self.engine_pids.add(s["engine"]["pid"])
                    return proc
            except OSError:
                pass
            time.sleep(0.2)

    def tail(self) -> str:
        try:
            return self.log_path.read_text(encoding="utf-8")[-3000:]
        except OSError:
            return ""

    def wait_for(self, cond, what, timeout=20):
        t = time.monotonic()
        while True:
            v = cond()
            if v:
                return v
            if time.monotonic() - t > timeout:
                self.fail(f"{what}: {timeout}초 안에 되지 않았습니다\n{json.dumps(call('GET', '/api/now')[1], ensure_ascii=False)[:1500]}")
            time.sleep(0.2)

    def now(self) -> dict:
        return call("GET", "/api/now")[1]

    def now_at(self, index: int, state: str = "playing"):
        n = self.now()
        return n if n.get("current_index") == index and n.get("state") == state else None

    def kinds(self) -> list[str]:
        return [x["kind"] for x in call("GET", "/api/transitions")[1]["items"]]

    def test_playback_flow(self):
        home = self.root / "home-flow"
        home.mkdir()
        (home / "config.json").write_text(json.dumps(server_config(self.lib), ensure_ascii=False), encoding="utf-8")
        proc = self.start_server(home)

        # 기본: 엔진은 가짜 장치, 소리 처리는 꺼짐, 대기열은 비었다
        code, sysinfo = call("GET", "/api/system")
        self.assertEqual(code, 200)
        self.assertTrue(sysinfo["engine"]["fake"])
        self.assertIsNone(sysinfo["config_problem"])
        code, devs = call("GET", "/api/output/devices")
        self.assertEqual(code, 200)
        self.assertEqual(devs["selected"], "fake-px8")
        self.assertIn("fake-px8", [d["uid"] for d in devs["devices"]])
        n = self.now()
        self.assertEqual((n["state"], n["dsp"]["on"]), ("stopped", False))
        self.assertEqual(call("GET", "/api/queue")[1]["items"], [])
        scan = self.wait_for(lambda: (lambda s: s if not s["running"] and s["finished_at"] else None)(call("GET", "/api/scan")[1]),
                             "음원 폴더 훑기")
        self.assertIsNone(scan["error"])
        self.assertEqual(scan["total"], 4)
        album = next(a for a in call("GET", "/api/albums")[1] if a["title"] == "Smoke Album")

        # 0.5.20: 화면 파일을 줄여 보낸다(다시 물으면 304), 추천은 둘째부터 고르지 않고 낸다, 미리 받기는 시험 서버에서 돌지 않는다
        req = urllib.request.Request(BASE + "/app.js", headers={"Accept-Encoding": "gzip"})
        with _OPENER.open(req, timeout=5) as r:
            self.assertEqual((r.headers["Content-Encoding"], r.headers["Cache-Control"]), ("gzip", "no-cache"))
            self.assertEqual(gzip.decompress(r.read()), (_util.ROOT / "web" / "app.js").read_bytes())
            etag = r.headers["ETag"]
        self.assertEqual(call("GET", "/app.js", headers={"Accept-Encoding": "gzip", "If-None-Match": etag})[0], 304)
        self.assertEqual(call("GET", "/api/recommend")[1]["at"], call("GET", "/api/recommend")[1]["at"])
        code, pf = call("GET", "/api/prefill/status")
        self.assertEqual((code, pf["on"], pf["services"], pf["running"]), (200, True, [], False))

        # 남의 페이지가 보낸 바꾸는 요청은 막힌다(access.foreign_write)
        code, _ = call("POST", "/api/play", {"album_id": album["id"]}, {"Origin": "http://evil.example"})
        self.assertEqual(code, 403)

        # 앨범 재생 → 비트 퍼펙트 한 줄
        code, n = call("POST", "/api/play", {"album_id": album["id"]})
        self.assertEqual(code, 200, n)
        n = self.wait_for(lambda: self.now_at(0), "첫 곡 재생")
        sig = n["signal"]
        self.assertTrue(sig["bit_perfect"], sig)
        self.assertEqual(sig["kind"], "ok")
        self.assertTrue(sig["line"].startswith("비트 퍼펙트 · 44.1k 16bit WAV → "), sig["line"])
        self.assertIn("44.1k 16bit", sig["line"].split("→")[1])
        self.assertEqual((sig["source"]["rate"], sig["source"]["bits"]), (44100, 16))
        self.assertTrue(n["engine"]["fake"])
        self.assertEqual(n["device"]["uid"], "fake-px8")

        # 틈 없는 다음 곡(같은 레이트): 엔진이 미리 받아 둔 곡으로 넘어간다
        self.wait_for(lambda: self.now_at(1), "두 번째 곡으로 넘어감")
        self.assertEqual(self.kinds()[0], "gapless")

        # 재생 중 «서버 다시 켜기»: 서버만 끝나고(끝 코드 3) 엔진은 그대로 돌아, 새 서버가 붙어 이어받는다
        pid0 = call("GET", "/api/system")[1]["engine"]["pid"]
        code, r = call("POST", "/api/restart", {"force": True})
        self.assertEqual((code, r["restarting"]), (200, True), r)
        self.assertEqual(proc.wait(20), 3)
        self.assertTrue(pid_alive(pid0), "서버를 다시 켜는 동안 엔진은 살아 있어야 합니다")
        proc = self.start_server(home)
        n = self.wait_for(lambda: (lambda x: x if x["state"] == "playing" and x["current_index"] in (1, 2) else None)(self.now()),
                          "다시 켠 뒤 이어받음")
        self.assertEqual(call("GET", "/api/system")[1]["engine"]["pid"], pid0, "새 엔진을 띄우지 않고 붙어야 합니다")
        self.assertIn("이어졌습니다", n.get("notice") or "")

        # 레이트가 다른 곡(96k 24bit): 장치 레이트를 바꾸고도 비트 퍼펙트
        n = self.wait_for(lambda: self.now_at(2), "96k 곡으로 넘어감")
        self.wait_for(lambda: (lambda s: s if s.get("bit_perfect") and "96k 24bit" in s.get("line", "") else None)(self.now()["signal"]),
                      "96k 비트 퍼펙트 줄")
        self.assertIn("rate", self.kinds())

        # 장치가 받지 않는 레이트(88.2k): «비트 퍼펙트 아님»과 까닭
        self.wait_for(lambda: self.now_at(3), "88.2k 곡으로 넘어감")
        sig = self.wait_for(lambda: (lambda s: s if s.get("line", "").startswith("비트 퍼펙트 아님") else None)(self.now()["signal"]),
                            "88.2k 줄")
        self.assertFalse(sig["bit_perfect"])
        self.assertIn("88.2k 를 받지 않음", sig["line"])
        self.assertTrue(sig["resampled"])
        self.assertEqual(sig["kind"], "warn")

        # 엔진이 죽으면 다시 띄우고 그 곡 그 자리부터 이어 튼다
        time.sleep(1.5)
        before = self.now()["position"]
        os.kill(pid0, signal.SIGKILL)
        n = self.wait_for(lambda: (lambda x, s: x if x["state"] == "playing" and s["engine"]["pid"] not in (None, pid0) else None)(
            self.now(), call("GET", "/api/system")[1]), "엔진 자동 복구", timeout=25)
        pid1 = call("GET", "/api/system")[1]["engine"]["pid"]
        self.engine_pids.add(pid1)
        self.assertEqual(n["current_index"], 3)
        self.assertGreaterEqual(n["position"], before - 1.0, "그 자리부터 이어 틀어야 합니다")
        self.assertIn("다시 띄웠습니다", n.get("notice") or "")

        # 위치 이동·일시정지·다시 재생
        code, n = call("POST", "/api/seek", {"position": 2})
        self.assertEqual(code, 200, n)
        self.wait_for(lambda: (lambda x: x if 1.5 <= x["position"] < 5 else None)(self.now()), "위치 이동")
        call("POST", "/api/control/toggle")
        self.wait_for(lambda: self.now()["state"] == "paused", "일시정지")
        call("POST", "/api/control/toggle")
        self.wait_for(lambda: self.now()["state"] == "playing", "다시 재생")

        # 이전·다음·고르기, 대기열 손질: 미리 넣어 둔 다음 곡을 빼면 넘어갈 때 바로잡는다
        call("POST", "/api/control/previous")
        self.wait_for(lambda: self.now_at(2) or self.now_at(3), "이전 곡")
        code, n = call("POST", "/api/jump", {"index": 0})
        self.assertEqual(code, 200, n)
        self.wait_for(lambda: self.now_at(0), "첫 곡으로")
        time.sleep(1.0)                          # 엔진이 B 를 미리 받아 둘 틈(곡이 LEAD 보다 짧다)
        code, q = call("POST", "/api/queue/remove", {"index": 1})
        self.assertEqual(code, 200, q)
        self.assertEqual([x["title"] for x in q["items"]], ["01 A", "03 C", "04 D"])    # 태그가 없어 파일 이름이 제목
        n = self.wait_for(lambda: self.now_at(1), "B 를 뺀 뒤 다음 곡")
        self.assertEqual(n["track"]["title"], "03 C", "뺀 곡(B)을 틀면 안 됩니다")
        call("POST", "/api/control/next")
        self.wait_for(lambda: self.now_at(2), "다음 곡")
        call("POST", "/api/control/stop")
        self.wait_for(lambda: self.now()["state"] == "stopped", "멈춤")

        # 보통으로 끄면 엔진도 끈다. 다시 켜면 대기열을 되살린다
        self._stop(proc)
        self.wait_for(lambda: not pid_alive(pid1), "서버를 끌 때 엔진도 끔", timeout=10)
        self.start_server(home)
        q = call("GET", "/api/queue")[1]
        self.assertEqual(([x["title"] for x in q["items"]], q["current_index"]), (["01 A", "03 C", "04 D"], 2))
        n = self.now()
        self.assertEqual(n["state"], "stopped")
        self.assertIn("되살렸습니다", n.get("notice") or "")

    def test_apple_music_flow(self):
        """Apple Music 직결(0.2.0) — 가짜 Music 앱·가짜 CoreAudio(app/amfake.py). 기본 출력이 설정 장치가 아니면 틀지 않는다 →
        «기본 출력 바꾸기» → 틀면 엔진을 멈추고(장치를 놓고) 장치 레이트를 곡에 맞춘다 → 88.2k 곡은 «아님» →
        내장 음원을 틀면 Music 을 세우고 기본 출력을 되돌린다."""
        home = self.root / "home-am"
        home.mkdir()
        (home / "config.json").write_text(json.dumps(server_config(self.lib), ensure_ascii=False), encoding="utf-8")
        self.start_server(home)
        self.assertTrue(call("GET", "/api/system")[1]["apple_music"]["fake"])
        self.wait_for(lambda: (lambda s: s if not s["running"] and s["finished_at"] else None)(call("GET", "/api/scan")[1]), "훑기")
        album = next(a for a in call("GET", "/api/albums")[1] if a["title"] == "Smoke Album")

        # Apple Music 화면·홈 칸·보관함
        code, h = call("GET", "/api/applemusic")
        self.assertEqual(code, 200, h)
        self.assertTrue(h["ready"])
        self.assertEqual([p["name"] for p in h["playlists"]], ["밤에 듣기", "ECM 신보"])
        self.assertIs(h["default"]["ok"], False)
        ov = call("GET", "/api/applemusic/overview")[1]
        self.assertEqual((ov["ready"], ov["ok"], ov["stats"]["playlists"]), (True, True, 2))
        self.assertEqual(call("GET", "/api/applemusic/albums")[1]["total"], 6)
        alb = call("GET", "/api/applemusic/album?name=Kind%20of%20Blue")[1]
        self.assertEqual([t["title"] for t in alb["items"]], ["So What", "Freddie Freeloader", "Blue in Green"])
        self.assertEqual(alb["items"][0]["plays"], 0)
        self.assertEqual(call("GET", "/api/applemusic/search?q=fratres")[1]["total"], 1)
        self.assertEqual(call("GET", "/api/applemusic/playlist?id=A1B2C3D4E5F60718")[1]["total"], 5)

        # 내장 음원을 틀어 둔다
        code, n = call("POST", "/api/play", {"album_id": album["id"]})
        self.assertEqual(code, 200, n)
        self.wait_for(lambda: self.now_at(0), "내장 음원 재생")

        # 기본 출력이 블루투스: Apple Music 을 틀지 않고 안내(엔진은 그대로)
        code, r = call("POST", "/api/applemusic/play", {"playlist": "B1B2C3D4E5F60718"})
        self.assertEqual(code, 409, r)
        self.assertEqual(r["detail"]["text"], "macOS 기본 출력이 «가짜 Px8 S2»(블루투스)입니다. «가짜 Px8 S2 USB»로 바꿔야 비트 퍼펙트로 들을 수 있습니다")
        self.assertIs(r["detail"]["need_default"]["ok"], False)
        self.assertEqual(self.now()["state"], "playing")

        # 남의 페이지는 기본 출력을 바꾸지 못한다. 이 화면에서 누르면 바꾼다
        self.assertEqual(call("POST", "/api/applemusic/default-output", {}, {"Origin": "http://evil.example"})[0], 403)
        # 0.3.1: 재생 엔진이 그 장치를 독점(hog)하고 있다 — 가짜 CoreAudio 도 진짜처럼 그동안은 기본 출력을 바꾸지 않는다.
        # 그래서 «바꾸기»는 먼저 엔진을 멈춰 장치를 놓고(알림) 그다음 바꾼다(2026-12-17 실제 사용의 409)
        dv = self.now()["signal"]["device"]
        self.assertEqual((dv["uid"], dv["hog"]), ("fake-px8", True))
        code, r = call("POST", "/api/applemusic/default-output", {})
        self.assertEqual(code, 200, r)
        self.assertIs(r["default"]["ok"], True)
        self.assertEqual(r["default"]["orig"]["name"], "가짜 Px8 S2")
        self.assertEqual(r["note"], "내장 음원을 멈추고 장치를 놓았습니다")
        self.assertEqual(self.now()["engine"]["state"], "stopped")
        # 0.3.1: 4xx·5xx 로 답한 명령은 까닭 글을 같은 기록 줄에 남긴다
        self.assertRegex(self.log_path.read_text(encoding="utf-8"),
                         r"명령 applemusic/play → 409 \(\d+ms, 127\.0\.0\.1\) — macOS 기본 출력이 «가짜 Px8 S2»\(블루투스\)입니다\. "
                         r"«가짜 Px8 S2 USB»로 바꿔야 비트 퍼펙트로 들을 수 있습니다\n")
        # 검증 오류(422)는 칸과 까닭만 — 보낸 값(input)은 비밀값일 수 있어 기록에 남기지 않는다
        code, r = call("POST", "/api/applemusic/play", ["secret-value-XYZ-0001"])
        self.assertEqual(code, 422, r)
        line = [x for x in self.log_path.read_text(encoding="utf-8").splitlines() if "명령 applemusic/play → 422" in x][-1]
        self.assertNotIn("XYZ-0001", line)
        self.assertRegex(line, r"→ 422 \(\d+ms, 127\.0\.0\.1\) — \S")

        # 다시 틀면: 엔진을 멈춰 장치를 놓고 Music 이 튼다
        code, n = call("POST", "/api/applemusic/play", {"playlist": "B1B2C3D4E5F60718"})
        self.assertEqual(code, 200, n)
        self.assertEqual((n["source"], n["state"], n["engine"]["state"]), ("applemusic", "playing", "stopped"))
        self.assertEqual(n["track"]["title"], "Part I")
        self.assertEqual(n["am"]["playlist"]["name"], "ECM 신보")

        # 레이트 맞추기(뒤 스레드, 1초마다): 장치가 96k 24bit 가 되고 검사 칸 ①②③ ✓
        def at(rate):
            c = call("GET", "/api/applemusic/checks")[1]
            return c if c["checks"]["device"]["rate"] == rate else None
        c = self.wait_for(lambda: at(96000), "96k 로 맞춤", timeout=10)
        items = {i["id"]: i for i in c["checks"]["items"]}
        self.assertEqual([items[k]["ok"] for k in ("default", "rate", "bits", "volume", "eq", "lossless")], [True] * 6)
        self.assertIsNone(items["prefs"]["ok"])
        self.assertIn("96k", c["rate"]["last"])
        n = self.now()
        self.assertEqual(n["signal"]["line"], "비트 퍼펙트 조건 충족(공유 모드) · 확인 못 한 항목 2개")
        self.assertEqual(n["signal"]["kind"], "ok")
        self.assertIsNone(n["signal"]["bit_perfect"], "Music 앱은 장치를 혼자 쓰지 못합니다 — 참이라고 하지 않습니다")
        self.assertEqual(n["track"]["format"], "96k 24bit ALAC")

        # 재생 막대의 단추는 Music 앱으로
        self.assertEqual(call("POST", "/api/control/toggle")[1]["state"], "paused")
        self.assertEqual(call("POST", "/api/control/toggle")[1]["state"], "playing")
        self.assertEqual(call("POST", "/api/control/next")[1]["track"]["title"], "Part IIa")
        with _OPENER.open(BASE + n["am"]["cover"], timeout=10) as r:          # 지금 곡 표지(PNG)
            self.assertEqual((r.status, r.read(8)), (200, b"\x89PNG\r\n\x1a\n"))

        # 88.2k 곡(장치가 받지 않음): 곡 레이트 이상에서 가장 낮은 96k(24비트)로 두고 «비트 퍼펙트 아님»(0.4.0 — 그전에는 44.1k)
        code, n = call("POST", "/api/applemusic/play", {"playlist": "A1B2C3D4E5F60718", "track": "7007"})
        self.assertEqual(code, 200, n)
        # 앞 곡이 96k 라 장치는 그대로다. 곡 첫머리 1초쯤은 보관함 값(44.1k)으로 읽혀 «맞추는 중»이 먼저 보일 수 있다
        want = "비트 퍼펙트 아님 · 장치가 88.2k 를 받지 않음 → macOS 가 96k 로 바꿔 보냄"
        sig = self.wait_for(lambda: (lambda s: s if s["line"] == want else None)(self.now()["signal"]), "88.2k 곡 «→ 96k» 줄", timeout=10)
        c = self.wait_for(lambda: at(96000), "88.2k 곡에 96k 로 둠", timeout=10)
        self.assertEqual(c["checks"]["device"]["bits"], 24, c["checks"]["device"])
        self.assertEqual(sig["kind"], "warn")

        # 앨범 이어 듣기(«75 이어 듣기»)
        code, n = call("POST", "/api/applemusic/play", {"album": "Kind of Blue", "aa": "Miles Davis", "track": "7002"})
        self.assertEqual(code, 200, n)
        self.assertEqual((n["track"]["title"], n["am"]["playlist"]["name"]), ("Freddie Freeloader", "75 이어 듣기"))
        self.assertEqual(n["album_queue"]["want"], 2)

        # 0.3.1: Music 이 시스템 기록에 남긴 실제 형식(가짜 Music 의 구독 곡은 실제와 같은 모양의 두 줄을 남긴다) — 소스·한 줄·⑩·레이트가 그 값으로
        code, n = call("POST", "/api/applemusic/play", {"album": "Subscribed", "aa": "구독 곡", "track": "7013"})
        self.assertEqual(code, 200, n)
        sig = self.wait_for(lambda: (lambda g: g if (g.get("source") or {}).get("log") and g["device"]["nominal_rate"] == 48000
                                     and g["device"]["bits"] == 24 else None)(self.now()["signal"]), "기록의 형식으로 48k 24bit", timeout=10)
        self.assertEqual((sig["source"]["label"], sig["source"]["log"]["text"]), ("48k 24bit ALAC", "무손실 24bit/48k ALAC"))
        self.assertTrue(sig["line"].startswith("비트 퍼펙트 조건 충족(공유 모드) · 무손실 24bit/48k ALAC"), sig["line"])
        c = call("GET", "/api/applemusic/checks")[1]
        self.assertIs(next(i for i in c["checks"]["items"] if i["id"] == "lossless")["ok"], True)
        self.assertIn(" · Music 기록 무손실 24bit/48k ALAC(", c["rate"]["history"][0])

        # 내장 음원으로 돌아가면: Music 을 세우고, 75 가 바꾼 기본 출력을 되돌린다
        code, n = call("POST", "/api/play", {"album_id": album["id"]})
        self.assertEqual(code, 200, n)
        self.assertEqual(n["source"], "library")
        self.assertIn("Apple Music 을 일시정지했습니다", n.get("note") or "")
        self.assertIn("«가짜 Px8 S2»(으)로 되돌렸습니다", n.get("note") or "")
        h = call("GET", "/api/applemusic")[1]
        self.assertEqual(h["now"]["state"], "paused")
        self.assertIs(h["default"]["ok"], False)
        self.wait_for(lambda: self.now_at(0), "내장 음원 다시 재생")

    def listed(self, index: int, source: str):
        """재생목록 진행이 index 번째 곡을 source 에서 재생 중이면 /api/now."""
        n = self.now()
        v = n["list"]
        return n if v and v["index"] == index and not v["starting"] and n["source"] == source and n["state"] == "playing" else None

    def near_end(self, left: float = 4):
        """Music 앱의 지금 곡을 끝 가까이로(레이트 맞추기가 끝나고 곡이 흐르기 시작한 뒤)."""
        n = self.wait_for(lambda: (lambda x: x if x["position"] > 2 and not (x.get("am_rate") or {}).get("holding") else None)(self.now()),
                          "Apple Music 곡이 흐름")
        self.assertEqual(call("POST", "/api/seek", {"position": n["duration"] - left})[0], 200)

    def test_playlist_flow(self):
        """나만의 재생목록(0.5.16): 만들기·담기·차례 → 내 음반 → Apple Music → 내 음반으로 저절로 이어짐 → «다음»·반복 →
        기본 출력이 다르면 멈추고 알림 → 다시 켜도 이어짐 → 다른 것을 틀면 끝."""
        home = self.root / "home-list"
        home.mkdir()
        (home / "config.json").write_text(json.dumps(server_config(self.lib), ensure_ascii=False), encoding="utf-8")
        proc = self.start_server(home)
        self.wait_for(lambda: (lambda s: s if not s["running"] and s["finished_at"] else None)(call("GET", "/api/scan")[1]), "훑기")
        album = next(a for a in call("GET", "/api/albums")[1] if a["title"] == "Smoke Album")
        tids = [t["id"] for t in call("GET", f"/api/album/{album['id']}")[1]["tracks"]]
        self.assertIsNone(self.now()["list"])
        self.assertEqual(call("GET", "/api/playlists")[1], {"playlists": []})

        # 만들기: 이 화면에서 온 JSON 만, 이름 1~80자
        self.assertEqual(call("POST", "/api/playlists", {"name": "x"}, {"Origin": "http://evil.example"})[0], 403)
        self.assertIn(call("POST", "/api/playlists", b"name=x")[0], (403, 422))
        self.assertEqual(call("POST", "/api/playlists", {"name": "  "})[0], 400)
        code, p = call("POST", "/api/playlists", {"name": " 섞은 목록 "})
        self.assertEqual((code, p["name"]), (200, "섞은 목록"))
        url = f"/api/playlists/{p['id']}"
        self.assertEqual(call("POST", f"{url}/play", {})[0], 409)

        # 담기. Apple Music 곡의 제목은 서버가 앱에 물어 적는다(화면이 보낸 글은 쓰지 않는다)
        code, r = call("POST", f"{url}/items", {"track_ids": [tids[0]]})
        self.assertEqual((code, r), (200, {"added": 1, "refused": [], "playlist": {"id": p["id"], "name": "섞은 목록"}}))
        code, r = call("POST", f"{url}/items", {"am_tracks": ["7001", "99999"], "title": "거짓"})
        self.assertEqual((code, r["added"], len(r["refused"])), (200, 1, 1), r)
        self.assertEqual(call("POST", f"{url}/items", {"am_album": {"album": "Studio 48", "aa": "Anouar Brahem"}})[1]["added"], 2)
        self.assertEqual(call("POST", f"{url}/items", {"album_id": album["id"]})[1]["added"], 4)
        for bad in ({}, {"track_ids": []}, {"track_ids": ["1"]}, {"album_id": "1"}, {"am_tracks": ["x"]}, {"am_album": "x"},
                    {"album_id": 1, "track_ids": [1]}):
            self.assertEqual(call("POST", f"{url}/items", bad)[0], 400, bad)
        self.assertEqual(call("POST", f"{url}/items", {"album_id": 98765})[0], 404)
        self.assertEqual(call("POST", f"{url}/items", {"track_ids": [98765]})[0], 409)
        self.assertEqual(call("POST", "/api/playlists/98765/items", {"track_ids": tids})[0], 404)
        d = call("GET", url)[1]
        self.assertEqual([i["title"] for i in d["items"]], ["01 A", "So What", "Blue Maqams", "Opening Day", "01 A", "02 B", "03 C", "04 D"])
        self.assertTrue(all(i["playable"] and i["cover"] for i in d["items"]))
        self.assertEqual((d["local"], d["am"], d["count"]), (5, 3, 8))
        self.assertEqual((d["items"][0]["track_id"], d["items"][0]["album_id"], d["items"][1]["am_id"]), (tids[0], album["id"], "7001"))

        # 차례·빼기: 01 A · So What · Blue Maqams · 02 B 만 남긴다
        ids = [i["id"] for i in d["items"]]
        for i in (ids[3], ids[4], ids[6], ids[7]):
            code, d = call("DELETE", f"{url}/items/{i}", {})
            self.assertEqual(code, 200)
        self.assertEqual(call("DELETE", f"{url}/items/{ids[3]}", {})[0], 404)
        a, sw, bm, b = ids[0], ids[1], ids[2], ids[5]
        self.assertEqual(call("PUT", f"{url}/order", {"item_ids": [b, a]})[0], 409)
        self.assertEqual([i["id"] for i in call("PUT", f"{url}/order", {"item_ids": [b, a, sw, bm]})[1]["items"]], [b, a, sw, bm])
        self.assertEqual(call("PUT", f"{url}/order", {"item_ids": [a, sw, bm, b]})[0], 200)
        self.assertEqual(call("PUT", url, {"name": "밤 목록"})[1]["name"], "밤 목록")
        one = call("GET", "/api/playlists")[1]["playlists"][0]
        self.assertEqual((one["name"], one["count"], one["local"], one["am"], len(one["covers"])), ("밤 목록", 4, 2, 2, 3))

        # Apple Music 곡부터: 기본 출력이 블루투스라 앨범과 같은 안내
        code, r = call("POST", f"{url}/play", {"from_item": sw})
        self.assertEqual(code, 409, r)
        self.assertIs(r["detail"]["need_default"]["ok"], False)
        self.assertIsNone(self.now()["list"])

        # 내 음반으로 시작 → 기본 출력이 맞지 않아 두 번째 곡에서 멈추고 알린다
        code, n = call("POST", f"{url}/play", {})
        self.assertEqual(code, 200, n)
        self.assertIn("기본 출력", n["note"])
        n = self.wait_for(lambda: self.listed(1, "library"), "첫 곡")
        self.assertEqual({k: n["list"][k] for k in ("id", "name", "total", "item_id", "repeat", "shuffle", "next")},
                         {"id": p["id"], "name": "밤 목록", "total": 4, "item_id": a, "repeat": False, "shuffle": False, "next": True})
        n = self.wait_for(lambda: (lambda x: x if x["list"] is None else None)(self.now()), "기본 출력이 달라 멈춤")
        self.assertEqual(n["state"], "stopped")
        self.assertIn("재생목록 «밤 목록»을(를) 멈췄습니다", n["notice"])
        self.assertIn("기본 출력", n["notice"])

        # «다음»에서 막히면 409 + 멈춘 자리
        call("POST", f"{url}/play", {})
        self.wait_for(lambda: self.listed(1, "library"), "첫 곡 다시")
        code, r = call("POST", "/api/control/next")
        self.assertEqual((code, r["detail"]["list"]), (409, {"id": p["id"], "item": sw}), r)
        self.assertEqual(self.now()["state"], "stopped")

        # 기본 출력을 바꾼 뒤: 내 음반 → Apple Music(앨범이 다른 두 곡이 한 토막) → 내 음반
        self.assertEqual(call("POST", "/api/applemusic/default-output", {})[0], 200)
        self.assertEqual(call("POST", f"{url}/play", {})[0], 200)
        self.wait_for(lambda: self.listed(1, "library"), "첫 곡")
        n = self.wait_for(lambda: self.listed(2, "applemusic"), "Apple Music 으로 저절로 이어짐")
        self.assertEqual((n["track"]["title"], n["am"]["playlist"]["name"], n["am"]["shuffle"]), ("So What", "75 이어 듣기", False))
        call("POST", "/api/control/next")
        n = self.wait_for(lambda: self.listed(3, "applemusic"), "토막 안의 다음 곡")
        self.assertEqual(n["track"]["title"], "Blue Maqams")
        self.near_end()
        n = self.wait_for(lambda: self.listed(4, "library"), "내 음반으로 저절로 돌아옴")
        self.assertEqual((n["track"]["title"], n["list"]["next"]), ("02 B", False))
        self.assertIs(call("GET", "/api/applemusic")[1]["default"]["ok"], True, "재생목록이 이어지는 동안은 기본 출력을 되돌리지 않는다")

        # 반복: 끝나면 처음부터. 두 번 켠 뒤(재생목록이 끝난 뒤) 기본 출력을 되돌린다
        self.assertEqual(call("POST", "/api/playlists/run", {"repeat": "x"})[0], 400)
        code, n = call("POST", "/api/playlists/run", {"repeat": True})
        self.assertEqual((code, n["list"]["repeat"], n["list"]["next"]), (200, True, True))
        self.wait_for(lambda: self.listed(1, "library"), "끝나고 처음부터")
        self.assertEqual(call("POST", "/api/playlists/run", {"repeat": False})[0], 200)

        # 끝 토막에서 서버를 다시 켜도 진행이 남는다(엔진은 그대로 돈다)
        code, n = call("POST", f"{url}/play", {"from_item": b})
        self.assertEqual((code, n["list"]["index"]), (200, 4), n)
        call("POST", "/api/restart", {"force": True})
        self.assertEqual(proc.wait(20), 3)
        self.start_server(home)
        self.assertEqual(self.now()["list"]["index"], 4, "다시 켠 뒤에도 같은 자리")

        # 이어지는 목록을 지우면 진행만 끝나고 소리는 그대로: Apple Music 토막, 내 음반 토막
        _, x = call("POST", "/api/playlists", {"name": "지울 것"})
        gone = f"/api/playlists/{x['id']}"
        call("POST", f"{gone}/items", {"am_tracks": ["7001"]})
        call("POST", f"{gone}/items", {"track_ids": [tids[0]]})
        self.assertEqual(call("POST", "/api/applemusic/default-output", {})[0], 200)
        self.assertEqual(call("POST", f"{gone}/play", {})[0], 200)
        self.wait_for(lambda: self.listed(1, "applemusic"), "지울 목록의 Apple Music 곡")
        self.assertEqual(call("DELETE", gone, {})[0], 200)
        n = self.now()
        self.assertEqual((n["list"], n["source"], n["state"], n["track"]["title"]), (None, "applemusic", "playing", "So What"))
        self.assertFalse((home / "data" / "playlist_run.json").exists())
        self.near_end()
        n = self.wait_for(lambda: (lambda v: v if v["state"] != "playing" else None)(self.now()), "Apple Music 곡이 끝남")
        self.assertEqual((n["source"], n["list"]), ("applemusic", None), "지운 목록의 다음 토막으로 가지 않는다")
        _, x = call("POST", "/api/playlists", {"name": "지울 것"})
        gone = f"/api/playlists/{x['id']}"
        call("POST", f"{gone}/items", {"track_ids": tids[:2]})
        call("POST", f"{gone}/items", {"am_tracks": ["7001"]})
        self.assertEqual(call("POST", f"{gone}/play", {})[0], 200)
        self.wait_for(lambda: self.listed(1, "library"), "지울 목록의 내 음반 곡")
        self.assertEqual(call("DELETE", gone, {})[0], 200)
        n = self.now()
        self.assertEqual((n["list"], n["state"], n["queue_length"]), (None, "playing", 2))
        n = self.wait_for(lambda: (lambda v: v if v["state"] == "stopped" else None)(self.now()), "남은 대기열이 끝남")
        self.assertEqual((n["source"], n["current_index"]), ("library", 1), "둘째 곡까지 나온 뒤 멈춘다")

        # 섞어 듣기, 다른 것을 틀면 진행은 끝난다. 지워도 나오던 것은 그대로
        code, n = call("POST", f"{url}/play", {"from_item": a, "shuffle": True})
        self.assertEqual((code, n["list"]["item_id"], n["list"]["shuffle"]), (200, a, True), n)
        self.assertEqual(call("POST", "/api/play", {"track_ids": [tids[3]]})[0], 200)
        self.assertIsNone(self.now()["list"])
        self.assertEqual(call("POST", "/api/playlists/run", {"repeat": True})[0], 409)
        self.assertEqual(call("DELETE", url, {})[0], 200)
        self.assertEqual(call("GET", url)[0], 404)
        self.assertEqual(self.now()["state"], "playing")

    def test_device_volume(self):
        """장치 볼륨(0.4.0, app/devvolume.py) — 가짜 엔진·가짜 CoreAudio. 엔진이 장치를 열기 전에는 CoreAudio 뒷길, 내장 음원을 틀면
        엔진의 volume·mute 명령. 한 번에 +0.15 넘게 올리면 거절(max_allowed), 범위 밖 400, 남의 페이지 403, Apple Music 중에도 된다.
        볼륨·음소거는 내장 음원의 비트 퍼펙트 줄을 바꾸지 않는다. 옛 엔진(0.4.0 전)이면 «옛 판»으로 막는다."""
        home = self.root / "home-vol"
        home.mkdir()
        (home / "config.json").write_text(json.dumps(server_config(self.lib), ensure_ascii=False), encoding="utf-8")
        self.start_server(home)
        ver = call("GET", "/api/system")[1]["engine"]["version"] or ""
        self.wait_for(lambda: (lambda s: s if not s["running"] and s["finished_at"] else None)(call("GET", "/api/scan")[1]), "훑기")
        album = next(a for a in call("GET", "/api/albums")[1] if a["title"] == "Smoke Album")
        if tuple(int(x) for x in ver.split(".")[:3]) < (0, 4, 0):
            v = self.now()["volume"]
            self.assertEqual((v["available"], v["why_code"]), (False, "engine_too_old"), v)
            code, r = call("POST", "/api/volume", {"value": 0.3})
            self.assertEqual((code, r["detail"]["code"]), (409, "engine_too_old"), r)
            return

        # 엔진이 장치를 열기 전: CoreAudio 뒷길(가짜 CoreAudio 의 가짜 Px8 S2 USB 0.4)
        v = self.now()["volume"]
        self.assertEqual((v["path"], v["available"], v["scalar"], v["db"]), ("coreaudio", True, 0.4, -27.0), v)
        # 남의 페이지·JSON 이 아닌 요청은 바꾸지 못한다
        code, r = call("POST", "/api/volume", {"value": 0.5}, headers={"Origin": "http://evil.example"})
        self.assertEqual(code, 403, r)
        code, r = call("POST", "/api/volume", b'{"value": 0.5}', headers={"Content-Type": "text/plain"})
        self.assertIn(code, (403, 422), r)
        code, r = call("POST", "/api/volume/mute", {"on": True}, headers={"Origin": "http://evil.example"})
        self.assertEqual(code, 403, r)
        self.assertEqual(self.now()["volume"]["scalar"], 0.4)
        code, r = call("POST", "/api/volume", {"value": 0.5}, headers={"Origin": BASE})
        self.assertEqual((code, r["path"], r["before"]["scalar"], r["volume"]["scalar"]), (200, "coreaudio", 0.4, 0.5), r)
        code, r = call("POST", "/api/volume", {"value": 0.9})
        self.assertEqual((code, r["detail"]["code"], r["detail"]["max_allowed"], r["detail"]["max_step_up"]),
                         (409, "volume_step_too_large", 0.65, 0.15), r)
        for bad in (1.5, -1, "0.5", True, None):
            code, r = call("POST", "/api/volume", {"value": bad})
            self.assertEqual((code, r["detail"]["code"]), (400, "volume_out_of_range"), (bad, r))

        # 내장 음원을 틀면 엔진이 장치를 연다: 엔진 길(가짜 엔진 장치 0.16)
        code, n = call("POST", "/api/play", {"album_id": album["id"]})
        self.assertEqual(code, 200, n)
        self.wait_for(lambda: self.now_at(0), "내장 음원 재생")
        v = self.wait_for(lambda: (lambda v: v if v.get("path") == "engine" else None)(self.now()["volume"]), "엔진 길")
        self.assertEqual((v["available"], v["scalar"], v["db_range"], v["max_step_up"]), (True, 0.16, [-45, 0], 0.15), v)
        code, r = call("POST", "/api/volume", {"value": 0.3})
        self.assertEqual((code, r["path"], r["before"]["scalar"], r["volume"]["scalar"], r["changed"]), (200, "engine", 0.16, 0.3, True), r)
        code, r = call("POST", "/api/volume", {"value": 0.9})
        self.assertEqual((code, r["detail"]["code"], r["detail"]["current"], r["detail"]["max_allowed"]),
                         (409, "volume_step_too_large", 0.3, 0.45), r)
        code, r = call("POST", "/api/volume", {"value": 0.05})
        self.assertEqual((code, r["volume"]["scalar"]), (200, 0.05), "내리기는 제한 없음")
        code, r = call("POST", "/api/volume/mute", {"on": True})
        self.assertEqual((code, r["path"], r["volume"]["mute"]), (200, "engine", True), r)
        n = self.wait_for(lambda: (lambda n: n if n["volume"].get("mute") is True else None)(self.now()), "음소거가 /api/now 에")
        # 볼륨·음소거는 장치 쪽이라 내장 음원의 비트 퍼펙트 줄은 그대로(엔진은 1.0 이 아닌 볼륨을 경고로만 적는다)
        self.assertEqual(n["signal"]["kind"], "ok", n["signal"])
        self.assertTrue(n["signal"]["line"].startswith("비트 퍼펙트 · "), n["signal"]["line"])
        self.assertTrue(any("1.0 이 아님" in w for w in n["signal"]["warnings"]), n["signal"]["warnings"])
        code, r = call("POST", "/api/volume/mute", {"on": False})
        self.assertEqual((code, r["volume"]["mute"]), (200, False), r)
        code, r = call("POST", "/api/volume/mute", {"on": "yes"})
        self.assertEqual((code, r["detail"]["code"]), (400, "mute_bad"), r)

        # Apple Music 을 듣는 동안(엔진은 장치를 놓지만 연 채로 둔다): 같은 API 가 엔진 길로 된다
        code, r = call("POST", "/api/applemusic/default-output", {}, headers={"Origin": BASE})
        self.assertEqual(code, 200, r)
        code, r = call("POST", "/api/applemusic/play", {"playlist": "B1B2C3D4E5F60718"})
        self.assertEqual(code, 200, r)
        n = self.wait_for(lambda: (lambda n: n if n.get("source") == "applemusic" and n["state"] == "playing" else None)(self.now()),
                          "Apple Music 재생")
        self.assertEqual((n["engine"]["device_held"], n["volume"]["path"], n["volume"]["available"]), (False, "engine", True), n["volume"])
        code, r = call("POST", "/api/volume", {"value": 0.15})
        self.assertEqual((code, r["path"], r["volume"]["scalar"]), (200, "engine", 0.15), r)

        log_text = self.log_path.read_text(encoding="utf-8")
        self.assertRegex(log_text, r"장치 볼륨: 40% → 50% \(CoreAudio, 사람이 누름, \d+ms\)")
        self.assertRegex(log_text, r"장치 볼륨: 16% → 30% \(재생 엔진, 사람이 누름, \d+ms\)")
        self.assertRegex(log_text, r"명령 volume → 409 \(\d+ms, 127\.0\.0\.1\) — 한 번에 15%p 까지만 올라갑니다")
        self.assertNotRegex(log_text, r"명령 volume → 200", "성공한 볼륨 명령은 devvolume 의 한 줄만")

    def test_dsp_flow(self):
        """소리 처리(0.3.0) — 가짜 장치. 켜면 «비트 퍼펙트 아님 · 소리 처리 켜짐(…)», A/B·끄면 비트 퍼펙트, 엔진이 죽었다 살아나도
        체인을 다시 넣는다. 긴 일시정지 뒤 장치 놓기(1초), 설정을 바꾸면 멈춰 있을 때 엔진을 다시 띄운다."""
        home = self.root / "home-dsp"
        home.mkdir()
        (home / "config.json").write_text(json.dumps(server_config(self.lib) | {"engine_release_after": 1}, ensure_ascii=False),
                                          encoding="utf-8")
        self.start_server(home)
        sysinfo = call("GET", "/api/system")[1]
        self.assertTrue(sysinfo["engine"]["state_file"].startswith(str(home)), "엔진 상태 파일은 설정 폴더 안")
        self.assertRegex(sysinfo["engine"]["version"], r"^\d+\.\d+\.\d+$")
        self.wait_for(lambda: (lambda s: s if not s["running"] and s["finished_at"] else None)(call("GET", "/api/scan")[1]), "훑기")
        album = next(a for a in call("GET", "/api/albums")[1] if a["title"] == "Smoke Album")

        # 처음은 꺼짐
        code, d = call("GET", "/api/dsp")
        self.assertEqual(code, 200, d)
        self.assertEqual((d["on"], d["result"]["text"], d["device"]["uid"]), (False, "꺼짐 — 비트 퍼펙트", "fake-px8"))

        self.level_match(home, album)

        # 검사: 범위 밖은 400, 남의 페이지는 403
        bad = {"on": True, "chain": {"eq": {"enabled": True, "bands": [{"type": "peak", "freq_hz": 1000, "gain_db": 30, "q": 1}]}}}
        code, r = call("POST", "/api/dsp", bad)
        self.assertEqual(code, 400, r)
        self.assertIn("게인", r["detail"])
        self.assertEqual(call("POST", "/api/dsp", {"on": True}, {"Origin": "http://evil.example"})[0], 403)

        # 켜기: EQ 1대역 + 헤드룸 −3dB
        chain = {"eq": {"enabled": True, "bands": [{"type": "peak", "freq_hz": 1000, "gain_db": 3, "q": 1.41}]},
                 "headroom": {"enabled": True, "db": -3}}
        code, d = call("POST", "/api/dsp", {"on": True, "chain": chain})
        self.assertEqual(code, 200, d)
        self.assertEqual(d["result"]["text"], "켜짐 — 비트 퍼펙트 아님(파라메트릭 EQ 1대역, 헤드룸 −3dB)")
        self.assertEqual(d["engine"]["active"], ["Parametric EQ", "Headroom −3dB"])
        self.assertTrue(d["engine"]["in_sync"])

        # 그래프: 엔진이 계산한 응답(1kHz 근처 +3dB 에 헤드룸 −3dB), 자동 헤드룸 제안 −3dB
        code, g = call("POST", "/api/dsp/response", {"chain": chain, "points": 64})
        self.assertEqual(code, 200, g)
        self.assertEqual(len(g["freqs"]), 64)
        self.assertAlmostEqual(max(g["eq_db"]), 3.0, delta=0.1)
        self.assertEqual(g["suggested_headroom_db"], -3.0)

        # 재생: «비트 퍼펙트 아님 · 소리 처리 켜짐(EQ 1대역, 헤드룸 −3dB)»
        code, n = call("POST", "/api/play", {"album_id": album["id"]})
        self.assertEqual(code, 200, n)
        self.wait_for(lambda: self.now_at(0), "첫 곡 재생")
        sig = self.wait_for(lambda: (lambda s: s if s.get("bit_perfect") is False else None)(self.now()["signal"]), "소리 처리 줄")
        self.assertEqual(sig["line"], "비트 퍼펙트 아님 · 소리 처리 켜짐(EQ 1대역, 헤드룸 −3dB)")
        self.assertEqual(sig["kind"], "warn")
        n = self.now()
        self.assertEqual((n["dsp"]["on"], n["dsp"]["summary"], n["dsp"]["applies"]), (True, "EQ 1대역, 헤드룸 −3dB", True))

        # A/B: 처리 끄고 듣기 → 비트 퍼펙트, 다시 켜기
        code, d = call("POST", "/api/dsp/bypass", {"on": True})
        self.assertEqual((code, d["result"]["text"]), (200, "처리 끄고 듣는 중 — 비트 퍼펙트"))
        self.wait_for(lambda: (lambda s: s if s.get("bit_perfect") else None)(self.now()["signal"]), "A/B 비트 퍼펙트")
        self.assertFalse(self.now()["dsp"]["on"])
        call("POST", "/api/dsp/bypass", {"on": False})
        self.wait_for(lambda: (lambda s: s if s.get("bit_perfect") is False else None)(self.now()["signal"]), "A/B 다시 처리")

        # 프리셋·내보내기·가져오기·클립 지우기
        code, d = call("POST", "/api/dsp/preset", {"action": "save", "name": "시험 EQ"})
        self.assertEqual((code, d["preset"], d["presets"]), (200, "시험 EQ", ["시험 EQ"]))
        code, ex = call("GET", "/api/dsp/export")
        self.assertEqual((code, ex["format"], list(ex["presets"])), (200, "75-dsp", ["시험 EQ"]))
        code, d = call("POST", "/api/dsp/import", {"text": "Filter 1: ON PK Fc 200 Hz Gain -2 dB Q 1\nFilter 2: ON BP Fc 1 Hz\n",
                                                   "name": "가져온 것"})
        self.assertEqual(code, 200, d)
        self.assertEqual((d["imported"]["read"], d["imported"]["skipped"], d["preset"]), (1, 1, "가져온 것"))
        call("POST", "/api/dsp/preset", {"action": "load", "name": "시험 EQ"})
        self.assertEqual(call("POST", "/api/dsp/clips/clear", {})[0], 200)

        # 엔진이 죽으면 다시 띄우고 체인을 다시 넣는다. 상태 파일로 장치를 살핀 결과(recovery)를 알린다
        pid0 = call("GET", "/api/system")[1]["engine"]["pid"]
        os.kill(pid0, signal.SIGKILL)
        n = self.wait_for(lambda: (lambda x: x if x["state"] == "playing" and x["engine"]["pid"] not in (None, pid0) else None)(self.now()),
                          "엔진 자동 복구", timeout=25)
        self.engine_pids.add(n["engine"]["pid"])
        self.wait_for(lambda: (lambda s: s if s.get("line", "").endswith("소리 처리 켜짐(EQ 1대역, 헤드룸 −3dB)") else None)(
            self.now()["signal"]), "다시 띄운 엔진에 체인 복원")
        rec = self.now()["engine"]["recovery"]
        self.assertTrue(rec and rec["text"].startswith("지난번 비정상 종료 뒤 장치를"), rec)

        # 긴 일시정지(1초) 뒤 장치를 놓음 → 재생하면 다시 잡는다
        call("POST", "/api/control/toggle")
        n = self.wait_for(lambda: (lambda x: x if x["engine"]["released"] else None)(self.now()), "일시정지 뒤 장치 놓기", timeout=10)
        self.assertEqual(n["state"], "paused")
        self.assertEqual(n["signal"]["line"], "일시정지가 1초 넘어 장치를 놓았습니다 — 재생을 누르면 다시 잡습니다")
        call("POST", "/api/control/toggle")
        self.wait_for(lambda: (lambda x: x if x["state"] == "playing" and not x["engine"]["released"] else None)(self.now()), "다시 잡음")

        # 끄기 → 비트 퍼펙트
        code, d = call("POST", "/api/dsp", {"on": False})
        self.assertEqual((code, d["result"]["text"]), (200, "꺼짐 — 비트 퍼펙트"))
        self.wait_for(lambda: (lambda s: s if s.get("bit_perfect") else None)(self.now()["signal"]), "끈 뒤 비트 퍼펙트")

        # 설정 «일시정지 뒤 장치 놓기»를 0(놓지 않음)으로: 멈춰 있을 때 엔진을 다시 띄워 적용한다. 다시 켜면서 체인도 다시 넣는다
        call("POST", "/api/dsp", {"on": True})
        call("POST", "/api/control/stop")
        pid1 = self.now()["engine"]["pid"]
        code, r = call("PUT", "/api/settings", {"values": {"engine_release_after": 0}})
        self.assertEqual(code, 200, r)
        n = self.wait_for(lambda: (lambda x: x if x["engine"]["pid"] not in (None, pid1) and x["engine"]["release_after"] is None
                                   and "release_after" in x["engine"] else None)(self.now()), "설정대로 엔진을 다시 띄움", timeout=15)
        self.engine_pids.add(n["engine"]["pid"])
        self.assertFalse(n["engine"]["release_pending"])
        d = call("GET", "/api/dsp")[1]
        self.assertEqual(d["engine"]["active"], ["Parametric EQ", "Headroom −3dB"], "다시 띄운 엔진에도 체인")

    def level_match(self, home: Path, album: dict):
        """음량 맞추기(0.5.15): 처음은 꺼짐, 켜면 잰 음반이 낮아지고 «비트 퍼펙트 아님», 끄고 다시 틀면 비트 퍼펙트.
        곡 이득을 모르는 옛 엔진(0.5.0 앞)이면 켜도 소리가 그대로이고 화면이 그렇다고 알린다."""
        con = sqlite3.connect(home / "data" / "library.db", timeout=10)
        con.execute("INSERT INTO loudness SELECT path, mtime, size, -11.8, 0.6, 5.0, 8.0, 1.0, NULL FROM tracks WHERE album_id = ?", (album["id"],))
        con.commit()
        con.close()
        a = call("GET", f"/api/album/{album['id']}")[1]
        self.assertEqual((a["loudness"], a["tracks"][0]["loudness"]["peak"]), ({"lufs": -11.8, "peak": 0.6, "dr": 8.0}, 0.6))
        self.assertEqual(call("POST", "/api/dsp/level", {"on": True}, {"Origin": "http://evil.example"})[0], 403)
        self.assertEqual(call("POST", "/api/dsp/level", {"on": 1})[0], 400)
        code, d = call("POST", "/api/dsp/level", {"on": True})
        self.assertEqual((code, d["level"]["on"], d["level"]["target"]), (200, True, -18.0), d)
        self.assertTrue(json.loads((home / "config.json").read_text(encoding="utf-8"))["loudness_match"])
        self.assertEqual(call("POST", "/api/play", {"album_id": album["id"]})[0], 200)
        n = self.wait_for(lambda: (lambda x: x if x["state"] == "playing" and x["signal"]["bit_perfect"] is not None else None)(self.now()), "재생")
        d = call("GET", "/api/dsp")[1]
        if d["level"]["engine_ok"]:
            self.assertEqual((n["track"]["gain_db"], n["signal"]["bit_perfect"]), (-6.2, False), n["signal"])
            self.assertEqual(n["signal"]["line"], "비트 퍼펙트 아님 · 음량 맞추기 −6.2dB")
            self.assertEqual((d["level"]["now_db"], d["result"]["text"]), (-6.2, "꺼짐 — 음량 맞추기 −6.2dB만 걸림"))
        else:
            self.assertEqual((n["track"]["gain_db"], n["signal"]["bit_perfect"]), (0, True), n["signal"])
        self.assertEqual(call("POST", "/api/dsp/level", {"on": False})[0], 200)
        self.assertEqual(call("POST", "/api/play", {"album_id": album["id"]})[0], 200)
        self.wait_for(lambda: (lambda x: x["state"] == "playing" and x["signal"]["bit_perfect"] is True and not x["track"]["gain_db"])(self.now()), "끈 뒤 비트 퍼펙트")
        call("POST", "/api/control/stop")
        self.assertEqual(call("GET", "/api/dsp")[1]["result"]["text"], "꺼짐 — 비트 퍼펙트")

    def test_disk_missing_keeps_library(self):
        """음원 폴더(외장 디스크)가 없으면 보관함을 지우지 않고 «디스크 없음»으로 안내하고 재생은 거절한다."""
        lib = self.root / "lib-missing"
        silent_wav(lib / "Jazz" / "X" / "Gone" / "01 Gone.wav", 1, 44100, 16)
        home = self.root / "home-missing"
        home.mkdir()
        (home / "config.json").write_text(json.dumps(server_config(lib), ensure_ascii=False), encoding="utf-8")
        proc = self.start_server(home)
        self.wait_for(lambda: (lambda s: s if not s["running"] and s["finished_at"] else None)(call("GET", "/api/scan")[1]), "훑기")
        self._stop(proc)
        (lib).rename(self.root / "lib-unplugged")          # 디스크를 뺀 것처럼
        self.start_server(home)
        s = call("GET", "/api/system")[1]
        self.assertTrue(s["library_missing"])
        albums = call("GET", "/api/albums")[1]
        self.assertEqual([a["title"] for a in albums], ["Gone"], "보관함 목록은 그대로 둡니다")
        code, r = call("POST", "/api/play", {"album_id": albums[0]["id"]})
        self.assertEqual(code, 400)
        self.assertIn("디스크", r["detail"])
        self.assertTrue(self.now()["library"]["missing"])

    def test_setup_endpoints_and_secrets_stay_hidden(self):
        """0.5.8: 음원 폴더 확인·점검·AI 연결 시험(밖으로 보내지 않는 경우만)·기록 보기의 비밀값 가리기, 남의 페이지 막기."""
        home = self.root / "home-setup"
        home.mkdir()
        token = "dgtoken-SMOKE-0123456789"
        (home / "config.json").write_text(json.dumps(server_config(self.lib) | {"secrets_in": "file"}, ensure_ascii=False),
                                          encoding="utf-8")
        fd = os.open(home / "secrets.json", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as fh:
            json.dump({"discogs_token": token}, fh)
        self.start_server(home)
        evil = {"Origin": "http://evil.example"}

        code, r = call("GET", "/api/library/check?path=" + urllib.parse.quote(str(self.lib)))
        self.assertEqual(code, 200, r)
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["audio"], 4)
        self.assertEqual(call("GET", "/api/library/check?path=x", headers=evil)[0], 403)
        self.assertEqual(call("GET", "/api/library/check?path=", headers={"Sec-Fetch-Site": "cross-site"})[0], 403)

        code, r = call("GET", "/api/checkup?fresh=true")
        self.assertEqual(code, 200, r)
        it = {x["id"]: x for x in r["items"]}
        self.assertEqual(len({x["n"] for x in r["items"]}), 12)
        self.assertEqual(it["engine"]["status"], "ok")
        self.assertEqual(it["device"]["status"], "ok", it["device"])
        self.assertEqual(it["library"]["status"], "ok")
        self.assertEqual(it["access"]["status"], "ok")
        self.assertEqual(call("GET", "/api/checkup", headers=evil)[0], 403)

        # 음량 재기(0.5.15): 이 시험 서버에는 ffmpeg 가 없다(M1975_FFMPEG=none) — 상태가 그렇다고 하고 시작은 거절한다
        code, r = call("GET", "/api/loudness")
        self.assertEqual((code, r["ffmpeg"], r["running"], r["measured"]), (200, False, False, 0), r)
        code, r = call("POST", "/api/loudness/start", {})
        self.assertEqual(code, 400)
        self.assertIn("ffmpeg 가 없습니다", r["detail"])
        self.assertEqual(call("POST", "/api/loudness/start", {}, headers=evil)[0], 403)
        self.assertEqual(call("POST", "/api/loudness/stop", {}, headers=evil)[0], 403)
        self.assertEqual(call("POST", "/api/loudness/stop", {})[0], 200)

        code, r = call("GET", "/api/ai/status")
        self.assertEqual(code, 200)
        self.assertEqual(set(r["backends"]), {"claude_api", "claude_code", "openai_api", "codex", "gemini_api"})
        code, r = call("POST", "/api/ai/test", {})
        self.assertEqual(code, 400)
        self.assertIn("꺼 둠", r["detail"])                         # server_config 는 AI 해설을 꺼 둔다 — 아무것도 보내지 않는다
        self.assertEqual(call("POST", "/api/ai/test", {}, headers=evil)[0], 403)
        self.assertEqual(call("POST", "/api/ai/test", b"", headers={"Content-Type": "text/plain"})[0], 403)

        code, r = call("GET", "/api/settings")
        self.assertEqual(code, 200)
        self.assertNotIn(token, json.dumps(r, ensure_ascii=False))
        # 기록 보기: 지금 비밀값과 비밀값처럼 생긴 글을 가린다
        with open(self.log_path, "a", encoding="utf-8") as fh:
            fh.write(f"시험 줄 token {token} · Authorization: Bearer abcdefghijklmnop123 · key=AIzaSyABCDEFGHIJKLMNOPQRSTUV · 보통 줄\n")
        code, r = call("GET", "/api/log/tail?n=50")
        self.assertEqual(code, 200)
        line = next(x for x in r["lines"] if x.startswith("시험 줄"))
        for secret in (token, "abcdefghijklmnop123", "AIzaSyABCDEFGHIJKLMNOPQRSTUV"):
            self.assertNotIn(secret, line)
        self.assertIn("보통 줄", line)
        self.assertEqual(call("GET", "/api/log/tail", headers=evil)[0], 403)

    def test_broken_config_still_starts(self):
        home = self.root / "home-broken"
        home.mkdir()
        good = server_config(self.lib) | {"user_name": "시험", "secrets_in": "file"}
        (home / "config.last-good.json").write_text(json.dumps(good, ensure_ascii=False), encoding="utf-8")
        (home / "config.json").write_text('{"listen_port": 19751, "user_name": "시험",, }', encoding="utf-8")
        self.start_server(home)                         # 사본의 포트(19751)로 떠야 한다
        code, sysinfo = call("GET", "/api/system")
        self.assertEqual(code, 200)
        self.assertIn("마지막으로 잘 읽힌 설정", sysinfo["config_problem"] or "")
        self.assertEqual(sysinfo["user_name"], "시험")
        self.assertEqual(len(list(home.glob("config.broken-*.json"))), 1)
        self.assertEqual(call("GET", "/api/now")[0], 200)
        self.assertEqual(json.loads((home / "config.json").read_text(encoding="utf-8"))["listen_port"], _util.SERVER_PORT)


if __name__ == "__main__":
    unittest.main()
