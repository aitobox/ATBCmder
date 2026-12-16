# ATBCmder Dual-Arch Linux Portable Tarball Releases Implementation Plan

> **For agentic workers:** Implement this plan task-by-task in order. Steps use checkbox (`- [ ]`) syntax for tracking. Follow TDD where applicable (write failing test -> implement -> verify).

**Goal:** Deliver self-contained, extract-and-run Linux binary `.tar.gz` releases for both `x86_64` (glibc >= 2.28, GLIBCXX >= 3.4.25) and `arm64` (glibc >= 2.31, GLIBCXX >= 3.4.28, `PySide6==6.8.0.2`), complete with a `bin/atbcmder` launcher, bundled non-core Qt/XCB glue libraries (`libxcb-cursor.so.0`), automated ELF ABI verification, isolated clean-container smoke tests, architecture-aware CDN auto-updating, and a post-smoke-test fan-in job publishing a single merged `linux-packages` artifact plus GitHub Release assets on tags—without regressing existing `x86_64` multi-format packaging or macOS builds.

**Architecture:** Generalize `scripts/linux/build_nuitka_linux.sh` and `scripts/linux/package_all_linux.sh` via `TARGET_ARCH` (`x86_64` | `arm64`) and `PACKAGE_FORMATS` (`all` | `tarball`). Add `scripts/linux/bundle_portable_libs.sh` to copy non-host XCB glue libraries (`libxcb-cursor.so.0` and helpers) into `atbcmder.dist` and `scripts/linux/verify_linux_abi.py` to enforce ELF machine, `GLIBC_*`, `GLIBCXX_*`, and `DT_NEEDED` allowlist bounds via `readelf`. Add `packaging/linux/bin-atbcmder` and `TARBALL_README.txt.in` to each tarball. Parameterize `src/atbcmder/core/upgrade_manager.py` by normalized Linux CPU architecture (`x86_64` vs. `arm64`). Expand `.github/workflows/release-linux.yml` with an `ubuntu-24.04-arm` (`python:3.12-bullseye`) build job, isolated clean-container tarball smoke tests for both architectures, and a `publish-linux-release` fan-in job merging into `linux-packages` and attaching to GitHub Releases via `softprops/action-gh-release@v2`.

**Tech Stack:** Python 3.12+, PySide6 (Qt6 6.8/6.9 on `x86_64`; `6.8.0.2` `manylinux_2_31_aarch64` on `arm64`), Go (`atbsys-bridge`, `CGO_ENABLED=0`), Nuitka (`4.2.2`), `manylinux_2_28_x86_64`, `python:3.12-bullseye` (`arm64v8`), `readelf`, `patchelf`, `nfpm`, `appimagetool`, `softprops/action-gh-release@v2`, pytest, ruff, pyright.

**Spec:** `docs/superpowers/specs/2026-12-16-linux-portable-tarball-design.md`

---

## Global Constraints & Guardrails

1. **Zero edits to existing macOS CI & packaging files:** Do not modify `.github/workflows/test.yml`, `.github/workflows/testx86.yml`, `.github/workflows/release.yml`, `.github/workflows/build-dmg-x86.yml`, `scripts/ci/generate_release_workflow.py`, `scripts/build_app_*.sh`, or `scripts/package_*.sh`.
2. **Do not break `pyproject.toml` PySide6 marker test:** `tests/packaging/test_ci_workflow_lint.py::test_pyproject_pyside6_architecture_split` asserts `pyproject.toml` admits PySide6 6.10 on `linux/arm64`. Pin `PySide6==6.8.0.2` and `shiboken6==6.8.0.2` inside the ARM64 CI build step / `PYSIDE6_SPEC` env rather than tightening `pyproject.toml`.
3. **Preserve flat Nuitka root layout:** Place the launcher at `bin/atbcmder` (not root `atbcmder`) because `atbcmder/` beside `ATBCmder` holds Nuitka package data (`resources/`, `locale/`). Keep `./ATBCmder`, `install_source`, `LICENSE`, `LICENSE-COMMERCIAL.md`, `atbcmder.desktop`, `atbcmder.svg`, and `atbcmder.png` at the tarball top level so `upgrade_manager.py` and AUR `PKGBUILD` continue working seamlessly.
4. **Repository hygiene gates:** All new tests live directly under `tests/<domain>/test_<feature>.py` with no bare `__file__` (use `tests._paths`), all `scripts/linux/*.py` pass `test_scripts_dir_hygiene.py`, and `ruff check src` + `python -m scripts.ci.pyright_gate` stay green.
5. **No new user-facing UI strings:** All changes are in packaging scripts, CI workflows, internal updater arch matching, and docs; no i18n catalog changes are expected.

