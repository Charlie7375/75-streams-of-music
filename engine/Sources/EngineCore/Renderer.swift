import Foundation
import CoreAudio
import Synchronization

/// 페이드 곡선(올린 코사인 반쪽). 시험이 같은 값을 다시 셈할 수 있게 공개한다.
public enum FadeCurve {
    /// n 프레임 페이드 인의 k 번째(0부터) 프레임 이득: 0.5 − 0.5·cos(π·(k+1)/n). 마지막 프레임(k = n−1)이 정확히 1.
    /// 페이드 아웃은 1 − 이 값(마지막 프레임이 정확히 0). 교차 페이드는 새것에 이 값, 옛것에 1 − 이 값(합이 1).
    @inline(__always)
    public static func fadeIn(_ k: Int, of n: Int) -> Double {
        if k + 1 >= n { return 1 }
        return 0.5 - 0.5 * cos(Double.pi * Double(k + 1) / Double(n))
    }

    /// 소리 처리가 없는(정수) 길의 페이드: 왼쪽 정렬 x 에 g 를 곱해 bits 비트로 반올림(짝수 쪽)한 값. 디더 없음.
    @inline(__always)
    public static func apply(_ x: Int32, gain g: Double, bits: Int) -> Int32 {
        let shift = 32 - bits
        let unit = Double(sign: .plus, exponent: shift, significand: 1)
        let v = (Double(x) * g / unit).rounded(.toNearestOrEven)
        return Int32(truncatingIfNeeded: Int64(v) << Int64(shift))
    }
}

/// IOProc 안에서 도는 렌더러. 고리 버퍼에서 샘플을 꺼내 장치 버퍼(가상 형식)에 쓴다.
///
/// 실시간 규칙: 할당·파일 입출력·대기 잠금·해제(free) 없음. 잠금은 «되면 잡고 안 되면 무음»(trylock)만 쓴다.
/// 진짜 장치(CoreAudio IOProc)와 가짜 장치(시험·verify)가 이 같은 render() 를 부른다.
///
/// 소리를 바꾸는 일은 넷뿐이고, 넷 다 없으면 샘플은 정수 그대로 장치 형식으로 간다(비트 그대로):
///  1. 소리 처리기(DSPProcessor) — 끼워져 있을 때만. 바꿔 끼울 때는 옛것·새것을 함께 돌려 교차 페이드한다
///     (필터 상태가 있는 새 처리기는 먼저 warmupFrames 동안 소리 없이 돌려 상태를 데운다).
///  2. 페이드 — 제어 쪽이 명령(fadeOutAndMute·resumeAudio)을 보낼 때만(사용자 조작 앞뒤). 저절로 넘어가는
///     곡 경계(틈 없는 이음)·대기열 끝·레이트 전환에는 명령이 없어 페이드도 없다.
///  3. 입력 장치 길의 다시 채움(rebufferOnUnderrun) — 고리 버퍼가 마르기 직전에 남은 샘플을 짧게 줄여 끄고,
///     다시 차면 짧게 키운다.
///  4. 곡 이득(음량 맞추기) — 고리 버퍼가 프레임마다 싣고 온 배율이 1 이 아닐 때만. Double 로 곱해 소리 처리 앞에 두고
///     디더로 줄인다. 곡의 첫 프레임부터 정확히 걸리고, 이득이 1 인 곡은 비트 그대로다.
public final class Renderer: @unchecked Sendable {
    public enum Gate: Int, Sendable {
        case silent = 0     // 무음만, 고리 버퍼를 건드리지 않음(제어 쪽이 비우는 중)
        case buffering = 1  // 미리 채움이 찰 때까지 무음
        case playing = 2
    }

    public enum TruncateOutcome: Equatable, Sendable {
        case done
        /// IOProc 가 이미 그 자리를 넘어 읽었다(버리려던 샘플이 장치로 나가기 시작함)
        case tooLate(readPosition: Int)
    }

