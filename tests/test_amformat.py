"""Music 이 실제로 내보내는 형식(app/amformat.py, 0.3.1): 시스템 기록 줄 파서, 곡과 줄 짝짓기(find), log 프로세스 관리.

고정 자료는 2026-12-17 이 맥(macOS 26.6)에서 `/usr/bin/log show` 로 읽은 실제 줄이다(곡 식별자 mus:…·stableVariantID 만 바꿈).
읽어 보지 못한 모양(공간 음향 렌더·88.2k·176.4k·로컬 파일)은 지어내지 않는다 — 못 가리는 칸은 None 인지만 본다.
진짜 log 프로세스는 띄우지 않는다(spawn·run 을 가짜로 바꾼다).
"""
from __future__ import annotations

import json
import threading
import time
import unittest

import _util  # noqa: F401  (경로)
from app import amformat
from app.amformat import Watcher, parse

# ---- 실제로 읽은 줄(2026-12-17)
AMP_16_44 = ("play> cm>> mediaFormatinfo '<private>' , songEnhanced, audioCapabilities: 0x0 -> 0x4, 0x0 -> 0x4, asbdFormatID = qlac, "
             "sdFormatID = alac, lossless, asbdNumChannels = 2, sdNumChannels = 2, sdBitDepth = 16 bit, asbdSampleRate = 44.1 kHz, "
             "is not rendering spatial audio")
AMP_24_48 = ("play> cm>> mediaFormatinfo '<private>' , songEnhanced, audioCapabilities: 0x0 -> 0x4, 0x0 -> 0x4, asbdFormatID = qlac, "
             "sdFormatID = alac, lossless, asbdNumChannels = 2, sdNumChannels = 2, sdBitDepth = 24 bit, asbdSampleRate = 48.0 kHz, "
             "is not rendering spatial audio")
AMP_LOSSLESS_NO_SD = ("play> cm>> mediaFormatinfo '<private>' , audioCapabilities: 0x0 -> 0x4, 0x0 -> 0x4, asbdFormatID = qlac, lossless, "
                      "asbdNumChannels = 2, asbdSampleRate = 44.1 kHz, is not rendering spatial audio")
AMP_AAC = ("play> cm>> mediaFormatinfo '<private>' , audioCapabilities: 0x0 -> 0x8, 0x0 -> 0x8, asbdFormatID = qaac, stereo (lossy), "
           "asbdNumChannels = 2, asbdSampleRate = 44.1 kHz, is not rendering spatial audio")


def active(body: str) -> str:
    return f"|2026-12-17 09:21:24.281+0900 mus:XXXXXXXXX 46 x ┃┃┃┃  ╲╭ activeFormat: {body}; stableVariantID: XXXXXXXXX"


ACT_16_44 = active("tier: Lossless; groupID: audio-alac-stereo-44100-16; bitDepth: 16-bit; sampleRate: 44khz; codec: alac; channels: 2; layout: Stereo")
ACT_24_44 = active("tier: Lossless; groupID: audio-alac-stereo-44100-24; bitDepth: 24-bit; sampleRate: 44khz; codec: alac; channels: 2; layout: Stereo")
ACT_24_48 = active("tier: Lossless; groupID: audio-alac-stereo-48000-24; bitDepth: 24-bit; sampleRate: 48khz; codec: alac; channels: 2; layout: Stereo")
ACT_24_96 = active("tier: HighResolutionLossless; groupID: audio-alac-stereo-96000-24; bitDepth: 24-bit; sampleRate: 96khz; codec: alac; "
                   "channels: 2; layout: Stereo")
ACT_24_192 = active("tier: HighResolutionLossless; groupID: audio-alac-stereo-192000-24; bitDepth: 24-bit; sampleRate: 192khz; codec: alac; "
                    "channels: 2; layout: Stereo")
ACT_AAC = active("tier: HighQualityStereo; bitrate: 256kbps; groupID: audio-stereo-256; codec: aac; channels: 2; layout: Stereo")


def pick(f, *keys):
    return tuple(f.get(k) for k in keys)


K = ("lossless", "codec", "bits", "rate", "channels", "spatial")


