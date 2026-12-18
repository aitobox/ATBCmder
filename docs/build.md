# ATBCmder Build & Release Guide

This document covers local development, version management, macOS packaging (DMG and Mac App Store PKG), Swift `ATBLicenseKit` integration, CI/CD release automation, and Linux build/packaging/signing workflows.

---

## 1. Prerequisites & Compatibility Constraints

### macOS
- macOS machine with **Xcode Command Line Tools** installed (`xcode-select --install`).
- **Python 3.12** with `nuitka==4.2.2` in the packaging environment:
  - `scripts/build_app_nuitka.sh` uses the `ATBCmder` Conda environment.
  - Local DMG/Store builders use `.atb_env/bin/python` when present (otherwise `python3`).
  - CI uses `PYTHON_BIN` / `actions/setup-python`.
- **Go** available on `PATH`; release builds pin the toolchain in [`src/atbsys-bridge/.go-version`](../src/atbsys-bridge/.go-version).
- Install dependencies from the current checkout (`python -m pip install -e .`), respecting the macOS constraint `PySide6>=6.8.0,<6.10.0` in [`pyproject.toml`](../pyproject.toml) for macOS 12 compatibility.
- Apple Developer certificates in Keychain Access (for signed releases):
  - **Direct DMG distribution**: `Developer ID Application`
  - **Mac App Store (MAS)**: `3rd Party Mac Developer Application` and `3rd Party Mac Developer Installer`

