"""약력 자리의 «내 노트 · 책에서»(0.5.12, app/notes.py): 아티스트·작곡가·책 속 인물 노트를 읽고, 이름과 잇고, 위키백과보다 먼저 보인다.

사람·책·글은 모두 지어낸 것이다.
임시 폴더·임시 데이터베이스만 쓴다. 진짜 볼트·네트워크는 쓰지 않는다(밖의 원천은 test_story.FakeSources 가 답하고, 모르는 요청이 있으면 실패한다).
"""
from __future__ import annotations

import contextlib
import json
import os
import shutil
import subprocess
import threading
import unicodedata
import unittest
from pathlib import Path
from unittest import mock

import _util
import test_story
from app import db, notes, people, scanner, songstore, story
from app.notes import Index, Shelf, parse, show
from app.obsidian import Vault

MIRA = """---
type: 아티스트
name: Mira Solvang
name_ko: 미라 솔방
aliases: ["Mira Sølvang-Andersen", "미라 솔방안데르센"]
books: ["[[유리 재즈 — 독서노트]]"]
---

# Mira Solvang

## 책에서

### 『유리 재즈』 — 홍가람

저자는 **유리 소리**를 내는 피아니스트로 [[Otto Fennig|오토]]와 함께 소개한다. (쪽 11)

- 《Glass Harbour》 — 첫 음반이다. (쪽 12) → [[유리 재즈 — 앨범별 요약#Glass Harbour|요약]]
- [[유리 재즈 — 곡별 요약#Slow Ferry|Slow Ferry]] (쪽 40) — 배처럼 <천천히> 간다.
- [[유리 재즈 — 곡별 요약#Tin Moon|Tin Moon]] (쪽 41) — 추천 녹음에 오른다.
- [[유리 재즈 — 곡별 요약#Salt Road|Salt Road]] (쪽 42) — 추천 녹음에 오른다.

다른 항목 안의 언급:

- (Otto Fennig 항목) 함께 연습했다. (쪽 50)

## 곡 감상

- «Tin Moon» (《Glass Harbour》 1983 · 《Other Water》 1999) — 책의 추천 녹음 — 『유리 재즈』 쪽 41

## 내 음반

- [[CD/Glass Harbour|Glass Harbour]]

## 📝 메모

"""

VALLECK = """---
type: 작곡가
name: Edran Valleck
name_ko: 발레크
aliases:
  - Edran J. Valleck
  - Valleck
  - 에드란 발레크
era: 후기 낭만
---

# 발레크

## 한눈에

- 호숫가 마을에서 태어났다. (쪽 5)
- 교향곡을 셋 남겼다.

## 생애

### 『호수의 작곡가들』에서

어려서 오르간을 배웠다. (쪽 6)

## 작품

### 『호수의 작곡가들』에서

- **안개 교향곡 (Mist Symphony)** (쪽 9) — 느린 악장이 길다. → [[호수의 작곡가들 — 장별 요약#안개|요약]]

## 추천 음반

### 『호수의 작곡가들』에서

- 오토 페니히 · 1981년 — 맑은 녹음이다. (쪽 10)

## 저자의 시선

- 저자는 고요함을 높이 산다. (쪽 11)

## 함께 읽기

- [[다른 노트]]

## 📝 메모

"""

PEOPLE = """---
type: 책인물
---

# 책 속 인물

## ㄱ

### 구른 텔바 (Gurn Telva)

- 이름: Gurn Telva · 구른 텔바 · G. Telva
- 역할: 바이올린
- 위키백과: 함께
- 『호수의 작곡가들』(쪽 12, 40): 발레크의 초연을 맡았다.
  - **안개 교향곡** (쪽 13) — 초연에서 독주를 했다. → [[호수의 작곡가들 — 장별 요약#안개|요약]]
- 『유리 재즈』(쪽 60):
  - [[유리 재즈 — 곡별 요약#Slow Ferry|Slow Ferry]] (쪽 61) — 현악 편곡에 참여했다.

### 미라 솔방 (Mira Solvang)

- 이름: Mira Solvang · 미라 솔방
- 『호수의 작곡가들』(쪽 70): 한 줄 언급이다.

### 유리 콘소트 & 플레이어스 (Glass Consort & Players)

- 이름: Glass Consort & Players · 유리 콘소트 & 플레이어스 · Glass Consort · GCP · Players, The Glass
- 역할: 앙상블
- 위키백과: 함께
- 『호수의 작곡가들』(쪽 75, 76): 옛 악기로 연주한다.
  - **《발레크, 안개 교향곡》** 아무 리히 · 유리 콘소트 & 플레이어스 · 1997년 · 지은레이블 (쪽 75) — 추천 음반이다. → [[호수의 작곡가들 — 장별 요약#발레크 — 안개 (물 위의 (긴) 노래)|요약]]
"""

JAZZ_PEOPLE = """---
type: 책인물
---

# 책 속 인물 — 재즈

### 구른 텔바 (Gurn Telva)

- 이름: Gurn Telva · 구른 텔바 · Telva, Gurn · 텔바, 구른
- 역할: 작사
- 『유리 재즈』(쪽 61, 80 등):
  - **Salt Road** (《Other Water》, 쪽 80) — 노랫말을 붙였다.
  - 작사로 이름이 오른 곡: [[유리 재즈 — 곡별 요약#Slow Ferry ★|Slow Ferry]] (쪽 40) · [[유리 재즈 — 곡별 요약#Tin Moon|Tin Moon]] (쪽 41)
  - 추천 녹음에 오른 곡: 4곡 (쪽 55, 60, 322, 696)
"""


def note(kind, name, ko="", body="", **fm):
    """시험용 노트 글. fm: 머리말에 더할 줄(aliases·wiki·library_artist …)."""
    lines = [f"type: {kind}", f"name: {name}"] + ([f"name_ko: {ko}"] if ko else [])
    lines += [f"{k}: {json.dumps(v, ensure_ascii=False) if isinstance(v, list) else v}" for k, v in fm.items()]
    head = "## 책에서\n\n### 『지어낸 책』 — 아무개\n\n" if kind == "아티스트" else "## 한눈에\n\n"
    return "---\n" + "\n".join(lines) + f"\n---\n\n{head}{body or f'{name} 이야기다.'} (쪽 1)\n"


def one(text, name="x.md"):
    got = parse(text, Path(name))
    assert len(got) == 1, got
    return got[0]


# ------------------------------------------------------------ 노트 읽기

