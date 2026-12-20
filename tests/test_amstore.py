"""Apple Music 저장본(app/amstore.py·0.5.6 에서 가져옴 · 75 0.2.0): 앨범 화면·앨범 목록·홈 숫자 칸·플레이리스트를 디스크에 두고 재활용한다.

앱에는 묻지 않는다 — 앱에서 읽는 함수는 가짜로 바꿔 끼운다. 작업 스레드는 띄우지 않고 check() 를 바로 부른다
(조용한 시간 기다리기만 _work 를 짧게 돌려 본다).
"""
from __future__ import annotations

import contextlib
import threading
import time
import unittest

import _util
from app import amstore, db, story


def _items(*ids, fav=False):
    return [{"id": i, "title": f"곡 {i}", "album_artist": "Bill Evans", "favorite": fav, "album_favorite": False} for i in ids]


def _alb(name, artist="Bill Evans", count=2):
    return {"name": name, "artist": artist, "aa": artist, "count": count, "year": 1961, "cover": "1"}


def _ov(tracks=10, albums=2, played=("Waltz",), at=1000):
    return {"stats": {"artists": 1, "albums": albums, "tracks": tracks, "playlists": 3},
            "recent_played": [{"name": n, "aa": "Bill Evans", "count": 2, "played_at": at} for n in played], "recent_added": []}


class AmStoreBase(unittest.TestCase):
    def setUp(self):
        self.tmp = _util.tmpdir(self)
        _util.fresh_db(self.tmp / "library.db")
        story.init()
        self.asked = []
        self.answer = {"items": _items("1", "2")}
        self.lib = [_alb("Waltz"), _alb("Sunday")]
        self.ov = _ov()
        old = (dict(amstore._fetch), amstore._quiet)
        self.addCleanup(lambda: (amstore._fetch.clear(), amstore._fetch.update(old[0]), setattr(amstore, "_quiet", old[1])))
        amstore._fetch.update({amstore.ALBUM: self.fetch, amstore.ALBUMS: lambda: self.fetch("*"),
                               amstore.OVERVIEW: lambda: self.fetch("ov")})
        for d in (amstore._tried, amstore._gen):
            d.clear()
        amstore._pending.clear()
        while not amstore._q.empty():
            amstore._q.get_nowait()

    def fetch(self, name):
        self.asked.append(name)
        a = {"*": self.lib, "ov": self.ov}.get(name, self.answer)
        if isinstance(a, Exception):
            raise a
        return a

    def age(self, kind, key, seconds):
        """저장본을 seconds 초 전에 읽은 것으로 만든다."""
        db.conn().execute("UPDATE story_cache SET at = ? WHERE kind = ? AND key = ?", (time.time() - seconds, kind, key))
        db.conn().commit()


class SaveAndReuse(AmStoreBase):
    def test_saved_album_survives_restart(self):
        self.assertIsNone(amstore.album("Waltz"))
        self.assertFalse(amstore.save_album("Waltz", {"total": 2, "items": _items("1", "2")}), "처음 저장은 «바뀜»이 아니다")
        s = amstore.album("Waltz")
        self.assertEqual([t["id"] for t in s["items"]], ["1", "2"])
        self.assertEqual(s["total"], 2)
        _util.fresh_db(self.tmp / "library.db")          # 서버를 다시 켠 것처럼 연결을 새로 연다
        self.assertEqual(len(amstore.album("Waltz")["items"]), 2, "데이터베이스에 남는다")

    def test_recheck_waits_for_the_gap(self):
        amstore.save_album("Waltz", self.answer)
        self.assertFalse(amstore.recheck_album("Waltz"), "막 읽은 저장본은 다시 묻지 않는다")
        self.age(amstore.ALBUM, "Waltz", amstore.GAP + 1)
        self.assertTrue(amstore.recheck_album("Waltz"), "간격이 지났으면 화면을 여는 그때 곧바로 맡긴다")
        self.assertFalse(amstore.recheck_album("Waltz"), "이미 맡긴 것은 또 맡기지 않는다")
        self.assertEqual(amstore._q.get_nowait(), (amstore.ALBUM, "Waltz"))
        amstore._pending.clear()
        self.assertEqual(amstore.check((amstore.ALBUM, "Waltz")), "same")
        self.age(amstore.ALBUM, "Waltz", amstore.GAP + 1)
        amstore._tried[(amstore.ALBUM, "Waltz")] = time.monotonic()
        self.assertFalse(amstore.recheck_album("Waltz"), "방금 물었으면(실패했어도) 간격 동안은 다시 묻지 않는다")
        self.assertFalse(amstore.recheck_album("없는 음반"))


