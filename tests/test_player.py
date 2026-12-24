"""재생 대기열 ↔ 엔진 2차 명령(0.3.0): jump · load keep_device · replace_next 의 거절(next_started · index_mismatch).
0.5.6·0.5.10: 출력 장치를 껐다 켜서 CoreAudio 장치 번호가 바뀌었을 때(엔진의 옛 번호는 '!obj')만 다시 열기(DeviceNumberChanged) —
번호는 프로세스마다 다르므로 가짜 엔진과 서버가 서로 다른 번호를 본다. 엔진에 번호를 묻는 횟수·잠금은 DeviceIdsMemo.

진짜 엔진 대신 이 파일의 FakeEngine(파이썬, 프로세스 없음)이 엔진 0.2.0 의 답 꼴을 흉내 낸다 — 거절 상황을 마음대로 만들려고.
실제 엔진(가짜 장치)으로 도는 흐름은 test_smoke 가 본다. 소리·장치와는 상관없다.
"""
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import _util
from app import db
from app.engine import DeviceIds, Engine, EngineDown, EngineError
from app.player import LEAD, Player, PlayerError

BAD_OBJ = "CoreAudio 크기 읽기 실패 'nsr#' (560947818 '!obj')"      # 2026-12-20 server.log 의 실제 거절 글


