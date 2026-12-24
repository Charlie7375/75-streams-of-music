"""음량 재기(app/loudness.py, 0.5.15): ffmpeg 결과 읽기, 음반 값, 누를 때만 도는 뒷일, 이어 듣기의 크기 맞춰 고르기.

음량 맞추기(gain_for)와, 재생기가 곡마다의 이득을 엔진에 보내는 차례(가짜 엔진)도 여기서 본다.

진짜 ffmpeg 는 쓰지 않는다 — 결과 글을 흉내 내거나, ffmpeg 대신 작은 셸 스크립트를 띄운다.
"""
import os
import threading
import time
import unittest
from unittest import mock

import _util
from app import db, loudness, media, recommend
from app.player import Player
from test_player import _Base
from test_recommend import NOW, _DB

HEAD = """Input #0, flac, from 'x.flac':
  Metadata:
    comment         : I: -1.0 LUFS Peak: 9.9 dBFS
  Duration: 00:05:00.00, start: 0.000000, bitrate: 900 kb/s
"""
BODY = """[Parsed_ebur128_0 @ 0x7baac5c900] Summary:

  Integrated loudness:
    I:         {i} LUFS
    Threshold: -27.9 LUFS

  Loudness range:
    LRA:        {lra} LU
    Threshold: -38.0 LUFS
    LRA low:   -25.1 LUFS
    LRA high:  -14.1 LUFS

  True peak:
    Peak:       {peak} dBFS
[Parsed_drmeter_1 @ 0x7baac5c9c0] Channel 1: DR: 12.5
[Parsed_drmeter_1 @ 0x7baac5c9c0] Channel 2: DR: 12.9
[Parsed_drmeter_1 @ 0x7baac5c9c0] Overall DR: {dr}
"""


def report(i="-17.4", lra="11.0", peak="-0.4", dr="12.7286"):
    return HEAD + BODY.format(i=i, lra=lra, peak=peak, dr=dr)


class Parse(unittest.TestCase):
    def test_values(self):
        self.assertEqual(loudness.parse(report()), {"lufs": -17.4, "peak_dbtp": -0.4, "lra": 11.0, "dr": 12.7286, "error": None})
        self.assertEqual(loudness.parse(report(peak="1.2"))["peak_dbtp"], 1.2)

    def test_last_summary_wins(self):
        self.assertEqual(loudness.parse(report(i="-30.0") + report())["lufs"], -17.4)

    def test_silence_and_too_short(self):
        self.assertEqual(loudness.parse(report("-70.0", "0.0", "-inf", "nan")),
                         {"lufs": None, "peak_dbtp": None, "lra": None, "dr": None, "error": loudness.SILENT})
        self.assertEqual(loudness.parse(report("-70.0", "0.0", "-18.1", "nan"))["peak_dbtp"], -18.1)

    def test_unreadable(self):
        for bad in ("", HEAD, "[x] Summary:\n  nothing here"):
            with self.assertRaises(ValueError):
                loudness.parse(bad)


class _Loud(_DB):
    def setUp(self):
        super().setUp()
        self.addCleanup(self.finish)
        for k, v in (("IDLE", 0.05), ("TICK", 0.01)):
            p = mock.patch.object(loudness, k, v)
            p.start()
            self.addCleanup(p.stop)
        self.busy = ""

    def finish(self):
        loudness.shutdown()
        loudness._job.update(done=0, todo=0, error="", why="", started_at=None, finished_at=None)

    def album(self, aid, *a, **kw):
        ids = super().album(aid, *a, **kw)
        for t in db.rows("SELECT id, path FROM tracks WHERE album_id = ?", (aid,)):      # 훑기가 적는 mtime·size
            st = os.stat(t["path"])
            db.conn().execute("UPDATE tracks SET mtime = ?, size = ? WHERE id = ?", (st.st_mtime, st.st_size, t["id"]))
        db.conn().commit()
        return ids

    def put(self, tid, lufs=-17.0, peak=-0.5, dr=12.0, error=None):
        db.conn().execute("INSERT OR REPLACE INTO loudness SELECT path, mtime, size, ?, ?, 5.0, ?, 1.0, ? FROM tracks WHERE id = ?",
                          (lufs, peak, dr, error, tid))
        db.conn().commit()

    def start(self, run):
        return loudness.start(lambda: self.busy, run)

    def until(self, ok, what):
        end = time.monotonic() + 10
        while not ok():
            self.assertLess(time.monotonic(), end, what)
            time.sleep(0.005)

    def done(self):
        self.until(lambda: not loudness._job["running"], "끝나지 않음")
        return loudness.state()