class AlbumRecheck(AmStoreBase):
    def test_songs_added_or_removed_replace_and_bump_rev(self):
        amstore.save_album("Waltz", {"items": _items("1", "2")})
        rev = amstore.rev()
        self.answer = {"total": 3, "items": _items("1", "2", "3")}
        self.assertEqual(amstore.check((amstore.ALBUM, "Waltz")), "changed")
        self.assertEqual(self.asked, ["Waltz"])
        self.assertEqual([t["id"] for t in amstore.album("Waltz")["items"]], ["1", "2", "3"])
        self.assertEqual(amstore.rev(), rev + 1, "화면이 /api/now 의 am_album_rev 로 보고 다시 받는다")
        self.assertEqual(amstore.check((amstore.ALBUM, "Waltz")), "same")
        self.assertEqual(amstore.rev(), rev + 1, "같으면 rev 를 올리지 않는다")
        self.answer = {"total": 1, "items": _items("3")}
        self.assertEqual(amstore.check((amstore.ALBUM, "Waltz")), "changed", "곡 일부가 빠진 것도 반영한다")
        self.assertEqual([t["id"] for t in amstore.album("Waltz")["items"]], ["3"])

    def test_zero_songs_is_a_confirmed_change(self):
        """보관함에서 음반을 지웠다: 앱이 «0곡»이라고 답하면 저장본을 버리고 화면이 다시 받게 한다(실패와 다르다)."""
        amstore.save_album("Waltz", {"items": _items("1", "2")})
        rev = amstore.rev()
        self.answer = {"total": 0, "items": []}
        self.assertEqual(amstore.check((amstore.ALBUM, "Waltz")), "changed")
        self.assertIsNone(amstore.album("Waltz"), "다시 열면 앱에서 읽어 «보관함에 이 음반의 곡이 없습니다»가 나온다")
        self.assertEqual(amstore.rev(), rev + 1)
        self.assertFalse(amstore.save_album("Waltz", {"items": []}), "없는 저장본을 또 버리는 것은 바뀜이 아니다")

    def test_failure_keeps_the_saved_copy(self):
        amstore.save_album("Waltz", {"items": _items("1", "2")})
        before, rev = amstore.album("Waltz"), amstore.rev()
        for answer in (RuntimeError("Apple Music 앱이 꺼져 있습니다"), TimeoutError("시간 초과")):
            self.answer = answer
            with self.assertLogs("1975.amstore", "INFO"):
                self.assertEqual(amstore.check((amstore.ALBUM, "Waltz")), "failed")
            self.assertEqual(amstore.album("Waltz"), before, f"{answer!r}: 저장본은 그대로")
        self.assertEqual(amstore.rev(), rev)

    def test_star_pressed_while_asking_wins(self):
        amstore.save_album("Waltz", {"items": _items("1", "2")})

        def slow(name):            # 앱이 답하는 사이 75 에서 ★ 를 누른다
            amstore.favorite_track("1", True)
            return {"items": _items("1", "2", "3")}
        amstore._fetch[amstore.ALBUM] = slow
        self.assertEqual(amstore.check((amstore.ALBUM, "Waltz")), "skipped", "묻는 사이 고친 것을 옛 답으로 덮지 않는다")
        self.assertEqual([t["favorite"] for t in amstore.album("Waltz")["items"]], [True, False])

    def test_worker_waits_for_the_quiet_time(self):
        """곡이 시작하고 20초에는 앱에 묻지 않는다: 조용한 시간이 끝난 뒤에야 묻는다."""
        amstore.save_album("Waltz", {"items": _items("1")})
        quiet = {"left": 0.3}
        amstore._quiet = lambda: quiet["left"]
        self.age(amstore.ALBUM, "Waltz", amstore.GAP + 1)
        # 늘 도는 작업 스레드(amstore.init)는 띄우지 않고, 같은 _work 를 짧은 스레드에서 한 바퀴만 돌린다
        self.assertTrue(amstore.recheck_album("Waltz"))
        t = threading.Thread(target=self._one_round, daemon=True)
        t.start()
        time.sleep(0.2)
        self.assertEqual(self.asked, [], "조용한 시간에는 묻지 않는다")
        quiet["left"] = 0.0
        t.join(5)
        self.assertEqual(self.asked, ["Waltz"])
        self.assertNotIn((amstore.ALBUM, "Waltz"), amstore._pending)

    def _one_round(self):
        orig = amstore._q.get
        calls = {"n": 0}

        def get_once():
            calls["n"] += 1
            if calls["n"] > 1:
                raise SystemExit      # 두 번째 바퀴에서 멈춘다(스레드만 끝난다)
            return orig()
        amstore._q.get = get_once
        try:
            amstore._work()
        except SystemExit:
            pass
        finally:
            del amstore._q.get