class FakeEngine:
    fake = True

    def __init__(self, durs: dict):
        self.durs = durs
        self.calls: list[tuple[str, dict]] = []
        self.q: list[str] = []
        self.g: list[float] = []            # 곡마다의 이득(dB, 엔진 0.5.0 의 gains_db)
        self.i = 0
        self.st = "stopped"
        self.pos = 0.0
        self.held = False
        self.released = False
        self.reject = None
        self.flags = True
        self.restarts = 0
        self.dev = None
        self.info = {}
        # 엔진 프로세스가 보는 CoreAudio 장치 번호(uid → 번호). 서버가 보는 번호(find_uid)와는 다르다(0.5.10). open 하면 그때 번호를
        # 쥔다(진짜 엔진처럼 uid 로 새로 찾는다). 쥔 번호가 지금 번호와 다르면 장치를 쓰는 명령(load+play·play·pause·jump·seek)이 '!obj' 로
        # 거절된다. 비어 있으면 번호 없음(예전 시험).
        self.ca_ids: dict[str, int] = {}
        self.dev_id = None
        self.hidden = False                 # devices 답에 장치가 아직 없다(다시 붙는 중)
        self.ids = DeviceIds(self.ask_devices)
        self.always_bad = False             # 다시 열어도 '!obj'
        self.state_file = Path("/nonexistent/engine.state.json")

    # 엔진 명령 ------------------------------------------------------
    def call(self, cmd, timeout=10.0, **a):
        self.calls.append((cmd, a))
        return {"ok": True, **(getattr(self, "c_" + cmd)(**a) or {})}

    def _use_device(self):
        if self.always_bad or (self.dev_id is not None and self.ca_ids.get(self.dev) != self.dev_id):
            raise EngineError(BAD_OBJ)

    def ask_devices(self, wait):
        return self.call("devices")["devices"]

    def c_devices(self):
        ids = {} if self.hidden else self.ca_ids
        return {"devices": [{"id": 90, "uid": "fake-builtin"}, *({"id": i, "uid": u} for u, i in ids.items())]}

    def c_open(self, device):
        self.dev = device
        self.dev_id = self.ca_ids.get(device)

    def c_load(self, paths, keep_device=False, play=False, start_sec=0.0, gains_db=None):
        if play:
            self._use_device()
        kept = bool(keep_device and self.held and self.st in ("playing", "paused") and not self.released)
        self.q, self.i, self.pos = list(paths), 0, float(start_sec)
        self.g = self._gains(paths, gains_db)
        if play:
            self.st, self.held = "playing", True
        elif kept:
            self.st = "paused"
        else:
            self.st, self.held = "stopped", False
        self.released = False
        return {"kept_device": kept, "state": self.st}

    @staticmethod
    def _gains(paths, gains):
        if gains is not None and (len(gains) != len(paths) or any(not -60 <= g <= 0 for g in gains)):
            raise EngineError("gains_db 가 맞지 않음")
        return list(gains or [0.0] * len(paths))

    def c_seek(self, sec):
        self._use_device()
        self.pos = sec

    def c_play(self):
        self._use_device()
        self.st, self.held, self.released = "playing", True, False

    def c_pause(self):
        self._use_device()
        self.st = "paused"

    def c_stop(self):
        self.st, self.held, self.pos = "stopped", False, 0.0

    def c_enqueue(self, path, gain_db=0.0):
        self.q.append(path)
        self.g += self._gains([path], [gain_db])

    def c_jump(self, index):
        self._use_device()
        if not 0 <= index < len(self.q):
            raise EngineError("jump: 대기열 밖")
        self.i, self.pos = index, 0.0
        return {"index": index, "state": self.st}

    def c_replace_next(self, paths, after_index=None, gains_db=None):
        r = self.reject
        if r == "next_started":
            raise EngineError("거절: 다음 곡이 이미 장치로 감", code="next_started", data={"current_index": self.i})
        if r in ("mismatch_once", "mismatch_always"):
            if r == "mismatch_once":
                self.reject = None
            raise EngineError("거절: 번호가 다름", code="index_mismatch", data={"current_index": self.i})
        if after_index is not None and after_index != self.i:
            raise EngineError("거절: 번호가 다름", code="index_mismatch", data={"current_index": self.i})
        self.q = self.q[:self.i + 1] + list(paths)
        self.g = self.g[:self.i + 1] + self._gains(paths, gains_db)
        return {"current_index": self.i, "replaced": len(paths), "discarded_frames": 0, "queue": list(self.q)}

    def c_status(self):
        tr = ({"index": self.i, "path": self.q[self.i], "position_sec": self.pos, "duration_sec": self.durs[self.q[self.i]]}
              | ({"gain_db": self.g[self.i]} if self.g[self.i] else {}) if self.q else None)
        return {"status": {"state": self.st, "track": tr, "queue": list(self.q), "underruns": 0, "notes": [], "skipped": [],
                           "device": ({"uid": self.dev} | ({"id": str(self.dev_id)} if self.dev_id is not None else {})
                                      if self.dev else None), "released": self.released,
                           "engine_pid": 4242, "engine_started_at": "t0", "release_after_pause_sec": 30, "state_file": "/x"}}

    # Engine 객체의 나머지 ------------------------------------------
    def status(self):
        return self.call("status")["status"]

    def ensure(self):
        return False

    def flags_ok(self, st):
        return self.flags

    def want_release(self):
        return 30

    def restart(self, why):
        self.restarts += 1
        self.flags = True
        self.q, self.g, self.st, self.held = [], [], "stopped", False

    # 시험 도우미 ----------------------------------------------------
    def advance(self):
        """곡이 끝나 엔진이 스스로 다음 곡으로 넘어간 것처럼."""
        self.i += 1
        self.pos = 0.0

    def cmds(self, since: int = 0) -> list[str]:
        """보낸 명령 차례. 읽기만 하는 status·devices 는 뺀다."""
        return [c for c, _ in self.calls[since:] if c not in ("status", "devices")]

    def asked(self, since: int = 0) -> int:
        return sum(c == "devices" for c, _ in self.calls[since:])

    def last(self, cmd: str) -> dict:
        return next(a for c, a in reversed(self.calls) if c == cmd)


class Log:
    def __init__(self):
        self.items = []

    def record(self, rec):
        self.items.append(rec)


