# 75 streams of music

맥 한 대에서 내 음원 파일을 USB DAC 로 **비트 퍼펙트**로 틀어 주는 음악 앱이다.
화면은 브라우저로 연다(http://127.0.0.1:1975). 같은 맥의 Apple Music 앱도 75 화면에서 고르고 틀 수 있다.

- 소리는 이 저장소의 재생 엔진 `deskengine`(engine/, Swift)이 낸다. 파일을 그대로 읽어 장치를 혼자 쓰고(독점),
  곡마다 장치 레이트와 비트를 맞춘다. 원본과 다르게 보낼 때는 화면에 «비트 퍼펙트 아님»과 그 까닭을 적는다.
- 서버는 파이썬(FastAPI, app/), 화면은 프레임워크 없는 HTML·JS(web/)다.
- 곡 이야기: MusicBrainz·가사(LRCLIB)·위키백과·Discogs 자료와, 고르면 AI 해설.
- 소리 처리(EQ·크로스피드·헤드룸)는 기본으로 꺼져 있다. 켜면 그동안은 비트 퍼펙트가 아니다.
- 아이폰·아이패드 리모컨: 같은 집 와이파이의 사파리로 75 화면을 열어 조종한다. 앱은 따로 깔지 않는다
  (아래 «아이폰·아이패드를 리모컨으로»).

---

## 필요한 것

| 무엇 | 꼭? | 비고 |
| :-- | :-- | :-- |
| 맥 | 꼭 | macOS 15 이상(재생 엔진이 요구한다). Apple 실리콘 맥에서 만들고 썼다 |
| Xcode 명령줄 도구 | 꼭 | 재생 엔진 빌드(`swift`). 없으면 `xcode-select --install` |
| Python 3.10 이상 | 꼭 | 3.14 에서 시험했다. `python3 --version` 이 낮으면 python.org 나 Homebrew(`brew install python`)로 설치한다 |
| USB DAC(또는 USB 오디오 장치) | 꼭 | 맥 내장 출력으로도 소리는 나지만, 이 앱은 외부 DAC 를 위해 만들었다 |
| 음원 폴더 | 꼭 | FLAC·ALAC·WAV·AIFF(정수 PCM)를 튼다. DSD·APE·손실 압축은 목록에 보이지만 틀지 않는다 |
| ffmpeg | 선택 | 곡 화면 배경의 스펙트럼에만 쓴다. `brew install ffmpeg` |
| Apple Music 앱 | 선택 | 같은 맥의 Music 앱을 75 화면에서 조종한다 |
| Discogs 토큰 | 선택 | 곡 이야기의 Discogs 자료. discogs.com 의 개발자 설정에서 만든다 |
| AI 계정(API 키 또는 CLI 로그인) | 선택 | AI 해설. 아래 «AI 해설 연결» |

처음 한 번은 파이썬 패키지(requirements.txt)를 받느라 인터넷이 필요하다.

---

## 설치와 실행

```bash
git clone <이 저장소 주소> 75music
cd 75music
tools/run.sh
```

그다음 브라우저에서 **http://127.0.0.1:1975** 를 연다. 처음 열면 안내(음원 폴더 → 출력 장치 → 이름 → 마치기)가 뜬다.
마치면 설정 › 점검으로 이어진다.

`tools/run.sh` 하나가 다 한다.
1. 재생 엔진이 빌드돼 있지 않거나 소스가 더 새로우면 `swift build -c release`(처음에는 몇 분 걸린다).
2. `.venv` 가 없으면 만들고 requirements.txt 를 설치한다.
3. 서버를 켠다. 다시 켜야 하는 설정을 저장하면 설정 화면 위에 «서버 다시 켜기»가 뜬다. 누르면 서버만 다시 켜지고,
   재생 엔진은 그대로 돌아 소리가 끊기지 않는다.

끄려면 터미널에서 Ctrl-C. 서버가 재생 엔진을 멈추고 장치를 처음 상태로 돌려놓은 뒤 끝난다.

---

## 처음 쓰는 분이 확인할 것

**설정 › 점검** 탭이 아래를 한 번에 본다. 탭을 열 때만 읽고, 아무것도 바꾸지 않는다.
✓ 는 됨, ✗ 는 고칠 것(고치는 법이 함께 나온다), – 는 쓰지 않음이거나 직접 확인할 것이다.

1. macOS 판 — 15 이상인가
2. 재생 엔진 — 빌드됐고 돌고 있는가
3. 출력 장치 — 설정 › 오디오에서 골랐고 지금 연결돼 있는가
4. 음원 폴더 — 정했고, 있고, 읽을 수 있는가. 음원 파일이 몇 개 보이는가
5. 보관함 읽기 — 곡이 들어왔는가(아니면 설정 › 저장장치의 «읽기 시작»)
6. ffmpeg — 있는가(없으면 스펙트럼만 빠진다)
7. Apple Music 앱 — 쓰는가(처음 쓸 때 macOS 가 «음악 앱 제어 허용»을 묻는다)
8. 곡 이야기 서비스 — MusicBrainz 연락처, Discogs 토큰, AI 연결
9. 여는 범위 — 이 맥에서만 여는가. 집 안에 열었다면 접속 비밀번호가 있는가
10. 자동 백업 — 켜 두기를 권한다(설정·들은 기록·곡 이야기를 백업한다. 음원 파일은 백업하지 않는다)
11. 레이트를 바꾸는 다른 앱 — LosslessSwitcher 같은 앱이 함께 돌면 서로 부딪힌다
12. Music 앱 재생 설정 — 직접 확인한다. Music › 설정 › 재생에서 음량 자동 조절·크로스페이드는 끄고, Dolby Atmos 는 «끔», 음질은 «무손실»

음원 폴더는 설정 › 저장장치 «음원 폴더»에서 «폴더 고르기»로 정한다. 정하면 그 자리에서 폴더를 확인해 결과를 보여 준다.
외장 디스크가 읽히지 않으면 macOS «시스템 설정 › 개인정보 보호 및 보안 › 파일 및 폴더»에서 서버를 켠 터미널에 허락한다.
폴더 구조는 «장르/아티스트/앨범»과 «아티스트/앨범» 가운데 고른다(설정에 설명이 있다).

---

## AI 해설 연결

AI 해설은 선택이다. 설정 › 서비스 «AI 연결»에서 하나를 고른다. 고르지 않으면 어느 AI 회사에도 아무것도 보내지 않는다.
고른 뒤 저장하고 «연결 시험»을 누르면 짧은 요청을 하나 보내 되는지 알려 준다. 누를 때만 보낸다.

| 연결 | 쓰는 것 | 비고 |
| :-- | :-- | :-- |
| Claude — Anthropic API 키 | Anthropic API 키(비우면 환경변수 `ANTHROPIC_API_KEY` 나 `ant auth login`) | `.venv/bin/pip install anthropic` 이 필요하다. 모델은 비우면 기본 모델 |
| Claude — 이 맥의 Claude Code | 이 맥에 설치하고 로그인한 `claude` | 구독 로그인이 없으면 Anthropic API 로 쓴다. Anthropic 약관상 다른 앱이 구독을 대신 쓰는 것이 허용되는지 분명하지 않다 — 본인 판단 |
| ChatGPT — OpenAI API 키 | OpenAI API 키(비우면 `OPENAI_API_KEY`) + 모델 이름 | 모델 이름은 꼭 넣는다 |
| ChatGPT — 이 맥의 Codex CLI | 이 맥에 설치하고 `codex login` 한 Codex CLI | 모델은 비우면 Codex 기본. OpenAI 는 자동화에는 API 키를 권한다. ChatGPT 로그인을 다른 앱이 쓰는 것에 대한 약관 문구는 찾지 못했다 — 본인 판단 |
| Gemini — Google AI Studio API 키 | Gemini API 키(비우면 `GEMINI_API_KEY`) + 모델 이름 | 모델 이름은 꼭 넣는다 |

- **Gemini 는 API 키로만 연결한다.** 구글 계정 로그인을 다른 프로그램이 대신 쓰는 방식은 약관상 계정이 정지될 위험이 있어 넣지 않았다.
- 모델 이름은 자주 바뀐다. 각 회사의 모델 목록에서 확인해 넣는다.
- **밖으로 나가는 것**: 해설할 곡의 제목·아티스트·앨범·연도·장르와 MusicBrainz 자료가 고른 회사로 간다.
  가사 해설은 가사까지, 외국어 위키백과 글을 한국어로 옮길 때는 그 글을 보낸다.
- **요금**은 쓰는 사람 각자의 계정(API 키 또는 구독)에 붙는다.
- API 키는 macOS 키체인에 둔다. 화면·기록(로그)·응답에 다시 나오지 않는다.

---

## 자료가 있는 곳과 밖으로 나가는 것

설정과 자료는 모두 `~/Library/Application Support/75 streams of music/` 에 있다.
config.json(설정), data/(보관함 DB·대기열·소리 처리 설정·곡 이야기 저장본), server.log·engine.log(기록), backups/(백업).
비밀값(Discogs 토큰, AI API 키, 접속 비밀번호의 해시)은 macOS 키체인의 «75 streams of music» 항목에 있다.

음원 파일은 읽기만 한다. 바꾸거나 옮기지 않는다.

밖으로 나가는 요청은 설정 › 서비스에서 켠 것뿐이다. 하나씩 끌 수 있다.

| 서비스 | 보내는 것 |
| :-- | :-- |
| MusicBrainz | 곡 제목·아티스트·앨범 이름. 연락처를 넣으면 요청 머리에 붙는다(MusicBrainz 가 권한다) |
| LRCLIB | 곡 제목·아티스트·앨범·길이(가사 찾기) |
| 위키백과·위키데이터 | 아티스트·앨범·곡의 이름이나 번호 |
| Discogs | 아티스트·앨범 이름과 토큰 |
| Apple 공개 검색(itunes.apple.com) | 아티스트·앨범 이름(원어 이름 찾기, 열쇠 없음) |
| AI 연결 | 위 «AI 해설 연결» |

Apple Music 앱 조종은 이 맥 안에서만 한다(AppleScript). 켜 두면 앨범 이어 듣기용 플레이리스트
«75 이어 듣기»를 Music 보관함에 하나 만들어 쓴다.

---

## 비트 퍼펙트 — 조건과 한계

**내 음원 파일(재생 엔진)**: 아래를 모두 갖추면 «비트 퍼펙트»라고 적는다.
1. 원본이 정수 PCM 무손실(FLAC·ALAC·WAV·AIFF)이다.
2. 장치가 곡 레이트를 그대로 받는다.
3. 장치 비트 깊이가 원본 이상이다.
4. 장치를 혼자 쓴다(독점 — 다른 소리가 섞이지 않는다).
5. 소리 처리가 모두 꺼져 있다.

장치가 곡 레이트를 받지 않으면, 받는 레이트 가운데 곡 레이트 이상인 가장 낮은 것으로 바꿔 보낸다(리샘플).
이때는 «비트 퍼펙트 아님»과 까닭을 적는다. 엔진이 알 수 없는 것도 있다. 장치 볼륨을 장치가 안에서 처리하는지,
드라이버가 샘플에 곱하는지는 장치마다 다르다. 자세한 조건은 engine/README.md 에 있다.

**Apple Music 앱**: Music 앱은 장치를 혼자 쓰지 못한다(공유 모드). 75 는 소리를 만지지 않는다.
곡에 맞춰 장치 레이트를 바꾸고, 조건(기본 출력·레이트·비트·Music 볼륨·이퀄라이저 등)을 검사만 한다.
조건이 다 맞아도 «비트 퍼펙트 조건 충족(공유 모드)»이라고만 쓴다.
Music 앱의 재생 설정(음량 자동 조절·크로스페이드·Dolby Atmos)은 macOS 가 다른 프로그램에 열어 주지 않아 읽지 못한다.
직접 확인해야 한다.

---

## 아이폰·아이패드를 리모컨으로

같은 집 와이파이에 있는 아이폰·아이패드(또는 다른 컴퓨터)의 브라우저가 75 의 리모컨이 된다. 앱은 따로 깔지 않는다.

- 소리는 아이폰이 아니라 75 가 도는 맥에 붙은 DAC 에서 난다. 아이폰은 고르고·틀고·멈추고·볼륨을 바꾸는 화면이다.
- 내 음원과 Apple Music 을 같은 화면에서 조종한다.
- 화면은 휴대폰 폭에 맞춰 바뀐다(홈·앨범·재생·곡 이야기).
- 여러 기기에서 함께 열어도 된다.

**켜는 법.** 새로 설치하면 **이 맥에서만** 열린다. 설정 › 보안에서
1. «접속 비밀번호»를 정하고,
2. «여는 범위»를 «집 안 다른 기기(아이폰 등)에서도 열기»로 바꿔 저장한 뒤,
3. 설정 화면 위의 «서버 다시 켜기»를 누른다.

**여는 주소.** 아이폰 사파리에서 `http://<맥 이름>.local:1975` 를 연다(`http://<맥의 IP 주소>:1975` 도 된다).
맥 이름은 터미널의 `scutil --get LocalHostName` 으로 본다. IP 주소는 공유기가 바꿀 수 있어서 이름 주소가 낫다.
처음 열 때 접속 비밀번호를 한 번 넣는다. 그 뒤로는 그 브라우저가 기억한다(최대 400일).

**한계.**
- 비밀번호 없이 집 안에 열 수는 없다. HTTPS 가 없으므로 인터넷에 그대로 내놓지 않는다(집 밖에서는 쓰지 않는다).
- 오래된 iOS 의 사파리에서는 시험하지 않았다.

---

## 로그인할 때 자동으로 켜기(선택)

앱이 대신 설치하지 않는다. 원하면 아래 예시를 `~/Library/LaunchAgents/local.75music.plist` 로 저장한다.
`<집 폴더>` 는 터미널에서 `echo $HOME` 으로 나오는 경로로 바꾼다. 저장소를 다른 곳에 두었으면 그 경로로 바꾼다.
이 예시는 저장소의 자동 시험이 확인하지 않는다.

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>local.75music</string>
  <key>ProgramArguments</key>
  <array>
    <string>/bin/sh</string>
    <string><집 폴더>/75music/tools/run.sh</string>
  </array>
  <key>EnvironmentVariables</key>
  <dict>
    <key>PATH</key><string>/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin</string>
  </dict>
  <key>RunAtLoad</key><true/>
  <key>StandardErrorPath</key><string>/tmp/75music-launchd.log</string>
</dict>
</plist>
```

```bash
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/local.75music.plist   # 등록하고 켜기
launchctl bootout gui/$(id -u)/local.75music                                 # 끄고 등록 풀기
```

처음 한 번은 터미널에서 `tools/run.sh` 로 켜서 엔진 빌드와 .venv 만들기를 끝내 두는 것이 좋다.

---

## 업데이트

```bash
cd 75music
git pull
```

그다음 서버를 끄고(Ctrl-C) `tools/run.sh` 로 다시 켠다. 엔진 소스가 바뀌었으면 이때 다시 빌드한다.
requirements.txt 가 바뀌었으면 다시 켜기 전에 `.venv/bin/pip install -r requirements.txt` 를 한다.
설정과 자료(위 «자료가 있는 곳»)는 그대로 남는다.

---

## 문제 해결

- **서버 기록**: `<설정 폴더>/server.log`(설정 폴더 = `~/Library/Application Support/75 streams of music`).
  화면에서는 설정 › 대하여에서 본다. 재생 엔진 기록은 같은 폴더의 engine.log 다. 비밀값처럼 보이는 글자는 가려서 보여 준다.
- **http://127.0.0.1:1975 가 열리지 않음**: 터미널에 오류가 있는지 본다. 다른 프로그램이 1975 포트를 쓰고 있으면
  `M1975_LISTEN_PORT=1976 tools/run.sh` 처럼 다른 포트로 켠다.
- **엔진 빌드 실패**: `xcode-select --install` 로 명령줄 도구를 설치한 뒤 다시 켠다.
- **출력 장치가 목록에 없음**: 장치를 연결하고 설정 › 오디오를 다시 연다.
- **음원 폴더를 읽지 못함**: 설정 › 점검의 고치는 법을 따른다(macOS 파일 접근 허락).
- **Apple Music 이 조종되지 않음**: «시스템 설정 › 개인정보 보호 및 보안 › 자동화»에서 서버를 켠 터미널의 «음악» 허락을 켠다.
- **AI 해설이 안 됨**: 설정 › 서비스의 «연결 시험»이 까닭을 알려 준다.

---

## 접속 비밀번호를 잊었을 때

비밀번호는 되돌릴 수 없는 값(해시)으로만 키체인에 있다. 네트워크로 되찾는 길은 없다.

1. 서버가 도는 맥에서 http://127.0.0.1:1975 를 연다. 설정 › 보안의 «이 컴퓨터에서는 묻지 않기»가 켜져 있으면
   비밀번호 없이 열린다. 거기서 새 비밀번호로 바꾼다.
2. 그것도 안 되면 서버가 도는 맥의 터미널에서 키체인의 비밀번호와 로그인 유지 값을 지운다.

   ```bash
   security delete-generic-password -s "75 streams of music" -a access_password
   security delete-generic-password -s "75 streams of music" -a session_secret
   ```

3. 서버를 다시 켠다(Ctrl-C 뒤 `tools/run.sh`). 비밀번호가 없어진다. 집 안에 열어 둔 설치라면 곧바로 설정 › 보안에서 새로 정한다.

---

라이선스: MIT — LICENSE 파일을 보세요
