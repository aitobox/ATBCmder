# ATBCmder Python Port — Agent Context

## Project Overview

将 [ATBCmder](https://github.com/doublecmd/doublecmd) 从 Pascal (Lazarus) 移植到 **Python 3.12+ / PySide6 (Qt6)**。原始项目 ≈20 万行 Pascal，我们逐步重写所有核心功能。

## Tech Stack

| Layer | Choice |
|-------|--------|
| Language | Python 3.12+ (type hints everywhere) |
| GUI | PySide6 (Qt6 bindings) |
| Testing | pytest |
| Env | conda env `ATBCmder` |
| Arch | macOS only (Windows and Linux are not supported targets) |
| Style | Fusion style, macOS native menu bar |

## How to Run

```bash
# From repo root:
PYTHONPATH=src conda run -n ATBCmder python -m atbcmder.main

# Or via script:
./scripts/ATBCmder_py.sh
```

## How to Test

```bash
# Run all tests (Qt needs the offscreen platform when no display is attached):
QT_QPA_PLATFORM=offscreen PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/ -q

# One domain or one file:
QT_QPA_PLATFORM=offscreen PYTHONPATH=src:. conda run -n ATBCmder python -m pytest tests/vfs -q
QT_QPA_PLATFORM=offscreen PYTHONPATH=src:. conda run -n ATBCmder python -m pytest tests/vfs/test_sftp_vfs.py -v

# Go bridge tests (live next to the code):
(cd src/atbsys-bridge && go test ./...)

# Lint gate used by CI:
conda run -n ATBCmder ruff check src

# Tests are grouped into 13 domain packages (tests/core, tests/vfs, tests/viewer, ...);
# see tests/README.md for the layout, markers and conventions.
```

### Type checking

CI runs pyright (basic mode) on `src/atbcmder/core` and `src/atbcmder/vfs` through a baseline
gate: errors recorded in `pyright-baseline.json` are tolerated, new ones fail the job.

```bash
# Check (fails only on errors not in the baseline):
conda run -n ATBCmder python -m scripts.ci.pyright_gate

# After fixing baseline errors, shrink the baseline:
conda run -n ATBCmder python -m scripts.ci.pyright_gate --update
```

To widen the scope, add one directory to `include` under `[tool.pyright]` in `pyproject.toml`,
run `--update` to record that directory's existing errors, and commit both files together.
Never run `--update` to accept an error you just introduced.

## Project Structure

```
ATBCmder/
├── .doublecmd/          # The code of the replicated project
├── pyproject.toml       # Python packaging configuration
├── docs/wiki/design     # Feature design docs
├── scripts/             # Ad-hoc dev scripts (patch_*, fix_*, build)
├── tests/               # Pytest files in 13 domain packages (see tests/README.md)
└── src/
    └── atbcmder/
        ├── __init__.py      # __version__, __app_name__
        ├── main.py          # Application entry: QApp setup, Config, MainWindow launch
        ├── core/            # Config, file operations, models, command registry
        ├── ui/              # PySide6 windows, dialogs, widgets
        ├── vfs/             # Virtual file system backends (network, archive)
        ├── plugins/         # Plugin interfaces and implementations
        ├── platform/        # macOS/Windows/Linux platform glue
        ├── deep/            # Background workers / deep scan
        ├── utils/           # Utility functions
        ├── resources/       # Icons, themes, etc.
        └── locale/          # Translation files (.po/.mo)
```

## Git Setup

- Branch: `main`
- The code folder of the replicated project: .doublecmd/
- This repository contains only the pure Python/PySide6 implementation (separated from original Pascal code).
- Source code is strictly managed under `src/atbcmder/`.
- Recent commits: Migrated to dedicated `ATBCmder` repo, established standard `src/` layout.

## Port Status (Gap Analysis Summary)

_Last verified against the source tree on 2026-11-24 (Batch 6). The `## Status` lines in
`docs/tasks/*.md` predate most of this work and are not authoritative; check the code first._

### ✅ Ported
- **Core panels**: file panel, tabs, fs model, file ops (copy/move/delete/rename, trash),
  directory watcher, config, sorting, filtering, drag & drop, clipboard, properties, logging.
- **Former task files now implemented**: 01 network VFS (`vfs/`: FTP, SFTP, Samba, WebDAV,
  Google Drive, Dropbox, connection manager), 02 elevation (`core/elevation.py`,
  `core/elevated_helper.py`), 03 file diff (`core/differ.py`, `ui/diff_viewer.py`),
  06 DSX search plugins (`plugins/dsx/`, not yet used by Find Files), 07 hotkey editor (`ui/options/page_hotkeys.py`),
  08 toolbar editor (`ui/options/page_toolbar.py`), 09 i18n (`core/i18n.py`, 31 catalogs in
  `locale/`), 10 thumbnails (`core/thumbnail_manager.py`, `ui/thumbnail_view.py`),
  11 file associations (`core/file_associations.py`), 13 compare by content
  (`cm_CompareContents`), 14 terminal (`ui/terminal_widget.py`), 16 tree view (`ui/tree_view.py`),
  17 directory history (`core/navigation_history.py`), 19 embedded command line (`MainWindow.cmd_edit`),
  20 help (`core/commands/help_commands.py`), 21 CLI arguments (`core/cli.py`).
- **Also ported**: archive VFS and pack/unpack, search, sync dirs, split/combine, checksum,
  multi-rename, viewer/editor. **ATBCmder-only**: image editor, system tools (clean,
  uninstall, disk analyze, status), semantic filter, licensing.

### 🟡 Partial
| Task | Gap |
|------|-----|
| 04 command system | 483 `cm_*` commands registered, all bound to handlers, no stubs left (count with `get_registry()._commands` after building `MainWindow`). Epic #318 and its follow-ups #347–#352 aliased, implemented or dropped every placeholder ID; decisions are in `docs/tasks/31_stub_command_triage.md`. Not done: plugin hosting (#352 decided won't-port, `docs/tasks/06`). |
| 05 Lua scripting | Engine in `scripting/` (sandbox and timeout hardened in 2.8.0, #207); Script Manager dialog and cm_RunScript/cm_EditScript/cm_ExecuteScript shipped in #324. Not done: Scripts context submenu, per-script hotkeys, auto-trigger scripts. |
| 15 custom columns | Column visibility and order shipped in 2.8.0 (epic #214) plus the header menu in 3.0.0 (#269); named presets, WDX columns, the column editor dialog and per-directory auto-switch are still missing. |
| 18 path autocomplete | Command line has semantic completion; the path bar has no path completion yet. |
| 22–30 menu/command groups | Mixed; many listed commands are among the stubs above. Per-command tables are in each task file. |

### 🔴 Not Implemented
- None of the numbered tasks. 12 disk benchmark shipped in #325 without saving or comparing results.

## Task Implementation Pattern

Each task file in `docs/tasks/` follows this structure:

```markdown
# Task: Title
## Overview
## Status   — 优先级和完成状态
## Requirements  — 功能需求表
## Architecture  — 架构设计 (数据模型/模块结构)
## Implementation Plan  — 分阶段实现
## Dependencies
## Files Affected
```

Tasks tagged by priority in the filename (numbered roughly by priority). Start with highest priority that hasn't been started.

## Coding Conventions

1. **Imports**: stdlib → 3rd party → project modules, grouped with blank lines
2. **Types**: All functions annotated (`-> None`, `def foo(x: int) -> str:`)
3. **Docstrings**: Module-level docstring (triple quotes, purpose summary)
4. **Qt Patterns**: Signals defined as class attrs, QThread for background work
5. **FileEntry**: `__slots__` for memory efficiency; `FileEntry.virtual()` for non-fs entries
6. **VFS prefix**: Archive paths use `vfs://{absolute_path}/{child_name}` format
7. **Config**: XML-based, compatible with original PASCAL `atbcmder.xml`
8. **Error & Edge Case Handling**: 
   - Return `FileOpResult(success, message)` from ops; no bare `except:`.
   - **MUST auto-handle or prompt for file collisions** (e.g., overwrite, skip, rename).
   - **MUST gracefully handle OS limitations** (e.g., access denied, path too long).
   - **MUST check for user cancellation** periodically during long-running tasks.
9. **Testing**: pytest, one file per feature in its domain package (`tests/<domain>/test_<feature>.py`), never named after a batch/issue/review; repo paths via `tests/_paths.py`; use `PYTHONPATH=src:.` when running

## Key Architecture Decisions

- **QThread workers** for file operations (not asyncio) — keeps UI responsive
- **QAbstractTableModel** for file listing — lazy-loaded via `canFetchMore`
- **CommandRegistry** pattern — string-based `cm_*` dispatch, not tight UI coupling
- **Config singleton** — global `Config()` accessor throughout codebase
- **VFS via URI prefix** — `vfs://` paths recognized by fs_model, navigate_to, navigate_parent
- **Fusion style** — cross-platform look, macOS native menu bar enabled

## AI Execution Protocol: "Think One Step Ahead"

To ensure enterprise-grade robustness, you must NEVER only implement the "happy path". Before outputting any code for a task, you must follow these steps:

**Step 1: Pre-Implementation Reflection (Edge Case Analysis)**
Before writing code, explicitly list potential edge cases and error states in a brief text response. For example:
- **File Operations**: What happens if the target exists? (Prompt overwrite/skip/auto-rename). What if there's a permission error, disk full, or it's a symlink/hidden file?
- **UI/UX**: Does the UI freeze? (Requires QThread/progress dialog). Can the user cancel mid-operation? 
- **Data Integrity**: What if the network drops during a VFS operation?

**Step 2: Reference Original Robustness**
Search the original Pascal source (`.doublecmd/`) to see how it handled the edge cases you just identified. Your Python port must match or exceed that level of detail.

**Step 3: Draft & Double Check**
Do not output the code immediately. Pause and internally review your logic: "Are there any missing details? Did I fabricate any API methods? Did I include full i18n support as required?" Only generate the code after this self-correction.

## Remember

This is a port, not a redesign. When implementing a Pascal feature:
1. Read the Pascal source in `.doublecmd/` for reference.
2. Match the behavior, not the implementation language.
3. Use idiomatic Python + Qt patterns, not transliterated Pascal.
4. Add tests alongside implementation.
5. **i18n is Mandatory**: For all new features, wrap 100% of UI control text (buttons, menus, tooltips, dialogs) in `tr()`/`safe_tr()` and provide vivid, accurate, and idiomatic translations (所有控件文字均须实现形象准确的地道翻译，严禁生硬机翻或中英混杂). Always implement `retranslate_ui`. After adding strings, run `PYTHONPATH=src:. conda run -n ATBCmder python -m scripts.sync_catalogs` to regenerate `atbcmder.pot` and add the new msgids to every catalog (it never drops existing translations).
6. **Be Comprehensive, Not Lazy**: Anticipate problems before the user finds them. Handle name conflicts, missing permissions, and empty states proactively. Don't wait for explicit instructions to write robust code.
