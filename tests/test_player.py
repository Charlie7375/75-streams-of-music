"""재생 대기열 ↔ 엔진 2차 명령(0.3.0): jump · load keep_device · replace_next 의 거절(next_started · index_mismatch).
0.5.6: 출력 장치를 껐다 켜서 CoreAudio 장치 번호가 바뀌었을 때(엔진의 옛 번호는 '!obj') 다시 열기(DeviceNumberChanged).

진짜 엔진 대신 이 파일의 FakeEngine(파이썬, 프로세스 없음)이 엔진 0.2.0 의 답 꼴을 흉내 낸다 — 거절 상황을 마음대로 만들려고.
실제 엔진(가짜 장치)으로 도는 흐름은 test_smoke 가 본다. 소리·장치와는 상관없다.
"""
import unittest
from pathlib import Path

import _util
from app import db
from app.engine import EngineError
from app.player import LEAD, Player, PlayerError

BAD_OBJ = "CoreAudio 크기 읽기 실패 'nsr#' (560947818 '!obj')"      # 2026-12-20 server.log 의 실제 거절 글


class FakeEngine:
    fake = True

    def __init__(self, durs: dict):
        self.durs = durs
        self.calls: list[tuple[str, dict]] = []
        self.q: list[str] = []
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
        # 0.5.6: 가짜 CoreAudio 장치 번호(uid → 번호). open 하면 그때 번호를 쥔다(진짜 엔진처럼 uid 로 새로 찾는다).
        # 쥔 번호가 지금 번호와 다르면 장치를 쓰는 명령(load+play·play·pause·jump·seek)이 '!obj' 로 거절된다. 비어 있으면 번호 없음(예전 시험).
        self.ca_ids: dict[str, int] = {}
        self.dev_id = None
        self.always_bad = False             # 다시 열어도 '!obj'
        self.state_file = Path("/nonexistent/engine.state.json")

    # 엔진 명령 ------------------------------------------------------
    def call(self, cmd, timeout=10.0, **a):
        self.calls.append((cmd, a))
        return {"ok": True, **(getattr(self, "c_" + cmd)(**a) or {})}

    def _use_device(self):
        if self.always_bad or (self.dev_id is not None and self.ca_ids.get(self.dev) != self.dev_id):
            raise EngineError(BAD_OBJ)

    def c_open(self, device):
        self.dev = device
        self.dev_id = self.ca_ids.get(device)

    def c_load(self, paths, keep_device=False, play=False, start_sec=0.0):
        if play:
            self._use_device()
        kept = bool(keep_device and self.held and self.st in ("playing", "paused") and not self.released)
        self.q, self.i, self.pos = list(paths), 0, float(start_sec)
        if play:
            self.st, self.held = "playing", True
        elif kept:
            self.st = "paused"
        else:
            self.st, self.held = "stopped", False
        self.released = False
        return {"kept_device": kept, "state": self.st}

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

    def c_enqueue(self, path):
        self.q.append(path)

    def c_jump(self, index):
        self._use_device()
        if not 0 <= index < len(self.q):
            raise EngineError("jump: 대기열 밖")
        self.i, self.pos = index, 0.0
        return {"index": index, "state": self.st}

    def c_replace_next(self, paths, after_index=None):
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
        return {"current_index": self.i, "replaced": len(paths), "discarded_frames": 0, "queue": list(self.q)}

    def c_status(self):
        tr = ({"index": self.i, "path": self.q[self.i], "position_sec": self.pos, "duration_sec": self.durs[self.q[self.i]]}
              if self.q else None)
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
        self.q, self.st, self.held = [], "stopped", False

    # 시험 도우미 ----------------------------------------------------
    def advance(self):
        """곡이 끝나 엔진이 스스로 다음 곡으로 넘어간 것처럼."""
        self.i += 1
        self.pos = 0.0

    def cmds(self, since: int = 0) -> list[str]:
        return [c for c, _ in self.calls[since:] if c != "status"]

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
    """0.5.6(2026-12-20 실측): Px8 S2 가 밤사이 꺼졌다 켜지며 같은 uid 에 새 장치 번호(107 → 123)를 받았다. 서버는 uid 가 같아
    open 을 다시 보내지 않았고, 엔진은 죽은 107 을 써서 내장 음원 재생이 모두 '!obj' 로 거절됐다."""

    def setUp(self):
        super().setUp()
        self.eng.ca_ids = {"fake-px8": 107}
        self.p.find_uid = lambda u: self.eng.ca_ids.get(u)
        self.p.device_name = lambda: "Px8 S2 USB"
        self.play()                                    # open(107) → load
        self.p._refresh()
        self.assertEqual(self.p.status["device"]["id"], "107")

    def replug(self, new=123):
        """헤드폰을 껐다 켬: 같은 uid, 새 번호. 엔진은 옛 번호를 쥐고 있다."""
        self.eng.ca_ids["fake-px8"] = new

    def logs(self, cm) -> str:
        return "\n".join(cm.output)

    def test_new_number_reopens_before_play(self):
        """(a) 엔진이 쥔 번호(107)와 지금 번호(123)가 다르면 곡을 넣기 전에 open 을 다시 보낸다."""
        self.replug()
        n = len(self.eng.calls)
        with self.assertLogs("1975.player", "WARNING") as cm:
            self.play(1)
        self.assertEqual(self.eng.cmds(n), ["open", "load"])
        self.assertEqual(self.eng.last("open"), {"device": "fake-px8"})
        self.assertIn("출력 장치 번호가 바뀌어(107 → 123, 장치를 다시 연결한 것으로 보임) 다시 엶: Px8 S2 USB", self.logs(cm))
        self.assertEqual((self.eng.dev_id, self.p.status["device"]["id"]), (123, "123"))
        self.assertEqual((self.p.current, self.p.want, self.eng.st, self.p.refused), (1, "playing", "playing", {}))

    def test_same_number_does_not_reopen(self):
        """(b) 번호가 같으면 지금처럼 open 을 다시 보내지 않는다."""
        n = len(self.eng.calls)
        self.play(2)
        self.p.next()
        self.assertEqual(self.eng.cmds(n), ["load", "load"])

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
        self.assertEqual((self.p.current, self.p.want, self.eng.st, self.eng.dev_id), (1, "playing", "playing", 123))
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
        self.eng.ca_ids = {}
        n = len(self.eng.calls)
        with self.assertRaises(PlayerError) as c:
            self.play(1)
        self.assertEqual(str(c.exception), "출력 장치 «Px8 S2 USB»이(가) 연결되어 있지 않습니다(꺼졌거나 케이블이 빠졌을 수 있습니다)")
        self.assertEqual(self.eng.cmds(n), [])
        self.replug()
        with self.assertLogs("1975.player", "WARNING"):
            self.play(1)
        self.assertEqual((self.eng.cmds(n), self.eng.dev_id), (["open", "load"], 123))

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
        self.assertIn("107 → 123", self.logs(cm))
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


if __name__ == "__main__":
    unittest.main()
