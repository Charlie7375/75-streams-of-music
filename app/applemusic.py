"""Apple Music 앱(이 맥의 «음악» 앱) 조종 — 75 의 Apple Music 직결(3단계, 0.2.0)이 쓴다.

75 에서 소리는 Music 앱 → macOS 기본 출력 장치 → DAC 로 간다(app/amdirect.py). 이 모듈은 앱에 지금 곡·재생 상태를 묻고,
재생·일시정지·앞뒤 곡·위치·보관함 목록·골라 틀기를 앱에 시킨다.
- 묻는 길은 macOS 가 여는 공식 길(AppleScript)뿐이다. 앱이 꺼져 있으면 켜지 않는다(«is running»을 먼저 본다).
- 볼륨·이퀄라이저는 읽기만 한다(비트 퍼펙트 검사). 바꾸지 않는다.
- 처음 물을 때 macOS 가 «음악 앱을 제어하도록 허용» 창을 띄울 수 있다. 거절되면 why 에 까닭을 담고 조용히 물러난다.
- 보관함에 남는 변경은 즐겨찾기와 앨범 이어 듣기용 플레이리스트 «75 이어 듣기» 하나뿐이고, 사람이 화면에서 누를 때만 한다.
"""
from __future__ import annotations

import logging
import subprocess
import sys
import threading
import time

log = logging.getLogger("1975.applemusic")

SEP = "\x1f"
OSASCRIPT = "/usr/bin/osascript"
TTL = 1.5            # 이 시간 안에 다시 물으면 앞의 답을 쓴다(화면 여러 개가 같이 물어도 앱에는 한 번만 간다)
DENIED_WAIT = 60.0   # 허용을 못 받았으면 이만큼 쉬었다가 다시 묻는다

_NOW = r'''
if application "Music" is not running then return "off"
tell application "Music"
  set pState to (player state as text)
  if pState is "stopped" then return "stopped"
  set cTrack to current track
  set pPos to player position
  set vals to {name of cTrack, artist of cTrack, album of cTrack, album artist of cTrack, duration of cTrack, sample rate of cTrack, bit rate of cTrack, year of cTrack, genre of cTrack, composer of cTrack, kind of cTrack, database ID of cTrack}
  set nArt to 0
  try
    set nArt to count of artworks of cTrack
  end try
  set modeS to ""
  set modeR to ""
  set fav to ""
  try
    set modeS to (shuffle enabled as text)
    set modeR to (song repeat as text)
  end try
  try
    set fav to ((favorited of cTrack) as text)
  end try
  set appVol to ""
  set eqOn to ""
  try
    set appVol to (sound volume as text)
  end try
  try
    set eqOn to (EQ enabled as text)
  end try
  set plId to ""
  set plName to ""
  set plKind to ""
  try
    set cp to current playlist
    set plId to persistent ID of cp
    set plName to name of cp
    set plKind to (class of cp) as text
    set plKind to plKind & "/" & ((special kind of cp) as text)
  end try
  set muteS to ""
  set adj to ""
  set locA to missing value
  try
    set muteS to (mute as text)
  end try
  try
    set adj to ((volume adjustment of cTrack) as text)
  end try
  try
    set locA to location of cTrack
  end try
  set tPid to ""
  try
    set tPid to persistent ID of cTrack
  end try
end tell
set loc to ""
try
  if locA is not missing value then set loc to POSIX path of locA
end try
set out to {pState, pPos as text, nArt as text}
repeat with v in vals
  try
    set end of out to (contents of v) as text
  on error
    set end of out to ""
  end try
end repeat
set out to out & {modeS, modeR, fav, appVol, eqOn, plId, plName, plKind, muteS, adj, loc, tPid}
set AppleScript's text item delimiters to (ASCII character 31)
return out as text
'''

# 다음 곡의 정보(0.5.9, 곡 서랍이 곡마다 한 번 — 곡이 자리 잡은 뒤에만). Music 이 시스템 기록에 남기는 다음 곡에는 제목뿐이고, 거기 적힌
# 번호는 AppleScript 의 번호가 아니다(확인: «track id N of playlist id M» 이 모두 -1700). 그래서 제목으로 찾는다: 지금 듣는
# 플레이리스트에서, 없으면 보관함 전체에서(곡 1만 6천의 보관함에서 0.16초). 아무것도 바꾸지 않는다. 칸은 _NOW 와 같은 값·같은 바꿈.
_BY_TITLE = r'''
on run argv
  if application "Music" is not running then return "off"
  set want to item 1 of argv
  set out to {}
  tell application "Music"
    set hits to {}
    try
      set hits to (every track of current playlist whose name is want)
    end try
    if (count of hits) is 0 then
      try
        set hits to (every track of library playlist 1 whose name is want)
      end try
    end if
    if (count of hits) > 30 then return "many"
    set recs to {}
    repeat with t in hits
      try
        set end of recs to {name of t, artist of t, album of t, album artist of t, duration of t, year of t, genre of t, composer of t}
      end try
    end repeat
  end tell
  set AppleScript's text item delimiters to (ASCII character 31)
  repeat with r in recs
    set vals to {}
    repeat with v in r
      try
        set end of vals to (contents of v) as text
      on error
        set end of vals to ""
      end try
    end repeat
    set end of out to vals as text
  end repeat
  set AppleScript's text item delimiters to (ASCII character 30)
  return out as text
end run
'''

# 표지: 지금 곡이 물은 곡과 같을 때만 그림을 파일로 적는다(곡이 넘어간 사이에 다른 표지가 붙지 않게).
_COVER = r'''
on run argv
  if application "Music" is not running then return "off"
  tell application "Music"
    if (player state as text) is "stopped" then return "stopped"
    set cTrack to current track
    if ((database ID of cTrack) as text) is not (item 1 of argv) then return "changed"
    if (count of artworks of cTrack) is 0 then return "none"
    set rawArt to raw data of artwork 1 of cTrack
  end tell
  set fp to open for access (POSIX file (item 2 of argv)) with write permission
  try
    set eof fp to 0
    write rawArt to fp
    close access fp
  on error errText
    close access fp
    return "ERR " & errText
  end try
  return "ok"
end run
'''

_CMDS = {
    "toggle": "playpause",
    "next": "next track",
    "previous": "back track",       # 곡 처음으로, 처음 근처면 앞 곡으로(앱의 ⏮ 단추와 같다)
    "pause": "pause",
    "play": "play",                 # 일시정지된 곡을 잇는다(출력을 Apple Music 으로 바꿀 때)
}

_lock = threading.Lock()
_cache: tuple[float, dict | None] = (0.0, None)
_denied_until = 0.0
why: str | None = None      # 마지막으로 묻지 못한 까닭(설정 화면·기록용)


def available() -> bool:
    return sys.platform == "darwin"


def _run(script: str, *args: str, timeout: float = 6.0) -> str:
    r = subprocess.run([OSASCRIPT, "-", *args], input=script, capture_output=True, text=True, timeout=timeout)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or "").strip()[:300] or f"osascript {r.returncode}")
    return r.stdout.rstrip("\n")


def _num(s: str) -> float:
    try:
        return float(str(s).replace(",", "."))
    except (TypeError, ValueError):
        return 0.0


def _song(title: str, artist: str, album: str, album_artist: str, dur: str, year: str, genre: str, composer: str) -> dict:
    """앱이 준 글자 → 곡 정보 칸. 지금 곡(_parse)과 다음 곡(by_title)이 같은 함수로 만든다 — 곡 열쇠가 어긋나지 않게(0.5.9)."""
    year_n = int(_num(year))
    return {"title": title or "제목 없음", "artist": artist, "album": album, "album_artist": album_artist, "length": _num(dur) or None,
            "year": str(year_n) if year_n else "", "genre": genre, "composer": composer}


def by_title(title: str) -> list[dict]:
    """제목이 title 인 곡들(지금 듣는 플레이리스트에서, 없으면 보관함에서). 앱이 꺼졌거나 30곡이 넘으면 빈 목록."""
    if not title:
        return []
    out = _run(_BY_TITLE, title)
    if out in ("off", "many", ""):
        return []
    rows = [r.split(SEP) for r in out.split("\x1e")]
    return [_song(*r) for r in rows if len(r) == 8]


