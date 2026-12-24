"""ECM 공식 정보(0.5.17, app/ecm.py): 이름 견주기, 페이지 읽기, 찾기, 저장·다시 확인·번역, 뒤 스레드의 한 바퀴, 보관함 밖의 곡, main 의 길, 화면 글.

네트워크를 쓰지 않는다: ecm._http(밖으로 나가는 자리 하나)를 가짜 사이트로 바꾼다. 아래 HTML 은 ECM 페이지의 칸 이름만 흉내 낸
지어낸 글이다(진짜 소개 글·곡 목록을 옮기지 않았다). Claude 도 부르지 않는다(story._in_korean 을 바꾼다).
"""
import email.message
import json
import os
import re
import subprocess
import time
import types
import unittest
import urllib.error
import urllib.parse
from unittest import mock

import _util
from app import config, db, ecm, settings, songstore, story

HTTP, GAP_BG, SEARCH_GAP_BG = ecm._http, ecm.GAP_BG, ecm.SEARCH_GAP_BG       # 시험이 갈아 끼우기 전의 것
NODE = next((p for p in ("/opt/homebrew/bin/node", "/usr/local/bin/node") if os.path.exists(p)), None)

ONE = """<html><head><title>x</title></head><body>
<h1 class="album_tile small">River Lamp &#8211; Songs for Rain</h1>
<h2 class="album_artist big"><a href="/a">Nora Fjeld</a></h2>
<div class="meta"><span class="ecm-no">ECM 9001</span> <span class="ecm-release-date">Release date: 05.03.2018</span></div>
<div class="price"><span>CD 18,90 EUR</span></div>
<div class="product-tab-panel product-tab-panel--description"><div class="content-wrapper"><div class="lang_wrapper">
 <div class="l-switch"><a>EN</a> / <a>DE</a></div>
 <div class="l-content en active"><p>A small made-up record about rain.<br />It was played <em>slowly</em>.</p><p>Second part.</p></div>
 <div class="l-content de"><p>Eine erfundene Platte und der Regen.</p></div></div></div></div>
<div class="product-tab-panel product-tab-panel--press"><div class="content-wrapper"><p>Press words we do not keep.</p></div></div>
<div class="description_sidebar"><span class="title">Featured Artists</span>
 <ul class="featured-artists"><li><a class="artist">Nora Fjeld</a> <span class="role">Voice</span></li>
 <li><span class="artist">Pavel Nov&aacute;k</span><span class="role">Piano, Celesta</span></li></ul>
 <span class="title">Recorded</span><p>May 2017, Test Studio, Oslo</p>
 <span class="title">Original Release Date</span><p class="original_release_date">05.03.2018</p></div>
<ul class="tracks">
 <li><a><span class="track_no">1</span><span class="track_title">First Drop<br><span class="track_author">(Nora Fjeld, Pavel Nov&aacute;k)</span></span>
  <span class="track_duration"><span class="curr_time"></span>04:12</span></a></li>
 <li><span class="track_no">2</span><span class="track_title">Gutter</span><span class="track_duration">03:01</span></li></ul>
<div class="concerts"><p>Oslo 1.1.</p></div></body></html>"""

TWO = """<h1 class="album_tile">Max Muster: Three Suites for Piano and Harp</h1><h2 class="album_artist">Ida Holm, Tom&aacute;&#353; Velk&yacute;</h2>
<span class="ecm-no">ECM 9019/20</span><span class="ecm-release-date">Release date: 01.10.2004</span>
<div class="product-tab-panel--description"><div class="content-wrapper"><p>Two discs of the suites, with the harp and for the piano.</p></div></div>
<ul class="tracks"><li class="item_title">CD 1</li>
<li class="hierarchy_title">Suite No. 1 <span class="track_author">(Max Muster)</span></li>
<li class="hierarchy_track"><span class="track_no">1</span><span class="track_title">I. Prelude</span><span class="track_duration">02:00</span></li>
<li class="hierarchy_track"><span class="track_no">2</span><span class="track_title">II. Dance</span><span class="track_duration">1:02:03</span></li>
<li class="item_title">CD 2</li>
<li><span class="track_no">1</span><span class="track_title">Encore<br><span class="track_author">(Anon)</span></span><span class="track_duration">05:00</span></li></ul>"""


def simple(title, artist, no, date="01.02.1990", extra=""):
    return (f'<h1 class="album_tile">{title}</h1><h2 class="album_artist">{artist}</h2><span class="ecm-no">{no}</span>'
            f'<span class="ecm-release-date">Release date: {date}</span>'
            f'<div class="product-tab-panel--description"><div class="content-wrapper"><p>This is the text for {title}.</p></div></div>{extra}'
            '<ul class="tracks"><li><span class="track_no">1</span><span class="track_title">Only</span></li></ul>')


def sitemap(tag, urls):
    """사이트맵 한 장. 그림 주소(<image:loc>)는 음반 주소가 아니다."""
    return ('<?xml version="1.0" encoding="UTF-8"?><x>' + "".join(
        f"<{tag}>\n\t<loc>{u}</loc>\n\t<lastmod>2026-01-02T03:04:05+00:00</lastmod><image:image><image:loc>{ecm.SITE}/product/picture/</image:loc>"
        f"</image:image></{tag}>" for u in urls) + "</x>").encode()


class Site:
    """가짜 ecmrecords.com. 검색은 진짜처럼 낱말이 모두 제목·아티스트에 있는 것만 준다.
    slug 를 따로 주지 않은 음반은 주소가 «p1» 꼴이라 색인으로는 못 찾고 검색으로만 찾힌다."""

    def __init__(self):
        self.pages, self.asked, self.fail = {}, [], None
        self.fail_on = {}                       # 요청 종류(index·page·search) → 그 종류에만 낼 오류

    def add(self, pid, title, artist, html, date="2018-03-05", cats=None, slug=None):
        slug = slug or f"p{pid}"
        self.pages[slug] = {"id": pid, "title": title, "artist": artist, "html": html, "date": date,
                            "cats": cats if cats is not None else ["-".join(reversed(ecm._fold(artist).lower().split()))]}
        return self

    def http(self, url):
        self.asked.append(url)
        err = self.fail or self.fail_on.get(self.kind(url))
        if err:
            raise err
        u = urllib.parse.urlsplit(url)
        if u.path == "/sitemap_index.xml":
            return sitemap("sitemap", [f"{ecm.SITE}/page-sitemap.xml", f"{ecm.SITE}/product-sitemap.xml", f"{ecm.SITE}/product-sitemap2.xml",
                                       "https://evil.example/product-sitemap3.xml"])
        if u.path.endswith("sitemap.xml") or u.path.endswith("sitemap2.xml"):
            half = sorted(self.pages)[u.path.endswith("2.xml")::2]
            return sitemap("url", [f"{ecm.SITE}/shop/", "https://evil.example/product/bad-one/"] + [f"{ecm.SITE}/product/{x}/" for x in half])
        if u.path.startswith("/product/"):
            p = self.pages.get(u.path.strip("/").split("/")[-1])
            if not p or p["html"] is None:
                raise urllib.error.HTTPError(url, 404, "없음", email.message.Message(), None)
            return f'<body class="single single-product postid-{p["id"]} theme-x">{p["html"]}'.encode()
        words = urllib.parse.parse_qs(u.query)["search"][0].lower().split()
        hits = [(s, p) for s, p in self.pages.items()
                if all(ecm._fold(w) in ecm._fold(p["title"] + " " + p["artist"]).lower() for w in words)]
        return json.dumps([{"id": p["id"], "link": f"https://ecmrecords.com/product/{s}/", "date": p["date"] + "T00:00:00",
                            "title": {"rendered": p["title"]}, "class_list": ["product", "label-ecm"] + [f"cat_artists-{c}" for c in p["cats"]]}
                           for s, p in hits]).encode()

    @staticmethod
    def kind(url):
        return "index" if "sitemap" in url else "page" if url.startswith(ecm.SITE + "/product/") else "search"

    def kinds(self):
        return [self.kind(u) for u in self.asked]


def http_error(code, retry=None):
    h = email.message.Message()
    if retry:
        h["Retry-After"] = retry
    return urllib.error.HTTPError("https://ecmrecords.com/x", code, "막힘", h, None)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = _util.tmpdir(self)
        _util.fresh_db(self.tmp / "library.db")
        self.cfg = types.SimpleNamespace(use_ecm=True, use_ai=False, use_apple_music=False, use_discogs=True, contact="",
                                         data_dir=self.tmp, discogs_token="")
        self.addCleanup(setattr, story, "_CFG", story._CFG)
        story.init(self.cfg)
        self.site = Site()
        for name, v in (("_http", self.site.http), ("GAP", 0.0), ("_gap_bg", 0.0), ("_last", -1e9), ("_cool", 0.0), ("KO_GAP", 0.0),
                        ("SEARCH_GAP_BG", 0.0), ("_last_search", -1e9), ("_cool_search", 0.0), ("_idx", (0.0, [])), ("_left", {}),
                        ("_asked", {}), ("_quiet", lambda: 0.0), ("_scanning", lambda: False), ("_scan_done", lambda: None),
                        ("_on_new", lambda: None), ("catno_of", lambda a: a["catalog"] or ""),
                        ("_run", {"running": False, "current": "", "phase": "", "last_error": ""})):
            p = mock.patch.object(ecm, name, v)
            p.start()
            self.addCleanup(p.stop)
        ecm._kick.clear()

    def age(self, secs):
        db.conn().execute("UPDATE story_cache SET at = at - ? WHERE kind = 'ecm'", (secs,))
        db.conn().commit()

    def rows(self):
        return {r["key"]: json.loads(r["value"]) for r in db.rows("SELECT key, value FROM story_cache WHERE kind = 'ecm'")}

    def album(self, i, title, artist, catalog="", label="ECM Records", folder="ECM", year="2018", names=()):
        db.conn().execute("INSERT INTO albums(id, key, title, album_artist, year, label, catalog, genre_folder, added_at) VALUES (?,?,?,?,?,?,?,?,?)",
                          (i, f"ECM/{i}", title, artist, year, label, catalog, folder, float(i)))
        for n, who in enumerate(names):
            db.conn().execute("INSERT INTO tracks(id, path, album_id, title, artist) VALUES (?,?,?,?,?)", (i * 100 + n, f"/m/{i}-{n}", i, "x", who))
        db.conn().commit()


