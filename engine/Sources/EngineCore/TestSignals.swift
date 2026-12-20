import Foundation

/// ffmpeg lavfi 로 시험 음원을 만든다. 사인파만으로는 낮은 비트 오류가 드러나지 않으므로
/// 서로 다른 씨앗의 백색 잡음 두 개(좌·우)를 쓰고, 일부러 1.1배로 키워 ±최대값(클립된 끝값)이 섞이게 하고,
/// 뒤에 아주 작은 잡음 구간을 붙여 아래 비트들도 움직이게 한다. 길이는 소수(素數) 프레임으로 둔다.
/// volume 필터는 precision=double 로 둔다(기본 float 이면 값이 24비트 유효 자리로 줄어 32비트 시험이 무의미해진다).
public enum TestSignals {
    public struct Spec: Sendable {
        public var name: String
        public var rate: Int
        public var loudFrames: Int
        public var quietFrames: Int
        public var seed: Int
        public var codecArgs: [String]
        public var channels = 2
    }

    public static let specs: [Spec] = [
        Spec(name: "noise_16_44100.flac", rate: 44100, loudFrames: 132_299, quietFrames: 22_051, seed: 11, codecArgs: ["-c:a", "flac", "-sample_fmt", "s16"]),
        Spec(name: "noise_24_96000.flac", rate: 96000, loudFrames: 287_977, quietFrames: 48_017, seed: 21, codecArgs: ["-c:a", "flac", "-sample_fmt", "s32", "-bits_per_raw_sample", "24"]),
        Spec(name: "noise_24_48000.m4a", rate: 48000, loudFrames: 143_999, quietFrames: 24_007, seed: 31, codecArgs: ["-c:a", "alac", "-sample_fmt", "s32p"]),
        Spec(name: "noise_16_44100.wav", rate: 44100, loudFrames: 132_301, quietFrames: 22_037, seed: 41, codecArgs: ["-c:a", "pcm_s16le"]),
        Spec(name: "noise_24_96000.wav", rate: 96000, loudFrames: 191_999, quietFrames: 9_601, seed: 51, codecArgs: ["-c:a", "pcm_s24le"]),
        Spec(name: "noise_24_48000.aiff", rate: 48000, loudFrames: 96_001, quietFrames: 4_801, seed: 61, codecArgs: ["-c:a", "pcm_s24be"]),
        // 틈 없는 이음 시험용(같은 형식 두 곡, 길이가 버퍼 크기의 배수가 아님)
        Spec(name: "gapless_a_24_96000.flac", rate: 96000, loudFrames: 100_003, quietFrames: 7_919, seed: 71, codecArgs: ["-c:a", "flac", "-sample_fmt", "s32", "-bits_per_raw_sample", "24"]),
        Spec(name: "gapless_b_24_96000.flac", rate: 96000, loudFrames: 90_001, quietFrames: 6_007, seed: 81, codecArgs: ["-c:a", "flac", "-sample_fmt", "s32", "-bits_per_raw_sample", "24"]),
        Spec(name: "gapless_a_16_44100.flac", rate: 44100, loudFrames: 50_021, quietFrames: 3_001, seed: 91, codecArgs: ["-c:a", "flac", "-sample_fmt", "s16"]),
        Spec(name: "gapless_b_16_44100.flac", rate: 44100, loudFrames: 47_017, quietFrames: 2_003, seed: 101, codecArgs: ["-c:a", "flac", "-sample_fmt", "s16"]),
        // Px8 S2 USB 처럼 44.1k 에서 16비트만 받는 장치 시험용
        Spec(name: "noise_24_44100.flac", rate: 44100, loudFrames: 44_111, quietFrames: 4_421, seed: 141, codecArgs: ["-c:a", "flac", "-sample_fmt", "s32", "-bits_per_raw_sample", "24"]),
        // 장치가 받지 않는 레이트(리샘플 경로 시험용)
        Spec(name: "noise_24_88200.flac", rate: 88200, loudFrames: 88_211, quietFrames: 8_821, seed: 111, codecArgs: ["-c:a", "flac", "-sample_fmt", "s32", "-bits_per_raw_sample", "24"]),
        // 32비트 정수(float32 경유로는 정확하지 않음을 보이는 용도)
        Spec(name: "noise_32_44100.wav", rate: 44100, loudFrames: 44_101, quietFrames: 4_409, seed: 121, codecArgs: ["-c:a", "pcm_s32le"]),
        // 모노
        Spec(name: "noise_16_44100_mono.flac", rate: 44100, loudFrames: 30_011, quietFrames: 3_011, seed: 131, codecArgs: ["-c:a", "flac", "-sample_fmt", "s16"], channels: 1),
    ]

