"""0.6.0 사람 묶음·참여 정보(app/people.py). 임시 데이터베이스와 작은 WAV 음원 폴더만 쓴다. 밖에 묻지 않는다."""
import json
import sqlite3
import time
import unittest

import _util
from app import db, people, scanner, story


def put_story(kind, key, value):
    story._put(kind, key, value)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = _util.tmpdir(self)
        self.lib = self.tmp / "lib"
        (self.tmp / "data").mkdir()
        _util.fresh_db(self.tmp / "data" / "library.db")
        story.init()
        self.addCleanup(setattr, story, "on_put", story.on_put)
        story.on_put = None
        people.bump()

    def wav(self, artist, album, name, fill=0):
        return _util.make_wav(self.lib / "Jazz" / artist / album / name, 0.2, fill=fill)

    def scan(self, full=False):
        st = scanner.scan(str(self.lib), full)
        self.assertIsNone(st["error"], st["error"])
        people.bump()

    def album_id(self, title):
        return db.row("SELECT id FROM albums WHERE title = ?", (title,))["id"]

    def pid(self, name):
        r = db.row("SELECT id FROM people WHERE name = ?", (name,))
        return r and r["id"]

    def add_person(self, name, album_title, role="artist"):
        """태그 크레딧을 손으로 하나 넣는다(WAV 에 태그를 쓰지 않고 — 훑기가 만든 곡에 붙인다)."""
        con = db.conn()
        con.execute("INSERT OR IGNORE INTO people(name) VALUES (?)", (name,))
        p = self.pid(name)
        for t in db.rows("SELECT id FROM tracks WHERE album_id = ?", (self.album_id(album_title),)):
            con.execute("INSERT OR IGNORE INTO credits(track_id, person_id, role) VALUES (?, ?, ?)", (t["id"], p, role))
        con.commit()
        people.bump()
        return p

    def ext(self, album_title, name, role, detail="", source="discogs", track_path="", origin="o1"):
        a = db.row("SELECT key FROM albums WHERE title = ?", (album_title,))
        con = db.conn()
        con.execute("INSERT INTO credits_ext(album_key, track_key, person_key, name, role, detail, source, origin, at) "
                    "VALUES (?,?,?,?,?,?,?,?,?)", (a["key"], track_path, people.pkey(name), name, role, detail, source, origin, time.time()))
        con.commit()
        people.bump()


# ------------------------------------------------------------ A. 표·다시 훑기·조회

class Tables(Base):
    def test_old_db_gets_new_tables(self):
        path = self.tmp / "old.db"
        con = sqlite3.connect(path)
        con.executescript("CREATE TABLE people (id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL);"
                          "INSERT INTO people(name) VALUES ('Keith Jarrett');")
        con.commit()
        con.close()
        _util.fresh_db(path)
        names = {r["name"] for r in db.rows("SELECT name FROM sqlite_master WHERE type = 'table'")}
        self.assertTrue({"people_ext", "people_alias", "credits_ext"} <= names)
        self.assertEqual(db.row("SELECT name FROM people")["name"], "Keith Jarrett", "옛 자료는 그대로")

    def test_rescan_keeps_ext_alias_and_filters_orphans(self):
        a = self.wav("Keith Jarrett", "The Koln Concert", "01 Part I.wav")
        self.wav("Keith Jarrett", "Standards", "01 Stella.wav", fill=2)
        self.scan()
        old_pid = self.pid("Keith Jarrett")
        self.ext("The Koln Concert", "Manfred Eicher", "producer")
        self.ext("Standards", "Gary Peacock", "performer", "더블베이스")
        con = db.conn()
        con.execute("INSERT INTO people_ext(person_key, mbid) VALUES (?, ?)", (people.pkey("Keith Jarrett"), "mb-kj"))
        con.execute("INSERT INTO people_alias(alias_key, person_key, alias, source, manual) VALUES (?, ?, ?, 'manual', 1)",
                    (people.pkey("키스 재럿"), people.pkey("Keith Jarrett"), "키스 재럿"))
        con.commit()
        self.scan(full=True)                                   # 전체 다시 읽기
        self.assertEqual(db.row("SELECT COUNT(*) n FROM credits_ext")["n"], 2)
        self.assertEqual(db.row("SELECT mbid FROM people_ext")["mbid"], "mb-kj")
        self.assertEqual(db.row("SELECT COUNT(*) n FROM people_alias WHERE manual = 1")["n"], 1)
        # 음반이 보관함에서 빠지면 줄은 남지만(고아) 조회에서 걸러진다
        import shutil
        shutil.rmtree(self.lib / "Jazz" / "Keith Jarrett" / "Standards")
        self.scan()
        self.assertEqual(db.row("SELECT COUNT(*) n FROM credits_ext")["n"], 2)
        r = people.root_of_pid(self.pid("Keith Jarrett"))
        self.assertIsNotNone(r)
        self.assertEqual(people.find_name("Gary Peacock"), None, "고아 줄만 있는 사람은 보관함에 없다")
        self.assertTrue(a.exists())
        self.assertIsNotNone(old_pid)

    def test_credits_of_combines_tag_and_ext_over_a_group(self):
        self.wav("Keith Jarrett", "The Koln Concert", "01 Part I.wav")
        self.wav("Keith Jarrett", "Standards", "01 Stella.wav", fill=2)
        self.scan()
        self.add_person("키스 재럿", "Standards", "artist")          # 같은 사람의 한글 표기(태그)
        self.ext("The Koln Concert", "Keith Jarrett", "performer", "피아노", source="mb",
                 track_path=db.row("SELECT path FROM tracks WHERE title = '01 Part I' OR path LIKE '%Part I%'")["path"])
        people.merge(people.pkey("키스 재럿"), people.pkey("Keith Jarrett"), "키스 재럿")
        idx = people.index()
        r = people.root_of_pid(self.pid("키스 재럿"), idx)
        self.assertEqual(r, people.root_of_pid(self.pid("Keith Jarrett"), idx))
        rows = people.credits_of(r, idx)
        self.assertEqual({(x["role"], x["source"]) for x in rows}, {("albumartist", "tag"), ("artist", "tag"), ("performer", "mb")})
        self.assertTrue(all(x["album_id"] for x in rows))
        pid, name = idx.rep(r)
        self.assertEqual((pid, name), (self.pid("Keith Jarrett"), "Keith Jarrett"), "손으로 묶은 대상이 대표")
        self.assertEqual(idx.other_names(r), ["키스 재럿"])

    def test_representative_is_most_used_tag_spelling(self):
        self.wav("Daniele di Bonaventura", "Garofani", "01 a.wav")
        self.wav("Daniele di Bonaventura", "Garofani", "02 b.wav", fill=3)
        self.wav("Giovanni Guidi", "Reminiscenze", "01 c.wav", fill=4)
        self.scan()
        self.add_person("Daniele Di Bonaventura", "Reminiscenze", "artist")     # macOS 폴더 이름은 대소문자를 가리지 않아 태그로
        idx = people.index()
        a, b = self.pid("Daniele di Bonaventura"), self.pid("Daniele Di Bonaventura")
        self.assertNotEqual(a, b)
        self.assertEqual(people.root_of_pid(a, idx), people.root_of_pid(b, idx), "규칙 4: 대소문자만 다른 표기는 한 사람")
        self.assertEqual(idx.rep(people.root_of_pid(b, idx)), (a, "Daniele di Bonaventura"), "곡이 더 많은 표기가 대표")
        self.assertEqual(idx.other_names(people.root_of_pid(a, idx)), [], "대소문자만 다른 표기는 «다른 표기»로 보이지 않는다")


