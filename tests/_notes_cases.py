"""tests/test_notes.py 의 test_main_routes 가 따로 띄운 파이썬에서 돌리는 경우들(0.5.12 사람 노트의 main 길). 결과를 마지막 줄에 JSON 으로 낸다.

app.main 은 불러오는 순간 설정을 읽으므로 따로 띄운 파이썬에서만 돈다(M1975_HOME·볼트는 시험이 만든 임시 폴더, 가짜 엔진·가짜 Music 앱).
서버의 켜기(startup)는 돌리지 않는다. 진짜 Apple Music 에는 아무것도 보내지 않는다(osascript 를 맨 먼저 막는다). 밖으로 나가는 요청도 막고, 시도한 주소를 적는다.
"""
import json
import sys
import threading
import traceback
import urllib.request
from pathlib import Path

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

import _util  # noqa: E402
from app import db, main, people, scanner, songstore, story  # noqa: E402
from app.player import record_play  # noqa: E402

story.init()


def cases():
    root, read, real = Path(main.cfg.vault_root), [], Path.read_text

    def read_text(path, *a, **kw):
        if root in path.parents:
            read.append(path.name)
        return real(path, *a, **kw)
    Path.read_text = read_text
    song = {"title": "Slow Ferry", "artist": "Mira Solvang", "album": "Glass Harbour", "length": 200, "composer": ""}
    key = story.song_key(song)
    story._put("song", key, song)
    out = {}
    d = main.story_artist(key=key)
    out["tab"] = [d["notes"][0]["name"], "text" in d]
    songstore.quiet_left = lambda k=None: 12.0
    d = main.story_artist(key=key, auto=True)
    out["quiet"] = [d["found"], "wait" in d]
    n = main.person_by_name(name="미라 솔방")
    out["by_name"] = [n["found"], [x["name"] for x in n["notes"]], n["bio"]]
    lib = Path(main.cfg.data_dir).parent / "lib"
    _util.make_wav(lib / "Jazz" / "Mira Solvang" / "Glass Harbour" / "01 Slow Ferry.wav")
    assert scanner.scan(str(lib))["error"] is None
    people.bump()
    p = main.person(db.row("SELECT id FROM people WHERE name = 'Mira Solvang'")["id"])
    out["person"] = [[x["name"] for x in p["notes"]], p["bio"]]
    out["url"] = p["notes"][0]["url"].startswith("obsidian://open?vault=")
    out["asked"] = list(asked)
    # 볼트 폴더를 정해도 청취 기록·CD 노트 폴더가 비어 있으면 그 둘은 꺼진 채다
    v, t, a = main.vault, db.row("SELECT * FROM tracks"), db.row("SELECT * FROM albums")
    record_play(t, v, "WAV")
    for th in threading.enumerate():
        if th.name == "vault-log":
            th.join(10)
    s = main.system()
    story._put("discogs", key, {"found": False, "v": story.DG_V})
    out["vault"] = {"plays": db.row("SELECT COUNT(*) n FROM plays")["n"], "log_dir": v.log_dir, "cd_notes": v.cd_notes(), "cd_note": main.album(a["id"])["cd_note"],
                    "story_note": "note" in main._album_alt(key, song, a, True),
                    "system": [s["vault"] == str(root), bool(s["listening_log_dir"]), bool(s["cd_notes_dir"]), s["listening_log_url"]], "read": sorted(set(read))}
    return out


if __name__ == "__main__":
    try:
        res = cases()
    except Exception:
        res = {"error": traceback.format_exc()}
    print(json.dumps(res, ensure_ascii=False, default=str))
