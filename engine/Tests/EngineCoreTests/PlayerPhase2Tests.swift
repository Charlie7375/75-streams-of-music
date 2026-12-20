import Foundation
import Testing
@testable import EngineCore

/// 2차 작업: jump · 장치를 놓지 않는 load · replace_next · 긴 일시정지 뒤 놓기 · stop 되돌리기 · 비정상 종료 뒤 되돌리기 ·
/// status 의 엔진 정보 · 재생 중 소리 처리. 모두 가짜 장치(오프라인이면 콜백 수를 정해 «어디까지 나갔나»를 고정한다).
@Suite(.enabled(if: Fixtures.hasFFmpeg, "ffmpeg 가 /opt/homebrew/bin 에 있어야 함"))
struct PlayerPhase2Tests {
    let a = Fixtures.path("gapless_a_16_44100.flac")     // 53,022 프레임(고리 버퍼 2초 = 88,200 프레임에 다 들어감)
    let b = Fixtures.path("gapless_b_16_44100.flac")     // 49,020 프레임
    let long16 = Fixtures.path("noise_16_44100.flac")    // 154,350 프레임(고리 버퍼보다 김)
    let n96 = Fixtures.path("noise_24_96000.flac")
    let fb = 6   // s24le 2채널 한 프레임 바이트

    func genericFake(pacing: FakeOutputDevice.Pacing = .offline) -> FakeOutputDevice {
        var p = FakeOutputDevice.Profile()
        p.safetyOffsetFrames = 40
        p.latencyFrames = 30
        return FakeOutputDevice(profile: p, pacing: pacing)
    }

    func pcm(_ paths: [String], _ format: String = "s24le") throws -> Data {
        try Fixtures.verifier.ffmpegPCM(files: paths, format: format).data ?? Data()
    }

    func audioSegments(_ f: FakeOutputDevice) -> [CapturedSegment] { f.segments.filter { $0.audioFrames > 0 } }

    func count(_ ev: [String], _ e: String) -> Int { ev.filter { $0 == e }.count }

    func tempStateFile() -> URL {
        FileManager.default.temporaryDirectory.appendingPathComponent("de-state-\(getpid())-\(UInt32.random(in: 0...999_999)).json")
    }

    // MARK: jump

    @Test func jumpAtSameRateKeepsDeviceAndIsSampleAccurate() throws {
        let fake = genericFake()
        let player = Player(device: fake, options: .bitExact)
        try player.load([a, b, long16])
        fake.setCallbackBudget(10)
        try player.play()
        #expect(fake.waitBudgetSpent())
        #expect(try player.jump(to: 2) == 2)
        #expect(player.status().track?.index == 2)
        fake.setCallbackBudget(nil)
        try playToEnd(player)
        let segs = audioSegments(fake)
        try #require(segs.count == 1)   // IO 를 멈추지 않음
        let expected = try pcm([a]).prefix(10 * 512 * fb) + pcm([long16])
        #expect(firstDifference(physicalBytes(segs[0]), Data(expected)) == nil)
        let ev = fake.events
        #expect(count(ev, "hog on") == 1 && count(ev, "hog off") == 1 && ev.last == "hog off")   // 장치를 놓지 않음
        #expect(count(ev, "rate 44100") == 1)
        #expect { try player.jump(to: 7) } throws: { "\($0)".contains("대기열 밖") }
    }

    @Test func jumpToDifferentRateSwitchesRateButNeverReleasesHog() throws {
        let fake = genericFake()
        let player = Player(device: fake, options: .bitExact)
        try player.load([a, n96])
        fake.setCallbackBudget(10)
        try player.play()
        #expect(fake.waitBudgetSpent())
        try player.jump(to: 1)
        #expect(player.status().track?.index == 1)
        fake.setCallbackBudget(nil)
        try playToEnd(player)
        let segs = audioSegments(fake)
        try #require(segs.count == 2)
        #expect(segs[0].sampleRate == 44100 && segs[1].sampleRate == 96000)
        #expect(physicalBytes(segs[0]) == Data(try pcm([a]).prefix(10 * 512 * fb)))
        #expect(physicalBytes(segs[1]) == (try pcm([n96])))
        let ev = fake.events
        let stop1 = try #require(ev.firstIndex(of: "stop"))
        let r96 = try #require(ev.firstIndex(of: "rate 96000"))
        #expect(stop1 < r96)
        #expect(count(ev, "hog on") == 1 && count(ev, "hog off") == 1)
    }

