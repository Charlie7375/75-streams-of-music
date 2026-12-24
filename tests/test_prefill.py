"""내 음반 미리 받아 두기(0.5.20, app/prefill.py). 지어낸 보관함·지어낸 답. 밖의 원천은 urlopen 자리에서 가짜(Web)가 답한다 —
요청을 만드는 story 의 진짜 코드(간격·스위치·저장)가 그대로 돈다. 기다리기(time.sleep)는 건너뛰고, 뒤 스레드는 띄우지 않는다."""
import io
import json
import os
import re
import subprocess
import time
import types
import unittest
import urllib.error
import urllib.parse
from pathlib import Path
from unittest import mock

import _util
from app import db, prefill, songstore, story

ARTISTS = {"Mira Solvang": "a-mira", "Tomas Vale": "a-tomas", "Arne Holt": "a-arne"}
EN = "Mira Solvang is an invented pianist who exists only in this test, and nowhere else at all."


class Resp:
    def __init__(self, data):
        self.data = json.dumps(data).encode()

    def read(self, n=-1):
        return self.data

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class Web:
    """지어낸 바깥 세계. down: 답하지 않는 곳(주소의 일부). calls: (서비스, 주소)."""

    def __init__(self):
        self.calls, self.down = [], set()

    def count(self, what):
        return sum(w == what for w, _ in self.calls)

    def __call__(self, req, *a, **kw):
        url = req.full_url
        u = urllib.parse.urlsplit(url)
        q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
        what = {"musicbrainz.org": "mb", "lrclib.net": "lyrics", "api.discogs.com": "discogs", "www.wikidata.org": "wiki"}.get(u.hostname, "wiki")
        self.calls.append((what, url))
        if any(d in url for d in self.down):
            raise urllib.error.URLError("시험: 답하지 않음")
        return Resp(getattr(self, what)(u.path, q, url))

    def mb(self, path, q, url):
        if path.endswith("/artist"):
            name = re.sub(r'["\\]', "", q["query"])
            return {"artists": [{"id": ARTISTS[name], "name": name, "score": 100}] if name in ARTISTS else []}
        if path.endswith("/recording"):
            title = re.search(r'recording:"([^"]+)"', q["query"]).group(1)
            return {"recordings": [] if title == "Lost" else [self.rec(title)]}
        if "/recording/" in path:
            return self.rec(urllib.parse.unquote(path.rsplit("/", 1)[-1])[4:])
        return {"relations": [], "releases": [], "release-groups": []}

    def rec(self, title):
        album = "Glass" if title.startswith("G") else "North"
        who = "Mira Solvang" if album == "Glass" else "Tomas Vale"
        return {"id": f"rec-{title}", "title": title, "score": 100, "length": 100000,
                "artist-credit": [{"name": who, "artist": {"id": ARTISTS[who], "name": who}}],
                "releases": [{"id": f"rel-{album}", "title": album, "date": "2001", "release-group": {"id": f"rg-{album}"}}],
                "relations": [{"type": "performance", "target-type": "work", "work": {"title": title, "relations": [
                    {"type": "composer", "target-type": "artist", "artist": {"id": "a-arne", "name": "Arne Holt"}}]}}]}

    def lyrics(self, path, q, url):
        if path.endswith("/get"):
            raise urllib.error.HTTPError(url, 404, "없음", {}, io.BytesIO())
        return []

    def wiki(self, path, q, url):
        if q.get("list") == "search":
            return {"query": {"search": [{"title": "Q" + q["srsearch"].rsplit("=", 1)[-1]}]}}
        if q.get("action") == "wbgetentities":
            qid = q["ids"]
            prop, val = ("P436" if "rg-" in qid else "P434"), qid[1:]
            links = {"Qa-mira": {"enwiki": {"title": "Mira"}}, "Qa-tomas": {"kowiki": {"title": "토마스"}}, "Qrg-Glass": {"enwiki": {"title": "Glass"}}}
            return {"entities": {qid: {"claims": {prop: [{"mainsnak": {"datavalue": {"value": val}}}]}, "sitelinks": links.get(qid, {})}}}
        text = {"Mira": EN, "Glass": "Glass is an invented album made for this test only, with four songs on it.", "토마스": "토마스는 지어낸 사람이다. " * 40}
        return {"query": {"pages": {"1": {"extract": text.get(q.get("titles"), "")}}}}

    def discogs(self, path, q, url):
        if path == "/database/search":
            t = q.get("release_title") or "x"
            return {"results": [{"id": 7, "title": f"Someone - {t}", "format": ["CD"], "community": {"have": 1}}]}
        return {"id": 7, "title": "Glass", "artists": [{"name": "Mira Solvang", "id": 1}], "labels": [{"name": "Test", "catno": "T 1"}],
                "tracklist": [{"title": "Gold", "type_": "track"}, {"title": "Green", "type_": "track"}]}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = _util.tmpdir(self)
        _util.fresh_db(self.tmp / "library.db")
        self.cfg = types.SimpleNamespace(use_musicbrainz=True, use_lyrics=True, use_wikipedia=True, use_discogs=True, use_ai=False, use_prefill=True,
                                         use_apple_music=False, contact="", data_dir=self.tmp, discogs_token="t", ai_backend="claude_code")
        for obj, name in ((story, "_CFG"), (story, "on_put"), (prefill, "_cfg"), (prefill, "_songs"), (prefill, "_song"), (prefill, "_rep"),
                          (prefill, "_scan_done"), (prefill, "_scanning"), (prefill, "_others")):
            self.addCleanup(setattr, obj, name, getattr(obj, name))
        story.init(self.cfg)
        story.on_put = None
        self.addCleanup(story.set_background, False)
        story.set_background(True)
        self.reset()
        songstore._watch.update(key=None, since=0.0, end=None)
        self.web = Web()
        self.slept = []
        for p in (mock.patch("urllib.request.urlopen", self.web), mock.patch.object(time, "sleep", self.slept.append),
                  mock.patch.object(story, "_ai_write", self.write), mock.patch.object(story, "ai_ready", lambda: {"ready": self.ready})):
            p.start()
            self.addCleanup(p.stop)
        self.wrote, self.write_fails, self.ready = [], False, True
        self.scan, self.other = 1.0, ""
        self.album(1, "Glass", "Mira Solvang", ["Gold", "Green"], plays=0)
        self.album(2, "North", "Tomas Vale", ["Noon", "Night"], plays=5)
        prefill._cfg, prefill._songs, prefill._song, prefill._rep = self.cfg, self.songs, self.song, lambda aid: self.song(aid * 10)
        prefill._scan_done, prefill._scanning, prefill._others = lambda: self.scan, lambda: False, lambda: self.other

    def reset(self):
        """서버를 다시 켠 것처럼 메모리를 비운다."""
        prefill._plan = prefill._marks = prefill._guess_memo = None
        for d in (prefill._ko, prefill._wait_until, prefill._tries):
            d.clear()
        prefill._puts.clear()
        prefill._put_at, prefill._ko_at, prefill._ko_fails, prefill._ko_rest, prefill._ko_ai = 0.0, -1e9, 0, 0.0, ""
        prefill._run.update(running=False, phase="", current="", rest="", last_error="", translated=0)

    def write(self, prompt, system):
        self.wrote.append(prompt)
        if self.write_fails:
            raise ValueError("한도")
        return "옮긴 글", "m", "토큰", "구독"

    def album(self, aid, title, artist, songs, plays=0, days=100):
        con = db.conn()
        con.execute("INSERT INTO albums(id, key, title, album_artist, added_at) VALUES (?,?,?,?,?)", (aid, f"G/{artist}/{title}", title, artist, time.time() - days * 86400))
        for n, s in enumerate(songs):
            con.execute("INSERT INTO tracks(id, path, album_id, disc, track_no, title, artist, album_artist, album_title, composer, duration, play_count) "
                        "VALUES (?,?,?,1,?,?,?,?,?,?,100,?)", (aid * 10 + n, f"/x/{title}/{n}.flac", aid, n, s, artist, artist, title, "Arne Holt", plays))
        con.commit()

    def song(self, tid):
        t = db.row("SELECT * FROM tracks WHERE id = ?", (tid,))
        return t and {"title": t["title"], "artist": t["artist"], "album": t["album_title"], "album_artist": t["album_artist"], "year": "", "genre": "",
                      "composer": t["composer"], "performer": "", "length": t["duration"], "source": "1975", "album_id": t["album_id"]}

    def songs(self):
        return [{"id": r["id"], "album_id": r["album_id"], "song": self.song(r["id"])} for r in db.rows("SELECT id, album_id FROM tracks ORDER BY album_id, track_no")]

    def rows(self, *kinds):
        return {(r["kind"], r["key"]): json.loads(r["value"]) for r in db.rows(
            f"SELECT kind, key, value FROM story_cache WHERE kind IN ({','.join('?' * len(kinds))})", kinds)}