    public let ring: SampleRing
    public let feed: FeedState
    public let counters: EngineCounters
    public let encoding: SampleEncoding
    public let deviceChannels: Int
    public let sourceChannels: Int
    public let prefillFrames: Int
    /// 처리·페이드 뒤 줄이는 비트(장치 정수 깊이, float32 장치면 물리 정수 깊이·최대 24)
    public let quantBits: Int
    /// 사용자 조작 페이드 길이(프레임). 0 이면 페이드 없이 바로 끊는다.
    public let fadeFrames: Int
    /// 소리 처리기 교차 페이드 길이(프레임). 0 이면 바로 바꾼다.
    public let crossfadeFrames: Int
    /// 필터 상태가 있는 새 처리기를 소리 없이 먼저 돌리는 길이(프레임)
    public let warmupFrames: Int
    /// 고리 버퍼가 마르면 다시 채울 때까지 기다린다(입력 장치 길)
    public let rebufferOnUnderrun: Bool
    /// 처리기가 없을 때도 quantBits 로 반올림한다(입력 장치 길: float 입력을 장치 비트로 — 정수로 온 값은 그대로)
    public let roundToBits: Bool

    public enum FadeOutResult: Sendable {
        /// IO 가 돌지 않아 기다리지 않음(다음 콜백에서 무음으로 둠)
        case notRunning
        /// 들리던 소리를 줄여 끔
        case faded
        /// 들리는 소리가 없어 바로 무음으로 둠
        case mutedSilently
        /// 정해진 시간 안에 IOProc 가 마치지 않음
        case timedOut
    }

    private let gateRaw = Atomic<Int>(Gate.silent.rawValue)
    /// 제어 쪽이 고리 버퍼를 비우거나 자를 때 잡는 잠금. IOProc 는 withLockIfAvailable 로만 잡는다.
    let consumeLock = Mutex<Int>(0)
    /// 소리 처리기 자리(없으면 비트 그대로)
    let dspSlot = DSPSlot()
    /// 고리 버퍼 자르기 요청: 목표 위치(-1 = 없음)와 결과(0 미정, 1 됨, 2 늦음)
    private let truncTarget = Atomic<Int>(-1)
    private let truncResult = Atomic<Int>(0)
    /// 페이드 명령: (번호 << 3) | 종류(1 줄여 끄기, 2 키우기, 3 바로 켜기). 제어 쪽이 쓰고 IOProc 가 읽는다.
    private let fadeCmd = Atomic<Int>(0)
    /// IOProc 가 마친 명령: (번호 << 1) | (실제로 줄여 껐으면 1)
    private let fadeAck = Atomic<Int>(0)
    /// 출력 시계 도장(입력 장치 길의 드리프트 셈용): 콜백 첫머리의 읽기 위치와 시각. seqlock(짝수 = 안정).
    private let stampSeq = Atomic<Int>(0)
    private let stampFrames = Atomic<Int>(0)
    private let stampTime = Atomic<Int>(0)
    private var cmdSeq = 0   // 제어 쪽만
    /// 다시 채움(입력 장치 길) 횟수
    public let rebuffers = Atomic<Int>(0)
    /// 시험·기록용: 마지막 페이드 아웃·인이 시작된 고리 버퍼 읽기 위치(-1 = 없음)
    public let lastFadeOutStart = Atomic<Int>(-1)
    public let lastFadeInStart = Atomic<Int>(-1)

    // 아래는 IOProc 스레드만 읽고 쓴다(IO 가 멈춘 뒤에는 아무도 쓰지 않는다).
    private var seenSeq = 0
    private var muted = false
    private var gain: Double = 1
    private var fadeKind = 0          // 0 없음, 1 키움, 2 줄임
    private var fadeFrom: Double = 1
    private var fadePos = 0
    private var fadeLen = 0
    private var fadeOutAckSeq = 0
    private var fadeOutForRebuffer = false
    private var fadeInOnPlay = false
    private var current: Unmanaged<DSPProcessor>?
    private var transActive = false
    private var tNew: Unmanaged<DSPProcessor>?
    private var warmLeft = 0
    private var xPos = 0
    private var xLen = 0
    private var quantizer: Quantizer
    private let overflow: UnsafeMutablePointer<Int>   // «버릴 것» 줄이 가득할 때 잠시 붙잡아 둘 자리
    private var overflowCount = 0
    private let overflowCap = 8

    private let maxChunk = 4096
    private let channelMap: UnsafeMutablePointer<Int>   // 장치 채널 → 원본 채널(-1 = 무음)
    private let scratch: UnsafeMutablePointer<Int32>
    private let dA: UnsafeMutablePointer<Double>
    private let dB: UnsafeMutablePointer<Double>