## Review Focus & Pitfalls

- **Host CPU independence in updater unit tests:** `tests/packaging/test_linux_upgrade_manager.py` runs on Apple Silicon macOS (`platform.machine() == "arm64"`) as well as `x86_64` Linux. Pass `arch="x86_64"` explicitly in existing `x86_64` fixture tests and add dedicated `arch="arm64"` + monkeypatched `platform.machine()` tests so tests are deterministic on every CPU (Task 3).
- **`libxcb-cursor.so.0` on Ubuntu 20.04 & AlmaLinux 8:** Ubuntu 20.04 does not ship `libxcb-cursor0` in apt, and `manylinux_2_28_x86_64` (AlmaLinux 8) needs EPEL (`epel-release` + `xcb-util-cursor`) or a source build to obtain it. Bundling `libxcb-cursor.so.0` (and its small `libxcb-*` glue deps) directly into `atbcmder.dist` guarantees X11 startup on clean Ubuntu 20.04/22.04 and minimal Fedora installs (Tasks 1 & 5).
- **Avoid bundling host GPU/system libs:** `bundle_portable_libs.sh` must NEVER copy `libc`, `libm`, `libdl`, `libpthread`, `librt`, `libstdc++`, `libgcc_s`, `libGL*`, `libEGL*`, `libdrm*`, `libfontconfig`, `libdbus-1`, `libX11`, `libxcb.so.1`, or `libxkbcommon*` into the bundle—bundling Mesa/glibc breaks GPU acceleration or crashes on newer distros (Task 1).
- **Fan-in job `if:` condition when `build_arm64=false`:** In GitHub Actions, a job with `needs: [smoke-test, smoke-test-tarball-x86_64, smoke-test-tarball-arm64]` is automatically skipped if `smoke-test-tarball-arm64` is skipped unless `if:` uses `always()` combined with explicit checks that no needed job failed/cancelled and both `x86_64` smoke jobs succeeded (Task 5).

---

### Task 1: Add ELF ABI Gate (`verify_linux_abi.py`) and Non-Core Glue Library Bundler (`bundle_portable_libs.sh`)

**Files:**
- Create: `scripts/linux/verify_linux_abi.py`
- Create: `scripts/linux/bundle_portable_libs.sh`
- Create: `tests/packaging/test_linux_abi_verifier.py`

**Interfaces:**
- `scripts/linux/verify_linux_abi.py`:
  - CLI: `python3 scripts/linux/verify_linux_abi.py --arch {x86_64,arm64} [--max-glibc 2.28] [--max-glibcxx 3.4.25] <dist_dir>`
  - Default floors: `x86_64` -> `(EM_X86_64, GLIBC 2.28, GLIBCXX 3.4.25)`; `arm64` -> `(EM_AARCH64, GLIBC 2.31, GLIBCXX 3.4.28)`.
  - Pure parse helpers (`parse_readelf_machine`, `parse_readelf_needed`, `parse_readelf_symbol_versions`, `version_tuple`, `check_bundle_elf_facts`) testable without running `readelf` on macOS.