KINDS = ("song", "mb", "lyrics", "artist", "album", "discogs", "mbartist", "mbleader")


class Fill(Base):
    def plain(self, d):
        return {k: {x: y for x, y in v.items() if x != "at"} for k, v in d.items()}

    def test_same_rows_as_playing(self):
        """저장되는 줄(열쇠·값)이 곡을 틀 때 곡 서랍이 남기는 것과 똑같다. 그 뒤에 틀면 밖에 아무것도 묻지 않는다."""
        self.assertEqual(prefill.run_once(), prefill.EVERY)
        mine = self.plain(self.rows(*KINDS))
        self.assertEqual(sum(k == "lyrics" for k, _ in mine), 4)
        self.assertEqual(sum(k == "discogs" for k, _ in mine), 4)
        n = len(self.web.calls)
        songstore._cfg = self.cfg
        for r in self.songs():
            self.assertTrue(songstore._steps(story.song_key(r["song"]), r["song"], lambda: True))
        self.assertEqual(len(self.web.calls), n, "미리 받은 곡을 틀면 밖에 묻지 않는다")
        db.conn().execute("DELETE FROM story_cache")
        db.conn().commit()
        for r in self.songs():
            songstore._steps(story.song_key(r["song"]), r["song"], lambda: True)
        self.assertEqual(self.plain(self.rows(*KINDS)), mine)

    def test_order_albums_first(self):
        """음반마다 한 곡이 먼저(가사는 아직), 많이 들은 음반부터. 그 뒤에 곡마다."""
        prefill.run_once()
        lines = [("가사" if w == "lyrics" else urllib.parse.unquote_plus(u)) for w, u in self.web.calls if w == "lyrics" or "/recording?" in u]
        first = [re.search(r'recording:"(\w+)"', x).group(1) if x != "가사" else x for x in lines]
        self.assertEqual(first[:2], ["Noon", "Gold"], first)
        self.assertNotIn("가사", first[:2])
        self.assertEqual([x for x in first[2:] if x != "가사"], ["Night", "Green"])

    def test_order_rule(self):
        now = 1e9
        rows = [{"id": i, "plays": p, "added_at": now - d * 86400} for i, p, d in ((1, 0, 900), (2, 40, 900), (3, 0, 1), (4, 3, 900))]
        self.assertEqual([a["id"] for a in prefill._order(rows, now)], [2, 3, 4, 1])

    def test_restart_goes_on_without_asking_again(self):
        """받은 것·«없음»은 서버를 다시 켜도, 사흘이 지나도 다시 묻지 않는다. 새로 넣은 음반만 받는다."""
        prefill.run_once()
        db.conn().execute("UPDATE story_cache SET at = at - 40 * 86400")
        db.conn().commit()
        n = len(self.web.calls)
        self.reset()
        prefill.run_once()
        self.assertEqual(len(self.web.calls), n)
        self.assertEqual(prefill.status()["songs"], {"total": 4, "done": 4, "pending": 0})
        self.album(3, "Glare", "Mira Solvang", ["Glow"])
        self.scan = 2.0
        prefill.run_once()
        self.assertEqual({u for w, u in self.web.calls[n:] if "recording?" in u and "Glow" not in u}, set())
        self.assertEqual(prefill.status()["songs"]["done"], 5)

    def test_already_heard_songs_are_only_marked(self):
        """이미 들어 받아 둔 곡(표가 없다)은 밖에 묻지도 쉬지도 않고 표만 적는다. 오래된 «없음»도 믿는다."""
        songstore._cfg = self.cfg
        for r in self.songs():
            songstore._steps(story.song_key(r["song"]), r["song"], lambda: True)
        db.conn().execute("UPDATE story_cache SET at = at - 40 * 86400")
        db.conn().commit()
        n = len(self.web.calls)
        self.slept.clear()
        prefill.run_once()
        self.assertEqual(len(self.web.calls), n)
        self.assertNotIn(prefill.GAP, self.slept)
        self.assertEqual(prefill.status()["albums"]["pending"], 0)
        self.assertEqual(self.rows("checked"), {}, "«확인함»은 적지 않는다(그 곡을 틀 때의 일이다)")

    def test_rests_after_each_question(self):
        prefill.run_once()
        self.assertGreaterEqual(self.slept.count(prefill.GAP), 10)

    def test_discogs_asked_once_per_album(self):
        prefill.run_once()
        self.assertEqual(self.web.count("discogs"), 8, "음반 걸음 2장 + 곡 걸음 2장, 저마다 검색 1·음반 1")

    def test_service_switches(self):
        self.cfg.use_lyrics = self.cfg.use_wikipedia = False
        self.cfg.discogs_token = ""
        prefill.run_once()
        self.assertEqual({w for w, _ in self.web.calls}, {"mb"})
        self.assertEqual(prefill.status()["services"], ["musicbrainz"])
        self.assertEqual(prefill.status()["songs"]["pending"], 0)
        self.cfg.use_lyrics = True                    # 나중에 켠 서비스만 다시 본다
        self.assertEqual(prefill.status()["songs"]["pending"], 4)
        n = len(self.web.calls)
        prefill.run_once()
        self.assertEqual({w for w, _ in self.web.calls[n:]}, {"lyrics"})
        self.cfg.use_prefill = False
        n = len(self.web.calls)
        self.album(3, "Glare", "Mira Solvang", ["Glow"])
        self.assertEqual(prefill.run_once(), prefill.EVERY)
        self.assertEqual((len(self.web.calls), prefill.status()["on"]), (n, False))

    def test_musicbrainz_down_puts_off_only_its_share(self):
        self.album(3, "Glare", "Mira Solvang", ["Glow"])
        self.album(4, "Gleam", "Mira Solvang", ["Gem"])
        self.web.down = {"musicbrainz.org"}
        self.assertEqual(prefill.run_once(), prefill.RETRY)
        self.assertEqual({w for w, _ in self.web.calls}, {"mb", "lyrics", "discogs"}, "곡을 못 찾은 채로 약력을 찾지 않는다. 다른 곳은 이어 받는다")
        self.assertEqual(self.web.count("mb"), 2, "두 번 잇달아 안 되면 더 묻지 않는다")
        self.assertEqual(len(self.rows("lyrics")), 6)
        self.assertIn("MusicBrainz", prefill.status()["last_error"])
        self.assertEqual(self.rows("mb", "artist", "prefill"), {}, "답이 없었던 것을 «없음»으로 적지 않는다")
        self.assertFalse(prefill._tries, "서비스 탓이지 곡 탓이 아니다")
        self.assertFalse(prefill._wait_until, "여섯 시간 미루지도 않는다")
        # 쉬는 시간이 끝났고 다시 답한다: 떠 보고 나머지를 모두 받는다. 받아 둔 가사는 다시 묻지 않는다
        self.web.down, n = set(), len(self.web.calls)
        story._brk["until"] = 0.0
        self.assertEqual(prefill.run_once(), prefill.EVERY)
        self.assertNotIn("lyrics", {w for w, _ in self.web.calls[n:]})
        self.assertEqual((prefill.status()["songs"]["pending"], prefill.status()["last_error"]), (0, ""))

    def test_one_bad_service_does_not_stop_the_rest(self):
        self.web.down = {"lrclib.net"}
        prefill.run_once()
        self.assertEqual(self.web.count("lyrics"), 3, "세 번 안 되면 그 서비스만 쉰다")
        self.assertEqual(prefill.status()["songs"], {"total": 4, "done": 0, "pending": 4})
        self.assertEqual(prefill.status()["albums"]["pending"], 0)
        self.web.down = set()
        prefill._wait_until.clear()                   # 여섯 시간이 지났다
        n = len(self.web.calls)
        prefill.run_once()
        self.assertEqual({w for w, _ in self.web.calls[n:]}, {"lyrics"})
        self.assertEqual(prefill.status()["songs"]["pending"], 0)

    def test_one_bad_song_is_put_off_and_given_up(self):
        self.web.down = {"rec-Green"}
        for _ in range(prefill.ITEM_TRIES + 2):
            prefill.run_once()
            n = len(self.web.calls)
            prefill.run_once()
            self.assertEqual(len(self.web.calls), n, "미뤄 둔 곡은 여섯 시간 안에 다시 묻지 않는다")
            prefill._wait_until.clear()
            self.album(50 + _, f"Glare{_}", "Mira Solvang", [f"Glow{_}"])      # 다른 곡은 된다 → 그 곡 탓으로 센다
        self.assertEqual(prefill.status()["songs"]["pending"], 1)               # 마지막에 넣은 곡뿐이다

    def test_stops_and_restarts_when_library_changes(self):
        real = self.web.mb

        def mb(*a):
            self.scan = 2.0
            return real(*a)
        self.web.mb = mb
        self.assertEqual(prefill.run_once(), 0.0)
        self.assertFalse(prefill.status()["running"])


