"""MusicBrainz 가 답하지 않을 때: 차단기 · 화면이 기다리는 시간의 한도 · «없음»과 «못 물음» · 나중에 채우기.

밖의 답은 urlopen 자리에서 지어낸다(Slow). story 의 진짜 코드(간격·차단기·저장)가 그대로 돈다.
- 뒤 작업의 시험은 가짜 시계(Clock)로 한다: 기다리기와 느린 답이 시계만 돌린다.
- 화면 요청의 시험은 스레드가 함께 돌아 진짜 시계를 쓴다. 모든 시간을 SCALE 로 줄인다(15초 → 0.75초, 한도 5초 → 0.25초).
"""
import io
import json
import threading
import time
import types
import unittest
import urllib.error
import urllib.parse
from unittest import mock

import _util
from app import db, people, songstore, story

SCALE = 0.05
SONG = {"title": "Song", "artist": "Jan Garbarek", "album": "Twelve Moons", "album_artist": "Jan Garbarek", "composer": "Some Composer",
        "length": 200, "genre": "재즈", "year": "1993", "source": "Apple Music"}
IDS = {"Jan Garbarek": "a-jan", "Some Composer": "a-comp"}
REC = {"id": "rec-1", "title": "Song", "score": 100, "length": 200000, "first-release-date": "1993",
       "artist-credit": [{"name": "Jan Garbarek", "artist": {"id": "a-jan", "name": "Jan Garbarek"}}],
       "releases": [{"id": "rel-1", "title": "Twelve Moons", "date": "1993", "release-group": {"id": "rg-1"}}], "relations": []}


class Clock:
    """가짜 시계. 기다리기(sleep)는 시계만 돌린다."""

    def __init__(self):
        self.t = 5000.0
        self.time = time.time

    def monotonic(self):
        return self.t

    def sleep(self, s):
        self.t += max(0.0, s)


class Slow:
    """지어낸 바깥 세계. MusicBrainz 만 delay 초 뒤 mode 로 답한다: ok | 503 | timeout | refused. 나머지는 바로 답한다."""

    def __init__(self, clock, delay=15.0, mode="503"):
        self.clock, self.delay, self.mode = clock, delay, mode
        self.calls, self.mb_at = [], []

    def count(self, what="mb"):
        return sum(w == what for w, _ in self.calls)

    def __call__(self, req, *a, timeout=None, **kw):
        u = urllib.parse.urlsplit(req.full_url)
        q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
        what = {"musicbrainz.org": "mb", "lrclib.net": "lyrics", "itunes.apple.com": "apple", "api.discogs.com": "discogs"}.get(u.hostname, "wiki")
        self.calls.append((what, req.full_url))
        out = getattr(self, what)(u.path, q)
        body = io.BytesIO(json.dumps(out).encode())
        body.__enter__ = lambda: body
        return body

    def mb(self, path, q):
        start = self.clock.monotonic()
        self.clock.sleep(self.delay)
        self.mb_at.append((start, self.clock.monotonic()))
        if self.mode == "503":
            raise urllib.error.HTTPError("mb", 503, "Service Unavailable", {}, io.BytesIO())
        if self.mode == "timeout":
            raise TimeoutError("timed out")
        if self.mode == "refused":
            raise urllib.error.URLError("refused")
        if path.endswith("/artist"):
            name = q["query"].strip('"')
            return {"artists": [{"id": IDS[name], "name": name, "score": 100}] if name in IDS else []}
        if path.endswith("/recording"):
            return {"recordings": [REC]}
        return REC if "/recording/" in path else {"relations": [], "releases": []}

    def lyrics(self, path, q):
        return {"plainLyrics": "라라라", "syncedLyrics": "", "instrumental": False}

    def apple(self, path, q):
        if path == "/search":
            return {"results": [{"artistName": "Jan Garbarek", "artistId": 7}]}
        return {"results": [{"wrapperType": "collection", "collectionName": "Twelve Moons", "releaseDate": "1993-04-01T00:00:00Z",
                             "copyright": "℗ 1993 ECM Records GmbH", "primaryGenreName": "재즈", "trackCount": 12}]}

    def discogs(self, path, q):
        if path == "/database/search":
            return {"results": [{"id": 9, "title": "Jan Garbarek - Twelve Moons", "format": ["CD"]}]}
        return {"id": 9, "title": "Twelve Moons", "artists": [{"name": "Jan Garbarek", "id": 1}], "labels": [{"name": "ECM Records", "catno": "ECM 1500"}],
                "tracklist": [{"title": "Song", "type_": "track"}]}

    def wiki(self, path, q):
        """번호로 찾으면 글이 있고, 이름으로는 찾지 못한다."""
        if q.get("list") == "search":
            return {"query": {"search": [{"title": "Q1"}] if "a-jan" in q["srsearch"] else []}}
        if q.get("action") == "wbgetentities":
            return {"entities": {"Q1": {"claims": {"P434": [{"mainsnak": {"datavalue": {"value": "a-jan"}}}]}, "sitelinks": {"kowiki": {"title": "얀 가바렉"}}}}}
        if q.get("action") == "wbsearchentities":
            return {"search": []}
        return {"query": {"pages": {"1": {"extract": "얀 가바렉은 노르웨이의 색소폰 연주자이다. " * 20} if q.get("titles") == "얀 가바렉" else {}}}}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = _util.tmpdir(self)
        _util.fresh_db(self.tmp / "library.db")
        self.cfg = types.SimpleNamespace(use_musicbrainz=True, use_lyrics=True, use_wikipedia=True, use_discogs=True, use_ai=False,
                                         use_apple_music=True, contact="", data_dir=self.tmp, discogs_token="t")
        self.addCleanup(setattr, story, "_CFG", story._CFG)
        self.addCleanup(setattr, story, "on_put", story.on_put)
        self.addCleanup(setattr, story, "on_answer", story.on_answer)
        story.init(self.cfg)
        story.on_put = story.on_answer = None
        self.addCleanup(story.init)                     # 다음 시험에 쉬는 중인 차단기를 남기지 않는다
        self.key = story.song_key(SONG)
        for name, v in (("_store", "KR"), ("_last_mb", 0.0), ("_last_apple", 0.0), ("_last_wiki", 0.0), ("_last_dg", 0.0)):
            self.patch(story, name, v)

    def patch(self, obj, name, value):
        p = mock.patch.object(obj, name, value)
        p.start()
        self.addCleanup(p.stop)

    def saved(self, kind, key=None):
        return story._get(kind, key or self.key)


