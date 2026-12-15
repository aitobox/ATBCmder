# ATBCmder Linux Hardening & `atbsys` Verification Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fix all verified Linux/Ubuntu runtime, `atbsys` bridge build/discovery, UI polish, and real-desktop test failures discovered on Ubuntu 24.04.5 LTS while keeping macOS behavior and workflows untouched.

**Architecture:** Six self-contained tasks split cleanly by responsibility: Go `atbsys` bridge & build script, shared Nuitka detection + bridge installer + privilege elevation, Linux terminal launcher, Linux XDG/Snap/Flatpak external app discovery, Linux UI options + 31-locale i18n, and real-desktop Ubuntu test/tooling fixes followed by full verification.

**Tech Stack:** Python 3.12+, PySide6 6.9, Go 1.25.0+ (toolchain pinned to `1.26.10` in `.go-version`), pytest, ruff, pyright, gettext `.po`/`.mo`.

**Spec:** `docs/superpowers/specs/2026-12-15-linux-ubuntu-hardening-design.md`

## Global Constraints

- macOS code paths, macOS packaging scripts (`scripts/build_app_*.sh`, `scripts/package_*.sh`, `scripts/ci/generate_release_workflow.py`), Darwin branch of `scripts/build_atbsys.sh`, and macOS CI workflows (`test.yml`, `testx86.yml`, `release.yml`, `build-dmg-x86.yml`) must remain untouched.
- Never use shell execution (`shell=True`) when launching external apps or terminals; pass argv lists to `subprocess.Popen`.
- All new UI text must use `tr()`/`safe_tr()`, be synced to `atbcmder.pot` and all 31 `.po` catalogs via `PYTHONPATH=src:. conda run -n ATBCmder python -m scripts.sync_catalogs`, receive idiomatic translations, and be compiled via `python -m scripts.compile_mo`.
- Git commits use the repository identity (`AiToBox <137874861+aitoboxinc@users.noreply.github.com>`) with no AI attribution.
- Run pytest with `QT_QPA_PLATFORM=offscreen PYTHONPATH=src:. conda run -n ATBCmder python -m pytest ...`.

## Review Focus

- `.desktop` files containing `[Desktop Action ...]` sections with extra `Exec=` lines or malformed `Exec=` quoting: parser must read only `[Desktop Entry]` and handle `shlex.split` `ValueError` without crashing (pinned in Task 4).
- `.desktop` `Exec=` lines with leading `env KEY=VAL` wrappers or multi-arg launchers (e.g., `flatpak run org.gimp.GIMP %U`): must strip env wrappers and `%` field codes while preserving static arguments in `ExternalAppInfo.args` (pinned in Task 4).
- `processNameFromCmdline("MainThread", cmdline)` when `cmdline` is empty, whitespace-only, or `"/"`: must keep `"MainThread"` instead of returning `""`, `"."`, or `"/"` (pinned in Task 1).
- `is_packaged_build()` in a normal source/conda checkout vs a Nuitka standalone directory containing `install_source`: must return `False` in source checkouts and `True` when `install_source` exists beside `sys.executable` (pinned in Task 2).
- `test_platform_global_hotkeys_darwin_canonical` on a real GNOME Wayland desktop (`WAYLAND_DISPLAY` + XWayland `DISPLAY`): must clear and restore `_load_pynput_hotkeys` cache cleanly so neither this test nor later Wayland tests leak cached state (pinned in Task 6).

---

### Task 1: Go `atbsys` Toolchain Compatibility, Linux Dev Build Script & `MainThread` Naming

**Files:**
- Modify: `src/atbsys-bridge/go.mod`
- Modify: `scripts/build_atbsys.sh:10-21`
- Modify: `src/atbsys-bridge/cmd/status/linux_parsers.go:142-154`
- Test: `src/atbsys-bridge/cmd/status/linux_parsers_test.go:47-69`

**Interfaces:**
- Produces: `src/atbsys-bridge/go.mod` (`go 1.25.0`), `scripts/build_atbsys.sh` (non-Darwin static build honoring `.go-version`), `processNameFromCmdline(comm string, cmdline []byte) string` resolving `MainThread` to `argv[0]` basename.

