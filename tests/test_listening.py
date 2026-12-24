"""들은 기록(0.5.15): 실제로 들은 초(listened)·어떻게 끝났나(ended)·넘긴 곡(skips)과, 추천이 그것을 쓰는 방식.

엔진은 test_player 의 파이썬 FakeEngine(프로세스 없음, 소리 없음). 시계(player.clock)는 시험이 돌린다.
"""
import sqlite3
import time
import unittest

import _util
from app import db, recommend
from app.player import Player, record_play
from test_player import _Base
from test_recommend import NOW, _DB

DAY = 86400.0


class _Heard(_Base):
    def setUp(self):
        super().setUp()
        self.t = 1000.0
        self.auto_skipped = []
        self.p.on_played = lambda t: record_play(t, None, "")
        self.p.clock = lambda: self.t
        self.p.on_auto_skip = self.auto_skipped.append

    def listen(self, seconds, step=0.5):
        """seconds 초 동안 소리가 흐르고 감시가 step 초마다 돈다."""
        for _ in range(int(seconds / step)):
            self.t += step
            self.eng.pos += step
            self.p._refresh()

    def plays(self):
        self.p._flush_notes()
        return [tuple(r.values()) for r in db.rows("SELECT track_id, listened, length, ended, auto FROM plays ORDER BY id")]

    def skips(self):
        self.p._flush_notes()
        return [tuple(r.values()) for r in db.rows("SELECT track_id, listened, length, auto FROM skips ORDER BY id")]


class Listened(_Heard):
    def test_row_is_inserted_at_threshold_and_filled_when_left(self):
        self.play()
        self.listen(29)
        self.assertEqual(self.plays(), [])
        self.listen(2)
        self.assertEqual(self.plays(), [(1, None, 100.0, None, 0)], "세는 때는 예전과 같다(30초). 듣는 중에는 모름")
        self.listen(29)
        self.p.next()
        self.assertEqual(self.plays(), [(1, 60.0, 100.0, "skip", 0)])
        self.assertEqual(self.skips(), [], "«들었다»로 센 곡은 skips 에 넣지 않는다")

    def test_seek_does_not_inflate(self):
        self.play()
        self.listen(40)
        self.p.seek(90)
        self.listen(5)
        self.p.stop()
        self.assertEqual(self.plays(), [(1, 45.0, 100.0, "stop", 0)], "건너뛴 50초는 세지 않는다")

    def test_seek_back_counts_what_was_heard_again(self):
        self.play()
        self.listen(40)
        self.p.seek(10)
        self.listen(40)
        self.p.stop()
        self.assertEqual(self.plays()[0][1], 80.0)

    def test_position_jump_we_did_not_ask_for_is_not_listening(self):
        self.play()
        self.listen(40)
        self.eng.pos = 95.0            # 0.5초 사이에 55초를 갔다
        self.t += 0.5
        self.p._refresh()
        self.p.stop()
        self.assertEqual(self.plays()[0][1], 40.0)

    def test_paused_time_is_not_listening(self):
        self.play()
        self.listen(40)
        self.p.toggle()
        for _ in range(20):
            self.t += 1
            self.p._refresh()
        self.p.toggle()
        self.listen(10)
        self.p.stop()
        self.assertEqual(self.plays()[0][1], 50.0)

    def test_gapless_end(self):
        self.play()
        self.listen(99.5)
        self.eng.advance()             # 다음 감시 전에 곡이 넘어갔다
        self.eng.pos, self.t = 0.25, self.t + 0.75
        self.p._refresh()
        self.assertEqual(self.plays(), [(1, 100.0, 100.0, "end", 0)])
        self.listen(39.75, step=0.25)
        self.p.stop()
        self.assertEqual(self.plays()[1], (2, 40.0, 100.0, "stop", 0), "이어진 곡은 처음부터 센다")

    def test_queue_end(self):
        self.play(4)
        self.listen(99.5)
        self.eng.c_status_orig, notes = self.eng.c_status, ["대기열 끝"]
        self.eng.st, self.eng.i, self.eng.pos = "stopped", 0, 0.0
        self.eng.c_status = lambda: {"status": self.eng.c_status_orig()["status"] | {"notes": notes}}
        self.t += 0.6
        self.p._refresh()
        self.assertEqual(self.plays(), [(5, 100.0, 100.0, "end", 0)])

    def test_new_queue_and_shutdown_are_stop(self):
        self.play()
        self.listen(40)
        self.p.play_tracks([3])
        self.assertEqual(self.plays(), [(1, 40.0, 100.0, "stop", 0)])
        self.listen(35)
        self.p.shutdown()
        self.assertEqual(self.plays()[1], (3, 35.0, 100.0, "stop", 0))
        self.assertEqual(self.skips(), [])

    def test_stop_then_play_again_continues_the_same_row(self):
        self.play()
        self.listen(40)
        self.p.stop()
        self.p.toggle()                # 같은 곡을 다시 튼다(엔진에 그대로 있다)
        self.listen(20)
        self.p.next()
        self.assertEqual(self.plays(), [(1, 60.0, 100.0, "skip", 0)])

    def test_replaying_the_same_track_is_not_a_skip(self):
        self.play()
        self.listen(10)
        self.p.jump(0)
        self.assertEqual((self.plays(), self.skips()), ([], []))


