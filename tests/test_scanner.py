"""scanner: 사라진 곡을 지울 때 들은 기록을 지키는가(2026-12-14 고친 것들) · 앨범 «추가됨»(0.5.1) · WAV·AIFF(0.5.2)·DSF·DFF(0.5.3) 태그.
임시 음원 폴더(작은 WAV·AIFF·DSF·DFF)와 임시 데이터베이스만 쓴다."""
import json
import os
import shutil
import sqlite3
import struct
import time
import unittest
import wave
from unittest import mock

import mutagen
from mutagen.aiff import AIFF
from mutagen.dsf import _DSFID3
from mutagen.id3 import APIC, ID3, TALB, TCOM, TCON, TDRC, TIT2, TPE1, TPE2, TPOS, TRCK, TXXX
from mutagen.wave import WAVE

import _util
from app import db, media, scanner


class ScanPlays(unittest.TestCase):
    def setUp(self):
        self.tmp = _util.tmpdir(self)
        self.lib = self.tmp / "lib"
        (self.tmp / "data").mkdir()
        _util.fresh_db(self.tmp / "data" / "library.db")
        self.removed_log = self.tmp / "data" / "removed_plays.jsonl"

    # ---- 도우미
    def scan(self, expect_error=False):
        st = scanner.scan(str(self.lib))
        if expect_error:
            self.assertTrue(st["error"], "훑기가 멈춰야 합니다")
        else:
            self.assertIsNone(st["error"], st["error"])
        return st

    def track(self, path):
        return db.row("SELECT * FROM tracks WHERE path = ?", (str(path),))

    def play(self, path, times=1):
        t = self.track(path)
        con = db.conn()
        for n in range(times):
            at = time.time() - 100 + n
            con.execute("INSERT INTO plays(track_id, played_at) VALUES (?, ?)", (t["id"], at))
            con.execute("UPDATE tracks SET play_count = play_count + 1, last_played = ? WHERE id = ?", (at, t["id"]))
        con.commit()
        return t["id"]

    def plays_of(self, tid):
        return db.rows("SELECT * FROM plays WHERE track_id = ?", (tid,))

    def album(self, name):
        return self.lib / "Jazz" / "Keith Jarrett" / name

    # ---- 시험
    def test_renamed_folder_carries_plays(self):
        a = _util.make_wav(self.album("Album A") / "01 Part I.wav", 0.2, fill=1)
        _util.make_wav(self.album("Album B") / "01 Other.wav", 0.3)
        self.scan()
        old_id = self.play(a, times=2)
        self.album("Album A").rename(self.album("Album A (1975)"))
        st = self.scan()
        self.assertIsNone(self.track(a))
        new = self.track(self.album("Album A (1975)") / "01 Part I.wav")
        self.assertIsNotNone(new)
        self.assertNotEqual(new["id"], old_id)
        self.assertEqual(new["play_count"], 2)
        self.assertIsNotNone(new["last_played"])
        self.assertEqual(len(self.plays_of(new["id"])), 2)
        self.assertEqual(st["removed"], 1)
        self.assertFalse(self.removed_log.exists(), "옮긴 곡은 «지운 곡 기록»에 남지 않아야 합니다")

    def test_ambiguous_rename_not_carried(self):
        # 이름·크기가 같은 곡이 둘씩 사라지고 생기면 어느 것이 어느 것인지 모른다 — 옮기지 않고 기록에 남긴다
        a1 = _util.make_wav(self.album("A1") / "01.wav", 0.2)
        a2 = _util.make_wav(self.album("A2") / "01.wav", 0.2)
        self.scan()
        self.play(a1)
        self.play(a2)
        self.album("A1").rename(self.album("A1 new"))
        self.album("A2").rename(self.album("A2 new"))
        self.scan()
        for p in (self.album("A1 new") / "01.wav", self.album("A2 new") / "01.wav"):
            self.assertEqual(self.track(p)["play_count"], 0)
        lines = self.removed_log.read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 2)

    @unittest.skipIf(os.geteuid() == 0, "root 는 권한 없는 폴더도 연다")
    def test_unreadable_folder_keeps_tracks(self):
        _util.make_wav(self.album("Album A") / "01.wav", 0.2)
        b = _util.make_wav(self.album("Album B") / "01 B.wav", 0.3)
        self.scan()
        tid = self.play(b)
        self.album("Album B").chmod(0)
        self.addCleanup(self.album("Album B").chmod, 0o755)
        st = self.scan()
        t = self.track(b)
        self.assertIsNotNone(t, "열지 못한 폴더 아래 곡을 지웠습니다")
        self.assertEqual((t["id"], t["play_count"]), (tid, 1))
        self.assertEqual(len(self.plays_of(tid)), 1)
        self.assertEqual(st["removed"], 0)
        self.assertGreaterEqual(st["skipped_total"], 1)
        self.assertTrue(any(s["path"].endswith("Album B") and "폴더를 열지 못했습니다" in s["reason"]
                            for s in scanner.STATE.skipped), scanner.STATE.skipped)
        self.assertFalse(self.removed_log.exists())

    def test_no_audio_found_keeps_list(self):
        a = _util.make_wav(self.album("Album A") / "01.wav", 0.2)
        self.scan()
        tid = self.play(a)
        shutil.rmtree(self.lib / "Jazz")           # 폴더는 있는데(하드가 덜 붙음 흉내) 음원이 하나도 없다
        self.assertTrue(self.lib.is_dir())
        with self.assertRaises(RuntimeError):
            scanner._scan(str(self.lib), False)
        st = self.scan(expect_error=True)
        self.assertTrue(st["error"].startswith("RuntimeError"), st["error"])
        t = self.track(a)
        self.assertIsNotNone(t)
        self.assertEqual((t["id"], t["play_count"]), (tid, 1))
        self.assertEqual(db.row("SELECT COUNT(*) n FROM albums")["n"], 1)

    def test_missing_root_keeps_list(self):
        a = _util.make_wav(self.album("Album A") / "01.wav", 0.2)
        self.scan()
        shutil.rmtree(self.lib)                    # 외장하드가 빠졌다
        st = self.scan(expect_error=True)
        self.assertTrue(st["error"].startswith("FileNotFoundError"), st["error"])
        self.assertIsNotNone(self.track(a))

    def test_really_deleted_track_logged(self):
        _util.make_wav(self.album("Album A") / "01 Stay.wav", 0.2)
        gone = _util.make_wav(self.album("Album A") / "02 Gone.wav", 0.25)
        never = _util.make_wav(self.album("Album A") / "03 Never.wav", 0.3)
        self.scan()
        self.play(gone, times=2)
        gone.unlink()
        never.unlink()
        st = self.scan()
        self.assertEqual(st["removed"], 2)
        self.assertIsNone(self.track(gone))
        lines = [json.loads(x) for x in self.removed_log.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(len(lines), 1, "들은 적 없는 곡은 적지 않습니다")
        rec = lines[0]
        self.assertEqual(rec["title"], "02 Gone")
        self.assertEqual(rec["play_count"], 2)
        self.assertEqual(len(rec["played_at"]), 2)
        self.assertTrue(rec["path"].endswith("02 Gone.wav"))
        self.assertEqual(db.row("SELECT COUNT(*) n FROM plays")["n"], 0)


class AddedAt(unittest.TestCase):
    """앨범 «추가됨»(0.5.1, scanner._rebuild_albums): 이미 있던 앨범에 새 곡 파일이 생기면(APE → FLAC 변환·곡 더하기) 맨 앞으로.
    태그만 고친 곡·다시 훑기·전부 다시 읽기·폴더 구조 바꾸기·옮기기만 한 곡은 그대로. 새 앨범은 예전처럼 폴더가 생긴 때.
    시험 음원은 mutagen 이 읽는 작은 WAV 다. «.ape» 이름의 WAV 는 APE 로 읽히고, 변환한 곡은 «.wav» 로 둔다(FLAC 은 만들 수 없다)."""
    OLD = time.time() - 365 * 86400

    def setUp(self):
        self.tmp = _util.tmpdir(self)
        self.lib = self.tmp / "lib"
        (self.tmp / "data").mkdir()
        self.db_path = self.tmp / "data" / "library.db"
        _util.fresh_db(self.db_path)

    # ---- 도우미
    def scan(self, full=False, layout=scanner.DEFAULT_LAYOUT):
        st = scanner.scan(str(self.lib), full, layout)
        self.assertIsNone(st["error"], st["error"])
        return st

    def album(self, name):
        return self.lib / "Jazz" / "Keith Jarrett" / name

    def key(self, name):
        return f"Jazz/Keith Jarrett/{name}"

    def added(self):
        return {r["key"]: r["added_at"] for r in db.rows("SELECT key, added_at FROM albums")}

    def first(self):
        """앨범 목록 «추가됨» 차례(main.albums 의 added_at DESC)의 맨 앞."""
        return db.row("SELECT key FROM albums ORDER BY added_at DESC")["key"]

    def age_all(self):
        """폴더가 오래전에 생긴 라이브러리 흉내: 앨범마다 다른 옛 «추가됨»(열쇠 가나다 순으로 하루씩 늦게)."""
        con = db.conn()
        for i, r in enumerate(db.rows("SELECT id FROM albums ORDER BY key")):
            con.execute("UPDATE albums SET added_at = ? WHERE id = ?", (self.OLD + i * 86400, r["id"]))
        con.commit()
        return self.added()

    def convert(self, folder, src=".ape", dst=".wav"):
        """같은 폴더에서 형식만 바꾼다: 새 확장자 파일을 만들고 옛 파일을 지운다. 변환기처럼 옛 파일의 날짜를 새 파일에 남긴다."""
        for p in sorted(folder.glob(f"*{src}")):
            st = p.stat()
            new = _util.make_wav(p.with_suffix(dst), 0.25)
            os.utime(new, (st.st_atime, st.st_mtime))
            p.unlink()

    def three_albums(self):
        for n in ("Album A", "Album B", "Album C"):
            for i in (1, 2):
                _util.make_wav(self.album(n) / f"0{i} Track.ape", 0.2, fill=i)
        self.scan()
        return self.age_all()

    # ---- 시험
    def test_converted_album_comes_first(self):
        before = self.three_albums()
        self.assertEqual(self.first(), self.key("Album C"))
        aid = db.row("SELECT id FROM albums WHERE key = ?", (self.key("Album A"),))["id"]
        self.convert(self.album("Album A"))
        t0 = time.time()
        st = self.scan()
        self.assertEqual((st["changed"], st["removed"]), (2, 2))
        after = self.added()
        self.assertGreaterEqual(after[self.key("Album A")], t0, "변환한 앨범은 지금 추가된 것으로")
        self.assertEqual(self.first(), self.key("Album A"))
        self.assertEqual(db.row("SELECT id FROM albums WHERE key = ?", (self.key("Album A"),))["id"], aid, "앨범 번호는 그대로")
        self.assertEqual(db.row("SELECT format FROM albums WHERE id = ?", (aid,))["format"], "WAV 8kHz 16bit")
        for n in ("Album B", "Album C"):
            self.assertEqual(after[self.key(n)], before[self.key(n)])
        self.scan()                                      # 다음 훑기에서는 다시 움직이지 않는다
        self.scan(full=True)
        self.assertEqual(self.added(), after)

    def test_m4a_to_flac_too(self):
        _util.make_wav(self.album("Album M") / "01.m4a", 0.2)
        _util.make_wav(self.album("Album N") / "01.ape", 0.2)
        self.scan()
        before = self.age_all()
        self.convert(self.album("Album M"), src=".m4a")
        self.scan()
        self.assertEqual(self.first(), self.key("Album M"))
        self.assertEqual(self.added()[self.key("Album N")], before[self.key("Album N")])

    def test_new_album_uses_folder_birth(self):
        _util.make_wav(self.album("Album A") / "01.ape", 0.2)
        self.scan()
        before = self.age_all()
        _util.make_wav(self.album("Album B") / "01.ape", 0.2, fill=2)
        self.scan()
        now = self.added()
        self.assertEqual(now[self.key("Album A")], before[self.key("Album A")])
        self.assertEqual(now[self.key("Album B")], os.stat(self.album("Album B")).st_birthtime, "새 앨범은 예전처럼 폴더가 생긴 때")

    def test_first_build_then_rescans_keep_dates(self):
        # 처음 만든 목록: 곡은 방금 처음 봤지만 «추가됨»은 몇 해 전 폴더 날짜다. 두 번째 훑기에서 모든 앨범이 맨 앞으로 가면 안 된다.
        before = self.three_albums()
        self.scan()
        self.scan(full=True)                              # 설정 › «전부 다시 읽기»
        self.scan(layout="tags")                          # 폴더 구조를 바꾸면 전부 다시 읽는다
        self.scan(layout=scanner.DEFAULT_LAYOUT)
        self.assertEqual(self.added(), before)

    def test_tag_edit_same_path_keeps_date(self):
        a = _util.make_wav(self.album("Album A") / "01.ape", 0.2, fill=1)
        _util.make_wav(self.album("Album B") / "01.ape", 0.2, fill=2)
        self.scan()
        before = self.age_all()
        old = db.row("SELECT id, first_seen FROM tracks WHERE path = ?", (str(a),))
        _util.make_wav(a, 0.2, fill=9)                    # 같은 자리에 다시 쓴다(태그 고침 흉내 — 내용·시각이 바뀐다)
        os.utime(a, (time.time() + 10, time.time() + 10))
        st = self.scan()
        self.assertEqual(st["changed"], 1, "다시 읽었다")
        self.assertEqual(db.row("SELECT id, first_seen FROM tracks WHERE path = ?", (str(a),)), old)
        self.assertEqual(self.added(), before)

    def test_added_track_moves_album(self):
        # 곡 하나를 더 넣어도 맨 앞으로
        before = self.three_albums()
        _util.make_wav(self.album("Album B") / "03 Bonus.ape", 0.3)
        self.scan()
        self.assertEqual(self.first(), self.key("Album B"))
        self.assertEqual(self.added()[self.key("Album A")], before[self.key("Album A")])

    def test_moved_files_keep_date(self):
        # 폴더 이름에 디스크 표시를 붙였다(열쇠는 같고 경로만 바뀐다). 파일 이름·크기가 같은 곡은 옮긴 곡이다 — 처음 본 때를 이어 받는다.
        before = self.three_albums()
        self.album("Album A").rename(self.album("Album A, Disc 1"))
        st = self.scan()
        self.assertEqual(st["removed"], 2)
        self.assertEqual(self.added(), before)

    def test_scan_died_before_albums(self):
        # 곡 표를 고친 뒤 앨범을 다시 만들기 전에 훑기가 죽었다: 다음 훑기가 그 곡을 여전히 새 곡으로 본다
        self.three_albums()
        self.convert(self.album("Album A"))
        with mock.patch.object(scanner, "_rebuild_albums", side_effect=RuntimeError("죽음 흉내")):
            st = scanner.scan(str(self.lib))
        self.assertTrue(st["error"])
        self.scan()
        self.assertEqual(self.first(), self.key("Album A"))

    def test_tags_layout_split_album(self):
        # «태그로» 구조: 한 폴더에 앨범 태그가 둘(Alpha 3곡 · Beta 2곡)이면 앨범 둘(열쇠 «폴더»·«폴더 · Beta»). Beta 만 바꾼다.
        tag = {"a1": "Alpha", "a2": "Alpha", "a3": "Alpha", "b1": "Beta", "b2": "Beta"}
        real = scanner.read_tags

        def fake(path, why=None):
            tg = real(path, why)
            if tg is not None:
                tg["album"] = tag.get(os.path.splitext(os.path.basename(path))[0], "")
            return tg

        for i, n in enumerate(tag):
            _util.make_wav(self.album("Mixed") / f"{n}.ape", 0.2, fill=i)
        _util.make_wav(self.album("Other") / "01.ape", 0.2)
        with mock.patch.object(scanner, "read_tags", fake):
            self.scan(layout="tags")
            before = self.age_all()
            self.assertEqual(set(before), {self.key("Mixed"), self.key("Mixed · Beta"), self.key("Other")})
            for n in ("b1", "b2"):
                p = self.album("Mixed") / f"{n}.ape"
                st = p.stat()
                new = _util.make_wav(p.with_suffix(".wav"), 0.25)
                os.utime(new, (st.st_atime, st.st_mtime))
                p.unlink()
            self.scan(layout="tags")
        after = self.added()
        self.assertEqual(self.first(), self.key("Mixed · Beta"))
        self.assertEqual(after[self.key("Mixed")], before[self.key("Mixed")], "같은 폴더의 다른 앨범(Alpha)은 그대로")
        self.assertEqual(after[self.key("Other")], before[self.key("Other")])

    def test_old_database_migrates(self):
        # 0.5.0 이 만든 DB 흉내: first_seen 칸과 albums_built_at 이 없다. 켜면 칸만 더하고(옛 곡은 NULL = 오래된 곡) 줄은 그대로다.
        before = self.three_albums()
        with db._cons_lock:
            for c in list(db._cons.values()):
                c.close()
            db._cons.clear()
        con = sqlite3.connect(self.db_path)
        con.execute("ALTER TABLE tracks DROP COLUMN first_seen")
        con.execute("DELETE FROM library_meta WHERE key = 'albums_built_at'")
        con.commit()
        old_rows = con.execute("SELECT * FROM tracks ORDER BY id").fetchall()
        con.close()
        _util.fresh_db(self.db_path)
        _util.fresh_db(self.db_path)                      # 두 번 켜도 그대로
        cols = [r["name"] for r in db.rows("PRAGMA table_info(tracks)")]
        self.assertEqual(cols.count("first_seen"), 1)
        self.assertEqual([tuple(r)[:-1] for r in db.conn().execute("SELECT * FROM tracks ORDER BY id")], [tuple(r) for r in old_rows])
        self.assertEqual(db.row("SELECT COUNT(*) n FROM tracks WHERE first_seen IS NOT NULL")["n"], 0)
        self.scan()
        self.scan(full=True)
        self.assertEqual(self.added(), before, "옛 곡은 오래된 곡이다 — 켜고 다시 훑어도 아무 앨범도 움직이지 않는다")
        self.convert(self.album("Album B"))
        self.scan()
        self.assertEqual(self.first(), self.key("Album B"))
        self.assertEqual(self.added()[self.key("Album C")], before[self.key("Album C")])


# ---------------------------------------------------------------- WAV·AIFF(0.5.2)·DSF·DFF(0.5.3) 태그·0.6.10 과 같다

PIC = b"\x89PNG\r\n\x1a\n" + b"75 cover " * 8          # 그림 바이트(media._embedded_picture 가 그대로 돌려준다. sips 는 부르지 않는다)
OLD_0_5_1 = lambda m, tags: type(tags).__name__ == "ID3"                                     # noqa: E731 — 클래스 이름으로만(0.5.1 까지)
OLD_0_5_2 = lambda m, tags: OLD_0_5_1(m, tags) or (isinstance(tags, ID3) and isinstance(m, (WAVE, AIFF)))  # noqa: E731 — DSD 빠짐


def make_pcm_wav(path, rate=96000, bits=24, channels=2, seconds=0.1):
    """표준 라이브러리 wave 로 만든 소리 없는 WAV(정수 PCM)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(bits // 8)
        w.setframerate(rate)
        w.writeframes(bytes(int(seconds * rate) * channels * (bits // 8)))
    return path


def make_aiff(path, rate=44100, bits=16, channels=2, seconds=0.1):
    """소리 없는 AIFF(정수 PCM). 파이썬 3.13 에서 aifc 가 빠져 FORM·COMM·SSND 덩어리를 손으로 쓴다."""
    n = int(seconds * rate)
    e = rate.bit_length() - 1
    rate80 = struct.pack(">HQ", 16383 + e, rate << (63 - e))           # 80비트 확장 부동소수(정수 레이트)
    comm = struct.pack(">hIh", channels, n, bits) + rate80
    ssnd = struct.pack(">II", 0, 0) + bytes(n * channels * (bits // 8))

    def chunk(cid, body):
        return cid + struct.pack(">I", len(body)) + body + (b"\x00" if len(body) % 2 else b"")

    form = b"AIFF" + chunk(b"COMM", comm) + chunk(b"SSND", ssnd)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"FORM" + struct.pack(">I", len(form)) + form)
    return path


def make_dsf(path, rate=2822400, channels=2, blocks=2):
    """소리 없는 DSF(Sony DSD Stream File, 작은 끝수). «DSD »·«fmt »·«data» 덩어리를 손으로 쓴다.
    ID3 는 add_id3 가 파일 끝에 붙이고 «DSD » 덩어리의 메타데이터 자리(포인터)를 고친다(DSF 규격 그대로)."""
    block = 4096                                                       # 채널마다 블록 크기(규격 값)
    data = bytes(block * channels * blocks)
    samples = block * 8 * blocks                                       # 채널마다 1비트 표본 수
    fmt = b"fmt " + struct.pack("<QIIIIIIQII", 52, 1, 0, 2 if channels == 2 else 1, channels, rate, 1, samples, block, 0)
    body = fmt + b"data" + struct.pack("<Q", 12 + len(data)) + data
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"DSD " + struct.pack("<QQQ", 28, 28 + len(body), 0) + body)
    return path


def make_dff(path, rate=2822400, channels=2, nbytes=16384):
    """소리 없는 DFF(DSDIFF, 큰 끝수, 압축 없음). FRM8 › FVER·PROP(SND: FS·CHNL·CMPR)·DSD 덩어리를 손으로 쓴다.
    ID3 는 add_id3 가 «ID3 » 덩어리로 붙인다."""
    def chunk(cid, body):
        return cid + struct.pack(">Q", len(body)) + body + (b"\x00" if len(body) % 2 else b"")

    name = b"not compressed"
    prop = (b"SND " + chunk(b"FS  ", struct.pack(">I", rate))
            + chunk(b"CHNL", struct.pack(">H", channels) + b"SLFTSRGT"[:4 * channels])
            + chunk(b"CMPR", b"DSD " + bytes([len(name)]) + name))
    form = b"DSD " + chunk(b"FVER", struct.pack(">I", 0x01050000)) + chunk(b"PROP", prop) + chunk(b"DSD ", bytes(nbytes))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(chunk(b"FRM8", form))
    return path


def add_id3(path, *, title, track, disc="1/1", album="쾰른 콘서트", artist="Keith Jarrett", albumartist="Keith Jarrett",
            date="1975", genre="Jazz", picture=True, v2=4):
    """mutagen 으로 파일 안에 ID3 태그를 넣는다(WAV «id3 »·AIFF «ID3 »·DFF «ID3 » 덩어리, DSF 는 파일 끝)."""
    m = mutagen.File(path)
    m.add_tags()
    for fr in (TIT2(encoding=3, text=title), TPE1(encoding=3, text=artist), TPE2(encoding=3, text=albumartist),
               TALB(encoding=3, text=album), TRCK(encoding=3, text=track), TPOS(encoding=3, text=disc),
               TDRC(encoding=3, text=date), TCON(encoding=3, text=genre), TCOM(encoding=3, text="Keith Jarrett"),
               TXXX(encoding=3, desc="CATALOGNUMBER", text="ECM 1064/65")):
        m.tags.add(fr)
    if picture:
        m.tags.add(APIC(encoding=3, mime="image/png", type=3, desc="front", data=PIC))
    m.save(v2_version=v2)
    return path


class Id3Chunk(unittest.TestCase):
    """WAV·AIFF(0.5.2)·DSF·DFF(0.5.3) 안의 ID3 태그. mutagen 이 이 태그를 ID3 의 하위 클래스(_WaveID3·_IFFID3·_DSFID3·_DSDIFFID3)로
    돌려주어 예전에는 클래스 이름으로 가르던 read_tags 가 태그와 그림을 말없이 버렸다."""

    def setUp(self):
        self.tmp = _util.tmpdir(self)
        self.lib = self.tmp / "lib"
        (self.tmp / "data").mkdir()
        _util.fresh_db(self.tmp / "data" / "library.db")

    # ---- 도우미
    def scan(self, full=False, layout=scanner.DEFAULT_LAYOUT):
        st = scanner.scan(str(self.lib), full, layout)
        self.assertIsNone(st["error"], st["error"])
        return st

    def album(self, name):
        return self.lib / "Jazz" / "Keith Jarrett" / name

    def track(self, path):
        return db.row("SELECT * FROM tracks WHERE path = ?", (str(path),))

    def album_row(self, name):
        return db.row("SELECT * FROM albums WHERE key = ?", (f"Jazz/Keith Jarrett/{name}",))

    def meta(self, key):
        return db.row("SELECT value FROM library_meta WHERE key = ?", (key,))

    def albums(self):
        """앨범 열쇠 → (번호, «추가됨»)."""
        return {r["key"]: (r["id"], r["added_at"]) for r in db.rows("SELECT key, id, added_at FROM albums")}

    def tracks_kept(self):
        """곡 경로 → (번호, 처음 본 때, 들은 횟수, 들은 때)."""
        return {r["path"]: (r["id"], r["first_seen"], r["play_count"], r["last_played"]) for r in db.rows("SELECT * FROM tracks")}

    def all_albums(self):
        """WAV 앨범(그림은 2번 곡에만, 1번은 ID3 2.3) · AIFF 앨범(.aif·.aiff, 그림 둘 다) · 태그 없는 WAV 앨범 ·
        DSD 앨범(DSF 1번 그림 없음 · DFF 2번 그림, 둘 다 DSD64)."""
        w1 = add_id3(make_pcm_wav(self.album("Koln WAV") / "01.wav"), title="파트 I", track="1/2", picture=False, v2=3)
        w2 = add_id3(make_pcm_wav(self.album("Koln WAV") / "02.wav"), title="파트 II a", track="2/2")
        a1 = add_id3(make_aiff(self.album("Koln AIFF") / "01.aif"), title="파트 I", track="1/2", disc="2/2")
        a2 = add_id3(make_aiff(self.album("Koln AIFF") / "02.aiff", rate=48000, bits=24), title="파트 II a", track="2/2", disc="2/2")
        plain = make_pcm_wav(self.album("Plain WAV") / "01 Untitled.wav", rate=44100, bits=16)
        d1 = add_id3(make_dsf(self.album("Koln DSD") / "01.dsf"), title="파트 I", track="1/2", picture=False)
        d2 = add_id3(make_dff(self.album("Koln DSD") / "02.dff"), title="파트 II a", track="2/2")
        return w1, w2, a1, a2, plain, d1, d2

    def age(self, old):
        """옛 목록 흉내: 곡은 오래전에 처음 봤고(첫 곡만 0.5.0 까지 넣은 NULL), 앨범마다 다른 옛 «추가됨»."""
        con = db.conn()
        con.execute("UPDATE tracks SET first_seen = ?", (old,))
        con.execute("UPDATE tracks SET first_seen = NULL WHERE id = (SELECT MIN(id) FROM tracks)")
        con.execute("UPDATE albums SET added_at = ? + id * 86400", (old,))
        con.commit()

    def play(self, path, at):
        tid = self.track(path)["id"]
        con = db.conn()
        con.execute("INSERT INTO plays(track_id, played_at) VALUES (?, ?)", (tid, at))
        con.execute("UPDATE tracks SET play_count = 1, last_played = ? WHERE id = ?", (at, tid))
        con.commit()
        return tid

    # ---- 시험: 태그 읽기
    def test_read_tags_wav(self):
        p = add_id3(make_pcm_wav(self.tmp / "x.wav"), title="파트 I", track="1/2", disc="1/2")
        tg = scanner.read_tags(str(p))
        self.assertEqual((tg["title"], tg["artists"], tg["album"], tg["albumartist"]),
                         ("파트 I", ["Keith Jarrett"], "쾰른 콘서트", "Keith Jarrett"))
        self.assertEqual((tg["tracknumber"], tg["discnumber"], tg["year"], tg["genres"], tg["composers"], tg["catalog"]),
                         (1, 1, "1975", ["Jazz"], ["Keith Jarrett"], "ECM 1064/65"))
        self.assertEqual((tg["codec"], tg["sample_rate"], tg["bit_depth"], tg["channels"], tg["kind"]), ("WAV", 96000, 24, 2, "WAVE"))
        self.assertAlmostEqual(tg["duration"], 0.1, places=3)
        self.assertTrue(tg["has_picture"])

    def test_read_tags_wav_id3v23(self):
        # ID3 2.3(TYER) 로 적은 WAV 도 같다(mutagen 이 2.4 로 옮겨 읽는다). 그림 없음.
        p = add_id3(make_pcm_wav(self.tmp / "x.wav", rate=44100, bits=16), title="T", track="3", date="1999", picture=False, v2=3)
        tg = scanner.read_tags(str(p))
        self.assertEqual((tg["title"], tg["tracknumber"], tg["year"], tg["has_picture"]), ("T", 3, "1999", False))
        self.assertEqual((tg["sample_rate"], tg["bit_depth"]), (44100, 16))

    def test_read_tags_aiff(self):
        for ext in (".aif", ".aiff"):
            with self.subTest(ext=ext):
                p = add_id3(make_aiff(self.tmp / f"x{ext}", rate=48000, bits=24), title="파트 II a", track="2/2", disc="2/2")
                tg = scanner.read_tags(str(p))
                self.assertEqual((tg["title"], tg["artists"], tg["album"], tg["albumartist"]),
                                 ("파트 II a", ["Keith Jarrett"], "쾰른 콘서트", "Keith Jarrett"))
                self.assertEqual((tg["tracknumber"], tg["discnumber"], tg["year"], tg["genres"]), (2, 2, "1975", ["Jazz"]))
                self.assertEqual((tg["codec"], tg["sample_rate"], tg["bit_depth"], tg["channels"], tg["kind"]),
                                 ("AIFF", 48000, 24, 2, "AIFF"))
                self.assertAlmostEqual(tg["duration"], 0.1, places=3)
                self.assertTrue(tg["has_picture"])

    def test_read_tags_dsf_dff(self):
        # 태그를 읽어도 음원 정보(코덱 DSD·레이트·1비트·채널·길이)는 예전과 한 글자도 같다. 달라지는 것은 태그 칸과 has_picture 뿐.
        cases = ((".dsf", make_dsf, "DSF", 2822400, 2), (".dff", make_dff, "DSDIFF", 5644800, 2), (".dsf", make_dsf, "DSF", 11289600, 1))
        for i, (ext, mk, kind, rate, ch) in enumerate(cases):
            with self.subTest(ext=ext, rate=rate):
                p = mk(self.tmp / f"x{i}{ext}", rate=rate, channels=ch)
                plain = scanner.read_tags(str(p))
                add_id3(p, title="파트 I", track="1/2", disc="2/2")
                tg = scanner.read_tags(str(p))
                with mock.patch.object(scanner, "_is_id3", OLD_0_5_2):
                    old = scanner.read_tags(str(p))
                self.assertEqual((tg["title"], tg["artists"], tg["album"], tg["albumartist"]),
                                 ("파트 I", ["Keith Jarrett"], "쾰른 콘서트", "Keith Jarrett"))
                self.assertEqual((tg["tracknumber"], tg["discnumber"], tg["year"], tg["genres"], tg["composers"], tg["catalog"]),
                                 (1, 2, "1975", ["Jazz"], ["Keith Jarrett"], "ECM 1064/65"))
                self.assertTrue(tg["has_picture"])
                self.assertEqual((tg["codec"], tg["sample_rate"], tg["bit_depth"], tg["channels"], tg["kind"]), ("DSD", rate, 1, ch, kind))
                self.assertGreater(tg["duration"], 0)
                info = ("codec", "sample_rate", "bit_depth", "channels", "duration", "kind")
                self.assertEqual({k: tg[k] for k in info}, {k: old[k] for k in info}, "음원 정보는 0.5.2 와 같다")
                self.assertEqual({k: tg[k] for k in info}, {k: plain[k] for k in info}, "태그를 넣기 전과도 같다")
                self.assertEqual((old["title"], old["album"], old["has_picture"]), ("", "", False), "0.5.2 는 DSD 태그를 버렸다")
                self.assertEqual(media._embedded_picture(str(p)), PIC)
                self.assertEqual(scanner.format_label(tg["codec"], tg["sample_rate"], tg["bit_depth"]), f"DSD{rate // 44100}")

    def test_untagged_files_as_before(self):
        p = make_pcm_wav(self.tmp / "plain.wav", rate=44100, bits=16, channels=1)
        q = make_aiff(self.tmp / "plain.aiff")
        r = make_dsf(self.tmp / "plain.dsf")
        s = make_dff(self.tmp / "plain.dff")
        for f, codec in ((p, "WAV"), (q, "AIFF"), (r, "DSD"), (s, "DSD")):
            tg = scanner.read_tags(str(f))
            self.assertEqual((tg["title"], tg["artists"], tg["album"], tg["has_picture"], tg["codec"]), ("", [], "", False, codec))

    def test_which_tags_count_as_id3(self):
        # MP3 의 ID3 는 예전 그대로(클래스 이름). WAV·AIFF·DSF·DFF 안의 ID3 를 더했다. 그 밖의 파일에 붙은 ID3 하위 클래스는 예전처럼 보지 않는다.
        files = [mutagen.File(add_id3(mk(self.tmp / f"x{ext}"), title="T", track="1"))
                 for ext, mk in ((".wav", make_pcm_wav), (".aif", make_aiff), (".dsf", make_dsf), (".dff", make_dff))]
        self.assertTrue(scanner._is_id3(object(), ID3()))
        for m in files:
            self.assertTrue(scanner._is_id3(m, m.tags), type(m).__name__)
        self.assertFalse(scanner._is_id3(object(), _DSFID3()))
        self.assertFalse(scanner._is_id3(object(), None))

    # ---- 시험: 목록(DB)에
    def test_scan_into_db_with_embedded_cover(self):
        w1, w2, a1, a2, plain, d1, d2 = self.all_albums()
        self.scan()
        t = self.track(w1)
        self.assertEqual((t["title"], t["artist"], t["album_title"], t["album_artist"], t["track_no"], t["disc"], t["year"], t["genres"]),
                         ("파트 I", "Keith Jarrett", "쾰른 콘서트", "Keith Jarrett", 1, 1, "1975", "Jazz"))
        self.assertEqual((t["codec"], t["sample_rate"], t["bit_depth"], t["channels"], t["has_picture"]), ("WAV", 96000, 24, 2, 0))
        self.assertEqual(self.track(w2)["has_picture"], 1)
        t = self.track(a2)
        self.assertEqual((t["title"], t["track_no"], t["disc"], t["codec"], t["sample_rate"], t["bit_depth"], t["has_picture"]),
                         ("파트 II a", 2, 2, "AIFF", 48000, 24, 1))
        for p, title, pic in ((d1, "파트 I", 0), (d2, "파트 II a", 1)):
            t = self.track(p)
            self.assertEqual((t["title"], t["album_title"], t["artist"], t["codec"], t["sample_rate"], t["bit_depth"], t["has_picture"]),
                             (title, "쾰른 콘서트", "Keith Jarrett", "DSD", 2822400, 1, pic))
        self.assertEqual(self.track(plain)["title"], "01 Untitled", "태그 없는 곡은 예전처럼 파일 이름")
        # 앨범: 제목은 태그, 형식은 가장 좋은 곡, 표지는 폴더에 그림이 없으니 그림이 든 첫 곡(디스크·곡 번호 차례)
        a = self.album_row("Koln WAV")
        self.assertEqual((a["title"], a["year"], a["format"], a["cover"]), ("쾰른 콘서트", "1975", "WAV 96kHz 24bit", f"embedded:{w2}"))
        a = self.album_row("Koln AIFF")
        self.assertEqual((a["title"], a["format"], a["cover"]), ("쾰른 콘서트", "AIFF 48kHz 24bit", f"embedded:{a1}"))
        a = self.album_row("Koln DSD")
        self.assertEqual((a["title"], a["format"], a["cover"], a["track_count"]), ("쾰른 콘서트", "DSD64", f"embedded:{d2}", 2))
        self.assertIsNone(self.album_row("Plain WAV")["cover"])
        for p in (w2, a1, a2, d2):
            self.assertEqual(media._embedded_picture(str(p)), PIC)
        for p in (w1, d1):
            self.assertIsNone(media._embedded_picture(str(p)))
        # 사람(크레딧)도 태그에서
        names = {r["name"] for r in db.rows("SELECT DISTINCT p.name FROM credits c JOIN people p ON p.id = c.person_id "
                                             "WHERE c.role IN ('artist', 'composer')")}
        self.assertEqual(names, {"Keith Jarrett"})
        # 폴더에 그림 파일이 있으면 예전처럼 그것이 먼저다
        for n in ("Koln WAV", "Koln DSD"):
            (self.album(n) / "cover.jpg").write_bytes(b"\xff\xd8\xff")
        self.scan()
        for n in ("Koln WAV", "Koln DSD"):
            self.assertEqual(self.album_row(n)["cover"], str(self.album(n) / "cover.jpg"))

    # ---- 시험: 예전 목록을 한 번 다시 읽기
    def reread_from(self, old_is_id3, old_key):
        """old_is_id3 판이 만든 목록 흉내(그 판의 다시 읽기 표시 old_key 만 있다)에서 한 번 다시 읽는다. 바뀌지 말아야 할 것을 확인한다."""
        w1, w2, a1, a2, plain, d1, d2 = paths = self.all_albums()
        other = _util.make_wav(self.album("Other") / "01.ape", 0.2)      # 이름이 .ape 라 APE 로 적힌다 — 다시 읽지 않는다
        with mock.patch.object(scanner, "_is_id3", old_is_id3):
            self.scan()
        con = db.conn()
        con.execute("DELETE FROM library_meta WHERE key LIKE 'id3_chunk_tags_read%'")
        if old_key:
            con.execute("INSERT INTO library_meta(key, value) VALUES (?, '1')", (old_key,))
        con.commit()
        old = time.time() - 365 * 86400
        self.age(old)
        tid = self.play(d1, old)
        keep, before = self.tracks_kept(), self.albums()
        first = db.row("SELECT key FROM albums ORDER BY added_at DESC")["key"]

        st = self.scan()
        self.assertEqual((st["changed"], st["removed"]), (7, 0), "WAV·AIFF·DSD 곡 일곱만 다시 읽는다")
        self.assertEqual(self.tracks_kept(), keep, "곡 번호·처음 본 때(NULL 포함)·들은 횟수는 그대로")
        self.assertEqual(self.albums(), before, "앨범 열쇠·번호·«추가됨» 그대로(기본 폴더 구조에서 열쇠는 폴더)")
        self.assertEqual(db.row("SELECT key FROM albums ORDER BY added_at DESC")["key"], first, "맨 앞으로 튄 앨범이 없다")
        self.assertEqual(db.row("SELECT COUNT(*) n FROM plays WHERE track_id = ?", (tid,))["n"], 1)
        self.assertEqual((self.track(w1)["title"], self.track(w1)["album_title"], self.track(a2)["disc"]), ("파트 I", "쾰른 콘서트", 2))
        self.assertEqual((self.track(d1)["title"], self.track(d2)["has_picture"]), ("파트 I", 1))
        self.assertEqual(self.album_row("Koln WAV")["cover"], f"embedded:{w2}")
        self.assertEqual((self.album_row("Koln DSD")["title"], self.album_row("Koln DSD")["cover"]), ("쾰른 콘서트", f"embedded:{d2}"))
        self.assertEqual(self.track(other)["codec"], "APE")
        self.assertIsNotNone(self.meta(scanner.REREAD_ID3_CHUNK_KEY))
        self.assertEqual(self.scan()["changed"], 0, "한 번만 다시 읽는다")
        return paths

    def test_reread_from_0_5_1(self):
        # 0.5.1 이 만든 목록: WAV·AIFF·DSD 모두 태그 없이 들어 있고 다시 읽기 표시가 없다
        with mock.patch.object(scanner, "_is_id3", OLD_0_5_1):
            self.assertEqual(scanner.read_tags(str(add_id3(make_dsf(self.tmp / "x.dsf"), title="T", track="1")))["title"], "")
        self.reread_from(OLD_0_5_1, None)

    def test_reread_from_0_5_2(self):
        # 0.5.2 가 만든 목록: WAV·AIFF 는 이미 태그가 들어 있고 표시(id3_chunk_tags_read)도 있다. DSD 는 태그 없이 들어 있다.
        # 새 표시 열쇠(id3_chunk_tags_read_2)라 WAV·AIFF·DSD 를 모두 한 번 더 읽는다(WAV·AIFF 는 같은 값으로 다시 적힌다).
        self.assertNotEqual(scanner.REREAD_ID3_CHUNK_KEY, "id3_chunk_tags_read")
        self.reread_from(OLD_0_5_2, "id3_chunk_tags_read")

    def test_reread_again_if_scan_died(self):
        # 다시 읽는 훑기가 끝나기 전에 죽으면 표시를 적지 않는다 — 다음 훑기가 다시 한 번 읽는다
        self.all_albums()
        self.scan()
        self.assertEqual(self.scan()["changed"], 0, "새로 만든 목록은 처음부터 표시가 있다")
        db.conn().execute("DELETE FROM library_meta WHERE key = ?", (scanner.REREAD_ID3_CHUNK_KEY,))
        db.conn().commit()
        with mock.patch.object(scanner, "_rebuild_albums", side_effect=RuntimeError("죽음 흉내")):
            st = scanner.scan(str(self.lib))
        self.assertTrue(st["error"])
        self.assertIsNone(self.meta(scanner.REREAD_ID3_CHUNK_KEY))
        self.assertEqual(self.scan()["changed"], 7)
        self.assertEqual(self.scan()["changed"], 0)

    def test_tags_layout_dsd_album_split(self):
        # «태그로» 구조: 태그가 없던 DSD 폴더 하나(앨범 하나)가, 태그를 읽고 나니 앨범 태그가 둘(Alpha 3곡 · Beta 2곡)이다.
        # 곡이 많은 Alpha 가 폴더 열쇠를 그대로 쓴다(번호·«추가됨» 그대로). Beta 는 새 열쇠 «폴더 · Beta» 의 새 앨범이고
        # «추가됨»은 새 앨범 규칙(폴더가 생긴 때)이다 — 곡의 first_seen 이 그대로라 «처음 본 곡» 규칙(맨 앞으로)은 걸리지 않는다.
        folder = self.album("Mixed DSD")
        names = {"a1": "Alpha", "a2": "Alpha", "a3": "Alpha", "b1": "Beta", "b2": "Beta"}
        paths = []
        for i, (n, alb) in enumerate(names.items()):
            mk = make_dsf if i % 2 == 0 else make_dff
            paths.append(add_id3(mk(folder / f"{n}{'.dsf' if mk is make_dsf else '.dff'}"), title=n, track=str(i + 1), album=alb))
        _util.make_wav(self.album("Other") / "01.ape", 0.2)
        with mock.patch.object(scanner, "_is_id3", OLD_0_5_2):
            self.scan(layout="tags")
        key = "Jazz/Keith Jarrett/Mixed DSD"
        self.assertEqual({r["key"] for r in db.rows("SELECT key FROM albums")}, {key, "Jazz/Keith Jarrett/Other"})
        con = db.conn()
        con.execute("DELETE FROM library_meta WHERE key = ?", (scanner.REREAD_ID3_CHUNK_KEY,))
        con.commit()
        old = time.time() - 365 * 86400
        self.age(old)
        tid = self.play(paths[3], old)                                  # Beta 의 곡을 들었다
        keep, before = self.tracks_kept(), self.albums()

        st = self.scan(layout="tags")
        self.assertEqual(st["changed"], 5)
        after = self.albums()
        self.assertEqual(set(after), {key, f"{key} · Beta", "Jazz/Keith Jarrett/Other"})
        self.assertEqual(after[key], before[key], "곡이 많은 쪽(Alpha)은 열쇠·번호·«추가됨» 그대로")
        self.assertEqual(after["Jazz/Keith Jarrett/Other"], before["Jazz/Keith Jarrett/Other"])
        self.assertEqual(after[f"{key} · Beta"][1], os.stat(folder).st_birthtime, "나뉜 앨범은 새 앨범 규칙(폴더가 생긴 때)")
        self.assertEqual(self.tracks_kept(), keep, "곡 번호·처음 본 때·들은 기록 그대로(들은 기록은 곡에 붙어 있다)")
        self.assertEqual(db.row("SELECT COUNT(*) n FROM plays WHERE track_id = ?", (tid,))["n"], 1)
        beta = db.row("SELECT * FROM albums WHERE key = ?", (f"{key} · Beta",))
        self.assertEqual((beta["title"], beta["track_count"]), ("Beta", 2))
        self.assertEqual(self.track(paths[3])["album_id"], beta["id"])
        self.assertEqual(db.row("SELECT title, track_count FROM albums WHERE key = ?", (key,))["title"], "Alpha")
        self.assertEqual(self.scan(layout="tags")["changed"], 0)
        self.assertEqual(self.albums(), after, "다음 훑기에서는 아무것도 움직이지 않는다")

if __name__ == "__main__":
    unittest.main()
