"""tests/test_prefill.py 의 Main 이 따로 띄운 파이썬에서 돌리는 경우들(0.5.20 내 음반 미리 받기의 main 길). 결과를 마지막 줄에 JSON 으로 낸다.

app.main 은 불러오는 순간 설정을 읽으므로 따로 띄운 파이썬에서만 돈다(임시 M1975_HOME, 가짜 엔진·가짜 Music 앱). 서버의 켜기(startup)는
돌리지 않는다. 밖의 원천은 urlopen 자리에서 지어낸 답(test_prefill.Web)이 답한다. 기다리기(story·prefill 의 time.sleep)는 건너뛴다.
"""
import json
import sys
import time
import traceback
import types
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from test_prefill import Web  # noqa: E402

web = Web()
urllib.request.urlopen = web

from app import db, ecm, loudness, main, people, prefill, songstore, story  # noqa: E402

FAST = types.SimpleNamespace(sleep=lambda s: None, time=time.time, monotonic=time.monotonic)
SONGS = [(1, "Glass", "Mira Solvang", ["Gold", "Green"], "2001"), (2, "North", "Tomas Vale", ["Noon", "Night", "Lost"], "")]
OURS = ("prefill", "checked")            # 저마다의 표시: 미리 받기의 표 · 곡 서랍의 «확인함»


def rows():
    return {f"{r['kind']}/{r['key']}": {k: v for k, v in json.loads(r["value"]).items() if k != "at"}
            for r in db.rows("SELECT kind, key, value FROM story_cache") if r["kind"] not in OURS}


def play(tid):
    """대기열의 곡 하나를 튼 것처럼: main 이 지금 곡을 알려 주고, 곡 서랍이 받고, 화면이 곡 이야기의 탭을 차례로 연다."""
    main.player.snapshot = lambda: {"current_track_id": tid, "state": "playing"}
    song = main.current_song()
    key = story.song_key(song)
    songstore._watch.update(key=key)
    assert songstore._current(key, song, {})
    main.story_now()
    for tab in (main.story_artist, main.story_composer, main.story_discogs, main.story_fill, main.story_album):
        tab(key)


def cases():
    out = {}
    cfg = main.cfg
    cfg.discogs_token = "t"
    story.init(cfg)
    songstore._cfg = cfg
    story.time = prefill.time = FAST
    con = db.conn()
    for aid, title, who, songs, year in SONGS:
        con.execute("INSERT INTO albums(id, key, title, album_artist, year, genres, added_at) VALUES (?,?,?,?,?,?,1)",
                    (aid, f"Jazz/{who}/{title}", title, who, year, "Jazz; Piano"))
        for n, s in enumerate(songs):       # 태그가 다 찬 곡과 빈 곡(음반의 값으로 채운다)을 섞는다
            con.execute("INSERT INTO tracks(id, path, album_id, disc, track_no, title, artist, album_artist, album_title, composer, year, genres, duration) "
                        "VALUES (?,?,?,1,?,?,?,?,?,?,?,?,100.5)", (aid * 10 + n, f"/x/{title}/{n}.flac", aid, n, s, who if n else None, who if n else None,
                                                                   title, "Arne Holt", "2001-05-01" if n else None, None if n else "Jazz;Solo"))
    con.commit()
    mine = {r["id"]: r["song"] for r in main._prefill_songs()}
    out["songs_same"] = [mine[t] == main._track_song(t) == main._next_song(f"lib:{t}") == main._read_song(t) for t in sorted(mine)]

    prefill.start(cfg, main._prefill_songs, main._read_song, main._prefill_rep, lambda: False, lambda: 1.0, main._prefill_others)
    assert not prefill._started
    story.set_background(True)
    out["rep"] = [main._prefill_rep(1)["title"]]
    assert prefill.run_once() == prefill.EVERY
    before = rows()
    n = len(web.calls)
    for t in sorted(mine):
        play(t)
    out["asked"] = [n, len(web.calls) - n]
    con.execute("DELETE FROM story_cache")
    con.commit()
    story._put("mb", story.song_key(mine[11]), {"found": True, "album": {"rg": "rg-Glass"}})
    out["rep"] += [main._prefill_rep(1)["title"], main._prefill_rep(99)]
    con.execute("DELETE FROM story_cache")
    con.commit()
    for t in sorted(mine):
        play(t)
    after = rows()
    out["kinds"] = sorted({k.split("/")[0] for k in before})
    out["only_prefill"], out["only_playing"] = sorted(set(before) - set(after)), sorted(set(after) - set(before))
    out["different"] = [k for k in before if k in after and before[k] != after[k]]

    said = [main._prefill_others()]
    for box, on, off in ((people._harvest, {"running": True}, {"running": False}), (loudness._job, {"running": True}, {}),
                         (loudness._job, {"paused": "재생 중"}, {"running": False, "paused": ""}),
                         (ecm._run, {"running": True, "phase": "fetch"}, {}), (ecm._run, {"phase": "search"}, {"running": False, "phase": ""})):
        box.update(on)
        said.append(main._prefill_others())
        box.update(off)
    out["others"] = said
    return out


if __name__ == "__main__":
    try:
        res = cases()
    except Exception:
        res = {"error": traceback.format_exc()}
    print(json.dumps(res, ensure_ascii=False, default=str))
