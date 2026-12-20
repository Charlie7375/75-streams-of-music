"""songstore(곡 서랍): 두 번째 재생에서는 원천을 다시 부르지 않는가. 0.5.0: Apple Music 지금 곡 표지 저장(곡 열쇠·지문)·
되감으면 조용한 시간을 다시 센다(restart).

작업 스레드(songstore._work)는 진짜로 돌린다. 밖의 원천은 test_story.FakeSources 가 답하고, 그 밖의 urlopen 은 막는다.
"""
import hashlib
import threading
import time
import types
import unittest
from unittest import mock

import _util
from app import db, songstore, story
import test_story
from test_story import FakeSources

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
PNG2 = b"\x89PNG\r\n\x1a\n" + b"\x01" * 64
JPG = b"\xff\xd8\xff\xe0" + b"\x02" * 64


class SongStoreBase(unittest.TestCase):
    def setUp(self):
        self.tmp = _util.tmpdir(self)
        _util.fresh_db(self.tmp / "library.db")
        self.cfg = types.SimpleNamespace(use_musicbrainz=True, use_lyrics=True, use_wikipedia=True, use_discogs=True,
                                         use_ai=False, contact="", data_dir=self.tmp,
                                         discogs_token="")
        old_cfg = story._CFG
        self.addCleanup(setattr, story, "_CFG", old_cfg)
        story.init(self.cfg)
        self.am_asked: list[str] = []

        def am_cover(tid, dest):                # 가짜 Music 앱: 곡 번호 «A1» 만 표지가 있다
            self.am_asked.append(tid)
            if tid != "A1":
                return False
            dest.write_bytes(PNG)
            return True
        songstore.init(self.cfg, am_cover=am_cover)     # 작업 스레드는 한 번만 뜬다. 설정은 이번 것으로 바뀐다
        songstore._covers.clear()
        songstore._done.clear()
        songstore._watch.update(key=None, since=0.0)
        net = _util.block_network()
        self.blocked = net.__enter__()
        self.addCleanup(net.__exit__, None, None, None)


class Covers(SongStoreBase):
    """0.5.0: Apple Music 지금 곡 표지를 곡 열쇠로 저장. 그림이 바뀌면 열쇠(지문)가 바뀐다."""
    KEY = "0123456789abcdef"

    def test_save_and_fingerprint_key(self):
        self.assertIsNone(songstore.cover_key(self.KEY))
        self.assertTrue(songstore._save_cover(self.KEY, PNG, "am"))
        d = self.tmp / "cache" / "cover"
        self.assertEqual((d / f"{self.KEY}.png").read_bytes(), PNG)
        ck = songstore.cover_key(self.KEY)
        self.assertEqual(ck, f"sk-{self.KEY}-{hashlib.sha1(PNG).hexdigest()[:6]}")
        self.assertEqual(songstore.cover_file(ck), (d / f"{self.KEY}.png", "image/png"))
        self.assertFalse(songstore._save_cover(self.KEY, PNG, "am"), "같은 그림이면 아무것도 하지 않습니다")
        songstore._covers.clear()               # 서버를 다시 켜도(메모리를 비워도) 데이터베이스의 기록으로 찾는다
        self.assertEqual(songstore.cover_key(self.KEY), ck)

    def test_changed_picture_changes_key(self):
        songstore._save_cover(self.KEY, PNG, "am")
        old = songstore.cover_key(self.KEY)
        self.assertTrue(songstore._save_cover(self.KEY, JPG, "am"))
        d = self.tmp / "cache" / "cover"
        self.assertFalse((d / f"{self.KEY}.png").exists(), "옛 형식의 파일은 지워야 합니다")
        new = songstore.cover_key(self.KEY)
        self.assertNotEqual(new, old)
        self.assertIsNone(songstore.cover_file(old), "옛 지문 열쇠로는 새 그림을 내지 않습니다")
        self.assertEqual(songstore.cover_file(new), (d / f"{self.KEY}.jpg", "image/jpeg"))
        self.assertTrue(songstore._save_cover(self.KEY, PNG2, "am"))
        self.assertTrue((d / f"{self.KEY}.png").exists() and not (d / f"{self.KEY}.jpg").exists())

    def test_rejects_non_images_and_bad_keys(self):
        self.assertFalse(songstore._save_cover(self.KEY, b"<html>", "am"))
        self.assertFalse(songstore._save_cover(self.KEY, b"\xff\xd8" + b"x" * (songstore.COVER_MAX + 1), "am"))
        self.assertIsNone(songstore.cover_key(self.KEY))
        for k in ("", "garbage", f"sk-{self.KEY}-zzzzzz", f"sk-{self.KEY}-123456", "sk-../../etc-123456"):
            self.assertIsNone(songstore.cover_file(k), k)

    def test_fetch_cover_from_music_app_only(self):
        self.assertTrue(songstore._fetch_cover(self.KEY, {"am": "A1"}))
        self.assertFalse(songstore._fetch_cover("fedcba9876543210", {"am": "B2"}), "표지가 없는 곡")
        self.assertFalse(songstore._fetch_cover("fedcba9876543210", {"url": "http://cover.test/a.png"}),
                         "75 는 주소로 표지를 받지 않습니다(밖에 묻지 않는다)")
        self.assertEqual(self.am_asked, ["A1", "B2"])
        self.assertEqual(self.blocked, [], "밖으로 나간 요청 없음")
        self.assertIsNotNone(songstore.cover_key(self.KEY))
        self.assertFalse(list((self.tmp / "cache" / "cover").glob("am-*.bin")), "임시 파일은 남기지 않습니다")


