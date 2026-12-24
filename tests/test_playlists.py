"""나만의 재생목록(0.5.16, app/playlists.py): 목록 표, 지금 곡 찾기, 토막 짜기, 진행(내 음반 ↔ Apple Music).

진짜 Music 앱 대신 app/amfake.py 의 FakeMusic(가짜 시계), 진짜 재생 엔진 대신 test_recommend 의 EndEngine 을 쓴다. 임시 DB 만 쓴다.
main.py 의 배선(API·기본 출력·장치 놓기)은 test_smoke 가 가짜 서버로 본다.
"""
import random
import sqlite3
import time
import unittest
import unittest.mock
from collections import Counter

import _util
from app import amfake, db, playlists, recommend, scanner
from app.player import Player
from test_player import Log
from test_recommend import EndEngine

KIND, KOLN = ["7001", "7002", "7003"], ["7004", "7005", "7006"]


class NeedDefault(Exception):
    def __init__(self):
        super().__init__("409")
        self.detail = {"need_default": {"ok": False}, "text": "macOS 기본 출력이 다릅니다"}


class _Lists(unittest.TestCase):
    def setUp(self):
        self.tmp = _util.tmpdir(self)
        _util.fresh_db(self.tmp / "library.db")
        con = db.conn()
        self.paths = {}
        for aid, title in ((1, "First"), (2, "Second")):
            con.execute("INSERT INTO albums(id, key, title, album_artist) VALUES (?,?,?,?)", (aid, f"G/Mira Solvang/{title}", title, "Mira Solvang"))
        for tid, name, aid, codec in ((1, "A", 1, "FLAC"), (2, "B", 1, "FLAC"), (3, "C", 2, "ALAC"), (4, "D", 2, "DSD"), (5, "E", 2, "FLAC")):
            p = self.tmp / f"{name}.flac"
            p.write_bytes(b"")
            self.paths[tid] = str(p)
            con.execute("INSERT INTO tracks(id, path, album_id, disc, track_no, title, artist, codec, duration, sample_rate, bit_depth) "
                        "VALUES (?,?,?,?,?,?,?,?,?,?,?)", (tid, str(p), aid, 1, tid, name, "Mira Solvang", codec, 100.0, 44100, 16))
        con.commit()
        self.eng = EndEngine({p: 100.0 for p in self.paths.values()})
        self.p = Player(self.eng, lambda: "fake-px8", lambda t: None, transitions=Log())
        self.t = [0.0]
        self.fm = amfake.FakeMusic(clock=lambda: self.t[0])
        self.am_on = True

    def make(self, *specs, name="밤"):
        """specs: 내 음반 곡 번호(int)나 Apple Music 곡 번호(str)를 차례대로. (재생목록 번호, 항목 번호들)을 준다."""
        pid = playlists.create(name)["id"]
        for s in specs:
            if isinstance(s, int):
                playlists.add_local(pid, [s], lambda t: None)
            else:
                playlists.add_am(pid, self.fm.tracks_info([s]))
        return pid, [r["id"] for r in playlists.rows(pid)]

    def resolve(self, items):
        return playlists.resolve(items, self.p.why_not, self.am_on)

    def snap(self, at=None):
        recommend.save_am(self.fm.library_snapshot(), at if at is not None else time.time() + 60)