class Guard(unittest.TestCase):
    """시험이 진짜 ecmrecords.com 에 묻지 않게 하는 막음 장치 자체를 살핀다."""

    def test_http_is_blocked_by_env(self):
        self.assertEqual(os.environ.get("M1975_NO_ECM"), "1", "tests/_util.py 가 정한다")
        with _util.block_network() as tried, self.assertRaises(OSError):
            ecm._http(ecm.SITE + "/product/x/")
        self.assertEqual(tried, [], "urlopen 까지 가지 않는다")

    def test_child_processes_are_blocked_too(self):
        """시험은 M1975_ 로 시작하는 환경 변수를 지우고 서버를 띄운다. 그 자리마다 막음 값을 다시 넣었는지 센다."""
        for p in sorted((_util.ROOT / "tests").glob("*.py")):
            src = p.read_text(encoding="utf-8")
            drops = src.count('k.startswith("M1975_")' + "}")
            self.assertGreaterEqual(len(re.findall(r'"M1975_NO_ECM": "1"', src)), drops, p.name)


class Names(unittest.TestCase):
    def test_clean_title(self):
        for raw, who, want in [("202 Chick Corea - Return To Forever (1972) [SACD DSF]", "Chick Corea", "Return To Forever"),
                               ("Facing_You", "Keith Jarrett", "Facing You"), ("Tokyo '96 (1998)", "Keith Jarrett", "Tokyo '96"),
                               ("The Call [2013 Boxset ECM 2316-20]", "Charles Lloyd", "The Call"), ("Up And Coming {ECM}", "x", "Up And Coming"),
                               ("Rites CD2", "Jan Garbarek", "Rites"), ("Atmospheres, Disc 1", "x", "Atmospheres"),
                               ("701 Pat Metheny - Bright Size Life (1975) [24-96]", "Pat Metheny", "Bright Size Life"),
                               ("Arvo Pärt: Alina", "Arvo Pärt", "Alina"), ("80/81", "Pat Metheny", "80/81"),
                               ("Siwan - Nahnou Houm", "Jon Balke", "Siwan - Nahnou Houm"), ("[ECM]", "x", "[ECM]")]:
            self.assertEqual(ecm.clean_title(raw, who), want, raw)

    def test_same_title(self):
        for a, b in [("Descansado - Songs For Films", "Descansado – Songs for Film"), ("My Heart: Live", "My Heart – Live"),
                     ("Tokyo '96 (1998)", "Tokyo ‘96"), ("Standards, Vol. 1", "Standards Volume I"),
                     ("Piano Sonatas, Vo. 1 [Schiff]", "Ludwig van Beethoven: The Piano Sonatas, Volume I"),
                     ("Six Sonatas for Violin and Piano", "Johann Sebastian Bach: Six Sonatas for Violin and Piano"),
                     ("Saudacoes", "Saudações"), ("After The Fall (Live)", "After The Fall")]:
            self.assertGreaterEqual(ecm.title_fit(a, b), 2, (a, b))
        for a, b in [("The Sea", "The Sea II"), ("Trio Music", "Trio Music, Live in Europe"), ("Changes", "Changeless"),
                     ("Standards, Vol. 1", "Standards, Vol. 2"), ("Solo", "Solo Concerts"),
                     ("Piano Sonatas Vol. 3", "Ludwig van Beethoven: The Piano Sonatas, Volume VIII")]:
            self.assertLess(ecm.title_fit(a, b), 2, (a, b))

    def test_same_artist(self):
        for a, b in [(["Keith Jarrett Trio"], ["Keith Jarrett"]), (["Tomasz Stanko"], ["Tomasz Stańko Quartet"]), (["Norma Winstone"], ["winstone norma"]),
                     (["모름", "Glauco Venier"], ["Norma Winstone", "Glauco Venier"]), (["Ketil Bjørnstad & David Darling"], ["David Darling"]),
                     (["Oregon"], ["Oregon"])]:
            self.assertTrue(ecm.who_fits(a, b), (a, b))
        for a, b in [(["Keith Jarrett"], ["Chick Corea"]), (["Various Artists"], ["Various Artists"]), (["The Trio"], ["Another Trio"]), ([""], [""]),
                     (["Jarrett"], ["Keith Jarrett"])]:
            self.assertFalse(ecm.who_fits(a, b), (a, b))

    def test_keys_and_ecm(self):
        self.assertEqual(ecm.cache_key("x", "y", "ECM 2567"), "c:ECM2567")
        self.assertEqual(ecm.cache_key("x", "y", "ECM 1819 · ECM 1820"), ecm.cache_key("다른 제목", "z", "ECM 1819/20"))
        self.assertEqual(ecm.cache_key("Rites CD1", "Jan Garbarek", "513 074-2"), ecm.cache_key("Rites", "Jan Garbarek"))
        self.assertEqual(ecm.cache_key("", "y"), "")
        self.assertTrue(ecm.is_ecm("ECM New Series"))
        self.assertTrue(ecm.is_ecm("ECM Records GmbH, under exclusive license to Deutsche Grammophon"))
        self.assertTrue(ecm.is_ecm("", "NEW ECM"))
        self.assertTrue(ecm.is_ecm("", "", "ECM 1064"))
        for x in ("", None, "Blue Note", "Tecmo", "Ben Watt"):
            self.assertFalse(ecm.is_ecm(x), x)
        self.assertEqual(ecm.facts("The Call", "x", "2013 Boxset ECM 2316-20")["catno"], "", "묶음의 번호는 이 음반의 번호가 아니다")


class Page(unittest.TestCase):
    def test_one_disc(self):
        p = ecm.parse_page(ONE, "https://ecmrecords.com/product/p1/", 1)
        self.assertEqual({k: p[k] for k in ("title", "artist", "catno", "released", "original_release", "recorded", "lang", "id")},
                         {"title": "River Lamp – Songs for Rain", "artist": "Nora Fjeld", "catno": "ECM 9001", "released": "2018-03-05",
                          "original_release": "2018-03-05", "recorded": "May 2017, Test Studio, Oslo", "lang": "en", "id": 1})
        self.assertEqual(p["people"], [{"name": "Nora Fjeld", "role": "Voice"}, {"name": "Pavel Novák", "role": "Piano, Celesta"}])
        self.assertEqual(p["tracks"], [{"disc": 1, "no": 1, "title": "First Drop", "by": "Nora Fjeld, Pavel Novák", "length": "04:12"},
                                       {"disc": 1, "no": 2, "title": "Gutter", "by": "", "length": "03:01"}])
        self.assertEqual(p["text"], "A small made-up record about rain.\nIt was played slowly.\n\nSecond part.")
        raw = json.dumps(p, ensure_ascii=False)
        for w in ("Regen", "Press words", "EUR", "Oslo 1.1."):
            self.assertNotIn(w, raw, "독일어·언론 평·가격·공연은 저장하지 않는다")

    def test_two_discs(self):
        p = ecm.parse_page(TWO, "u", 2)
        self.assertEqual([(t["disc"], t["no"], t["title"], t["by"], t["length"], t.get("work")) for t in p["tracks"]],
                         [(1, 1, "I. Prelude", "Max Muster", "02:00", "Suite No. 1"), (1, 2, "II. Dance", "Max Muster", "1:02:03", "Suite No. 1"),
                          (2, 1, "Encore", "Anon", "05:00", None)])
        self.assertEqual((p["catno"], p["recorded"], p["people"]), ("ECM 9019/20", "", []))
        self.assertTrue(p["text"].startswith("Two discs"))

    def test_german_only_and_missing_about(self):
        de = simple("x", "y", "ECM 1").replace("This is the text for x.", "Das ist der Text und die Musik von heute.")
        self.assertNotIn("text", ecm.parse_page(de, "u", 1))
        self.assertNotIn("lang", ecm.parse_page('<h1 class="album_tile">x</h1><span class="ecm-no">ECM 1</span>', "u", 1))

    def test_not_a_record(self):
        self.assertIsNone(ecm.parse_page('<h1 class="album_tile">Poster</h1>', "u", 1))
        with self.assertRaises(ValueError):
            ecm.parse_page("<h1>Just a moment</h1>", "u", 1)

    def test_product_number_from_page(self):
        """색인에는 상품 번호가 없다. 페이지에서 읽는다. 없으면 저장하지 않는다."""
        one = simple("Quiet", "Nora Fjeld", "ECM 1")
        self.assertEqual(ecm.parse_page(f'<body class="a postid-77 b">{one}<p class="postid-78"></p>', "u")["id"], 77)
        self.assertEqual(ecm.parse_page(f'<link type="application/json" href="{ecm.SITE}/wp-json/wp/v2/product/79" />{one}', "u")["id"], 79)
        with self.assertRaises(ValueError):
            ecm.parse_page(one, "u")

    def test_only_product_pages(self):
        self.assertEqual(ecm._product_url("https://ecmrecords.com/product/x/?a=1"), "https://ecmrecords.com/product/x/")
        for u in ("http://ecmrecords.com/product/x/", "https://evil.example/product/x/", "https://ecmrecords.com/cart/", "javascript:1", None):
            self.assertEqual(ecm._product_url(u), "", u)