- `scripts/linux/bundle_portable_libs.sh`:
  - CLI: `bash scripts/linux/bundle_portable_libs.sh [build/linux/atbcmder.dist]`
  - Copies `libxcb-cursor.so.0` (and its non-host `libxcb-util`/`libxcb-image`/`libxcb-render-util`/`libxcb-keysyms`/`libxcb-icccm`/`libxcb-shape`/`libxcb-xinerama` deps referenced by `libqxcb.so`) from system library paths into `$DIST_DIR`, preserving SONAME filenames, and ensures `RPATH` on Qt platform plugins includes `$ORIGIN/../../..` / `$ORIGIN` via `patchelf` if needed.

- [ ] **Step 1: Write failing unit tests in `tests/packaging/test_linux_abi_verifier.py`**
  - Test `parse_readelf_machine` on `readelf -h` output (`Advanced Micro Devices X86-64` -> `x86_64`; `AArch64` -> `arm64`).
  - Test `parse_readelf_needed` on `readelf -d` output extracting `Shared library: [libxcb-cursor.so.0]` etc.
  - Test `parse_readelf_symbol_versions` on `readelf -V` output extracting `GLIBC_2.28`, `GLIBC_2.34`, `GLIBCXX_3.4.25`, `GLIBCXX_3.4.29`.
  - Test `check_bundle_elf_facts`:
    - Passes for `x86_64` with `GLIBC_2.28`, `GLIBCXX_3.4.25`, and all `DT_NEEDED` in bundle or Host ABI allowlist.
    - Fails for `x86_64` on `GLIBC_2.29`, `GLIBCXX_3.4.26`, `AArch64` ELF machine, or unbundled `libxcb-cursor.so.0`.
    - Passes for `arm64` with `GLIBC_2.31`, `GLIBCXX_3.4.28`, `AArch64` ELF machine.
    - Fails for `arm64` on `GLIBC_2.32`, `GLIBCXX_3.4.29`, or `X86-64` ELF machine.
  - Test `bundle_portable_libs.sh` is executable, parses cleanly with `bash -n`, and explicitly excludes host core libs (`libc.so`, `libstdc++.so`, `libGL.so`, `libEGL.so`).

- [ ] **Step 2: Implement `scripts/linux/verify_linux_abi.py` and `scripts/linux/bundle_portable_libs.sh`**
  - Implement `verify_linux_abi.py` walking all ELF files (magic bytes `b"\x7fELF"`) inside `<dist_dir>`, running `readelf -h -d -V`, checking machine + max `GLIBC_*` + max `GLIBCXX_*` + `DT_NEEDED` against bundled library basenames plus the explicit `HOST_ALLOWED_LIBS` set, and printing a clear summary table + non-zero exit code on violations.
  - Implement `bundle_portable_libs.sh` (`chmod +x`) resolving non-host `libxcb-*` glue libs via `ldconfig -p` / `ldd` on `libqxcb.so`, copying dereferenced `.so` targets as their exact `SONAME` into `$DIST_DIR`, and skipping any library matching the host core denylist.

- [ ] **Step 3: Verify**
  - Run: `QT_QPA_PLATFORM=offscreen PYTHONPATH=src:. conda run -n ATBCmder python -m pytest tests/packaging/test_linux_abi_verifier.py tests/packaging/test_scripts_dir_hygiene.py -v`
  - Run: `bash -n scripts/linux/bundle_portable_libs.sh`

---

### Task 2: Add `bin/atbcmder` Launcher, `README.txt` Template, and Dual-Arch Packaging Support

**Files:**
- Create: `packaging/linux/bin-atbcmder`
- Create: `packaging/linux/TARBALL_README.txt.in`
- Modify: `scripts/linux/build_nuitka_linux.sh`
- Modify: `scripts/linux/package_all_linux.sh`
- Modify: `tests/packaging/test_linux_build_scripts.py`

