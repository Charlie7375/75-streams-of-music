# deskengine — 75 streams of music 의 재생 엔진

음원 파일(FLAC·ALAC·WAV·AIFF)을 출력 장치로 **비트 퍼펙트**로 보내는 Swift 엔진과 그 증명 도구다.
앱 서버(app/engine.py)가 `serve` 로 띄우고 Unix 소켓의 한 줄 JSON 명령으로 부린다. 혼자서 명령줄로도 쓸 수 있다.

---

## 빌드와 시험

```bash
cd engine
swift build -c release                 # 실행 파일: .build/release/deskengine
DESKENGINE_READONLY=1 swift test       # 시험. ffmpeg 가 있어야 한다(시험 음원을 만든다)
```

- macOS 15 이상, Xcode 명령줄 도구(Swift 6)가 필요하다. 바깥 패키지는 쓰지 않는다(CoreAudio·AudioToolbox 만).
- `swift test` 는 ffmpeg 로 임시 폴더(`$TMPDIR/deskengine-test-signals-v3`)에 시험 음원을 만든다. 실제 장치는 열지 않는다.
- `DESKENGINE_READONLY=1` 이 있으면 실제 장치에 쓰는 CoreAudio 호출(레이트·형식·독점·믹싱·볼륨·IO 시작)이 모두 막힌다.
  시험이 실제 장치를 건드리지 않는다는 것을 확실히 하려고 붙인다.

---

## 명령

```bash
E=.build/release/deskengine

$E devices                 # 출력 장치와 입력 장치 목록(읽기만)
$E devices --json          # 출력 장치를 JSON 으로(형식 후보 전부, 볼륨, 독점, 믹싱, 지연)
$E devices --inputs --json # 입력 장치만 JSON 으로

$E make-signals <폴더>     # ffmpeg 로 시험 음원을 만든다(백색 잡음 — 헤드폰으로 듣지 말 것)
$E verify <파일>           # 오프라인 증명(아래)
$E verify <곡1> <곡2>      # 각 곡 + 이어 붙인 것(틈 없는 이음)
$E verify --profile 4 <파일>   # 장치 형식 하나만
$E verify --json ...       # 결과를 JSON 으로

$E serve --socket <경로>                    # 제어 서버(실제 장치)
$E serve --socket <경로> --state <경로>     # 상태 파일 자리(비정상 종료 뒤 장치 되돌리기)
$E serve --socket <경로> --release-after-pause 30   # 일시정지가 30초 이어지면 장치를 놓음(never 면 안 놓음)
$E serve --socket <경로> --no-integer-mode  # 정수 모드를 쓰지 않음(IOProc 는 float32)
$E serve --socket <경로> --fake             # 가짜 장치(소리 안 남)
$E serve --socket <경로> --fade-ms 10       # 사용자 조작(seek·jump·pause·stop) 페이드 길이, 0 이면 끔
$E serve --socket <경로> --dsp-crossfade-ms 20      # 소리 처리 설정을 바꿀 때 교차 페이드
$E serve --socket <경로> --volume-max-step 0.15     # volume 명령 한 번에 올릴 수 있는 폭
$E ctl --socket <경로> '<JSON 한 줄>' ...    # 서버에 명령 보내기
```

### `verify` — 비트 퍼펙트 증명

실제 장치를 열지 않고 **재생 때와 같은 코드**(디코더 → 디코드 스레드 → 고리 버퍼 → IOProc 렌더러)를 가짜 장치로 끝까지 돌린다.
가짜 장치가 모은 바이트를 장치 물리 형식으로 옮긴 것의 SHA-256 을 `ffmpeg -i 파일 -f s16le|s24le|s32le -` 의 SHA-256 과 견준다.
파일이 둘 이상이면 이어 붙인 것과 견준다. 같은 레이트가 이어지면 그 사이 무음(틈)이 0 프레임이어야 «일치»다.
float32 경로에서 «float32 → 정수» 변환은 실제로는 macOS HAL·드라이버가 하므로 통상의 규약으로 흉내 낸다(실기 미검증).
정수 모드 프로필은 이 가정이 필요 없다.

---

## 구조