- [ ] **Step 1: Add failing Go tests for `MainThread` resolution and degenerate `cmdline` inputs**

In `src/atbsys-bridge/cmd/status/linux_parsers_test.go` inside `TestParseProcPIDStatAndStatm`:
```go
if got := processNameFromCmdline("MainThread", []byte("/usr/bin/python3.12\x00-m\x00atbcmder")); got != "python3.12" {
	t.Fatalf("MainThread comm not resolved from cmdline: %q", got)
}
for _, bad := range [][]byte{nil, []byte("   \x00"), []byte("/\x00")} {
	if got := processNameFromCmdline("MainThread", bad); got != "MainThread" {
		t.Fatalf("degenerate cmdline %q replaced MainThread with %q", bad, got)
	}
}
```

- [ ] **Step 2: Run Go tests with pinned toolchain to confirm the new test fails**

Run: `(cd src/atbsys-bridge && GOTOOLCHAIN=go$(tr -d '[:space:]' < .go-version) go test ./cmd/status -run TestParseProcPIDStatAndStatm -v)`
Expected: FAIL with `MainThread comm not resolved from cmdline: "MainThread"`.

- [ ] **Step 3: Implement `go.mod` `1.25.0`, Linux branch of `scripts/build_atbsys.sh`, and `processNameFromCmdline`**

1. In `src/atbsys-bridge/go.mod`, change `go 1.25` to `go 1.25.0`.
2. In `scripts/build_atbsys.sh` (non-Darwin `else` branch only; leave the `Darwin` branch byte-for-byte identical):
   - Set `export GOTOOLCHAIN="${GOTOOLCHAIN:-go$(tr -d '[:space:]' < "$SRC_DIR/.go-version")}"` and `export GOWORK=off`.
   - Build with `CGO_ENABLED=0 go build -trimpath -ldflags="-s -w" -o "$STAGE/atbsys" .`.
3. In `src/atbsys-bridge/cmd/status/linux_parsers.go`, update `processNameFromCmdline(comm string, cmdline []byte) string`:
   - When `len(cmdline) == 0`, return `comm`.
   - Extract `argv0, _, _ := bytes.Cut(cmdline, []byte{0})` and `raw := strings.TrimSpace(string(argv0))`; if `raw == ""`, return `comm`.
   - Compute `base := filepath.Base(raw)`; if `base == "" || base == "." || base == "/"`, return `comm`.
   - If `comm == "MainThread"`, return `base`.
   - If `len(comm) >= 15 && strings.HasPrefix(base, comm)`, return `base`.
   - Otherwise return `comm`.

- [ ] **Step 4: Run Go tests WITHOUT manual `GOTOOLCHAIN` and verify `build_atbsys.sh` + packaging safety test**

Run:
- `(cd src/atbsys-bridge && go test ./...)` → Expected: ALL PASS on stock Ubuntu `go1.22.2`.
- `QT_QPA_PLATFORM=offscreen PYTHONPATH=src:. conda run -n ATBCmder python -m pytest tests/packaging/test_packaging_safety.py::test_failed_native_build_preserves_last_working_binary -v` → Expected: PASS.
- `./scripts/build_atbsys.sh && file -b src/atbsys-bridge/bin/atbsys && src/atbsys-bridge/bin/atbsys --version` → Expected: statically linked ELF and `{"name":"mole-bridge","version":"1.0.0"}`.

- [ ] **Step 5: Commit**

```bash
git add src/atbsys-bridge/go.mod scripts/build_atbsys.sh src/atbsys-bridge/cmd/status/linux_parsers.go src/atbsys-bridge/cmd/status/linux_parsers_test.go
git -c user.name="AiToBox" -c user.email="137874861+aitoboxinc@users.noreply.github.com" commit -m "fix(atbsys): support stock Ubuntu Go toolchain, static Linux dev build, and MainThread names"
```

---

