import Foundation
import Synchronization

/// 재생 대기열(파일 경로 목록). 제어 스레드와 디코드 스레드가 함께 읽는다.
/// generation 은 목록이 바뀔 때마다 1 씩 는다 — 디코드 스레드가 «다음 곡을 고르는 사이에 목록이 바뀌었나»를 안다.
public final class PlayQueue: Sendable {
    private let items = Mutex<(list: [String], gen: Int)>(([], 0))
    public init() {}
    public var all: [String] { items.withLock { $0.list } }
    public var count: Int { items.withLock { $0.list.count } }
    public var generation: Int { items.withLock { $0.gen } }
    public func path(at i: Int) -> String? { items.withLock { i >= 0 && i < $0.list.count ? $0.list[i] : nil } }
    public func replace(_ xs: [String]) { items.withLock { $0.list = xs; $0.gen += 1 } }
    public func append(_ x: String) { items.withLock { $0.list.append(x); $0.gen += 1 } }
    /// index 번 곡까지는 두고 그 뒤를 xs 로 바꾼다.
    public func replaceTail(after index: Int, with xs: [String]) {
        items.withLock {
            let keep = max(0, min(index + 1, $0.list.count))
            $0.list = Array($0.list.prefix(keep)) + xs
            $0.gen += 1
        }
    }
}

/// 고리 버퍼 안에서 곡이 시작하는 자리. status 가 «지금 들리는 곡과 위치»를 셈할 때 쓴다.
public struct TrackMarker: Sendable {
    public var queueIndex: Int
    public var source: SourceFormat
    /// 이 곡의 첫 프레임이 들어간 고리 버퍼 절대 위치
    public var ringStart: Int
    /// 그 프레임이 곡 안에서 몇 번째인가(출력 레이트 기준, 탐색 뒤면 0 이 아님)
    public var startFrame: Int
    public var outputRate: Double
    public var resampled: Bool
    public var resamplerNote: String
}

public final class MarkerLog: Sendable {
    private let list = Mutex<[TrackMarker]>([])
    public init() {}
    public func append(_ m: TrackMarker) { list.withLock { $0.append(m) } }
    public func reset() { list.withLock { $0.removeAll() } }
    public var all: [TrackMarker] { list.withLock { $0 } }
    /// 고리 버퍼 읽기 위치 pos 에서 들리는 곡
    public func current(at pos: Int) -> TrackMarker? {
        list.withLock { xs in xs.last(where: { $0.ringStart <= pos }) ?? xs.first }
    }
    /// m 바로 다음에 들어간 곡
    func next(after m: TrackMarker) -> TrackMarker? {
        list.withLock { xs in
            guard let i = xs.lastIndex(where: { $0.ringStart == m.ringStart && $0.queueIndex == m.queueIndex }),
                  i + 1 < xs.count else { return nil }
            return xs[i + 1]
        }
    }
    /// 고리 버퍼 위치 pos 부터 시작하는 곡 표시를 지운다(그 샘플을 버렸을 때).
    func truncate(from pos: Int) { list.withLock { $0.removeAll { $0.ringStart >= pos } } }
}

public struct SkippedTrack: Codable, Sendable {
    public var index: Int
    public var path: String
    public var reason: String
}

/// 디코드 스레드. 대기열을 따라 곡을 풀어 고리 버퍼에 넣는다.
///
/// 다음 곡이 지금 장치 설정(레이트·채널)과 맞으면 같은 고리 버퍼에 샘플 단위로 이어 넣는다(틈 없는 재생).
/// 맞지 않으면 넣기를 멈추고 `awaitingReconfigure` 로 알린다 → Player 가 앞 곡을 다 내보낸 뒤 장치를 다시 맞춘다.
///
/// 세우기(park): 제어 쪽이 «지금 고리 버퍼와 곡 표시를 얼린 채» 무언가를 따질 때(replace_next) 쓴다.
/// 디코드 스레드는 안전한 자리 — 한 덩어리를 다 넣은 뒤, 고리 버퍼 자리를 기다리는 동안, 다음 곡을 고르기 전 —
/// 에서만 선다. 서 있는 동안 지역 상태(디코더·덜 넣은 덩어리)를 그대로 쥐고 있으므로, 다시 풀면 샘플 하나 잃지 않고 잇는다.
final class Producer: @unchecked Sendable {
    enum Start {
        case track(TrackDecoder, index: Int, startFrame: Int)
        case after(index: Int)   // index 번 곡 뒤부터 이어 가기(대기열 끝에 곡이 더해졌거나 다음 곡들을 바꿨을 때)
    }