class Storage(_Lists):
    def names(self, pid):
        return [i["title"] for i in self.resolve(playlists.rows(pid))]

    def test_create_rename_delete(self):
        a = playlists.create("  밤에   듣기 ")
        self.assertEqual(a["name"], "밤에 듣기")
        self.assertEqual(playlists.create("밤에 듣기")["name"], "밤에 듣기", "같은 이름이 있어도 된다")
        for bad in ("", "   ", None, 3, "가" * 81):
            with self.assertRaises(playlists.Bad):
                playlists.create(bad)
        playlists.create("가" * 80)
        playlists.add_local(a["id"], [1, 2], lambda t: None)
        self.assertEqual(playlists.rename(a["id"], "아침")["name"], "아침")
        self.assertEqual(self.names(a["id"]), ["A", "B"], "이름을 바꿔도 곡은 그대로")
        playlists.delete(a["id"])
        self.assertEqual(db.rows("SELECT * FROM playlist_items"), [])
        for fn in (playlists.get, playlists.delete, lambda i: playlists.rename(i, "x"), lambda i: playlists.add_local(i, [1], lambda t: None)):
            with self.assertRaises(playlists.Missing):
                fn(a["id"])

    def test_add_keeps_order_and_refuses_with_reason(self):
        pid = playlists.create("섞음")["id"]
        r = playlists.add_local(pid, [2, 1, 4, 99, 2], lambda t: self.p.why_not(t, check_file=False))
        self.assertEqual(r["added"], 3)
        self.assertEqual([x["title"] for x in r["refused"]], ["D", ""])
        self.assertIn("DSD", r["refused"][0]["why"])
        r = playlists.add_am(pid, self.fm.tracks_info(["7004", "7001"]), missing=["9999"])
        self.assertEqual((r["added"], len(r["refused"])), (2, 1))
        rows = playlists.rows(pid)
        self.assertEqual([x["pos"] for x in rows], [0, 1, 2, 3, 4])
        self.assertEqual(self.names(pid), ["B", "A", "B", "Part I", "So What"], "같은 곡이 두 번 들어가도 된다")
        self.assertEqual((rows[3]["am_id"], rows[3]["album"], rows[3]["duration"]), ("7004", "The Köln Concert", 1560.0))

    def test_listing(self):
        pid, _ = self.make(1, 2, 3, "7001", "7002", "7004")
        empty = playlists.create("빈 것")["id"]
        a, b = playlists.listing()
        self.assertEqual((a["id"], a["count"], a["covers"]), (empty, 0, []), "최근에 바꾼 것부터")
        self.assertEqual((b["id"], b["count"], b["local"], b["am"], b["duration"]), (pid, 6, 3, 3, 300.0 + 545 + 589 + 1560))
        self.assertEqual(b["covers"], ["/api/art/album/1?size=400", "/api/art/album/2?size=400", "/api/applemusic/art?id=7001",
                                       "/api/applemusic/art?id=7004"], "앨범마다 한 장, 네 장까지")
        self.assertEqual(len(playlists.listing(am_on=False)[1]["covers"]), 2)

    def test_reorder_and_remove(self):
        pid, ids = self.make(1, 2, 3)
        playlists.reorder(pid, [ids[2], ids[0], ids[1]])
        self.assertEqual(self.names(pid), ["C", "A", "B"])
        for bad in ([ids[0], ids[1]], [*ids, ids[0]], [ids[0], ids[1], 999]):
            with self.assertRaises(playlists.Refused):
                playlists.reorder(pid, bad)
        for bad in (None, "abc", [str(i) for i in ids], [True, *ids[1:]]):
            with self.assertRaises(playlists.Bad):
                playlists.reorder(pid, bad)
        playlists.remove(pid, ids[0])
        self.assertEqual(self.names(pid), ["C", "B"])
        with self.assertRaises(playlists.Missing):
            playlists.remove(pid, ids[0])
        playlists.add_local(pid, [5], lambda t: None)
        self.assertEqual(self.names(pid), ["C", "B", "E"])

    def test_local_track_is_found_by_path(self):
        pid, _ = self.make(1)
        con = db.conn()
        con.execute("DELETE FROM tracks WHERE id = 1")
        got = self.resolve(playlists.rows(pid))[0]
        self.assertEqual((got["playable"], got["why_not"], got["title"], got["track_id"]), (False, playlists.GONE_LOCAL, "A", None))
        con.execute("INSERT INTO tracks(id, path, album_id, title, codec, duration) VALUES (77, ?, 2, 'A 다시', 'FLAC', 90)", (self.paths[1],))
        con.commit()
        got = self.resolve(playlists.rows(pid))[0]
        self.assertEqual((got["playable"], got["track_id"], got["album_id"], got["title"]), (True, 77, 2, "A 다시"))
        (self.tmp / "A.flac").unlink()
        self.assertIn("파일이 없습니다", self.resolve(playlists.rows(pid))[0]["why_not"])

    def test_moved_file_keeps_its_place(self):
        """scanner: 옮기기만 한 곡은 재생목록의 경로도 따라간다."""
        pid, _ = self.make(1, 2)
        con = db.conn()
        new = str(self.tmp / "moved" / "A.flac")
        con.execute("INSERT INTO tracks(id, path, title, codec) VALUES (78, ?, 'A', 'FLAC')", (new,))
        scanner._carry_lists(con, {self.paths[1]: (10, 1)}, {new: (10, 78)})
        con.commit()
        self.assertEqual([r["path"] for r in playlists.rows(pid)], [new, self.paths[2]])

    def test_am_track_is_found_again(self):
        pid, _ = self.make("7001", "7004")
        am = lambda: [(i["am_id"], i["playable"]) for i in self.resolve(playlists.rows(pid))]      # noqa: E731
        self.assertEqual(am(), [("7001", True), ("7004", True)], "보관함 요약이 아직 없으면 적힌 번호를 믿는다")
        rows = self.fm.library_snapshot()
        swap = {"7001": "8001", "7004": "7001"}             # 보관함을 새로 만들어 번호가 바뀜: 7001 은 이제 다른 곡이다
        recommend.save_am([r | {"id": swap.get(r["id"], r["id"])} for r in rows], time.time() + 60)
        self.assertEqual(am(), [("8001", True), ("7001", True)])
        self.assertEqual([r["am_id"] for r in playlists.rows(pid)], ["8001", "7001"], "찾은 번호를 적어 둔다")
        recommend.save_am([r for r in rows if r["title"] != "So What"], time.time() + 60)
        got = self.resolve(playlists.rows(pid))
        self.assertEqual([(g["playable"], g["why_not"]) for g in got], [(False, playlists.GONE_AM), (True, None)])
        self.am_on = False
        self.assertEqual({i["why_not"] for i in self.resolve(playlists.rows(pid))}, {playlists.AM_OFF})

    def test_am_track_added_after_the_snapshot_is_trusted(self):
        recommend.save_am([r for r in self.fm.library_snapshot() if r["id"] != "7001"], time.time() - 3600)
        pid, _ = self.make("7001")
        self.assertTrue(self.resolve(playlists.rows(pid))[0]["playable"], "요약이 담은 때보다 오래됐다")

    def test_old_database_gets_the_tables(self):
        path = self.tmp / "old.db"
        con = sqlite3.connect(path)
        con.execute("CREATE TABLE library_meta (key TEXT PRIMARY KEY, value TEXT)")
        con.commit()
        con.close()
        _util.fresh_db(path)
        self.assertEqual(playlists.listing(), [])