    // MARK: load

    @Test func loadWithKeepDeviceMovesOnWithoutReleasingHog() throws {
        let fake = genericFake()
        let player = Player(device: fake, options: .bitExact)
        try player.load([a])
        fake.setCallbackBudget(10)
        try player.play()
        #expect(fake.waitBudgetSpent())
        let r = try player.load([b], options: LoadOptions(keepDevice: true, play: true))
        #expect(r.keptDevice && r.state == "playing")
        #expect(player.status().deviceHeld)
        fake.setCallbackBudget(nil)
        try playToEnd(player)
        let segs = audioSegments(fake)
        try #require(segs.count == 1)
        let expected = try pcm([a]).prefix(10 * 512 * fb) + pcm([b])
        #expect(firstDifference(physicalBytes(segs[0]), Data(expected)) == nil)
        #expect(count(fake.events, "hog on") == 1 && count(fake.events, "hog off") == 1)
        #expect(count(fake.events, "rate 44100") == 1)
    }

    @Test func defaultLoadStillReleasesDeviceLikeBefore() throws {
        let fake = genericFake()
        let player = Player(device: fake, options: .bitExact)
        try player.load([a])
        fake.setCallbackBudget(10)
        try player.play()
        #expect(fake.waitBudgetSpent())
        let r = try player.load([b], options: LoadOptions())
        #expect(!r.keptDevice && r.state == "stopped")
        #expect(!fake.hogHeldByUs)
        #expect(try fake.nominalSampleRate() == 48000)
        fake.setCallbackBudget(nil)
        try player.play()
        try playToEnd(player)
        #expect(count(fake.events, "hog on") == 2)
    }

    @Test func loadWithKeepDeviceWithoutPlayWaitsPausedAtStartSecThenPlays() throws {
        let fake = genericFake()
        let player = Player(device: fake, options: .bitExact)
        try player.load([a])
        fake.setCallbackBudget(10)
        try player.play()
        #expect(fake.waitBudgetSpent())
        let r = try player.load([long16], options: LoadOptions(keepDevice: true, play: false, startSec: 1.0))
        #expect(r.keptDevice && r.state == "paused")
        let st = player.status()
        #expect(st.deviceHeld && !st.released && fake.hogHeldByUs && !fake.isIORunning)
        #expect(st.track?.positionFrames == 44_100)
        fake.setCallbackBudget(nil)
        try player.play()
        try playToEnd(player)
        let segs = audioSegments(fake)
        try #require(segs.count == 2)
        #expect(physicalBytes(segs[0]) == Data(try pcm([a]).prefix(10 * 512 * fb)))
        #expect(physicalBytes(segs[1]) == Data(try pcm([long16]).suffix(from: 44_100 * fb)))
        #expect(count(fake.events, "hog on") == 1)
    }

    @Test func loadWithKeepDeviceToOtherRateSwitchesRateOnly() throws {
        let fake = genericFake()
        let player = Player(device: fake, options: .bitExact)
        try player.load([a])
        fake.setCallbackBudget(10)
        try player.play()
        #expect(fake.waitBudgetSpent())
        _ = try player.load([n96], options: LoadOptions(keepDevice: true, play: true))
        fake.setCallbackBudget(nil)
        try playToEnd(player)
        let segs = audioSegments(fake)
        try #require(segs.count == 2)
        #expect(physicalBytes(segs[1]) == (try pcm([n96])))
        #expect(count(fake.events, "hog on") == 1 && fake.events.contains("rate 96000"))
    }

    // MARK: replace_next

