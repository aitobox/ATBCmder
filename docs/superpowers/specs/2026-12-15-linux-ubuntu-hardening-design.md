# ATBCmder Linux Hardening & `atbsys` Verification — Design

Date: 2026-12-15 · Status: approved

## 1. Intent
Harden ATBCmder 3.4.0+'s Linux/macOS cross-platform port based on a live audit and full test pass on Ubuntu 24.04.5 LTS (GNOME Wayland, conda env `ATBCmder`, stock `go1.22.2`). Every fix addresses a real failure, broken Linux runtime path, or macOS-ism verified on this host while keeping macOS behavior, packaging, and CI workflows strictly unchanged.

## 2. Goals / Non-goals / Anti-goals
**Goals**
- `atbsys` builds, tests, and is discovered reliably out of the box on stock Ubuntu 24.04 (`go1.22.2`) without manual `GOTOOLCHAIN` overrides, and reports clean process names in live `status` snapshots.
- Packaged Linux builds (Nuitka standalone: `.deb`, `.rpm`, AppImage, tarball) invoke privilege elevation cleanly via `--atb-elevated-helper`.
- Linux external terminal launching and external app discovery (`xdg-mime`, `$XDG_DATA_DIRS`, Snap/Flatpak `.desktop` files) work reliably across mainstream desktop setups.
- Remaining Linux UI macOS-isms (`ExternalToolGroup` browse path, `SemanticFilterPage` Spotlight timeout label) are cleaned up with full 31-locale i18n coverage.
- All 13 `pytest` domains, Go `atbsys-bridge` tests, `ruff`, `pyright_gate`, and `smoke_test` pass 100% on a real Ubuntu Wayland desktop.

**Non-goals**
- Changing macOS features, macOS build/packaging scripts, or macOS CI workflows (`test.yml`, `testx86.yml`, `release.yml`, `build-dmg-x86.yml`).
- Building or bundling fcitx5 Qt6 plugins (deferred per `2026-12-14-linux-port-design.md`).
- Expanding `[tool.pyright]` platform targets or modifying `pyright-baseline.json`.
- Generating the Ed25519 release signing key (`LINUX_UPDATE_PUBLIC_KEY_HEX` remains an owner release step).

**Anti-goals**
- Any regression in macOS tests, Darwin branches of `scripts/build_atbsys.sh`, or macOS packaging assertions.
- Introducing shell injection in external app or terminal launching.
- Adding untranslated UI strings or stale `.mo` catalogs.

## 3. Baseline Evidence (Ubuntu 24.04.5 LTS)
Verified on `HEAD` `a9320ddf`:
- `python -m atbcmder.smoke_test`: 63/63 PASS.
- `ruff check src`: 0 errors.
- `conda run -n ATBCmder python -m scripts.ci.pyright_gate`: PASS (179 errors vs 184 baseline).
- Go `atbsys-bridge`: fails with stock `go1.22.2` (`go: download go1.25 for linux/amd64: toolchain not available`); passes 100% with `GOTOOLCHAIN=go1.26.10`.
- Live static `atbsys` (`build_atbsys_linux.sh`): `--version`, `status --once`, `status --interval 0.5`, `analyze`, `recent`, and Python `AtbSysBridge` QProcess signals all work on live `/proc` and `/sys`.
- Full 13-domain `pytest`: 6,685 passed, 98 skipped, 2 real failures with `GOTOOLCHAIN=go1.26.10` (35 errors + 4 failures without it):
  1. `tests/platform/test_main_window_tray.py::test_platform_global_hotkeys_darwin_canonical` fails on real Wayland desktops (`WAYLAND_DISPLAY` set + XWayland `DISPLAY=:0`).
  2. `tests/system_tools/test_system_tools_panels.py::test_p1_111_broken_symlinks_allowed_in_disk_analyze_and_recent_changes` fails when `atbsys` is not pre-built.

## 4. Detailed Design

### 4.1 `atbsys` Bridge Build, Discovery & Linux Process Naming
1. **Go module minimum version (`src/atbsys-bridge/go.mod`)**
   - Change `go 1.25` to `go 1.25.0`. Go 1.22's `GOTOOLCHAIN=auto` requires a three-part version (`1.25.0`) to resolve a downloadable toolchain; the existing `1.25` fails with `toolchain not available`.
