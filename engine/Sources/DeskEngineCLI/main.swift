import Foundation
import EngineCore

// deskengine — 75 streams of music 재생 엔진 시험판

let usage = """
deskengine — 75 streams of music 재생 엔진 시험판

  deskengine devices [--json] [--inputs]
      출력 장치 목록(읽기만): 레이트, 물리 형식, 볼륨, hog 소유자, 믹싱 여부.
      글 출력에는 입력 장치(입력 장치 길 후보, 루프백 어림 포함)도 붙는다. --inputs --json 은 입력 장치만 JSON 으로.

  deskengine verify [--json] [--profile <번호>] <파일> [<파일> ...]
      실제 장치를 열지 않고 재생 경로를 오프라인으로 돌려 ffmpeg PCM 과 해시 비교.
      파일이 둘 이상이면 각각 + 차례로 이어 붙인 것(틈 없는 이음)도 비교.

  deskengine serve --socket <경로> [--state <경로>] [--release-after-pause <초|never>]
                   [--fade-ms <ms>] [--fade-on-user-actions on|off] [--dsp-crossfade-ms <ms>]
                   [--live-latency-ms <ms>] [--volume-max-step <0.01…1>]
                   [--fake [--fake-device-state <경로>] [--fake-input-ppm <ppm>] [--fake-input-rate <Hz>]]
                   [--no-integer-mode]
      Unix 소켓 제어 서버. --fake 면 실제 장치 대신 가짜 장치(소리 안 남), 입력 장치도 가짜 루프백(uid fake-loopback).
      --fade-ms: 사용자 조작(seek·jump·next·pause·play·stop·장치를 쥔 load) 앞뒤 페이드 길이(기본 10, 0 이면 끔).
      --fade-on-user-actions: 비트 그대로 재생에서도 그 페이드를 넣나(기본 on). 소리 처리·입력 장치 길이면 늘 넣는다.
      --dsp-crossfade-ms: dsp_set 때 옛 처리기·새 처리기 교차 페이드 길이(기본 20, 0 이면 바로 바꿈).
      --live-latency-ms: 입력 장치 길의 목표 지연(기본 100).
      --volume-max-step: volume 명령 한 번으로 장치 볼륨(0~1)을 올릴 수 있는 폭(기본 0.15, 귀 보호). 내리는 것은 제한 없음.
      --state: 재생 중 장치를 바꾸기 전에 원래 값을 적어 두는 상태 파일(기본: 소켓 옆 <이름>.state.json).
               켤 때 이 파일이 남아 있으면(지난번 비정상 종료) 그 장치를 원래 값으로 되돌리고 status 의 recovery 에 적는다.
      --release-after-pause: 일시정지가 이만큼 이어지면 hog 를 놓고 장치를 되돌린다(위치는 기억, 기본 30, never 면 안 놓음).
      --fake-device-state: 가짜 장치 상태를 파일에 남긴다(kill -9 뒤 되돌리기 시험용).
      --no-integer-mode 면 믹싱불가(정수) 형식을 고르지 않는다(IOProc 는 float32).

  deskengine ctl --socket <경로> '<JSON 한 줄>' ['<JSON 한 줄>' ...]
      serve 에 명령을 보내고 응답을 출력.

  deskengine make-signals <폴더>
      ffmpeg 로 시험 음원(잡음 FLAC·ALAC·WAV·AIFF 등)을 만든다.

"""