class SecondPlay(SongStoreBase):
    SONG = {"title": "Song", "artist": "Artist", "album": "Album", "length": 200}

    def setUp(self):
        super().setUp()
        for name in ("DWELL", "QUIET"):         # 곡 시작 뒤 조용한 시간(2026-12-15)도 건너뛴다
            p = mock.patch.object(songstore, name, 0.0)
            p.start()
            self.addCleanup(p.stop)
        self.src = FakeSources(self)
        # 원천은 아티스트·곡은 «없음», 가사는 «있음»으로 답한다(첫 재생에서 모두 저장된다)
        self.src.mb = lambda path, params: ({"artists": []} if path == "artist" else
                                            {"recordings": []} if path == "recording" else None)
        self.src.wd = lambda params: {"search": []} if params.get("action") == "wbsearchentities" else None
        self.src.wiki = lambda url: {"query": {"pages": {"-1": {}}}} if "prop=pageprops" in url else None

        def http(url):
            if "lrclib.net/api/get" in url:
                return {"plainLyrics": "라라라", "syncedLyrics": "", "instrumental": False}
            return None
        self.src.http = http
        # 작업 하나가 끝난 것을 알린다(discogs 가 마지막 조회다. 그 뒤에는 원천을 부르지 않는다)
        self.done = threading.Event()
        real = story.discogs

        def discogs(key, token):
            try:
                return real(key, token)
            finally:
                self.done.set()
        p = mock.patch.object(story, "discogs", discogs)
        p.start()
        self.addCleanup(p.stop)

    def tearDown(self):
        self.assertEqual(self.src.unexpected, [])
        self.assertEqual(self.blocked, [], "밖으로 나가려던 요청이 있었습니다")

    def play_once(self):
        """같은 곡이 DWELL 넘게 나왔다고 알린다(/api/now 가 매초 부르는 것처럼 두 번)."""
        self.done.clear()
        k1 = songstore.seen(self.SONG)
        k2 = songstore.seen(self.SONG)
        self.assertEqual(k1, k2)
        return k1

    def wait(self, cond, what, timeout=15.0):
        t = time.monotonic()
        while not cond():
            if time.monotonic() - t > timeout:
                self.fail(f"{what}: {timeout}초 안에 끝나지 않았습니다")
            time.sleep(0.05)

    def test_second_play_uses_saved(self):
        key = self.play_once()
        self.assertEqual(key, story.song_key(self.SONG))
        self.wait(lambda: story._get("checked", key) is not None, "첫 재생 작업")
        first_calls = len(self.src.calls)
        self.assertGreater(first_calls, 0, "첫 재생에서는 원천에 물어야 합니다")
        self.assertTrue(story._get("lyrics", key)["found"])

        # 같은 실행에서 다시 나와도 다시 맡기지 않는다
        self.done.clear()
        songstore.seen(self.SONG)
        time.sleep(0.3)
        self.assertFalse(self.done.is_set())

        # 서버를 다시 켠 것처럼 메모리를 비우고 두 번째 재생
        songstore._done.clear()
        songstore._watch.update(key=None, since=0.0)
        self.play_once()
        self.assertTrue(self.done.wait(15), "두 번째 재생 작업이 끝나지 않았습니다")
        time.sleep(0.2)
        self.assertEqual(len(self.src.calls), first_calls,
                         f"두 번째 재생에서 원천을 다시 불렀습니다: {self.src.calls[first_calls:]}")
        self.assertEqual(story.gather(self.SONG)["lyrics"]["plain"], "라라라")

    def test_recheck_after_a_day(self):
        """하루가 지난 저장본은 뒤에서 다시 묻는다(그래도 «없음»으로 덮지 않는다)."""
        key = self.play_once()
        self.wait(lambda: story._get("checked", key) is not None, "첫 재생 작업")
        n = len(self.src.calls)
        # 하루 전에 확인한 것으로 만들고 가사 원천은 이제 «없음»으로 답한다
        db.conn().execute("UPDATE story_cache SET at = ? WHERE kind = 'checked' AND key = ?",
                          (time.time() - songstore.RECHECK - 60, key))
        db.conn().commit()
        self.src.http = lambda url: (test_story.http_404(url) if "lrclib.net/api/get" in url
                                     else [] if "lrclib.net/api/search" in url else None)
        songstore._done.clear()
        songstore._watch.update(key=None, since=0.0)
        self.play_once()
        # 다시 확인이 끝나면 «확인함» 시각이 지금으로 바뀐다(작업의 마지막 일)
        self.wait(lambda: db.row("SELECT at FROM story_cache WHERE kind = 'checked' AND key = ?", (key,))["at"]
                  > time.time() - 60, "다시 확인 작업")
        self.assertTrue(any(c[0] == "http" and "lrclib" in c[1] for c in self.src.calls[n:]), "가사를 다시 물어야 합니다")
        self.assertEqual(story._get("lyrics", key)["plain"], "라라라", "«없음»으로 덮으면 안 됩니다")


