"""앨범 표지 미리 만들기(app/artfill.py, 0.5.9). 임시 데이터베이스와 작은 그림만 쓴다. 줄이는 일(sips)은 진짜로 한 번, 나머지는 흉내."""
import base64
import os
import threading
import time
import unittest
from unittest import mock

import _util
from app import artfill, db, media, story

PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")


class Fill(unittest.TestCase):
    def setUp(self):
        self.tmp = _util.tmpdir(self)
        _util.fresh_db(self.tmp / "library.db")
        self.cache = self.tmp / "cache"
        self.lib = self.tmp / "lib"
        self.lib.mkdir()
        self.quiet, self.busy, self.gone = 0.0, False, False
        for k, v in (("_cache_dir", lambda: self.cache), ("_quiet", lambda: self.quiet), ("_busy", lambda: self.busy),
                     ("_playing", lambda: False), ("_no_disk", lambda: self.gone), ("PAUSE", 0.0), ("PLAYING", 0.0), ("NO_DISK", 0.02)):
            p = mock.patch.object(artfill, k, v)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.object(media, "_asked_at", 0.0)
        p.start()
        self.addCleanup(p.stop)
        self.made: list[str] = []

    def covers(self, *names):
        con = db.conn()
        for i, n in enumerate(names, 1):
            src = n if n.startswith("/") else str(self.lib / n)
            if not n.startswith("/"):
                (self.lib / n).write_bytes(PNG)
            con.execute("INSERT INTO albums(id, key, title, album_artist, cover, added_at) VALUES (?,?,?,?,?,?)", (i, f"k{i}", n, "a", src, 1000 - i))
        con.commit()

    def fake_image(self):
        """줄이는 일만 흉내: 원본이 있으면 자리에 파일을 둔다."""
        def image(src, size, cache_dir):
            out = media._out_path(src, size, cache_dir)
            if out is None:
                return None
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(b"jpg")
            self.made.append((os.path.basename(src), size))
            return out
        p = mock.patch.object(media, "image", image)
        p.start()
        self.addCleanup(p.stop)

    def run_fill(self):
        t = threading.Thread(target=artfill.fill, daemon=True)
        t.start()
        return t

    def test_real_resize_then_nothing_left(self):
        self.covers("a.png")
        self.assertEqual(artfill.fill(), {"total": 1, "made": 1, "failed": 0})
        out = list((self.cache / "art").glob("*_400.jpg"))
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0].read_bytes()[:2], b"\xff\xd8")
        self.assertEqual(artfill.fill()["total"], 0, "이미 만든 것은 다시 만들지 않는다")

    def test_size_the_screen_asks(self):
        """앨범 목록·카드가 부르는 크기와 같아야 뜻이 있다(web/app.js artUrl 의 기본값)."""
        js = (_util.ROOT / "web" / "app.js").read_text(encoding="utf-8")
        self.assertIn(f"const artUrl = (id, size = {artfill.SIZE}) =>", js)

    def test_resumes_after_restart(self):
        """세 장 가운데 하나를 이미 만들었다(서버를 껐다 켰다): 남은 둘만, 최근에 넣은 앨범부터."""
        self.covers("a.png", "b.png", "c.png")
        self.fake_image()
        media.image(str(self.lib / "b.png"), 400, self.cache)
        self.made.clear()
        self.assertEqual(artfill.fill(), {"total": 2, "made": 2, "failed": 0})
        self.assertEqual(self.made, [("a.png", 400), ("c.png", 400)])

    def test_missing_files_are_skipped(self):
        self.covers("/없는/자리/x.png", "a.png")
        (self.lib / "b.png").write_bytes("그림이 아님".encode())
        db.conn().execute("INSERT INTO albums(id, key, title, album_artist, cover) VALUES (9, 'k9', 'b', 'a', ?)", (str(self.lib / "b.png"),))
        db.conn().commit()
        self.assertEqual(artfill.fill(), {"total": 3, "made": 1, "failed": 2})
        self.assertFalse(artfill.state["running"])

    def test_waits_for_sound_and_screen(self):
        """곡이 막 시작한 조용한 시간·레이트 바꾸는 중·화면이 표지나 곡 정보를 부르는 중에는 한 장도 만들지 않는다."""
        self.covers("a.png")
        self.fake_image()
        self.assertTrue(artfill._ready())
        self.quiet = 3.0
        self.assertFalse(artfill._ready())
        self.quiet, self.busy = 0.0, True
        self.assertFalse(artfill._ready())
        self.busy = False
        with media.asking():
            self.assertFalse(artfill._ready())
        self.assertFalse(artfill._ready(), "마지막 요청 뒤 잠깐은 화면이 더 부를 수 있다")
        media._asked_at = time.monotonic() - media.ASKED - 1
        self.assertTrue(artfill._ready())
        with mock.patch.object(story, "_fg", 1):
            self.assertFalse(artfill._ready())
            t = self.run_fill()
            time.sleep(0.3)
            self.assertEqual(self.made, [])
        t.join(5)
        self.assertEqual(self.made, [("a.png", 400)])

    def test_disk_gone_then_back(self):
        """외장 디스크가 빠져 있으면 기다렸다가 이어서 한다. 못 만든 것으로 세지 않는다."""
        self.covers("a.png", "b.png")
        self.fake_image()
        self.gone = True
        t = self.run_fill()
        time.sleep(0.2)
        self.assertEqual((self.made, artfill.state["failed"]), ([], 0))
        self.gone = False
        t.join(5)
        self.assertEqual((len(self.made), artfill.state["failed"]), (2, 0))


if __name__ == "__main__":
    unittest.main()
