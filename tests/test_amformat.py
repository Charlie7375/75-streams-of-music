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
from app.amformat import Tracker, Watcher, parse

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


# ---- 0.5.9(2026-12-21 의 줄)
AMP_24_96 = ("play> cm>> mediaFormatinfo '<private>' , songEnhanced, audioCapabilities: 0x0 -> 0x10, 0x0 -> 0x10, asbdFormatID = qlac, "
             "sdFormatID = alac, high res lossless, asbdNumChannels = 2, sdNumChannels = 2, sdBitDepth = 24 bit, asbdSampleRate = 96.0 kHz, "
             "is not rendering spatial audio")
# AAC 로 먼저 열었다 무손실로 바꾸는 순간의 줄: 레이트 칸은 아직 AAC 의 것이다. 짝인 activeFormat 줄은 96k
AMP_TURN = AMP_24_96.replace("asbdFormatID = qlac", "asbdFormatID = qaac").replace("96.0 kHz", "48.0 kHz")


class Log:
    """Music 이 찍는 줄을 실제 모양으로 넣는다. item 은 곡 번호, at 은 시각(초). mark 는 재생기의 상태 표시(🟩 재생 중·⬜️ 멈춤)."""
    Q = "75928"

    def __init__(self, w: Watcher):
        self.w = w

    def _pe(self, t, body, mark="🟩"):
        self.w.feed(t, f"|2026-12-21 13:56:00.000+0900 mus:XXXXXXXXX 46 {mark} ┃┃┃{body}", via="stream")

    def begin(self, t, item, title, pid=None):
        """ITEM BEGIN 묶음: 번호 → 제목 → 길이 → 식별자(persistentID 는 부호 있는 수). 앞에 플레이리스트의 title 줄이 먼저 온다."""
        self._pe(t, "   ╲╭ title: 어느 플레이리스트")
        self._pe(t, f"┎── ITEM BEGIN                 {self.Q} {item}")
        self._pe(t, f"┃   ╲╭ title: {title}")
        self._pe(t, "┃    │ duration: 4:15.65")
        if pid is not None:
            n = int(pid, 16)
            self._pe(t, f'┃    ╰ identifiers: (databaseID="-7000000000000000001" personID="1000000000" persistentID={n - (1 << 64) if n >> 63 else n} '
                        "storeAdamID=1000000000)")

    def config(self, t, item):
        self._pe(t, f"┃┠─ ITEM CONFIG BEGIN          {self.Q} {item}")

    def queued(self, t, item, title):
        self.w.feed(t, f"[PSYNC:XXXXXXXXX:IT-75927] queueItemForContentItemID:{self.Q}::{item} allowReuse:YES | receive queue item [] "
                       f"item=<ITMPAVItem: 0x7a8d2dbb80> ({self.Q}::{item}) {title}", via="stream")

    def line(self, t, item, act, amp=None, mark="🟩"):
        """형식 한 쌍: ampplay(4ms 앞) → AUDIO CHANGE 번호 → activeFormat. 뒤의 둘은 두 번 찍힌다."""
        if amp:
            self.w.feed(t - 0.004, amp, via="stream")
        for _ in range(2):
            self._pe(t, f"┃┠─ AUDIO CHANGE               {self.Q} {item}", mark)
            self.w.feed(t, act.replace(" 46 x ", f" 46 {mark} "), via="stream")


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

    def test_high_res_lossless(self):
        """0.5.9: «high res lossless» 도 무손실이다(전에는 모름으로 읽어, 짝 줄이 올 때까지 곧바로 맞추지 못했다)."""
        self.assertEqual(pick(parse(AMP_24_96), *K), (True, "ALAC", 24, 96000, 2, False))

    def test_state_mark_is_not_read(self):
        """줄의 색 표시는 재생기의 상태(재생 중·기다리는 중·멈춤)다. 어느 표시든 같은 형식으로 읽는다."""
        want = pick(parse(ACT_24_96), *K)
        for m in ("⬜️", "⬜", "⬜️┃┃┃┃┃", "🟩", "🟧", "🟥┃┃"):
            self.assertEqual(pick(parse(ACT_24_96.replace(" 46 x ", f" 46 {m} ")), *K), want, m)

    def test_rate_of_the_turning_line(self):
        """asbd 는 아직 AAC, sd 는 무손실인 줄의 레이트 칸(48k)은 앞 AAC 의 것이다 — 모름으로 두고 짝 줄(96k)에서 채운다."""
        f = parse(AMP_TURN)
        self.assertEqual(pick(f, "lossless", "codec", "bits", "rate"), (True, "ALAC", 24, None))
        w = Watcher(live=False)
        w.feed(59.202, AMP_TURN)
        w.feed(59.204, ACT_24_96)
        self.assertEqual(w.find(0)["rate"], 96000)

    def test_item_lines(self):
        """곡 번호 줄(0.5.9): AUDIO CHANGE·ITEM BEGIN·ITEM CONFIG BEGIN·receive queue item·title·identifiers."""
        m = amformat.mark
        self.assertEqual(m("|2026-12-21 13:56:50.179+0900 mus:X 46 ⬜️ ┃┃┃┠─ AUDIO CHANGE   75928 76198"), {"kind": "change", "item": "75928:76198"})
        self.assertEqual(m("… ITEM BEGIN                 75928 76728"), {"kind": "begin", "item": "75928:76728"})
        self.assertEqual(m("… ITEM CONFIG BEGIN          75928 76198"), {"kind": "config", "item": "75928:76198"})
        self.assertEqual(m("[PSYNC:X:IT-1] queueItemForContentItemID:75928::76198 allowReuse:YES | receive queue item [] "
                           "item=<ITMPAVItem: 0x7a8d2dbb80> (75928::76198) Rain (Live)"),
                         {"kind": "queued", "item": "75928:76198", "title": "Rain (Live)"})
        self.assertEqual(m('… ╰ identifiers: (databaseID="-73" personID="13" persistentID=-1 storeAdamID=1)'),
                         {"kind": "ids", "pid": "FFFFFFFFFFFFFFFF"}, "부호 있는 수 → AppleScript 의 persistent ID")
        self.assertEqual(m("… ╰ identifiers: (persistentID=4660)")["pid"], "0000000000001234")
        self.assertEqual(m("…   ╲╭ title: Lush Life: I. Allegro"), {"kind": "title", "title": "Lush Life: I. Allegro"})
        for x in ("", None, "… ITEM END   75928 76728", "… ITEM TRANSITION SETUP      76990 => 77018", "receive queue item [] item=(null)"):
            self.assertIsNone(m(x), x)

    def test_same_title(self):
        eq = amformat.same_title
        self.assertTrue(eq("Lush Life", "lush  life "))
        self.assertTrue(eq("\u1112\u1161\u11ab", "\ud55c"), "자모로 풀린 한글(NFD)과 붙은 한글(NFC)은 같다")
        self.assertTrue(eq("Symphony No. 5 in D Minor, Op. 4…", "Symphony No. 5 in D Minor, Op. 47: IV. Allegro non troppo"))
        long = "Violin Sonata No. 2 in A Minor, BWV 1003: IV. Allegro (Arr. for Mandolin by the Artist)"
        self.assertTrue(eq(long, long[:64]), "60자가 넘는 앞토막은 잘린 제목으로 본다")
        self.assertFalse(eq("Intro", "Intro (Live)"), "짧은 제목은 앞부분만 같다고 같은 곡으로 보지 않는다")
        self.assertFalse(eq("", ""))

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