class _Rig(_Lists):
    """진행 + 진짜 Player + 가짜 엔진 + 가짜 Music + 진짜 EndWatch. main.py 의 _list_* 를 줄여 옮긴 Ports."""

    def setUp(self):
        super().setUp()
        self.source = "library"
        self.default_ok = True
        self.am_error = None
        self.keeps = []
        self.ended = 0
        self.jobs = []
        self.halts = 0
        self.rec_local, self.rec_am = [], []
        self.w = recommend.EndWatch(self.fm, lambda: False, lambda just: self.rec_am.append(just), lambda it: False, clock=lambda: self.t[0],
                                    base=lambda: self.source == "applemusic")
        self.c = self.conductor()
        self.p.on_queue_end = self.queue_end

    def conductor(self):
        ports = playlists.Ports(self.resolve, self.start_local, self.start_am, self.holds, self.p.current_key,
                                lambda: self.p.next_id() is not None, self.fm.now, self.halt, self.release, self.end)
        c = playlists.Conductor(ports, self.tmp / "run.json", clock=lambda: self.t[0], spawn=self.jobs.append, rng=random.Random(7))
        self.w.follow = c
        return c

    def lib_take(self):
        self.source = "library"
        self.w.disarm()
        self.fm.command("pause")

    def start_local(self, ids, seg, keep):
        self.keeps.append(keep)
        self.lib_take()
        return {"keys": self.p.play_tracks(ids, 0, owner=seg), "note": None}

    def start_am(self, ids, seg):
        if not self.default_ok:
            raise NeedDefault()
        self.p.stop()
        self.source = "applemusic"
        self.w.disarm()
        if self.am_error:
            raise self.am_error
        r = self.fm.play_queue(ids)
        self.w.arm(seg)
        return {"ids": r["ids"], "note": None}

    def holds(self, seg):
        return self.p.owner is seg and self.source != "applemusic" if seg.kind == "local" else self.w.owner is seg and self.source == "applemusic"

    def halt(self):
        self.halts += 1
        self.p.stop()
        self.w.disarm()
        self.fm.command("pause")

    def release(self, seg):
        self.p.release(seg)
        self.w.release(seg)

    def end(self):
        self.ended += 1

    def queue_end(self, done):
        if self.c.over(self.p.owner):
            return []
        self.rec_local.append(done)
        return []

    # 도우미
    def work(self):
        while self.jobs:
            self.jobs.pop(0)()

    def local_ends(self, work=True):
        """엔진이 지금 대기열을 끝까지 틀었다."""
        self.p.current = len(self.p.queue) - 1
        self.eng.finish()
        self.p._refresh()
        if work:
            self.work()

    def am_ticks(self, seconds, work=True):
        for _ in range(int(seconds)):
            self.t[0] += 1
            self.w.tick()
            if work:
                self.work()

    def am_ends(self):
        """지금 곡의 끝 가까이로 옮긴 뒤 끝까지."""
        self.am_ticks(2)
        n = self.fm.now()
        self.fm.seek(n["length"] - 4)
        self.w.touch(seek=n["length"] - 4)
        self.am_ticks(6)

    def queues(self):
        return [c[1] for c in self.fm.calls if c[0] == "play_queue"]

    def pos(self):
        v = self.c.view()
        return v and (v["index"], v["total"])