class Find(Base):
    def test_by_title_and_artist(self):
        self.site.add(1, "River Lamp &#8211; Songs for Rain", "Nora Fjeld", ONE)
        r = ecm.find("River Lamp - Songs For Rains (2018) [24-96]", "Nora Fjeld")
        self.assertEqual(r.get("catno"), "ECM 9001")
        self.assertEqual(self.site.kinds()[:3], ["index"] * 3)
        self.assertLessEqual(len(self.site.asked), 6)
        for u in self.site.asked:
            self.assertTrue(u.startswith("https://ecmrecords.com/"))

    def test_track_artist_is_enough(self):
        """앨범 아티스트가 달라도 곡 아티스트 한 사람이 연주자 목록에 있으면 맞다."""
        self.site.add(1, "River Lamp", "Nora Fjeld", ONE.replace(" &#8211; Songs for Rain", ""), cats=[])
        self.assertFalse(ecm.find("River Lamp", "Someone Else")["found"], "제목만 같으면 붙이지 않는다")
        self.assertTrue(ecm.find("River Lamp", "Someone Else", names=["Pavel Novak"])["found"])

    def test_number_picks_and_rejects(self):
        """제목이 같은 음반 둘: 번호가 겹치는 쪽을 고르고, 번호가 다르면 제목·아티스트가 맞아도 버린다."""
        self.site.add(1, "Blue Hour", "Nora Fjeld", simple("Blue Hour", "Nora Fjeld", "ECM 9100"), "1990-02-01")
        self.site.add(2, "Blue Hour", "Nora Fjeld", simple("Blue Hour", "Nora Fjeld", "ECM 9200", "01.02.2010"), "2010-02-01")
        self.assertEqual(ecm.find("Blue Hour", "Nora Fjeld", "ECM 9200")["id"], 2)
        self.assertFalse(ecm.find("Blue Hour", "Nora Fjeld", "ECM 9999")["found"])
        self.assertEqual(ecm.find("Blue Hour", "Nora Fjeld"), {"found": False, "why": ecm.WHY_MANY})
        self.assertEqual(ecm.find("Blue Hour", "Nora Fjeld", year="2010")["id"], 2, "연도가 하나를 가린다")

    def test_number_forgives_title(self):
        """번호가 겹치면 제목이 조금 달라도 그 음반이다. 여덟 장 전집에서는 «Vol. 5»를 먼저 본다."""
        for i, n in enumerate(("I", "II", "III", "IV", "V", "VI", "VII"), 1):
            t = f"Max Muster: The Piano Works, Volume {n}"
            self.site.add(i, t, "Ida Holm", simple(t, "Ida Holm", f"ECM 930{i}"))
        r = ecm.find("Muster: The Piano Works, Vol. 5 - Opp. 31 and 32", "Ida Holm", "ECM 9305")
        self.assertEqual(r.get("id"), 5)
        self.assertLessEqual(self.site.kinds().count("page"), 3)
        self.assertLessEqual(self.site.kinds().count("search"), 3)

    def test_page_without_number_uses_title(self):
        self.site.add(1, "Quiet", "Nora Fjeld", simple("Quiet", "Nora Fjeld", ""))
        self.assertTrue(ecm.find("Quiet", "Nora Fjeld", "ECM 9400")["found"])

    def test_nothing_and_budget(self):
        self.site.add(90, "Plain Cap", "Max Muster", None)
        self.assertEqual(ecm.find("Nowhere Land", "Nobody Here"), {"found": False, "why": ecm.WHY_NONE})
        self.assertLessEqual(self.site.kinds().count("search"), 3)
        for i in range(9):
            self.site.add(i + 1, "Same Name", f"Other{i} Person", simple("Same Name", f"Other{i} Person", f"ECM 95{i}0"))
        self.site.asked.clear()
        self.assertFalse(ecm.find("Same Name", "Nobody Here")["found"])
        self.assertLessEqual(self.site.kinds().count("page"), 3)

    def test_gone_page_is_skipped(self):
        self.site.add(1, "Quiet", "Nora Fjeld", None)
        self.assertFalse(ecm.find("Quiet", "Nora Fjeld")["found"])

    def test_only_title_and_artist_leave(self):
        self.site.add(1, "Quiet", "Nora Fjeld", simple("Quiet", "Nora Fjeld", "ECM 1"))
        ecm.find("Quiet [24-96] /home/x", "Nora Fjeld", "ECM 1", "1990")
        for u in self.site.asked:
            self.assertNotIn("1990", u)
            self.assertNotIn("ECM", u)
        self.assertNotRegex(ecm.UA, r"(?i)1975|streams|python|@")


class Index(Base):
    """사이트맵의 주소 목록으로 찾기. slug 는 «제목-아티스트들» 꼴로 지어냈다."""

    def add(self, pid, title, artist, slug, no=None, date="01.02.1990", html=None):
        self.site.add(pid, title, artist, html or simple(title, artist, f"ECM {9000 + pid}" if no is None else no, date), slug=slug)

    def slugs(self, *a):
        return [c["url"][len(ecm.SITE) + 9:-1] for c in ecm.pick(*a)]

    def test_fetch_and_keep(self):
        self.add(1, "Blue Hour", "Nora Fjeld", "blue-hour-nora-fjeld")
        self.add(2, "Quiet", "Ida Holm", "quiet-ida-holm")
        self.assertEqual(ecm._index(), (0.0, []))
        ecm.fetch_index()
        self.assertEqual(self.site.asked, [ecm.SITE + x for x in ("/sitemap_index.xml", "/product-sitemap.xml", "/product-sitemap2.xml")])
        at, got = ecm._index()
        self.assertAlmostEqual(at, time.time(), delta=5)
        self.assertEqual(sorted(got), [("blue-hour-nora-fjeld", ["blue", "hour", "nora", "fjeld"]), ("quiet-ida-holm", ["quiet", "ida", "holm"])],
                         "다른 사이트·상점 첫 화면·그림 주소는 넣지 않는다")
        self.assertEqual(self.rows(), {}, "음반 저장본과 섞이지 않는다")
        self.site.pages.clear()                               # 비었거나 꼴이 바뀐 목록으로 덮지 않는다
        with self.assertRaises(ValueError):
            ecm.fetch_index()
        self.assertEqual(len(ecm._index()[1]), 2)

    def test_found_without_search(self):
        self.add(1, "Blue Hour", "Nora Fjeld", "blue-hour-nora-fjeld")
        r = ecm.find("Blue Hour (1990) [24-96]", "Nora Fjeld")
        self.assertEqual((r["id"], r["catno"], r["url"]), (1, "ECM 9001", ecm.SITE + "/product/blue-hour-nora-fjeld/"))
        self.assertEqual(self.site.kinds(), ["index"] * 3 + ["page"])
        self.site.asked.clear()
        ecm.find("Blue Hour", "Nora Fjeld")
        self.assertEqual(self.site.kinds(), ["page"], "색인은 한 번만 받는다")

    def test_pick(self):
        for i, x in enumerate(("blue-hour-nora-fjeld-ida-holm", "blue-hour-ii-nora-fjeld-ida-holm", "blue-hour-max-muster", "sea-of-blue-hour-nora-fjeld",
                               "winters-songs-ida-holm-trio", "max-muster-the-piano-works-volume-v-ida-holm", "max-muster-the-piano-works-volume-vi-ida-holm",
                               "chants-dances-pavel-novak", "leau-pavel-novak", "80-81-pavel-novak", "blue-hour-t-shirt"), 1):
            self.add(i, "x", "y", x)
        ecm.fetch_index()
        self.assertEqual(self.slugs("Blue Hour", "Nora Fjeld"), ["blue-hour-nora-fjeld-ida-holm", "sea-of-blue-hour-nora-fjeld", "blue-hour-ii-nora-fjeld-ida-holm"])
        self.assertEqual(self.slugs("Blue Hour", "Nora Fjeld", ["Ida Holm"]),
                         ["blue-hour-nora-fjeld-ida-holm", "blue-hour-ii-nora-fjeld-ida-holm", "sea-of-blue-hour-nora-fjeld"], "곡 아티스트도 군더더기가 아니다")
        for title, who, want in (("The Winter's Song", "Ida Holm Quartet", "winters-songs-ida-holm-trio"), ("Chants and Dances", "Pavel Novák", "chants-dances-pavel-novak"),
                                 ("Piano Works, Vol. 5", "Ida Holm", "max-muster-the-piano-works-volume-v-ida-holm"), ("L’eau", "Novák, Pavel", "leau-pavel-novak"),
                                 ("Muster: The Piano Works Volume VI", "Ida Holm", "max-muster-the-piano-works-volume-vi-ida-holm"), ("80/81", "Pavel Novak", "80-81-pavel-novak")):
            self.assertEqual(self.slugs(title, who), [want], title)
        for title, who in (("Blue Hour", "Someone Else"), ("Blue Hour", "Various Artists"), ("Blue Hour", ""), ("Red Hour", "Nora Fjeld"), ("푸른 시간", "Nora Fjeld"), ("", "Nora Fjeld")):
            self.assertEqual(self.slugs(title, who), [], (title, who))

    def test_same_title_two_records(self):
        self.add(1, "Blue Hour", "Nora Fjeld", "blue-hour-nora-fjeld", date="01.02.1990")
        self.add(2, "Blue Hour", "Nora Fjeld", "blue-hour-nora-fjeld-2", date="01.02.2010")
        self.assertEqual(ecm.find("Blue Hour", "Nora Fjeld"), {"found": False, "why": ecm.WHY_MANY})
        self.assertEqual(ecm.find("Blue Hour", "Nora Fjeld", year="2010")["id"], 2)
        self.assertEqual(ecm.find("Blue Hour", "Nora Fjeld", "ECM 9002")["id"], 2)
        self.assertNotIn("search", self.site.kinds(), "색인으로 갈렸으면 검색하지 않는다")

    def test_same_title_other_artist(self):
        self.add(1, "Blue Hour", "Max Muster", "blue-hour-max-muster")
        self.add(2, "Blue Hour", "Nora Fjeld", "blue-hour-nora-fjeld-ida-holm")
        self.assertEqual(ecm.find("Blue Hour", "Nora Fjeld")["id"], 2)
        self.assertEqual(self.site.kinds().count("page"), 1)

    def test_page_still_decides(self):
        """slug 가 맞아도 페이지의 번호가 다르거나 제목이 다르거나 음반이 아니면 붙이지 않는다. 그다음에 검색한다."""
        self.add(1, "Blue Hour II", "Nora Fjeld", "blue-hour-ii-nora-fjeld")
        self.add(2, "Blue Hour", "Nora Fjeld", "blue-hour-poster-nora-fjeld", html='<h1 class="album_tile">Blue Hour</h1>')
        self.assertFalse(ecm.find("Blue Hour", "Nora Fjeld")["found"])
        self.assertIn("search", self.site.kinds())
        self.site.asked.clear()
        self.assertFalse(ecm.find("Blue Hour II", "Nora Fjeld", "ECM 9999")["found"])
        pages = [u for u in self.site.asked if self.site.kind(u) == "page"]
        self.assertEqual(len(pages), len(set(pages)), "색인으로 본 페이지를 검색 뒤에 또 받지 않는다")

    def test_page_budget_is_shared(self):
        for i in range(1, 6):
            self.add(i, f"Blue Hour {'I' * i} More", "Nora Fjeld", f"blue-hour-{'i' * i}-more-nora-fjeld")
        self.assertFalse(ecm.find("Blue Hour", "Nora Fjeld")["found"])
        self.assertEqual(self.site.kinds(), ["index"] * 3 + ["page"] * 3, "페이지를 다 썼으면 검색해도 확인하지 못한다")

    def test_steps_apart(self):
        self.add(1, "River Lamp", "Nora Fjeld", "p1")
        seen = set()
        self.assertEqual(ecm.find("River Lamp", "Nora Fjeld", by_search=False, seen=seen)["why"], ecm.WHY_NONE)
        self.assertNotIn("search", self.site.kinds())
        self.site.asked.clear()
        self.assertTrue(ecm.find("River Lamp", "Nora Fjeld", by_index=False, seen=seen)["found"])
        self.assertEqual(self.site.kinds(), ["search", "page"])