### Task 2: Shared Nuitka Packaged-Build Check, `AtbSysInstaller` Linux Discovery/Env, and Nuitka Elevation

**Files:**
- Modify: `src/atbcmder/platform/capabilities.py`
- Modify: `src/atbcmder/core/atbsys/bridge_installer.py:25-118,142-245`
- Modify: `src/atbcmder/core/elevation.py:72-85`
- Test: `tests/platform/test_capabilities.py`, `tests/platform/test_elevation.py`, `tests/system_tools/test_atbsys_bridge.py`

**Interfaces:**
- Produces:
  - `atbcmder.platform.capabilities.is_packaged_build(exe_dir: Path | None = None, *, is_compiled: bool | None = None) -> bool`
  - `AtbSysInstaller._go_build_env(repo_root: Path) -> dict[str, str]`
  - `AtbSysInstaller.find_binary()` checking `repo_root / "build" / "linux" / BINARY_NAME`
  - `ElevatorBase.helper_command(op: str, *args: str) -> list[str]` returning `[sys.executable, elevated_helper.FROZEN_FLAG, op, *args]` whenever `is_packaged_build()` is `True`.

- [ ] **Step 1: Write failing tests for `is_packaged_build`, Nuitka `helper_command`, `build/linux/atbsys` discovery, and `_go_build_env`**

Add tests checking:
1. `test_is_packaged_build_detects_nuitka_marker_and_not_source_checkout(tmp_path)`:
   - Empty `tmp_path` with `is_compiled=False` and `sys.frozen` unset → `False`.
   - `(tmp_path / "install_source").write_text("deb\n")` with `is_compiled=False` → `True`.
   - Empty `tmp_path` with `is_compiled=True` → `True`.
2. `test_elevator_helper_command_uses_frozen_flag_for_nuitka_linux_bundle(tmp_path, monkeypatch)`:
   - Fake `sys.executable = str(tmp_path / "ATBCmder")`, create `tmp_path / "install_source"`, ensure `sys.frozen` is unset → `ElevatorBase.helper_command("copy", "/a", "/b") == [str(tmp_path / "ATBCmder"), "--atb-elevated-helper", "copy", "/a", "/b"]`.
3. `test_find_binary_discovers_build_linux_atbsys(tmp_path, monkeypatch)`:
   - Create executable `tmp_path / "build" / "linux" / "atbsys"`, monkeypatch `find_repo_root` → returns `(tmp_path / "build" / "linux" / "atbsys").resolve()`.
4. `test_go_build_env_sets_gotoolchain_and_static_cgo_on_linux(tmp_path, monkeypatch)`:
   - Create `tmp_path / "src" / "atbsys-bridge" / ".go-version"` with `"1.26.10\n"`, clear `GOTOOLCHAIN`, pretend `sys.platform = "linux"` → `env["GOTOOLCHAIN"] == "go1.26.10"`, `env["GOWORK"] == "off"`, `env["CGO_ENABLED"] == "0"`.

- [ ] **Step 2: Run new tests to verify they fail**

Run: `QT_QPA_PLATFORM=offscreen PYTHONPATH=src:. conda run -n ATBCmder python -m pytest tests/platform/test_capabilities.py tests/system_tools/test_atbsys_bridge.py -k "packaged_build or helper_command or build_linux_atbsys or go_build_env" -v`
Expected: FAIL (`ImportError` / `AttributeError` / assertion failures).

- [ ] **Step 3: Implement `is_packaged_build`, `bridge_installer` updates, and `elevation.py` fix**

1. In `src/atbcmder/platform/capabilities.py`, add `is_packaged_build(exe_dir: Path | None = None, *, is_compiled: bool | None = None) -> bool`:
   - Return `True` if `getattr(sys, "frozen", False)`.
   - Compute `compiled = ("__compiled__" in globals()) if is_compiled is None else is_compiled`; return `True` if `compiled`.
   - Resolve `target_dir = Path(sys.executable).resolve().parent if exe_dir is None else exe_dir`; return `(target_dir / "install_source").is_file()`.