class AlbumList(AmStoreBase):
    def test_diff_counts(self):
        old = [_alb("Waltz"), _alb("Sunday"), _alb("Moon Beams"), _alb("Explorations", count=12)]
        new = [_alb("waltz"), _alb("Sunday at the Village Vanguard"), _alb("Explorations", count=13),
               _alb("Undercurrent", "Bill Evans & Jim Hall"), _alb("Moon Beams", "Bill Evans Trio")]
        d = amstore.diff(old, new)
        self.assertEqual((d["added"], d["removed"], d["changed"]), (3, 2, 1),
                         "이름이 바뀐 것(Sunday)·아티스트가 바뀐 것(Moon Beams)은 삭제 하나·추가 하나, 대소문자만 다른 것은 같은 앨범")
        self.assertEqual(d["names"], ["Explorations", "Moon Beams", "Sunday", "Sunday at the Village Vanguard", "Undercurrent"])
        self.assertEqual(amstore.diff(old, list(old)), {"added": 0, "removed": 0, "changed": 0, "names": []})

    def test_added_and_removed_albums_come_in_on_recheck(self):
        amstore.save_list(self.lib)
        amstore.save_album("Sunday", {"items": _items("5")})
        amstore.save_album("Waltz", {"items": _items("1", "2")})
        rev, arev = amstore.list_rev(), amstore.rev()
        self.assertFalse(amstore.recheck_list(), "막 읽은 목록은 다시 묻지 않는다")
        self.age(*amstore.ALBUMS, amstore.LIST_GAP + 1)
        self.assertTrue(amstore.recheck_list(), "간격이 지났으면 화면을 여는 그때 곧바로 맡긴다")
        self.lib = [_alb("Waltz"), _alb("Undercurrent", "Bill Evans & Jim Hall")]       # Sunday 삭제, Undercurrent 추가
        self.assertEqual(amstore.check(amstore.ALBUMS), "changed")
        self.assertEqual([a["name"] for a in amstore.albums_list()["items"]], ["Waltz", "Undercurrent"])
        self.assertEqual(amstore.list_rev(), rev + 1, "열려 있는 목록·홈이 am_list_rev 로 보고 다시 받는다")
        self.assertIsNone(amstore.album("Sunday"), "삭제된 음반의 앨범 화면 저장본도 버린다")
        self.assertIsNotNone(amstore.album("Waltz"), "그대로인 음반의 저장본은 둔다")
        self.assertEqual(amstore.rev(), arev + 1, "열려 있던 그 앨범 화면도 다시 받는다")
        self.assertEqual(amstore.check(amstore.ALBUMS), "same")
        self.assertEqual(amstore.list_rev(), rev + 1)

    def test_list_failures_keep_the_saved_list(self):
        amstore.save_list(self.lib)
        rev = amstore.list_rev()
        for answer in (RuntimeError("꺼짐"), []):
            self.lib = answer
            with self.assertLogs("1975.amstore", "INFO"):
                self.assertEqual(amstore.check(amstore.ALBUMS), "failed", f"{answer!r}")
            self.assertEqual(len(amstore.albums_list()["items"]), 2, "보관함 전체가 0장이라는 답은 믿지 않는다")
        self.assertIsNone(amstore.save_list([]))
        self.assertEqual(amstore.list_rev(), rev)


