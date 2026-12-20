import Foundation
import Testing
@testable import EngineCore

/// float32 경유가 24비트까지 정확함을 «모든 값»으로 보인다.
///
/// 경로: 왼쪽 정렬 Int32 x = k·2^8 → IOProc 가 Float(x)·2^-31 을 씀 → 드라이버(흉내)가 f·2^23 반올림·클립 → k.
/// float32 의 가수는 숨은 비트 포함 24비트라 |k| ≤ 2^23 인 모든 정수 k 를 정확히 담는다.
@Suite struct FloatExactnessTests {
    @Test func every24BitValueSurvivesFloat32() {
        var bad = 0
        var p = [UInt8](repeating: 0, count: 4)
        for k in -8_388_608...8_388_607 {
            let x = Int32(k) << 8
            p.withUnsafeMutableBytes { raw in
                storeSample(x, .float32, raw.baseAddress!)
                let f = Double(raw.load(as: Float.self))
                if floatToLeftJustified(f, bits: 24) != x { bad += 1 }
            }
        }
        #expect(bad == 0)
    }

    @Test func every16BitValueSurvivesFloat32To16And24() {
        var bad = 0
        for k in -32768...32767 {
            let x = Int32(k) << 16
            let f = Double(Float(x) * int32ToFloatScale)
            if floatToLeftJustified(f, bits: 16) != x { bad += 1 }
            if floatToLeftJustified(f, bits: 24) != x { bad += 1 }   // 16비트 원본을 24비트 장치로
            if floatToLeftJustified(f, bits: 32) != x { bad += 1 }   // 32비트 장치로
        }
        #expect(bad == 0)
    }

    /// 반대로 25비트 이상은 float32 로 정확히 못 옮긴다(그래서 32비트 원본은 비트 퍼펙트 사유가 된다).
    @Test func above24BitsIsNotExact() {
        let x: Int32 = (1 << 30) + 1   // 31 유효 비트
        let f = Double(Float(x) * int32ToFloatScale)
        #expect(floatToLeftJustified(f, bits: 32) != x)
        #expect(SampleEncoding.float32.exactBits == 24)
    }

    @Test func extremesClipCorrectly() {
        #expect(floatToLeftJustified(1.0, bits: 24) == Int32(8_388_607) << 8)
        #expect(floatToLeftJustified(-1.0, bits: 24) == Int32(-8_388_608) << 8)
        #expect(floatToLeftJustified(1.5, bits: 16) == Int32(32767) << 16)
        #expect(floatToLeftJustified(-1.5, bits: 32) == Int32.min)
    }
}
