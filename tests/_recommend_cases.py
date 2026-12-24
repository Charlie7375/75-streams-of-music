"""tests/test_recommend.py 의 test_main_wiring 이 따로 띄운 파이썬에서 돌리는 경우들(0.5.14 추천의 main 길). 결과를 마지막 줄에 JSON 으로 낸다.

app.main 은 불러오는 순간 설정을 읽으므로 따로 띄운 파이썬에서만 돈다(M1975_HOME·볼트는 시험이 만든 임시 폴더, 가짜 엔진·가짜 Music 앱).
서버의 켜기(startup)는 돌리지 않는다. 진짜 Apple Music 에는 아무것도 보내지 않는다(osascript 를 맨 먼저 막는다). 밖으로 나가는 요청도 막고, 시도한 주소를 적는다.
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

from fastapi import HTTPException  # noqa: E402

from app import db, main  # noqa: E402

REQ = SimpleNamespace(headers={"content-type": "application/json", "host": "127.0.0.1:1975", "origin": "http://127.0.0.1:1975"},
                      client=SimpleNamespace(host="127.0.0.1"))


def status(fn, *a):
    try:
        fn(*a)
    except HTTPException as e:
        return e.status_code
    return 200


def cases():
    out = {}
    lib = Path(main.cfg.data_dir).parent / "lib"
    lib.mkdir(parents=True, exist_ok=True)
    con = db.conn()
    for aid, title, plays in ((1, "Seed Album", 12), (2, "Other Album", 0)):
        con.execute("INSERT INTO albums(id, key, title, album_artist, genre_folder, genres) VALUES (?,?,?,?,?,?)",
                    (aid, f"Jazz/Mira Solvang/{title}", title, "Mira Solvang", "Jazz", "Jazz"))
        path = lib / f"{aid}.flac"
        path.write_bytes(b"")
        con.execute("INSERT INTO tracks(id, path, album_id, disc, track_no, title, artist, album_artist, codec, duration, sample_rate, "
                    "bit_depth, play_count) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (aid * 100 + 1, str(path), aid, 1, 1, title, "Mira Solvang", "Mira Solvang", "FLAC", 100.0, 44100, 16, plays))
    con.commit()
    d = main.recommend_get()
    out["kinds"] = [s["kind"] for s in d["sections"]]
    out["books_on"] = d["books"]["on"]
    out["book_titles"] = sorted(it["title"] for s in d["sections"] if s["kind"] == "book" for it in s["items"])
    out["autoplay_default"] = main.cfg.recommend_autoplay
    out["queue_end_off"] = main._queue_end([101])
    r = main.recommend_autoplay(REQ, {"on": True})
    out["autoplay_set"] = [r["autoplay"], main.cfg.recommend_autoplay]
    out["queue_end_on"] = main._queue_end([101]) == [201]
    out["skip_bad"] = status(main.recommend_skip, REQ, {"id": "bad id"})
    out["open_bad"] = status(main.recommend_open, REQ, {"url": "https://example.com/us/album/x/1"})
    out["open_good"] = main.recommend_open(REQ, {"url": "https://music.apple.com/us/album/late-lanterns/123"}) == {"ok": True}
    out["asked"] = list(asked)
    return out


if __name__ == "__main__":
    try:
        res = cases()
    except Exception:
        res = {"error": traceback.format_exc()}
    print(json.dumps(res, ensure_ascii=False, default=str))