func run(_ argv: [String]) -> Int32 {
    func fail(_ msg: String) -> Never {
        FileHandle.standardError.write(Data((msg + "\n").utf8))
        exit(2)
    }

    var args = Array(argv.dropFirst())
    guard let command = args.first else {
        print(usage)
        return 0
    }
    args.removeFirst()

    func flag(_ name: String) -> Bool {
        if let i = args.firstIndex(of: name) {
            args.remove(at: i)
            return true
        }
        return false
    }

    func option(_ name: String) -> String? {
        guard let i = args.firstIndex(of: name) else { return nil }
        guard i + 1 < args.count else { fail("\(name) 다음에 값이 필요합니다") }
        let v = args[i + 1]
        args.removeSubrange(i...(i + 1))
        return v
    }

    func short(_ hex: String) -> String { String(hex.prefix(16)) }

    switch command {
    case "devices":
        let json = flag("--json")
        let inputsOnly = flag("--inputs")
        if inputsOnly && json {
            print(JSONOut.string(DeviceInventory.inputDevices(), pretty: true))
            return 0
        }
        let devs = DeviceInventory.outputDevices()
        if json {
            print(JSONOut.string(devs, pretty: true))
        } else {
            for d in devs {
                let def = d.isDefaultOutput ? " [기본 출력]" : ""
                print("\(d.id)  \(d.name)\(def)")
                print("    uid: \(d.uid)   전송: \(d.transport ?? "?")   지금 레이트: \(d.nominalSampleRate.map(rateLabel) ?? "?")")
                print("    받는 레이트: \(d.availableSampleRates.map(rateLabel).joined(separator: ", "))")
                for s in d.streams {
                    print("    스트림 \(s.id) (\(s.channels)ch): 물리 \(s.physicalFormat?.label ?? "?") / 가상 \(s.virtualFormat?.label ?? "?")")
                    let bits = Set(s.availablePhysicalFormats.map { $0.format.label.replacingOccurrences(of: #" [0-9.]+k \d+ch"#, with: "", options: .regularExpression) })
                    print("      물리 형식 후보: \(bits.sorted().joined(separator: " | "))")
                }
                let hog = d.hog.map { $0.pid == -1 ? "없음" : "pid \($0.pid) \($0.processName ?? "")" } ?? "속성 없음"
                let mix = d.mixing.present ? "\(d.mixing.value.map { $0 ? "켜짐" : "꺼짐" } ?? "?")(설정 \(d.mixing.settable ? "가능" : "불가"))" : "속성 없음"
                print("    hog: \(hog)   믹싱: \(mix)   다른 곳에서 사용 중: \(d.runningSomewhere.map { $0 ? "예" : "아니오" } ?? "?")")
                print("    볼륨: \(d.volumeNote)")
                if let v = d.deviceVolume, v.present {
                    let which = v.control == "main" ? "주 볼륨" : "채널 \((v.channels ?? []).map { String(format: "%.3f", $0) }.joined(separator: " / "))"
                    let db = v.db.map { String(format: " %.1f dB", $0) } ?? ""
                    let rng = v.dbRange.map { " (범위 \($0.map { String(format: "%.1f", $0) }.joined(separator: " … ")) dB)" } ?? ""
                    let mute = v.mute.map { $0 ? "걸림" : "아님" } ?? "속성 없음"
                    print("      \(which) \(String(format: "%.4f", v.scalar ?? 0))\(db)\(rng), 바꾸기 \(v.settable ? "가능" : "불가"), 음소거 \(mute)")
                }
            }
            let ins = DeviceInventory.inputDevices()
            print("")
            print("입력 장치(입력 장치 길 후보, 읽기만): \(ins.count)개")
            for d in ins {
                let def = d.isDefaultInput ? " [기본 입력]" : ""
                let loop = d.likelyLoopback ? " [루프백으로 보임: \(d.loopbackReason ?? "")]" : ""
                print("\(d.id)  \(d.name)\(def)\(loop)")
                print("    uid: \(d.uid)   전송: \(d.transport ?? "?")   지금 레이트: \(d.nominalSampleRate.map(rateLabel) ?? "?")   입력 \(d.inputChannels)ch   출력도 있음: \(d.hasOutput ? "예" : "아니오")")
                print("    입력 가상 형식: \(d.inputVirtualFormat?.label ?? "?")   받는 레이트: \(d.availableSampleRates.map(rateLabel).joined(separator: ", "))")
            }
            if !ins.contains(where: { $0.likelyLoopback }) { print("루프백 장치로 보이는 입력 장치 없음") }
        }

    case "verify":
        let json = flag("--json")
        let pick = option("--profile").flatMap(Int.init)
        let files = args
        guard !files.isEmpty else { fail("verify 할 파일을 주세요") }
        let v = Verifier()
        var results: [VerifyResult] = []
        var anyFail = false
        var sources: [SourceFormat] = []
        var rejected: [String] = []
        for f in files {
            do { sources.append(try TrackDecoder.probe(URL(fileURLWithPath: f))) } catch { rejected.append("\(error)") }
        }
        if !rejected.isEmpty { fail(rejected.joined(separator: "\n")) }
        if !json {
            for s in sources { print("원본: \(URL(fileURLWithPath: s.path).lastPathComponent) — \(s.label), \(s.lengthFrames) 프레임") }
        }
        var groups: [[String]] = files.map { [$0] }
        if files.count > 1 { groups.append(files) }
        let profiles = pick.map { [VerifyProfile.standard[$0]] } ?? VerifyProfile.standard
        for g in groups {
            let srcs = g.map { f in sources[files.firstIndex(of: f)!] }
            for p in profiles where Verifier.applicable(p, sources: srcs) {
                do {
                    let r = try v.run(files: g, profile: p)
                    results.append(r)
                    if !r.match { anyFail = true }
                    if !json {
                        let mark = r.match ? "일치" : "불일치"
                        print("[\(mark)] \(r.label) | \(r.profile) | ffmpeg -f \(r.ffmpegFormat)")
                        print("        ours \(short(r.oursSha256))…  ffmpeg \(short(r.ffmpegSha256))…  \(r.oursBytes)/\(r.ffmpegBytes) 바이트  언더런 \(r.underruns)  틈 \(r.gapFrames)  IO 조각 \(r.segments)  bit_perfect=\(r.bitPerfectReported.map(String.init) ?? "?")")
                        if !r.reasons.isEmpty { print("        까닭: \(r.reasons.joined(separator: " / "))") }
                        if let n = r.note { print("        메모: \(n)") }
                        if let m = r.firstMismatchByte { print("        첫 어긋남: \(m) 바이트") }
                    }
                } catch {
                    anyFail = true
                    if !json { print("[오류] \(g.map { URL(fileURLWithPath: $0).lastPathComponent }.joined(separator: " + ")) | \(p.name): \(error)") }
                }
            }
        }
        if json { print(JSONOut.string(results, pretty: true)) } else {
            if results.isEmpty {
                print("결과: 견준 것이 없음 — 원본 비트 깊이를 값 그대로 실을 수 있는 장치 형식 프로필이 없음(--profile 확인)")
            } else {
                print(anyFail ? "결과: 불일치 또는 오류 있음" : "결과: 모두 일치 (\(results.count)건)")
            }
        }
        exit(anyFail || results.isEmpty ? 1 : 0)

    case "serve":
        guard let path = option("--socket") else { fail("--socket <경로> 가 필요합니다") }
        let fake = flag("--fake")
        var opts = PlayerOptions()
        if flag("--no-integer-mode") { opts.preferIntegerMode = false }
        let stateURL = option("--state").map { URL(fileURLWithPath: $0) } ?? CrashRecovery.defaultStateFile(forSocket: path)
        opts.stateFile = stateURL
        if let v = option("--release-after-pause") {
            if v == "never" { opts.releaseAfterPause = nil } else {
                guard let t = Double(v), t.isFinite, t >= 0 else { fail("--release-after-pause 는 0 이상 초 또는 never") }
                opts.releaseAfterPause = t
            }
        }
        if let v = option("--fade-ms") {
            guard let t = Double(v), t.isFinite, t >= 0, t <= 200 else { fail("--fade-ms 는 0…200") }
            opts.fadeMs = t
        }
        if let v = option("--fade-on-user-actions") {
            switch v {
            case "on", "true", "1": opts.fadeOnUserActions = true
            case "off", "false", "0": opts.fadeOnUserActions = false
            default: fail("--fade-on-user-actions 는 on 또는 off")
            }
        }
        if let v = option("--dsp-crossfade-ms") {
            guard let t = Double(v), t.isFinite, t >= 0, t <= 500 else { fail("--dsp-crossfade-ms 는 0…500") }
            opts.dspCrossfadeMs = t
        }
        if let v = option("--live-latency-ms") {
            guard let t = Double(v), t.isFinite, t >= 10, t <= 2000 else { fail("--live-latency-ms 는 10…2000") }
            opts.liveLatencyMs = t
        }
        if let v = option("--volume-max-step") {
            guard let t = Double(v), t.isFinite, t >= 0.01, t <= 1 else { fail("--volume-max-step 은 0.01…1") }
            opts.volumeMaxStepUp = t
        }
        let fakeState = option("--fake-device-state").map { URL(fileURLWithPath: $0) }
        if fakeState != nil && !fake { fail("--fake-device-state 는 --fake 와 함께만") }
        let fakePPM = option("--fake-input-ppm").map { v -> Double in
            guard let x = Double(v), x.isFinite, abs(x) <= 5000 else { fail("--fake-input-ppm 은 −5000…5000") }
            return x
        }
        let fakeRate = option("--fake-input-rate").map { v -> Double in
            guard let x = Double(v), x >= 8000, x <= 768_000 else { fail("--fake-input-rate 는 8000…768000") }
            return x
        }
        if (fakePPM != nil || fakeRate != nil) && !fake { fail("--fake-input-ppm·--fake-input-rate 는 --fake 와 함께만") }
        let player = Player(options: opts)
        let fakeDevice = fake ? FakeOutputDevice(profile: .px8Like, pacing: .realtime, captureAudio: false, persistTo: fakeState) : nil
        let fakeInput = fake ? FakeInputDevice(rate: fakeRate ?? 44100, ppm: fakePPM ?? 0) : nil
        func log(_ s: String) { FileHandle.standardError.write(Data((s + "\n").utf8)) }
        // 지난번 비정상 종료의 흔적: 소켓을 열기 전에 되돌린다(명령이 그 사이에 장치를 건드리지 않게)
        if let rep = CrashRecovery.recover(stateFile: stateURL, resolve: { uid in
            if let f = fakeDevice {
                guard uid == f.identity.uid else { throw EngineError("가짜 엔진에는 uid \(uid) 장치가 없음") }
                return f
            }
            return try CoreAudioOutputDevice.find(uid)
        }) {
            player.setRecoveryReport(rep)
            log("[되돌리기] \(rep.summary)")
            for x in rep.restored { log("  되돌림: \(x)") }
            for x in rep.leftAlone { log("  둠: \(x)") }
            for x in rep.errors { log("  오류: \(x)") }
            for x in rep.notes { log("  참고: \(x)") }
        }
        let server = ControlServer(
            socketPath: path, player: player,
            resolveDevice: { q in
                if let f = fakeDevice { return f }
                return try CoreAudioOutputDevice.find(q)
            },
            listDevices: {
                if let f = fakeDevice {
                    return [["id": f.identity.id, "uid": f.identity.uid, "name": f.identity.name, "fake": true,
                             "note": "실기 Px8 S2 USB 에서 읽은 형식 목록을 옮긴 가짜 장치(소리 안 남)"]]
                }
                return JSONOut.object(DeviceInventory.outputDevices())
            },
            resolveInputDevice: { q in
                if let f = fakeInput {
                    guard q == f.identity.uid || q == f.identity.name else {
                        throw EngineError("가짜 엔진의 입력 장치는 \(f.identity.uid) 하나뿐")
                    }
                    return f
                }
                return try CoreAudioInputDevice.find(q)
            },
            listInputDevices: {
                if let f = fakeInput {
                    return [["id": f.identity.id, "uid": f.identity.uid, "name": f.identity.name, "fake": true,
                             "likely_loopback": true, "input_channels": f.channels,
                             "nominal_sample_rate": (try? f.nominalSampleRate()) ?? 0, "clock_error_ppm": f.currentPPM,
                             "note": "정해 둔 PCM 을 정해 둔 클럭 오차로 내놓는 가짜 루프백(소리 안 남)"]]
                }
                return JSONOut.object(DeviceInventory.inputDevices())
            })
        do { try server.start() } catch { fail("\(error)") }
        signal(SIGINT, SIG_IGN)
        signal(SIGTERM, SIG_IGN)
        let sigQueue = DispatchQueue(label: "deskengine.signals")
        var sources: [DispatchSourceSignal] = []
        for sig in [SIGINT, SIGTERM] {
            let s = DispatchSource.makeSignalSource(signal: sig, queue: sigQueue)
            s.setEventHandler {
                FileHandle.standardError.write(Data("\n신호 받음: 멈추고 장치를 처음대로 돌립니다\n".utf8))
                player.shutdown()
                server.stop()
            }
            s.resume()
            sources.append(s)
        }
        log("deskengine \(EngineInfo.version) serve: \(path)\(fake ? " (가짜 장치)" : "")\(opts.preferIntegerMode ? "" : " (정수 모드 끔)") pid \(EngineInfo.pid), 상태 파일 \(stateURL.path), 일시정지 뒤 놓기 \(opts.releaseAfterPause.map { "\(String(format: "%g", $0))초" } ?? "안 함"), 페이드 \(String(format: "%g", opts.fadeMs))ms(비트 그대로에서도 \(opts.fadeOnUserActions ? "넣음" : "안 넣음")), 볼륨 한 번에 올리기 최대 \(String(format: "%g", opts.volumeMaxStepUp))")
        server.wait()
        player.shutdown()
        exit(0)

    case "ctl":
        guard let path = option("--socket") else { fail("--socket <경로> 가 필요합니다") }
        guard !args.isEmpty else { fail("보낼 JSON 한 줄을 주세요") }
        var bad = false
        for line in args {
            do {
                let resp = try ControlServer.send(socketPath: path, line: line)
                // 보기 좋게
                if let d = resp.data(using: .utf8), let o = try? JSONSerialization.jsonObject(with: d),
                   let pretty = try? JSONSerialization.data(withJSONObject: o, options: [.prettyPrinted, .sortedKeys, .withoutEscapingSlashes]) {
                    print(String(decoding: pretty, as: UTF8.self))
                    if let dict = o as? [String: Any], dict["ok"] as? Bool == false { bad = true }
                } else {
                    print(resp)
                }
            } catch {
                fail("\(error)")
            }
        }
        exit(bad ? 1 : 0)

    case "make-signals":
        guard let dir = args.first else { fail("폴더를 주세요") }
        do {
            let made = try TestSignals.generate(into: URL(fileURLWithPath: dir))
            for (k, v) in made.sorted(by: { $0.key < $1.key }) { print("\(k)\t\(v)") }
        } catch {
            fail("\(error)")
        }

    case "help", "-h", "--help":
        print(usage)

    default:
        fail("모르는 명령: \(command)\n\n\(usage)")
    }

    return 0
}

exit(run(CommandLine.arguments))
