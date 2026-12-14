# ATBCmder Linux Port — Design

Date: 2026-12-14 · Status: awaiting approval

## 1. Intent
Ship a Linux build of ATBCmder as a **promotion channel** to grow awareness of ATBCmder. The Linux build is not meant to make money; it exists to drive users toward the macOS version.

## 2. Goals / Non-goals / Anti-goals
**Goals**
- The full dual-panel file-manager core runs on Linux (x86_64).
- Installable on as many distributions as possible: AppImage (universal), .deb (Debian/Ubuntu/Mint/Deepin/UOS), .rpm (Fedora/RHEL/openSUSE), .tar.gz (universal), AUR PKGBUILD (Arch).
- A new, separate GitHub Actions Linux test workflow and a Linux release workflow.
- The Linux build checks for updates by scanning the CDN share `https://storage.aitobox.com/@s/atbcenter/ATBCmder`.

**Non-goals**
- aarch64 (the repo is private, so no free ARM runners; revisit later).
- Flatpak / Flathub, Snap (possible phase 2).
- Any Linux licensing or payment system.
- Automatic upload to the CDN (the user uploads CI artifacts by hand).
- Automatic publishing to the AUR (only a PKGBUILD template is provided).
- Bundling the fcitx5 Qt6 input-method plugin in v1 (deferred, see 5.3).

**Anti-goals (failure even if it technically works)**
- Any change or regression in macOS features, behavior, packaging, signing, notarization or App Store submission.
- Modifying the existing macOS workflows (`test.yml`, `testx86.yml`, `release.yml`, `build-dmg-x86.yml`), `scripts/ci/generate_release_workflow.py`, `scripts/build_app_*.sh` or `package_*.sh`.
- Dead ends for Linux users: a trial that expires with no way to buy, hidden features that crash when invoked, macOS-only items visible in menus.

## 3. Constraints
- Current code: 104 `sys.platform == "darwin"` branches; all pyobjc imports are lazy (no top-level imports); `pyproject.toml` already splits dependencies per platform. Linux branches inherited from Double Commander (`~/.config/atbcmder` config dir, `core/elevation.py` pkexec / `sudo -A`, `core/external_app_finder.py` xdg-mime, `platform/terminal.py::_open_terminal_linux`) exist but have never been run or tested on Linux.
- The repo is private; only GitHub-hosted x86_64 Linux runners are available.
- The Go `atbsys` bridge is verified to cross-compile with `GOOS=linux GOARCH=amd64 CGO_ENABLED=0`.
- All new UI text must go through `tr()` / `safe_tr()` and be synced to every translation catalog (project rule).
- Git commits use the local identity, with no AI attribution.

## 4. Approaches (decided with the user)
### 4.1 Packaging route
| Route | Description | Trade-off |
|---|---|---|
| **1. Build once, wrap many formats (chosen)** | Nuitka standalone build inside a glibc 2.28 container, wrapped as AppImage / deb / rpm / tar.gz / AUR | Reuses existing Nuitka experience, widest reach; must handle Qt platform/input plugins and the glibc baseline |
| 2. Flatpak / Flathub first | Publish on Flathub | Best visibility, but needs an offline from-source build and the sandbox fights a file manager (host filesystem, terminal, pkexec) |
| 3. PyPI / pipx only | | Ordinary users can't use it; weakest promotion value |

### 4.2 Licensing on Linux
| Option | Trade-off |
|---|---|
| **A. Fully free + "Get ATBCmder for macOS" promotion entry (chosen)** | Best fit for the promotion goal, simplest to build |
| B. Free with premium features removed | Needs feature flags; weaker showcase |
| C. 90-day trial + license key from the website | A whole new licensing system |

### 4.3 Updates for deb / rpm
| Option | Trade-off |
|---|---|
| A. One-click upgrade via pkexec | Best UX; must support apt / dnf / zypper |
| B. Download, then hand off to the software center | One extra manual step |
| **C. Notify only + CDN link (chosen)** | Simplest |