class _Base(unittest.TestCase):
    def setUp(self):
        tmp = _util.tmpdir(self)
        _util.fresh_db(tmp / "library.db")
        self.paths = []
        for n, name in enumerate("ABCDE", 1):
            p = tmp / f"{name}.flac"
            p.write_bytes(b"")                    # why_not 은 파일이 있는지만 본다
            self.paths.append(str(p))
            db.conn().execute("INSERT INTO tracks(id, path, title, codec, duration, sample_rate, bit_depth) VALUES (?,?,?,?,?,?,?)",
                              (n, str(p), name, "FLAC", 100.0, 44100, 16))
        db.conn().commit()
        self.eng = FakeEngine({p: 100.0 for p in self.paths})
        self.log = Log()
        self.p = Player(self.eng, lambda: "fake-px8", lambda t: None, transitions=self.log)

    def play(self, start=0):
        self.p.play_tracks([1, 2, 3, 4, 5], start)

    def preload_next(self):
        """지금 곡이 LEAD 초보다 적게 남게 두고 감시 한 바퀴 → 엔진에 다음 곡이 들어간다."""
        self.eng.pos = 100.0 - LEAD + 2
        self.p._refresh()
        self.assertEqual(len(self.eng.q), self.eng.i + 2, "다음 곡이 엔진에 들어가야 합니다")


