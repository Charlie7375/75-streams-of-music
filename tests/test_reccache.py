"""추천을 바로 내기(0.5.20, app/reccache.py): 기억한 것을 바로 내고, 바뀌면 뒤에서 다시 고르고, 방금 한 일은 바로 보인다.

자료는 지어낸 것이다. 임시 DB 만 쓰고 뒤 스레드는 띄우지 않는다(refresh 를 직접 부른다). main 의 배선은 tests/_recommend_cases.py 가 본다.
"""
import threading
import unittest

from app import db, reccache, recommend
from test_recommend import _DB, DAY, NOW, am_row


class Keep(_DB):
    def setUp(self):
        super().setUp()
        self.now, self.built, self.extra = NOW, 0, ()
        self.album(1, "Seed Album", "Mira Solvang", plays=(9, 3))
        self.album(2, "Other Album", "Mira Solvang", artist="Mira Solvang, Tomas Vale")
        self.album(3, "Third Album", "Mira Solvang")
        self.album(4, "Vale Seed", "Tomas Vale", plays=(8,))
        self.album(5, "Vale Low", "Tomas Vale")
        recommend.save_am([am_row(1, "Harbour", "Lina Brook", "Glass", plays=30), am_row(2, "Low Tide", "Lina Brook", "North", plays=0),
                           am_row(3, "High Tide", "Lina Brook", "South", plays=0)], NOW)

        def make():
            self.built += 1
            return recommend.build(self.now, books=[], mark=False)
        self.keep = reccache.Keeper(make, extra=lambda: self.extra, clock=lambda: self.now)

    def ids(self, d):
        return sorted(it["id"] for s in d["sections"] for it in s["items"])

    def test_same_answer_without_building_again(self):
        plain = recommend.build(NOW, books=[], mark=False)
        a, b = self.keep.get(), self.keep.get()
        self.assertEqual((recommend.public(a), self.built), (recommend.public(plain), 1))
        self.assertEqual(self.ids(a), self.ids(b))
        self.assertIn("lib:2", self.ids(a))
        self.assertFalse(self.keep.refresh(asked=True), "바뀐 것이 없으면 다시 고르지 않는다(보인 것으로 센 것은 바뀐 것이 아니다)")
        self.assertEqual({r["shown"] for r in db.rows("SELECT shown FROM rec_seen")}, {1}, "거듭 보여도 한 번으로 센다")

    def test_skip_is_seen_at_once(self):
        self.keep.get()
        recommend.skip("lib:2", self.now)
        self.assertNotIn("lib:2", self.ids(self.keep.get()))
        self.assertEqual(self.built, 1, "다시 고르기를 기다리지 않았다")
        self.assertTrue(self.keep.refresh())
        self.assertNotIn("lib:2", self.ids(self.keep.get()))

    def test_just_played_is_left_out_at_once(self):
        self.assertIn("lib:2", self.ids(self.keep.get()))
        self.now += 60
        con = db.conn()
        con.execute("INSERT INTO plays(track_id, played_at) VALUES (201, ?)", (self.now,))
        con.execute("UPDATE tracks SET play_count = play_count + 1, last_played = ? WHERE id = 201", (self.now,))
        con.commit()
        self.assertNotIn("lib:2", self.ids(self.keep.get()))
        recommend.note_played("am:2", self.now)                                   # «끝나면 이어 듣기»가 튼 Apple Music 곡
        got = self.ids(self.keep.get())
        self.assertFalse({"lib:2", "am:2"} & set(got), got)
        self.assertIn("am:3", got)
        self.assertEqual(self.built, 1)
        self.assertTrue(self.keep.refresh(), "이어 틀어 준 것이 있으면 곧바로 다시 고른다")
        self.assertEqual(self.ids(self.keep.get()), got, "새로 골라도 거른 것과 같다")

    def test_other_disc_of_a_played_album_is_left_out(self):
        """같은 음반의 다른 디스크를 방금 들었으면 그 음반도 뺀다(새로 고를 때와 같은 규칙)."""
        self.album(6, "Third Album, Disc 2", "Mira Solvang")
        shown = {"lib:3", "lib:6"} & set(self.ids(self.keep.get()))
        self.assertEqual(len(shown), 1, "같은 음반은 하나만 보인다")
        other = 6 if shown == {"lib:3"} else 3
        self.now += 60
        db.conn().execute("INSERT INTO plays(track_id, played_at) VALUES (?, ?)", (other * 100 + 1, self.now))
        db.conn().commit()
        self.assertFalse({"lib:3", "lib:6"} & set(self.ids(self.keep.get())))
        self.assertEqual(self.built, 1)

    def test_listening_and_skipping_wait_for_the_interval(self):
        """들은 기록 · 넘긴 곡 · 어떻게 끝났나 · 사람 묶기: 뒤에서는 EVERY 초에 한 번까지, 화면이 물으면 곧바로."""
        con = db.conn()
        for sql in ("INSERT INTO plays(track_id, played_at) VALUES (101, 5)", "UPDATE plays SET ended = 'skip'",
                    "INSERT INTO skips(track_id, at) VALUES (201, 6)",
                    "INSERT INTO people_alias(alias_key, person_key, manual) VALUES ('a', 'b', 1)",
                    "UPDATE people_alias SET manual = 0"):
            self.keep.get()
            self.keep.refresh(asked=True)
            con.execute(sql)
            con.commit()
            self.assertFalse(self.keep.refresh(), sql)
            self.assertTrue(self.keep.refresh(asked=True), sql)

    def test_skipped_album_moves_back_like_a_fresh_build(self):
        """거듭 넘긴 음반(0.5.15): 화면이 물으면 뒤에서 다시 골라 뒤로 밀린다."""
        self.keep.get()
        for _ in range(recommend.TIRED_SKIPS):
            db.conn().execute("INSERT INTO skips(track_id, at) VALUES (201, ?)", (self.now,))
        db.conn().commit()
        self.assertTrue(self.keep.refresh(asked=True))
        self.assertEqual(recommend.public(self.keep.get()), recommend.public(recommend.build(self.now, books=[], mark=False)))

    def test_plays_wait_for_interval_but_library_does_not(self):
        self.keep.get()
        db.conn().execute("INSERT INTO plays(track_id, played_at) VALUES (101, ?)", (self.now,))
        db.conn().commit()
        self.now += reccache.EVERY - 1
        self.assertFalse(self.keep.refresh())
        self.now += 2
        self.assertTrue(self.keep.refresh())
        self.album(9, "New Album", "Mira Solvang")
        self.assertTrue(self.keep.refresh(), "보관함이 바뀌면 곧바로")
        recommend.save_am([am_row(1, "Harbour", "Lina Brook", "Glass", plays=30)], self.now)
        self.assertTrue(self.keep.refresh(), "Apple Music 보관함 요약이 바뀌면 곧바로")
        self.extra = (True,)
        self.assertTrue(self.keep.refresh(), "책·노트·설정이 바뀌면 곧바로")
        self.assertFalse(self.keep.refresh())
        self.now += reccache.MAX_AGE
        self.assertTrue(self.keep.refresh(), "바뀐 것이 없어도 한 시간마다")

    def test_renumbered_album_is_not_offered(self):
        """보관함을 다시 읽어 번호가 다른 음반으로 바뀌었거나 없어졌으면, 다시 고르기 전에도 엉뚱한 음반을 내지 않는다."""
        self.assertIn("lib:3", self.ids(self.keep.get()))
        con = db.conn()
        con.execute("UPDATE albums SET title = 'Quite Another' WHERE id = 3")
        con.execute("DELETE FROM albums WHERE id = 5")
        con.commit()
        self.assertFalse({"lib:3", "lib:5"} & set(self.ids(self.keep.get())))

    def test_next_counts_and_builds(self):
        a = self.keep.get()
        self.keep.next()
        self.assertEqual(self.built, 2, "«다른 추천»은 그 자리에서 새로 고른다")
        self.assertEqual({r["shown"] for r in db.rows("SELECT shown FROM rec_seen WHERE item = ?", (self.ids(a)[0],))}, {2})
        self.assertEqual(self.ids(self.keep.get()), self.ids(self.keep.shown), "그 뒤에 물으면 새로 고른 것이 그대로")
        self.assertEqual(self.built, 2)

    def test_shown_again_after_a_day_like_before(self):
        """하루 뒤에는 보인 횟수가 점수를 깎는다: 뒤에서 고른 것이 그때 새로 고른 것과 같다."""
        self.keep.get()
        self.now += DAY
        self.assertTrue(self.keep.refresh())
        self.assertEqual(recommend.public(self.keep.get()), recommend.public(recommend.build(self.now, books=[], mark=False)))

    def test_first_request_waits_for_the_running_build(self):
        gate, started = threading.Event(), threading.Event()
        real = self.keep.make

        def slow():
            started.set()
            gate.wait(5)
            return real()
        self.keep.make = slow
        t = threading.Thread(target=self.keep.refresh, daemon=True)
        t.start()
        started.wait(5)
        got = []
        g = threading.Thread(target=lambda: got.append(self.keep.get()), daemon=True)
        g.start()
        gate.set()
        t.join(5)
        g.join(5)
        self.assertEqual((len(got), self.built), (1, 1), "뒤에서 고르던 것을 기다려 한 번만 고른다")

    def test_same(self):
        a = [{"x": 1}]
        self.assertEqual(reccache.Same(a), reccache.Same([{"x": 1}]))
        self.assertNotEqual(reccache.Same(a), reccache.Same([]))
        o = object()
        self.assertEqual(reccache.Same(o), reccache.Same(o))
        self.assertNotEqual(reccache.Same(o), reccache.Same(object()))


class Memo(unittest.TestCase):
    def test_split_names_gives_a_fresh_list(self):
        a = recommend.split_names("A One, B Two & C Three")
        a.append("x")
        self.assertEqual(recommend.split_names("A One, B Two & C Three"), ["A One", "B Two", "C Three"])


if __name__ == "__main__":
    unittest.main()
