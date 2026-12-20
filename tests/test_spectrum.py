"""spectrum: 31칸 대역 경계와 저장 파일 머리 형식. ffmpeg 대신 줄 번호로 밝기를 채우는 가짜 프로그램을 쓴다.
75 는 파일 스펙트럼만 있다(실시간 스펙트럼 LIVE_ROWS 는 뺐다).
0.5.4: 대역 20Hz~20kHz(전에는 40Hz~20kHz) · 파일 이름에 배치 표시(-20hz) · 40Hz 시절 파일은 init() 이 지운다."""
import os
import struct
import sys
import time
import unittest
from unittest import mock

import _util
from app import spectrum

FAKE_FFMPEG = f"""#!{sys.executable}
# 시험용 가짜 ffmpeg: showspectrumpic=s=<칸>x<줄> 크기의 회색 그림을 낸다. 줄 r 의 밝기 = r % 256.
import re, sys
m = re.search(r"showspectrumpic=s=(\\d+)x(\\d+)", " ".join(sys.argv))
w, h = int(m.group(1)), int(m.group(2))
sys.stdout.buffer.write(b"".join(bytes([r % 256]) * w for r in range(h)))
"""


class Edges(unittest.TestCase):
    def check(self, rows):
        e = spectrum._edges(rows)
        self.assertEqual(len(e), spectrum.BANDS)
        self.assertEqual(spectrum.BANDS, 31)
        step = 22050 / rows
        hz = lambda row: (rows - 1 - row) * step         # 아래에서 k 번째 줄 = k × step Hz(12-19 사인파로 확인)
        # 칸마다 줄이 하나 이상(빈 칸 없음)
        for top, bottom in e:
            self.assertTrue(0 <= top < bottom <= rows, (top, bottom, rows))
        # 낮은 대역 → 높은 대역: 줄 0 이 22050Hz 라 위로 갈수록(줄 번호가 작을수록) 높다. 위·아래 끝 모두 거꾸로 가지 않는다
        tops, bottoms = [t for t, _ in e], [b for _, b in e]
        self.assertEqual(tops, sorted(tops, reverse=True))
        self.assertEqual(bottoms, sorted(bottoms, reverse=True))
        # 20Hz ~ 20kHz: 가장 낮은 줄은 20Hz 근처(줄 사이 하나 안), 가장 높은 줄은 20kHz 바로 아래
        low, high = hz(e[0][1] - 1), hz(e[-1][0])
        self.assertTrue(20 - step / 2 <= low < 20 + step, low)
        self.assertTrue(20000 - step <= high < 20000, high)
        # 로그 간격 31칸(경계 20 × 1000^(b/31)). 줄 사이보다 넓은 칸은 [lo, hi) 안의 줄만, 좁은 칸은 가운데에 가까운 줄 하나
        for b, (top, bottom) in enumerate(e):
            lo, hi = 20 * 1000 ** (b / 31), 20 * 1000 ** ((b + 1) / 31)
            fs = [hz(r) for r in range(top, bottom)]
            if hi - lo >= step:
                self.assertTrue(all(lo <= f < hi for f in fs), (b, lo, hi, fs))
            else:
                self.assertEqual(len(fs), 1, (b, lo, hi, fs))
                self.assertLess(abs(fs[0] - (lo * hi) ** 0.5), step, (b, lo, hi, fs))
        # 20Hz~20kHz 사이의 줄을 빠뜨리지 않는다
        used = {r for t, bt in e for r in range(t, bt)}
        self.assertEqual(used, set(range(e[-1][0], e[0][1])))
        # 같은 줄을 나눠 쓰는(거친) 칸은 맨 아래(100Hz 밑)에만 있다
        for b in range(len(e) - 1):
            if e[b][0] < e[b + 1][1]:
                self.assertLess(20 * 1000 ** ((b + 2) / 31), 100, (b, e[b], e[b + 1]))
        return e

    def test_file_rows(self):
        e = self.check(spectrum.ROWS)
        self.assertEqual(spectrum.ROWS, 2048)
        # 2048줄(10.8Hz)에서는 25~31Hz 칸과 31~39Hz 칸만 같은 줄(32.3Hz)을 쓴다
        self.assertEqual(e[1], e[2])
        self.assertEqual(len({x for x in e}), 30)

    def test_no_live_part(self):
        self.assertFalse(hasattr(spectrum, "LIVE_ROWS"))


