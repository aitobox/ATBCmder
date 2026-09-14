// swift-tools-version: 5.9
import PackageDescription

let package = Package(
    name: "ATBLicenseKit",
    platforms: [
        .macOS(.v13)
    ],
    products: [
        .library(
            name: "ATBLicenseKit",
            type: .dynamic,
            targets: ["ATBLicenseKit"]
        ),
    ],
    targets: [
        .target(
            name: "ATBLicenseKit",
            path: "Sources/ATBLicenseKit"
        ),
        .testTarget(
            name: "ATBLicenseKitTests",
            dependencies: ["ATBLicenseKit"],
            path: "Tests/ATBLicenseKitTests"
        ),
    ]
)