    public init(ring: SampleRing, feed: FeedState, counters: EngineCounters, encoding: SampleEncoding,
                deviceChannels: Int, prefillFrames: Int, quantBits: Int? = nil, fadeFrames: Int = 0,
                crossfadeFrames: Int = 0, warmupFrames: Int = 0, rebufferOnUnderrun: Bool = false,
                roundToBits: Bool = false) {
        self.ring = ring
        self.feed = feed
        self.counters = counters
        self.encoding = encoding
        self.deviceChannels = deviceChannels
        self.sourceChannels = ring.channels
        self.prefillFrames = prefillFrames
        let qb = quantBits ?? encoding.exactBits
        self.quantBits = qb
        self.fadeFrames = max(0, fadeFrames)
        self.crossfadeFrames = max(0, crossfadeFrames)
        self.warmupFrames = max(0, warmupFrames)
        self.rebufferOnUnderrun = rebufferOnUnderrun
        self.roundToBits = roundToBits
        quantizer = Quantizer(bits: qb)
        channelMap = .allocate(capacity: max(deviceChannels, 1))
        for d in 0..<deviceChannels {
            if ring.channels == 1 {
                channelMap[d] = d < 2 ? 0 : -1      // 모노 원본은 앞 두 채널에 같은 값
            } else {
                channelMap[d] = d < ring.channels ? d : -1
            }
        }
        scratch = .allocate(capacity: maxChunk * ring.channels)
        dA = .allocate(capacity: maxChunk * ring.channels)
        dB = .allocate(capacity: maxChunk * ring.channels)
        overflow = .allocate(capacity: overflowCap)
    }

    deinit {
        current?.release()
        tNew?.release()
        for i in 0..<overflowCount {
            if let raw = UnsafeRawPointer(bitPattern: overflow[i]) { Unmanaged<DSPProcessor>.fromOpaque(raw).release() }
        }
        overflow.deallocate()
        channelMap.deallocate()
        scratch.deallocate()
        dA.deallocate()
        dB.deallocate()
    }

    public var gate: Gate {
        get { Gate(rawValue: gateRaw.load(ordering: .acquiring)) ?? .silent }
        set { gateRaw.store(newValue.rawValue, ordering: .releasing) }
    }

    // MARK: - 제어 쪽

    /// 소리 처리기를 바꿔 끼운다(nil = 처리 없음, 비트 그대로). 제어 쪽에서만. IO 가 도는 중에도 된다 —
    /// 소리가 나는 중이면 IOProc 가 교차 페이드로 바꾸고, 아니면 바로 바꾼다.
    public func installDSP(_ p: DSPProcessor?) { dspSlot.publish(p) }
    /// 마지막으로 끼우라고 한 것이 처리기였나
    public var dspInstalled: Bool { dspSlot.lastPublishedActive }
    /// IOProc 가 다 쓴 처리기를 놓는다(제어 쪽에서 가끔).
    func drainDSPGarbage() { dspSlot.drain() }

    /// 소리를 짧게 줄여 끈 뒤 무음으로 둔다(페이드 아웃). IO 가 돌고 있으면 IOProc 가 마칠 때까지 기다리고 마쳤으면 true.
    /// 들리는 소리가 없으면(무음·버퍼링·고리 버퍼 빔) IOProc 는 곧바로 무음으로 둔다. 무음은 resumeAudio 가 푼다.
    @discardableResult
    public func fadeOutAndMute(ioRunning: Bool, timeout: TimeInterval) -> FadeOutResult {
        cmdSeq += 1
        let seq = cmdSeq
        fadeCmd.store(seq << 3 | 1, ordering: .sequentiallyConsistent)
        guard ioRunning else { return .notRunning }
        guard waitUntil(timeout: timeout, interval: 0.0003, { fadeAck.load(ordering: .sequentiallyConsistent) >> 1 >= seq }) != nil else {
            return .timedOut
        }
        return fadeAck.load(ordering: .sequentiallyConsistent) & 1 == 1 ? .faded : .mutedSilently
    }

    /// 무음을 풀고 다시 소리를 낸다. fade 면 다음 음원 프레임부터 0 에서 짧게 키운다(페이드 인 —
    /// 줄이던 중이면 그 자리 이득에서). fade 가 아니면 바로 원래 크기로.
    public func resumeAudio(fade: Bool) {
        cmdSeq += 1
        fadeCmd.store(cmdSeq << 3 | (fade ? 2 : 3), ordering: .sequentiallyConsistent)
    }