class PlayerEngine2(_Base):
    def test_play_is_one_keep_device_load(self):
        self.play()
        self.assertEqual(self.eng.cmds(), ["open", "load"])
        self.assertEqual(self.eng.last("load"), {"paths": [self.paths[0]], "keep_device": True, "play": True, "start_sec": 0.0})
        self.assertEqual((self.p.current, self.p.want), (0, "playing"))

    def test_next_not_in_engine_keeps_device(self):
        self.play()
        n = len(self.eng.calls)
        self.p.next()
        self.assertEqual(self.eng.cmds(n), ["load"])
        self.assertEqual(self.eng.last("load")["keep_device"], True)
        self.assertEqual(self.p.current, 1)
        self.assertEqual((self.log.items[-1]["kind"], self.log.items[-1]["kept_device"]), ("skip", True))

    def test_next_in_engine_uses_jump(self):
        self.play()
        self.preload_next()
        n = len(self.eng.calls)
        self.p.next()
        self.assertEqual(self.eng.cmds(n), ["jump"])
        self.assertEqual(self.eng.last("jump"), {"index": 1})
        self.assertEqual((self.p.current, self.eng.i), (1, 1))

    def test_previous_and_pick_jump_back_without_load(self):
        self.play()
        self.preload_next()
        self.p.next()                                  # 엔진 대기열 [A, B], B 재생
        n = len(self.eng.calls)
        self.eng.pos = 1.0
        self.p.previous()                              # 3초 안: 앞 곡 → 엔진 대기열의 A 로 jump
        self.assertEqual(self.eng.cmds(n), ["jump"])
        self.assertEqual((self.p.current, self.eng.i), (0, 0))
        n = len(self.eng.calls)
        self.p.jump(1)                                 # 대기열 화면에서 B 고르기 → 엔진 대기열에 있으니 jump
        self.assertEqual(self.eng.cmds(n), ["jump"])
        n = len(self.eng.calls)
        self.p.jump(3)                                 # D 는 엔진에 없다 → keep_device load
        self.assertEqual(self.eng.cmds(n), ["load"])
        self.assertTrue(self.eng.last("load")["keep_device"])
        self.assertEqual(self.p.current, 3)

    def test_pick_while_paused_plays(self):
        self.play()
        self.preload_next()
        self.p.toggle()
        self.assertEqual(self.eng.st, "paused")
        n = len(self.eng.calls)
        self.p.jump(1)
        self.assertEqual(self.eng.cmds(n), ["jump", "play"])
        self.assertEqual((self.eng.st, self.p.want), ("playing", "playing"))

    def test_released_pause_does_not_jump(self):
        self.play()
        self.preload_next()
        self.p.toggle()
        self.eng.released, self.eng.held = True, False      # 긴 일시정지로 장치를 놓음
        n = len(self.eng.calls)
        self.p.next()
        self.assertEqual(self.eng.cmds(n), ["load"], "장치를 놓은 엔진에는 jump 대신 새로 넣는다")

    def test_remove_preloaded_next_replaces_it(self):
        self.play()
        self.preload_next()
        n = len(self.eng.calls)
        self.p.remove(1)                               # 미리 넣은 B 를 뺀다
        self.assertEqual(self.eng.cmds(n), ["replace_next"])
        self.assertEqual(self.eng.last("replace_next"), {"paths": [self.paths[2]], "after_index": 0})
        self.assertEqual(self.eng.q, [self.paths[0], self.paths[2]])
        self.eng.advance()                             # 엔진이 C 로 넘어감 → 바로잡기 없이 이어 감
        self.p._refresh()
        self.assertEqual(self.p.queue[self.p.current], 3)
        self.assertNotIn("reload", [x["kind"] for x in self.log.items])

    def test_play_next_and_clear_and_shuffle(self):
        self.play()
        self.preload_next()
        self.p.enqueue([5], next_up=True)              # «다음에 재생»: E 가 B 앞으로
        self.assertEqual(self.eng.last("replace_next")["paths"], [self.paths[4]])
        self.p.clear_upcoming()                        # 뒤 곡 모두 지우기 → 엔진의 다음 곡도 뺀다
        self.assertEqual(self.eng.last("replace_next"), {"paths": [], "after_index": 0})
        self.assertEqual(self.eng.q, [self.paths[0]])
        n = len(self.eng.calls)
        self.p.shuffle_upcoming()                      # 뒤 곡이 없고 엔진도 비었다 → 보낼 것 없음
        self.assertNotIn("replace_next", self.eng.cmds(n))

    def test_next_started_is_fixed_after_the_switch(self):
        self.play()
        self.preload_next()
        self.eng.reject = "next_started"
        self.p.remove(1)
        self.assertEqual(self.eng.q[1], self.paths[1], "거절되면 엔진 대기열은 그대로")
        self.eng.reject = None
        self.eng.advance()                             # 엔진은 뺀 B 로 넘어갔다
        n = len(self.eng.calls)
        self.p._refresh()                              # → C 를 다시 넣는다(«다시 넣음»), 장치는 놓지 않는다
        self.assertEqual(self.eng.cmds(n)[:1], ["load"])
        self.assertEqual(self.eng.last("load"), {"paths": [self.paths[2]], "keep_device": True, "play": True, "start_sec": 0.0})
        self.assertEqual(self.p.queue[self.p.current], 3)
        rec = self.log.items[-1]
        self.assertEqual((rec["kind"], rec["kept_device"]), ("reload", True))

    def test_index_mismatch_rereads_and_retries_once(self):
        self.play()
        self.preload_next()
        self.eng.reject = "mismatch_once"
        n = len(self.eng.calls)
        self.p.remove(1)
        cmds = [c for c, _ in self.eng.calls[n:]]
        self.assertEqual(cmds.count("replace_next"), 2)
        first = cmds.index("replace_next")
        self.assertIn("status", cmds[first + 1:first + 1 + cmds[first + 1:].index("replace_next")], "다시 보내기 전에 상태를 다시 읽는다")
        self.assertEqual(self.eng.q, [self.paths[0], self.paths[2]])

    def test_index_mismatch_gives_up_after_one_retry(self):
        self.play()
        self.preload_next()
        self.eng.reject = "mismatch_always"
        n = len(self.eng.calls)
        self.p.remove(1)
        self.assertEqual(self.eng.cmds(n).count("replace_next"), 2)

    def test_engine_restarted_only_when_stopped_and_once(self):
        self.eng.flags = False                          # 엔진이 설정과 다른 «놓기 초»로 떠 있다
        self.play()
        self.p._refresh()
        self.assertEqual(self.eng.restarts, 0, "재생 중에는 다시 띄우지 않는다")
        self.p.stop()
        self.p._refresh()
        self.assertEqual(self.eng.restarts, 1)
        self.eng.flags = False                          # 다시 띄워도 맞지 않는다면 거듭하지 않는다
        self.p._refresh()
        self.assertEqual(self.eng.restarts, 1)