class Values(_Loud):
    def test_track_and_stale(self):
        a, b = self.album(1, "Al", "X", plays=(0, 0))
        self.assertIsNone(loudness.track(a))
        self.put(a)
        self.assertEqual(loudness.track(a), {"lufs": -17.0, "peak": -0.5, "lra": 5.0, "dr": 12.0})
        self.assertEqual(list(loudness.tracks_of(1)), [a])
        self.assertEqual(loudness.state()["measured"], 1)
        db.conn().execute("UPDATE tracks SET mtime = mtime + 1 WHERE id = ?", (a,))      # 파일이 바뀌었다
        self.assertIsNone(loudness.track(a))
        self.assertEqual((loudness.state()["measured"], loudness.state()["left"]), (0, 2))

    def test_tag_dr_is_not_touched(self):
        a, = self.album(1, "Al", "X")
        db.conn().execute("UPDATE tracks SET dr = '9' WHERE id = ?", (a,))
        db.conn().commit()
        self.start(lambda *x: report())
        self.done()
        self.assertEqual(db.row("SELECT dr FROM tracks WHERE id = ?", (a,))["dr"], "9")
        self.assertEqual(loudness.track(a)["dr"], 12.7286)

    def test_album_is_duration_weighted_energy_mean(self):
        a, b = self.album(1, "Al", "X", plays=(0, 0))
        db.conn().execute("UPDATE tracks SET duration = 300 WHERE id = ?", (a,))
        self.put(a, -10.0, -1.0, 8.0)
        self.assertIsNone(loudness.album(1), "하나라도 재지 않았으면 없다")
        self.put(b, -20.0, 0.7, 14.0)
        # (300·10^-1 + 100·10^-2) / 400 = 0.0775 → −11.107
        self.assertEqual(loudness.album(1), {"lufs": -11.11, "peak": 0.7, "dr": 11.0})

    def test_album_with_silent_failed_or_unplayable_track(self):
        a, b, c = self.album(1, "Al", "X", plays=(0, 0, 0))
        self.put(a, -10.0)
        self.put(b, None, None, None, loudness.SILENT)
        self.put(c, None, None, None, "ffmpeg 오류 1")
        self.assertIsNone(loudness.album(1), "실패한 곡이 있으면 없다")
        db.conn().execute("UPDATE tracks SET codec = 'DSF' WHERE id = ?", (c,))
        self.assertEqual(loudness.album(1)["lufs"], -10.0, "소리 없는 곡은 빼고, 못 트는 형식은 보지 않는다")
        self.assertIsNone(loudness.album(None))


