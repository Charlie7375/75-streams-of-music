"""tests/test_people.py 의 PeopleMain 이 따로 띄운 파이썬에서 돌리는 경우들(0.6.0 사람·참여 정보의 main 길). 결과를 마지막 줄에 JSON 으로 낸다.
75 0.5.0. app.main 은 불러오는 순간 설정을 읽으므로 따로 띄운 파이썬에서만 돈다(M1975_HOME=임시 폴더·가짜 엔진·
가짜 Music 앱·CoreAudio 읽기 전용 — 시험이 정한다). 서버의 켜기(startup)는 돌리지 않는다. 진짜 Apple Music 에는 아무것도 보내지 않는다
(osascript 를 맨 먼저 막는다). 밖으로 나가는 요청도 막는다(urlopen).
음원은 임시 폴더의 작은 WAV, 곡 이야기 저장본은 가짜로 넣는다.
"""
import json
import sys
import traceback
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from app import applemusic  # noqa: E402


def _blocked(*a, **kw):
    raise RuntimeError("시험: 막아 두었습니다")


applemusic._run = _blocked
urllib.request.urlopen = _blocked

import _util  # noqa: E402
from app import db, main, people, scanner, story  # noqa: E402

import types  # noqa: E402

story.init()
REQ = types.SimpleNamespace(headers={"content-type": "application/json"}, url=types.SimpleNamespace(path="/시험"))


def setup():
    lib = Path(main.cfg.data_dir).parent / "lib"
    for artist, album, name, fill in (("Keith Jarrett", "Koln", "01 Part I.wav", 0), ("Keith Jarrett", "Standards", "01 Stella.wav", 2),
                                      ("Glenn Gould", "Goldberg", "01 Aria.wav", 4)):
        _util.make_wav(lib / "Jazz" / artist / album / name, 0.2, fill=fill)
    st = scanner.scan(str(lib))
    assert st["error"] is None, st["error"]
    con = db.conn()
    con.execute("UPDATE albums SET label = 'ECM Records', year = '1975' WHERE title = 'Koln'")
    con.execute("UPDATE tracks SET title = 'Goldberg Variations, BWV 988: Aria' WHERE title LIKE '%Aria%'")
    con.execute("INSERT INTO people(name) VALUES ('Johann Sebastian Bach')")
    con.execute("INSERT INTO credits(track_id, person_id, role) SELECT t.id, p.id, 'composer' FROM tracks t, people p "
                "WHERE t.title LIKE 'Goldberg%' AND p.name = 'Johann Sebastian Bach'")
    con.commit()
    aid = db.row("SELECT id FROM albums WHERE title = 'Koln'")["id"]
    song = {"title": "01 Part I", "artist": "Keith Jarrett", "album": "Koln", "album_artist": "Keith Jarrett", "year": "1975",
            "genre": "", "composer": "", "performer": "", "length": 0.2, "source": "1975", "album_id": aid}
    key = story.song_key(song)
    story._put("song", key, song)
    story._put("discogs", key, {"found": True, "artists": ["Keith Jarrett"],
                                "track_credits": {"played": [], "made": [["프로듀서", ["Manfred Eicher"]]]}})
    people.fill_all()
    people.relink()
    return aid


def pid(name):
    return db.row("SELECT id FROM people WHERE name = ?", (name,))["id"]