class Back(Base):
    """뒤 스레드의 길. 가짜 시계."""

    def setUp(self):
        super().setUp()
        self.clock = Clock()
        self.web = Slow(self.clock)
        self.patch(story, "time", self.clock)
        self.patch(songstore, "time", self.clock)
        self.patch(urllib.request, "urlopen", self.web)
        story.set_background(True)
        self.addCleanup(story.set_background, False)
        self.patch(songstore, "_cfg", self.cfg)
        self.catch_up = songstore._catch_up
        self.patch(songstore, "_catch_up", lambda: None)            # 다른 시험이 띄워 둔 곡 서랍 스레드가 끼어들지 않게
        songstore._owed.clear()
        self.addCleanup(songstore._owed.clear)
        songstore._watch.update(key=self.key, since=0.0, start=0.0, sent=True, end=None)
        self.addCleanup(songstore._watch.update, key=None, since=0.0, start=0.0, sent=False)

    def ask(self):
        return story._mb_get("artist", query='"Jan Garbarek"')

    def fail(self, n=1, kind=OSError):
        for _ in range(n):
            with self.assertRaises(kind):
                self.ask()


class Breaker(Back):
    def test_opens_probes_once_and_closes(self):
        self.fail(2)
        self.assertEqual(self.web.count(), 2, "늦은 실패는 그 자리에서 다시 묻지 않는다")
        self.assertAlmostEqual(story.mb_resting(), story.MB_REST, delta=0.1)
        t = self.clock.t
        self.fail(5, story.MBResting)
        self.assertEqual((self.web.count(), self.clock.t), (2, t), "쉬는 동안에는 나가지도 기다리지도 않는다")
        for n, rest in enumerate((600, 1200, 1800, 1800), 3):       # 떠 볼 때마다 한 번만 묻고 두 배로 쉰다
            self.clock.t += story.mb_resting()
            self.fail()
            self.fail(1, story.MBResting)
            self.assertEqual(self.web.count(), n)
            self.assertAlmostEqual(story.mb_resting(), rest, delta=0.1)
        self.clock.t += 1800
        self.web.mode, self.web.delay = "ok", 0.2
        self.ask()
        self.assertEqual((story.mb_resting(), story._brk["rest"], story._brk["score"]), (0.0, 0.0, 0))
        self.web.mode = "503"
        self.web.delay = 15
        self.fail()
        self.assertEqual(story.mb_resting(), 0, "풀린 뒤에는 처음부터 센다")

    def test_every_kind_of_silence_counts(self):
        for mode in ("503", "timeout", "refused"):
            with self.subTest(mode):
                story.init()
                self.web.mode = mode
                self.fail(2)
                self.assertGreater(story.mb_resting(), 0)

    def test_quick_503_is_asked_again(self):
        """여느 때의 잦은 503 은 예전처럼 네 번까지 묻는다. 네 번 다 안 되면 쉰다."""
        self.web.delay = 0.2
        self.fail()
        self.assertEqual(self.web.count(), 4)
        self.assertGreater(story.mb_resting(), 0)

    def test_answer_that_says_no_is_an_answer(self):
        self.fail()
        with mock.patch.object(self.web, "mb", side_effect=urllib.error.HTTPError("mb", 404, "Not Found", {}, io.BytesIO())):
            self.fail(3, urllib.error.HTTPError)
        self.assertEqual((story._brk["score"], story.mb_resting()), (0, 0.0))

    def test_failures_far_apart_do_not_add_up(self):
        self.fail()
        self.clock.t += story.MB_FORGET + 1
        self.fail()
        self.assertEqual(story.mb_resting(), 0)

    def test_one_second_rule(self):
        self.web.delay = 0.2
        self.fail()                                                 # 503 네 번
        self.clock.t += story.mb_resting()
        self.web.mode = "ok"
        for _ in range(3):
            self.ask()
        gaps = [b[0] - a[1] for a, b in zip(self.web.mb_at, self.web.mb_at[1:])]
        self.assertEqual(len(gaps), 6)
        self.assertGreaterEqual(min(gaps), 1.0)

    def test_switched_off_is_not_a_failure(self):
        self.cfg.use_musicbrainz = False
        self.fail(3, story.ServiceOff)
        self.assertEqual((self.web.count(), story._brk["score"]), (0, 0))