class Segments(_Rig):
    def seg(self, *specs, pos=0):
        pid, ids = self.make(*specs)
        run = playlists.Run(pid, "x", playlists.rows(pid))
        s = self.c.build(run, pos)
        return s and (s.kind, s.ids, s.at, s.end)

    def test_same_kind_runs(self):
        self.assertEqual(self.seg(1, 2, "7001", 3), ("local", [1, 2], [0, 1], 2))
        self.assertEqual(self.seg(1, 2, "7001", 3, pos=2), ("am", ["7001"], [2], 3))
        self.assertEqual(self.seg("7001", "7004"), ("am", ["7001", "7004"], [0, 1], 2))
        self.assertIsNone(self.seg(1, 2, pos=2))

    def test_unplayable_are_skipped_and_do_not_split(self):
        self.assertEqual(self.seg(1, 4, 2, "7001"), ("local", [1, 2], [0, 2], 3))
        self.am_on = False
        self.assertEqual(self.seg(1, "7001", 2), ("local", [1, 2], [0, 2], 3), "Apple Music 을 끄면 내 음반끼리 이어진다")
        self.assertIsNone(self.seg(4, "7001"))

    def test_long_am_segment_is_cut(self):
        with unittest.mock.patch.object(playlists, "AM_SEG_MAX", 2):
            self.assertEqual(self.seg("7001", "7002", "7003", 1), ("am", ["7001", "7002"], [0, 1], 2))
            self.assertEqual(self.seg("7001", "7002", "7003", 1, pos=2), ("am", ["7003"], [2], 3))