2. **Linux dev build script (`scripts/build_atbsys.sh`)**
   - Keep the `Darwin` branch untouched.
   - In the non-Darwin branch, set:
     - `export GOTOOLCHAIN="${GOTOOLCHAIN:-go$(tr -d '[:space:]' < "$SRC_DIR/.go-version")}"`
     - `export GOWORK=off`
     - `CGO_ENABLED=0 go build -trimpath -ldflags="-s -w" -o "$STAGE/atbsys" .`
   - Existing atomic staging (`mktemp` + `mv -f`) and failure preservation semantics remain unchanged.
3. **Bridge discovery & fallback builder (`src/atbcmder/core/atbsys/bridge_installer.py`)**
   - Add `repo_root / "build" / "linux" / BINARY_NAME` to `repo_candidates` in `AtbSysInstaller.find_binary()` so binaries built by `scripts/linux/build_atbsys_linux.sh` are found in development checkouts.
   - Extract `_go_build_env(repo_root: Path) -> dict[str, str]` that copies `os.environ`, sets `GOWORK=off`, defaults `GOTOOLCHAIN` from `src/atbsys-bridge/.go-version` if unset, and sets `CGO_ENABLED=0` on Linux. Pass this environment in both synchronous (`subprocess.run`) and asynchronous (`QProcess.setProcessEnvironment`) direct `go build` fallbacks.
   - Delegate `_is_packaged_build` to shared `atbcmder.platform.capabilities.is_packaged_build`.
4. **Linux `top_processes` naming (`src/atbsys-bridge/cmd/status/linux_parsers.go`)**
   - Update `processNameFromCmdline(comm string, cmdline []byte) string`:
     - Preserve existing behavior for truncated 15-byte `comm` (`len(comm) >= 15`: prefer `argv[0]` basename when it starts with `comm`).
     - Additionally, when `comm == "MainThread"` and `cmdline` has a non-empty `argv[0]`, return `filepath.Base(strings.TrimSpace(string(argv0)))` if non-empty and not `"."`/`"/"`. This replaces noisy `MainThread` rows observed in live Ubuntu `atbsys status` snapshots with the actual executable name.

### 4.2 Linux Runtime Hardening
1. **Shared Nuitka-aware packaged build check (`src/atbcmder/platform/capabilities.py`, `src/atbcmder/core/elevation.py`)**
   - Add `is_packaged_build(exe_dir: Path | None = None, *, is_compiled: bool | None = None) -> bool` to `capabilities.py`: returns `True` when `getattr(sys, "frozen", False)`, `is_compiled` (default `"__compiled__" in globals()`), or `(resolved_exe_dir / "install_source").is_file()` holds.
   - Update `ElevatorBase.helper_command()` in `elevation.py` to check `is_packaged_build()` instead of only `getattr(sys, "frozen", False)`. Packaged Nuitka Linux builds will therefore invoke `[sys.executable, elevated_helper.FROZEN_FLAG, op, *args]` under `pkexec`/`sudo -A` instead of failing with `-I .../elevated_helper.py`.
2. **Linux external terminal launcher (`src/atbcmder/platform/terminal.py`)**
   - In `resolve_linux_terminal()`, when `configured` is set, look up `_LINUX_EXEC_ARGS.get(os.path.basename(configured), ("-e",))` instead of special-casing only `("--",)`. Known terminals (`foot`, `kitty`, `wezterm`, `xfce4-terminal`, `tilix`, `mate-terminal`, `gnome-terminal`, `ptyxis`, `kgx`) receive their required exec arguments; unknown custom executables keep `("-e",)`.
   - In `_open_terminal_linux()`, replace hardcoded `exec bash` with `exec "${SHELL:-/bin/bash}"` so interactive sessions honor the user's configured login shell (matching the macOS launcher).
