"""사람 묶음·참여 정보 — 메타데이터 연결 1단계(내장 음원).

1단계는 내장 음원(보관함). 2단계 Apple Music 연계는 아직 없다(by_name 의 apple 자리만 둔다).

표 셋(app/db.py SCHEMA). 다시 훑어도(scanner) 지우지 않는다.
- people_ext(person_key → mbid·discogs_id·apple_id …): 사람의 바깥 번호.
- people_alias(alias_key → person_key, manual): 다른 표기를 한 사람으로. manual=1 은 사람이 손으로 정한 것 — 자동 묶기(relink)가 지우지도
  덮지도 않는다. alias_key = person_key 인 manual 줄은 «묶지 않음»(자동 묶기가 이 열쇠를 다른 열쇠와 잇지 않는다).
- credits_ext: 태그 밖에서 온 참여(Discogs·MusicBrainz). 열쇠는 albums.key / tracks.path(다시 훑어도 같다). 음반이 보관함에서 빠지면
  줄은 남지만(고아) 조회가 albums 와 이어 보므로 보이지 않는다.

사람 열쇠(person_key)는 이름의 열쇠(pkey)다. people.id 는 이름이 보관함에서 한 번 사라지면 지워졌다 새 번호로 다시 생기므로
(scanner 가 크레딧 없는 사람을 지운다) 열쇠로 쓰지 않는다. 같은 열쇠의 표기(«Daniele di Bonaventura»·«Daniele Di Bonaventura»)는
처음부터 한 사람이다(자동 묶기 규칙 4).

자동 묶기(relink) 규칙 — 이것만 묶는다. 성·이름 순서 뒤집기나 부분 일치로는 묶지 않는다.
 1. MusicBrainz 번호가 같다(받아 둔 곡 정보의 아티스트·작곡가 번호, 이름으로 찾아 하나만 나온 번호). 한 열쇠에 번호가 둘 이상이면 쓰지 않는다.
 2. Discogs 번호가 같다(Discogs 가 같은 사람을 다른 표기로 적은 것 — 0.6.0 부터 받는 Discogs 저장본에만 번호가 있다).
 3. Apple 이 알려 준 한글↔원어 이름(story 의 origname·mbartist 의 alt). 0.6.1: 두 이름 모두 한 사람 이름이고(story.multi_name 아님),
    원래 이름이 라틴 아닌 문자이고 짝이 다른 문자 체계일 때만(origname_ok). 라틴↔라틴은 묶지 않는다. 그 alt 로 찾은 MusicBrainz
    번호도 같은 조건일 때만 그 이름의 번호로 쓴다. Apple 번호(apple_id)가 같다는 이유로는 묶지 않는다.
 4. 이름 열쇠가 같다(악센트·대소문자·«di/Di»·Discogs «(2)»·띄어쓰기·문장부호).
대표 이름: 사람이 손으로 묶은 대상 > 보관함 태그에 가장 많이 쓰인 표기 > Discogs·MusicBrainz 에 가장 많이 나온 표기.
people_ext 의 번호 세 칸은 relink 가 저장본에서 매번 다시 계산한다(규칙에 더는 맞지 않는 번호는 지운다, 0.6.1).
예전 판이 잘못 이은 자동 줄(manual=0)은 다음 relink(켤 때 full_pass)에서 스스로 풀린다. manual=1 줄은 건드리지 않는다.
"""
from __future__ import annotations

import hashlib
import json
import logging
import queue
import re
import threading
import time
import unicodedata
from collections import Counter, defaultdict
from typing import Callable

from . import db, story
from . import notes as app_notes
from .obsidian import nfc, norm

log = logging.getLogger("1975.people")

# ------------------------------------------------------------ 이름 열쇠

_DG_NUM = re.compile(r"\s*\(\d+\)\s*$")


def pkey(name: str | None) -> str:
    """이름 열쇠: Discogs 의 «(2)»·끝의 «*»를 떼고, 악센트·대소문자·띄어쓰기·문장부호를 지운다. 글자는 어느 문자든 남긴다
    (러시아어·그리스어 이름이 빈 열쇠가 되지 않게 — obsidian.norm 은 라틴·한글·일본어·한자만 남긴다)."""
    s = _DG_NUM.sub("", nfc(name)).rstrip("*").strip()
    s = unicodedata.normalize("NFKD", s.casefold())
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[\W_]+", "", unicodedata.normalize("NFC", s))


# ------------------------------------------------------------ 역할 사상표(한 곳)
# 우리 역할: 태그에서 오는 것(albumartist·artist·composer·conductor·ensemble·soloist·performer) + 바깥에서 오는 것.
ROLE_KO = {"albumartist": "앨범 아티스트", "artist": "아티스트", "composer": "작곡", "conductor": "지휘", "ensemble": "악단",
           "soloist": "독주", "performer": "연주", "featured": "피처링", "arranger": "편곡", "lyricist": "작사",
           "producer": "프로듀서", "engineer": "엔지니어", "other": "그 밖"}
ROLES = tuple(ROLE_KO)
SOURCE_KO = {"tag": "태그", "discogs": "Discogs", "mb": "MusicBrainz"}

# Discogs 원문 역할(소문자, [..] 뗀 것) → (우리 역할, 세부)
_EN = {
    "producer": ("producer", ""), "produced by": ("producer", ""), "co-producer": ("producer", "공동 프로듀서"),
    "executive producer": ("producer", "총괄 프로듀서"), "executive-producer": ("producer", "총괄 프로듀서"),
    "engineer": ("engineer", ""), "recording engineer": ("engineer", "녹음"), "recorded by": ("engineer", "녹음"),
    "recording by": ("engineer", "녹음"), "mixed by": ("engineer", "믹스"), "mixing engineer": ("engineer", "믹스"),
    "mastered by": ("engineer", "마스터링"), "remastered by": ("engineer", "리마스터링"), "lacquer cut by": ("engineer", "래커 커팅"),
    "written-by": ("composer", "작사·작곡"), "written by": ("composer", "작사·작곡"), "songwriter": ("composer", "작사·작곡"),
    "composed by": ("composer", ""), "music by": ("composer", ""), "composer": ("composer", ""),
    "lyrics by": ("lyricist", ""), "words by": ("lyricist", ""), "text by": ("lyricist", ""), "libretto by": ("lyricist", "대본"),
    "arranged by": ("arranger", ""), "orchestrated by": ("arranger", "관현악 편곡"),
    "conductor": ("conductor", ""), "orchestra": ("ensemble", "오케스트라"), "ensemble": ("ensemble", ""),
    "choir": ("ensemble", "합창"), "chorus": ("ensemble", "합창"), "featuring": ("featured", ""), "soloist": ("soloist", ""),
    "vocals": ("performer", "보컬"), "lead vocals": ("performer", "리드 보컬"), "backing vocals": ("performer", "코러스"),
    "voice": ("performer", "보컬"), "performer": ("performer", ""), "instruments": ("performer", ""),
    "design": ("other", "디자인"), "photography by": ("other", "사진"), "liner notes": ("other", "해설지"),
    "artwork": ("other", "아트워크"), "art direction": ("other", "아트 디렉션"), "layout": ("other", "레이아웃"),
}
# 곡 이야기가 이미 한국어로 옮겨 저장한 표기(옛 저장본은 원문이 없다 — story._DG_ROLE·_ROLE·_INSTR 의 값) → (역할, 세부)
_KO = {
    "아티스트": ("artist", ""), "프로듀서": ("producer", ""), "총괄 프로듀서": ("producer", "총괄 프로듀서"),
    "엔지니어": ("engineer", ""), "녹음": ("engineer", "녹음"), "믹스": ("engineer", "믹스"), "마스터링": ("engineer", "마스터링"),
    "리마스터링": ("engineer", "리마스터링"), "작사·작곡": ("composer", "작사·작곡"), "작곡": ("composer", ""),
    "작사": ("lyricist", ""), "편곡": ("arranger", ""), "관현악 편곡": ("arranger", "관현악 편곡"), "지휘": ("conductor", ""),
    "오케스트라": ("ensemble", "오케스트라"), "피처링": ("featured", ""), "연주": ("performer", ""),
    "보컬": ("performer", "보컬"), "리드 보컬": ("performer", "리드 보컬"), "코러스": ("performer", "코러스"),
    "디자인": ("other", "디자인"), "사진": ("other", "사진"), "해설지": ("other", "해설지"),
}
_INSTR_KO = set(story._INSTR.values())
_INSTR_RE = re.compile(
    r"piano|guitar|bass|drum|sax|trumpet|violin|viola|cello|flute|clarinet|oboe|bassoon|horn|trombone|tuba|organ|keyboard|"
    r"synth|percussion|vibraphone|marimba|harp|accordion|bandoneon|harmonica|vocal|voice|banjo|mandolin|sitar|tabla|cornet|"
    r"flugelhorn|electronics|celesta|glockenspiel|timpani|cymbal|conga|bongo|piccolo|recorder|ukulele|lute|oud|kora|whistle|"
    r"programmed|sampler|turntable|strings|brass|woodwind|reeds|theremin|melodica|kalimba|udu|cajon|steel pan|zither|"
    r"cimbalom|erhu|gayageum|geomungo|haegeum|daegeum|janggu", re.I)
_MADE_PROD = re.compile(r"produc", re.I)
_MADE_ENG = re.compile(r"engineer|mix|master|record|remaster|transfer|lacquer|edit", re.I)


def map_role(label: str, group: str = "played") -> tuple[str, str]:
    """곡 이야기·Discogs 의 역할 표기 하나 → (우리 역할, 세부). group: played(연주 쪽) | made(제작 쪽).
    모르는 것은 ('other', 원문). 원문 역할의 [..](«Performer [Electric Piano]»)은 세부로 쓴다."""
    raw = (label or "").strip()
    if not raw:
        return "other", ""
    base = re.sub(r"\s*\[.*?\]", "", raw).strip()
    note = re.search(r"\[(.*?)\]", raw)
    low = base.lower()
    if raw in _KO:
        return _KO[raw]
    if raw in _INSTR_KO:
        return "performer", raw
    if low in story._INSTR:
        return "performer", story._INSTR[low]
    if low in _EN:
        role, detail = _EN[low]
        if note and role in ("performer", "other"):
            return ("performer" if _INSTR_RE.search(note.group(1)) or role == "performer" else role), note.group(1)
        return role, detail or (note.group(1) if note else "")
    if _INSTR_RE.search(base):
        return "performer", raw
    if group == "made" or _MADE_PROD.search(base) or _MADE_ENG.search(base):
        if _MADE_PROD.search(base):
            return "producer", raw
        if _MADE_ENG.search(base):
            return "engineer", raw
    return "other", raw