class NameKey(unittest.TestCase):
    def test_pkey(self):
        k = people.pkey
        self.assertEqual(k("Daniele di Bonaventura"), k("Daniele Di Bonaventura"))
        self.assertEqual(k("Antonín Dvořák"), k("Antonin Dvorak"))
        self.assertEqual(k("John Smith (2)"), k("John Smith"))
        self.assertEqual(k("Jarrett*"), k("Jarrett"))
        self.assertTrue(k("Святослав Рихтер"), "키릴 문자 이름도 빈 열쇠가 아니다")
        self.assertNotEqual(k("Bill Evans"), k("Evans, Bill"), "성·이름 순서를 뒤집은 것은 같은 열쇠가 아니다")




# ------------------------------------------------------------ B. 곡 이야기 저장본 → credits_ext

def lib_song(title, album, artist, album_id=None):
    return {"title": title, "artist": artist, "album": album, "album_artist": artist, "year": "", "genre": "", "composer": "",
            "performer": "", "length": 100, "source": "1975", "album_id": album_id}


class Fill(Base):
    def setUp(self):
        super().setUp()
        self.wav("Daniele di Bonaventura", "Reminiscenze", "01 Trilly.wav")
        self.wav("Daniele di Bonaventura", "Reminiscenze", "02 Kalimba.wav", fill=5)
        self.wav("Keith Jarrett", "Standards", "01 Stella.wav", fill=2)
        self.scan()
        self.aid = self.album_id("Reminiscenze")

    def song(self, title="01 Trilly", album="Reminiscenze", artist="Daniele di Bonaventura", album_id=True):
        s = lib_song(title, album, artist, self.aid if album_id else None)
        key = story.song_key(s)
        put_story("song", key, s)
        return key

    def rows(self, **where):
        q = " AND ".join(f"{k} = ?" for k in where) or "1"
        return [dict(r) for r in db.rows(f"SELECT name, role, detail, source, track_key, ext_id FROM credits_ext WHERE {q} "
                                         "ORDER BY name, role, detail", list(where.values()))]

    def test_old_discogs_entry_maps_korean_labels_to_album_level(self):
        key = self.song()
        put_story("discogs", key, {"found": True, "artists": ["Daniele di Bonaventura", "Giovanni Guidi"],
                                   "track_credits": {"played": [["반도네온", ["Daniele di Bonaventura"]], ["피아노", ["Giovanni Guidi"]],
                                                                ["작사·작곡", ["Giovanni Guidi"]], ["Tabla", ["Zakir Hussain"]],
                                                                ["Concept By", ["Somebody"]]],
                                                     "made": [["프로듀서", ["Manfred Eicher"]], ["마스터링", ["Christoph Stickel"]]]}})
        n = people.fill_from_story(key)
        got = {(r["name"], r["role"], r["detail"], r["track_key"]) for r in self.rows(source="discogs")}
        self.assertEqual(got, {("Daniele di Bonaventura", "artist", "", ""), ("Giovanni Guidi", "artist", "", ""),
                               ("Daniele di Bonaventura", "performer", "반도네온", ""), ("Giovanni Guidi", "performer", "피아노", ""),
                               ("Giovanni Guidi", "composer", "작사·작곡", ""), ("Zakir Hussain", "performer", "Tabla", ""),
                               ("Somebody", "other", "Concept By", ""), ("Manfred Eicher", "producer", "", ""),
                               ("Christoph Stickel", "engineer", "마스터링", "")})
        self.assertEqual(n, len(got))
        self.assertEqual(people.fill_from_story(key), n, "다시 채우면 그 곡의 줄을 바꾼다(늘지 않는다)")
        self.assertEqual(len(self.rows()), n)

    def test_new_discogs_entry_keeps_track_scope_and_ids(self):
        key = self.song()
        rel = {"id": 9, "title": "Reminiscenze", "artists": [{"name": "Daniele di Bonaventura", "id": 11}],
               "extraartists": [{"name": "Manfred Eicher", "id": 12, "role": "Producer"}],
               "tracklist": [{"title": "01 Trilly", "type_": "track",
                              "extraartists": [{"name": "Giovanni Guidi (2)", "anv": "G. Guidi", "id": 13, "role": "Piano, Written-By"}]}]}
        put_story("discogs", key, story._dg_summary(rel, story._get("song", key)))
        people.fill_from_story(key)
        path = db.row("SELECT path FROM tracks WHERE path LIKE '%Trilly%'")["path"]
        got = {(r["name"], r["role"], r["detail"], bool(r["track_key"]), r["ext_id"]) for r in self.rows(source="discogs")}
        self.assertEqual(got, {("Daniele di Bonaventura", "artist", "", False, "11"), ("Manfred Eicher", "producer", "", False, "12"),
                               ("Giovanni Guidi", "performer", "피아노", True, "13"), ("Giovanni Guidi", "composer", "작사·작곡", True, "13")})
        self.assertEqual({r["track_key"] for r in self.rows(name="Giovanni Guidi")}, {path})
        people.relink()
        self.assertEqual(db.row("SELECT discogs_id FROM people_ext WHERE person_key = ?", (people.pkey("Giovanni Guidi"),))["discogs_id"], "13")
        idx = people.index()
        self.assertEqual(people.find_name("G. Guidi", idx), people.find_name("Giovanni Guidi", idx),
                         "규칙 2: Discogs 번호가 같은 표기(ANV)는 한 사람")

    def test_mb_entry_is_track_level_and_other_album_keeps_only_work_roles(self):
        key = self.song()
        mb = {"found": True, "album_match": True, "artist_names": ["Daniele di Bonaventura"], "artist_ids": ["mb-ddb"],
              "composers": [{"name": "Giovanni Guidi", "id": "mb-gg"}],
              "track_credits": {"played": [["아티스트", ["Daniele di Bonaventura"]], ["작곡", ["Giovanni Guidi"]],
                                           ["더블베이스", ["Thomas Morgan"]]], "made": [["엔지니어", ["Stefano Amerio"]]]}}
        put_story("mb", key, mb)
        people.fill_from_story(key)
        path = db.row("SELECT path FROM tracks WHERE path LIKE '%Trilly%'")["path"]
        rows = self.rows(source="mb")
        self.assertEqual({r["track_key"] for r in rows}, {path})
        self.assertEqual({(r["name"], r["role"], r["ext_id"]) for r in rows},
                         {("Daniele di Bonaventura", "artist", "mb-ddb"), ("Giovanni Guidi", "composer", "mb-gg"),
                          ("Thomas Morgan", "performer", ""), ("Stefano Amerio", "engineer", "")})
        put_story("mb", key, mb | {"album_match": False})
        people.fill_from_story(key)
        self.assertEqual({r["role"] for r in self.rows(source="mb")}, {"composer"})

    def test_links_only_when_exact(self):
        # album_id 가 없는 곡(다른 프로그램이 튼 같은 음반): 음반 제목 + 아티스트가 정확히 같을 때만
        key = self.song(album_id=False)
        put_story("discogs", key, {"found": True, "artists": ["Daniele di Bonaventura"], "track_credits": {"played": [], "made": []}})
        self.assertEqual(people.fill_from_story(key), 1)
        for album, artist in (("Reminiscenze (Deluxe)", "Daniele di Bonaventura"), ("Reminiscenze", "Someone Else")):
            k2 = story.song_key(lib_song("01 Trilly", album, artist))
            put_story("song", k2, lib_song("01 Trilly", album, artist))
            put_story("discogs", k2, {"found": True, "artists": ["X Person"], "track_credits": {"played": [], "made": []}})
            self.assertEqual(people.fill_from_story(k2), 0, f"추측으로 잇지 않는다: {album} / {artist}")
        # 곡 제목이 음반 안에서 하나로 맞지 않으면 MusicBrainz(녹음 단위)는 넣지 않는다
        k3 = self.song(title="Unknown Title")
        put_story("mb", k3, {"found": True, "artist_names": [], "artist_ids": [],
                             "track_credits": {"played": [["피아노", ["Somebody"]]], "made": []}})
        self.assertEqual(people.fill_from_story(k3), 0)

    def test_on_put_hook_queues_new_entries(self):
        while not people._q.empty():
            people._q.get_nowait()
        story.on_put = people._on_put
        key = self.song()
        put_story("discogs", key, {"found": False})
        self.assertEqual(people._q.get_nowait(), key)
        put_story("lyrics", key, {"found": False})
        self.assertTrue(people._q.empty(), "가사 같은 다른 저장본은 알리지 않는다")

    def test_fill_all_and_stats(self):
        key = self.song()
        put_story("discogs", key, {"found": True, "artists": ["Giovanni Guidi"], "track_credits": {"played": [], "made": []}})
        r = people.fill_all()
        self.assertEqual((r["songs"], r["rows"]), (1, 1))
        st = people.stats()
        self.assertEqual((st["files"], st["albums"], st["people"]), (1, 1, 1))