class Numbered(unittest.TestCase):
    """0.5.9: 줄의 임자를 곡 번호로 가른다. 줄·시각은 2026-12-21 실제 기록의 차례다(제목은 바꿈)."""

    def setUp(self):
        self.now = 1e6
        self.w = Watcher(clock=lambda: self.now, wall=lambda: self.now, live=False)
        self.g, self.tr = Log(self.w), Tracker(self.w)

    def own(self, hi=1e6):
        return self.tr.own(self.tr.cur["start"] - 3.0, hi)          # amdirect 와 같은 창(곡 시작 3초 전부터)

    def now_is(self, sid, title, start, pid=""):
        self.tr.begin(sid, start, {"title": title, "pid": pid})

    def test_number_comes_from_the_line_before(self):
        """activeFormat 줄의 임자는 바로 앞, 같은 시각의 AUDIO CHANGE 줄. ampplay 줄은 0.25초 안의 짝에서 물려받는다."""
        self.g.line(48.962, 76728, ACT_16_44, AMP_16_44)
        self.g.line(50.179, 76198, ACT_24_96, AMP_24_96, mark="⬜️")
        self.assertEqual([self.w._owner(i) for i in range(4)], [("75928:76728", "num")] * 2 + [("75928:76198", "num")] * 2)
        self.w.feed(60.0, "… AUDIO CHANGE   75928 1", via="backfill")
        self.w.feed(60.0, ACT_16_44, via="stream")
        self.assertIsNone(self.w.events[-1]["item"], "읽는 곳이 다르면(채우기·log stream) 앞줄이 아니다")

    def test_line_of_the_next_song_right_after_the_start(self):
        """건너뛴 곡의 줄(44.1k) 뒤 1.2초에 다음 곡을 열며 찍힌 줄(96k)은 표시가 무엇이든 지금 곡의 것이 아니다.
        그 곡이 시작하면(줄이 다시 찍히지 않는다) 그 줄을 쓴다."""
        for mark in ("🟩", "⬜️"):
            with self.subTest(mark=mark):
                self.setUp()
                self.g.begin(47.955, 76728, "Rain")
                self.now_is("71", "Rain", 48.0)
                self.g.line(48.962, 76728, ACT_16_44, AMP_16_44)
                self.g.queued(49.70, 76198, "Lush Life")
                self.g.line(50.179, 76198, ACT_24_96, AMP_24_96, mark=mark)
                self.assertEqual((self.own()["rate"], self.own()["how"]), (44100, "num"))
                self.assertEqual(self.tr.upcoming()["title"], "Lush Life")
                self.g.begin(65.060, 76198, "Lush Life")
                self.now_is("72", "Lush Life", 65.1)
                self.assertEqual(self.own()["rate"], 96000)

    def test_known_before_the_begin_line_comes(self):
        """앱은 새 곡을 알렸는데 ITEM BEGIN 줄은 아직이다: 앞 곡이 도는 동안 받아 둔 «다음 곡»의 제목이 이 곡이면 그 번호로 본다."""
        self.g.begin(10.0, 1, "Rain")
        self.now_is("71", "Rain", 10.1)
        self.g.queued(12.0, 2, "Lush Life")
        self.g.line(12.5, 2, ACT_24_96, AMP_24_96)
        self.now_is("72", "Lush Life", 300.0)
        self.w.feed(300.9, AMP_LOSSLESS_NO_SD)                      # 그다음 곡을 여는 짝 없는 줄(44.1k)
        self.assertEqual((self.own()["rate"], self.own()["how"]), (96000, "num"))
        self.now_is("73", "Trilly", 400.0)                          # 받아 둔 곡이 아닌 곡이 나왔다
        self.assertIsNone(self.tr.cur["hint"])

    def test_skipped_while_paused(self):
        """일시정지한 채 넘긴 곡의 줄은 자기 것이어도 ⬜️(멈춤)로 찍힌다. 한참 뒤에 틀어도 그 줄을 쓴다."""
        self.g.begin(20.082, 83784, "Trilly")
        self.g.line(21.008, 83784, ACT_24_96, AMP_24_96, mark="⬜️")
        self.now_is("71", "Trilly", 80.0)
        self.assertEqual(self.own()["rate"], 96000)

    def test_lone_line(self):
        """번호 없는 줄: 다른 곡을 막 연 때의 것이면 그 곡의 것. 여는 줄을 못 봤어도 번호 붙은 줄이 이긴다. 지금 곡에 다른 줄이 없으면 그 줄을 쓴다."""
        for config in (True, False):
            with self.subTest(config=config):
                self.setUp()
                self.g.begin(100.0, 1, "Rain")
                self.g.line(104.0, 2, ACT_24_96, AMP_24_96)
                self.g.begin(218.0, 2, "Lush Life")
                if config:
                    self.g.config(218.52, 3)
                self.w.feed(218.888, AMP_LOSSLESS_NO_SD)
                self.now_is("71", "Lush Life", 218.1)
                self.assertEqual(self.own()["rate"], 96000)
        self.setUp()
        self.g.begin(200.0, 5, "Rain")
        self.w.feed(200.7, AMP_LOSSLESS_NO_SD)
        self.now_is("71", "Rain", 200.1)
        self.assertEqual(self.own()["rate"], 44100, "그 줄뿐이면 그 줄")
        self.w.feed(260.0, AMP_24_96)
        self.assertEqual(self.own()["rate"], 44100, "번호를 아는 곡에서 한참 뒤에 온 임자 모를 줄은 쓰지 않는다")

    def test_lossless_after_lossy(self):
        """곡 첫머리의 AAC 줄 뒤에 같은 번호의 무손실 줄이 온다(실제 다섯 곡 모두 이 차례): 마지막 줄."""
        self.g.begin(10.0, 1, "Rain")
        self.now_is("71", "Rain", 10.0)
        self.g.line(10.9, 1, ACT_AAC, AMP_AAC)
        self.assertEqual(pick(self.own(), "lossless", "rate", "kbps", "text"), (False, 44100, 256, "손실 압축 44.1k AAC 256kbps"))
        self.g.line(12.4, 1, ACT_24_96, AMP_TURN)
        self.assertEqual(pick(self.own(), "lossless", "rate", "bits", "text"), (True, 96000, 24, "무손실 24bit/96k ALAC"))

    def test_same_title_songs(self):
        """제목이 같은 곡이 이어진다. persistent ID 가 있으면 그것으로, 없으면 시작 시각과 «이미 다른 곡에 매어 둔 번호»로 가른다."""
        for pids in (("00000000000000AA", "F0000000000000BB"), ("", "")):
            with self.subTest(pid=bool(pids[0])):
                self.setUp()
                self.g.begin(100.0, 1, "Autumn Leaves", pids[0] or None)
                self.g.line(101.0, 1, ACT_16_44, AMP_16_44)
                self.now_is("71", "Autumn Leaves", 100.1, pids[0])
                self.assertEqual(self.own()["rate"], 44100)
                self.g.line(103.0, 2, ACT_24_96, AMP_24_96)
                self.now_is("72", "Autumn Leaves", 400.1, pids[1])
                self.assertNotEqual((self.own() or {}).get("rate"), 44100, "앞 곡(제목이 같다)의 줄을 가져오지 않는다")
                self.g.begin(400.0, 2, "Autumn Leaves", pids[1] or None)
                self.assertEqual(self.own()["rate"], 96000)

    def test_numbers_repeat_after_music_restarts(self):
        self.g.begin(100.0, 5, "Rain", "000000000000000A")
        self.g.line(101.0, 5, ACT_24_96)
        self.g.begin(8000.0, 5, "Lush Life", "000000000000000B")
        self.assertIsNone(self.w.of_item("75928:5"))
        self.assertEqual(self.w.locate("9", "Lush Life", "000000000000000B", 8000.0, 8000.0), "75928:5")

    def test_other_songs_line_is_told_once(self):
        self.g.begin(100.0, 1, "Rain")
        self.g.line(101.0, 2, ACT_24_96, AMP_24_96)
        self.now_is("71", "Rain", 100.0)
        with self.assertLogs("1975.amformat", "INFO") as cm:
            self.assertIsNone(self.own())
            self.assertIsNone(self.own())
        self.assertEqual(len(cm.output), 1, cm.output)
        self.assertRegex(cm.output[0], r"Music 기록 무손실 24bit/96k ALAC\(\d\d:\d\d:\d\d, 곡 번호 75928:2\) — 번호가 다른 곡의 줄이라 지금 곡 형식으로 쓰지 않음")

    def test_time_on_the_line(self):
        """PlaybackEvents 줄은 새로 틀 때 몇 초 모아 두었다 한꺼번에 나온다 — 줄 머리에 적힌 시각을 쓴다."""
        w = Watcher(clock=lambda: 1000.0, wall=lambda: 1_797_000_000.0, live=False)
        stamp = lambda back: time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(1_797_000_000.0 - back)) + ".500" + time.strftime("%z")
        body = ACT_24_96.split(" ", 2)[2]
        for back, t in ((5, 995.5), (500, 998.5)):                 # 터무니없이 먼 시각은 믿지 않고 log 의 시각을 쓴다
            f = w.feed_ndjson(json.dumps({"timestamp": stamp(2), "eventMessage": f"|{stamp(back)} {body}"}))
            self.assertAlmostEqual(f["t"], t, places=3)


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
