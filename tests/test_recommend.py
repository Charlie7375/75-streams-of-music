"""추천(0.5.14, app/recommend.py·app/books.py)과 «끝나면 추천 곡 이어 듣기»(player.on_queue_end·recommend.EndWatch).

자료는 모두 지어낸 것이다(이름·책·노트). 임시 DB 만 쓴다. 진짜 Music 앱 대신 app/amfake.py 의 FakeMusic(가짜 시계),
진짜 재생 엔진 대신 test_player 의 FakeEngine 을 쓴다. 밖으로 나가는 요청은 막는다.
"""
import json
import os
import subprocess
import time
import unittest
from collections import Counter
from pathlib import Path

import _util
from app import amfake, books, db, people, recommend
from app.notes import _SKIP_DIRS
from app.player import AUTO_NOTICE, Player
from test_player import FakeEngine, Log

NOW = 1_800_000_000.0          # 시험의 «지금»(유닉스 초) — 같은 자료·같은 시각이면 같은 답이다
DAY = 86400.0


def am_row(i, title, artist, album, plays=0, fav=False, composer="", genre="Jazz", played=None, album_artist=None):
    return {"id": str(i), "title": title, "artist": artist, "album_artist": album_artist if album_artist is not None else artist,
            "album": album, "composer": composer, "genre": genre, "plays": plays, "fav": fav, "added": NOW - 400 * DAY,
            "played": played}


class _DB(unittest.TestCase):
    def setUp(self):
        self.tmp = _util.tmpdir(self)
        _util.fresh_db(self.tmp / "library.db")
        people.bump()
        net = _util.block_network()
        self.blocked = net.__enter__()
        self.addCleanup(net.__exit__, None, None, None)

    def tearDown(self):
        self.assertEqual(self.blocked, [], "밖으로 나가려던 요청이 있었습니다")

    def album(self, aid, title, album_artist, plays=(0,), genre="Jazz", catalog="", artist=None, composer="", last=None):
        con = db.conn()
        con.execute("INSERT INTO albums(id, key, title, album_artist, genre_folder, genres, catalog, track_count) VALUES (?,?,?,?,?,?,?,?)",
                    (aid, f"G/{album_artist}/{title}", title, album_artist, genre, genre, catalog, len(plays)))
        for n, pc in enumerate(plays, 1):
            tid = aid * 100 + n
            path = self.tmp / f"{aid}_{n}.flac"
            path.write_bytes(b"")
            con.execute("INSERT INTO tracks(id, path, album_id, album_key, disc, track_no, title, artist, album_artist, album_title, "
                        "composer, codec, duration, sample_rate, bit_depth, play_count, last_played) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (tid, str(path), aid, f"G/{album_artist}/{title}", 1, n, f"{title} {n}", artist or album_artist, album_artist, title,
                         composer, "FLAC", 100.0, 44100, 16, pc, last))
        con.commit()
        return [aid * 100 + n for n in range(1, len(plays) + 1)]

    def credit(self, track_id, name, role):
        con = db.conn()
        con.execute("INSERT OR IGNORE INTO people(name) VALUES (?)", (name,))
        pid = con.execute("SELECT id FROM people WHERE name = ?", (name,)).fetchone()["id"]
        con.execute("INSERT OR IGNORE INTO credits(track_id, person_id, role) VALUES (?,?,?)", (track_id, pid, role))
        con.commit()
        people.bump()

    def items(self, d, kind):
        return next(s["items"] for s in d["sections"] if s["kind"] == kind)


# ------------------------------------------------------------ 1. Apple Music 보관함

