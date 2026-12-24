"""설정 화면의 바탕(2026-12-13, 설정 1단계).

설정 칸 표(FIELDS) 한 곳에서 이름·설명·종류·검사·적용 방식·탭을 정한다. 화면(web/app.js)은 이 표대로 그린다.
- 읽기: read() — 비밀값은 «있음/없음»만 내보낸다.
- 고치기: write() — 먼저 모두 검사하고(하나라도 틀리면 아무것도 저장하지 않는다), 저장한 뒤
  «바로 적용» 칸은 돌고 있는 서버에 바로 넣는다.
- 남의 웹 페이지가 사용자 브라우저를 빌려 설정을 바꾸지 못하게 same_origin_json() 으로 막는다.
"""
from __future__ import annotations

import logging
import os
import re
import stat
import sys
import time
import unicodedata
import urllib.parse
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any, Callable

from . import access, backup, config, db, media, scanner
from .secret_store import SAFE, SecretError

log = logging.getLogger("1975")

# «소리 처리»(dsp, 0.3.0) 탭에는 이 표의 칸이 없다 — 화면(web/app.js dspPanel)이 /api/dsp 로 따로 그린다(app/dsp.py).
# «점검»(check) 탭에도 이 표의 칸이 없다 — 화면이 /api/checkup 으로 따로 그린다(app/checkup.py, 읽기만).
TABS = (("general", "일반"), ("storage", "저장장치"), ("library", "라이브러리"), ("audio", "오디오"), ("dsp", "소리 처리"),
        ("services", "서비스"), ("obsidian", "옵시디언"), ("backup", "백업"), ("security", "보안"),
        ("check", "점검"), ("about", "대하여"))


LOCAL_HOST, LAN_HOST = "127.0.0.1", "0.0.0.0"
_LOOPBACK = {"127.0.0.1", "localhost", "::1"}


def open_to_lan(cfg) -> bool:
    """지금 이 서버가 집 안 네트워크에 열려 있는가(돌고 있는 값 — 저장만 하고 다시 켜지 않은 값은 아니다)."""
    return (getattr(cfg, "listen_host", "") or LOCAL_HOST) not in _LOOPBACK


@dataclass(frozen=True)
class Field:
    key: str
    tab: str
    label: str
    type: str          # text | number | bool | path | secret | select | readonly | device(엔진의 출력 장치)
    apply: str         # now(바로 적용) | restart(다시 켜야 적용)
    help: str
    check: str = "text"   # 값 검사 방법(_CHECKS)
    max: int = 200
    adv: bool = False     # «고급»: 새로 쓰는 사람에게는 필요 없어 화면에서 접어 둔다
    lo: int = 0           # number 칸의 가장 작은·큰 값(화면의 min·max 와 검사가 같은 값을 쓴다)
    hi: int = 0
    options: tuple = ()   # select 칸: ((값, 이름, 한 줄 설명), …)
    confirm: bool = False  # secret 칸: 화면에서 한 번 더 넣게 한다(접속 비밀번호 — 잘못 치면 다른 기기에서 못 연다)
    placeholder: str = ""  # 빈 칸에 흐리게 보일 예시(값이 아니다)
    when: tuple = ()       # (다른 칸, (값, …)): 그 칸이 이 값들일 때만 화면에 보인다(저장·검사는 늘 한다)