def _parse(out: str) -> dict | None:
    if out in ("off", "stopped", ""):
        return None
    p = out.split(SEP)
    if len(p) < 15:
        return None
    state, pos, n_art, title, artist, album, album_artist, dur, rate, kbps, year, genre, composer, kind, dbid = p[:15]
    return {
        "state": "playing" if state == "playing" else "paused",
        "position": _num(pos), **_song(title, artist, album, album_artist, dur, year, genre, composer),
        "sample_rate": int(_num(rate)) or None, "kbps": int(_num(kbps)) or None, "kind": kind,
        "id": dbid, "has_cover": _num(n_art) > 0,
        "shuffle": (p[15] == "true") if len(p) > 15 and p[15] else None,
        "repeat": (p[16] if p[16] in ("off", "one", "all") else None) if len(p) > 16 else None,
        "favorite": (p[17] == "true") if len(p) > 17 and p[17] else None,
        # 비트퍼펙트 확인용(2026-12-14): 같은 질의에서 함께 받는다(앱에 더 묻지 않는다). 못 받으면 None(알 수 없음).
        "volume": int(_num(p[18])) if len(p) > 18 and p[18].strip() else None,      # 앱 볼륨 0~100
        "eq": (p[19] == "true") if len(p) > 19 and p[19] in ("true", "false") else None,   # 앱 이퀄라이저 켜짐
        "playlist": _playlist_of(p[20:23]),
        # 75 비트 퍼펙트 검사(0.2.0): 앱 음소거 · 이 곡의 «음량 조절»(-100~100) · 보관함 파일 자리(비트 깊이를 afinfo 로 읽는다).
        # 스트리밍 곡은 파일이 없어 path 가 None 이다.
        "mute": (p[23] == "true") if len(p) > 23 and p[23] in ("true", "false") else None,
        "adjust": int(_num(p[24])) if len(p) > 24 and p[24].strip() else None,
        "path": p[25] or None if len(p) > 25 else None,
        # 0.3.1: 곡의 persistent ID(레이트 판단 기록에 끝 6자리). database ID(id)는 보관함마다 다를 수 있다
        "pid": (p[26] or None) if len(p) > 26 else None,
    }


def _playlist_of(p: list[str]) -> dict | None:
    """지금 곡을 튼 곳(앱의 current playlist, 같은 질의로 받는다 — 2026-12-15). 화면의 «뒤로»가 그 목록으로 간다.
    from: queue(75 이어 듣기) · playlist(75 의 플레이리스트 목록에 있는 것) · library(보관함·«음악» 같은 붙박이 묶음) · ""(모름)."""
    if len(p) < 3 or not p[0]:
        return None
    pid, name, kind = p
    cls, _, special = kind.partition("/")
    mine = cls in ("user playlist", "subscription playlist")
    frm = ("queue" if cls == "user playlist" and name == QUEUE_NAME
           else "playlist" if mine and special == "none"
           else "library" if cls == "library playlist" or (mine and special not in ("", "none", "folder"))
           else "")
    return {"id": pid, "name": name, "from": frm}


def cached(max_age: float) -> dict | None:
    """앱에 새로 묻지 않고, max_age 초 안에 받아 둔 답만 돌려준다(청취 기록이 쓴다. 앱에 묻는 횟수를 늘리지 않는다)."""
    t, info = _cache            # 잠금 없이 읽는다: now() 가 앱 답을 기다리는 동안(최대 6초) 붙잡히지 않게. 튜플 하나라 반쯤 바뀐 값은 없다
    if info is None or time.monotonic() - t > max_age:
        return None
    return info


def now(force: bool = False) -> dict | None:
    """지금 Apple Music 앱이 트는 곡. 앱이 꺼져 있거나 정지면 None. at 은 읽은 시각(time.monotonic)."""
    global _cache, _denied_until, why
    if not available():
        return None
    with _lock:
        t = time.monotonic()
        if t < _denied_until:
            return None
        if not force and t - _cache[0] < TTL:
            return _cache[1]
        try:
            info = _parse(_run(_NOW))
            why = None
        except subprocess.TimeoutExpired:
            # 허용 창이 떠 있는 동안에는 답이 오지 않는다. 화면을 붙잡지 않도록 한동안 묻지 않는다.
            info, why = None, "Apple Music 앱이 답하지 않습니다(«음악 앱 제어 허용» 창이 떠 있을 수 있습니다)"
            _denied_until = t + DENIED_WAIT
        except (OSError, RuntimeError) as e:
            msg = str(e)
            info = None
            if "-1743" in msg:
                why = "macOS 가 Apple Music 앱 제어를 허용하지 않았습니다(시스템 설정 › 개인정보 보호 및 보안 › 자동화)"
                _denied_until = t + DENIED_WAIT
            else:
                why = msg
            log.warning("Apple Music 곡 정보를 읽지 못했습니다: %s", msg)
        if info:
            info["at"] = time.monotonic()
        _cache = (time.monotonic(), info)
        return info


def forget() -> None:
    global _cache
    with _lock:
        _cache = (0.0, None)


def command(action: str) -> None:
    """재생·일시정지·앞뒤 곡. 앱이 꺼져 있으면 아무것도 하지 않는다(앱을 켜지 않는다)."""
    verb = _CMDS.get(action)
    if not verb:
        raise ValueError(action)
    _run(f'if application "Music" is running then tell application "Music" to {verb}')
    forget()


def seek(position: float) -> None:
    pos = max(0.0, float(position))
    _run('on run argv\nif application "Music" is running then tell application "Music" to set player position to '
         '((item 1 of argv) as real)\nend run', f"{pos:.2f}")
    forget()


# 레이트 맞추기(amdirect._switch): 장치 레이트를 바꾸는 동안 앱을 잠깐 세운다(그 사이 곡 첫머리가 다른 레이트로 나가지 않게).
# 세우기: 물은 곡(argv 1)이 그대로 재생 중일 때만 세우고, 세운 자리를 밀리초 정수로 돌려준다(정수라 지역 설정과 상관없이 읽힌다).
_HOLD = r'''
on run argv
  if application "Music" is not running then return "off"
  tell application "Music"
    if (player state as text) is not "playing" then return "notplaying"
    if ((database ID of current track) as text) is not (item 1 of argv) then return "changed"
    pause
    set ms to (player position) * 1000
  end tell
  return "paused " & ((ms as integer) as text)
end run
'''

# 잇기: argv = 곡 번호, "rewind"|"play", 세운 자리(밀리초). 사람이 그 사이 한 일을 따른다.
# 앱이 정지면(사람이 멈췄다) 그대로 둔다. 이미 재생 중이면(누가 다시 틀었다) 손대지 않는다. 곡이 바뀌었으면(다음 곡을 눌렀다)
# 되감지 않고 그 곡을 튼다. 위치가 세운 자리에서 1초 넘게 옮겨졌으면 그 자리에서 잇는다. 그 밖에는 rewind 면 0초로 되감고 튼다.
_RESUME = r'''
on run argv
  if application "Music" is not running then return "off"
  set ms to (item 3 of argv) as integer
  tell application "Music"
    set pstate to (player state as text)
    if pstate is "stopped" then return "stopped"
    if pstate is not "paused" then return pstate
    if ((database ID of current track) as text) is not (item 1 of argv) then
      play
      return "changed"
    end if
    set moved to ((player position) * 1000) - ms
    if moved < -1000 or moved > 1000 then
      play
      return "moved"
    end if
    if (item 2 of argv) is "rewind" then
      set player position to 0
      play
      return "rewound"
    end if
    play
  end tell
  return "resumed"
end run
'''


def hold(track_id: str) -> float | str:
    """레이트 맞추기 동안 지금 곡(track_id)을 잠깐 세운다. 세웠으면 세운 자리(초), 못 세웠으면 까닭
    ("changed" 곡이 이미 바뀜 · "notplaying" 재생 중이 아님 · "off" 앱이 꺼짐). 실패하면 osascript 오류를 그대로 낸다."""
    out = _run(_HOLD, str(track_id))
    forget()
    return int(_num(out[7:])) / 1000.0 if out.startswith("paused ") else out


def resume(track_id: str, rewind: bool, paused_at: float) -> str:
    """hold() 로 세운 곡을 잇는다. 돌려주는 값: rewound(처음으로 되감고 틂) · resumed(세운 자리에서 틂) · moved(옮긴 자리에서 틂)
    · changed(바뀐 곡을 틂) · stopped(정지라 두었음) · 그 밖의 앱 상태(이미 누가 틀었음) · off."""
    out = _run(_RESUME, str(track_id), "rewind" if rewind else "play", str(int(round(max(0.0, paused_at) * 1000))))
    forget()
    return out