    let ring: SampleRing
    let feed: FeedState
    let markers: MarkerLog
    let queue: PlayQueue
    let caps: DeviceCapabilities
    let deviceRate: Double
    let chunk: Int
    let start: Start
    let preferNonMixable: Bool

    private let cancelFlag = Atomic<Bool>(false)
    private let holdFlag = Atomic<Bool>(false)
    private let parkedFlag = Atomic<Bool>(false)
    private let exitedFlag = Atomic<Bool>(false)
    private let done = DispatchSemaphore(value: 0)
    private var joined = false
    private let resultLock = Mutex<(pending: Int?, skipped: [SkippedTrack], error: String?, lastIndex: Int)>((nil, [], nil, -1))

    init(ring: SampleRing, feed: FeedState, markers: MarkerLog, queue: PlayQueue, caps: DeviceCapabilities,
         deviceRate: Double, chunk: Int, start: Start, preferNonMixable: Bool = true) {
        self.ring = ring
        self.feed = feed
        self.markers = markers
        self.queue = queue
        self.caps = caps
        self.deviceRate = deviceRate
        self.chunk = chunk
        self.start = start
        self.preferNonMixable = preferNonMixable
    }

    var pendingIndex: Int? { resultLock.withLock { $0.pending } }
    var skipped: [SkippedTrack] { resultLock.withLock { $0.skipped } }
    var lastError: String? { resultLock.withLock { $0.error } }
    /// 마지막으로 고리 버퍼에 넣은 곡 번호
    var lastIndex: Int { resultLock.withLock { $0.lastIndex } }
    /// 스레드가 끝났나(대기열 끝·레이트 다른 곡·취소)
    var exited: Bool { exitedFlag.load(ordering: .acquiring) }

    func launch() {
        feed.state = .running
        // 첫 곡 표시는 스레드를 띄우기 전에 넣는다 → 곧바로 부른 status 도 곡을 안다
        if case let .track(d, i, sf) = start { begin(d, index: i, startFrame: sf) }
        let t = Thread { [self] in
            run()
            exitedFlag.store(true, ordering: .releasing)
            done.signal()
        }
        t.qualityOfService = .userInitiated
        t.name = "deskengine-decode"
        t.start()
    }

    func cancelAndJoin() {
        guard !joined else { return }
        cancelFlag.store(true, ordering: .releasing)
        done.wait()
        joined = true
    }

    /// 안전한 자리에서 세운다. 섰거나 이미 끝났으면 true.
    func park(timeout: TimeInterval = 2) -> Bool {
        holdFlag.store(true, ordering: .sequentiallyConsistent)
        return waitUntil(timeout: timeout, interval: 0.0002) {
            parkedFlag.load(ordering: .acquiring) || exitedFlag.load(ordering: .acquiring)
        } != nil
    }

    /// 세운 것을 푼다. 디코드 스레드가 실제로 다시 움직일 때까지 기다린다(곧바로 다시 세울 때 헷갈리지 않게).
    func unpark() {
        holdFlag.store(false, ordering: .sequentiallyConsistent)
        _ = waitUntil(timeout: 1, interval: 0.0002) {
            !parkedFlag.load(ordering: .acquiring) || exitedFlag.load(ordering: .acquiring)
        }
    }

    private var cancelled: Bool { cancelFlag.load(ordering: .acquiring) }