FIELDS: tuple[Field, ...] = (
    Field("user_name", "general", "이름", "text", "now",
          "화면 오른쪽 위 동그라미에 첫 글자가 나옵니다. 비워 두면 동그라미를 감춥니다.", "text", 40),
    Field("server_name", "general", "이 서버 이름", "text", "now",
          "화면에서 이 컴퓨터(75 streams of music 서버)를 부르는 이름입니다. 대하여·신호 경로에 나옵니다. "
          "비워 두면 컴퓨터 이름을 씁니다.", "text", 40),
    Field("listen_port", "general", "접속 포트", "readonly", "restart",
          "휴대폰·아이패드에서 이 번호로 엽니다(예: http://이 컴퓨터 주소:1975). 이번 판에서는 바꿀 수 없습니다."),

    Field("library_root", "storage", "음원 폴더", "path", "restart",
          "75 streams of music 이 읽는 음원 폴더입니다. 파일은 읽기만 하고 고치거나 옮기지 않습니다. "
          "안이 어떻게 나뉘어 있는지는 아래 «폴더 구조»에서 고릅니다. 예: /Volumes/외장 디스크/MUSIC. "
          "외장 디스크가 빠져 있으면 목록은 그대로 두고 «디스크 없음»으로 알립니다. 곡이 이미 있을 때 다른 폴더로 바꾸면, "
          "새 폴더에 없는 곡은 목록에서 빠지고 그 곡의 들은 횟수·기록도 지워집니다.", "dir", 500,
          placeholder="예: /Volumes/외장 디스크/MUSIC 또는 ~/Music/음원"),
    Field("library_layout", "storage", "폴더 구조", "select", "now",
          "곡이 있을 때 바꾸면 음원 폴더의 모든 파일을 처음부터 다시 읽어 앨범을 새로 묶습니다. "
          "파일은 옮기지 않고, 경로가 그대로인 곡의 들은 횟수·기록·대기열은 남습니다. "
          "장르 폴더 «ECM»·«NEW ECM»의 레이블 규칙(ECM Records·ECM New Series)은 «장르 / 아티스트 / 앨범»에서만 씁니다.", "select",
          options=(("genre_artist_album", "장르 / 아티스트 / 앨범",
                    "맨 위 폴더가 장르, 그 안이 아티스트, 그 안이 앨범입니다. 예: Jazz/Keith Jarrett/The Köln Concert/01.flac"),
                   ("artist_album", "아티스트 / 앨범",
                    "맨 위 폴더가 아티스트, 그 안이 앨범입니다. 장르는 파일 태그에서 읽습니다. 예: Keith Jarrett/The Köln Concert/01.flac"),
                   ("tags", "폴더 상관없이 태그로",
                    "폴더 깊이와 상관없이 파일 태그로 앨범·아티스트·장르를 정합니다. 한 폴더에서 앨범 태그가 같은 곡이 한 앨범이고, "
                    "태그가 없으면 폴더 이름을 씁니다."))),

    # 출력 장치(재생 엔진 devices). 화면은 엔진이 알려 준 장치 목록에서 고르게 한다(/api/output/devices).
    Field("output_device", "audio", "출력 장치", "device", "now",
          "재생 엔진이 소리를 보낼 장치입니다(USB DAC 등). 틀 때 그 장치를 혼자 쓰고(독점), 곡의 샘플레이트·비트 깊이에 맞춰 "
          "장치 형식을 바꾸며, 멈추면 처음대로 돌려놓습니다. 그동안 다른 앱(Apple Music 등)은 그 장치로 소리를 내지 못합니다. "
          "고르지 않으면 재생하지 않습니다.", "device", 300),
    Field("engine_release_after", "audio", "일시정지 뒤 장치 놓기(초, 0=놓지 않음)", "number", "now",
          "일시정지가 이만큼 이어지면 재생 엔진이 장치를 놓습니다(독점을 풀고 레이트·형식을 처음대로). 그사이 다른 앱이 그 장치로 "
          "소리를 낼 수 있습니다. 재생을 누르면 장치를 다시 잡아 그 자리부터 잇습니다. 0 이면 일시정지 동안 계속 쥐고 있습니다. "
          "재생 엔진을 다시 띄워야 바뀌는 값이라, 멈춰 있으면 곧바로, 재생 중이면 다음에 멈출 때 적용합니다(0~3600초).",
          "int_range", lo=0, hi=3600),
    Field("show_spectrum", "audio", "스펙트럼", "bool", "now",
          "곡 이야기 화면의 제목 뒤에 스펙트럼을 연하게 깝니다. 서버가 음원 파일을 한 번 읽어 계산해 두며 "
          "재생되는 소리는 건드리지 않습니다. ffmpeg 가 있어야 합니다.", "bool"),
    # Apple Music 직결(3단계, app/amdirect.py): Music 앱 → macOS 기본 출력(위 출력 장치) → DAC. 75 는 소리를 만지지 않는다.
    Field("am_match_rate", "audio", "Apple Music 샘플레이트 맞추기", "bool", "now",
          "Apple Music 으로 들을 때 곡의 샘플레이트가 바뀌면 위 출력 장치의 레이트를 곡에 맞추고, 물리 형식을 그 레이트에서 가장 깊은 "
          "정수 형식으로 둡니다(44.1kHz 곡은 44.1kHz, 96kHz 곡은 96kHz). macOS 가 중간에서 레이트를 바꾸지 않게 하려는 것입니다. "
          "장치가 그 레이트를 받지 않으면(예: 88.2·176.4·192kHz 를 받지 않는 장치) 곡 레이트 이상인 받는 레이트 가운데 가장 낮은 것"
          "(없으면 가장 높은 것)으로 두고 «비트 퍼펙트 아님»으로 알립니다.", "bool"),
    Field("am_restart_on_rate", "audio", "레이트가 바뀌는 곡은 처음부터", "bool", "now",
          "위 «샘플레이트 맞추기»가 장치 레이트를 바꾸는 동안 Music 을 잠깐 세웠다가, 곡이 막 시작한 참이면(15초 안) 처음으로 되감아 "
          "다시 틉니다. 곡 중간이면 세운 자리에서 잇습니다. 끄면 세우지 않고 레이트만 바꿉니다(그 사이 소리가 잠깐 끊기거나 튈 수 있습니다).", "bool"),
    Field("am_rate_settle", "audio", "곡 첫머리의 낮은 레이트 지켜보기(초)", "number", "now",
          "곡이 막 바뀐 뒤 Music 이 알려 주는 레이트가 지금 장치보다 낮은 44.1·48kHz 이면 곧바로 바꾸지 않고 이 초 동안 그대로일 때만 "
          "맞춥니다. Music 은 곡이 바뀐 직후 약 1초 동안 보관함 값(44.1kHz)을 알렸다가 실제 값으로 바꿉니다. "
          "그 대신 정말 44.1·48kHz 인 곡이 더 높은 레이트의 곡 뒤에 오면 첫 몇 초는 macOS 가 레이트를 바꿔 보냅니다(되감지 않고 "
          "그 자리에서 잇습니다). 0 이면 기다리지 않습니다(0~30초).", "int_range", lo=0, hi=30),
    Field("am_restore_default", "audio", "Apple Music 을 끝내면 기본 출력 되돌리기", "bool", "now",
          "Apple Music 화면의 «기본 출력을 이 장치로 바꾸기»로 macOS 기본 출력을 바꿨다면, 내장 음원으로 돌아갈 때 원래 장치로 "
          "되돌립니다. 그사이 기본 출력을 직접 다른 장치로 바꿨으면 건드리지 않습니다.", "bool"),
    # 음량 맞추기(0.5.15, app/loudness.py). 같은 스위치가 «소리 처리» 화면에도 있다.
    Field("loudness_match", "audio", "음량 맞추기(내 음반)", "bool", "now",
          "켜면 큰 음반을 -18 LUFS 까지 낮춰 틉니다. 낮춘 곡은 비트 퍼펙트가 아닙니다. 작은 음반을 올리지는 않습니다. "
          "한 음반의 곡들은 같은 만큼 낮춰 곡 사이의 크기 차이를 지킵니다. 설정 › 라이브러리의 «음량 재기»로 잰 곡에만 걸리고, "
          "다음에 새로 트는 곡부터 바뀝니다. 장치 볼륨과 Apple Music 은 건드리지 않습니다.", "bool"),
    # 추천(0.5.14, app/recommend.py). 소리는 만지지 않는다(볼륨·레이트 그대로). 사람이 멈춘 뒤에는 틀지 않는다.
    Field("recommend_autoplay", "audio", "끝나면 추천 곡 이어 듣기", "bool", "now",
          "내 음반 대기열이 마지막 곡까지 저절로 끝나면 «추천»의 내 음반 곡 다섯 곡을 대기열에 더해 이어 틉니다. "
          "Apple Music 은 75 에서 튼 곡이나 앨범이 끝나 Music 앱이 멈추면 보관함의 추천 곡 하나를 틉니다. "
          "멈춤·일시정지를 누른 뒤나 재생 오류 뒤에는 틀지 않습니다. 볼륨은 건드리지 않습니다. "
          "보관함에 없는 Apple Music 곡은 틀 수 없습니다.", "bool"),

    # 밖의 서비스: 한 줄에 하나, 켜고 끄기 + 무엇을 보내는지 한 문장(app/story.py 가 실제로 보내는 것).
    # 끄면 그 서비스에는 아무것도 보내지 않는다(story.py 가 요청 전에 막는다). 받아 둔 것은 그대로 보여 준다.
    Field("use_musicbrainz", "services", "MusicBrainz (곡·음반 정보)", "bool", "now",
          "곡 제목·아티스트·앨범 이름을 보내 첫 발매일·작곡·연주자·장르를 찾습니다. 아래 연락처를 넣었으면 함께 보냅니다.",
          "bool"),
    Field("contact", "services", "MusicBrainz 연락처", "text", "now",
          "MusicBrainz 가 요청하는 연락처입니다. 이메일이나 http(s) 주소를 넣으면 MusicBrainz 에 물을 때만 프로그램 이름 뒤에 "
          "붙여 보냅니다(다른 서비스에는 보내지 않습니다). 비워 두면 프로그램 이름과 판만 보냅니다. "
          "연락처가 없으면 MusicBrainz 가 요청을 더 자주 거절할 수 있습니다.", "contact", 120),
    Field("use_lyrics", "services", "LRCLIB (가사)", "bool", "now",
          "곡 제목·아티스트·앨범 이름·길이를 보내 가사를 찾습니다.", "bool"),
    Field("use_wikipedia", "services", "위키백과·위키데이터 (약력·음반 글)", "bool", "now",
          "아티스트 이름이나 MusicBrainz 번호를 보내 아티스트 약력과 음반 글을 찾습니다.", "bool"),
    Field("use_discogs", "services", "Discogs (음반 크레딧·레이블)", "bool", "now",
          "아티스트 이름·앨범 이름과 아래 개인 토큰을 보내 음반 크레딧·레이블·음반 번호를 찾습니다. 토큰이 없으면 묻지 않습니다.",
          "bool"),
    Field("discogs_token", "services", "Discogs 개인 토큰", "secret", "now",
          "넣으면 MusicBrainz 가 못 찾은 음반의 크레딧·레이블을 Discogs 에서 찾습니다. "
          "discogs.com › Settings › Developers › Generate new token 으로 만듭니다. 키체인에 보관하고 화면에 다시 보여 주지 않습니다.",
          "token", 200),
    Field("use_ecm", "services", "ECM 공식 사이트 (ECM 음반 정보)", "bool", "now",
          "ecmrecords.com 이 공개한 음반 주소 목록과 음반 페이지를 받습니다. 발매일·녹음·연주자·곡별 작곡가·소개 글을 앨범 정보 맨 위에 "
          "보여 줍니다. 그 목록에서 못 찾은 음반만 앨범 제목과 아티스트 이름을 그 사이트의 검색에 보냅니다. "
          "켜 두면 보관함의 ECM 음반을 뒤에서 한 장씩 미리 받아 두고, AI 해설을 켰으면 소개 글도 하나씩 한국어로 옮깁니다.",
          "bool"),
    Field("use_ai", "services", "AI 해설", "bool", "now",
          "곡 정보(제목·아티스트·앨범·연도·장르·MusicBrainz 자료)를 아래 «AI 연결»에서 고른 회사에 보내 해설을 씁니다. "
          "가사 해설은 가사까지, 외국어 위키백과·ECM 글을 한국어로 옮길 때는 그 글을 보냅니다. 요금은 각자의 계정에 붙습니다. "
          "끄면 어느 회사에도 보내지 않습니다.", "bool"),
    Field("use_prefill", "services", "내 음반 정보 미리 받기", "bool", "now",
          "아직 틀지 않은 내 음반의 곡 정보·가사·약력·앨범 글을 뒤에서 천천히 받아 둡니다. 곡을 틀 때 보내는 것과 같은 것을 "
          "위에서 켠 서비스에만 보냅니다. AI 해설을 켜고 아래 «AI 연결»을 골랐으면 외국어 글을 한국어로 옮깁니다. "
          "이때 고른 AI 연결의 사용량이나 요금이 듭니다. 음반이 많으면 옮길 글도 많습니다.", "bool"),
    # AI 연결(app/story.py AI_BACKENDS). 고른 길 하나로만 보낸다. 키는 키체인에, 화면에는 «있음/없음»만.
    Field("ai_backend", "services", "AI 연결", "select", "now",
          "AI 해설·번역을 보낼 곳입니다. 모두 쓰는 사람 자신의 계정으로 쓰고, 요금도 그 계정에 붙습니다. "
          "Gemini 는 API 키로만 연결합니다(구글 계정 로그인 방식은 약관상 계정 정지 위험). "
          "고른 뒤 저장하고 아래 «연결 시험»으로 확인하세요.", "ai_backend",
          options=(("", "고르지 않음", "AI 해설을 하지 않습니다."),
                   ("claude_api", "Claude — Anthropic API 키",
                    "아래 «Anthropic API 키»를 씁니다(비워 두면 환경변수 ANTHROPIC_API_KEY 나 터미널의 ant auth login). "
                    "anthropic 패키지가 있어야 합니다(설치: .venv/bin/pip install anthropic)."),
                   ("claude_code", "Claude — 이 맥의 Claude Code",
                    "이 맥에 설치하고 로그인한 Claude Code(claude)를 부릅니다. 구독 로그인이 없으면 Anthropic API(환경변수·ant auth login)로 씁니다. "
                    "Anthropic 약관상 다른 앱이 구독을 대신 쓰는 것이 허용되는지 분명하지 않습니다. 본인 책임으로 고르세요."),
                   ("openai_api", "ChatGPT — OpenAI API 키",
                    "아래 «OpenAI API 키»와 «OpenAI 모델»을 씁니다(키를 비워 두면 환경변수 OPENAI_API_KEY)."),
                   ("codex", "ChatGPT — 이 맥의 Codex CLI",
                    "이 맥에 설치하고 로그인(codex login)한 OpenAI Codex CLI 를 부릅니다. OpenAI 는 자동화에는 API 키를 권합니다. "
                    "ChatGPT 로그인을 다른 앱이 쓰는 것에 대한 약관 문구는 찾지 못했습니다 — 본인 판단으로 고르세요."),
                   ("gemini_api", "Gemini — Google AI Studio API 키",
                    "아래 «Gemini API 키»와 «Gemini 모델»을 씁니다(키를 비워 두면 환경변수 GEMINI_API_KEY). "
                    "Gemini 는 API 키로만 연결합니다(구글 계정 로그인 방식은 약관상 계정 정지 위험)."))),
    Field("anthropic_api_key", "services", "Anthropic API 키", "secret", "now",
          "console.anthropic.com 에서 만든 API 키입니다. 키체인에 보관하고 화면에 다시 보여 주지 않습니다.", "token", 256,
          when=("ai_backend", ("claude_api",))),
    Field("claude_model", "services", "Claude 모델(선택)", "text", "now",
          "비워 두면 기본 모델(Claude Sonnet 5.5)을 씁니다. 모델 이름은 자주 바뀝니다 — Anthropic 모델 목록에서 확인하세요.",
          "model", 100, placeholder="비워 두면 claude-sonnet-5-5", when=("ai_backend", ("claude_api",))),
    Field("openai_api_key", "services", "OpenAI API 키", "secret", "now",
          "platform.openai.com 에서 만든 API 키입니다. 키체인에 보관하고 화면에 다시 보여 주지 않습니다.", "token", 256,
          when=("ai_backend", ("openai_api",))),
    Field("openai_model", "services", "OpenAI 모델", "text", "now",
          "꼭 넣어야 합니다. 모델 이름은 자주 바뀝니다 — OpenAI 모델 목록에서 확인하세요.", "model", 100,
          placeholder="예: gpt-6.2-sol", when=("ai_backend", ("openai_api",))),
    Field("codex_model", "services", "Codex 모델(선택)", "text", "now",
          "비워 두면 Codex 의 기본 모델을 씁니다. 모델 이름은 자주 바뀝니다 — OpenAI 모델 목록에서 확인하세요.", "model", 100,
          placeholder="비워 두면 Codex 기본 모델", when=("ai_backend", ("codex",))),
    Field("gemini_api_key", "services", "Gemini API 키", "secret", "now",
          "aistudio.google.com 에서 만든 API 키입니다. 키체인에 보관하고 화면에 다시 보여 주지 않습니다.", "token", 256,
          when=("ai_backend", ("gemini_api",))),
    Field("gemini_model", "services", "Gemini 모델", "text", "now",
          "꼭 넣어야 합니다. 모델 이름은 자주 바뀝니다 — Google AI Studio 모델 목록에서 확인하세요.", "model", 100,
          placeholder="예: gemini-3.8-flash", when=("ai_backend", ("gemini_api",))),

    Field("use_apple_music", "services", "Apple Music 앱 (이 맥)", "bool", "now",
          "이 맥의 Music 앱에 지금 곡·플레이리스트·보관함을 물어 75 화면에서 고르고 틀게 합니다(AppleScript). 밖으로 보내는 것은 "
          "없습니다. 처음 물을 때 macOS 가 «음악 앱 제어 허용»을 물을 수 있습니다. 앨범 화면에서 곡을 누르면 그 앨범을 이어 듣도록 "
          "보관함에 플레이리스트 «75 이어 듣기»를 하나 만들어(있으면 비우고) 씁니다. 끄면 Music 앱에 아무것도 묻지 않습니다.", "bool"),

    Field("vault_root", "obsidian", "볼트 폴더", "path", "restart",
          "옵시디언 볼트 폴더입니다. 비우면 옵시디언 연동(청취 기록·CD 노트·사람 노트)을 끕니다. 예: ~/Documents/내 볼트",
          "dir_or_empty", 500),
    Field("vault_name", "obsidian", "볼트 이름", "text", "restart",
          "옵시디언에서 노트를 열 때 쓰는 볼트 이름입니다. 비우면 볼트 폴더 이름을 씁니다.", "text", 100),
    Field("listening_log_dir", "obsidian", "청취 기록 폴더", "text", "restart",
          "볼트 안의 폴더입니다. 30초 넘게 들은 곡이 이 폴더의 YYYY-MM.md 에 한 줄씩 쌓입니다. "
          "비우면 기록하지 않습니다. 예: 음악/청취기록", "relpath", 200),
    Field("cd_notes_dir", "obsidian", "CD 노트 폴더", "text", "restart",
          "볼트 안의 폴더입니다. 노트 머리말의 artist·album 으로 앨범과 잇습니다. 비우면 잇지 않습니다. 예: 음악/CD",
          "relpath", 200),
    Field("people_notes_dir", "obsidian", "사람 노트 폴더", "text", "restart",
          "볼트 안의 폴더입니다. 그 안의 «아티스트»·«작곡가»·«책 속 인물» 폴더에 있는 노트를 약력 자리에 먼저 보입니다. "
          "책에서 모은 글이 있는 사람은 위키백과에 묻지 않습니다. 노트는 읽기만 합니다. 비우면 위키백과만 봅니다. 예: 음악",
          "relpath", 200),
    Field("books_dir", "obsidian", "독서 요약 폴더", "text", "restart",
          "볼트 안의 폴더입니다. 머리말 type 이 «독서요약»인 노트에서 책이 권한 음반(아티스트·음반·번호·쪽수)만 읽어 «추천»에 "
          "보입니다. 책의 글은 가져오지 않습니다. 노트는 읽기만 합니다. 비우면 책 추천을 끕니다. 예: 책/요약",
          "relpath", 200),

    # 백업(app/backup.py). 모두 바로 적용 — 다음 백업·다음 자동 살펴보기부터 쓴다.
    Field("backup_dir", "backup", "백업 폴더", "path", "now",
          "백업 파일(75-backup-날짜-시각.zip)을 두는 폴더입니다. 비워 두면 설정 폴더 안의 backups 폴더를 씁니다. "
          "다른 디스크(외장 디스크 등)에 두면 이 컴퓨터의 디스크가 고장 나도 백업이 남습니다.", "dir_or_empty", 500),
    Field("backup_auto", "backup", "자동 백업", "bool", "now",
          "켜 두면 한 시간마다 살펴서, 마지막 백업이 아래 간격보다 오래되었으면 새로 만듭니다.", "bool"),
    Field("backup_every_days", "backup", "자동 백업 간격(일)", "number", "now",
          "며칠마다 자동으로 백업할지 정합니다(1~30일).", "int_range", lo=1, hi=30),
    Field("backup_keep", "backup", "남길 자동 백업 수", "number", "now",
          "자동 백업을 이만큼만 남기고 오래된 것부터 지웁니다(1~60개). 손으로 만든 백업과 «되돌리기 전 백업»은 "
          "지우지 않습니다.", "int_range", lo=1, hi=60),

    # 접속 보안(app/access.py). 비밀번호는 해시만 키체인에 둔다.
    # 여는 범위(listen_host): 새로 설치하면 이 맥에서만. 집 안에 열려면 비밀번호가 있어야 한다(write 의 _lan_check).
    Field("listen_host", "security", "여는 범위", "select", "restart",
          "이 서버를 어디서 열 수 있는지 정합니다. 집 안 다른 기기에서도 열려면 접속 비밀번호를 먼저 정해야 합니다"
          "(같은 저장에서 함께 정해도 됩니다). 인터넷에 그대로 내놓는 용도는 아닙니다(HTTPS 가 없습니다).", "listen_host",
          options=((LOCAL_HOST, "이 맥에서만", "이 맥의 브라우저(http://127.0.0.1:1975)에서만 엽니다. 다른 기기에서는 열리지 않습니다."),
                   (LAN_HOST, "집 안 다른 기기(아이폰 등)에서도 열기",
                    "같은 네트워크의 휴대폰·아이패드·다른 컴퓨터에서 http://이 맥 주소:1975 로 엽니다. 접속 비밀번호가 있어야 합니다."))),
    Field("access_password", "security", "접속 비밀번호", "secret", "now",
          "정하면 다른 기기(휴대폰·아이패드·다른 컴퓨터)에서 처음 열 때 이 비밀번호를 한 번 넣어야 합니다. 집 안 다른 기기에서도 "
          "열어 둔 채 비워 두면 같은 네트워크의 누구나 열고 조종할 수 있습니다. 비밀번호는 그대로 두지 않고 되돌릴 수 없게 바꾼 값(해시)만 "
          f"키체인에 둡니다. {access.PW_MIN}자 이상.", "password", access.PW_MAX, confirm=True),
    Field("access_local_free", "security", "이 컴퓨터에서는 묻지 않기", "bool", "now",
          "켜 두면 이 서버 컴퓨터에서 연 화면(주소 127.0.0.1·localhost)은 비밀번호를 묻지 않습니다. 비밀번호를 잊었을 때 "
          "여기서 바꿀 수 있습니다.", "bool"),
)
BY_KEY = {f.key: f for f in FIELDS}
# 화면에서 바꾸지 않는다(표에 없거나 readonly).
NOT_EDITABLE = {"listen_port", "session_secret", "output_device_name"}