class AmCandidates(_DB):
    def rows(self):
        return [
            am_row(1, "Harbour Light", "Mira Solvang", "Glass Harbour", plays=30, fav=True),
            am_row(2, "Low Tide", "Mira Solvang", "Glass Harbour", plays=12),
            am_row(3, "North Song", "Mira Solvang", "North Album", plays=0),            # 같은 아티스트, 안 들음 → 후보
            am_row(4, "North Song 2", "Mira Solvang", "North Album", plays=1),          # 같은 음반: 한 번만
            am_row(5, "Recent One", "Mira Solvang", "Third Album", plays=0, played=NOW - 3 * DAY),   # 최근 14일 → 뺀다
            am_row(6, "Busy One", "Mira Solvang", "Fourth Album", plays=5),             # 덜 들은 곡이 아니다
            am_row(7, "Fugue", "Tomas Vale", "Organ Book", plays=15, composer="Arne Holt", genre="Classical"),
            am_row(8, "Prelude", "Lina Brook", "Piano Book", plays=0, composer="Arne Holt", genre="Classical"),   # 작곡가가 같다
            am_row(9, "Stranger", "Odd Person", "Odd Album", plays=0, genre="Polka"),   # 닮은 것이 없다
        ]

    def test_reasons_and_rules(self):
        d = recommend.build(NOW, am=self.rows(), books=[], kinds=("am",))
        items = self.items(d, "am")
        by = {it["play"]["am_track"]: it for it in items}
        self.assertIn("3", by, items)
        self.assertNotIn("4", by, "한 음반은 한 번만")
        self.assertNotIn("5", by, "최근 14일에 들은 곡은 뺀다")
        self.assertNotIn("6", by, "많이 들은 곡은 후보가 아니다")
        self.assertNotIn("9", by, "닮은 것이 없는 곡은 내지 않는다")
        self.assertEqual(by["3"]["reason"], "Mira Solvang 곡을 48번 들음 · 즐겨찾기 1곡 · 이 곡은 처음")
        self.assertEqual(by["8"]["reason"], "작곡 Arne Holt의 곡을 15번 들음 · 이 곡은 처음")
        self.assertEqual(by["3"]["cover"], {"am": "3"})
        self.assertEqual([it["id"] for it in items][0], "am:3", "아티스트가 맞는 곡이 작곡가만 맞는 곡보다 앞")

    def test_same_input_same_answer(self):
        a = recommend.build(NOW, am=self.rows(), books=[], kinds=("am",), mark=False)
        b = recommend.build(NOW, am=self.rows(), books=[], kinds=("am",), mark=False)
        self.assertEqual(recommend.public(a), recommend.public(b))

    def test_two_per_artist(self):
        rows = [am_row(1, "Seed", "Mira Solvang", "Seed Album", plays=40)]
        rows += [am_row(10 + i, f"Song {i}", "Mira Solvang", f"Album {i}") for i in range(6)]
        items = self.items(recommend.build(NOW, am=rows, books=[], kinds=("am",)), "am")
        self.assertEqual(len(items), recommend.PER_ARTIST)

    def test_note_suffix(self):
        d = recommend.build(NOW, am=self.rows(), books=[], kinds=("am",), has_note=lambda name, role: name == "Mira Solvang")
        by = {it["id"]: it for it in self.items(d, "am")}
        self.assertTrue(by["am:3"]["reason"].endswith(" · 내 노트"))
        self.assertFalse(by["am:8"]["reason"].endswith(" · 내 노트"))

    def test_skip_and_shown_change_the_list(self):
        rows = [am_row(1, "Seed", "Mira Solvang", "Seed Album", plays=40), am_row(2, "Seed B", "Lina Brook", "Seed B Album", plays=40)]
        rows += [am_row(10, "A", "Mira Solvang", "A Album"), am_row(11, "B", "Lina Brook", "B Album")]
        first = [it["id"] for it in self.items(recommend.build(NOW, am=rows, books=[], kinds=("am",), per_list=1), "am")]
        self.assertEqual(len(first), 1)
        # 같은 때에 다시 열면 보인 횟수를 거듭 세지 않는다(SHOWN_GAP) — 목록이 그대로다
        again = [it["id"] for it in self.items(recommend.build(NOW + 60, am=rows, books=[], kinds=("am",), per_list=1), "am")]
        self.assertEqual(again, first)
        # «다른 추천»: 보인 것을 한 번 더 센다 → 다른 곡이 앞에 온다
        recommend.bump({"sections": [{"items": [{"id": first[0]}]}]}, NOW + 120)
        nxt = [it["id"] for it in self.items(recommend.build(NOW + 180, am=rows, books=[], kinds=("am",), per_list=1), "am")]
        self.assertNotEqual(nxt, first)
        # «다른 것»: 한동안 내지 않는다
        recommend.skip(nxt[0], NOW + 200)
        left = [it["id"] for it in self.items(recommend.build(NOW + 240, am=rows, books=[], kinds=("am",)), "am")]
        self.assertNotIn(nxt[0], left)
        later = [it["id"] for it in self.items(recommend.build(NOW + (recommend.SKIP_DAYS + 1) * DAY, am=rows, books=[], kinds=("am",)), "am")]
        self.assertIn(nxt[0], later, "넘긴 지 오래면 다시 낸다")

    def test_autoplay_am_skips_just_finished_and_remembers(self):
        rows = self.rows()
        recommend.save_am(rows, NOW)
        it = recommend.autoplay_am("3", NOW)
        self.assertIsNotNone(it)
        self.assertNotEqual(it["play"]["am_track"], "3", "방금 끝난 곡은 고르지 않는다")
        it2 = recommend.autoplay_am(None, NOW + 10)
        self.assertNotEqual(it2 and it2["play"]["am_track"], it["play"]["am_track"], "이어 튼 곡은 최근에 들은 것으로 친다")

    def test_snapshot_reads_in_background_only(self):
        fm = amfake.FakeMusic()
        clock = [NOW]
        may = [False]
        snap = recommend.Snapshotter(fm.library_snapshot, lambda: may[0], clock=lambda: clock[0])
        self.assertFalse(snap.tick(), "켠 뒤 FIRST_DELAY 동안은 저절로 읽지 않는다")
        snap.request()
        self.assertFalse(snap.tick(), "읽으면 안 될 때(재생 중 등)는 읽지 않는다")
        self.assertTrue(snap.state()["queued"])
        may[0] = True
        self.assertTrue(snap.tick())
        st = snap.state()
        self.assertEqual((st["count"], st["at"], st["queued"], st["error"]), (len(fm.tracks), NOW, False, None))
        self.assertFalse(snap.tick(), "하루가 지나기 전에는 다시 읽지 않는다")
        clock[0] += recommend.SNAPSHOT_EVERY + 1
        self.assertTrue(snap.tick())
        # 화면의 추천은 앱에 묻지 않는다(요약만 쓴다)
        n = len(fm.calls)
        recommend.build(NOW, books=[], kinds=("am",))
        self.assertEqual(len(fm.calls), n)


