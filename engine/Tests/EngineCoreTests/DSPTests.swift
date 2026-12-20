import Foundation
import CoreAudio
import Testing
import Synchronization
@testable import EngineCore

/// 소리 처리 블록의 수치 시험. 오차 범위는 각 시험에 적었다.
@Suite struct DSPTests {
    // MARK: 도구

    /// 단계 하나에 임펄스(첫 샘플 1.0)를 넣어 n 샘플의 임펄스 응답을 얻는다(채널 1개).
    func impulseResponse(_ stage: any DSPStage, sampleRate: Double, n: Int = 65536) -> [Double] {
        stage.prepare(sampleRate: sampleRate, channels: 1)
        var x = [Double](repeating: 0, count: n)
        x[0] = 1
        x.withUnsafeMutableBufferPointer { p in
            var done = 0
            while done < n {   // 실제 경로처럼 4096 프레임씩
                let m = min(4096, n - done)
                stage.process(p.baseAddress! + done, frames: m, channels: 1)
                done += m
            }
        }
        return x
    }

    /// 임펄스 응답의 DFT 한 칸(빈 k): Σ h[n]·e^(−j2πkn/N) 의 크기. FFT 의 k 번째 칸과 같은 값.
    func dftMagnitude(_ h: [Double], bin k: Int) -> Double {
        let n = h.count
        var re = 0.0, im = 0.0
        for i in 0..<n {
            // 2πki/N 을 정확히 셈하려고 (k·i mod N) 을 정수로 먼저
            let ph = 2.0 * Double.pi * Double((k * i) % n) / Double(n)
            re += h[i] * cos(ph)
            im -= h[i] * sin(ph)
        }
        return (re * re + im * im).squareRoot()
    }

    func db(_ m: Double) -> Double { 20 * log10(m) }

    // MARK: Parametric EQ — 주파수 응답

    /// 각 필터의 임펄스 응답 DFT 가 공식(RBJ)의 해석해 |H(e^jω)| 와 일치한다.
    /// 오차 범위: 크기의 상대 오차 1e-9 이하(≈ 1e-8 dB). 해석해가 −120dB 보다 깊은 칸(노치 바닥 등)은 절대 오차 1e-9.
    @Test(arguments: [
        EQBand(type: .peak, freqHz: 1000, gainDb: 6, q: 1.4),
        EQBand(type: .peak, freqHz: 80, gainDb: -9, q: 4),
        EQBand(type: .lowShelf, freqHz: 120, gainDb: 4.5, q: 0.707),
        EQBand(type: .highShelf, freqHz: 8000, gainDb: -3, q: 0.9),
        EQBand(type: .highPass, freqHz: 30, gainDb: 0, q: 0.707),
        EQBand(type: .lowPass, freqHz: 15000, gainDb: 0, q: 1.2),
        EQBand(type: .notch, freqHz: 3000, gainDb: 0, q: 5),
    ])
    func impulseResponseSpectrumMatchesAnalyticResponse(band: EQBand) {
        for fs in [44100.0, 96000.0] {
            let n = 65536
            let h = impulseResponse(ParametricEQStage(bands: [band]), sampleRate: fs, n: n)
            #expect(abs(h[n - 1]) < 1e-12, "임펄스 응답이 N 안에서 다 줄지 않음")
            let k0 = BiquadCoefficients.rbj(band.type, freq: band.freqHz, gainDb: band.gainDb, q: band.q, sampleRate: fs)
            var worst = 0.0
            for f in DSPAnalysis.logFrequencies(20, 20000, count: 40) {
                let k = Int((f * Double(n) / fs).rounded())
                let fb = Double(k) * fs / Double(n)   // 빈 중심 주파수
                let measured = dftMagnitude(h, bin: k)
                let analytic = k0.magnitudeSquared(at: fb, sampleRate: fs).squareRoot()
                let err = analytic > 1e-6 ? abs(measured - analytic) / analytic : abs(measured - analytic)
                worst = max(worst, err)
                #expect(err < 1e-9, "\(band.type) \(band.freqHz)Hz @\(fs): \(fb)Hz 측정 \(db(measured))dB 해석 \(db(analytic))dB")
            }
            #expect(worst < 1e-9)
        }
    }

