// swift-tools-version:5.9
// A tiny command-line helper that lets the EarningsPulse engine use Apple's on-device language model
// (Foundation Models framework, macOS 26 with Apple Intelligence). Built in CI with Xcode 26:
//   swift build -c release --arch arm64
import PackageDescription

let package = Package(
    name: "ep-apple-ai",
    platforms: [.macOS("26.0")],
    targets: [.executableTarget(name: "ep-apple-ai", path: "Sources/ep-apple-ai")]
)