class SecondPlayPeople(SecondPlay):
    """여럿이 함께한 곡·작곡가가 있는 곡(12-14): 곡 서랍이 함께 적힌 사람들과 작곡가의 글까지 받아 둔다.
    위의 두 시험(두 번째 재생은 원천을 다시 부르지 않는다·하루 뒤 다시 확인)도 이 곡으로 한 번 더 돈다."""
    SONG = {"title": "Song", "artist": "Artist One & Artist Two", "album": "Album", "length": 200, "composer": "Some Composer"}

    def setUp(self):
        super().setUp()
        base_wd, base_wiki = self.src.wd, self.src.wiki

        def wd(params):     # «Artist One»만 위키데이터에 하나뿐인 음악가로 있다
            if params.get("action") == "wbsearchentities" and params.get("search") == "Artist One":
                return {"search": [{"id": "Q1"}]}
            if params.get("action") == "wbgetentities" and params.get("ids") == "Q1":
                return {"entities": test_story.entity("Q1", "one", {"enwiki": "Artist One"})}
            return base_wd(params)
        self.src.wd = wd
        self.src.wiki = lambda url: (test_story.extract("Artist One is a musician from somewhere far away. " * 2)
                                     if "extracts" in url and "Artist+One" in url else base_wiki(url))

    def test_people_and_composer_prefetched(self):
        key = self.play_once()
        self.wait(lambda: story._get("checked", key) is not None, "첫 재생 작업")
        self.assertTrue(story._get("artist", story._norm("Artist One"))["found"])
        # 검토(12-14): 함께 적힌 나머지 사람은 미리 받지 않는다(탭을 열 때 받는다 — 번역에 구독 사용량이 든다)
        self.assertIsNone(story._get("artist", story._norm("Artist Two")), "함께 적힌 사람은 미리 받지 않습니다")
        self.assertIsNotNone(story._get("artist", story._norm("Some Composer")), "작곡가도 받아 둡니다")