class AmSpread(_DB):
    """Apple Music 칸: 특징(작곡가·아티스트·장르) 하나에 두 줄까지, 한 아티스트 두 줄까지, 한 앨범 한 곡."""

    def rows(self):
        rows = [am_row(1, "Seed Fugue", "Seed Performer", "Seed Album", plays=200, fav=True, composer="Arne Holt", genre="Classical"),
                am_row(2, "Brook Seed", "Lina Brook", "Brook Best", plays=30, genre="Folk"),
                am_row(3, "Jazz Seed", "Jazz Seeder", "Seeder Best", plays=12, genre="Jazz")]
        rows += [am_row(10 + i, f"Holt Piece {c}", f"Player {c}", f"Holt Album {c}", composer="Arne Holt", genre="Classical")
                 for i, c in enumerate("ABCDEFGH")]
        rows += [am_row(30 + i, f"Brook Song {i}", "Lina Brook", f"Brook Album {i}", genre="Folk") for i in range(3)]
        rows += [am_row(40 + i, f"Jazz Tune {c}", f"Jazz Other {c}", f"Jazz Album {c}", genre="Jazz") for i, c in enumerate("ABC")]
        return rows

    def test_two_per_feature_then_next(self):
        items = self.items(recommend.build(NOW, am=self.rows(), books=[], kinds=("am",)), "am")
        heads = [it["reason"].split(" 곡을 ")[0].split("의")[0] for it in items]
        self.assertEqual(Counter(heads), Counter({"작곡 Arne Holt": 2, "Lina Brook": 2, "장르 Classical": 2, "장르 Jazz": 2}), heads)
        self.assertEqual(heads[:2], ["작곡 Arne Holt", "작곡 Arne Holt"], "가장 센 까닭이 먼저")
        self.assertEqual(len(items), recommend.PER_LIST)
        self.assertLessEqual(max(Counter(it["artist"] for it in items).values()), recommend.PER_ARTIST)
        holt = [it for it in items if it["reason"].startswith("장르 Classical")]
        self.assertTrue(all(it["title"].startswith("Holt Piece") for it in holt), "작곡가 칸이 차면 같은 곡을 장르 까닭으로")

    def test_one_track_per_album_even_without_album_artist(self):
        rows = [am_row(1, "Seed", "Seed Performer", "Seed Album", plays=50, composer="Arne Holt")]
        rows += [am_row(10 + i, f"Movement {i}", f"Player {i}", "Mixed Album", composer="Arne Holt", album_artist="") for i in range(4)]
        rows += [am_row(20, "Elsewhere", "Player Z", "Other Album", composer="Arne Holt")]
        items = self.items(recommend.build(NOW, am=rows, books=[], kinds=("am",)), "am")
        self.assertEqual(Counter(it["album"] for it in items), Counter({"Mixed Album": 1, "Other Album": 1}))

    def test_spoken_and_video_tracks_are_not_candidates(self):
        rows = [am_row(1, "Seed", "Mira Solvang", "Seed Album", plays=40)]
        titles = ["Commentary on the Fugue", "Interview with the Artist", "Introduction (Spoken)", "Track by Track: Glass Harbour",
                  "작품 해설", "Interviews", "TRACK-BY-TRACK", "인터뷰 1부"]
        rows += [am_row(10 + i, t, "Mira Solvang", f"Talk Album {i}") for i, t in enumerate(titles)]
        rows += [am_row(30, "Introduction and Allegro", "Mira Solvang", "Music Album A"),
                 am_row(31, "Commentarius", "Mira Solvang", "Music Album B")]
        video = am_row(32, "Live Video", "Mira Solvang", "Video Album") | {"video": True}
        recommend.save_am(rows + [video], NOW)
        self.assertNotIn("32", {r["id"] for r in recommend.am_rows()}, "영상은 요약에 넣지 않는다")
        for t in titles:
            self.assertTrue(recommend.spoken(t), t)
        for t in ("Introduction and Allegro", "Commentarius", "Spokane Suite", "대담한 밤", "Interlude"):
            self.assertFalse(recommend.spoken(t), t)
        recommend.PER_ARTIST, keep = 99, recommend.PER_ARTIST
        try:
            got = {it["title"] for it in self.items(recommend.build(NOW, books=[], kinds=("am",)), "am")}
        finally:
            recommend.PER_ARTIST = keep
        self.assertEqual(got, {"Introduction and Allegro", "Commentarius"}, got)

    def test_book_hit_skips_spoken_track(self):
        am = [am_row(50, "Introduction (Spoken)", "Mira Solvang", "Glass Harbour"), am_row(51, "Harbour", "Mira Solvang", "Glass Harbour")]
        d = recommend.build(NOW, am=am, books=books.parse(NOTE, "가상의 음반 산책"), kinds=("book",))
        by = {it["title"]: it for it in self.items(d, "book")}
        self.assertEqual(by["Glass Harbour"]["play"], {"am_track": "51"})

    def test_snapshot_parse_marks_videos(self):
        from app import applemusic
        us, gs = "\x1e", "\x1d"
        cols = [["7001", "7002"], ["Song", "Clip"], ["A", "A"], ["A", "A"], ["Al", "Al"], ["", ""], ["Jazz", "Jazz"], ["3", "1"],
                ["1", "0"], ["100", "100"], ["0", "200"]]
        for vids, want in (("7002", [False, True]), ("", [False, False])):
            raw = gs.join(["1000"] + [us.join(c) for c in cols] + [vids])
            orig = applemusic._ask
            applemusic._ask = lambda *a, **kw: raw
            try:
                got = applemusic.library_snapshot()
            finally:
                applemusic._ask = orig
            self.assertEqual([r["video"] for r in got], want)
            self.assertEqual((got[0]["plays"], got[0]["fav"], got[1]["played"] is not None), (3, True, True))


# ------------------------------------------------------------ 2·3. 내 음반·함께한 연주자