# ------------------------------------------------------------ 작품 묶기(작곡가 화면)
# «작품: 악장»·«작품 - I. 악장»·«작품, Op. N: 악장» 꼴의 앞부분을 작품 이름으로. 꼴이 안 맞으면 묶지 않는다(곡 하나 = 작품 하나).
# 가요·팝 제목의 쌍점(«사랑: 그 쓸쓸함에 대하여»)으로 묶지 않게, 앞부분이 작품 꼴(작품 번호·형식 이름)이거나 뒷부분이 악장 꼴일 때만 묶는다.
_ROMAN = r"(?:[IVXLC]{1,6})"
_MVT_HEAD = re.compile(rf"^\s*(?:{_ROMAN}|\d{{1,3}}|[a-h])\s*[.)]\s*\S", re.I)
_MVT_WORD = re.compile(
    r"^\s*(?:no\.?\s*\d+|nr\.?\s*\d+|var(?:iatio|iation)?\.?\s*\d*|aria|prelude|pr[äa]ludium|praeludium|fugue|fuga|fuge|"
    r"allegr|adagi|andant|largo|larghetto|lento|grave|presto|prestissimo|vivace|moderato|allemande|courante|sarabande|"
    r"gigue|gavotte|bourr[ée]e|menuet|minuet|menuetto|scherzo|rondo|finale|intermezzo|toccata|sinfonia|ouverture|overture|"
    r"chaconne|ciaccona|passacaglia|recitativ|chorale?|choral|tempo di|marcia|introduzione|cadenza|theme|thema)", re.I)
_WORK_FORM = re.compile(
    r"\b(?:op\.?\s*\d|opus\s*\d|bwv\s*\d|k\.?\s*\d|kv\.?\s*\d|hob\.?|d\.?\s*\d|rv\s*\d|woo\s*\d|s\.?\s*\d|l\.?\s*\d|hwv\s*\d|"
    r"sonat|symphon|sinfonie|concert|konzert|suite|partita|variation|quartet|quintet|trio|mass|messe|requiem|cantata|kantate|"
    r"[ée]tude|nocturne|ballade|prelude|fugue|clavier|klavier|oratorio|serenade|divertimento|overture)", re.I)
_DASH_MVT = re.compile(rf"\s+[-–—]\s+(?={_ROMAN}\s*\.|\d{{1,3}}\s*\.)", re.I)


def work_of(title: str | None) -> tuple[str, str] | None:
    """곡 제목 → (작품 이름, 나머지). 작품 꼴이 아니면 None(그 곡 하나가 작품 하나다)."""
    t = nfc(title)
    if not t:
        return None
    m = _DASH_MVT.search(t)
    if m and t[:m.start()].strip():
        return t[:m.start()].strip(), t[m.end():].strip()
    if ": " not in t:
        return None
    parts = t.split(": ")
    last = parts[-1]
    if len(parts) > 2 and (_MVT_HEAD.match(last) or _MVT_WORD.match(last)):
        return ": ".join(parts[:-1]).strip(), last.strip()            # «…, BWV 846: I. Prelude» — 마지막 쌍점 앞이 작품
    head, rest = parts[0].strip(), ": ".join(parts[1:]).strip()
    if head and rest and (_WORK_FORM.search(head) or _MVT_HEAD.match(rest) or _MVT_WORD.match(rest)):
        return head, rest
    return None


def work_key(work: str) -> str:
    return story._norm(work)


# ------------------------------------------------------------ 묶음 색인(읽기)

_rev = 0                     # 사람 표(별칭·참여)가 바뀔 때마다 올린다 — 색인을 다시 만든다
_idx_lock = threading.Lock()
_idx: "Index | None" = None


def bump() -> None:
    global _rev
    _rev += 1


def _signature() -> tuple:
    p = db.row("SELECT COUNT(*) n, COALESCE(MAX(id), 0) m FROM people")
    c = db.row("SELECT COUNT(*) n, COALESCE(MAX(rowid), 0) m FROM credits")
    return _rev, p["n"], p["m"], c["n"], c["m"]


class Index:
    """보관함 사람(people)·바깥 참여(credits_ext)·별칭(people_alias)으로 만든 묶음. 사람 화면·목록·검색이 쓴다."""

    def __init__(self) -> None:
        self.name: dict[int, str] = {}
        self.key: dict[int, str] = {}
        self.pids: dict[str, list[int]] = defaultdict(list)
        self.tagn: Counter = Counter()
        for r in db.rows("SELECT p.id, p.name, COUNT(c.track_id) n FROM people p LEFT JOIN credits c ON c.person_id = p.id GROUP BY p.id"):
            k = pkey(r["name"])
            if not k:
                continue
            self.name[r["id"]], self.key[r["id"]] = r["name"], k
            self.pids[k].append(r["id"])
            self.tagn[r["id"]] = r["n"]
        self.extn: dict[str, Counter] = defaultdict(Counter)
        for r in db.rows("SELECT e.person_key k, e.name, COUNT(*) n FROM credits_ext e JOIN albums a ON a.key = e.album_key "
                         "GROUP BY e.person_key, e.name"):
            if r["name"] and r["name"].strip():          # 빈 표기는 이름으로 쓰지 않는다(0.6.1)
                self.extn[r["k"]][r["name"]] += r["n"]
        self.parent: dict[str, str] = {}
        self.alias_text: dict[str, str] = {}
        self.blocked: set[str] = set()
        self.targets: set[str] = set()
        self.manual: dict[str, str] = {}
        for r in db.rows("SELECT alias_key, person_key, alias, manual FROM people_alias"):
            if r["alias"] and r["alias"].strip():          # 빈 별칭 표기(예전 자동 줄)는 이름으로 쓰지 않는다(0.6.1)
                self.alias_text[r["alias_key"]] = r["alias"].strip()
            if r["alias_key"] == r["person_key"]:
                if r["manual"]:
                    self.blocked.add(r["alias_key"])
                continue
            self.parent[r["alias_key"]] = r["person_key"]
            if r["manual"]:
                self.targets.add(r["person_key"])
                self.manual[r["alias_key"]] = r["person_key"]
        keys = set(self.pids) | set(self.extn) | set(self.parent) | set(self.parent.values())
        self.root: dict[str, str] = {}
        self.members: dict[str, list[str]] = defaultdict(list)
        for k in keys:
            r = self._find(k)
            self.root[k] = r
            self.members[r].append(k)

    def _find(self, k: str) -> str:
        seen = set()
        while k in self.parent and k not in seen:
            seen.add(k)
            k = self.parent[k]
        return k

    # -- 묶음 하나
    def root_of(self, k: str) -> str:
        return self.root.get(k, k)

    def keys_of(self, r: str) -> list[str]:
        return self.members.get(r) or [r]

    def pids_of(self, r: str) -> list[int]:
        return [p for k in self.keys_of(r) for p in self.pids.get(k, [])]

    def rep(self, r: str) -> tuple[int | None, str]:
        """대표(사람 번호, 이름): 손으로 묶은 대상 > 태그에 가장 많이 쓰인 표기 > 바깥 자료에 가장 많이 나온 표기."""
        keys = self.keys_of(r)
        pool = self.pids.get(r, []) if r in self.targets and self.pids.get(r) else [p for k in keys for p in self.pids.get(k, [])]
        if pool:
            pid = max(pool, key=lambda p: (self.tagn[p], -p))
            return pid, self.name[pid]
        ext = Counter()
        for k in keys:
            ext.update(self.extn.get(k, {}))
        if ext:
            return None, max(ext.items(), key=lambda kv: (kv[1], kv[0]))[0]
        return None, self.alias_text.get(r) or next((self.alias_text[k] for k in keys if k in self.alias_text), r)

    def names(self, r: str) -> list[str]:
        """묶음의 표기들(대표 이름 먼저, 그다음 태그에 많이 쓰인 차례, 바깥 자료, 별칭)."""
        out = [self.rep(r)[1]]
        keys = self.keys_of(r)
        for p in sorted((p for k in keys for p in self.pids.get(k, [])), key=lambda p: -self.tagn[p]):
            out.append(self.name[p])
        for k in keys:
            out += [n for n, _ in self.extn.get(k, Counter()).most_common()]
            if k in self.alias_text:
                out.append(self.alias_text[k])
        seen, res = set(), []
        for n in out:
            if n and n.strip() and n not in seen:
                seen.add(n)
                res.append(n)
        return res

    def other_names(self, r: str) -> list[str]:
        """대표 이름과 열쇠가 다른 표기만(«Daniele di Bonaventura»·«Daniele Di Bonaventura» 같은 대소문자 차이는 빼고)."""
        main = pkey(self.rep(r)[1])
        seen, out = {main}, []
        for n in self.names(r)[1:]:
            k = pkey(n)
            if k not in seen:
                seen.add(k)
                out.append(n)
        return out


def index() -> Index:
    """지금 색인(표가 바뀌었으면 다시 만든다 — 수백 명이라 수 밀리초)."""
    global _idx
    sig = _signature()
    with _idx_lock:
        if _idx is None or getattr(_idx, "sig", None) != sig:
            _idx = Index()
            _idx.sig = sig
        return _idx


def root_of_pid(pid: int, idx: Index | None = None) -> str | None:
    idx = idx or index()
    k = idx.key.get(pid)
    return idx.root_of(k) if k else None


def find_name(name: str, idx: Index | None = None) -> str | None:
    """이름(아무 표기) → 묶음 열쇠. 보관함(태그·바깥 참여·별칭)에 없으면 None."""
    idx = idx or index()
    k = pkey(name)
    if not k:
        return None
    if k in idx.root:
        return idx.root[k]
    return None


# ------------------------------------------------------------ 조회: 사람(묶음) → 모든 참여(태그 + 바깥)

def credits_of(r: str, idx: Index | None = None) -> list[dict]:
    """묶음 r 의 참여 전부. 줄마다 album_id·track_id(음반 단위면 None)·role·detail·source(tag|discogs|mb)·name.
    바깥 참여는 지금 보관함에 있는 음반의 것만(음반이 빠진 고아 줄은 거른다). 같은 줄이 여러 곡 이야기에서 와도 한 번만."""
    idx = idx or index()
    keys, pids = idx.keys_of(r), idx.pids_of(r)
    out: list[dict] = []
    if pids:
        q = ",".join("?" * len(pids))
        for c in db.rows(f"SELECT c.track_id, c.role, t.album_id, p.name FROM credits c JOIN tracks t ON t.id = c.track_id "
                         f"JOIN people p ON p.id = c.person_id WHERE c.person_id IN ({q})", pids):
            out.append({"album_id": c["album_id"], "track_id": c["track_id"], "role": c["role"], "detail": "",
                        "source": "tag", "name": c["name"]})
    q = ",".join("?" * len(keys))
    seen = set()
    for e in db.rows(f"SELECT e.track_key, e.role, e.detail, e.source, e.name, a.id album_id, t.id track_id FROM credits_ext e "
                     f"JOIN albums a ON a.key = e.album_key LEFT JOIN tracks t ON e.track_key != '' AND t.path = e.track_key "
                     f"WHERE e.person_key IN ({q})", keys):
        sig = (e["album_id"], e["track_id"], e["role"], e["detail"], e["source"])
        if sig in seen:
            continue
        seen.add(sig)
        out.append({"album_id": e["album_id"], "track_id": e["track_id"], "role": e["role"], "detail": e["detail"],
                    "source": e["source"], "name": e["name"]})
    return out


