#!/bin/sh
# 75 streams of music 를 켠다. 끄려면 Ctrl+C (서버가 재생 엔진에 quit 를 보내 장치를 처음대로 돌려놓는다).
#
# 1. 재생 엔진(engine/)이 빌드돼 있지 않거나 소스가 더 새로우면 swift build -c release 로 빌드한다.
# 2. 파이썬 가상 환경(.venv)이 없으면 만들고 requirements.txt 를 설치한다(처음 한 번, 인터넷 필요).
# 3. 서버를 켠다. 서버가 종료 코드 3 으로 끝나면(설정 › «다시 켜기») 바로 다시 켠다. 그 밖의 끝은 그대로 끝낸다.
#    다시 켜는 동안 재생 엔진은 그대로 돈다(소리가 끊기지 않는다). 다시 켜진 서버가 엔진에 붙어 이어받는다.
#
# 환경변수(모두 없어도 된다):
#   M1975_HOME         설정·자료 자리(기본 ~/Library/Application Support/75 streams of music)
#   M1975_LISTEN_PORT  서버 포트(기본 1975)
#   M1975_ENGINE_FAKE  1 이면 가짜 장치로(시험용). DESKENGINE_READONLY=1 이 함께 붙는다
#   M1975_AM_FAKE      1 이면 가짜 Music 앱·가짜 CoreAudio 로(시험용, app/amfake.py). 진짜 Music 앱·장치를 건드리지 않는다
#   M1975_PYTHON       쓸 파이썬(주면 .venv 를 만들지 않는다)
#   M1975_NO_BUILD     1 이면 엔진 빌드를 건너뛴다
cd "$(dirname "$0")/.." || exit 1
ROOT="$(pwd)"
ENGINE_BIN="$ROOT/engine/.build/release/deskengine"

# ---- 1. 재생 엔진
if [ "${M1975_NO_BUILD:-}" != "1" ]; then
  stale=""
  if [ ! -x "$ENGINE_BIN" ]; then
    stale="없음"
  elif [ -n "$(find "$ROOT/engine/Sources" "$ROOT/engine/Package.swift" -newer "$ENGINE_BIN" -type f 2>/dev/null | head -1)" ]; then
    stale="소스가 더 새로움"
  fi
  if [ -n "$stale" ]; then
    echo "재생 엔진 빌드($stale): swift build -c release" >&2
    (cd "$ROOT/engine" && swift build -c release) || { echo "재생 엔진을 빌드하지 못했습니다" >&2; exit 1; }
  fi
fi

# ---- 2. 파이썬
if [ -n "${M1975_PYTHON:-}" ]; then
  PY="$M1975_PYTHON"
else
  if [ ! -x "$ROOT/.venv/bin/python" ]; then
    echo "파이썬 가상 환경을 만듭니다(.venv)" >&2
    python3 -m venv "$ROOT/.venv" && "$ROOT/.venv/bin/pip" install -q -r "$ROOT/requirements.txt" || exit 1
  fi
  PY="$ROOT/.venv/bin/python"
fi

# ---- 3. 서버(«다시 켜기»면 다시 켠다)
HOME_DIR="${M1975_HOME:-$HOME/Library/Application Support/75 streams of music}"
mkdir -p "$HOME_DIR" || exit 1
export M1975_LOG_FILE="${M1975_LOG_FILE:-$HOME_DIR/server.log}"
export M1975_SUPERVISED=run
export M1975_SUPERVISOR_PID=$$
echo "75 streams of music: http://127.0.0.1:${M1975_LISTEN_PORT:-1975}  (기록: $M1975_LOG_FILE)" >&2
while :; do
  "$PY" -m app.main >>"$M1975_LOG_FILE" 2>&1
  code=$?
  [ "$code" -eq 3 ] || exit "$code"
  echo "다시 켭니다" >&2
done