def cases(aid):
    out = {}
    p = main.person(pid("Keith Jarrett"))
    out["person_keys"] = sorted(p)
    out["person_sections"] = [s["id"] for s in p["sections"]]
    out["person_collab"] = [(c["name"], c["albums"]) for c in p["collaborators"]]
    out["bach_works"] = [w["title"] for w in main.person(pid("Johann Sebastian Bach"))["works"]]
    e = main.person_by_name(name="Manfred Eicher")
    out["eicher"] = {k: e[k] for k in ("found", "pid", "name", "apple")} | {"has_photo": e["person"]["has_photo"],
                                                                           "sections": [s["id"] for s in e["person"]["sections"]]}
    n = main.person_by_name(name="Nobody Here")
    out["nobody"] = {k: n[k] for k in ("found", "pid", "bio_key", "apple")}
    a = main.album(aid)
    out["album_participants"] = sorted((x["name"], x["role"], x["source"]) for x in a["participants"])
    out["album_has_credits"] = "credits" in a
    out["album_artist_parts"] = [(x["text"], x["pid"] is not None) for x in a["artist_parts"]]
    out["albums_all"] = len(main.albums())
    out["albums_label"] = [x["title"] for x in main.albums(label="ECM Records")]
    out["albums_decade"] = [x["title"] for x in main.albums(decade="1970s")]
    out["artists"] = [(x["name"], x["albums"]) for x in main.artists()]
    out["composers"] = [x["name"] for x in main.composers()]
    out["search_people"] = [(x["name"], x["id"] is not None) for x in main.search(q="eicher")["people"]]
    out["links"] = {k: [(x["text"], x["sep"], x["pid"] is not None) for x in v]
                    for k, v in main.people_links(t=["Keith Jarrett & Glenn Gould"]).items()}
    kj, gg = people.pkey("Keith Jarrett"), people.pkey("Glenn Gould")
    out["merge"] = main.people_merge(REQ, {"key": kj, "other": gg})["name"]
    out["artists_after_merge"] = [(x["name"], x["names"]) for x in main.artists()]
    out["unmerge"] = main.people_unmerge(REQ, {"key": gg})["ok"]
    out["artists_after_unmerge"] = len(main.artists())
    try:
        main.people_merge(REQ, {"key": kj, "other": "nosuchperson"})
        out["merge_unknown"] = "no error"
    except main.HTTPException as ex:
        out["merge_unknown"] = ex.status_code
    out["stats"] = main.library_stats()["cache"]["people"]
    h = main.people_harvest_state()
    out["harvest"] = {k: h[k] for k in ("running", "discogs", "musicbrainz", "ready")}
    out["foreign_merge"] = main.people_merge(types.SimpleNamespace(headers={"content-type": "text/plain"}, url=REQ.url),
                                             {"key": kj, "other": gg}).status_code
    out |= am_cases()
    return out


def am_cases():
    """0.5.0: Apple Music 곡 형식 적기(main._am_after_tick)와 곡 목록의 heard(main._am_heard). amdirect 는 가짜 자리로 바꿔 끼운다."""
    from app import amstore, songstore
    out = {}
    now = {"id": "7004", "title": "Part I", "artist": "Keith Jarrett", "album": "The Köln Concert", "position": 5.0, "held": False}
    fmt = {"rate": 96000, "bits": 24, "codec": "ALAC", "tier": "Hi-Res Lossless", "lossless": True}
    restarts = []
    fake = types.SimpleNamespace(source="applemusic", s={"rewound_id": None}, now=lambda: dict(now), stream_format=lambda am: dict(fmt))
    main.amd, songstore.restart = fake, restarts.append
    main.cfg.use_apple_music, main.cfg.am_match_rate = True, True
    main._am_after_tick()
    out["fmt_too_early"] = amstore.format_of("7004")                   # 10초 전에는 적지 않는다
    now["position"] = 12.0
    main._am_after_tick()
    f = amstore.format_of("7004")
    out["fmt_saved"] = {k: f.get(k) for k in ("rate", "bits", "codec", "lossless", "settled", "src")}
    fmt.update(rate=44100, bits=None, codec="AAC", lossless=False)
    main._am_tick_seen["saved"] = ""                                   # 같은 곡을 다시 틀었다: 손실 줄로 무손실을 덮지 않는다
    main._am_after_tick()
    out["fmt_kept_lossless"] = amstore.format_of("7004")["rate"]
    fake.s["rewound_id"] = "7004"
    main._am_after_tick()
    main._am_after_tick()                                               # 같은 되감기는 한 번만
    out["restarts"] = len(restarts)
    main.cfg.am_match_rate = False
    now.update(id="7005")
    main._am_after_tick()
    out["fmt_off"] = amstore.format_of("7005")                          # 레이트 맞추기를 끄면 앱에 묻지 않는다
    items = [{"id": "7004", "title": "Part I"}, {"id": "7005", "title": "Part IIa"}, {"id": None, "title": "?"}]
    heard = main._am_heard(items)
    out["heard"] = [t.get("heard") for t in heard]
    out["heard_copy"] = "heard" not in items[0]
    return out


if __name__ == "__main__":
    try:
        res = cases(setup())
    except Exception:
        res = {"error": traceback.format_exc()}
    print(json.dumps(res, ensure_ascii=False, default=str))