class Skips(_Heard):
    def test_next_before_threshold(self):
        self.play()
        self.listen(10)
        self.p.next()
        self.assertEqual((self.plays(), self.skips()), ([], [(1, 10.0, 100.0, 0)]))
        self.listen(2)
        self.p.previous()
        self.assertEqual(self.skips()[1], (2, 2.0, 100.0, 0))

    def test_jumped_over_tracks_and_stop_are_not_skips(self):
        self.play()
        self.listen(10)
        self.p.jump(4)
        self.assertEqual([s[0] for s in self.skips()], [1], "건너뛴 2~4번째 곡은 소리가 난 적이 없다")
        self.listen(5)
        self.p.stop()
        self.assertEqual([s[0] for s in self.skips()], [1])

    def test_never_sounded(self):
        self.play()
        self.p.next()                  # 소리가 나기도 전에
        self.assertEqual(self.skips(), [])

    def test_paused_track_left_before_threshold(self):
        self.play()
        self.listen(10)
        self.p.toggle()
        self.p.next()
        self.assertEqual(self.skips(), [], "소리가 나는 동안 넘긴 것만")

    def test_auto_appended_track(self):
        self.p.on_queue_end = lambda done: [4, 5]
        self.p.play_tracks([1])
        self.listen(40)
        self.assertTrue(self.p._continue_after_end())
        self.listen(5)
        self.p.next()
        self.listen(40)
        self.p.jump(1)
        self.assertEqual(self.skips(), [(4, 5.0, 100.0, 1)])
        self.assertEqual([(r[0], r[4]) for r in self.plays()], [(1, 0), (5, 1)])
        self.assertEqual(self.auto_skipped, [4, 5], "이어 튼 곡을 넘긴 것만 알린다")

    def test_auto_mark_survives_restart(self):
        state = _util.tmpdir(self) / "queue.json"
        self.p.state_path = state
        self.p.on_queue_end = lambda done: [4]
        self.p.play_tracks([1])
        self.p._continue_after_end()
        self.p._save_state(force=True)
        q = Player(self.eng, lambda: "fake-px8", lambda t: None, state_path=state)
        q._load_state()
        self.assertEqual([k in q._auto for k in q.keys], [False, True])


class OldDatabase(unittest.TestCase):
    def test_columns_are_added_and_old_rows_stay_null(self):
        path = _util.tmpdir(self) / "library.db"
        con = sqlite3.connect(path)
        con.executescript("CREATE TABLE tracks (id INTEGER PRIMARY KEY, path TEXT, album_id INTEGER);"
                          "CREATE TABLE plays (id INTEGER PRIMARY KEY, track_id INTEGER, played_at REAL NOT NULL);"
                          "INSERT INTO plays(track_id, played_at) VALUES (1, 5.0);")
        con.close()
        for _ in range(2):             # 두 번 켜도 같다
            _util.fresh_db(path)
            self.assertEqual(db.rows("SELECT * FROM plays"),
                             [{"id": 1, "track_id": 1, "played_at": 5.0, "listened": None, "length": None, "ended": None, "auto": None}])
        self.assertEqual(db.rows("SELECT * FROM skips"), [])


class RecommendUsesIt(_DB):
    def setUp(self):
        super().setUp()
        self.album(1, "Seed Album", "Mira Solvang", plays=(12, 8))
        self.album(2, "Tired Mira", "Mira Solvang", plays=(0, 0))
        self.album(4, "Neighbour", "Odd Person", plays=(0,))

    def left(self, tid, days, ended=None):
        if ended is None:
            db.conn().execute("INSERT INTO skips(track_id, at) VALUES (?, ?)", (tid, NOW - days * DAY))
        else:
            db.conn().execute("INSERT INTO plays(track_id, played_at, ended) VALUES (?, ?, ?)", (tid, NOW - days * DAY, ended))
        db.conn().commit()

    def order(self):
        d = recommend.build(NOW, am=[], books=[], kinds=("lib", "people"), mark=False)
        return [it["play"]["album"] for it in self.items(d, "lib")]

    def test_tired_album_goes_last_and_is_not_auto_played(self):
        self.assertEqual(self.order(), [2, 4])
        self.left(201, 20)
        self.assertEqual(self.order(), [2, 4], "한 번 넘긴 것은 그대로")
        self.left(202, 30, "skip")
        self.assertEqual(self.order(), [4, 2])
        self.assertEqual(recommend.autoplay_local([101], NOW, n=3), [401])

    def test_played_to_the_end_or_long_ago(self):
        self.left(201, 20)
        self.left(202, 100)
        self.assertEqual(self.order(), [2, 4], "90일이 지난 것은 세지 않는다")
        self.left(202, 21)
        self.left(201, 30, "end")
        self.assertEqual(self.order(), [2, 4], "끝까지 들은 적이 있다")

    def test_skipping_an_auto_track_is_like_pressing_skip(self):
        self.assertEqual(recommend.autoplay_local([101], NOW, n=1), [201])
        recommend.skip_auto(201, NOW)
        self.assertEqual(recommend.seen_rows()["lib:2"]["skipped_at"], NOW)
        recommend._auto_items[401] = "book:abc"
        self.addCleanup(recommend._auto_items.clear)
        recommend.skip_auto(401, NOW)
        self.assertEqual({k for k, v in recommend.seen_rows().items() if v["skipped_at"]}, {"lib:2", "lib:4", "book:abc"})


if __name__ == "__main__":
    unittest.main()
