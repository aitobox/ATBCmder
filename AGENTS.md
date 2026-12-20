# ATBCmder — Agent Context

## Project Overview

**ATBCmder** is a modern, keyboard-native dual-panel file manager built with **Python 3.12+ / PySide6 (Qt 6)**, a companion **Go helper (`atbsys`)** for system tools, and a native **Swift (`ATBLicenseKit`)** module on macOS.

## Tech Stack

| Layer | Choice |
|---|---|
| Language | Python 3.12+ (type hints everywhere) |
| GUI | PySide6 (Qt 6) |
| System Helper | Go (`src/atbsys-bridge/`, compiled to `atbsys`) |
| Native Licensing (macOS) | Swift (`swift/ATBLicenseKit`, StoreKit 2) |
| Testing | `pytest`, `go test`, `swift test` |
| Environment | Conda env `ATBCmder` |
| Platforms | macOS 12.0+ (ARM64 / x86_64), Linux x86_64 (glibc 2.28+, Wayland / X11) |
| Style | Fusion style, macOS native menu bar |

## How to Run

```bash
# Build the Go helper for your host architecture:
./scripts/build_atbsys.sh

# Launch from repo root:
PYTHONPATH=src conda run -n ATBCmder python -m atbcmder.main

# Or via wrapper script:
./scripts/ATBCmder_py.sh
```

See [docs/build.md](docs/build.md) for packaging, notarization, StoreKit builds, CI/CD, and Linux release builds.

## How to Test

```bash
# Run all Python tests (Qt needs offscreen when no display is attached):
QT_QPA_PLATFORM=offscreen PYTHONPATH=src:. conda run -n ATBCmder python -m pytest tests/ -q

# Run one domain or one test file:
QT_QPA_PLATFORM=offscreen PYTHONPATH=src:. conda run -n ATBCmder python -m pytest tests/vfs -q
QT_QPA_PLATFORM=offscreen PYTHONPATH=src:. conda run -n ATBCmder python -m pytest tests/vfs/test_sftp_vfs.py -v

# Go bridge tests:
(cd src/atbsys-bridge && go test ./...)

# Lint gate used by CI:
conda run -n ATBCmder ruff check src
```

Tests are grouped into domain packages under `tests/` (`tests/core`, `tests/vfs`, `tests/viewer`, `tests/packaging`, etc.); see `tests/README.md` for layout, markers, and conventions.

### Type Checking

CI runs Pyright (basic mode) on `src/atbcmder/core` and `src/atbcmder/vfs` through a baseline gate: existing errors in `pyright-baseline.json` are tolerated while new errors fail CI.

```bash
# Check (fails only on errors not in the baseline):
conda run -n ATBCmder python -m scripts.ci.pyright_gate

# Shrink the baseline after fixing baseline errors:
conda run -n ATBCmder python -m scripts.ci.pyright_gate --update
```

To widen scope, add one directory to `include` under `[tool.pyright]` in `pyproject.toml`, run `--update` to record existing errors in that directory, and commit both files together. Never run `--update` to accept an error you just introduced.

### Hard-Coded Colour Gate

Interface colours come from theme tokens (`ThemeManager.instance().tokens()`) so they follow dark mode, Increase Contrast and the accent colour. CI counts hex colours (`#RRGGBB` and friends) in string literals per file under `src/atbcmder` and fails when a file holds more than `color-baseline.json` allows.

```bash
# Check (fails only when a file gains colours):
conda run -n ATBCmder python -m scripts.ci.color_gate

# Shrink the baseline after replacing colours with tokens:
conda run -n ATBCmder python -m scripts.ci.color_gate --update
```

Document content and syntax highlighting colours are not interface colours. To leave such a file out, add it under `excluded` in `color-baseline.json` with the reason, then run `--update`. Never run `--update` to accept a colour you just added.

## Project Structure