def cover(track_id: str, dest) -> bool:
    """지금 곡(track_id)의 표지를 dest 파일에 적는다. 곡이 이미 바뀌었거나 표지가 없으면 False."""
    try:
        return _run(_COVER, str(track_id), str(dest), timeout=10.0) == "ok"
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as e:
        log.warning("Apple Music 표지를 받지 못했습니다: %s", e)
        return False


# ================================================================ 리모트: 목록·검색·골라 틀기 (2026-12-14)
# Apple Music 앱이 밖에 여는 것은 이 사람의 보관함과 플레이리스트까지다(Apple Music 전체 검색은 없다).
# 읽기는 «every … 의 속성»을 한꺼번에 받는다(곡마다 묻는 것보다 수십 배 빠르다 — 5,484곡 목록에서 200곡이 0.25초).
# 보관함을 바꾸는 것은 «즐겨찾기»와 앨범 이어 듣기용 플레이리스트 하나(QUEUE_NAME, 2026-12-15)뿐이고, 사용자가 화면에서 누를 때만 한다.
# 그 밖의 플레이리스트는 만들거나 고치지 않는다.

_ROWS = r"""
on rowsOf(di, nm, ar, al, du, total)
  if class of di is not list then
    set di to {di}
    set nm to {nm}
    set ar to {ar}
    set al to {al}
    set du to {du}
  end if
  set out to {total as text}
  repeat with i from 1 to count of di
    set d to item i of du
    if d is missing value then set d to 0
    set end of out to ((item i of di) as text) & tab & (item i of nm) & tab & (item i of ar) & tab & (item i of al) & tab & (d as text)
  end repeat
  set AppleScript's text item delimiters to linefeed
  return out as text
end rowsOf
"""

# 6번째 칸: 곡 수(0.5.6 — 플레이리스트 저장본이 «곡 수가 바뀐 플레이리스트»를 알아챈다). 사전에 곡 수 속성이 없어 플레이리스트마다
# «count of tracks» 를 한 번씩 묻는다(세기만 해서 곡이 많아도 빠르다). 못 세면 -1.
_PLAYLISTS = r"""
if application "Music" is not running then return "off"
tell application "Music"
  set ids to persistent ID of every playlist
  set nms to name of every playlist
  set sks to special kind of every playlist
  set cls to class of every playlist
  set drs to duration of every playlist
  set pls to every playlist
  set cnt to {}
  repeat with x in pls
    set c to -1
    try
      set c to count of tracks of x
    end try
    set end of cnt to c
  end repeat
end tell
set out to {}
repeat with i from 1 to count of ids
  set end of out to (item i of ids) & tab & (item i of nms) & tab & ((item i of cls) as text) & tab & ((item i of sks) as text) & tab & ((item i of drs) as text) & tab & ((item i of cnt) as text)
end repeat
set AppleScript's text item delimiters to linefeed
return out as text
"""

# 플레이리스트가 없으면 "gone"(0.5.6 — 지워진 플레이리스트를 앱 꺼짐·시간 초과와 가른다).
_TRACKS = _ROWS + r"""
on run argv
  if application "Music" is not running then return "off"
  set a to (item 2 of argv) as integer
  set b to (item 3 of argv) as integer
  tell application "Music"
    set found to (every playlist whose persistent ID is (item 1 of argv))
    if (count of found) is 0 then return "gone"
    set p to item 1 of found
    set n to count of tracks of p
    if b > n then set b to n
    if a > b then return (n as text)
    set r to a reference to (tracks a thru b of p)
    set di to database ID of r
    set nm to name of r
    set ar to artist of r
    set al to album of r
    set du to duration of r
  end tell
  return rowsOf(di, nm, ar, al, du, n)
end run
"""

# 플레이리스트 곡 번호만 차례대로(0.5.6, 저장본 뒤 확인의 싼 질의): 사전에 플레이리스트의 곡 수·고친 때 속성이 없고
# duration·size 로는 차례 바뀜을 모른다. 번호 목록은 질의 하나라 곡이 수천이어도 곡 정보(이름·아티스트·…)를 다 읽는 것보다 싸다.
# 돌려주는 값: "gone" · "<곡 수>" 줄 다음에 쉼표로 이은 번호들.
_PL_IDS = r"""
on run argv
  if application "Music" is not running then return "off"
  tell application "Music"
    set found to (every playlist whose persistent ID is (item 1 of argv))
    if (count of found) is 0 then return "gone"
    set p to item 1 of found
    if (count of tracks of p) is 0 then return "0"
    set di to database ID of every track of p
  end tell
  if class of di is not list then set di to {di}
  set AppleScript's text item delimiters to ","
  return ((count of di) as text) & linefeed & (di as text)
end run
"""

# 찾기: 제목·아티스트·음반·작곡가에 낱말이 든 곡. 너무 많으면(한 글자 검색 등) 곡 수만 알리고 목록은 주지 않는다.
_SEARCH = _ROWS + r"""
on run argv
  if application "Music" is not running then return "off"
  set q to item 1 of argv
  set lim to (item 2 of argv) as integer
  tell application "Music"
    set r to a reference to (every track of library playlist 1 whose name contains q or artist contains q or album contains q or composer contains q)
    set n to count of r
    if n is 0 then return "0"
    if n > lim then return (n as text)
    set di to database ID of r
    set nm to name of r
    set ar to artist of r
    set al to album of r
    set du to duration of r
  end tell
  return rowsOf(di, nm, ar, al, du, n)
end run
"""

_ALBUM = r"""
on pick(xs, i)
  if class of xs is not list then set xs to {xs}
  if (count of xs) < i then return ""
  set v to item i of xs
  if v is missing value then return ""
  return v as text
end pick

on run argv
  if application "Music" is not running then return "off"
  set alb to item 1 of argv
  set cm to {}
  set yr to {}
  set gn to {}
  set kd to {}
  set sr to {}
  set br to {}
  set fv to {}
  set af to {}
  tell application "Music"
    set r to a reference to (every track of library playlist 1 whose album is alb)
    set n to count of r
    if n is 0 then return "0"
    set di to database ID of r
    set nm to name of r
    set ar to artist of r
    set aa to album artist of r
    set du to duration of r
    set dn to disc number of r
    set tn to track number of r
    try
      set cm to composer of r
    end try
    try
      set yr to year of r
    end try
    try
      set gn to genre of r
    end try
    try
      set kd to kind of r
    end try
    try
      set sr to sample rate of r
    end try
    try
      set br to bit rate of r
    end try
    try
      set fv to favorited of r
    end try
    try
      set af to album favorited of r
    end try
  end tell
  if class of di is not list then
    set di to {di}
    set nm to {nm}
    set ar to {ar}
    set aa to {aa}
    set du to {du}
    set dn to {dn}
    set tn to {tn}
  end if
  set out to {n as text}
  repeat with i from 1 to count of di
    set d to item i of du
    if d is missing value then set d to 0
    set end of out to ((item i of di) as text) & tab & (item i of nm) & tab & (item i of ar) & tab & (item i of aa) & tab & (d as text) & tab & ((item i of dn) as text) & tab & ((item i of tn) as text) & tab & my pick(cm, i) & tab & my pick(yr, i) & tab & my pick(gn, i) & tab & my pick(kd, i) & tab & my pick(sr, i) & tab & my pick(br, i) & tab & my pick(fv, i) & tab & my pick(af, i)
  end repeat
  set AppleScript's text item delimiters to linefeed
  return out as text
end run
"""