class Bad(ValueError):
    """값이 틀렸다. 메시지는 화면에 그대로 나간다(값은 넣지 않는다)."""


def _text(v: Any, f: Field) -> str:
    if not isinstance(v, str):
        raise Bad("글자로 넣어 주세요")
    v = v.strip()
    if len(v) > f.max:
        raise Bad(f"{f.max}자까지 넣을 수 있습니다")
    if any(ord(c) < 32 or ord(c) == 127 for c in v):
        raise Bad("줄바꿈 같은 특수 문자는 넣을 수 없습니다")
    return v


def _dir(v: Any, f: Field, empty_ok: bool = False) -> str:
    v = _text(v, f)
    if not v:
        if empty_ok:
            return ""
        raise Bad("폴더를 정해 주세요")
    p = os.path.expanduser(v)
    if not os.path.isabs(p):
        raise Bad("/ 로 시작하는 전체 경로를 넣어 주세요")
    if not os.path.isdir(p):
        raise Bad("그런 폴더가 없습니다")
    return os.path.normpath(p)


def _relpath(v: Any, f: Field) -> str:
    v = _text(v, f)
    if not v:
        return ""
    if v.startswith(("/", "~")):
        raise Bad("볼트 안의 폴더 이름만 넣어 주세요(/ 나 ~ 로 시작하지 않게)")
    parts = [p for p in PurePosixPath(v).parts if p != "."]
    if ".." in parts:
        raise Bad("«..» 은 쓸 수 없습니다")
    return "/".join(parts)


