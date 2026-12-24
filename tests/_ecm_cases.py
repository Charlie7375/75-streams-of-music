"""tests/test_ecm.py 의 test_main_routes 가 따로 띄운 파이썬에서 돌리는 경우들(0.5.17 ECM 공식 정보의 main 길). 결과를 마지막 줄에 JSON 으로 낸다.

app.main 은 불러오는 순간 설정을 읽으므로 따로 띄운 파이썬에서만 돈다(M1975_HOME 은 시험이 만든 임시 폴더, 가짜 엔진·가짜 Music 앱).
서버의 켜기(startup)는 돌리지 않는다. 진짜 Apple Music 에는 아무것도 보내지 않는다(osascript 를 맨 먼저 막는다). 밖으로 나가는 요청도 막고, 시도한 주소를 적는다.
음반·사람 이름과 페이지 값은 지어낸 것이다.
"""
import json
import sys
import traceback
import urllib.request
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from app import applemusic  # noqa: E402

asked = []


def _blocked(*a, **kw):
    raise RuntimeError("시험: 막아 두었습니다")


def _urlopen(req, *a, **kw):
    asked.append(getattr(req, "full_url", str(req)))
    raise OSError("시험: 막아 두었습니다")


applemusic._run = _blocked
urllib.request.urlopen = _urlopen

import _util  # noqa: E402,F401
from fastapi import HTTPException  # noqa: E402

from app import db, ecm, main, songstore, story  # noqa: E402

REQ = SimpleNamespace(headers={"content-type": "application/json", "host": "127.0.0.1:1975", "origin": "http://127.0.0.1:1975"},
                      client=SimpleNamespace(host="127.0.0.1"), url=SimpleNamespace(path="/시험"))
FOREIGN = SimpleNamespace(headers={"content-type": "text/plain"}, client=REQ.client, url=REQ.url)
PAGE = {"found": True, "id": 1, "url": "https://ecmrecords.com/product/p1/", "title": "River Lamp", "artist": "Nora Fjeld", "catno": "ECM 9001",
        "released": "2018-03-05", "original_release": "", "recorded": "", "people": [{"name": "Pavel Novák", "role": "Piano"}], "tracks": []}


def cases():
    story.init(main.cfg)
    main.cfg.use_apple_music, main.cfg.use_discogs = True, False
    out, finds, con = {}, [], db.conn()

    def find(**f):
        finds.append([f["title"], f["artist"], f["names"]])
        return dict(PAGE) if f["title"] == "River Lamp" else {"found": False, "why": "시험: 없음"}
    ecm.find = find
    for aid, key, title, label, folder in ((1, "ECM/Nora Fjeld/River Lamp", "River Lamp", "ECM Records", "ECM"),
                                           (2, "Jazz/Nora Fjeld/[ECM 9002] Low Tide", "Low Tide", "", "Jazz")):
        con.execute("INSERT INTO albums(id, key, title, album_artist, year, label, genre_folder, format, disc_count, track_count, added_at) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?)", (aid, key, title, "Nora Fjeld", "2018", label, folder, "FLAC", 1, 1, 1.0))
        con.execute("INSERT INTO tracks(id, path, album_id, disc, track_no, title, artist, duration, codec, play_count) VALUES (?,?,?,1,1,?,?,100,'FLAC',0)",
                    (aid * 100, f"/시험/{aid}.flac", aid, "First Drop", "Pavel Novak"))
    con.commit()
    out["album_before"] = [main.album(1)["ecm"], len(finds)]
    song = main._read_song(100)
    skey = story.song_key(song)
    story._put("song", skey, song)
    songstore.quiet_left = lambda k=None: 3.0                      # 곡이 막 시작했다: 화면이 저절로 연 탭은 묻지 않는다
    out["held"] = ["wait" in main.story_album(key=skey, auto=True), len(finds)]
    d = main.story_album(key=skey)
    out["story_tab"] = [(d["alt"].get("ecm") or {}).get("catno"), finds[-1], len(finds)]
    out["album_after"] = [(main.album(1)["ecm"] or {}).get("catno"), len(finds)]
    a2 = db.row("SELECT * FROM albums WHERE id = 2")
    f2 = ecm.album_facts(a2)
    out["folder_number"] = [list(main._album_catno(a2)), f2["catno"], ecm.cache_key(f2["title"], f2["artist"], f2["catno"])]
    # 보관함 밖의 곡(Apple Music)
    lamp = {"title": "First Drop", "album": "River Lamp", "artist": "Pavel Novák", "album_artist": "Pavel Novák", "album_id": None}
    other = {"title": "Night", "album": "Blue Hour", "artist": "Ida Holm", "album_artist": "Ida Holm", "source": "Apple Music", "album_id": None}
    okey = story.song_key(other)
    why = lambda: main._album_alt(okey, other, None, False).get("ecm_why")        # noqa: E731
    out["stream_known"] = [(main._album_alt("k", lamp, None, False).get("ecm") or {}).get("catno"), len(finds), len(ecm._asked)]
    main._ecm_after(okey, other)
    out["no_evidence"] = [len(ecm._asked), why()]
    story._put("discogs", okey, {"found": True, "labels": ["Blue Label 1"], "catnos": [], "v": story.DG_V})
    main._ecm_after(okey, other)
    out["other_label"] = len(ecm._asked)
    story._put("applealbum", "ida holm|blue hour", {"found": True, "label": "ECM Records GmbH", "v": story.APPLE_V})
    main._ecm_after(okey, other)
    out["evidence"] = [len(ecm._asked), len(finds)]
    ecm._serve_asked()
    out["served"] = [finds[-1], why()]
    main._ecm_after(skey, other | {"album_id": 1})
    out["library_song"] = len(ecm._asked)
    row = {"id": "7001", "title": "First Drop", "artist": "Pavel Novák", "album_artist": "Nora Fjeld", "year": 2018, "length": 100, "disc": 1, "no": 1}
    main.music.album = lambda name: {"total": 1, "items": [dict(row)]}
    out["am_album"] = [(main.am_album("River Lamp", "Nora Fjeld")["ecm"] or {}).get("catno"), main.am_album("Plain Red", "Nora Fjeld")["ecm"]]
    out["status"] = {k: v for k, v in main.ecm_status().items() if k in ("total", "found", "pending", "on")}
    got = [main.ecm_fetch(REQ)["running"], main.ecm_fetch(FOREIGN).status_code]
    main.cfg.use_ecm = False
    try:
        main.ecm_fetch(REQ)
        got.append(200)
    except HTTPException as e:
        got.append(e.status_code)
    out["fetch"] = got
    out["wired"] = [story.ecm_recheck is main._ecm_recheck, ecm.catno_of(a2) == "ECM 9002"]
    out["asked"] = [u for u in asked if "itunes.apple.com" not in u]          # 원어 이름 찾기(Apple 공개 검색)는 쓰던 원천이다. 위에서 막혔다
    return out


if __name__ == "__main__":
    try:
        res = cases()
    except Exception:
        res = {"error": traceback.format_exc()}
    print(json.dumps(res, ensure_ascii=False, default=str))