class Subtitle(Base):
    """부제(0.5.19): 한쪽 제목이 다른 쪽의 머리 부분(줄표·쌍점 앞)과 같으면 같은 음반이다. 잘못 붙이느니 못 찾는 쪽을 고른다. 제목은 지어냈다."""

    def add(self, pid, title, artist, slug=None, no=None, by=""):
        html = simple(title, artist, f"ECM {9000 + pid}" if no is None else no)
        if by:
            html = html.replace("Only</span>", f'Only<br><span class="track_author">({by})</span></span>')
        self.site.add(pid, title, artist, html, slug=slug)

    def got(self, *a, **k):
        return ecm.find(*a, **k).get("id")

    def test_usable_heads(self):
        self.assertEqual(ecm.split_title("River Lamp - Songs for Rain"), [("River Lamp", "Songs for Rain")])
        self.assertEqual(ecm.split_title("Lantern – Hill: North"), [("Lantern", "Hill: North"), ("Lantern – Hill", "North")])
        for t in ("River Lamp", "Half-Moon Bay", "Solo: Night in Oslo", "Live - Oslo", "Trio – Oslo", "Piano Works: Oslo", "The Concerts: Oslo", "Rio: Oslo", "Re: Oslo",
                  "Blue Hour - Volume II", "Blue Hour: Part 2", "Blue Hour – II", "Blue Hour - 3", ""):
            self.assertEqual(ecm.split_title(t), [], t)

    def test_their_subtitle(self):
        """사이트 제목에만 부제가 있다. 색인과 페이지 하나로 찾는다."""
        for i, sep in enumerate((" - ", " – ", ": "), 1):
            with self.subTest(sep):
                db.conn().execute("DELETE FROM story_cache")
                self.site.pages.clear()
                self.site.asked.clear()
                self.add(i, f"Lantern{sep}Music of Max Muster", "Pavel Novák Septet", "lantern-music-of-max-muster-pavel-novak-septet", by="Max Muster")
                self.assertEqual(self.got("Lantern", "Pavel Novak"), i)
                self.assertEqual(self.site.kinds(), ["index"] * 3 + ["page"])

    def test_our_subtitle(self):
        """우리 제목에만 부제가 있다. 낱말이 주소에 다 없어 머리 부분으로 한 번 더 고른다."""
        self.add(1, "My Quiet Lamp", "Nora Fjeld, Ida Holm", "my-quiet-lamp-nora-fjeld-ida-holm")
        self.add(2, "My Quiet Lamp", "Max Muster", "my-quiet-lamp-max-muster")
        self.assertEqual(self.got("My Quiet Lamp: Live at Nowhere (2001) [24-96]", "Nora Fjeld"), 1)
        self.assertEqual(self.site.kinds(), ["index"] * 3 + ["page"])
        self.assertIsNone(self.got("My Quiet Lamp: Live at Nowhere", "Pavel Novak"), "아티스트가 다르면 붙이지 않는다")

    def test_whole_title_first(self):
        self.add(1, "Lantern - Hill", "Nora Fjeld", "lantern-hill-nora-fjeld")
        self.add(2, "Lantern", "Nora Fjeld", "lantern-nora-fjeld-ida-holm-pavel-novak-max-muster")
        self.assertEqual(self.got("Lantern", "Nora Fjeld"), 2)
        self.assertEqual(self.got("Lantern: Hill", "Nora Fjeld"), 1)

    def test_whole_title_first_in_search(self):
        self.add(1, "Lantern - Hill", "Nora Fjeld")
        self.add(2, "Lantern", "Nora Fjeld")
        self.assertEqual(self.got("Lantern", "Nora Fjeld"), 2)
        self.assertEqual(self.got("Lantern: Live at Nowhere", "Nora Fjeld"), None, "머리가 같은 «Lantern - Hill»이 있어 그 머리는 하나의 것이 아니다")

    def test_two_heads_are_not_chosen(self):
        """머리 부분으로만 맞는 음반이 둘. 색인으로든, 걸음을 나눠 검색으로든 고르지 않는다."""
        self.add(1, "Lantern - Hill", "Nora Fjeld", "lantern-hill-nora-fjeld")
        self.add(2, "Lantern: Valley", "Nora Fjeld", "lantern-valley-nora-fjeld")
        self.assertEqual(ecm.find("Lantern", "Nora Fjeld"), {"found": False, "why": ecm.WHY_NONE})
        seen = set()
        self.assertFalse(ecm.find("Lantern", "Nora Fjeld", by_search=False, seen=seen)["found"])
        self.add(3, "Lantern – Sea", "Nora Fjeld")                    # 검색으로만 보이는 셋째가 «하나뿐»으로 보이면 안 된다
        self.assertFalse(ecm.find("Lantern", "Nora Fjeld", by_index=False, seen=seen)["found"])
        self.site.pages.pop("p3")
        self.assertFalse(ecm.find("Lantern", "Nora Fjeld", by_index=False, seen=seen)["found"])

    def test_unchecked_rival(self):
        """페이지 몫(셋)이 모자라 다 확인하지 못했으면 하나만 맞았어도 고르지 않는다."""
        self.add(1, "Lantern - Hill", "Nora Fjeld", "lantern-hill-nora-fjeld")
        for i in (2, 3):
            self.add(i, f"Lantern {'I' * i}", "Nora Fjeld", f"lantern-{'i' * i}-nora-fjeld-trio")
        self.assertEqual(self.got("Lantern", "Nora Fjeld"), 1, "셋을 다 보았고 나머지는 다른 음반이다")
        self.add(4, "Lantern IV", "Nora Fjeld", "lantern-iv-nora-fjeld-trio-b")
        ecm.fetch_index()
        self.assertIsNone(self.got("Lantern", "Nora Fjeld"))

    def test_series_name_is_not_a_title(self):
        """«묶음 이름 - 음반 이름»: 못 찾은 음반에 묶음 이름과 같은 음반을 붙이지 않는다."""
        self.add(1, "Lantern", "Nora Fjeld", "lantern-nora-fjeld-ida-holm")
        self.add(2, "Lantern - Hill", "Nora Fjeld", "lantern-hill-nora-fjeld")
        self.assertIsNone(self.got("Lantern - Valley", "Nora Fjeld"))
        self.assertEqual(self.got("Lantern - Hill", "Nora Fjeld"), 2)
        self.assertEqual(self.got("Lantern", "Nora Fjeld"), 1)

    def test_subtitle_is_its_own_record(self):
        for slugs in (("lantern-nora-fjeld", "quiet-valley-nora-fjeld"), (None, None)):             # 색인으로, 검색으로
            with self.subTest(slugs):
                db.conn().execute("DELETE FROM story_cache")
                self.site.pages.clear()
                self.add(1, "Lantern", "Nora Fjeld", slugs[0])
                self.add(2, "Quiet Valley", "Nora Fjeld", slugs[1])
                self.assertIsNone(self.got("Lantern - Quiet Valley", "Nora Fjeld"))

    def test_common_or_short_head(self):
        """«Solo»·«Live»·«Trio»·«Rio»는 머리 부분으로 쓰지 않는다. 어느 쪽에 부제가 있어도 같다."""
        for i, w in enumerate(("Solo", "Live", "Trio", "Rio", "Piano Works", "The Concert"), 1):
            with self.subTest(w):
                db.conn().execute("DELETE FROM story_cache")
                self.site.pages.clear()
                slug = w.lower().replace(" ", "-")
                self.add(i, f"{w}: Night in Oslo", "Nora Fjeld", f"{slug}-night-in-oslo-nora-fjeld")
                self.assertIsNone(self.got(w, "Nora Fjeld"))
                self.assertEqual(self.got(f"{w} - Night in Oslo", "Nora Fjeld"), i, "제목이 통째로 맞으면 찾는다")
                self.site.pages.clear()
                db.conn().execute("DELETE FROM story_cache")
                self.add(i, w, "Nora Fjeld", f"{slug}-nora-fjeld")
                self.assertIsNone(self.got(f"{w}: Night in Bergen", "Nora Fjeld"))

    def test_person_is_not_a_title(self):
        """«작곡가: 작품»·«연주자: 작품»의 머리는 제목이 아니다."""
        self.add(1, "Max Muster: Quiet Suite", "Ida Holm", "max-muster-quiet-suite-ida-holm", by="Max Muster")
        self.assertIsNone(self.got("Max Muster", "Ida Holm"))
        self.assertIsNone(self.got("Ida Holm", "Ida Holm"))
        self.add(2, "Ida Holm", "Ida Holm", "ida-holm")
        ecm.fetch_index()
        self.assertIsNone(self.got("Ida Holm: Night in Oslo", "Someone", names=["Ida Holm"]))

    def test_volume_is_another_record(self):
        self.add(1, "Lantern - Volume II", "Nora Fjeld", "lantern-volume-ii-nora-fjeld")
        self.assertIsNone(self.got("Lantern", "Nora Fjeld"))

    def test_number_still_decides(self):
        self.add(1, "Lantern - Hill", "Nora Fjeld", "lantern-hill-nora-fjeld")
        self.assertIsNone(self.got("Lantern", "Nora Fjeld", "ECM 9999"), "번호가 양쪽에 있고 다르면 버린다")
        self.assertEqual(self.got("Lantern", "Nora Fjeld", "ECM 9001"), 1)
        self.add(1, "Lantern - Hill", "Nora Fjeld", "lantern-hill-nora-fjeld", no="")
        self.assertEqual(self.got("Lantern", "Nora Fjeld", "ECM 9999"), 1, "페이지에 번호가 없으면 제목으로 본다")

    def test_by_search_only(self):
        """색인으로 안 잡히는 음반은 검색 걸음에서 같은 규칙으로 찾는다."""
        self.add(1, "Lantern - Hill", "Nora Fjeld")
        self.add(2, "Blue Hour", "Nora Fjeld")
        seen = set()
        self.assertFalse(ecm.find("Lantern", "Nora Fjeld", by_search=False, seen=seen)["found"])
        self.assertEqual(self.got("Lantern", "Nora Fjeld", by_index=False, seen=seen), 1)
        self.assertEqual(self.got("Blue Hour: Live at Nowhere", "Nora Fjeld"), 2)

    def test_composer_head_does_not_eat_pages(self):
        """작곡가로 시작하는 주소가 여럿이어도 페이지 몫을 쓰지 않는다. 색인에 없는 음반을 검색으로 찾을 몫이 남아야 한다."""
        for i in range(1, 5):
            self.add(i, f"Max Muster: Suite {i} for Harp", "Ida Holm", f"max-muster-suite-{i}-for-harp-ida-holm")
        self.add(9, "Max Muster: Evening Pieces", "Ida Holm")
        self.assertEqual(self.got("Max Muster: Evening Pieces", "Ida Holm"), 9)
        self.assertEqual(self.site.kinds().count("page"), 1)

    def test_old_miss_is_asked_again(self):
        """옛 규칙으로 적은 «못 찾음»은 사흘을 기다리지 않고 다시 찾는다. 새 규칙으로도 못 찾으면 사흘을 기다린다."""
        self.add(1, "Lantern - Hill", "Nora Fjeld", "lantern-hill-nora-fjeld")
        self.album(1, "Lantern", "Nora Fjeld")
        self.album(2, "Lost One", "Nobody Here")
        for k in ("t:nora fjeld|lantern", "t:nobody here|lost one"):
            story._put("ecm", k, {"found": False, "why": ecm.WHY_NONE, "v": 1})
        s = ecm.status()
        self.assertEqual((s["pending"], s["missing"]), (2, 0), "아직 안 받은 것으로 센다")
        self.assertIsNone(ecm.lookup(ecm.facts("Lantern", "Nora Fjeld"), fetch=False))
        self.assertTrue(ecm.run_once())
        s = ecm.status()
        self.assertEqual((s["found"], s["pending"], s["missing"]), (1, 0, 1))
        rows = self.rows()
        self.assertEqual(rows["t:nobody here|lost one"], {"found": False, "why": ecm.WHY_NONE, "v": 1, "rule": ecm.MISS_RULE})
        self.assertNotIn("rule", rows["t:nora fjeld|lantern"], "«받음» 줄의 꼴은 그대로다")
        self.assertEqual(rows["t:nora fjeld|lantern"]["v"], 1)
        n = len(self.site.asked)
        ecm.run_once()
        self.assertEqual(len(self.site.asked), n)