class Overview(AmStoreBase):
    def test_overview_recheck(self):
        self.assertFalse(amstore.save_overview(self.ov))
        rev = amstore.list_rev()
        self.age(*amstore.OVERVIEW, amstore.LIST_GAP + 1)
        self.assertTrue(amstore.recheck_overview())
        self.ov = _ov(at=1060)                                  # 들은 때가 1분 흔들렸을 뿐
        self.assertEqual(amstore.check(amstore.OVERVIEW), "same", "때의 흔들림만으로 홈을 다시 그리지 않는다")
        self.ov = _ov(tracks=12, albums=3, played=("Undercurrent", "Waltz"))
        self.assertEqual(amstore.check(amstore.OVERVIEW), "changed")
        self.assertEqual(amstore.overview()["value"]["stats"]["albums"], 3)
        self.assertEqual(amstore.list_rev(), rev + 1)
        for answer in (RuntimeError("꺼짐"), _ov(tracks=0, albums=0)):
            self.ov = answer
            with self.assertLogs("1975.amstore", "INFO") if isinstance(answer, Exception) else contextlib.nullcontext():
                self.assertEqual(amstore.check(amstore.OVERVIEW), "failed")
            self.assertEqual(amstore.overview()["value"]["stats"]["albums"], 3, "실패·0곡 답은 저장본을 그대로 둔다")


def _pl(pid, name="재즈", count=2):
    return {"id": pid, "name": name, "mine": True, "seconds": 600, "count": count}


def _tracks(*ids):
    return [{"id": i, "title": f"곡 {i}", "artist": "Bill Evans", "album": "Waltz", "length": 300.0} for i in ids]