class Conducting(_Rig):
    def test_local_to_am_to_local_and_end(self):
        pid, ids = self.make(1, 2, "7001", "7004", 3)
        self.c.play(pid)
        self.assertEqual((self.p.queue, self.p.want, self.pos()), ([1, 2], "playing", (1, 5)))
        self.p.next()
        self.assertEqual(self.pos(), (2, 5))
        self.local_ends(work=False)
        v = self.c.view()
        self.assertEqual((v["starting"], v["index"], v["item_id"]), (True, 3, ids[2]), "다음 토막으로 가는 중")
        self.assertEqual(self.p.want, "stopped")
        self.work()
        self.assertEqual(self.queues(), [["7001", "7004"]], "앨범이 달라도 한 토막에 담는다")
        self.assertEqual((self.source, self.pos(), self.c.view()["starting"]), ("applemusic", (3, 5), False))
        self.fm.command("next")
        self.am_ticks(2)
        self.assertEqual(self.pos(), (4, 5))
        self.am_ends()
        self.assertEqual((self.source, self.p.queue, self.p.want, self.pos()), ("library", [3], "playing", (5, 5)))
        self.assertIs(self.c.view()["next"], False)
        self.assertEqual(self.keeps, [True, True], "Apple Music 곡이 있는 재생목록은 기본 출력 되돌리기를 미룬다")
        self.assertEqual((self.rec_local, self.ended), ([], 0))
        self.local_ends()
        self.assertIsNone(self.c.view())
        self.assertEqual(self.rec_local, [[3]], "다 끝난 뒤에야 추천 이어 듣기 차례")
        self.assertEqual((self.ended, self.halts), (1, 0))
        self.assertFalse((self.tmp / "run.json").exists())

    def test_am_end_of_run_gives_recommendation_its_turn(self):
        pid, _ = self.make(1, "7001")
        self.c.play(pid)
        self.local_ends()
        self.w.enabled = lambda: True
        self.am_ends()
        self.assertEqual(self.rec_am, ["7001"])
        self.assertIsNone(self.c.view())
        self.assertFalse(self.w.armed)

    def test_repeat(self):
        pid, _ = self.make(1, "7001")
        with self.assertRaises(playlists.Refused):
            self.c.set_repeat(True)
        self.c.play(pid)
        self.c.set_repeat(True)
        self.local_ends()
        self.am_ends()
        self.assertEqual((self.p.queue, self.p.want, self.pos()), ([1], "playing", (1, 2)), "끝나면 첫 곡부터")
        self.assertEqual((self.rec_local, self.rec_am), ([], []))
        self.c.play(pid)
        self.assertTrue(self.c.view()["repeat"], "같은 재생목록을 다시 틀면 반복은 그대로")
        self.c.set_repeat(False)
        self.local_ends()
        self.am_ends()
        self.assertIsNone(self.c.view())

    def test_repeat_of_one_am_segment(self):
        pid, _ = self.make("7001", "7002")
        self.c.play(pid)
        self.c.set_repeat(True)
        self.fm.command("next")
        self.am_ends()
        self.assertEqual(self.queues(), [["7001", "7002"]] * 2)
        self.assertEqual(self.pos(), (1, 2))

    def test_from_item_and_shuffle(self):
        pid, ids = self.make(1, 2, "7001", 4)
        self.c.play(pid, from_item=ids[2])
        self.assertEqual((self.queues(), self.pos()), ([["7001"]], (3, 4)))
        with self.assertRaisesRegex(playlists.Refused, "DSD"):
            self.c.play(pid, from_item=ids[3])
        with self.assertRaises(playlists.Missing):
            self.c.play(pid, from_item=999)
        self.assertEqual(self.pos(), (3, 4), "틀지 못한 요청은 나오던 진행을 건드리지 않는다")
        self.c.play(pid, from_item=ids[1], shuffle=True)
        order = [r["id"] for r in self.c.run.order]
        self.assertEqual((order[0], Counter(order), self.pos()), (ids[1], Counter(ids), (1, 4)))
        playlists.remove(pid, ids[0])
        self.assertEqual([r["id"] for r in self.c.run.order], order, "나오는 중에 고쳐도 진행 차례는 그대로")
        self.assertTrue(self.c.view()["shuffle"])

    def test_empty_and_unplayable(self):
        pid = playlists.create("빈 것")["id"]
        with self.assertRaisesRegex(playlists.Refused, "빈 재생목록"):
            self.c.play(pid)
        pid, _ = self.make(4)
        with self.assertRaisesRegex(playlists.Refused, "틀 수 있는 곡이 없습니다: DSD"):
            self.c.play(pid)
        self.assertEqual(self.eng.cmds(), [])

    def test_next_past_the_end_of_a_segment(self):
        pid, _ = self.make(1, 2, "7001", "7002", 3)
        self.c.play(pid)
        self.assertFalse(self.c.next(), "토막 안에서는 대기열의 «다음»을 그대로 쓴다")
        self.p.next()
        self.assertTrue(self.c.next())
        self.assertEqual((self.source, self.pos()), ("applemusic", (3, 5)))
        self.am_ticks(2)
        self.assertFalse(self.c.next())
        self.fm.command("next")
        self.assertTrue(self.c.next(), "마지막 곡인지는 누른 때의 Music 앱을 보고 안다")
        self.assertEqual((self.source, self.p.queue, self.pos()), ("library", [3], (5, 5)))
        self.assertFalse(self.c.next(), "진행의 마지막 곡: 오늘까지의 동작 그대로")
        self.assertEqual(self.pos(), (5, 5))

    def test_other_play_ends_the_run(self):
        pid, _ = self.make(1, 2, "7001")
        self.c.play(pid)
        self.p.play_tracks([3])
        self.assertIsNone(self.c.view())
        self.work()
        self.assertEqual(self.ended, 1)
        self.local_ends()
        self.assertEqual((self.queues(), self.rec_local), ([], [[3]]), "다른 대기열이 끝난 것은 진행의 일이 아니다")

    def test_pause_stop_and_extra_tracks_keep_the_run(self):
        pid, _ = self.make(1, "7001")
        self.c.play(pid)
        self.p.toggle()
        self.p.toggle()
        self.p.stop()
        self.assertEqual(self.pos(), (1, 2))
        self.p.toggle()
        self.p.enqueue([5])
        self.p.next()
        self.assertEqual((self.p.queue, self.pos()), ([1, 5], (1, 2)), "더 담은 곡이 나오는 동안에도 이어진다")
        self.local_ends()
        self.assertEqual(self.queues(), [["7001"]])

    def test_extra_am_tracks_keep_the_run(self):
        pid, _ = self.make("7001", "7002", 1)
        self.c.play(pid)
        self.am_ticks(2)
        self.fm.enqueue("The Köln Concert", ["7004"], True)
        self.c.am_added(["7004"], True)
        self.fm.command("next")
        self.am_ticks(2)
        self.assertEqual(self.pos(), (1, 3))
        self.assertFalse(self.c.next())
        self.fm.command("next")
        self.am_ticks(2)
        self.assertEqual(self.pos(), (2, 3))
        self.am_ends()
        self.assertEqual(self.pos(), (3, 3))

    def test_same_am_track_twice_in_a_row(self):
        pid, _ = self.make("7001", "7001", 1)
        self.c.play(pid)
        self.am_ends()
        self.assertEqual((self.source, self.pos()), ("applemusic", (2, 3)))
        self.am_ends()
        self.assertEqual(self.pos(), (3, 3))

    def test_other_thing_started_in_music_app(self):
        pid, _ = self.make("7001", 1)
        self.c.play(pid)
        self.am_ticks(3)
        self.fm.play("B1B2C3D4E5F60718")
        self.am_ticks(2)
        self.assertIsNone(self.c.view())
        self.assertFalse(self.w.armed)
        self.assertEqual(self.fm.now()["id"], "7004", "사람이 튼 것은 그대로 나온다")

    def test_same_track_from_another_list_in_music_app(self):
        pid, _ = self.make("7004", 1)
        self.c.play(pid)
        self.am_ticks(3)
        self.fm.play("B1B2C3D4E5F60718")                 # 같은 곡이지만 맥락이 다르다
        self.am_ticks(2)
        self.assertIsNone(self.c.view())

    def test_music_app_quit(self):
        pid, _ = self.make("7001", 1)
        self.c.play(pid)
        self.am_ticks(2)
        n = self.fm.now()
        self.fm.seek(n["length"] - 3)
        self.am_ticks(1)
        self.fm.running = False
        self.am_ticks(2)
        self.assertIsNone(self.c.view())
        self.assertEqual(self.p.queue, [])

    def test_paused_or_repeating_am_does_not_advance(self):
        for what in ("pause", "repeat"):
            pid, _ = self.make("7007", 1)
            self.c.play(pid)
            if what == "repeat":
                self.fm.repeat = "one"
            self.am_ticks(2)
            self.fm.seek(self.fm.now()["length"] - 3)
            self.am_ticks(1)
            if what == "pause":
                self.fm.command("pause")
            self.am_ticks(20)
            self.assertEqual((self.source, self.pos()), ("applemusic", (1, 2)), what)

    def autoplay(self, tid):
        """Music 의 «자동 재생»(∞)처럼: 앱이 멈추지 않고 토막에 없는 곡으로 넘어간다."""
        self.fm._start([tid], 0, None)

    def test_autoplay_takeover_is_taken_back(self):
        pid, _ = self.make("7001", 1)
        self.c.play(pid)
        self.am_ticks(2)
        self.fm.seek(self.fm.now()["length"] - 2)
        self.am_ticks(1)
        self.t[0] += 1
        self.autoplay("7013")
        self.w.tick()
        self.work()
        self.assertEqual((self.source, self.p.queue, self.pos()), ("library", [1], (2, 2)))
        self.assertEqual(self.fm.state, "paused")

    def test_autoplay_after_the_last_item_is_left_alone(self):
        pid, _ = self.make("7001")
        self.c.play(pid)
        self.am_ticks(2)
        self.fm.seek(self.fm.now()["length"] - 2)
        self.am_ticks(1)
        self.autoplay("7013")
        self.am_ticks(1)
        self.assertIsNone(self.c.view())
        self.assertEqual(self.fm.state, "playing")

    def test_foreign_track_midway_is_a_person(self):
        pid, _ = self.make("7001", 1)
        self.c.play(pid)
        self.am_ticks(30)
        self.autoplay("7013")
        self.am_ticks(2)
        self.assertIsNone(self.c.view())
        self.assertEqual((self.source, self.fm.state), ("applemusic", "playing"))

    def test_context_lost_goes_on_track_by_track(self):
        """Music 앱이 플레이리스트로 잇지 못하고 첫 곡만 틀고 멈췄다: 나오지 않은 곡부터 다시 담는다."""
        pid, _ = self.make("7001", "7002", 1)
        self.c.play(pid)
        self.fm.ctx = ["7001"]
        self.am_ends()
        self.assertEqual((self.queues()[-1], self.pos()), (["7002"], (2, 3)))