class Loop(Base):
    class End(BaseException):
        pass

    def ticks(self, *steps):
        """뒤 스레드의 바퀴(5초마다 한 번 살핀다)를 steps 만큼 돌린다. 살피기 바로 앞에 그 차례의 함수를 부른다."""
        left = list(steps)

        def sleep(s):
            if s == 5.0:
                if not left:
                    raise self.End()
                left.pop(0)()
        with mock.patch.object(time, "sleep", sleep), self.assertRaises(self.End):
            prefill._loop()

    def test_waits_after_start_but_counts(self):
        self.ticks(lambda: None, lambda: None, lambda: setattr(self, "scan", 2.0), lambda: None)
        self.assertEqual(self.web.calls, [], "켠 뒤 5분은 보관함을 다시 읽어도 받지 않는다")
        self.assertEqual(prefill.status()["songs"]["pending"], 4, "남은 수는 바로 말할 수 있다")

    def test_runs_again_only_when_something_changed(self):
        seen = []
        look = lambda: seen.append(len(self.web.calls))

        def add():
            look()
            self.album(3, "Glare", "Mira Solvang", ["Glow"])
            self.scan = 2.0
        with mock.patch.object(prefill, "FIRST", 0.0):
            self.ticks(look, look, look, add, look, look)
        self.assertEqual(seen[0], 0)
        self.assertGreater(seen[1], 0)
        self.assertEqual(seen[1], seen[3])
        self.assertGreater(seen[4], seen[3], "보관함을 다시 읽으면 새 음반을 곧바로 받는다")
        self.assertEqual(seen[4], seen[5])
        self.assertEqual(prefill.status()["songs"]["pending"], 0)


    def test_turning_ai_on_starts_translating(self):
        with mock.patch.object(prefill, "FIRST", 0.0):
            self.ticks(lambda: None, lambda: None, lambda: (self.assertEqual(self.wrote, []), setattr(self.cfg, "use_ai", True)), lambda: None)
        self.assertEqual(len(self.wrote), 2)


