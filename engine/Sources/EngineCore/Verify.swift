import Foundation
import CryptoKit

/// `deskengine verify` 가 흉내 낼 장치 형식 하나.
public struct VerifyProfile: Sendable {
    public var name: String
    /// 장치 물리 형식
    public var physical: SampleEncoding
    /// true 면 장치가 믹싱불가 정수 형식도 내주어 IOProc 가 그 정수로 직접 쓴다(정수 모드),
    /// false 면 믹싱 가능한 형식만 있어 IOProc 는 float32 로 쓰고 «드라이버 흉내»가 정수로 바꾼다.
    public var integerMode: Bool

    public init(name: String, physical: SampleEncoding, integerMode: Bool) {
        self.name = name
        self.physical = physical
        self.integerMode = integerMode
    }

    public static let standard: [VerifyProfile] = [
        .init(name: "float32 → 24비트(3바이트)", physical: .int24Packed, integerMode: false),
        .init(name: "float32 → 24비트(32비트 칸)", physical: .int24In32High, integerMode: false),
        .init(name: "float32 → 32비트 정수", physical: .int32, integerMode: false),
        .init(name: "float32 → 16비트", physical: .int16, integerMode: false),
        .init(name: "정수 모드 24비트(3바이트)", physical: .int24Packed, integerMode: true),
        .init(name: "정수 모드 32비트 정수", physical: .int32, integerMode: true),
        .init(name: "정수 모드 16비트", physical: .int16, integerMode: true),
    ]
}

public struct VerifyResult: Codable, Sendable {
    public var label: String
    public var files: [String]
    public var profile: String
    public var ffmpegFormat: String
    public var oursSha256: String
    public var ffmpegSha256: String
    public var oursBytes: Int
    public var ffmpegBytes: Int
    public var match: Bool
    public var underruns: Int
    public var gapFrames: Int
    public var segments: Int
    public var deviceRates: [Double]
    public var bitPerfectReported: Bool?
    public var reasons: [String]
    public var firstMismatchByte: Int?
    public var note: String?
}

/// 실제 장치를 열지 않고, 재생과 똑같은 경로(디코드 → 고리 버퍼 → IOProc 렌더러 → 장치 버퍼)를
/// 가짜 장치로 끝까지 돌린다. 장치 버퍼에 쓰인 바이트를 물리 형식으로 옮긴 것의 SHA-256 을
/// `ffmpeg -i 파일 -f s16le|s24le|s32le` 로 푼 PCM 의 SHA-256 과 견준다.
public final class Verifier: Sendable {
    public let ffmpeg: String

    public init(ffmpeg: String = "/opt/homebrew/bin/ffmpeg") {
        self.ffmpeg = ffmpeg
    }

    /// 프로필이 이 원본들에 맞는가(16비트 장치는 16비트 이하 원본만)
    public static func applicable(_ p: VerifyProfile, sources: [SourceFormat]) -> Bool {
        let maxBits = sources.map(\.bitsPerSample).max() ?? 0
        let virtualBits = p.integerMode ? p.physical.exactBits : min(SampleEncoding.float32.exactBits, p.physical.exactBits)
        return maxBits <= virtualBits
    }