    /// 공식에서 바로 나오는 값들(쿡북 필터의 정의): 오차 1e-9 dB 이하.
    ///  peak: f0 에서 정확히 gain dB. low shelf: 직류 gain, 나이퀴스트 0dB. high shelf: 그 반대.
    ///  LPF·HPF: f0 에서 20·log10(Q) dB, 통과 끝(직류·나이퀴스트) 0dB, 막는 끝은 영점. 노치: f0 에서 영점.
    @Test func cookbookAnchorValues() {
        let fs = 48000.0
        func h(_ k: BiquadCoefficients, _ f: Double) -> Double { k.magnitudeDb(at: f, sampleRate: fs) }
        func dc(_ k: BiquadCoefficients) -> Double { (k.b0 + k.b1 + k.b2) / (1 + k.a1 + k.a2) }
        func nyq(_ k: BiquadCoefficients) -> Double { (k.b0 - k.b1 + k.b2) / (1 - k.a1 + k.a2) }
        for g in [-12.0, -3, 2.5, 9] {
            let p = BiquadCoefficients.rbj(.peak, freq: 2500, gainDb: g, q: 2, sampleRate: fs)
            #expect(abs(h(p, 2500) - g) < 1e-9)
            let ls = BiquadCoefficients.rbj(.lowShelf, freq: 200, gainDb: g, q: 0.8, sampleRate: fs)
            #expect(abs(db(abs(dc(ls))) - g) < 1e-9)
            #expect(abs(db(abs(nyq(ls)))) < 1e-9)
            let hs = BiquadCoefficients.rbj(.highShelf, freq: 6000, gainDb: g, q: 0.8, sampleRate: fs)
            #expect(abs(db(abs(dc(hs)))) < 1e-9)
            #expect(abs(db(abs(nyq(hs))) - g) < 1e-9)
        }
        for q in [0.5, 1 / 2.0.squareRoot(), 2.0] {
            let lp = BiquadCoefficients.rbj(.lowPass, freq: 5000, gainDb: 0, q: q, sampleRate: fs)
            #expect(abs(h(lp, 5000) - 20 * log10(q)) < 1e-9)
            #expect(abs(db(abs(dc(lp)))) < 1e-9)
            #expect(abs(nyq(lp)) < 1e-12)
            let hp = BiquadCoefficients.rbj(.highPass, freq: 100, gainDb: 0, q: q, sampleRate: fs)
            #expect(abs(h(hp, 100) - 20 * log10(q)) < 1e-9)
            #expect(abs(db(abs(nyq(hp)))) < 1e-9)
            #expect(abs(dc(hp)) < 1e-12)
        }
        let n = BiquadCoefficients.rbj(.notch, freq: 1000, gainDb: 0, q: 3, sampleRate: fs)
        #expect(n.magnitudeSquared(at: 1000, sampleRate: fs) < 1e-20)
        #expect(abs(db(abs(dc(n)))) < 1e-9 && abs(db(abs(nyq(n)))) < 1e-9)
    }

    /// 처리 경로로 잰 값도 같은 기준을 지킨다: peak 대역의 f0(DFT 빈 중심에 맞춤)에서 gain ± 1e-6 dB.
    @Test func measuredPeakGainAtCentreFrequency() {
        let fs = 48000.0, n = 65536
        let f0 = 375 * fs / Double(n)   // 빈 375 = 274.658…Hz
        for g in [-6.0, 3.0, 12.0] {
            let h = impulseResponse(ParametricEQStage(bands: [EQBand(type: .peak, freqHz: f0, gainDb: g, q: 1)]), sampleRate: fs, n: n)
            #expect(abs(db(dftMagnitude(h, bin: 375)) - g) < 1e-6)
        }
    }