# 플레이리스트 안의 곡 틀기(0.5.4, _PLAY·_PLAY_ALBUM 이 함께 쓴다). 실제로 본 일(2026-12-15): 플레이리스트의 곡을
# «first track of p whose database ID is …»로 틀면 앱이 그 곡을 보관함(«음악»)에서 튼 것으로 여겨 current playlist 가 보관함이 되고,
# 그 곡이 끝나도·⏭ 를 눌러도 다음 곡으로 가지 않았다. «play p»(처음부터)는 플레이리스트로 이어졌다(12:24).
# 그래서 곡 번호로 그 플레이리스트 안의 자리 n 을 찾아 «play track n of p»로 튼다. 튼 뒤 맥락을 본다(inPl).
# 0.5.6: 실제 기록(«맥락 fallback · 앱: playlist=음악»)으로 보아 이 앱은 플레이리스트의 특정 곡을 틀면 3초를 기다려도
# current playlist 가 늘 보관함(«음악»)이다. 그래서 확인은 0.2초씩 1.2초까지만 하고, 누른 곡이 나오는데 맥락이 다른 플레이리스트로
# 두 번 읽히면 곧바로 대비책으로 간다. «75 이어 듣기»(앨범)는 이 길을 쓰지 않는다 — 누른 곡부터만 담고 «play p»(_PLAY_ALBUM).
# 대비책(사람의 플레이리스트는 고치지 않는다): «play p» 뒤 셔플이 꺼져 있으면 «next track» n−1 번(앞 곡 첫머리가 잠깐 들릴 수 있다),
# 셔플이 켜져 있으면 «play p» 만. 돌려주는 값: 맥락(ok · fallback · lost · missing) & 탭 & 맞지 않았을 때 앱이 보인 것
# («playlist=<current playlist 이름> track=<current track 번호>»).
_PLAY_AT = r"""
on playAt(p, startId, orStart)
  tell application "Music"
    set n to 0
    if startId is not "" then
      set pdi to (database ID of every track of p)
      if class of pdi is not list then set pdi to {pdi}
      repeat with k from 1 to count of pdi
        if ((item k of pdi) as text) is startId then
          set n to k
          exit repeat
        end if
      end repeat
      if n is 0 and not orStart then return "missing"
    end if
    if n is 0 then
      play p
      if my inPl(p, "", 15) is not "no" then return "ok"
      return "lost" & tab & my seen()
    end if
    play track n of p once false
    set r to my inPl(p, startId, 6)
    if r is "yes" then return "ok"
    if r is "noid" then return "ok" & tab & "noid " & my seen()
    set why to my seen()
    play p
    if not shuffle enabled then
      repeat (n - 1) times
        next track
      end repeat
    end if
    if my inPl(p, "", 15) is not "no" then return "fallback" & tab & why
  end tell
  return "lost" & tab & why & " / " & my seen()
end playAt

-- tries: 0.2초씩 몇 번 볼까. «play p» 뒤는 15(맞으면 바로 끝난다), «play track n of p» 뒤는 6(0.5.6).
-- 누른 곡이 나오는데 맥락이 다른 플레이리스트로 두 번 읽히면 더 기다리지 않는다("no").
on inPl(p, startId, tries)
  tell application "Music"
    set want to persistent ID of p
    set hit to false
    repeat tries times
      try
        if startId is "" then
          if (persistent ID of current playlist) is want then return "yes"
        else if ((database ID of current track) as text) is startId then
          if (persistent ID of current playlist) is want then return "yes"
          if hit then return "no"
          set hit to true
        end if
      end try
      delay 0.2
    end repeat
    if startId is not "" and not hit then
      try
        if (persistent ID of current playlist) is want then return "noid"
      end try
    end if
  end tell
  return "no"
end inPl

on seen()
  set a to "?"
  set b to "?"
  tell application "Music"
    try
      set a to name of current playlist
    end try
    try
      set b to (database ID of current track) as text
    end try
  end tell
  return "playlist=" & a & " track=" & b
end seen
"""

# 틀기: argv = 플레이리스트 번호(없으면 ""), 곡 번호(없으면 ""), 셔플("true"/"false"/"")
# 돌려주는 값: 보관함의 곡 하나면 "ok", 플레이리스트면 "ok <맥락>"(_PLAY_AT — 0.5.4).
_PLAY = r"""
on run argv
  if application "Music" is not running then return "off"
  set pid to item 1 of argv
  set tid to item 2 of argv
  set shuf to item 3 of argv
  tell application "Music"
    if shuf is "true" then set shuffle enabled to true
    if shuf is "false" then set shuffle enabled to false
    if pid is "" then
      play (first track of library playlist 1 whose database ID is (tid as integer))
      return "ok"
    end if
    set p to first playlist whose persistent ID is pid
  end tell
  return "ok " & (my playAt(p, tid, false))
end run
""" + _PLAY_AT

# 앨범 이어 듣기(2026-12-15): 보관함의 곡 하나만 틀면(_PLAY 의 library playlist 1) 앱은 그 곡이 끝나면 멈춘다.
# 그래서 이 이름의 플레이리스트 하나에 그 앨범의 곡을 화면과 같은 차례(디스크·트랙)로 담고 «play p»로 처음부터 튼다 — 앱이 뒤 곡을 잇는다.
# 0.5.6: 곡을 누르면 그 곡부터 앨범 끝까지만 담는다(play_album 이 잘라 보낸다). 플레이리스트 안의 특정 곡을 틀면 이 앱은 맥락을
# 보관함으로 바꿔 버려(13:31 기록) «play track n of p»를 시도하지 않는다. 앞 곡은 담지 않는다 — 앨범 끝 뒤에 앞 곡이 이어지지 않게.
# 없으면 만들고, 있으면 비우고 다시 채운다(플레이리스트에서 빼는 것이라 곡과 보관함은 그대로다). 75 의 플레이리스트 목록에는 내지 않는다.
# argv = 플레이리스트 이름, 앨범 이름, 셔플("true" 면 틀기 전에 켠다 — 앨범 화면의 «셔플»·«셔플 재생». 그 밖에는 끈다 — 곡 줄·«바로 재생»·
# «여기서부터 재생»은 앨범 차례대로 튼다, 0.5.5: 셔플이 켜진 채 남아 앨범이 섞여 나왔다 13:19), 담을 곡 번호들(차례대로).
# 돌려주는 값: "ok <셔플 켜짐 true|false> <플레이리스트에 담긴 곡 수> <맥락 ok|lost|none>[탭 앱이 보인 것]"(0.5.2 — 담긴 수가
# 모자라면 화면과 기록에 알린다. 맥락은 0.5.4 — _PLAY_AT).
QUEUE_NAME = "75 이어 듣기"
_PLAY_ALBUM = r"""
on run argv
  if application "Music" is not running then return "off"
  set plName to item 1 of argv
  set alb to item 2 of argv
  set wantShuf to item 3 of argv
  set ids to {}
  if (count of argv) > 3 then set ids to items 4 thru -1 of argv
  tell application "Music"
    set lst to (every track of library playlist 1 whose album is alb)
    set di to (database ID of every track of library playlist 1 whose album is alb)
    if class of lst is not list then set lst to {lst}
    if class of di is not list then set di to {di}
    set found to (every user playlist whose name is plName and smart is false and special kind is none)
    if (count of found) is 0 then
      set p to make new user playlist with properties {name:plName}
    else
      set p to item 1 of found
      if (count of tracks of p) > 0 then delete every track of p
    end if
    repeat with i in ids
      set want to contents of i
      repeat with j from 1 to count of di
        if ((item j of di) as text) is want then
          duplicate (item j of lst) to p
          exit repeat
        end if
      end repeat
    end repeat
    if wantShuf is "true" then
      set shuffle enabled to true
    else
      set shuffle enabled to false
    end if
    set added to count of tracks of p
    if added is 0 then return "ok " & (shuffle enabled as text) & " 0 none"
  end tell
  set ctx to my playAt(p, "", true)
  -- 셔플은 튼 뒤에 읽는다(0.5.4): 앱이 잇는 차례를 정하는 것은 튼 뒤의 값이다. 틀기 전에 읽은 값이 /api/now 와 달랐다(13:10)
  tell application "Music" to set shuf to (shuffle enabled as text)
  return "ok " & shuf & " " & added & " " & ctx
end run
""" + _PLAY_AT

# 나만의 재생목록(0.5.16, app/playlists.py): 앨범이 서로 다른 보관함 곡들을 차례대로 «75 이어 듣기»에 담아 처음부터 튼다.
# _PLAY_ALBUM 은 한 앨범의 곡만 찾으므로 따로 둔다. 곡은 번호로 하나씩 찾는다(_PLAY 와 같은 물음). 찾지 못한 곡은 건너뛴다.
# 셔플은 끈다. 반복은 건드리지 않는다. argv = 플레이리스트 이름, 담을 곡 번호들(차례대로, 같은 번호가 두 번 있어도 된다).
# 돌려주는 값: 첫 줄 "ok <셔플 켜짐> <담긴 곡 수> <맥락>[탭 앱이 보인 것]", 둘째 줄 = 담긴 곡 번호(쉼표).
_PLAY_QUEUE = r"""
on run argv
  if application "Music" is not running then return "off"
  set plName to item 1 of argv
  set ids to {}
  if (count of argv) > 1 then set ids to items 2 thru -1 of argv
  set pd to {}
  tell application "Music"
    set found to (every user playlist whose name is plName and smart is false and special kind is none)
    if (count of found) is 0 then
      set p to make new user playlist with properties {name:plName}
    else
      set p to item 1 of found
      if (count of tracks of p) > 0 then delete every track of p
    end if
    repeat with i in ids
      set want to (contents of i) as integer
      try
        duplicate (first track of library playlist 1 whose database ID is want) to p
      end try
    end repeat
    set shuffle enabled to false
    set added to count of tracks of p
    if added is 0 then return "ok false 0 none"
    set pd to (database ID of every track of p)
    if class of pd is not list then set pd to {pd}
  end tell
  set AppleScript's text item delimiters to ","
  set idText to pd as text
  set AppleScript's text item delimiters to ""
  set ctx to my playAt(p, "", true)
  tell application "Music" to set shuf to (shuffle enabled as text)
  return "ok " & shuf & " " & added & " " & ctx & linefeed & idText
end run
""" + _PLAY_AT