class NotAsked(Back):
    def test_silence_is_never_saved_as_none(self):
        """답을 못 받은 채로 약력을 이름으로 찾다 못 찾아도 «없음»으로 적지 않는다."""
        self.assertTrue(songstore._current(self.key, SONG, {}))
        rows = {(r["kind"], r["key"]) for r in db.rows("SELECT kind, key FROM story_cache")}
        self.assertFalse({k for k, _ in rows} & {"mb", "mbartist", "mbleader", "artist", "checked"}, rows)
        self.assertTrue({"lyrics", "discogs", "applealbum"} <= {k for k, _ in rows}, "다른 곳의 것은 저장한다")
        self.assertEqual(self.web.count(), 2)
        wiki = self.web.count("wiki")
        d = story.artist(self.key)
        self.assertEqual(d["why"], story.MB_WHY, "«찾지 못했습니다»라고 하지 않는다")
        self.assertEqual(self.web.count("wiki"), wiki, "위키백과에 거듭 묻지 않는다")
        self.assertEqual(story.album(self.key)["why"], story.MB_WHY)

    def test_real_none_is_saved(self):
        self.web.mode, self.web.delay = "ok", 0.2
        self.cfg.discogs_token = ""
        song = SONG | {"artist": "Nobody", "album_artist": "Nobody", "composer": ""}
        with mock.patch.object(self.web, "apple", lambda path, q: {"results": []}), \
                mock.patch.dict(REC, {"title": "다른 곡"}):
            songstore._watch["key"] = key = story.song_key(song)
            songstore._current(key, song, {})
        self.assertFalse(self.saved("mb", key)["found"])
        self.assertFalse(self.saved("artist", "nobody")["found"])
        self.assertIsNotNone(self.saved("checked", key))
        self.assertIn("찾지 못했습니다", story.artist(key)["why"])

    def test_off_keeps_the_old_way(self):
        self.cfg.use_musicbrainz = False
        songstore._current(self.key, SONG, {})
        self.assertFalse(self.saved("artist", story._norm("Jan Garbarek"))["found"], "꺼 둔 것은 못 물은 것이 아니다")
        self.assertFalse(songstore._owed)