class Playlists(AmStoreBase):
    """플레이리스트 목록·곡 목록 저장본(0.5.6)."""
    def setUp(self):
        super().setUp()
        self.pls = [_pl("A1"), _pl("B2", "출근길", 3)]
        self.songs = {"A1": ["1", "2"], "B2": ["5", "6", "7"]}
        self.calls = []

        def ids(pid):
            self.calls.append(("ids", pid))
            a = self.songs.get(pid)
            if isinstance(a, Exception):
                raise a
            return None if a is None else list(a)

        def full(pid):
            self.calls.append(("full", pid))
            a = self.songs.get(pid)
            if isinstance(a, Exception):
                raise a
            return None if a is None else {"total": len(a), "items": _tracks(*a)}

        def lst():
            self.calls.append(("list", None))
            if isinstance(self.pls, Exception):
                raise self.pls
            return [dict(x) for x in self.pls]
        amstore._fetch.update({amstore.PLS: lst, amstore.PL: full, amstore.PL_IDS: ids})

    def test_pl_diff_counts(self):
        old = [_pl("A1"), _pl("B2", count=3), _pl("C3")]
        new = [_pl("A1", "이름 바꿈"), _pl("B2", count=4), _pl("D4"), _pl("E5")]
        d = amstore.pl_diff(old, new)
        self.assertEqual((d["added"], d["removed"], d["changed"]), (2, 1, 1), "이름만 바뀐 것은 추가·삭제가 아니다(번호로 견준다)")
        self.assertEqual(d["ids"], ["B2", "C3"], "지워졌거나 곡 수가 바뀐 플레이리스트의 곡 목록 저장본을 버린다")
        self.assertEqual(amstore.pl_diff(old, list(old))["ids"], [])

    def test_list_recheck_reflects_added_removed_and_drops_track_copies(self):
        amstore.save_playlists(self.pls)
        amstore.save_playlist("A1", _tracks("1", "2"))
        amstore.save_playlist("B2", _tracks("5", "6", "7"))
        rev, arev = amstore.list_rev(), amstore.rev()
        self.assertFalse(amstore.recheck_playlists(), "막 읽은 목록은 다시 묻지 않는다")
        self.age(*amstore.PLS, amstore.LIST_GAP + 1)
        self.assertTrue(amstore.recheck_playlists())
        self.pls = [_pl("A1"), _pl("C3", "새 목록", 1)]                        # B2 삭제, C3 추가
        self.assertEqual(amstore.check(amstore.PLS), "changed")
        self.assertEqual([x["id"] for x in amstore.playlists_list()["items"]], ["A1", "C3"])
        self.assertEqual(amstore.list_rev(), rev + 1)
        self.assertIsNone(amstore.playlist("B2"), "지워진 플레이리스트의 곡 목록 저장본도 버린다")
        self.assertIsNotNone(amstore.playlist("A1"))
        self.assertEqual(amstore.rev(), arev + 1, "열려 있던 곡 목록 화면도 다시 받는다")
        self.pls = [_pl("A1", count=3), _pl("C3", "새 목록", 1)]
        self.assertEqual(amstore.check(amstore.PLS), "changed", "곡 수만 바뀐 것도 반영한다")
        self.assertIsNone(amstore.playlist("A1"))

    def test_list_failures_keep_the_saved_list(self):
        amstore.save_playlists(self.pls)
        for answer in (RuntimeError("꺼짐"), []):
            self.pls = answer
            with self.assertLogs("1975.amstore", "INFO"):
                self.assertEqual(amstore.check(amstore.PLS), "failed", f"{answer!r}")
            self.assertEqual(len(amstore.playlists_list()["items"]), 2, "목록 전체가 0개라는 답은 믿지 않는다")

    def test_same_ids_do_not_read_the_whole_playlist(self):
        """곡이 수천인 플레이리스트: 번호 목록만 읽어 같으면 곡 정보를 다시 읽지 않는다."""
        amstore.save_playlist("A1", _tracks("1", "2"))
        self.age(amstore.PL, "A1", amstore.GAP + 1)
        old_at = amstore.playlist("A1")["at"]
        self.assertTrue(amstore.recheck_playlist("A1"))
        self.assertEqual(amstore.check((amstore.PL, "A1")), "same")
        self.assertEqual(self.calls, [("ids", "A1")], "같으면 곡 정보는 읽지 않는다")
        self.assertGreater(amstore.playlist("A1")["at"], old_at, "읽은 때를 고쳐 간격을 새로 센다")
        self.assertFalse(amstore.recheck_playlist("A1"))

    def test_added_removed_and_reordered_songs_are_reflected(self):
        amstore.save_playlist("A1", _tracks("1", "2", "3"))
        for new, want in ((["1", "2", "3", "4"], {"added": 1, "removed": 0, "moved": False}),
                          (["1", "3", "4"], {"added": 0, "removed": 1, "moved": False}),
                          (["4", "3", "1"], {"added": 0, "removed": 0, "moved": True})):
            before, rev = [t["id"] for t in amstore.playlist("A1")["items"]], amstore.rev()
            self.songs["A1"] = new
            self.calls.clear()
            self.assertEqual(amstore.check((amstore.PL, "A1")), "changed")
            self.assertEqual(self.calls, [("ids", "A1"), ("full", "A1")], "번호가 달라졌을 때만 곡 정보까지 읽는다")
            self.assertEqual([t["id"] for t in amstore.playlist("A1")["items"]], new)
            self.assertEqual(amstore.rev(), rev + 1, "열려 있는 곡 목록 화면이 am_album_rev 로 보고 다시 그린다")
            self.assertEqual(amstore.track_diff(before, new), want)

    def test_deleted_playlist_is_dropped_everywhere(self):
        amstore.save_playlists(self.pls)
        amstore.save_playlist("B2", _tracks("5", "6", "7"))
        rev, lrev = amstore.rev(), amstore.list_rev()
        self.songs["B2"] = None                                               # 앱: 그런 플레이리스트 없음
        self.assertEqual(amstore.check((amstore.PL, "B2")), "changed")
        self.assertIsNone(amstore.playlist("B2"))
        self.assertEqual([x["id"] for x in amstore.playlists_list()["items"]], ["A1"], "목록에서도 빠진다")
        self.assertEqual((amstore.rev(), amstore.list_rev()), (rev + 1, lrev + 1))

    def test_failure_keeps_the_saved_tracks(self):
        amstore.save_playlist("A1", _tracks("1", "2"))
        before, rev = amstore.playlist("A1"), amstore.rev()
        for answer in (RuntimeError("Apple Music 앱이 꺼져 있습니다"), TimeoutError("시간 초과")):
            self.songs["A1"] = answer
            with self.assertLogs("1975.amstore", "INFO"):
                self.assertEqual(amstore.check((amstore.PL, "A1")), "failed")
            self.assertEqual(amstore.playlist("A1"), before)
        self.assertEqual(amstore.rev(), rev)

    def test_first_build_and_empty_playlist(self):
        rev = amstore.rev()
        self.assertTrue(amstore.recheck_playlist("A1"), "저장본이 없으면 통째로 읽어 두기를 맡긴다")
        amstore._pending.clear()
        self.assertEqual(amstore.check((amstore.PL, "A1")), "same")
        self.assertEqual(self.calls, [("full", "A1")], "저장본이 없으면 번호 목록을 거치지 않고 곡 정보까지")
        self.assertEqual(len(amstore.playlist("A1")["items"]), 2)
        self.assertEqual(amstore.rev(), rev, "처음 만든 것은 «바뀜»이 아니다")
        self.songs["A1"] = []
        self.calls.clear()
        self.assertEqual(amstore.check((amstore.PL, "A1")), "changed", "비운 플레이리스트는 확인된 변화다")
        self.assertEqual(amstore.playlist("A1")["items"], [], "빈 플레이리스트도 저장본이다")

    def test_stats_count_both_kinds(self):
        amstore.save_album("Waltz", {"items": _items("1")})
        amstore.save_playlist("A1", _tracks("1"))
        amstore.save_playlists(self.pls)
        s = amstore.stats()
        self.assertEqual((s["name"], s["files"]), ("Apple Music 저장본", 2), "앨범 화면 + 플레이리스트 곡 목록(목록들은 세지 않는다)")