2. In `src/atbcmder/core/atbsys/bridge_installer.py`:
   - Delegate `_is_packaged_build(exe_dir: Path) -> bool` to `is_packaged_build(exe_dir, is_compiled="__compiled__" in globals())`.
   - Add `repo_root / "build" / "linux" / BINARY_NAME` to `repo_candidates` in `find_binary()`.
   - Add `@classmethod def _go_build_env(cls, repo_root: Path) -> dict[str, str]`: copies `os.environ`, sets `GOWORK="off"`, reads `src/atbsys-bridge/.go-version` into `GOTOOLCHAIN` via `setdefault`, and on Linux sets `CGO_ENABLED="0"`.
   - Pass `env=cls._go_build_env(repo_root)` to `subprocess.run` in `build_binary()` and apply it via `QProcessEnvironment` in `build_binary_async()` for the direct `go build` fallback.
3. In `src/atbcmder/core/elevation.py`:
   - Replace `if getattr(sys, "frozen", False):` in `ElevatorBase.helper_command()` with `if is_packaged_build():`.

- [ ] **Step 4: Run tests to verify pass**

Run: `QT_QPA_PLATFORM=offscreen PYTHONPATH=src:. conda run -n ATBCmder python -m pytest tests/platform/test_capabilities.py tests/platform/test_elevation.py tests/system_tools/test_atbsys_bridge.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/platform/capabilities.py src/atbcmder/core/atbsys/bridge_installer.py src/atbcmder/core/elevation.py tests/platform/test_capabilities.py tests/platform/test_elevation.py tests/system_tools/test_atbsys_bridge.py
git -c user.name="AiToBox" -c user.email="137874861+aitoboxinc@users.noreply.github.com" commit -m "fix(linux): detect Nuitka bundles in elevation and discover build/linux/atbsys"
```

---

### Task 3: Linux Terminal Launcher Configured Exec Flags & `$SHELL`

**Files:**
- Modify: `src/atbcmder/platform/terminal.py:527-579`
- Test: `tests/platform/test_terminal_launcher.py:656-670`

**Interfaces:**
- Produces: `resolve_linux_terminal(terminal_app: str = "", *, which=None)` returning `_LINUX_EXEC_ARGS.get(os.path.basename(configured), ("-e",))` for configured terminals; `_open_terminal_linux()` ending with `exec "${SHELL:-/bin/bash}"`.

- [ ] **Step 1: Update and add failing tests in `tests/platform/test_terminal_launcher.py`**

Update `test_linux_terminal_configured_app_used_as_is()` and add shell test:
```python
def test_linux_terminal_configured_app_uses_known_exec_args_or_dash_e():
    assert _terminal_mod.resolve_linux_terminal("/opt/foot/bin/foot", which=_only()) == ("/opt/foot/bin/foot", ())
    assert _terminal_mod.resolve_linux_terminal("wezterm", which=_only()) == ("wezterm", ("start", "--"))
    assert _terminal_mod.resolve_linux_terminal("xfce4-terminal", which=_only()) == ("xfce4-terminal", ("-x",))
    assert _terminal_mod.resolve_linux_terminal("gnome-terminal", which=_only()) == ("gnome-terminal", ("--",))
    assert _terminal_mod.resolve_linux_terminal("/opt/custom/bin/my-term", which=_only()) == ("/opt/custom/bin/my-term", ("-e",))

def test_linux_open_terminal_uses_user_shell(monkeypatch):
    monkeypatch.setattr(_terminal_mod.shutil, "which", _only("kitty"))
    with patch("sys.platform", "linux"), patch("subprocess.Popen") as mock_popen:
        assert open_terminal_and_run("ls", "/tmp", "") is True
    argv = mock_popen.call_args.args[0]
    assert argv[:3] == ["kitty", "bash", "-c"]
    assert 'exec "${SHELL:-/bin/bash}"' in argv[3]
```

- [ ] **Step 2: Run tests to verify failure**

Run: `QT_QPA_PLATFORM=offscreen PYTHONPATH=src:. conda run -n ATBCmder python -m pytest tests/platform/test_terminal_launcher.py -k "linux" -v`
Expected: FAIL (`foot` returns `("-e",)` and `argv[3]` has `exec bash`).