class Rest(Base):
    def test_reasons(self):
        self.assertEqual(prefill._why(), "")
        cases = ((prefill, "_scanning", lambda: True), (songstore, "quiet_now", lambda: 3.0), (songstore, "sound_busy", lambda: True),
                 (songstore, "ends_in", lambda: 10.0), (songstore, "working", lambda: True), (story, "foreground_busy", lambda: True),
                 (prefill, "_others", lambda: "ecm"), (prefill, "_others", lambda: "people"), (prefill, "_others", lambda: "loudness"))
        for obj, name, fn in cases:
            with mock.patch.object(obj, name, fn):
                self.assertTrue(prefill._why(), name)
        with mock.patch.object(songstore, "ends_in", lambda: 40.0):
            self.assertEqual((prefill._why(), bool(prefill._why(True))), ("", True), "번역은 곡이 더 많이 남았을 때만")
        with mock.patch.object(prefill, "_others", lambda: "ecm-search"):
            self.assertEqual((prefill._why(), bool(prefill._why(True))), ("", True), "ECM 이 검색으로 찾는 동안에는 받기만")

    def test_no_question_while_resting(self):
        """쉴 까닭이 있는 동안에는 한 번도 묻지 않는다. 상태에 까닭이 보인다."""
        left, seen = [6], []

        def why(ko=False):
            if left[0]:
                left[0] -= 1
                seen.append((len(self.web.calls), prefill.status()["rest"]))
                return "곡이 막 시작했음"
            return ""
        with mock.patch.object(prefill, "_why", why):
            prefill.run_once()
        self.assertEqual({n for n, _ in seen}, {0})
        self.assertIn("곡이 막 시작했음", [r for _, r in seen])
        self.assertTrue(self.web.calls)

    def test_songstore_signals(self):
        songstore._watch.update(key="k", start=time.monotonic(), end=time.monotonic() + 100)
        self.addCleanup(songstore._watch.update, key=None, end=None, start=0.0)
        self.assertAlmostEqual(songstore.ends_in(), 100, delta=2)
        songstore._watch["end"] = time.monotonic() - 5
        self.assertIsNone(songstore.ends_in(), "멈춘 채 둔 곡 때문에 영영 쉬지 않는다")
        self.assertFalse(songstore.working())

    def test_bio_tab_does_not_wait_for_prefill(self):
        """받는 동안 약력 잠금을 쥐지 않는다: 화면이 연 약력 탭이 기다리지 않는다."""
        with story.saving():
            with story._translate_lock:
                self.assertTrue(story._translate_lock._lock.acquire(blocking=False))
                story._translate_lock._lock.release()
        with story._translate_lock:
            self.assertFalse(story._translate_lock._lock.acquire(blocking=False), "여느 때에는 그대로 쥔다")