class LibCandidates(_DB):
    def setUp(self):
        super().setUp()
        self.seed = self.album(1, "Seed Album", "Mira Solvang", plays=(12, 8), genre="Jazz")
        self.album(2, "Other Mira", "Mira Solvang", plays=(0, 0))
        recent = self.album(3, "Recent Mira", "Mira Solvang", plays=(0,))
        db.conn().execute("INSERT INTO plays(track_id, played_at) VALUES (?, ?)", (recent[0], NOW - 2 * DAY))
        db.conn().commit()
        self.album(4, "Jazz Neighbour", "Odd Person", plays=(0,), genre="Jazz")
        self.album(5, "Polka Night", "Polka Band", plays=(0,), genre="Polka")
        side = self.album(6, "Brook Trio", "Lina Brook", plays=(1,), genre="Folk")
        self.credit(self.seed[0], "Tomas Vale", "performer")
        self.credit(side[0], "Tomas Vale", "performer")
        self.album(7, "Arne Plays", "Arne Holt", plays=(0,), genre="Classical", composer="Ida Rune")
        self.album(8, "Rune Works", "Big Orchestra", plays=(9, 9), genre="Classical", composer="Ida Rune")

    def test_lib_and_people(self):
        d = recommend.build(NOW, am=[], books=[], kinds=("lib", "people"))
        lib = {it["play"]["album"]: it for it in self.items(d, "lib")}
        ppl = {it["play"]["album"]: it for it in self.items(d, "people")}
        self.assertEqual(lib[2]["reason"], "Mira Solvang — 많이 들은 «Seed Album»(20번)의 아티스트 · 이 음반은 처음")
        self.assertNotIn(3, lib, "최근 14일에 들은 음반은 뺀다")
        self.assertNotIn(1, lib, "많이 들은 음반 자신은 내지 않는다")
        self.assertEqual(lib[7]["reason"], "작곡 Ida Rune — 많이 들은 «Rune Works»(18번)에도 · 이 음반은 처음")
        self.assertTrue(lib[4]["reason"].startswith("장르 Jazz — 많이 들은 «Seed Album»(20번)와 같은 장르"))
        self.assertNotIn(5, lib)
        self.assertEqual(ppl[6]["reason"], "Tomas Vale(연주) — 많이 들은 «Seed Album»(20번)에 참여 · 이 음반은 1번")
        self.assertNotIn(6, lib, "한 음반은 한 칸에만")
        self.assertEqual([it["play"]["album"] for it in self.items(d, "lib")][:2], [2, 7], "아티스트 > 작곡가 > 장르")

    def test_autoplay_local(self):
        ids = recommend.autoplay_local([101, 102], NOW, n=3)
        self.assertEqual(len(ids), 3)
        albums = [db.row("SELECT album_id FROM tracks WHERE id = ?", (i,))["album_id"] for i in ids]
        self.assertNotIn(1, albums, "방금 끝난 대기열의 음반은 넣지 않는다")
        self.assertNotIn(3, albums, "최근에 들은 음반은 넣지 않는다")
        self.assertEqual(len(set(albums)), len(albums), "음반마다 한 곡")
        self.assertEqual(ids[0], 201, "음반의 첫 곡부터")
        again = recommend.autoplay_local([101, 102], NOW + 60, n=3)
        self.assertFalse(set(again) & set(ids), "이어 튼 음반은 최근에 들은 것으로 친다")
        self.assertEqual(recommend.autoplay_local([], NOW, playable=lambda tid: False), [], "틀 수 없는 곡은 넣지 않는다")


# ------------------------------------------------------------ 4. 책이 권한 음반

NOTE = """---
type: 독서요약
title: 가상의 음반 산책 — 요약
---
# 가상의 음반 산책

## 1장

- 쪽: 30

- **Mira Solvang — Glass Harbour** (ECM 1999) — 이 설명은 가져가지 않는다.

### Tomas Vale — North Lights
- 음반: ECM 2101 · 1990년 녹음
- 쪽: 12 (본문 12–14)
- 요약: 이 요약 글도 가져가지 않는다.

### [Sidebar] 더 들을 것
- 추천 음반(40~41쪽): Far Field (ECM 2202) · Unknown Thing (2003)

### Blue Lantern ✅
- 작곡·작사: 누군가 (Lina Brook)
- 추천 녹음: Lina Brook — Lantern Songs (1961) · Arne Holt — Late Lanterns (1975)
- 쪽: 미확인
"""


class Books(_DB):
    def test_parse_keeps_only_references(self):
        got = books.parse(NOTE, "가상의 음반 산책")
        simple = [(e["artist"], e["album"], e["cat"], e["page"], e["song"]) for e in got]
        self.assertEqual(simple, [
            ("Mira Solvang", "Glass Harbour", ["ECM1999"], "30", ""),
            ("Tomas Vale", "North Lights", ["ECM2101"], "12", ""),
            ("", "Far Field", ["ECM2202"], "40~41쪽", ""),
            ("Lina Brook", "Lantern Songs", [], "", "Blue Lantern"),
            ("Arne Holt", "Late Lanterns", [], "", "Blue Lantern"),
        ])
        blob = json.dumps(got, ensure_ascii=False)
        self.assertNotIn("가져가지 않는다", blob, "책의 글은 담지 않는다")
        self.assertEqual({e["book"] for e in got}, {"가상의 음반 산책"})

    def test_catalog_keys(self):
        self.assertEqual(books.catalog_keys("ECM 2030–32"), {"ECM2030", "ECM2031", "ECM2032"})
        self.assertEqual(books.catalog_keys("ECM New Series 1940/41"), {"ECM1940", "ECM1941"})
        self.assertEqual(books.catalog_keys("CK 65122"), {"#CK65122"})
        self.assertEqual(books.catalog_keys("2003"), set())

    def test_shelf_reads_only_book_notes_and_skips_private_folders(self):
        root = self.tmp / "vault"
        (root / "책" / "요약").mkdir(parents=True)
        (root / "책" / "요약" / "산책.md").write_text(NOTE, encoding="utf-8")
        (root / "책" / "요약" / "그냥.md").write_text("---\ntype: 메모\n---\n### A — B\n- 음반: ECM 1001\n", encoding="utf-8")
        private = root / "책" / "요약" / f"{_SKIP_DIRS[1]}"
        private.mkdir()
        (private / "x.md").write_text(NOTE.replace("가상의 음반 산책", "숨은 책"), encoding="utf-8")
        self.assertIsNone(books.safe_folder(root, ""))
        self.assertIsNone(books.safe_folder(root, "../밖"))
        self.assertIsNone(books.safe_folder(root, f"책/{_SKIP_DIRS[0]}"))
        shelf = books.Shelf(books.safe_folder(root, "책/요약"))
        got = shelf.entries(wait=5)
        self.assertEqual({e["book"] for e in got}, {"가상의 음반 산책"})
        self.assertEqual(len(got), 5)

    def test_matching(self):
        self.album(1, "North Lights", "Tomas Vale", plays=(0,), catalog="ECM 2101")
        am = [am_row(50, "Harbour", "Mira Solvang", "Glass Harbour"), am_row(51, "Harbour 2", "Mira Solvang", "Glass Harbour")]
        asked = []

        def apple(artist, album):
            asked.append((artist, album))
            return {"found": True, "url": "https://music.apple.com/us/album/late-lanterns/123"} if album == "Late Lanterns" else None
        got = books.parse(NOTE, "가상의 음반 산책")
        d = recommend.build(NOW, am=am, books=got, kinds=("book",), apple=apple)
        by = {it["title"]: it for it in self.items(d, "book")}
        self.assertEqual(by["North Lights"]["play"], {"album": 1})
        self.assertEqual(by["North Lights"]["reason"], "『가상의 음반 산책』 12쪽 추천 · 내 음반")
        self.assertEqual(by["Glass Harbour"]["play"], {"am_track": "50"})
        self.assertEqual(by["Glass Harbour"]["reason"], "『가상의 음반 산책』 30쪽 추천 · Apple Music 보관함")
        self.assertEqual(by["Late Lanterns"]["play"], {"open": "https://music.apple.com/us/album/late-lanterns/123"})
        self.assertEqual(by["Late Lanterns"]["reason"], "『가상의 음반 산책』 · «Blue Lantern» 추천 녹음 · 보관함에 없음")
        self.assertIsNone(by["Lantern Songs"]["play"])
        self.assertIsNone(by["Far Field"]["play"], "아티스트를 모르는 목록 음반은 찾아 보지 않는다")
        self.assertNotIn(("", "Far Field"), asked)
        self.assertEqual(by["Far Field"]["reason"], "『가상의 음반 산책』 40~41쪽 추천 · 보관함에 없음")
        order = [it["title"] for it in self.items(d, "book")]
        self.assertLess(order.index("North Lights"), order.index("Glass Harbour"), "내 음반 > Apple Music 보관함 > 보관함에 없음")
        self.assertLess(order.index("Glass Harbour"), order.index("Late Lanterns"))