class DeviceNumberChanged(_Base):
    """0.5.6(2026-12-20 실측): Px8 S2 가 밤사이 꺼졌다 켜지며 같은 uid 에 새 장치 번호를 받았다. 서버는 uid 가 같아 open 을 다시 보내지
    않았고, 엔진은 죽은 번호를 써서 내장 음원 재생이 모두 '!obj' 로 거절됐다.
    0.5.10(2026-12-22 실측): 장치 번호는 프로세스마다 다르다 — 같은 헤드폰이 엔진에서는 859, 서버에서는 117 이었다. 0.5.6 은 이 둘을
    견줘서 멀쩡한 장치를 곡마다 다시 열었다(5~6초). 여기서는 두 프로세스의 번호를 따로 둔다: eng.ca_ids(엔진) · self.seen(서버)."""

    def setUp(self):
        super().setUp()
        self.eng.ca_ids = {"fake-px8": 859}
        self.seen = {"fake-px8": 117}
        self.wire(self.p)
        self.play()                                    # open(859) → load
        self.p._refresh()
        self.assertEqual(self.p.status["device"]["id"], "859")

    def wire(self, p):
        p.find_uid = lambda u: self.seen.get(u)
        p.device_name = lambda: "Px8 S2 USB"

    def replug(self, new=871, seen=140):
        """헤드폰을 껐다 켬: 같은 uid, 두 프로세스 모두 새 번호(서로 다르다). 엔진은 옛 번호를 쥐고 있다."""
        self.eng.ca_ids["fake-px8"] = new
        self.seen["fake-px8"] = seen

    def logs(self, cm) -> str:
        return "\n".join(cm.output)

    def test_numbers_differ_between_processes(self):
        """(가) 번호가 프로세스마다 달라도(859 vs 117) 멀쩡한 장치는 다시 열지 않는다: 여러 번 넘겨도 open 0회, 장치를 놓지 않는다.
        엔진에 번호를 묻는 것도 처음 한 번뿐이다."""
        n = len(self.eng.calls)
        with self.assertNoLogs("1975.player", "WARNING"):
            for _ in range(4):
                self.p.next()
            self.p.previous()
            self.play(2)
        self.assertEqual(self.eng.cmds(n), ["load"] * 6)
        self.assertTrue(all(a["keep_device"] for c, a in self.eng.calls[n:] if c == "load"))
        self.assertEqual({x["kept_device"] for x in self.log.items}, {True})
        self.assertEqual(self.eng.asked(), 1)
        self.assertEqual((self.p.want, self.eng.st, self.eng.dev_id), ("playing", "playing", 859))

    def test_new_number_reopens_before_play(self):
        """(a) 엔진이 쥔 번호(859)가 엔진이 지금 보는 번호(871)와 다르면 곡을 넣기 전에 open 을 다시 보낸다 — 한 번만."""
        self.replug()
        n = len(self.eng.calls)
        with self.assertLogs("1975.player", "WARNING") as cm:
            self.play(1)
        self.assertEqual(self.eng.cmds(n), ["open", "load"])
        self.assertEqual(self.eng.last("open"), {"device": "fake-px8"})
        self.assertIn("출력 장치 번호가 바뀌어(859 → 871, 장치를 다시 연결한 것으로 보임) 다시 엶: Px8 S2 USB", self.logs(cm))
        self.assertEqual((self.eng.dev_id, self.p.status["device"]["id"]), (871, "871"))
        self.assertEqual((self.p.current, self.p.want, self.eng.st, self.p.refused), (1, "playing", "playing", {}))
        n = len(self.eng.calls)
        self.p.next()
        self.p.next()
        self.assertEqual(self.eng.cmds(n), ["load", "load"], "다시 연 뒤에는 더 열지 않는다")

    def test_seen_number_alone_does_not_reopen(self):
        """(b) 서버가 보는 번호만 바뀌고 엔진 쪽은 그대로면 엔진에 한 번 물어보고 다시 열지 않는다."""
        self.play(1)
        n, asked = len(self.eng.calls), self.eng.asked()
        self.seen["fake-px8"] = 804
        self.play(2)
        self.p.next()
        self.assertEqual(self.eng.cmds(n), ["load", "load"])
        self.assertEqual(self.eng.asked() - asked, 1)

    def restarted(self) -> Player:
        """서버만 다시 켬: 엔진은 틀던 곡을 그대로 틀고, 새 서버가 대기열을 되살려 이어받는다."""
        p = Player(self.eng, lambda: "fake-px8", lambda t: None, transitions=self.log)
        self.wire(p)
        self.eng.ids = DeviceIds(self.eng.ask_devices)
        p.queue, p.keys, p.current, p._restored = [1, 2, 3, 4, 5], [11, 12, 13, 14, 15], 0, True
        p._refresh()
        self.assertEqual((p._opened, p.current, p.want), ("fake-px8", 0, "playing"))
        return p

    def test_restarted_server_keeps_device(self):
        """(나) 서버를 다시 켜 돌던 엔진에 붙었다. 새 서버가 보는 번호는 또 다르지만(117 → 804) 다시 열지 않는다."""
        self.seen["fake-px8"] = 804
        p = self.restarted()
        n = len(self.eng.calls)
        with self.assertNoLogs("1975.player", "WARNING"):
            p.next()
            p.next()
        self.assertEqual((self.eng.cmds(n), self.eng.asked(n)), (["load", "load"], 1))
        self.assertTrue(self.eng.last("load")["keep_device"])

    def test_restarted_server_finds_dead_number(self):
        """서버가 꺼진 사이 헤드폰을 껐다 켰다: 앞 번호를 모르는 새 서버도 엔진에 물어 알아보고 한 번만 연다."""
        self.replug()
        p = self.restarted()
        n = len(self.eng.calls)
        with self.assertLogs("1975.player", "WARNING"):
            p.next()
        p.next()
        self.assertEqual(self.eng.cmds(n), ["open", "load", "load"])

    def test_uid_missing_in_engine_answer(self):
        """다시 붙는 중이라 엔진의 devices 에 아직 그 uid 가 없으면 «모른다» — 먼저 틀어 보고, '!obj' 면 그때 다시 연다."""
        self.replug()
        self.eng.hidden = True
        n = len(self.eng.calls)
        with self.assertLogs("1975.player", "WARNING"):
            self.play(1)
        self.assertEqual(self.eng.cmds(n), ["load", "open", "load"])
        self.assertEqual((self.eng.dev_id, self.p.want, self.p.refused), (871, "playing", {}))

    def test_engine_cannot_answer_devices(self):
        """devices 를 거절하는 엔진(옛 판·오류)이면 번호를 맞춰 보지 않고 넣는다."""
        self.play(1)
        self.seen["fake-px8"] = 804
        self.eng.ids.ask = mock.Mock(side_effect=EngineError("모르는 명령: devices"))
        n = len(self.eng.calls)
        self.play(2)
        self.assertEqual(self.eng.cmds(n), ["load"])

    def test_bad_object_reopens_once_and_does_not_refuse(self):
        """(c) 번호를 맞춰 볼 수 없어(CoreAudio 읽기 실패) 옛 번호로 넣기가 '!obj' 로 거절되면, 나눠서 다시 하거나 곡을 못 트는 곡으로
        적지 않고 장치를 다시 열어 한 번 더 넣는다."""
        def broken(u):
            raise OSError("읽기 실패")
        self.p.find_uid = broken
        self.replug()
        n = len(self.eng.calls)
        with self.assertLogs("1975.player", "WARNING") as cm:
            self.play(1)
        self.assertEqual(self.eng.cmds(n), ["load", "open", "load"])
        self.assertEqual(self.eng.last("load")["paths"], [self.paths[1]])
        self.assertEqual(self.p.refused, {}, "장치 탓이지 곡 탓이 아니다")
        self.assertEqual((self.p.current, self.p.want, self.eng.st, self.eng.dev_id), (1, "playing", "playing", 871))
        self.assertIn("장치를 다시 열고 한 번 더 해 봅니다", self.logs(cm))
        self.assertIn("출력 장치를 다시 엶(재생 엔진이 장치를 쓰지 못함 '!obj'): Px8 S2 USB", self.logs(cm))
        self.assertNotIn("나눠서 다시 해 봅니다", self.logs(cm))

    def test_second_bad_object_is_reported_once(self):
        """(d) 다시 열어도 '!obj' 면 오류를 그대로 알리고 끝낸다(open 은 처음 것과 다시 연 것, 두 번뿐)."""
        self.eng.always_bad = True
        n = len(self.eng.calls)
        with self.assertRaises(PlayerError) as c, self.assertLogs("1975.player", "WARNING"):
            self.play(1)
        self.assertEqual(str(c.exception), f"재생을 시작하지 못했습니다: {BAD_OBJ}")
        self.assertEqual(self.eng.cmds(n), ["load", "open", "load"])
        self.assertEqual((self.p.refused, self.p.want), ({}, "stopped"))
        self.p.find_uid = None                         # 처음 open 부터(서버를 막 켬)
        self.p._opened = None
        n = len(self.eng.calls)
        with self.assertRaises(PlayerError), self.assertLogs("1975.player", "WARNING"):
            self.play(2)
        self.assertEqual(self.eng.cmds(n), ["open", "load", "open", "load"])
        self.assertEqual(self.p.refused, {})

    def test_device_missing(self):
        """(e) 장치가 빠졌으면(find_uid 가 None) open 을 보내지 않고 알린다. 다시 켜지면 새 번호로 연다."""
        self.p.next()                                  # 멀쩡할 때의 답(859)을 저장해 둔 채로 빠진다
        self.assertEqual(self.eng.asked(), 1)
        self.eng.ca_ids, self.seen = {}, {}
        n = len(self.eng.calls)
        with self.assertRaises(PlayerError) as c:
            self.play(1)
        self.assertEqual(str(c.exception), "출력 장치 «Px8 S2 USB»이(가) 연결되어 있지 않습니다(꺼졌거나 케이블이 빠졌을 수 있습니다)")
        self.assertEqual(self.eng.cmds(n), [])
        self.replug(seen=117)                          # 서버가 보는 번호가 우연히 전과 같아도 엔진에 다시 묻는다
        with self.assertLogs("1975.player", "WARNING"):
            self.play(1)
        self.assertEqual((self.eng.cmds(n), self.eng.dev_id), (["open", "load"], 871))

    def test_toggle_after_pause_reopens(self):
        """일시정지 → 헤드폰을 껐다 켬 → 재생: 엔진의 play 가 '!obj' 면 장치를 다시 열고 그 자리부터 다시 넣는다."""
        self.p.toggle()
        self.eng.pos = 40.0
        self.p._refresh()
        self.replug()
        n = len(self.eng.calls)
        with self.assertLogs("1975.player", "WARNING") as cm:
            self.p.toggle()
        self.assertEqual(self.eng.cmds(n), ["play", "open", "load"])
        self.assertEqual(self.eng.last("load"), {"paths": [self.paths[0]], "keep_device": True, "play": True, "start_sec": 40.0})
        self.assertIn("859 → 871", self.logs(cm))
        self.assertEqual((self.p.want, self.eng.st, self.p.refused), ("playing", "playing", {}))

    def test_jump_reopens(self):
        """엔진 대기열 안으로 jump 가 '!obj' 면 장치를 다시 열고 그 곡을 넣는다."""
        self.preload_next()
        self.replug()
        n = len(self.eng.calls)
        with self.assertLogs("1975.player", "WARNING"):
            self.p.next()
        self.assertEqual(self.eng.cmds(n), ["jump", "open", "load"])
        self.assertEqual(self.eng.last("load")["paths"], [self.paths[1]])
        self.assertEqual((self.p.current, self.p.want, self.p.refused), (1, "playing", {}))