class Translate(Base):
    def setUp(self):
        super().setUp()
        self.cfg.use_ai = True

    def test_one_by_one_and_counted(self):
        self.cfg.use_ai = False
        prefill.run_once()
        t = prefill.status()["translate"]
        self.assertEqual((t["waiting"], t["on"], self.wrote), (2, False, []), "약력 하나와 앨범 글 하나. 꺼 두면 옮기지 않는다")
        self.reset()
        self.cfg.use_ai = True
        prefill._plan = prefill._make_plan()
        self.assertEqual(prefill.status()["translate"]["waiting"], 2, "다시 켜도 옮길 글을 잊지 않는다")
        self.slept.clear()
        self.assertEqual(prefill.run_once(), prefill.EVERY)
        self.assertEqual(len(self.wrote), 2)
        self.assertTrue(any(prefill.KO_GAP - 1 < s <= prefill.KO_GAP for s in self.slept), "사이를 띄운다")
        t = prefill.status()["translate"]
        self.assertEqual((t["waiting"], t["done"]), (0, 2))
        self.assertEqual(self.rows("artist")[("artist", "mb:a-mira")]["text_ko"], "옮긴 글")

    def test_album_texts_before_songs(self):
        """음반 걸음에서 받은 글은 곡 걸음을 시작하기 전에 다 옮긴다."""
        order = []
        real = self.web.lyrics
        self.web.lyrics = lambda *a: order.append("곡") or real(*a)
        with mock.patch.object(story, "_ai_write", lambda p, s: order.append("번역") or self.write(p, s)):
            prefill.run_once()
        self.assertEqual(order[:3], ["번역", "번역", "곡"])

    def test_failure_rests_translation_only(self):
        self.write_fails = True
        self.assertEqual(prefill.run_once(), prefill.RETRY, "옮길 글이 남았으면 여섯 시간을 기다리지 않는다")
        self.assertEqual(len(self.wrote), 2)
        self.assertEqual(prefill.status()["songs"]["pending"], 0, "받기는 끝까지 간다")
        self.assertIn("옮기지 못해", prefill.status()["last_error"])
        prefill.run_once()
        self.assertEqual(len(self.wrote), 2, "30분 동안은 다시 해 보지 않는다")
        prefill._ko_rest, self.write_fails = 0.0, False
        prefill.run_once()
        self.assertEqual(prefill.status()["translate"]["waiting"], 0)

    def test_no_ai_connection_keeps_originals(self):
        """AI 연결을 고르지 않았으면 옮기려 하지도 않고 기다리지도 않는다. 고르면 모아 둔 글을 옮긴다."""
        self.cfg.ai_backend = ""
        self.assertEqual(prefill.run_once(), prefill.EVERY)
        t = prefill.status()["translate"]
        self.assertEqual((t["on"], t["waiting"], self.wrote, prefill.status()["last_error"]), (False, 2, [], ""))
        self.cfg.ai_backend = "codex"
        prefill.run_once()
        self.assertEqual((len(self.wrote), prefill.status()["translate"]["waiting"]), (2, 0))

    def test_changing_the_connection_tries_again_at_once(self):
        """키가 없어 30분 쉬는 중이라도 AI 연결을 바꾸면 곧바로 다시 해 본다."""
        self.ready = False
        self.assertEqual(prefill.run_once(), prefill.RETRY)
        self.ready = True
        prefill.run_once()
        self.assertEqual(self.wrote, [], "그대로면 쉰다")
        self.cfg.ai_backend = "claude_api"
        prefill.run_once()
        self.assertEqual(len(self.wrote), 2)

    def test_guess(self):
        prefill._plan = prefill._make_plan()
        g = prefill.status()["translate"]["guess"]
        self.assertEqual((g["people"], g["albums"], g["texts"]), (3, 2, None), "받은 것이 적으면 비율을 모른다")
        for i in range(20):
            story._put("artist", f"x{i}", {"found": True, "lang": "en" if i % 2 else "ko", "text": "t"})
            story._put("album", f"rg:{i}", {"found": False} if i % 2 else {"found": True, "lang": "en", "text": "t"})
        prefill._guess_memo = None
        self.assertEqual(prefill.status()["translate"]["guess"]["texts"], round(3 * .5 + 2 * .5))