**Interfaces:**
- `TARGET_ARCH`: `x86_64` | `arm64` (auto-detected from `uname -m`, normalizing `aarch64` -> `arm64` and `amd64` -> `x86_64`).
- `PACKAGE_FORMATS`: `all` | `tarball` (default `all` on `x86_64`; `tarball` on `arm64`).
- Tarball root layout: `ATBCmder-<ver>-linux-<arch>/` containing `bin/atbcmder` (`0755`), `ATBCmder`, `atbsys`, `install_source` (`tarball`), `LICENSE`, `LICENSE-COMMERCIAL.md`, `README.txt`, `atbcmder.desktop`, `atbcmder.svg`, `atbcmder.png`.

- [ ] **Step 1: Extend `tests/packaging/test_linux_build_scripts.py` with failing tests**
  - Add `"bundle_portable_libs.sh"` to `SHELL_SCRIPTS` syntax/executable check.
  - Assert `packaging/linux/bin-atbcmder` is executable, passes `sh -n`, uses `readlink -f`, sets `QT_QPA_PLATFORM="${QT_QPA_PLATFORM:-wayland;xcb}"`, and `exec`s `"$APP_DIR/ATBCmder" "$@"`.
  - Update `test_package_all_produces_every_format_with_its_install_source` to assert `bin/atbcmder` and `README.txt` exist in `ATBCmder-9.8.7-linux-x86_64.tar.gz` and `README.txt` lists `glibc >= 2.28` / `GLIBCXX >= 3.4.25`.
  - Add `test_package_all_tarball_only_arm64` running `TARGET_ARCH=arm64 PACKAGE_FORMATS=tarball bash scripts/linux/package_all_linux.sh` (without `nfpm` or `appimagetool`!) and asserting `ATBCmder-9.8.7-linux-arm64.tar.gz` is produced with `ATBCmder-9.8.7-linux-arm64/bin/atbcmder`, `install_source == tarball`, and `README.txt` listing `glibc >= 2.31` / `GLIBCXX >= 3.4.28`.

- [ ] **Step 2: Create `packaging/linux/bin-atbcmder` & `TARBALL_README.txt.in` and update build/package scripts**
  - Write `packaging/linux/bin-atbcmder` (`chmod +x`):
    ```sh
    #!/bin/sh
    set -eu
    SCRIPT_PATH=$(readlink -f "$0")
    APP_DIR=$(cd "$(dirname "$SCRIPT_PATH")/.." && pwd)
    export QT_QPA_PLATFORM="${QT_QPA_PLATFORM:-wayland;xcb}"
    exec "$APP_DIR/ATBCmder" "$@"
    ```
  - Write `packaging/linux/TARBALL_README.txt.in` with placeholders `@VERSION@`, `@ARCH@`, `@GLIBC_MIN@`, `@GLIBCXX_MIN@`, `@DISTROS@`.
  - Update `scripts/linux/build_nuitka_linux.sh` to invoke `bash "$PROJECT_ROOT/scripts/linux/bundle_portable_libs.sh" "$DIST_DIR"` right after copying `atbsys` (skipping cleanly if `SKIP_BUNDLE_PORTABLE_LIBS=1`).
  - Update `scripts/linux/package_all_linux.sh`:
    - Normalize `TARGET_ARCH` (`x86_64` | `arm64`) and `PACKAGE_FORMATS` (`all` | `tarball`).
    - Stage `bin/atbcmder` (`0755`) and rendered `README.txt` (`0644`) into `ATBCmder-${APP_VERSION}-linux-${TARGET_ARCH}`.
    - Skip AppImage / deb / rpm / PKGBUILD steps when `PACKAGE_FORMATS=tarball` (and reject `PACKAGE_FORMATS=all` on `arm64` unless explicitly requested, keeping `x86_64` default identical).