    /// 단위 이득: 0dB peak·0dB 셸프·0dB 헤드룸은 샘플을 바꾸지 않는다.
    /// 오차 범위: Double 에서 정확히 0(A=1 이면 b=a 라 전치 직접형 II 의 상태가 0 으로 남는다),
    /// 24비트로 줄여도(디더 끔) 바이트 동일.
    @Test func unityGainAndZeroDbBandsPassUnchanged() {
        var rng = SystemRandomNumberGenerator()
        let frames = 20000
        let input = (0..<(frames * 2)).map { _ in Double(Int32(truncatingIfNeeded: rng.next() as UInt32) >> 8) * 0x1.0p-23 }
        let stages: [any DSPStage] = [
            ParametricEQStage(bands: [EQBand(type: .peak, freqHz: 1000, gainDb: 0, q: 3),
                                      EQBand(type: .lowShelf, freqHz: 100, gainDb: 0, q: 0.7),
                                      EQBand(type: .highShelf, freqHz: 9000, gainDb: 0, q: 0.7)]),
            HeadroomStage(db: 0),
        ]
        for st in stages {
            st.prepare(sampleRate: 44100, channels: 2)
            var x = input
            x.withUnsafeMutableBufferPointer { st.process($0.baseAddress!, frames: frames, channels: 2) }
            #expect(x == input, "\(st.label)")
        }
        // 처리기 전체(EQ 0dB 대역, 디더 끔, 24비트 출력): 24비트 원본 바이트 그대로
        let proc = DSPProcessor(stages: [ParametricEQStage(bands: [EQBand(type: .peak, freqHz: 1000, gainDb: 0, q: 3)])],
                                sampleRate: 44100, channels: 2, outputBits: 24, dither: false)
        var ints = input.map { Int32(($0 * 0x1.0p23).rounded()) << 8 }
        let original = ints
        ints.withUnsafeMutableBufferPointer { proc.process($0.baseAddress!, frames: frames) }
        #expect(ints == original)
    }

    // MARK: Crossfeed

    /// bs2b 프리셋 값(libbs2b bs2b.h 의 BS2B_*_CLEVEL)
    @Test func crossfeedPresetsMatchLibbs2b() {
        #expect(CrossfeedPreset.default.values! == (700, 4.5))
        #expect(CrossfeedPreset.chuMoy.values! == (700, 6.0))
        #expect(CrossfeedPreset.janMeier.values! == (650, 9.5))
    }

    /// 직류에서: 모노(L=R) 합 이득 = 1(0dB), 건너 채널/제 채널 = −feed dB. 오차 1e-9 dB.
    /// 계수에서 한 번, 처리 경로의 임펄스 응답 합(= 직류 응답)으로 한 번.
    @Test(arguments: [CrossfeedPreset.default, .chuMoy, .janMeier])
    func crossfeedLowFrequencyMonoSumAndFeedLevel(preset: CrossfeedPreset) {
        let (fc, feed) = preset.values!
        for fs in [44100.0, 96000.0] {
            let k = BauerCrossfeedStage.coefficients(cutoffHz: fc, feedDb: feed, sampleRate: fs)
            let directDC = k.gain * (1 - k.gHi), crossDC = k.gain * k.gLo
            #expect(abs(db(directDC + crossDC)) < 1e-9)
            #expect(abs(db(crossDC / directDC) + feed) < 1e-9)

            // 처리 경로: 왼쪽에만 임펄스 → 왼쪽 출력 = 제 채널 경로, 오른쪽 출력 = 건너 채널 경로
            let st = BauerCrossfeedStage(cutoffHz: fc, feedDb: feed, presetLabel: preset.rawValue)
            st.prepare(sampleRate: fs, channels: 2)
            let n = 16384
            var x = [Double](repeating: 0, count: n * 2)
            x[0] = 1
            x.withUnsafeMutableBufferPointer { st.process($0.baseAddress!, frames: n, channels: 2) }
            let hd = stride(from: 0, to: n * 2, by: 2).map { x[$0] }
            let hc = stride(from: 1, to: n * 2, by: 2).map { x[$0] }
            let sd = hd.reduce(0, +), sc = hc.reduce(0, +)
            #expect(abs(db(sd + sc)) < 1e-9, "모노 직류 \(db(sd + sc))dB")
            #expect(abs(db(sc / sd) + feed) < 1e-9)
            // 여러 주파수에서 해석해와 일치(상대 오차 1e-9)
            for f in [20.0, 50, 100, 300, 700, 2000, 8000] {
                let kbin = Int((f * Double(n) / fs).rounded())
                let fb = Double(kbin) * fs / Double(n)
                let a = BauerCrossfeedStage.response(k, at: fb, sampleRate: fs)
                let ad = (a.direct.0 * a.direct.0 + a.direct.1 * a.direct.1).squareRoot()
                let ac = (a.cross.0 * a.cross.0 + a.cross.1 * a.cross.1).squareRoot()
                #expect(abs(dftMagnitude(hd, bin: kbin) - ad) / ad < 1e-9)
                #expect(abs(dftMagnitude(hc, bin: kbin) - ac) / ac < 1e-9)
            }
        }
    }