class Harvest(Base):
    def setUp(self):
        super().setUp()
        self.wav("Keith Jarrett", "Standards", "01 Stella.wav", fill=2)
        self.wav("Keith Jarrett", "Standards", "02 God Bless.wav", fill=3)
        self.wav("Keith Jarrett", "Koln", "01 Part I.wav", fill=4)
        self.scan()

    class Cfg:
        discogs_token = "t"

    def run_harvest(self, stop_after=None):
        calls = []

        def fdg(key):
            calls.append(("dg", key))
            story._put("discogs", key, {"found": True, "artists": ["Manfred Eicher"], "track_credits": {"played": [], "made": []}})
            if stop_after and len(calls) >= stop_after:
                people.harvest_stop()

        def fmb(song):
            calls.append(("mb", song["title"]))
            story._put("mb", story.song_key(song), {"found": False, "why": "시험"})
            if stop_after and len(calls) >= stop_after:
                people.harvest_stop()
        with _util.block_network() as tried:
            people.harvest_start(self.Cfg(), fdg, fmb)
            t = time.time()
            while people.harvest_state(self.Cfg())["running"] and time.time() - t < 10:
                time.sleep(0.05)
        self.assertEqual(tried, [])
        return calls, people.harvest_state(self.Cfg())

    def test_harvest_fills_stops_and_resumes(self):
        calls, st = self.run_harvest(stop_after=2)
        self.assertEqual(st["why"], "멈춤")
        self.assertLess(len(calls), 5)
        calls2, st2 = self.run_harvest()
        self.assertEqual(st2["why"], "끝남")
        self.assertFalse(set(calls) & set(calls2), "받은 것은 다시 묻지 않는다(이어 하기)")
        self.assertEqual(sorted(c[0] for c in calls + calls2), ["dg", "dg", "mb", "mb", "mb"], "Discogs 는 음반마다, MusicBrainz 는 곡마다")
        self.assertEqual(db.row("SELECT COUNT(DISTINCT album_key) n FROM credits_ext")["n"], 2)
        self.assertIn("밖으로 보내는 것", st2["outbound"])
        calls3, st3 = self.run_harvest()
        self.assertEqual((calls3, st3["total"]), ([], 0))

    def test_without_token_only_musicbrainz(self):
        class NoTok:
            discogs_token = ""
        st = people.harvest_state(NoTok())
        self.assertFalse(st["discogs"])
        self.assertIn("Discogs 토큰이 없어", st["outbound"])


# ------------------------------------------------------------ C. 같은 사람 묶기

