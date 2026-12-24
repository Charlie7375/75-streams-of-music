"""story: 저장 열쇠·저장본·«없음» 판 번호·다시 확인·원어 이름·밴드 이름의 주인(2026-12-14).

밖의 원천(_mb_get·_wd·_wiki_get·_http_json·_dg_get)은 FakeSources 가 대신 답한다. 모르는 요청은 unexpected 에 쌓이고
OSError 로 막힌다(시험 끝에 비었는지 본다). urllib.request.urlopen 도 막아 두어 무엇도 밖으로 나가지 않는다.
"""
import io
import re
import time
import types
import unicodedata
import unittest
import urllib.error
import urllib.parse
from unittest import mock

import _util
from app import db, story


class FakeSources:
    """story 의 원천 함수 자리에 들어가는 가짜. 처리기는 시험이 채운다: 이름 → 함수(인자) → 답(None 이면 «모르는 요청»)."""

    def __init__(self, test: unittest.TestCase):
        self.calls: list[tuple] = []
        self.unexpected: list[tuple] = []
        self.mb = lambda path, params: None
        self.wd = lambda params: None
        self.wiki = lambda url: None
        self.http = lambda url: None
        for name, fn in (("_mb_get", self._mb_get), ("_wd", self._wd), ("_wiki_get", self._wiki_get),
                         ("_http_json", self._http_json), ("_dg_get", self._dg_get)):
            p = mock.patch.object(story, name, fn)
            p.start()
            test.addCleanup(p.stop)

    def _answer(self, what, got):
        if got is None:
            self.unexpected.append(what)
            raise OSError(f"시험: 모르는 요청 {what}")
        if isinstance(got, Exception):
            raise got
        return got

    def _mb_get(self, path, **params):
        self.calls.append(("mb", path, params))
        return self._answer(("mb", path, params), self.mb(path, params))

    def _wd(self, **params):
        self.calls.append(("wd", params))
        return self._answer(("wd", params), self.wd(params))

    def _wiki_get(self, url):
        self.calls.append(("wiki", url))
        return self._answer(("wiki", url), self.wiki(url))

    def _http_json(self, url, timeout=10.0, ua=None):
        self.calls.append(("http", url))
        return self._answer(("http", url), self.http(url))

    def _dg_get(self, path, token, **params):
        self.calls.append(("discogs", path, params))
        return self._answer(("discogs", path, params), None)


def http_404(url):
    return urllib.error.HTTPError(url, 404, "Not Found", {}, io.BytesIO())


def entity(qid, mbid, sitelinks, prop="P434"):
    return {qid: {"claims": {prop: [{"mainsnak": {"datavalue": {"value": mbid}}}]},
                  "sitelinks": {site: {"title": t} for site, t in sitelinks.items()}}}


def extract(text):
    return {"query": {"pages": {"1": {"extract": text}}}}


