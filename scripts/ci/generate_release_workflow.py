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


def _generate_upload_steps_with_retry(
    step_name: str,
    step_id_prefix: str,
    artifact_name: str,
    artifact_path: str,
    condition: str = "",
    max_attempts: int = 3,
    indent: str = "      "
) -> List[str]:
    """Generate upload-artifact steps with automatic retries, backoff, and overwrite support."""
    steps: List[str] = []
    cond_clause = f" && {condition}" if condition else ""

    for attempt in range(1, max_attempts + 1):
        is_first = (attempt == 1)
        is_last = (attempt == max_attempts)
        step_id = f"{step_id_prefix}-{attempt}"

        if is_first:
            steps.extend([
                "",
                f"{indent}- name: {step_name}",
                f"{indent}  id: {step_id}",
            ])
            if condition:
                steps.append(f"{indent}  if: {condition}")
            steps.extend([
                f"{indent}  uses: actions/upload-artifact@v4",
                f"{indent}  continue-on-error: true",
                f"{indent}  with:",
                f"{indent}    name: {artifact_name}",
                f"{indent}    path: {artifact_path}",
                f"{indent}    if-no-files-found: error",
                f"{indent}    overwrite: true"
            ])
        else:
            prior_failures = " && ".join(
                f"steps.{step_id_prefix}-{i}.outcome == 'failure'"
                for i in range(1, attempt)
            )
            retry_cond = f"{condition} && {prior_failures}" if condition else prior_failures
            delay_sec = 10 * (attempt - 1)

            steps.extend([
                "",
                f"{indent}- name: Wait before retrying {step_name} (Attempt {attempt})",
                f"{indent}  if: {retry_cond}",
                f'{indent}  run: echo "⚠️ {step_name} failed on attempt {attempt - 1}. Waiting {delay_sec}s before retry {attempt}..." && sleep {delay_sec}',
                "",
                f"{indent}- name: Retry {step_name} (Attempt {attempt})",
                f"{indent}  id: {step_id}",
                f"{indent}  if: {retry_cond}",
                f"{indent}  uses: actions/upload-artifact@v4",
            ])
            if not is_last:
                steps.append(f"{indent}  continue-on-error: true")
            steps.extend([
                f"{indent}  with:",
                f"{indent}    name: {artifact_name}",
                f"{indent}    path: {artifact_path}",
                f"{indent}    if-no-files-found: error",
                f"{indent}    overwrite: true"
            ])

    return steps


def _generate_download_steps_with_retry(
    step_name: str,
    step_id_prefix: str,
    artifact_name: str,
    download_path: str,
    max_attempts: int = 2,
    indent: str = "      "
) -> List[str]:
    """Generate download-artifact steps with automatic retry and backoff."""
    steps: List[str] = []
    for attempt in range(1, max_attempts + 1):
        is_first = (attempt == 1)
        is_last = (attempt == max_attempts)
        step_id = f"{step_id_prefix}-{attempt}"

        if is_first:
            steps.extend([
                "",
                f"{indent}- name: {step_name}",
                f"{indent}  id: {step_id}",
                f"{indent}  uses: actions/download-artifact@v4",
                f"{indent}  continue-on-error: true",
                f"{indent}  with:",
                f"{indent}    name: {artifact_name}",
                f"{indent}    path: {download_path}"
            ])
        else:
            delay_sec = 5 * (attempt - 1)
            steps.extend([
                "",
                f"{indent}- name: Wait before retrying {step_name} (Attempt {attempt})",
                f"{indent}  if: steps.{step_id_prefix}-1.outcome == 'failure'",
                f'{indent}  run: echo "⚠️ {step_name} failed. Waiting {delay_sec}s before retry..." && sleep {delay_sec}',
                "",
                f"{indent}- name: Retry {step_name} (Attempt {attempt})",
                f"{indent}  id: {step_id}",
                f"{indent}  if: steps.{step_id_prefix}-1.outcome == 'failure'",
                f"{indent}  uses: actions/download-artifact@v4",
            ])
            if not is_last:
                steps.append(f"{indent}  continue-on-error: true")
            steps.extend([
                f"{indent}  with:",
                f"{indent}    name: {artifact_name}",
                f"{indent}    path: {download_path}"
            ])

    return steps