class Parse(unittest.TestCase):
    def test_artist(self):
        n = show(one(MIRA))
        self.assertEqual((n["type"], n["name"], n["name_ko"], n["wiki"], n["memo"]), ("artist", "Mira Solvang", "미라 솔방", False, ""))
        self.assertEqual([(b["book"], b["author"]) for b in n["books"]], [("유리 재즈", "홍가람")])
        b = n["books"][0]
        self.assertEqual(b["desc"], [{"text": "저자는 **유리 소리**를 내는 피아니스트로 오토와 함께 소개한다.", "page": "쪽 11"}])
        self.assertEqual([(i["kind"], i["title"], i["text"], i["page"], i["sub"]) for i in b["items"]], [
            ("album", "Glass Harbour", "첫 음반이다.", "쪽 12", ""),
            ("song", "Slow Ferry", "배처럼 <천천히> 간다.", "쪽 40", ""),
            ("text", "", "함께 연습했다.", "쪽 50", "Otto Fennig 항목")])
        self.assertEqual(b["recs"], 2, "추천 녹음에 올랐다는 말뿐인 곡은 수만 낸다")

    def test_heard_joins_the_same_song(self):
        """«곡 감상»은 같은 곡의 항목에 합친다(추천 음반 이름이 거기 있다). 지금 그 곡을 들으면 추천 음반까지 보인다."""
        n = show(one(MIRA), {"albums": [(7, "Glass Harbour")], "tracks": []}, {"title": "Tin Moon", "album": "다른 음반"})
        self.assertEqual([(i["title"], i["mark"], i["rec"], i["book"]) for i in n["now"]], [("Tin Moon", "song", True, "유리 재즈")])
        self.assertEqual(n["now"][0]["albums"], [{"title": "Glass Harbour", "year": "1983", "album_id": 7},
                                                 {"title": "Other Water", "year": "1999", "album_id": None}])
        self.assertEqual(n["books"][0]["recs"], 1)

    def test_composer(self):
        n = show(one(VALLECK))
        self.assertEqual((n["type"], n["name"], n["name_ko"], n["era"]), ("composer", "Edran Valleck", "발레크", "후기 낭만"))
        self.assertEqual(n["glance"], [{"text": "호숫가 마을에서 태어났다.", "page": "쪽 5"}, {"text": "교향곡을 셋 남겼다.", "page": ""}])
        self.assertEqual([(f["title"], [g["title"] for g in f["groups"]]) for f in n["folds"]],
                         [("생애", ["『호수의 작곡가들』"]), ("저자의 시선", [""]), ("작품", ["『호수의 작곡가들』"]), ("추천 음반", ["『호수의 작곡가들』"])])
        work, rec = n["folds"][2]["groups"][0]["items"][0], n["folds"][3]["groups"][0]["items"][0]
        self.assertEqual((work["kind"], work["title"], work["text"], work["page"]), ("work", "안개 교향곡 (Mist Symphony)", "느린 악장이 길다.", "쪽 9"))
        self.assertEqual((rec["title"], rec["text"], rec["page"]), ("오토 페니히 · 1981년", "맑은 녹음이다.", "쪽 10"))
        self.assertEqual(n["books"], [])

    def test_book_people(self):
        a, b, _ = (show(x) for x in parse(PEOPLE, Path("p.md")))
        self.assertEqual((a["type"], a["name"], a["name_ko"], a["role"], a["wiki"]), ("person", "Gurn Telva", "구른 텔바", "바이올린", True))
        self.assertEqual([x["book"] for x in a["books"]], ["호수의 작곡가들", "유리 재즈"])
        self.assertEqual(a["books"][0]["desc"], [{"text": "발레크의 초연을 맡았다.", "page": "쪽 12, 40"}])
        self.assertEqual([(i["kind"], i["title"], i["text"], i["page"]) for i in a["books"][0]["items"]],
                         [("work", "안개 교향곡", "초연에서 독주를 했다.", "쪽 13")])
        self.assertEqual(a["books"][1]["desc"], [], "설명 없는 책은 항목만")
        self.assertEqual([(i["kind"], i["title"]) for i in a["books"][1]["items"]], [("song", "Slow Ferry")])
        self.assertFalse(b["wiki"])

    def test_book_people_lines(self):
        """책 속 인물의 다른 줄 꼴: «**음반** 연주자 · 해 (쪽) — 글», «**곡** (《앨범》, 쪽) — 글», 곡을 늘어놓은 줄, 추천 녹음 수."""
        it = show(parse(PEOPLE, Path("p.md"))[2])["books"][0]["items"]
        self.assertEqual([(i["title"], i["sub"], i["page"], i["text"]) for i in it],
                         [("《발레크, 안개 교향곡》", "아무 리히 · 유리 콘소트 & 플레이어스 · 1997년 · 지은레이블", "쪽 75", "추천 음반이다.")])
        lib = {"albums": [], "tracks": [(5, "Tin Moon")]}
        n = show(one(JAZZ_PEOPLE), lib, {"title": "Tin Moon", "album": "X"})
        self.assertEqual([(i["title"], i["sub"], i["page"], i["text"]) for i in n["books"][0]["items"]], [
            ("Salt Road", "《Other Water》", "쪽 80", "노랫말을 붙였다."), ("", "", "", "작사로 이름이 오른 곡"),
            ("", "", "쪽 55, 60, 322, 696", "추천 녹음에 오른 곡: 4곡")])
        self.assertEqual(n["books"][0]["items"][1]["songs"], [{"title": "Slow Ferry", "page": "쪽 40", "album_id": None},
                                                              {"title": "Tin Moon", "page": "쪽 41", "album_id": 5}])
        self.assertEqual([(i["mark"], i["title"], i["text"], i["page"], i["album_id"], i["songs"]) for i in n["now"]],
                         [("song", "Tin Moon", "작사로 이름이 오른 곡", "쪽 41", 5, [])])

    def test_flags_memo_and_other_types(self):
        for v, want in (("true", True), ("True", True), ("false", False), ("", False)):
            self.assertIs(one(note("아티스트", "A Person", wiki=v))["wiki"], want, v)
        self.assertFalse(one(note("아티스트", "A Person"))["wiki"])
        n = one(MIRA + "직접 들었다.\n\n## 두 번째\n좋았다.\n")
        self.assertEqual(n["memo"], "직접 들었다.\n\n두 번째\n좋았다.")
        self.assertEqual(one(note("아티스트", "A B") + "\n## 📝 메모\n%% 숨긴 말 %%\n<!-- 안내 -->\n")["memo"], "")
        self.assertEqual(parse("---\ntype: 앨범\nname: X\n---\n", Path("x.md")), [])
        self.assertEqual(parse("머리말 없는 글", Path("x.md")), [])

    def test_nfd_text(self):
        self.assertEqual(one(unicodedata.normalize("NFD", MIRA))["name_ko"], "미라 솔방")

    def test_same_key_as_people(self):
        for s in ("Zdeněk Pořízka", "John Smith (2)", "Jørn Åsvik", "성 이름*", "A & B", unicodedata.normalize("NFD", "한글 이름"), "", None):
            self.assertEqual(notes.pkey(s), people.pkey(s), s)


class Show(unittest.TestCase):
    LIB = {"albums": [(3, "Glass Harbour (Remastered)")], "tracks": [(3, "Slow Ferry"), (9, "Slow Ferry - Live"), (4, "Slow Ferry Boat")]}

    def test_links(self):
        items = show(one(MIRA), self.LIB)["books"][0]["items"]
        self.assertEqual([(i["title"], i["album_id"]) for i in items], [("Glass Harbour", 3), ("Slow Ferry", 3), ("", None)])
        self.assertEqual([i["album_id"] for i in show(one(MIRA), {"albums": [(1, "Glass")], "tracks": [(1, "Slow")]})["books"][0]["items"]],
                         [None] * 3, "제목이 다르면 잇지 않는다")

    def test_now_first(self):
        n = show(one(MIRA), self.LIB, {"title": "Slow Ferry", "album": "Glass Harbour", "album_id": 9})
        self.assertEqual([(i["mark"], i["title"], i["album_id"]) for i in n["now"]], [("song", "Slow Ferry", 9), ("album", "Glass Harbour", 3)])
        self.assertEqual([i["title"] for i in n["books"][0]["items"]], [""], "위에 보인 것은 아래에 다시 넣지 않는다")
        n = show(one(VALLECK), None, {"title": "Mist Symphony", "album": ""})
        self.assertEqual([(i["mark"], i["title"], i["book"]) for i in n["now"]], [("song", "안개 교향곡 (Mist Symphony)", "호수의 작곡가들")])

    def test_open_url(self):
        url = lambda p: f"obsidian://open?file={p.name}"
        self.assertEqual(show(one(MIRA), open_url=url)["url"], "obsidian://open?file=x.md")
        self.assertEqual(show(parse(PEOPLE, Path("p.md"))[0], open_url=url)["url"],
                         "obsidian://open?file=p.md%23%EA%B5%AC%EB%A5%B8%20%ED%85%94%EB%B0%94%20%28Gurn%20Telva%29")


# ------------------------------------------------------------ 이름 → 노트