def ids_of(r: str, idx: Index | None = None) -> dict:
    idx = idx or index()
    keys = idx.keys_of(r)
    q = ",".join("?" * len(keys))
    out = {"mbid": None, "discogs_id": None, "apple_id": None, "wikidata": None}
    for row in db.rows(f"SELECT * FROM people_ext WHERE person_key IN ({q})", keys):
        for k in out:
            if not out[k] and row[k]:
                out[k] = row[k]
    return out


# ------------------------------------------------------------ 이름 나누기(«A, B & C» → 사람마다 링크)

_SEP = re.compile(r"(\s*(?:,|;|&|＆|/|·|\+|\bfeat\.?|\bft\.|\bfeaturing\b|\bwith\b|\band\b)\s*)", re.I)


def _spans(names: list[str], seps: list[str], idx: Index, whole: bool) -> list[dict]:
    out, i, n = [], 0, len(names)
    while i < n:
        best = None
        for j in range(n - 1, i - 1, -1):
            if not whole and i == 0 and j == n - 1 and n > 1:
                continue                           # 줄 전체는 따로 본다(split_names)
            joined = "".join(names[k] + (seps[k] if k < j else "") for k in range(i, j + 1)).strip()
            r = find_name(joined, idx)
            if r:
                best = (j, joined, r)
                break
        j, joined, r = best if best else (i, names[i].strip(), None)
        if joined:
            out.append({"text": joined, "sep": seps[j], "key": r, "pid": idx.rep(r)[0] if r else None})
        elif out:
            out[-1]["sep"] += seps[j]
        i = j + 1
    return out


def split_names(text: str, idx: Index | None = None) -> list[dict]:
    """보이는 이름 줄을 사람마다 나눈다: [{text, sep, key, pid}](key·pid 는 보관함에 없으면 None).
    나눈 사람이 모두 보관함에 있으면 나눈다(태그에 «A, B & C»가 한 이름으로 적혀 있어도 — 사람마다 따로 눌린다).
    아니면 줄 전체가 아는 이름이면(«Simon & Garfunkel») 나누지 않는다. 이어 붙인 조각이 아는 이름이면(«Earth, Wind & Fire») 하나로."""
    idx = idx or index()
    text = nfc(text)
    if not text:
        return []
    toks = _SEP.split(text)
    names, seps = toks[0::2], toks[1::2] + [""]
    parts = _spans(names, seps, idx, whole=False)
    if len(parts) > 1 and all(p["key"] for p in parts):
        return parts
    r = find_name(text, idx)
    if r:
        return [{"text": text, "sep": "", "key": r, "pid": idx.rep(r)[0]}]
    return parts


# ------------------------------------------------------------ 화면용: 사람 화면·음반 화면·목록(main 이 album_card 를 넘긴다)

SECTIONS = (("leader", "리더 음반", ("albumartist",)),
            ("appears", "참여 음반", ("artist", "soloist", "performer", "featured", "other")),
            ("compose", "작곡", ("composer", "lyricist", "arranger")),
            ("conduct", "지휘·앙상블", ("conductor", "ensemble")),
            ("produce", "제작", ("producer", "engineer")))
_ROLE_ORDER = {r: i for i, r in enumerate(ROLES)}
PLAY_EXT_CAP = 500          # 태그 크레딧이 없는 사람(프로듀서 등)을 «바로 재생»할 때 넣는 곡의 끝


def _role_entry(role: str, e: dict) -> dict:
    srcs = sorted(e["sources"], key=lambda s: ("tag", "discogs", "mb").index(s) if s in ("tag", "discogs", "mb") else 9)
    return {"role": role, "role_ko": ROLE_KO.get(role, role), "details": sorted(e["details"]), "tracks": len(e["tracks"]),
            "album_level": e["album_level"], "sources": srcs, "source": None if "tag" in e["sources"] else srcs[0]}


def _by_album(rows: list[dict]) -> dict[int, dict[str, dict]]:
    out: dict[int, dict[str, dict]] = defaultdict(dict)
    for c in rows:
        e = out[c["album_id"]].setdefault(c["role"], {"details": set(), "sources": set(), "tracks": set(), "album_level": False})
        if c["detail"]:
            e["details"].add(c["detail"])
        e["sources"].add(c["source"])
        if c["track_id"]:
            e["tracks"].add(c["track_id"])
        else:
            e["album_level"] = True
    return out


def _in(ids) -> str:
    return ",".join("?" * len(ids))


def bio_of(r: str, idx: Index | None = None) -> dict | None:
    """받아 둔 약력(곡 이야기의 아티스트 글)만. 밖에 묻지 않는다. 없으면 None."""
    idx = idx or index()
    keys = []
    mbid = ids_of(r, idx)["mbid"]
    if mbid:
        keys.append(f"mb:{mbid}")
    keys += [story._norm(n) for n in idx.names(r)]
    for k in dict.fromkeys(keys):
        v = story.saved_bio(k)
        if v and (v.get("text") or v.get("text_ko")):
            return {"text": v.get("text_ko") or v.get("text"), "translated": bool(v.get("text_ko")), "lang": v.get("lang") or "",
                    "url": v.get("url") or "", "title": v.get("title") or "", "key": k}
    return None


def collaborators(r: str, album_ids, idx: Index | None = None, n: int = 20) -> list[dict]:
    """함께한 사람: 이 사람의 음반에 (태그·바깥 참여로) 함께 적힌 사람, 함께한 음반 수 많은 차례 n 명."""
    idx = idx or index()
    aids = list(album_ids)
    if not aids:
        return []
    other: dict[str, set] = defaultdict(set)
    for c in db.rows(f"SELECT DISTINCT p.name, t.album_id FROM credits c JOIN tracks t ON t.id = c.track_id "
                     f"JOIN people p ON p.id = c.person_id WHERE t.album_id IN ({_in(aids)})", aids):
        k = pkey(c["name"])
        if k and idx.root_of(k) != r:
            other[idx.root_of(k)].add(c["album_id"])
    for e in db.rows(f"SELECT DISTINCT e.person_key k, a.id album_id FROM credits_ext e JOIN albums a ON a.key = e.album_key "
                     f"WHERE a.id IN ({_in(aids)})", aids):
        if idx.root_of(e["k"]) != r:
            other[idx.root_of(e["k"])].add(e["album_id"])
    out = []
    for k, al in other.items():
        pid, name = idx.rep(k)
        out.append({"key": k, "id": pid, "name": name, "albums": len(al)})
    out.sort(key=lambda x: (-x["albums"], x["name"].casefold()))
    return out[:n]


def works_of(rows: list[dict]) -> list[dict]:
    """작곡가의 작품: 작곡 참여(태그·곡 단위 바깥 참여)의 곡을 작품으로 묶고(work_of), 작품마다 연주(음반별)를 낸다."""
    tids = sorted({c["track_id"] for c in rows if c["role"] == "composer" and c["track_id"]})
    if not tids:
        return []
    ts = db.rows(f"SELECT t.id, t.title, t.duration, t.artist, t.disc, t.track_no, t.album_id, a.title album, "
                 f"a.album_artist, a.year FROM tracks t JOIN albums a ON a.id = t.album_id WHERE t.id IN ({_in(tids)}) "
                 f"ORDER BY a.year, a.id, t.disc, t.track_no, t.path", tids)
    works: dict[str, dict] = {}
    for t in ts:
        w = work_of(t["title"])
        name, part = (w if w else (nfc(t["title"]), ""))
        k = work_key(name) or str(t["id"])
        wk = works.setdefault(k, {"key": k, "names": Counter(), "tracks": 0, "perf": {}})
        wk["names"][name] += 1
        wk["tracks"] += 1
        p = wk["perf"].setdefault(t["album_id"], {"album_id": t["album_id"], "album": t["album"], "year": t["year"] or "",
                                                  "artist": t["artist"] or t["album_artist"] or "", "duration": 0.0,
                                                  "track_ids": [], "parts": []})
        p["duration"] += t["duration"] or 0
        p["track_ids"].append(t["id"])
        if part:
            p["parts"].append(part)
    out = []
    for wk in works.values():
        perf = list(wk["perf"].values())
        for p in perf:
            p["artist"] = p["artist"].replace("; ", ", ")
        out.append({"key": wk["key"], "title": wk["names"].most_common(1)[0][0], "tracks": wk["tracks"],
                    "grouped": any(p["parts"] for p in perf), "performances": perf})
    out.sort(key=lambda w: (-len(w["performances"]), w["title"].casefold()))
    return out


def play_ids(r: str, rows: list[dict], idx: Index | None = None) -> list[int]:
    """«바로 재생»에 넣을 곡: 태그 크레딧의 곡 전부(예전 person_id 재생과 같은 차례 — 연도·음반·디스크·곡 번호).
    태그 크레딧이 없는 사람(바깥 참여만)은 그 참여의 곡(음반 단위면 음반 전체)을 앞에서 PLAY_EXT_CAP 곡까지."""
    idx = idx or index()
    pids = idx.pids_of(r)
    if pids:
        return [x["id"] for x in db.rows(
            f"SELECT DISTINCT t.id, a.year, a.id aid, t.disc, t.track_no, t.path FROM tracks t JOIN credits c ON c.track_id = t.id "
            f"JOIN albums a ON a.id = t.album_id WHERE c.person_id IN ({_in(pids)}) ORDER BY a.year, a.id, t.disc, t.track_no, t.path", pids)]
    tids = {c["track_id"] for c in rows if c["track_id"]}
    aids = list({c["album_id"] for c in rows if not c["track_id"]})
    if aids:
        tids |= {x["id"] for x in db.rows(f"SELECT id FROM tracks WHERE album_id IN ({_in(aids)})", aids)}
    if not tids:
        return []
    ids = list(tids)
    return [x["id"] for x in db.rows(f"SELECT t.id FROM tracks t JOIN albums a ON a.id = t.album_id WHERE t.id IN ({_in(ids)}) "
                                     f"ORDER BY a.year, a.id, t.disc, t.track_no, t.path", ids)][:PLAY_EXT_CAP]


