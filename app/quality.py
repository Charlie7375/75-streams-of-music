"""음질별 라이브러리 — 앨범을 형식·레이트·비트로 묶는다(2026-12-14).

- 앨범의 음질은 그 앨범 곡들 가운데 가장 많은 음질이다. 곡마다 음질이 다르면 «섞임»으로 표시한다
  (albums.format 은 가장 좋은 곡의 음질이라 여기서는 쓰지 않는다).
- 같은 앨범이 여러 음질로 있는 것: 앨범 아티스트+제목을 비교용으로 고친 값(obsidian.norm)이 같고 음질이 다른 앨범들.
  제목 뒤의 음질 표시 괄호(«(24-96)»·«[Hi-Res]»·«[SACD]» 등)는 비교에서 뺀다. 보여 주기만 하고 지우지 않는다.
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict

from . import db, scanner
from .obsidian import norm

LOSSY = ("AAC", "MP3", "OGG")


def label(codec: str, sample_rate, bit_depth) -> str:
    """«FLAC 24/96»·«DSD64»·«AAC 44.1kHz». 모르는 값은 빼고 적는다(꾸며 넣지 않는다)."""
    codec = codec or ""
    sr = int(sample_rate or 0)
    bits = int(bit_depth or 0)
    if codec == "DSD" or bits == 1:
        return scanner.format_label("DSD", sr, 1)
    if not codec:
        return "알 수 없음"
    if not sr:
        return codec
    khz = f"{sr / 1000:g}"
    if codec in LOSSY or not bits:
        return f"{codec} {khz}kHz"
    return f"{codec} {bits}/{khz}"


def score(codec: str, sample_rate, bit_depth) -> float:
    return scanner.quality_score(codec or "", int(sample_rate or 0), int(bit_depth or 0))


def album_qualities() -> dict[int, dict]:
    """앨범 id → {label, score, mixed, labels}."""
    per: dict[int, Counter] = defaultdict(Counter)
    best: dict[str, float] = {}
    for t in db.rows("SELECT album_id, codec, sample_rate, bit_depth FROM tracks WHERE album_id IS NOT NULL"):
        lb = label(t["codec"], t["sample_rate"], t["bit_depth"])
        per[t["album_id"]][lb] += 1
        best[lb] = max(best.get(lb, 0.0), score(t["codec"], t["sample_rate"], t["bit_depth"]))
    out = {}
    for aid, c in per.items():
        # 가장 많은 음질. 곡 수가 같으면 더 좋은 쪽
        lb = max(c, key=lambda k: (c[k], best.get(k, 0.0)))
        out[aid] = {"label": lb, "score": best.get(lb, 0.0), "mixed": len(c) > 1,
                    "labels": [k for k, _ in c.most_common()]}
    return out


def groups() -> list[dict]:
    """음질마다 앨범 수. 좋은 음질부터."""
    q = album_qualities()
    g: dict[str, dict] = {}
    for aid, x in q.items():
        e = g.setdefault(x["label"], {"label": x["label"], "albums": 0, "mixed": 0, "score": x["score"], "covers": []})
        e["albums"] += 1
        e["mixed"] += x["mixed"]
    ids_by = defaultdict(list)
    for a in db.rows("SELECT id FROM albums WHERE cover IS NOT NULL ORDER BY added_at DESC"):
        x = q.get(a["id"])
        if x and len(ids_by[x["label"]]) < 4:
            ids_by[x["label"]].append(a["id"])
    for k, e in g.items():
        e["covers"] = ids_by.get(k, [])
    return sorted(g.values(), key=lambda e: (-e["score"], -e["albums"], e["label"]))


def album_ids(lb: str) -> dict[int, bool]:
    """이 음질로 묶인 앨범 id → 섞임 여부."""
    return {aid: x["mixed"] for aid, x in album_qualities().items() if x["label"] == lb}


_Q = (r"(?:\d\s*k?hz\b|\bk?hz\b|\d\s*-?\s*bits?\b|\bhi[\s-]?res\b|\bdsd\d*\b|\bsacd\b|\bflac\b|\bmqa\b|\balac\b|"
      r"\bmp3\b|\baac\b|\b\d{2}\s*[-/]\s*\d{2,3}(?:\.\d)?\b)")
_TAG = re.compile(r"\s*[\(\[\{][^\)\]\}]*?" + _Q + r"[^\)\]\}]*[\)\]\}]", re.I)


def title_key(title: str) -> str:
    return norm(_TAG.sub("", title or ""))


def duplicates() -> list[dict]:
    """같은 앨범(아티스트+제목)이 음질을 달리해 두 벌 넘게 있는 것. 벌마다 좋은 음질부터."""
    q = album_qualities()
    by: dict[tuple, list] = defaultdict(list)
    for a in db.rows("SELECT id, title, album_artist, year, format, genre_folder, added_at FROM albums"):
        x = q.get(a["id"])
        if not x:
            continue
        by[(norm(a["album_artist"]), title_key(a["title"]))].append({
            "id": a["id"], "title": a["title"], "artist": a["album_artist"], "year": a["year"],
            "genre_folder": a["genre_folder"], "quality": x["label"], "mixed": x["mixed"], "score": x["score"]})
    out = []
    for (artist, title), items in by.items():
        if not title or len(items) < 2 or len({i["quality"] for i in items}) < 2:
            continue
        items.sort(key=lambda i: (-i["score"], i["id"]))
        # 제목은 가장 짧은 것(음질 표시 괄호가 없는 쪽)
        out.append({"title": min((i["title"] for i in items), key=len), "artist": items[0]["artist"], "items": items})
    out.sort(key=lambda d: (norm(d["artist"]), norm(d["title"])))
    return out