    /// 모노 원본(1채널)에는 크로스피드가 돌지 않는다(이름에서도 빠진다).
    @Test func crossfeedSkipsMonoSource() {
        let s = DSPSettings(crossfeed: CrossfeedSettings(enabled: true))
        let p = DSPProcessor.make(settings: s, sampleRate: 44100, channels: 1, outputBits: 24)!
        #expect(p.labels.isEmpty)
        #expect(p.notes.contains(where: { $0.contains("2채널에만") }))
        var x: [Int32] = (0..<1000).map { Int32($0 * 1000) << 8 }
        let orig = x
        p.processStagesOnlyCheck(&x)
        #expect(x == orig)
    }

    // MARK: 출력 단(디더·클립)

    /// 디더 끔: 결과는 y·2^(n−1) 을 가장 가까운 정수로(짝수 쪽) 한 것과 정확히 같고, 두 번 돌려도 같다.
    /// 디더 켬(TPDF ±1 LSB): 오차 e = q − y·2^(n−1) 의 평균 ≈ 0(|평균| < 0.005 LSB), 분산 ≈ 1/4 LSB²
    /// (TPDF 1/6 + 반올림 1/12, ±4% 안), |e| < 1.5 LSB.
    @Test func ditherOffIsDeterministicRoundingAndDitherOnHasTPDFStatistics() {
        var rng = SystemRandomNumberGenerator()
        let frames = 500_000
        let src = (0..<frames).map { _ in (Int32(truncatingIfNeeded: rng.next() as UInt32) >> 8) << 8 }   // 24비트 원본
        let g = 0.7
        func run(dither: Bool, seed: UInt64) -> [Int32] {
            let p = DSPProcessor(stages: [GainStage(gain: g)], sampleRate: 48000, channels: 1, outputBits: 16, dither: dither, seed: seed)
            var x = src
            x.withUnsafeMutableBufferPointer { p.process($0.baseAddress!, frames: frames) }
            return x
        }
        let ideal = src.map { Double($0) * 0x1.0p-31 * g * 32768 }
        let off1 = run(dither: false, seed: 1), off2 = run(dither: false, seed: 2)
        #expect(off1 == off2)
        for (q, y) in zip(off1, ideal) where Int64(q >> 16) != Int64(y.rounded(.toNearestOrEven)) {
            Issue.record("디더 끔 반올림이 다름: \(q >> 16) vs \(y)")
            break
        }
        let on = run(dither: true, seed: 12345)
        var sum = 0.0, sum2 = 0.0, maxE = 0.0, differs = 0
        for i in 0..<frames {
            let e = Double(on[i] >> 16) - ideal[i]
            sum += e
            sum2 += e * e
            maxE = max(maxE, abs(e))
            if on[i] != off1[i] { differs += 1 }
        }
        let mean = sum / Double(frames)
        let variance = sum2 / Double(frames) - mean * mean
        #expect(abs(mean) < 0.005, "평균 \(mean)")
        #expect(abs(variance - 0.25) < 0.01, "분산 \(variance)")
        #expect(maxE < 1.5)
        #expect(differs > frames / 4)   // 디더가 실제로 더해졌다
        #expect(on.allSatisfy { $0 & 0xFFFF == 0 })   // 16비트로 줄었다(아래 16비트는 0)
    }

    /// 0dBFS 를 넘은 샘플을 세고, 출력은 정수 범위 끝에서 잘린다.
    @Test func clipCounterCountsSamplesAboveFullScale() {
        let counters = EngineCounters()
        let p = DSPProcessor(stages: [GainStage(gain: 2)], sampleRate: 48000, channels: 1, outputBits: 24, dither: false, counters: counters)
        var x: [Int32] = [Int32.max, Int32.min, 1 << 29, -(1 << 29), (1 << 30) + (1 << 8), 0]
        let expected = x.filter { abs(Double($0) * 0x1.0p-31 * 2) > 1.0 }.count
        x.withUnsafeMutableBufferPointer { p.process($0.baseAddress!, frames: 6) }
        #expect(counters.clippedSamples.load(ordering: .relaxed) == expected)
        #expect(expected == 3)
        #expect(x[0] == Int32((1 << 23) - 1) << 8)   // 최댓값에서 잘림
        #expect(x[1] == Int32.min)
        #expect(x[2] == Int32(1 << 30))
    }

    // MARK: 설정·응답

