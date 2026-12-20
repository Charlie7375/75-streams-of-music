import Foundation
import Testing
@testable import EngineCore

/// 재생 경로 전체(디코드 → 고리 버퍼 → IOProc 렌더러 → 장치 버퍼)를 가짜 장치로 돌린다.
@Suite(.enabled(if: Fixtures.hasFFmpeg, "ffmpeg 가 /opt/homebrew/bin 에 있어야 함"))
struct VerifyCriteriaTests {
    /// 끝났다는 기준: 16/44.1 FLAC, 24/96 FLAC, 24/48 ALAC, 16/44.1 WAV 에서 해시 일치(모든 적용 가능한 장치 형식)
    @Test(arguments: ["noise_16_44100.flac", "noise_24_96000.flac", "noise_24_48000.m4a", "noise_16_44100.wav",
                      "noise_24_96000.wav", "noise_24_48000.aiff", "noise_16_44100_mono.flac"])
    func singleFileHashesMatchFFmpeg(name: String) throws {
        let src = try TrackDecoder.probe(URL(fileURLWithPath: Fixtures.path(name)))
        var ran = 0
        for p in VerifyProfile.standard where Verifier.applicable(p, sources: [src]) {
            let r = try Fixtures.verifier.run(files: [Fixtures.path(name)], profile: p)
            #expect(r.match, "\(name) / \(p.name): ours \(r.oursSha256) ffmpeg \(r.ffmpegSha256) 첫 어긋남 \(String(describing: r.firstMismatchByte)) \(r.note ?? "")")
            #expect(r.bitPerfectReported == true, "\(p.name): \(r.reasons)")
            #expect(r.underruns == 0)
            ran += 1
        }
        #expect(ran >= (src.bitsPerSample <= 16 ? 7 : 5))
    }

    /// 끝났다는 기준: 틈 없는 이음 — 두 파일을 이어 붙인 ffmpeg PCM 과 해시 일치, IO 조각 하나(장치를 멈추지 않음)
    @Test(arguments: [("gapless_a_24_96000.flac", "gapless_b_24_96000.flac"), ("gapless_a_16_44100.flac", "gapless_b_16_44100.flac")])
    func gaplessJoinHashesMatch(a: String, b: String) throws {
        let files = [Fixtures.path(a), Fixtures.path(b)]
        let srcs = try files.map { try TrackDecoder.probe(URL(fileURLWithPath: $0)) }
        for p in VerifyProfile.standard where Verifier.applicable(p, sources: srcs) {
            let r = try Fixtures.verifier.run(files: files, profile: p)
            #expect(r.match, "\(p.name): 첫 어긋남 \(String(describing: r.firstMismatchByte)) \(r.note ?? "")")
            #expect(r.segments == 1)
            #expect(r.gapFrames == 0)
        }
    }

    /// 대조군: 32비트 정수 원본은 float32 경유로는 일치하지 않아야 하고(검사가 실제로 틀림을 잡는다),
    /// 정수 모드 32비트로는 일치해야 한다.
    @Test func thirtyTwoBitSourceNeedsIntegerMode() throws {
        let f = [Fixtures.path("noise_32_44100.wav")]
        let floatPath = try Fixtures.verifier.run(files: f, profile: VerifyProfile(name: "float32 → 32", physical: .int32, integerMode: false))
        #expect(!floatPath.match)
        #expect(floatPath.bitPerfectReported == false)
        #expect(floatPath.reasons.contains(where: { $0.contains("24비트까지만") }))
        let intPath = try Fixtures.verifier.run(files: f, profile: VerifyProfile(name: "정수 32", physical: .int32, integerMode: true))
        #expect(intPath.match)
        #expect(intPath.bitPerfectReported == true)
    }

    /// 24비트 원본을 16비트 장치로 보내면 비트 퍼펙트 아님으로 보고된다.
    /// (참고: 해시는 ffmpeg -f s16le 과 같다 — ffmpeg 도 엔진처럼 아래 8비트를 버리기(내림) 때문. 그래서 이 경우
    ///  해시 일치는 «원본 그대로»의 증거가 아니며, verify 명령은 이런 조합을 아예 견주지 않는다.)
    @Test func twentyFourBitIntoSixteenBitDeviceIsReported() throws {
        let src = try TrackDecoder.probe(URL(fileURLWithPath: Fixtures.path("noise_24_96000.flac")))
        let p = VerifyProfile(name: "정수 16", physical: .int16, integerMode: true)
        #expect(!Verifier.applicable(p, sources: [src]))
        let r = try Fixtures.verifier.run(files: [src.path], profile: p)
        #expect(r.bitPerfectReported == false)
        #expect(r.reasons.contains(where: { $0.contains("16비트") && $0.contains("24비트") }))
    }
}