# ------------------------------------------------------------ 같은 음반은 한 번(디스크 폴더·두 곳·두 칸)

class SameAlbum(_DB):
    def test_real_title(self):
        base = recommend.real_title("Quiet Sonatas")
        for t in ("Quiet Sonatas, Disc 2", "Quiet Sonatas (Disc 2)", "Quiet Sonatas CD2", "Quiet Sonatas - CD 2", "Quiet Sonatas [CD 1]",
                  "Quiet Sonatas, Disc 1 of 2", "Quiet Sonatas 디스크 2", "quiet sonatas, disc 3"):
            self.assertEqual(recommend.real_title(t), base, t)
        self.assertNotEqual(recommend.real_title("ABCD2"), recommend.real_title("AB"), "낱말 속 «CD»는 디스크 표시가 아니다")
        self.assertEqual(recommend.real_title("Symphony No. 2"), books.album_norm("Symphony No. 2"))
        self.assertEqual(recommend.real_title("CD 2"), books.album_norm("CD 2"), "제목이 디스크 표시뿐이면 그대로")

    def test_disc_folders_once_in_lib(self):
        self.album(1, "Seed Album", "Mira Solvang", plays=(12, 8))
        self.album(2, "Quiet Sonatas, Disc 1", "Mira Solvang", plays=(0,))
        self.album(3, "Quiet Sonatas, Disc 2", "Mira Solvang", plays=(0,))
        self.album(4, "Seed Album, Disc 2", "Mira Solvang", plays=(0,))      # 많이 들은 음반의 다른 디스크
        got = [it["play"]["album"] for it in self.items(recommend.build(NOW, am=[], books=[], kinds=("lib",)), "lib")]
        self.assertEqual(len({2, 3} & set(got)), 1, got)
        self.assertNotIn(4, got, "많이 들은 음반의 다른 디스크는 덜 들은 음반이 아니다")

    def test_disc_folders_once_in_people(self):
        seed = self.album(1, "Seed Album", "Mira Solvang", plays=(12, 8))
        a = self.album(2, "Duo Record, Disc 1", "Pair Artist", plays=(0,))
        b = self.album(3, "Duo Record (Disc 2)", "Pair Artist", plays=(0,))
        for tid in (seed[0], a[0], b[0]):
            self.credit(tid, "Tomas Vale", "performer")
        got = [it["play"]["album"] for it in self.items(recommend.build(NOW, am=[], books=[], kinds=("people",)), "people")]
        self.assertEqual(len(got), 1, got)

    def test_book_section_claims_first(self):
        """같은 음반이 여러 칸에 맞으면 «책이 권한 음반»이 갖는다(읽은 책이 먼저). 칸의 화면 차례는 그대로다."""
        self.album(1, "Vale Seed", "Tomas Vale", plays=(10,))
        self.album(2, "North Lights, Disc 1", "Tomas Vale", plays=(0,), catalog="ECM 2101")
        self.album(3, "North Lights, Disc 2", "Tomas Vale", plays=(0,), catalog="ECM 2101")
        self.album(4, "Glass Harbour, Disc 1", "Mira Solvang", plays=(0,))
        self.album(5, "Mira Seed", "Mira Solvang", plays=(9,))
        am = [am_row(50, "Harbour", "Mira Solvang", "Glass Harbour (Disc 1)"), am_row(51, "Seed Song", "Mira Solvang", "Seed AM", plays=30),
              am_row(52, "Lantern One", "Arne Holt", "Late Lanterns"), am_row(53, "Holt Seed", "Arne Holt", "Holt Best", plays=20)]
        kinds = ("am", "lib", "book")
        alone = recommend.build(NOW, am=am, books=[], kinds=kinds, mark=False)
        self.assertTrue({"50", "52"} <= {it["play"]["am_track"] for it in self.items(alone, "am")}, "책이 없으면 Apple Music 칸에 나온다")
        lib_alone = [it["play"]["album"] for it in self.items(alone, "lib")]
        self.assertEqual(len({2, 3} & set(lib_alone)), 1, "책이 없으면 내 음반 칸에 나온다")
        self.assertNotIn(4, lib_alone, "Apple Music 에도 있는 음반은 Apple Music 칸이 내 음반 칸보다 먼저 갖는다")

        d = recommend.build(NOW, am=am, books=books.parse(NOTE, "가상의 음반 산책"), kinds=kinds)
        self.assertEqual([s["kind"] for s in d["sections"]], ["am", "lib", "book"], "화면 차례는 그대로")
        am_got = [it["play"]["am_track"] for it in self.items(d, "am")]
        lib_got = [it["play"]["album"] for it in self.items(d, "lib")]
        book = {it["title"]: it for it in self.items(d, "book")}
        # 내 음반에 있는 책 음반(번호로 맞춤, 디스크 폴더 둘) → 책 칸에만
        self.assertEqual(book["North Lights, Disc 1"]["play"], {"album": 2})
        self.assertEqual(book["North Lights, Disc 1"]["reason"], "『가상의 음반 산책』 12쪽 추천 · 내 음반")
        self.assertFalse({2, 3} & set(lib_got), lib_got)
        # 내 음반과 Apple Music 보관함에 다 있는 책 음반(제목 + 아티스트로 맞춤) → 책 칸에만(내 음반으로 튼다)
        self.assertEqual(book["Glass Harbour, Disc 1"]["play"], {"album": 4})
        self.assertEqual(book["Glass Harbour, Disc 1"]["reason"], "『가상의 음반 산책』 30쪽 추천 · 내 음반")
        self.assertNotIn("50", am_got)
        self.assertNotIn(4, lib_got)
        # Apple Music 보관함에만 있는 책 음반 → 책 칸에만
        self.assertEqual(book["Late Lanterns"]["play"], {"am_track": "52"})
        self.assertEqual(book["Late Lanterns"]["reason"], "『가상의 음반 산책』 · «Blue Lantern» 추천 녹음 · Apple Music 보관함")
        self.assertNotIn("52", am_got)
        keys = [it["_album"] for s in d["sections"] for it in s["items"]]
        self.assertEqual(len(keys), len(set(keys)), "한 음반은 한 칸에 한 번")

    def test_autoplay_skips_other_disc_of_finished_album(self):
        self.album(1, "Seed Album", "Mira Solvang", plays=(12, 8))
        self.album(2, "Quiet Sonatas, Disc 1", "Mira Solvang", plays=(0,))
        self.album(3, "Quiet Sonatas, Disc 2", "Mira Solvang", plays=(0,))
        self.album(4, "Other Thing", "Lina Brook", plays=(0,))
        ids = recommend.autoplay_local([201], NOW, n=3)
        self.assertNotIn(301, ids, "방금 끝난 음반의 다음 디스크는 «추천»이 아니다")
        self.assertIn(401, ids)