class Merge(Base):
    def setUp(self):
        super().setUp()
        self.wav("András Schiff", "Goldberg", "01 Aria.wav")
        self.wav("Bill Evans", "Sunday", "01 Gloria.wav", fill=2)
        self.wav("Keith Jarrett", "Koln", "01 Part I.wav", fill=3)
        self.scan()
        self.add_person("안드라스 쉬프", "Koln", "soloist")
        self.add_person("Evans, Bill", "Sunday", "artist")
        self.add_person("Bill Evans Trio", "Sunday", "ensemble")

    def same(self, a, b):
        idx = people.index()
        return people.find_name(a, idx) == people.find_name(b, idx)

    def test_rule_mbid(self):
        put_story("mb", "k1", {"found": True, "artist_names": ["András Schiff"], "artist_ids": ["X"], "composers": []})
        put_story("mbartist", story._norm("안드라스 쉬프"), {"found": True, "ids": ["X"], "v": 2})
        people.relink()
        self.assertTrue(self.same("안드라스 쉬프", "András Schiff"))
        self.assertEqual(people.index().rep(people.find_name("안드라스 쉬프"))[1], "András Schiff")

    def test_rule_origname(self):
        put_story("origname", story._norm("안드라스 쉬프"), {"found": True, "name": "András Schiff", "id": 123, "v": 2})
        people.relink()
        self.assertTrue(self.same("안드라스 쉬프", "András Schiff"))
        r = people.find_name("András Schiff")
        self.assertEqual(people.ids_of(r)["apple_id"], "123")

    def test_no_merge_by_order_part_or_ambiguous_id(self):
        put_story("mb", "k1", {"found": True, "artist_names": ["Bill Evans"], "artist_ids": ["A"], "composers": []})
        put_story("mb", "k2", {"found": True, "artist_names": ["Bill Evans"], "artist_ids": ["B"], "composers": []})
        put_story("mb", "k3", {"found": True, "artist_names": ["Evans, Bill"], "artist_ids": ["A"], "composers": []})
        people.relink()
        self.assertFalse(self.same("Bill Evans", "Evans, Bill"), "번호가 둘인 이름은 번호로 묶지 않는다")
        self.assertFalse(self.same("Bill Evans", "Bill Evans Trio"), "부분 일치로 묶지 않는다")
        self.assertIsNone(db.row("SELECT mbid FROM people_ext WHERE person_key = ?", (people.pkey("Bill Evans"),)))

    def test_manual_merge_and_unmerge_survive_relink_and_rescan(self):
        people.merge(people.pkey("Evans, Bill"), people.pkey("Bill Evans"), "Evans, Bill")
        self.assertTrue(self.same("Evans, Bill", "Bill Evans"))
        self.scan(full=True)
        self.add_person("Evans, Bill", "Sunday", "artist")              # 태그를 고치지 않았다(다시 훑어도 그 이름)
        self.add_person("안드라스 쉬프", "Koln", "soloist")
        people.relink()
        self.assertTrue(self.same("Evans, Bill", "Bill Evans"), "손으로 묶은 것은 다시 훑기·자동 묶기가 덮지 않는다")
        # 자동으로 묶인 것을 풀면 자동 묶기가 다시 잇지 않는다
        put_story("origname", story._norm("안드라스 쉬프"), {"found": True, "name": "András Schiff", "id": 1, "v": 2})
        people.relink()
        self.assertTrue(self.same("안드라스 쉬프", "András Schiff"))
        people.unmerge(people.pkey("안드라스 쉬프"), "안드라스 쉬프")
        people.relink()
        self.assertFalse(self.same("안드라스 쉬프", "András Schiff"))
        self.scan(full=True)
        self.add_person("안드라스 쉬프", "Koln", "soloist")
        people.relink()
        self.assertFalse(self.same("안드라스 쉬프", "András Schiff"), "«묶지 않음»도 다시 훑어도 남는다")
        self.assertEqual(db.row("SELECT COUNT(*) n FROM people_alias WHERE manual = 1")["n"], 2)