def _token(v: Any, f: Field) -> str:
    if not isinstance(v, str):
        raise Bad("글자로 넣어 주세요")
    v = v.strip()
    if len(v) > f.max:
        raise Bad(f"{f.max}자까지 넣을 수 있습니다")
    if v and not SAFE.fullmatch(v):
        raise Bad("토큰에는 영문·숫자와 . _ ~ + / = - 만 쓸 수 있습니다")
    return v


def _bool(v: Any, f: Field) -> bool:
    if not isinstance(v, bool):
        raise Bad("켬이나 끔으로 넣어 주세요")
    return v


_EMAIL = re.compile(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")


def _contact(v: Any, f: Field) -> str:
    """MusicBrainz 연락처: 이메일이나 http(s) 주소. 요청 머리(User-Agent)에 그대로 들어가므로
    빈칸·괄호·한글 같은 글자는 받지 않는다(괄호는 «이름/판 ( 연락처 )» 꼴을 깨고, 한글은 머리에 실을 수 없다)."""
    v = _text(v, f)
    if not v:
        return ""
    bad = "이메일(예: name@example.com)이나 http:// · https:// 로 시작하는 주소를 넣어 주세요"
    if any(not 33 <= ord(c) < 127 or c in "()" for c in v):
        raise Bad(bad + " — 빈칸·괄호·한글은 쓸 수 없습니다")
    if _EMAIL.fullmatch(v):
        return v
    try:
        sp = urllib.parse.urlsplit(v)
    except ValueError:
        sp = None
    if sp and sp.scheme in ("http", "https") and sp.netloc:
        return v
    raise Bad(bad)


def _select(v: Any, f: Field) -> str:
    if not isinstance(v, str) or v not in [o[0] for o in f.options]:
        raise Bad("고를 수 있는 값이 아닙니다")
    return v


def _int_range(v: Any, f: Field) -> int:
    if isinstance(v, str) and v.strip().isdigit():
        v = int(v.strip())
    if isinstance(v, bool) or not isinstance(v, int) or not f.lo <= v <= f.hi:
        raise Bad(f"{f.lo}부터 {f.hi} 사이의 숫자를 넣어 주세요")
    return v


def _password(v: Any, f: Field) -> str:
    """새 접속 비밀번호(평문). 빈 값은 «비밀번호 없애기». 앞뒤 빈칸도 비밀번호의 일부로 둔다(자르지 않는다)."""
    if v == "":
        return ""
    why = access.check_password_text(v)
    if why:
        raise Bad(why)
    return v


_DEVICE = re.compile(r"[^\x00-\x1f\x7f]{1,300}")


def _device(v: Any, f: Field) -> str:
    """출력 장치 UID(엔진 devices 의 uid). 비우면 «고르지 않음». 있는 장치인지는 화면이 엔진 목록에서 고르게 해서 맞춘다."""
    v = _text(v, f)
    if v and not _DEVICE.fullmatch(v):
        raise Bad("장치 이름에 쓸 수 없는 글자가 있습니다")
    return v


_MODEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/@-]{0,99}")