3. **Linux external app finder (`src/atbcmder/core/external_app_finder.py`)**
   - In `_find_app_linux(filepath: str)`:
     - Resolve MIME type with `xdg-mime query filetype <filepath>` (timeout 5 s), falling back to `mimetypes.guess_type(filepath)` when `xdg-mime` is missing, times out, or returns empty.
     - Query `xdg-mime query default <mime_type>` for the `.desktop` ID, then call `_resolve_desktop_entry(desktop_file)` returning `(display_name, argv_prefix)` or `None`.
     - If `_resolve_desktop_entry()` returns `None`, return `None` (never return the raw `.desktop` filename as an executable path).
   - Desktop entry discovery (`_desktop_search_dirs()`):
     - Search `~/.local/share/applications`, each `<dir>/applications` in `$XDG_DATA_DIRS` (default `/usr/local/share:/usr/share`), plus `/var/lib/snapd/desktop/applications`, `/var/lib/flatpak/exports/share/applications`, and `~/.local/share/flatpak/exports/share/applications`, deduplicated in priority order.
   - Desktop entry parsing (`_parse_desktop_entry(path: Path)`):
     - Read only the `[Desktop Entry]` section (stop at `[Desktop Action ...]` or other sections).
     - Extract `Name=` (optional display name) and `Exec=`.
     - Tokenize `Exec=` with `shlex.split()`; strip leading `env` + `KEY=VALUE` assignments; drop freedesktop field-code tokens (`%f`, `%F`, `%u`, `%U`, `%d`, `%D`, `%n`, `%N`, `%i`, `%c`, `%k`, `%v`, `%m`); keep remaining executable + static arguments (e.g. `["/usr/bin/flatpak", "run", "org.gimp.GIMP"]` or `["/usr/bin/code"]`).
     - Keep `_resolve_desktop_exec(desktop_file: str) -> str` returning the executable token (or `""` if unresolved) for backward compatibility.
   - `ExternalAppInfo` gains an optional `args: tuple[str, ...] = ()` field (default empty, preserving all existing positional/keyword constructors).
   - In `launch_external_app(app, filepath)` on Linux:
     - Validate the executable exists (`os.path.exists` if absolute, else `shutil.which` resolves it); return `False` if missing.
     - Launch `[exe, *app.args, filepath]` via `subprocess.Popen(..., stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)` (no shell).

### 4.3 Linux UI Polish & Dev Tooling
1. **External tool browse starting directory (`src/atbcmder/ui/options/external_tool_group.py`)**
   - In `ExternalToolGroup._browse()`, choose the fallback start directory by platform: `"/Applications"` on `darwin`, `os.environ.get("ProgramFiles", "C:\\Program Files")` on `win32`, and `"/usr/bin"` on Linux/other Unix. Only rewrite `.app/` inner executable paths to the `.app` bundle on `darwin`.
2. **Semantic Filter timeout label (`src/atbcmder/ui/options/page_semantic_filter.py`)**
   - `mdfind_timeout_seconds` is still passed as `timeout_seconds` to the Linux filesystem-walk fallback in `semantic_filter.py`, so keep the spinbox active on all platforms.
   - In `retranslate_ui()`, display `tr("Spotlight search (seconds):")` when `feature_available(SPOTLIGHT_SEARCH)` is true (macOS) and `tr("File search (seconds):")` otherwise (Linux).
   - Run `PYTHONPATH=src:. conda run -n ATBCmder python -m scripts.sync_catalogs`, add idiomatic translations for `"File search (seconds):"` across all 31 `.po` catalogs, and recompile `.mo` files via `python -m scripts.compile_mo`.
3. **Optional dependency & Pyright wrapper (`pyproject.toml`, `scripts/ci/pyright_gate.py`)**
   - In `pyproject.toml`, change `epub = ["ebooklib>=0.20", "PySide6-WebEngine"]` to `epub = ["ebooklib>=0.20"]` with a comment noting `PySide6_Addons` (installed by `PySide6>=6.8.0,<6.10.0`) already provides `PySide6.QtWebEngineWidgets`, avoiding the conflicting `PySide6-WebEngine 0.0.1` stub wheel.
   - In `scripts/ci/pyright_gate.py`, pass `["--pythonpath", sys.executable]` in `run_pyright()` so running the gate via any environment's Python executable resolves packages from that environment without requiring `conda activate`.

### 4.4 Real-Desktop Ubuntu Tests
1. **Wayland global hotkey test (`tests/platform/test_main_window_tray.py`)**
   - In `test_platform_global_hotkeys_darwin_canonical`, clear `WAYLAND_DISPLAY` / `XDG_SESSION_TYPE` (and clear `_load_pynput_hotkeys` cache around the test) when an X `DISPLAY` is available, or skip cleanly if `_load_pynput_hotkeys()` still returns `None`.
   - Add a dedicated unit test confirming `_load_pynput_hotkeys()` returns `None` when `WAYLAND_DISPLAY` is set on Linux.