class Deleting(_Rig):
    """이어지는 재생목록을 지우면: 진행만 끝나고 소리는 그대로, 토막이 끝난 뒤는 보통 재생과 같다."""
    def delete(self, pid):
        playlists.delete(pid)
        self.c.removed(pid)

    def gone(self):
        self.assertEqual((self.c.view(), self.c.run, self.p.owner, self.w.owner, self.halts), (None, None, None, None, 0))
        self.assertFalse((self.tmp / "run.json").exists())
        with self.assertRaises(playlists.Refused):
            self.c.set_repeat(True)

    def test_local_segment(self):
        pid, _ = self.make(1, 2, "7001")
        self.c.play(pid)
        self.c.set_repeat(True)
        n = len(self.eng.calls)
        self.delete(pid)
        self.gone()
        self.assertEqual((self.p.queue, self.p.want, self.eng.cmds(n)), ([1, 2], "playing", []), "엔진에 아무 명령도 가지 않는다")
        self.assertFalse(self.c.next(), "«다음»은 보통 대기열의 일")
        self.local_ends()
        self.assertEqual((self.rec_local, self.queues(), self.p.want), ([[1, 2]], [], "stopped"), "끝나면 추천 이어 듣기 차례")
        self.assertEqual(self.ended, 1, "미뤄 둔 기본 출력 되돌리기")

    def test_am_segment(self):
        for on in (False, True):
            pid, _ = self.make("7001", 1)
            self.c.play(pid)
            self.am_ticks(3)
            self.delete(pid)
            self.gone()
            self.assertEqual(self.fm.state, "playing")
            self.w.enabled = lambda on=on: on
            self.fm.seek(self.fm.now()["length"] - 10)
            self.am_ticks(14)
            self.assertEqual((self.source, self.rec_am, self.c.view()), ("applemusic", ["7001"] if on else [], None))

    def test_while_going_to_the_next_segment(self):
        pid, _ = self.make(1, "7001", 2)
        self.c.play(pid)
        self.local_ends(work=False)
        self.delete(pid)
        self.assertIsNone(self.c.view())
        with self.assertRaises(playlists.Refused):
            self.c.set_repeat(True)
        self.work()
        self.gone()
        self.assertEqual((self.source, self.fm.state, self.queues()), ("applemusic", "playing", [["7001"]]), "틀러 가던 토막은 나온다")
        self.am_ticks(3)
        self.am_ends()
        self.assertEqual(self.source, "applemusic", "그다음 토막으로 가지 않는다")

    def test_other_list_goes_on(self):
        a, _ = self.make(1, "7001")
        b, _ = self.make(2)
        self.c.play(a)
        self.delete(b)
        self.assertEqual(self.c.view()["id"], a)
        self.local_ends()
        self.assertEqual(self.source, "applemusic")

    def test_deleted_before_restore(self):
        pid, _ = self.make(1, 2)
        self.c.play(pid)
        playlists.delete(pid)
        self.c = self.conductor()
        self.assertFalse(self.c.restore(lambda seg: {"keys": self.p.claim(seg.ids, seg)}))
        self.gone()