class Job(_Loud):
    def test_measures_only_what_is_left(self):
        a, b, c = self.album(1, "Al", "X", plays=(0, 0, 0))
        db.conn().execute("UPDATE tracks SET codec = 'MP3' WHERE id = ?", (c,))
        db.conn().commit()
        self.put(a)
        seen = []

        def run(path, timeout, cancel):
            seen.append((os.path.basename(path), timeout))
            return report()
        self.start(run)
        st = self.done()
        self.assertEqual(seen, [("1_2.flac", 100.0)], "이미 잰 곡과 못 트는 형식은 빼고, 기다리는 시간은 곡 길이만큼")
        self.assertEqual((st["total"], st["measured"], st["left"], st["failed"], st["why"]), (2, 2, 0, 0, "끝남"))

    def test_failure_is_stored_and_tried_again_next_time(self):
        a, b = self.album(1, "Al", "X", plays=(0, 0))
        self.start(lambda path, *x: "garbage" if path.endswith("1_1.flac") else report())
        st = self.done()
        self.assertEqual((st["measured"], st["failed"], st["left"]), (1, 1, 0))
        self.assertIn("요약이 없습니다", st["error"])
        self.assertIsNone(loudness.track(a))
        self.start(lambda *x: report())
        self.assertEqual(self.done()["failed"], 0)

    def test_missing_file_is_not_a_failure(self):
        a, = self.album(1, "Al", "X")
        os.unlink(db.row("SELECT path FROM tracks WHERE id = ?", (a,))["path"])
        self.start(lambda *x: report())
        st = self.done()
        self.assertEqual((st["failed"], st["left"]), (0, 1))
        self.assertIn("파일을 볼 수 없습니다", st["error"])

    def test_pauses_while_playing_and_resumes_by_itself(self):
        self.album(1, "Al", "X", plays=(0, 0))
        self.busy, n = "재생 중", []
        self.start(lambda *x: n.append(1) or report())
        self.until(lambda: loudness.state()["paused"] == "재생 중", "쉬지 않음")
        time.sleep(0.1)
        self.assertEqual(n, [])
        self.busy = ""
        self.assertEqual(self.done()["measured"], 2)

    def test_playback_starting_midway_drops_the_track(self):
        self.album(1, "Al", "X")
        tries = []

        def run(path, timeout, cancel):
            tries.append(1)
            if len(tries) == 1:
                self.busy = "재생 중"
            if cancel():
                raise loudness.Interrupted
            return report()
        self.start(run)
        self.until(lambda: loudness.state()["paused"], "쉬지 않음")
        self.assertEqual(loudness.state()["measured"], 0)
        self.busy = ""
        self.assertEqual((self.done()["measured"], len(tries)), (1, 2))

    def test_stop_and_resume(self):
        self.album(1, "Al", "X", plays=(0, 0, 0))
        gate = threading.Event()

        def run(path, timeout, cancel):
            if path.endswith("1_2.flac"):
                gate.set()
                while not cancel():
                    time.sleep(0.005)
                raise loudness.Interrupted
            return report()
        self.start(run)
        gate.wait(10)
        self.assertTrue(self.start(run)["running"], "도는 중에 또 눌러도 하나뿐이다")
        loudness.stop()
        st = self.done()
        self.assertEqual((st["measured"], st["left"], st["why"]), (1, 2, "멈춤"))
        self.start(lambda *x: report())
        self.assertEqual(self.done()["left"], 0)

    def test_no_ffmpeg(self):
        with mock.patch.object(media, "ffmpeg_path", return_value=None):
            st = loudness.state()
            self.assertEqual((st["ffmpeg"], st["why_off"]), (False, loudness.NO_FFMPEG))
            with self.assertRaises(ValueError):
                loudness.start(lambda: "")
        self.assertFalse(loudness.state()["running"])