# ------------------------------------------------------------ 까닭으로 드는 많이 들은 음반(씨앗)은 한 칸에 두 번까지

class SeedSpread(_DB):
    def cited(self, items, seeds):
        return [next(s for s in seeds if f"«{s}»" in it["reason"]) for it in items]

    def test_lib_two_per_seed(self):
        self.album(1, "Big Seed", "Seed Artist A", plays=(60, 40))
        self.album(2, "Small Seed", "Seed Artist B", plays=(10,))
        self.album(3, "Tiny Seed", "Seed Artist C", plays=(5,))
        for i in range(7):
            self.album(10 + i, f"Candidate {i}", f"Other Artist {'ABCDEFG'[i]}", plays=(0,))
        items = self.items(recommend.build(NOW, am=[], books=[], kinds=("lib",)), "lib")
        cited = self.cited(items, ("Big Seed", "Small Seed", "Tiny Seed"))
        self.assertEqual(sorted(Counter(cited).items()), [("Big Seed", 2), ("Small Seed", 2), ("Tiny Seed", 2)], cited)
        self.assertEqual(cited[:2], ["Big Seed", "Big Seed"], "가장 많이 들은 씨앗이 먼저")
        self.assertTrue(all(it["reason"].startswith("장르 Jazz — 많이 들은 ") for it in items))
        self.assertEqual(len(items), 6, "씨앗이 모두 차면 더 넣지 않는다")

    def test_people_two_per_seed(self):
        p1 = self.album(1, "Trio Seed", "Leader One", plays=(50,))
        p2 = self.album(2, "Duo Seed", "Leader Two", plays=(8,))
        side = {i: self.album(10 + i, f"Side Record {i}", f"Band {'ABCDE'[i - 1]}", plays=(0,)) for i in range(1, 6)}
        for tid in (p1[0], side[1][0], side[2][0], side[3][0], side[4][0]):
            self.credit(tid, "Side Person X", "performer")
        for tid in (p2[0], side[3][0], side[4][0], side[5][0]):
            self.credit(tid, "Side Person Y", "performer")
        items = self.items(recommend.build(NOW, am=[], books=[], kinds=("people",)), "people")
        cited = self.cited(items, ("Trio Seed", "Duo Seed"))
        c = Counter(cited)
        self.assertEqual(c["Trio Seed"], 2, cited)
        self.assertGreaterEqual(c["Duo Seed"], 1, cited)
        self.assertLessEqual(c["Duo Seed"], 2, cited)
        self.assertEqual(cited[:2], ["Trio Seed", "Trio Seed"])


# ------------------------------------------------------------ B. 내 음반 대기열이 끝나면