class Find(unittest.TestCase):
    def ix(self, *texts):
        return Index([n for t in texts for n in parse(t, Path("x.md"))])

    def name(self, ix, name, role="artist", more=()):
        p = ix.find([[name], *more], role)
        return p and p.pick()["name"]

    def test_names(self):
        ix = self.ix(MIRA)
        for n in ("Mira Solvang", "mira  solvang", "MIRA SOLVANG", "미라 솔방", "미라솔방", "Solvang, Mira", "Mira Sølvang-Andersen"):
            self.assertEqual(self.name(ix, n), "Mira Solvang", n)
        for n in ("Solvang", "Mira", "Mira Solvang Trio", "미라", "솔방", "", "Mira Solvang & Otto Fennig"):
            self.assertIsNone(self.name(ix, n), n)

    def test_one_word_composer_names(self):
        ix = self.ix(VALLECK)
        for n in ("발레크", "Valleck"):
            self.assertEqual(self.name(ix, n, "composer"), "Edran Valleck", n)
            self.assertIsNone(self.name(ix, n, "artist"), f"{n}: 작곡가 자리에서만")
        self.assertEqual(self.name(ix, "Valleck, Edran", "artist"), "Edran Valleck", "온 이름은 어느 자리에서나")
        # 다른 표기를 알고 있고 그것이 이 노트의 이름이 아니면 다른 사람이다
        self.assertIsNone(self.name(ix, "발레크", "composer", [["Tomas Valleck"]]))
        self.assertEqual(self.name(ix, "발레크", "composer", [["Valleck"]]), "Edran Valleck")

    def test_full_korean_name_without_space(self):
        ix = self.ix(note("아티스트", "Min-Su Kang", "강민수"), note("아티스트", "Johan Barrel", "바렐"))
        self.assertEqual(self.name(ix, "강민수"), "Min-Su Kang", "띄어 쓰지 않아도 온 이름이다")
        self.assertIsNone(self.name(ix, "바렐"), "성만 적은 이름은 연주자 자리에서 쓰지 않는다")

    def test_tier_order(self):
        ix = self.ix(MIRA, note("아티스트", "Otto Fennig"))
        self.assertEqual(self.name(ix, "미라 S.", more=[["Mira Solvang"], ["Otto Fennig"]]), "Mira Solvang", "앞 묶음이 먼저")
        self.assertIsNone(self.name(ix, "누구", more=[["Mira Solvang", "Otto Fennig"]]), "한 묶음에서 갈리면 고르지 않는다")

    def test_ambiguous_key_is_dropped_and_said_once(self):
        a, b = note("작곡가", "Karl Dremmer", "드레머", aliases=["Dremmer"]), note("작곡가", "Lena Dremmer", "레나 드레머", aliases=["드레머"])
        c = note("아티스트", "Quartz Two", aliases=["The Stones Trio"]), note("아티스트", "Quartz Three", aliases=["The Stones Trio"])
        said: set[str] = set()
        with self.assertLogs("1975.notes", "INFO") as log:
            ix = Index([n for t in (a, b, *c) for n in parse(t, Path("x.md"))], said)
            Index(ix.notes, said)
        self.assertEqual(len([x for x in log.output if "thestonestrio" in x]), 1, "겹친 이름은 한 번만 적는다")
        self.assertIsNone(self.name(ix, "The Stones Trio"))
        self.assertIsNone(self.name(ix, "드레머", "composer"))
        self.assertIsNone(self.name(ix, "Dremmer", "composer"), "같은 성의 다른 노트가 있으면 성으로 잇지 않는다")
        self.assertEqual(self.name(ix, "Lena Dremmer", "composer"), "Lena Dremmer")

    def test_multi_person_credit(self):
        duo = note("아티스트", "Mira Solvang & Otto Fennig", aliases=["Mira Solvang"])
        ix = self.ix(MIRA, duo)
        self.assertEqual(ix.whole("Mira Solvang and Otto Fennig") and 1, None, "적은 꼴이 다르면 전체로는 맞지 않는다")
        self.assertEqual(ix.whole("Mira Solvang & Otto Fennig").notes[0]["name"], "Mira Solvang & Otto Fennig")
        self.assertIsNone(ix.whole("Mira Solvang"))
        self.assertEqual(self.name(ix, "Mira Solvang"), "Mira Solvang", "듀오 노트의 다른 표기는 쓰지 않는다")

    def test_whole_line_names(self):
        """쉼표나 & 가 든 이름: 듀오 노트의 뒤집은 표기, 단체의 제 이름, 한글로 뒤집은 «성, 이름». 적힌 줄 전체가 똑같을 때만."""
        duo = note("아티스트", "Mira Solvang & Otto Fennig", aliases=["Otto Fennig & Mira Solvang"])
        solo = note("아티스트", "Otto Fennig", "오토 페니히", aliases=["페니히, 오토", "Otto Fennig, Someone Else"])
        ix = self.ix(duo, solo, PEOPLE)
        self.assertEqual(ix.whole("Otto Fennig & Mira Solvang").notes[0]["name"], "Mira Solvang & Otto Fennig")
        self.assertEqual(ix.whole("페니히, 오토").notes[0]["name"], "Otto Fennig")
        self.assertIsNone(ix.whole("Otto Fennig, Someone Else"), "한 사람의 노트는 다른 사람과 적힌 표기로 맞지 않는다")
        self.assertEqual(ix.whole("유리 콘소트 & 플레이어스").notes[0]["name"], "Glass Consort & Players")
        for n in ("Glass Consort", "GCP"):
            self.assertEqual(self.name(ix, n), "Glass Consort & Players", "단체는 한 낱말 이름도 온 이름이다")

    def test_person_in_two_book_files(self):
        p = self.ix(PEOPLE, JAZZ_PEOPLE).find([["Telva, Gurn"]], "artist")
        n = p.pick()
        self.assertEqual(([b["book"] for b in n["books"]], n["role"], n["wiki"]), (["호수의 작곡가들", "유리 재즈"], "바이올린 · 작사", False))
        self.assertEqual([len(b["items"]) for b in n["books"]], [1, 4], "같은 책은 한 묶음으로")
        self.assertEqual(len(self.ix(PEOPLE).find([["Gurn Telva"]], "artist").pick()["books"][1]["items"]), 1)
        self.assertEqual(len(p.both()), 1)

    def test_surname_of_someone_the_books_treat_more(self):
        """성만 적힌 작곡가: 책 속 인물에 같은 성의 작곡가가 있고 책이 그쪽을 더 많이 다뤘으면 고르지 않는다."""
        other = "---\ntype: 책인물\n---\n\n### 토마스 발레크 (Tomas Valleck)\n\n- 이름: Tomas Valleck\n- 역할: 작곡\n- 『유리 재즈』(쪽 1):\n"
        self.assertEqual(self.name(self.ix(VALLECK, other + "  - 한 줄. (쪽 1)\n"), "Valleck", "composer"), "Edran Valleck")
        self.assertIsNone(self.name(self.ix(VALLECK, other + "  - 여러 줄. (쪽 1)\n" * 9), "Valleck", "composer"))

    def test_note_types(self):
        both = [note("아티스트", "Pia Norr", "피아 노르"), note("작곡가", "Pia Norr", "피아 노르")]
        for role in ("artist", "composer"):
            p = self.ix(*both).find([["Pia Norr"]], role)
            self.assertEqual((p.pick()["type"], [n["type"] for n in p.both()]), ("composer", ["composer", "artist"]), "어느 자리에서나 작곡가 노트가 먼저")
        self.assertEqual(self.ix(MIRA).find([["Mira Solvang"]], "composer").pick()["type"], "artist", "작곡가 노트가 없으면 아티스트 노트")
        ix = self.ix(PEOPLE, MIRA)
        self.assertEqual([n["type"] for n in ix.find([["Mira Solvang"]], "artist").both()], ["artist"], "노트 파일이 책 속 인물보다 먼저")
        self.assertEqual(self.name(ix, "G. Telva"), "Gurn Telva")

    def test_leader_of_a_band_name(self):
        for n, who in {"Mira Solvang Quartet": "Mira Solvang", "The Mira Solvang's Big Band": "Mira Solvang", "mira solvang’s  TRIO": "mira solvang",
                       "Mira Solvang Group": "Mira Solvang", "Mira Solvang Trio Band": "Mira Solvang Trio", "미라 솔방 트리오": "미라 솔방",
                       "미라 솔방 빅 밴드": "미라 솔방", "미라 솔방 빅밴드": "미라 솔방", "미라 솔방 콰르텟": "미라 솔방"}.items():
            self.assertEqual(notes.leader(n), who, n)
        for n in ("Solvang Quartet", "The Solvang Trio", "솔방 트리오", "Mira Solvang", "Mira Solvang Quartets", "Mira Solvang & Otto Fennig Duo",
                  "Quartet", "The Big Band", "Mira Solvang Quartet Live", "", None):
            self.assertIsNone(notes.leader(n), n)

    def test_file_with_the_same_name_wins(self):
        """같은 사람의 노트 파일이 둘(표기가 다른 파일)이면 찾은 이름과 같은 파일."""
        ix = self.ix(note("아티스트", "Fennig,Otto", aliases=["Otto Fennig"]), note("아티스트", "Otto Fennig"))
        self.assertEqual(self.name(ix, "Otto Fennig"), "Otto Fennig")
        self.assertEqual(self.name(ix, "Fennig,Otto"), "Fennig,Otto")