2. **Go toolchain env in `tests/system_tools`**
   - Update `tests/system_tools/conftest.py` (`bridge_binary` fixture) and `tests/system_tools/test_analyze_safety.py` (`go run` calls) to pass `GOTOOLCHAIN="go" + .go-version` and `GOWORK=off` (matching `tests/packaging/test_sandbox_plan_storage.py`).
3. **Hermetic `DiskAnalyzePanel` test (`tests/system_tools/test_system_tools_panels.py`)**
   - In `test_p1_111_broken_symlinks_allowed_in_disk_analyze_and_recent_changes`, patch `dap._bridge.run_analyze` (return `True`) so post-trash rescan does not depend on a pre-built host `atbsys` binary.
4. **New regression tests**
   - Go (`src/atbsys-bridge/cmd/status/linux_parsers_test.go`): verify `processNameFromCmdline("MainThread", ...)` resolves to `argv[0]` basename and preserves normal short `comm` names.
   - Python:
     - `is_packaged_build()` and `ElevatorBase.helper_command()` for source checkout, `sys.frozen`, and Nuitka (`install_source` / `__compiled__`).
     - `AtbSysInstaller.find_binary()` picking up `build/linux/atbsys` and `_go_build_env()` setting `GOTOOLCHAIN` + `CGO_ENABLED=0` on Linux.
     - `resolve_linux_terminal()` for configured `foot`, `kitty`, `wezterm`, `xfce4-terminal`, `gnome-terminal`, and unknown custom terminals; `_open_terminal_linux()` using `${SHELL:-/bin/bash}`.
     - `_find_app_linux()`, `_desktop_search_dirs()`, `_parse_desktop_entry()`, and `launch_external_app()` covering `xdg-mime query filetype`, Snap/Flatpak paths, quoted/env `Exec=` lines, field code stripping, and missing `.desktop` returning `None`.
     - `ExternalToolGroup._browse()` default directory on Linux vs macOS.
     - `SemanticFilterPage` timeout label on Linux (`File search (seconds):`) vs macOS (`Spotlight search (seconds):`).

## 5. Error Handling & Edge Cases
- **Missing `xdg-mime` or unreadable `.desktop` file**: degrade cleanly to `mimetypes.guess_type` or return `None` without raising.
- **Malformed `Exec=` quoting in `.desktop` file**: catch `ValueError` from `shlex.split()` and fall back cleanly / skip broken entry.
- **Missing `.go-version` file**: `_go_build_env()` omits `GOTOOLCHAIN` override instead of crashing.
- **Symlink / non-executable `atbsys` at `build/linux/atbsys`**: `find_binary()` already checks `is_file() and os.access(cand, os.X_OK)`.
- **Unset `$SHELL` on Linux**: `${SHELL:-/bin/bash}` falls back to `/bin/bash`.

## 6. Verification Plan
Run on this Ubuntu 24.04.5 LTS host after implementation:
1. `(cd src/atbsys-bridge && go test ./...)` with default environment (no manual `GOTOOLCHAIN`).
2. `./scripts/build_atbsys.sh` and `./scripts/linux/build_atbsys_linux.sh`, plus live probes (`--version`, `status --once`, `status --interval 0.5`, `analyze`, `recent`) and Python `AtbSysBridge` QProcess integration.
3. `conda run -n ATBCmder ruff check src`
4. `conda run -n ATBCmder python -m scripts.ci.pyright_gate` and `/home/aitobox/miniconda3/envs/ATBCmder/bin/python -m scripts.ci.pyright_gate` (unactivated).
5. `QT_QPA_PLATFORM=offscreen PYTHONPATH=src:. conda run -n ATBCmder python -m atbcmder.smoke_test`
6. Full 13-domain `pytest` suite (including `tests/i18n`, `tests/packaging`, `tests/platform`, `tests/system_tools`) — 100% pass, 0 failures, 0 errors.
7. `git diff` verification confirming zero changes to macOS workflows or macOS packaging scripts.