```
Sources/EngineCore/
  Decoder.swift            ExtAudioFile 로 FLAC·ALAC·WAV·AIFF → 왼쪽 정렬 Int32. 리샘플(장치가 레이트를 안 받을 때만)
  Producer.swift           디코드 스레드. 같은 레이트·채널의 다음 곡은 같은 버퍼에 이어 넣는다(틈 없음)
  SampleRing.swift         생산자 1·소비자 1 고리 버퍼(잠금 없음)
  Renderer.swift           IOProc 안의 렌더러(할당·잠금 대기 없음). 고리 버퍼 → (소리 처리) → (페이드) → 장치 형식
  DSP.swift                바이쿼드 EQ·크로스피드·헤드룸·출력 단(TPDF 디더·클립 계수), 잠금 없는 처리기 교체
  DSPSettings.swift        소리 처리 설정(JSON), 범위 검사, 주파수 응답·자동 헤드룸 제안
  LiveInput.swift          입력 장치 길(루프백 등 → 출력, 드리프트 보정)
  FakeInputDevice.swift    가짜 입력 장치
  CrashRecovery.swift      상태 파일(장치를 바꾸기 전 원래 값), 켤 때 되돌리기
  Formats.swift            PCM 형식, 장치 버퍼 형식, 샘플 변환, 드라이버 흉내
  OutputPlanner.swift      레이트·물리 형식 고르기, 비트 퍼펙트 판정(까닭 목록)
  OutputDevice.swift       장치 추상화, 설정 요청·확인 절차
  DeviceVolume.swift       장치 볼륨·음소거 읽기
  CoreAudioOutputDevice.swift · CoreAudioHAL.swift · DeviceInventory.swift   실제 장치(HAL)
  FakeOutputDevice.swift   가짜 장치(시험·verify·serve --fake)
  Player.swift             재생 제어(직렬 큐 하나): 장치 쥐기·맞추기·되돌리기, 곡 끝·레이트 전환, status
  ControlServer.swift      Unix 소켓 한 줄 JSON 제어
  Verify.swift · TestSignals.swift · Util.swift
Sources/DeskEngineCLI/main.swift   명령줄(deskengine)
Tests/EngineCoreTests/             단위·통합 시험
```

라이브러리 이름은 `EngineCore`, 실행 파일 폴더는 `DeskEngineCLI` 다. macOS 파일 시스템이 대소문자를 가리지 않아
`DeskEngine` 과 `deskengine` 이 같은 폴더가 되기 때문이다.

---

## 제어 프로토콜 (`serve`)

Unix 소켓(권한 0600)에 JSON 한 줄을 보내면 JSON 한 줄이 돌아온다. 네트워크 포트는 없다.

| 명령 | 예·뜻 |
| :-- | :-- |
| `devices` | 출력 장치 목록 |
| `open` | `{"cmd":"open","device":"<uid·번호·이름>"}` |
| `load` | `{"cmd":"load","paths":["/a.flac","/b.flac"]}` — 하나라도 못 틀면 전부 거절. 선택: `keep_device`(장치를 놓지 않고 넘어가기), `play`, `start_sec`, `gains_db` |
| `enqueue` | `{"cmd":"enqueue","path":"/c.flac"}` — 선택: `gain_db` |
| `replace_next` | `{"cmd":"replace_next","paths":[…],"after_index":2}` — 지금 곡 뒤를 통째로 바꾼다. 거절 `next_started`·`index_mismatch`. 선택: `gains_db` |
| `jump` | `{"cmd":"jump","index":3}` — 대기열의 그 곡으로(같은 레이트면 장치를 놓지 않는다) |
| `play` · `pause` · `stop` · `next` | `{"cmd":"play"}` … |
| `seek` | `{"cmd":"seek","sec":12.5}` |
| `status` | 지금 상태: 곡·위치·장치 형식·`bit_perfect` 와 까닭·소리 처리·장치 볼륨 |
| `dsp_get` · `dsp_set` · `dsp_response` · `dsp_clear_clips` | 소리 처리(아래) |
| `set_release_after_pause` | `{"cmd":"set_release_after_pause","sec":30}` 또는 `"sec":"never"` |
| `input_devices` · `live_start` · `live_stop` | 입력 장치 길 |
| `volume` · `mute` | `{"cmd":"volume","value":0.25}` · `{"cmd":"mute","on":true}` — 장치 볼륨(샘플은 그대로). 값 없이 보내면 읽기만 |
| `quit` | 멈추고 장치를 되돌린 뒤 서버 종료 |

응답은 `{"ok":true,…}` 또는 `{"ok":false,"error":"…"}`. 상황 때문에 거절하면 `"code"` 도 싣는다.
**값이 없으면 키를 뺀다. 엔진은 `null` 을 보내지 않는다.**

- `load` 의 기본은 «멈추고 장치를 처음대로 돌린 뒤 대기열을 바꾸고 stopped» 다. `keep_device:true` 면 독점을 풀지 않고 넘어간다.
- **곡마다의 이득**(0.5.0): `load`·`replace_next` 의 `"gains_db":[-6.2,0]`(`paths` 와 같은 개수·차례), `enqueue` 의 `"gain_db":-6.2`.
  빼면 0dB. −60…0 만 받는다(올리지 않는다). 이득은 그 곡의 첫 프레임부터 마지막 프레임까지 정확히 걸리고, 틈 없이 이어지는 곡 사이에서도 그렇다.
  0 이 아닌 곡은 Double 로 바꿔 곱하고 TPDF 디더를 넣어 장치 비트로 내보낸다(소리 처리가 켜져 있으면 그 앞에 곱하고, 디더는 소리 처리의 설정을 따른다).
  0dB 곡은 소리 처리도 꺼져 있으면 샘플을 건드리지 않는다. `status` 의 `track.gain_db` 로 알린다(0 이면 키 없음).