    @Test func replaceNextDiscardsPredecodedNextTrack() throws {
        let fake = genericFake()
        let player = Player(device: fake, options: .bitExact)
        try player.load([a, b])
        fake.setCallbackBudget(6)
        try player.play()
        #expect(fake.waitBudgetSpent())
        // a 는 고리 버퍼에 다 들어가고 b 도 일부 들어갔다
        #expect(waitFor { player.status().bufferedFrames + 6 * 512 > 53_022 + 4096 })
        let r = try player.replaceNext([long16])
        #expect(r.currentIndex == 0 && r.discardedFrames > 0)
        #expect(player.status().queue == [a, long16])
        fake.setCallbackBudget(nil)
        try playToEnd(player)
        let segs = audioSegments(fake)
        try #require(segs.count == 1)
        #expect(segs[0].gapFrames == 0)
        #expect(firstDifference(physicalBytes(segs[0]), try pcm([a, long16])) == nil)
    }

    @Test func replaceNextBeforeNextTrackIsDecodedOnlySwapsQueue() throws {
        let fake = genericFake()
        let player = Player(device: fake, options: .bitExact)
        try player.load([long16, b])
        fake.setCallbackBudget(4)
        try player.play()
        #expect(fake.waitBudgetSpent())
        let r = try player.replaceNext([a], afterIndex: 0)
        #expect(r.discardedFrames == 0 && r.queue == [long16, a])
        fake.setCallbackBudget(nil)
        try playToEnd(player)
        let segs = audioSegments(fake)
        try #require(segs.count == 1)
        #expect(firstDifference(physicalBytes(segs[0]), try pcm([long16, a])) == nil)
    }

    @Test func replaceNextIsRejectedOnceNextTrackSamplesWentToTheDevice() throws {
        let fake = genericFake()
        let player = Player(device: fake, options: .bitExact)
        try player.load([a, b])
        // 104 번째 콜백까지 53,248 프레임 → a(53,022)를 지나 b 의 226 프레임이 장치로 넘어감(장치 지연 1,976 프레임 안)
        fake.setCallbackBudget(104)
        try player.play()
        #expect(fake.waitBudgetSpent())
        do {
            _ = try player.replaceNext([long16])
            Issue.record("거절되어야 함")
        } catch let e as EngineRejection {
            #expect(e.code == "next_started")
            #expect(e.currentIndex == 0)
            #expect(e.message.contains("끝나기 직전"))
        }
        #expect(player.status().queue == [a, b])   // 바뀌지 않음
        fake.setCallbackBudget(nil)
        try playToEnd(player)
        #expect(firstDifference(physicalBytes(audioSegments(fake)[0]), try pcm([a, b])) == nil)
    }

    @Test func replaceNextChecksAfterIndex() throws {
        let fake = genericFake()
        let player = Player(device: fake, options: .bitExact)
        try player.load([a, b])
        fake.setCallbackBudget(115)   // b 가 이미 들리는 곡(58,880 − 1,976 > 53,022)
        try player.play()
        #expect(fake.waitBudgetSpent())
        do {
            _ = try player.replaceNext([long16], afterIndex: 0)
            Issue.record("거절되어야 함")
        } catch let e as EngineRejection {
            #expect(e.code == "index_mismatch" && e.currentIndex == 1)
        }
        let r = try player.replaceNext([long16], afterIndex: 1)
        #expect(r.currentIndex == 1 && r.queue == [a, b, long16])
        fake.setCallbackBudget(nil)
        try playToEnd(player)
        #expect(firstDifference(physicalBytes(audioSegments(fake)[0]), try pcm([a, b, long16])) == nil)
    }

    // MARK: 긴 일시정지 뒤 놓기