@Suite(.enabled(if: Fixtures.hasFFmpeg, "ffmpeg 가 /opt/homebrew/bin 에 있어야 함"))
struct PlayerBehaviourTests {
    func genericFake(delay: TimeInterval = 0, pacing: FakeOutputDevice.Pacing = .offline) -> FakeOutputDevice {
        var p = FakeOutputDevice.Profile()
        p.rateSwitchDelay = delay
        p.safetyOffsetFrames = 40
        p.latencyFrames = 30
        return FakeOutputDevice(profile: p, pacing: pacing)
    }

    @Test func rateChangeDrainsPreviousTrackThenSwitchesAndConfirms() throws {
        let fake = genericFake(delay: 0.05)
        let player = Player(device: fake, options: .bitExact)
        try player.load([Fixtures.path("gapless_a_16_44100.flac"), Fixtures.path("noise_24_96000.flac")])
        try player.play()
        let seen = try playToEnd(player)
        let segs = fake.segments.filter { $0.audioFrames > 0 }
        try #require(segs.count == 2)
        #expect(segs[0].sampleRate == 44100)
        #expect(segs[1].sampleRate == 96000)
        // 앞 곡은 끝까지(잘림 없이) 나가고, 그 뒤로 장치 지연만큼 무음이 더 나간 다음에 멈춘다
        #expect(physicalBytes(segs[0]) == (try Fixtures.ffmpegPCM(["gapless_a_16_44100.flac"], "s24le")))
        #expect(physicalBytes(segs[1]) == (try Fixtures.ffmpegPCM(["noise_24_96000.flac"], "s24le")))
        #expect(segs[0].trailingSilenceFrames >= fake.ioTiming().tailFrames)
        #expect(segs.allSatisfy { $0.gapFrames == 0 && !$0.nonZeroFill })
        // 순서: 첫 IO 멈춤 → 레이트 96k 요청 → (확인 뒤) IO 시작
        let ev = fake.events
        let stop1 = try #require(ev.firstIndex(of: "stop"))
        let rate96 = try #require(ev.firstIndex(of: "rate 96000"))
        let start96 = try #require(ev.firstIndex(of: "start 96000"))
        #expect(stop1 < rate96 && rate96 < start96)
        // 레이트 전환 확인에 걸린 시간이 기록된다(가짜 장치는 50ms 뒤에 바뀜)
        #expect((seen.last?.lastRateSwitchMs ?? 0) >= 45)
        #expect(seen.last?.underruns == 0)
    }

    @Test func missingHALNotificationOnlyWarns() throws {
        var p = FakeOutputDevice.Profile()
        p.sendsChangeNotifications = false
        let fake = FakeOutputDevice(profile: p)
        let player = Player(device: fake, options: .bitExact)
        try player.load([Fixtures.path("gapless_a_16_44100.flac")])
        try player.play()
        let seen = try playToEnd(player)
        #expect(seen.last?.warnings.contains(where: { $0.contains("HAL 변경 알림이 오지 않음") }) == true)
        #expect(fake.segments.contains { $0.audioFrames > 0 })
    }

    @Test func rateThatNeverSettlesRefusesAndReleasesDevice() throws {
        var p = FakeOutputDevice.Profile()
        p.rateSwitchDelay = 5
        let fake = FakeOutputDevice(profile: p)
        var o = PlayerOptions.bitExact
        o.rateSwitchTimeout = 0.2
        let player = Player(device: fake, options: o)
        try player.load([Fixtures.path("gapless_a_16_44100.flac")])
        #expect { try player.play() } throws: { "\($0)".contains("바뀌지 않음") }
        #expect(player.status().state == "stopped")
        #expect(!fake.hogHeldByUs)
        #expect(!fake.isIORunning)
    }