class OthersFirst(Back):
    def test_apple_and_discogs_come_before_the_second_question(self):
        """첫 물음에 답이 없으면 Apple 음반 정보·Discogs·ECM 을 약력(또 MusicBrainz 에 묻는다)보다 먼저 받는다."""
        order = []
        self.patch(songstore, "_after", lambda key, song: order.append("after"))
        real = story._put
        self.patch(story, "_put", lambda kind, *a, **kw: (order.append(kind), real(kind, *a, **kw))[1])
        self.assertTrue(songstore._steps(self.key, SONG, lambda: True))
        self.assertEqual([k for k in order if k in ("lyrics", "applealbum", "discogs", "after")], ["lyrics", "applealbum", "discogs", "after"])
        second = self.web.mb_at[1][0]
        self.assertEqual(self.web.count(), 2)
        self.assertLess(self.web.mb_at[0][1], second)
        self.assertLess([i for i, c in enumerate(self.web.calls) if c[0] == "discogs"][-1],
                        [i for i, c in enumerate(self.web.calls) if c[0] == "mb"][-1])
        self.web.mode, self.web.delay = "ok", 0.2
        self.clock.t += story.mb_resting()
        self.assertTrue(songstore._steps(self.key, SONG, lambda: True))
        self.assertEqual(order.count("after"), 2, "다 받았을 때 한 번 더 맡긴다(음반사가 새로 보일 수 있다)")


class CatchUp(Back):
    def later(self):
        self.clock.t += max(story.mb_resting(), songstore._owed_at - self.clock.t, 0)

    def test_filled_when_it_answers_again(self):
        songstore._current(self.key, SONG, {})
        self.assertIn(self.key, songstore._owed)
        n = len(self.web.calls)
        self.catch_up()
        self.assertEqual(len(self.web.calls), n, "쉬는 동안에는 아무것도 묻지 않는다")
        self.later()
        self.catch_up()                                       # 아직도 답하지 않는다: 하나만 떠 본다
        self.assertEqual([w for w, _ in self.web.calls[n:]], ["mb"])
        self.web.mode, self.web.delay = "ok", 0.2
        self.later()
        self.catch_up()
        self.assertTrue(self.saved("mb")["found"])
        self.assertTrue(self.saved("artist", "mb:a-jan")["found"], "번호로 찾는 약력까지")
        self.assertIsNotNone(self.saved("checked"))
        self.assertFalse(songstore._owed)
        self.assertEqual((self.web.count("lyrics"), self.web.count("discogs")), (1, 2), "받아 둔 것은 다시 묻지 않는다")

    def test_next_song_too_and_dropped_when_passed(self):
        nxt = SONG | {"title": "Next"}
        nkey = story.song_key(nxt)
        self.patch(songstore, "_next_tag", lambda: "n")
        self.patch(songstore, "_next_song", lambda tag: nxt)
        songstore._current(self.key, SONG, {})
        songstore._ahead(self.key)
        self.assertEqual(set(songstore._owed), {self.key, nkey})
        self.assertIsNone(self.saved("checked", nkey), "빠진 것이 있으면 «확인함»이 아니다")
        self.web.mode, self.web.delay = "ok", 0.2
        self.later()
        with mock.patch.dict(REC, {"title": "Next"}):
            self.catch_up()
        self.assertFalse(songstore._owed)
        self.assertIsNotNone(self.saved("mb", nkey))
        songstore._owe(nkey, nxt, self.key, lambda: True)
        songstore._watch["key"] = "다른 곡"
        self.catch_up()
        self.assertFalse(songstore._owed, "지나간 곡은 잊는다")

    def test_one_missed_question_is_asked_again(self):
        """쉬기까지는 가지 않은 실패 하나도 1분 뒤 다시 받는다."""
        real, left = self.web.mb, [1]

        def once(path, q):
            self.web.mode = "timeout" if left and left.pop() else "ok"
            return real(path, q)
        self.web.mb, self.web.delay = once, 0.2
        songstore._current(self.key, SONG, {})
        self.assertEqual(story.mb_resting(), 0)
        self.assertIsNone(self.saved("mb"))
        self.catch_up()
        self.assertIsNone(self.saved("mb"), "1분은 기다린다")
        self.later()
        self.catch_up()
        self.assertTrue(self.saved("mb")["found"])


