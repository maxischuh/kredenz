// swift-tools-version: 6.0
// Generates KredenzKit's API types. Kept apart, so the app itself never depends on the generator.
import PackageDescription

let package = Package(
    name: "APITypes",
    platforms: [.macOS(.v15)],
    dependencies: [.package(url: "https://github.com/apple/swift-openapi-generator", from: "1.10.0")]
)