    @Test func settingsParseValidateAndLabel() throws {
        let s = try DSPSettings.parse([
            "eq": ["enabled": true, "bands": [["type": "peak", "freq_hz": 1000, "gain_db": 3, "q": 1.4],
                                              ["type": "high_pass", "freq_hz": 25]]],
            "headroom": ["enabled": true, "db": -3],
        ] as [String: Any])
        #expect(s.eq.bands.count == 2)
        #expect(abs(s.eq.bands[1].q - 1 / 2.0.squareRoot()) < 1e-15)   // q 기본값
        #expect(s.dither)                                                // 디더 기본 켬
        #expect(s.activeLabels() == ["Parametric EQ", "Headroom −3dB"])
        let c = try DSPSettings.parse(["crossfeed": ["enabled": true, "preset": "jan_meier"]] as [String: Any])
        #expect(c.activeLabels() == ["Crossfeed Jan Meier(650Hz·9.5dB)"])
        let custom = try DSPSettings.parse(["crossfeed": ["enabled": true, "cutoff_hz": 800, "feed_db": 5]] as [String: Any])
        #expect(custom.crossfeed.preset == .custom && custom.crossfeed.effective == (800, 5))
        #expect(throws: (any Error).self) { try DSPSettings.parse(["eq": ["enabeld": true]] as [String: Any]) }      // 오타 키
        #expect(throws: (any Error).self) { try DSPSettings.parse(["headroom": ["enabled": true, "db": 3]] as [String: Any]) }   // 감쇠만
        #expect(throws: (any Error).self) { try DSPSettings.parse(["eq": ["bands": [["type": "bell", "freq_hz": 100]]]] as [String: Any]) }
        #expect(throws: (any Error).self) { try DSPSettings.parse(["crossfeed": ["enabled": true, "preset": "custom", "cutoff_hz": 100]] as [String: Any]) }
        #expect(DSPSettings().activeLabels().isEmpty && !DSPSettings().anyActive)
    }

    @Test func responseAndSuggestedHeadroom() {
        let eq = EQSettings(enabled: true, bands: [EQBand(type: .peak, freqHz: 1000, gainDb: 6, q: 1),
                                                    EQBand(type: .lowShelf, freqHz: 100, gainDb: 3, q: 0.7)])
        let r = DSPAnalysis.response(DSPSettings(eq: eq, headroom: HeadroomSettings(enabled: true, db: -2)),
                                     sampleRate: 48000, freqs: [1000, 10, 20000])
        let k1 = BiquadCoefficients.rbj(.peak, freq: 1000, gainDb: 6, q: 1, sampleRate: 48000)
        let k2 = BiquadCoefficients.rbj(.lowShelf, freq: 100, gainDb: 3, q: 0.7, sampleRate: 48000)
        #expect(abs(r.eqDb[0] - (k1.magnitudeDb(at: 1000, sampleRate: 48000) + k2.magnitudeDb(at: 1000, sampleRate: 48000))) < 1e-9)
        #expect(abs(r.db[0] - r.eqDb[0] + 2) < 1e-12)
        #expect(r.maxEqGainDb >= 6 && r.maxEqGainDb < 6.5)
        #expect(r.suggestedHeadroomDb <= -r.maxEqGainDb && r.suggestedHeadroomDb > -r.maxEqGainDb - 0.1 - 1e-9)
        // 나이퀴스트 이상 대역은 그 레이트에서 건너뛰고 알린다
        let hi = EQSettings(enabled: true, bands: [EQBand(type: .peak, freqHz: 30000, gainDb: 6, q: 1)])
        let r2 = DSPAnalysis.response(DSPSettings(eq: hi), sampleRate: 44100, freqs: [1000])
        #expect(r2.eqDb == [0] && r2.notes.count == 1)
        #expect(DSPAnalysis.suggestedHeadroomDb(EQSettings(), sampleRate: 48000) == 0)
    }

    // MARK: 실시간 교체