class Fix061(Base):
    """0.6.1: 실제 보관함에서 자동 묶기 3건 중 2건이 틀렸다 — 여러 사람 이름을 Apple 에 물어 엉뚱한 한 사람이 원어 이름으로 저장됐다."""
    CHICK = "Chick Corea, Miroslav Vitous & Roy Haynes"
    BOBO = "Bobo Stenson, Anders Jormin, Jon Fält"

    def setUp(self):
        super().setUp()
        self.wav("Ryuichi Sakamoto", "Async", "01 andata.wav")
        self.wav("Bobo Stenson", "Contra la indecision", "01 a.wav", fill=2)
        self.wav("Chick Corea", "Trio Music", "01 b.wav", fill=3)
        self.wav("Keith Jarrett", "Standards", "01 c.wav", fill=4)
        self.scan()
        self.add_person(self.BOBO, "Contra la indecision", "albumartist")
        self.add_person(self.CHICK, "Trio Music", "albumartist")
        self.add_person("Jack DeJohnette", "Standards", "performer")

    def same(self, a, b):
        idx = people.index()
        return people.find_name(a, idx) == people.find_name(b, idx)

    def seed_061(self):
        """예전 판(0.6.0)이 남긴 그대로: 자동 줄 셋(둘은 틀림)·Apple 번호·저장본, 그리고 사람이 손으로 적은 줄 둘."""
        put_story("mb", "s1", {"found": True, "artist_names": ["Ryuichi Sakamoto"], "artist_ids": ["SAKA"], "composers": []})
        put_story("mb", "s2", {"found": True, "artist_names": ["坂本龍一"], "artist_ids": ["SAKA"], "composers": []})
        put_story("mb", "s3", {"found": True, "artist_names": ["Jack DeJohnette"], "artist_ids": ["JDJ"], "composers": []})
        put_story("origname", story._norm(self.BOBO), {"found": True, "name": "French Montana", "id": 475816358, "v": 2})
        put_story("origname", story._norm(self.CHICK), {"found": True, "name": "Jack DeJohnette", "id": 125516, "v": 2})
        put_story("mbartist", story._norm(self.CHICK), {"found": True, "ids": ["JDJ"], "alt": "Jack DeJohnette", "v": 2})
        con = db.conn()
        for row in (("坂本龍一", "ryuichisakamoto", "", "mbid", 0),
                    ("frenchmontana", "bobostensonandersjorminjonfalt", "", "origname", 0),
                    ("jackdejohnette", "chickcoreamiroslavvitousroyhaynes", "Jack DeJohnette", "origname", 0),
                    ("키스재럿", "keithjarrett", "키스 재럿", "manual", 1),
                    ("billevans", "billevans", "Bill Evans", "manual", 1)):
            con.execute("INSERT INTO people_alias(alias_key, person_key, alias, source, manual) VALUES (?, ?, ?, ?, ?)", row)
        for k, mbid, apple in (("bobostensonandersjorminjonfalt", None, "475816358"), ("frenchmontana", None, "475816358"),
                               ("chickcoreamiroslavvitousroyhaynes", "JDJ", "125516"), ("jackdejohnette", "JDJ", "125516")):
            con.execute("INSERT INTO people_ext(person_key, mbid, apple_id) VALUES (?, ?, ?)", (k, mbid, apple))
        con.commit()
        people.bump()

    def test_real_rows_from_060_release_at_start(self):
        self.assertEqual(people.pkey(self.BOBO), "bobostensonandersjorminjonfalt")
        self.assertEqual(people.pkey(self.CHICK), "chickcoreamiroslavvitousroyhaynes")
        self.seed_061()
        self.assertTrue(self.same("Jack DeJohnette", self.CHICK), "시작 전: 0.6.0 이 잘못 묶어 둔 상태")
        with self.assertLogs("1975.people", "INFO") as cm:
            out = people.full_pass()
        self.assertEqual(out["released"], 2)
        self.assertTrue(any("(풀림 2)" in m for m in cm.output), cm.output)
        auto = [(r["alias_key"], r["person_key"], r["alias"]) for r in db.rows("SELECT alias_key, person_key, alias FROM people_alias WHERE manual = 0")]
        self.assertEqual(auto, [("坂本龍一", "ryuichisakamoto", "坂本龍一")], "사카모토만 남고, 빈 별칭 표기는 글자로 채운다")
        manual = {(r["alias_key"], r["person_key"], r["alias"]) for r in db.rows("SELECT alias_key, person_key, alias FROM people_alias WHERE manual = 1")}
        self.assertEqual(manual, {("키스재럿", "keithjarrett", "키스 재럿"), ("billevans", "billevans", "Bill Evans")},
                         "손으로 적은 줄은 그대로")
        ext = {r["person_key"]: dict(r) for r in db.rows("SELECT * FROM people_ext")}
        for k in ("bobostensonandersjorminjonfalt", "frenchmontana", "chickcoreamiroslavvitousroyhaynes", "jackdejohnette"):
            self.assertIsNone(ext[k]["apple_id"], f"{k}: 틀린 원어 이름에서 온 Apple 번호는 지운다")
        self.assertIsNone(ext["chickcoreamiroslavvitousroyhaynes"]["mbid"], "엉뚱한 원어 이름으로 찾은 MusicBrainz 번호도 지운다")
        self.assertEqual((ext["jackdejohnette"]["mbid"], ext["ryuichisakamoto"]["mbid"]), ("JDJ", "SAKA"))
        self.assertFalse(self.same("Jack DeJohnette", self.CHICK))
        self.assertFalse(self.same("French Montana", self.BOBO))
        self.assertTrue(self.same("坂本龍一", "Ryuichi Sakamoto"))
        idx = people.index()
        self.assertEqual(idx.other_names(people.find_name(self.CHICK, idx)), [])
        rows = {r["name"]: r for r in people.groups_listing("'albumartist','artist'")}
        self.assertEqual(rows[self.CHICK]["names"], [], "아티스트 목록에 «Jack DeJohnette»가 다른 표기로 붙지 않는다")
        self.assertEqual(people.full_pass(log_it=False)["released"], 0, "한 번 풀리면 다음 시작에는 그대로")

    def test_cross_script_single_name_merges_latin_pair_does_not(self):
        self.add_person("坂本龍一", "Async", "composer")
        self.add_person("Jon Fält", "Contra la indecision", "performer")
        put_story("origname", story._norm("坂本龍一"), {"found": True, "name": "Ryuichi Sakamoto", "id": 7, "v": 2})
        put_story("origname", story._norm("Jon Fält"), {"found": True, "name": "French Montana", "id": 475816358, "v": 2})
        # 라틴↔라틴 «원어 이름»으로 찾은 MusicBrainz 번호도 그 이름의 번호로 쓰지 않는다(쓰면 규칙 1로 묶인다)
        put_story("mbartist", story._norm("Jon Fält"), {"found": True, "ids": ["FM"], "alt": "French Montana", "v": 2})
        put_story("mb", "s9", {"found": True, "artist_names": ["French Montana"], "artist_ids": ["FM"], "composers": []})
        people.relink()
        self.assertTrue(self.same("坂本龍一", "Ryuichi Sakamoto"), "한자↔라틴 한 사람 이름은 묶는다")
        self.assertFalse(self.same("Jon Fält", "French Montana"), "라틴↔라틴은 원어 이름 규칙으로 묶지 않는다")
        self.assertEqual(people.ids_of(people.find_name("Ryuichi Sakamoto"))["apple_id"], "7")
        self.assertIsNone(people.ids_of(people.find_name("Jon Fält"))["apple_id"])
        self.assertIsNone(people.ids_of(people.find_name("Jon Fält"))["mbid"])

    def test_origname_rule(self):
        ok = people.origname_ok
        self.assertTrue(ok("안드라스 쉬프", "András Schiff"))
        self.assertTrue(ok("Вадим Репин", "Vadim Repin"))
        self.assertTrue(ok("坂本龍一", "Ryuichi Sakamoto"))
        self.assertFalse(ok("Jon Fält", "French Montana"), "라틴↔라틴")
        self.assertFalse(ok(self.BOBO, "French Montana"), "여러 사람 이름")
        self.assertFalse(ok("키스 재럿 & 게리 피콕", "Keith Jarrett"), "한글이어도 여러 사람 이름")
        self.assertFalse(ok("아이유", "IU & 오혁"), "짝이 여러 사람 이름")
        self.assertFalse(ok("IU", "아이유"), "원래 이름이 라틴")
        self.assertFalse(ok("아이유", "아이유 (IU)"), "같은 문자 체계")
        for n in (self.BOBO, self.CHICK, "A feat. B", "A with B", "A x B", "A / B", "A; B", "A + B"):
            self.assertTrue(story.multi_name(n), n)
        for n in ("Keith Jarrett Trio", "Malcolm X", "존·윌리엄스", "Nik Bärtsch's Ronin"):
            self.assertFalse(story.multi_name(n), n)

    def test_blank_alias_never_shows_as_a_name(self):
        con = db.conn()
        con.execute("INSERT INTO people_alias(alias_key, person_key, alias, source, manual) VALUES ('zzz', 'keithjarrett', '  ', 'manual', 1)")
        con.execute("INSERT INTO people_alias(alias_key, person_key, alias, source, manual) VALUES ('yyy', 'keithjarrett', '', 'manual', 1)")
        con.commit()
        people.bump()
        idx = people.index()
        r = people.find_name("Keith Jarrett", idx)
        self.assertEqual(idx.rep(r)[1], "Keith Jarrett")
        self.assertTrue(all(n.strip() for n in idx.names(r)), idx.names(r))
        self.assertEqual(idx.other_names(r), [])
        view = people.person_view(r, lambda a: {"id": a["id"]}, idx)
        self.assertTrue(all(m["name"].strip() for m in view["members"]), view["members"])


# ------------------------------------------------------------ 이름 나누기·역할·작품

class Split(Base):
    def test_split_names(self):
        self.wav("Keith Jarrett", "Koln", "01 a.wav")
        self.wav("Gary Peacock", "Tales", "01 b.wav", fill=2)
        self.wav("Simon & Garfunkel", "Bookends", "01 c.wav", fill=3)
        self.scan()
        sp = lambda t: [(p["text"], p["sep"], bool(p["pid"])) for p in people.split_names(t)]
        self.assertEqual(sp("Keith Jarrett, Gary Peacock & Jack DeJohnette"),
                         [("Keith Jarrett", ", ", True), ("Gary Peacock", " & ", True), ("Jack DeJohnette", "", False)])
        self.assertEqual(sp("Simon & Garfunkel"), [("Simon & Garfunkel", "", True)], "줄 전체가 아는 이름이면 나누지 않는다")
        self.add_person("Keith Jarrett, Gary Peacock", "Koln", "artist")      # 태그에 두 사람이 한 이름으로
        self.assertEqual(sp("Keith Jarrett, Gary Peacock"), [("Keith Jarrett", ", ", True), ("Gary Peacock", "", True)],
                         "나눈 사람이 모두 보관함에 있으면 사람마다")