def person_view(r: str, card: Callable[[dict], dict], idx: Index | None = None) -> dict:
    """사람(묶음) 화면의 새 칸들(0.6.0). main.person 이 기존 칸에 덧붙인다."""
    idx = idx or index()
    rows = credits_of(r, idx)
    by_album = _by_album(rows)
    aids = list(by_album)
    albums = {a["id"]: a for a in db.rows(f"SELECT * FROM albums WHERE id IN ({_in(aids)})", aids)} if aids else {}
    leader = {a for a, rs in by_album.items() if "albumartist" in rs}

    def album_out(aid: int) -> dict:
        rs = by_album[aid]
        roles = [_role_entry(k, rs[k]) for k in sorted(rs, key=lambda k: _ROLE_ORDER.get(k, 99)) if k != "albumartist"]
        return card(albums[aid]) | {"credits": roles, "roles": [x["role_ko"] for x in roles],
                                    "sources": sorted({s for x in roles for s in x["sources"] if s != "tag"})}

    order = lambda aid: ((albums[aid]["year"] or "9999"), (albums[aid]["title"] or "").casefold())
    sections = []
    for sid, title, roles in SECTIONS:
        if sid == "leader":
            ids = leader
        else:
            ids = {a for a, rs in by_album.items() if a not in leader and set(rs) & set(roles)}
        ids = [a for a in ids if a in albums]
        if ids:
            sections.append({"id": sid, "title": title, "roles": list(roles),
                             "albums": [album_out(a) for a in sorted(ids, key=order)]})
    summary: dict[str, dict] = {}
    for aid, rs in by_album.items():
        for role, e in rs.items():
            s = summary.setdefault(role, {"role": role, "role_ko": ROLE_KO.get(role, role), "albums": 0, "tracks": set(),
                                          "sources": set(), "details": Counter()})
            s["albums"] += 1
            s["tracks"] |= e["tracks"]
            s["sources"] |= e["sources"]
            s["details"].update(e["details"])
    role_summary = [{"role": s["role"], "role_ko": s["role_ko"], "albums": s["albums"], "tracks": len(s["tracks"]),
                     "sources": sorted(s["sources"]), "details": [d for d, _ in s["details"].most_common(4)]}
                    for s in sorted(summary.values(), key=lambda s: _ROLE_ORDER.get(s["role"], 99))]
    pid, name = idx.rep(r)
    members = []
    for k in idx.keys_of(r):
        if k == r:
            continue
        names = [n for n in [idx.name[p] for p in idx.pids.get(k, [])] + list(idx.extn.get(k, {})) +
                 ([idx.alias_text[k]] if k in idx.alias_text else []) if n and n.strip()]
        members.append({"key": k, "name": names[0] if names else k, "manual": k in idx.manual})
    return {"key": r, "rep_id": pid, "name": name, "names": idx.other_names(r), "members": members,
            "ids": ids_of(r, idx), "role_summary": role_summary, "sections": sections,
            "collaborators": collaborators(r, albums, idx), "works": works_of(rows),
            "play_ids": play_ids(r, rows, idx), "apple": None} | _notes_and_bio(notes_of(r, rows, idx), bio_of(r, idx))


def album_participants(album_id: int, idx: Index | None = None) -> list[dict]:
    """음반 하나의 참여자(태그 + 바깥): 사람(묶음)·역할마다 한 줄. 악기·세부(details), 출처(source — 태그가 있으면 None)."""
    idx = idx or index()
    a = db.row("SELECT key FROM albums WHERE id = ?", (album_id,))
    if not a:
        return []
    acc: dict[tuple, dict] = {}

    def add(name, role, detail, source, track_id):
        k = pkey(name)
        if not k:
            return
        rt = idx.root_of(k)
        e = acc.setdefault((rt, role), {"details": set(), "sources": set(), "tracks": set(), "album_level": False, "names": Counter()})
        e["names"][name] += 1
        if detail:
            e["details"].add(detail)
        e["sources"].add(source)
        if track_id:
            e["tracks"].add(track_id)
        else:
            e["album_level"] = True

    for c in db.rows("SELECT c.track_id, c.role, p.name FROM credits c JOIN tracks t ON t.id = c.track_id "
                     "JOIN people p ON p.id = c.person_id WHERE t.album_id = ?", (album_id,)):
        add(c["name"], c["role"], "", "tag", c["track_id"])
    for e in db.rows("SELECT e.name, e.role, e.detail, e.source, t.id track_id FROM credits_ext e LEFT JOIN tracks t "
                     "ON e.track_key != '' AND t.path = e.track_key WHERE e.album_key = ?", (a["key"],)):
        add(e["name"], e["role"], e["detail"], e["source"], e["track_id"])
    out = []
    leaders = {rt for (rt, role) in acc if role == "albumartist"}
    for (rt, role), e in acc.items():
        if role == "artist" and rt in leaders and "tag" not in e["sources"]:
            continue                  # Discogs 의 음반 아티스트가 태그의 앨범 아티스트와 같은 사람: 같은 말을 두 번 하지 않는다
        pid, rep = idx.rep(rt)
        out.append(_role_entry(role, e) | {"key": rt, "id": pid, "name": rep, "shown": e["names"].most_common(1)[0][0]})
    out.sort(key=lambda x: (_ROLE_ORDER.get(x["role"], 99), -x["tracks"], x["name"].casefold()))
    return out


def album_filter(rows: list[dict], label: str = "", genre_tag: str = "", year: str = "", decade: str = "") -> list[dict]:
    """음반 목록 거르기(레이블·태그 장르·연도·연대). 레이블·장르는 «; »로 나뉜 값 가운데 하나가 이름 열쇠로 같으면."""
    def parts(v):
        return {pkey(x) for x in (v or "").split(";") if pkey(x)}
    if label:
        k = pkey(label)
        rows = [a for a in rows if k in parts(a["label"])]
    if genre_tag:
        k = pkey(genre_tag)
        rows = [a for a in rows if k in parts(a["genres"])]
    if year:
        y = year.strip()[:4]
        rows = [a for a in rows if (a["year"] or "")[:4] == y]
    if decade:
        d = re.sub(r"\D", "", decade)[:3]
        rows = [a for a in rows if len(d) == 3 and (a["year"] or "")[:3] == d]
    return rows


def by_name(name: str, card: Callable[[dict], dict]) -> dict:
    """이름(아무 표기) → 사람. 보관함(태그·바깥 참여·별칭)에 있으면 pid(태그 사람이면) 또는 person(바깥 참여만인 사람의 화면 칸).
    없으면 found False 와 약력을 찾아볼 곡 이야기 열쇠(story._norm(이름)). apple: 2단계(Apple Music 연계)가 채울 자리."""
    name = nfc(name)
    idx = index()
    r = find_name(name, idx)
    if r:
        pid, rep = idx.rep(r)
        out = {"found": True, "pid": pid, "key": r, "name": rep, "apple": None}
        if pid is None:
            out["person"] = person_view(r, card, idx)
        return out
    bio = None
    v = story.saved_bio(story._norm(name)) if name else None
    if v and (v.get("text") or v.get("text_ko")):
        bio = {"text": v.get("text_ko") or v.get("text"), "translated": bool(v.get("text_ko")), "url": v.get("url") or "",
               "title": v.get("title") or "", "lang": v.get("lang") or ""}
    return {"found": False, "pid": None, "key": None, "name": name, "bio_key": story._norm(name), "apple": None} | \
        _notes_and_bio(Finder("artist").person(name) or Finder("composer").person(name), bio)      # 성만 적은 작곡가(«바흐»)는 뒤쪽이 찾는다


def groups_listing(role_sql: str, idx: Index | None = None) -> list[dict]:
    """목록(아티스트·작곡가)을 묶음 하나에 한 줄로: 태그 크레딧(role_sql 의 역할)이 있는 사람만.
    줄마다 대표 번호·이름, 다른 표기(other_names), 음반 수·곡 수, 표지 음반."""
    idx = idx or index()
    acc: dict[str, dict] = {}
    for x in db.rows(f"SELECT c.person_id pid, t.album_id, c.track_id FROM credits c JOIN tracks t ON t.id = c.track_id "
                     f"WHERE c.role IN ({role_sql})"):
        k = idx.key.get(x["pid"])
        if not k:
            continue
        rt = idx.root_of(k)
        e = acc.setdefault(rt, {"albums": set(), "tracks": set()})
        e["albums"].add(x["album_id"])
        e["tracks"].add(x["track_id"])
    out = []
    for rt, e in acc.items():
        pid, name = idx.rep(rt)
        out.append({"id": pid, "name": name, "names": idx.other_names(rt), "key": rt, "albums": len(e["albums"]),
                    "tracks": len(e["tracks"]), "cover_album": max(e["albums"]),
                    "pids": idx.pids_of(rt)})
    return out


def search_people(nq_match: Callable[[str], bool], idx: Index | None = None) -> list[dict]:
    """찾기: 이름(어느 표기든)이 맞는 사람을 묶음 하나에 한 줄로. 태그 사람은 역할·표지 음반, 바깥 참여만인 사람은 id None."""
    idx = idx or index()
    hit = {rt for rt in set(idx.root.values()) if any(nq_match(n) for n in idx.names(rt))}
    if not hit:
        return []
    tag: dict[str, dict] = {}
    for x in db.rows("SELECT c.person_id pid, c.role, t.album_id FROM credits c JOIN tracks t ON t.id = c.track_id"):
        k = idx.key.get(x["pid"])
        rt = idx.root_of(k) if k else None
        if rt in hit:
            e = tag.setdefault(rt, {"roles": set(), "cover": 0})
            e["roles"].add(x["role"])
            e["cover"] = max(e["cover"], x["album_id"])
    ext: dict[str, set] = defaultdict(set)
    for x in db.rows("SELECT DISTINCT e.person_key k, e.role FROM credits_ext e JOIN albums a ON a.key = e.album_key"):
        rt = idx.root_of(x["k"])
        if rt in hit:
            ext[rt].add(x["role"])
    out = []
    for rt in hit:
        pid, name = idx.rep(rt)
        roles = (tag.get(rt) or {}).get("roles", set()) | ext.get(rt, set())
        if not roles:
            continue
        out.append({"id": pid, "name": name, "names": idx.other_names(rt), "key": rt,
                    "roles_ko": [ROLE_KO.get(x, x) for x in sorted(roles, key=lambda x: _ROLE_ORDER.get(x, 99))],
                    "cover_album": (tag.get(rt) or {}).get("cover") or None})
    out.sort(key=lambda x: (x["id"] is None, x["name"].casefold()))
    return out


def links(texts: list[str]) -> dict:
    """화면의 이름 줄들을 사람마다 나눈다(재생 화면·곡 이야기). {줄: [{text, sep, pid, key}]}."""
    idx = index()
    return {t: split_names(t, idx) for t in dict.fromkeys(texts) if t}