class Failures(_Rig):
    def test_need_default_at_the_first_track_leaves_the_old_playback(self):
        a, _ = self.make(1, "7002")
        b, _ = self.make("7001", name="다른 것")
        self.c.play(a)
        self.default_ok = False
        with self.assertRaises(NeedDefault):
            self.c.play(b)
        self.assertEqual((self.c.view()["id"], self.p.want, self.halts), (a, "playing", 0))
        self.p.play_tracks([3])
        with self.assertRaises(NeedDefault):
            self.c.play(b)
        self.assertEqual((self.c.view(), self.p.want, self.halts), (None, "playing", 0))

    def test_need_default_in_the_middle_stops_with_a_notice(self):
        pid, _ = self.make(1, "7001", 2)
        self.c.play(pid)
        self.default_ok = False
        self.local_ends()
        self.assertIsNone(self.c.view())
        self.assertEqual(self.p.want, "stopped")
        self.assertIn("macOS 기본 출력이 다릅니다", self.c.notice_text())
        self.assertIn("«밤»", self.c.notice_text())
        self.assertEqual((self.jobs, self.queues()), ([], []), "되풀이해 해 보지 않는다")
        self.t[0] += playlists.NOTICE_KEEP + 1
        self.assertIsNone(self.c.notice_text())

    def test_next_reports_need_default_and_stops(self):
        pid, _ = self.make(1, "7001")
        self.c.play(pid)
        self.default_ok = False
        with self.assertRaises(NeedDefault):
            self.c.next()
        self.assertEqual((self.c.view(), self.p.want, self.c.notice_text()), (None, "stopped", None))

    def test_music_error(self):
        pid, _ = self.make(1, "7001")
        self.c.play(pid)
        self.am_error = RuntimeError("앱이 답하지 않음")
        self.local_ends()
        self.assertIsNone(self.c.view())
        self.assertIn("앱이 답하지 않음", self.c.notice_text())
        self.assertEqual(self.halts, 1)

    def test_engine_error(self):
        pid, _ = self.make("7001", 1)
        self.c.play(pid)
        self.eng.always_bad = True
        self.am_ends()
        self.assertIsNone(self.c.view())
        self.assertTrue(self.c.notice_text())
        self.assertNotEqual(self.fm.state, "playing")
        n = len(self.eng.calls)
        self.am_ticks(5)
        self.assertEqual(self.eng.cmds(n), [], "되풀이해 해 보지 않는다")

    def test_stop_while_going_to_the_next_segment(self):
        pid, _ = self.make(1, "7001")
        self.c.play(pid)
        self.local_ends(work=False)
        self.assertTrue(self.c.starting())
        self.c.interrupt()
        self.work()
        self.assertEqual((self.c.view(), self.queues(), self.c.notice_text()), (None, [], None))

    def test_person_plays_something_while_the_segment_is_being_loaded(self):
        """토막을 앱에 담는 몇 초 사이에 멈추면, 담은 뒤에 소리를 세우고 물러난다."""
        pid, _ = self.make(1, "7001")
        self.c.play(pid)
        self.local_ends(work=False)
        real = self.fm.play_queue

        def slow(ids):
            r = real(ids)
            self.assertTrue(self.c._drop(self.c.run, "시험"))
            return r
        self.fm.play_queue = slow
        self.work()
        self.assertEqual((self.c.view(), self.fm.state, self.halts), (None, "paused", 1))