class Roles(unittest.TestCase):
    def test_role_table(self):
        m = people.map_role
        self.assertEqual(m("Written-By"), ("composer", "작사·작곡"))
        self.assertEqual(m("Executive Producer", "made"), ("producer", "총괄 프로듀서"))
        self.assertEqual(m("Mixed By", "made"), ("engineer", "믹스"))
        self.assertEqual(m("Performer [Electric Piano]"), ("performer", "Electric Piano"))
        self.assertEqual(m("Double Bass"), ("performer", "더블베이스"))
        self.assertEqual(m("더블베이스"), ("performer", "더블베이스"))
        self.assertEqual(m("Lyrics By"), ("lyricist", ""))
        self.assertEqual(m("Arranged By"), ("arranger", ""))
        self.assertEqual(m("Featuring"), ("featured", ""))
        self.assertEqual(m("Concept By"), ("other", "Concept By"), "모르는 역할은 other + 원문")
        for role, _ in [m(x) for x in ("Piano", "Producer", "Conductor", "Orchestra", "Photography By")]:
            self.assertIn(role, people.ROLES)


class Works(unittest.TestCase):
    """작품 묶기 표본(바흐 평균율·골드베르크, 베토벤 소나타, 협주곡, 가요 제목 등)."""
    CASES = [
        ("The Well-Tempered Clavier, Book 1: Prelude & Fugue No. 1 in C Major, BWV 846: I. Prelude",
         "The Well-Tempered Clavier, Book 1: Prelude & Fugue No. 1 in C Major, BWV 846"),
        ("The Well-Tempered Clavier, Book 1: Prelude & Fugue No. 1 in C Major, BWV 846: II. Fugue",
         "The Well-Tempered Clavier, Book 1: Prelude & Fugue No. 1 in C Major, BWV 846"),
        ("Das Wohltemperierte Klavier I: Präludium und Fuge Nr. 1 C-Dur, BWV 846: Präludium",
         "Das Wohltemperierte Klavier I: Präludium und Fuge Nr. 1 C-Dur, BWV 846"),
        ("Goldberg Variations, BWV 988: Aria", "Goldberg Variations, BWV 988"),
        ("Goldberg Variations, BWV 988: Variatio 1 a 1 Clav.", "Goldberg Variations, BWV 988"),
        ("Piano Sonata No. 14 in C-Sharp Minor, Op. 27 No. 2 \"Moonlight\": I. Adagio sostenuto",
         "Piano Sonata No. 14 in C-Sharp Minor, Op. 27 No. 2 \"Moonlight\""),
        ("Piano Sonata No. 8 in C Minor, Op. 13 'Pathétique' - I. Grave - Allegro di molto e con brio",
         "Piano Sonata No. 8 in C Minor, Op. 13 'Pathétique'"),
        ("Cello Suite No. 1 in G Major, BWV 1007: Prélude", "Cello Suite No. 1 in G Major, BWV 1007"),
        ("Symphony No. 5 in C Minor, Op. 67: 2. Andante con moto", "Symphony No. 5 in C Minor, Op. 67"),
        ("Concerto for Two Violins in D Minor, BWV 1043 - II. Largo ma non tanto", "Concerto for Two Violins in D Minor, BWV 1043"),
        ("Köln, January 24, 1975, Part I", None),
        ("밤편지", None),
        ("사랑: 그 쓸쓸함에 대하여", None),
        ("Mission: Impossible Theme", None),
        ("Stella by Starlight", None),
        ("Trilly", None),
    ]

    def test_samples(self):
        for title, work in self.CASES:
            got = people.work_of(title)
            self.assertEqual(got and got[0], work, title)
        a = people.work_of(self.CASES[0][0])[0]
        b = people.work_of(self.CASES[1][0])[0]
        self.assertEqual(people.work_key(a), people.work_key(b))


if __name__ == "__main__":
    unittest.main()


# ------------------------------------------------------------ D. 화면용 조회(사람·음반·목록·찾기)

def card(a):
    return {"id": a["id"], "title": a["title"], "artist": a["album_artist"], "year": a["year"]}