class QuietStart(SongStoreBase):
    """곡이 시작하고 QUIET(20초) 동안은 미리 받기를 줄에 넣지 않는다(2026-12-15). 시간은 time.monotonic 을 바꿔 센다."""
    SONG = {"title": "Song", "artist": "Artist", "album": "Album", "length": 200}

    def setUp(self):
        super().setUp()
        self.t = 1000.0
        p = mock.patch.object(songstore.time, "monotonic", lambda: self.t)
        p.start()
        self.addCleanup(p.stop)
        self.queued = []
        q = mock.patch.object(songstore._q, "put_nowait", self.queued.append)
        q.start()
        self.addCleanup(q.stop)

    def test_waits_for_quiet_after_start(self):
        key = songstore.seen(self.SONG, position=0.0)
        self.assertAlmostEqual(songstore.quiet_left(key), songstore.QUIET)
        self.t += songstore.DWELL + 1                        # 8초는 지났지만 20초는 아직
        songstore.seen(self.SONG, position=9.0)
        self.assertEqual(self.queued, [])
        self.assertAlmostEqual(songstore.quiet_left(key), songstore.QUIET - songstore.DWELL - 1)
        self.assertEqual(songstore.quiet_left("다른 곡"), 0.0, "지금 곡이 아니면 기다리지 않는다")
        self.t = 1000.0 + songstore.QUIET
        songstore.seen(self.SONG, position=20.0)
        self.assertEqual(len(self.queued), 1)
        self.assertEqual(songstore.quiet_left(key), 0.0)

    def test_first_seen_mid_song_does_not_wait(self):
        key = songstore.seen(self.SONG, position=95.0)        # 서버를 곡 중간에 켰다
        self.assertEqual(songstore.quiet_left(key), 0.0)
        self.t += songstore.DWELL
        songstore.seen(self.SONG, position=103.0)
        self.assertEqual(len(self.queued), 1, "8초만 이어지면 받는다")

    def test_engine_restart_is_not_a_new_song(self):
        """75: 엔진을 다시 띄워 같은 곡을 이어 틀어도(같은 곡 열쇠) 조용한 시간을 다시 세지 않는다."""
        key = songstore.seen(self.SONG, position=0.0)
        self.t += songstore.QUIET + 1
        self.assertEqual(songstore.seen(self.SONG, position=21.0), key)
        self.assertEqual(songstore.quiet_left(key), 0.0)

    def test_restart_counts_again(self):
        """0.5.0: Apple Music 레이트 맞추기가 곡을 처음으로 되감으면 조용한 시간을 다시 센다(main._am_after_tick)."""
        key = songstore.seen(self.SONG, position=0.0)
        self.t += 6
        songstore.restart(key)
        self.assertAlmostEqual(songstore.quiet_left(key), songstore.QUIET)
        self.assertAlmostEqual(songstore.quiet_now(), songstore.QUIET)
        songstore.restart("다른 곡")
        self.assertAlmostEqual(songstore.quiet_left(key), songstore.QUIET, msg="다른 곡이면 바꾸지 않는다")


if __name__ == "__main__":
    unittest.main()