def _model(v: Any, f: Field) -> str:
    """AI 모델 이름(비워도 된다 — 필요한지는 점검·연결 시험이 알린다). 주소에 들어가므로 영문·숫자와 . _ : / @ - 만."""
    v = _text(v, f)
    if v and not _MODEL.fullmatch(v):
        raise Bad("모델 이름에는 영문·숫자와 . _ : / @ - 만 쓸 수 있습니다")
    return v


def _ai_backend(v: Any, f: Field) -> str:
    """AI 연결. 예전 이름 "api" 는 claude_api 로 받는다."""
    return _select("claude_api" if v == "api" else v, f)


_CHECKS: dict[str, Callable[[Any, Field], Any]] = {
    "text": _text, "dir": _dir, "dir_or_empty": lambda v, f: _dir(v, f, True), "relpath": _relpath,
    "token": _token, "bool": _bool, "contact": _contact, "select": _select,
    "int_range": _int_range, "password": _password, "device": _device,
    "model": _model, "ai_backend": _ai_backend, "listen_host": _select,
}


# ---------------------------------------------------------------- 상태

def library_empty() -> bool:
    return db.row("SELECT 1 AS x FROM tracks LIMIT 1") is None


def apply_of(f: Field) -> str:
    """적용 방식. 음원 폴더는 라이브러리가 비어 있을 때(처음 설정할 때)만 바로 적용한다.
    곡이 있을 때 바로 바꾸면 훑기가 새 폴더에 없는 곡과 그 들은 기록을 지우고, 대기열의 곡이 사라질 수 있다.
    그래서 그때는 다시 켤 때 한 번에 하게 둔다. 훑는 중에도 바로 적용하지 않는다(훑기가 옛 폴더로 끝난다)."""
    if f.key == "library_root" and not scanner.STATE.running and library_empty():
        return "now"
    return f.apply


def needs_setup(cfg) -> list[str]:
    """꼭 채워야 하는데 비었거나 틀린 설정. 화면 위에 띠를 띄운다."""
    return [] if cfg.library_root and os.path.isdir(cfg.library_root) else ["library_root"]


def first_run(cfg) -> bool:
    """처음 켠 설치인가: 음원 폴더를 한 번도 정하지 않았다. 그때만 «처음 설정 안내»를 띄운다.
    폴더를 정했는데 지금 안 보이는 것(외장 디스크가 빠짐 등)은 처음 설치가 아니다 — 화면 위 띠만 띄운다."""
    return not (config.saved().get("library_root") or cfg.library_root)


def pending() -> list[str]:
    """저장했지만 다시 켜야 적용되는 설정(저장한 값과 지금 서버가 쓰는 값이 다르다)."""
    s, r = config.saved(), config.running()
    return [f.key for f in FIELDS if f.type not in ("readonly", "secret") and s.get(f.key) != r.get(f.key)]


def log_path() -> str | None:
    """기록 파일 자리. tools/run.sh 는 서버 기록을 <설정 폴더>/server.log 에 쓰고 그 자리를 M1975_LOG_FILE 로 알려 준다.
    그렇지 않으면 표준출력·표준오류가 파일일 때만 그 자리를 안다."""
    env = config.env("LOG_FILE")
    if env and os.path.isfile(env):
        return env
    try:
        import fcntl
    except ImportError:
        return None
    if not hasattr(fcntl, "F_GETPATH"):
        return None
    for fd in (2, 1):
        try:
            if stat.S_ISREG(os.fstat(fd).st_mode):
                return fcntl.fcntl(fd, fcntl.F_GETPATH, bytes(1024)).split(b"\0", 1)[0].decode("utf-8", "replace")
        except OSError:
            continue
    return None


