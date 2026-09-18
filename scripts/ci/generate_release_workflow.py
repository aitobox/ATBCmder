#!/usr/bin/env python3
"""scripts/ci/generate_release_workflow.py

Generates .github/workflows/release.yml based on user configuration:
- Architecture: arm64, x86_64, or both (Universal)
- Package Type: dmg, pkg, or both
- Create Release: yes (automated GitHub Release) or no (artifacts only)
- X86 Runner: self-hosted or macos-13
"""

import argparse
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Union


def generate_workflow_yaml(
    arch: str = "both",
    package_type: str = "both",
    create_release: bool = True,
    x86_runner: str = "self-hosted"
) -> str:
    """Construct GitHub Actions workflow YAML string based on parameters."""
    arch = arch.lower()
    package_type = package_type.lower()
    if arch not in ("arm64", "x86_64", "both"):
        raise ValueError(f"Invalid arch: {arch}. Must be arm64, x86_64, or both.")
    if package_type not in ("dmg", "pkg", "both"):
        raise ValueError(f"Invalid package_type: {package_type}. Must be dmg, pkg, or both.")

    # Resolve runner for x86
    x86_os_spec = "[self-hosted, macOS, X64]" if x86_runner == "self-hosted" else "macos-13"

    # Build matrix entries
    matrix_entries = []
    
    # 1. dmg-arm64
    if arch in ("arm64", "both") and package_type in ("dmg", "both"):
        matrix_entries.append({
            "target": "dmg-arm64",
            "os": "macos-14",
            "type": "dmg",
            "arch": "arm64"
        })
    # 2. dmg-x86_64
    if arch in ("x86_64", "both") and package_type in ("dmg", "both"):
        matrix_entries.append({
            "target": "dmg-x86_64",
            "os": x86_os_spec,
            "type": "dmg",
            "arch": "x86_64"
        })
    # 3. store-arm64
    if arch in ("arm64", "both") and package_type in ("pkg", "both"):
        matrix_entries.append({
            "target": "store-arm64",
            "os": "macos-14",
            "type": "store",
            "arch": "arm64"
        })
    # 4. store-x86_64
    if arch in ("x86_64", "both") and package_type in ("pkg", "both"):
        matrix_entries.append({
            "target": "store-x86_64",
            "os": x86_os_spec,
            "type": "store",
            "arch": "x86_64"
        })

    has_universal_pkg = (arch == "both" and package_type in ("pkg", "both"))
    has_dmg = package_type in ("dmg", "both")
    has_pkg = package_type in ("pkg", "both")

    lines = [
        "name: Release Multi-Architecture Build",
        "",
        "'on':",
        "  push:",
        "    tags:",
        "      - 'v*'",
        "      - '[0-9]+.*'",
        "  workflow_dispatch:",
        "    inputs:",
        "      release_tag:",
        "        description: 'Release Tag (e.g. 1.8.0; leave blank to auto-detect from package version)'",
        "        required: false",
        "        default: ''",
        "",
        "permissions:",
        "  contents: write",
        "",
        "concurrency:",
        "  group: ${{ github.workflow }}-${{ github.ref }}",
        "  cancel-in-progress: false",
        "",
        "jobs:",
        "  build-matrix:",
        "    name: Build ${{ matrix.target }}",
        "    runs-on: ${{ matrix.os }}",
        "    timeout-minutes: 90",
        "    strategy:",
        "      fail-fast: false",
        "      matrix:",
        "        include:"
    ]

    for entry in matrix_entries:
        lines.append(f"          - target: {entry['target']}")
        lines.append(f"            os: {entry['os']}")
        lines.append(f"            type: {entry['type']}")
        lines.append(f"            arch: {entry['arch']}")

    lines.extend([
        "",
        "    steps:",
        "      - name: Check out repository",
        "        uses: actions/checkout@v4",
        "        with:",
        "          fetch-depth: 0",
        "",
        "      - name: Set up Python 3.12",
        "        uses: actions/setup-python@v5",
        "        with:",
        "          python-version: '3.12'",
        "          cache: 'pip'",
        "          cache-dependency-path: 'pyproject.toml'",
        "",
        "      - name: Set up Go 1.22",
        "        uses: actions/setup-go@v5",
        "        with:",
        "          go-version: '1.22'",
        "          cache: false",
        "",
        "      - name: Install system dependencies (ccache)",
        "        run: which ccache >/dev/null 2>&1 || brew install ccache || true",
        "",
        "      - name: Set up Nuitka & CCache Cache",
        "        uses: actions/cache@v4",
        "        with:",
        "          path: |",
        "            ~/Library/Caches/Nuitka",
        "            ~/.ccache",
        "          key: ${{ runner.os }}-${{ matrix.arch }}-nuitka-${{ hashFiles('src/**/*.py', 'pyproject.toml') }}",
        "          restore-keys: |",
        "            ${{ runner.os }}-${{ matrix.arch }}-nuitka-",
        "",
        "      - name: Install build dependencies",
        "        run: |",
        "          python -m pip install --upgrade pip",
        "          pip install -e .",
        "          pip install nuitka ebooklib",
        "",
        "      - name: Configure Ephemeral Keychain & Certificates",
        "        run: ./scripts/ci/setup_keychain.sh",
        "        env:",
        "          MAC_CERTS_P12_BASE64: ${{ secrets.MAC_CERTS_P12_BASE64 }}",
        "          MAC_CERTS_PASSWORD: ${{ secrets.MAC_CERTS_PASSWORD }}",
        "",
        "      - name: Compile and Package Target (${{ matrix.type }} ${{ matrix.arch }})",
        "        run: ./scripts/ci/build_target.sh ${{ matrix.type }} ${{ matrix.arch }}",
        "        env:",
        '          MACOSX_DEPLOYMENT_TARGET: "12.0"',
        '          LDFLAGS: "-Wl,-needed_framework,AppKit"',
        "          APPLE_ID: ${{ secrets.APPLE_ID }}",
        "          APPLE_PASSWORD: ${{ secrets.APPLE_PASSWORD }}",
        "          APPLE_TEAM_ID: ${{ secrets.APPLE_TEAM_ID }}",
        '          BUILD_WEBENGINE: "0"'
    ])

    if has_dmg:
        lines.extend([
            "",
            "      - name: Upload DMG Artifact",
            "        if: matrix.type == 'dmg'",
            "        uses: actions/upload-artifact@v4",
            "        with:",
            "          name: dmg-${{ matrix.arch }}",
            "          path: build/dist/*.dmg",
            "          if-no-files-found: error"
        ])

    if has_pkg:
        lines.extend([
            "",
            "      - name: Upload Intermediate Store App Bundle",
            "        if: matrix.type == 'store'",
            "        uses: actions/upload-artifact@v4",
            "        with:",
            "          name: store-${{ matrix.arch }}-app",
            "          path: build/dist/store-${{ matrix.arch }}-app.tar.gz",
            "          if-no-files-found: error"
        ])

    lines.extend([
        "",
        "      - name: Teardown Keychain",
        "        if: always()",
        "        run: ./scripts/ci/setup_keychain.sh --cleanup",
        "",
        "      - name: Cleanup build directory",
        "        if: always()",
        "        run: rm -rf build/ || true"
    ])

    # Universal PKG assembly job (when both architectures and pkg format are selected)
    if has_universal_pkg:
        lines.extend([
            "",
            "  build-universal-pkg:",
            "    name: Assemble & Sign Universal PKG",
            "    needs: build-matrix",
            "    runs-on: macos-14",
            "    timeout-minutes: 45",
            "",
            "    steps:",
            "      - name: Check out repository",
            "        uses: actions/checkout@v4",
            "        with:",
            "          fetch-depth: 0",
            "",
            "      - name: Set up Python 3.12",
            "        uses: actions/setup-python@v5",
            "        with:",
            "          python-version: '3.12'",
            "",
            "      - name: Download Store ARM64 App",
            "        uses: actions/download-artifact@v4",
            "        with:",
            "          name: store-arm64-app",
            "          path: download/arm64",
            "",
            "      - name: Download Store X86_64 App",
            "        uses: actions/download-artifact@v4",
            "        with:",
            "          name: store-x86_64-app",
            "          path: download/x86_64",
            "",
            "      - name: Unpack Architecture Bundles",
            "        run: |",
            "          mkdir -p build/unpacked/arm64 build/unpacked/x86_64",
            "          tar -xzf download/arm64/store-arm64-app.tar.gz -C build/unpacked/arm64",
            "          tar -xzf download/x86_64/store-x86_64-app.tar.gz -C build/unpacked/x86_64",
            "",
            "      - name: Lipo Merge into Universal 2 App Bundle",
            "        run: |",
            "          python3 scripts/ci/merge_universal_app.py \\",
            "            --arm-app build/unpacked/arm64/ATBCmder.app \\",
            "            --x86-app build/unpacked/x86_64/ATBCmder.app \\",
            "            --output-app build/universal/ATBCmder.app",
            "",
            "      - name: Configure Ephemeral Keychain & Certificates",
            "        run: ./scripts/ci/setup_keychain.sh",
            "        env:",
            "          MAC_CERTS_P12_BASE64: ${{ secrets.MAC_CERTS_P12_BASE64 }}",
            "          MAC_CERTS_PASSWORD: ${{ secrets.MAC_CERTS_PASSWORD }}",
            "",
            "      - name: Package and Sign ARM64 Mac App Store PKG",
            "        run: ./scripts/ci/package_store_pkg.sh build/unpacked/arm64/ATBCmder.app arm64",
            "        env:",
            "          APPLE_TEAM_ID: ${{ secrets.APPLE_TEAM_ID }}",
            "          MAC_PROVISION_PROFILE_BASE64: ${{ secrets.MAC_PROVISION_PROFILE_BASE64 }}",
            "",
            "      - name: Package and Sign Universal Mac App Store PKG",
            "        run: ./scripts/ci/package_store_pkg.sh build/universal/ATBCmder.app universal",
            "        env:",
            "          APPLE_TEAM_ID: ${{ secrets.APPLE_TEAM_ID }}",
            "          MAC_PROVISION_PROFILE_BASE64: ${{ secrets.MAC_PROVISION_PROFILE_BASE64 }}",
            "",
            "      - name: Upload ARM64 PKG Artifact",
            "        uses: actions/upload-artifact@v4",
            "        with:",
            "          name: pkg-arm64",
            "          path: build/dist/*arm64.pkg",
            "          if-no-files-found: error",
            "",
            "      - name: Upload Universal PKG Artifact",
            "        uses: actions/upload-artifact@v4",
            "        with:",
            "          name: pkg-universal",
            "          path: build/dist/*universal.pkg",
            "          if-no-files-found: error",
            "",
            "      - name: Teardown Keychain",
            "        if: always()",
            "        run: ./scripts/ci/setup_keychain.sh --cleanup",
            "",
            "      - name: Cleanup build directory",
            "        if: always()",
            "        run: rm -rf build/ download/ || true"
        ])

    # Publish Release job (if user requested automated release)
    if create_release:
        release_needs = ["build-matrix"]
        if has_universal_pkg:
            release_needs.append("build-universal-pkg")
        
        needs_str = "[" + ", ".join(release_needs) + "]"
        lines.extend([
            "",
            "  publish-release:",
            "    name: Publish GitHub Release",
            f"    needs: {needs_str}",
            "    runs-on: macos-14",
            "    timeout-minutes: 15",
            "",
            "    steps:",
            "      - name: Check out repository",
            "        uses: actions/checkout@v4",
            ""
        ])

        if has_dmg and arch in ("arm64", "both"):
            lines.extend([
                "      - name: Download ARM64 DMG",
                "        uses: actions/download-artifact@v4",
                "        with:",
                "          name: dmg-arm64",
                "          path: release_assets",
                ""
            ])

        if has_dmg and arch in ("x86_64", "both"):
            lines.extend([
                "      - name: Download X86_64 DMG",
                "        uses: actions/download-artifact@v4",
                "        with:",
                "          name: dmg-x86_64",
                "          path: release_assets",
                ""
            ])

        if has_universal_pkg:
            lines.extend([
                "      - name: Download ARM64 PKG",
                "        uses: actions/download-artifact@v4",
                "        with:",
                "          name: pkg-arm64",
                "          path: release_assets",
                "",
                "      - name: Download Universal PKG",
                "        uses: actions/download-artifact@v4",
                "        with:",
                "          name: pkg-universal",
                "          path: release_assets",
                ""
            ])

        lines.extend([
            "      - name: List Release Assets",
            "        run: ls -lh release_assets/",
            "",
            "      - name: Determine Release Tag",
            "        id: tag",
            "        run: |",
            '          if [ -n "${{ inputs.release_tag }}" ]; then',
            '            TAG="${{ inputs.release_tag }}"',
            '          elif [[ "${{ github.ref }}" == refs/tags/* ]]; then',
            '            TAG="${{ github.ref_name }}"',
            "          else",
            '            TAG="v$(date +\'%Y%m%d%H%M%S\')"',
            "          fi",
            '          echo "tag=${TAG}" >> "$GITHUB_OUTPUT"',
            '          echo "🏷️ Target Release Tag: ${TAG}"',
            "",
            "      - name: Create GitHub Release",
            "        uses: softprops/action-gh-release@v2",
            "        if: startsWith(github.ref, 'refs/tags/') || inputs.release_tag != ''",
            "        with:",
            "          tag_name: ${{ steps.tag.outputs.tag }}",
            "          files: release_assets/*",
            "          generate_release_notes: true",
            "        env:",
            "          GITHUB_TOKEN: ${{ secrets.GITHUB_TOKEN }}"
        ])

    return "\n".join(lines) + "\n"


