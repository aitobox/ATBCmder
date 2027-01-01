# ATBCmder Test Suite

Tests are grouped by **functional domain**, not by source package, audit date, or issue
number. Each domain is a package holding the models, workers and dialogs of one feature
area, so a feature's tests sit together.

| Package | Covers |
|---|---|
| `core/` | File model, local IO engine, copy/move/delete/trash, watcher, threads and memory reclaim, scripting, CLI, logging |
| `config/` | Config XML and migrations, hotkeys, Hotlist, toolbar manager, sessions, Options pages |
| `panels/` | `MainWindow` and its mixins, file panel, tabs, navigation, sorting, selection, path bar, tree, thumbnails, command registry |
| `vfs/` | VFS manager, connections, session cache, FTP/SFTP/SMB/WebDAV/Google Drive/Dropbox, OAuth, network transfer |
| `archive/` | Archive VFS and drivers, pack/unpack workers and dialogs, split/combine, checksums |
| `viewer/` | Universal Viewer panels, Quick View, editor, diff, image editor, audio player |
| `ui/` | F4 Office editor window and the bar that points to the full ATBOffice |
| `search/` | Search dialog and backends, quick search, DSX plugins, semantic filter, sync dirs, multi-rename |
| `system_tools/` | AtbSys bridge, clean, disk analyze, uninstall, system status, benchmark (`conftest.py` provides `bridge_binary`) |
| `theme/` | Theme manager and tokens, appearance, typography, icons, tooltips, accessibility |
| `i18n/` | i18n engine, `retranslate_ui`, catalog integrity, `sync_catalogs` / `extract_strings` / `compile_mo` |
| `platform/` | macOS APIs, drag and drop, clipboard, permissions, sandbox, elevation, terminal, tray, file associations, IPC |
| `tutorial/` | Tutorial engine, overlay and steps, demo scripts, Release Notes / What's New |
| `packaging/` | CI workflows and build scripts, Nuitka/DMG/PKG, licensing, version/upgrade, suite hygiene |

The Go bridge tests live next to their code in `src/atbsys-bridge/` and run with `go test ./...`.

## Running

```bash
# Everything (Qt needs the offscreen platform without a display)
QT_QPA_PLATFORM=offscreen PYTHONPATH=src:. conda run -n ATBCmder python -m pytest tests/ -q

# One domain
QT_QPA_PLATFORM=offscreen PYTHONPATH=src:. conda run -n ATBCmder python -m pytest tests/vfs -q

# Fast loop: skip widget tests
QT_QPA_PLATFORM=offscreen PYTHONPATH=src:. conda run -n ATBCmder python -m pytest -m "not ui and not slow" -q

# Coverage
QT_QPA_PLATFORM=offscreen PYTHONPATH=src:. conda run -n ATBCmder python -m pytest tests/ --cov=atbcmder -q

# Go bridge
(cd src/atbsys-bridge && go test ./...)
```

Every test has a 300 s limit (`timeout` in `pyproject.toml`, from `pytest-timeout`). It uses
the thread method, so a test hung inside the Qt event loop dumps every thread's stack and ends
the run instead of using up the 90-minute CI job. CI also prints a coverage summary; it never
fails the job.

### Why the suite does not run in parallel

`pytest-xdist` (`-n auto`) was tried for issue #313 and dropped. On a local Mac it finished the
suite in about 11 minutes, but every one of three runs failed, each time on a
different set of timing-sensitive Qt tests (worker cancellation, media panel, popup placement,
selection restore) that pass serially. Revisit it once those tests wait on signals with
`qtbot.waitUntil` instead of fixed delays.

## Markers

Markers are registered in `pyproject.toml` and enforced with `--strict-markers`.
`conftest.py` applies some of them automatically:

- `ui`: any test that uses the `qtbot` or `qapp` fixture.
- `packaging` / `i18n`: every test in `tests/packaging/` / `tests/i18n/`.

Set `slow`, `integration`, `macos`, `security` and `unit` explicitly with `@pytest.mark.<name>`.
Every `skip`/`skipif`/`xfail` needs a `reason`.

## Writing tests

- Put a new test in the domain of the feature it exercises, named after that feature
  (`test_<feature>.py`). Do not create files named after a batch, issue or review
  (`test_batch*`, `test_issue*`, `test_p0_*`). Record provenance in the docstring instead,
  e.g. `"""Regression for #231: …"""`.
- Property tests use Hypothesis. Strategies shared across domains live in `tests/_strategies.py`
  (e.g. `digitish_text`, which mixes in `²` and `①` that plain `st.text()` almost never draws).
- Use the constants in `tests/_paths.py` (`REPO_ROOT`, `SRC_ROOT`, `LOCALE_DIR`, …) instead of
  `Path(__file__).parents[...]`, so modules can move without breaking.
- Tests of macOS-only behaviour must keep passing on the Linux CI host. Pin gated code to
  macOS with `pretend_platform(monkeypatch, "darwin")` from `tests/_platform.py`, and mark a test
  that needs a real macOS framework, tool or path with `@macos_only("<what it needs>")`.
- Never import another `test_*.py` module. Put shared fakes in a domain `_helpers.py`
  (see `tests/vfs/_helpers.py`).
- Global isolation lives in `tests/conftest.py`: the config directory, keyring, i18n,
  `QMessageBox`, and teardown of Qt objects and threads. Don't re-implement it per file.

`tests/packaging/test_test_suite_hygiene.py` enforces these layout rules.