- [ ] **Step 3: Implement the two fixes in `src/atbcmder/platform/terminal.py`**

1. In `resolve_linux_terminal()`, replace the `if configured:` return with:
   `return configured, _LINUX_EXEC_ARGS.get(os.path.basename(configured), ("-e",))`
2. In `_open_terminal_linux()`, replace `; exec bash` with `; exec "${SHELL:-/bin/bash}"`.

- [ ] **Step 4: Run tests to verify pass**

Run: `QT_QPA_PLATFORM=offscreen PYTHONPATH=src:. conda run -n ATBCmder python -m pytest tests/platform/test_terminal_launcher.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/platform/terminal.py tests/platform/test_terminal_launcher.py
git -c user.name="AiToBox" -c user.email="137874861+aitoboxinc@users.noreply.github.com" commit -m "fix(linux): honor configured terminal exec flags and user SHELL"
```

---

### Task 4: Linux External App Discovery (`xdg-mime`, `$XDG_DATA_DIRS`, Snap/Flatpak `.desktop` Parsing)

**Files:**
- Modify: `src/atbcmder/core/external_app_finder.py:25-35,78-120,206-259`
- Test: `tests/platform/test_external_app_finder.py`

**Interfaces:**
- Produces:
  - `ExternalAppInfo(name: str, path: str, bundle_id: str = "", args: tuple[str, ...] = ())`
  - `_desktop_search_dirs(env: Mapping[str, str] | None = None) -> list[str]`
  - `_parse_desktop_entry(path: Path) -> tuple[str, str, tuple[str, ...]] | None` (returns `(display_name, executable, extra_args)`)
  - `_resolve_desktop_entry(desktop_file: str, search_dirs: Sequence[str] | None = None) -> tuple[str, str, tuple[str, ...]] | None`
  - `_resolve_desktop_exec(desktop_file: str) -> str` (returns executable or `""`)
  - `_find_app_linux(filepath: str) -> Optional[ExternalAppInfo]`
  - `launch_external_app(app: ExternalAppInfo, filepath: str) -> bool` supporting `app.args` and `shutil.which` validation on Linux.

- [ ] **Step 1: Write failing tests covering XDG/Snap/Flatpak discovery, `[Desktop Action]` isolation, malformed quoting, `env`/field-code stripping, and missing `.desktop` returning `None`**

Add to `tests/platform/test_external_app_finder.py`:
1. `test_parse_desktop_entry_ignores_desktop_action_and_strips_env_and_field_codes(tmp_path)`:
   - `.desktop` with `[Desktop Entry]`, `Name=GIMP`, `Exec=env GDK_BACKEND=x11 /usr/bin/flatpak run org.gimp.GIMP %U`, followed by `[Desktop Action new-window]` with `Exec=/bin/wrong %F` → returns `("GIMP", "/usr/bin/flatpak", ("run", "org.gimp.GIMP"))`.
2. `test_parse_desktop_entry_handles_malformed_quoting(tmp_path)`:
   - `.desktop` with `Exec="/usr/bin/unclosed %f` → returns `None` without raising.
3. `test_desktop_search_dirs_includes_xdg_data_dirs_snap_and_flatpak(monkeypatch)`:
   - `XDG_DATA_DIRS=/custom/share:/usr/share` → contains `~/.local/share/applications`, `/custom/share/applications`, `/usr/share/applications`, `/var/lib/snapd/desktop/applications`, `/var/lib/flatpak/exports/share/applications`.
4. `test_find_app_linux_uses_xdg_mime_filetype_and_returns_none_when_unresolved(tmp_path, monkeypatch)`:
   - Mock `subprocess.run` returning `text/plain` for `xdg-mime query filetype` and `missing.desktop` for `xdg-mime query default`, empty search dirs → `find_external_app("/tmp/extensionless")` returns `None` (never `ExternalAppInfo(..., path="missing.desktop")`).