class Fetching(Base):
    def test_gap_between_requests(self):
        with mock.patch.object(ecm, "GAP", 0.15):
            t = time.monotonic()
            for _ in range(3):
                ecm._fetch(ecm.SITE + "/wp-json/x?search=a")
            self.assertGreaterEqual(time.monotonic() - t, 0.29)

    def test_index_is_blocked_by_env(self):
        """시험 막음은 밖으로 나가는 자리(_http) 하나에 있어 사이트맵·페이지·검색을 다 막는다."""
        with mock.patch.object(ecm.urllib.request, "urlopen") as out, \
                mock.patch.object(ecm, "_http", HTTP):
            for ask in (ecm.fetch_index, lambda: ecm.page(ecm.SITE + "/product/x/"), lambda: ecm.search("x")):
                with self.assertRaisesRegex(OSError, "M1975_NO_ECM"):
                    ask()
            out.assert_not_called()
        self.assertEqual(ecm._index(), (0.0, []))

    def test_search_429_rests_search_only(self):
        """검색에서 난 429 는 검색만 쉬게 한다. 페이지는 계속 받고, 미리 받기의 간격도 그대로다."""
        self.site.add(1, "River Lamp", "Nora Fjeld", simple("River Lamp", "Nora Fjeld", "ECM 9001"))
        self.site.add(2, "Blue Hour", "Ida Holm", simple("Blue Hour", "Ida Holm", "ECM 9002"), slug="blue-hour-ida-holm")
        self.site.fail_on["search"] = http_error(429)
        gap = ecm._gap_bg
        self.assertEqual(ecm.lookup(ecm.facts("River Lamp", "Nora Fjeld")), {"found": False, "why": ecm.WHY_FAIL})
        self.assertAlmostEqual(ecm._cool_search - time.monotonic(), ecm.SEARCH_COOL, delta=5)
        self.assertEqual((ecm._cool, ecm._gap_bg), (0.0, gap))
        self.assertTrue(ecm.lookup(ecm.facts("Blue Hour", "Ida Holm"))["found"], "색인으로 찾는 음반은 받는다")
        self.site.fail_on.clear()
        self.site.asked.clear()
        self.assertEqual(ecm.lookup(ecm.facts("River Lamp", "Nora Fjeld"))["why"], ecm.WHY_FAIL, "쉬는 동안은 검색하지 않고 «잠깐 실패»")
        self.assertEqual(self.site.asked, [])
        self.assertEqual(list(self.rows()), ["t:ida holm|blue hour"], "못 찾음으로 저장하지 않는다")
        with mock.patch.object(ecm, "_cool_search", 0.0):
            self.assertTrue(ecm.lookup(ecm.facts("River Lamp", "Nora Fjeld"))["found"])

    def test_page_429_rests_everything(self):
        self.site.add(1, "Blue Hour", "Ida Holm", "", slug="blue-hour-ida-holm")
        for kind in ("page", "index"):
            with self.subTest(kind), mock.patch.object(ecm, "_cool", 0.0), mock.patch.object(ecm, "_gap_bg", 10.0):
                db.conn().execute("DELETE FROM story_cache")
                self.site.fail_on = {kind: http_error(429)}
                self.assertEqual(ecm.lookup(ecm.facts("Blue Hour", "Ida Holm"))["why"], ecm.WHY_FAIL)
                self.assertEqual(ecm._gap_bg, 20.0)
                self.assertAlmostEqual(ecm._cool - time.monotonic(), ecm.COOL, delta=5)
                self.site.fail_on = {}
                self.site.asked.clear()
                with self.assertRaises(OSError):
                    ecm.search("x")
                self.assertEqual(self.site.asked, [])

    def test_background_gaps(self):
        """미리 받기: 페이지는 35초, 검색은 검색끼리 2분. 맡긴 음반(want)의 검색은 2분을 기다리지 않는다."""
        self.assertEqual((GAP_BG, SEARCH_GAP_BG, ecm.SEARCH_COOL), (35.0, 120.0, 1800.0))
        now = time.monotonic()
        with mock.patch.multiple(ecm, SEARCH_GAP_BG=120.0, _gap_bg=10.0, _last=now, _last_search=now - 50):
            self.assertAlmostEqual(ecm._bg_wait(False), 10, delta=1)
            self.assertAlmostEqual(ecm._bg_wait(True), 70, delta=1)
            with mock.patch.object(ecm, "_mine", types.SimpleNamespace(on=True, asked=True)):
                self.assertAlmostEqual(ecm._bg_wait(True), 10, delta=1)

    def test_asked_goes_first_while_search_waits(self):
        """검색 차례를 2분 기다리는 동안 지금 듣는 곡의 음반이 맡겨지면 그것부터 받는다."""
        self.site.add(1, "Blue Hour", "Ida Holm", simple("Blue Hour", "Ida Holm", "ECM 9002"), slug="blue-hour-ida-holm")
        naps = []

        def nap(s):
            naps.append(s)
            if len(naps) == 1:
                ecm.want(ecm.facts("Blue Hour", "Ida Holm"))
            ecm._last_search -= 60
        with mock.patch.multiple(ecm, SEARCH_GAP_BG=120.0, _last_search=time.monotonic(), _mine=types.SimpleNamespace(on=True)), \
                mock.patch.object(ecm.time, "sleep", nap):
            ecm.search("slow words")
        self.assertEqual(self.site.kinds(), ["index"] * 3 + ["page", "search"])
        self.assertTrue(ecm.lookup(ecm.facts("Blue Hour", "Ida Holm"), fetch=False)["found"])

    def test_429_cools_down_and_is_not_stored(self):
        self.site.fail = http_error(429, "1200")
        f = ecm.facts("Quiet", "Nora Fjeld")
        with mock.patch.object(ecm, "_gap_bg", 10.0):
            self.assertEqual(ecm.lookup(f), {"found": False, "why": ecm.WHY_FAIL})
            self.assertEqual(ecm._gap_bg, 20.0, "미리 받기의 간격을 두 배로")
        self.assertGreater(ecm._cool - time.monotonic(), 1100, "Retry-After 를 지킨다")
        self.assertEqual(self.rows(), {})
        self.site.fail = None
        ecm.lookup(f)
        self.assertEqual(len(self.site.asked), 1, "쉬는 동안은 아무것도 묻지 않는다")

    def test_5xx_and_odd_page_are_not_stored(self):
        self.site.fail = http_error(503)
        ecm.lookup(ecm.facts("Quiet", "Nora Fjeld"))
        self.site.fail = None
        self.site.add(1, "Quiet", "Nora Fjeld", "<h1>Just a moment</h1>")
        self.assertEqual(ecm.lookup(ecm.facts("Quiet", "Nora Fjeld"))["why"], ecm.WHY_FAIL)
        self.assertEqual(self.rows(), {})

    def test_switch_off(self):
        self.cfg.use_ecm = False
        self.assertIsNone(ecm.lookup(ecm.facts("Quiet", "Nora Fjeld")))
        with self.assertRaises(story.ServiceOff):
            ecm._fetch(ecm.SITE + "/x")
        with self.assertRaises(ValueError):
            ecm.fetch_now()
        self.assertFalse(ecm.want(ecm.facts("Quiet", "Nora Fjeld")))
        self.assertEqual(self.site.asked, [])