    /// Px8 는 88.2k 를 받지 않는다 → 곡 레이트 이상인 가장 낮은 지원 레이트 96k 로 올려 보낸다(2026-12-18 규칙).
    /// 96k 에서는 24비트(믹싱불가, 정수 모드)를 받으므로 24비트 원본의 비트 깊이는 줄지 않는다.
    @Test func unsupportedRateIsResampledUpAndReported() throws {
        let fake = FakeOutputDevice(profile: .px8Like)
        let player = Player(device: fake, options: .bitExact)
        try player.load([Fixtures.path("noise_24_88200.flac")])
        try player.play()
        let seen = try playToEnd(player)
        let during = try #require(seen.first(where: { $0.bitPerfect != nil }))
        #expect(during.bitPerfect == false)
        #expect(during.notBitPerfectReasons == ["비트 퍼펙트 아님: 장치가 88.2k 를 받지 않음 → 96k 로 리샘플"])
        #expect(during.track?.resampled == true && during.track?.outputRate == 96000)
        #expect(during.track?.resamplerNote?.contains("bats") == true)
        #expect(during.track?.resamplerNote?.contains("품질 127") == true)
        #expect(during.deviceFormat?.nominalRate == 96000)
        #expect(during.deviceFormat?.physical.flatMap { SampleEncoding($0) } == .int24Packed)
        #expect(during.deviceFormat?.physical?.isNonMixable == true)
        #expect(during.deviceFormat?.ioprocEncoding == SampleEncoding.int24Packed.label)
        let segs = fake.segments.filter { $0.audioFrames > 0 }
        #expect(segs.count == 1)
        #expect(segs.first?.sampleRate == 96000)
        #expect(SampleEncoding(segs.first!.physicalFormat) == .int24Packed)
        // 길이: (88_211 + 8_821) × 96000/88200 ≈ 105_613
        #expect(abs((segs.first?.audioFrames ?? 0) - 97_032 * 96_000 / 88_200) < 64)
        #expect(try fake.nominalSampleRate() == 48000 && !fake.hogHeldByUs)   // 끝나면 처음대로
    }

    /// 새 규칙에서 88.2k(→96k 리샘플) 다음 96k 곡은 장치 레이트가 같아 멈추지 않고 이어 넣는다(틈 없음, 레이트 전환 없음).
    /// 뒤 곡은 리샘플 없이 비트 그대로.
    @Test func resampledUpTrackJoinsNextTrackAtSameDeviceRateWithoutSwitch() throws {
        let fake = FakeOutputDevice(profile: .px8Like)
        let player = Player(device: fake, options: .bitExact)
        try player.load([Fixtures.path("noise_24_88200.flac"), Fixtures.path("noise_24_96000.flac")])
        try player.play()
        let seen = try playToEnd(player)
        #expect(seen.contains { $0.track?.index == 0 && $0.track?.resampled == true && $0.bitPerfect == false })
        #expect(seen.contains { $0.track?.index == 1 && $0.track?.resampled == false && $0.bitPerfect == true })
        let segs = fake.segments.filter { $0.audioFrames > 0 }
        try #require(segs.count == 1)   // IO 조각 하나 = 레이트 전환 없음
        #expect(segs[0].sampleRate == 96000 && segs[0].gapFrames == 0)
        let second = try Fixtures.ffmpegPCM(["noise_24_96000.flac"], "s24le")
        let out = physicalBytes(segs[0])
        #expect(out.count > second.count && out.suffix(second.count) == second)
        #expect(abs((out.count - second.count) / 6 - 97_032 * 96_000 / 88_200) < 64)
        #expect(fake.events.filter { $0.hasPrefix("start") }.count == 1)
    }