class Parse(unittest.TestCase):
    def test_ampplay_lines(self):
        self.assertEqual(pick(parse(AMP_16_44), *K), (True, "ALAC", 16, 44100, 2, False))
        self.assertEqual(pick(parse(AMP_24_48), *K), (True, "ALAC", 24, 48000, 2, False))
        self.assertEqual(pick(parse(AMP_LOSSLESS_NO_SD), *K), (True, "ALAC", None, 44100, 2, False))
        self.assertEqual(pick(parse(AMP_AAC), *K), (False, "AAC", None, 44100, 2, False))

    def test_active_lines(self):
        self.assertEqual(pick(parse(ACT_16_44), *K, "tier"), (True, "ALAC", 16, 44100, 2, False, "Lossless"))
        self.assertEqual(pick(parse(ACT_24_44), *K), (True, "ALAC", 24, 44100, 2, False))
        self.assertEqual(pick(parse(ACT_24_48), *K), (True, "ALAC", 24, 48000, 2, False))
        self.assertEqual(pick(parse(ACT_24_96), *K, "tier"), (True, "ALAC", 24, 96000, 2, False, "HighResolutionLossless"))
        self.assertEqual(pick(parse(ACT_24_192), *K), (True, "ALAC", 24, 192000, 2, False))
        self.assertEqual(pick(parse(ACT_AAC), *K, "kbps"), (False, "AAC", None, None, 2, False, 256))

    def test_short_khz_from_group_or_table(self):
        """«44khz» 같은 줄임은 groupID 의 정확한 Hz 가 먼저, 없으면 표로."""
        self.assertEqual(parse(active("tier: Lossless; sampleRate: 44khz; codec: alac"))["rate"], 44100)
        self.assertEqual(parse(active("tier: Lossless; sampleRate: 176khz; codec: alac"))["rate"], 176400)
        self.assertIsNone(parse(active("tier: Lossless; sampleRate: 50khz; codec: alac"))["rate"])

    def test_unknown_shapes_are_unknown(self):
        """읽어 보지 못한 모양은 지어내지 않는다: 모르는 칸은 None."""
        f = parse("play> cm>> mediaFormatinfo '<private>' , asbdFormatID = zzzz, asbdNumChannels = 6, asbdSampleRate = 48.0 kHz")
        self.assertEqual(pick(f, "lossless", "codec", "bits", "rate", "spatial"), (None, None, None, 48000, None))
        self.assertEqual(pick(parse(active("tier: Something; codec: ec3; layout: Atmos")), "lossless", "codec", "spatial"), (None, None, None))
        self.assertIsNone(parse("play> cm>> 다른 줄"))
        self.assertIsNone(parse(""))
        # 공간 음향: 부정형(«is not rendering spatial audio»)만 실제로 읽었다. 긍정형은 이 글 그대로일 때만 참(미확인)
        self.assertTrue(parse(AMP_16_44.replace("is not rendering", "is rendering"))["spatial"])

    def test_no_identifiers_kept(self):
        for line in (AMP_16_44, ACT_16_44):
            f = parse(line)
            self.assertNotIn("XXXXXXXXX", json.dumps(f, ensure_ascii=False))
            self.assertNotIn("private", json.dumps(f, ensure_ascii=False))

    def test_text(self):
        self.assertEqual(amformat.text(parse(ACT_16_44)), "무손실 16bit/44.1k ALAC")
        self.assertEqual(amformat.text(parse(ACT_24_96)), "무손실 24bit/96k ALAC")
        self.assertEqual(amformat.text(parse(ACT_AAC)), "손실 압축 AAC 256kbps")
        self.assertEqual(amformat.text(parse(AMP_AAC)), "손실 압축 44.1k AAC")


class Clock:
    def __init__(self):
        self.t = 500.0

    def __call__(self):
        return self.t


class Find(unittest.TestCase):
    def setUp(self):
        self.c = Clock()
        self.w = Watcher(clock=self.c, wall=lambda: 1_765_000_000.0 + self.c.t, live=False)

    def test_pair_fills_missing(self):
        """두 줄(ampplay·activeFormat)은 0.1초 안에 함께 찍힌다: 마지막 줄의 빈 칸을 짝 줄로 채운다."""
        self.w.feed(100.00, AMP_LOSSLESS_NO_SD)          # 비트 없음
        self.w.feed(100.05, ACT_16_44)
        f = self.w.find(99.0)
        self.assertEqual(pick(f, *K), (True, "ALAC", 16, 44100, 2, False))
        self.assertEqual(f["text"], "무손실 16bit/44.1k ALAC")
        self.assertRegex(f["clock"], r"^\d\d:\d\d:\d\d$")

    def test_latest_in_window_wins(self):
        """곡 첫머리에 손실(AAC)로 시작했다가 1.2초 뒤 무손실로 바뀐 실제 예(12-17 09:01:45): 마지막 것을 쓴다."""
        self.w.feed(200.0, AMP_AAC)
        self.w.feed(201.2, AMP_LOSSLESS_NO_SD)
        self.assertIs(self.w.find(199.0)["lossless"], True)
        self.assertIs(self.w.find(199.0, 200.5)["lossless"], False)
        self.assertIsNone(self.w.find(202.0))           # 창 밖 = 알 수 없음

    def test_pair_not_mixed_across_lossless(self):
        self.w.feed(300.0, ACT_AAC)
        self.w.feed(300.5, AMP_16_44.replace("sdBitDepth = 16 bit, ", ""))
        f = self.w.find(299.0)
        self.assertEqual((f["lossless"], f["kbps"], f["bits"]), (True, None, None))

    def test_dedupe(self):
        self.assertIsNotNone(self.w.feed(10.0, ACT_16_44))
        self.assertIsNone(self.w.feed(10.0, ACT_16_44), "같은 시각·같은 종류(activeFormat 는 실제로 두 번 찍힌다)는 한 번만")
        self.assertEqual(len(self.w.events), 1)

    def test_ndjson(self):
        self.c.t = 1000.0
        wall = 1_765_000_000.0 + 1000.0
        ts = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(wall - 5)) + ".282430" + time.strftime("%z", time.localtime(wall - 5))
        line = json.dumps({"timestamp": ts, "messageType": "Default", "subsystem": "com.apple.Music", "category": "ampplay",
                           "eventMessage": AMP_16_44})
        f = self.w.feed_ndjson(line)
        self.assertAlmostEqual(f["t"], 1000.0 - 5 + 0.28243, places=3)
        self.assertIsNone(self.w.feed_ndjson('Filtering the log data using "process == \\"Music\\""'))
        self.assertIsNone(self.w.feed_ndjson('{"count":6,"finished":1}'))
        self.assertIsNone(self.w.feed_ndjson(json.dumps({"timestamp": ts, "eventMessage": "다른 줄"})))