class StoryBase(unittest.TestCase):
    def setUp(self):
        self.tmp = _util.tmpdir(self)
        _util.fresh_db(self.tmp / "library.db")
        self.cfg = types.SimpleNamespace(use_musicbrainz=True, use_lyrics=True, use_wikipedia=True, use_discogs=True,
                                         use_ai=False, use_apple_music=False, contact="", data_dir=self.tmp,
                                         discogs_token="")
        old_cfg = story._CFG
        self.addCleanup(setattr, story, "_CFG", old_cfg)
        story.init(self.cfg)
        net = _util.block_network()
        self.blocked = net.__enter__()
        self.addCleanup(net.__exit__, None, None, None)
        # 이 맥의 지역을 묻는 defaults 실행·Apple 검색 간격(2초) 기다림을 건너뛴다
        for name, value in (("_store", "KR"), ("_last_apple", 0.0), ("APPLE_GAP", 0.0)):
            p = mock.patch.object(story, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.src = FakeSources(self)

    def tearDown(self):
        self.assertEqual(self.src.unexpected, [], "가짜 원천이 모르는 요청이 있었습니다")
        self.assertEqual(self.blocked, [], "밖으로 나가려던 요청이 있었습니다")

    def age(self, kind, key, secs):
        """저장본을 secs 초 전에 적은 것으로 만든다."""
        db.conn().execute("UPDATE story_cache SET at = ? WHERE kind = ? AND key = ?", (time.time() - secs, kind, key))
        db.conn().commit()


class SongKey(StoryBase):
    BASE = {"artist": "Keith Jarrett", "album": "The Köln Concert", "title": "Part I"}

    def test_normalised(self):
        k = story.song_key(self.BASE)
        self.assertRegex(k, r"^[0-9a-f]{16}$")
        same = [{"artist": "  keith   JARRETT ", "album": "The Köln Concert", "title": "Part I"},
                {"artist": "Keith Jarrett", "album": unicodedata.normalize("NFD", "The Köln Concert"), "title": "Part I"},
                {"artist": "Keith Jarrett", "album": "The Köln Concert", "title": "Part I."},
                {"artist": "Keith-Jarrett", "album": "The Köln Concert!", "title": "(Part I)"},
                self.BASE | {"length": 1234, "genre": "Jazz"}]          # 다른 칸은 열쇠에 들지 않는다
        for s in same:
            self.assertEqual(story.song_key(s), k, s)

    def test_different(self):
        k = story.song_key(self.BASE)
        for s in (self.BASE | {"title": "Part II"}, self.BASE | {"album": ""},
                  {"artist": "Part I", "album": "The Köln Concert", "title": "Keith Jarrett"}):
            self.assertNotEqual(story.song_key(s), k, s)
        self.assertEqual(story.song_key({"title": None}), story.song_key({}))


class ArtistNames(StoryBase):
    def test_single(self):
        self.assertEqual(story._artist_names({"artist": "Keith Jarrett"}), ["Keith Jarrett"])

    def test_joined_then_each(self):
        self.assertEqual(story._artist_names({"artist": "Daniele di Bonaventura & Giovanni Guidi"}),
                         ["Daniele di Bonaventura & Giovanni Guidi", "Daniele di Bonaventura", "Giovanni Guidi"])

    def test_album_artist_and_various(self):
        self.assertEqual(story._artist_names({"artist": "A", "album_artist": "Various Artists"}), ["A"])
        self.assertEqual(story._artist_names({"artist": "A", "album_artist": "B"}), ["A", "B"])
        self.assertEqual(story._artist_names({"artist": "", "album_artist": "여러 아티스트"}), [])

    def test_limits(self):
        names = story._artist_names({"artist": "A, B, C, D, E", "album_artist": "F"})
        self.assertEqual(names, ["A, B, C, D, E", "A", "B", "C", "D", "F"])      # 사람은 넷까지(12-14), 모두 여섯까지
        self.assertTrue(story._one_person("Keith Jarrett"))
        self.assertFalse(story._one_person("A & B"))


class Store(StoryBase):
    def test_put_get_roundtrip(self):
        story._put("lyrics", "k1", {"found": True, "plain": "라라"})
        self.assertEqual(story._get("lyrics", "k1"), {"found": True, "plain": "라라"})
        self.assertIsNone(story._get("lyrics", "nope"))

    def test_miss_expires_found_does_not(self):
        story._put("lyrics", "miss", {"found": False})
        story._put("lyrics", "hit", {"found": True, "plain": "x"})
        self.assertEqual(story._get("lyrics", "miss"), {"found": False})
        self.age("lyrics", "miss", story.MISS_TTL + 60)
        self.age("lyrics", "hit", story.MISS_TTL + 60)
        self.assertIsNone(story._get("lyrics", "miss"), "사흘 지난 «없음»은 다시 찾아야 합니다")
        self.assertEqual(story._get("lyrics", "hit")["plain"], "x")

    def test_artist_miss_version(self):
        n = {"wd": 0}

        def wd(params):
            n["wd"] += 1
            return {"search": []} if params.get("action") == "wbsearchentities" else None
        self.src.wd = wd
        self.src.wiki = lambda url: {"query": {"pages": {"-1": {}}}}          # 그 이름의 위키백과 글 없음
        story._put("artist", "nobody", {"found": False, "v": story.ARTIST_MISS_V - 1})
        story._put("mbartist", "nobody", {"found": False, "ids": [], "v": story.MBARTIST_V})     # MusicBrainz 는 «없음»이라고 답했다
        out = story._artist_info("nobody", "Nobody", [], False)
        self.assertFalse(out["found"])
        self.assertEqual(n["wd"], 2, "옛 판의 «없음»은 한 번 다시 찾아야 합니다(한국어·영어 이름 찾기)")
        self.assertEqual(story._get("artist", "nobody")["v"], story.ARTIST_MISS_V)
        story._artist_info("nobody", "Nobody", [], False)
        self.assertEqual(n["wd"], 2, "지금 판의 «없음»은 다시 묻지 않습니다")

    def test_mbartist_miss_version(self):
        self.src.mb = lambda path, params: {"artists": []} if path == "artist" else None
        key = story._norm("Nobody")
        story._put("mbartist", key, {"found": False, "ids": [], "v": story.MBARTIST_V - 1})
        self.assertEqual(story._artist_ids("Nobody"), [])
        self.assertEqual(len(self.src.calls), 1)
        self.assertEqual(story._get("mbartist", key)["v"], story.MBARTIST_V)
        story._artist_ids("Nobody")
        self.assertEqual(len(self.src.calls), 1)


class Revalidate(StoryBase):
    SONG = {"artist": "Artist", "album": "", "title": "Song", "length": 200}

    def setUp(self):
        super().setUp()
        self.key = story.song_key(self.SONG)
        story._put("song", self.key, self.SONG)
        self.mb = {"found": True, "v": story.MB_VERSION, "id": "rec1", "artist": "Artist", "artist_ids": ["a1"],
                   "title": "Song", "credits": {}}
        self.ly = {"found": True, "instrumental": False, "plain": "옛 가사", "synced": "", "source": "LRCLIB"}
        self.ar = {"found": True, "name": "Artist", "lang": "ko", "title": "Artist", "text": "약력" * 30, "url": "u",
                   "urls": {}, "sure": True, "facts": []}
        story._put("mb", self.key, self.mb)
        story._put("lyrics", self.key, self.ly)
        story._put("artist", "mb:a1", self.ar)
        # 원천은 모두 «못 찾음»으로 답한다
        self.src.mb = lambda path, params: ({"artists": []} if path == "artist" else {"recordings": []} if path == "recording"
                                            else {"relations": []} if path == "artist/a1" else None)
        self.src.wd = lambda params: {"query": {"search": []}} if params.get("action") == "query" else None
        self.lyrics_answer = None

        def http(url):
            if "lrclib.net/api/get" in url:
                return self.lyrics_answer or http_404(url)
            if "lrclib.net/api/search" in url:
                return []
            return None
        self.src.http = http

    def test_not_found_keeps_saved(self):
        self.assertFalse(story.revalidate(self.key))
        self.assertEqual(story._get("mb", self.key), self.mb)
        self.assertEqual(story._get("lyrics", self.key), self.ly)
        self.assertEqual(story._get("artist", "mb:a1"), self.ar)
        self.assertTrue(any(c[0] == "mb" and c[1] == "recording" for c in self.src.calls), "곡 정보를 다시 물어야 합니다")
        self.assertTrue(any(c[0] == "http" and "lrclib" in c[1] for c in self.src.calls), "가사를 다시 물어야 합니다")

    def test_changed_source_updates(self):
        self.lyrics_answer = {"plainLyrics": "새 가사", "syncedLyrics": "", "instrumental": False}
        self.assertTrue(story.revalidate(self.key))
        self.assertEqual(story._get("lyrics", self.key)["plain"], "새 가사")
        self.assertEqual(story._get("mb", self.key), self.mb)            # 못 찾은 것은 그대로

    def test_unreachable_keeps_saved(self):
        self.src.mb = lambda path, params: OSError("MusicBrainz 연결 실패")
        self.src.http = lambda url: urllib.error.URLError("연결 거절")
        self.src.wd = lambda params: OSError("위키데이터 연결 실패")
        self.assertFalse(story.revalidate(self.key))
        self.assertEqual(story._get("mb", self.key), self.mb)
        self.assertEqual(story._get("lyrics", self.key), self.ly)
        self.assertEqual(story._get("artist", "mb:a1"), self.ar)

    def test_no_song(self):
        self.assertFalse(story.revalidate("0" * 16))


class ShortKorean(StoryBase):
    """0.5.11: 한국어 위키백과 약력이 200자 미만이면 영어판을 옮겨 보여 준다. 옮기기 전·옮기지 못할 때는 짧은 한국어 글."""
    KO = "에런 네빌은 미국의 가수이다. " * 3                          # 짧은 한국어 글(51자)
    EN = "Aaron Neville is an American singer. " * 12
    SONG = {"title": "Song", "artist": "Aaron Neville", "album": "Album", "length": 200}
    AT = "mb:an"

    def setUp(self):
        super().setUp()
        # 번호 → {말: (글 제목, 본문 또는 예외)}
        self.pages = {"an": {"ko": ("에런 네빌", self.KO), "en": ("Aaron Neville", self.EN)}}
        self.asked: list[str] = []

        def wd(params):
            if params.get("action") == "query":
                i = params["srsearch"].rsplit("=", 1)[1]
                return {"query": {"search": [{"title": f"Q-{i}"}] if i in self.pages else []}}
            if params.get("action") == "wbgetentities":
                i = params["ids"][2:]
                return {"entities": entity(params["ids"], i, {f"{x}wiki": t for x, (t, _) in self.pages[i].items()})}
            return None

        def wiki(url):
            q = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
            for page in self.pages.values():
                title, text = page.get(url[8:10], ("", ""))
                if q.get("titles") == [title]:
                    return text if isinstance(text, Exception) else extract(text)
            return None
        self.src.wd, self.src.wiki = wd, wiki
        self.key = self.song()

    def patch(self, name, fn):
        p = mock.patch.object(story, name, fn)
        p.start()
        self.addCleanup(p.stop)

    def use_ai(self, fn=lambda text: "에런 네빌은 미국의 가수이다. 1941년 뉴올리언스에서 태어났다."):
        """AI 연결이 된 것으로 한다. fn(원문) → 번역(ValueError 면 실패). 옮긴 원문을 self.asked 에 쌓는다."""
        def write(prompt, system):
            self.asked.append(prompt.split("\n\n", 1)[1])
            return fn(self.asked[-1]), "claude-test", "시험", "Claude Code"
        self.cfg.use_ai = True
        self.patch("ai_status", lambda: {"ready": True})
        self.patch("_ai_write", write)

    def song(self, ids=("an",), **kw):
        song = self.SONG | kw
        key = story.song_key(song)
        story._put("song", key, song)
        story._put("mb", key, {"found": True, "v": story.MB_VERSION, "artist": song["artist"], "artist_ids": list(ids),
                               "artist_names": [song["artist"]], "composers": []})
        return key

    def saved_ko(self, akey=AT, **kw):
        """영어판을 보기 전(예전 판)에 저장한 짧은 한국어 약력."""
        v = {"found": True, "name": "Aaron Neville", "lang": "ko", "title": "에런 네빌", "text": self.KO.strip(), "at": 1.0,
             "url": story._wiki_url("ko", "에런 네빌"), "sure": True, "facts": [],
             "urls": {"ko": story._wiki_url("ko", "에런 네빌"), "en": story._wiki_url("en", "Aaron Neville")}} | kw
        story._put("artist", akey, v)
        return v

    def wiki_calls(self, lang="en"):
        return [c for c in self.src.calls if c[0] == "wiki" and c[1].startswith(f"https://{lang}.")]

    def is_korean(self, d):
        self.assertEqual((d["found"], d["lang"], d["title"], d["text"], d["url"], d.get("text_ko")),
                         (True, "ko", "에런 네빌", self.KO.strip(), story._wiki_url("ko", "에런 네빌"), None))

    def is_translated(self, d):
        self.assertEqual((d["found"], d["lang"], d["title"], d["url"], d["model"]),
                         (True, "en", "Aaron Neville", story._wiki_url("en", "Aaron Neville"), "claude-test"))
        self.assertIn("뉴올리언스", d["text_ko"])
        self.assertEqual(set(d["urls"]), {"ko", "en"}, "한국어판 링크도 남긴다")
        self.assertFalse({"short", "en_seen", "why_en"} & set(d), "속에서 쓰는 칸은 내보내지 않는다")

    # ---- 옮겨 보여 주기

    def test_translated_english_replaces_short_korean(self):
        self.use_ai()
        self.is_translated(story.artist(self.key))
        n = len(self.src.calls)
        self.is_translated(story.artist(self.key))
        self.assertEqual((len(self.src.calls), self.asked), (n, [self.EN.strip()]), "두 번째부터는 묻지도 옮기지도 않는다")

    def test_composer_too(self):
        self.use_ai()
        key = self.song(artist="Someone", ids=("x",))
        story._put("mb", key, {"found": True, "v": story.MB_VERSION, "artist": "Someone", "artist_ids": ["x"], "artist_names": ["Someone"],
                               "composers": [{"id": "an", "name": "Aaron Neville"}]})
        self.is_translated(story.composer(key))

    def test_length_limit(self):
        self.use_ai()
        for n, lang in ((story.SHORT_KO, "ko"), (story.SHORT_KO - 1, "en")):
            with self.subTest(n):
                self.pages["an"]["ko"] = ("에런 네빌", ("가나 " * 100)[:n - 1] + "다")
                db.conn().execute("DELETE FROM story_cache WHERE kind = 'artist'")
                self.assertEqual(story.artist(self.key)["lang"], lang)

    def test_english_not_longer_or_missing_keeps_korean(self):
        self.use_ai()
        short = "Aaron Neville is an American singer. " * 2           # 옮기면 한국어 글보다 짧다
        for name, page in (("짧은 영어판", ("Aaron Neville", short)), ("영어판 없음", None)):
            with self.subTest(name):
                self.pages["an"] = {"ko": ("에런 네빌", self.KO)} | ({"en": page} if page else {})
                db.conn().execute("DELETE FROM story_cache WHERE kind = 'artist'")
                self.is_korean(story.artist(self.key))
                n = len(self.src.calls)
                self.is_korean(story.artist(self.key))
                self.assertEqual((len(self.src.calls), self.asked), (n, []), "영어판을 본 것은 다시 묻지 않는다")

    def test_album_page_is_left_alone(self):
        self.use_ai()
        self.pages["rg-1"] = self.pages["an"]
        self.src.wd = lambda params, wd=self.src.wd: ({"entities": entity("Q-rg-1", "rg-1", {"kowiki": "에런 네빌", "enwiki": "Aaron Neville"}, "P436")}
                                                      if params.get("ids") == "Q-rg-1" else wd(params))
        story._put("mb", self.key, {"found": True, "album": {"rg": "rg-1", "title": "Album"}})
        self.assertEqual((story.album(self.key)["lang"], self.wiki_calls()), ("ko", []))

    # ---- 옮길 수 없을 때

    def test_cannot_translate_shows_korean_then_later(self):
        def fail(text):
            raise ValueError("사용량이 다 찼습니다")
        for name, set_up in (("AI 꺼짐", lambda: None),
                             ("연결 없음", lambda: (setattr(self.cfg, "use_ai", True), self.patch("ai_status", lambda: {"ready": False}))),
                             ("번역 실패", lambda: self.use_ai(fail))):
            with self.subTest(name):
                set_up()
                d = story.artist(self.key)
                self.is_korean(d)
                self.assertIn("짧은 한국어 글을 보여 줍니다", d["why_en"])
                self.is_korean(story.saved_bio(self.AT))
        n = len(self.src.calls)
        self.use_ai()
        self.is_translated(story.artist(self.key))
        self.is_translated(story.saved_bio(self.AT))
        self.assertEqual(len(self.src.calls), n, "받아 둔 영어 글을 옮긴다. 위키백과에 다시 묻지 않는다")

    def test_english_only_article_unchanged(self):
        """한국어 글이 아예 없으면 예전 그대로 영어 원문과 까닭."""
        del self.pages["an"]["ko"]
        d = story.artist(self.key)
        self.assertEqual((d["lang"], d["text"]), ("en", self.EN.strip()))
        self.assertIn("영어 원문을 보여 줍니다", d["why_en"])

    def test_wikipedia_off_reads_the_same_choice(self):
        story.artist(self.key)
        self.cfg.use_wikipedia = False
        self.is_korean(story.artist(self.key))
        self.is_korean(story.artist(self.key, 0))
        self.cfg.use_wikipedia = True
        self.use_ai()
        story.artist(self.key)
        self.cfg.use_wikipedia = False
        self.is_translated(story.artist(self.key))

    # ---- 전에 저장한 짧은 약력

    def test_saved_short_bio_is_upgraded_once(self):
        self.saved_ko()
        self.use_ai()
        self.is_translated(story.artist(self.key))
        self.assertEqual(self.src.calls, self.wiki_calls(), "영어판 글 하나만 묻는다")
        self.assertEqual(len(self.src.calls), 1)

    def test_saved_short_bio_without_english_asks_nothing(self):
        self.saved_ko(urls={"ko": story._wiki_url("ko", "에런 네빌")})
        self.is_korean(story.artist(self.key))
        self.assertEqual(self.src.calls, [])

    def test_unreachable_english_is_tried_again(self):
        self.use_ai()
        good = self.pages["an"]["en"]
        for name in ("처음 받는 글", "저장한 글"):
            with self.subTest(name):
                db.conn().execute("DELETE FROM story_cache WHERE kind = 'artist'")
                if name == "저장한 글":
                    self.saved_ko()
                self.pages["an"]["en"] = (good[0], urllib.error.URLError("연결 거절"))
                self.is_korean(story.artist(self.key))
                self.assertNotIn("en_seen", story._get("artist", self.AT))
                self.pages["an"]["en"] = good
                self.is_translated(story.artist(self.key))

    def test_title_with_marks_survives_the_url(self):
        for title in ("Ketil Bjørnstad", "AC/DC", "Who? (band)", "Nik Bärtsch's Ronin"):
            self.pages["an"]["en"] = (title, self.EN)
            self.saved_ko(urls={"en": story._wiki_url("en", title)})
            story.artist(self.key)
            self.assertEqual(story._get("artist", self.AT)["title"], title)

    # ---- 곡 첫머리의 조용한 시간

    def test_holding_shows_saved_korean(self):
        self.use_ai()
        self.saved_ko()
        with story.holding():
            self.is_korean(story.artist(self.key))                      # 영어판을 아직 안 봤다
        self.assertFalse(story.waited(), "wait 가 붙으면 화면이 글 대신 «곡이 자리 잡으면»을 보인다")
        self.assertEqual(self.src.calls, [])
        self.cfg.use_ai = False
        story.artist(self.key)
        self.cfg.use_ai = True
        with story.holding():
            self.is_korean(story.artist(self.key))                      # 영어판은 받았고 아직 안 옮겼다
        self.assertFalse(story.waited())
        self.assertEqual(self.asked, [])
        self.is_translated(story.artist(self.key))

    # ---- 하루 한 번 다시 확인

    def recheck(self):
        self.src.mb = lambda path, params: OSError("시험: MusicBrainz 없음")
        self.src.http = lambda url: urllib.error.URLError("시험: LRCLIB 없음")
        return story.revalidate(self.key)

    def test_recheck_unchanged(self):
        self.use_ai()
        story.artist(self.key)
        before = story._get("artist", self.AT)
        n = len(self.wiki_calls())
        self.assertFalse(self.recheck(), "원천이 그대로면 «바뀜»이 아니다(받은 때만 다르다)")
        self.assertEqual(len(self.wiki_calls()), n + 1, "영어판도 다시 물어야 한다")
        self.assertEqual(story._get("artist", self.AT) | {"at": 0}, before | {"at": 0})
        self.assertEqual(len(self.asked), 1, "번역을 다시 하지 않는다")

    def test_recheck_unchanged_korean_is_not_a_change(self):
        self.pages["an"] = {"ko": ("에런 네빌", self.KO)}
        story.artist(self.key)
        self.assertFalse(self.recheck())
        self.is_korean(story.artist(self.key))

    def test_recheck_never_loses_the_translation(self):
        self.use_ai()
        story.artist(self.key)

        def row():
            return db.row("SELECT value FROM story_cache WHERE kind = 'artist' AND key = ?", (self.AT,))["value"]
        before, during = row(), []

        def fail(text):
            during.append(row())                                        # 옮기는 동안 다른 화면이 읽을 저장본
            raise ValueError("시험: 실패")
        self.use_ai(fail)
        ko, en = self.pages["an"]["ko"], self.pages["an"]["en"]
        for name, page in (("영어판 연결 실패", {"ko": ko, "en": (en[0], urllib.error.URLError("연결 거절"))}),
                           ("영어판이 없어짐", {"ko": ko}), ("영어판이 비었음", {"ko": ko, "en": (en[0], "")}),
                           ("원문이 바뀌었는데 옮기지 못함", {"ko": ko, "en": (en[0], self.EN + "He was born in 1941.")}),
                           ("한국어판이 없어지고 옮기지 못함", {"en": (en[0], self.EN + "He was born in 1941.")})):
            with self.subTest(name):
                self.pages["an"] = page
                self.assertFalse(self.recheck())
                self.assertEqual(row(), before)
        self.assertEqual(during, [before] * 2)
        self.is_translated(story.artist(self.key))

    def test_recheck_takes_new_text(self):
        self.use_ai()
        story.artist(self.key)
        self.use_ai(lambda text: "뉴올리언스의 새 번역이다.")
        self.pages["an"]["en"] = ("Aaron Neville", self.EN + "He was born in 1941.")
        self.assertTrue(self.recheck())
        self.assertEqual((story.artist(self.key)["text_ko"], len(self.asked)), ("뉴올리언스의 새 번역이다.", 2))
        self.pages["an"]["ko"] = ("에런 네빌", self.KO * 10)           # 한국어 글이 길어졌다: 한국어 글을 쓴다
        self.assertTrue(self.recheck())
        self.assertEqual((story.artist(self.key)["lang"], len(self.asked)), ("ko", 2))

    # ---- 같은 글이 다른 열쇠에

    def test_same_article_is_translated_once(self):
        self.use_ai()
        story.artist(self.key)
        self.saved_ko("aaron neville", sure=False)
        self.cfg.use_ai = False                                         # 이미 옮긴 글은 AI 를 꺼 두어도 쓴다
        story._put("mbartist", "aaron neville", {"found": False, "ids": [], "v": story.MBARTIST_V})
        story._put("mb", self.key, {"found": False})
        d = story.artist(self.key)
        self.is_translated(d)
        self.assertEqual((d["sure"], len(self.asked)), (False, 1))
        self.assertEqual(story._get("artist", "aaron neville")["text_ko"], story._get("artist", self.AT)["text_ko"])

    def test_other_revision_is_not_borrowed(self):
        self.use_ai()
        story.artist(self.key)
        self.pages["an"]["en"] = ("Aaron Neville", self.EN + "He was born in 1941.")
        self.saved_ko("mb:other")
        info = story._in_korean("artist", "mb:other", story._artist_info("mb:other", "", [], True))
        self.assertEqual((len(self.asked), info["text_ko"][:5]), (2, "에런 네빌"))


class ArtistLookups(StoryBase):
    def test_korean_name_found_by_original_name(self):
        """Apple Music 의 한글 표기(«안드라스 쉬프»)를 Apple 검색으로 원어 이름으로 바꿔 MusicBrainz·위키백과에서 찾는다."""
        self.cfg.use_apple_music = True
        song = {"artist": "안드라스 쉬프", "album": "Partitas", "title": "Partita No. 1"}
        key = story.song_key(song)
        story._put("song", key, song)

        def mb(path, params):
            if path != "artist":
                return None
            if params["query"] == '"András Schiff"':
                return {"artists": [{"id": "schiff", "name": "András Schiff", "sort-name": "Schiff, András", "score": 100}]}
            return {"artists": [{"id": "other", "name": "Andreas Schiff", "score": 60}]}

        def http(url):
            if url.startswith("https://itunes.apple.com/search?") and "musicArtist" in url:
                return {"results": [{"artistName": "András Schiff", "artistId": 12345}]}
            return None

        def wd(params):
            if params.get("action") == "query" and params.get("srsearch") == "haswbstatement:P434=schiff":
                return {"query": {"search": [{"title": "Q1"}]}}
            if params.get("action") == "wbgetentities" and params.get("ids") == "Q1":
                return {"entities": entity("Q1", "schiff", {"enwiki": "András Schiff"})}
            return None

        self.src.mb, self.src.http, self.src.wd = mb, http, wd
        self.src.wiki = lambda url: (extract("Sir András Schiff is a Hungarian-born British classical pianist and conductor.")
                                     if "en.wikipedia.org" in url and "extracts" in url else None)
        out = story.artist(key)
        self.assertTrue(out["found"], out)
        self.assertEqual((out["lang"], out["title"]), ("en", "András Schiff"))
        self.assertIn("why_en", out)                    # AI 를 꺼 두어 영어 원문을 보여 준다(번역하러 나가지 않는다)
        saved = story._get("mbartist", story._norm("안드라스 쉬프"))
        self.assertEqual((saved["ids"], saved.get("alt")), (["schiff"], "András Schiff"))
        n = len(self.src.calls)
        self.assertEqual(story.original_name("안드라스 쉬프"), "András Schiff")
        self.assertTrue(story.artist(key)["found"])
        self.assertEqual(len(self.src.calls), n, "두 번째부터는 저장본으로 답해야 합니다")

    def test_original_name_needs_apple_music(self):
        self.cfg.use_apple_music = False
        self.assertIsNone(story.original_name("안드라스 쉬프"))
        self.assertEqual(self.src.calls, [])

    def test_original_name_ambiguous(self):
        self.cfg.use_apple_music = True
        self.src.http = lambda url: {"results": [{"artistName": "John Williams", "artistId": 1},
                                                 {"artistName": "John Williams", "artistId": 2}]}
        self.assertIsNone(story.original_name("존 윌리엄스"))

    def test_original_name_skips_multi_person_names(self):
        """0.6.1: «A, B & C»를 Apple 에 물으면 엉뚱한 한 사람이 원어 이름으로 저장됐다(French Montana·Jack DeJohnette).
        여러 사람 이름은 묻지 않고, 예전에 저장한 답도 읽지 않는다. apple_album 도 첫 사람으로 줄인 이름이 여럿이면 묻지 않는다."""
        self.cfg.use_apple_music = True
        chick = "Chick Corea, Miroslav Vitous & Roy Haynes"
        story._put("origname", story._norm(chick), {"found": True, "name": "Jack DeJohnette", "id": 125516, "v": 2})
        self.assertIsNone(story.original_name(chick), "예전 저장본은 읽지 않는다")
        self.assertIsNone(story.original_name("Bobo Stenson, Anders Jormin, Jon Fält"))
        self.assertIsNone(story.original_name("Keith Jarrett feat. Gary Peacock"))
        self.assertEqual(story.apple_album({"album": "Trio Music", "album_artist": "Chick Corea x Roy Haynes"}), {"found": False})
        self.assertEqual(self.src.calls, [], "Apple 에 묻지 않는다")

    def test_artist_ids_drops_original_name_of_multi_person_name(self):
        """예전 판이 여러 사람 이름의 «원어 이름»(엉뚱한 한 사람)으로 찾아 둔 MusicBrainz 번호는 버리고, 원어 이름 없이 다시 찾는다."""
        self.cfg.use_apple_music = True
        chick = "Chick Corea, Miroslav Vitous & Roy Haynes"
        story._put("mbartist", story._norm(chick), {"found": True, "ids": ["jdj"], "alt": "Jack DeJohnette", "v": 2})
        self.src.mb = lambda path, params: {"artists": []} if path == "artist" else None
        self.assertEqual(story._artist_ids(chick), [])
        saved = story._get("mbartist", story._norm(chick))
        self.assertEqual((saved["found"], saved["ids"], saved.get("alt")), (False, [], None))
        self.assertEqual([c[0] for c in self.src.calls], ["mb"], "MusicBrainz 에 전체 이름으로 한 번만, Apple 에는 묻지 않는다")
        # 한 사람 이름의 원어 이름 저장본은 그대로 쓴다
        story._put("mbartist", story._norm("안드라스 쉬프"), {"found": True, "ids": ["schiff"], "alt": "András Schiff", "v": 2})
        self.assertEqual(story._artist_ids("안드라스 쉬프"), ["schiff"])
        self.assertEqual(len(self.src.calls), 1)

    def test_band_page_missing_uses_leader(self):
        """밴드(Nik Bärtsch's Ronin) 글이 없으면 MusicBrainz 의 이름 주인(eponymous)의 글을 보여 준다."""
        song = {"artist": "Nik Bärtsch's Ronin", "album": "Awase", "title": "Modul 58"}
        key = story.song_key(song)
        story._put("song", key, song)
        story._put("mb", key, {"found": True, "v": story.MB_VERSION, "artist": "Nik Bärtsch's Ronin", "artist_ids": ["ronin"]})

        def mb(path, params):
            if path == "artist/ronin" and params.get("inc") == "artist-rels":
                return {"relations": [
                    {"type": "member of band", "attributes": ["eponymous"], "artist": {"id": "nik", "name": "Nik Bärtsch"}},
                    {"type": "member of band", "attributes": ["original"], "artist": {"id": "kaspar", "name": "Kaspar Rast"}}]}
            return None

        def wd(params):
            if params.get("action") == "query":
                hit = {"haswbstatement:P434=nik": [{"title": "Q9"}]}.get(params.get("srsearch"), [])
                return {"query": {"search": hit}}
            if params.get("action") == "wbgetentities" and params.get("ids") == "Q9":
                return {"entities": entity("Q9", "nik", {"enwiki": "Nik Bärtsch"})}
            return None

        self.src.mb, self.src.wd = mb, wd
        self.src.wiki = lambda url: (extract("Nik Bärtsch is a Swiss pianist, composer and bandleader from Zurich.")
                                     if "en.wikipedia.org" in url and "extracts" in url else None)
        out = story.artist(key)
        self.assertTrue(out["found"], out)
        self.assertEqual(out["title"], "Nik Bärtsch")
        self.assertEqual(out.get("of"), "Nik Bärtsch's Ronin")
        self.assertEqual(story._get("mbleader", "ronin"), {"found": True, "id": "nik", "name": "Nik Bärtsch"})
        self.assertFalse(story._get("artist", "mb:ronin")["found"])

    def test_band_with_two_eponymous_not_guessed(self):
        story._put("mbleader", "duo", {"found": False})
        self.assertIsNone(story._band_leader("duo"))
        self.src.mb = lambda path, params: {"relations": [
            {"type": "member of band", "attributes": ["eponymous"], "artist": {"id": "x", "name": "X"}},
            {"type": "member of band", "attributes": ["eponymous"], "artist": {"id": "y", "name": "Y"}}]}
        self.assertIsNone(story._band_leader("pair"))
        self.assertEqual(story._get("mbleader", "pair"), {"found": False})


# ---------------------------------------------------------------- 2026-12-14: 작곡가 약력·여럿이 함께한 곡·채우기

def recording(credits, work_rels=(), rid="r1"):
    """MusicBrainz 녹음 답. credits: [(이름, 번호, 잇는 말)], work_rels: [(종류, 이름, 번호)]."""
    return {"id": rid, "title": "T",
            "artist-credit": [{"name": n, "joinphrase": j, "artist": {"id": i, "name": n}} for n, i, j in credits],
            "relations": [{"type": "performance", "target-type": "work", "work": {"title": "W", "relations": [
                {"type": t, "target-type": "artist", "artist": {"id": i, "name": n}} for t, n, i in work_rels]}}]}


class PeopleBase(StoryBase):
    """이름 → MusicBrainz 번호(names), 번호 → 위키백과 글(pages)을 가짜 원천으로 잇는다.
    pages: 번호 → (사이트 «kowiki»|«enwiki», 글 제목, 본문). 위키데이터 이름 찾기·글 제목 찾기는 늘 «없음»이다."""

    def setUp(self):
        super().setUp()
        self.names: dict[str, list[str]] = {}
        self.pages: dict[str, tuple[str, str, str]] = {}

        def mb(path, params):
            if path == "artist":
                name = params["query"].strip('"')
                return {"artists": [{"id": i, "name": name, "score": 100} for i in self.names.get(name, [])]}
            return None

        def wd(params):
            act = params.get("action")
            if act == "query":
                m = re.fullmatch(r"haswbstatement:P434=(.+)", params.get("srsearch", ""))
                if m:
                    return {"query": {"search": [{"title": f"Q-{m.group(1)}"}] if m.group(1) in self.pages else []}}
            if act == "wbsearchentities":
                return {"search": []}
            if act == "wbgetentities":
                ents = {}
                for q in params["ids"].split("|"):
                    site, title, _ = self.pages[q[2:]]
                    ents |= entity(q, q[2:], {site: title})
                return {"entities": ents}
            return None

        def wiki(url):
            q = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
            if q.get("prop") == ["pageprops"]:
                return {"query": {"pages": {"-1": {}}}}
            if q.get("prop") == ["extracts"]:
                for site, title, text in self.pages.values():
                    if q.get("titles") == [title] and url.startswith(f"https://{site[:2]}."):
                        return extract(text)
            return None

        self.src.mb, self.src.wd, self.src.wiki = mb, wd, wiki

    def song(self, **kw):
        song = {"album": "Album", "title": "Song"} | kw
        key = story.song_key(song)
        story._put("song", key, song)
        return key

    def mb_asked(self):
        return [c[2]["query"] for c in self.src.calls if c[0] == "mb" and c[1] == "artist"]


KO = "는 대한민국에서 태어난 음악가이다. 이 문장은 시험용 본문으로, 마흔 글자를 넘기려고 조금 길게 적었다."
EN = (" is a musician. This sentence is a test body, written a little long to pass forty characters.\n\n"
      "Second paragraph of the article.")


class MbSummary(StoryBase):
    def test_composer_ids_and_credit_names(self):
        rec = recording([("Keith Jarrett", "kj", " / "), ("Charlie Haden", "ch", "")],
                        [("composer", "Comp One", "c1"), ("lyricist", "Lyr", "l1"), ("composer", "Comp One", "c1"),
                         ("writer", "Wri", "w1")])
        s = story._mb_summary(rec)
        self.assertEqual(s["v"], 3)
        self.assertEqual(s["artist"], "Keith Jarrett / Charlie Haden")
        self.assertEqual((s["artist_ids"], s["artist_names"]), (["kj", "ch"], ["Keith Jarrett", "Charlie Haden"]))
        self.assertEqual(s["composers"], [{"name": "Comp One", "id": "c1"}])          # 같은 사람은 한 번, writer 보다 composer
        s = story._mb_summary(recording([("A", "a", "")], [("writer", "Wri", "w1")]))
        self.assertEqual(s["composers"], [{"name": "Wri", "id": "w1"}])               # composer 가 없으면 writer(작사·작곡)

    def test_v2_upgrade_fetches_recording_once(self):
        song = {"artist": "A", "album": "Al", "title": "T"}
        key = story.song_key(song)
        old = {"found": True, "v": 2, "id": "r1", "album_match": True, "album": {"title": "Al", "rg": "rg1"},
               "artist_ids": ["a"]}
        story._put("mb", key, old)
        self.src.mb = lambda path, params: recording([("A", "a", "")], [("composer", "C", "c")]) if path == "recording/r1" else None
        out = story.musicbrainz(song)
        self.assertEqual((out["v"], out["composers"], out["album"], out["album_match"]),
                         (story.MB_VERSION, [{"name": "C", "id": "c"}], old["album"], True))
        self.assertEqual(len(self.src.calls), 1, "곡을 다시 찾지 않고 그 녹음만 받아야 합니다")
        story.musicbrainz(song)
        self.assertEqual(len(self.src.calls), 1)

    def test_v2_upgrade_failure_keeps_old(self):
        song = {"artist": "A", "album": "Al", "title": "T"}
        old = {"found": True, "v": 2, "id": "r1", "artist_ids": ["a"]}
        story._put("mb", story.song_key(song), old)
        self.src.mb = lambda path, params: OSError("MusicBrainz 연결 실패")
        self.assertEqual(story.musicbrainz(song), old, "받지 못하면 옛 것을 그대로 보여 줍니다")


class MultiArtist(PeopleBase):
    def test_mb_credits_each_person(self):
        """MusicBrainz 크레딧이 둘이면 첫 사람 글 + others. 번호를 쓰므로 이름으로 찾지 않는다(확실)."""
        key = self.song(artist="Keith Jarrett, Charlie Haden")
        story._put("mb", key, {"found": True, "v": story.MB_VERSION, "artist": "Keith Jarrett / Charlie Haden",
                               "artist_ids": ["kj", "ch"], "artist_names": ["Keith Jarrett", "Charlie Haden"]})
        self.pages = {"kj": ("kowiki", "키스 재럿", "키스 재럿" + KO), "ch": ("enwiki", "Charlie Haden", "Charlie Haden" + EN)}
        out = story.artist(key)
        self.assertTrue(out["found"], out)
        self.assertEqual((out["title"], out["sure"]), ("키스 재럿", True))
        self.assertEqual(out["others"], [{"i": 1, "name": "Charlie Haden"}])
        self.assertEqual(self.mb_asked(), [], "크레딧 번호가 있으면 이름으로 찾지 않습니다")
        self.assertIsNone(story._get("artist", "mb:ch"), "다른 사람은 화면이 따로 받습니다(첫 답을 늦추지 않는다)")
        o = story.artist(key, 1)
        self.assertEqual((o["found"], o["i"], o["name"], o["lang"], o["sure"]), (True, 1, "Charlie Haden", "en", True))
        self.assertIn("Second paragraph", o["text"])
        n = len(self.src.calls)
        story.everyone(story.artist, key)
        self.assertEqual(len(self.src.calls), n, "받아 둔 글은 다시 묻지 않습니다")
        self.assertFalse(story.artist(key, 7)["found"])

    def test_whole_name_first(self):
        """«Simon & Garfunkel»: 전체 이름의 글이 있으면 그 글 하나만 보여 주고 사람마다 쪼개 찾지 않는다."""
        key = self.song(artist="Simon & Garfunkel")
        self.names = {"Simon & Garfunkel": ["sg"]}
        self.pages = {"sg": ("enwiki", "Simon & Garfunkel", "Simon & Garfunkel" + EN)}
        out = story.artist(key)
        self.assertTrue(out["found"], out)
        self.assertNotIn("others", out)
        self.assertEqual(self.mb_asked(), ['"Simon & Garfunkel"'])
        self.assertEqual(out["sure"], False)                     # 이름으로 찾았다 → 화면에 «확인 필요»

    def test_each_person_when_whole_missing(self):
        key = self.song(artist="Ophélie Gaillard, Novus Quartet & Liz Berto, Whale")
        self.names = {"Ophélie Gaillard": ["og"], "Novus Quartet": ["nq"], "Whale": ["w1", "w2"]}
        self.pages = {"og": ("enwiki", "Ophélie Gaillard", "Ophélie Gaillard" + EN)}
        out = story.artist(key)
        self.assertTrue(out["found"], out)
        self.assertEqual((out["title"], out["sure"]), ("Ophélie Gaillard", False))
        self.assertEqual([o["name"] for o in out["others"]], ["Novus Quartet", "Liz Berto", "Whale"])
        self.assertEqual(self.mb_asked(), ['"Ophélie Gaillard, Novus Quartet & Liz Berto, Whale"', '"Ophélie Gaillard"'],
                         "뒷사람은 화면이 부를 때 찾습니다")
        self.assertEqual((story.artist(key, 1)["found"], story.artist(key, 1)["why"]), (False, "none"))   # 번호는 있으나 글 없음
        self.assertEqual(story.artist(key, 2)["why"], "none")                                         # MusicBrainz 에도 없음
        self.assertEqual((story.artist(key, 3)["why"], story.artist(key, 3)["name"]), ("many", "Whale"))  # 같은 이름 둘: 고르지 않는다

    def test_first_missing_uses_next_and_says_why(self):
        key = self.song(artist="Daniele di Bonaventura & Giovanni Guidi")
        self.names = {"Giovanni Guidi": ["gg"]}
        self.pages = {"gg": ("enwiki", "Giovanni Guidi", "Giovanni Guidi" + EN)}
        out = story.artist(key)
        self.assertEqual(out["title"], "Giovanni Guidi")
        self.assertEqual(out["passed"], [{"name": "Daniele di Bonaventura", "why": "none"}])
        self.assertNotIn("others", out)                          # 마지막 사람이라 뒤에 남은 사람이 없다

    def test_musicbrainz_tries_whole_name_first(self):
        """곡 찾기도 전체 이름을 먼저 본다(12-14 실측: «Simon»으로 찾다가 Paul Simon 의 녹음을 집었다)."""
        self.names = {"Simon & Garfunkel": ["sg"], "Simon": ["simon"], "Keith Jarrett": ["kj"]}
        base = self.src.mb

        def mb(path, params):
            if path == "recording" and "arid:sg" in params["query"]:
                return {"recordings": [{"id": "rec-sg", "title": "The Sound of Silence", "score": 100,
                                        "releases": [{"title": "Sounds of Silence"}]}]}
            if path == "recording" and "arid:kj" in params["query"]:
                return {"recordings": [{"id": "rec-kj", "title": "For All We Know", "score": 100, "releases": [{"title": "Jasmine"}]}]}
            if path == "recording/rec-sg":
                return recording([("Simon & Garfunkel", "sg", "")], [("writer", "Paul Simon", "ps")], "rec-sg")
            if path == "recording/rec-kj":
                return recording([("Keith Jarrett", "kj", " / "), ("Charlie Haden", "ch", "")],
                                 [("composer", "J. Fred Coots", "jfc")], "rec-kj")
            return base(path, params)
        self.src.mb = mb
        out = story.musicbrainz({"artist": "Simon & Garfunkel", "album": "Sounds of Silence", "title": "The Sound of Silence"})
        self.assertEqual((out["artist_ids"], out["composers"]), (["sg"], [{"name": "Paul Simon", "id": "ps"}]))
        self.assertEqual(self.mb_asked(), ['"Simon & Garfunkel"'], "첫 사람 «Simon»으로는 찾지 않아야 합니다")
        out = story.musicbrainz({"artist": "Keith Jarrett, Charlie Haden", "album": "Jasmine", "title": "For All We Know"})
        self.assertEqual(out["artist_ids"], ["kj", "ch"])
        self.assertEqual(self.mb_asked()[1:], ['"Keith Jarrett, Charlie Haden"', '"Keith Jarrett"'])

    def test_single_credit_not_split(self):
        song = {"artist": "Earth, Wind & Fire", "title": "September"}
        mb = {"found": True, "artist": "Earth, Wind & Fire", "artist_ids": ["ewf"], "artist_names": ["Earth, Wind & Fire"]}
        plan, people = story._plan_artists(song, mb)
        self.assertEqual(people, [("Earth, Wind & Fire", "ewf")])
        self.assertEqual(plan, [("Earth, Wind & Fire", "ewf", 0)])
        # 판 2 저장본(크레딧 이름 없음): 이름을 쪼개 짝이 맞을 때만 쓴다
        mb = {"found": True, "artist": "A & B", "artist_ids": ["a", "b"]}
        self.assertEqual(story._plan_artists({"artist": "A & B"}, mb)[1], [("A", "a"), ("B", "b")])
        mb = {"found": True, "artist": "A & B & C", "artist_ids": ["a", "b"]}
        self.assertEqual(story._plan_artists({"artist": "A & B & C"}, mb)[1], [("", "a"), ("", "b")])


class Composers(PeopleBase):
    def test_plan_from_mb_credit(self):
        mb = {"found": True, "artist": "András Schiff", "artist_ids": ["schiff"], "artist_names": ["András Schiff"],
              "composers": [{"name": "Johannes Brahms", "id": "brahms"}, {"name": "X", "id": "x"}, {"name": "Y", "id": "y"}]}
        plan, people = story._plan_composers({"artist": "András Schiff", "composer": "Brahms"}, mb)
        self.assertEqual(people, [("Johannes Brahms", "brahms"), ("X", "x")])        # 둘까지, 태그보다 MusicBrainz
        self.assertEqual(plan[0], ("Johannes Brahms", "brahms", 0))

    def test_same_as_performer_has_no_composer(self):
        mb = {"found": True, "artist": "IU", "artist_ids": ["iu"], "artist_names": ["IU"], "composers": [{"name": "IU", "id": "iu"}]}
        self.assertEqual(story._plan_composers({"artist": "아이유", "composer": "이지은"}, mb), ([], []))   # 번호가 같다
        for comp in ("paul  simon", "Simon, Paul", "Paul Simon (vocals)"):
            self.assertEqual(story._plan_composers({"artist": "Paul Simon", "composer": comp}, {}), ([], []), comp)
        plan, people = story._plan_composers({"artist": "Paul Simon", "composer": "Paul Simon & Art Garfunkel"}, {})
        self.assertEqual((plan, people), ([("Art Garfunkel", None, 0)], [("Art Garfunkel", None)]))   # 연주자가 섞인 전체 이름은 찾지 않는다
        # 앨범 아티스트는 연주자로 치지 않는다(작곡가를 앨범 아티스트로 적는 음반)
        self.assertEqual(story._plan_composers({"artist": "András Schiff", "album_artist": "Johannes Brahms",
                                                "composer": "Johannes Brahms"}, {})[1], [("Johannes Brahms", None)])

    def test_split_and_clean(self):
        self.assertEqual(story._composer_split("Brahms, Johannes"), ["Brahms, Johannes"])
        self.assertEqual(story._composer_split("Dvořák, Antonín"), ["Dvořák, Antonín"])
        self.assertEqual(story._composer_split("김동률, 이적"), ["김동률", "이적"])
        self.assertEqual(story._composer_split("John Lennon & Paul McCartney"), ["John Lennon", "Paul McCartney"])
        plan, people = story._plan_composers({"artist": "Z", "composer": "A; B; C"}, {})
        self.assertEqual(people, [("A", None), ("B", None)])
        self.assertEqual(plan[0], ("A; B; C", None, None))                          # 전체 이름을 먼저 본다
        self.assertEqual(story._plan_composers({"artist": "Z", "composer": "Johannes Brahms (1833-1897)"}, {})[1],
                         [("Johannes Brahms", None)])

    def test_mb_composer_page(self):
        key = self.song(artist="András Schiff", composer="Brahms")
        story._put("mb", key, {"found": True, "v": story.MB_VERSION, "artist": "András Schiff", "artist_ids": ["schiff"],
                               "artist_names": ["András Schiff"], "composers": [{"name": "Johannes Brahms", "id": "brahms"}]})
        self.pages = {"brahms": ("kowiki", "요하네스 브람스", "요하네스 브람스" + KO)}
        out = story.composer(key)
        self.assertTrue(out["found"], out)
        self.assertEqual((out["title"], out["lang"], out["sure"], out["from"]), ("요하네스 브람스", "ko", True, "mb"))
        self.assertNotIn("others", out)
        self.assertTrue(story._get("artist", "mb:brahms")["found"], "작곡가 글도 «artist»에 저장합니다")
        self.assertEqual(self.mb_asked(), [])

    def test_korean_composer_name_via_apple(self):
        """Apple Music 이 준 «요하네스 브람스»: 원어 이름(Apple 검색) → MusicBrainz 번호 → 위키백과. 이름으로 찾았으니 확인 필요."""
        self.cfg.use_apple_music = True
        key = self.song(artist="안드라스 쉬프", composer="요하네스 브람스", source="Apple Music")
        self.names = {"Johannes Brahms": ["brahms"]}
        self.pages = {"brahms": ("enwiki", "Johannes Brahms", "Johannes Brahms" + EN)}
        self.src.http = lambda url: ({"results": [{"artistName": "Johannes Brahms", "artistId": 7}]}
                                     if url.startswith("https://itunes.apple.com/search?") and "%EC%9A%94" in url else None)
        out = story.composer(key)
        self.assertTrue(out["found"], out)
        self.assertEqual((out["title"], out["sure"], out["from"], out["from_tag"]), ("Johannes Brahms", False, "tag", "Apple Music 곡 정보"))
        self.assertEqual(self.mb_asked(), ['"요하네스 브람스"', '"Johannes Brahms"'])
        self.assertTrue(story._get("artist", story._norm("요하네스 브람스"))["found"])

    def test_no_composer_asks_nothing(self):
        key = self.song(artist="Keith Jarrett")
        out = story.composer(key)
        self.assertEqual((out["found"], out.get("none")), (False, True))
        self.assertEqual(self.src.calls, [])

    def test_gather_lists_composers(self):
        key = self.song(artist="András Schiff", composer="Johannes Brahms", length=100)
        story._put("mb", key, {"found": False, "why": "없음", "av": story.MBARTIST_V})
        story._put("lyrics", key, {"found": False, "why": "가사를 찾지 못함"})
        d = story.gather(story._get("song", key))
        self.assertEqual(d["composers"], ["Johannes Brahms"])
        self.assertEqual(d["fill"]["facts"][0], ["작곡", "Johannes Brahms", "파일 태그"], "75: 원천이 빈 곡은 파일 태그(_tag_from)")
        self.assertEqual(self.src.calls, [])


class Fill(StoryBase):
    SONG = {"artist": "안드라스 쉬프", "album": "Johannes Brahms: Klavierstücke", "title": "Albumblatt in A Minor",
            "composer": "요하네스 브람스", "genre": "클래식", "year": "2026", "source": "Apple Music"}

    def setUp(self):
        super().setUp()
        self.key = self.put(self.SONG)

    def put(self, song, mb=None):
        key = story.song_key(song)
        story._put("song", key, song)
        story._put("mb", key, mb or {"found": False, "why": "MusicBrainz에서 이 곡을 찾지 못했습니다", "av": story.MBARTIST_V})
        return key

    def test_tags_then_apple_album(self):
        self.cfg.use_apple_music = True
        f = story.fill(self.key, fetch=False)
        self.assertTrue(f["more"])
        self.assertEqual(self.src.calls, [], "첫 화면은 밖에 묻지 않습니다")
        self.assertEqual(f["facts"], [["작곡", "요하네스 브람스", "Apple Music 곡 정보"], ["장르", "클래식", "Apple Music 곡 정보"],
                                      ["발매", "2026", "Apple Music 곡 정보"]])

        def http(url):
            if url.startswith("https://itunes.apple.com/search?"):
                return {"results": [{"artistName": "András Schiff", "artistId": 3520027}]}
            if url.startswith("https://itunes.apple.com/lookup?") and "id=3520027" in url and "entity=album" in url:
                return {"results": [{"wrapperType": "artist"}, {
                    "wrapperType": "collection", "collectionName": "Johannes Brahms: Klavierstücke",
                    "releaseDate": "2026-09-18T07:00:00Z", "trackCount": 30, "primaryGenreName": "클래식",
                    "copyright": "℗ 2026 ECM Records GmbH, under exclusive license to Deutsche Grammophon GmbH, Berlin",
                    "collectionViewUrl": "https://music.apple.com/kr/album/x/6792016153?uo=4"}]}
            return None
        self.src.http = http
        f = story.fill(self.key)
        self.assertFalse(f["more"])
        facts = {r[0]: r[1:] for r in f["facts"]}
        self.assertEqual(facts["발매"], ["2026-09-18", "Apple Music"])
        self.assertEqual(facts["레이블"], ["ECM Records GmbH, under exclusive license to Deutsche Grammophon GmbH, Berlin", "Apple Music"])
        self.assertEqual(f["credits"], [["아티스트", "안드라스 쉬프", "Apple Music 곡 정보"], ["작곡", "요하네스 브람스", "Apple Music 곡 정보"]])
        self.assertFalse(any("entity=song" in c[1] for c in self.src.calls if c[0] == "http"),
                         "Apple 곡 목록은 작곡가를 주지 않아 쓰지 않습니다")
        n = len(self.src.calls)
        self.assertFalse(story.fill(self.key, fetch=False)["more"])
        self.assertEqual(len(self.src.calls), n)

    def test_library_song_uses_file_tags_only(self):
        self.cfg.use_apple_music = True
        key = self.put({"artist": "Keith Jarrett", "album_artist": "Keith Jarrett Trio", "album": "Standards", "title": "X",
                        "year": "1983", "genre": "Jazz", "composer": "", "source": "1975", "album_id": 7})
        f = story.fill(key)
        self.assertEqual(f["facts"], [["장르", "Jazz", "파일 태그"], ["발매", "1983", "파일 태그"]])
        self.assertEqual(f["credits"], [["아티스트", "Keith Jarrett", "파일 태그"], ["앨범 아티스트", "Keith Jarrett Trio", "파일 태그"]])
        self.assertEqual(self.src.calls, [])

    def test_discogs_composer_only_for_this_track(self):
        key = self.put({"artist": "A", "album": "Al", "title": "T", "source": "Apple Music"})
        dg = {"found": True, "on_track": True, "labels": ["ECM 2850"], "genres": ["Jazz"], "year": "2025",
              "track_credits": {"played": [["작곡", ["Comp"]], ["피아노", ["A"]]], "made": []}}
        story._put("discogs", key, dg)
        f = story.fill(key)
        self.assertEqual(f["facts"], [["작곡", "Comp", "Discogs"], ["장르", "Jazz", "Discogs"], ["발매", "2025", "Discogs"],
                                      ["레이블", "ECM 2850", "Discogs"]])
        story._put("discogs", key, dg | {"on_track": False})       # 음반 전체 크레딧: 다른 곡의 작곡가일 수 있다
        self.assertNotIn("작곡", [r[0] for r in story.fill(key)["facts"]])

    def test_mb_found_is_not_mixed(self):
        key = self.put(self.SONG | {"title": "Other"}, {"found": True, "v": story.MB_VERSION, "credits": {}})
        self.assertEqual(story.fill(key), {"facts": [], "credits": [], "more": False})



class DiscogsArtists(PeopleBase):
    """0.5.12: 소스가 빠뜨린 공동 연주자를 Discogs 음반 아티스트로 보탠다(12-17 TIDAL «Trilly» — TIDAL 은 Daniele Di Bonaventura
    한 사람만 주었고 MusicBrainz 는 음반을 못 찾았다. Discogs 음반 아티스트는 «Daniele Di Bonaventura, Giovanni Guidi»)."""
    SONG = {"title": "Trilly", "artist": "Daniele Di Bonaventura", "album": "Reminiscenze", "source": "Apple Music"}
    REL = {"id": 9001, "title": "Reminiscenze", "year": 2025, "uri": "https://www.discogs.com/release/9001",
           "artists": [{"name": "Daniele Di Bonaventura"}, {"name": "Giovanni Guidi"}],
           "tracklist": [{"title": "Trilly", "type_": "track", "position": "3",
                          "extraartists": [{"name": "Giovanni Guidi", "role": "Written-By"}]},
                         {"title": "Other", "type_": "track", "position": "4"}],
           "notes": "Daniele di Bonaventura, Bandoneon\nGiovanni Guidi, piano\nRecorded at …"}

    def setUp(self):
        super().setUp()
        story._more_memo.clear()            # /api/now 용 2초 기억(곡마다)은 시험마다 비운다

    def put(self, song, rel=None, mb=None):
        story._more_memo.clear()
        key = story.song_key(song)
        story._put("song", key, song)
        story._put("mb", key, mb or {"found": False, "why": "MusicBrainz에서 이 곡을 찾지 못했습니다", "av": story.MBARTIST_V})
        story._put("lyrics", key, {"found": False, "why": "가사 없음"})
        story._put("discogs", key, story._dg_summary(rel or self.REL, song))
        return key

    def test_summary_keeps_each_artist_and_notes(self):
        d = story._dg_summary(self.REL, self.SONG)
        self.assertEqual(d["artists"], ["Daniele Di Bonaventura", "Giovanni Guidi"], "쉼표로 잇지 않고 한 사람씩")
        self.assertEqual(d["v"], story.DG_V)
        self.assertTrue(d["on_track"])
        self.assertIn("Giovanni Guidi, piano", d["notes"], "음반 메모는 적힌 그대로")
        self.assertEqual(story._dg_summary({**self.REL, "artists": [{"name": "Various"}, {"name": "Giovanni Guidi (2)"}]},
                                           self.SONG)["artists"], ["Various", "Giovanni Guidi"], "번호 꼬리 «(2)»는 뗀다(_dg_name)")

    def test_trilly_credits_plan_and_header(self):
        key = self.put(self.SONG)
        f = story.fill(key)
        self.assertEqual(f["credits"], [["아티스트", "Daniele Di Bonaventura", "Apple Music 곡 정보"], ["아티스트", "Giovanni Guidi", "Discogs"],
                                        ["작곡", "Giovanni Guidi", "Discogs"]],
                         "소스 이름 먼저, Discogs 가 보탠 이름 뒤 — 음반 메모를 악기로 읽어 지어내지 않는다")
        plan, people = story._plan_artists(self.SONG, {}, story._artist_more(self.SONG, story._get("discogs", key)))
        self.assertEqual(people, [("Daniele Di Bonaventura", None), ("Giovanni Guidi", None)], "약력 탭에 Guidi 자리")
        self.assertEqual(plan[-1], ("Giovanni Guidi", None, 1))
        self.assertEqual(story.artist_more(key, self.SONG), ["Giovanni Guidi"], "재생 막대·지금 곡 화면에 보탤 이름")
        d = story.gather(self.SONG)
        self.assertEqual(d["artist_full"], "Daniele Di Bonaventura, Giovanni Guidi", "곡 이야기 머리")
        self.assertEqual(d["song"]["artist"], "Daniele Di Bonaventura", "소스 값은 그대로")
        self.assertEqual(d["key"], key, "곡 열쇠는 소스 값으로 — 저장본이 갈리지 않는다")
        self.assertEqual(self.src.calls, [], "받아 둔 것만 쓴다(밖에 묻지 않는다)")

    def test_trilly_artist_tab_lists_guidi(self):
        key = self.put(self.SONG)
        self.names = {"Daniele Di Bonaventura": ["d1"], "Giovanni Guidi": ["g1"]}
        self.pages = {"d1": ("kowiki", "다니엘레 디 보나벤투라", "다니엘레 디 보나벤투라" + KO)}
        out = story.artist(key)
        self.assertTrue(out["found"])
        self.assertEqual(out["others"], [{"i": 1, "name": "Giovanni Guidi"}], "Guidi 의 약력도 볼 수 있다")

    def test_name_already_there_is_not_added(self):
        for artist in ("Daniele di Bonaventura & Giovanni Guidi", "Giovanni GUIDI, Daniele Di Bonaventura"):
            with self.subTest(artist):
                song = self.SONG | {"artist": artist}
                key = self.put(song)
                self.assertEqual(story.artist_more(key, song), [], "대소문자·«di/Di» 차이는 같은 사람")
                self.assertEqual([r for r in story.fill(key)["credits"] if r[2] == "Discogs" and r[0] == "아티스트"], [])
        song = self.SONG | {"artist": "Antonin Dvorak"}
        key = self.put(song, {**self.REL, "artists": [{"name": "Antonín Dvořák"}, {"name": "Various"}]})
        self.assertEqual(story._artist_more(song, story._get("discogs", key)), [], "악센트 차이도 같은 사람 · «Various»는 보태지 않는다")
        song = self.SONG | {"album_artist": "Giovanni Guidi"}
        key = self.put(song)
        self.assertEqual(story.artist_more(key, song), [], "앨범 아티스트에 이미 있으면 소스가 아는 사람이다")

    def test_musicbrainz_found_keeps_old_behaviour(self):
        mb = {"found": True, "v": story.MB_VERSION, "credits": {}, "artist": "Daniele di Bonaventura & Giovanni Guidi",
              "artist_ids": ["d1", "g1"], "artist_names": ["Daniele di Bonaventura", "Giovanni Guidi"]}
        key = self.put(self.SONG, mb=mb)
        before = story._plan_artists(self.SONG, mb)
        self.assertEqual(story._plan_artists(self.SONG, mb, story._artist_more(self.SONG, story._get("discogs", key), mb)), before,
                         "MusicBrainz 크레딧에 이미 있으면 약력 계획은 그대로")
        self.assertEqual(story.fill(key), {"facts": [], "credits": [], "more": False}, "MusicBrainz 에서 찾은 곡은 채운 줄을 만들지 않는다")
        solo = mb | {"artist": "Daniele di Bonaventura", "artist_ids": ["d1"], "artist_names": ["Daniele di Bonaventura"]}
        plan, people = story._plan_artists(self.SONG, solo, story._artist_more(self.SONG, story._get("discogs", key), solo))
        self.assertEqual(people, [("Daniele di Bonaventura", "d1"), ("Giovanni Guidi", None)], "MusicBrainz 결과에 없을 때만 뒤에 보탠다")

    def test_only_outside_sources_and_sure_release(self):
        lib = self.SONG | {"source": "1975", "album_id": 3}
        key = self.put(lib)
        self.assertEqual(story.artist_more(key, lib), [], "파일 태그가 있는 곡은 태그가 기준")
        self.assertEqual([r for r in story.fill(key)["credits"] if r[2] == "Discogs" and r[0] == "아티스트"], [])
        rel = {**self.REL, "tracklist": [{"title": "Trilly", "type_": "track", "position": "3"}]}   # 곡은 맞지만 이 곡 크레딧은 없다
        key = self.put(self.SONG | {"title": "Trilly"}, rel)
        dg = story._get("discogs", key)
        self.assertFalse(dg["on_track"])
        self.assertEqual(story.artist_more(key, self.SONG), [], "아티스트 표기에는 이 곡 크레딧까지 맞았을 때(on_track)만")
        self.assertIn(["아티스트", "Giovanni Guidi", "Discogs"], story.fill(key)["credits"], "곡 이야기 크레딧은 곡 목록의 제목이 맞으면")
        rel = {**self.REL, "tracklist": [{"title": "Something Else", "type_": "track"}]}
        key = self.put(self.SONG, rel)
        self.assertEqual(story._artist_more(self.SONG, story._get("discogs", key)), [], "음반에서 이 곡을 못 찾았으면 보태지 않는다")

    def test_old_saved_discogs_is_fetched_again(self):
        """DG_V 전의 저장본(artists 칸 없음)은 쓰지 않고, 다음에 Discogs 를 볼 때 다시 받는다."""
        key = self.put(self.SONG)
        old = {k: v for k, v in story._get("discogs", key).items() if k not in ("artists", "v")}
        story._put("discogs", key, old)
        story._more_memo.clear()
        self.assertEqual(story.artist_more(key, self.SONG), [])
        asked = []

        def dg(path, token, **params):
            asked.append(path)
            if path == "database/search":
                return {"results": [{"id": 9001, "title": "Daniele Di Bonaventura - Reminiscenze", "format": ["CD"]}]}
            return self.REL
        with mock.patch.object(story, "_dg_get", dg):
            out = story.discogs(key, "token")
        self.assertEqual(asked, ["database/search", "releases/9001"])
        self.assertEqual(out["artists"], ["Daniele Di Bonaventura", "Giovanni Guidi"])
        story._more_memo.clear()
        self.assertEqual(story.artist_more(key, self.SONG), ["Giovanni Guidi"])


class AppleAlbum(StoryBase):
    """0.5.13: Apple 공개 검색으로 음반 정보를 못 찾는 경우를 줄인다. 가짜 답은 12-17 실측을 흉내 낸다.
    - KR 스토어: search?entity=musicArtist 는 된다(«김광석» 3명). lookup?id=…&entity=album 도 된다(이름·제목이 한글).
    - KR 스토어: search?entity=album·song 은 늘 0건. US 스토어는 영문 표기(«Kim Kwang Seok»)로 준다."""

    def setUp(self):
        super().setUp()
        self.cfg.use_apple_music = True
        self.artists: dict[str, list[dict]] = {}          # KR musicArtist 검색: 이름 → 결과
        self.albums: dict[int, list[str]] = {}            # KR lookup: 아티스트 번호 → 음반 제목들
        self.names: dict[int, str] = {}
        self.us: list[dict] = []                          # US album 검색 결과
        self.src.http = self.http

    def http(self, url):
        u = urllib.parse.urlsplit(url)
        q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
        if u.path == "/search" and q.get("entity") == "musicArtist" and q.get("country") == "KR":
            return {"resultCount": len(self.artists.get(q["term"], [])), "results": self.artists.get(q["term"], [])}
        if u.path == "/search" and q.get("country") == "KR":
            return {"resultCount": 0, "results": []}              # KR 스토어 album·song 검색은 늘 0건(실측)
        if u.path == "/search" and q.get("entity") == "album" and q.get("country") == "US":
            return {"resultCount": len(self.us), "results": self.us}
        if u.path == "/lookup" and q.get("entity") == "album" and q.get("country") == "KR":
            aid = int(q["id"])
            return {"results": [{"wrapperType": "artist", "artistId": aid, "artistName": self.names.get(aid, "")}] + [
                self.coll(aid, t, n) for n, t in enumerate(self.albums.get(aid, []))]}
        return None

    def coll(self, aid, title, n=0, artist=None):
        return {"wrapperType": "collection", "collectionType": "Album", "artistId": aid, "collectionId": aid * 100 + n,
                "artistName": artist or self.names.get(aid, ""), "collectionName": title, "trackCount": 10,
                "releaseDate": "1995-03-01T08:00:00Z", "copyright": "℗ 1995 Label", "primaryGenreName": "가요",
                "collectionViewUrl": f"https://music.apple.com/kr/album/x/{aid * 100 + n}?uo=4"}

    def kim(self, holders=(543489568,)):
        """«김광석» 동명이인 셋(12-17 실측 번호). holders 가 «다시 부르기 1»을 가진 후보."""
        ids = [543489568, 1763553289, 1587914715]
        self.artists["김광석"] = [{"wrapperType": "artist", "artistName": "김광석", "artistId": i} for i in ids]
        self.names = {i: "김광석" for i in ids}
        self.albums = {543489568: ["김광석 네번째", "김광석 다시부르기 2"], 1763553289: ["화음"], 1587914715: ["노래"]}
        for i in holders:
            self.albums[i] = self.albums[i] + ["다시 부르기 1"]

    def apple_calls(self):
        return [urllib.parse.urlsplit(c[1]) for c in self.src.calls if c[0] == "http"]

    SONG = {"title": "서른 즈음에", "artist": "김광석", "album": "다시 부르기 1", "source": "Apple Music"}

    def test_namesakes_one_has_album(self):
        self.kim()
        out = story.apple_album(self.SONG)
        self.assertTrue(out["found"], out)
        self.assertEqual((out["title"], out["artist"], out["match"], out["by"], out["store"]),
                         ("다시 부르기 1", "김광석", "exact", "album", "KR"), "KR lookup 의 한글 이름·제목을 그대로")
        self.assertEqual(out["url"], "https://music.apple.com/kr/album/x/54348956802")
        calls = self.apple_calls()
        self.assertEqual([c.path for c in calls], ["/search", "/lookup", "/lookup", "/lookup"], "요청은 검색 1 + 후보 3")
        on = story._get("origname", story._norm("김광석"))
        self.assertEqual((on["found"], on["id"], on["by"], on["name"]), (True, 543489568, "album", None),
                         "가려낸 번호를 남긴다(원어 이름은 같은 한글이라 없음)")
        self.assertIsNone(story.original_name("김광석"))
        n = len(self.src.calls)
        self.assertEqual(story.apple_album(self.SONG), out)
        self.assertEqual(len(self.src.calls), n, "두 번째는 저장본")
        # 같은 이름의 다른 음악가의 음반도 후보 목록으로 다시 가려낸다(이름 검색은 다시 하지 않는다)
        other = story.apple_album({"artist": "김광석", "album": "화음", "title": "x"})
        self.assertEqual((other["found"], other["by"]), (True, "album"))
        self.assertEqual([c.path for c in self.apple_calls()[4:]], ["/lookup"] * 3)
        self.assertEqual(story._get("origname", story._norm("김광석"))["id"], 1763553289)

    def test_namesakes_two_have_album_refuses(self):
        self.kim(holders=(543489568, 1587914715))
        out = story.apple_album(self.SONG)
        self.assertFalse(out["found"])
        self.assertIn("2명", out["why"])
        self.assertEqual(out["v"], story.APPLE_V)
        self.assertFalse(story._get("origname", story._norm("김광석"))["found"], "고르지 못했으면 원어 이름 저장본도 그대로")

    def test_namesakes_none_has_album(self):
        self.kim(holders=())
        out = story.apple_album(self.SONG)
        self.assertFalse(out["found"])
        self.assertEqual([c.path for c in self.apple_calls()], ["/search", "/lookup", "/lookup", "/lookup"])

    def test_only_three_candidates_are_looked_at(self):
        self.kim()
        self.artists["김광석"] += [{"artistName": "김광석", "artistId": 9000 + i} for i in range(2)]
        story.apple_album(self.SONG)
        self.assertEqual(len([c for c in self.apple_calls() if c.path == "/lookup"]), 3, "후보는 검색 결과 앞의 3명")

    def test_single_artist_path_unchanged(self):
        self.artists["안드라스 쉬프"] = [{"artistName": "András Schiff", "artistId": 3520027}]
        self.names = {3520027: "András Schiff"}
        self.albums = {3520027: ["Bach: Partitas", "Bach: Partitas (Remastered)"]}
        out = story.apple_album({"artist": "안드라스 쉬프", "album": "Bach: Partitas", "title": "x"})
        self.assertEqual((out["found"], out["by"], out["match"]), (True, "one", "exact"))
        self.assertEqual([c.path for c in self.apple_calls()], ["/search", "/lookup"])
        on = story._get("origname", story._norm("안드라스 쉬프"))
        self.assertEqual((on["name"], on["id"]), ("András Schiff", 3520027))
        self.assertNotIn("by", on, "«하나만 나온» 경로의 저장본은 전과 같다")

    def test_tail_rule(self):
        self.artists["Keith Jarrett"] = [{"artistName": "Keith Jarrett", "artistId": 1}]
        self.names = {1: "Keith Jarrett"}
        self.albums = {1: ["The Köln Concert [2012 Remastered]", "Facing You (Deluxe Edition)", "Facing You (Remastered)",
                           "Standards, Vol. 1 - EP", "Standards, Vol. 1 (Live)"]}
        get = lambda album: story.apple_album({"artist": "Keith Jarrett", "album": album, "title": "x"})
        out = get("The Köln Concert")
        self.assertEqual((out["found"], out["match"], out["title"]), (True, "tail", "The Köln Concert [2012 Remastered]"))
        self.assertFalse(get("Facing You")["found"], "꼬리를 뗀 제목이 같은 음반이 둘이면 고르지 않는다")
        out = get("Standards, Vol. 1")
        self.assertEqual((out["match"], out["title"]), ("exact", "Standards, Vol. 1 - EP"), "« - EP»만 다르면 정확히 같은 것")
        self.assertEqual(get("The Köln Concert (Live)")["match"], "tail", "소스 쪽 괄호 꼬리도 뗀다")

    def test_no_artist_us_fallback(self):
        """KR 이름 검색 0명 → US 음반 검색. 아티스트 이름이 소스 이름과 같을 때만 쓴다."""
        song = {"artist": "Daniele Di Bonaventura", "album": "Reminiscenze", "title": "Trilly", "source": "Apple Music"}
        self.us = [self.coll(77, "Reminiscenze", artist="Daniele di Bonaventura") | {"primaryGenreName": "Jazz",
                   "collectionViewUrl": "https://music.apple.com/us/album/reminiscenze/7700?uo=4"},
                   self.coll(78, "Reminiscenze", artist="Somebody Else")]
        out = story.apple_album(song)
        self.assertEqual((out["found"], out["by"], out["store"], out["match"], out["artist"]),
                         (True, "us", "US", "exact", "Daniele di Bonaventura"))
        calls = self.apple_calls()
        self.assertEqual([(c.path, urllib.parse.parse_qs(c.query)["country"][0]) for c in calls],
                         [("/search", "KR"), ("/search", "US")], "요청은 이름 검색 1 + US 음반 검색 1")
        self.assertEqual(urllib.parse.parse_qs(calls[1].query)["term"], ["Daniele Di Bonaventura Reminiscenze"])

    def test_us_fallback_refuses_without_name_match(self):
        """US 는 영문 표기로 준다(«Kim Kwang Seok»). 소스 이름(«권진아»)과 견줄 근거가 없으면 제목이 같아도 쓰지 않는다."""
        self.us = [self.coll(5, "운이 좋았지", artist="Kwon Jin Ah"), self.coll(6, "운이 좋았지 - Single", artist="Kwon Jin Ah")]
        out = story.apple_album({"artist": "권진아", "album": "운이 좋았지", "title": "운이 좋았지"})
        self.assertFalse(out["found"])
        self.assertEqual(out["v"], story.APPLE_V)

    def test_old_misses_are_asked_again(self):
        """판이 없는 «없음» 저장본(0.5.12 이전)은 새 규칙으로 다시 본다. 찾아 둔 것은 그대로."""
        self.kim()
        story._put("origname", story._norm("김광석"), {"found": False, "name": None, "id": None})
        story._put("applealbum", f"{story._norm('김광석')}|{story._norm('다시 부르기 1')}", {"found": False})
        self.assertTrue(story.apple_album(self.SONG)["found"])
        kept = {"found": True, "title": "옛 답", "date": "2000-01-01"}
        story._put("applealbum", f"{story._norm('김광석')}|{story._norm('화음')}", kept)
        n = len(self.src.calls)
        self.assertEqual(story.apple_album({"artist": "김광석", "album": "화음", "title": "x"}), kept)
        self.assertEqual(len(self.src.calls), n)
        # fill(곡 이야기 첫 화면)도 옛 «없음»을 «아직 모름»(more)으로 본다
        song = {"artist": "권진아", "album": "운이 좋았지", "title": "운이 좋았지", "source": "Apple Music"}
        key = story.song_key(song)
        story._put("song", key, song)
        story._put("mb", key, {"found": False, "av": story.MBARTIST_V})
        story._put("applealbum", f"{story._norm('권진아')}|{story._norm('운이 좋았지')}", {"found": False})
        self.assertTrue(story.fill(key, fetch=False)["more"])

    def test_failure_is_not_saved(self):
        self.kim()
        self.src.http = lambda url: OSError("잠깐 끊김") if "/lookup" in url else self.http(url)
        self.assertFalse(story.apple_album(self.SONG)["found"])
        self.assertIsNone(story._get("applealbum", f"{story._norm('김광석')}|{story._norm('다시 부르기 1')}"))
        self.assertFalse(story._get("origname", story._norm("김광석"))["found"])

    def test_holding_asks_nothing(self):
        self.kim()
        with story.holding(), self.assertRaises(story.Held):
            story.apple_album(self.SONG)
        self.assertEqual(self.src.calls, [])

    def test_gap_between_requests(self):
        self.kim()
        times = []
        http = self.http
        self.src.http = lambda url: times.append(time.monotonic()) or http(url)
        with mock.patch.object(story, "APPLE_GAP", 0.15):
            story.apple_album(self.SONG)
        self.assertEqual(len(times), 4)
        self.assertGreaterEqual(min(b - a for a, b in zip(times, times[1:])), 0.14, "요청 사이 간격(_apple_lock)")


_REAL = {name: getattr(story, name) for name in ("_mb_get", "_wd", "_wiki_get", "_http_json", "_dg_get")}


class QuietStart(StoryBase):
    """곡이 막 시작한 동안(holding, 2026-12-15)은 밖에 묻지 않고 받아 둔 것만 낸다. 묻지 못한 자리는 저장하지 않는다.
    여기서는 원천 함수를 진짜로 되돌린다: 막는 자리(_guard·_http_json·_wiki_get)가 진짜 함수 안에 있기 때문이다.
    holding 이 새면 block_network 에 걸려 tearDown 이 알린다."""
    SONG = {"title": "Song", "artist": "Artist", "album": "Album", "length": 200, "source": "Apple Music"}

    def setUp(self):
        super().setUp()
        for name, fn in _REAL.items():
            p = mock.patch.object(story, name, fn)
            p.start()
            self.addCleanup(p.stop)

    def test_gather_waits_without_asking(self):
        with story.holding():
            d = story.gather(self.SONG)
        self.assertTrue(story.waited())
        self.assertEqual((d["mb"]["wait"], d["lyrics"]["wait"]), (True, True))
        self.assertEqual(d["mb"]["why"], story.WAIT_WHY)
        self.assertIsNone(d["fill"], "곡 정보를 아직 모르니 채운 줄도 만들지 않습니다")
        self.assertEqual(d["song"]["title"], "Song", "곡 기본 정보는 바로 냅니다")
        self.assertIsNone(story._get("mb", d["key"]), "묻지 못한 자리는 저장하지 않습니다")
        self.assertIsNone(story._get("lyrics", d["key"]))

    def test_cached_is_served_at_once(self):
        key = story.song_key(self.SONG)
        story._put("mb", key, {"found": False, "why": "MusicBrainz에서 찾지 못했습니다"})
        story._put("lyrics", key, {"found": True, "instrumental": False, "plain": "라라라"})
        with story.holding():
            d = story.gather(self.SONG)
        self.assertFalse(story.waited())
        self.assertEqual(d["lyrics"]["plain"], "라라라")
        self.assertNotIn("wait", d["mb"])

    def test_tabs_hold_back(self):
        key = story.song_key(self.SONG)
        story._put("song", key, self.SONG)
        story._put("mb", key, {"found": False})
        self.cfg.use_apple_music = True          # 채운 곡 정보는 Apple 공개 검색에 묻는다
        for name, fn in (("artist", lambda: story.artist(key)), ("fill", lambda: story.fill(key))):
            with self.subTest(name), story.holding(), self.assertRaises(story.Held):
                fn()
        self.assertEqual(story.fill(key, fetch=False)["more"], True, "받아 둔 것만으로 채운 줄은 그대로 만듭니다")
        story._put("mb", key, {"found": True, "album": {"rg": "rg-1", "title": "Album"}})
        with story.holding(), self.assertRaises(story.Held):
            story.album(key)
        self.assertIsNone(story._get("album", "rg:rg-1"), "묻지 못한 음반 글은 저장하지 않습니다")

    def test_album_waits_until_musicbrainz_was_asked(self):
        key = story.song_key(self.SONG)
        story._put("song", key, self.SONG)
        with story.holding(), self.assertRaises(story.Held):
            story.album(key)                     # «MusicBrainz 에서 찾지 못함»이라 하지 않는다
        story._put("mb", key, {"found": False})
        with story.holding():
            self.assertIn("찾지 못해", story.album(key)["why"], "물어본 뒤에 없으면 그대로 알린다")

    def test_outside_holding_nothing_changes(self):
        self.assertFalse(getattr(story._hold, "on", False))
        story._check_hold()                       # 막지 않는다


if __name__ == "__main__":
    unittest.main()