    /// 디코드 스레드 쪽: 세우라는 요청이 있으면 풀리거나 취소될 때까지 선다.
    private func parkPoint() {
        guard holdFlag.load(ordering: .sequentiallyConsistent) else { return }
        parkedFlag.store(true, ordering: .releasing)
        while holdFlag.load(ordering: .sequentiallyConsistent) && !cancelled {
            Thread.sleep(forTimeInterval: 0.0002)
        }
        parkedFlag.store(false, ordering: .releasing)
    }

    private func run() {
        let ch = ring.channels
        let buf = UnsafeMutablePointer<Int32>.allocate(capacity: chunk * ch)
        defer { buf.deallocate() }

        var decoder: TrackDecoder
        var index: Int
        switch start {
        case let .track(d, i, _):
            decoder = d
            index = i
        case let .after(i):
            guard let (d, j) = openNext(after: i) else { return }
            decoder = d
            index = j
        }

        while true {
            parkPoint()
            if cancelled { feed.state = .idle; return }
            if ring.availableToWrite < chunk {
                Thread.sleep(forTimeInterval: 0.002)
                continue
            }
            let n: Int
            do {
                n = try decoder.read(into: buf, maxFrames: chunk)
            } catch {
                resultLock.withLock { $0.error = "\(error)"; $0.skipped.append(SkippedTrack(index: index, path: decoder.url.path, reason: "디코드 중 오류: \(error)")) }
                n = 0
            }
            if n > 0 {
                var off = 0
                while off < n {
                    if cancelled { feed.state = .idle; return }
                    let w = ring.write(buf + off * ch, frames: n - off)
                    off += w
                    if w == 0 {
                        parkPoint()   // 덜 넣은 덩어리는 buf 에 그대로 남아 있다
                        Thread.sleep(forTimeInterval: 0.002)
                    }
                }
                continue
            }
            // 곡 끝 → 다음 곡
            guard let (d, j) = openNext(after: index) else { return }
            decoder = d
            index = j
        }
    }

    private func begin(_ d: TrackDecoder, index: Int, startFrame: Int) {
        resultLock.withLock { $0.lastIndex = index }
        markers.append(TrackMarker(queueIndex: index, source: d.source, ringStart: ring.framesWritten,
                                   startFrame: startFrame, outputRate: d.outputRate, resampled: d.resampling,
                                   resamplerNote: d.resamplerNote))
    }

    /// index 다음 곡을 연다. 이어 넣을 수 있으면 (디코더, 번호), 아니면 상태를 정하고 nil.
    private func openNext(after index: Int) -> (TrackDecoder, Int)? {
        var j = index + 1
        var gen = queue.generation
        while true {
            parkPoint()
            if cancelled { feed.state = .idle; return nil }
            let g = queue.generation
            if g != gen {        // 서 있는 사이에 다음 곡들이 바뀌었다 → 처음부터 다시 고른다
                gen = g
                j = index + 1
            }
            guard let path = queue.path(at: j) else { break }
            do {
                let url = URL(fileURLWithPath: path)
                let src = try TrackDecoder.probe(url)
                let plan = try OutputPlanner.plan(source: src, caps: caps, preferNonMixable: preferNonMixable)
                guard ratesEqual(plan.deviceRate, deviceRate), src.channels == ring.channels else {
                    resultLock.withLock { $0.pending = j }
                    feed.state = .awaitingReconfigure
                    return nil
                }
                let d = try TrackDecoder(url: url, outputRate: plan.resample ? plan.deviceRate : nil)
                begin(d, index: j, startFrame: 0)
                return (d, j)
            } catch {
                resultLock.withLock { $0.skipped.append(SkippedTrack(index: j, path: path, reason: "\(error)")) }
                j += 1
            }
        }
        resultLock.withLock { $0.lastIndex = max($0.lastIndex, j - 1) }
        feed.state = .finishedQueue
        return nil
    }
}
