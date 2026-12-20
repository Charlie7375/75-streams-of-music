import Foundation
import Synchronization

/// 생산자 하나(디코드 스레드)·소비자 하나(IOProc)용 고리 버퍼. 샘플은 왼쪽 정렬 Int32, 채널 교차 배치.
///
/// 읽기·쓰기 위치는 «세션 시작부터 센 절대 프레임 수»라 곡 경계 표시(TrackMarker)를 그대로 비교할 수 있다.
/// reset() 은 생산자를 멈추고 소비자를 잠금으로 막은 뒤에만 부른다.
public final class SampleRing: @unchecked Sendable {
    public let channels: Int
    public let capacityFrames: Int
    private let storage: UnsafeMutablePointer<Int32>
    private let writePos = Atomic<Int>(0)
    private let readPos = Atomic<Int>(0)

    public init(channels: Int, capacityFrames: Int) {
        precondition(channels > 0 && capacityFrames > 0)
        self.channels = channels
        self.capacityFrames = capacityFrames
        storage = .allocate(capacity: channels * capacityFrames)
        storage.initialize(repeating: 0, count: channels * capacityFrames)
    }

    deinit { storage.deallocate() }

    /// IOProc 가 지금까지 읽어 간 프레임(절대)
    public var framesRead: Int { readPos.load(ordering: .acquiring) }
    /// 생산자가 지금까지 써 넣은 프레임(절대)
    public var framesWritten: Int { writePos.load(ordering: .acquiring) }

    public var availableToRead: Int {
        writePos.load(ordering: .acquiring) - readPos.load(ordering: .acquiring)
    }

    public var availableToWrite: Int {
        capacityFrames - (writePos.load(ordering: .acquiring) - readPos.load(ordering: .acquiring))
    }

    /// 생산자 전용. 들어간 프레임 수를 돌려준다.
    @discardableResult
    public func write(_ src: UnsafePointer<Int32>, frames: Int) -> Int {
        let w = writePos.load(ordering: .relaxed)
        let r = readPos.load(ordering: .acquiring)
        let n = min(frames, capacityFrames - (w - r))
        guard n > 0 else { return 0 }
        let start = w % capacityFrames
        let first = min(n, capacityFrames - start)
        (storage + start * channels).update(from: src, count: first * channels)
        if n > first {
            storage.update(from: src + first * channels, count: (n - first) * channels)
        }
        writePos.store(w + n, ordering: .releasing)
        return n
    }

    /// 소비자 전용(IOProc). 할당·잠금 없음. 읽은 프레임 수를 돌려준다.
    @inline(__always)
    public func read(into dst: UnsafeMutablePointer<Int32>, frames: Int) -> Int {
        let r = readPos.load(ordering: .relaxed)
        let w = writePos.load(ordering: .acquiring)
        let n = min(frames, w - r)
        guard n > 0 else { return 0 }
        let start = r % capacityFrames
        let first = min(n, capacityFrames - start)
        dst.update(from: storage + start * channels, count: first * channels)
        if n > first {
            (dst + first * channels).update(from: storage, count: (n - first) * channels)
        }
        readPos.store(r + n, ordering: .releasing)
        return n
    }

    /// 양쪽이 모두 멈춘 상태에서만.
    public func reset() {
        writePos.store(0, ordering: .releasing)
        readPos.store(0, ordering: .releasing)
    }

    /// 쓰기 위치를 pos 로 되돌린다(pos 뒤에 들어 있던 샘플을 버린다).
    /// 생산자가 서 있고, 부르는 쪽이 소비 잠금(Renderer.consumeLock)을 쥐고 있을 때만 — 그래야 소비자가
    /// 버릴 샘플을 읽는 중일 수 없다. 이미 pos 를 넘어 읽었으면 false.
    func truncateWrite(to pos: Int) -> Bool {
        let r = readPos.load(ordering: .acquiring)
        let w = writePos.load(ordering: .acquiring)
        guard pos >= r, pos <= w else { return false }
        writePos.store(pos, ordering: .releasing)
        return true
    }
}

/// 엔진 전체 누적 계수기. IOProc 에서 원자적으로 더한다.
public final class EngineCounters: Sendable {
    /// IOProc 로 나간 전체 프레임(무음 포함)
    public let framesOut = Atomic<Int>(0)
    /// 그 가운데 음원 프레임
    public let audioFramesOut = Atomic<Int>(0)
    /// 언더런(디코드가 아직 끝나지 않았는데 고리 버퍼가 빈) 횟수와 메운 무음 프레임
    public let underruns = Atomic<Int>(0)
    public let underrunFrames = Atomic<Int>(0)
    public let callbacks = Atomic<Int>(0)
    /// 소리 처리(DSP) 뒤 0dBFS 를 넘은 샘플 수(정수로 줄일 때 잘린 것). dsp_set 때 0 으로.
    public let clippedSamples = Atomic<Int>(0)
    /// 사용자 조작(seek·jump·pause·stop·장치를 쥔 load) 페이드나 입력 길의 다시 채움 페이드로 값이 바뀐 프레임 수
    public let fadedFrames = Atomic<Int>(0)
    /// 소리 처리기를 바꿔 끼울 때 옛것·새것을 섞은(교차 페이드) 프레임 수
    public let dspCrossfadeFrames = Atomic<Int>(0)
    public init() {}
}

/// 디코드 스레드(생산자)의 상태. IOProc 가 «무음이 언더런인지 끝인지»를 가르는 데 쓴다.
public final class FeedState: Sendable {
    public enum State: Int, Sendable {
        case idle = 0            // 생산자 없음(제어 쪽이 비우는 중)
        case running = 1         // 더 들어올 샘플이 있음
        case finishedQueue = 2   // 대기열 끝까지 다 넣음
        case awaitingReconfigure = 3  // 다음 곡이 다른 레이트·채널이라 장치를 다시 맞춰야 함
        case failed = 4
    }
    private let raw = Atomic<Int>(0)
    public init() {}
    public var state: State {
        get { State(rawValue: raw.load(ordering: .acquiring)) ?? .idle }
        set { raw.store(newValue.rawValue, ordering: .releasing) }
    }
    public var label: String {
        switch state {
        case .idle: return "idle"
        case .running: return "running"
        case .finishedQueue: return "finished_queue"
        case .awaitingReconfigure: return "awaiting_reconfigure"
        case .failed: return "failed"
        }
    }
    /// 생산자가 아직 샘플을 더 넣을 것인가
    public var producing: Bool { raw.load(ordering: .acquiring) == State.running.rawValue }
}