# ------------------------------------------------------------ 사람 노트(0.5.12, app/notes.py)
# 이름 → 내 노트. 미리 짝지어 두지 않고 물을 때마다 찾는다 — 새 앨범·새 스트리밍 곡·새 노트가 서버를 다시 켜지 않아도 이어진다.
# 찾는 차례: 그 이름 → 같은 사람으로 묶인 표기(태그·Discogs·MusicBrainz·손으로 묶음) → 저장해 둔 원어 이름과 같은 MusicBrainz 번호의 표기.
# 밖에 묻지 않는다. 찾은 것도 못 찾은 것도 저장하지 않는다.

note_shelf: app_notes.Shelf | None = None        # 사람 노트 책장. main 이 볼트의 것을 넣는다. None 이면 약력은 위키백과만이다

_stored: dict = {"sig": None, "names": {}, "ids": {}}
_stored_lock = threading.Lock()


def _stored_names() -> tuple[dict[str, set], dict[str, set]]:
    """저장해 둔 한글↔원어 짝과 이름으로 찾은 MusicBrainz 번호: ({열쇠: 다른 표기들}, {열쇠: 번호들}). 저장본이 바뀌면 다시 만든다.
    짝은 자동 묶기와 같은 규칙(origname_ok)을 지난 것만 쓴다. 보관함에 없는 이름(스트리밍 곡)의 짝도 여기에는 있다."""
    r = db.row("SELECT COUNT(*) n, MAX(at) t FROM story_cache WHERE kind IN ('origname', 'mbartist')")
    sig = (str(db._db_path), r["n"], r["t"])
    with _stored_lock:
        if _stored["sig"] != sig:
            names: dict[str, set] = defaultdict(set)
            ids: dict[str, set] = defaultdict(set)
            for kind, field in (("origname", "name"), ("mbartist", "alt")):
                for skey, v in _story_rows(kind):
                    alt = v.get(field)
                    if not v.get("found") or alt and not origname_ok(skey, alt):
                        continue
                    if alt and pkey(alt) and pkey(skey):
                        names[pkey(skey)].add(alt)
                        names[pkey(alt)].add(skey)
                    if kind == "mbartist" and len(v.get("ids") or []) == 1:
                        ids[pkey(skey)].add(v["ids"][0])
            _stored.update(sig=sig, names=names, ids=ids)
        return _stored["names"], _stored["ids"]


def spellings(name: str, mbid: str | None = None, idx: Index | None = None) -> list[list[str]]:
    """한 사람 이름의 표기들을 확실한 차례로 묶은 것: [[그 이름], [같은 묶음의 표기], [저장해 둔 원어 이름·같은 번호의 표기]].
    여러 사람을 적은 이름은 넓히지 않는다. mbid 는 곡의 크레딧에 적힌 번호(있으면)."""
    if story.multi_name(name):
        return [[name]]
    idx = idx or index()
    out, seen = [[name]], {pkey(name)}

    def add(names) -> None:
        tier = []
        for n in names:
            k = pkey(n)
            if k and k not in seen and not story.multi_name(n):
                seen.add(k)
                tier.append(n)
        out.append(tier)

    r = find_name(name, idx)
    add(idx.names(r) + idx.keys_of(r) if r else [])
    names, ids = _stored_names()
    known = [pkey(n) for tier in out for n in tier]
    got = {mbid} if mbid else {ids_of(r, idx)["mbid"]} - {None} if r else set()
    got = got or {i for k in known for i in ids.get(k, ())}
    more = [n for k in known for n in sorted(names.get(k, ()))]
    if len(got) == 1:                    # 번호가 갈리면(같은 이름의 다른 음악가) 번호로는 넓히지 않는다
        i = next(iter(got))
        keys = [x["person_key"] for x in db.rows("SELECT person_key FROM people_ext WHERE mbid = ?", (i,))]
        more += [n for k in keys for n in [k, *idx.names(idx.root_of(k))]] + [k for k, v in ids.items() if v == {i}]
    add(more)
    return out


PLAYING = ("albumartist", "artist", "conductor", "ensemble", "soloist", "performer", "featured")      # 연주로 적힌 역할


def library_of(roots, roles: tuple, idx: Index | None = None) -> dict:
    """보관함에서 이 사람이 그 역할(roles)로 적힌 앨범과 곡: {albums: [(앨범 번호, 제목)], tracks: [(앨범 번호, 곡 제목)]}.
    roots 가 여럿이면(듀오 노트) 모두가 적힌 것만. 음반 단위 참여(Discogs)는 앨범에만 넣는다."""
    idx = idx or index()
    aids: set[int] | None = None
    tids: set[int] | None = None
    for r in roots:
        rows = [c for c in credits_of(r, idx) if c["role"] in roles]
        a, t = {c["album_id"] for c in rows}, {c["track_id"] for c in rows if c["track_id"]}
        aids, tids = a if aids is None else aids & a, t if tids is None else tids & t
    out: dict = {"albums": [], "tracks": []}
    for kind, sql, ids in (("albums", "SELECT id a, title FROM albums WHERE id IN ({}) ORDER BY id", sorted(aids or ())),
                           ("tracks", "SELECT album_id a, title FROM tracks WHERE id IN ({}) ORDER BY album_id, id", sorted(tids or ()))):
        for i in range(0, len(ids), 500):
            out[kind] += [(x["a"], x["title"]) for x in db.rows(sql.format(_in(ids[i:i + 500])), ids[i:i + 500])]
    return out


class Finder:
    """이름 → 보일 노트. 요청 하나에 하나씩 만든다(노트 색인은 한 번만 보고, 같은 이름은 한 번만 찾는다).
    곡 이야기는 story.finder 로 받아 쓴다. 노트 쪽이 실패해도 약력 탭·사람 화면은 노트 없이 돈다."""

    def __init__(self, role: str, song: dict | None = None, patient: bool = False):
        self.role, self.song = role, song
        self.memo: dict[tuple, dict | None] = {}
        try:
            self.ix = note_shelf.index(patient) if note_shelf is not None else None
        except Exception:
            log.exception("사람 노트 색인 실패")
            self.ix = None

    def _show(self, p, found: list[dict], of: str) -> list[dict]:
        """노트 → 보일 자료. 보관함의 같은 사람 음반·곡과 잇는다. 아티스트 노트의 곡은 그가 연주한 것만(남이 연주한 그의 곡은 잇지 않는다).
        of: 이 사람이 이끄는, 제 노트가 없는 밴드. 그 밴드로 적힌 음반도 잇는다."""
        idx, out = index(), []
        if p.notes[0]["duo"]:                     # 듀오·트리오 노트: 그 이름 줄로 적힌 음반과, 모두가 함께 적힌 음반
            r = find_name(p.notes[0]["name"], idx)
            parts = [x["key"] for x in split_names(p.notes[0]["name"], idx)]
            groups = ([[r]] if r else []) + ([parts] if len(parts) > 1 and all(parts) else [])
        else:
            groups = [[r] for r in sorted({idx.root[k] for k in {p.key, pkey(of)}.union(*(n["keys"] for n in p.notes)) if k in idx.root})]
        for n in found:
            roles = PLAYING + ("composer",) if n["type"] == "composer" or "작곡" in n["role"] else PLAYING
            libs = [library_of(g, roles, idx) for g in groups]
            lib = {k: [x for one in libs for x in one[k]] for k in ("albums", "tracks")}
            out.append(app_notes.show(n, lib, self.song, note_shelf.open_url, of))
        return out

    def _search(self, name: str, mbid: str | None):
        p = self.ix.find(spellings(name, mbid), self.role)
        return None if p and p.surname and self._rival(p) else p

    def _lead(self, name: str):
        """제 노트가 없는 밴드(«Mira Solvang Quartet») → 이끄는 사람의 노트. 온 이름이 같은 사람만 — 성만 같거나 단체의 노트면 None."""
        who = app_notes.leader(name)
        p = self.ix.find(spellings(who), "artist") if who else None
        return None if p and any(n["band"] or n["duo"] for n in p.notes) else p

    def _rival(self, p) -> bool:
        """성 하나로 찾은 노트(«Strauss» → Richard Strauss)인데 보관함에는 같은 성의 다른 사람이 작곡한 곡이 더 많은가. 그러면 고르지 않는다."""
        idx = index()
        last = {k for n in p.notes for k in n["last"] | n["sur"]}
        own = {idx.root[k] for k in {p.key}.union(*(n["keys"] for n in p.notes)) if k in idx.root}
        songs = lambda r: len({c["track_id"] for c in credits_of(r, idx) if c["role"] == "composer" and c["track_id"]})
        others = {r for r in set(idx.root.values()) - own if any(pkey(n.split()[-1]) in last for n in idx.names(r) if len(n.split()) > 1)}
        return bool(others) and max(map(songs, others)) > sum(map(songs, own))

    def __call__(self, name: str, mbid: str | None = None, whole: bool = False) -> dict | None:
        """탭 하나에 보일 노트: {name, wiki(위키백과 약력도 함께), notes: [하나], one(한 사람인가)}. 없으면 None.
        whole=True 는 곡에 적힌 이름 줄 전체: 여럿을 적은 노트의 이름과 똑같거나 «성, 이름» 한 사람일 때만."""
        k = (name, mbid, whole)
        if k not in self.memo:
            try:
                self.memo[k] = self._find(name, mbid, whole)
            except Exception:
                log.exception("사람 노트 찾기 실패: %s", name)
                self.memo[k] = None
        return self.memo[k]

    def _find(self, name: str, mbid: str | None, whole: bool) -> dict | None:
        if self.ix is None or not (name or mbid):
            return None
        p = self.ix.whole(name)
        one = p is None or not p.notes[0]["duo"]
        if p is None and (not whole or app_notes.flip(name)):
            p = self.ix.find([[name]], self.role) if whole else self._search(name, mbid)
        of = ""
        if p is None and not whole:
            p, of = self._lead(name), name
        if p is None:
            return None
        n = p.pick()
        out = {"name": n["name"], "wiki": n["wiki"], "one": one, "notes": self._show(p, [n], of)}
        if of:                    # 밴드의 위키백과 글이 없을 때 이 사람의 글을 찾을 번호(보관함에서 알면)
            r = find_name(n["name"])
            out["mbid"] = ids_of(r)["mbid"] if r else None
        return out

    def person(self, name: str, mbid: str | None = None) -> list[dict]:
        """사람 화면에 보일 노트들: 작곡가·아티스트 노트가 다 있으면 둘 다. 제 노트가 없는 밴드면 이끄는 사람의 것."""
        try:
            p, of = self.ix and name and (self.ix.whole(name) or self._search(name, mbid)), ""
            if self.ix and name and not p:
                p, of = self._lead(name), name
            return self._show(p, p.both(), of) if p else []
        except Exception:
            log.exception("사람 노트 찾기 실패: %s", name)
            return []