# ------------------------------------------------------------ 폴더 읽기

class Folder(unittest.TestCase):
    def setUp(self):
        self.root = _util.tmpdir(self)
        self.dir = self.root / "기록" / "music"
        for d in ("아티스트", "작곡가", "책 속 인물", "CD"):
            (self.dir / d).mkdir(parents=True)
        self.put("아티스트", "Mira Solvang", MIRA)
        self.shelf = Shelf(self.dir)

    def put(self, sub, name, text):
        p = self.dir / sub / f"{name}.md"
        p.write_text(text, encoding="utf-8")
        return p

    def names(self):
        return sorted(n["name"] for n in self.shelf.index().notes)

    def test_only_the_three_folders(self):
        self.put("CD", "x", note("아티스트", "Wrong Folder"))
        (self.dir / "맨위.md").write_text(note("아티스트", "Wrong Place"), encoding="utf-8")
        (self.dir / "아티스트" / "깊은 곳").mkdir()
        (self.dir / "아티스트" / "깊은 곳" / "y.md").write_text(note("아티스트", "Too Deep"), encoding="utf-8")
        self.put("작곡가", "z", note("앨범", "Wrong Type"))
        (self.dir / "작곡가" / "w.txt").write_text(note("작곡가", "Not Markdown"), encoding="utf-8")
        (self.root / "밖.md").write_text(note("아티스트", "Outside"), encoding="utf-8")
        os.symlink(self.root / "밖.md", self.dir / "아티스트" / "link.md")
        self.put("책 속 인물", "인물", PEOPLE)
        self.assertEqual(self.names(), ["Glass Consort & Players", "Gurn Telva", "Mira Solvang", "Mira Solvang"])

    def test_nfd_folder_names(self):
        with mock.patch.object(notes, "DIRS", tuple(unicodedata.normalize("NFC", d) for d in notes.DIRS)):
            d = self.root / "nfd"
            (d / unicodedata.normalize("NFD", "아티스트")).mkdir(parents=True)
            (d / unicodedata.normalize("NFD", "아티스트") / "a.md").write_text(MIRA, encoding="utf-8")
            self.assertEqual(len(Shelf(d).index().notes), 1)

    def test_added_edited_removed_while_running(self):
        first = self.shelf.index()
        self.assertIs(self.shelf.index(), first, "바뀐 것이 없으면 다시 만들지 않는다")
        p = self.put("작곡가", "발레크", VALLECK)
        self.assertEqual(self.names(), ["Edran Valleck", "Mira Solvang"])
        real, read = Path.read_text, []
        with mock.patch.object(Path, "read_text", lambda path, *a, **kw: read.append(path.name) or real(path, *a, **kw)):
            self.put("아티스트", "Mira Solvang", MIRA.replace("미라 솔방\n", "미라 솔반\n"))
            self.assertIsNotNone(self.shelf.index().find([["미라 솔반"]], "artist"))
        self.assertEqual(read, ["Mira Solvang.md"], "바뀐 파일만 다시 읽는다")
        p.unlink()
        self.assertEqual(self.names(), ["Mira Solvang"])

    def test_unreadable_note(self):
        """iCloud 가 내려받지 않은 노트: 전에 읽은 것을 그대로 쓰고, RETRY 뒤에 다시 읽는다. 처음부터 못 읽으면 없는 셈이다."""
        self.shelf.index()
        self.put("아티스트", "Mira Solvang", MIRA + "새로 적은 말\n")
        self.put("아티스트", "Otto Fennig", note("아티스트", "Otto Fennig"))
        real, blocked = Path.read_text, [True]

        def read(path, *a, **kw):
            if blocked[0] and path.parent.parent == self.dir:
                raise OSError(11, "Resource deadlock avoided")
            return real(path, *a, **kw)
        with mock.patch.object(Path, "read_text", read):
            ix = self.shelf.index()
            self.assertEqual([(n["name"], n["memo"]) for n in ix.notes], [("Mira Solvang", "")])
            blocked[0] = False
            self.assertIs(self.shelf.index(), ix, "RETRY 가 지나기 전에는 다시 읽지 않는다")
            stamp, i, _ = self.shelf._cache
            self.shelf._cache = (stamp, i, 0.0)
            self.assertEqual([(n["name"], n["memo"]) for n in self.shelf.index().notes], [("Mira Solvang", "새로 적은 말"), ("Otto Fennig", "")])

    def test_slow_reading_does_not_hold_the_screen(self):
        gate, real = threading.Event(), Path.read_text

        def slow(path, *a, **kw):
            gate.wait(5)
            return real(path, *a, **kw)
        with mock.patch.object(Path, "read_text", slow), mock.patch.object(notes, "WAIT", 0.05):
            self.assertIsNone(self.shelf.index())
            self.assertIsNone(self.shelf.index())
            gate.set()
            self.assertIsNotNone(self.shelf.index(patient=True), "뒤 일은 첫 읽기가 끝날 때까지 기다린다")

    def test_folder_gone(self):
        self.assertIsNone(Shelf(self.root / "없음").index())

    def test_setting(self):
        for bad in ("/", ".", "..", "../기록/music", "기록/../..", "취미", "취미/x", "비밀번호(민감정보)", "a/민감정보", "",
                    unicodedata.normalize("NFD", "취미")):
            self.assertIsNone(Vault(str(self.root), "볼트", "", "", bad).people_notes, bad)
        self.assertIsNone(Vault(str(self.root), "볼트", "", "").people_notes, "비면 끈다")
        v = Vault(str(self.root), "볼트", "", "", "기록/music")
        self.assertEqual([n["name"] for n in v.people_notes.index().notes], ["Mira Solvang"])
        self.assertTrue(v.people_notes.open_url(self.dir / "아티스트" / "Mira Solvang.md").startswith("obsidian://open?vault="))
        from app import settings
        f = next(f for f in settings.FIELDS if f.key == "people_notes_dir")
        self.assertEqual((f.tab, f.label, f.apply), ("obsidian", "사람 노트 폴더", "restart"))


# ------------------------------------------------------------ 곡 이야기·사람 화면