class Guard(unittest.TestCase):
    def test_child_processes_are_blocked_too(self):
        """시험은 M1975_ 로 시작하는 환경 변수를 지우고 서버를 띄운다. 그 자리마다 막음 값을 다시 넣었는지 센다."""
        self.assertEqual(os.environ.get("M1975_NO_PREFILL"), "1", "tests/_util.py 가 정한다")
        for p in sorted((_util.ROOT / "tests").glob("*.py")):
            src = p.read_text(encoding="utf-8")
            drops = src.count('k.startswith("M1975_")' + "}")
            self.assertGreaterEqual(len(re.findall(r'"M1975_NO_PREFILL": "1"', src)), drops, p.name)


class Main(unittest.TestCase):
    def test_same_rows_as_the_player(self):
        """main 이 넘긴 함수로 미리 받은 줄이, 대기열의 곡을 틀 때 main 과 곡 서랍이 남기는 줄과 열쇠·값까지 같다(tests/_prefill_cases.py)."""
        home = _util.tmpdir(self)
        (home / "config.json").write_text(json.dumps({"use_ecm": False, "use_ai": False}), encoding="utf-8")
        env = {k: v for k, v in os.environ.items() if not k.startswith("M1975_")}
        env |= {"M1975_HOME": str(home), "M1975_SECRET_STORE": "file", "M1975_FFMPEG": "none", "M1975_ENGINE_FAKE": "1",
                "DESKENGINE_READONLY": "1", "M1975_AM_FAKE": "1", "M1975_COREAUDIO_READONLY": "1", "M1975_NO_ECM": "1", "M1975_NO_PREFILL": "1"}
        p = subprocess.run([_util.PY, str(_util.ROOT / "tests" / "_prefill_cases.py")], cwd=_util.ROOT, env=env, capture_output=True, text=True, timeout=120)
        self.assertEqual(p.returncode, 0, p.stderr[-3000:])
        r = json.loads(p.stdout.strip().splitlines()[-1])
        self.assertNotIn("error", r, r.get("error"))
        self.assertEqual(r["songs_same"], [True] * 5, "미리 받기·지금 곡·다음 곡의 곡 정보가 같다")
        self.assertGreater(r["asked"][0], 0)
        self.assertEqual(r["asked"][1], 0, "미리 받은 곡을 틀고 곡 이야기 탭을 다 열어도 밖에 묻지 않는다")
        self.assertGreaterEqual(set(r["kinds"]), {"song", "mb", "lyrics", "artist", "album", "discogs"})
        self.assertEqual((r["only_prefill"], r["only_playing"], r["different"]), ([], [], []))
        self.assertEqual(r["rep"], ["Gold", "Green", None], "처음에는 첫 곡, 받아 둔 곡이 있으면 그 곡")
        self.assertEqual(r["others"], ["", "people", "loudness", "", "ecm", "ecm-search"])