def notes_of(r: str, rows: list[dict], idx: Index | None = None) -> list[dict]:
    """보관함 사람(묶음)의 노트. rows: credits_of(r). 작곡으로 적힌 곡이 연주로 적힌 곡보다 적지 않으면 작곡가로 찾는다(성만 적은 이름도 맞는다)."""
    if note_shelf is None:
        return []
    idx = idx or index()
    comp = {c["track_id"] or -c["album_id"] for c in rows if c["role"] == "composer"}
    play = {c["track_id"] or -c["album_id"] for c in rows if c["role"] in PLAYING}
    role = "composer" if comp and len(comp) >= len(play) else "artist"
    return Finder(role).person(idx.rep(r)[1], ids_of(r, idx)["mbid"])


def _notes_and_bio(found: list[dict], bio: dict | None) -> dict:
    """사람 화면의 notes 와 bio. 보이는 노트가 모두 «위키백과도 함께»일 때만 받아 둔 위키백과 약력을 낸다.
    이끄는 사람의 노트로 보이는 밴드에 제 약력이 없으면 그 사람의 약력."""
    if bio is None and found and found[0]["of"] and (r := find_name(found[0]["name"])):
        bio = bio_of(r)
    return {"notes": found, "bio": bio if all(n["wiki"] for n in found) else None}


# ------------------------------------------------------------ 바깥 번호 모으기·자동 묶기

def _story_rows(kind: str):
    for r in db.rows("SELECT key, value FROM story_cache WHERE kind = ?", (kind,)):
        try:
            v = json.loads(r["value"])
        except ValueError:
            continue
        if isinstance(v, dict):
            yield r["key"], v


def _script(s: str | None) -> str:
    """이름의 문자 체계(글자가 가장 많은 것): latin·hangul·cjk(한자)·kana·cyrillic·greek… 글자가 없으면 ''."""
    n: Counter = Counter()
    for c in unicodedata.normalize("NFKC", s or ""):
        if c.isalpha():
            w = unicodedata.name(c, "").split(" ", 1)[0]
            n["KANA" if w.startswith(("HIRAGANA", "KATAKANA")) else w] += 1
    return n.most_common(1)[0][0].lower() if n else ""


def origname_ok(name: str | None, alt: str | None) -> bool:
    """규칙 (3) 원어 이름으로 묶어도 되는 짝인가(0.6.1). 이 규칙의 목적은 «안드라스 쉬프 ↔ András Schiff»다.
    - 두 이름 모두 한 사람 이름(story.multi_name 이 아니다 — «A, B & C»를 Apple 에 물어 엉뚱한 한 사람이 나온 일이 있었다)
    - 원래 이름이 라틴 아닌 문자(한글·한자·가나·키릴…)이고, 짝이 그것과 다른 문자 체계(라틴↔라틴은 묶지 않는다)"""
    if not name or not alt or story.multi_name(name) or story.multi_name(alt):
        return False
    a, b = _script(name), _script(alt)
    return bool(a) and a != "latin" and bool(b) and b != a


def _collect_ids() -> tuple[dict[str, set], dict[str, set], list[tuple[str, str, str]], dict[str, str]]:
    """받아 둔 곡 이야기에서 사람 번호와 한글↔원어 짝을 모은다(밖에 묻지 않는다).
    돌려주는 값: (열쇠 → MusicBrainz 번호들, 열쇠 → Discogs 번호들, [(열쇠, 열쇠, 규칙)] 짝, 열쇠 → 본 이름(별칭 표기용))."""
    mb: dict[str, set] = defaultdict(set)
    dg: dict[str, set] = defaultdict(set)
    pairs: list[tuple[str, str, str]] = []
    disp: dict[str, str] = {}

    def seen(n: str | None) -> str:
        k = pkey(n)
        if k and n and n.strip():
            disp.setdefault(k, n.strip())
        return k

    for _, v in _story_rows("mb"):
        if not v.get("found"):
            continue
        for n, i in zip(v.get("artist_names") or [], v.get("artist_ids") or []):
            if seen(n) and i:
                mb[pkey(n)].add(i)
        for c in v.get("composers") or []:
            if seen(c.get("name")) and c.get("id"):
                mb[pkey(c["name"])].add(c["id"])
    for _, v in _story_rows("discogs"):
        if not v.get("found"):
            continue
        for row in (v.get("credits_raw") or []):
            name, _role, _scope, did, canon = (list(row) + [None] * 5)[:5]
            if did:
                for n in (name, canon):
                    if seen(n):
                        dg[pkey(n)].add(str(did))
        for row in v.get("artist_ids") or []:
            name, did, canon = (list(row) + [None] * 3)[:3]
            if did:
                for n in (name, canon):
                    if seen(n):
                        dg[pkey(n)].add(str(did))
    # 보관함 이름마다: 이름으로 찾은 MusicBrainz 번호(하나뿐일 때)·Apple 의 원어 이름(story 의 열쇠는 story._norm(이름))
    names = {r["name"] for r in db.rows("SELECT name FROM people")}
    names |= {r["name"] for r in db.rows("SELECT DISTINCT name FROM credits_ext")}
    by_norm: dict[str, list[str]] = defaultdict(list)
    for n in names:
        by_norm[story._norm(n)].append(n)
    for skey, v in _story_rows("mbartist"):
        for n in by_norm.get(skey, []):
            alt = v.get("alt")
            if alt and not origname_ok(n, alt):
                continue          # 원어 이름으로 찾은 번호는 그 원어 이름이 규칙 (3)에 맞을 때만 이 이름의 번호다(0.6.1)
            ids = v.get("ids") or []
            if v.get("found") and len(ids) == 1:
                mb[pkey(n)].add(ids[0])
            if alt and seen(alt) and pkey(alt) != pkey(n):
                pairs.append((pkey(n), pkey(alt), "origname"))
    for skey, v in _story_rows("origname"):
        alt = v.get("name")
        for n in by_norm.get(skey, []):
            if v.get("found") and origname_ok(n, alt) and seen(alt) and pkey(alt) != pkey(n):
                pairs.append((pkey(n), pkey(alt), "origname"))
    return mb, dg, pairs, disp


def _origname_apple_ids() -> dict[str, str]:
    """Apple 아티스트 번호(원어 이름 저장본에서). 여러 사람 이름이거나, 원어 이름이 규칙 (3)에 맞지 않는(라틴↔라틴 — 엉뚱한
    음악가일 수 있다) 저장본은 쓰지 않는다(0.6.1). 이 번호로는 묶지 않는다 — 같은 저장본의 오류를 물려받기 때문이다."""
    out: dict[str, str] = {}
    names = {r["name"] for r in db.rows("SELECT name FROM people")}
    by_norm: dict[str, list[str]] = defaultdict(list)
    for n in names:
        by_norm[story._norm(n)].append(n)
    for skey, v in _story_rows("origname"):
        if not (v.get("found") and v.get("id")):
            continue
        alt = v.get("name")
        for n in by_norm.get(skey, []):
            if story.multi_name(n) or (alt and not origname_ok(n, alt)):
                continue
            out[pkey(n)] = str(v["id"])
            if alt and pkey(alt):
                out.setdefault(pkey(alt), str(v["id"]))
    return out


_EXT_COLS = ("mbid", "discogs_id", "apple_id")


def _ext_sync(con, want: dict[str, dict]) -> list[tuple[str, str, str]]:
    """people_ext 의 바깥 번호(mbid·discogs_id·apple_id)를 받아 둔 곡 이야기에서 다시 계산한 값으로 맞춘다(0.6.1).
    이 세 칸은 relink 만 쓰는 계산값이다 — 규칙에 더는 맞지 않는 번호(엉뚱한 음악가의 Apple 번호 따위)는 지운다.
    2단계가 다른 곳(Apple Music 앱 따위)에서 번호를 받으면 따로 적을 칸을 둘 것(여기에 적으면 다음 relink 가 지운다).
    지우거나 바꾼 칸 [(열쇠, 칸, 옛 값)]을 돌려준다."""
    now, changed = time.time(), []
    have = {r["person_key"]: r for r in db.rows("SELECT person_key, mbid, discogs_id, apple_id FROM people_ext")}
    for k in set(have) | set(want):
        new = {c: (str(want.get(k, {})[c]) if want.get(k, {}).get(c) else None) for c in _EXT_COLS}
        old = have.get(k)
        if old is None:
            if any(new.values()):
                con.execute("INSERT INTO people_ext(person_key, mbid, discogs_id, apple_id, updated_at) VALUES (?, ?, ?, ?, ?)",
                            (k, *(new[c] for c in _EXT_COLS), now))
            continue
        was = {c: old[c] or None for c in _EXT_COLS}
        if was != new:
            changed += [(k, c, was[c]) for c in _EXT_COLS if was[c] and was[c] != new[c]]
            con.execute("UPDATE people_ext SET mbid = ?, discogs_id = ?, apple_id = ?, updated_at = ? WHERE person_key = ?",
                        (*(new[c] for c in _EXT_COLS), now, k))
    return changed


_relink_lock = threading.Lock()