class FakeProc:
    def __init__(self, lines, hold: threading.Event | None = None):
        self.pid = 4321
        self._lines, self._hold = lines, hold
        self.terminated = False

    @property
    def stdout(self):
        yield from self._lines
        if self._hold:
            self._hold.wait(3)

    def terminate(self):
        self.terminated = True
        if self._hold:
            self._hold.set()

    def wait(self, timeout=None):
        return 0


class Process(unittest.TestCase):
    def wait_until(self, cond, what, timeout=3.0):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if cond():
                return
            time.sleep(0.01)
        self.fail(what)

    def test_spawn_backfill_and_stop(self):
        calls, procs = [], []
        hold = threading.Event()

        def spawn(args):
            calls.append(("spawn", args))
            p = FakeProc([], hold)
            procs.append(p)
            return p

        def run(args):
            calls.append(("run", args))
            return ""
        w = Watcher(spawn=spawn, run=run, retry=0.05)
        w.want(True)
        self.wait_until(lambda: len(calls) >= 2, "log stream 과 채우기")
        self.assertEqual(calls[0][1][:4], ["/usr/bin/log", "stream", "--style", "ndjson"])
        self.assertEqual(calls[0][1][-1], amformat.PREDICATE)
        self.assertEqual(calls[1][1][:4], ["/usr/bin/log", "show", "--last", "20m"])
        self.assertTrue(w.status()["running"])
        w.want(False)
        self.wait_until(lambda: procs[0].terminated, "끄면 log 프로세스를 끈다")
        self.wait_until(lambda: not w.status()["running"], "멈춤")
        self.assertEqual(sum(1 for c in calls if c[0] == "spawn"), 1)

    def test_restart_when_log_dies(self):
        n = []

        def spawn(args):
            n.append(1)
            return FakeProc([])                 # 바로 끝나는 프로세스(죽음)
        w = Watcher(spawn=spawn, run=lambda a: "", retry=0.05)
        w.want(True)
        self.wait_until(lambda: len(n) >= 3, "죽으면 다시 띄운다")
        w.want(False)
        time.sleep(0.15)
        k = len(n)
        time.sleep(0.15)
        self.assertEqual(len(n), k, "끈 뒤에는 다시 띄우지 않는다")

    def test_no_log_binary(self):
        def spawn(args):
            raise FileNotFoundError("/usr/bin/log")
        w = Watcher(spawn=spawn, run=lambda a: "", retry=0.05)
        w.want(True)
        self.wait_until(lambda: (w.status()["error"] or "").startswith("log stream 을 띄우지 못했습니다"), "까닭")
        self.assertIsNone(w.find(0.0))
        w.want(False)

    def test_lines_from_stream(self):
        hold = threading.Event()
        ts = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime()) + ".100000" + time.strftime("%z")
        lines = ['Filtering the log data using "…"\n', json.dumps({"timestamp": ts, "eventMessage": ACT_24_96}) + "\n"]
        w = Watcher(spawn=lambda a: FakeProc(lines, hold), run=lambda a: "", retry=0.05)
        w.want(True)
        self.wait_until(lambda: w.find(time.monotonic() - 10) is not None, "줄을 읽는다")
        self.assertEqual(w.find(time.monotonic() - 10)["text"], "무손실 24bit/96k ALAC")
        w.stop()

    def test_not_live_never_spawns(self):
        w = Watcher(spawn=lambda a: self.fail("띄우면 안 됩니다"), run=lambda a: self.fail("읽으면 안 됩니다"), live=False)
        w.want(True)
        time.sleep(0.05)
        w.want(False)


if __name__ == "__main__":
    unittest.main()