# 보관함 곡 몇 개의 정보를 번호로(0.5.16, 재생목록에 담을 때). argv = 곡 번호들. 한 줄에 한 곡: 번호·제목·아티스트·앨범·길이·앨범 아티스트.
_TRACK_INFO = r"""
on run argv
  if application "Music" is not running then return "off"
  set out to {}
  tell application "Music"
    repeat with i in argv
      set want to (contents of i) as integer
      try
        set t to (first track of library playlist 1 whose database ID is want)
        set d to duration of t
        if d is missing value then set d to 0
        set end of out to ((database ID of t) as text) & tab & (name of t) & tab & (artist of t) & tab & (album of t) & tab & (d as text) & tab & (album artist of t)
      end try
    end repeat
  end tell
  set AppleScript's text item delimiters to linefeed
  return out as text
end run
"""

# 앨범 화면의 «다음에 재생»·«대기열 끝에 추가»(2026-12-15, 0.5.2). 앱이 «75 이어 듣기»로 이어 듣는 동안만 쓴다 —
# 다른 곳에서 틀고 있으면 이 플레이리스트에 담아도 이어지지 않으므로 담지 않고 "notqueue" 를 돌려준다.
# 끝에 추가: 곡을 플레이리스트 끝에 담는다. 다음에 재생: 담은 뒤, 지금 곡 뒤에 있던 곡들을 끝에 한 벌 더 담고 원래 자리의 것을 뺀다
# (AppleScript 로는 플레이리스트 가운데에 넣을 수 없다). 지금 곡과 그 앞은 건드리지 않는다. 플레이리스트에서 빼는 것이라 곡과 보관함은 그대로다.
# 지금 곡의 자리를 하나로 정할 수 없으면(같은 곡이 두 번 있음) "nocurrent".
# argv = 플레이리스트 이름, 앨범 이름, 다음에("true"/"false"), 담을 곡 번호들. 돌려주는 값: "ok <담은 수> <플레이리스트 곡 수>".
_ENQUEUE = r"""
on run argv
  if application "Music" is not running then return "off"
  set plName to item 1 of argv
  set alb to item 2 of argv
  set atNext to item 3 of argv
  set ids to {}
  if (count of argv) > 3 then set ids to items 4 thru -1 of argv
  tell application "Music"
    if (player state as text) is "stopped" then return "notqueue"
    try
      set p to current playlist
      if (name of p) is not plName or (class of p) is not user playlist then return "notqueue"
    on error
      return "notqueue"
    end try
    set n0 to count of tracks of p
    set ci to 0
    if atNext is "true" then
      set cid to database ID of current track
      try
        set ci to index of current track
      end try
      if ci < 1 or ci > n0 then set ci to 0
      if ci > 0 then
        if (database ID of track ci of p) is not cid then set ci to 0
      end if
      if ci is 0 then
        set pd to database ID of every track of p
        if class of pd is not list then set pd to {pd}
        set hits to 0
        repeat with k from 1 to count of pd
          if (item k of pd) is cid then
            set hits to hits + 1
            set ci to k
          end if
        end repeat
        if hits is not 1 then return "nocurrent"
      end if
    end if
    set lst to (every track of library playlist 1 whose album is alb)
    set di to (database ID of every track of library playlist 1 whose album is alb)
    if class of lst is not list then set lst to {lst}
    if class of di is not list then set di to {di}
    set added to 0
    repeat with i in ids
      set want to contents of i
      repeat with j from 1 to count of di
        if ((item j of di) as text) is want then
          duplicate (item j of lst) to p
          set added to added + 1
          exit repeat
        end if
      end repeat
    end repeat
    if atNext is "true" and added > 0 and ci < n0 then
      repeat with k from (ci + 1) to n0
        duplicate track k of p to p
      end repeat
      delete (tracks (ci + 1) thru n0 of p)
    end if
    set n1 to count of tracks of p
  end tell
  return "ok " & added & " " & n1
end run
"""

# 즐겨찾기(0.5.2): 보관함의 곡 하나(지금 곡이 아니어도)·앨범. 앨범은 사전의 «album favorited»(곡마다 붙은 «이 곡의 앨범» 표시)를
# 그 앨범의 곡마다 적는다. argv = "true"/"false", (앨범이면) 앨범 이름, 곡 번호들. 돌려주는 값: "ok <바꾼 곡 수>".
_FAV_TRACK = r"""
on run argv
  if application "Music" is not running then return "off"
  tell application "Music"
    set t to first track of library playlist 1 whose database ID is ((item 2 of argv) as integer)
    set favorited of t to ((item 1 of argv) is "true")
  end tell
  return "ok 1"
end run
"""
_FAV_ALBUM = r"""
on run argv
  if application "Music" is not running then return "off"
  set onv to ((item 1 of argv) is "true")
  set alb to item 2 of argv
  set ids to {}
  if (count of argv) > 2 then set ids to items 3 thru -1 of argv
  tell application "Music"
    set lst to (every track of library playlist 1 whose album is alb)
    set di to (database ID of every track of library playlist 1 whose album is alb)
    if class of lst is not list then set lst to {lst}
    if class of di is not list then set di to {di}
    set n to 0
    repeat with j from 1 to count of di
      if ids contains ((item j of di) as text) then
        set album favorited of (item j of lst) to onv
        set n to n + 1
      end if
    end repeat
  end tell
  return "ok " & n
end run
"""

_pl_cache: tuple[float, list | None] = (0.0, None)


class Off(RuntimeError):
    """Apple Music 앱이 꺼져 있다(75 는 앱을 켜지 않는다)."""


class Gone(LookupError):
    """그 플레이리스트가 보관함에 없다(앱이 확인했다 — 꺼짐·시간 초과와 다르다, 0.5.6)."""


def _ask(script: str, *args: str, timeout: float = 20.0) -> str:
    out = _run(script, *args, timeout=timeout)
    if out == "off":
        raise Off("Apple Music 앱이 꺼져 있습니다. 이 맥에서 «음악» 앱을 켜 주세요.")
    return out


def _rows(out: str) -> tuple[int, list[dict]]:
    lines = out.split("\n")
    total = int(_num(lines[0])) if lines and lines[0] else 0
    items = []
    for ln in lines[1:]:
        c = ln.split("\t")
        if len(c) >= 5:
            items.append({"id": c[0], "title": c[1] or "제목 없음", "artist": c[2], "album": c[3], "length": _num(c[4]) or None})
    return total, items


def playlists(fresh: bool = False) -> list[dict]:
    """플레이리스트 목록(폴더·보관함 전체·«음악» 같은 붙박이 묶음은 뺀다). 30초 동안 기억한다."""
    global _pl_cache
    t = time.monotonic()
    if not fresh and _pl_cache[1] is not None and t - _pl_cache[0] < 30:
        return _pl_cache[1]
    items = []
    for ln in _ask(_PLAYLISTS).split("\n"):
        c = ln.split("\t")
        if (len(c) < 5 or c[2] not in ("user playlist", "subscription playlist") or c[3] != "none"
                or c[1] == QUEUE_NAME):
            continue                    # 붙박이 묶음·폴더, 앨범 이어 듣기용 플레이리스트(75 가 채운다)는 뺀다
        n = int(_num(c[5])) if len(c) > 5 else -1
        items.append({"id": c[0], "name": c[1], "mine": c[2] == "user playlist", "seconds": int(_num(c[4])),
                      "count": n if n >= 0 else None})
    _pl_cache = (t, items)
    return items