    /// files 를 이 순서로 대기열에 넣고 한 번 재생한다(파일이 둘 이상이면 틈 없는 이음 검사).
    public func run(files: [String], profile: VerifyProfile, timeout: TimeInterval = 600) throws -> VerifyResult {
        let sources = try files.map { try TrackDecoder.probe(URL(fileURLWithPath: $0)) }
        guard let first = sources.first else { throw EngineError("파일이 없음") }
        guard sources.allSatisfy({ $0.channels == first.channels }) else {
            throw EngineError("채널 수가 다른 파일을 한 번에 견줄 수 없음")
        }
        guard let ffFormat = profile.physical.ffmpegRawFormat else {
            throw EngineError("\(profile.physical.label) 는 ffmpeg 원시 형식 대응이 없음")
        }

        var prof = FakeOutputDevice.Profile()
        prof.name = "verify(\(profile.name))"
        prof.uid = "verify"
        let rates = Array(Set(sources.map(\.sampleRate))).sorted()
        prof.physicals = [FakePhysical(profile.physical, rates: rates)]
        if profile.integerMode { prof.physicals.append(FakePhysical(profile.physical, rates: rates, nonMixable: true)) }
        prof.initialPhysical = profile.physical
        prof.initialRate = rates[0]
        prof.channels = first.channels
        let fake = FakeOutputDevice(profile: prof, pacing: .offline)
        let player = Player(device: fake)
        try player.load(files)
        try player.play()

        var reported: Bool?
        var reasons: [String] = []
        let deadline = Date().addingTimeInterval(timeout)
        while true {
            let st = player.status()
            if let b = st.bitPerfect {
                reported = (reported ?? true) && b
                for r in st.notBitPerfectReasons where !reasons.contains(r) { reasons.append(r) }
            }
            if st.state == PlayState.stopped.rawValue { break }
            if Date() > deadline {
                player.shutdown()
                throw EngineError("verify 시간 초과(\(Int(timeout))초)")
            }
            Thread.sleep(forTimeInterval: 0.002)
        }
        let final = player.status()
        if let e = final.lastError { throw EngineError("재생 중 오류: \(e)") }

        // 같은 레이트가 이어지는 파일끼리 한 IO 세션(한 조각)이 된다.
        var groups: [[String]] = []
        var lastRate: Double?
        for (f, s) in zip(files, sources) {
            if let r = lastRate, ratesEqual(r, s.sampleRate) { groups[groups.count - 1].append(f) } else { groups.append([f]) }
            lastRate = s.sampleRate
        }
        let segs = fake.segments.filter { $0.audioFrames > 0 }

        var ours = SHA256()
        var oursBytes = 0
        var gap = 0
        var note: String?
        var physSegments: [Data] = []
        for seg in segs {
            guard let v = SampleEncoding(seg.virtualFormat), let p = SampleEncoding(seg.physicalFormat) else {
                throw EngineError("가짜 장치 형식 해석 실패")
            }
            let phys = DriverSimulator.toPhysical(seg.bytes, virtual: v, physical: p)
            ours.update(data: phys)
            oursBytes += phys.count
            physSegments.append(phys)
            gap += seg.gapFrames
            if seg.nonZeroFill { note = "렌더러가 남은 칸을 0 으로 채우지 않음" }
        }
        if segs.count != groups.count {
            note = (note.map { $0 + "; " } ?? "") + "IO 조각 \(segs.count)개, 기대 \(groups.count)개"
        }

        let ref = try ffmpegPCM(files: files, format: ffFormat, keepData: false)
        let oursHex = ours.finalize().map { String(format: "%02x", $0) }.joined()
        let match = oursHex == ref.sha256 && note == nil && gap == 0 && final.underruns == 0
        var firstDiff: Int?
        if oursHex != ref.sha256, let refData = try ffmpegPCM(files: files, format: ffFormat, keepData: true).data {
            let oursData = physSegments.reduce(into: Data()) { $0.append($1) }
            firstDiff = zip(oursData, refData).enumerated().first(where: { $0.element.0 != $0.element.1 })?.offset
                ?? min(oursData.count, refData.count)
        }
        let label = files.count == 1
            ? "단일: \(URL(fileURLWithPath: files[0]).lastPathComponent)"
            : "이음: " + files.map { URL(fileURLWithPath: $0).lastPathComponent }.joined(separator: " + ")
        return VerifyResult(
            label: label, files: files, profile: profile.name, ffmpegFormat: ffFormat,
            oursSha256: oursHex, ffmpegSha256: ref.sha256, oursBytes: oursBytes, ffmpegBytes: ref.bytes,
            match: match, underruns: final.underruns, gapFrames: gap, segments: segs.count,
            deviceRates: segs.map(\.sampleRate), bitPerfectReported: reported, reasons: reasons,
            firstMismatchByte: firstDiff, note: note)
    }

    /// ffmpeg 로 파일들을 차례로 풀어 이어 붙인 PCM 의 SHA-256. keepData 면 바이트도 돌려준다(어긋난 자리 찾기용).
    public func ffmpegPCM(files: [String], format: String, keepData: Bool = true) throws -> (sha256: String, bytes: Int, data: Data?) {
        var h = SHA256()
        var total = 0
        var all = keepData ? Data() : nil
        for f in files {
            let p = Process()
            p.executableURL = URL(fileURLWithPath: ffmpeg)
            p.arguments = ["-nostdin", "-v", "error", "-i", f, "-map", "0:a:0", "-f", format, "-"]
            let out = Pipe()
            let err = Pipe()
            p.standardOutput = out
            p.standardError = err
            p.standardInput = FileHandle.nullDevice
            try p.run()
            let fh = out.fileHandleForReading
            while true {
                let d = fh.readData(ofLength: 1 << 20)
                if d.isEmpty { break }
                h.update(data: d)
                total += d.count
                all?.append(d)
            }
            p.waitUntilExit()
            let errText = String(decoding: err.fileHandleForReading.readDataToEndOfFile(), as: UTF8.self)
            guard p.terminationStatus == 0 else {
                throw EngineError("ffmpeg 실패(\(p.terminationStatus)): \(errText)")
            }
        }
        return (h.finalize().map { String(format: "%02x", $0) }.joined(), total, all)
    }
}