class Wiring(Base):
    def test_new_rows_are_told_in_a_batch(self):
        told = []
        story.on_put = lambda kind, key: told.append((len(self.web.calls), kind))
        prefill._put_at = time.monotonic()
        prefill.run_once()
        self.assertEqual({n for n, _ in told}, {len(self.web.calls)}, "바퀴가 끝날 때 한꺼번에")
        self.assertEqual(sum(k == "mb" for _, k in told), 4)
        story._put("mb", "z", {"found": False})
        self.assertEqual(told[-1][1], "mb", "여느 저장은 예전처럼 곧바로")

    def test_status_before_first_count(self):
        s = prefill.status()
        self.assertEqual((s["ready"], s["on"], s["running"]), (False, True, False))
        self.assertNotIn("songs", s)
        json.dumps(s)

    def test_no_thread_in_tests(self):
        with mock.patch.object(prefill.threading, "Thread", side_effect=AssertionError("뒤 스레드를 띄웠다")):
            prefill.start(self.cfg, self.songs, self.song, lambda a: None, lambda: False, lambda: None, str)

    def test_setting(self):
        from app import config, settings
        f = next(f for f in settings.FIELDS if f.key == "use_prefill")
        self.assertEqual((f.type, f.apply, config.Config().use_prefill), ("bool", "now", True))

    def test_box(self):
        node = "/opt/homebrew/bin/node" if Path("/opt/homebrew/bin/node").exists() else "node"
        try:
            r = subprocess.run([node, str(_util.ROOT / "tests" / "prefill_html_check.cjs")], capture_output=True, text=True, timeout=60)
        except FileNotFoundError:
            self.skipTest("node 가 없습니다")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