def playlist_tracks(pid: str, offset: int = 0, limit: int = 200, timeout: float = 20.0) -> dict:
    out = _ask(_TRACKS, pid, str(offset + 1), str(offset + limit), timeout=timeout)
    if out == "gone":
        raise Gone("이 플레이리스트가 Apple Music 보관함에 없습니다(지워졌을 수 있습니다)")
    total, items = _rows(out)
    return {"total": total, "items": items}


def playlist_all(pid: str) -> dict:
    """플레이리스트의 곡 전부(저장본용, 0.5.6). 곡이 수천이면 몇 초 걸릴 수 있다 — 뒤 확인·«새로 고침»에서만 부른다."""
    return playlist_tracks(pid, 0, 1_000_000, timeout=90.0)


def playlist_ids(pid: str) -> list[str]:
    """플레이리스트 곡 번호들(차례대로). 저장본과 같으면 곡 정보를 다시 읽지 않는다(_PL_IDS)."""
    out = _ask(_PL_IDS, pid, timeout=30.0)
    if out == "gone":
        raise Gone("이 플레이리스트가 Apple Music 보관함에 없습니다(지워졌을 수 있습니다)")
    head, _, rest = out.partition("\n")
    ids = [x.strip() for x in rest.split(",") if x.strip()]
    if int(_num(head)) != len(ids):
        raise RuntimeError("플레이리스트 곡 번호를 다 읽지 못했습니다")
    return ids


def search(q: str, limit: int = 400) -> dict:
    total, items = _rows(_ask(_SEARCH, q, str(limit), timeout=30.0))
    return {"total": total, "items": items, "too_many": total > limit}


def _flag(v: str) -> bool | None:
    return True if v == "true" else False if v == "false" else None


def album(name: str) -> dict:
    """보관함에서 이름이 name 인 음반의 곡들. 앨범 화면(2026-12-15, 0.5.2)이 쓰는 작곡가·연도·장르·종류·레이트·비트레이트·
    즐겨찾기는 앱이 같은 질의로 알려 준 값만 담는다(못 받으면 빈칸·None — 지어내지 않는다)."""
    lines = _ask(_ALBUM, name).split("\n")
    items = []
    for ln in lines[1:]:
        c = ln.split("\t")
        if len(c) >= 7:
            x = c + [""] * (15 - len(c))
            items.append({"id": c[0], "title": c[1] or "제목 없음", "artist": _blank(c[2]), "album_artist": _blank(c[3]).strip(),
                          "length": _num(c[4]) or None, "disc": int(_num(c[5])), "no": int(_num(c[6])),
                          "composer": _blank(x[7]).strip(), "year": int(_num(x[8])) or None, "genre": _blank(x[9]).strip(),
                          "kind": _blank(x[10]).strip(), "rate": int(_num(x[11])) or None, "kbps": int(_num(x[12])) or None,
                          "favorite": _flag(x[13]), "album_favorite": _flag(x[14])})
    items.sort(key=lambda x: (x["album_artist"], x["disc"], x["no"]))
    return {"total": len(items), "items": items}


# ---------------------------------------------------------------- 보관함 앨범 (2026-12-14)
# 보관함 전체(1만 6천여 곡)의 몇 가지 속성을 한꺼번에 받아 앨범으로 묶는다 — 실측 1.2초. 5분 동안 기억한다.
_ALBUMS = r"""
if application "Music" is not running then return "off"
tell application "Music"
  set r to a reference to (every track of library playlist 1)
  set di to database ID of r
  set al to album of r
  set aa to album artist of r
  set ar to artist of r
  set yr to year of r
  set dn to disc number of r
  set tn to track number of r
end tell
set us to character id 30
set gs to character id 29
set AppleScript's text item delimiters to us
set out to (di as text) & gs & (al as text) & gs & (aa as text) & gs & (ar as text) & gs & (yr as text) & gs & (dn as text) & gs & (tn as text)
set AppleScript's text item delimiters to ""
return out
"""

# 보관함의 아무 곡(database ID) 표지를 파일로 — 실측 0.15초
_ART = r"""
on run argv
  if application "Music" is not running then return "off"
  tell application "Music"
    set t to first track of library playlist 1 whose database ID is ((item 1 of argv) as integer)
    if (count of artworks of t) is 0 then return "none"
    set rawArt to raw data of artwork 1 of t
  end tell
  set fp to open for access (POSIX file (item 2 of argv)) with write permission
  try
    set eof fp to 0
    write rawArt to fp
    close access fp
  on error errText
    close access fp
    return "ERR " & errText
  end try
  return "ok"
end run
"""

_albums_cache: tuple[float, list[dict]] = (0.0, [])
_albums_lock = threading.Lock()


def _blank(v: str) -> str:
    return "" if v in ("", "missing value") else v


def albums(fresh: bool = False) -> list[dict]:
    """보관함의 앨범들: 이름·아티스트·곡 수·연도·표지로 쓸 곡(첫 디스크 첫 곡). 아티스트·이름 차례."""
    global _albums_cache
    with _albums_lock:
        t, items = _albums_cache
        if items and not fresh and time.monotonic() - t < 300:
            return items
        cols = [c.split("\x1e") for c in _ask(_ALBUMS, timeout=60).split("\x1d")]
        if len(cols) != 7 or len({len(c) for c in cols}) != 1:
            raise RuntimeError("보관함 목록을 읽지 못했습니다")
        di, al, aa, ar, yr, dn, tn = cols
        groups: dict[tuple[str, str], dict] = {}
        for i in range(len(di)):
            name = _blank(al[i]).strip()
            if not name:
                continue
            aart = _blank(aa[i]).strip()
            g = groups.get((name.casefold(), aart.casefold()))
            if g is None:
                g = groups[(name.casefold(), aart.casefold())] = {
                    "name": name, "album_artist": aart, "artists": {}, "count": 0, "year": 0, "cover": di[i], "_first": (1 << 30, 1 << 30)}
            g["count"] += 1
            a = _blank(ar[i]).strip()
            if a:
                g["artists"][a] = g["artists"].get(a, 0) + 1
            g["year"] = max(g["year"], int(_num(yr[i])))
            order = (int(_num(dn[i])) or 1, int(_num(tn[i])) or 999)
            if order < g["_first"]:
                g["_first"], g["cover"] = order, di[i]
        out = []
        for g in groups.values():
            arts = sorted(g["artists"].items(), key=lambda x: -x[1])
            artist = g["album_artist"] or (arts[0][0] + (" 외" if len(arts) > 1 else "") if arts else "")
            out.append({"name": g["name"], "artist": artist, "aa": g["album_artist"], "count": g["count"],
                        "year": g["year"] or None, "cover": g["cover"]})
        out.sort(key=lambda x: (x["artist"].casefold(), x["name"].casefold()))
        _albums_cache = (time.monotonic(), out)
        return out


# ---------------------------------------------------------------- 홈 개요 (2026-12-14)
# 홈 화면의 Apple Music 칸: 아티스트·앨범·곡 수와 최근 들은·추가한 앨범. 내 음반 칸과 같은 모양으로 보인다.
# 곡마다 «마지막으로 들은 때»·«추가한 때»를 이 맥 시각 2001-01-01 부터 센 «분»으로 바꿔 받는다.
# 초로 세면 AppleScript 정수 한도(±5억 3천만)를 넘어 실수(1.2E+8 꼴)로 바뀐다. 5분 동안 기억한다.
_OVERVIEW = r"""
if application "Music" is not running then return "off"
script o
  property pd : {}
  property da : {}
  property pn : {}
  property an : {}
end script
tell application "Music"
  set r to a reference to (every track of library playlist 1)
  set di to database ID of r
  set al to album of r
  set aa to album artist of r
  set ar to artist of r
  set o's pd to played date of r
  set o's da to date added of r
end tell
set ep to current date
set day of ep to 1
set month of ep to January
set year of ep to 2001
set time of ep to 0
repeat with i from 1 to count of o's pd
  set d to item i of o's pd
  if d is missing value then
    set end of o's pn to 0
  else
    set end of o's pn to (d - ep) div 60
  end if
  set d to item i of o's da
  if d is missing value then
    set end of o's an to 0
  else
    set end of o's an to (d - ep) div 60
  end if
end repeat
set us to character id 30
set gs to character id 29
set AppleScript's text item delimiters to us
set out to ((((current date) - ep) div 60) as text) & gs & (di as text) & gs & (al as text) & gs & (aa as text) & gs & (ar as text) & gs & ((o's pn) as text) & gs & ((o's an) as text)
set AppleScript's text item delimiters to ""
return out
"""

