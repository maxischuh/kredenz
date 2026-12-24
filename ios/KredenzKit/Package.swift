// swift-tools-version: 6.2
// Everything of the iPhone app that needs no screen: API, offline storage, rules and texts.
import PackageDescription

let package = Package(
    name: "KredenzKit",
    platforms: [.iOS(.v26), .macOS(.v26)],
    products: [.library(name: "KredenzKit", targets: ["KredenzKit"])],
    dependencies: [.package(url: "https://github.com/apple/swift-openapi-runtime", from: "1.8.0")],
    targets: [
        .target(name: "KredenzKit", dependencies: [.product(name: "OpenAPIRuntime", package: "swift-openapi-runtime")],
                resources: [.process("Resources")]),
        .testTarget(name: "KredenzKitTests", dependencies: ["KredenzKit"]),
    ]
)
