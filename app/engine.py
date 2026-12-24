"""재생 엔진(deskengine) 클라이언트.

소리는 engine/ 의 Swift 엔진이 낸다(engine/README.md). 이 모듈은 그 엔진을 띄우고, Unix 소켓으로 한 줄 JSON 명령을 보낸다.
- 명령: devices · open · load · enqueue · replace_next · jump · play · pause · stop · next · seek · status · dsp_get · dsp_set ·
  dsp_response · quit (엔진 0.2.0)
- 곡마다의 이득(엔진 0.5.0, 0 이하 dB): load·replace_next 의 gains_db(paths 와 같은 개수), enqueue 의 gain_db. 빼면 0dB. player.py 가 넣는다
- 답: {"ok": true, ...} 또는 {"ok": false, "error": "...", "code": "...", "current_index": n} (code 는 상황 때문에 거절한 때만)
엔진은 이 서버와 따로 도는 프로세스다. 서버를 «다시 켜기»로 껐다 켜도 엔진은 그대로 두고(소리가 끊기지 않게) 다시 붙는다.
서버를 아주 끌 때는 quit 를 보내 엔진이 멈추고 장치를 처음대로 돌려놓게 한다.
엔진이 죽으면(연결이 안 되면) 다시 띄운다. 너무 자주 죽으면 멈추고 알린다(RESPAWN_LIMIT).
엔진은 장치를 바꾸기 전에 상태 파일(--state, 설정 폴더 안)에 처음 값을 적어 두고, 강제 종료(kill -9·충돌) 뒤 다시 켜질 때 그 파일을
보고 장치를 되돌린다(status 의 recovery). 긴 일시정지 뒤 장치를 놓는 시간(--release-after-pause)은 설정 › 오디오에서 정한다.
엔진을 띄울 때만 넘기는 값이라, 바꾸면 엔진이 멈춰 있을 때 다시 띄워 적용한다(player.py).

시험할 때는 M1975_ENGINE_FAKE=1: 가짜 장치(serve --fake)로 띄우고 DESKENGINE_READONLY=1 을 늘 붙인다.
가짜 엔진과 진짜 엔진은 소켓 이름이 달라 서로 붙지 않는다.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import socket
import subprocess
import threading
import time
from pathlib import Path
from typing import Callable

from . import config

log = logging.getLogger("1975.engine")

RESPAWN_LIMIT = 3          # 이 시간(RESPAWN_WINDOW) 안에 이만큼 넘게 다시 띄우면 멈추고 알린다
RESPAWN_WINDOW = 60.0
SUN_PATH_MAX = 103         # macOS sockaddr_un.sun_path(104바이트, 끝 0 하나)


class EngineError(Exception):
    """엔진이 명령을 거절했다(답이 ok:false). 메시지는 엔진이 쓴 한국어 그대로.
    code: 상황 때문에 거절한 까닭(replace_next 의 next_started · index_mismatch), data: 엔진 답 전체."""

    def __init__(self, msg: str = "", code: str | None = None, data: dict | None = None):
        super().__init__(msg)
        self.code = code
        self.data = data or {}


class EngineDown(EngineError):
    """엔진에 닿지 않는다(소켓이 없거나 답이 없다)."""


# 0.5.6: CoreAudio 의 kAudioHardwareBadObjectError('!obj' = 560947818). 엔진이 쥔 장치 번호(AudioObjectID)가 죽었다는 뜻이다 —
# 헤드폰(Px8 S2)이 꺼졌다 켜지면 macOS 가 같은 uid 에 새 번호를 준다. 곡 탓이 아니라 장치 탓이다. 낡은 번호를 미리 알아보는 일은 DeviceIds.
BAD_OBJECT_MARKS = ("!obj", "560947818")


def bad_object(e: BaseException) -> bool:
    """엔진 거절의 까닭이 '!obj'(죽은 장치 번호)인가. 엔진에 닿지 않는 것(EngineDown)은 아니다."""
    return isinstance(e, EngineError) and not isinstance(e, EngineDown) and any(m in str(e) for m in BAD_OBJECT_MARKS)


def device_no(dev) -> int | None:
    """엔진이 준 장치의 id(CoreAudio 장치 번호 — status 의 device 는 문자열 "107", devices 답은 정수)를 정수로.
    가짜 장치("fake")·없음이면 None."""
    v = dev.get("id") if isinstance(dev, dict) else None
    if isinstance(v, bool):
        return None
    if isinstance(v, int):
        return v
    if isinstance(v, str) and v.strip().isdigit():
        return int(v.strip())
    return None


class DeviceIds:
    """엔진이 쥔 장치 번호가 낡았나(0.5.10 — 재생 길 player.py 와 볼륨 길 devvolume.py 가 함께 쓴다).

    CoreAudio 장치 번호(AudioObjectID)는 **프로세스마다 다르다.** 같은 헤드폰(같은 uid)이 엔진에서는 859, 이 서버에서는 117 이었다
    (2026-12-22 실측). 0.5.6~0.5.9 는 두 프로세스의 번호를 견줘서 멀쩡한 장치를 늘 «낡았다»고 보았다 — 곡을 넘길 때마다 장치를 다시
    열어 5~6초가 걸리고, 볼륨 막대는 «독점 중»으로 막혔다. 그래서 번호는 엔진 안에서만 견준다: 엔진이 쥔 번호(status 의 device.id) ↔
    엔진이 지금 그 uid 에서 보는 번호(devices 답).

    devices 는 재생 중에 자주 부르지 않는다(/api/now 를 여러 화면이 1초마다 읽는다). 이 서버가 보는 번호(seen)는 «장치가 다시
    붙었나»의 신호로만 쓴다: uid·쥔 번호·seen 이 지난번과 같으면 저장해 둔 답을 쓰고, 하나라도 달라졌거나 처음이면 한 번 묻는다.
    엔진이 그 uid 를 답하지 않으면(장치가 막 다시 붙는 중 · 오류) «모른다» = 낡지 않음으로 두고 RETRY 초 뒤에 다시 묻는다.
    잠금 차례: (player._busy · devvolume.lock) → 이 잠금 → Engine._lock. 거꾸로 잡는 곳은 없다."""

    RETRY = 2.0

    def __init__(self, ask: Callable[[float], list | None], clock: Callable[[], float] = time.monotonic):
        self.ask = ask            # 엔진의 devices 답. 인자 = 엔진 차례를 기다릴 초. 차례가 오지 않으면 None, 못 물으면 EngineError
        self.clock = clock
        self._lock = threading.Lock()
        self._memo: tuple | None = None      # ((uid, 쥔 번호, seen), 엔진이 답한 번호(모르면 None), 이때까지만(None = 끝없이))
        self._gen = 0

    def forget(self) -> None:
        """저장해 둔 답을 버린다: 엔진을 새로 띄웠을 때, 장치가 빠진 것을 보았을 때, 엔진이 '!obj' 라고 했을 때."""
        self._gen += 1            # 지금 묻고 있는 답도 저장하지 않게
        self._memo = None

    def _hit(self, key: tuple) -> tuple | None:
        m = self._memo
        return m if m and m[0] == key and (m[2] is None or self.clock() < m[2]) else None

    def moved_to(self, uid: str, dev, seen: int | None, wait: float = 2.0) -> int | None:
        """엔진이 쥔 장치(dev = status 의 device, uid 는 부르는 쪽이 맞춰 본다)의 번호가 낡았으면 엔진이 지금 보는 새 번호.
        같거나 알 수 없으면(가짜 장치 · 엔진이 바쁨 · 답에 그 uid 가 없음) None — 틀렸다면 엔진이 '!obj' 로 알린다.
        wait: 엔진이 다른 명령(open 은 몇 초)을 하는 동안 기다릴 시간."""
        held = device_no(dev)
        if held is None or seen is None:
            return None
        key = (uid, held, seen)
        m = self._hit(key)
        if m is None:
            if not self._lock.acquire(timeout=wait):
                return None
            try:
                m = self._hit(key)           # 기다리는 동안 다른 화면이 물어 두었을 수 있다
                if m is None:
                    gen = self._gen
                    try:
                        devs = self.ask(wait)
                    except EngineError as e:
                        log.warning("재생 엔진에 장치 번호를 묻지 못했습니다(%s) — 번호를 맞춰 보지 않고 넘어갑니다", e)
                        devs = []
                    if devs is None:
                        return None          # 엔진이 바쁘다: 저장하지 않고 다음에 다시
                    cur = next((device_no(d) for d in devs if isinstance(d, dict) and d.get("uid") == uid), None)
                    m = (key, cur, None if cur is not None else self.clock() + self.RETRY)
                    if gen == self._gen:
                        self._memo = m
            finally:
                self._lock.release()
        return m[1] if m[1] is not None and m[1] != held else None


def binary_path() -> Path:
    """엔진 실행 파일. M1975_ENGINE_BIN 으로 바꿀 수 있다(시험용)."""
    e = config.env("ENGINE_BIN")
    return Path(e).expanduser() if e else config.resource("engine", ".build", "release", "deskengine")


def fake_mode() -> bool:
    return config.env("ENGINE_FAKE") in ("1", "true", "yes")


def state_path(home: Path, fake: bool) -> Path:
    """엔진 상태 파일 자리(serve --state): 설정 폴더 안. 소켓이 /tmp 로 가도 이 파일은 설정 폴더에 둔다."""
    return home / ("engine-fake.state.json" if fake else "engine.state.json")


def release_arg(seconds) -> str:
    """설정의 «일시정지 뒤 장치 놓기(초)» → serve --release-after-pause 값. 0 은 «놓지 않음»(never)."""
    try:
        n = int(seconds)
    except (TypeError, ValueError):
        n = 30
    return "never" if n <= 0 else str(n)


def socket_path(home: Path, fake: bool) -> Path:
    """엔진 소켓 자리: 설정 폴더 안. 경로가 소켓 길이 한도를 넘으면 /tmp 에 설정 폴더마다 다른 이름으로."""
    p = home / ("engine-fake.sock" if fake else "engine.sock")
    if len(str(p).encode()) <= SUN_PATH_MAX:
        return p
    h = hashlib.sha1(str(home).encode()).hexdigest()[:10]
    return Path("/tmp") / f"75music-{os.getuid()}-{h}{'-fake' if fake else ''}.sock"


class Engine:
    def __init__(self, home: Path, fake: bool | None = None, release_after: Callable[[], int] | None = None):
        self.fake = fake_mode() if fake is None else fake
        self.home = home
        self.sock = socket_path(home, self.fake)
        self.state_file = state_path(home, self.fake)
        self.release_after = release_after or (lambda: 30)   # 설정의 «일시정지 뒤 장치 놓기(초)», 0 = 놓지 않음
        self.after_spawn: Callable[[], None] | None = None    # 새 엔진을 띄운 뒤 부른다(소리 처리 체인을 다시 보낸다)
        self.binary = binary_path()
        self.log_path = home / "engine.log"
        self.proc: subprocess.Popen | None = None
        self._lock = threading.Lock()          # 명령 한 줄씩 차례로
        self._spawn_lock = threading.Lock()
        self._spawns: list[float] = []
        self.spawned = 0                       # 이 서버가 엔진을 띄운 횟수(처음 포함)
        self.adopted = False                   # 켤 때 이미 돌던 엔진에 붙었나
        self.info: dict = {}                   # 마지막 status 의 엔진 자신: pid·판·시작 시각·놓기 초·상태 파일
        self.gave_up: str | None = None        # 너무 자주 죽어서 다시 띄우지 않기로 했으면 그 까닭
        self.ids = DeviceIds(self._ask_devices)   # 엔진이 쥔 장치 번호가 낡았나(player.py · devvolume.py)

    # ------------------------------------------------------------ 보내기

    def _send(self, obj: dict, timeout: float) -> dict:
        line = (json.dumps(obj, ensure_ascii=False) + "\n").encode()
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(timeout)
        try:
            try:
                s.connect(str(self.sock))
            except OSError as e:
                raise EngineDown(f"엔진에 연결하지 못했습니다({type(e).__name__})") from None
            try:
                s.sendall(line)
                buf = b""
                while not buf.endswith(b"\n"):
                    chunk = s.recv(65536)
                    if not chunk:
                        break
                    buf += chunk
            except OSError as e:
                raise EngineDown(f"엔진이 답하지 않습니다({type(e).__name__})") from None
        finally:
            s.close()
        if not buf.strip():
            raise EngineDown("엔진이 답하지 않고 연결을 끊었습니다")
        try:
            r = json.loads(buf.decode("utf-8", "replace"))
        except ValueError:
            raise EngineError("엔진 답을 읽지 못했습니다") from None
        if not isinstance(r, dict):
            raise EngineError("엔진 답의 꼴이 맞지 않습니다")
        if not r.get("ok"):
            raise EngineError(str(r.get("error") or "엔진이 명령을 거절했습니다"),
                              code=r.get("code") if isinstance(r.get("code"), str) else None, data=r)
        return r

    def call(self, cmd: str, timeout: float = 10.0, **args) -> dict:
        """명령 하나. 엔진이 거절하면 EngineError, 닿지 않으면 EngineDown."""
        with self._lock:
            return self._send({"cmd": cmd, **args}, timeout)

    def status(self) -> dict:
        st = self.call("status", timeout=5.0).get("status") or {}
        self.info = {k: st.get(k) for k in ("engine_pid", "engine_version", "engine_started_at", "release_after_pause_sec",
                                            "state_file")}
        return st

    def want_release(self) -> int | None:
        """설정대로라면 엔진의 release_after_pause_sec(초, 놓지 않으면 None)."""
        a = release_arg(self.release_after())
        return None if a == "never" else int(a)

    def flags_ok(self, st: dict) -> bool:
        """돌고 있는 엔진이 지금 설정(놓기 초·상태 파일 자리)대로 떠 있나. 예전 엔진(0.1.0)은 이 칸들이 없어 False.
        엔진은 값이 null 인 칸을 빼고 보낸다 — release_after_pause_sec 가 없으면 «놓지 않음»."""
        if not st.get("engine_version") or not st.get("state_file"):
            return False
        have = st.get("release_after_pause_sec")
        want = self.want_release()
        if (have is None) != (want is None) or (want is not None and abs(float(have) - want) > 0.01):
            return False
        try:
            return Path(st["state_file"]).resolve() == self.state_file.resolve()
        except (OSError, ValueError):
            return False

    def devices(self) -> list[dict]:
        d = self.call("devices", timeout=10.0).get("devices")
        return d if isinstance(d, list) else []

    def _ask_devices(self, wait: float) -> list | None:
        """DeviceIds 가 묻는 devices. 엔진이 다른 명령을 하는 중이면 wait 초만 기다리고 None(화면의 1초 읽기가 open 을 기다리지 않게)."""
        if not self._lock.acquire(timeout=wait):
            return None
        try:
            d = self._send({"cmd": "devices"}, 2.0).get("devices")
        finally:
            self._lock.release()
        return d if isinstance(d, list) else []

    # ------------------------------------------------------------ 띄우기

    def alive(self) -> bool:
        try:
            self._send({"cmd": "status"}, 2.0)
            return True
        except EngineError:
            return False

    def ensure(self) -> bool:
        """엔진이 떠 있게 한다. 새로 띄웠으면 True(이전 상태는 없다), 이미 떠 있으면 False. 못 띄우면 EngineDown."""
        if self.alive():
            return False
        with self._spawn_lock:
            if self.alive():
                return False
            if self.gave_up:
                raise EngineDown(self.gave_up)
            now = time.monotonic()
            self._spawns = [t for t in self._spawns if now - t < RESPAWN_WINDOW]
            if len(self._spawns) >= RESPAWN_LIMIT and self.spawned:
                self.gave_up = (f"재생 엔진이 {int(RESPAWN_WINDOW)}초 안에 {RESPAWN_LIMIT}번 넘게 죽어서 더 띄우지 않습니다. "
                                f"기록(engine.log)을 보고 서버를 다시 켜 주세요")
                log.error("%s", self.gave_up)
                raise EngineDown(self.gave_up)
            self._spawns.append(now)
            self._spawn()
            return True

    def _spawn(self) -> None:
        if not self.binary.exists():
            raise EngineDown(f"재생 엔진 실행 파일이 없습니다({self.binary}). tools/run.sh 가 엔진을 빌드합니다")
        if self.proc and self.proc.poll() is None:
            # 우리가 띄운 엔진이 아직 살아 있는데 답이 없다(멈춤). 끝내고 새로 띄운다(장치는 엔진이 돌려놓지 못할 수 있다).
            log.warning("재생 엔진이 답하지 않아 끝냅니다(pid %s)", self.proc.pid)
            self.proc.terminate()
            try:
                self.proc.wait(3)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        args = self.serve_args()
        env = dict(os.environ)
        if self.fake:
            env["DESKENGINE_READONLY"] = "1"       # 가짜 장치로 시험할 때는 CoreAudio 쓰기를 늘 막는다
        self.home.mkdir(parents=True, exist_ok=True)
        with open(self.log_path, "ab") as out:
            # 따로 된 세션: 터미널의 Ctrl-C 는 서버가 받고, 엔진은 서버가 quit 로 끈다(장치를 처음대로 돌려놓게)
            self.proc = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=out, stderr=out, env=env,
                                         start_new_session=True, close_fds=True)
        self.spawned += 1
        self.ids.forget()                      # 앞 엔진이 보던 장치 번호는 새 엔진과 상관없다
        log.info("재생 엔진을 띄웠습니다(pid %s%s)", self.proc.pid, ", 가짜 장치" if self.fake else "")
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline:
            if self.proc.poll() is not None:
                raise EngineDown(f"재생 엔진이 켜지자마자 끝났습니다(종료 코드 {self.proc.returncode}, engine.log 참조)")
            if self.alive():
                self._spawned_hook()
                return
            time.sleep(0.05)
        raise EngineDown("재생 엔진이 5초 안에 소켓을 열지 않았습니다(engine.log 참조)")

    def serve_args(self) -> list[str]:
        """엔진을 띄우는 명령 줄. 상태 파일은 설정 폴더 안(M1975_HOME), 놓기 초는 설정 › 오디오."""
        args = [str(self.binary), "serve", "--socket", str(self.sock), "--state", str(self.state_file),
                "--release-after-pause", release_arg(self.release_after())]
        if self.fake:
            args.append("--fake")
        return args

    def _spawned_hook(self) -> None:
        try:
            self.status()
        except EngineError:
            pass
        if self.after_spawn:
            try:
                self.after_spawn()
            except Exception:
                log.exception("새 재생 엔진에 설정을 넣지 못했습니다")

    def restart(self, why: str) -> None:
        """엔진을 끝내고(장치를 되돌린 뒤) 지금 설정으로 새로 띄운다. 엔진이 멈춰 있을 때만 부른다(player.py).
        죽어서 다시 띄우는 것이 아니므로 RESPAWN_LIMIT 에 세지 않는다."""
        with self._spawn_lock:
            log.info("재생 엔진을 다시 띄웁니다: %s", why)
            old = self.pid()
            try:
                self.call("quit", timeout=5.0)
            except EngineError:
                pass
            deadline = time.monotonic() + 5.0
            if self.proc:
                try:
                    self.proc.wait(5)
                except subprocess.TimeoutExpired:
                    self.proc.terminate()
            while self.alive() and time.monotonic() < deadline:
                time.sleep(0.05)
            if self.alive():
                raise EngineDown(f"재생 엔진(pid {old or '?'})이 5초 안에 끝나지 않아 다시 띄우지 못했습니다")
            self.adopted = False
            self.info = {}
            self._spawn()

    def start(self) -> None:
        """서버가 켜질 때: 이미 돌던 엔진(서버를 다시 켜기 전의 엔진)이 있으면 붙고, 없으면 띄운다."""
        if self.alive():
            self.adopted = True
            try:
                self.status()
            except EngineError:
                pass
            log.info("이미 돌던 재생 엔진에 붙었습니다(%s, pid %s, 판 %s)", self.sock, self.info.get("engine_pid") or "?",
                     self.info.get("engine_version") or "?")
            if self.after_spawn:
                try:
                    self.after_spawn()
                except Exception:
                    log.exception("돌던 재생 엔진에 설정을 맞추지 못했습니다")
            return
        try:
            self.ensure()
        except EngineDown as e:
            log.error("재생 엔진을 띄우지 못했습니다: %s", e)

    def quit(self) -> None:
        """엔진을 끝낸다(멈추고 장치를 처음대로 돌린 뒤). 서버를 아주 끌 때."""
        try:
            self.call("quit", timeout=5.0)
        except EngineError:
            pass
        if self.proc:
            try:
                self.proc.wait(5)
            except subprocess.TimeoutExpired:
                log.warning("재생 엔진이 5초 안에 끝나지 않아 SIGTERM 을 보냅니다")
                self.proc.terminate()

    def pid(self) -> int | None:
        """지금 엔진의 프로세스 번호: 이 서버가 띄운 것, 아니면 엔진이 status 로 알린 engine_pid(살아 있을 때만).
        (0.2.0 까지는 소켓 건너편을 LOCAL_PEERPID 로 물었다. 엔진 0.2.0 이 status 에 engine_pid 를 싣는다.)"""
        if self.proc and self.proc.poll() is None:
            return self.proc.pid
        p = self.info.get("engine_pid")
        if not isinstance(p, int) or p <= 0 or (self.proc and p == self.proc.pid):
            return None
        try:
            os.kill(p, 0)
            return p
        except ProcessLookupError:
            return None
        except PermissionError:
            return p