class Views(Base):
    def setUp(self):
        super().setUp()
        self.wav("Keith Jarrett", "Koln", "01 Part I.wav")
        self.wav("Keith Jarrett", "Standards", "01 Stella.wav", fill=2)
        self.wav("Gary Peacock", "Tales", "01 Vignette.wav", fill=3)
        self.wav("Glenn Gould", "Goldberg", "01 Goldberg Variations, BWV 988_ Aria.wav", fill=4)
        self.scan()
        con = db.conn()
        con.execute("UPDATE albums SET year = '1975', label = 'ECM Records', genres = 'Jazz; Piano' WHERE title = 'Koln'")
        con.execute("UPDATE albums SET year = '1983', label = 'ECM Records', genres = 'Jazz' WHERE title = 'Standards'")
        con.execute("UPDATE albums SET year = '1981', label = 'Columbia', genres = 'Classical' WHERE title = 'Goldberg'")
        for title, t in (("Goldberg", "Goldberg Variations, BWV 988: Aria"),):
            con.execute("UPDATE tracks SET title = ? WHERE album_id = ?", (t, self.album_id(title)))
        con.commit()
        self.add_person("Gary Peacock", "Standards", "artist")
        self.add_person("Johann Sebastian Bach", "Goldberg", "composer")
        self.add_person("Keith Jarrett", "Tales", "artist")
        self.ext("Koln", "Manfred Eicher", "producer")
        self.ext("Standards", "Manfred Eicher", "producer", origin="o2")
        self.ext("Standards", "Jan Erik Kongshaug", "engineer", "녹음")
        self.ext("Koln", "Keith Jarrett", "performer", "피아노", source="mb")

    def test_person_view_sections_roles_collaborators(self):
        idx = people.index()
        r = people.root_of_pid(self.pid("Keith Jarrett"), idx)
        v = people.person_view(r, card, idx)
        secs = {s["id"]: [a["title"] for a in s["albums"]] for s in v["sections"]}
        self.assertEqual(secs, {"leader": ["Koln", "Standards"], "appears": ["Tales"]})
        koln = v["sections"][0]["albums"][0]
        piano = next(c for c in koln["credits"] if c["role"] == "performer")
        self.assertEqual((piano["details"], piano["source"]), (["피아노"], "mb"), "태그가 아닌 줄에는 출처")
        self.assertEqual(koln["sources"], ["mb"])
        self.assertEqual({x["role"] for x in v["role_summary"]}, {"albumartist", "artist", "performer"})
        col = {c["name"]: c["albums"] for c in v["collaborators"]}
        self.assertEqual(col, {"Manfred Eicher": 2, "Gary Peacock": 2, "Jan Erik Kongshaug": 1})
        self.assertIsNone(next(c for c in v["collaborators"] if c["name"] == "Manfred Eicher")["id"], "바깥 참여만인 사람은 번호가 없다")
        self.assertIsNone(v["apple"])
        self.assertEqual(len(v["play_ids"]), 3)

    def test_ext_only_person_by_name_and_produce_section(self):
        out = people.by_name("manfred eicher", card)
        self.assertTrue(out["found"])
        self.assertIsNone(out["pid"])
        self.assertEqual(out["name"], "Manfred Eicher")
        self.assertEqual([a["title"] for s in out["person"]["sections"] if s["id"] == "produce" for a in s["albums"]], ["Koln", "Standards"])
        self.assertEqual(len(out["person"]["play_ids"]), 2, "태그가 없는 사람은 참여한 음반의 곡")
        self.assertIsNone(out["apple"])
        inlib = people.by_name("Keith Jarrett", card)
        self.assertEqual((inlib["found"], inlib["pid"]), (True, self.pid("Keith Jarrett")))
        self.assertNotIn("person", inlib)
        story._put("artist", story._norm("Nobody Here"), {"found": True, "text": "약력", "lang": "ko", "url": "u", "title": "t"})
        out = people.by_name("Nobody Here", card)
        self.assertEqual((out["found"], out["pid"], out["bio_key"], out["bio"]["text"]), (False, None, story._norm("Nobody Here"), "약력"))
        self.assertIn("apple", out)

    def test_bio_shows_short_korean_until_translated(self):
        """0.5.11: 영어판으로 바꾼 약력은 번역이 있어야 영어판의 것으로, 없으면 짧은 한국어 글로 보인다(story._shown 과 같은 답)."""
        page = {"found": True, "name": "", "lang": "en", "title": "Keith Jarrett", "text": "English", "url": "en-url", "urls": {},
                "short": {"title": "키스 재럿", "text": "짧은 글", "url": "ko-url"}}
        for v, want in ((page, ("짧은 글", False, "ko", "ko-url", "키스 재럿")),
                        (page | {"text_ko": "옮긴 글"}, ("옮긴 글", True, "en", "en-url", "Keith Jarrett"))):
            for name in ("Keith Jarrett", "Nobody Here"):
                story._put("artist", story._norm(name), v)
            for bio in (people.bio_of(people.root_of_pid(self.pid("Keith Jarrett"))), people.by_name("Nobody Here", card)["bio"]):
                self.assertEqual(tuple(bio[k] for k in ("text", "translated", "lang", "url", "title")), want)

    def test_composer_works(self):
        con = db.conn()
        gid = self.album_id("Goldberg")
        path = db.row("SELECT path FROM tracks WHERE album_id = ?", (gid,))["path"]
        for i, t in enumerate(("Goldberg Variations, BWV 988: Variatio 1 a 1 Clav.", "Italian Concerto, BWV 971: I. Allegro")):
            con.execute("INSERT INTO tracks(path, album_id, title, artist, disc, track_no, duration) VALUES (?, ?, ?, 'Glenn Gould', 1, ?, 60)",
                        (path + f".{i}", gid, t, i + 2))
            con.execute("INSERT INTO credits(track_id, person_id, role) VALUES (last_insert_rowid(), ?, 'composer')",
                        (self.pid("Johann Sebastian Bach"),))
        con.commit()
        people.bump()
        r = people.root_of_pid(self.pid("Johann Sebastian Bach"))
        w = people.person_view(r, card)["works"]
        self.assertEqual([(x["title"], x["tracks"], len(x["performances"])) for x in w],
                         [("Goldberg Variations, BWV 988", 2, 1), ("Italian Concerto, BWV 971", 1, 1)])
        perf = w[0]["performances"][0]
        self.assertEqual((perf["album"], perf["artist"], perf["parts"]), ("Goldberg", "Glenn Gould", ["Aria", "Variatio 1 a 1 Clav."]))
        self.assertGreater(perf["duration"], 60)

    def test_album_participants_and_filters(self):
        ps = people.album_participants(self.album_id("Standards"))
        got = {(p["name"], p["role"], p["source"]) for p in ps}
        self.assertIn(("Manfred Eicher", "producer", "discogs"), got)
        self.assertIn(("Gary Peacock", "artist", None), got)
        self.assertIn(("Jan Erik Kongshaug", "engineer", "discogs"), got)
        eng = next(p for p in ps if p["role"] == "engineer")
        self.assertEqual((eng["details"], eng["album_level"]), (["녹음"], True))
        rows = db.rows("SELECT * FROM albums")
        t = lambda **kw: sorted(a["title"] for a in people.album_filter(rows, **kw))
        self.assertEqual(t(label="ecm records"), ["Koln", "Standards"])
        self.assertEqual(t(genre_tag="piano"), ["Koln"])
        self.assertEqual(t(year="1981"), ["Goldberg"])
        self.assertEqual(t(decade="1980s"), ["Goldberg", "Standards"])
        self.assertEqual(t(label="ECM Records", decade="1970"), ["Koln"])

    def test_listing_and_search_show_a_group_once(self):
        self.add_person("키스 재럿", "Standards", "artist")
        people.merge(people.pkey("키스 재럿"), people.pkey("Keith Jarrett"), "키스 재럿")
        rows = people.groups_listing("'albumartist','artist'")
        kj = [r for r in rows if "Keith Jarrett" in [r["name"], *r["names"]] or "키스 재럿" in [r["name"], *r["names"]]]
        self.assertEqual(len(kj), 1)
        self.assertEqual((kj[0]["name"], kj[0]["names"], kj[0]["albums"]), ("Keith Jarrett", ["키스 재럿"], 3))
        hits = people.search_people(lambda n: "재럿" in n)
        self.assertEqual([(h["name"], h["id"]) for h in hits], [("Keith Jarrett", self.pid("Keith Jarrett"))])
        hits = people.search_people(lambda n: "eicher" in n.casefold())
        self.assertEqual([(h["name"], h["id"], h["roles_ko"]) for h in hits], [("Manfred Eicher", None, ["프로듀서"])])


