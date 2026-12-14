# ATBCmder Linux Port Implementation Plan

> **For agentic workers:** Implement this plan task-by-task in phase order. Steps use checkbox (`- [ ]`) syntax for tracking. Follow TDD where applicable (write failing test -> implement -> verify both Linux and macOS behavior).

**Goal:** Ship a full-featured Linux (`x86_64`) port of ATBCmder as a free promotional edition that drives awareness toward ATBCmder for macOS, packaged across five distribution formats (`AppImage`, `.deb`, `.rpm`, `.tar.gz`, and AUR `PKGBUILD`), backed by dedicated GitHub Actions test/release workflows and Ed25519-verified CDN updates—with zero regressions or edits to existing macOS functionality, workflows, or packaging scripts.

**Architecture:** Introduce a centralized platform capability layer (`src/atbcmder/platform/capabilities.py`) so all UI surfaces (menus, toolbars, context menus, options, viewer panels, VFS dialogs, tutorial steps) cleanly hide unavailable macOS-only features while direct command invocations fail gracefully with translated messages. Extend the Go `atbsys` bridge with pure-Linux `/proc` and `/sys` collectors behind `//go:build linux` tags, add a `udisksctl`-backed Linux branch in `volume_eject.py`, report `LicenseState.LICENSED` on Linux while surfacing a `"Get ATBCmder for macOS"` entry, compile a single Nuitka standalone bundle inside `manylinux_2_28_x86_64` (glibc 2.28 baseline) wrapped into `AppImage`/`deb`/`rpm`/`tar.gz`/AUR `PKGBUILD` with `LicenseRef-ATBCmder-EULA`, and add an install-source-aware Linux branch to `upgrade_manager.py` with Ed25519 signature verification.

**Tech Stack:** Python 3.12+, PySide6 (Qt6 6.8/6.9), Go 1.25 (`atbsys-bridge`, `CGO_ENABLED=0`), Nuitka (`4.2.2`), `manylinux_2_28_x86_64`, `nfpm` (`.deb`/`.rpm`), `appimagetool`, `cryptography` (Ed25519), pytest / pytest-qt, ruff, pyright.

**Spec:** `docs/superpowers/specs/2026-12-14-linux-port-design.md`

---

## Global Constraints & Anti-Goal Guardrails

1. **Zero edits to existing macOS CI & packaging files:** Do **not** modify `.github/workflows/test.yml`, `.github/workflows/testx86.yml`, `.github/workflows/release.yml`, `.github/workflows/build-dmg-x86.yml`, `scripts/ci/generate_release_workflow.py`, `scripts/build_app_dmg.sh`, `scripts/build_app_nuitka.sh`, `scripts/build_app_nuitka_for_store.sh`, `scripts/package_dmg.sh`, or `scripts/package_mas.sh`.
2. **Zero macOS runtime regressions:** Every Linux behavior change must sit behind `IS_LINUX` / `not IS_MACOS` / `feature_available(...)` or `//go:build linux`. Do not alter `src/atbcmder/resources/default_*.xml` in ways that change macOS defaults.
3. **Repository hygiene gates (`tests/packaging/`):**
   - Every new pytest file must live directly under one of the 13 domain packages (`tests/<domain>/test_<feature>.py`) — never in subdirectories, never named `test_batch*`/`test_issue*`/`test_fix*`, never importing another `test_*.py`, and never using bare `__file__` (use `tests._paths` constants).
   - Every Python script under `scripts/` (including `scripts/linux/*.py`) must parse cleanly under Python 3.12 `ast.parse` and must not start with `fix`, `patch`, or `test_`.
   - `conda run -n ATBCmder ruff check src` and `conda run -n ATBCmder python -m scripts.ci.pyright_gate` must pass cleanly at the end of every task touching `src/`.
4. **Mandatory i18n:** Wrap 100% of new user-visible strings in `tr()` / `safe_tr()`, implement/update `retranslate_ui()`, run `PYTHONPATH=src:. conda run -n ATBCmder python -m scripts.sync_catalogs`, populate idiomatic translations across all 31 `.po` catalogs, and compile `.mo` files via `scripts.compile_mo`.
5. **Git attribution:** Always commit with the local repository's git identity (`git config user.name` / `user.email`); never pass `--author` and never append `Co-Authored-By` or AI markers.

## Review Focus & Discovered Pitfalls