class DeviceIdsMemo(unittest.TestCase):
    """engine.DeviceIds(0.5.10): 엔진에 devices 를 얼마나 자주 묻나, 엔진이 바쁠 때 기다리나."""

    def setUp(self):
        self.t = 100.0
        self.now = 859            # 엔진이 지금 보는 번호(None 이면 답에 그 uid 가 없다)
        self.asked = 0
        self.ids = DeviceIds(self.ask, clock=lambda: self.t)

    def ask(self, wait):
        self.asked += 1
        return [{"id": 90, "uid": "other"}, "꼴이 다른 것"] + ([{"id": self.now, "uid": "px8"}] if self.now else [])

    def moved(self, held="859", seen=117, **kw):
        return self.ids.moved_to("px8", {"uid": "px8", "id": held}, seen, **kw)

    def test_asks_once_until_something_changes(self):
        for _ in range(300):
            self.assertIsNone(self.moved())
            self.t += 1
        self.assertEqual(self.asked, 1)
        self.now = 871
        self.assertEqual([self.moved(seen=140) for _ in range(3)], [871] * 3, "서버가 보는 번호가 바뀌면 다시 묻는다")
        self.assertEqual(self.asked, 2)
        self.assertEqual([self.moved("871", 140) for _ in range(3)], [None] * 3, "엔진이 새 번호를 쥐면 다시 묻는다")
        self.assertEqual(self.asked, 3)

    def test_unknown_is_not_kept(self):
        """답에 uid 가 없으면(다시 붙는 중) 모른다 — RETRY 초 동안만 두고 다시 묻는다."""
        self.now = None
        self.assertEqual([self.moved(), self.moved()], [None, None])
        self.assertEqual(self.asked, 1)
        self.now = 871
        self.t += DeviceIds.RETRY
        self.assertEqual((self.moved(), self.asked), (871, 2))

    def test_error_is_unknown_and_retried(self):
        self.ids.ask = mock.Mock(side_effect=EngineDown("닿지 않음"))
        self.assertEqual([self.moved(), self.moved()], [None, None])
        self.assertEqual(self.ids.ask.call_count, 1)
        self.t += DeviceIds.RETRY
        self.moved()
        self.assertEqual(self.ids.ask.call_count, 2)

    def test_nothing_to_compare(self):
        self.assertIsNone(self.moved("fake"))
        self.assertIsNone(self.moved(seen=None))
        self.assertIsNone(self.ids.moved_to("px8", None, 117))
        self.assertEqual(self.asked, 0)

    def test_forget(self):
        self.moved()
        self.now = 871
        self.assertIsNone(self.moved())
        self.ids.forget()
        self.assertEqual(self.moved(), 871)

        def ask(wait):                       # 묻는 사이에 엔진이 새로 떴다: 그 답은 저장하지 않는다
            self.ids.forget()
            return [{"id": 859, "uid": "px8"}]
        self.ids.ask = ask
        self.ids.forget()
        self.assertIsNone(self.moved())
        self.ids.ask = self.ask
        self.assertEqual(self.moved(), 871)

    def test_many_screens_ask_once(self):
        """여러 화면이 한꺼번에 읽어도 한 번만 묻고, 기다린 쪽은 그 답을 쓴다."""
        go = threading.Event()

        def ask(wait):
            go.wait(5)
            self.now = 871
            return self.ask(wait)
        self.ids.ask = ask
        out = []
        th = [threading.Thread(target=lambda: out.append(self.moved(wait=5.0))) for _ in range(6)]
        for x in th:
            x.start()
        go.set()
        for x in th:
            x.join(10)
        self.assertEqual((out, self.asked), ([871] * 6, 1))

    def test_engine_object(self):
        """진짜 Engine 의 ids: 엔진이 다른 명령(open 은 몇 초)을 하는 동안 화면 읽기는 기다리지 않고, 엔진을 새로 띄우면 잊는다."""
        home = _util.tmpdir(self)
        eng = Engine(home, fake=True)
        eng._send = mock.Mock(side_effect=lambda obj, t: {"ok": True, "devices": self.ask(0), "status": {}})
        dev = {"uid": "px8", "id": "859"}
        with eng._lock:                                # 다른 스레드가 명령을 보내는 중인 것처럼
            t0 = time.monotonic()
            self.assertIsNone(eng.ids.moved_to("px8", dev, 117, wait=0.05))
            self.assertLess(time.monotonic() - t0, 1.0)
        eng._send.assert_not_called()
        self.now = 871
        self.assertEqual(eng.ids.moved_to("px8", dev, 117), 871, "바빠서 못 물은 것은 저장하지 않는다")
        self.assertEqual(eng._send.call_args.args[0], {"cmd": "devices"})
        self.assertIsNotNone(eng.ids._memo)
        eng.binary = Path(__file__)
        with mock.patch("app.engine.subprocess.Popen") as popen:
            popen.return_value.poll.return_value = None
            eng._spawn()
        self.assertIsNone(eng.ids._memo, "새 엔진이 보는 번호는 다시 묻는다")


if __name__ == "__main__":
    unittest.main()