```text
ATBCmder/
├── LICENSE                      # GNU AGPLv3 license
├── README.md                    # Project overview and dual-licensing summary
├── pyproject.toml               # Python packaging, dependencies, pytest/ruff/pyright config
├── docs/
│   ├── build.md                 # Unified macOS & Linux build, signing, and CI/CD guide
│   ├── CONTRIBUTING.md          # Contribution guide & CLA
│   ├── LICENSE-COMMERCIAL.md    # Commercial licensing terms and third-party boundaries
│   ├── guide/en/                # User documentation portal
│   └── landing/                 # Multi-language product landing pages
├── packaging/                   # Linux packaging recipes (.desktop, AppRun, nfpm, AUR)
├── scripts/                     # Build, packaging, CI, and i18n automation scripts
├── swift/                       # Native macOS StoreKit 2 module (ATBLicenseKit)
├── tests/                       # Pytest suite organized by domain
└── src/
    ├── atbsys-bridge/           # Go system helper (atbsys)
    └── atbcmder/
        ├── __init__.py          # __version__, __app_name__
        ├── main.py              # Application entry: QApplication setup, Config, MainWindow
        ├── core/                # Config, file ops, models, command registry, VFS/atbsys bridges
        ├── ui/                  # PySide6 windows, dialogs, widgets
        ├── vfs/                 # Virtual file system backends (network, cloud, archive)
        ├── plugins/             # Built-in search/content plugin interfaces
        ├── platform/            # Platform integration glue
        ├── deep/                # Background workers / deep scan
        ├── scripting/           # Sandboxed Lua scripting engine
        ├── utils/               # Utility functions
        ├── resources/           # Icons, themes, release notes, config templates
        └── locale/              # Translation catalogs (.po/.mo)
```

## Coding Conventions

1. **Imports**: stdlib -> third-party -> project modules, grouped with blank lines.
2. **Types**: Annotate all functions (`-> None`, `def foo(x: int) -> str:`).
3. **Docstrings**: Module-level docstring summarizing purpose.
4. **Qt Patterns**: Signals defined as class attributes; `QThread` for background work.
5. **FileEntry**: `__slots__` for memory efficiency; `FileEntry.virtual()` for non-filesystem entries.
6. **VFS Prefix**: Archive and virtual paths use `vfs://{absolute_path}/{child_name}` format.
7. **Config**: XML-based configuration stored under user config (`atbcmder.xml`).
8. **Error & Edge Case Handling**:
   - Return `FileOpResult(success, message)` from file operations; never use bare `except:`.
   - Always handle or prompt for file collisions (overwrite, skip, auto-rename).
   - Gracefully handle OS limitations (access denied, path length, symlinks, hidden files).
   - Check for user cancellation periodically during long-running tasks.
9. **Testing**: `pytest`, one file per feature in its domain package (`tests/<domain>/test_<feature>.py`); resolve repository paths via `tests/_paths.py`; run with `PYTHONPATH=src:.`.

## Key Architecture Decisions

- **QThread workers** for file operations (not `asyncio`) — keeps the Qt UI responsive.
- **QAbstractTableModel** for file listing — lazy-loaded via `canFetchMore`.
- **CommandRegistry** pattern — string-based `cm_*` dispatch instead of tight UI coupling.
- **Config singleton** — shared `Config()` accessor across the application.
- **VFS via URI prefix** — `vfs://` paths handled consistently in `fs_model`, `navigate_to`, and `navigate_parent`.
- **Fusion style** — consistent cross-platform look with macOS native menu bar enabled.

## Mandatory i18n & Quality Guidelines

- **Pre-implementation edge-case check**: Always consider target collisions, permission errors, symlinks/hidden files, UI responsiveness (`QThread` + cancellation), and VFS disconnect resilience rather than implementing only the happy path.
- **i18n is mandatory**: Wrap 100% of user-facing UI text (buttons, menus, tooltips, dialogs) in `tr()` / `safe_tr()` with natural, idiomatic translations, and implement `retranslate_ui()`. After adding new strings, run:
  ```bash
  PYTHONPATH=src:. conda run -n ATBCmder python -m scripts.sync_catalogs
  ```
  to regenerate `atbcmder.pot` and add new msgids to every catalog without dropping existing translations.
- **Documentation & Brand Integrity**: Keep public documentation in English and avoid referencing third-party clones or legacy porting notes; ATBCmder is an independent product under Dual-License (`AGPL-3.0-only OR LicenseRef-ATBCmder-Commercial`).