    /// 마지막 출력 시계 도장(재생 중인 콜백 첫머리의 고리 버퍼 읽기 위치와 그 시각). 없으면 nil.
    public func outputClock() -> (frames: Int, time: Double)? {
        for _ in 0..<4 {
            let a = stampSeq.load(ordering: .acquiring)
            if a == 0 || a & 1 == 1 { if a == 0 { return nil }; continue }
            let f = stampFrames.load(ordering: .acquiring)
            let t = stampTime.load(ordering: .acquiring)
            if stampSeq.load(ordering: .acquiring) == a {
                return (f, Double(bitPattern: UInt64(bitPattern: Int64(t))))
            }
        }
        return nil
    }

    /// 가짜 장치의 오프라인(실시간 아님) 펌프가 콜백 전에 묻는다: 지금 부르면 언더런 없이 채울 수 있나.
    public func offlineReady(frames: Int) -> Bool {
        switch gate {
        case .silent: return true
        case .buffering: return ring.availableToRead >= prefillFrames || !feed.producing
        case .playing: return ring.availableToRead >= frames || !feed.producing
        }
    }

    /// 고리 버퍼의 쓰기 위치를 pos 로 되돌린다(그 뒤 샘플을 버린다). 생산자가 서 있을 때 제어 쪽에서만 부른다.
    ///
    /// 경쟁 없이 판단하려고 결정은 소비 잠금 안에서 내린다: IO 가 돌면 IOProc 가 다음 콜백 첫머리에서
    /// (잠금 안에서) 처리하고, 정해진 시간 안에 처리되지 않으면 제어 쪽이 잠금을 잡고 직접 처리한다.
    /// 제어 쪽이 잠금을 잡는 동안 IOProc 는 trylock 에 실패해 그 콜백을 무음으로 채우므로, IO 가 도는 동안에는
    /// 되도록 IOProc 가 처리하게 둔다.
    func truncateRing(to pos: Int, ioRunning: Bool, timeout: TimeInterval = 0.3) -> TruncateOutcome {
        truncResult.store(0, ordering: .sequentiallyConsistent)
        truncTarget.store(pos, ordering: .sequentiallyConsistent)
        if ioRunning {
            _ = waitUntil(timeout: timeout, interval: 0.0002) { truncResult.load(ordering: .sequentiallyConsistent) != 0 }
        }
        if truncResult.load(ordering: .sequentiallyConsistent) == 0 {
            consumeLock.withLock { _ in serviceTruncateLocked() }
        }
        return truncResult.load(ordering: .sequentiallyConsistent) == 1 ? .done : .tooLate(readPosition: ring.framesRead)
    }

    /// 소비 잠금을 쥔 쪽(IOProc 또는 제어)만 부른다.
    @inline(__always)
    private func serviceTruncateLocked() {
        guard truncTarget.load(ordering: .sequentiallyConsistent) >= 0 else { return }
        let t = truncTarget.exchange(-1, ordering: .sequentiallyConsistent)
        guard t >= 0 else { return }
        truncResult.store(ring.truncateWrite(to: t) ? 1 : 2, ordering: .sequentiallyConsistent)
    }

    // MARK: - IOProc