- [ ] **Step 3: Verify**
  - Run: `QT_QPA_PLATFORM=offscreen PYTHONPATH=src:. conda run -n ATBCmder python -m pytest tests/packaging/test_linux_build_scripts.py -v`
  - Run: `sh -n packaging/linux/bin-atbcmder && bash -n scripts/linux/build_nuitka_linux.sh scripts/linux/package_all_linux.sh`

---

### Task 3: Architecture-Aware Linux Auto-Updater (`src/atbcmder/core/upgrade_manager.py`)

**Files:**
- Modify: `src/atbcmder/core/upgrade_manager.py`
- Modify: `tests/packaging/test_linux_upgrade_manager.py`

**Interfaces:**
- `normalize_linux_arch(machine: str | None = None) -> str` (`x86_64`/`amd64` -> `"x86_64"`, `aarch64`/`arm64` -> `"arm64"`, otherwise lowercased raw value).
- `_LINUX_ARTIFACT_RES_BY_ARCH: dict[str, dict[str, re.Pattern[str]]]`
  - `"x86_64"`: `appimage`, `tarball` (`ATBCmder-<ver>-linux-x86_64.tar.gz`), `deb`, `rpm`.
  - `"arm64"`: `tarball` (`ATBCmder-<ver>-linux-arm64.tar.gz`).
- `fetch_latest_version(url: str, timeout: int = 10, *, platform_name: str | None = None, install_source: str | None = None, arch: str | None = None) -> VersionInfo | None`
- `sanitize_linux_artifact_filename(name: str) -> str | None` accepts any known Linux artifact across all supported architectures.

- [ ] **Step 1: Update & extend `tests/packaging/test_linux_upgrade_manager.py`**
  - Add `ATBCmder-2.1.0-linux-arm64.tar.gz` (+ `.sha256`, `.sig`) and a higher-version `ATBCmder-2.3.0-linux-x86_64.tar.gz` / `arm64` cross-check fixture to `LISTING` / new tests.
  - Pass `arch="x86_64"` explicitly in the existing `x86_64` parametrized tests so they stay deterministic on both Apple Silicon macOS and x86_64 Linux.
  - Add tests verifying:
    - `normalize_linux_arch("x86_64") == "x86_64"`, `normalize_linux_arch("amd64") == "x86_64"`, `normalize_linux_arch("aarch64") == "arm64"`, `normalize_linux_arch("arm64") == "arm64"`.
    - `fetch_latest_version(..., platform_name="linux", install_source="tarball", arch="arm64")` selects ONLY `ATBCmder-<ver>-linux-arm64.tar.gz` (even when `x86_64` has a higher version on the same CDN directory) and collects `.sha256` / `.sig`.
    - `fetch_latest_version(..., platform_name="linux", install_source="tarball", arch="x86_64")` ignores a higher-version `arm64` tarball.
    - When `arch=None`, `fetch_latest_version` detects architecture via `platform.machine()` (verified by monkeypatching `platform.machine` to `"aarch64"` and `"x86_64"`).
    - `install_linux_tarball()` succeeds for `ATBCmder-2.1.0-linux-arm64.tar.gz` containing `bin/atbcmder`, `ATBCmder`, and `install_source`.

- [ ] **Step 2: Implement architecture-aware matching in `src/atbcmder/core/upgrade_manager.py`**
  - Add `normalize_linux_arch`, `_LINUX_ARTIFACT_RES_BY_ARCH`, and thread `arch: str | None = None` through `fetch_latest_version`, `_fetch_alist`, and `_artifact_matcher`.
  - Keep macOS `.dmg` matching and existing `VersionInfo` / `install_linux_tarball` behavior 100% backwards-compatible.

- [ ] **Step 3: Verify**
  - Run: `QT_QPA_PLATFORM=offscreen PYTHONPATH=src:. conda run -n ATBCmder python -m pytest tests/packaging/test_linux_upgrade_manager.py tests/packaging/test_upgrade_manager.py tests/packaging/test_upgrade_hardening.py -v`
  - Run: `conda run -n ATBCmder ruff check src/atbcmder/core/upgrade_manager.py && conda run -n ATBCmder python -m scripts.ci.pyright_gate`