class PeopleMain(unittest.TestCase):
    """main 의 길(사람 화면·이름으로 찾기·음반 참여자·음반 거르기·목록·찾기·이름 나누기·묶기·풀기·라이브러리 숫자).
    app.main 은 불러오면 뒤 스레드를 띄우므로 따로 띄운 파이썬(tests/_people_cases.py)에서 돌린다."""

    @classmethod
    def setUpClass(cls):
        import os
        import subprocess
        import tempfile
        tmp = tempfile.TemporaryDirectory(prefix="m75people-")
        cls.addClassCleanup(tmp.cleanup)
        env = {k: v for k, v in os.environ.items() if not k.startswith("M1975_")}
        env |= {"M1975_HOME": tmp.name, "M1975_SECRET_STORE": "file", "M1975_FFMPEG": "none", "M1975_ENGINE_FAKE": "1",
                "DESKENGINE_READONLY": "1", "M1975_AM_FAKE": "1", "M1975_COREAUDIO_READONLY": "1", "M1975_NO_ECM": "1", "M1975_NO_PREFILL": "1"}
        p = subprocess.run([_util.PY, str(_util.ROOT / "tests" / "_people_cases.py")], cwd=_util.ROOT, env=env,
                           capture_output=True, text=True, timeout=120)
        if p.returncode != 0 or not p.stdout.strip():
            raise RuntimeError(f"경우들을 돌리지 못했습니다:\n{p.stderr[-3000:]}")
        cls.r = json.loads(p.stdout.strip().splitlines()[-1])
        if "error" in cls.r:
            raise RuntimeError(cls.r["error"])

    def test_apple_music_format_saved(self):
        """0.5.0: 곡이 10초 넘게 흐른 뒤 Music 기록의 형식을 곡마다 한 번 적고, 곡 목록이 heard 로 보인다."""
        r = self.r
        self.assertIsNone(r["fmt_too_early"])
        self.assertEqual(r["fmt_saved"], {"rate": 96000, "bits": 24, "codec": "ALAC", "lossless": True, "settled": True, "src": "log"})
        self.assertEqual(r["fmt_kept_lossless"], 96000, "무손실로 적힌 곡을 손실 줄로 덮지 않는다")
        self.assertEqual(r["restarts"], 1, "되감기 하나에 곡 서랍 restart 한 번")
        self.assertIsNone(r["fmt_off"])
        self.assertEqual(r["heard"], [{"rate": 96000, "bits": 24, "codec": "ALAC", "lossless": True}, None, None])
        self.assertTrue(r["heard_copy"], "저장본 목록을 고치지 않는다")

    def test_next_song_ahead(self):
        """0.5.9: 곡 서랍이 미리 받는 다음 곡의 곡 정보(열쇠)가, 그 곡이 나올 때 /api/now 가 알리는 것과 똑같다 — 내 음반과 Apple Music 모두."""
        lib, am = self.r["ahead"]["lib"], self.r["ahead"]["am"]
        self.assertEqual((lib["tag"], lib["shuffled"], lib["last"], lib["memo_kept"]), (True, True, None, True))
        self.assertTrue(lib["same"])
        self.assertEqual(lib["keys"][0], lib["keys"][1])
        self.assertIsNone(am["none"], "다음 곡을 아직 모르면 받지 않는다")
        self.assertEqual((am["tag"], am["asked"]), ("am:75928:76002", 1), "앱에는 한 번만 묻는다")
        self.assertTrue(am["same"], "제목·아티스트·앨범뿐 아니라 길이·연도까지")
        self.assertEqual(am["keys"][0], am["keys"][1])
        self.assertEqual((am["song"]["length"], am["song"]["year"]), (245.733001708984, ""))
        self.assertEqual((am["gone"], am["asked_after"]), (None, 1), "그 사이 다음 곡이 바뀌었으면 앱에 묻지 않는다")
        self.assertIsNone(am["two"], "제목이 같은 다른 음반의 곡이 있으면 받지 않는다")
        self.assertTrue(am["same_twice"], "같은 곡이 두 번 들어 있는 것은 괜찮다")
        self.assertIsNone(am["not_found"])
        self.assertEqual((am["sounding"], lib["sounding"]), (True, False), "main._sounding(표지 미리 만들기의 쉬는 시간)")

    def test_person_api(self):
        r = self.r
        old = {"id", "name", "roles", "albums", "appears_on", "compositions", "has_photo", "plays"}
        new = {"names", "ids", "role_summary", "sections", "collaborators", "works", "play_ids", "members", "bio", "apple"}
        self.assertTrue(old | new <= set(r["person_keys"]), "예전 칸은 그대로, 새 칸을 덧붙인다")
        self.assertEqual(r["person_sections"], ["leader"])
        self.assertEqual(r["person_collab"], [["Manfred Eicher", 1]])
        self.assertEqual(r["bach_works"], ["Goldberg Variations, BWV 988"])

    def test_by_name(self):
        self.assertEqual(self.r["eicher"], {"found": True, "pid": None, "name": "Manfred Eicher", "apple": None, "has_photo": False,
                                            "sections": ["produce"]})
        self.assertEqual(self.r["nobody"], {"found": False, "pid": None, "bio_key": "nobody here", "apple": None})

    def test_album_and_filters(self):
        r = self.r
        self.assertEqual(r["album_participants"], [["Keith Jarrett", "albumartist", None], ["Manfred Eicher", "producer", "discogs"]])
        self.assertTrue(r["album_has_credits"], "예전 credits 칸은 그대로")
        self.assertEqual(r["album_artist_parts"], [["Keith Jarrett", True]])
        self.assertEqual((r["albums_all"], r["albums_label"], r["albums_decade"]), (3, ["Koln"], ["Koln"]))

    def test_lists_links_merge(self):
        r = self.r
        self.assertEqual(r["artists"], [["Glenn Gould", 1], ["Keith Jarrett", 2]])
        self.assertEqual(r["composers"], ["Johann Sebastian Bach"])
        self.assertEqual(r["search_people"], [["Manfred Eicher", False]])
        self.assertEqual(r["links"], {"Keith Jarrett & Glenn Gould": [["Keith Jarrett", " & ", True], ["Glenn Gould", "", True]]})
        self.assertEqual(r["merge"], "Keith Jarrett")
        self.assertEqual(r["artists_after_merge"], [["Keith Jarrett", ["Glenn Gould"]]])
        self.assertEqual((r["unmerge"], r["artists_after_unmerge"], r["merge_unknown"]), (True, 2, 400))
        self.assertEqual((r["stats"]["files"], r["stats"]["albums"]), (2, 1))
        self.assertEqual(r["harvest"], {"running": False, "discogs": False, "musicbrainz": True, "ready": True})
        self.assertEqual(r["foreign_merge"], 403, "75: 묶기는 이 서버의 화면(JSON)에서 온 요청만 받는다")