5. `test_launch_external_app_linux_passes_args_and_validates_which(monkeypatch)`:
   - `ExternalAppInfo(name="GIMP", path="flatpak", args=("run", "org.gimp.GIMP"))` with `shutil.which("flatpak") == "/usr/bin/flatpak"` → `subprocess.Popen` called with `["/usr/bin/flatpak", "run", "org.gimp.GIMP", "/tmp/a.png"]` and `start_new_session=True`; when `shutil.which` returns `None`, returns `False` and does not spawn.

- [ ] **Step 2: Run new tests to verify failure**

Run: `QT_QPA_PLATFORM=offscreen PYTHONPATH=src:. conda run -n ATBCmder python -m pytest tests/platform/test_external_app_finder.py -v`
Expected: FAIL.

- [ ] **Step 3: Implement Linux external app discovery and launch in `src/atbcmder/core/external_app_finder.py`**

1. Add `args: tuple[str, ...] = ()` to `ExternalAppInfo`.
2. Implement `_desktop_search_dirs()`, `_parse_desktop_entry(path: Path)` (reading only `[Desktop Entry]`, parsing `Exec=` with `shlex.split`, stripping leading `env` + `KEY=VAL`, dropping freedesktop `%` field codes, catching `ValueError`), `_resolve_desktop_entry()`, and update `_resolve_desktop_exec()` to delegate to `_resolve_desktop_entry()` and return `""` when unresolved.
3. Update `_find_app_linux(filepath)`: query `xdg-mime query filetype <filepath>` first, falling back to `mimetypes.guess_type(filepath)`; resolve via `_resolve_desktop_entry(desktop_file)` and return `None` when unresolved.
4. Update `launch_external_app(app, filepath)` for Linux: resolve command via `app.path or app.name`; if not absolute, resolve with `shutil.which` (return `False` if missing); launch `[resolved_exe, *app.args, filepath]` with `start_new_session=True`. Keep macOS and Windows branches unchanged.

- [ ] **Step 4: Run tests to verify pass**

Run: `QT_QPA_PLATFORM=offscreen PYTHONPATH=src:. conda run -n ATBCmder python -m pytest tests/platform/test_external_app_finder.py tests/platform/test_association_injection.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/core/external_app_finder.py tests/platform/test_external_app_finder.py
git -c user.name="AiToBox" -c user.email="137874861+aitoboxinc@users.noreply.github.com" commit -m "fix(linux): resolve XDG/Snap/Flatpak desktop entries and xdg-mime filetypes"
```

---

### Task 5: Linux UI Polish (`ExternalToolGroup` & `SemanticFilterPage`) + 31-Locale i18n

**Files:**
- Modify: `src/atbcmder/ui/options/external_tool_group.py:77-84`
- Modify: `src/atbcmder/ui/options/page_semantic_filter.py:236-240`
- Modify: `src/atbcmder/locale/atbcmder.pot` and all 31 `src/atbcmder/locale/*/LC_MESSAGES/atbcmder.{po,mo}`
- Test: `tests/config/test_options_pages.py` and `tests/search/test_semantic_filter.py`

**Interfaces:**
- Consumes: `atbcmder.platform.capabilities.feature_available`, `SPOTLIGHT_SEARCH`.
- Produces: Platform-aware `_browse()` start dir in `ExternalToolGroup`; `tr("File search (seconds):")` on non-macOS vs `tr("Spotlight search (seconds):")` on macOS in `SemanticFilterPage`, translated across all 31 catalogs.

- [ ] **Step 1: Write failing tests for `ExternalToolGroup._browse()` Linux start dir and `SemanticFilterPage` Linux vs Darwin timeout label**

1. In `tests/config/test_options_pages.py`:
   - `test_external_tool_group_browse_uses_usr_bin_on_linux(qapp, monkeypatch)`: patch `sys.platform = "linux"` and `QFileDialog.getOpenFileName` returning `("/usr/bin/vim", "")` → verify `getOpenFileName` received start dir `"/usr/bin"` and `path_edit.text() == "/usr/bin/vim"`.