class FakeProgram(_Loud):
    """ffmpeg 자리에 셸 스크립트를 두고 진짜로 띄운다: 명령 꼴·실패·시간 넘김·끼어들기."""

    def program(self, body):
        p = self.tmp / "ffmpeg"
        p.write_text("#!/bin/sh\n" + body, encoding="utf-8")
        p.chmod(0o755)
        m = mock.patch.object(media, "ffmpeg_path", return_value=str(p))
        m.start()
        self.addCleanup(m.stop)
        return {"path": str(self.tmp / "곡 1.flac"), "duration": 1.0, "title": "곡"}

    def test_command_and_result(self):
        (self.tmp / "out.txt").write_text(report(), encoding="utf-8")
        t = self.program(f"printf '%s\\n' \"$@\" > '{self.tmp}/args'\ncat '{self.tmp}/out.txt' >&2\n")
        (self.tmp / "곡 1.flac").write_bytes(b"x")
        with mock.patch.object(loudness.subprocess, "Popen", wraps=loudness.subprocess.Popen) as popen:
            self.assertEqual(loudness.measure(t)["lufs"], -17.4)
        self.assertEqual(popen.call_args.args[0][:4], ["/usr/bin/nice", "-n", "15", media.ffmpeg_path()], "배경 등급(taskpolicy)이 아니라 nice 로")
        args = (self.tmp / "args").read_text(encoding="utf-8").splitlines()
        self.assertEqual(args, ["-nostdin", "-hide_banner", "-i", t["path"], "-map", "0:a:0", "-af",
                                "ebur128=peak=true:framelog=quiet,drmeter", "-f", "null", "-"])

    def test_error_timeout_and_interrupt(self):
        t = self.program("echo 'x: Invalid data found' >&2\nexit 183\n")
        (self.tmp / "곡 1.flac").write_bytes(b"x")
        self.assertEqual(loudness.measure(t)["error"], "ffmpeg 오류 183: x: Invalid data found")
        self.program("exec sleep 30\n")
        t0 = time.monotonic()
        with mock.patch.object(loudness, "MIN_TIMEOUT", 0.1):
            self.assertIn("안에 끝나지 않았습니다", loudness.measure(t | {"duration": 0})["error"])
        db.conn().execute("DELETE FROM loudness")
        with self.assertRaises(loudness.Interrupted):
            loudness.measure(t, cancel=lambda: True)
        self.assertLess(time.monotonic() - t0, 10)
        self.assertEqual(db.rows("SELECT * FROM loudness"), [], "끼어든 곡은 적지 않는다")


class AutoplayLevel(_Loud):
    def test_prefers_similar_level_but_never_filters(self):
        self.album(1, "Seed Album", "Mira Solvang", plays=(12, 8))
        a, = self.album(2, "First Other", "Mira Solvang", plays=(0,))
        b, = self.album(3, "Second Other", "Mira Solvang", plays=(0,))
        self.album(9, "Just Ended", "Odd Person", plays=(0,), genre="Folk")
        base = recommend.autoplay_local([901], NOW, n=2)
        self.assertEqual(set(base), {a, b})
        far, near = base                                  # 재지 않았을 때 앞에 오는 음반을 크기가 먼 음반으로 둔다

        def again():
            db.conn().execute("DELETE FROM rec_seen")
            db.conn().commit()
            return recommend.autoplay_local([901], NOW, n=2)
        self.put(far, -9.0)
        self.put(near, -20.0)
        self.assertEqual(again(), base, "방금 끝난 음반을 재지 않았으면 그대로")
        self.put(901, -18.0)
        self.assertEqual(again(), [near, far], "크기가 비슷한 음반이 먼저, 먼 음반도 빼지 않는다")


class GainFor(_Loud):
    def test_only_lowers_to_target(self):
        a, b = self.album(1, "Al", "X", plays=(0, 0))
        t = {"id": a, "album_id": 1}
        self.assertEqual(loudness.gain_for(t), (0.0, False), "재지 않았으면 그대로")
        self.put(a, -11.8)
        self.assertEqual(loudness.gain_for(t), (-6.2, False), "음반을 다 재지 않았으면 곡 값")
        self.put(b, -11.8)
        self.assertEqual(loudness.gain_for(t), (-6.2, True))
        self.put(a, -18.0)
        self.put(b, -18.0)
        self.assertEqual(loudness.gain_for(t), (0.0, True))
        self.put(a, -25.0)
        self.put(b, -25.0)
        self.assertEqual(loudness.gain_for(t), (0.0, True), "작은 음반을 올리지 않는다")