def about(cfg=None, engine: dict | None = None) -> dict:
    # code_dir: 프로젝트 폴더. ffmpeg: 파일 스펙트럼과 음량 재기에만 쓴다(소리를 내는 길에는 쓰지 않는다).
    return {"name": config.APP_NAME, "version": config.VERSION, "home": str(config.HOME),
            "data_dir": str(config.HOME / "data"), "code_dir": str(config.program_dir()),
            "supervisor": supervisor(),
            "secret_store": config.secret_label(), "secret_note": config.secret_note(),
            "log_path": log_path(), "python": sys.version.split()[0],
            "server_name": config.server_display_name(cfg) if cfg is not None else config.host_name(),
            "host_name": config.host_name(), "ffmpeg": bool(media.ffmpeg_path()), "engine": engine or {}}


def _value(f: Field, cfg, saved: dict):
    if f.type == "secret":
        return {"set": bool(getattr(cfg, f.key, ""))}       # 값은 절대 내보내지 않는다
    if f.type == "readonly":
        return getattr(cfg, f.key)                           # 지금 쓰는 값
    return saved.get(f.key, getattr(cfg, f.key))             # 저장한 값(고치는 칸)


def _field_out(f: Field, cfg, saved: dict, local: bool) -> dict:
    out = {"key": f.key, "label": f.label, "help": f.help, "type": f.type, "advanced": f.adv,
           "value": _value(f, cfg, saved), "apply": apply_of(f)}
    if f.type == "number":
        out |= {"min": f.lo, "max": f.hi}
    if f.options:
        out["options"] = [{"value": v, "label": n, "help": h} for v, n, h in f.options]
    if f.confirm:
        out["confirm"] = True
    if f.placeholder:
        out["placeholder"] = f.placeholder
    if f.when:
        out["when"] = {"key": f.when[0], "values": list(f.when[1])}
    if f.check == "password":
        # 비밀번호가 있으면 바꾸거나 지울 때 지금 비밀번호를 묻는다(이 컴퓨터 자신에서 연 화면은 묻지 않는다)
        out["current_needed"] = bool(getattr(cfg, f.key, "")) and not local
    return out


def read(cfg, ctx: dict | None = None, engine: dict | None = None) -> dict:
    """ctx: {local: 이 컴퓨터 자신에서 온 요청인가, logged_in: 로그인 쿠키가 맞는가}(main 이 요청에서 채운다)."""
    ctx = ctx or {}
    local = bool(ctx.get("local"))
    saved = config.saved()
    tabs = [{"id": tid, "name": name,
             "fields": [_field_out(f, cfg, saved, local) for f in FIELDS if f.tab == tid]}
            for tid, name in TABS]
    # restore_pending: 준비해 둔 되돌리기(다시 켜면 적용), restored: 이번에 켤 때 되돌린 결과(설정 3단계)
    return {"home": str(config.HOME), "secret_store": config.secret_label(), "restart_pending": pending(),
            "needs_setup": needs_setup(cfg), "first_run": first_run(cfg),
            "library_tracks": db.row("SELECT COUNT(*) AS n FROM tracks")["n"],
            "restore_pending": backup.pending_info(), "restored": backup.LAST_RESTORE,
            "access": {"on": bool(cfg.access_password), "local_free": bool(cfg.access_local_free),
                       "client_local": local, "logged_in": bool(ctx.get("logged_in")), "lan": open_to_lan(cfg)},
            "tabs": tabs, "about": about(cfg, engine)}


# ---------------------------------------------------------------- 폴더 고르기

DIRS_MAX = 2000      # 한 폴더에서 보여 줄 폴더 수


def _nfc(s: str) -> str:
    return unicodedata.normalize("NFC", s)


VOLUMES = "/Volumes"
ROOTS_MAX = 20       # 바로 가기 단추에 보일 디스크 수


def dir_roots() -> list[dict]:
    """폴더 고르기의 바로 가기: 홈 폴더 · 음악 폴더 · /Volumes 아래 디스크마다(시동 디스크로 가는 바로가기는 빼고) · /Volumes."""
    home = str(Path.home())
    roots = [{"name": "홈 폴더", "path": home}]
    music = os.path.join(home, "Music")
    if os.path.isdir(music):
        roots.append({"name": "음악", "path": music})
    disks: list[str] = []
    try:
        with os.scandir(VOLUMES) as it:
            for e in it:
                if e.name.startswith("."):
                    continue
                try:
                    if e.is_dir() and os.path.realpath(e.path) != "/":
                        disks.append(e.name)
                except OSError:
                    continue
    except OSError:
        pass
    disks.sort(key=lambda n: _nfc(n).casefold())
    roots += [{"name": _nfc(n), "path": os.path.join(VOLUMES, n), "disk": True} for n in disks[:ROOTS_MAX]]
    roots.append({"name": "외장 디스크·공유 폴더", "path": VOLUMES})
    return roots


PERMISSION_FIX = ("macOS «시스템 설정 › 개인정보 보호 및 보안 › 파일 및 폴더»(외장 디스크면 «이동식 볼륨», 안 되면 «전체 디스크 접근 권한»)에서 "
                  "이 서버를 켠 프로그램(터미널 등)에 허락한 뒤 서버를 다시 켜세요")
COUNT_MAX = 2000     # 음원 폴더 확인: 음원 파일을 이만큼까지만 센다(그 위는 «… 넘음»)
COUNT_DIRS = 3000    # 들어가 볼 폴더 수 한도
COUNT_SECONDS = 2.0  # 세는 시간 한도


def library_check(path: str) -> tuple[int, dict]:
    """음원 폴더 확인(설정 › 저장장치·점검): 있는지, 읽을 수 있는지, 음원 파일이 대강 몇 개인지.
    파일 이름(확장자)만 보고 내용은 열지 않는다. 숨은 폴더·«_»로 시작하는 폴더는 훑기(scanner)처럼 건너뛴다.
    세는 것은 COUNT_MAX 개·COUNT_DIRS 폴더·COUNT_SECONDS 초까지만 — 넘으면 more=True(«… 넘음»)."""
    raw = (path or "").strip()
    if not raw:
        return 400, {"ok": False, "why": "폴더를 정해 주세요"}
    p = os.path.normpath(os.path.expanduser(raw))
    if not os.path.isabs(p):
        return 400, {"ok": False, "why": "/ 로 시작하는 전체 경로를 넣어 주세요"}
    out: dict = {"path": p, "display": _nfc(p), "exists": os.path.exists(p), "readable": False, "audio": 0, "more": False}
    if not out["exists"]:
        hint = " (외장 디스크가 빠져 있을 수 있습니다)" if p.startswith(VOLUMES + "/") else ""
        return 200, out | {"ok": False, "why": f"그런 폴더가 없습니다{hint}"}
    if not os.path.isdir(p):
        return 200, out | {"ok": False, "why": "폴더가 아닙니다"}
    t0, n, dirs, stack, denied = time.monotonic(), 0, 0, [p], 0
    while stack:
        d = stack.pop()
        dirs += 1
        try:
            with os.scandir(d) as it:
                entries = list(it)
        except PermissionError:
            if d == p:
                return 200, out | {"ok": False, "why": "이 폴더를 읽을 수 없습니다(권한 없음)", "fix": PERMISSION_FIX}
            denied += 1
            continue
        except OSError as e:
            if d == p:
                return 200, out | {"ok": False, "why": f"이 폴더를 읽지 못했습니다({type(e).__name__})"}
            continue
        sub = []
        for e in entries:
            if e.name.startswith((".", "_")):
                continue
            try:
                if e.is_dir():
                    sub.append(e.path)
                elif os.path.splitext(e.name)[1].lower() in scanner.AUDIO_EXT:
                    n += 1
            except OSError:
                continue
        stack.extend(sorted(sub, reverse=True))
        if n >= COUNT_MAX or dirs >= COUNT_DIRS or time.monotonic() - t0 > COUNT_SECONDS:
            out["more"] = bool(stack) or n >= COUNT_MAX
            break
    out |= {"readable": True, "audio": n, "denied": denied}
    if n == 0 and not out["more"]:
        return 200, out | {"ok": False, "why": "음원 파일을 찾지 못했습니다(FLAC·WAV·AIFF·ALAC(m4a)·DSF 등). 폴더가 맞는지 확인하세요"}
    out["ok"] = True
    if denied:
        out |= {"note": f"안의 폴더 {denied}개는 읽을 수 없습니다(권한 없음)", "fix": PERMISSION_FIX}
    return 200, out