- `load`·`enqueue`·`replace_next` 는 모르는 키를 거절한다(0.5.0 부터. 그 전에는 말없이 버렸다).
- `--release-after-pause` 시간만큼 일시정지가 이어지면 장치를 놓는다(위치는 기억). play 가 오면 다시 잡아 그 자리부터 잇는다.
- 상태 파일(`--state`)에 장치를 바꾸기 전 값을 적어 두었다가, 비정상 종료 뒤 다시 켤 때 장치를 되돌린다.
- `volume` 은 CoreAudio 의 장치 볼륨이다. 엔진은 샘플에 곱하는 소프트 볼륨을 두지 않고, 스스로 볼륨을 바꾸지도 않는다.
  한 번에 `--volume-max-step` 보다 크게 올리면 거절한다(`volume_step_too_large`).

---

## 소리 처리

**기본은 모두 꺼짐.** 꺼져 있으면 렌더러에 처리기가 없어 샘플이 부동소수로도 바뀌지 않는다.
하나라도 켜면 `bit_perfect: false` 와 «소리 처리 켜짐: …» 까닭이 붙는다.

| 명령 | 뜻 |
| :-- | :-- |
| `{"cmd":"dsp_get"}` | 지금 설정과 상태(켜진 블록, 클립 수, 자동 헤드룸 제안) |
| `{"cmd":"dsp_set","dsp":{…}}` | 체인 전체를 바꾼다(빠진 항목 = 꺼짐). 재생 중이면 교차 페이드로 바꾼다. 모르는 키·범위 밖 값은 거절 |
| `{"cmd":"dsp_clear_clips"}` | 클립 계수만 0 으로 |
| `{"cmd":"dsp_response","points":200}` | 주파수 응답(그래프용). `dsp` 를 주면 그 설정으로 미리 보기, `"per_band":true` 면 대역별 응답도 |

설정 JSON:

```json
{
  "eq": {"enabled": true, "bands": [
    {"type": "peak", "freq_hz": 1000, "gain_db": 3, "q": 1.41, "enabled": true},
    {"type": "low_shelf", "freq_hz": 100, "gain_db": -2, "q": 0.707}
  ]},
  "crossfeed": {"enabled": false, "preset": "default"},
  "headroom":  {"enabled": true, "db": -3},
  "dither": true
}
```

- `type`: `peak` · `low_shelf` · `high_shelf` · `high_pass` · `low_pass` · `notch`. `gain_db` −30…30, `q` 0 초과 100 이하.
- `crossfeed.preset`: `default`(700Hz·4.5dB) · `chu_moy`(700Hz·6.0dB) · `jan_meier`(650Hz·9.5dB) · `custom`(`cutoff_hz` 300…2000, `feed_db` 1…15).
- `headroom.db`: −60…0(감쇠만). 차례는 EQ → 크로스피드 → 헤드룸 → 출력 단(디더).

---

## 비트 퍼펙트

모두 갖추면 `bit_perfect: true`:
1. 원본이 정수 PCM 무손실(FLAC·ALAC·WAV·AIFF).
2. 장치가 곡 레이트를 그대로 받는다(리샘플 없음).
3. 장치 물리 형식의 비트 ≥ 원본 비트.
4. IOProc 쓰기 형식이 원본을 정확히 담는다(정수 모드면 그 비트까지, float32 면 24비트까지).
5. 장치를 독점했다.
6. 소리 처리가 모두 꺼져 있고, 지금 곡의 이득이 0dB 다.
7. 파일 재생이다(입력 장치 길은 늘 false).

깨지는 경우와 엔진의 처리:

| 조건 | 처리 |
| :-- | :-- |
| 장치가 곡 레이트를 받지 않음 | 곡 레이트 이상인 지원 레이트 가운데 가장 낮은 것(없으면 가장 높은 것)으로 리샘플(AudioConverter 최고 품질). `false` + 까닭 |
| 원본 비트 > 장치 비트 | 아래 비트를 버림(디더 없음). `false` + 까닭 |
| 소리 처리를 켬 | `false` + «소리 처리 켜짐: …» |
| 곡에 이득을 줌(`gains_db`) | 그 곡 동안 `false` + «음량 맞추기 −6.2dB» |
| 독점을 못 얻음 | `false` + 까닭 |
| 다른 프로세스가 이미 독점 | 재생 거절(장치를 건드리지 않음) |

엔진이 알 수 없는 것: 장치 **안**에서 일어나는 일. 장치 볼륨을 장치가 처리하는지 드라이버가 샘플에 곱하는지는 장치마다 다르다.
사용자 조작 페이드(seek·jump·pause·stop 앞뒤 10ms)는 `bit_perfect` 판정을 바꾸지 않는다. 재생 경로가 아니라 사용자가 만든 이음이기 때문이다.

---

## 시험

모든 자동 시험은 가짜 장치와 `DESKENGINE_READONLY=1` 로 돈다. 실제 장치에서의 재생은 사람이 직접 확인한다.