class App(test_story.StoryBase):
    """보관함(작은 WAV)·노트 폴더·가짜 원천을 다 갖춘 자리. 가짜 원천은 처음에 아무 답도 모른다 — 묻기만 해도 tearDown 이 실패로 만든다."""

    def setUp(self):
        super().setUp()
        self.addCleanup(setattr, story, "on_put", story.on_put)
        story.on_put = None
        people.bump()
        self.dir = self.tmp / "vault" / "music"
        for d in notes.DIRS:
            (self.dir / d).mkdir(parents=True)
        shelf = Vault(str(self.tmp / "vault"), "볼트", "", "", "music").people_notes
        for mod, name, value in ((people, "note_shelf", shelf), (story, "finder", people.Finder)):
            p = mock.patch.object(mod, name, value)
            p.start()
            self.addCleanup(p.stop)

    def put(self, sub, name, text):
        (self.dir / sub / f"{name}.md").write_text(text, encoding="utf-8")

    def song(self, artist, title="Song", album="Album", mb=None, **more):
        s = {"artist": artist, "album": album, "title": title, "length": 200, "composer": ""} | more
        k = story.song_key(s)
        story._put("song", k, s)
        if mb:
            story._put("mb", k, {"found": True, "v": story.MB_VERSION, "id": "r1", "title": title, "credits": {}} | mb)
        return k

    def know(self, *names):
        """위키백과(가짜)가 이 이름들의 글을 안다. 다른 이름은 «없음»으로 답한다."""
        ids = {n: f"Q{i + 1}" for i, n in enumerate(names)}
        self.src.mb = lambda path, params: {"artists": []} if path == "artist" else None

        def wd(params):
            if params.get("action") == "wbsearchentities":
                return {"search": [{"id": ids[params["search"]]}] if params["search"] in ids else []}
            for n, q in ids.items():
                if params.get("ids") == q:
                    return {"entities": test_story.entity(q, n, {"enwiki": n})}
            return {"entities": {}}
        self.src.wd = wd

        def wiki(url):
            hit = next((n for n in names if n.replace(" ", "+") in url or n.replace(" ", "%20") in url), None)
            return test_story.extract(f"{hit} is a musician. " * 9) if hit and "extracts" in url else {"query": {"pages": {"-1": {}}}}
        self.src.wiki = wiki

    @contextlib.contextmanager
    def quiet(self):
        """곡이 막 시작한 때(main._story_quiet): 진짜 원천 함수처럼 밖에 나가기 앞에서 막힌다."""
        def held(*a):
            story._check_hold()
        self.src.mb = self.src.wd = self.src.wiki = self.src.http = held
        with story.holding():
            yield

    def library(self, *albums):
        """(아티스트, 앨범, 곡 이름들) → 보관함을 새로 훑는다."""
        for i, (artist, album, tracks) in enumerate(albums):
            for j, t in enumerate(tracks):
                _util.make_wav(self.tmp / "lib" / "Jazz" / artist / album / f"{j + 1:02d} {t}.wav", 0.2, fill=i * 10 + j)
        st = scanner.scan(str(self.tmp / "lib"), False)
        self.assertIsNone(st["error"], st["error"])
        db.conn().execute("UPDATE tracks SET title = ltrim(title, '0123456789 ')")
        db.conn().commit()
        people.bump()

    def credit(self, name, album, role):
        con = db.conn()
        con.execute("INSERT OR IGNORE INTO people(name) VALUES (?)", (name,))
        con.execute("INSERT OR IGNORE INTO credits(track_id, person_id, role) SELECT t.id, p.id, ? FROM tracks t, albums a, people p "
                    "WHERE t.album_id = a.id AND a.title = ? AND p.name = ?", (role, album, name))
        con.commit()
        people.bump()

    def view(self, name):
        idx = people.index()
        return people.person_view(people.find_name(name, idx), lambda a: {"id": a["id"], "title": a["title"]}, idx)


class Priority(App):
    BIO = {"found": True, "title": "Mira Solvang", "lang": "ko", "text": "받아 둔 위키백과 약력이다. " * 20, "url": "https://ko.wikipedia.org/wiki/x"}

    def test_book_only_never_asks_outside(self):
        """wiki 표시가 없는 노트: 탭·곡 서랍의 미리 받기(지금 곡·다음 곡)·하루 한 번의 다시 확인 모두 위키백과에 묻지 않고 옮기지 않는다."""
        self.put("아티스트", "Mira", MIRA)
        self.put("작곡가", "발레크", VALLECK)
        k = self.song("Mira Solvang", composer="Edran Valleck")
        story._put("artist", story._norm("Mira Solvang"), self.BIO)
        with mock.patch.object(story, "_in_korean", side_effect=AssertionError("옮기지 않는다")):
            for who in (None, 0):
                d = story.artist(k, who)
                self.assertEqual((d["found"], d["name"], [n["type"] for n in d["notes"]]), (True, "Mira Solvang", ["artist"]))
                self.assertNotIn("text", d, "받아 둔 위키백과 글도 보이지 않는다")
            self.assertEqual(story.composer(k)["notes"][0]["name"], "Edran Valleck")
            self.assertEqual(self.src.calls, [])
            # 곡 서랍: 곡 정보·가사·음반·Discogs 는 예전처럼 묻는다. 사람은 묻지 않는다
            self.src.mb = lambda path, params: {"recordings": []} if path == "recording" else {"artists": []} if path == "artist" else None
            self.src.http = lambda url: {"plainLyrics": "라", "syncedLyrics": "", "instrumental": False}
            with mock.patch.object(story, "album", lambda key: {"found": False}):
                self.assertTrue(songstore._steps(k, story._get("song", k), lambda: True))
                story.revalidate(k)
        self.assertEqual([c for c in self.src.calls if c[0] in ("wd", "wiki") or "Valleck" in str(c)], [],
                         "MusicBrainz 의 아티스트 찾기는 곡 정보(musicbrainz)가 한 번 쓴다. 약력을 찾느라 묻는 것은 없다")

    def test_wiki_true_adds_the_bio_below(self):
        self.put("아티스트", "Mira", MIRA.replace("name_ko", "wiki: true\nname_ko"))
        self.know("Mira Solvang")
        d = story.artist(self.song("Mira Solvang"))
        self.assertEqual(d["notes"][0]["name"], "Mira Solvang")
        self.assertTrue(d["text"].startswith("Mira Solvang is a musician."))
        self.assertGreater(len(self.src.calls), 0)

    def test_wiki_true_without_a_page(self):
        self.put("책 속 인물", "인물", PEOPLE)
        k = self.song("Gurn Telva")
        self.know()
        d = story.artist(k)
        self.assertEqual((d["found"], d["notes"][0]["type"]), (True, "person"))
        self.assertIn("위키백과에는", d["wiki_why"])
        self.assertNotIn("text", d)
        self.cfg.use_wikipedia = False
        self.assertIn("꺼", story.artist(k)["wiki_why"])

    def test_offline_and_quiet_start_still_show_the_note(self):
        self.put("책 속 인물", "인물", PEOPLE)
        k = self.song("Gurn Telva")
        with self.quiet():
            d = story.artist(k)
            self.assertTrue(story.waited(), "위키백과 몫은 곡이 자리 잡은 뒤 화면이 다시 묻는다")
        self.assertEqual((d["found"], d["wiki_why"]), (True, story.WAIT_WHY))
        self.src.mb = lambda path, params: {"artists": []}
        self.src.wd = lambda params: OSError("끊김")
        self.src.wiki = lambda url: OSError("끊김")
        d = story.artist(k)
        self.assertEqual((d["found"], d["wiki_why"]), (True, story.OFFLINE_WHY))
        self.assertIsNone(story._get("artist", story._norm("Gurn Telva")), "실패는 저장하지 않는다")

    def test_book_only_in_the_quiet_start_needs_no_wait(self):
        self.put("아티스트", "Mira", MIRA)
        k = self.song("Mira Solvang")
        with self.quiet():
            self.assertTrue(story.artist(k)["found"])
            self.assertFalse(story.waited())

    def test_no_note_is_exactly_as_before(self):
        self.put("아티스트", "Mira", MIRA)
        self.know("Artist One")
        k = self.song("Artist One & Artist Two", composer="Some Writer")
        for fn in (story.artist, story.composer):
            for who in (None, 0):
                got = fn(k, who)
                calls = len(self.src.calls)
                with mock.patch.object(story, "finder", None):
                    self.assertEqual(fn(k, who), got)
                self.assertEqual(len(self.src.calls), calls)
                self.assertNotIn("notes", got)

    def test_vault_off_or_unreadable(self):
        """볼트를 읽을 수 없으면 예전 그대로이고, 다시 읽히면 노트가 보인다(잘못된 채로 굳지 않는다)."""
        self.put("아티스트", "Mira", MIRA)
        self.know("Mira Solvang")
        k = self.song("Mira Solvang")
        away = self.dir.with_name("away")
        self.dir.rename(away)
        d = story.artist(k)
        self.assertTrue(d["text"])
        self.assertNotIn("notes", d)
        away.rename(self.dir)
        d = story.artist(k)
        self.assertEqual(len(d["notes"]), 1)
        self.assertNotIn("text", d)

    def test_note_side_error_does_not_break_the_tab(self):
        self.know("Mira Solvang")
        self.put("아티스트", "Mira", MIRA)
        with mock.patch.object(people, "spellings", side_effect=RuntimeError("시험")):
            self.assertTrue(story.artist(self.song("Mira Solvang"))["text"])

    def test_note_added_and_edited_while_running(self):
        self.know("Mira Solvang")
        k = self.song("Mira Solvang")
        self.assertNotIn("notes", story.artist(k))
        self.put("아티스트", "Mira", MIRA)
        n = len(self.src.calls)
        self.assertNotIn("text", story.artist(k))
        self.put("아티스트", "Mira", MIRA + "\n좋아하는 음반.\n")
        self.assertEqual(story.artist(k)["notes"][0]["memo"], "좋아하는 음반.")
        self.assertEqual(len(self.src.calls), n)