def relink() -> dict:
    """자동 묶기를 처음부터 다시 한다(규칙 1~3, 4는 열쇠가 이미 같다). manual 줄은 그대로 두고 따른다.
    번호(people_ext)도 이때 다시 계산한다. 예전 자동 줄 가운데 규칙에 더는 맞지 않는 것은 사라진다(풀림, 0.6.1).
    돌려주는 값: {groups 묶음 수, linked 이은 열쇠 수, released 풀린 자동 줄 수, ids_fixed 지우거나 바꾼 번호 칸 수}."""
    with _relink_lock:
        mb, dg, pairs, disp = _collect_ids()
        apple = _origname_apple_ids()
        con = db.conn()
        want: dict[str, dict] = defaultdict(dict)
        for k, ids in mb.items():
            if len(ids) == 1:
                want[k]["mbid"] = next(iter(ids))
        for k, ids in dg.items():
            if len(ids) == 1:
                want[k]["discogs_id"] = next(iter(ids))
        for k, i in apple.items():
            want[k]["apple_id"] = i
        fixed = _ext_sync(con, want)
        con.commit()
        old_auto = [(r["alias_key"], r["person_key"]) for r in db.rows("SELECT alias_key, person_key FROM people_alias WHERE manual = 0")]
        manual = db.rows("SELECT alias_key, person_key FROM people_alias WHERE manual = 1")
        blocked = {r["alias_key"] for r in manual if r["alias_key"] == r["person_key"]}
        targets = {r["person_key"] for r in manual if r["alias_key"] != r["person_key"]}
        parent: dict[str, str] = {}
        why: dict[str, str] = {}

        def find(k: str) -> str:
            path = []
            while parent.get(k, k) != k:
                path.append(k)
                k = parent[k]
            for p in path:
                parent[p] = k
            return k

        def union(a: str, b: str, rule: str, force: bool = False) -> None:
            if not a or not b or a == b:
                return
            if not force and (a in blocked or b in blocked):
                return
            ra, rb = find(a), find(b)
            if ra == rb:
                return
            parent.setdefault(ra, ra)
            parent.setdefault(rb, rb)
            parent[rb] = ra
            why.setdefault(b, rule)
            why.setdefault(a, rule)

        for r in manual:
            if r["alias_key"] != r["person_key"]:
                union(r["person_key"], r["alias_key"], "manual", force=True)
        groups: dict[str, list[str]] = defaultdict(list)
        for k, ids in mb.items():
            if len(ids) == 1:
                groups["mb:" + next(iter(ids))].append(k)
        for k, ids in dg.items():
            if len(ids) == 1:
                groups["dg:" + next(iter(ids))].append(k)
        for g, ks in groups.items():
            for k in ks[1:]:
                union(ks[0], k, "mbid" if g.startswith("mb:") else "discogs")
        for a, b, rule in pairs:
            union(a, b, rule)
        # 묶음마다 뿌리: 손으로 묶은 대상 > 태그 크레딧이 많은 열쇠 > 바깥 참여가 많은 열쇠 > 글자 차례
        tagn: Counter = Counter()
        for r in db.rows("SELECT p.name, COUNT(c.track_id) n FROM people p LEFT JOIN credits c ON c.person_id = p.id GROUP BY p.id"):
            tagn[pkey(r["name"])] += r["n"] + 1
        extn: Counter = Counter({r["k"]: r["n"] for r in db.rows("SELECT person_key k, COUNT(*) n FROM credits_ext GROUP BY person_key")})
        comp: dict[str, list[str]] = defaultdict(list)
        for k in list(parent):
            comp[find(k)].append(k)
        names: dict[str, str] = {}
        for r in db.rows("SELECT name FROM people"):
            if r["name"] and r["name"].strip():
                names.setdefault(pkey(r["name"]), r["name"])
        for r in db.rows("SELECT person_key k, name FROM credits_ext"):
            if r["name"] and r["name"].strip():
                names.setdefault(r["k"], r["name"])
        for k, n in disp.items():                  # 보관함에 없는 표기(«坂本龍一»)도 별칭 줄에 글자로 남긴다(빈칸이 되지 않게)
            names.setdefault(k, n)
        released = [(a, p) for a, p in old_auto if find(a) != find(p)]
        if released:
            log.info("자동 묶음 풀림 %d줄(규칙에 더는 맞지 않음): %s", len(released),
                     ", ".join(f"{names.get(a) or a} ↛ {names.get(p) or p}" for a, p in released[:10]))
        if fixed:
            log.info("바깥 번호 %d칸을 다시 계산해 지우거나 바꿈: %s", len(fixed),
                     ", ".join(f"{names.get(k) or k} {c}" for k, c, _ in fixed[:10]))
        con.execute("DELETE FROM people_alias WHERE manual = 0")
        linked = 0
        for ks in comp.values():
            if len(ks) < 2:
                continue
            root = max(ks, key=lambda k: (k in targets, tagn[k], extn[k], k))
            for k in ks:
                if k == root:
                    continue
                con.execute("INSERT OR IGNORE INTO people_alias(alias_key, person_key, alias, source, manual) VALUES (?, ?, ?, ?, 0)",
                            (k, root, names.get(k, ""), why.get(k, "")))
                linked += 1
        con.commit()
        bump()
        return {"groups": sum(1 for ks in comp.values() if len(ks) > 1), "linked": linked, "released": len(released),
                "ids_fixed": len(fixed)}


# ------------------------------------------------------------ 손으로 묶기·풀기

def merge(alias_key: str, into_key: str, alias: str = "") -> None:
    """alias_key 를 into_key 와 같은 사람으로(사람이 고름). 자동 묶기가 덮지 않는다."""
    if not alias_key or not into_key or alias_key == into_key:
        raise ValueError("같은 사람끼리는 묶을 수 없습니다")
    con = db.conn()
    con.execute("INSERT OR REPLACE INTO people_alias(alias_key, person_key, alias, source, manual) VALUES (?, ?, ?, 'manual', 1)",
                (alias_key, into_key, alias))
    con.commit()
    relink()


def unmerge(key: str, alias: str = "") -> None:
    """key 를 지금 묶음에서 뗀다: 손으로 묶은 줄을 지우고 «묶지 않음»을 적는다(자동 묶기가 다시 잇지 않는다).
    key 에 손으로 묶어 둔 다른 표기(key 를 대상으로 한 manual 줄)는 그대로 key 를 따른다."""
    con = db.conn()
    con.execute("DELETE FROM people_alias WHERE alias_key = ?", (key,))
    con.execute("INSERT INTO people_alias(alias_key, person_key, alias, source, manual) VALUES (?, ?, ?, 'manual', 1)",
                (key, key, alias))
    con.commit()
    relink()


# ------------------------------------------------------------ 곡 이야기 저장본 → credits_ext

_VARIOUS = {"various", "various artists", "va", "여러 아티스트", "unknown artist", "no artist", "[unknown]", "unknown",
            "traditional", "trad", "anonymous", "anon"}


class _Albums:
    """보관함 음반을 곡 이야기의 곡(song)과 잇는 표. 추측으로 잇지 않는다: 곡의 album_id(그 음반 제목과도 맞아야), 또는
    음반 제목 + 앨범 아티스트(없으면 아티스트)가 정확히(norm) 같은 음반이 하나뿐일 때만."""

    def __init__(self) -> None:
        self.by_id = {r["id"]: r for r in db.rows("SELECT id, key, title, album_artist FROM albums")}
        self.by_name: dict[tuple, list] = defaultdict(list)
        for r in self.by_id.values():
            self.by_name[(norm(r["title"]), norm(r["album_artist"]))].append(r)
        self.tracks: dict[int, list] = defaultdict(list)
        for t in db.rows("SELECT id, path, album_id, title FROM tracks"):
            self.tracks[t["album_id"]].append(t)

    def link(self, song: dict) -> tuple[dict | None, dict | None]:
        a = None
        want = norm(song.get("album"))
        if song.get("album_id"):
            a = self.by_id.get(song["album_id"])
            if a and want and norm(a["title"]) != want:
                a = None                         # 저장한 뒤 음반 번호가 다른 음반으로 바뀌었다
        if a is None and want:
            for who in (song.get("album_artist"), song.get("artist")):
                c = self.by_name.get((want, norm(who))) if norm(who) else None
                if c and len(c) == 1:
                    a = c[0]
                    break
        if a is None:
            return None, None
        tt = norm(song.get("title"))
        hits = [t for t in self.tracks.get(a["id"], []) if tt and norm(t["title"]) == tt]
        return a, (hits[0] if len(hits) == 1 else None)


def _rows_discogs(v: dict) -> list[tuple]:
    """Discogs 저장본 → [(이름, 역할, 세부, 범위 track|album, Discogs 번호)]. 음반 아티스트는 artist(음반 단위)."""
    out = []
    for row in v.get("artist_ids") or []:
        name, did, canon = (list(row) + [None] * 3)[:3]
        out.append((canon or name, "artist", "", "album", did))
    if not v.get("artist_ids"):
        for n in v.get("artists") or []:
            out.append((n, "artist", "", "album", None))
    if v.get("credits_raw"):
        for row in v["credits_raw"]:
            name, role, scope, did, canon = (list(row) + [None] * 5)[:5]
            low = re.sub(r"\s*\[.*?\]", "", role or "").strip()
            group = "made" if story._DG_MADE.search(low) else "played"
            r, d = map_role(role, group)
            out.append((canon or name, r, d, scope or "album", did))
    else:                                        # 0.6.0 전 저장본: 화면용으로 옮긴 표기에서(곡·음반 구별이 없어 음반 단위로)
        tc = v.get("track_credits") or {}
        for group in ("played", "made"):
            for label, names in tc.get(group) or []:
                r, d = map_role(label, group)
                for n in names or []:
                    out.append((n, r, d, "album", None))
    return out


def _rows_mb(v: dict) -> list[tuple]:
    """MusicBrainz 저장본(녹음 하나) → [(이름, 역할, 세부, 'track', 번호)]. 다른 음반의 녹음이면(album_match False)
    작품에 붙은 역할(작곡·작사·편곡)만 쓴다 — 연주자·제작진은 다른 녹음의 것일 수 있다."""
    ids = dict(zip(v.get("artist_names") or [], v.get("artist_ids") or []))
    ids.update({c.get("name"): c.get("id") for c in v.get("composers") or [] if c.get("name")})
    only_work = v.get("album_match") is False
    out = []
    tc = v.get("track_credits") or {}
    for group in ("played", "made"):
        for label, names in tc.get(group) or []:
            r, d = map_role(label, group)
            if only_work and r not in ("composer", "lyricist", "arranger"):
                continue
            for n in names or []:
                out.append((n, r, d, "track", ids.get(n)))
    return out