class PlayerGains(_Base):
    """1·2번은 음반 1, 3번은 음반 2, 4·5번은 음반 3."""

    def setUp(self):
        super().setUp()
        for tid, aid in ((1, 1), (2, 1), (3, 2), (4, 3), (5, 3)):
            db.conn().execute("INSERT OR IGNORE INTO albums(id, key, title, album_artist) VALUES (?, ?, ?, ?)", (aid, f"k{aid}", f"al{aid}", "x"))
            db.conn().execute("UPDATE tracks SET album_id = ? WHERE id = ?", (aid, tid))
        db.conn().commit()
        self.on = True
        self.by_album = {1: (-6.2, True), 2: (0.0, True), 3: (-3.0, True)}
        self.p.gain_of = lambda t: self.by_album[t["album_id"]] if self.on else (0.0, True)

    def test_off_sends_the_same_commands_as_before(self):
        self.on = False
        self.play()
        self.preload_next()
        self.p.remove(1)
        for cmd in ("load", "enqueue", "replace_next"):
            self.assertFalse({"gains_db", "gain_db"} & set(self.eng.last(cmd)), cmd)

    def test_load_enqueue_and_replace_next_carry_gains(self):
        self.play()
        self.assertEqual(self.eng.last("load")["gains_db"], [-6.2])
        self.preload_next()
        self.assertEqual(self.eng.last("enqueue"), {"path": self.paths[1], "gain_db": -6.2})
        self.p.remove(1)
        self.assertNotIn("gains_db", self.eng.last("replace_next"), "음반 2 는 그대로")
        self.p.remove(1)
        self.assertEqual(self.eng.last("replace_next")["gains_db"], [-3.0])
        self.assertEqual(self.eng.g, [-6.2, -3.0])

    def test_change_takes_effect_from_the_next_load(self):
        self.play()
        self.on = False
        self.preload_next()
        self.assertEqual(self.eng.last("enqueue")["gain_db"], -6.2, "이어지는 같은 음반은 앞 곡과 같은 이득")
        self.eng.advance()
        self.p._refresh()
        self.preload_next()
        self.assertEqual(self.eng.last("enqueue"), {"path": self.paths[2]}, "다른 음반부터 새 설정")
        self.p.jump(0)                                        # 엔진에 옛 이득으로 남아 있는 곡: jump 가 아니라 새로 넣는다
        self.assertEqual(self.eng.cmds()[-1], "load")
        self.assertEqual(self.eng.last("load")["paths"], [self.paths[0]])
        self.assertNotIn("gains_db", self.eng.last("load"))

    def test_incomplete_album_uses_each_tracks_value(self):
        vals = {1: -4.0, 2: -1.0}
        self.p.gain_of = lambda t: (vals[t["id"]], False)
        self.play()
        self.preload_next()
        self.assertEqual(self.eng.g, [-4.0, -1.0])

    def test_adopts_the_gain_the_engine_already_has(self):
        self.play()
        self.on = False                                       # 서버를 다시 켜는 사이에 설정이 꺼졌다
        q = Player(self.eng, lambda: "fake-px8", lambda t: None)
        q.queue, q.keys, q.current, q._restored = [1, 2, 3], [901, 902, 903], 0, True
        q.gain_of = self.p.gain_of
        q._adopt(self.eng.status())
        self.eng.pos = 95.0
        q._refresh()
        self.assertEqual(self.eng.last("enqueue"), {"path": self.paths[1], "gain_db": -6.2}, "음반 안에서 크기가 바뀌지 않는다")

    def test_failing_measurement_never_stops_playback(self):
        def boom(t):
            raise RuntimeError("x")
        self.p.gain_of = boom
        with self.assertLogs("1975", "ERROR"):
            self.play()
        self.assertEqual((self.eng.st, self.eng.g), ("playing", [0.0]))


if __name__ == "__main__":
    unittest.main()