_ov_cache: tuple[float, dict | None] = (0.0, None)
_ov_lock = threading.Lock()


def overview(fresh: bool = False) -> dict:
    """{stats: {artists, albums, tracks}, recent_played: [앨범], recent_added: [앨범]}. 앨범 모양은 albums() 와 같고
    played_at·added_at(유닉스 초)이 붙는다. 앨범의 때 = 그 앨범 곡들 가운데 가장 늦은 때."""
    global _ov_cache
    with _ov_lock:
        t, d = _ov_cache
        if d is not None and not fresh and time.monotonic() - t < 300:
            return d
        parts = _ask(_OVERVIEW, timeout=90).split("\x1d")
        if len(parts) != 7:
            raise RuntimeError("보관함 개요를 읽지 못했습니다")
        now_m = int(_num(parts[0]))
        cols = [p.split("\x1e") for p in parts[1:]]
        if len({len(c) for c in cols}) != 1:
            raise RuntimeError("보관함 개요를 읽지 못했습니다(항목 수가 맞지 않음)")
        di, al, aa, ar, pn, an = cols
        wall = time.time()
        artists: set[str] = set()
        groups: dict[tuple[str, str], dict] = {}
        for i in range(len(di)):
            a = _blank(ar[i]).strip()
            if a:
                artists.add(a.casefold())
            name = _blank(al[i]).strip()
            if not name:
                continue
            aart = _blank(aa[i]).strip()
            g = groups.get((name.casefold(), aart.casefold()))
            if g is None:
                g = groups[(name.casefold(), aart.casefold())] = {
                    "name": name, "aa": aart, "artists": {}, "count": 0, "cover": di[i], "played": 0, "added": 0}
            g["count"] += 1
            if a:
                g["artists"][a] = g["artists"].get(a, 0) + 1
            g["played"] = max(g["played"], int(_num(pn[i])))
            g["added"] = max(g["added"], int(_num(an[i])))

        def card(g: dict) -> dict:
            arts = sorted(g["artists"].items(), key=lambda x: -x[1])
            artist = g["aa"] or (arts[0][0] + (" 외" if len(arts) > 1 else "") if arts else "")
            unix = lambda m: int(wall - (now_m - m) * 60) if m > 0 else None
            return {"name": g["name"], "aa": g["aa"], "artist": artist, "count": g["count"], "cover": g["cover"],
                    "played_at": unix(g["played"]), "added_at": unix(g["added"])}

        every = list(groups.values())
        played = sorted((g for g in every if g["played"] > 0), key=lambda g: -g["played"])[:16]
        added = sorted((g for g in every if g["added"] > 0), key=lambda g: -g["added"])[:16]
        d = {"stats": {"artists": len(artists), "albums": len(groups), "tracks": len(di)},
             "recent_played": [card(g) for g in played], "recent_added": [card(g) for g in added]}
        _ov_cache = (time.monotonic(), d)
        return d


def artwork(track_id: str, dest) -> str:
    """보관함 곡 하나의 표지를 dest 에. "ok" · "none"(표지 없음)."""
    return _ask(_ART, str(track_id), str(dest), timeout=15)


# 재생 상태만(0.5.14, 추천 이어 듣기): now() 는 멈춤·꺼짐·못 읽음을 모두 None 으로 준다. 곡이 저절로 끝나 앱이 멈췄는지
# 가르려면 «stopped»를 따로 알아야 한다. 묻기만 한다(앱을 켜지 않는다 — 꺼져 있으면 "off").
_STATE = r"""
if application "Music" is not running then return "off"
tell application "Music" to return (player state as text)
"""


def player_state() -> str | None:
    """Music 앱의 재생 상태: "playing" · "paused" · "stopped" · "off"(앱이 꺼짐). 묻지 못하면 None."""
    if not available():
        return None
    try:
        out = _run(_STATE, timeout=4.0).strip()
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as e:
        log.warning("Apple Music 재생 상태를 읽지 못했습니다: %s", str(e)[:200])
        return None
    if out in ("playing", "paused", "stopped", "off"):
        return out
    return "playing" if out in ("fast forwarding", "rewinding") else None


# 추천용 보관함 요약(0.5.14, app/recommend.py): 곡마다 번호·제목·아티스트·앨범 아티스트·앨범·작곡가·장르·재생 횟수·즐겨찾기·
# 추가한 때·마지막으로 들은 때. _OVERVIEW 처럼 속성마다 한 번에 받는다(곡마다 묻지 않는다). 보관함이 크면 오래 걸릴 수 있어
# 뒤 스레드가 하루 한 번, Apple Music 이 소리를 내지 않을 때만 부른다(그동안 앱이 다른 질문에 늦게 답한다).
# 즐겨찾기는 앱 판에 따라 favorited(새 판)·loved(옛 판)이고, 둘 다 없으면 모두 «아님»으로 둔다.
# 영상(media kind 가 music video·movie·TV show)은 번호만 따로 받는다(추천에서 뺀다). 못 받으면 빈 목록 — 나머지는 그대로 읽는다.
_LIBRARY = r"""
if application "Music" is not running then return "off"
script o
  property pd : {}
  property da : {}
  property pn : {}
  property an : {}
  property fv : {}
  property fo : {}
  property vd : {}
end script
with timeout of 170 seconds
  tell application "Music"
    set r to a reference to (every track of library playlist 1)
    set di to database ID of r
    set nm to name of r
    set ar to artist of r
    set aa to album artist of r
    set al to album of r
    set cp to composer of r
    set gn to genre of r
    set pc to played count of r
    set o's pd to played date of r
    set o's da to date added of r
    try
      set o's fv to favorited of r
    on error
      try
        set o's fv to loved of r
      end try
    end try
    try
      set o's vd to database ID of (every track of library playlist 1 whose media kind is not song and media kind is not unknown)
    end try
  end tell
end timeout
set ep to current date
set day of ep to 1
set month of ep to January
set year of ep to 2001
set time of ep to 0
set n to count of o's pd
set haveFav to ((count of o's fv) is n)
repeat with i from 1 to n
  set d to item i of o's pd
  if d is missing value then
    set end of o's pn to 0
  else
    set end of o's pn to (d - ep) div 60
  end if
  set d to item i of o's da
  if d is missing value then
    set end of o's an to 0
  else
    set end of o's an to (d - ep) div 60
  end if
  if haveFav and (item i of o's fv) is true then
    set end of o's fo to 1
  else
    set end of o's fo to 0
  end if
end repeat
set us to character id 30
set gs to character id 29
set AppleScript's text item delimiters to us
set out to ((((current date) - ep) div 60) as text) & gs & (di as text) & gs & (nm as text) & gs & (ar as text) & gs & (aa as text) & gs & (al as text) & gs & (cp as text) & gs & (gn as text) & gs & (pc as text) & gs & ((o's fo) as text) & gs & ((o's an) as text) & gs & ((o's pn) as text) & gs & ((o's vd) as text)
set AppleScript's text item delimiters to ""
return out
"""
LIBRARY_COLS = ("id", "title", "artist", "album_artist", "album", "composer", "genre", "plays", "fav", "added", "played", "video")


def library_snapshot() -> list[dict]:
    """보관함 곡 전부의 요약(추천 재료). 곡마다 {id, title, artist, album_artist, album, composer, genre, plays, fav,
    added, played, video} — added·played 는 유닉스 초(모르면 None), video 는 영상(뮤직비디오·영화·TV). 앱이 꺼져 있으면 Off. 읽기만 한다."""
    parts = _ask(_LIBRARY, timeout=180).split("\x1d")
    if len(parts) != 13:
        raise RuntimeError("보관함 요약을 읽지 못했습니다")
    now_m = int(_num(parts[0]))
    cols = [p.split("\x1e") for p in parts[1:12]]
    videos = {v.strip() for v in parts[12].split("\x1e") if v.strip()}
    if len({len(c) for c in cols}) != 1:
        raise RuntimeError("보관함 요약을 읽지 못했습니다(항목 수가 맞지 않음)")
    wall = time.time()
    unix = lambda m: float(int(wall - (now_m - m) * 60)) if m > 0 else None      # noqa: E731
    out = []
    for i in range(len(cols[0])):
        di, nm, ar, aa, al, cp, gn, pc, fo, an, pn = (c[i] for c in cols)
        if not di.strip():
            continue
        out.append({"id": di.strip(), "title": _blank(nm), "artist": _blank(ar), "album_artist": _blank(aa), "album": _blank(al),
                    "composer": _blank(cp), "genre": _blank(gn), "plays": int(_num(pc)), "fav": fo.strip() == "1",
                    "added": unix(int(_num(an))), "played": unix(int(_num(pn))), "video": di.strip() in videos})
    return out