    @Test func longPauseReleasesDeviceAndResumesAtSamePosition() throws {
        var o = PlayerOptions.bitExact
        o.releaseAfterPause = 0.2
        let fake = genericFake()
        let player = Player(device: fake, options: o)
        try player.load([long16])
        fake.setCallbackBudget(20)
        try player.play()
        #expect(fake.waitBudgetSpent())
        try player.pause()
        #expect(player.status().deviceHeld)
        #expect(waitFor(3) { player.status().released })
        let st = player.status()
        #expect(st.state == "paused" && !st.deviceHeld)
        #expect(!fake.hogHeldByUs)
        #expect(try fake.nominalSampleRate() == 48000)   // 처음 값으로 돌아감
        #expect(st.track?.positionFrames == 20 * 512)
        fake.setCallbackBudget(nil)
        try player.play()
        #expect(!player.status().released)
        try playToEnd(player)
        let segs = audioSegments(fake)
        try #require(segs.count == 2)
        #expect(physicalBytes(segs[0]) + physicalBytes(segs[1]) == (try pcm([long16])))   // 샘플 하나 잃지 않고 이어짐
        #expect(count(fake.events, "hog on") == 2 && count(fake.events, "hog off") == 2)
    }

    // MARK: stop · 상태 파일 · 비정상 종료 뒤 되돌리기

    @Test func stopReleasesHogRestoresRateAndFormatAndRemovesStateFile() throws {
        let url = tempStateFile()
        defer { CrashRecovery.remove(url) }
        var o = PlayerOptions.bitExact
        o.stateFile = url
        let fake = FakeOutputDevice(profile: .px8Like)
        let player = Player(device: fake, options: o)
        try player.load([n96])
        fake.setCallbackBudget(10)
        try player.play()
        #expect(fake.waitBudgetSpent())
        let rec = try #require(try CrashRecovery.load(url))
        #expect(rec.pid == getpid() && rec.deviceUID == "fake-px8" && rec.engineVersion == EngineInfo.version)
        #expect(rec.savedRate == 48000 && rec.touchedRates == [96000])
        #expect(rec.savedPhysical.map { SampleEncoding($0) == .int24Packed && !$0.isNonMixable } == true)
        #expect(rec.touchedPhysicals.contains { $0.isNonMixable })
        #expect(player.status().stateFile == url.path)
        try player.stop()
        #expect(!fake.hogHeldByUs)
        #expect(try fake.nominalSampleRate() == 48000)
        let p = try fake.physicalFormat()
        #expect(SampleEncoding(p) == .int24Packed && !p.isNonMixable)
        #expect(!FileManager.default.fileExists(atPath: url.path))
        #expect(fake.events.last == "hog off")
        #expect(fake.profile.name == "가짜 Px8")
    }