def parse_args(args: List[str] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Generate .github/workflows/release.yml customized for macOS packaging."
    )
    parser.add_argument(
        "--arch",
        choices=["arm64", "x86_64", "both"],
        default="both",
        help="Target architecture: arm64, x86_64, or both (Universal)"
    )
    parser.add_argument(
        "--package-type",
        choices=["dmg", "pkg", "both"],
        default="both",
        help="Packaging format: dmg (local install), pkg (Mac App Store), or both"
    )
    parser.add_argument(
        "--create-release",
        choices=["yes", "no"],
        default="yes",
        help="Whether to automatically publish a GitHub Release on tag push"
    )
    parser.add_argument(
        "--x86-runner",
        choices=["self-hosted", "macos-13"],
        default="self-hosted",
        help="Runner for x86_64 builds: self-hosted or macos-13 (cloud)"
    )
    parser.add_argument(
        "--output",
        default=".github/workflows/release.yml",
        help="Output workflow file path (default: .github/workflows/release.yml)"
    )
    return parser.parse_args(args)


def main():
    opts = parse_args()
    create_release_bool = (opts.create_release == "yes")
    yaml_content = generate_workflow_yaml(
        arch=opts.arch,
        package_type=opts.package_type,
        create_release=create_release_bool,
        x86_runner=opts.x86_runner
    )

    out_path = Path(opts.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(yaml_content, encoding="utf-8")
    print(f"✅ Successfully generated workflow at: {out_path}")
    print(f"   Architecture:    {opts.arch}")
    print(f"   Package Format:  {opts.package_type}")
    print(f"   Auto Release:    {opts.create_release}")
    print(f"   x86 Runner:      {opts.x86_runner}")


if __name__ == "__main__":
    main()