def play(playlist: str = "", track: str = "", shuffle: bool | None = None) -> str | None:
    """플레이리스트(처음부터나 그 안의 한 곡부터)나 보관함의 한 곡을 튼다. 소리가 나는 조작이다 — 사용자가 누를 때만 부른다.
    플레이리스트면 앱이 그 플레이리스트로 잇는가(맥락, _PLAY_AT: ok·fallback·lost·missing)를 돌려준다. 보관함의 곡 하나면 None."""
    if not playlist and not track:
        raise ValueError("틀 것이 없습니다")
    out = _ask(_PLAY, playlist, track, "" if shuffle is None else ("true" if shuffle else "false"))
    forget()
    head, _, seen = out.partition("\t")
    p = head.split()
    if playlist and len(p) > 1 and seen:
        log.info("Apple Music 플레이리스트 맥락 %s — 앱이 보인 것: %s", p[1], seen[:200])
    return p[1] if playlist and len(p) > 1 else None


def play_album(album: str, ids: list[str], start: str, shuffle: bool = False) -> dict:
    """앨범(보관함에서 이름이 album 인 곡들 가운데 ids, 이 차례대로)을 «75 이어 듣기»에 담고 처음부터 튼다.
    start 가 있으면 그 곡부터 앨범 끝까지만 담는다(0.5.6 — 앞 곡은 담지 않는다, _PLAY_ALBUM). 소리가 나는 조작이고 보관함에 남는 변경(플레이리스트 하나)이다 —
    사용자가 앨범 화면에서 누를 때만 부른다. 셔플은 shuffle=True(앨범 화면의 «셔플»·«셔플 재생»)일 때 켜고, 그 밖에는 끈다(앨범 차례대로, 0.5.5).
    돌려주는 값: {"shuffle": 튼 뒤 앱의 셔플이 켜져 있나(켜져 있으면 앨범 차례가 아니라 섞여서 이어진다),
    "want": 담으라고 보낸 곡 수(누른 곡부터 끝까지), "added": 플레이리스트에 담긴 곡 수(앱이 알려 주지 않으면 None),
    "ctx": 앱이 «75 이어 듣기»로 잇는가(ok·fallback·lost, 담긴 곡이 없으면 none, 모르면 None — 0.5.4),
    "seen": 맥락이 바로 맞지 않았을 때 앱이 보인 current playlist·current track(기록용, 0.5.5. 없으면 "")}."""
    if (start and start not in ids) or (not start and not shuffle):
        raise ValueError("그 곡이 이 앨범에 없습니다")
    send = ids[ids.index(start):] if start else ids
    out = _ask(_PLAY_ALBUM, QUEUE_NAME, album, "true" if shuffle else "false", *send, timeout=40.0)
    forget()
    head, _, seen = out.partition("\t")
    p = head.split()
    return {"shuffle": p[1:2] == ["true"], "want": len(send), "added": int(p[2]) if len(p) > 2 and p[2].isdigit() else None,
            "ctx": p[3] if len(p) > 3 and p[3] in ("ok", "fallback", "lost", "none") else None, "seen": seen.strip()[:200]}


def play_queue(ids: list[str]) -> dict:
    """앨범이 서로 달라도 되는 보관함 곡들(ids, 이 차례대로)을 «75 이어 듣기»에 담고 처음부터 튼다(0.5.16, 나만의 재생목록의 토막).
    소리가 나는 조작이고 보관함에 남는 변경(플레이리스트 하나)이다. 셔플은 끈다.
    돌려주는 값: play_album 과 같은 칸 + "ids": 플레이리스트에 실제로 담긴 곡 번호(차례대로)."""
    if not ids:
        raise ValueError("담을 곡이 없습니다")
    out = _ask(_PLAY_QUEUE, QUEUE_NAME, *ids, timeout=40.0 + 0.5 * len(ids))     # 한 곡씩 담으므로 곡 수만큼 더 기다린다
    forget()
    first, _, rest = out.partition("\n")
    head, _, seen = first.partition("\t")
    p = head.split()
    return {"shuffle": p[1:2] == ["true"], "want": len(ids), "added": int(p[2]) if len(p) > 2 and p[2].isdigit() else None,
            "ctx": p[3] if len(p) > 3 and p[3] in ("ok", "fallback", "lost", "none") else None, "seen": seen.strip()[:200],
            "ids": [x.strip() for x in rest.split(",") if x.strip()]}


def tracks_info(ids: list[str]) -> list[dict]:
    """보관함 곡들의 제목·아티스트·앨범·길이·앨범 아티스트(번호로 하나씩 묻는다 — 몇 곡일 때만). 없는 번호는 빠진다."""
    if not ids:
        return []
    out = []
    for ln in _ask(_TRACK_INFO, *ids, timeout=20.0 + 0.3 * len(ids)).split("\n"):
        c = ln.split("\t")
        if len(c) >= 6:
            out.append({"id": c[0].strip(), "title": _blank(c[1]), "artist": _blank(c[2]), "album": _blank(c[3]),
                        "length": _num(c[4]) or None, "album_artist": _blank(c[5]).strip()})
    return out


def enqueue(album: str, ids: list[str], next_: bool) -> dict:
    """«75 이어 듣기»로 이어 듣는 동안 그 앨범의 곡(ids, 이 차례)을 지금 곡 바로 뒤(next_)나 끝에 담는다(_ENQUEUE).
    보관함에 남는 변경(플레이리스트)이다 — 사용자가 누를 때만 부른다. 소리는 바꾸지 않는다(지금 곡은 그대로 이어진다).
    돌려주는 값: {"why": None | "notqueue" | "nocurrent", "added": 담은 수, "total": 플레이리스트 곡 수}."""
    if not ids:
        raise ValueError("담을 곡이 없습니다")
    out = _ask(_ENQUEUE, QUEUE_NAME, album, "true" if next_ else "false", *ids, timeout=30.0)
    forget()
    p = out.split()
    if p[:1] != ["ok"]:
        return {"why": out if out in ("notqueue", "nocurrent") else "notqueue", "added": 0, "total": None}
    return {"why": None, "added": int(_num(p[1])) if len(p) > 1 else 0, "total": int(_num(p[2])) if len(p) > 2 else None}


def set_track_favorite(track_id: str, on: bool) -> None:
    """보관함 곡 하나(지금 곡이 아니어도)의 즐겨찾기. 보관함에 남는 변경이다 — 앨범 화면에서 누를 때만 부른다."""
    _ask(_FAV_TRACK, "true" if on else "false", str(track_id))
    forget()


def set_album_favorite(album: str, ids: list[str], on: bool) -> int:
    """앨범 즐겨찾기(사전의 album favorited). ids 곡마다 적는다. 바꾼 곡 수를 돌려준다."""
    if not ids:
        return 0
    out = _ask(_FAV_ALBUM, "true" if on else "false", album, *ids, timeout=30.0)
    forget()
    p = out.split()
    return int(_num(p[1])) if len(p) > 1 and p[0] == "ok" else 0


def set_mode(shuffle: bool | None = None, repeat: str | None = None) -> None:
    parts = []
    if shuffle is not None:
        parts.append(f"set shuffle enabled to {'true' if shuffle else 'false'}")
    if repeat in ("off", "one", "all"):
        parts.append(f"set song repeat to {repeat}")
    if parts:
        _run('if application "Music" is running then\ntell application "Music"\n' + "\n".join(parts) + "\nend tell\nend if")
        forget()


def set_favorite(track_id: str, on: bool) -> bool:
    """지금 곡(track_id)의 즐겨찾기 표시. 곡이 이미 바뀌었으면 건드리지 않는다. 보관함에 남는 변경이다."""
    out = _run('on run argv\nif application "Music" is not running then return "off"\ntell application "Music"\n'
               'if (player state as text) is "stopped" then return "stopped"\nset cTrack to current track\n'
               'if ((database ID of cTrack) as text) is not (item 1 of argv) then return "changed"\n'
               'set favorited of cTrack to ((item 2 of argv) is "true")\nend tell\nreturn "ok"\nend run',
               str(track_id), "true" if on else "false")
    forget()
    return out == "ok"