    @Test func px8ProfileUsesIntegerModeWarnsAboutVolumeAndRestoresEverything() throws {
        let fake = FakeOutputDevice(profile: .px8Like)
        let player = Player(device: fake, options: .bitExact)
        try player.load([Fixtures.path("noise_24_96000.flac")])
        try player.play()
        let seen = try playToEnd(player)
        let during = try #require(seen.first(where: { $0.bitPerfect != nil }))
        #expect(during.bitPerfect == true, "\(during.notBitPerfectReasons)")
        #expect(during.deviceFormat?.physical?.isNonMixable == true)
        #expect(during.deviceFormat?.ioprocEncoding == SampleEncoding.int24Packed.label)
        #expect(during.deviceFormat?.hogOwnedByUs == true)
        #expect(during.warnings.contains(where: { $0.contains("0.160") && $0.contains("값은 바꾸지 않았음") }))
        // 정수 모드: 장치 버퍼 바이트가 곧 s24le
        let seg = try #require(fake.segments.first(where: { $0.audioFrames > 0 }))
        #expect(SampleEncoding(seg.virtualFormat) == .int24Packed)
        #expect(seg.bytes == (try Fixtures.ffmpegPCM(["noise_24_96000.flac"], "s24le")))
        // 끝나면 처음대로: 48k, 믹싱 가능한 24비트, hog 놓음
        #expect(try fake.nominalSampleRate() == 48000)
        let phys = try fake.physicalFormat()
        #expect(SampleEncoding(phys) == .int24Packed && !phys.isNonMixable)
        #expect(!fake.hogHeldByUs)
        #expect(fake.volumes().first?.scalar == 0.16)
        #expect(fake.events.contains("hog on") && fake.events.last == "hog off")
    }

    @Test func px8At44kWith24BitSourceIsNotBitPerfect() throws {
        let fake = FakeOutputDevice(profile: .px8Like)
        let player = Player(device: fake, options: .bitExact)
        try player.load([Fixtures.path("noise_24_44100.flac")])
        try player.play()
        let seen = try playToEnd(player)
        let during = try #require(seen.first(where: { $0.bitPerfect != nil }))
        #expect(during.bitPerfect == false)
        #expect(during.notBitPerfectReasons.contains(where: { $0.contains("16비트") && $0.contains("24비트") }))
    }

    @Test func px8At44kWith16BitSourceIsBitPerfect() throws {
        let fake = FakeOutputDevice(profile: .px8Like)
        let player = Player(device: fake, options: .bitExact)
        try player.load([Fixtures.path("noise_16_44100.flac")])
        try player.play()
        let seen = try playToEnd(player)
        let during = try #require(seen.first(where: { $0.bitPerfect != nil }))
        #expect(during.bitPerfect == true, "\(during.notBitPerfectReasons)")
        let seg = try #require(fake.segments.first(where: { $0.audioFrames > 0 }))
        #expect(seg.bytes == (try Fixtures.ffmpegPCM(["noise_16_44100.flac"], "s16le")))
    }

    @Test func foreignHogRefusesWithoutTouchingDevice() throws {
        var p = FakeOutputDevice.Profile()
        p.foreignHogPID = 4242
        let fake = FakeOutputDevice(profile: p)
        let player = Player(device: fake, options: .bitExact)
        try player.load([Fixtures.path("noise_16_44100.flac")])
        #expect { try player.play() } throws: { "\($0)".contains("독점") }
        #expect(fake.events.isEmpty)
        #expect(player.status().state == "stopped")
    }

    @Test func nonEmptyDSPChainIsReportedAndChangesOutput() throws {
        let fake = genericFake()
        let player = Player(device: fake, dsp: DSPSettings(headroom: HeadroomSettings(enabled: true, db: -6)))
        try player.load([Fixtures.path("noise_16_44100.flac")])
        try player.play()
        let seen = try playToEnd(player)
        let during = try #require(seen.first(where: { $0.bitPerfect != nil }))
        #expect(during.bitPerfect == false)
        #expect(during.notBitPerfectReasons.contains("소리 처리 켜짐: Headroom −6dB"))
        #expect(during.dsp == ["Headroom −6dB"])
        let seg = try #require(fake.segments.first(where: { $0.audioFrames > 0 }))
        #expect(physicalBytes(seg) != (try Fixtures.ffmpegPCM(["noise_16_44100.flac"], "s24le")))
    }