    /// IOProc 가 도는 중에 처리기를 수백 번 바꿔 끼워도 깨지지 않고(바로 바꿈·교차 페이드 둘 다), 마지막에 nil 을 끼우면
    /// 바이트 그대로이며, 버릴 것 줄을 비우면 처리기가 하나도 남지 않는다(새지 않음).
    @Test(arguments: [0, 256])
    func swappingProcessorWhileRenderingIsSafe(crossfade: Int) {
        let ring = SampleRing(channels: 2, capacityFrames: 1 << 16)
        let feed = FeedState()
        feed.state = .running
        let r = Renderer(ring: ring, feed: feed, counters: EngineCounters(), encoding: .int32, deviceChannels: 2, prefillFrames: 1,
                         crossfadeFrames: crossfade, warmupFrames: crossfade / 2)
        r.gate = .playing
        let box = SwapBox()
        let stop = box
        let rendered = box
        let t = Thread {
            let src = [Int32](repeating: 1 << 20, count: 512 * 2)
            var out = [UInt8](repeating: 0, count: 512 * 2 * 4)
            while !stop.stop.load(ordering: .relaxed) {
                if ring.availableToWrite >= 512 { src.withUnsafeBufferPointer { _ = ring.write($0.baseAddress!, frames: 512) } }
                out.withUnsafeMutableBytes { p in
                    var abl = AudioBufferList(mNumberBuffers: 1, mBuffers: AudioBuffer(mNumberChannels: 2, mDataByteSize: UInt32(p.count), mData: p.baseAddress!))
                    _ = r.render(&abl)
                }
                rendered.count.wrappingAdd(1, ordering: .relaxed)
            }
            stop.done.store(true, ordering: .releasing)
        }
        t.start()
        var weak: [WeakProcessor] = []
        for i in 0..<300 {
            let s = DSPSettings(eq: EQSettings(enabled: true, bands: [EQBand(type: .peak, freqHz: 1000, gainDb: Double(i % 7), q: 1)]),
                                headroom: HeadroomSettings(enabled: true, db: -1))
            let p = DSPProcessor.make(settings: s, sampleRate: 48000, channels: 2, outputBits: 32)
            weak.append(WeakProcessor(p))
            r.installDSP(p)
            if i % 3 == 0 {   // 사이사이 IOProc 가 돌게 해 가져가고(교차 페이드하고) 버리게 한다
                let c = rendered.count.load(ordering: .relaxed)
                _ = waitFor(1) { rendered.count.load(ordering: .relaxed) > c }
            }
        }
        r.installDSP(nil)
        #expect(!r.dspInstalled)
        let before = rendered.count.load(ordering: .relaxed)
        _ = waitFor(5) { rendered.count.load(ordering: .relaxed) > before + 10 }
        stop.stop.store(true, ordering: .relaxed)
        _ = waitFor(5) { stop.done.load(ordering: .acquiring) }
        // 처리기를 뺀 뒤에는 정수 경로: 값 그대로
        let tail = [Int32](repeating: 1 << 20, count: 64 * 2)
        tail.withUnsafeBufferPointer { _ = ring.write($0.baseAddress!, frames: 64) }
        var out = [Int32](repeating: 0, count: 64 * 2)
        out.withUnsafeMutableBytes { p in
            var abl = AudioBufferList(mNumberBuffers: 1, mBuffers: AudioBuffer(mNumberChannels: 2, mDataByteSize: UInt32(p.count), mData: p.baseAddress!))
            _ = r.render(&abl)
        }
        #expect(rendered.count.load(ordering: .relaxed) > 100)
        #expect(out.allSatisfy { $0 == 1 << 20 })   // 고리 버퍼에 남은 원본 값이 그대로 나온다
        r.drainDSPGarbage()
        #expect(weak.allSatisfy { $0.p == nil })     // 300개 모두 놓였다(제어 쪽이 놓음)
        if crossfade > 0 { #expect(r.counters.dspCrossfadeFrames.load(ordering: .relaxed) > 0) }
    }
}

final class WeakProcessor {
    weak var p: DSPProcessor?
    init(_ p: DSPProcessor?) { self.p = p }
}

final class SwapBox: Sendable {
    let stop = Atomic<Bool>(false)
    let done = Atomic<Bool>(false)
    let count = Atomic<Int>(0)
}

private extension DSPProcessor {
    /// 시험용: Int32 원본을 Double 로 바꿔 단계들만 돌린 뒤 다시 Int32(정확히 되돌아오는지 보려고)
    func processStagesOnlyCheck(_ x: inout [Int32]) {
        var d = x.map { Double($0) * 0x1.0p-31 }
        d.withUnsafeMutableBufferPointer { processStagesOnly($0.baseAddress!, frames: $0.count / channels) }
        x = d.map { Int32(($0 * 0x1.0p31).rounded()) }
    }
}
