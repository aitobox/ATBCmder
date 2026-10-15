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
| Arch | macOS (cross-platform Qt) |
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
# Run all tests:
PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/

# Single file:
PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_xxx.py -v

# All 33 test files pass (1 pre-existing failure: test_tab_panel_focus_navigation)
```

## Project Structure

```
ATBCmder/
├── .doublecmd/          # The code of the replicated project
├── pyproject.toml       # Python packaging configuration
├── docs/wiki/design     # Feature design docs
├── scripts/             # Ad-hoc dev scripts (patch_*, fix_*, build)
├── tests/               # Pytest files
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

**40 functional domains evaluated, in 3 categories:**

### ✅ Fully Ported (27)
File panel, tabs, fs model, file ops (copy/move/delete/rename), directory watcher, config, hotkeys, archive VFS (read), archive pack/unpack, search dialog, sync directories, file split/combine, checksum, multi-rename, file viewer, file editor, properties dialog, logging, drag & drop, clipboard, sorting, filtering, panel/tab/keyboard/sorting/layout/history commands.

### 🔴 High Priority — Not Implemented (4)
| Task | File | Description |
|------|------|-------------|
| 01 | `tasks/01_network_vfs.md` | FTP/SFTP/Samba/WebDAV VFS |
| 02 | `tasks/02_elevation.md` | sudo/pkexec/UAC privileged ops |
| 03 | `tasks/03_file_diff.md` | Built-in side-by-side file diff |
| 04 | `tasks/04_complete_command_system.md` | All ~230 cm_* commands |

### 🟡 Medium Priority — Not Implemented (9)
05-Lua scripting, 06-DSX search plugins, 07-hotkey editor, 08-toolbar editor, 09-i18n, 10-thumbnails, 11-file associations, 12-disk benchmark, 13-compare by content.

### 🟢 Low Priority — Not Implemented (8)
14-terminal emulator, 15-custom columns, 16-tree view, 17-focus history, 18-path autocomplete, 19-embedded command line, 20-help system, 21-CLI arguments.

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
9. **Testing**: pytest, one file per module, use `PYTHONPATH=src` when running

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
5. **i18n is Mandatory**: For all new features, wrap 100% of UI control text (buttons, menus, tooltips, dialogs) in `tr()`/`safe_tr()` and provide vivid, accurate, and idiomatic translations (所有控件文字均须实现形象准确的地道翻译，严禁生硬机翻或中英混杂). Always implement `retranslate_ui`.
6. **Be Comprehensive, Not Lazy**: Anticipate problems before the user finds them. Handle name conflicts, missing permissions, and empty states proactively. Don't wait for explicit instructions to write robust code.