class Harvest(Back):
    def test_goes_on_with_discogs_and_says_so(self):
        con = db.conn()
        con.execute("INSERT INTO albums(id, key, title, album_artist) VALUES (1, 'G/a/Twelve Moons', 'Twelve Moons', 'Jan Garbarek')")
        for n in range(4):
            con.execute("INSERT INTO tracks(id, path, album_id, track_no, title, artist, duration) VALUES (?,?,1,?,?,'Jan Garbarek',200)",
                        (n + 1, f"/x/{n}.flac", n, f"Song {n}"))
        con.commit()
        self.patch(people, "_wait_quiet", lambda: None)
        people._harvest.update(fetched=0, stop=False, running=True)
        people._harvest_run(True, True, lambda key: story.discogs(key, "t"), story.musicbrainz)
        self.assertEqual((self.web.count(), self.web.count("discogs"), people._harvest["fetched"]), (2, 2, 1))
        self.assertIn("MusicBrainz 가 답하지 않아", people._harvest["why"])


class Front(Base):
    """화면이 부른 요청. 진짜 스레드·진짜 시계, 시간은 SCALE 배."""

    def setUp(self):
        super().setUp()
        self.web = Slow(time, 15 * SCALE)
        self.patch(urllib.request, "urlopen", self.web)
        for name in ("MB_WAIT", "MB_WAIT_LATE", "MB_WAIT_ASKED", "MB_SLOW", "APPLE_GAP"):
            self.patch(story, name, getattr(story, name) * SCALE)
        self.patch(story, "MB_TRY_FRONT", ((1.1 * SCALE, 2 * SCALE), 8.0 * SCALE))
        self.patch(story, "MB_TRY_BACK", ((1.1 * SCALE, 2 * SCALE), 10.0 * SCALE))
        self.told = []
        story.on_answer = self.told.append
        self.addCleanup(self.idle)

    def idle(self):
        """뒤에서 이어지던 일이 끝나기를 기다린다(다음 시험의 데이터베이스에 적지 않게)."""
        t = time.monotonic()
        while story._jobs and time.monotonic() - t < 20:
            time.sleep(0.01)
        self.assertFalse(story._jobs)

    def timed(self, fn, *a, **kw):
        t = time.monotonic()
        out = fn(*a, **kw)
        return out, (time.monotonic() - t) / SCALE

    def test_first_answer_within_the_limit_with_the_rest(self):
        """MusicBrainz 가 매번 15초 걸려 503 을 줘도 첫 답이 5초 안에 오고 다른 곳의 것이 들어 있다."""
        d, took = self.timed(story.gather, SONG)
        self.assertLess(took, 5.0)
        self.assertIn(d["mb"]["why"], (story.MB_LATE, story.MB_WHY))
        self.assertTrue(d["mb"]["temporary"])
        self.assertEqual(d["lyrics"]["plain"], "라라라")
        self.assertIn(["작곡", "Some Composer", story._tag_from(SONG)], d["fill"]["facts"])
        self.assertTrue(d["fill"]["more"])
        f = story.fill(self.key)
        self.assertIn(["레이블", "ECM Records GmbH", "Apple Music"], f["facts"])
        self.assertIn("ECM Records ECM 1500", story.discogs(self.key, "t")["labels"])
        self.assertIsNone(self.saved("mb"))
        self.idle()
        _, took = self.timed(story.gather, SONG)                    # 두 번째 실패로 쉬기 시작한다
        self.assertLess(took, 5.0)
        self.idle()
        self.assertGreater(story.mb_resting(), 0)
        n = self.web.count()
        d, took = self.timed(story.gather, SONG)
        self.assertLess(took, 1.5, "쉬는 동안에는 기다리지 않는다")
        self.assertEqual((d["mb"]["why"], self.web.count()), (story.MB_WHY, n))

    def test_bio_tab_limit(self):
        story._put("song", self.key, SONG | {"artist": "One & Two & Three", "album_artist": "Four"})
        with mock.patch.object(story, "_wd_entity", lambda *a, **kw: None):
            d, took = self.timed(story.artist, self.key)
        self.assertLess(took, 5.0, "여러 이름을 찾아도 한 요청의 한도는 하나다")
        self.assertIn(d["why"], (story.MB_LATE, story.MB_WHY))
        self.assertFalse(db.rows("SELECT * FROM story_cache WHERE kind = 'artist'"))

    def test_waits_only_once_for_a_question_already_late(self):
        """이미 한도를 넘겨 기다리는 물음이 있거나 바로 앞이 늦게 실패했으면, 다음 화면 요청은 한도를 다시 채우지 않는다."""
        self.timed(story.gather, SONG)
        for _ in range(2):
            t = time.monotonic()
            self.assertTrue(story.musicbrainz(SONG)["temporary"])
            self.assertLess((time.monotonic() - t) / SCALE, 1.5)
            self.idle()                                             # 첫 바퀴는 묻는 중, 둘째는 늦게 실패한 뒤다

    def test_late_answer_is_saved_and_told(self):
        """느려도 답은 한다: 화면은 먼저 돌려받고, 뒤에서 받은 것이 저장되고 알려진다."""
        self.web.mode, self.web.delay = "ok", 3 * SCALE
        self.patch(story, "MB_SLOW", 5.0)
        d, took = self.timed(story.gather, SONG)
        self.assertLess(took, 5.0)
        self.assertEqual(d["mb"]["why"], story.MB_LATE)
        self.idle()
        self.assertTrue(self.saved("mb")["found"])
        self.assertEqual(self.told, [("mb", self.key)])
        n = len(self.web.calls)
        self.assertTrue(story.gather(SONG)["mb"]["found"])
        self.assertEqual(len(self.web.calls), n)

    def test_quick_answer_is_not_late(self):
        self.web.mode, self.web.delay = "ok", 0.0
        self.patch(story, "MB_TRY_FRONT", ((0.0, 0.0), 8.0))
        self.patch(story, "MB_WAIT", 4.0)
        self.assertTrue(story.gather(SONG)["mb"]["found"])
        self.assertEqual(self.told, [])

    def test_same_song_is_asked_once(self):
        """곡 서랍이 찾는 중인 곡을 화면이 열면 같은 물음을 또 보내지 않는다. 뒤 작업이 화면에 차례를 넘기느라 서로 기다리지도 않는다."""
        self.web.mode, self.web.delay = "ok", 0.05
        self.patch(story, "MB_WAIT", 4.0)

        def back():
            story.set_background(True)
            story.gather(SONG)
        t = threading.Thread(target=back)
        t.start()
        while not self.web.count():
            time.sleep(0.005)
        d, took = self.timed(story.gather, SONG)
        t.join(10)
        self.assertTrue(d["mb"]["found"])
        self.assertLess(took * SCALE, 2.0)
        self.assertEqual(self.web.count(), 3, "아티스트·녹음 찾기·녹음 하나씩")

    def test_button_probes_while_resting_and_keeps_the_old(self):
        story._brk.update(score=4, rest=300.0, until=time.monotonic() + 300)
        old = {"found": True, "v": story.MB_VERSION, "id": "rec-0", "title": "전에 받은 것"}
        story._put("mb", self.key, old)
        story._put("lyrics", self.key, {"found": True, "plain": "라라라"})
        self.web.delay = 0.0
        d = story.gather(SONG, refresh=True)
        self.assertEqual(self.web.count(), 1, "쉬는 중이어도 한 번은 떠 본다")
        self.assertEqual((d["mb"]["id"], d["mb"]["why"], d["refreshed"]), ("rec-0", story.MB_KEPT, {"before": True, "after": False}))
        self.assertEqual(self.saved("mb"), old, "답을 못 받았으면 버린 것을 되돌린다")
        self.assertGreater(story.mb_resting(), 290, "누른 것 때문에 더 오래 쉬지 않는다")
        self.assertLess(story.mb_resting(), 301)
        self.web.mode = "ok"
        d = story.gather(SONG, refresh=True)
        self.assertEqual((d["mb"]["id"], d["refreshed"]["after"], story.mb_resting()), ("rec-1", True, 0.0))

    def test_screen_is_told_only_about_the_current_song(self):
        self.addCleanup(songstore._watch.update, key=None)
        songstore._watch["key"] = self.key
        n = songstore.rev()
        songstore._answered(("mb", "지나간 곡"))
        self.assertEqual(songstore.rev(), n)
        songstore._answered(("mb", self.key))
        self.assertEqual(songstore.rev(), n + 1)

    def test_holding_asks_nothing(self):
        with story.holding():
            d = story.gather(SONG)
        self.assertEqual((d["mb"]["why"], self.web.calls), (story.WAIT_WHY, []))


if __name__ == "__main__":
    unittest.main()