class Restart(_Rig):
    def again(self, take):
        """서버를 다시 켠 것처럼: 진행 객체를 새로 만들고 파일에서 되살린다."""
        self.c = self.conductor()
        return self.c.restore(take)

    def take_local(self, seg):
        keys = self.p.claim(seg.ids, seg)
        return {"keys": keys} if keys else None

    def test_local_segment(self):
        pid, _ = self.make("7001", 1, 2, "7004")
        self.c.play(pid)
        self.am_ends()
        self.c.set_repeat(True)
        self.assertEqual(self.c.saved_kind(), "local")
        self.p.owner = None
        self.p.keys = [k + 100 for k in self.p.keys]         # 다시 켜면 열쇠가 새로 생긴다
        self.p._eng = [k + 100 for k in self.p._eng]
        self.p.current = 1
        self.assertTrue(self.again(self.take_local))
        v = self.c.view()
        self.assertEqual((v["id"], v["index"], v["total"], v["repeat"]), (pid, 3, 4, True))
        self.local_ends()
        self.assertEqual((self.queues()[-1], self.pos()), (["7004"], (4, 4)))

    def test_other_queue_is_not_taken(self):
        pid, _ = self.make(1, 2, "7004")
        self.c.play(pid)
        self.p.play_tracks([1, 3])
        self.assertFalse(self.again(self.take_local))
        self.assertIsNone(self.c.view())
        self.assertFalse((self.tmp / "run.json").exists(), "맞지 않는 진행은 조용히 버린다")

    def test_am_segment(self):
        pid, _ = self.make("7001", "7002", 1)
        self.c.play(pid)
        self.am_ticks(2)
        self.fm.command("next")
        self.am_ticks(2)
        self.assertEqual(self.c.saved_kind(), "am")
        self.w.disarm()

        def take(seg):
            if self.fm.now()["id"] not in seg.queue:
                return None
            self.w.arm(seg)
            return {}
        self.assertTrue(self.again(take))
        self.assertEqual(self.pos(), (2, 3))
        self.am_ends()
        self.assertEqual((self.source, self.p.queue, self.pos()), ("library", [1], (3, 3)))

    def test_am_segment_with_another_track_playing(self):
        pid, _ = self.make("7001", 1)
        self.c.play(pid)
        self.assertFalse(self.again(lambda seg: None))
        self.assertIsNone(self.c.view())

    def test_broken_file(self):
        for text in ("", "{", "[]", '{"id": 1}', '{"id":1,"name":"x","order":[],"repeat":false,"shuffle":false,"seg":{}}'):
            (self.tmp / "run.json").write_text(text, encoding="utf-8")
            self.assertFalse(self.again(self.take_local), text)
            self.assertFalse((self.tmp / "run.json").exists())


if __name__ == "__main__":
    unittest.main()