    /// 장치 버퍼 목록을 채운다. 돌려주는 값은 음원 프레임 수(앞쪽부터 채우고 나머지는 무음).
    /// time: 이 버퍼 첫 프레임이 나갈 시각(MonoClock 초). 없으면 지금 시각을 쓴다(입력 장치 길의 드리프트 셈에만 쓰임).
    @discardableResult
    public func render(_ abl: UnsafeMutablePointer<AudioBufferList>, time: Double? = nil) -> Int {
        let buffers = UnsafeMutableAudioBufferListPointer(abl)
        guard buffers.count > 0 else { return 0 }
        let bps = encoding.bytesPerSample
        let ch0 = Int(buffers[0].mNumberChannels)
        guard ch0 > 0 else { return 0 }
        let frames = Int(buffers[0].mDataByteSize) / (ch0 * bps)
        var done = 0

        pollCommands()
        adoptDSPRequest()

        var g = gateRaw.load(ordering: .acquiring)
        if g == Gate.buffering.rawValue {
            if ring.availableToRead >= prefillFrames || !feed.producing {
                if gateRaw.compareExchange(expected: Gate.buffering.rawValue, desired: Gate.playing.rawValue,
                                           ordering: .acquiringAndReleasing).exchanged {
                    g = Gate.playing.rawValue
                    if fadeInOnPlay {
                        fadeInOnPlay = false
                        beginFadeIn(from: 0)
                    }
                }
            }
        }

        if g == Gate.playing.rawValue && !muted {
            let sq = stampSeq.load(ordering: .relaxed)
            stampSeq.store(sq | 1, ordering: .releasing)
            stampFrames.store(ring.framesRead, ordering: .releasing)
            stampTime.store(Int(Int64(bitPattern: (time ?? MonoClock.now()).bitPattern)), ordering: .releasing)
            stampSeq.store((sq | 1) + 1, ordering: .releasing)
        }

        var countedAsPlaying = false
        var starved = false
        consumeLock.withLockIfAvailable { _ in
            serviceTruncateLocked()
            guard g == Gate.playing.rawValue, gateRaw.load(ordering: .acquiring) == Gate.playing.rawValue else { return }
            guard !muted else { return }
            countedAsPlaying = true
            if rebufferOnUnderrun && fadeKind != 2 {
                let avail = ring.availableToRead
                if avail < frames + fadeFrames {
                    // 곧 마른다(이번 콜백 뒤 페이드 길이만큼도 남지 않음): 남은 샘플을 짧게 줄여 끄고
                    // 다시 채울 때까지 기다린다. 페이드가 없으면 남은 것을 내보낸 뒤 기다린다.
                    if avail == 0 {
                        starved = true
                        enterRebuffer()
                        return
                    }
                    if fadeFrames > 0 {
                        starved = true
                        fadeOutForRebuffer = true
                        fadeFrom = gain
                        fadeKind = 2
                        fadePos = 0
                        fadeLen = min(avail, fadeFrames)
                    }
                }
            }
            while done < frames {
                var want = min(maxChunk, frames - done)
                if fadeKind != 0 { want = min(want, fadeLen - fadePos) }
                if transActive { want = min(want, warmLeft > 0 ? warmLeft : xLen - xPos) }
                let pos = ring.framesRead
                let (got, trackGain, gainEdge) = ring.readRun(into: scratch, frames: want)
                if got == 0 {
                    if fadeKind == 2 { finishFade() } else { starved = true }
                    break
                }
                if fadeKind == 1 && fadePos == 0 { lastFadeInStart.store(pos, ordering: .relaxed) }
                processChunk(got, trackGain: trackGain)
                writeInt(frames: got, at: done, buffers)
                done += got
                if muted || gateRaw.load(ordering: .relaxed) != Gate.playing.rawValue { break }
                if got < want && !gainEdge {      // 곡 이득이 바뀌는 자리면 모자란 것이 아니다: 이어 읽는다
                    if fadeKind == 2 { finishFade() } else { starved = true }
                    break
                }
            }
            if rebufferOnUnderrun && starved && gateRaw.load(ordering: .relaxed) == Gate.playing.rawValue {
                enterRebuffer()
            }
        }
        if countedAsPlaying && starved && done < frames && feed.producing {
            counters.underruns.wrappingAdd(1, ordering: .relaxed)
            counters.underrunFrames.wrappingAdd(frames - done, ordering: .relaxed)
        }

        if done < frames { zeroFill(from: done, to: frames, buffers) }
        counters.framesOut.wrappingAdd(frames, ordering: .relaxed)
        counters.audioFramesOut.wrappingAdd(done, ordering: .relaxed)
        counters.callbacks.wrappingAdd(1, ordering: .relaxed)
        return done
    }