def list_dirs(path: str) -> tuple[int, dict]:
    """폴더 고르기(설정 화면): path 안의 폴더만(파일·«.»으로 시작하는 숨은 폴더는 빼고) 이름 차례로 돌려준다.
    (HTTP 코드, 답). 화면에 보일 이름(name·display)은 NFC 로 바꾸지만, 다시 열 때 쓸 경로(path)는 디스크에 적힌 그대로 둔다.
    macOS 는 한글 이름을 NFD 로 준다. 경로까지 NFC 로 바꿔 보내면 그 경로로 다시 열 때 이름이 어긋날 수 있다."""
    home = str(Path.home())
    roots = dir_roots()
    p = os.path.expanduser((path or "").strip()) or home
    if not os.path.isabs(p):
        return 400, {"detail": "/ 로 시작하는 전체 경로를 넣어 주세요"}
    p = os.path.normpath(p)
    names: list[str] = []
    try:
        with os.scandir(p) as it:
            for e in it:
                if e.name.startswith("."):
                    continue
                try:
                    if e.is_dir():          # 폴더로 가는 바로가기(심볼릭 링크)도 폴더로 본다
                        names.append(e.name)
                except OSError:
                    continue
    except FileNotFoundError:
        return 404, {"detail": "그런 폴더가 없습니다"}
    except NotADirectoryError:
        return 400, {"detail": "폴더가 아닙니다"}
    except PermissionError:
        return 403, {"detail": f"이 폴더는 열어 볼 수 없습니다(권한 없음). {PERMISSION_FIX}"}
    except OSError as e:
        return 403, {"detail": f"이 폴더를 읽지 못했습니다({type(e).__name__})"}
    # 한글은 NFC 로 바꿔야 가나다 차례가 맞는다(NFD 낱자로 견주면 어긋난다). 대소문자는 가리지 않는다.
    names.sort(key=lambda n: (_nfc(n).casefold(), n))
    parent = os.path.dirname(p) if p != "/" else None
    return 200, {"path": p, "display": _nfc(p), "parent": parent, "roots": roots, "more": len(names) > DIRS_MAX,
                 "dirs": [{"name": _nfc(n), "path": os.path.join(p, n)} for n in names[:DIRS_MAX]]}


def _fail(errors: dict, detail: str = "고칠 곳이 있습니다") -> dict:
    return {"ok": False, "detail": detail, "changed": [], "restart_needed": [], "errors": errors}


def _password_change(cfg, new: str, ctx: dict) -> tuple[int, dict] | None:
    """접속 비밀번호를 바꾸거나 지울 수 있는지. 안 되면 (HTTP 코드, 답). 비밀번호가 이미 있으면 지금 비밀번호가 맞아야 한다 —
    다만 이 컴퓨터 자신에서 연 화면은 묻지 않는다(비밀번호를 잊었을 때 서버 컴퓨터 앞에서 바꾸는 길). 틀리면 로그인처럼 늦춘다."""
    if not cfg.access_password or ctx.get("local"):
        return None
    who = str(ctx.get("who") or "")
    wait = access.LIMITER.wait(who)
    if wait:
        return 429, _fail({"access_password": f"여러 번 틀려서 잠시 막았습니다. {wait}초 뒤에 다시 해 주세요"})
    if not access.verify_password(ctx.get("current"), cfg.access_password):
        wait = access.LIMITER.fail(who)
        log.warning("접속 비밀번호 바꾸기: 지금 비밀번호가 틀림(%s)", who)
        return 403, _fail({"access_password": "지금 비밀번호가 맞지 않습니다" + (f". {wait}초 뒤에 다시 해 주세요" if wait else "")})
    access.LIMITER.ok(who)
    return None


def _lan_check(cfg, clean: dict, saved: dict) -> str | None:
    """집 안 네트워크에 새로 열려면 접속 비밀번호가 있어야 한다(같은 저장에서 함께 정해도 된다).
    이미 집 안에 열려 있던 설치(저장된 값이 같다)는 막지 않는다 — 예전 판부터 쓰던 설정은 그대로 둔다."""
    host = clean.get("listen_host")
    if host is None or host in _LOOPBACK or saved.get("listen_host") == host:
        return None
    if clean.get("access_password", cfg.access_password):
        return None
    return "집 안 다른 기기에서도 열려면 먼저 접속 비밀번호를 정하세요(아래 «접속 비밀번호», 같은 저장에서 함께 정해도 됩니다)"


def _lan_warnings(cfg, clean: dict, saved: dict) -> list[str]:
    """막지는 않지만 알릴 것: 집 안에 열린 채 접속 비밀번호를 지움."""
    host = clean.get("listen_host") or saved.get("listen_host") or getattr(cfg, "listen_host", LOCAL_HOST)
    if clean.get("access_password", None) == "" and cfg.access_password and host not in _LOOPBACK:
        return ["집 안 다른 기기에서도 열어 둔 채 접속 비밀번호를 지웠습니다 — 같은 네트워크의 누구나 열 수 있습니다. "
                "«여는 범위»를 «이 맥에서만»으로 바꾸거나 비밀번호를 다시 정하세요"]
    return []