2. In `tests/search/test_semantic_filter.py`:
   - `test_semantic_filter_page_timeout_label_matches_platform(qapp, monkeypatch)`:
     - On `linux`: `page._mdfind_timeout_label.text() == "File search (seconds):"` and spinbox is enabled/visible.
     - On `darwin` (`pretend_platform("darwin")`): `page._mdfind_timeout_label.text() == "Spotlight search (seconds):"`.

- [ ] **Step 2: Run new tests to verify failure**

Run: `QT_QPA_PLATFORM=offscreen PYTHONPATH=src:. conda run -n ATBCmder python -m pytest tests/config/test_options_pages.py tests/search/test_semantic_filter.py -k "browse_uses_usr_bin or timeout_label_matches_platform" -v`
Expected: FAIL (`/Applications` and `Spotlight search (seconds):` returned on Linux).

- [ ] **Step 3: Implement UI updates and sync/translate all 31 locale catalogs**

1. In `src/atbcmder/ui/options/external_tool_group.py`:
   - Determine fallback `start` directory: `"/Applications"` if `sys.platform == "darwin"`, `os.environ.get("ProgramFiles", "C:\\Program Files")` if `sys.platform == "win32"`, else `"/usr/bin"`.
   - Only collapse `.app/` bundle paths when `sys.platform == "darwin"`.
2. In `src/atbcmder/ui/options/page_semantic_filter.py`:
   - In `retranslate_ui()`, set `self._mdfind_timeout_label.setText(tr("Spotlight search (seconds):") if feature_available(SPOTLIGHT_SEARCH) else tr("File search (seconds):"))`.
3. Run `PYTHONPATH=src:. conda run -n ATBCmder python -m scripts.sync_catalogs`.
4. Add idiomatic translations for `"File search (seconds):"` in all 31 `.po` catalogs (no machine-translated gibberish or untranslated English where localized), then compile with `PYTHONPATH=src:. conda run -n ATBCmder python -m scripts.compile_mo`.

- [ ] **Step 4: Run UI and full `tests/i18n` tests to verify pass**

