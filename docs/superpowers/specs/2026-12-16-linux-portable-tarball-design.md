# ATBCmder Linux Portable Tarball Releases (x86_64 & arm64) — Design

Date: 2026-12-16 · Status: awaiting approval

## 1. Intent
Deliver self-contained, extract-and-run Linux binary `.tar.gz` releases for **both `x86_64` and `arm64`** (similar to Antigravity's Linux binary tarballs), with explicit, CI-enforced `glibc` / `GLIBCXX` compatibility floors so users on mainstream Linux distributions can download, unpack, and launch ATBCmder directly without installing system packages.

## 2. Goals / Non-goals / Anti-goals
**Goals**
- Publish two portable Linux binary tarballs on every release:
  - `ATBCmder-<ver>-linux-x86_64.tar.gz` — baseline **glibc >= 2.28, GLIBCXX >= 3.4.25** (Ubuntu 20.04+, Debian 10+, Fedora 36+, RHEL/Alma/Rocky 8+, openSUSE 15+).
  - `ATBCmder-<ver>-linux-arm64.tar.gz` — baseline **glibc >= 2.31, GLIBCXX >= 3.4.28** (Ubuntu 20.04+, Debian 11+, Raspberry Pi OS Bullseye/Bookworm/Trixie, Fedora 36+, RHEL/Alma/Rocky 9+).
- Each tarball ships with `.sha256` and Ed25519 `.sig` sidecars.
- True extract-and-run UX: `bin/atbcmder` launcher script (symlink-safe, defaults `QT_QPA_PLATFORM=wayland;xcb`), bundled non-core Qt/XCB glue libraries (notably `libxcb-cursor.so.0`), static `atbsys` bridge for the matching architecture, license files, and a short `README.txt`.
- Automated CI ELF ABI gate verifying `GLIBC` / `GLIBCXX` symbol upper bounds and ELF machine architecture on every build.
- Dedicated clean-container tarball smoke tests (run without pre-installing `.deb`/`.rpm` or `libxcb-cursor0`) on both `x86_64` and `arm64`.
- Architecture-aware Linux auto-updater (`upgrade_manager.py`) matching `x86_64` vs. `arm64` (from `platform.machine()`) so each architecture only sees and self-updates to its own tarball.

**Non-goals**
- ARM64 `.deb`, `.rpm`, `.AppImage`, or AUR `PKGBUILD` (Approach 1 keeps those `x86_64`-only for now).
- Compiling Qt6 / PySide6 from source to push ARM64 down from glibc 2.31 to glibc 2.28.
- Changing any existing macOS features, CI workflows, or packaging scripts.
- Bundling core GPU/system libraries (`libc`, `libstdc++`, `libGL`, `libEGL`, `libdrm`, `libfontconfig`, `libdbus-1`).

**Anti-goals (failure even if it technically works)**
- Tarball only passing smoke tests because `.deb` ran first in the same container and pre-installed missing shared libraries.
- A wheel upgrade silently bumping the tarball's `GLIBC` or `GLIBCXX` requirement above the documented floor without CI catching it.
- An `arm64` user downloading an `x86_64` update (or vice versa) from the shared CDN directory.
- Breaking existing `x86_64` `.deb`/`.rpm`/`.AppImage`/AUR `PKGBUILD` packaging or macOS CI/packaging.

## 3. Constraints
- Epic `#420` already delivered `scripts/linux/*`, `packaging/linux/*`, `.github/workflows/release-linux.yml`, `src/atbcmder/core/upgrade_manager.py`, and `src/atbcmder/core/update_signing.py` for `x86_64`.
- PyPI has no `manylinux_2_28_aarch64` wheel for PySide6. `PySide6==6.8.0.2` (plus `PySide6_Essentials`, `PySide6_Addons`, `shiboken6` `6.8.0.2`) is the latest release providing `manylinux_2_31_aarch64` (glibc >= 2.31); `6.8.1`–`6.9.3` require `manylinux_2_39_aarch64` (glibc >= 2.39, dropping Ubuntu 22.04 and Debian 12).
- The repository is currently private (`isPrivate: true`), with open-source AGPLv3 / Commercial dual-licensing docs prepared (`b1c7c5d4`), and will transition to public to unlock GitHub's free native `ubuntu-24.04-arm` runners.
- Existing test `tests/packaging/test_ci_workflow_lint.py::test_pyproject_pyside6_architecture_split` asserts `pyproject.toml` admits PySide6 6.10 on `linux/arm64`, so ARM64's `6.8.0.2` pin belongs in the ARM64 release build script/CI rather than tightening `pyproject.toml`.

## 4. Approaches (decided with the user)
### 4.1 ARM64 build runner
| Option | Trade-off |
|---|---|
| **A. Native `ubuntu-24.04-arm` runner once repo goes public (chosen)** | Fast, zero extra hardware, identical CI UX to `x86_64`; include a `workflow_dispatch` toggle (`build_arm64`) so manual `x86_64`-only runs still work before the repo is flipped public |
| B. Self-hosted ARM64 runner / local Lima VM | Works while private, adds manual or host maintenance |
| C. QEMU emulation on `ubuntu-24.04` | Extremely slow for Nuitka C compilation (2–4 hours, timeout risk) |

### 4.2 ARM64 PySide6 / glibc floor
| Option | Trade-off |
|---|---|
| **1. Pin `PySide6==6.8.0.2` (`manylinux_2_31_aarch64`) (chosen)** | **glibc >= 2.31, GLIBCXX >= 3.4.28**; covers Ubuntu 20.04+, Debian 11+, Raspberry Pi OS Bullseye+, RHEL 9+, Fedora 36+; simple wheel install |
| 2. Latest `PySide6 6.9.x` (`manylinux_2_39_aarch64`) | Requires glibc >= 2.39; drops Ubuntu 22.04, Debian 12, Raspberry Pi OS Bookworm |
| 3. Build Qt6 + PySide6 from source on `manylinux_2_28_aarch64` | Matches glibc 2.28, but multi-hour builds and high maintenance |

### 4.3 Packaging scope
| Option | Trade-off |
|---|---|
| **1. Dual-arch portable `.tar.gz` (`x86_64` + `arm64`), keep existing `x86_64` multi-format (chosen)** | Directly delivers Antigravity-style extract-and-run tarballs for both architectures with minimal CI surface; ARM64 skips `deb`/`rpm`/`AppImage` |
| 2. Full format set (`tar.gz`/`deb`/`rpm`/`AppImage`) on ARM64 too | Doubles packaging scripts, smoke-test matrix, and CDN artifacts |
| 3. Drop `deb`/`rpm`/`AppImage` on `x86_64` | Discards working Epic `#420` deliverables |

### 4.4 CI artifact merging & GitHub Release publishing
| Option | Trade-off |
|---|---|
| **A. Merge into one `linux-packages` artifact after smoke tests pass + attach to GitHub Release on tags (chosen)** | Maintainer downloads a single flat bundle for CDN upload; public GitHub Releases automatically expose both `x86_64` and `arm64` assets via idempotent `softprops/action-gh-release@v2` |
| B. Merge into `linux-packages` only, no GitHub Release upload | CDN-only distribution; keeps workflow read-only |
| C. Keep separate `linux-packages-x86_64` and `linux-packages-arm64` artifacts | No fan-in job, extra manual download step for CDN sync |

## 5. Decided design

### 5.1 Artifact naming & tarball layout
- Artifacts uploaded to CDN (`https://storage.aitobox.com/@s/atbcenter/ATBCmder`):
  - `ATBCmder-<ver>-linux-x86_64.tar.gz` (+ `.sha256`, `.sig`)
  - `ATBCmder-<ver>-linux-arm64.tar.gz` (+ `.sha256`, `.sig`)
  - Existing `x86_64` artifacts unchanged: `ATBCmder-<ver>-x86_64.AppImage`, `atbcmder_<ver>_amd64.deb`, `atbcmder-<ver>-1.x86_64.rpm`, `PKGBUILD`.
- Top-level directory inside each tarball matches the archive stem (`ATBCmder-<ver>-linux-<arch>/`):
  - `bin/atbcmder` *(planner's call)* — POSIX `sh` launcher script resolving symlinks (`readlink -f`), defaulting `QT_QPA_PLATFORM="${QT_QPA_PLATFORM:-wayland;xcb}"`, and `exec "$APP_DIR/ATBCmder" "$@"` (placed under `bin/` to avoid colliding with Nuitka's sibling `atbcmder/` package-data directory, matching VS Code / Antigravity's `bin/` convention; users may run `./bin/atbcmder`, add `bin/` to `PATH`, symlink `bin/atbcmder` into `/usr/local/bin/atbcmder`, or invoke `./ATBCmder` directly).
  - `ATBCmder` — Nuitka standalone executable (`EM_X86_64` or `EM_AARCH64`).
  - `atbsys` — static Go helper (`CGO_ENABLED=0`, matching `GOARCH=amd64` or `arm64`).
  - `install_source` — contains `tarball`.
  - `LICENSE`, `LICENSE-COMMERCIAL.md`, `README.txt` (quick start + documented glibc/GLIBCXX floor + optional desktop integration note).
  - `atbcmder.desktop`, `atbcmder.svg`, `atbcmder.png` (retained for AUR on `x86_64` and optional user desktop integration).

### 5.2 Shared library bundling & Host ABI contract
- **Host OS must provide (standard Linux desktop libraries, never bundled):**
  - `x86_64`: `glibc >= 2.28`, `libstdc++` (`GLIBCXX >= 3.4.25`), `libgcc_s`, `libGL.so.1`, `libEGL.so.1`, `libfontconfig.so.1`, `libdbus-1.so.3`, `libxkbcommon.so.0`, `libxkbcommon-x11.so.0`, core X11/Wayland client libs (`libX11.so.6`, `libxcb.so.1`).
  - `arm64`: `glibc >= 2.31`, `libstdc++` (`GLIBCXX >= 3.4.28`), plus the same desktop libraries.
- **Tarball must bundle (not guaranteed on minimal or older distros):**
  - Python 3.12 runtime, PySide6/Qt6 shared libs & plugins (`platforms`, `platforminputcontexts`, `wayland-*`, `xcbglintegrations`, `imageformats`, `iconengines`, `tls`, `multimedia`), and `libxcb-cursor.so.0` plus any `libxcb-util`/`libxcb-image`/`libxcb-render-util`/`libxcb-keysyms`/`libxcb-icccm`/`libxcb-shape` glue libraries needed by `libqxcb.so` that are absent from minimal Ubuntu 20.04/22.04 or Fedora installs.
  - Note: `libxcb-cursor0` is not even in Ubuntu 20.04 apt repositories, so bundling it into `atbcmder.dist` is required for X11 launch on Ubuntu 20.04.

### 5.3 Build environments & scripts (`scripts/linux/`)
- **`x86_64`:** Continues building in `quay.io/pypa/manylinux_2_28_x86_64` (`glibc 2.28`, `GLIBCXX_3.4.25` via `libstdc++_nonshared.a`), Python 3.12, `nuitka==4.2.2`, `GOARCH=amd64`.
- **`arm64`:** Builds on `ubuntu-24.04-arm` inside `python:3.12-bullseye` (`Debian 11 arm64v8`: `glibc 2.31`, GCC 10 / `GLIBCXX_3.4.28`, official CPython 3.12 pre-installed), installing `PySide6==6.8.0.2` (and matching `shiboken6==6.8.0.2`), `nuitka==4.2.2`, and `GOARCH=arm64`.
- Generalize `scripts/linux/build_nuitka_linux.sh` and `scripts/linux/package_all_linux.sh` via `TARGET_ARCH` (`x86_64` | `arm64`, defaulting to host arch normalized to `x86_64`/`arm64`) and `PACKAGE_FORMATS` (default `all` on `x86_64`; `tarball` on `arm64`):
  - `build_atbsys_linux.sh` already accepts `GOARCH` (`amd64` / `arm64`).
  - Add `scripts/linux/verify_linux_abi.py`: scans every ELF binary and `.so` in `atbcmder.dist` using `readelf`, failing the build if:
    1. Any ELF header machine does not match `TARGET_ARCH` (`EM_X86_64` vs `EM_AARCH64`).
    2. Any required `GLIBC_*` version exceeds `2.28` (`x86_64`) or `2.31` (`arm64`).
    3. Any required `GLIBCXX_*` version exceeds `3.4.25` (`x86_64`) or `3.4.28` (`arm64`).
    4. Any `DT_NEEDED` library is neither inside `atbcmder.dist` nor in the explicit Host ABI allowlist (catching unbundled libraries like `libxcb-cursor.so.0` before packaging).

### 5.4 CI workflow, isolated clean-container smoke tests & release publishing (`.github/workflows/release-linux.yml`)
- Workflow-level `permissions: contents: read`; only the final `publish-linux-release` job requests `permissions: contents: write`.
- `build-packages-x86_64` (on `ubuntu-24.04`, container `quay.io/pypa/manylinux_2_28_x86_64`): produces all 5 formats (`tar.gz`, `AppImage`, `deb`, `rpm`, `PKGBUILD`) + `.sha256`/`.sig`, uploads intermediate artifact `linux-packages-x86_64`.
- `build-packages-arm64` (on `ubuntu-24.04-arm`, container `python:3.12-bullseye`): gated by `github.event_name != 'workflow_dispatch' || inputs.build_arm64` (with `workflow_dispatch` boolean input `build_arm64`, default `true`), produces `ATBCmder-<ver>-linux-arm64.tar.gz` + `.sha256`/`.sig`, uploads intermediate artifact `linux-packages-arm64`.
- Isolated clean-container tarball smoke-test jobs that do **not** install `.deb` or `.rpm` first (installing only bare host desktop runtime packages, explicitly excluding `libxcb-cursor0`):
  - `smoke-test-tarball-x86_64`: `almalinux:8` (glibc 2.28 / GLIBCXX 3.4.25), `ubuntu:20.04`, `ubuntu:24.04`, `fedora:latest`.
  - `smoke-test-tarball-arm64` (on `ubuntu-24.04-arm`, same `build_arm64` gate): `debian:11` (glibc 2.31), `ubuntu:20.04`, `ubuntu:24.04`, `fedora:latest`.
  - Existing `x86_64` `deb`/`rpm`/`appimage` smoke tests stay intact.
- Each tarball smoke test unpacks the archive into a fresh directory, runs `./bin/atbcmder --version`, `./bin/atbcmder --smoke-test`, `./ATBCmder --version`, `./atbsys --version`, and checks `install_source == tarball`, `LICENSE`, `LICENSE-COMMERCIAL.md`, and `README.txt`.
- `publish-linux-release` fan-in job (`needs: [smoke-test, smoke-test-tarball-x86_64, smoke-test-tarball-arm64]`, `if: always() && !contains(needs.*.result, 'failure') && !contains(needs.*.result, 'cancelled') && needs.smoke-test.result == 'success' && needs.smoke-test-tarball-x86_64.result == 'success'` so it succeeds both when ARM64 runs and passes, and when ARM64 is intentionally skipped via `build_arm64=false`):
  1. Downloads `linux-packages-x86_64` (and `linux-packages-arm64` when built) into one flat directory and uploads a single combined `linux-packages` workflow artifact (keeping CDN flat upload identical for maintainers).
  2. On tag pushes (`startsWith(github.ref, 'refs/tags/')`), attaches all merged Linux files to the GitHub Release via `softprops/action-gh-release@v2` (idempotent alongside macOS `release.yml`, appending assets to the same release tag without overwriting macOS DMGs/PKGs).

### 5.5 Architecture-aware auto-updater (`src/atbcmder/core/upgrade_manager.py`)
- Add `normalize_linux_arch(machine: str | None = None) -> str` mapping `x86_64`/`amd64` -> `"x86_64"` and `aarch64`/`arm64` -> `"arm64"` (falling back to lowercased raw string).
- Parameterize `_LINUX_ARTIFACT_RES` / `_artifact_matcher(..., arch=None)` and `fetch_latest_version(..., arch=None)` by Linux architecture:
  - `x86_64`: unchanged patterns (`ATBCmder-<ver>-linux-x86_64.tar.gz`, `x86_64.AppImage`, `amd64.deb`, `x86_64.rpm`).
  - `arm64`: matches `ATBCmder-<ver>-linux-arm64.tar.gz` (for `tarball` and `unknown`); never selects `x86_64` artifacts.
- `sanitize_linux_artifact_filename()` accepts both `x86_64` and `arm64` tarballs.
- `install_linux_tarball()` works unchanged because the archive root matches `ATBCmder-<ver>-linux-arm64` and contains `ATBCmder` + `atbcmder` + `install_source`.
- `sign_artifacts.py` works unchanged (already signs every `.tar.gz` in the output directory).

### 5.6 Documentation
- Update `docs/build.md`, `README.md`, and `docs/guide/en/download.md` (and localized counterparts if applicable) with a clear Linux portable tarball table listing both architectures (`x86_64` and `arm64`), their exact `glibc` / `GLIBCXX` floors, supported distributions, and 2-step `tar -xzf` + `./bin/atbcmder` instructions.

## 6. Acceptance criteria
- `release-linux.yml` produces `ATBCmder-<ver>-linux-x86_64.tar.gz` and `ATBCmder-<ver>-linux-arm64.tar.gz` (plus `.sha256` and `.sig`) alongside all existing `x86_64` formats, merges them into a single `linux-packages` workflow artifact only after smoke tests pass, and attaches them to the GitHub Release on tag pushes.
- `verify_linux_abi.py` passes on both architectures (`x86_64`: `GLIBC <= 2.28`, `GLIBCXX <= 3.4.25`, `EM_X86_64`; `arm64`: `GLIBC <= 2.31`, `GLIBCXX <= 3.4.28`, `EM_AARCH64`; zero unbundled non-host `DT_NEEDED` libs).
- Isolated clean-container tarball smoke tests pass on `almalinux:8`, `ubuntu:20.04`, `ubuntu:24.04`, `fedora:latest` (`x86_64`) and `debian:11`, `ubuntu:20.04`, `ubuntu:24.04`, `fedora:latest` (`arm64`) without pre-installing `.deb`/`.rpm` or `libxcb-cursor0`.
- `upgrade_manager.py` unit tests confirm `x86_64` and `arm64` tarballs coexist cleanly on the shared CDN directory and each architecture downloads/installs only its matching archive.
- Zero regressions on macOS tests, macOS workflows, and `x86_64` `deb`/`rpm`/`AppImage`/`PKGBUILD` packaging.

## 7. Risks
- **`libxcb-cursor` build dependency inside `manylinux_2_28_x86_64` / `python:3.12-bullseye`:** AlmaLinux 8 (EPEL) and Debian 11 package `xcb-util-cursor` (`libxcb-cursor0`); if EPEL isn't enabled in `manylinux_2_28_x86_64`, the build step must either enable EPEL (`dnf install -y epel-release && dnf install -y xcb-util-cursor`) or compile `xcb-util-cursor` (tiny C library, <10s).
- **Third-party Python wheels on `arm64` (`python:3.12-bullseye`):** A wheel without a `manylinux_2_31_aarch64` / `manylinux2014_aarch64` binary (e.g., `lupa`, `cryptography`, `py7zr`, `pynput`) could either build from source (needing `gcc`/`rust`/`libffi-dev`/`libssl-dev`) or pull a `manylinux_2_34+` wheel if pip isn't constrained. Running `verify_linux_abi.py` catches any ABI breach immediately.
- **Public repo timing:** `ubuntu-24.04-arm` requires either a public repository or paid GitHub larger runners; the `build_arm64` dispatch input prevents blocking `x86_64` releases if triggered before flipping the repo public.

## 8. Left to the builder
- Exact `bin/atbcmder` launcher script details and `README.txt` copy.
- Exact `verify_linux_abi.py` Host ABI allowlist (refined from real `readelf` output in CI).
- Exact `apt-get` / `dnf` minimal desktop runtime packages installed in the isolated smoke-test containers.
- Whether `build_nuitka_linux.sh` installs `PySide6==6.8.0.2` via an env var (`PYSIDE6_SPEC`) passed from `release-linux.yml` or directly detects `arm64`.