def fill_from_story(skey: str, albums: _Albums | None = None) -> int:
    """곡 이야기 열쇠 하나의 Discogs·MusicBrainz 저장본을 credits_ext 로 옮긴다(그 열쇠의 옛 줄은 바꾼다). 넣은 줄 수.
    곡(song)을 보관함 음반과 이을 수 없으면 아무것도 넣지 않는다."""
    song = story._get("song", skey)
    if not song:
        return 0
    albums = albums or _Albums()
    a, t = albums.link(song)
    con = db.conn()
    con.execute("DELETE FROM credits_ext WHERE origin = ?", (skey,))
    n = 0
    if a:
        now_t = time.time()
        for source, kind, rows_of in (("discogs", "discogs", _rows_discogs), ("mb", "mb", _rows_mb)):
            v = story._get(kind, skey)
            if not v or not v.get("found"):
                continue
            for name, role, detail, scope, ext_id in rows_of(v):
                name = nfc(name)
                k = pkey(name)
                if not k or name.casefold() in _VARIOUS:
                    continue
                track_key = t["path"] if scope == "track" and t else ""
                if scope == "track" and not t and source == "mb":
                    continue                     # 녹음 하나의 크레딧인데 곡을 못 이었다: 음반 전체로 올리지 않는다
                cur = con.execute("INSERT OR IGNORE INTO credits_ext(album_key, track_key, person_key, name, role, detail, source, "
                                  "ext_id, origin, at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                                  (a["key"], track_key, k, name, role, detail or "", source, str(ext_id or ""), skey, now_t))
                n += cur.rowcount
    con.commit()
    bump()
    return n


def fill_all() -> dict:
    """받아 둔 곡 이야기 전부를 다시 옮긴다(켤 때 한 번·다시 훑은 뒤). 밖에 묻지 않는다."""
    albums = _Albums()
    keys = {r["key"] for r in db.rows("SELECT key FROM story_cache WHERE kind IN ('discogs', 'mb')")}
    rows = 0
    for k in keys:
        rows += fill_from_story(k, albums)
    return {"songs": len(keys), "rows": rows}


def stats() -> dict:
    r = db.row("SELECT COUNT(*) n, COUNT(DISTINCT e.album_key) albums, COUNT(DISTINCT e.person_key) people FROM credits_ext e "
               "JOIN albums a ON a.key = e.album_key")
    al = db.row("SELECT COUNT(*) n, COALESCE(SUM(manual), 0) m FROM people_alias WHERE alias_key != person_key")
    return {"name": "참여 정보(Discogs·MusicBrainz)", "files": r["n"], "albums": r["albums"], "people": r["people"],
            "aliases": al["n"], "manual": al["m"], "bytes": 0}


# ------------------------------------------------------------ 뒤 스레드: 켤 때 한 번 + 새 저장본마다 조금씩

_q: "queue.Queue[str]" = queue.Queue()
_need_relink = threading.Event()
_quiet: Callable[[], float] = lambda: 0.0
_scanning: Callable[[], bool] = lambda: False
_scan_done: Callable[[], float | None] = lambda: None
_started = False


def _on_put(kind: str, key: str) -> None:
    if kind in ("mb", "discogs"):
        _q.put(key)
    else:
        _need_relink.set()


def _wait_quiet() -> None:
    """곡이 막 시작한 5초(songstore.QUIET)와 화면 요청이 도는 동안은 기다린다."""
    while True:
        left = _quiet()
        if left <= 0 and not story.foreground_busy():
            return
        time.sleep(min(max(left, 0.2), 5.0))


def full_pass(log_it: bool = True) -> dict:
    """저장본 전부를 다시 옮기고 다시 묶는다(켤 때·다시 훑은 뒤). 켤 때는 기록을 남긴다 — 규칙에 더는 맞지 않아 풀린
    자동 묶음 수도(0.6.1: 예전 판이 잘못 묶은 것은 이때 스스로 풀린다)."""
    r = fill_all()
    l = relink()
    if log_it:
        log.info("참여 정보: 곡 이야기 %d곡에서 %d줄 · 같은 사람 %d묶음(풀림 %d)", r["songs"], r["rows"], l["groups"], l["released"])
    return r | l


def _loop() -> None:
    story.set_background(True)
    last_scan = None
    first = True
    while True:
        try:
            while _scanning():
                time.sleep(2.0)
            done = _scan_done()
            if first or done != last_scan:
                _wait_quiet()
                full_pass(log_it=first)
                first, last_scan = False, done
            keys = set()
            try:
                keys.add(_q.get(timeout=5.0))
                while True:
                    keys.add(_q.get_nowait())
            except queue.Empty:
                pass
            if keys or _need_relink.is_set():
                _wait_quiet()
                albums = _Albums()
                for k in keys:
                    fill_from_story(k, albums)
                _need_relink.clear()
                relink()
        except Exception:
            log.exception("참여 정보 채우기 실패")
            time.sleep(10.0)


def start(quiet: Callable[[], float], scanning: Callable[[], bool], scan_done: Callable[[], float | None]) -> None:
    """서버를 켤 때(main._startup). 곡 이야기의 새 저장본 알림을 받고, 뒤 스레드 하나가 채운다."""
    global _quiet, _scanning, _scan_done, _started
    _quiet, _scanning, _scan_done = quiet, scanning, scan_done
    story.on_put = _on_put
    if not _started:
        _started = True
        threading.Thread(target=_loop, name="people-fill", daemon=True).start()


# ------------------------------------------------------------ «보관함 참여자 채우기»(설정 › 라이브러리, 누를 때만)
# 아직 Discogs·MusicBrainz 저장본이 없는 보관함 음반을 기존 곡 이야기 함수로 천천히 받는다. 저절로 돌지 않는다.
# 요청 간격(MusicBrainz 1초·Discogs 1.1초)·화면 요청 먼저(_yield)·곡이 막 시작한 5초 조용 구간은 곡 이야기의 규칙 그대로다.
# Discogs 는 음반마다 한 번(첫 곡으로 — 음반 단위 크레딧), MusicBrainz 는 곡마다(녹음 단위 크레딧). 토큰이 없으면 MusicBrainz 만.
# 멈추면 그 자리에서 서고, 다시 누르면 아직 저장본이 없는 음반부터 잇는다(받은 것은 저장본이 남아 건너뛴다).

OUTBOUND = "밖으로 보내는 것: 아티스트 이름·음반 제목(Discogs·MusicBrainz), 곡 제목·길이(MusicBrainz)"
_harvest = {"running": False, "stop": False, "done": 0, "total": 0, "current": "", "why": "", "started_at": None,
            "finished_at": None, "fetched": 0}
_harvest_lock = threading.Lock()


def _album_songs(aid: int) -> list[dict]:
    rows = db.rows("SELECT t.id, t.title, t.artist, t.album_artist, t.album_title, t.duration, t.year, t.genres, t.composer, "
                   "a.title a_title, a.album_artist a_artist, a.year a_year, a.genres a_genres FROM tracks t "
                   "JOIN albums a ON a.id = t.album_id WHERE t.album_id = ? ORDER BY t.disc, t.track_no, t.path", (aid,))
    return [{"title": t["title"], "artist": t["artist"] or t["a_artist"], "album": t["a_title"] or t["album_title"],
             "album_artist": t["a_artist"] or t["album_artist"], "year": (t["year"] or t["a_year"] or "")[:4],
             "genre": (t["genres"] or t["a_genres"] or "").replace(";", ", "), "composer": t["composer"], "performer": "",
             "length": t["duration"], "source": "1975", "album_id": aid} for t in rows]


def _pending_albums(use_dg: bool, use_mb: bool) -> list[tuple[int, str]]:
    have = {(r["kind"], r["key"]) for r in db.rows("SELECT kind, key FROM story_cache WHERE kind IN ('discogs', 'mb')")}
    out = []
    for a in db.rows("SELECT id, title FROM albums ORDER BY album_artist COLLATE NOCASE, year, title"):
        songs = _album_songs(a["id"])
        if not songs:
            continue
        keys = [story.song_key(s) for s in songs]
        need = (use_dg and ("discogs", keys[0]) not in have) or (use_mb and any(("mb", k) not in have for k in keys))
        if need:
            out.append((a["id"], a["title"]))
    return out


def harvest_state(cfg=None) -> dict:
    token = bool(getattr(cfg, "discogs_token", "")) if cfg is not None else False
    use_dg = token and story._on("discogs")
    use_mb = story._on("musicbrainz")
    with _harvest_lock:
        st = dict(_harvest)
    st.update(discogs=use_dg, musicbrainz=use_mb, outbound=OUTBOUND if use_dg else
              "밖으로 보내는 것: 아티스트 이름·음반 제목·곡 제목·길이(MusicBrainz). Discogs 토큰이 없어 Discogs 에는 묻지 않습니다",
              ready=use_dg or use_mb,
              why_off="" if (use_dg or use_mb) else "MusicBrainz 와 Discogs 가 모두 꺼져 있습니다(설정 › 서비스)")
    return st


def harvest_start(cfg, fetch_dg: Callable | None = None, fetch_mb: Callable | None = None) -> dict:
    """누를 때만. 이미 돌고 있으면 그대로 둔다. fetch_*: 시험이 가짜를 넣는 자리(기본은 곡 이야기 함수)."""
    st = harvest_state(cfg)
    if not st["ready"]:
        raise ValueError(st["why_off"])
    with _harvest_lock:
        if _harvest["running"]:
            return dict(_harvest)
        _harvest.update(running=True, stop=False, done=0, total=0, current="", why="", started_at=time.time(),
                        finished_at=None, fetched=0)
    token = getattr(cfg, "discogs_token", "") or ""
    fdg = fetch_dg or (lambda key: story.discogs(key, token))
    fmb = fetch_mb or story.musicbrainz
    threading.Thread(target=_harvest_run, args=(st["discogs"], st["musicbrainz"], fdg, fmb), name="people-harvest",
                     daemon=True).start()
    return harvest_state(cfg)


def harvest_stop() -> dict:
    with _harvest_lock:
        _harvest["stop"] = True
        return dict(_harvest)


def _harvest_run(use_dg: bool, use_mb: bool, fdg: Callable, fmb: Callable) -> None:
    story.set_background(True)
    why, late = "", False
    try:
        todo = _pending_albums(use_dg, use_mb)
        with _harvest_lock:
            _harvest["total"] = len(todo)
        for aid, title in todo:
            if _harvest["stop"]:
                why = "멈춤"
                break
            with _harvest_lock:
                _harvest["current"] = title
            songs = _album_songs(aid)
            keys = []
            for i, song in enumerate(songs):
                key = story.song_key(song)
                keys.append(key)
                if story._get("song", key) is None:
                    story._put("song", key, song)
                steps = []
                if use_dg and i == 0 and story._get("discogs", key) is None:
                    steps.append(lambda key=key: fdg(key))
                if use_mb and story._get("mb", key) is None:
                    steps.append(lambda song=song: fmb(song))
                for step in steps:
                    if _harvest["stop"]:
                        break
                    _wait_quiet()
                    story._yield()
                    try:
                        if (step() or {}).get("temporary"):     # MusicBrainz 가 답하지 않는다: 저장하지 않았으니 다음에 다시 누르면 잇는다
                            late = True
                            continue
                        with _harvest_lock:
                            _harvest["fetched"] += 1
                    except story.Held:
                        pass
                    except Exception as e:           # 한 곡이 실패해도 다음으로
                        log.warning("참여자 채우기: «%s» 실패: %s", title, str(e)[:200])
                if _harvest["stop"]:
                    break
            albums = _Albums()
            for key in keys:
                fill_from_story(key, albums)
            if _harvest["stop"]:
                why = "멈춤"
                break
            with _harvest_lock:
                _harvest["done"] += 1
        relink()
        if late and not why:
            why = "끝남. MusicBrainz 가 답하지 않아 일부는 받지 못했습니다. 나중에 다시 누르면 이어서 받습니다"
    except Exception as e:
        log.exception("참여자 채우기 실패")
        why = f"실패: {str(e)[:200]}"
    finally:
        with _harvest_lock:
            _harvest.update(running=False, stop=False, current="", why=why or "끝남", finished_at=time.time())