Run: `QT_QPA_PLATFORM=offscreen PYTHONPATH=src:. conda run -n ATBCmder python -m pytest tests/config/test_options_pages.py tests/search/test_semantic_filter.py tests/i18n -q`
Expected: ALL PASS (0 untranslated/stale catalog failures).

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/ui/options/external_tool_group.py src/atbcmder/ui/options/page_semantic_filter.py src/atbcmder/locale tests/config/test_options_pages.py tests/search/test_semantic_filter.py
git -c user.name="AiToBox" -c user.email="137874861+aitoboxinc@users.noreply.github.com" commit -m "fix(linux): use /usr/bin browse default and non-Spotlight search timeout label"
```

---

### Task 6: Dev Tooling, Real-Desktop Ubuntu Test Fixes & Full Verification

**Files:**
- Modify: `pyproject.toml:47-51`
- Modify: `scripts/ci/pyright_gate.py:57-68`
- Modify: `tests/platform/test_main_window_tray.py:222-243`
- Modify: `tests/system_tools/conftest.py:10-22`
- Modify: `tests/system_tools/test_analyze_safety.py:213-220,270-277`
- Modify: `tests/system_tools/test_system_tools_panels.py:427-451`

**Interfaces:**
- Produces: Clean `pyproject.toml` `epub` extra, environment-independent `pyright_gate.py`, Wayland-safe `test_main_window_tray.py`, Go-toolchain-aware `tests/system_tools`, hermetic `test_p1_111_broken_symlinks_allowed_in_disk_analyze_and_recent_changes`.

- [ ] **Step 1: Confirm existing Ubuntu failures reproduce before edits**

Run:
- `QT_QPA_PLATFORM=offscreen PYTHONPATH=src:. conda run -n ATBCmder python -m pytest tests/platform/test_main_window_tray.py::test_platform_global_hotkeys_darwin_canonical -v` → Expected: FAIL on this Wayland desktop (`NoneType.__new__`).
- `/home/aitobox/miniconda3/envs/ATBCmder/bin/python -m scripts.ci.pyright_gate` (without `conda run`) → Expected: FAIL with missing imports.

- [ ] **Step 2: Apply tooling and test fixes**

1. `pyproject.toml`: update `epub = ["ebooklib>=0.20"]` (comment: `PySide6_Addons` from `PySide6<6.10` already provides `QtWebEngineWidgets`).
2. `scripts/ci/pyright_gate.py`: pass `["--pythonpath", sys.executable]` to `pyright` in `run_pyright()`.
3. `tests/platform/test_main_window_tray.py`:
   - In `test_platform_global_hotkeys_darwin_canonical(monkeypatch)`: temporarily clear `WAYLAND_DISPLAY` and `XDG_SESSION_TYPE` and clear `_load_pynput_hotkeys.cache_clear()` in a `try/finally` block, load `_load_pynput_hotkeys()` (skipping only if still `None`, e.g., headless CI without X display), and test `canonical()`.
   - Add `test_linux_global_hotkeys_disabled_on_wayland(monkeypatch)`: set `WAYLAND_DISPLAY="wayland-0"`, clear cache in `try/finally`, assert `_load_pynput_hotkeys() is None`.
4. `tests/system_tools/conftest.py` & `tests/system_tools/test_analyze_safety.py`: pass `env={**os.environ, "GOTOOLCHAIN": "go" + version, "GOWORK": "off"}` where `version` is read from `src/atbsys-bridge/.go-version`.
5. `tests/system_tools/test_system_tools_panels.py`: in `test_p1_111_broken_symlinks_allowed_in_disk_analyze_and_recent_changes`, patch `dap._bridge.run_analyze` to return `True` so post-trash rescan does not require a pre-built host `atbsys` binary.

- [ ] **Step 3: Run targeted tests and unactivated `pyright_gate` to verify pass**

Run:
- `QT_QPA_PLATFORM=offscreen PYTHONPATH=src:. conda run -n ATBCmder python -m pytest tests/platform/test_main_window_tray.py tests/system_tools/test_system_tools_panels.py::test_p1_111_broken_symlinks_allowed_in_disk_analyze_and_recent_changes tests/system_tools/test_analyze_safety.py -v` → Expected: ALL PASS.
- `/home/aitobox/miniconda3/envs/ATBCmder/bin/python -m scripts.ci.pyright_gate` → Expected: PASS (0 new errors).

- [ ] **Step 4: Commit**

```bash
git add pyproject.toml scripts/ci/pyright_gate.py tests/platform/test_main_window_tray.py tests/system_tools/conftest.py tests/system_tools/test_analyze_safety.py tests/system_tools/test_system_tools_panels.py
git -c user.name="AiToBox" -c user.email="137874861+aitoboxinc@users.noreply.github.com" commit -m "fix(tests,tooling): fix Wayland/hermetic Ubuntu tests, pyright env, and epub extra"
```

- [ ] **Step 5: Run Full Ubuntu Verification Gate (Spec Section 6)**

Run and confirm every gate passes with zero failures/errors:
1. `(cd src/atbsys-bridge && go test ./...)` (default env, no manual `GOTOOLCHAIN`)
2. `./scripts/build_atbsys.sh` and `./scripts/linux/build_atbsys_linux.sh`, plus live `atbsys` CLI probes (`--version`, `status --once`, `analyze`, `recent`) and Python `AtbSysBridge` QProcess test
3. `conda run -n ATBCmder ruff check src`
4. `conda run -n ATBCmder python -m scripts.ci.pyright_gate` and `/home/aitobox/miniconda3/envs/ATBCmder/bin/python -m scripts.ci.pyright_gate`
5. `QT_QPA_PLATFORM=offscreen PYTHONPATH=src:. conda run -n ATBCmder python -m atbcmder.smoke_test`
6. All 13 `pytest` domains (parallel) — 100% pass, 0 failures, 0 errors
7. `git diff a9320ddf..HEAD --stat` confirming zero changes to macOS workflows or macOS packaging scripts.