class ManyPeople(App):
    def test_each_person(self):
        """노트가 있는 사람은 책만, 없는 사람은 위키백과. 함께 적힌 이름 전체로는 묻지 않는다."""
        self.put("아티스트", "Mira", MIRA)
        self.know("Artist One")
        k = self.song("Mira Solvang & Artist One")
        d = story.artist(k)
        self.assertEqual((d["name"], [o["name"] for o in d["others"]], self.src.calls), ("Mira Solvang", ["Artist One"], []))
        self.assertTrue(story.artist(k, 1)["text"])
        self.assertFalse([c for c in self.src.calls if "Mira" in str(c)])

    def test_first_without_note(self):
        self.put("아티스트", "Mira", MIRA)
        self.know("Artist One")
        d = story.artist(self.song("Artist One, Mira Solvang"))
        self.assertTrue(d["text"], "차례대로: 글이 있는 첫 사람")
        self.assertEqual([o["name"] for o in d["others"]], ["Mira Solvang"])
        d = story.artist(self.song("Nobody Known, Mira Solvang"))
        self.assertEqual((d["name"], d["passed"], "others" in d), ("Mira Solvang", [{"name": "Nobody Known", "why": "none"}], False))
        self.assertFalse([c for c in self.src.calls if "Solvang" in str(c)])

    def test_quiet_start_shows_whom_we_know(self):
        self.put("아티스트", "Mira", MIRA)
        k = self.song("Artist One, Mira Solvang")
        with self.quiet():
            d = story.artist(k)
            self.assertTrue(story.waited())
        self.assertEqual((d["name"], [o["name"] for o in d["others"]]), ("Mira Solvang", ["Artist One"]))

    def test_whole_credit_note(self):
        self.put("아티스트", "Mira", MIRA)
        self.put("아티스트", "듀오", note("아티스트", "Mira Solvang & Otto Fennig"))
        d = story.artist(self.song("Mira Solvang & Otto Fennig"))
        self.assertEqual((d["notes"][0]["name"], [o["name"] for o in d["others"]]), ("Mira Solvang & Otto Fennig", ["Mira Solvang", "Otto Fennig"]))
        d = story.artist(self.song("Solvang, Mira"))
        self.assertEqual((d["notes"][0]["name"], "others" in d), ("Mira Solvang", False), "«성, 이름»은 한 사람")
        self.put("책 속 인물", "재즈", JAZZ_PEOPLE)
        d = story.artist(self.song("텔바, 구른"))
        self.assertEqual((d["notes"][0]["name"], "others" in d), ("Gurn Telva", False))
        self.assertEqual(self.src.calls, [])

    def test_musicbrainz_credits(self):
        self.put("아티스트", "Mira", MIRA)
        k = self.song("Mira Solvang with Artist One", mb={"artist": "Mira Solvang with Artist One", "artist_ids": ["m1", "a1"],
                                                          "artist_names": ["Mira Solvang", "Artist One"]})
        d = story.artist(k)
        self.assertEqual((d["name"], [o["name"] for o in d["others"]]), ("Mira Solvang", ["Artist One"]))
        self.assertEqual(story.artist(k, 0)["notes"][0]["name"], "Mira Solvang")

    def test_band_leader(self):
        """밴드 글이 없으면 이끄는 사람: 책만 보이는 노트가 있으면 그 사람의 위키백과를 묻지 않는다."""
        self.put("아티스트", "Mira", MIRA)
        story._put("artist", "mb:band", {"found": False, "v": story.ARTIST_MISS_V})
        k = self.song("Solvang Machine", mb={"artist": "Solvang Machine", "artist_ids": ["band"], "artist_names": ["Solvang Machine"]})
        with mock.patch.object(story, "_band_leader", lambda mbid: {"id": "m1", "name": "Mira Solvang"}):
            d = story.artist(k)
        self.assertEqual((d["found"], d["of"], d["notes"][0]["name"], "text" in d), (True, "Solvang Machine", "Mira Solvang", False))


    def test_band_named_after_its_leader(self):
        """제 노트가 없는 «사람 이름 + Quartet»은 이끄는 사람의 노트. 위키백과는 그 사람의 표시를 따른다."""
        self.put("아티스트", "Mira", MIRA)
        for name in ("Mira Solvang Quartet", "The Mira Solvang's Big Band", "미라 솔방 트리오"):
            d = story.artist(self.song(name))
            self.assertEqual((d["found"], d["name"], d["notes"][0]["name"], d["notes"][0]["of"]), (True, name, "Mira Solvang", name))
            self.assertFalse({"of", "text", "wiki_why"} & set(d), "위키백과를 찾아본 것처럼 말하지 않는다")
        self.assertEqual(self.src.calls, [])
        self.assertEqual(story.artist(self.song("Mira Solvang"))["notes"][0]["of"], "", "본인으로 적힌 곡")
        # 함께 적힌 밴드도 저마다
        d = story.artist(self.song("Mira Solvang Quartet, Artist One"), 0)
        self.assertEqual(d["notes"][0]["of"], "Mira Solvang Quartet")
        self.assertEqual(self.src.calls, [])

    def test_band_whose_leader_wants_the_wiki(self):
        self.put("아티스트", "Mira", MIRA.replace("name_ko", "wiki: true\nname_ko"))
        self.know("Mira Solvang Quartet")
        d = story.artist(self.song("Mira Solvang Quartet"))
        self.assertEqual((d["notes"][0]["of"], "of" in d), ("Mira Solvang Quartet", False))
        self.assertTrue(d["text"].startswith("Mira Solvang Quartet is"), "밴드의 글이 있으면 그 글")

    def test_band_without_a_page_shows_the_leaders(self):
        """밴드의 글이 없고 MusicBrainz 에 밴드 주인 표시도 없으면, 노트로 아는 이끄는 사람의 글을 보인다."""
        self.put("아티스트", "Mira", MIRA.replace("name_ko", "wiki: true\nname_ko"))
        self.know("Mira Solvang")
        d = story.artist(self.song("Mira Solvang Quartet"))
        self.assertEqual((d["name"], d["notes"][0]["of"], "of" in d, "wiki_why" in d), ("Mira Solvang Quartet", "Mira Solvang Quartet", False, False))
        self.assertTrue(d["text"].startswith("Mira Solvang is a musician."))
        # 밴드 쪽만 연결에 실패해도 그 사람의 글은 보인다. 둘 다 못 찾으면 까닭을 바르게 적는다
        real, off = story._wiki_of, {"found": False, "why": story.OFFLINE_WHY}
        ask = lambda band, lead: mock.patch.object(story, "_wiki_of", lambda name, mbid, note: dict(band if "Quartet" in name else lead or real(name, mbid, note)))
        for band, lead, want in ((off, None, None), (off, {"found": False, "why": "none"}, story.OFFLINE_WHY),
                                 ({"found": False, "why": "none"}, off, story.OFFLINE_WHY),
                                 ({"found": False, "why": "none"}, {"found": False, "why": "none"}, story._WIKI_WHY["none"])):
            with ask(band, lead):
                self.assertEqual(story.artist(self.song("Mira Solvang Quartet")).get("wiki_why"), want)

    def test_band_with_its_own_note_or_no_leader(self):
        self.put("아티스트", "Mira", MIRA)
        self.put("아티스트", "밴드", note("아티스트", "Mira Solvang Quartet"))
        self.put("작곡가", "발레크", VALLECK)
        self.put("책 속 인물", "인물", PEOPLE)
        self.put("아티스트", "듀오", note("아티스트", "Mira Solvang & Otto Fennig"))
        f = lambda name, role="artist": people.Finder(role)(name)
        self.assertEqual([(n["name"], n["of"]) for n in f("Mira Solvang Quartet")["notes"]], [("Mira Solvang Quartet", "")])
        self.assertEqual(f("Mira Solvang Trio")["notes"][0]["of"], "Mira Solvang Trio")
        for name in ("Solvang Trio", "Valleck Quartet", "The Valleck Ensemble", "Mira Solvang & Otto Fennig Duo", "Nobody Known Trio"):
            for role in ("artist", "composer"):
                self.assertIsNone(f(name, role), f"{name} ({role}): 성만 같거나 여럿이거나 모르는 이름")

    def test_composer_note_on_the_artist_tab(self):
        """작곡가가 아티스트로 적힌 곡: 작곡가 탭이 없으니 아티스트 탭에 내용이 많은 작곡가 노트를 보인다."""
        self.put("아티스트", "a", note("아티스트", "Edran Valleck"))
        self.put("작곡가", "c", VALLECK)
        d = story.artist(self.song("Edran Valleck", composer="Edran Valleck"))
        self.assertEqual([n["type"] for n in d["notes"]], ["composer"])