class Stored(Base):
    def setUp(self):
        super().setUp()
        self.site.add(1, "River Lamp &#8211; Songs for Rain", "Nora Fjeld", ONE)
        self.f = ecm.facts("River Lamp - Songs for Rain", "Nora Fjeld", "ECM 9001", "2018")

    def test_lookup_stores_once(self):
        self.assertIsNone(ecm.lookup(self.f, fetch=False))
        self.assertEqual(self.site.asked, [], "화면을 열기만 해서는 묻지 않는다")
        r = ecm.lookup(self.f)
        self.assertTrue(r["found"])
        self.assertIn("AI 해설을 꺼", r["why_en"])
        n = len(self.site.asked)
        ecm.lookup(self.f)
        self.assertEqual(len(self.site.asked), n)
        self.assertEqual(list(self.rows()), ["c:ECM9001"])
        self.cfg.use_ecm = False
        self.assertTrue(ecm.lookup(self.f)["found"], "꺼 두어도 받아 둔 것은 보인다")

    def test_miss_is_stored_for_three_days(self):
        f = ecm.facts("Nowhere", "Nobody Here")
        ecm.lookup(f)
        n = len(self.site.asked)
        self.assertEqual(ecm.lookup(f)["why"], ecm.WHY_NONE)
        self.assertEqual(len(self.site.asked), n)
        self.age(4 * 86400)
        ecm.lookup(f)
        self.assertGreater(len(self.site.asked), n)

    def test_holding_defers(self):
        with story.holding():
            with self.assertRaises(story.Held):
                ecm.lookup(self.f)
        self.assertEqual(self.site.asked, [])

    def test_korean(self):
        self.cfg.use_ai = True
        calls = []

        def ko(kind, ckey, info):
            calls.append((kind, ckey))
            info = info | {"text_ko": "비를 다룬 지어낸 음반이다.", "model": "m", "via": "v"}
            story._put(kind, ckey, info)
            return info
        with mock.patch.object(story, "_in_korean", ko):
            self.assertEqual(ecm.lookup(self.f)["text_ko"], "비를 다룬 지어낸 음반이다.")
            self.assertEqual(ecm.lookup(self.f)["text_ko"], "비를 다룬 지어낸 음반이다.")
            self.assertEqual(calls, [("ecm", "c:ECM9001")], "한 번만 옮긴다")
            self.age(2 * 86400)
            ecm.recheck(self.f)
        self.assertEqual(len(calls), 1, "원문이 그대로면 다시 옮기지 않는다")
        self.assertEqual(self.rows()["c:ECM9001"]["model"], "m")

    def test_recheck(self):
        ecm.lookup(self.f)
        self.site.asked.clear()
        ecm.recheck(self.f)
        self.assertEqual(self.site.asked, [], "하루가 안 지났다")
        self.age(2 * 86400)
        self.site.pages["p1"]["html"] = ONE.replace("May 2017", "June 2017")
        ecm.recheck(self.f)
        self.assertEqual(self.site.kinds(), ["page"], "적어 둔 주소 하나만 받는다")
        self.assertIn("June 2017", self.rows()["c:ECM9001"]["recorded"])
        self.age(2 * 86400)
        self.site.fail = http_error(500)
        ecm.recheck(self.f)
        self.assertTrue(self.rows()["c:ECM9001"]["found"], "실패해도 저장본은 그대로")

    def test_shape_is_shared(self):
        """열쇠·값의 꼴·판은 자매 앱(1973 music)과 나눠 쓴다. 한쪽만 바뀌면 다른 쪽이 읽지 못한다."""
        self.assertEqual(ecm.V, 1)
        ecm.lookup(self.f)
        ecm.lookup(ecm.facts("Nowhere", "Nobody Here"))
        got = self.rows()
        self.assertEqual(sorted(got), ["c:ECM9001", "t:nobody here|nowhere"])
        self.assertEqual(ecm.cache_key("x", "y", "ECM 1819/20"), "c:ECM1819+ECM1820")
        self.assertEqual({k: type(v).__name__ for k, v in got["c:ECM9001"].items()},
                         {"found": "bool", "id": "int", "url": "str", "title": "str", "artist": "str", "catno": "str", "released": "str",
                          "original_release": "str", "recorded": "str", "people": "list", "tracks": "list", "lang": "str", "text": "str", "v": "int"})
        self.assertEqual(got["t:nobody here|nowhere"], {"found": False, "why": ecm.WHY_NONE, "v": 1, "rule": ecm.MISS_RULE})

    def test_revalidate_step(self):
        """story.revalidate 의 한 걸음: main 이 넣은 ecm_recheck 를 부르고, 달라졌으면 «바뀜»으로 센다."""
        ecm.lookup(self.f)
        self.age(2 * 86400)
        self.cfg.use_musicbrainz = self.cfg.use_lyrics = self.cfg.use_wikipedia = self.cfg.use_discogs = False
        song = {"title": "First Drop", "artist": "Nora Fjeld", "album": "River Lamp"}
        key = story.song_key(song)
        story._put("song", key, song)
        with mock.patch.object(story, "ecm_recheck", lambda s: ecm.recheck(self.f)):
            self.assertFalse(story.revalidate(key), "그대로면 바뀐 것이 아니다")
            self.age(2 * 86400)
            self.site.pages["p1"]["html"] = ONE.replace("May 2017", "June 2017")
            self.assertTrue(story.revalidate(key))
        self.assertIn("June 2017", self.rows()["c:ECM9001"]["recorded"])

    def test_old_version_is_refetched(self):
        ecm.lookup(self.f)
        with mock.patch.object(ecm, "V", 2):
            self.assertIsNone(ecm.lookup(self.f, fetch=False))