class EndEngine(FakeEngine):
    """FakeEngine + 엔진 notes·last_error. finish(): 엔진이 대기열 끝까지 틀고 스스로 멈춘 것처럼."""

    def __init__(self, durs):
        super().__init__(durs)
        self.notes: list[str] = []
        self.last_error = None

    def c_status(self):
        d = super().c_status()
        d["status"]["notes"] = list(self.notes)
        d["status"]["last_error"] = self.last_error
        return d

    def finish(self, error=None):
        self.i = max(0, len(self.q) - 1)
        self.st, self.held, self.pos = "stopped", False, 0.0
        self.notes.append("대기열 끝")
        self.last_error = error


class QueueEnd(unittest.TestCase):
    def setUp(self):
        tmp = _util.tmpdir(self)
        _util.fresh_db(tmp / "library.db")
        self.paths = []
        for n, name in enumerate("ABCDE", 1):
            p = tmp / f"{name}.flac"
            p.write_bytes(b"")
            self.paths.append(str(p))
            db.conn().execute("INSERT INTO tracks(id, path, title, codec, duration, sample_rate, bit_depth) VALUES (?,?,?,?,?,?,?)",
                              (n, str(p), name, "FLAC", 100.0, 44100, 16))
        db.conn().commit()
        self.eng = EndEngine({p: 100.0 for p in self.paths})
        self.p = Player(self.eng, lambda: "fake-px8", lambda t: None, transitions=Log())
        self.asked = []

        def more(done):
            self.asked.append(list(done))
            return [4, 5]
        self.more = more

    def test_natural_end_adds_and_keeps_playing(self):
        self.p.on_queue_end = self.more
        self.p.play_tracks([1, 2, 3], 2)               # 마지막 곡
        n = len(self.eng.calls)
        self.eng.finish()
        self.p._refresh()
        self.assertEqual(self.asked, [[1, 2, 3]])
        self.assertEqual(self.p.queue, [1, 2, 3, 4, 5])
        self.assertEqual((self.p.current, self.p.want, self.eng.st), (3, "playing", "playing"))
        self.assertEqual(self.eng.cmds(n), ["load"])
        self.assertEqual(self.eng.last("load")["paths"], [self.paths[3]])
        self.assertEqual(self.p.snapshot()["notice"], AUTO_NOTICE)
        self.assertNotIn("volume", self.eng.cmds(), "볼륨은 건드리지 않는다")

    def test_second_end_after_the_engine_cleared_its_notes(self):
        """엔진은 멈췄다가 장치를 새로 잡으면 notes 를 비운다: 두 번째 «대기열 끝»도 1 이지만 새 끝이다(0.5.16)."""
        self.p.on_queue_end = lambda done: self.asked.append(list(done)) or []
        for n in (1, 2):
            self.p.play_tracks([n])
            self.eng.notes = []
            self.p._refresh()                               # 재생 중에 한 번 본다
            self.eng.finish()
            self.p._refresh()
            self.assertEqual(self.p.want, "stopped")
        self.assertEqual(self.asked, [[1], [2]])

    def test_not_after_stop(self):
        self.p.on_queue_end = self.more
        self.p.play_tracks([1, 2, 3], 2)
        self.p.stop()
        self.eng.notes.append("대기열 끝")
        self.p._refresh()
        self.assertEqual(self.asked, [])
        self.assertEqual((self.p.want, self.eng.st), ("stopped", "stopped"))

    def test_not_while_paused(self):
        self.p.on_queue_end = self.more
        self.p.play_tracks([1, 2, 3], 2)
        self.p.toggle()
        self.assertEqual(self.eng.st, "paused")
        self.eng.released, self.eng.held = True, False       # 오래 쉬어 장치를 놓았다
        self.p._refresh()
        self.assertEqual(self.asked, [])
        self.assertEqual(self.eng.st, "paused")

    def test_not_after_engine_error(self):
        self.p.on_queue_end = self.more
        self.p.play_tracks([1, 2, 3], 2)
        self.eng.finish(error="디코더가 멈춤")
        self.p._refresh()
        self.assertEqual(self.asked, [])
        self.assertEqual(self.p.want, "stopped")

    def test_not_when_more_tracks_are_queued(self):
        self.p.on_queue_end = self.more
        self.p.play_tracks([1, 2, 3], 0)
        self.eng.finish()                                   # 다음 곡을 제때 못 넣었다: 대기열의 다음 곡을 다시 넣는다
        self.p._refresh()
        self.assertEqual(self.asked, [])
        self.assertEqual((self.p.current, self.p.queue), (1, [1, 2, 3]))

    def run_end(self, hook):
        self.p.on_queue_end = hook
        self.p.play_tracks([1, 2, 3], 2)
        n = len(self.eng.calls)
        self.eng.finish()
        self.p._refresh()
        return self.eng.cmds(n), list(self.p.queue), self.p.want, self.p.snapshot()["notice"]

    def test_setting_off_is_the_old_behaviour(self):
        old = self.run_end(None)
        self.setUp()
        off = self.run_end(lambda done: [])            # main._queue_end: 설정이 꺼져 있으면 빈 목록
        self.assertEqual(off, old)
        self.assertEqual(old[1:3], ([1, 2, 3], "stopped"))

    def test_unplayable_suggestions_are_dropped(self):
        cmds, queue, want, _ = self.run_end(lambda done: [99])
        self.assertEqual((queue, want), ([1, 2, 3], "stopped"))
        self.assertEqual(cmds, [])


# ------------------------------------------------------------ B. Apple Music 이 끝나면

