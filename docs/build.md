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
  Outputs `build/ATBCmder-<version>-<arch>.dmg` and its `.sha256` sidecar.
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
3. **GitHub Release Publishing**:
   - Attaches `ATBCmder-<version>-arm64.dmg`, `ATBCmder-<version>-x86_64.dmg`, `ATBCmder-<version>-arm64.pkg` (`LSMinimumSystemVersion` 13.0), and `ATBCmder-<version>-universal.pkg` (`LSMinimumSystemVersion` 12.0).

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
Release builds run inside `quay.io/pypa/manylinux_2_28_x86_64` so binaries run across distributions with glibc 2.28+. Reproduce CI locally using Docker or Podman:

```bash
docker run --rm -it -v "$PWD":/src -w /src quay.io/pypa/manylinux_2_28_x86_64 bash
# Inside container (with Go from .go-version, nfpm, and appimagetool installed):
export PYTHON_BIN=/opt/python/cp312-cp312/bin/python
"$PYTHON_BIN" -m pip install -e . nuitka==4.2.2 ebooklib
bash scripts/linux/build_atbsys_linux.sh      # Static CGO_ENABLED=0 atbsys binary
bash scripts/linux/build_nuitka_linux.sh      # Nuitka standalone Python UI bundle
bash scripts/linux/prune_linux_bundle.sh      # Prune unused Qt modules and data
bash scripts/linux/package_all_linux.sh       # Build all 5 package formats below
```

Artifacts are written to `build/linux/out/` (or `dist/` in CI), each stamped with an `install_source` marker used by the in-app updater:

| Artifact | Description | `install_source` |
|---|---|---|
| `ATBCmder-<ver>-x86_64.AppImage` | Single-file portable AppImage | `appimage` |
| `ATBCmder-<ver>-linux-x86_64.tar.gz` | Extract-and-run tarball | `tarball` |
| `atbcmder_<ver>_amd64.deb` | Debian / Ubuntu package | `deb` |
| `atbcmder-<ver>-1.x86_64.rpm` | Fedora / openSUSE package | `rpm` |
| `PKGBUILD` | AUR recipe for `atbcmder-bin` (tarball-backed) | `aur` |

[`scripts/linux/smoke_test_packages.sh`](../scripts/linux/smoke_test_packages.sh) installs and smoke-tests each format; CI executes it across Debian 12, Ubuntu 22.04, Fedora, and openSUSE Leap.

### 3. Ed25519 Update Signing Keys
AppImage and tarball installations support in-app updates verified against an Ed25519 signature covering the exact artifact filename and its SHA-256 digest:

1. **Generate a keypair once** on a trusted machine:
   ```bash
   python3 scripts/linux/sign_artifacts.py --keygen
   ```
   This prints `LINUX_UPDATE_SIGNING_KEY=` (64-hex private seed) and `LINUX_UPDATE_PUBLIC_KEY_HEX=` (64-hex public key).
2. Store `LINUX_UPDATE_SIGNING_KEY` in GitHub **Settings → Secrets and variables → Actions**. Never commit the private key.
3. Place the public key in `LINUX_UPDATE_PUBLIC_KEY_HEX` inside [`src/atbcmder/core/update_signing.py`](../src/atbcmder/core/update_signing.py).

While `LINUX_UPDATE_PUBLIC_KEY_HEX` is empty, the Linux updater notifies users of new versions and links to the download page without auto-installing. Tag builds (`v*`) require `LINUX_UPDATE_SIGNING_KEY` (`sign_artifacts.py --require-key`).

To rotate keys: run `--keygen` again, ship a transitional release signed by the old key containing the new public key (or ask users to update manually once), then switch the secret.

### 4. Publishing to the Download Mirror
Upload all artifacts from the `linux-packages` workflow artifact together with their `.sha256` and `.sig` sidecars **flat** (no subdirectories) into `https://storage.aitobox.com/@s/atbcenter/ATBCmder`, alongside the macOS DMGs.

### 5. Linux v1 Known Limitations
- **Input methods**: Bundled PySide6 builds ship IBus and Compose input-method plugins. Wayland sessions use Qt's native `text-input` protocol. On X11 with `fcitx5`, set `QT_IM_MODULE=ibus` to use fcitx5's IBus compatibility frontend; bundled `fcitx5-qt` support is planned for a future release.
- **Global hotkeys**: Wayland restricts applications from capturing global shortcuts, so global hotkeys are disabled under Wayland (logged at startup) and active under X11.