    /// dir 에 시험 음원을 만든다. 이미 있으면 그대로 둔다. 이름 → 경로.
    @discardableResult
    public static func generate(into dir: URL, ffmpeg: String = "/opt/homebrew/bin/ffmpeg") throws -> [String: String] {
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        var out: [String: String] = [:]
        for s in specs {
            let path = dir.appendingPathComponent(s.name).path
            out[s.name] = path
            if FileManager.default.fileExists(atPath: path) { continue }
            let n = s.rate
            func noise(_ seed: Int, _ label: String, _ frames: Int, _ vol: String) -> String {
                "anoisesrc=r=\(n):a=1.0:c=white:s=\(seed):d=\(Double(frames) / Double(n) + 0.1),atrim=end_sample=\(frames),volume=\(vol):precision=double[\(label)]"
            }
            var graph: String
            if s.channels == 2 {
                graph = [
                    noise(s.seed, "l1", s.loudFrames, "1.1"), noise(s.seed + 1, "r1", s.loudFrames, "1.1"),
                    noise(s.seed + 2, "l2", s.quietFrames, "0.0005"), noise(s.seed + 3, "r2", s.quietFrames, "0.0005"),
                    "[l1][r1]amerge=inputs=2[a1]", "[l2][r2]amerge=inputs=2[a2]",
                    "[a1][a2]concat=n=2:v=0:a=1[o]",
                ].joined(separator: ";")
            } else {
                graph = [
                    noise(s.seed, "m1", s.loudFrames, "1.1"), noise(s.seed + 2, "m2", s.quietFrames, "0.0005"),
                    "[m1][m2]concat=n=2:v=0:a=1[o]",
                ].joined(separator: ";")
            }
            try runFFmpeg(ffmpeg, ["-nostdin", "-v", "error", "-y", "-filter_complex", graph, "-map", "[o]"] + s.codecArgs + [path])
        }
        // 손실 압축(AAC) — 거절 시험용
        let aac = dir.appendingPathComponent("lossy_aac.m4a").path
        out["lossy_aac.m4a"] = aac
        if !FileManager.default.fileExists(atPath: aac) {
            try runFFmpeg(ffmpeg, ["-nostdin", "-v", "error", "-y", "-filter_complex", "sine=f=440:r=44100:d=1[o]", "-map", "[o]", "-c:a", "aac", "-b:a", "128k", aac])
        }
        // DSD 이름만 흉내 낸 파일 — 확장자로 거절되는지 시험
        let dsf = dir.appendingPathComponent("fake.dsf").path
        out["fake.dsf"] = dsf
        if !FileManager.default.fileExists(atPath: dsf) {
            try Data("DSD \u{1C}\0\0\0\0\0\0\0".utf8).write(to: URL(fileURLWithPath: dsf))
        }
        return out
    }

    static func runFFmpeg(_ ffmpeg: String, _ args: [String]) throws {
        let p = Process()
        p.executableURL = URL(fileURLWithPath: ffmpeg)
        p.arguments = args
        let err = Pipe()
        p.standardError = err
        p.standardOutput = FileHandle.nullDevice
        p.standardInput = FileHandle.nullDevice
        try p.run()
        let e = err.fileHandleForReading.readDataToEndOfFile()
        p.waitUntilExit()
        guard p.terminationStatus == 0 else {
            throw EngineError("ffmpeg 실패(\(p.terminationStatus)): \(String(decoding: e, as: UTF8.self)) — args: \(args.joined(separator: " "))")
        }
    }
}