### Compatibility & Verification Checks
- Keep `MACOSX_DEPLOYMENT_TARGET=12.0`. Go 1.26 is the last Go series supporting macOS 12 (release builds pin Go 1.26.10, while the bridge module's language minimum remains Go 1.25).
- Qt 6.10 and later require macOS 13+, so developer environments with newer Qt must install the project's pinned dependency constraints before packaging. The packaging scripts check the actual Python environment used by Nuitka.

```bash
python scripts/package_metadata.py --check-runtime
python scripts/build_atbsys_bridge.py --check --arch arm64
python scripts/build_atbsys_bridge.py --arch universal --output /tmp/atbsys-release/atbsys
```

All app builders compile the current `atbsys` Go source with CGO enabled and explicit architecture / minimum OS flags, then verify its Mach-O slices. Build failures preserve any previously installed helper. Repackaging verifies the existing app version and helper architecture and cannot relabel an old app as a new release. Keep the AppKit linker flag `-Wl,-needed_framework,AppKit`.

Sandboxed clean/uninstall helpers receive `ATBSYS_PLAN_HOME` pointing inside the app container for private plan files, while `--home` and safety whitelists continue to refer to the real user home.

---

## 2. Local Development

After preparing the Python 3.12+ / PySide6 `ATBCmder` Conda environment, Go, and Xcode Command Line Tools, run from the repository root:

```bash
# Build the Go helper for the current host architecture
./scripts/build_atbsys.sh

# Launch the Python UI
PYTHONPATH=src conda run -n ATBCmder python -m atbcmder.main

# Run Go bridge unit tests independently
(cd src/atbsys-bridge && go test ./...)

# Run Python test suite and lint/type gates
conda run -n ATBCmder ruff check src
conda run -n ATBCmder python -m scripts.ci.pyright_gate
QT_QPA_PLATFORM=offscreen PYTHONPATH=src:. conda run -n ATBCmder python -m pytest tests/ -q
```

`./scripts/build_atbsys.sh` updates `src/atbsys-bridge/bin/atbsys` and `~/.local/share/atbcmder/bin/atbsys`; local development prioritizes the copy inside the repository. Rebuild `atbsys` whenever Go code changes, and keep Python schemas in [`src/atbcmder/core/atbsys/schemas.py`](../src/atbcmder/core/atbsys/schemas.py) synchronized when modifying the JSON protocol.

---

## 3. Version Management

[`pyproject.toml`](../pyproject.toml) is the canonical version source. Use [`scripts/manage_version.py`](../scripts/manage_version.py) to inspect, set, or bump versions across project metadata and all nine localized release note files:

```bash
# Show current versions across managed files
python scripts/manage_version.py --show

# Set an explicit version
python scripts/manage_version.py 3.4.1

# Bump version following SemVer (patch / minor / major)
python scripts/manage_version.py --bump patch
python scripts/manage_version.py --bump minor
python scripts/manage_version.py --bump major

# Preview changes without modifying files
python scripts/manage_version.py --bump patch --dry-run
```

When `RELEASE_TAG` is supplied in CI, it must match the version in `pyproject.toml`. Build numbers derive from full Git history unless a positive integer `BUILD_NUMBER` is explicitly passed (use a higher number when resubmitting the same App Store version; shallow checkouts must fetch full history or supply `BUILD_NUMBER`).

---

## 4. macOS Packaging Architecture

### How Python and Go Are Bundled Together
The Python UI and Go helper are compiled separately and assembled into a single `.app` bundle so end users do not need Python or Go installed:

1. **Bundle the UI**: Nuitka compiles the Python entry point, Qt libraries, and resources into `.app`.
2. **Inject the System Helper**: Release scripts invoke [`scripts/build_atbsys_bridge.py`](../scripts/build_atbsys_bridge.py) to compile `atbsys` from Go source and place it at `.app/Contents/MacOS/atbsys` (keeping the compatibility alias `mole-bridge`). Compilation failures abort packaging.
3. **Sign & Distribute**: The main binary, `Contents/Frameworks/libATBLicenseKit.dylib`, and `atbsys` are signed together before packaging into a DMG or Mac App Store PKG.

Target architectures for the Python app and `atbsys` must match (`arm64` / `x86_64`); the Universal helper merges both slices using `lipo`.

### Verify the Committed App Icon
[`resource/AppIcon.icns`](../resource/AppIcon.icns) is the committed single source of truth for the macOS application icon. **Do NOT run `./scripts/build_icons.sh` during builds or releases**, as it overwrites `resource/AppIcon.icns` with a resampled variant.

All packaging scripts verify that `resource/AppIcon.icns` exists and check with `cmp -s` that `Contents/Resources/AppIcon.icns` is byte-identical. If modified locally, restore it:

```bash
git checkout -- resource/AppIcon.icns
```

### EPUB Reader Support & Bundle Size Optimization
ATBCmder includes an optional advanced EPUB reader powered by `PySide6-WebEngine`. Because WebEngine bundles the Chromium engine, it adds roughly 300 MB to the packaged DMG.

Set `BUILD_WEBENGINE=0` to exclude WebEngine and shrink the bundle to ~100 MB (falling back to the lightweight `QTextBrowser`-based EPUB reader):

```bash
# Lightweight build (~100 MB, QTextBrowser-based EPUB reader)
BUILD_WEBENGINE=0 ./scripts/build_app_dmg.sh

# Full build (includes PySide6-WebEngine, ~400 MB)
./scripts/build_app_dmg.sh
```

---

## 5. Building & Packaging on macOS

### Local Development `.app` Bundle
Build `build/ATBCmder.app` for the host architecture using Nuitka and the `ATBCmder` Conda environment:

```bash
./scripts/build_app_nuitka.sh
```

### Mac App Store (MAS) Packaging
- **Full end-to-end Store build and package** (compiles with Nuitka, injects `libATBLicenseKit.dylib` and `atbsys`, signs, and builds `build/ATBCmder.pkg`):
  1. Place your Mac App Store provisioning profile locally at `certs/ATBCmder_MAC_Profile.provisionprofile` (gitignored) and ensure `APP_CERT_NAME` and `INSTALL_CERT_NAME` in [`scripts/build_app_nuitka_for_store.sh`](../scripts/build_app_nuitka_for_store.sh) match your Keychain and provisioning profile.
  2. Run:
     ```bash
     ./scripts/build_app_nuitka_for_store.sh
     ```
- **Repackaging an existing `build/ATBCmder.app`**:
  1. Verify `APP_CERT` and `INSTALL_CERT` in [`scripts/package_mas.sh`](../scripts/package_mas.sh).
  2. Run:
     ```bash
     ./scripts/package_mas.sh
     ```
- Upload `build/ATBCmder.pkg` to App Store Connect using **Transporter**.

### Direct Distribution (DMG) & Notarization
- **Full end-to-end DMG build, signing, and optional notarization**:
  ```bash
  ./scripts/build_app_dmg.sh          # Host architecture
  ./scripts/build_app_dmg.sh arm64    # Apple Silicon DMG
  ./scripts/build_app_dmg.sh x86_64   # Intel x86_64 DMG
  ./scripts/build_app_dmg.sh all      # Both architectures
  ```
  Outputs `build/ATBCmder-<version>-macos-<arch>.dmg` and its `.sha256` sidecar.
- **Repackaging an existing `build/ATBCmder.app`**:
  1. Verify `DEV_ID_CERT` in [`scripts/package_dmg.sh`](../scripts/package_dmg.sh).
  2. Run `./scripts/package_dmg.sh`.

#### Setting Up a Keychain Notarization Profile (`xcrun notarytool`)
Apple requires an App-Specific Password rather than your primary Apple ID password:

1. **Generate an App-Specific Password**:
   - Sign in at [appleid.apple.com](https://appleid.apple.com), open **Sign-in and Security** → **App-Specific Passwords**, and generate a password (e.g., `NotaryTool`) yielding a 16-character token such as `abcd-efgh-ijkl-mnop`.
2. **Store Credentials in macOS Keychain**:
   ```bash
   xcrun notarytool store-credentials "ATBCmder-Build-IMG-profile" \
       --apple-id "your.developer@example.com" \
       --team-id "YOUR_TEAM_ID" \
       --password "abcd-efgh-ijkl-mnop"
   ```
   Wait for `Credentials saved to Keychain.`.
3. **Run the DMG Build with `NOTARY_PROFILE`**:
   ```bash
   NOTARY_PROFILE="ATBCmder-Build-IMG-profile" ./scripts/build_app_dmg.sh
   ```
   The script signs the bundle, submits the DMG to Apple's Notary Service, waits for approval, and staples the notarization ticket onto the DMG so Gatekeeper verifies it cleanly.

---

## 6. Native StoreKit Licensing Module (`swift/ATBLicenseKit`)

On macOS, ATBCmder uses the native Swift package [`swift/ATBLicenseKit`](../swift/ATBLicenseKit) with **StoreKit 2** and **Keychain Services** for Mac App Store in-app purchases and local trial management.

### Local Build & Unit Tests
Requires Xcode 15+ or Command Line Tools with Swift 5.9+:

```bash
# Build Release dynamic library (outputs swift/build/libATBLicenseKit.dylib)
./swift/build.sh

# Run Swift unit tests
(cd swift/ATBLicenseKit && swift test)
```

### StoreKit Sandbox Testing
- Configuration file: [`swift/ATBLicenseKit/ATBLicenseKit.storekit`](../swift/ATBLicenseKit/ATBLicenseKit.storekit)
- Non-consumable lifetime product ID: `com.aitobox.atbcmder.lifetime`
- Open the `.storekit` file in Xcode to simulate purchases, cancellations, and restore flows without connecting to production App Store servers.

### Python Loading Order & Packaging Integration
[`src/atbcmder/core/license_service.py`](../src/atbcmder/core/license_service.py) loads `libATBLicenseKit.dylib` via `ctypes` in the following order:
1. **Packaged App Bundle**: `{app_bundle}/Contents/Frameworks/libATBLicenseKit.dylib`
2. **Local Checkout**: `{project_root}/swift/build/libATBLicenseKit.dylib`
3. **Fallback**: If absent (for example, on Linux or in uncompiled dev checkouts), safely degrades so core file management remains usable.

Release scripts ([`scripts/ci/package_store_pkg.sh`](../scripts/ci/package_store_pkg.sh) / [`scripts/ci/build_target.sh`](../scripts/ci/build_target.sh)) copy `libATBLicenseKit.dylib` into `Contents/Frameworks/` and sign it before outer app sandbox signing.

---

## 7. Automated GitHub Actions macOS Releases

Pushing a version tag matching `v*` (e.g., `v3.4.0`) triggers [`.github/workflows/release.yml`](../.github/workflows/release.yml) using a hybrid cloud + self-hosted architecture:

```bash
git tag v3.4.0
git push origin v3.4.0
```

### Release Pipeline Overview
1. **Parallel Matrix Compilation**:
   - `arm64`: runs on `macos-latest` (or `self-hosted` ARM64 runner via `workflow_dispatch`).
   - `x86_64`: runs on the configured `[self-hosted, macOS, X64]` Intel Mac runner (free hosted Intel macOS runners are retired on GitHub).
   - Produces signed, notarized DMGs and intermediate App Store bundles per architecture.
2. **Universal 2 PKG Assembly**:
   - Merges `arm64` and `x86_64` Mach-O binaries with `lipo` via [`scripts/ci/merge_universal_app.py`](../scripts/ci/merge_universal_app.py).
   - Embeds the sandbox provisioning profile provided via `MAC_PROVISION_PROFILE_BASE64` (or a local `certs/ATBCmder_MAC_Profile.provisionprofile`).
   - Deep-signs with `3rd Party Mac Developer Application` and packages both `arm64` and `universal` PKGs with `3rd Party Mac Developer Installer` via [`scripts/ci/package_store_pkg.sh`](../scripts/ci/package_store_pkg.sh).
3. **Unified GitHub Release Publishing**:
   - Invokes [`.github/workflows/release-linux.yml`](../.github/workflows/release-linux.yml) (`linux-release` job) in parallel with macOS builds so both platforms converge into a single `publish-release` job.
   - Runs [`scripts/ci/generate_latest_json.py`](../scripts/ci/generate_latest_json.py) to extract version release notes, write missing `.sha256` sidecars, generate `checksums.txt`, and emit one unified `latest.json` manifest.
   - Attaches `ATBCmder-<version>-macos-arm64.dmg`, `ATBCmder-<version>-macos-x86_64.dmg`, `ATBCmder-<version>-macos-arm64.pkg` (`LSMinimumSystemVersion` 13.0), `ATBCmder-<version>-macos-universal.pkg` (`LSMinimumSystemVersion` 12.0), all Linux packages (`AppImage`, `tar.gz`, `deb`, `rpm`, `PKGBUILD`, `.SRCINFO`), `.sha256`/`.sig` sidecars, `checksums.txt`, `latest.json`, and (when GPG signing is configured) the flat APT repository metadata (`Packages`, `Packages.gz`, `Release`, `Release.gpg`, `InRelease`, `atbcmder.gpg`, `atbcmder.asc`).
   - Triggers [`.github/workflows/publish-linux-channels.yml`](../.github/workflows/publish-linux-channels.yml) on tag releases to deploy the GPG-signed RPM repository to GitHub Pages and push updated `PKGBUILD`/`.SRCINFO` to AUR when secrets are configured.
   - Clients check GitHub Releases `latest.json` as the primary update channel and automatically fall back to the self-hosted CDN mirror (`https://storage.aitobox.com/@s/bNAshV6G/ATBCmder`) when GitHub is unreachable or missing a matching asset.

### Required Apple Certificates & GitHub Secrets
Export these 3 certificates from Keychain Access into a password-protected `.p12` (`base64 -i ~/Downloads/certs.p12 | pbcopy`):
- `Developer ID Application`
- `3rd Party Mac Developer Application`
- `3rd Party Mac Developer Installer`

Configure the following Repository Secrets under **Settings → Secrets and variables → Actions**:
- `MAC_CERTS_P12_BASE64`: Base64-encoded `.p12` archive containing the three signing certificates.
- `MAC_CERTS_PASSWORD`: Password protecting the `.p12` file.
- `APPLE_ID`: Apple Developer account email (for `notarytool`).
- `APPLE_PASSWORD`: App-Specific Password from [appleid.apple.com](https://appleid.apple.com).
- `APPLE_TEAM_ID`: 10-character Apple Developer Team ID.
- `MAC_PROVISION_PROFILE_BASE64`: Base64-encoded Mac App Store provisioning profile for Bundle ID `com.aitobox.atbcmder` with **App Sandbox** enabled (required for CI App Store PKG signing; `certs/` is gitignored).

### Customizing the macOS Release Workflow
Regenerate `.github/workflows/release.yml` for custom architecture/package combinations using [`scripts/ci/generate_release_workflow.py`](../scripts/ci/generate_release_workflow.py):

```bash
# Example 1: ARM64 DMG only, auto-create GitHub Release on tag push
python scripts/ci/generate_release_workflow.py --arch arm64 --package-type dmg --create-release yes

# Example 2: Full matrix (ARM64 + x86_64, DMG + PKG, auto-release)
python scripts/ci/generate_release_workflow.py --arch both --package-type both --create-release yes

# Example 3: Custom x86_64 self-hosted runner label
python scripts/ci/generate_release_workflow.py --arch both --package-type both --x86-runner "my-intel-mac"
```

---

## 8. Linux Build, Packaging & Signing

The Linux edition shares the same Python source code and Go helper (`atbsys`) as macOS, with dedicated scripts under `scripts/linux/` and CI workflow [`.github/workflows/release-linux.yml`](../.github/workflows/release-linux.yml). Linux builds exclude the macOS-only `ATBLicenseKit` IAP module.

### 1. Running from Source on Linux
Requires Python 3.12, Go (version pinned in [`src/atbsys-bridge/.go-version`](../src/atbsys-bridge/.go-version)), and Qt runtime system libraries:

```bash
# Ubuntu / Debian
sudo apt install libegl1 libgl1 libfontconfig1 libxkbcommon0 libxkbcommon-x11-0 libdbus-1-3 libxcb-cursor0

# Fedora
sudo dnf install mesa-libEGL mesa-libGL fontconfig libxkbcommon libxkbcommon-x11 dbus-libs xcb-util-cursor

# Arch Linux
sudo pacman -S libglvnd fontconfig libxkbcommon libxkbcommon-x11 dbus xcb-util-cursor
```

```bash
conda create -n ATBCmder python=3.12 -y && conda activate ATBCmder
pip install -e ".[test]"
./scripts/build_atbsys.sh      # Installs atbsys to ~/.local/share/atbcmder/bin/atbsys on Linux
QT_QPA_PLATFORM="wayland;xcb" PYTHONPATH=src python -m atbcmder.main
```

`QT_QPA_PLATFORM="wayland;xcb"` prefers Wayland and falls back to X11 if unavailable (matching the packaged AppImage `AppRun` entrypoint).

### 2. Building All Linux Release Artifacts Locally
Linux release builds target two CPU architectures. Each one is built inside an old-glibc container so the result runs on every distribution at or above that floor:

| Architecture | Build image | PySide6 | Minimum glibc | Minimum GLIBCXX | Formats |
|---|---|---|---|---|---|
| `x86_64` | `quay.io/pypa/manylinux_2_28_x86_64` | From `pyproject.toml` | 2.28 | 3.4.25 | AppImage, tarball, deb, rpm, AUR |
| `arm64` | `python:3.12-bullseye` (on an arm64 host) | `6.8.0.2` (pinned) | 2.31 | 3.4.28 | tarball, deb, rpm |

The arm64 build pins `PySide6==6.8.0.2` (with matching `PySide6_Essentials`, `PySide6_Addons` and `shiboken6`) through a pip constraints file, because later aarch64 wheels require a newer glibc than Debian Bullseye ships. `pyproject.toml` itself is not changed.

Reproduce the `x86_64` CI build locally with Docker or Podman:

```bash
docker run --rm -it -v "$PWD":/src -w /src quay.io/pypa/manylinux_2_28_x86_64 bash
# Inside container (with Go from .go-version, nfpm, appimagetool, patchelf and
# the xcb-util* packages from EPEL installed):
export PYTHON_BIN=/opt/python/cp312-cp312/bin/python
"$PYTHON_BIN" -m pip install -e . nuitka==4.2.2 ebooklib
bash scripts/linux/build_atbsys_linux.sh      # Static CGO_ENABLED=0 atbsys binary
bash scripts/linux/build_nuitka_linux.sh      # Nuitka standalone bundle + portable XCB glue libraries
bash scripts/linux/prune_linux_bundle.sh      # Prune unused Qt modules and data
"$PYTHON_BIN" scripts/linux/verify_linux_abi.py --arch x86_64 build/linux/atbcmder.dist
TARGET_ARCH=x86_64 PACKAGE_FORMATS=all bash scripts/linux/package_all_linux.sh
```

Reproduce the `arm64` build on an arm64 machine (or under QEMU emulation):

```bash
docker run --rm -it -v "$PWD":/src -w /src python:3.12-bullseye bash
# Inside container (with Go from .go-version installed):
apt-get update && apt-get install -y patchelf ccache file binutils \
    libxcb-cursor0 libxcb-util1 libxcb-image0 libxcb-render-util0 \
    libxcb-keysyms1 libxcb-icccm4 libxcb-shape0 libxcb-xinerama0 libxcb-xinput0
export PYTHON_BIN=python3
printf 'PySide6==6.8.0.2\nPySide6_Essentials==6.8.0.2\nPySide6_Addons==6.8.0.2\nshiboken6==6.8.0.2\n' > /tmp/arm64-constraints.txt
"$PYTHON_BIN" -m pip install -c /tmp/arm64-constraints.txt -e . nuitka==4.2.2 ebooklib
GOARCH=arm64 bash scripts/linux/build_atbsys_linux.sh
bash scripts/linux/build_nuitka_linux.sh
bash scripts/linux/prune_linux_bundle.sh
"$PYTHON_BIN" scripts/linux/verify_linux_abi.py --arch arm64 build/linux/atbcmder.dist
TARGET_ARCH=arm64 PACKAGE_FORMATS=all bash scripts/linux/package_all_linux.sh
```

`TARGET_ARCH` accepts `x86_64` (or `amd64`) and `arm64` (or `aarch64`). `PACKAGE_FORMATS` defaults to `all` (which builds `tarball`, `deb`, `rpm` on both architectures, plus `AppImage` and `PKGBUILD`/`.SRCINFO` on `x86_64`); set `PACKAGE_FORMATS=tarball` when `nfpm` is not installed.

Artifacts are written to `build/linux/out/` (or `dist/` in CI), each stamped with an `install_source` marker used by the in-app updater:

| Artifact | Description | `install_source` |
|---|---|---|
| `ATBCmder-<ver>-linux-x86_64.AppImage` | Single-file portable AppImage (`x86_64`) | `appimage` |
| `ATBCmder-<ver>-linux-x86_64.tar.gz` | Extract-and-run portable tarball (`x86_64`) | `tarball` |
| `ATBCmder-<ver>-linux-arm64.tar.gz` | Extract-and-run portable tarball (`arm64`) | `tarball` |
| `ATBCmder-<ver>-linux-x86_64.deb` | Debian / Ubuntu package (`x86_64`) | `deb` |
| `ATBCmder-<ver>-linux-arm64.deb` | Debian / Ubuntu package (`arm64`) | `deb` |
| `ATBCmder-<ver>-linux-x86_64.rpm` | Fedora / openSUSE package (`x86_64`) | `rpm` |
| `ATBCmder-<ver>-linux-arm64.rpm` | Fedora / openSUSE package (`arm64`) | `rpm` |
| `PKGBUILD`, `.SRCINFO` | AUR recipe for `atbcmder-bin` (tarball-backed) | `aur` |

Each portable tarball unpacks into a single `ATBCmder-<ver>-linux-<arch>/` folder that holds the Nuitka bundle, a `bin/atbcmder` launcher (it resolves symlinks, so it can be linked into `~/.local/bin` or `/usr/local/bin`, and defaults `QT_QPA_PLATFORM` to `wayland;xcb`), and a `README.txt` that states the architecture and the glibc / GLIBCXX floor.

#### Portable library bundling and the ABI gate
- [`scripts/linux/bundle_portable_libs.sh`](../scripts/linux/bundle_portable_libs.sh) runs at the end of `build_nuitka_linux.sh` (skip it with `SKIP_BUNDLE_PORTABLE_LIBS=1`). It copies `libxcb-cursor.so.0` (required) and the other XCB glue libraries Qt's `xcb` platform plugin needs (`libxcb-util`, `-image`, `-render-util`, `-keysyms`, `-icccm`, `-shape`, `-xinerama`, `-xinput`) into the bundle, and sets `$ORIGIN` rpaths with `patchelf` so the plugin finds them. Host-provided libraries (glibc, libstdc++, the GL/EGL stack, fontconfig, X11/libxcb core, Wayland, GLib) are never bundled. `PORTABLE_LIB_SEARCH_DIRS` overrides where it looks.
- [`scripts/linux/verify_linux_abi.py`](../scripts/linux/verify_linux_abi.py) reads every ELF file in the bundle with `readelf` and fails if a file is built for the wrong machine, needs a `GLIBC_*` or `GLIBCXX_*` symbol version above the floor, or links a library that is neither bundled nor on the host allowlist. Override the floors with `--max-glibc` / `--max-glibcxx`, and the `readelf` binary with `READELF`.

#### Release workflow
[`.github/workflows/release-linux.yml`](../.github/workflows/release-linux.yml) is invoked by [`.github/workflows/release.yml`](../.github/workflows/release.yml) on version tags (`workflow_call`) and can also be triggered manually via `workflow_dispatch`:

1. `build-packages` builds, checks and packages `x86_64` and uploads the `linux-packages-x86_64` artifact.
2. `build-packages-arm64` does the same for `arm64` (`tar.gz`, `deb`, `rpm`) on an `ubuntu-24.04-arm` runner and uploads `linux-packages-arm64`. On manual runs it can be turned off with the `build_arm64` input (default `true`).
3. `smoke-test` and `smoke-test-arm64` install the native `.deb`/`.rpm` (and `x86_64` AppImage) packages on Debian 12, Ubuntu 22.04, Fedora and openSUSE Leap. `smoke-test-tarball-x86_64` and `smoke-test-tarball-arm64` run each tarball on bare containers with only the desktop runtime installed (`smoke_test_packages.sh dist tarball-clean`), which proves the bundled XCB libraries are enough.
4. `publish-linux-release` merges both architectures into `linux-packages`. When `LINUX_REPO_GPG_PRIVATE_KEY` is configured, it runs [`scripts/linux/build_linux_repos.sh`](../scripts/linux/build_linux_repos.sh) to sign the `.rpm` files, build the flat APT repository metadata (`Packages`, `Packages.gz`, `Release`, `Release.gpg`, `InRelease`, `atbcmder.gpg`, `atbcmder.asc`), generate the GitHub Pages RPM repository (`linux-repo-pages` artifact), and re-run `sign_artifacts.py` so `.rpm.sha256` and `.rpm.sig` match the GPG-signed RPMs.
5. [`.github/workflows/publish-linux-channels.yml`](../.github/workflows/publish-linux-channels.yml) deploys `linux-repo-pages` to GitHub Pages (`https://aitobox.github.io/ATBCmder/`) and pushes `PKGBUILD` + `.SRCINFO` to AUR (`atbcmder-bin`) via [`scripts/linux/publish_aur.sh`](../scripts/linux/publish_aur.sh). When the optional GPG or AUR secrets are unset, those steps skip cleanly without failing the release. You can also trigger `publish-linux-channels.yml` manually (`workflow_dispatch`) against an existing release tag.

[`scripts/linux/smoke_test_packages.sh`](../scripts/linux/smoke_test_packages.sh) installs and smoke-tests each format and can be run locally against a `dist/` folder.

### 3. Self-Hosted APT/RPM GPG Keys, GitHub Pages, & AUR Publishing
All channel secrets are optional; missing secrets cause CI to skip the corresponding channel cleanly.

1. **APT & RPM Repository GPG Key (`LINUX_REPO_GPG_PRIVATE_KEY`, optional `LINUX_REPO_GPG_PASSPHRASE`)**:
   - Generate a dedicated RSA 4096 or Ed25519 signing key:
     ```bash
     gpg --quick-generate-key "ATBCmder Release Signing <cmder@aitobox.com>" rsa4096 sign,cert 0
     gpg --armor --export-secret-keys cmder@aitobox.com
     ```
   - Save the ASCII-armored private key in GitHub **Settings → Secrets and variables → Actions → `LINUX_REPO_GPG_PRIVATE_KEY`** (and `LINUX_REPO_GPG_PASSPHRASE` if you set a passphrase).
   - Enable GitHub Pages under **Settings → Pages → Source: GitHub Actions**.
2. **AUR SSH Key (`AUR_SSH_PRIVATE_KEY`)**:
   - Generate an Ed25519 SSH keypair (`ssh-keygen -t ed25519 -C "aur-atbcmder"`), add the public key to your [AUR account](https://aur.archlinux.org), and initialize the `atbcmder-bin` AUR repository once if it does not yet exist.
   - Store the private key in GitHub Actions secret `AUR_SSH_PRIVATE_KEY`.

### 4. Update Integrity & Optional Ed25519 Signing Keys
AppImage and tarball installations support in-app updates from GitHub Releases (primary) or the self-hosted CDN (fallback). By default, downloads are verified over HTTPS against the published SHA-256 checksum (`latest.json` / `.sha256`). Optionally, an Ed25519 signature covering the exact artifact filename and its SHA-256 digest can be enforced:

1. **Generate a keypair once** on a trusted machine:
   ```bash
   python3 scripts/linux/sign_artifacts.py --keygen
   ```
   This prints `LINUX_UPDATE_SIGNING_KEY=` (64-hex private seed) and `LINUX_UPDATE_PUBLIC_KEY_HEX=` (64-hex public key).
2. Store `LINUX_UPDATE_SIGNING_KEY` in GitHub **Settings → Secrets and variables → Actions**. Never commit the private key.
3. Place the public key in `LINUX_UPDATE_PUBLIC_KEY_HEX` inside [`src/atbcmder/core/update_signing.py`](../src/atbcmder/core/update_signing.py).

When `LINUX_UPDATE_PUBLIC_KEY_HEX` is empty, writable AppImage and tarball installs verify HTTPS downloads using SHA-256; once a public key is configured, the updater automatically requires and verifies `.sig` sidecars as well.

To rotate keys: run `--keygen` again, ship a transitional release signed by the old key containing the new public key (or ask users to update manually once), then switch the secret.

### 5. Publishing to the Fallback CDN Mirror
Tag builds publish every macOS and Linux asset plus `latest.json` and `checksums.txt` to GitHub Releases automatically. To keep the self-hosted fallback CDN mirror synchronized, upload the macOS DMGs and all files from the merged `linux-packages` workflow artifact (both architectures) together with their `.sha256` (and optional `.sig`) sidecars **flat** (no subdirectories) into `https://storage.aitobox.com/@s/bNAshV6G/ATBCmder`. The in-app updater selects the artifact matching the host OS, CPU architecture, and Linux `install_source`.

### 6. Linux v1 Known Limitations
- **Input methods**: Bundled PySide6 builds ship IBus and Compose input-method plugins. Wayland sessions use Qt's native `text-input` protocol. On X11 with `fcitx5`, set `QT_IM_MODULE=ibus` to use fcitx5's IBus compatibility frontend; bundled `fcitx5-qt` support is planned for a future release.
- **Global hotkeys**: Wayland restricts applications from capturing global shortcuts, so global hotkeys are disabled under Wayland (logged at startup) and active under X11.
