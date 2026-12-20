"""0.5.0 데이터베이스 이행: 0.4.0 꼴의 library.db(곡 이야기 저장본·재생 기록이 든 것)가 새 판에서 그대로 올라오는가.

0.5.0 은 표 셋(people_ext·people_alias·credits_ext, app/db.py)을 더하기만 한다(CREATE TABLE IF NOT EXISTS). 옛 표는 고치지 않는다.
옛 꼴 DB 는 시험이 임시 폴더에 만든다 — 진짜 DB(~/Library/Application Support/75 streams of music/data/library.db)는 열지 않는다.
옛 꼴 = 지금 SCHEMA 에서 0.5.0 이 덧붙인 절을 뺀 것(0.4.0 의 SCHEMA 와 같다) + 곡 이야기 표(story_cache).
"""
import json
import sqlite3
import time
import unittest

import _util
from app import db, people, scanner, story

NEW_TABLES = {"people_ext", "people_alias", "credits_ext"}
CUT = "-- 사람 묶음·참여 정보(75 0.5.0"


def old_schema() -> str:
    i = db.SCHEMA.index(CUT)
    return db.SCHEMA[:i]


def tables(path) -> set[str]:
    con = sqlite3.connect(path)
    try:
        return {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type IN ('table', 'index')")}
    finally:
        con.close()


class Migration(unittest.TestCase):
    def setUp(self):
        self.tmp = _util.tmpdir(self)
        self.path = self.tmp / "library.db"
        lib = self.tmp / "lib"
        _util.make_wav(lib / "Jazz" / "Keith Jarrett" / "Koln" / "01 Part I.wav", 0.2)
        _util.make_wav(lib / "Jazz" / "Keith Jarrett" / "Koln" / "02 Part II.wav", 0.2, fill=3)
        # 1. 0.4.0 판이 만든 DB: 옛 SCHEMA + story_cache. 훑기·재생 기록·곡 이야기 저장본(옛 Discogs 꼴: v·artists·credits_raw 없음)
        con = sqlite3.connect(self.path)
        con.executescript(old_schema())
        con.executescript(story.SCHEMA)
        con.close()
        self.assertFalse(NEW_TABLES & tables(self.path), "옛 꼴에는 새 표가 없다")
        self._reopen_old()                        # db.init(새 SCHEMA)을 부르지 않고 옛 꼴 그대로 훑고 적는다
        st = scanner.scan(str(lib))
        self.assertIsNone(st["error"])
        c = db.conn()
        tid = db.row("SELECT id FROM tracks ORDER BY path LIMIT 1")["id"]
        aid = db.row("SELECT album_id FROM tracks WHERE id = ?", (tid,))["album_id"]
        c.execute("INSERT INTO plays(track_id, played_at) VALUES (?, ?)", (tid, time.time() - 60))
        c.execute("UPDATE tracks SET play_count = 1 WHERE id = ?", (tid,))
        song = {"title": "01 Part I", "artist": "Keith Jarrett", "album": "Koln", "album_artist": "Keith Jarrett", "year": "",
                "genre": "", "composer": "", "performer": "", "length": 0.2, "source": "1975", "album_id": aid}
        self.key = story.song_key(song)
        rows = [("song", self.key, song),
                ("discogs", self.key, {"found": True, "catnos": [], "track_credits": {"played": [], "made": [["프로듀서", ["Manfred Eicher"]]]}}),
                ("mb", self.key, {"found": False, "why": "없음"}),
                ("lyrics", self.key, {"found": False})]
        rows += [("song", f"k{i}", {"title": f"t{i}"}) for i in range(160)]      # 저장본 168건 남짓(실제 DB 와 비슷한 크기)
        for kind, key, v in rows:
            c.execute("INSERT INTO story_cache(kind, key, value, at) VALUES (?,?,?,?)", (kind, key, json.dumps(v, ensure_ascii=False), 1.0))
        c.commit()
        self.before = self.snapshot()
        self.assertFalse(NEW_TABLES & tables(self.path))

    def _reopen_old(self):
        """db 모듈의 연결을 비우고 옛 꼴 SCHEMA 로만 다시 연다(새 표를 만들지 않게)."""
        with db._cons_lock:
            for c in list(db._cons.values()):
                c.close()
            db._cons.clear()
        db._db_path = self.path

    def snapshot(self) -> dict:
        out = {}
        con = sqlite3.connect(self.path)
        try:
            for t in ("albums", "tracks", "people", "credits", "plays", "library_meta", "story_cache"):
                out[t] = [tuple(r) for r in con.execute(f"SELECT * FROM {t} ORDER BY 1, 2")]
        finally:
            con.close()
        return out

    def test_old_db_comes_up_intact(self):
        # 2. 0.5.0 으로 켠다: db.init(새 SCHEMA) + story.init
        _util.fresh_db(self.path)
        story.init()
        self.assertTrue(NEW_TABLES <= tables(self.path), "새 표가 생긴다")
        self.assertTrue({"people_alias_person", "credits_ext_person", "credits_ext_album"} <= tables(self.path))
        self.assertEqual(self.snapshot(), self.before, "옛 표의 줄은 하나도 바뀌지 않는다(곡 이야기 저장본·재생 기록 그대로)")
        self.assertEqual(len(self.before["story_cache"]), 164)
        self.assertEqual(len(self.before["plays"]), 1)
        # 3. 켤 때 도는 참여 정보 채우기(full_pass): 밖에 묻지 않고 받아 둔 저장본만 옮긴다
        with _util.block_network() as tried:
            r = people.full_pass(log_it=False)
        self.assertEqual(tried, [])
        self.assertEqual((r["songs"], r["rows"]), (1, 1), "옛 Discogs 저장본의 곡 크레딧(프로듀서)도 옮긴다")
        self.assertEqual([(x["name"], x["role"]) for x in db.rows("SELECT name, role FROM credits_ext")], [("Manfred Eicher", "producer")])
        self.assertEqual(self.snapshot(), self.before, "채우기도 옛 표를 고치지 않는다")
        # 4. 다시 켜도(두 번째 init) 그대로 — 새 표의 줄도 지우지 않는다
        _util.fresh_db(self.path)
        story.init()
        self.assertEqual(db.row("SELECT COUNT(*) n FROM credits_ext")["n"], 1)
        self.assertEqual(self.snapshot(), self.before)

    def test_old_discogs_save_is_refetched_only_when_used(self):
        """옛 Discogs 저장본(v 없음)은 곡 이야기가 그 곡을 다시 볼 때만 새 꼴로 다시 받는다 — 켤 때 한꺼번에 받지 않는다."""
        _util.fresh_db(self.path)
        story.init()
        with _util.block_network() as tried:
            people.full_pass(log_it=False)
            people.relink()
        self.assertEqual(tried, [], "켤 때의 일은 밖에 묻지 않는다")
        hit = story._get("discogs", self.key)
        self.assertTrue(hit["found"] and hit.get("v") != story.DG_V, "옛 꼴 그대로 남아 있다(곡을 열면 그때 다시 받는다)")


if __name__ == "__main__":
    unittest.main()