def generate_workflow_yaml(
    arch: str = "both",
    package_type: str = "both",
    create_release: bool = True,
    x86_runner: str = "self-hosted",
    arm_runner: str = "cloud",
    include_linux: bool = True,
) -> str:
    """Construct GitHub Actions workflow YAML string based on parameters."""
    arch = arch.lower()
    package_type = package_type.lower()
    arm_runner = arm_runner.lower()
    if arch not in ("arm64", "x86_64", "both"):
        raise ValueError(f"Invalid arch: {arch}. Must be arm64, x86_64, or both.")
    if package_type not in ("dmg", "pkg", "both"):
        raise ValueError(f"Invalid package_type: {package_type}. Must be dmg, pkg, or both.")
    if arm_runner not in ("cloud", "self-hosted"):
        raise ValueError(f"Invalid arm_runner: {arm_runner}. Must be cloud or self-hosted.")

    # Resolve runner specifications
    x86_os_spec = "[self-hosted, macOS, X64]" if x86_runner == "self-hosted" else "macos-13"
    arm_os_spec = "[self-hosted, macOS, ARM64]" if arm_runner == "self-hosted" else "macos-latest"

    # Build matrix entries
    matrix_entries = []
    
    # 1. dmg-arm64
    if arch in ("arm64", "both") and package_type in ("dmg", "both"):
        matrix_entries.append({
            "target": "dmg-arm64",
            "os": arm_os_spec,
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
            "os": arm_os_spec,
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
        "      arm_runner:",
        "        description: 'ARM64 Runner selection'",
        "        type: choice",
        "        options:",
        "          - 'cloud'",
        "          - 'self-hosted'",
        f"        default: '{arm_runner}'",
    ]
    if include_linux:
        lines.extend([
            "      build_linux_arm64:",
            "        description: 'Also build and test Linux arm64 packages (tar.gz, deb, rpm)'",
            "        type: boolean",
            "        default: true",
        ])
    lines.extend([
        "",
        "permissions:",
        "  contents: write",
    ])
    if create_release and include_linux:
        lines.extend([
            "  pages: write",
            "  id-token: write",
        ])
    lines.extend([
        "",
        "concurrency:",
        "  group: ${{ github.workflow }}-${{ github.ref }}",
        "  cancel-in-progress: false",
        "",
        "jobs:",
        "  build-matrix:",
        "    name: Build ${{ matrix.target }}",
        '    runs-on: ${{ (matrix.arch == \'arm64\' && inputs.arm_runner == \'self-hosted\') && fromJSON(\'["self-hosted", "macOS", "ARM64"]\') || ((matrix.arch == \'arm64\' && inputs.arm_runner == \'cloud\') && \'macos-latest\' || matrix.os) }}',
        "    timeout-minutes: 180",
        "    strategy:",
        "      fail-fast: false",
        "      matrix:",
        "        include:"
    ])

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
        "      - name: Set up release Go",
        "        uses: actions/setup-go@v5",
        "        with:",
        "          go-version-file: 'src/atbsys-bridge/.go-version'",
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
        "            ~/Library/Caches/ccache",
        "          key: ccache-${{ runner.os }}-${{ matrix.arch }}-${{ matrix.type }}-nuitka-4.2.2-${{ hashFiles('pyproject.toml') }}-${{ github.sha }}",
        "          restore-keys: |",
        "            ccache-${{ runner.os }}-${{ matrix.arch }}-${{ matrix.type }}-nuitka-4.2.2-${{ hashFiles('pyproject.toml') }}-",
        "            ccache-${{ runner.os }}-${{ matrix.arch }}-${{ matrix.type }}-nuitka-4.2.2-",
        "",
        "      - name: Configure ccache",
        "        run: |",
        '          mkdir -p "$HOME/Library/Caches/ccache"',
        '          echo "CCACHE_DIR=$HOME/Library/Caches/ccache" >> "$GITHUB_ENV"',
        "          if command -v ccache >/dev/null 2>&1; then",
        '            CCACHE_DIR="$HOME/Library/Caches/ccache" ccache --set-config=max_size=2G',
        '            CCACHE_DIR="$HOME/Library/Caches/ccache" ccache --zero-stats',
        "          fi",
        "",
        "      - name: Install build dependencies",
        "        run: |",
        "          python -m pip install --upgrade pip",
        "          pip install -e .",
        "          pip install 'nuitka==4.2.2' ebooklib",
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
        "          RELEASE_TAG: ${{ inputs.release_tag || (startsWith(github.ref, 'refs/tags/') && github.ref_name) || '' }}",
        '          MACOSX_DEPLOYMENT_TARGET: "12.0"',
        '          LDFLAGS: "-Wl,-needed_framework,AppKit"',
        "          APPLE_ID: ${{ secrets.APPLE_ID }}",
        "          APPLE_PASSWORD: ${{ secrets.APPLE_PASSWORD }}",
        "          APPLE_TEAM_ID: ${{ secrets.APPLE_TEAM_ID }}",
        '          BUILD_WEBENGINE: "0"',
        "",
        "      - name: Show ccache stats",
        "        if: always()",
        "        run: |",
        "          if command -v ccache >/dev/null 2>&1; then",
        "            ccache --show-stats",
        "          fi"
    ])

    if has_dmg:
        lines.extend(_generate_upload_steps_with_retry(
            step_name="Upload DMG Artifact",
            step_id_prefix="upload-dmg",
            artifact_name="dmg-${{ matrix.arch }}",
            artifact_path="build/dist/*.dmg",
            condition="matrix.type == 'dmg'",
            max_attempts=3
        ))

    if has_pkg:
        lines.extend(_generate_upload_steps_with_retry(
            step_name="Upload Intermediate Store App Bundle",
            step_id_prefix="upload-store-app",
            artifact_name="store-${{ matrix.arch }}-app",
            artifact_path="build/dist/store-${{ matrix.arch }}-app.tar.gz",
            condition="matrix.type == 'store'",
            max_attempts=3
        ))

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
            '    runs-on: ${{ inputs.arm_runner == \'self-hosted\' && fromJSON(\'["self-hosted", "macOS", "ARM64"]\') || \'macos-latest\' }}',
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
        ])

        lines.extend(_generate_download_steps_with_retry(
            step_name="Download Store ARM64 App",
            step_id_prefix="download-store-arm64",
            artifact_name="store-arm64-app",
            download_path="download/arm64",
            max_attempts=2
        ))

        lines.extend(_generate_download_steps_with_retry(
            step_name="Download Store X86_64 App",
            step_id_prefix="download-store-x86_64",
            artifact_name="store-x86_64-app",
            download_path="download/x86_64",
            max_attempts=2
        ))

        lines.extend([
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
            '          MACOSX_DEPLOYMENT_TARGET: "13.0"',
            "          RELEASE_TAG: ${{ inputs.release_tag || (startsWith(github.ref, 'refs/tags/') && github.ref_name) || '' }}",
            "          MAC_PROVISION_PROFILE_BASE64: ${{ secrets.MAC_PROVISION_PROFILE_BASE64 }}",
            "",
            "      - name: Package and Sign Universal Mac App Store PKG",
            "        run: ./scripts/ci/package_store_pkg.sh build/universal/ATBCmder.app universal",
            "        env:",
            "          APPLE_TEAM_ID: ${{ secrets.APPLE_TEAM_ID }}",
            '          MACOSX_DEPLOYMENT_TARGET: "12.0"',
            "          RELEASE_TAG: ${{ inputs.release_tag || (startsWith(github.ref, 'refs/tags/') && github.ref_name) || '' }}",
            "          MAC_PROVISION_PROFILE_BASE64: ${{ secrets.MAC_PROVISION_PROFILE_BASE64 }}",
        ])

        lines.extend(_generate_upload_steps_with_retry(
            step_name="Upload ARM64 PKG Artifact",
            step_id_prefix="upload-pkg-arm64",
            artifact_name="pkg-arm64",
            artifact_path="build/dist/*arm64.pkg",
            max_attempts=3
        ))

        lines.extend(_generate_upload_steps_with_retry(
            step_name="Upload Universal PKG Artifact",
            step_id_prefix="upload-pkg-universal",
            artifact_name="pkg-universal",
            artifact_path="build/dist/*universal.pkg",
            max_attempts=3
        ))

        lines.extend([
            "",
            "      - name: Teardown Keychain",
            "        if: always()",
            "        run: ./scripts/ci/setup_keychain.sh --cleanup",
            "",
            "      - name: Cleanup build directory",
            "        if: always()",
            "        run: rm -rf build/ download/ || true"
        ])

    if include_linux:
        lines.extend([
            "",
            "  linux-release:",
            "    name: Build & Smoke Test Linux Packages",
            "    uses: ./.github/workflows/release-linux.yml",
            "    with:",
            "      build_arm64: ${{ github.event_name != 'workflow_dispatch' || inputs.build_linux_arm64 }}",
            "    secrets: inherit",
        ])

    # Publish Release job (if user requested automated release)
    if create_release:
        release_needs = ["build-matrix"]
        if has_universal_pkg:
            release_needs.append("build-universal-pkg")
        if include_linux:
            release_needs.append("linux-release")

        needs_str = "[" + ", ".join(release_needs) + "]"
        lines.extend([
            "",
            "  publish-release:",
            "    name: Publish GitHub Release",
            f"    needs: {needs_str}",
            "    runs-on: macos-latest",
            "    timeout-minutes: 20",
            "",
            "    steps:",
            "      - name: Check out repository",
            "        uses: actions/checkout@v4",
            "",
            "      - name: Set up Python 3.12",
            "        uses: actions/setup-python@v5",
            "        with:",
            "          python-version: '3.12'",
        ])

        if has_dmg and arch in ("arm64", "both"):
            lines.extend(_generate_download_steps_with_retry(
                step_name="Download ARM64 DMG",
                step_id_prefix="download-dmg-arm64",
                artifact_name="dmg-arm64",
                download_path="release_assets",
                max_attempts=2
            ))

        if has_dmg and arch in ("x86_64", "both"):
            lines.extend(_generate_download_steps_with_retry(
                step_name="Download X86_64 DMG",
                step_id_prefix="download-dmg-x86_64",
                artifact_name="dmg-x86_64",
                download_path="release_assets",
                max_attempts=2
            ))

        if has_universal_pkg:
            lines.extend(_generate_download_steps_with_retry(
                step_name="Download ARM64 PKG",
                step_id_prefix="download-pkg-arm64",
                artifact_name="pkg-arm64",
                download_path="release_assets",
                max_attempts=2
            ))
            lines.extend(_generate_download_steps_with_retry(
                step_name="Download Universal PKG",
                step_id_prefix="download-pkg-universal",
                artifact_name="pkg-universal",
                download_path="release_assets",
                max_attempts=2
            ))

        if include_linux:
            lines.extend(_generate_download_steps_with_retry(
                step_name="Download Linux Packages",
                step_id_prefix="download-linux-packages",
                artifact_name="linux-packages",
                download_path="release_assets",
                max_attempts=2
            ))

        lines.extend([
            "",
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
            '            TAG="$(python3 -c \'import tomllib; print(tomllib.load(open("pyproject.toml", "rb"))["project"]["version"])\')"',
            "          fi",
            '          VERSION="${TAG#v}"',
            '          if [[ ! "${VERSION}" =~ ^[0-9]+\\.[0-9]+ ]]; then',
            '            VERSION="$(python3 -c \'import tomllib; print(tomllib.load(open("pyproject.toml", "rb"))["project"]["version"])\')"',
            "          fi",
            '          echo "tag=${TAG}" >> "$GITHUB_OUTPUT"',
            '          echo "version=${VERSION}" >> "$GITHUB_OUTPUT"',
            '          echo "🏷️ Target Release Tag: ${TAG} (version ${VERSION})"',
        ])

        manifest_platforms: List[str] = []
        if has_dmg and arch in ("arm64", "both"):
            manifest_platforms.append('            --platform "darwin-aarch64=*-macos-arm64.dmg" \\')
        if has_dmg and arch in ("x86_64", "both"):
            manifest_platforms.append('            --platform "darwin-x86_64=*-macos-x86_64.dmg" \\')
        if include_linux:
            manifest_platforms.extend([
                '            --platform "linux-x86_64=*-linux-x86_64.AppImage" \\',
                '            --platform "linux-x86_64-tarball=*-linux-x86_64.tar.gz" \\',
                '            --platform "linux-x86_64-deb=*-linux-x86_64.deb" \\',
                '            --platform "linux-x86_64-rpm=*-linux-x86_64.rpm" \\',
                '            --optional-platform "linux-aarch64-tarball=*-linux-arm64.tar.gz" \\',
                '            --optional-platform "linux-aarch64=*-linux-arm64.tar.gz" \\',
                '            --optional-platform "linux-aarch64-deb=*-linux-arm64.deb" \\',
                '            --optional-platform "linux-aarch64-rpm=*-linux-arm64.rpm" \\',
            ])

        if manifest_platforms:
            lines.extend([
                "",
                "      - name: Generate unified latest.json, checksums & release notes",
                "        run: |",
                "          python3 scripts/ci/generate_latest_json.py \\",
                '            --version "${{ steps.tag.outputs.version }}" \\',
                '            --tag "${{ steps.tag.outputs.tag }}" \\',
                '            --repo "${{ github.repository }}" \\',
                "            --artifacts-dir release_assets \\",
                "            --release-notes-source src/atbcmder/resources/release/ReleaseNote_en.md \\",
                "            --notes-output dist/release_notes.md \\",
                "            --write-sidecars \\",
                *manifest_platforms,
                "            --output release_assets/latest.json \\",
                "            --checksums-output release_assets/checksums.txt",
                "          cat release_assets/latest.json",
            ])

        lines.extend([
            "",
            "      - name: Create or Update GitHub Release & Upload Assets",
            "        if: startsWith(github.ref, 'refs/tags/') || inputs.release_tag != ''",
            "        env:",
            "          GH_TOKEN: ${{ secrets.GITHUB_TOKEN }}",
            '          TAG_NAME: ${{ steps.tag.outputs.tag }}',
            "        run: |",
            '          NOTES_FILE="dist/release_notes.md"',
            '          if [ ! -f "${NOTES_FILE}" ] && [ -n "${RUNNER_TEMP:-}" ] && [ -f "${RUNNER_TEMP}/release_notes.md" ]; then',
            '            mkdir -p dist',
            '            cp -f "${RUNNER_TEMP}/release_notes.md" "${NOTES_FILE}"',
            "          fi",
            '          if [ ! -f "${NOTES_FILE}" ]; then',
            '            mkdir -p dist',
            '            echo "## Release ${TAG_NAME}" > "${NOTES_FILE}"',
            "          fi",
            "          if ! gh release view \"${TAG_NAME}\" >/dev/null 2>&1; then",
            "            CREATED=0",
            "            for attempt in 1 2 3 4 5; do",
            '              echo "Release creation attempt ${attempt}/5..."',
            '              if gh release create "${TAG_NAME}" --title "${TAG_NAME}" --notes-file "${NOTES_FILE}"; then',
            "                CREATED=1",
            "                break",
            "              fi",
            "              sleep 6",
            "            done",
            '            if [ "${CREATED}" -eq 0 ]; then',
            '              echo "Failed to create GitHub Release after 5 attempts." >&2',
            "              exit 1",
            "            fi",
            "          else",
            '            gh release edit "${TAG_NAME}" --notes-file "${NOTES_FILE}" || true',
            "          fi",
            "          shopt -s nullglob",
            "          ASSETS=(release_assets/*)",
            '          if [ ${#ASSETS[@]} -eq 0 ]; then',
            '            echo "No release assets found in release_assets/." >&2',
            "            exit 1",
            "          fi",
            "          UPLOADED=0",
            "          for attempt in 1 2 3 4 5; do",
            '            echo "Asset upload attempt ${attempt}/5..."',
            '            if gh release upload "${TAG_NAME}" "${ASSETS[@]}" --clobber; then',
            "              UPLOADED=1",
            '              echo "Uploaded ${#ASSETS[@]} release assets."',
            "              break",
            "            fi",
            "            sleep 6",
            "          done",
            '          if [ "${UPLOADED}" -eq 0 ]; then',
            '            echo "Failed to upload release assets after 5 attempts." >&2',
            "            exit 1",
            "          fi",
        ])

    if create_release and include_linux:
        lines.extend([
            "",
            "  publish-linux-channels:",
            "    name: Publish Linux APT/RPM Repos & AUR",
            "    needs: [publish-release]",
            "    if: startsWith(github.ref, 'refs/tags/')",
            "    uses: ./.github/workflows/publish-linux-channels.yml",
            "    secrets: inherit",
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
        "--arm-runner",
        choices=["cloud", "self-hosted"],
        default="cloud",
        help="Default runner for arm64 builds: cloud (macos-latest) or self-hosted"
    )
    parser.add_argument(
        "--include-linux",
        choices=["yes", "no"],
        default="yes",
        help="Whether to invoke release-linux.yml and aggregate Linux artifacts (default: yes)",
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
    include_linux_bool = (opts.include_linux == "yes")
    yaml_content = generate_workflow_yaml(
        arch=opts.arch,
        package_type=opts.package_type,
        create_release=create_release_bool,
        x86_runner=opts.x86_runner,
        arm_runner=opts.arm_runner,
        include_linux=include_linux_bool,
    )

    out_path = Path(opts.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(yaml_content, encoding="utf-8")
    print(f"✅ Successfully generated workflow at: {out_path}")
    print(f"   Architecture:    {opts.arch}")
    print(f"   Package Format:  {opts.package_type}")
    print(f"   Auto Release:    {opts.create_release}")
    print(f"   x86 Runner:      {opts.x86_runner}")
    print(f"   ARM Runner:      {opts.arm_runner}")


if __name__ == "__main__":
    main()