def write(cfg, values: Any, hooks: dict[str, Callable[[Any], None]], ctx: dict | None = None) -> tuple[int, dict]:
    """설정 고치기. (HTTP 코드, 답)을 돌려준다. 하나라도 틀리면 아무것도 저장하지 않는다.
    ctx: {local, current(지금 접속 비밀번호), who(보낸 주소)} — 접속 비밀번호를 바꿀 때만 본다.
    답의 session: "issue"(이 요청을 보낸 기기에 새 로그인 쿠키를 준다) | "clear"(쿠키를 지운다) — main 이 꺼내 쓴다."""
    ctx = ctx or {}
    if not isinstance(values, dict) or not values:
        return 400, _fail({"_": "바꿀 값이 없습니다"})
    errors: dict[str, str] = {}
    clean: dict[str, Any] = {}
    for k, v in values.items():
        f = BY_KEY.get(k) if isinstance(k, str) else None
        if k in NOT_EDITABLE or (f is not None and f.type == "readonly"):
            errors[k] = "이 설정은 여기서 바꿀 수 없습니다"
        elif f is None:
            errors[str(k)[:60]] = "모르는 설정입니다"
        else:
            try:
                clean[k] = _CHECKS[f.check](v, f)
            except Bad as e:
                errors[k] = str(e)
    if errors:
        return 400, _fail(errors)

    saved = config.saved()
    if (why := _lan_check(cfg, clean, saved)) is not None:
        return 400, _fail({"listen_host": why})
    warnings = _lan_warnings(cfg, clean, saved)
    plain = {k: v for k, v in clean.items() if BY_KEY[k].type != "secret" and saved.get(k) != v}
    secret: dict[str, str] = {}
    for k, v in clean.items():
        if BY_KEY[k].type != "secret" or v == getattr(cfg, k, ""):
            continue                       # 빈 값을 없는 값에 넣으면 그대로다
        secret[k] = v
    session = None
    if "access_password" in secret:
        if (refused := _password_change(cfg, secret["access_password"], ctx)) is not None:
            return refused
        # 비밀번호 대신 해시를 둔다. 서명 열쇠도 새로 만든다 — 옛 비밀번호로 로그인한 기기는 모두 다시 넣어야 한다.
        # 열쇠를 해시보다 먼저 둔다: 해시만 두고 열쇠를 못 두면 아무도 로그인하지 못한다.
        pw = secret.pop("access_password")
        if pw:
            secret["session_secret"] = access.new_secret()
            secret["access_password"] = access.hash_password(pw)
            session = "issue"
        else:
            secret["access_password"] = ""
            secret["session_secret"] = ""
            session = "clear"
    modes = {k: apply_of(BY_KEY[k]) if k in BY_KEY else "now" for k in (*plain, *secret)}     # 저장하기 전에 정한다

    # 비밀값 먼저(실패하기 쉬운 쪽). 실패하면 config.json 은 건드리지 않는다.
    for k, v in secret.items():
        try:
            config.set_secret(cfg, k, v)
        except SecretError as e:
            log.error("비밀값 저장 실패(%s): %s", k, e)
            shown = "access_password" if k == "session_secret" else k
            return 500, _fail({shown: f"{config.secret_label()}에 저장하지 못했습니다: {e}"}, "저장하지 못했습니다")
    if plain:
        try:
            config.save(plain)
        except OSError as e:
            log.error("config.json 쓰기 실패: %s", e)
            return 500, _fail({"_": f"config.json 에 쓰지 못했습니다({type(e).__name__})"}, "저장하지 못했습니다")

    # 바로 적용할 값을 먼저 모두 넣고 나서 훅을 부른다. 훅(음원 폴더 훑기 등)이 같은 저장에서 함께 바꾼 값
    # (폴더 구조 등)을 보게 한다(설정 3단계).
    now_keys = [k for k in plain if modes[k] == "now"]
    for k in now_keys:
        setattr(cfg, k, plain[k])
    for k in now_keys:
        try:
            if k in hooks:
                hooks[k](plain[k])
            config.mark_running(k, plain[k])
        except Exception:
            log.exception("설정 «%s» 를 바로 적용하지 못했습니다(다시 켜면 적용됩니다)", k)
    run = config.running()
    restart_needed = [k for k in plain if config.saved().get(k) != run.get(k)]
    changed = [*plain, *(k for k in secret if k != "session_secret")]
    log.info("설정 바꿈: %s%s", ", ".join(changed) or "없음",
             f" · 다시 켜야 적용: {', '.join(restart_needed)}" if restart_needed else "")   # 이름만, 값은 남기지 않는다
    out = {"ok": True, "changed": changed, "restart_needed": restart_needed, "errors": {}}
    if warnings:
        out["warnings"] = warnings
    if session:
        out["session"] = session
    return 200, out


# ---------------------------------------------------------------- 막기·다시 켜기

def same_origin_json(headers) -> str | None:
    """설정을 바꾸는 요청이 이 서버의 화면에서 왔는지 본다. 아니면 까닭을 돌려준다.
    서버에 로그인이 없고 집 안 네트워크에 열려 있어서, 다른 웹 페이지가 브라우저를 빌려 보내는 요청을 막는다.
    - JSON 만 받는다(남의 페이지가 보내는 «간단한» 양식 요청은 JSON 일 수 없다)
    - Origin 이 있으면 그 host:port 가 이 요청의 Host 와 같아야 한다"""
    ctype = (headers.get("content-type") or "").split(";", 1)[0].strip().lower()
    if ctype != "application/json":
        return "JSON 요청만 받습니다"
    return _foreign_origin(headers)


def _foreign_origin(headers) -> str | None:
    """Origin 이 있으면 그 host:port 가 이 요청의 Host 와 같아야 한다."""
    origin = headers.get("origin")
    if origin is not None:
        host = (headers.get("host") or "").strip().lower()
        try:
            netloc = urllib.parse.urlsplit(origin.strip()).netloc.lower()
        except ValueError:
            netloc = ""
        if not host or netloc != host:
            return "다른 곳에서 온 요청이라 받지 않습니다"
    return None


def same_origin_read(headers) -> str | None:
    """읽기만 하는 GET 이지만 남의 페이지에 보이면 안 되는 것(폴더 목록·서버 기록)을 막는다(설정 2단계).
    몸통이 없어 JSON 검사는 못 한다. Origin 이 있으면 Host 와 같아야 하고, 브라우저가 Sec-Fetch-Site 를
    보내면 «같은 곳»(same-origin)이나 주소창에서 직접 연 것(none)이어야 한다."""
    site = (headers.get("sec-fetch-site") or "").strip().lower()
    if site and site not in ("same-origin", "none"):
        return "다른 곳에서 온 요청이라 받지 않습니다"
    return _foreign_origin(headers)


def run_managed() -> bool:
    """tools/run.sh 가 띄운 서버인가. run.sh 는 서버가 종료 코드 3 으로 끝나면 다시 켠다(«다시 켜기»).
    run.sh 는 M1975_SUPERVISED=run 과 자기 프로세스 번호(M1975_SUPERVISOR_PID)를 넘긴다. 부모가 정말 그 스크립트일 때만 믿는다 —
    터미널에서 환경변수만 따라 붙여 켠 서버가 «다시 켜기»로 꺼진 채 남지 않게."""
    if config.env("SUPERVISED") != "run":
        return False
    pid = config.env("SUPERVISOR_PID")
    return pid.isdigit() and int(pid) == os.getppid()


def supervisor() -> str:
    """끝내면 이 서버를 다시 켜 주는 것: "run"(tools/run.sh) · ""(없음 — 터미널에서 python 으로 바로 켠 것 등)."""
    return "run" if run_managed() else ""


def supervised() -> bool:
    """«서버 다시 켜기»를 해도 되는가(끄면 누가 다시 켠다)."""
    return bool(supervisor())