- **`test_license_service.py` platform coupling:** Existing tests `test_fallback_when_no_dylib`, `test_invalid_mock_env`, and `test_mock_cdll_purchase_failure` rely on macOS trial-fallback behavior when `_lib` is `None`, while `test_non_darwin_platform` currently asserts `TRIAL_ACTIVE` on `"linux"`. Pin the macOS fallback tests to `monkeypatch.setattr(sys, "platform", "darwin")` and update `test_non_darwin_platform` to assert `LicenseState.LICENSED` while honoring `ATB_LICENSE_MOCK` on all platforms (Task 2).
- **First-run XML defaults contain macOS paths:** `default_config.xml` sets `left_path`/`right_path` to `/Volumes`, `font_name` to `Menlo`, and `hotlist` to `/System/Volumes/Data/Users/`; `default_hotlist.xml` and `default_favtab.xml` point to `/Volumes`, `/Applications`, and `~/Library/CloudStorage`. Keep those XML files untouched for macOS, and sanitize/seed Linux-native paths (`~`, `/home`, `/media`, `/mnt`, `/tmp`, system monospace font) during first-run initialization on Linux (Task 4).
- **Embedded terminal vs. window-level `Ctrl+*` shortcuts on Linux:** On macOS Qt maps `Ctrl+C` to `Cmd+C`, leaving physical `Ctrl+C` free for SIGINT in `TerminalWidget`. On Linux `Ctrl+C`, `Ctrl+D`, `Ctrl+L`, `Ctrl+U`, `Ctrl+W` are physical `Ctrl` keys and will be stolen by `MainWindow` `QAction` shortcuts unless `TerminalWidget.event()` accepts `QEvent.Type.ShortcutOverride` when focused (Task 4).
- **Go `atbsys` `cmd/status/metrics.go` is 100% macOS-specific beyond CPU/processes:** `metrics.go` invokes `/usr/sbin/sysctl`, `/usr/bin/vm_stat`, `/bin/df -k` (expecting macOS's 9-column BSD layout and `/Volumes/*`), `/sbin/route` + `/usr/sbin/netstat -ib` (expecting `<Link#`), `/usr/sbin/ioreg`, and `/usr/bin/pmset` + `system_profiler`. All six collectors (`cpu`, `processes`, `memory`, `disk`, `network`, `battery`/`gpu`) must split cleanly into `*_darwin.go` (unchanged) and `*_linux.go` reading `/proc` and `/sys` (Task 6).
- **Nuitka `sys.frozen` detection in `AtbSysInstaller`:** Nuitka standalone sets `"__compiled__"` rather than `sys.frozen` in standard mode; `AtbSysInstaller.find_binary()` must recognize bundled Linux installations (`exe_dir / "install_source"` or `exe_dir / "atbsys"`) so packaged builds always resolve the bundled `atbsys` binary first (Task 6).
- **CDN & anonymous AUR URL verified:** Both `https://storage.aitobox.com/@s/atbcenter/ATBCmder` and the existing default `upgrade.check_url` (`https://storage.aitobox.com/@s/bNAshV6G/ATBCmder`) resolve to the exact same AList share directory, and `https://storage.aitobox.com/sd/atbcenter/ATBCmder/<filename>` returns HTTP 200 anonymously—so `upgrade.check_url` stays unchanged and `PKGBUILD` can use `/sd/atbcenter/ATBCmder/...` directly (Tasks 9 & 13).

---

## Phase 1: Runtime Port & Linux Test CI

### Task 1: Platform Capabilities Module & Safe Hidden-Command Helper

**Files:**
- Create: `src/atbcmder/platform/capabilities.py`
- Test: `tests/platform/test_capabilities.py`

**Interfaces:**
- Produces:
  - `IS_MACOS: bool`, `IS_LINUX: bool`
  - `FeatureName` literal / constants: `"system_clean"`, `"app_uninstall"`, `"finder_color_tags"`, `"quicklook"`, `"iwork_quicklook"`, `"share_sheet"`, `"airdrop"`, `"app_sandbox"`, `"storekit_licensing"`, `"smb_mount"`, `"volume_eject"`, `"spotlight_search"`, `"recent_changes"`
  - `feature_available(feature: str, *, platform_name: str | None = None, which: Callable[[str], str | None] = shutil.which) -> bool`
  - `notify_feature_unavailable(parent: QWidget | None, feature_title: str) -> None`

- [ ] **Step 1: Write failing unit tests in `tests/platform/test_capabilities.py`**
  - Verify that for `platform_name="darwin"`, all macOS features (`system_clean`, `app_uninstall`, `finder_color_tags`, `quicklook`, `iwork_quicklook`, `share_sheet`, `airdrop`, `app_sandbox`, `storekit_licensing`, `smb_mount`, `volume_eject`, `spotlight_search`, `recent_changes`) return `True`.
  - Verify that for `platform_name="linux"`, `system_clean`, `app_uninstall`, `finder_color_tags`, `quicklook`, `iwork_quicklook`, `share_sheet`, `airdrop`, `app_sandbox`, `storekit_licensing`, `smb_mount`, and `spotlight_search` return `False`.
  - Verify that `volume_eject` on `"linux"` returns `True` when `which("udisksctl")` returns `"/usr/bin/udisksctl"` and `False` when `which("udisksctl")` returns `None`.
  - Verify that `recent_changes` returns `True` on `"linux"`.
  - Verify unknown feature names raise `ValueError` so typos fail fast during development.

- [ ] **Step 2: Implement `src/atbcmder/platform/capabilities.py`**
  - Implement pure capability evaluation + `notify_feature_unavailable(parent, feature_title)` using `QMessageBox.information(parent, tr("Feature Unavailable"), safe_tr("%s is not available on Linux.", feature_title))` (or logging cleanly when `parent` is `None` / no `QApplication` is active).

- [ ] **Step 3: Verify**
  - Run: `QT_QPA_PLATFORM=offscreen PYTHONPATH=src:. conda run -n ATBCmder python -m pytest tests/platform/test_capabilities.py -v`
  - Run: `conda run -n ATBCmder ruff check src/atbcmder/platform/capabilities.py`

---

### Task 2: Linux Freeware Licensing & "Get ATBCmder for macOS" Promotion UI

**Files:**
- Modify: `src/atbcmder/core/license_service.py`
- Modify: `src/atbcmder/ui/main_window_toolbar.py`
- Modify: `src/atbcmder/ui/main_window_menus.py`
- Modify: `src/atbcmder/ui/main_window_tool_panels.py`
- Modify: `src/atbcmder/ui/dialogs.py`
- Modify: `src/atbcmder/core/commands/help_commands.py`
- Modify: `tests/packaging/test_license_service.py`
- Modify: `tests/packaging/test_paywall_dialog.py`

**Interfaces:**
- `MACOS_PROMO_URL = "https://cmder.aitobox.com"`
- `cm_GetMacOSVersion` command registered in `help_commands.py` and wired on `MainWindow.cmd_GetMacOSVersion(self) -> None` (`QDesktopServices.openUrl(QUrl(MACOS_PROMO_URL))`).

- [ ] **Step 1: Update & extend tests in `tests/packaging/test_license_service.py` and `tests/packaging/test_paywall_dialog.py`**
  - In `test_license_service.py`:
    - Add `monkeypatch.setattr(sys, "platform", "darwin")` to `test_fallback_when_no_dylib`, `test_invalid_mock_env`, and `test_mock_cdll_purchase_failure` so they explicitly verify macOS fallback semantics regardless of host OS.
    - Update `test_non_darwin_platform` to assert `state == LicenseState.LICENSED` on `"linux"`, and add `test_linux_refresh_emits_licensed` + `test_linux_still_honors_mock_env` (verifying `ATB_LICENSE_MOCK` still overrides for tests).
  - Add UI tests checking that when `feature_available("storekit_licensing")` is `False` (Linux):
    - `MainWindow._license_badge` has `license_available == False` and `isVisible() == False`.
    - Help menu hides `cm_License` (`License & Registration...`) and shows `cm_GetMacOSVersion` (`Get ATBCmder for macOS...`).
    - `AboutDialog` hides `buy_btn`, shows `License: Free for Linux`, and displays a `"Get ATBCmder for macOS..."` button that opens `https://cmder.aitobox.com`.

- [ ] **Step 2: Implement Linux licensing & promotion UI**
  - `src/atbcmder/core/license_service.py`: In `check()` and `refresh()`, after checking `ATB_LICENSE_MOCK`, if `sys.platform.startswith("linux")`, set `self._current_state = LicenseState.LICENSED`, `self._days_remaining = 0`, emit `state_changed` if changed on `refresh()`, and return `LicenseState.LICENSED`.
  - `src/atbcmder/ui/main_window_toolbar.py`: In `_update_license_badge()`, if `not feature_available("storekit_licensing")`, set `license_available` property to `False`, hide `self._license_badge`, and return.
  - `src/atbcmder/ui/main_window_menus.py` & `core/commands/help_commands.py`: Register `cm_GetMacOSVersion`; in `_build_help_menu()`, show `act_license` only when `feature_available("storekit_licensing")`, and on Linux add `act_get_macos = QAction(tr("Get ATBCmder for &macOS..."), self)` connected to `self.cmd_GetMacOSVersion`. Guard `cmd_License` in `main_window_tool_panels.py` so direct invocation on Linux redirects to `cmd_GetMacOSVersion` instead of opening the StoreKit `PaywallDialog`.
  - `src/atbcmder/ui/dialogs.py` (`AboutDialog`): On Linux (`IS_LINUX`), set `desc_label` to `tr("A modern, keyboard-native dual-pane file manager.")` (keeping macOS text verbatim on `IS_MACOS`), show `tr("License: Free Edition for Linux")`, hide `buy_btn`, and show `macos_promo_btn = QPushButton(tr("Get ATBCmder for macOS..."), self)` opening `https://cmder.aitobox.com` (also updated in `retranslate_ui()`).

- [ ] **Step 3: Verify**
  - Run: `QT_QPA_PLATFORM=offscreen PYTHONPATH=src:. conda run -n ATBCmder python -m pytest tests/packaging/test_license_service.py tests/packaging/test_paywall_dialog.py -v`
  - Run: `conda run -n ATBCmder ruff check src && conda run -n ATBCmder python -m scripts.ci.pyright_gate`

---

### Task 3: Hide Unavailable macOS Features Across Menus, Context Menus, Options, Viewer, VFS & Tutorial

**Files:**
- Modify: `src/atbcmder/ui/main_window_menus.py`
- Modify: `src/atbcmder/ui/main_window_tool_panels.py`
- Modify: `src/atbcmder/ui/main_window_config_commands.py`
- Modify: `src/atbcmder/ui/main_window_navigation.py`
- Modify: `src/atbcmder/ui/main_window_file_commands.py`
- Modify: `src/atbcmder/ui/main_window.py`
- Modify: `src/atbcmder/ui/breadcrumb_bar.py`
- Modify: `src/atbcmder/ui/script_manager_dialog.py`
- Modify: `src/atbcmder/ui/system_tools/disk_analyze_panel.py`
- Modify: `src/atbcmder/ui/system_tools/system_status_panel.py`
- Modify: `src/atbcmder/ui/options/page_fileview.py`
- Modify: `src/atbcmder/ui/file_table_view.py`
- Modify: `src/atbcmder/ui/universal_viewer/presentation_panel.py`
- Modify: `src/atbcmder/ui/universal_viewer/document_panel.py`
- Modify: `src/atbcmder/ui/universal_viewer/spreadsheet_panel.py`
- Modify: `src/atbcmder/ui/main_window_network.py`
- Modify: `src/atbcmder/ui/network_connection_dialog.py`
- Modify: `src/atbcmder/ui/connection_manager_dialog.py`
- Modify: `src/atbcmder/vfs/samba_mounter.py`
- Modify: `src/atbcmder/ui/tutorial/tutorial_steps.py`
- Create: `tests/panels/test_linux_feature_gating.py`

- [ ] **Step 1: Write failing tests in `tests/panels/test_linux_feature_gating.py`**
  - Monkeypatch `capabilities` / platform to Linux and assert:
    - Tools menu hides `cm_CleanSystem` and `cm_UninstallApp` while keeping `cm_SystemStatus`, `cm_DiskUsageAnalyzer`, `cm_DiskBenchmark`, and `cm_RecentChanges`.
    - Configuration menu hides `cm_GrantFilesystemAccess` (and avoids double consecutive separators).
    - Direct calls to `cmd_CleanSystem()`, `cmd_UninstallApp()`, `cmd_GrantFilesystemAccess()`, `cmd_Share()`, `cmd_AirDrop()` do not raise exceptions or instantiate macOS panels/pickers, and instead call `notify_feature_unavailable`.
    - `PageFileView._color_tag_group` is hidden and `color_tag` column stays hidden on Linux even if `show_color_tags` was set in XML.
    - Universal Viewer `PresentationPanel` and `DocumentPanel` hide `quicklook_btn` on Linux; opening `.numbers`/`.key`/`.pages` without embedded preview shows a clean unsupported-format message rather than mentioning `qlmanage`.
    - Network connection protocol selector hides `"smb"` on Linux in v1, and `SambaMounter.connect()` returns `False` with a translated message on non-macOS instead of raising `FileNotFoundError: mount_smbfs`.
    - Tutorial step builder omits `Clean` and `Uninstall` steps on Linux.

- [ ] **Step 2: Apply capability gating across all UI surfaces & command handlers**
  - **Menus & handlers:** Gate `act_clean_system` (`system_clean`), `act_uninstall_app` (`app_uninstall`), `act_permission` (`app_sandbox`), Share/AirDrop menu & context-menu items (`share_sheet` / `airdrop`), and QuickLook context-menu items (`quicklook`). Add early capability checks with `notify_feature_unavailable` inside `cmd_CleanSystem`, `cmd_UninstallApp`, `cmd_GrantFilesystemAccess`, `cmd_Share`, `cmd_AirDrop`.
  - **"Reveal in Finder" -> "Show in File Manager" on Linux:** Introduce a small helper `reveal_in_file_manager_label() -> str` (`tr("Reveal in Finder")` on macOS, `tr("Show in File Manager")` on Linux) and `reveal_path_in_file_manager(path: str) -> bool` (`open -R` on macOS; on Linux, `dbus-send` `org.freedesktop.FileManager1.ShowItems` with fallback to `xdg-open` on `os.path.dirname(path)`), updating `main_window.py`, `breadcrumb_bar.py`, `script_manager_dialog.py`, `disk_analyze_panel.py`, and `system_status_panel.py`.
  - **Color tags, QuickLook/iWork, SMB, Tutorial:** Gate via `feature_available("finder_color_tags")`, `feature_available("iwork_quicklook")`, `feature_available("smb_mount")`, and filter tutorial steps in `tutorial_steps.py`.

- [ ] **Step 3: Verify**
  - Run: `QT_QPA_PLATFORM=offscreen PYTHONPATH=src:. conda run -n ATBCmder python -m pytest tests/panels/test_linux_feature_gating.py tests/tutorial tests/viewer -q`
  - Run: `conda run -n ATBCmder ruff check src`

---

### Task 4: Linux Startup Defaults, Fonts, Terminal Launcher, Keyring Fallback, Wayland Hotkeys & Directory Watcher

**Files:**
- Modify: `src/atbcmder/main.py`
- Modify: `src/atbcmder/ui/typography.py`
- Modify: `src/atbcmder/ui/terminal_widget.py`
- Modify: `src/atbcmder/platform/terminal.py`
- Modify: `src/atbcmder/ui/main_window_hotkeys.py`
- Modify: `src/atbcmder/core/hotkeys.py`
- Modify: `src/atbcmder/core/dir_watcher.py`
- Modify: `src/atbcmder/vfs/connection_manager.py`
- Modify: `src/atbcmder/vfs/cloud_auth.py`
- Create: `tests/config/test_linux_defaults.py`
- Create: `tests/vfs/test_keyring_fallback.py`
- Modify: `tests/platform/test_terminal_launcher.py`

- [ ] **Step 1: Write failing unit/UI tests**
  - `tests/config/test_linux_defaults.py`:
    - First-run config initialization on Linux rewrites `/Volumes` left/right panel defaults to `str(Path.home())`, seeds Linux hotlist entries (`~/`, `~/Desktop`, `~/Downloads`, `~/Documents`, `/home`, `/media`, `/mnt`, `/tmp` — no `iCloud Drive` or `/System/Volumes/Data/Users/`), and seeds `Linux Common Directories` in `atbfavtab.xml`.
    - `HotkeyManager.get_default_bindings()` on Linux drops `Meta+*` window-manager-conflicting defaults (`Meta+Q`, `Meta+Shift+F12`, `Meta+Shift+M`, `Meta+Shift+U`) and maps `cm_QuickView` to `Ctrl+Q` (matching Double Commander on Linux; verify `cm_Quit` uses `Alt+X` / `Ctrl+Shift+Q` so there is no collision).
    - Focused `TerminalWidget` accepts `QEvent.Type.ShortcutOverride` for `Ctrl+C`, `Ctrl+D`, `Ctrl+L`, `Ctrl+U`, `Ctrl+W`, `Ctrl+R` so keystrokes reach the shell instead of firing `MainWindow` actions.
  - `tests/platform/test_terminal_launcher.py`:
    - `_open_terminal_linux` probes installed emulators in priority order (`$TERMINAL`, `x-terminal-emulator`, `ptyxis`, `kgx`, `gnome-terminal`, `konsole`, `xfce4-terminal`, `kitty`, `alacritty`, `wezterm`, `foot`, `tilix`, `mate-terminal`, `xterm`) using appropriate argument syntax (`--` vs `-e`) and returns `False` cleanly when no terminal binary exists.
  - `tests/vfs/test_keyring_fallback.py`:
    - Simulating `keyring.errors.NoKeyringError` on `ConnectionManager` password save/load and `CloudAuth` token persistence degrades to in-memory session storage and logs/returns a clean translated warning instead of raising an unhandled exception.
  - Directory watcher test in `tests/core/test_dir_watcher.py` (or existing watcher test file):
    - When `FSEvents` is `None` and `QFileSystemWatcher.addPath()` returns `False` (inotify watch exhaustion), `DirWatcher` logs a one-time warning and does not crash or leak broken entries.

- [ ] **Step 2: Implement all six Linux runtime adaptations**
  - **`main.py`:**
    1. Before `QApplication(sys.argv)`: if `sys.platform.startswith("linux")` and `"QT_QPA_PLATFORM"` not in `os.environ`, set `os.environ["QT_QPA_PLATFORM"] = "wayland;xcb"`.
    2. In `_initialize_configuration()`, `_initialize_hotlist_config()`, and `_initialize_favtab_config()`: when creating fresh config files on `IS_LINUX`, normalize panel paths to `str(Path.home())`, replace `Menlo` with a cross-platform resolved monospace family (`QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont).family()`), and write Linux-native default hotlist/favtab sets (leaving macOS initialization paths untouched).
  - **`typography.py` & hardcoded `QFont("Menlo", ...)` in `terminal_widget.py` / `diff_viewer.py`:** Add `monospace_font(size: int) -> QFont` helper preferring `Menlo` on macOS and `JetBrains Mono` / `DejaVu Sans Mono` / `Noto Sans Mono` / `Monospace` (`StyleHint.Monospace`) on Linux.
  - **`terminal_widget.py`:** Override `event(self, ev: QEvent) -> bool` to `ev.accept()` and return `True` on `QEvent.Type.ShortcutOverride` for terminal control combinations (`Ctrl+A..Z` except dedicated terminal-toggle shortcut `Ctrl+T` or configurable passthrough) when the terminal has focus.
  - **`hotkeys.py`:** Apply Linux default shortcut overrides inside `HotkeyManager.get_default_bindings()` gated by `IS_LINUX`.
  - **`platform/terminal.py`:** Upgrade `_open_terminal_linux` with explicit emulator table and `OSError` handling.
  - **`ui/main_window_hotkeys.py`:** Guard `_load_pynput_hotkeys()` and `GlobalHotkeyWorker.run()` against Wayland / headless X11 connection exceptions (`ImportError`, `OSError`, `RuntimeError`, `Xlib.error.DisplayError`), logging once and disabling global hotkeys cleanly.
  - **`core/dir_watcher.py`:** Check `QFileSystemWatcher.addPath()` return value and log inotify limit exhaustion once.
  - **`vfs/connection_manager.py` & `vfs/cloud_auth.py`:** Catch `KeyringError` / `NoKeyringError` cleanly with session-memory fallback.

- [ ] **Step 3: Verify**
  - Run: `QT_QPA_PLATFORM=offscreen PYTHONPATH=src:. conda run -n ATBCmder python -m pytest tests/config/test_linux_defaults.py tests/vfs/test_keyring_fallback.py tests/platform/test_terminal_launcher.py -v`
  - Run: `conda run -n ATBCmder ruff check src && conda run -n ATBCmder python -m scripts.ci.pyright_gate`

---

### Task 5: Linux Volume Eject (`udisksctl`) & Mount Display Names

**Files:**
- Modify: `src/atbcmder/core/volume_eject.py`
- Modify: `src/atbcmder/utils/drive_utils.py`
- Create: `tests/platform/test_volume_eject_linux.py`

**Interfaces:**
- Extend `Volume` dataclass backwards-compatibly: `Volume(mount_point: str, fstype: str, device: str = "")`.
- Add `linux_mount_info(path: str, mountinfo_path: str = "/proc/self/mountinfo") -> tuple[str, str, str] | None`.

- [ ] **Step 1: Write failing unit tests in `tests/platform/test_volume_eject_linux.py`**
  - Test `linux_mount_info` against sample `/proc/self/mountinfo` content including octal escapes (`\040` for spaces in USB drive names like `/run/media/alice/My\040USB`), nested submounts (picking longest matching mount point prefix), and ` - ` separator before `fstype source super_opts`.
  - Test `ejectable_volume` on Linux:
    - Returns `Volume` for `/media/alice/USB`, `/run/media/alice/My USB`, `/mnt/usb1`.
    - Returns `None` for `/`, `/home`, `/boot/efi`, `/var`, `/snap/core22/123`, `vfs://...`.
  - Test `eject` on Linux:
    - Block device (`/dev/sdb1`, `vfat`): runs `udisksctl unmount -b /dev/sdb1` (with `--force` if `force=True`), then attempts `udisksctl power-off -b /dev/sdb1` (ignoring non-zero power-off if device stays unmounted).
    - Network/FUSE mount (`cifs` / `fuse.sshfs`): unmounts cleanly via `gio mount -u <mount_point>` (falling back to `umount <mount_point>`) without calling `power-off`.
  - Verify existing macOS tests for `volume_eject.py` continue passing untouched.

- [ ] **Step 2: Implement Linux mount parsing, `udisksctl` eject, and volume label fallback**
  - Update `src/atbcmder/core/volume_eject.py` keeping `sys.platform == "darwin"` (`DISKUTIL`, `/Volumes`, `macos_xattr.mount_info`) completely intact, and adding the Linux branch when `sys.platform.startswith("linux")`.
  - In `src/atbcmder/utils/drive_utils.py`, add Linux volume label lookup via `/dev/disk/by-label` symlink resolution (unescaping `\x20`) before falling back to `os.path.basename(mountpoint)`.

- [ ] **Step 3: Verify**
  - Run: `QT_QPA_PLATFORM=offscreen PYTHONPATH=src:. conda run -n ATBCmder python -m pytest tests/platform/test_volume_eject_linux.py tests/platform/test_drive_utils.py -v`
  - Run: `conda run -n ATBCmder ruff check src && conda run -n ATBCmder python -m scripts.ci.pyright_gate`

---

### Task 6: Go `atbsys` Linux `/proc` & `/sys` Collectors + Bundled Binary Discovery

**Files:**
- Create: `src/atbsys-bridge/cmd/status/metrics_darwin.go` (extracted verbatim from `metrics.go`)
- Modify: `src/atbsys-bridge/cmd/status/metrics.go` (shared cross-platform helpers & types)
- Modify: `src/atbsys-bridge/cmd/status/cpu_other.go` (`//go:build (!darwin && !linux) || (darwin && !cgo)`)
- Modify: `src/atbsys-bridge/cmd/status/processes_other.go` (`//go:build (!darwin && !linux) || (darwin && !cgo)`)
- Create: `src/atbsys-bridge/cmd/status/cpu_linux.go`
- Create: `src/atbsys-bridge/cmd/status/processes_linux.go`
- Create: `src/atbsys-bridge/cmd/status/metrics_linux.go`
- Create: `src/atbsys-bridge/cmd/status/linux_parsers.go` (pure parser functions without build tag so parser unit tests run on both macOS and Linux!)
- Create: `src/atbsys-bridge/cmd/status/linux_parsers_test.go`
- Modify: `src/atbcmder/core/atbsys/bridge_installer.py`
- Modify: `tests/system_tools/test_atbsys_bridge.py`

- [ ] **Step 1: Write Go parser tests in `linux_parsers_test.go` & Python locator test in `test_atbsys_bridge.py`**
  - Test pure parsers on fixture strings:
    - `parseProcStatCPU` (`/proc/stat` `cpu  ...` jiffies delta including `iowait`, `irq`, `softirq`, `steal`).
    - `parseProcCPUInfoModel` (`/proc/cpuinfo` `model name : AMD Ryzen ...`).
    - `parseProcPIDStatAndStatm` (`/proc/[pid]/stat` with tricky process names containing spaces and parentheses like `1234 (Web Content (1)) S ...` + `/proc/[pid]/statm` RSS pages).
    - `parseProcMeminfo` (`/proc/meminfo` `MemTotal`, `MemAvailable`, pressure level calculation).
    - `parseProcMountinfoTargets` (`/proc/self/mountinfo` filtering virtual filesystems `tmpfs`/`proc`/`sysfs`/`squashfs`/`overlay`/`cgroup2` and deduplicating bind mounts by `major:minor`).
    - `parseProcNetRouteAndDev` (`/proc/net/route` default gateway `00000000` interface + `/proc/net/dev` RX/TX byte counters).
    - `parseSysfsBattery` (`/sys/class/power_supply/BAT0/{capacity,status,energy_full,energy_full_design}`).
  - In `tests/system_tools/test_atbsys_bridge.py`, test that `AtbSysInstaller.find_binary()` prioritizes `exe_dir / "atbsys"` when `(exe_dir / "install_source").exists()` even if `sys.frozen` is `False` (Nuitka standalone layout).

- [ ] **Step 2: Implement Linux `/proc` & `/sys` collectors and split `metrics_darwin.go`**
  - Move macOS-only `collector` methods (`model`, `memoryInfo`, `diskInfo`, `networkInfo`, `gpuInfo`, `batteryInfo`) into `metrics_darwin.go` (`//go:build darwin`) with zero logic changes; keep `parseDiskInfo`, `parseNetworkCounters`, `parseGPUInfo`, `parseBatteryInfo`, `parseBatteryHealth`, `vmStatValue`, `parseVmStatValue` accessible so all existing `status_test.go` tests on macOS pass unchanged.
  - Implement `cpu_linux.go`, `processes_linux.go`, and `metrics_linux.go` (`//go:build linux`) backed by `linux_parsers.go` and `syscall.Statfs` (zero external subprocesses required on Linux!).
  - Update `AtbSysInstaller.find_binary()` in `src/atbcmder/core/atbsys/bridge_installer.py` to detect Nuitka standalone bundles via `getattr(sys, "frozen", False) or "__compiled__" in globals() or (exe_dir / "install_source").is_file()`.

- [ ] **Step 3: Verify on macOS + Linux cross-compile + Lima Linux run (if VM available)**
  - Run: `(cd src/atbsys-bridge && go test -v ./... && GOOS=linux GOARCH=amd64 CGO_ENABLED=0 go test -c ./cmd/status -o /tmp/status-linux.test && GOOS=linux GOARCH=amd64 CGO_ENABLED=0 go test -c ./cmd/recent -o /tmp/recent-linux.test && GOOS=linux GOARCH=amd64 CGO_ENABLED=0 go build -o /tmp/atbsys-linux .)`
  - Clean up `/tmp/status-linux.test`, `/tmp/recent-linux.test`, `/tmp/atbsys-linux`.
  - Run: `QT_QPA_PLATFORM=offscreen PYTHONPATH=src:. conda run -n ATBCmder python -m pytest tests/system_tools -q`

---

### Task 7: Audit Test Suite for Linux Compatibility & Add `.github/workflows/test-linux.yml`

**Files:**
- Modify: macOS-only test files in `tests/` (adding `pytest.mark.skipif(sys.platform != "darwin", reason="macOS-only")` only where real macOS frameworks/binaries/paths like `/System`, `osascript`, `hdiutil`, `diskutil`, `xattr`, `PyObjC`, or macOS `.app` signing are invoked)
- Create: `.github/workflows/test-linux.yml`
- Create: `tests/packaging/test_linux_workflows.py`

- [ ] **Step 1: Audit `tests/` for unguarded darwin dependencies**
  - Inspect all tests referencing `/Volumes`, `/Applications`, `/System/Volumes`, `diskutil`, `hdiutil`, `osascript`, `codesign`, `lipo`, `PyObjC`, `ATBLicenseKit`, `SambaMounter` (`mount_smbfs`), `CleanPanel`, `UninstallPanel`, and `PermissionOnboardingDialog`.
  - Keep cross-platform/mocked unit tests enabled on Linux; mark genuinely darwin-bound integration tests with `pytest.mark.skipif(sys.platform != "darwin", reason="macOS-only")`.

- [ ] **Step 2: Create `.github/workflows/test-linux.yml` and `tests/packaging/test_linux_workflows.py`**
  - `.github/workflows/test-linux.yml`:
    - `name: Test on x86_64 Linux`
    - Triggers: `push` (`branches: [main]`, `paths-ignore: ['**.md', 'docs/**']`), `pull_request` (`paths-ignore: ['**.md', 'docs/**']`), `workflow_dispatch`.
    - `runs-on: ubuntu-24.04`, `timeout-minutes: 60`
    - `env`: `QT_QPA_PLATFORM: offscreen`, `PYTHONPATH: src:.`
    - Steps:
      1. `actions/checkout@v4`
      2. `sudo apt-get update && sudo apt-get install -y --no-install-recommends libegl1 libgl1 libxkbcommon0 libdbus-1-3 libfontconfig1 libglib2.0-0 libxcb-cursor0 xdg-utils p7zip-full`
      3. `actions/setup-python@v5` (`python-version: '3.12'`, pip cache)
      4. `actions/setup-go@v5` (`go-version-file: 'src/atbsys-bridge/.go-version'`)
      5. Build & test Go bridge: `(cd src/atbsys-bridge && go test ./... && CGO_ENABLED=0 go build -o bin/atbsys .)`
      6. `pip install --upgrade pip && pip install -e ".[test,lua,pdf-search,epub]"`
      7. Lint & typecheck: `ruff check src` and `python -m scripts.ci.pyright_gate`
      8. Pytest: `python -m pytest tests/ -q`
  - Write `tests/packaging/test_linux_workflows.py` validating YAML syntax, runner, `QT_QPA_PLATFORM: offscreen`, Go test/build step, ruff/pyright gates, and verifying none of the macOS workflow files were modified.

- [ ] **Step 3: Verify**
  - Run: `QT_QPA_PLATFORM=offscreen PYTHONPATH=src:. conda run -n ATBCmder python -m pytest tests/packaging -q`

---

### Task 8: Sync & Translate Phase 1 i18n Catalogs

**Files:**
- Modify: `src/atbcmder/locale/atbcmder.pot` and `src/atbcmder/locale/*/LC_MESSAGES/atbcmder.{po,mo}`

- [ ] **Step 1: Extract & sync catalogs**
  - Run: `PYTHONPATH=src:. conda run -n ATBCmder python -m scripts.sync_catalogs`

- [ ] **Step 2: Provide idiomatic translations across all 31 locales & compile `.mo`**
  - Add accurate, natural translations (no machine-literal phrasing or mixed English/CJK) for all new Phase 1 msgids (`"Get ATBCmder for &macOS..."`, `"Get ATBCmder for macOS..."`, `"License: Free Edition for Linux"`, `"A modern, keyboard-native dual-pane file manager."`, `"Show in File Manager"`, `"Feature Unavailable"`, `"%s is not available on Linux."`, keyring session-only warning, etc.).
  - Run: `PYTHONPATH=src:. conda run -n ATBCmder python -m scripts.compile_mo`

- [ ] **Step 3: Verify**
  - Run: `QT_QPA_PLATFORM=offscreen PYTHONPATH=src:. conda run -n ATBCmder python -m pytest tests/i18n -q`

---

## Phase 2: Multi-Distro Packaging & Linux Release CI

### Task 9: Packaging Metadata, EULA Draft, Desktop Entry, AppRun, `nfpm` Config & AUR `PKGBUILD`

**Files:**
- Create: `packaging/linux/EULA.txt`
- Create: `packaging/linux/atbcmder.desktop`
- Create: `packaging/linux/AppRun`
- Create: `packaging/linux/nfpm.yaml`
- Create: `packaging/linux/aur/PKGBUILD.in`
- Create: `scripts/linux/render_aur_pkgbuild.py`
- Create: `tests/packaging/test_linux_packaging_metadata.py`

- [ ] **Step 1: Write failing validation tests in `tests/packaging/test_linux_packaging_metadata.py`**
  - Validate `packaging/linux/EULA.txt` exists, is non-empty UTF-8, and identifies ATBCmder / AItoBox freeware distribution terms.
  - Validate `packaging/linux/atbcmder.desktop` required freedesktop keys (`Type=Application`, `Name=ATBCmder`, `Exec=atbcmder %U`, `Icon=atbcmder`, `Categories=System;FileTools;FileManager;`, `MimeType=inode/directory;`, `StartupWMClass=ATBCmder`).
  - Validate `packaging/linux/nfpm.yaml` parses as YAML, declares `license: LicenseRef-ATBCmder-EULA`, maps `/opt/atbcmder`, `/usr/bin/atbcmder` symlink, `/usr/share/applications/atbcmder.desktop`, hicolor icons, and `/usr/share/licenses/atbcmder/EULA.txt`.
  - Validate `scripts/linux/render_aur_pkgbuild.py` renders `PKGBUILD.in` with `pkgver`, `sha256sums`, `license=('LicenseRef-ATBCmder-EULA')`, `source=("https://storage.aitobox.com/sd/atbcenter/ATBCmder/ATBCmder-${pkgver}-linux-x86_64.tar.gz")`, writes `install_source` = `aur`, and installs `EULA.txt` to `/usr/share/licenses/${pkgname}/EULA.txt`.

- [ ] **Step 2: Author packaging templates and `render_aur_pkgbuild.py`**
  - Draft clear proprietary freeware `packaging/linux/EULA.txt` (free of charge to install/use, verbatim redistribution of unmodified official packages permitted for non-commercial distribution/AUR packaging, no reverse-engineering/modification, no warranty, © AItoBox — flagged for owner review before v1 tag).
  - Create `atbcmder.desktop`, `AppRun` (`chmod +x`), `nfpm.yaml`, `aur/PKGBUILD.in`, and `scripts/linux/render_aur_pkgbuild.py`.

- [ ] **Step 3: Verify**
  - Run: `QT_QPA_PLATFORM=offscreen PYTHONPATH=src:. conda run -n ATBCmder python -m pytest tests/packaging/test_linux_packaging_metadata.py tests/packaging/test_scripts_dir_hygiene.py -v`

---

### Task 10: Nuitka Standalone Builder (`manylinux_2_28`) & Multi-Format Packaging Scripts

**Files:**
- Create: `scripts/linux/build_atbsys_linux.sh`
- Create: `scripts/linux/build_nuitka_linux.sh`
- Create: `scripts/linux/prune_linux_bundle.sh`
- Create: `scripts/linux/package_all_linux.sh`

- [ ] **Step 1: Create `scripts/linux/build_atbsys_linux.sh`**
  - Compiles `src/atbsys-bridge` with `CGO_ENABLED=0 GOOS=linux GOARCH=amd64 go build -trimpath -ldflags="-s -w" -o build/linux/atbsys .` and verifies `--version` / ELF static linkage.

- [ ] **Step 2: Create `scripts/linux/build_nuitka_linux.sh` and `scripts/linux/prune_linux_bundle.sh`**
  - `build_nuitka_linux.sh`:
    - Uses `python -m nuitka --standalone` (`nuitka==4.2.2`) with `--enable-plugin=pyside6`.
    - Includes Qt plugin families: `platforms` (`qxcb`, `qwayland-generic`, `qwayland-egl`, `qoffscreen`), `platforminputcontexts` (`qibusplatforminputcontextplugin`, `qcomposeplatforminputcontextplugin`), `wayland-shell-integration`, `xcbglintegrations`, `imageformats`, `iconengines` (`qsvgicon`), `tls`.
    - Includes data directories matching macOS (`src/atbcmder/resources=atbcmder/resources`, `src/atbcmder/locale=atbcmder/locale`, `resource=resource`) plus `build/linux/atbsys` placed at bundle root `atbsys` (`chmod 0755`) and `packaging/linux/EULA.txt`.
    - Passes `--nofollow-import-to=objc,AppKit,Foundation,Cocoa,CoreServices,FSEvents,Quartz,xattr,pytest,hypothesis`.
    - Produces output binary named `atbcmder` inside `build/linux/atbcmder.dist/`.
  - `prune_linux_bundle.sh`: strips unused Qt6 modules (`libQt6Qml*`, `libQt6Quick*`, `libQt63D*`, `libQt6Designer*`, `libQt6ShaderTools*`, unless WebEngine is enabled) and `.po` source files if `.mo` is compiled (matching `scripts/prune_bundle.sh` policy safely).

- [ ] **Step 3: Create `scripts/linux/package_all_linux.sh`**
  - Reads version from `pyproject.toml` (or `APP_VERSION` env).
  - Stages clean copies of `atbcmder.dist` into `build/linux/out/` and produces exact spec filenames:
    1. `ATBCmder-${VER}-linux-x86_64.tar.gz` (`install_source` = `tarball`, `EULA.txt` at archive top directory `ATBCmder-${VER}-linux-x86_64/`).
    2. `ATBCmder-${VER}-x86_64.AppImage` (`install_source` = `appimage`, `AppRun`, `atbcmder.desktop`, icon, `EULA.txt`, built via `ARCH=x86_64 appimagetool --no-appstream`).
    3. `atbcmder_${VER}_amd64.deb` (`install_source` = `deb`, built via `nfpm pkg --config packaging/linux/nfpm.yaml --packager deb`).
    4. `atbcmder-${VER}-1.x86_64.rpm` (`install_source` = `rpm`, built via `nfpm pkg --config packaging/linux/nfpm.yaml --packager rpm`).
    5. `PKGBUILD` (rendered via `python3 scripts/linux/render_aur_pkgbuild.py` using the actual SHA-256 of `ATBCmder-${VER}-linux-x86_64.tar.gz`).

- [ ] **Step 4: Verify shell scripts syntax & tests**
  - Run: `bash -n scripts/linux/build_atbsys_linux.sh scripts/linux/build_nuitka_linux.sh scripts/linux/prune_linux_bundle.sh scripts/linux/package_all_linux.sh`
  - Run: `QT_QPA_PLATFORM=offscreen PYTHONPATH=src:. conda run -n ATBCmder python -m pytest tests/packaging -q`

---

### Task 11: Add `.github/workflows/release-linux.yml` with Multi-Distro Container Smoke Tests

**Files:**
- Create: `.github/workflows/release-linux.yml`
- Modify: `tests/packaging/test_linux_workflows.py`

- [ ] **Step 1: Extend `tests/packaging/test_linux_workflows.py` with release workflow checks**
  - Assert `.github/workflows/release-linux.yml` has `workflow_dispatch` and `push.tags` (`v*`), builds inside `quay.io/pypa/manylinux_2_28_x86_64`, pins `nuitka==4.2.2`, runs signing script, uploads all 5 artifact types + `.sha256`/`.sig`, and defines container smoke-test jobs covering `debian:12`, `ubuntu:22.04`, `fedora:latest`, and `opensuse/leap:15.6`.

- [ ] **Step 2: Author `.github/workflows/release-linux.yml`**
  - **Job 1 (`build-packages`):**
    - `runs-on: ubuntu-24.04`
    - Build step runs inside `quay.io/pypa/manylinux_2_28_x86_64` container (using `/opt/python/cp312-cp312/bin/python`, Go toolchain matching `src/atbsys-bridge/.go-version`, `patchelf`, `ccache`, `nfpm`, `appimagetool`).
    - Executes `build_atbsys_linux.sh` -> `build_nuitka_linux.sh` -> `prune_linux_bundle.sh` -> `package_all_linux.sh` -> `python3 scripts/linux/sign_artifacts.py build/linux/out` (using `LINUX_UPDATE_SIGNING_KEY` secret when available; always writes `.sha256`, writes `.sig` when key secret is non-empty, failing tag builds if secret is missing so unsigned official releases cannot slip out).
    - Uploads `build/linux/out/*` via `actions/upload-artifact@v4`.
  - **Job 2 (`smoke-test`):**
    - `needs: build-packages`, matrix over:
      - `debian:12` (`.deb` install via `apt-get install -y ./atbcmder_*_amd64.deb` + AppImage `--appimage-extract-and-run` + tarball extract)
      - `ubuntu:22.04` (`.deb` install + AppImage `--appimage-extract-and-run`)
      - `fedora:latest` (`.rpm` install via `dnf install -y ./atbcmder-*.x86_64.rpm`)
      - `opensuse/leap:15.6` (`.rpm` install via `zypper --non-interactive install --allow-unsigned-rpm ./atbcmder-*.x86_64.rpm`)
    - In every container: verify `atbcmder --version`, verify `/usr/share/licenses/atbcmder/EULA.txt` exists, verify `install_source` content matches the package format, and run headless Qt startup smoke check (`QT_QPA_PLATFORM=offscreen`).

- [ ] **Step 3: Verify**
  - Run: `QT_QPA_PLATFORM=offscreen PYTHONPATH=src:. conda run -n ATBCmder python -m pytest tests/packaging/test_linux_workflows.py tests/packaging/test_ci_workflow_lint.py -v`

---

## Phase 3: Linux Auto-Update & Ed25519 Signing

### Task 12: Ed25519 Signing & Verification (`update_signing.py` & `sign_artifacts.py`)

**Files:**
- Create: `src/atbcmder/core/update_signing.py`
- Create: `scripts/linux/sign_artifacts.py`
- Create: `tests/packaging/test_update_signing.py`

**Interfaces:**
- `src/atbcmder/core/update_signing.py`:
  - `LINUX_UPDATE_PUBLIC_KEY_HEX: str` (32-byte Ed25519 public key in hex; initially a generated release public key—with instructions in `BUILD.md` if rotated before first public release).
  - `SignatureVerificationError(Exception)`
  - `parse_signature_bytes(raw: bytes | str) -> bytes` (accepts 64-byte raw binary or 128-char hex / base64 detached `.sig` file).
  - `compute_file_sha256(file_path: str | Path) -> str` (lowercase 64-char hex digest, streamed in 1 MiB chunks).
  - `build_signed_message(filename: str, sha256_hex: str) -> bytes` (`f"atbcmder-update-v1\n{filename}\n{sha256_hex.lower()}\n".encode("utf-8")` — binds BOTH the exact filename/version AND the SHA-256 digest so an attacker on the CDN cannot rename an older valid binary to a newer version!).
  - `verify_artifact_signature(file_path: str | Path, sig_data: bytes | str, *, expected_filename: str | None = None, public_key_hex: str = LINUX_UPDATE_PUBLIC_KEY_HEX) -> str` (verifies file SHA-256 + Ed25519 signature over `build_signed_message`, returning the verified `sha256_hex` or raising `SignatureVerificationError`).

- [ ] **Step 1: Write failing unit tests in `tests/packaging/test_update_signing.py`**
  - Generate an ephemeral Ed25519 keypair in pytest via `cryptography`:
    - Valid `.sig` + matching file & filename succeeds.
    - Modified 1 byte in artifact fails with `SignatureVerificationError`.
    - Valid artifact renamed to a higher version (`ATBCmder-9.9.9-x86_64.AppImage`) fails because `filename` is bound in `build_signed_message` (downgrade/relabel protection!).
    - Wrong public key, empty signature, or malformed hex fails with `SignatureVerificationError`.
    - CLI round-trip test invoking `scripts/linux/sign_artifacts.py` on a temp artifact directory creates `<file>.sha256` and `<file>.sig` that pass `verify_artifact_signature`.

- [ ] **Step 2: Implement `update_signing.py` and `scripts/linux/sign_artifacts.py`**
  - Implement `src/atbcmder/core/update_signing.py` using `cryptography.hazmat.primitives.asymmetric.ed25519`.
  - Implement `scripts/linux/sign_artifacts.py`:
    - `--keygen`: generates a fresh Ed25519 keypair and prints private key hex (for `LINUX_UPDATE_SIGNING_KEY` GitHub Secret) and public key hex (for `LINUX_UPDATE_PUBLIC_KEY_HEX`).
    - `<artifact_dir>`: computes `<name>.sha256` (`<sha256>  <name>\n`) for every `.AppImage`, `.deb`, `.rpm`, `.tar.gz`, and when `LINUX_UPDATE_SIGNING_KEY` env var (64-char hex seed) is present, writes `<name>.sig` (hex-encoded 64-byte Ed25519 signature over `build_signed_message(name, sha256_hex)`). Supports `--require-key` flag for release tags.

- [ ] **Step 3: Verify**
  - Run: `QT_QPA_PLATFORM=offscreen PYTHONPATH=src:. conda run -n ATBCmder python -m pytest tests/packaging/test_update_signing.py -v`
  - Run: `conda run -n ATBCmder ruff check src/atbcmder/core/update_signing.py && conda run -n ATBCmder python -m scripts.ci.pyright_gate`

---

### Task 13: Linux Install-Source Detection & `upgrade_manager.py` Linux Branch

**Files:**
- Modify: `src/atbcmder/core/upgrade_manager.py`
- Create: `tests/packaging/test_linux_upgrade_manager.py`

**Interfaces:**
- `LinuxInstallSource` values: `"appimage"`, `"tarball"`, `"deb"`, `"rpm"`, `"aur"`, `"unknown"`.
- `detect_linux_install_source(*, env: Mapping[str, str] | None = None, exe_path: Path | None = None) -> str`
- Extend `VersionInfo` backwards-compatibly (defaulted trailing fields so existing positional/keyword callers stay 100% compatible):
  - `version: str`
  - `download_url: str`
  - `filename: str`
  - `sha256_url: str | None = None`
  - `sig_url: str | None = None`
- `fetch_latest_version(url: str, timeout: int = 10, *, platform_name: str | None = None, install_source: str | None = None) -> VersionInfo | None`
- `install_linux_appimage(downloaded_path: str, target_appimage_path: str, sig_data: bytes | str, expected_filename: str, *, public_key_hex: str | None = None) -> bool`
- `install_linux_tarball(downloaded_path: str, install_dir: str, sig_data: bytes | str, expected_filename: str, *, public_key_hex: str | None = None) -> bool`

- [ ] **Step 1: Write failing unit tests in `tests/packaging/test_linux_upgrade_manager.py`**
  - **Coexistence on shared CDN directory:** Given a mocked AList `/api/fs/list` response containing macOS `.dmg` files AND Linux `.AppImage`, `.deb`, `.rpm`, `.tar.gz` files (+ `.sha256` & `.sig` sidecars):
    - `platform_name="darwin"` selects ONLY `.dmg` (never picks Linux artifacts even if Linux has a higher version).
    - `platform_name="linux", install_source="appimage"` selects the highest-version `ATBCmder-<ver>-x86_64.AppImage` along with its `sha256_url` and `sig_url`.
    - `platform_name="linux", install_source="tarball"` selects `ATBCmder-<ver>-linux-x86_64.tar.gz`.
    - `platform_name="linux", install_source="deb"` / `"rpm"` / `"aur"` / `"unknown"` detects the highest available Linux release version for notification.
    - HTML directory listing fallback works identically to AList JSON for all Linux formats.
  - **`detect_linux_install_source`:**
    - Reads sibling `install_source` file (`deb`, `rpm`, `aur`, `tarball`, `appimage`); falls back to `"appimage"` when `$APPIMAGE` is set, else `"unknown"`.
  - **`install_linux_appimage`:**
    - Verifies Ed25519 signature, writes/stages in same directory as `$APPIMAGE`, sets `0o755`, atomically replaces `$APPIMAGE` via `os.replace`.
    - Refuses replacement and deletes `.part` when signature is missing/invalid or `$APPIMAGE` parent directory is read-only.
  - **`install_linux_tarball`:**
    - Verifies Ed25519 signature, rejects tar members with `..`, leading `/`, or symlinks escaping target root (Zip-Slip / Tar-Slip defense!), extracts to sibling staging directory, atomically swaps directory, and cleans up backup.

- [ ] **Step 2: Implement Linux discovery, signature fetch & installers in `src/atbcmder/core/upgrade_manager.py`**
  - Keep all macOS functions (`_DMG_NAME_RE`, `sanitize_dmg_filename`, `verify_app_bundle`, `install_dmg`) untouched.
  - Add Linux artifact regexes matching exact spec names:
    - AppImage: `^ATBCmder-(\d+\.\d+\.\d+)-x86_64\.AppImage$`
    - Tarball: `^ATBCmder-(\d+\.\d+\.\d+)-linux-x86_64\.tar\.gz$`
    - Deb: `^atbcmder_(\d+\.\d+\.\d+)_amd64\.deb$`
    - Rpm: `^atbcmder-(\d+\.\d+\.\d+)-\d+\.x86_64\.rpm$`
  - Add `fetch_signature(sig_url: str, timeout: int = 30) -> bytes` enforcing `_require_https(sig_url)` and `MAX_CHECKSUM_BYTES`.
  - Update `DownloadWorker` (when `sig_url` is set on Linux) and `InstallWorker` (dispatching `install_dmg` on macOS vs `install_linux_appimage` / `install_linux_tarball` on Linux).

- [ ] **Step 3: Verify**
  - Run: `QT_QPA_PLATFORM=offscreen PYTHONPATH=src:. conda run -n ATBCmder python -m pytest tests/packaging/test_linux_upgrade_manager.py tests/packaging/test_upgrade_manager.py tests/packaging/test_upgrade_hardening.py -v`
  - Run: `conda run -n ATBCmder ruff check src/atbcmder/core/upgrade_manager.py && conda run -n ATBCmder python -m scripts.ci.pyright_gate`

---

### Task 14: Linux Upgrade Dialog UX (Notify-Only vs. Self-Update) & Phase 3 i18n Sync

**Files:**
- Modify: `src/atbcmder/ui/upgrade_dialog.py`
- Create: `tests/packaging/test_linux_upgrade_dialog.py`
- Modify: `src/atbcmder/locale/atbcmder.pot` and `src/atbcmder/locale/*/LC_MESSAGES/atbcmder.{po,mo}`

- [ ] **Step 1: Write failing UI tests in `tests/packaging/test_linux_upgrade_dialog.py`**
  - **Notify-only mode (`deb`, `rpm`, `aur`, `unknown`, read-only `tarball`/`appimage`, or missing `.sig`):**
    - `CheckUpdateDialog` shows new version number, hides automatic download-and-install trigger, shows `"Open Download Page"` button that calls `QDesktopServices.openUrl(QUrl(check_url))`, and when `install_source == "aur"` displays the AUR helper hint (`yay` / `paru`).
  - **Self-update mode (`appimage` with writable `$APPIMAGE` dir and `.sig` URL, or writable `tarball` with `.sig` URL):**
    - Shows `"Download & Update"`, runs `DownloadWorker` + signature verification + `InstallWorker`, and on completion prompts the user to restart ATBCmder.
    - If signature verification fails, aborts installation, displays a clear tamper/verification warning, and offers `"Open Download Page"` fallback.

- [ ] **Step 2: Implement Linux mode branching in `src/atbcmder/ui/upgrade_dialog.py` & sync i18n**
  - Branch cleanly on `IS_LINUX` using `can_auto_install_linux(info, install_source)` (requires `install_source in ("appimage", "tarball")`, `bool(info.sig_url)`, and `os.access(target_parent_dir, os.W_OK)`).
  - Keep macOS dialog flow 100% unchanged.
  - Run `PYTHONPATH=src:. conda run -n ATBCmder python -m scripts.sync_catalogs`, add idiomatic translations across all 31 `.po` files, and run `PYTHONPATH=src:. conda run -n ATBCmder python -m scripts.compile_mo`.

- [ ] **Step 3: Verify**
  - Run: `QT_QPA_PLATFORM=offscreen PYTHONPATH=src:. conda run -n ATBCmder python -m pytest tests/packaging/test_linux_upgrade_dialog.py tests/packaging/test_upgrade_dialog.py tests/i18n -v`
  - Run: `conda run -n ATBCmder ruff check src`

---

## Phase 4: Documentation & Final Anti-Goal Verification

### Task 15: Documentation (`BUILD.md`, `README.md`, User Guide) & Full Verification Gate

**Files:**
- Modify: `BUILD.md`
- Modify: `README.md`
- Modify: `docs/guide/en/download.md` (and localized guide counterparts if present)

- [ ] **Step 1: Update developer and user documentation**
  - **`BUILD.md`:** Add a dedicated **Linux Build, Packaging & Signing** section covering:
    - Running from source on Linux (Ubuntu/Debian/Fedora/Arch system dependencies, `QT_QPA_PLATFORM=wayland;xcb`).
    - Building all 5 release artifacts locally via Docker/Podman (`quay.io/pypa/manylinux_2_28_x86_64` + `scripts/linux/*`).
    - Generating the Ed25519 keypair (`python3 scripts/linux/sign_artifacts.py --keygen`), setting `LINUX_UPDATE_SIGNING_KEY` in GitHub Secrets and `LINUX_UPDATE_PUBLIC_KEY_HEX` in `src/atbcmder/core/update_signing.py`.
    - Uploading release files + `.sha256` + `.sig` flat into `https://storage.aitobox.com/@s/atbcenter/ATBCmder`.
    - Known v1 notes: X11 `fcitx5` falls back to XIM (Wayland desktops use native `text-input`; native `fcitx5-qt` plugin planned for a future release); Wayland global hotkeys limitation.
  - **`README.md` & `docs/guide/*/download.md`:** Document Linux downloads (`AppImage`, `.deb`, `.rpm`, `.tar.gz`, AUR `PKGBUILD`) and note that Linux is free while macOS Pro is available on cmder.aitobox.com / Mac App Store.

- [ ] **Step 2: Run the Anti-Goal & Non-Regression Verification Gate**
  - Verify zero untouched macOS CI/build files were modified:
    ```bash
    git diff main -- \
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
    **Expected output:** completely empty (`0` diff lines).
  - Run Go tests + Linux cross-compilation check:
    ```bash
    (cd src/atbsys-bridge && go test ./... && GOOS=linux GOARCH=amd64 CGO_ENABLED=0 go build -o /tmp/atbsys-linux . && rm -f /tmp/atbsys-linux)
    ```
  - Run lint & typecheck gates:
    ```bash
    conda run -n ATBCmder ruff check src
    conda run -n ATBCmder python -m scripts.ci.pyright_gate
    ```
  - Run full pytest suite on macOS:
    ```bash
    QT_QPA_PLATFORM=offscreen PYTHONPATH=src:. conda run -n ATBCmder python -m pytest tests/ -q
    ```
  - Review `packaging/linux/EULA.txt` and `LINUX_UPDATE_PUBLIC_KEY_HEX` with the repository owner before tagging the first Linux release.