    @Test func seekMidTrackIsSampleAccurate() throws {
        let fake = genericFake()
        let player = Player(device: fake, options: .bitExact)
        try player.load([Fixtures.path("noise_16_44100.flac")])
        fake.setCallbackBudget(40)
        try player.play()
        #expect(fake.waitBudgetSpent())
        let before = player.status()
        #expect(before.track?.positionFrames == 40 * 512)
        try player.seek(seconds: 1.5)
        let after = player.status()
        #expect(after.track?.positionFrames == 66_150)
        #expect(after.track?.positionSec == 1.5)
        fake.setCallbackBudget(nil)
        try playToEnd(player)
        let seg = try #require(fake.segments.first(where: { $0.audioFrames > 0 }))
        let ref = try Fixtures.ffmpegPCM(["noise_16_44100.flac"], "s24le")
        let fb = 2 * 3
        let expected = ref.prefix(40 * 512 * fb) + ref.suffix(from: 66_150 * fb)
        #expect(firstDifference(physicalBytes(seg), Data(expected)) == nil)
        #expect(seg.gapFrames == 0)
    }

    @Test func nextJumpsToFollowingTrackAndKeepsGaplessAfterwards() throws {
        let fake = genericFake()
        let player = Player(device: fake, options: .bitExact)
        try player.load([Fixtures.path("gapless_a_16_44100.flac"), Fixtures.path("gapless_b_16_44100.flac"), Fixtures.path("noise_16_44100.flac")])
        fake.setCallbackBudget(10)
        try player.play()
        #expect(fake.waitBudgetSpent())
        try player.next()
        #expect(player.status().track?.index == 1)
        fake.setCallbackBudget(nil)
        try playToEnd(player)
        let seg = try #require(fake.segments.first(where: { $0.audioFrames > 0 }))
        let a = try Fixtures.ffmpegPCM(["gapless_a_16_44100.flac"], "s24le")
        let rest = try Fixtures.ffmpegPCM(["gapless_b_16_44100.flac", "noise_16_44100.flac"], "s24le")
        let expected = a.prefix(10 * 512 * 6) + rest
        #expect(firstDifference(physicalBytes(seg), Data(expected)) == nil)
        #expect(fake.segments.filter { $0.audioFrames > 0 }.count == 1)
    }

    @Test func enqueueAfterQueueWasFullyDecodedStillJoinsGapless() throws {
        let fake = genericFake()
        let player = Player(device: fake, options: .bitExact)
        try player.load([Fixtures.path("gapless_a_16_44100.flac")])
        fake.setCallbackBudget(4)
        try player.play()
        #expect(fake.waitBudgetSpent())
        #expect(waitFor { player.status().decoderState == "finished_queue" })
        try player.enqueue(Fixtures.path("gapless_b_16_44100.flac"))
        fake.setCallbackBudget(nil)
        try playToEnd(player)
        let segs = fake.segments.filter { $0.audioFrames > 0 }
        try #require(segs.count == 1)
        #expect(segs[0].gapFrames == 0)
        let expected = try Fixtures.ffmpegPCM(["gapless_a_16_44100.flac", "gapless_b_16_44100.flac"], "s24le")
        #expect(firstDifference(physicalBytes(segs[0]), expected) == nil)
    }

    @Test func loadRejectsWholeListWhenAnyFileIsUnsupported() throws {
        let player = Player(device: genericFake(), options: .bitExact)
        try player.load([Fixtures.path("noise_16_44100.flac")])
        #expect {
            try player.load([Fixtures.path("noise_16_44100.flac"), Fixtures.path("fake.dsf")])
        } throws: { "\($0)".contains("DSD") }
        #expect(player.status().queue == [Fixtures.path("noise_16_44100.flac")])   // 바뀌지 않음
    }

    @Test func pauseStopsIOAndResumeContinues() throws {
        let fake = genericFake(pacing: .realtime)
        let player = Player(device: fake, options: .bitExact)
        try player.load([Fixtures.path("noise_24_96000.flac")])
        try player.play()
        #expect(waitFor { (player.status().track?.positionSec ?? 0) > 0.3 })
        try player.pause()
        let p1 = player.status()
        #expect(p1.state == "paused")
        #expect(!fake.isIORunning)
        Thread.sleep(forTimeInterval: 0.2)
        let p2 = player.status()
        #expect(p2.framesOut == p1.framesOut)   // 멈춘 동안 IOProc 안 불림
        try player.play()
        #expect(waitFor { (player.status().framesOut) > p1.framesOut })
        try player.stop()
        let s = player.status()
        #expect(s.state == "stopped")
        #expect(!fake.hogHeldByUs)
        #expect(s.underruns == 0)
    }
}