class Matching(App):
    def test_group_spellings(self):
        """보관함에서 한 사람으로 묶인 다른 표기(손으로 묶음)로도 찾는다."""
        self.put("아티스트", "Mira", MIRA)
        self.library(("M. Solvang", "Glass Harbour", ["Slow Ferry"]))
        k = self.song("M. Solvang")
        self.know()
        self.assertFalse(story.artist(k)["found"])
        self.credit("Mira Solvang", "Glass Harbour", "performer")
        people.merge(people.pkey("M. Solvang"), people.pkey("Mira Solvang"), "M. Solvang")
        n = len(self.src.calls)
        d = story.artist(k)
        self.assertEqual(d["notes"][0]["name"], "Mira Solvang")
        self.assertEqual([i["album_id"] is not None for i in d["notes"][0]["books"][0]["items"]], [True, True, False])
        self.assertEqual(len(self.src.calls), n)

    def test_new_song_with_a_korean_name(self):
        """새로 튼 곡의 이름이 한글 별칭뿐일 때, 별칭에도 없지만 원어 이름을 저장해 둔 때, 같은 MusicBrainz 번호일 때."""
        self.put("아티스트", "Mira", MIRA)
        self.assertEqual(story.artist(self.song("미라 솔방안데르센"))["notes"][0]["name"], "Mira Solvang")
        story._put("origname", story._norm("미라 솔뱅"), {"found": True, "name": "Mira Solvang"})
        self.assertEqual(story.artist(self.song("미라 솔뱅"))["notes"][0]["name"], "Mira Solvang")
        story._put("mbartist", story._norm("Mira Solvang"), {"found": True, "ids": ["m1"], "v": story.MBARTIST_V})
        k = self.song("Solvang Quiet Name", mb={"artist": "Solvang Quiet Name", "artist_ids": ["m1"], "artist_names": ["Solvang Quiet Name"]})
        self.assertEqual(story.artist(k)["notes"][0]["name"], "Mira Solvang")
        self.assertEqual(self.src.calls, [])

    def test_unsafe_original_name_is_not_used(self):
        """라틴↔라틴 짝·여럿을 적은 이름의 짝은 쓰지 않는다(people.origname_ok 와 같은 규칙)."""
        self.put("아티스트", "Mira", MIRA)
        story._put("origname", story._norm("Mina Solberg"), {"found": True, "name": "Mira Solvang"})
        self.assertIsNone(people.Finder("artist")("Mina Solberg"))

    def test_composer_tab_role(self):
        self.put("작곡가", "발레크", VALLECK)
        self.know()
        self.assertEqual(story.composer(self.song("Artist One", composer="발레크"))["notes"][0]["name"], "Edran Valleck")
        self.assertNotIn("notes", story.artist(self.song("발레크")))
        self.assertEqual(self.src.calls and [c for c in self.src.calls if "Edran" in str(c)], [])

    def test_surname_with_a_bigger_library_composer(self):
        """성만 적힌 작곡가: 보관함에 같은 성의 다른 작곡가 곡이 더 많으면 잇지 않는다."""
        self.put("작곡가", "발레크", VALLECK)
        self.library(("Artist One", "Lakes", ["Mist", "Reed"]))
        f = lambda: people.Finder("composer")("Valleck")
        self.credit("Edran Valleck", "Lakes", "composer")
        self.assertIsNotNone(f())
        self.library(("Artist One", "Lakes", ["Mist", "Reed"]), ("Artist Two", "Swing", ["A", "B", "C"]))
        self.credit("Tomas Valleck", "Swing", "composer")
        self.assertIsNone(f())
        self.assertIsNotNone(people.Finder("composer")("Edran Valleck"))

    def test_only_songs_this_person_played(self):
        """남이 연주한 그의 곡은 아티스트 노트에서 잇지 않는다."""
        self.put("아티스트", "Mira", MIRA)
        self.library(("Artist One", "Covers", ["Slow Ferry"]))
        self.credit("Mira Solvang", "Covers", "composer")
        items = lambda: [i["album_id"] for i in people.Finder("artist")("Mira Solvang")["notes"][0]["books"][0]["items"]]
        self.assertEqual(items(), [None] * 3)
        self.library(("Artist One", "Covers", ["Slow Ferry"]), ("Mira Solvang", "Glass Harbour", ["Slow Ferry"]))
        a = db.row("SELECT id FROM albums WHERE title = 'Glass Harbour'")["id"]
        self.assertEqual(items(), [a, a, None], "새 앨범이 들어오면 다시 켜지 않아도 이어진다")