    @inline(__always)
    private func pollCommands() {
        let c = fadeCmd.load(ordering: .acquiring)
        let seq = c >> 3
        guard seq != seenSeq else { return }
        seenSeq = seq
        switch c & 7 {
        case 1:
            let audible = !muted && fadeFrames > 0 && gateRaw.load(ordering: .acquiring) == Gate.playing.rawValue
                && ring.availableToRead > 0
            if audible {
                fadeOutForRebuffer = false
                fadeFrom = gain
                fadeKind = 2
                fadePos = 0
                fadeLen = fadeFrames
                fadeOutAckSeq = seq
                lastFadeOutStart.store(ring.framesRead, ordering: .relaxed)
            } else {
                muted = true
                gain = 0
                fadeKind = 0
                fadeInOnPlay = false
                fadeAck.store(seq << 1, ordering: .sequentiallyConsistent)
            }
        case 2:
            let from = (!muted && fadeKind == 2) ? gain : 0
            muted = false
            fadeInOnPlay = false
            beginFadeIn(from: from)
            fadeAck.store(seq << 1, ordering: .sequentiallyConsistent)
        case 3:
            muted = false
            fadeKind = 0
            gain = 1
            fadeInOnPlay = false
            fadeAck.store(seq << 1, ordering: .sequentiallyConsistent)
        default:
            break
        }
    }

    @inline(__always)
    private func beginFadeIn(from: Double) {
        if fadeFrames > 0 && from < 1 {
            fadeKind = 1
            fadeFrom = from
            fadePos = 0
            fadeLen = fadeFrames
            gain = from
        } else {
            fadeKind = 0
            gain = 1
        }
    }

    @inline(__always)
    private func enterRebuffer() {
        if gateRaw.compareExchange(expected: Gate.playing.rawValue, desired: Gate.buffering.rawValue,
                                   ordering: .acquiringAndReleasing).exchanged {
            rebuffers.wrappingAdd(1, ordering: .relaxed)
        }
        if fadeFrames > 0 {
            gain = 0
            fadeInOnPlay = true
        }
    }

    @inline(__always)
    private func finishFade() {
        if fadeKind == 1 {
            gain = 1
            fadeKind = 0
        } else if fadeKind == 2 {
            gain = 0
            fadeKind = 0
            if fadeOutForRebuffer {
                fadeOutForRebuffer = false
                enterRebuffer()
            } else {
                muted = true
                fadeAck.store(fadeOutAckSeq << 1 | 1, ordering: .sequentiallyConsistent)
            }
        }
    }

    @inline(__always)
    private func fadeGain(_ k: Int) -> Double {
        let c = FadeCurve.fadeIn(k, of: fadeLen)
        return fadeKind == 1 ? fadeFrom + (1 - fadeFrom) * c : fadeFrom * (1 - c)
    }

    @inline(__always)
    private func advanceFade(_ n: Int) {
        fadePos += n
        gain = fadeGain(fadePos - 1)
        counters.fadedFrames.wrappingAdd(n, ordering: .relaxed)
        if fadePos >= fadeLen { finishFade() }
    }

    @inline(__always)
    private func adoptDSPRequest() {
        guard !transActive, let req = dspSlot.take() else { return }
        var newP: Unmanaged<DSPProcessor>?
        if case .processor(let u) = req { newP = u }
        if newP == nil && current == nil { return }
        let audible = crossfadeFrames > 0 && !muted && gateRaw.load(ordering: .acquiring) == Gate.playing.rawValue
            && ring.availableToRead > 0 && (gain > 0 || fadeKind == 1)
        if audible {
            transActive = true
            tNew = newP
            let warm = newP.map { $0._withUnsafeGuaranteedRef { $0.hasState } } ?? false
            warmLeft = warm ? warmupFrames : 0
            xPos = 0
            xLen = crossfadeFrames
        } else {
            if let c = current { dispose(c) }
            current = newP
        }
    }

    @inline(__always)
    private func finishTransition() {
        if let c = current { dispose(c) }
        current = tNew
        tNew = nil
        transActive = false
    }

    /// 다 쓴 처리기를 제어 쪽에 넘긴다(여기서 놓지 않는다).
    @inline(__always)
    private func dispose(_ u: Unmanaged<DSPProcessor>) {
        while overflowCount > 0, let raw = UnsafeRawPointer(bitPattern: overflow[overflowCount - 1]),
              dspSlot.discard(Unmanaged<DSPProcessor>.fromOpaque(raw)) {
            overflowCount -= 1
        }
        if dspSlot.discard(u) { return }
        if overflowCount < overflowCap {
            overflow[overflowCount] = Int(bitPattern: u.toOpaque())
            overflowCount += 1
        }
        // 그래도 자리가 없으면 놓지 않고 버린다(새는 쪽이 안전 — 실제로는 줄이 64칸이라 일어나지 않는다)
    }