---

### Task 4: Add Isolated Clean-Container Tarball Smoke Testing (`scripts/linux/smoke_test_packages.sh`)

**Files:**
- Modify: `scripts/linux/smoke_test_packages.sh`
- Modify: `tests/packaging/test_linux_workflows.py`

- [ ] **Step 1: Update `scripts/linux/smoke_test_packages.sh`**
  - Normalize `TARGET_ARCH` from `TARGET_ARCH` env or `uname -m` (`x86_64` | `arm64`).
  - Support `tarball-clean` format (and update `tarball` check to also test `bin/atbcmder`, symlink launch via `/usr/local/bin/atbcmder`, `./ATBCmder --version`, `./atbsys --version`, `README.txt`, and zero `"not found"` entries from `ldd` on `ATBCmder` and `libqxcb.so`):
    - In `tarball-clean`, detect package manager (`apt-get` vs `dnf`) and install ONLY bare desktop host runtime packages (`libegl1 libgl1 libfontconfig1 libdbus-1-3 libxkbcommon0 libxkbcommon-x11-0` on Debian/Ubuntu; `mesa-libEGL mesa-libGL fontconfig dbus-libs libxkbcommon libxkbcommon-x11` on AlmaLinux/Fedora) — explicitly **NEVER** installing `libxcb-cursor0` / `xcb-util-cursor` and **NEVER** installing `.deb`/`.rpm`!
    - Unpack `ATBCmder-*-linux-${TARGET_ARCH}.tar.gz` into a fresh temp directory and run every check above.

- [ ] **Step 2: Verify**
  - Run: `bash -n scripts/linux/smoke_test_packages.sh`

---

### Task 5: Expand `.github/workflows/release-linux.yml` for Dual-Arch Builds, ABI Gate, Isolated Smoke Tests & Release Publishing

**Files:**
- Modify: `.github/workflows/release-linux.yml`
- Modify: `tests/packaging/test_linux_workflows.py`

- [ ] **Step 1: Update `tests/packaging/test_linux_workflows.py` to assert the new workflow structure**
  - Verify `workflow_dispatch.inputs.build_arm64` (boolean, default `true`).
  - Verify workflow-level `permissions == {"contents": "read"}` and job-level `permissions == {"contents": "write"}` ONLY on `publish-linux-release`.
  - Verify `build-packages` (`x86_64`, `ubuntu-24.04`, `quay.io/pypa/manylinux_2_28_x86_64`) runs `build_atbsys_linux.sh`, `build_nuitka_linux.sh`, `prune_linux_bundle.sh`, `verify_linux_abi.py --arch x86_64`, `package_all_linux.sh`, `sign_artifacts.py`, and uploads `linux-packages-x86_64`.
  - Verify `build-packages-arm64` (`ubuntu-24.04-arm`, `python:3.12-bullseye`, gated by `build_arm64`) pins `PySide6==6.8.0.2` and `shiboken6==6.8.0.2`, runs `GOARCH=arm64` `build_atbsys_linux.sh`, `build_nuitka_linux.sh`, `prune_linux_bundle.sh`, `verify_linux_abi.py --arch arm64`, `TARGET_ARCH=arm64 PACKAGE_FORMATS=tarball` `package_all_linux.sh`, `sign_artifacts.py`, and uploads `linux-packages-arm64`.
  - Verify isolated tarball smoke-test matrices:
    - `smoke-test-tarball-x86_64`: `almalinux:8`, `ubuntu:20.04`, `ubuntu:24.04`, `fedora:latest` running `tarball-clean`.
    - `smoke-test-tarball-arm64`: `debian:11`, `ubuntu:20.04`, `ubuntu:24.04`, `fedora:latest` on `ubuntu-24.04-arm` running `tarball-clean`.
  - Verify `publish-linux-release` needs `[smoke-test, smoke-test-tarball-x86_64, smoke-test-tarball-arm64]`, uploads merged `linux-packages` artifact, and runs `softprops/action-gh-release@v2` on `startsWith(github.ref, 'refs/tags/')`.
  - Verify `test_macos_workflows_stay_on_macos` and `test_ci_workflow_lint.py` stay green.