class OldCache(unittest.TestCase):
    """0.5.4: 예전 이름 꼴(«곡-시각-크기.s73», 40Hz~20kHz 배치)만 init() 이 지운다. 새 이름·다른 파일·폴더·바로가기·폴더 밖은 그대로."""

    def test_init_drops_only_old_names(self):
        tmp = _util.tmpdir(self)
        d = tmp / "cache" / "spectrum"
        d.mkdir(parents=True)
        old = ["7-1765000000-123456.s73", "12-1-2.s73", "3--5-10.s73"]
        keep = ["7-1765000000-123456-20hz.s73", "7-1765000000-123456.s73.tmp", "notes.txt", "a-1-2.s73",
                "7-1-2.s73x", "7-1-2-old.s73", "x7-1-2.s73"]
        for n in old + keep:
            (d / n).write_bytes(b"x")
        (d / "9-1-2.s73").mkdir()                        # 이름이 맞아도 폴더는 지우지 않는다
        target = tmp / "target.s73"
        target.write_bytes(b"t")
        (d / "8-1-2.s73").symlink_to(target)             # 바로가기도 지우지 않는다
        outside = tmp / "cache" / "5-1-2.s73"            # spectrum/ 밖
        outside.write_bytes(b"o")
        spectrum.init(tmp / "cache")
        left = sorted(p.name for p in d.iterdir())
        self.assertEqual(left, sorted(keep + ["9-1-2.s73", "8-1-2.s73"]))
        self.assertTrue(target.exists() and outside.exists())
        spectrum.init(tmp / "cache")                     # 다시 켜도 같다
        self.assertEqual(sorted(p.name for p in d.iterdir()), left)

    def test_new_name_is_not_old(self):
        tmp = _util.tmpdir(self)
        spectrum.init(tmp / "cache")
        audio = _util.make_wav(tmp / "a.wav", 0.1)
        name = spectrum._name({"id": 7, "path": str(audio)})
        self.assertTrue(name.startswith("7-") and name.endswith("-20hz.s73"), name)
        self.assertIsNone(spectrum._OLD_NAME.fullmatch(name))
        (tmp / "cache" / "spectrum" / name).write_bytes(b"x")
        spectrum.init(tmp / "cache")                     # 새 이름의 파일은 켤 때 지우지 않는다
        self.assertTrue((tmp / "cache" / "spectrum" / name).exists())


class FileFormat(unittest.TestCase):
    def setUp(self):
        self.tmp = _util.tmpdir(self)
        ff = self.tmp / "ffmpeg"
        ff.write_text(FAKE_FFMPEG, encoding="utf-8")
        ff.chmod(0o755)
        p = mock.patch.dict(os.environ, {"M1975_FFMPEG": str(ff)})
        p.start()
        self.addCleanup(p.stop)
        spectrum.init(self.tmp / "cache")
        self.audio = _util.make_wav(self.tmp / "a.wav", 0.1)

    def test_header_and_body(self):
        dur = 3.3
        track = {"id": 7, "path": str(self.audio), "duration": dur}
        state, _ = spectrum.get(track)
        self.assertEqual(state, "pending")
        t = time.monotonic()
        while True:
            state, path = spectrum.get(track)
            if state != "pending" or time.monotonic() - t > 20:
                break
            time.sleep(0.05)
        self.assertEqual(state, "ready", "가짜 ffmpeg 로 스펙트럼을 만들지 못했습니다")
        data = path.read_bytes()
        self.assertEqual(data[:4], spectrum.MAGIC)
        self.assertEqual(spectrum.MAGIC, b"S73\x01")
        cols, length = struct.unpack("<If", data[4:12])
        self.assertEqual(cols, max(40, min(spectrum.MAX_COLS, int(dur * spectrum.FPS))))
        self.assertAlmostEqual(length, dur, places=4)
        self.assertEqual(len(data), 12 + cols * spectrum.BANDS)
        # 칸마다 31바이트(낮은 대역 → 높은 대역). 각 대역 = 그 대역 줄들의 가장 밝은 값
        want = bytes(max(r % 256 for r in range(top, bottom)) for top, bottom in spectrum._edges())
        self.assertEqual(data[12:12 + 31], want)
        self.assertEqual(data[-31:], want)
        self.assertTrue(path.name.startswith("7-") and path.name.endswith("-20hz.s73"), path.name)

    def test_no_ffmpeg(self):
        with mock.patch.dict(os.environ, {"M1975_FFMPEG": "none"}):
            self.assertEqual(spectrum.get({"id": 1, "path": str(self.audio), "duration": 3})[0], "none")

    def test_too_short_fails_once(self):
        track = {"id": 8, "path": str(self.audio), "duration": 1.0}
        spectrum._make(track, spectrum._name(track))
        self.assertEqual(spectrum.get(track)[0], "none", "길이를 모르는 곡은 다시 계산하지 않습니다")


if __name__ == "__main__":
    unittest.main()