    /// scratch 의 n 프레임을 제자리에서 처리한다(곡 이득·소리 처리·교차 페이드·페이드). 아무 일도 없으면 손대지 않는다.
    @inline(__always)
    private func processChunk(_ n: Int, trackGain: Double) {
        let ch = sourceChannels
        let fading = fadeKind != 0
        let gained = trackGain != 1
        if !transActive && current == nil && !gained {
            guard fading else {
                if roundToBits {
                    for i in 0..<(n * ch) { scratch[i] = FadeCurve.apply(scratch[i], gain: 1, bits: quantBits) }
                }
                return                          // 비트 그대로
            }
            for f in 0..<n {
                let g = fadeGain(fadePos + f)
                for c in 0..<ch {
                    let i = f * ch + c
                    scratch[i] = FadeCurve.apply(scratch[i], gain: g, bits: quantBits)
                }
            }
            advanceFade(n)
            return
        }
        let count = n * ch
        for i in 0..<count { dA[i] = Double(scratch[i]) * 0x1.0p-31 }
        if gained { for i in 0..<count { dA[i] *= trackGain } }
        let dither: Bool
        if transActive {
            dB.update(from: dA, count: count)
            if let o = current { o._withUnsafeGuaranteedRef { $0.processStagesOnly(dA, frames: n) } }
            if let w = tNew { w._withUnsafeGuaranteedRef { $0.processStagesOnly(dB, frames: n) } }
            if warmLeft > 0 {
                // 데우는 동안 소리는 옛것 그대로(옛것도 곡 이득도 없으면 디더도 없이 → 값 그대로)
                dither = current.map { $0._withUnsafeGuaranteedRef { $0.dither } } ?? gained
            } else {
                dither = (tNew ?? current).map { $0._withUnsafeGuaranteedRef { $0.dither } } ?? false
            }
            if warmLeft > 0 {
                warmLeft -= n          // 새것은 소리 없이 돈다(상태 데우기)
            } else {
                for f in 0..<n {
                    let w = FadeCurve.fadeIn(xPos + f, of: xLen)
                    for c in 0..<ch {
                        let i = f * ch + c
                        dA[i] = dA[i] * (1 - w) + dB[i] * w
                    }
                }
                xPos += n
                counters.dspCrossfadeFrames.wrappingAdd(n, ordering: .relaxed)
                if xPos >= xLen { finishTransition() }
            }
        } else if let cur = current {
            cur._withUnsafeGuaranteedRef { $0.processStagesOnly(dA, frames: n) }
            dither = cur._withUnsafeGuaranteedRef { $0.dither }
        } else {
            dither = true              // 곡 이득만 걸렸다
        }
        if fading {
            for f in 0..<n {
                let g = fadeGain(fadePos + f)
                for c in 0..<ch { dA[f * ch + c] *= g }
            }
            advanceFade(n)
        }
        var clipped = 0
        for i in 0..<count { scratch[i] = quantizer.quantize(dA[i], dither: dither, clipped: &clipped) }
        if clipped > 0 { counters.clippedSamples.wrappingAdd(clipped, ordering: .relaxed) }
    }

    @inline(__always)
    private func writeInt(frames n: Int, at offset: Int, _ buffers: UnsafeMutableAudioBufferListPointer) {
        let bps = encoding.bytesPerSample
        let enc = encoding
        var devCh = 0
        for b in buffers {
            let ch = Int(b.mNumberChannels)
            guard let base = b.mData else { devCh += ch; continue }
            let frameBytes = ch * bps
            for f in 0..<n {
                let src = scratch + f * sourceChannels
                let dst = base + (offset + f) * frameBytes
                for c in 0..<ch {
                    let s = channelMap[devCh + c]
                    storeSample(s >= 0 ? src[s] : 0, enc, dst + c * bps)
                }
            }
            devCh += ch
        }
    }

    @inline(__always)
    private func zeroFill(from start: Int, to end: Int, _ buffers: UnsafeMutableAudioBufferListPointer) {
        let bps = encoding.bytesPerSample
        for b in buffers {
            let ch = Int(b.mNumberChannels)
            guard let base = b.mData, end > start else { continue }
            // 정수 0 과 float 0.0 은 모두 바이트 0
            memset(base + start * ch * bps, 0, (end - start) * ch * bps)
        }
    }
}