class Favorites(AmStoreBase):
    def test_album_and_track_stars_patch_the_saved_copy(self):
        amstore.save_album("Waltz", {"items": _items("1", "2")})
        amstore.save_album("Live", {"items": _items("2", "9")})
        at = amstore.album("Waltz")["at"]
        amstore.favorite_album("Waltz", ["1"], True)
        amstore.favorite_track("2", True)
        w, l = amstore.album("Waltz")["items"], amstore.album("Live")["items"]
        self.assertEqual([(t["album_favorite"], t["favorite"]) for t in w], [(True, False), (False, True)])
        self.assertEqual([t["favorite"] for t in l], [True, False], "같은 곡이 든 다른 저장본도 고친다")
        self.assertEqual(amstore.album("Waltz")["at"], at, "★ 는 앱에서 읽은 때를 바꾸지 않는다")
        amstore.favorite_track("2", False)
        self.assertEqual([t["favorite"] for t in amstore.album("Waltz")["items"]], [False, False])

    def test_stats(self):
        amstore.save_album("Waltz", {"items": _items("1", "2")})
        amstore.save_list([_alb("A")])
        s = amstore.stats()
        self.assertEqual(s["files"], 1, "앨범 목록은 세지 않는다(앨범 화면·플레이리스트 곡 목록 저장본만)")
        self.assertGreater(s["bytes"], 0)



class Formats(AmStoreBase):
    """0.5.0: 곡마다 들어 본 형식. 앨범·플레이리스트 곡 목록은 formats_of 로 한 번에 읽는다."""
    F = {"rate": 96000, "bits": 24, "codec": "ALAC", "tier": "Hi-Res Lossless", "lossless": True, "settled": True}

    def test_save_read_and_clear(self):
        self.assertIsNone(amstore.format_of("7004"))
        self.assertIsNone(amstore.save_format("7004", self.F, "log"), "처음이면 None")
        self.assertEqual(amstore.format_of("7004")["rate"], 96000)
        self.assertEqual(amstore.save_format("7004", dict(self.F, rate=48000), "log")["rate"], 96000, "앞의 값을 돌려준다")
        self.assertIsNone(amstore.save_format("7005", {"rate": 0}, "log"), "레이트 없는 값은 적지 않는다")
        self.assertIsNone(amstore.format_of("7005"))
        amstore.save_format("7006", dict(self.F, rate=44100, bits=16), "log")
        got = amstore.formats_of(["7004", "7005", "7006", None, 7004])
        self.assertEqual(sorted(got), ["7004", "7006"])
        self.assertEqual((got["7004"]["rate"], got["7006"]["bits"]), (48000, 16))
        self.assertEqual(amstore.formats_of([]), {})
        st = amstore.format_stats()
        self.assertEqual(st["files"], 2)
        self.assertEqual(amstore.clear_formats()["files"], 2)
        self.assertEqual(amstore.formats_of(["7004", "7006"]), {})

    def test_many_ids_in_chunks(self):
        for i in range(1203):
            amstore._write(amstore.FMT, str(i), dict(self.F, at=1.0, src="log"), 1.0)
        self.assertEqual(len(amstore.formats_of([str(i) for i in range(1203)])), 1203, "SQL 자리표 한도를 넘지 않게 나눠 읽는다")


if __name__ == "__main__":
    unittest.main()