class PersonScreen(App):
    def test_person(self):
        self.library(("Mira Solvang", "Glass Harbour", ["Slow Ferry"]))
        story._put("artist", story._norm("Mira Solvang"), Priority.BIO)
        v = self.view("Mira Solvang")
        self.assertEqual((v["notes"], v["bio"]["text"]), ([], Priority.BIO["text"]), "노트가 없으면 예전 그대로")
        self.put("아티스트", "Mira", MIRA)
        v = self.view("Mira Solvang")
        self.assertEqual(([n["name"] for n in v["notes"]], v["bio"]), (["Mira Solvang"], None))
        self.put("아티스트", "Mira", MIRA.replace("name_ko", "wiki: true\nname_ko"))
        v = self.view("Mira Solvang")
        self.assertEqual((len(v["notes"]), v["bio"]["text"]), (1, Priority.BIO["text"]))

    def test_both_notes(self):
        """아티스트·작곡가 노트가 다 있으면 둘 다. 보관함에서 주로 연주자여도 작곡가 노트가 먼저."""
        self.library(("Artist One", "Lakes", ["Mist"]), ("Pia Norr", "Own Songs", ["A", "B"]))
        self.put("아티스트", "a", note("아티스트", "Pia Norr"))
        self.put("작곡가", "c", note("작곡가", "Pia Norr"))
        self.assertEqual([n["type"] for n in self.view("Pia Norr")["notes"]], ["composer", "artist"])
        self.credit("Pia Norr", "Lakes", "composer")
        self.credit("Pia Norr", "Own Songs", "composer")
        self.assertEqual([n["type"] for n in self.view("Pia Norr")["notes"]], ["composer", "artist"])

    def test_by_name(self):
        story._put("artist", story._norm("Gurn Telva"), Priority.BIO)
        story._put("artist", story._norm("Mira Solvang"), Priority.BIO)
        self.assertIsNotNone(people.by_name("Mira Solvang", dict)["bio"])
        self.put("책 속 인물", "인물", PEOPLE)
        d = people.by_name("구른 텔바", dict)
        self.assertEqual((d["found"], d["notes"][0]["name"], d["notes"][0]["type"]), (False, "Gurn Telva", "person"))
        self.assertIsNotNone(people.by_name("Gurn Telva", dict)["bio"], "«위키백과: 함께»")
        self.assertIsNone(people.by_name("Mira Solvang", dict)["bio"])
        self.assertEqual(people.by_name("Nobody Here", dict)["notes"], [])

    def test_by_name_one_word_composer(self):
        """보관함 밖의 작곡가를 성 하나로 부른 이름. 보관함에 같은 성의 다른 작곡가 곡이 더 많으면 고르지 않는다."""
        self.put("작곡가", "발레크", VALLECK)
        self.put("아티스트", "Mira", MIRA)
        for name in ("발레크", "Valleck", "Edran Valleck"):
            self.assertEqual([n["name"] for n in people.by_name(name, dict)["notes"]], ["Edran Valleck"], name)
        self.assertEqual(people.by_name("Solvang", dict)["notes"], [], "연주자는 성만으로 찾지 않는다")
        self.library(("Artist Two", "Swing", ["A", "B", "C"]))
        self.credit("Tomas Valleck", "Swing", "composer")
        self.assertEqual(people.by_name("Valleck", dict)["notes"], [])

    def test_band_of_a_leader(self):
        """밴드의 사람 화면·이름으로 찾기: 이끄는 사람의 노트들. 그 밴드로 적힌 음반을 잇는다."""
        self.library(("Mira Solvang Quartet", "Glass Harbour", ["Slow Ferry"]))
        story._put("artist", story._norm("Mira Solvang Quartet"), Priority.BIO)
        self.put("아티스트", "Mira", MIRA)
        self.put("작곡가", "Mira", note("작곡가", "Mira Solvang"))
        v = self.view("Mira Solvang Quartet")
        self.assertEqual(([(n["type"], n["of"]) for n in v["notes"]], v["bio"]), ([(t, "Mira Solvang Quartet") for t in ("composer", "artist")], None))
        self.assertEqual([i["album_id"] is not None for i in v["notes"][1]["books"][0]["items"]], [True, True, False])
        self.assertEqual([n["of"] for n in people.by_name("The Mira Solvang Trio", dict)["notes"]], ["The Mira Solvang Trio"] * 2)

    def test_band_screen_borrows_the_leaders_bio(self):
        self.library(("Mira Solvang Trio", "Glass Harbour", ["Slow Ferry"]), ("Mira Solvang", "Alone", ["One"]))
        story._put("artist", story._norm("Mira Solvang"), Priority.BIO)
        self.put("아티스트", "Mira", MIRA)
        self.assertIsNone(self.view("Mira Solvang Trio")["bio"], "책만 보이는 노트")
        self.put("아티스트", "Mira", MIRA.replace("name_ko", "wiki: true\nname_ko"))
        self.assertEqual(self.view("Mira Solvang Trio")["bio"], self.view("Mira Solvang")["bio"])
        self.assertIsNotNone(self.view("Mira Solvang Trio")["bio"])


NODE = shutil.which("node") or next((p for p in ("/opt/homebrew/bin/node", "/usr/local/bin/node") if Path(p).exists()), None)


class Screen(unittest.TestCase):
    def test_notes_html(self):
        """app.js 의 «사람 노트 시작»~«사람 노트 끝»(notesHTML)을 떼어 그린다."""
        if not NODE:
            self.skipTest("node 가 없습니다")
        r = subprocess.run([NODE, str(_util.ROOT / "tests" / "notes_html_check.cjs")], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("모두 통과", r.stdout)

    def test_main_routes(self):
        """main 의 길(설정 → 책장 → 곡 이야기·사람 화면·이름으로 찾기). app.main 은 따로 띄운 파이썬에서 돈다.
        설정에는 볼트 폴더·볼트 이름·사람 노트 폴더만 넣는다: 볼트에 아무것도 쓰지 않고, 청취 기록·CD 노트는 꺼진 채여야 한다."""
        tmp = _util.tmpdir(self)
        home, music = tmp / "home", tmp / "vault" / "기록" / "music"
        for d in ("아티스트", "CD", "청취기록"):
            (music / d).mkdir(parents=True)
        home.mkdir()
        (music / "아티스트" / "Mira.md").write_text(MIRA, encoding="utf-8")
        (music / "CD" / "Glass Harbour.md").write_text("---\nartist: Mira Solvang\nalbum: Glass Harbour\n---\n\n## 감상\n\n잇지 않아야 하는 CD 노트의 글이다. 스무 글자가 넘는다.\n",
                                                       encoding="utf-8")
        (tmp / "vault" / "맨위.md").write_text("읽지 않는다", encoding="utf-8")
        (home / "config.json").write_text(json.dumps({"vault_root": str(tmp / "vault"), "vault_name": "볼트", "people_notes_dir": "기록/music"},
                                                     ensure_ascii=False), encoding="utf-8")
        tree = lambda: {str(p.relative_to(tmp)): (p.stat().st_mtime_ns, p.read_bytes() if p.is_file() else b"") for p in (tmp / "vault").rglob("*")}
        before = tree()
        env = {k: v for k, v in os.environ.items() if not k.startswith("M1975_")}
        env |= {"M1975_HOME": str(home), "M1975_SECRET_STORE": "file", "M1975_FFMPEG": "none", "M1975_ENGINE_FAKE": "1",
                "DESKENGINE_READONLY": "1", "M1975_AM_FAKE": "1", "M1975_COREAUDIO_READONLY": "1", "M1975_NO_ECM": "1", "M1975_NO_PREFILL": "1"}
        p = subprocess.run([_util.PY, str(_util.ROOT / "tests" / "_notes_cases.py")], cwd=_util.ROOT, env=env, capture_output=True, text=True, timeout=120)
        self.assertEqual(p.returncode, 0, p.stderr[-3000:])
        r = json.loads(p.stdout.strip().splitlines()[-1])
        self.assertNotIn("error", r, r.get("error"))
        vault = r.pop("vault")
        self.assertEqual(r, {"tab": ["Mira Solvang", False], "quiet": [True, False], "by_name": [False, ["Mira Solvang"], None],
                             "person": [["Mira Solvang"], None], "url": True, "asked": []})
        self.assertEqual(vault, {"plays": 1, "log_dir": None, "cd_notes": [], "cd_note": None, "story_note": False,
                                 "system": [True, False, False, None], "read": ["Mira.md"]})
        self.assertEqual(tree(), before, "볼트에는 아무것도 쓰지 않는다")


if __name__ == "__main__":
    unittest.main()