### 4.4 Package license metadata
| Option | Trade-off |
|---|---|
| **A. Proprietary freeware with a custom EULA (chosen)** | Matches the private repo; AUR accepts proprietary binary packages (e.g. `google-chrome`) |
| B. GPL-2 | Requires publishing the corresponding source |

Note: the project is a port of GPL-2 Double Commander. Whether proprietary distribution is permitted is a legal question for the owner; it applies equally to the existing macOS release and is out of scope for this design.

### 4.5 fcitx5 input method
| Option | Trade-off |
|---|---|
| **A. v1 ships without fcitx5 (chosen)** | Ship ibus plugin; rely on Wayland text-input and XIM fallback; fcitx5 plugin in a later release |
| B. Build fcitx5-qt from source in CI for v1 | Pins an exact PySide6 patch version, compiles against Qt private headers in the manylinux container; slower, more fragile builds |

## 5. Decided design

### 5.1 Platform capabilities
Add `src/atbcmder/platform/capabilities.py` providing `IS_MACOS`, `IS_LINUX` and `feature_available(name: str) -> bool`. Menus, toolbars, context menus, options pages and the command palette use it to hide items that are unavailable on Linux. If a hidden command is invoked directly (hotkey, command line), its handler shows a friendly, translated message and must not crash. Every Linux change sits behind a platform check; macOS code paths stay unchanged.