class Fill(Base):
    def setUp(self):
        super().setUp()
        self.site.add(1, "River Lamp &#8211; Songs for Rain", "Nora Fjeld", ONE)
        self.site.add(2, "Blue Hour", "Ida Holm", simple("Blue Hour", "Ida Holm", "ECM 9100"))
        self.album(1, "River Lamp - Songs for Rain", "Nora Fjeld", "ECM 9001")
        self.album(2, "Blue Hour, CD 1", "Someone", names=["Ida Holm"])
        self.album(3, "Blue Hour, CD 2", "Someone", names=["Ida Holm"])
        self.album(4, "Lost One", "Nobody Here", label="", folder="NEW ECM")
        self.album(5, "Kind of Red", "Miles Test", label="Blue Label", folder="Jazz")

    def indexed(self):
        """2번(Blue Hour)만 색인으로 찾히게 한다. 1번은 검색으로만, 4번은 어디에도 없다."""
        self.site.pages["blue-hour-ida-holm"] = self.site.pages.pop("p2")

    def test_index_first_then_search(self):
        """첫 걸음은 모든 앨범을 색인과 페이지만으로, 둘째 걸음은 남은 것만 검색으로. 못 찾음은 둘째 걸음에서 저장한다."""
        self.indexed()
        real, seen = ecm._fetch_all, []

        def spy(lib, search=False, scan=None):
            r = real(lib, search, scan)
            seen.append((ecm._run["phase"], sorted(self.rows()), sorted(ecm._left), "search" in self.site.kinds()))
            return r
        with mock.patch.object(ecm, "_fetch_all", spy):
            self.assertTrue(ecm.run_once())
        lamp, lost, blue = "c:ECM9001", "t:nobody here|lost one", "t:someone|blue hour"
        self.assertEqual(seen, [("fetch", [blue], [lamp, lost], False), ("search", sorted([lamp, lost, blue]), [], True)])
        self.assertEqual(self.site.kinds()[:4], ["index"] * 3 + ["page"])
        self.assertEqual(self.rows()[lost], {"found": False, "why": ecm.WHY_NONE, "v": 1, "rule": ecm.MISS_RULE})

    def test_search_429_keeps_the_rest(self):
        """검색이 막히면 그 바퀴의 검색만 그만둔다. 다음 바퀴는 색인 걸음을 되풀이하지 않고 검색부터 잇는다."""
        self.indexed()
        self.site.fail_on["search"] = http_error(429)
        self.assertFalse(ecm.run_once(), "30분 뒤에 다시 돈다")
        self.assertEqual(self.site.kinds().count("search"), 1)
        s = ecm.status()
        self.assertEqual((s["found"], s["missing"], s["pending"]), (2, 0, 2))
        self.assertIn("검색이 잠시 막혔습니다", s["last_error"])
        self.site.fail_on.clear()
        self.site.asked.clear()
        self.assertFalse(ecm.run_once())
        self.assertEqual(self.site.asked, [], "검색이 쉬는 동안")
        with mock.patch.object(ecm, "_cool_search", 0.0):
            self.assertTrue(ecm.run_once())
        self.assertEqual(self.site.kinds()[0], "search")
        self.assertNotIn("index", self.site.kinds())
        self.assertEqual((ecm.status()["found"], ecm.status()["missing"], ecm.status()["last_error"]), (3, 1, ""))

    def test_broken_first_step_starts_from_index(self):
        """첫 걸음에서 연결이 한 번 끊긴 앨범은 둘째 걸음에서 색인부터 다시 본다(검색만 하고 «못 찾음»으로 적지 않는다)."""
        self.indexed()
        real, fails = self.site.http, [OSError("끊김")]

        def http(url):
            if self.site.kind(url) == "page" and fails:
                raise fails.pop()
            return real(url)
        with mock.patch.object(ecm, "_http", http):
            self.assertTrue(ecm.run_once())
        self.assertTrue(self.rows()["t:someone|blue hour"]["found"])

    def test_failed_page_after_search_is_not_a_miss(self):
        self.site.fail_on["page"] = OSError("끊김")
        ecm.run_once()
        self.assertNotIn("c:ECM9001", self.rows())
        self.site.fail_on.clear()
        ecm.run_once()
        self.assertTrue(self.rows()["c:ECM9001"]["found"])

    def test_search_step_yields_to_new_albums(self):
        self.indexed()
        with mock.patch.object(ecm, "_scan_done", lambda: 2.0):
            self.assertTrue(ecm.run_once(1.0))
        self.assertNotIn("search", self.site.kinds())
        ecm._kick.set()
        self.addCleanup(ecm._kick.clear)
        self.assertTrue(ecm.run_once())
        self.assertNotIn("search", self.site.kinds())

    def test_index_age(self):
        """색인은 7일에 한 번. «지금 받기»면 하루가 지났을 때. 새로 받지 못하면 전의 것으로 찾는다."""
        def age(days):
            db.conn().execute("UPDATE story_cache SET at = ? WHERE kind = 'ecmindex'", (time.time() - days * 86400,))
            db.conn().commit()
            self.site.asked.clear()
        ecm.run_once()
        self.assertEqual((ecm.status()["index"]["count"], ecm.status()["phase"]), (2, ""))
        for days, pressed, n in ((0.5, True, 0), (2, False, 0), (2, True, 3), (8, False, 3)):
            age(days)
            ecm.run_once(pressed=pressed)
            self.assertEqual(self.site.kinds().count("index"), n, (days, pressed))
        age(8)
        self.site.fail_on["index"] = http_error(503)
        self.assertTrue(ecm.run_once())
        self.assertIn("음반 목록을 받지 못했습니다", ecm.status()["last_error"])
        self.assertEqual(ecm.status()["index"]["count"], 2)
        self.site.fail_on["index"] = http_error(429)
        self.assertFalse(ecm.run_once())

    def test_search_step_translates_what_it_finds(self):
        self.cfg.use_ai = True
        got = []

        def ko(kind, ckey, info):
            got.append((ecm._run["phase"], ckey))
            story._put(kind, ckey, info | {"text_ko": "옮긴 글", "model": "m", "via": "v"})
            return info | {"text_ko": "옮긴 글"}
        self.indexed()
        with mock.patch.object(story, "_in_korean", ko), mock.patch.object(story, "ai_status", lambda: {"ready": True}):
            ecm.run_once()
        self.assertEqual(got, [("translate", "t:someone|blue hour"), ("search", "c:ECM9001")], "검색 걸음을 기다리지 않고 옮긴다")

    def test_status_and_round(self):
        s = ecm.status()
        self.assertEqual({k: s[k] for k in ("total", "found", "missing", "pending", "translated", "running")},
                         {"total": 4, "found": 0, "missing": 0, "pending": 4, "translated": 0, "running": False})
        self.assertEqual(s["index"], {"count": 0, "at": None})
        self.assertTrue(ecm.run_once())
        s = ecm.status()
        self.assertEqual((s["found"], s["missing"], s["pending"]), (3, 1, 0))
        self.assertEqual(len(self.rows()), 3, "디스크별 폴더는 한 줄을 나눠 쓴다")
        self.assertFalse(any("Red" in u for u in self.site.asked), "ECM 이 아닌 음반은 묻지 않는다")
        n = len(self.site.asked)
        ecm.run_once()
        self.assertEqual(len(self.site.asked), n)
        self.album(6, "Quiet", "Nora Fjeld")                      # 새 음반
        self.site.add(6, "Quiet", "Nora Fjeld", simple("Quiet", "Nora Fjeld", "ECM 9400"))
        ecm.run_once()
        self.assertEqual(ecm.status()["found"], 4)

    def test_429_stops_the_round(self):
        self.site.fail = http_error(429)
        self.assertFalse(ecm.run_once())
        self.assertEqual(len(self.site.asked), 1)
        self.assertIn("음반 목록을 받지 못했습니다", ecm.status()["last_error"])
        self.assertEqual(self.rows(), {})
        self.indexed()
        self.site.fail, self.site.fail_on["page"], ecm._cool = None, http_error(429), 0.0
        self.assertFalse(ecm.run_once())
        self.assertEqual(self.site.kinds()[1:], ["index"] * 3 + ["page"])
        self.assertIn("답하지 않았습니다", ecm.status()["last_error"])
        self.assertEqual(self.rows(), {})

    def test_failures_stop_the_round(self):
        self.site.fail_on["search"] = OSError("끊김")
        self.assertFalse(ecm.run_once())
        self.assertEqual(self.site.kinds(), ["index"] * 3 + ["search"] * ecm.FAILS)

    def test_waits_for_music_and_scan(self):
        """곡이 막 시작한 5초·훑는 중·화면 요청이 도는 동안은 기다린다. 꺼 두면 그만둔다."""
        waits = []
        state = {"quiet": 5.0, "scan": True}

        def nap(s):
            waits.append(s)
            state["quiet"], state["scan"] = 0.0, len(waits) < 2
        with mock.patch.object(ecm, "_quiet", lambda: state["quiet"]), mock.patch.object(ecm, "_scanning", lambda: state["scan"]), \
                mock.patch.object(ecm.time, "sleep", nap):
            self.assertTrue(ecm._may())
        self.assertEqual(len(waits), 2)
        self.cfg.use_ecm = False
        self.assertFalse(ecm._may())

    def test_translate_after_fetch(self):
        self.cfg.use_ai = True
        self.indexed()
        self.site.pages["river-lamp-songs-for-rain-nora-fjeld"] = self.site.pages.pop("p1")
        order = []

        def ko(kind, ckey, info):
            order.append((ckey, len(self.site.asked)))
            story._put(kind, ckey, info | {"text_ko": "옮긴 글", "model": "m", "via": "v"})
            return info | {"text_ko": "옮긴 글"}
        with mock.patch.object(story, "_in_korean", ko), mock.patch.object(story, "ai_status", lambda: {"ready": True}):
            ecm.run_once()
        self.assertEqual(len(order), 2)
        self.assertEqual({n for _, n in order}, {5}, "색인 셋과 페이지 둘을 다 받은 뒤에, 검색을 기다리지 않고 옮긴다")
        self.assertEqual(ecm.status()["translated"], 3)

    def test_loop_runs_after_scan(self):
        """훑기가 끝날 때마다 한 바퀴(새 앨범이 들어오면 맞춰 채운다)."""
        done, runs = {"at": 1.0}, []

        class Stop(BaseException):
            pass

        def once(scan, pressed):
            runs.append(scan)
            if len(runs) == 1:
                done["at"] = 2.0                # 도는 사이에 훑기가 또 끝났다
            elif len(runs) == 2:
                raise Stop
            return True
        with mock.patch.object(ecm, "FIRST", 0.0), mock.patch.object(ecm, "run_once", once), mock.patch.object(ecm, "_scan_done", lambda: done["at"]), \
                mock.patch.object(ecm._kick, "wait", lambda t: False), mock.patch.object(ecm, "_mine", types.SimpleNamespace()):
            try:
                with self.assertRaises(Stop):
                    ecm._loop()
            finally:
                story.set_background(False)
        self.assertEqual(runs, [1.0, 2.0])

    def test_fetch_now(self):
        self.assertTrue(ecm.fetch_now()["running"])
        self.assertTrue(ecm._kick.is_set())


