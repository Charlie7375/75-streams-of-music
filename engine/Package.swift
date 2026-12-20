// swift-tools-version: 6.0
// 75 streams of music — 재생 엔진 시험판 (1단계)
//
// 주의: macOS 파일 시스템은 대소문자를 가리지 않으므로 라이브러리(EngineCore)와
// 실행 파일 폴더(DeskEngineCLI)의 이름을 일부러 다르게 두었다. 실행 파일 이름은 `deskengine`.
import PackageDescription

let package = Package(
    name: "DeskEngine",
    platforms: [.macOS(.v15)],
    products: [
        .executable(name: "deskengine", targets: ["DeskEngineCLI"]),
        .library(name: "EngineCore", targets: ["EngineCore"]),
    ],
    targets: [
        .target(
            name: "EngineCore",
            linkerSettings: [
                .linkedFramework("CoreAudio"),
                .linkedFramework("AudioToolbox"),
            ]
        ),
        .executableTarget(name: "DeskEngineCLI", dependencies: ["EngineCore"]),
        .testTarget(name: "EngineCoreTests", dependencies: ["EngineCore"]),
    ]
)