class AmEnd(unittest.TestCase):
    """가짜 Music 앱(가짜 시계). «Blue in Green»(7003, 337초)을 보관함 곡 하나로 틀고 1초마다 지켜본다."""

    def setUp(self):
        self.t = [0.0]
        clock = lambda: self.t[0]           # noqa: E731
        self.fm = amfake.FakeMusic(clock=clock)
        self.on = [True]
        self.picked = []

        def pick(just):
            self.picked.append(just)
            return {"id": "am:7004", "play": {"am_track": "7004"}, "title": "Part I", "artist": "Someone", "reason": "시험"}

        def start(it):
            self.fm.play("", it["play"]["am_track"])
            return True
        self.w = recommend.EndWatch(self.fm, lambda: self.on[0], pick, start, clock=clock)
        self.fm.play("", "7003")
        self.w.arm()

    def run_to(self, t_end, step=1.0, at=None):
        """t_end 초까지 1초마다 tick. at: {초: 할 일}."""
        started = []
        while self.t[0] < t_end:
            self.t[0] += step
            if at and self.t[0] in at:
                at[self.t[0]]()
            got = self.w.tick()
            if got:
                started.append(got)
        return started

    def plays(self):
        return [c for c in self.fm.calls if c[0] == "play"]

    def test_natural_end_plays_one_recommended_track(self):
        started = self.run_to(345)
        self.assertEqual(started, ["7004"])
        self.assertEqual(self.picked, ["7003"])
        self.assertEqual(self.plays()[-1], ("play", "", "7004", None), "셔플은 건드리지 않는다(None)")
        self.assertEqual((self.fm.volume, self.fm.shuffle, self.fm.repeat), (100, False, "off"), "볼륨·셔플·반복 그대로")
        self.assertIn("추천 곡", self.w.notice_text())
        self.assertTrue(self.w.armed, "이어 튼 곡도 끝나면 다시 잇는다")

    def test_paused_near_end_does_nothing(self):
        started = self.run_to(400, at={330.0: lambda: self.fm.command("pause")})
        self.assertEqual(started, [])
        self.assertEqual(len(self.plays()), 1)

    def test_skipped_in_music_app_midway_does_nothing(self):
        started = self.run_to(400, at={100.0: lambda: self.fm.command("next")})     # 마지막 곡에서 «다음» → 앱이 멈춘다
        self.assertEqual(self.fm.player_state(), "stopped")
        self.assertEqual(started, [])

    def test_control_from_75_near_end_does_nothing(self):
        started = self.run_to(400, at={334.0: self.w.touch})
        self.assertEqual(started, [])

    def test_setting_off_does_nothing(self):
        self.on[0] = False
        n = len(self.fm.calls)
        self.assertEqual(self.run_to(400), [])
        self.assertEqual(self.fm.calls[n:], [], "설정이 꺼져 있으면 앱에 묻지도 않는다")

    def test_other_thing_started_in_music_app(self):
        started = self.run_to(400, at={50.0: lambda: self.fm.play("B1B2C3D4E5F60718")})
        self.assertEqual(started, [])
        self.assertFalse(self.w.armed)

    def test_repeat_on(self):
        self.fm.repeat = "all"
        self.assertEqual(self.run_to(400), [])

    def test_app_quit(self):
        started = self.run_to(400, at={337.0: lambda: setattr(self.fm, "running", False)})
        self.assertEqual(started, [])
        self.assertFalse(self.w.armed)

    def test_not_armed(self):
        self.w.disarm()
        self.assertEqual(self.run_to(400), [])

    def test_start_refused(self):
        self.w.start = lambda it: False                   # 기본 출력이 다르다 등
        self.assertEqual(self.run_to(400), [])
        self.assertFalse(self.w.armed)


# ------------------------------------------------------------ 설정·main 길

class Settings(unittest.TestCase):
    def test_defaults(self):
        from app import config, settings
        self.assertFalse(config.Config().recommend_autoplay, "처음에는 꺼 둔다")
        self.assertEqual(config.Config().books_dir, "")
        keys = {f.key: f for f in settings.FIELDS}
        self.assertEqual((keys["recommend_autoplay"].type, keys["recommend_autoplay"].apply), ("bool", "now"))
        self.assertEqual(keys["books_dir"].check, "relpath")


class MainRoutes(unittest.TestCase):
    def test_main_wiring(self):
        """main 의 길(설정 → 책장 → 추천 → 대기열 끝 → 열기 주소 검사). app.main 은 따로 띄운 파이썬에서 돈다."""
        tmp = _util.tmpdir(self)
        home, vault = tmp / "home", tmp / "vault"
        (vault / "책" / "요약").mkdir(parents=True)
        (vault / "책" / "요약" / "산책.md").write_text(NOTE, encoding="utf-8")
        home.mkdir()
        (home / "config.json").write_text(json.dumps({"vault_root": str(vault), "books_dir": "책/요약", "use_musicbrainz": False,
                                                      "use_wikipedia": False, "use_discogs": False, "use_ecm": False, "use_lyrics": False},
                                                     ensure_ascii=False), encoding="utf-8")
        env = {k: v for k, v in os.environ.items() if not k.startswith("M1975_")}
        env |= {"M1975_HOME": str(home), "M1975_SECRET_STORE": "file", "M1975_FFMPEG": "none", "M1975_ENGINE_FAKE": "1",
                "DESKENGINE_READONLY": "1", "M1975_AM_FAKE": "1", "M1975_COREAUDIO_READONLY": "1", "M1975_NO_ECM": "1", "M1975_NO_PREFILL": "1"}
        p = subprocess.run([_util.PY, str(_util.ROOT / "tests" / "_recommend_cases.py")], cwd=_util.ROOT, env=env,
                           capture_output=True, text=True, timeout=120)
        self.assertEqual(p.returncode, 0, p.stderr[-3000:])
        r = json.loads(p.stdout.strip().splitlines()[-1])
        self.assertNotIn("error", r, r.get("error"))
        self.assertEqual(r, {
            "kinds": ["am", "lib", "people", "book"], "books_on": True, "book_titles": ["Far Field", "Glass Harbour", "Lantern Songs",
                                                                                       "Late Lanterns", "North Lights"],
            "autoplay_default": False, "queue_end_off": [], "queue_end_on": True,
            "autoplay_set": [True, True], "skip_bad": 400, "open_bad": 400, "open_good": True, "asked": []})


if __name__ == "__main__":
    unittest.main()
