"""media·형식 판정(75, 2026-12-16).

75 는 음원을 바꾸지 않고 파일 경로 그대로 재생 엔진에 넘긴다(변환 캐시·prepare·prune_transcode 는 없다).
여기서 보는 것: 엔진이 받는 형식만 «틀 수 있음»인가, 표지 캐시 지우기가 art 폴더 안의 파일만 지우는가,
ffmpeg 찾기(M1975_FFMPEG)·뒷일 낮은 우선순위.
"""
import os
import unittest
from unittest import mock

import _util
from app import media, player


class Playable(unittest.TestCase):
    """엔진(engine/README.md)이 받는 형식: FLAC·ALAC·WAV·AIFF. 나머지는 보관함에 보이되 «이 판에서는 못 틉니다»."""

    def test_engine_formats(self):
        for codec in ("FLAC", "ALAC", "WAV", "AIFF"):
            self.assertIsNone(player.codec_note(codec), codec)

    def test_other_formats_have_a_reason(self):
        for codec, word in (("DSD", "DSD"), ("APE", "APE"), ("WavPack", "WavPack"), ("AAC", "손실 압축"),
                            ("MP3", "손실 압축"), ("OGG", "손실 압축"), ("", "이 형식"), (None, "이 형식")):
            note = player.codec_note(codec)
            self.assertIsNotNone(note, codec)
            self.assertIn(word, note)
            self.assertTrue(note.endswith(player.NOT_THIS_VERSION), note)


class Cache(unittest.TestCase):
    """설정 › 라이브러리 › 캐시: 다시 만들 수 있는 표지 그림만 센다·지운다. 다른 폴더·바로가기·만드는 중인 파일은 두고 간다."""

    def setUp(self):
        self.tmp = _util.tmpdir(self)
        self.cache = self.tmp / "cache"
        art = self.cache / "art"
        art.mkdir(parents=True)
        (art / "a_1_400.jpg").write_bytes(b"x" * 100)
        (art / "b.src").write_bytes(b"y" * 50)
        (art / "c.tmp.jpg").write_bytes(b"z" * 10)            # 만드는 중
        (art / "sub").mkdir()
        (art / "sub" / "keep.jpg").write_bytes(b"k")
        (self.cache / "other").mkdir()
        (self.cache / "other" / "keep.bin").write_bytes(b"k" * 7)
        self.outside = self.tmp / "outside.jpg"
        self.outside.write_bytes(b"o")
        (art / "link.jpg").symlink_to(self.outside)

    def test_usage_counts_art_only(self):
        u = media.cache_usage(self.cache)
        self.assertEqual(list(u), ["art"])
        self.assertEqual((u["art"]["files"], u["art"]["bytes"]), (3, 160))

    def test_clear_keeps_what_is_not_ours(self):
        done = media.clear_cache(self.cache, ("art", "transcode", "nothing"))
        self.assertEqual(list(done), ["art"], "표지 그림 말고는 지우지 않습니다")
        self.assertEqual((done["art"]["files"], done["art"]["bytes"], done["art"]["skipped"]), (2, 150, 1))
        self.assertTrue((self.cache / "art" / "c.tmp.jpg").exists())
        self.assertTrue((self.cache / "art" / "sub" / "keep.jpg").exists())
        self.assertTrue((self.cache / "other" / "keep.bin").exists())
        self.assertTrue((self.cache / "art" / "link.jpg").is_symlink(), "바로가기는 건드리지 않습니다")
        self.assertTrue(self.outside.exists())

    def test_no_folder(self):
        self.assertEqual(media.cache_usage(self.tmp / "없음")["art"]["files"], 0)
        self.assertEqual(media.clear_cache(self.tmp / "없음", ("art",))["art"]["files"], 0)


class Ffmpeg(unittest.TestCase):
    def test_env_overrides(self):
        with mock.patch.dict(os.environ, {"M1975_FFMPEG": "none"}):
            self.assertIsNone(media.ffmpeg_path())
        tmp = _util.tmpdir(self)
        ff = tmp / "ffmpeg"
        ff.write_text("#!/bin/sh\n")
        with mock.patch.dict(os.environ, {"M1975_FFMPEG": str(ff)}):
            self.assertIsNone(media.ffmpeg_path(), "실행할 수 없는 파일은 쓰지 않습니다")
            ff.chmod(0o755)
            self.assertEqual(media.ffmpeg_path(), str(ff))


class LowPriority(unittest.TestCase):
    """뒷일은 효율 코어로: taskpolicy -b 가 있으면 그것, 없으면 nice -n 15. 소리 길에는 쓰지 않는다."""

    def test_wraps_the_command(self):
        with mock.patch.object(media.os.path, "exists", lambda p: p == media.TASKPOLICY):
            self.assertEqual(media.low_priority(["/usr/bin/sips", "-Z", "600"]), [media.TASKPOLICY, "-b", "/usr/bin/sips", "-Z", "600"])
        with mock.patch.object(media.os.path, "exists", lambda p: False):
            self.assertEqual(media.low_priority(["claude", "-p"]), ["/usr/bin/nice", "-n", "15", "claude", "-p"])

    @unittest.skipUnless(os.path.exists(media.TASKPOLICY), "taskpolicy 가 없는 맥")
    def test_runs_the_same_program(self):
        import subprocess
        out = subprocess.run(media.low_priority(["/bin/echo", "75"]), capture_output=True, text=True, timeout=10)
        self.assertEqual((out.returncode, out.stdout), (0, "75\n"))


if __name__ == "__main__":
    unittest.main()