### 5.2 Linux feature matrix
("Planner's call" marks decisions the planner made; the user may override them.)
| Feature | Linux handling |
|---|---|
| System clean, app uninstall (`cm_UninstallApp`) | **Hidden** (user's decision) |
| System status (`cm_SystemStatus`) | Kept; add Go `cpu_linux.go` and `processes_linux.go` reading `/proc` (the current `_other.go` reports "unavailable") (planner's call) |
| Disk analyze | Kept (generic Go implementation) |
| Recent changes (`cm_RecentChanges`) | Kept using the `candidates_other.go` fallback, no Spotlight (planner's call; builder must verify it works, otherwise hide it) |
| Finder color tags / xattr tags | Hidden (planner's call) |
| Quick Look (`qlmanage`), iWork preview | Hidden (planner's call) |
| Share sheet (`macos_share`) | Hidden (planner's call) |
| Native drag panel / drag grant | Standard Qt drag and drop |
| App Sandbox / Full Disk Access prompts | Never shown on Linux |
| StoreKit purchase, trial countdown | `license_service` reports "licensed" on Linux; all purchase/trial UI hidden; add "Get ATBCmder for macOS" to the Help menu and About dialog, linking to https://cmder.aitobox.com |
| Spotlight search (`mdfind`) | Falls back to the existing non-darwin search path |
| SMB mount (`mount_smbfs`) | Hidden in v1 (planner's call); FTP / SFTP / WebDAV / Google Drive / Dropbox kept |
| Eject volume (`diskutil`) | Use `udisksctl unmount` + `power-off`; ejectable volumes live under `/media`, `/run/media`, `/mnt`; hidden when `udisksctl` is missing (planner's call) |
| Directory watching (FSEvents) | Existing `QFileSystemWatcher` fallback; degrade gracefully (log, no crash) when the inotify watch limit is exhausted |
| Trash | Send2Trash (freedesktop spec) |
| Elevation | Existing pkexec / `sudo -A` |
| Terminal | Existing `_open_terminal_linux`; verify its probe list covers mainstream terminals |
| Default app / Open with | xdg-open, xdg-mime (existing) |
| Volume display name | Volume label or directory-name fallback |
| Memory reclaim (`macos_memory`) | No-op on Linux |
| Auto-update | See 5.4 |

### 5.3 Packaging (route 1)
- New directories `scripts/linux/` and `packaging/linux/`; no macOS script is modified.
- Build environment: `quay.io/pypa/manylinux_2_28_x86_64` (or AlmaLinux 8) container, Python 3.12, glibc 2.28 baseline (matches PySide6 6.8's manylinux_2_28 wheels; covers RHEL 8+, Debian 10+, Ubuntu 20.04+).
- Nuitka standalone, bundling Qt plugins: platforms (xcb + wayland), platforminputcontexts (ibus only in v1; fcitx5 deferred), imageformats, iconengines (svg), tls. Resources and locale included as on macOS.
- Go `atbsys`: built with `GOOS=linux GOARCH=amd64 CGO_ENABLED=0` and bundled.
- Artifacts and names (each with a `.sha256` and a `.sig` sidecar):
  - `ATBCmder-<ver>-x86_64.AppImage`
  - `atbcmder_<ver>_amd64.deb`
  - `atbcmder-<ver>-1.x86_64.rpm`
  - `ATBCmder-<ver>-linux-x86_64.tar.gz`
  - `packaging/linux/aur/PKGBUILD` template (references the tar.gz and its sha256 on the CDN)
- deb / rpm via nfpm: install to `/opt/atbcmder`, symlink `/usr/bin/atbcmder`, `.desktop` file in `/usr/share/applications`, icons in the hicolor theme.
- AppImage: appimagetool + AppRun + `.desktop` + icon.
- License metadata: every package declares a proprietary freeware license (`LicenseRef-ATBCmder-EULA` in nfpm/rpm, `license=('LicenseRef-ATBCmder-EULA')` / custom in the PKGBUILD) and ships the EULA text: `packaging/linux/EULA.txt`, installed to `/usr/share/licenses/atbcmder/EULA.txt` (deb/rpm/AUR) and placed at the root of the tar.gz and AppImage. The builder drafts a short freeware EULA (free to use and redistribute unmodified; no warranty; all rights reserved; contact aitobox) for the user to review before the first release.
- Each package writes an install-source marker file `install_source` (content: `appimage` | `deb` | `rpm` | `tarball` | `aur`) next to the executable for the updater.
- Default Qt platform: `wayland;xcb` when `QT_QPA_PLATFORM` is not set.

### 5.4 Auto-update
- The macOS update path is unchanged.
- CDN: `@s/atbcenter/ATBCmder` and the current default `upgrade.check_url` (`@s/bNAshV6G/ATBCmder`) were verified to return identical listings; they are two share names for the same folder. Linux reuses the existing `upgrade.check_url` default unchanged (no config or `tests/packaging/test_upgrade_config.py` change). Linux artifacts are uploaded flat into the same folder as the DMGs.
- `core/upgrade_manager.py` gains a Linux branch: same AList `/api/fs/list` scan with HTML fallback; filename matching is per platform (macOS still only matches `.dmg`, so Linux files in the same folder don't interfere); picks the highest version of the format matching `install_source`.
- Behavior:
  - `appimage`: download to a `.part` next to `$APPIMAGE`, verify sha256 + Ed25519 signature, `chmod +x`, atomic rename over the old file, prompt to restart.
  - `tarball`: if the install dir is writable, download, verify, extract to a sibling dir, swap, prompt to restart; otherwise fall back to notify-only.
  - `deb` / `rpm` / `aur` / unknown: **notify only** — a dialog shows the new version and a button opens the CDN share page (`QDesktopServices.openUrl`); AUR additionally says "update through your AUR helper".
- Signing: Ed25519. Public key embedded in `src/atbcmder/core/update_signing.py`; private key in the GitHub secret `LINUX_UPDATE_SIGNING_KEY`; signing script `scripts/linux/sign_artifacts.py`; uses `cryptography` (already installed via paramiko). A missing or invalid signature refuses auto-install and falls back to notify-only.
- The builder verifies that the AList direct-download URL (`/sd/<share>/ATBCmder/<file>`) works anonymously for the PKGBUILD `source=()`.

### 5.5 CI
- `.github/workflows/test-linux.yml` (new): GitHub-hosted ubuntu runner, Python 3.12, apt-installed Qt runtime deps, `pip install -e .[test]`, `QT_QPA_PLATFORM=offscreen`; runs pytest, `ruff check src` and `(cd src/atbsys-bridge && go test ./...)`. macOS-dependent tests are skipped with `pytest.mark.skipif(sys.platform != "darwin", ...)`. Must be fully green.
- `.github/workflows/release-linux.yml` (new): workflow_dispatch plus the same tag trigger as `release.yml`; builds and signs all formats in the manylinux_2_28 container; smoke tests: deb installed on `debian:12` and `ubuntu:22.04`, rpm on `fedora:latest` and `opensuse/leap`, running `atbcmder --version` and `smoke_test` (offscreen); AppImage run with `--appimage-extract-and-run` in several distro containers. Artifacts are uploaded as GitHub Actions artifacts for manual CDN upload.
- Fully independent of `release.yml` and `generate_release_workflow.py`.

### 5.6 i18n
All new strings ("Get ATBCmder for macOS", update notices, hidden-command messages, etc.) go through `tr()`; run `scripts.sync_catalogs` and provide idiomatic translations for every catalog.

### 5.7 Hotkeys
On macOS Qt maps Ctrl to Cmd; on Linux Ctrl is Ctrl. The builder reviews the default hotkeys in `resources/default_config.xml` for conflicts with the terminal widget (Ctrl+C etc.) and common desktop-environment global shortcuts, adding Linux-specific defaults where needed (macOS defaults unchanged).

## 6. Phases
1. **Runtime port**: capabilities, feature hiding, licensing, Linux branch fixes, Go `/proc` collectors; `test-linux.yml` green, macOS tests still green.
2. **Packaging**: `scripts/linux/`, `packaging/linux/` (incl. EULA), `release-linux.yml`; multi-distro smoke tests pass.
3. **Auto-update**: Linux update branch + Ed25519 signing.
4. **Docs**: Linux section in `BUILD.md`, README download notes, user guide.

## 7. Acceptance criteria
- macOS: existing `test.yml` green; local DMG build scripts behave the same; `git diff` shows no changes to existing macOS workflows or packaging scripts.
- Linux: `test-linux.yml` green; `release-linux.yml` produces all 5 artifacts and each starts in the listed distro containers.
- Hidden features are invisible in Linux menus/toolbars/context menus and do not crash when invoked directly.
- No purchase/trial UI on Linux; the "Get ATBCmder for macOS" entry is visible.
- Every package declares the EULA license and ships the EULA text.
- Updates: an AppImage self-updates to a higher version on the CDN; a deb install only notifies and opens the CDN page; a tampered signature is refused.

## 8. Risks
- **fcitx5 users on X11**: without the fcitx5 Qt6 plugin, Chinese input on X11 falls back to XIM and may be degraded; Wayland desktops (GNOME, KDE 6) mostly work via text-input. Document this; fcitx5 plugin planned for a later release.
- **Wayland**: pynput global hotkeys don't work under Wayland; must degrade gracefully. Some window-positioning behavior differs.
- **keyring**: without a Secret Service, keyring fails; VFS credential saving must fall back and inform the user.
- **Nuitka + PySide6 on Linux**: plugin collection and bundle size; needs pruning.
- **macOS assumptions in tests**: an unknown number of tests will fail on Linux and must be marked or fixed.
- **License**: proprietary distribution of a Double Commander (GPL-2) port is the owner's legal call (see 4.4).

## 9. Left to the builder
- Exact apt packages / deb Depends / rpm Requires (validated by clean-container installs).
- Terminal probe list, exact Qt plugin set, Nuitka flags, nfpm and AppImage config details.
- For each failing test, whether to skip or fix it.
- Internal API shape of `capabilities.py` and the feature-name list.
- Linux overrides for default hotkeys.
- EULA draft wording (user reviews before first release).