    @Test func crashRecoveryRestoresDeviceAfterSimulatedKill() throws {
        let url = tempStateFile()
        defer { CrashRecovery.remove(url) }
        var o = PlayerOptions.bitExact
        o.stateFile = url
        let fake = FakeOutputDevice(profile: .px8Like)
        let player = Player(device: fake, options: o)
        try player.load([n96])
        fake.setCallbackBudget(10)
        try player.play()
        #expect(fake.waitBudgetSpent())
        // kill -9 흉내: 엔진은 아무것도 돌려놓지 못하고 사라진다
        player.abandonWithoutCleanupForTesting()
        fake.simulateOwnerDeath()
        #expect(try fake.nominalSampleRate() == 96000)
        #expect(try fake.physicalFormat().isNonMixable)
        #expect(FileManager.default.fileExists(atPath: url.path))
        // 다음에 켤 때
        let rep = try #require(CrashRecovery.recover(stateFile: url, resolve: { uid in
            guard uid == fake.identity.uid else { throw EngineError("없음") }
            return fake
        }))
        #expect(rep.errors.isEmpty, "\(rep.errors)")
        #expect(rep.fileRemoved)
        #expect(rep.restored.contains { $0.hasPrefix("레이트 96k → 48k") })
        #expect(rep.restored.contains { $0.hasPrefix("물리 형식") })
        #expect(try fake.nominalSampleRate() == 48000)
        let p = try fake.physicalFormat()
        #expect(SampleEncoding(p) == .int24Packed && !p.isNonMixable)
        #expect(!FileManager.default.fileExists(atPath: url.path))
        let p2 = Player(device: fake, options: o)
        p2.setRecoveryReport(rep)
        #expect(p2.status().recovery?.summary.contains("되돌림") == true)
    }

    @Test func crashRecoveryLeavesDeviceAloneWhenSomeoneElseChangedIt() throws {
        let url = tempStateFile()
        defer { CrashRecovery.remove(url) }
        var o = PlayerOptions.bitExact
        o.stateFile = url
        let fake = FakeOutputDevice(profile: .px8Like)
        let player = Player(device: fake, options: o)
        try player.load([n96])
        fake.setCallbackBudget(10)
        try player.play()
        #expect(fake.waitBudgetSpent())
        player.abandonWithoutCleanupForTesting()
        fake.simulateOwnerDeath()
        try fake.requestNominalSampleRate(44100)   // 엔진이 죽은 뒤 다른 앱이 44.1k 로 바꿨다
        let rep = try #require(CrashRecovery.recover(stateFile: url, resolve: { _ in fake }))
        #expect(rep.restored.isEmpty)
        #expect(rep.leftAlone.contains { $0.contains("44.1k") })
        #expect(try fake.nominalSampleRate() == 44100)   // 건드리지 않음
        #expect(rep.fileRemoved)
    }

    @Test func crashRecoveryWithoutStateFileDoesNothingAndUnreadableFileIsMovedAside() throws {
        let url = tempStateFile()
        #expect(CrashRecovery.recover(stateFile: url, resolve: { _ in throw EngineError("불리면 안 됨") }) == nil)
        try Data("not json".utf8).write(to: url)
        let rep = try #require(CrashRecovery.recover(stateFile: url, resolve: { _ in throw EngineError("불리면 안 됨") }))
        #expect(rep.errors.first?.contains("읽지 못함") == true)
        #expect(!FileManager.default.fileExists(atPath: url.path))
        CrashRecovery.remove(url.appendingPathExtension("unreadable"))
        #expect(CrashRecovery.defaultStateFile(forSocket: "/x/y/engine.sock").path == "/x/y/engine.state.json")
        #expect(CrashRecovery.defaultStateFile(forSocket: "/x/y/s").path == "/x/y/s.state.json")
    }

    // MARK: status 의 엔진 정보

    @Test func statusCarriesEnginePidVersionAndStartTime() throws {
        let st = Player(device: genericFake(), options: .bitExact).status()
        #expect(st.enginePid == getpid())
        #expect(st.engineVersion == EngineInfo.version)
        let f = ISO8601DateFormatter()
        let t = try #require(f.date(from: st.engineStartedAt))
        #expect(t <= Date() && Date().timeIntervalSince(t) < 24 * 3600)
        #expect(!st.deviceHeld && !st.released && st.releaseAfterPauseSec == 30)
    }

    // MARK: 재생 중 소리 처리

    /// Px8(44.1k 는 16비트 정수 모드)에 헤드룸 −6dB·디더 끔: 각 샘플이 정확히 round(x·10^(−6/20)).
    /// 디더 켬: 디더 끔 결과와 1 LSB 넘게 다르지 않고, 실제로 다른 샘플이 있다.
    @Test func headroomOnPx8IsExactWithoutDitherAndWithinOneLSBWithDither() throws {
        func run(dither: Bool) throws -> (Data, PlayerStatus) {
            let fake = FakeOutputDevice(profile: .px8Like)
            let player = Player(device: fake, dsp: DSPSettings(headroom: HeadroomSettings(enabled: true, db: -6), dither: dither))
            try player.load([Fixtures.path("noise_16_44100.flac")])
            try player.play()
            let seen = try playToEnd(player)
            let seg = try #require(fake.segments.first(where: { $0.audioFrames > 0 }))
            #expect(SampleEncoding(seg.virtualFormat) == .int16)
            return (seg.bytes, try #require(seen.first(where: { $0.bitPerfect != nil })))
        }
        let src = try pcm([Fixtures.path("noise_16_44100.flac")], "s16le").withUnsafeBytes { Array($0.bindMemory(to: Int16.self)) }
        let g = pow(10.0, -6.0 / 20.0)
        let expected = src.map { Int16((Double($0) * g).rounded(.toNearestOrEven)) }
        let (off, st) = try run(dither: false)
        #expect(st.bitPerfect == false)
        #expect(st.notBitPerfectReasons.contains("소리 처리 켜짐: Headroom −6dB"))
        #expect(st.dspDetail.installed && st.dspDetail.outputBits == 16 && !st.dspDetail.ditherActive)
        let offS = off.withUnsafeBytes { Array($0.bindMemory(to: Int16.self)) }
        #expect(offS == expected)
        let (on, st2) = try run(dither: true)
        #expect(st2.dspDetail.ditherActive)
        let onS = on.withUnsafeBytes { Array($0.bindMemory(to: Int16.self)) }
        #expect(onS.count == offS.count)
        #expect(zip(onS, offS).allSatisfy { abs(Int($0) - Int($1)) <= 1 })
        #expect(zip(onS, offS).filter { $0 != $1 }.count > onS.count / 4)
    }

    /// 재생 중 dsp_set: 끼운 다음 콜백부터 20ms 교차 페이드로 처리로 넘어가고, 다시 모두 끄면 20ms 교차 페이드 뒤 비트 그대로.
    /// 교차 페이드 구간 값: (1−w)·옛 + w·새 (w = FadeCurve.fadeIn), 한 번만 16비트로 반올림(디더 끔).
    @Test func dspCanBeSwitchedOnAndOffDuringPlayback() throws {
        let fake = FakeOutputDevice(profile: .px8Like)
        let player = Player(device: fake, options: .bitExact)
        let xf = Int((44100 * player.options.dspCrossfadeMs / 1000).rounded())   // 882
        let path = Fixtures.path("noise_16_44100.flac")
        try player.load([path])
        fake.setCallbackBudget(10)
        try player.play()
        #expect(fake.waitBudgetSpent())
        #expect(player.status().bitPerfect == true)
        let st = try player.setDSP(DSPSettings(headroom: HeadroomSettings(enabled: true, db: -6), dither: false))
        #expect(st.installed && st.active == ["Headroom −6dB"])
        #expect(player.status().notBitPerfectReasons.contains("소리 처리 켜짐: Headroom −6dB"))
        fake.setCallbackBudget(30)
        #expect(fake.waitBudgetSpent())
        let off = try player.setDSP(DSPSettings())
        #expect(!off.installed && off.active.isEmpty)
        #expect(player.status().bitPerfect == true)
        fake.setCallbackBudget(nil)
        try playToEnd(player)
        let seg = try #require(fake.segments.first(where: { $0.audioFrames > 0 }))
        let out = seg.bytes.withUnsafeBytes { Array($0.bindMemory(to: Int16.self)) }
        let src = try pcm([path], "s16le").withUnsafeBytes { Array($0.bindMemory(to: Int16.self)) }
        let g = pow(10.0, -6.0 / 20.0)
        let f1 = 10 * 512, f2 = 40 * 512
        func mix(_ s: Int16, _ w: Double, on: Bool) -> Int16 {
            let x = Double(s), y = Double(s) * g
            let v = on ? x * (1 - w) + y * w : y * (1 - w) + x * w
            return Int16(v.rounded(.toNearestOrEven))
        }
        var expected = src
        for i in 0..<src.count {
            let f = i / 2
            if f < f1 { continue }
            if f < f1 + xf { expected[i] = mix(src[i], FadeCurve.fadeIn(f - f1, of: xf), on: true); continue }
            if f < f2 { expected[i] = Int16((Double(src[i]) * g).rounded(.toNearestOrEven)); continue }
            if f < f2 + xf { expected[i] = mix(src[i], FadeCurve.fadeIn(f - f2, of: xf), on: false); continue }
        }
        #expect(out.count == src.count)
        let firstBad = zip(out, expected).enumerated().first { $0.element.0 != $0.element.1 }?.offset
        #expect(firstBad == nil, "첫 어긋남 \(firstBad.map { "\($0 / 2) 프레임" } ?? "")")
        #expect(player.counters.dspCrossfadeFrames.load(ordering: .relaxed) == 2 * xf)
        #expect(player.counters.fadedFrames.load(ordering: .relaxed) == 0)
    }
}
