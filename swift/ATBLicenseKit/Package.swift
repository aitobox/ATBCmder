// swift-tools-version: 5.7
import PackageDescription

let package = Package(
    name: "ATBLicenseKit",
    platforms: [
        .macOS(.v12)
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