class Streaming(Base):
    """보관함 밖의 곡: 맡긴 것만 뒤에서 찾고, 받으면 화면에 알린다. 보관함으로 받아 둔 음반이면 다시 묻지 않는다."""

    def test_want_then_serve(self):
        self.site.add(1, "River Lamp &#8211; Songs for Rain", "Nora Fjeld", ONE)
        said = []
        f = ecm.facts("River Lamp – Songs for Rain", "Nora Fjeld")
        self.assertTrue(ecm.want(f))
        self.assertEqual(self.site.asked, [], "맡기는 쪽은 기다리지 않는다")
        with mock.patch.object(ecm, "_on_new", lambda: said.append(1)):
            ecm._serve_asked()
        self.assertEqual(said, [1])
        self.assertTrue(ecm.lookup(f, fetch=False)["found"])
        self.assertFalse(ecm.want(f), "저장본이 있으면 맡기지 않는다")

    def test_known_from_library(self):
        self.site.add(1, "River Lamp &#8211; Songs for Rain", "Nora Fjeld", ONE)
        ecm.lookup(ecm.facts("River Lamp", "x", "ECM 9001") | {"title": "River Lamp Songs for Rain", "artist": "Nora Fjeld"})
        self.site.asked.clear()
        self.assertEqual(ecm.known(ecm.facts("River Lamp: Songs For Rain (Remastered)", "모름", names=["Pavel Novák"]))["catno"], "ECM 9001")
        self.assertIsNone(ecm.known(ecm.facts("River Lamp: Songs For Rain", "Someone Else")))
        self.assertIsNone(ecm.known(ecm.facts("River Lamp", "Nora Fjeld")))
        self.assertEqual(self.site.asked, [])

    def test_failure_is_dropped(self):
        self.site.fail = OSError("끊김")
        ecm.want(ecm.facts("Quiet", "Nora Fjeld"))
        ecm._serve_asked()
        self.assertEqual((ecm._asked, self.rows()), ({}, {}))


    def test_after_the_other_sources(self):
        """곡 서랍은 다른 원천을 다 저장한 뒤에 _after 를 한 번 부른다. 도중에 곡이 바뀌면 부르지 않는다."""
        order = []
        song = {"title": "First Drop", "artist": "Nora Fjeld", "album": "River Lamp"}
        with mock.patch.multiple(story, gather=lambda s: order.append("gather"), artist=lambda k: order.append("artist"),
                                 album=lambda k: order.append("album"), composer=lambda k: order.append("composer"),
                                 fill=lambda k: order.append("fill"), discogs=lambda k, t: order.append("discogs")), \
                mock.patch.object(songstore, "_after", lambda k, s: order.append(("after", k, s["title"]))):
            self.assertTrue(songstore._steps("k", song, lambda: True))
            self.assertEqual(order[-2:], ["discogs", ("after", "k", "First Drop")])
            order.clear()
            self.assertFalse(songstore._steps("k", song, lambda: False))
            self.assertEqual(order, ["gather"])


class Main(unittest.TestCase):
    def test_settings_field(self):
        self.assertTrue(config.Config().use_ecm)
        f = {f.key: f for f in settings.FIELDS}["use_ecm"]
        self.assertEqual((f.type, f.apply), ("bool", "now"))
        self.assertEqual(story.SERVICES["ecm"], "ECM 공식 사이트")

    def test_main_routes(self):
        """main 의 길: 그냥 열면 묻지 않고, 앨범 정보 탭은 그 자리에서 찾고, 보관함 밖의 곡은 저장한 레이블에 ECM 이 있을 때만 뒤에 맡긴다."""
        home = _util.tmpdir(self)
        (home / "config.json").write_text(json.dumps({"use_musicbrainz": False, "use_lyrics": False, "use_wikipedia": False, "use_ai": False}),
                                          encoding="utf-8")
        env = {k: v for k, v in os.environ.items() if not k.startswith("M1975_")}
        env |= {"M1975_HOME": str(home), "M1975_SECRET_STORE": "file", "M1975_FFMPEG": "none", "M1975_ENGINE_FAKE": "1",
                "DESKENGINE_READONLY": "1", "M1975_AM_FAKE": "1", "M1975_COREAUDIO_READONLY": "1", "M1975_NO_ECM": "1", "M1975_NO_PREFILL": "1"}
        p = subprocess.run([_util.PY, str(_util.ROOT / "tests" / "_ecm_cases.py")], cwd=_util.ROOT, env=env, capture_output=True, text=True, timeout=120)
        self.assertEqual(p.returncode, 0, p.stderr[-3000:])
        r = json.loads(p.stdout.strip().splitlines()[-1])
        self.assertNotIn("error", r, r.get("error"))
        self.assertEqual(r["album_before"], [None, 0], "앨범 화면을 열기만 해서는 묻지 않는다")
        self.assertEqual(r["story_tab"], ["ECM 9001", ["River Lamp", "Nora Fjeld", ["Pavel Novak"]], 1])
        self.assertEqual(r["held"], [True, 0], "곡이 막 시작했으면 묻지 않고 기다린다")
        self.assertEqual(r["album_after"], ["ECM 9001", 1])
        self.assertEqual(r["folder_number"], [["ECM 9002", "폴더 이름"], "ECM 9002", "c:ECM9002"])
        self.assertEqual(r["stream_known"], ["ECM 9001", 1, 0], "보관함으로 받아 둔 음반이면 Apple Music 곡에도 바로 쓴다")
        self.assertEqual(r["no_evidence"], [0, None], "ECM 이라는 근거가 없으면 묻지 않는다")
        self.assertEqual(r["other_label"], 0)
        self.assertEqual(r["evidence"], [1, 1], "맡기기만 하고 기다리지 않는다")
        self.assertEqual(r["served"][0][:2], ["Blue Hour", "Ida Holm"])
        self.assertEqual(r["served"][1], "시험: 없음")
        self.assertEqual(r["library_song"], 0, "보관함 곡은 미리 받기가 맡는다")
        self.assertEqual(r["am_album"], ["ECM 9001", None])
        self.assertEqual(r["status"], {"total": 2, "found": 1, "pending": 1, "on": True})
        self.assertEqual(r["fetch"], [True, 403, 400])
        self.assertEqual(r["wired"], [True, True])
        self.assertEqual(r["asked"], [])


class Screen(unittest.TestCase):
    def test_ecm_html(self):
        """app.js 의 «ECM 시작»~«ECM 끝»(ecmHTML)을 떼어 그린다."""
        if not NODE:
            self.skipTest("node 가 없습니다")
        r = subprocess.run([NODE, str(_util.ROOT / "tests" / "ecm_html_check.cjs")], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("모두 통과", r.stdout)


if __name__ == "__main__":
    unittest.main()