- [ ] **Step 2: Implement the updated `.github/workflows/release-linux.yml`**
  - Enable EPEL + install `xcb-util-cursor` (plus `patchelf ccache file binutils`) in `build-packages` (`manylinux_2_28_x86_64`).
  - Install `libxcb-cursor0 patchelf ccache file binutils` and `PySide6==6.8.0.2 shiboken6==6.8.0.2` in `build-packages-arm64` (`python:3.12-bullseye`).
  - Wire `verify_linux_abi.py` before `package_all_linux.sh` in both build jobs.
  - Add `smoke-test-tarball-x86_64` and `smoke-test-tarball-arm64` (removing redundant `tarball` from `debian:12`'s `deb appimage` job so tarball is always tested in isolation).
  - Add `publish-linux-release` fan-in job merging `linux-packages-x86_64` and (when built) `linux-packages-arm64` into one `linux-packages` workflow artifact and attaching `release_assets/*` to GitHub Releases on tag pushes via `softprops/action-gh-release@v2`.

- [ ] **Step 3: Verify**
  - Run: `QT_QPA_PLATFORM=offscreen PYTHONPATH=src:. conda run -n ATBCmder python -m pytest tests/packaging/test_linux_workflows.py tests/packaging/test_ci_workflow_lint.py -v`

---

### Task 6: Update Documentation & Run Full Non-Regression Verification Gate

**Files:**
- Modify: `docs/build.md`
- Modify: `README.md`
- Modify: `docs/guide/en/download.md`

- [ ] **Step 1: Update developer and end-user documentation**
  - `docs/build.md` (§8): document both `x86_64` (`manylinux_2_28_x86_64`, glibc >= 2.28 / GLIBCXX >= 3.4.25) and `arm64` (`python:3.12-bullseye`, `PySide6==6.8.0.2`, glibc >= 2.31 / GLIBCXX >= 3.4.28) portable tarball builds, `verify_linux_abi.py`, `build_arm64` dispatch input, merged `linux-packages` artifact, and GitHub Release tag publishing.
  - `README.md` and `docs/guide/en/download.md`: add a clear Linux Portable Binary Tarballs table showing `x86_64` and `arm64`, exact `glibc` / `GLIBCXX` requirements, supported distros (Ubuntu 20.04+, Debian 10+/11+, Fedora 36+, RHEL 8+/9+, Raspberry Pi OS Bullseye+), and 2-step `tar -xzf ... && ./ATBCmder-.../bin/atbcmder` quick-start commands.

- [ ] **Step 2: Run full verification gate**
  - Verify zero edits to protected macOS workflows & packaging scripts:
    ```bash
    git diff origin/main -- \
      .github/workflows/test.yml \
      .github/workflows/testx86.yml \
      .github/workflows/release.yml \
      .github/workflows/build-dmg-x86.yml \
      scripts/ci/generate_release_workflow.py \
      scripts/build_app_dmg.sh \
      scripts/build_app_nuitka.sh \
      scripts/build_app_nuitka_for_store.sh \
      scripts/package_dmg.sh \
      scripts/package_mas.sh
    ```
    **Expected output:** empty.
  - Run lint, typecheck, and packaging test suite:
    ```bash
    conda run -n ATBCmder ruff check src
    conda run -n ATBCmder python -m scripts.ci.pyright_gate
    QT_QPA_PLATFORM=offscreen PYTHONPATH=src:. conda run -n ATBCmder python -m pytest tests/packaging -v
    ```
