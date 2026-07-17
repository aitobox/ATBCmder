<!-- Source: docs/superpowers/plans/2026-07-06-doublecmd-phase2-plan.md -->

# ATBCmder Refactor Phase 2 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Complete the remaining functional gaps identified in the design spec: File Panel filtering (QuickSearch/QuickFilter), Drive/Volume bar, File Attributes Editor, and Enhanced Viewer/Editor dialogs.

**Architecture:** Build upon the existing PySide6 MVC framework. Enhance `FileSystemModel` with filtering capabilities, add UI components for the volume bar and quick search/filter inputs to `FilePanel`, wire up the `PropertiesDialog`, and flesh out the `ViewerDialog` and `EditorDialog` with multi-mode viewing and editing features.

**Tech Stack:** Python 3, PySide6, pytest, pytest-qt.

## Global Constraints

- Target macOS native patterns, using PySide6's automatically mapped Command key modifier for control sequences where appropriate.
- Save configuration compatibility in XML format at `~/Library/Application Support/atbcmder/atbcmder.xml`.
- DRY, YAGNI, TDD, frequent commits.

---

### Task 1: File Panel QuickSearch & QuickFilter

**Files:**
- Modify: `src/atbcmder/core/fs_model.py`
- Modify: `src/atbcmder/ui/file_panel.py`
- Modify: `src/atbcmder/ui/main_window.py`
- Test: `tests/test_file_panel_filtering.py`

**Interfaces:**
- Consumes: None
- Produces: 
  - `FileSystemModel.set_filter(query: str)` method for substring/regex filtering of the entries list.
  - `FilePanel` UI elements: A hidden-by-default `QLineEdit` at the bottom for quick search/filter input.
  - `cmd_QuickSearch` and `cmd_QuickFilter` handlers in `MainWindow` that focus the input.

- [ ] **Step 1: Write model filtering tests**
  Create `tests/test_file_panel_filtering.py`:
  ```python
  from atbcmder.core.fs_model import FileSystemModel, FileEntry
  from PySide6.QtCore import Qt

  def test_fs_model_filtering(tmp_path):
      d = tmp_path / "testdir"
      d.mkdir()
      (d / "apple.txt").write_text("")
      (d / "banana.txt").write_text("")
      (d / "cherry.jpg").write_text("")
      
      model = FileSystemModel()
      model.navigate_to(str(d))
      # Wait for load... (in a real test, mock or wait for signal)
      # Assuming loader finishes synchronously for this simple test mock
      model._loader.run() # Force sync load for testing
      model._entries = model._loader.entries # Direct inject for testing
      
      model.set_filter("txt")
      entries = model.entries()
      names = [e.name for e in entries]
      assert "apple.txt" in names
      assert "banana.txt" in names
      assert "cherry.jpg" not in names
  ```

- [ ] **Step 2: Run tests to verify failure**
  Run: `pytest tests/test_file_panel_filtering.py`
  Expected: FAIL (`FileSystemModel` has no attribute `set_filter`).

- [ ] **Step 3: Implement QuickSearch/QuickFilter in model and UI**
  Add `set_filter(self, filter_text: str)` to `FileSystemModel`. When set, it should filter `_entries` based on name substring.
  In `FilePanel`, add a `QLineEdit` (hidden by default) and a method to show/focus it. When its text changes, call `model.set_filter()`.
  In `MainWindow`, implement `cmd_QuickSearch` and `cmd_QuickFilter` to trigger the search box on the active panel.

- [ ] **Step 4: Run tests to verify passage**
  Run: `pytest tests/test_file_panel_filtering.py`
  Expected: PASS.

- [ ] **Step 5: Commit changes**
  Run: `git add src/atbcmder/core/fs_model.py src/atbcmder/ui/file_panel.py src/atbcmder/ui/main_window.py tests/test_file_panel_filtering.py && git commit -m "feat: implement QuickSearch and QuickFilter for file panels"`

---

### Task 2: Drive/Volume Bar Implementation

**Files:**
- Modify: `src/atbcmder/ui/file_panel.py`
- Modify: `src/atbcmder/ui/main_window.py`

**Interfaces:**
- Consumes: `os.statvfs` or `psutil` (if available, else fallback) to get disk space.
- Produces:
  - `DriveBar` widget within `FilePanel` displaying volume buttons/dropdown.

- [ ] **Step 1: Implement Drive Bar UI**
  In `src/atbcmder/ui/file_panel.py`, add a `QHBoxLayout` above the tab widget. Populate it with standard Unix mount points (e.g., `/`, `/System/Volumes/Data`, `/Volumes/*` on macOS).
  Add a label to show free/total space for the currently active drive. Update this label when navigating to a new path.

- [ ] **Step 2: Connect Drive Bar to navigation**
  When a volume button/dropdown is selected, navigate the `FilePanel`'s model to that root path.

- [ ] **Step 3: Commit changes**
  Run: `git add src/atbcmder/ui/file_panel.py && git commit -m "feat: add Drive/Volume bar to file panels"`

---

### Task 3: Attributes Editor Completion

**Files:**
- Modify: `src/atbcmder/ui/properties_dlg.py`
- Modify: `src/atbcmder/ui/main_window.py`
- Test: `tests/test_properties.py`

**Interfaces:**
- Consumes: `os.chmod`, `os.chown`
- Produces:
  - Functional `PropertiesDialog` that saves changes to the file system.

- [ ] **Step 1: Write attributes editor test**
  Create `tests/test_properties.py`:
  ```python
  import os
  import stat
  from atbcmder.ui.properties_dlg import PropertiesDialog
  from PySide6.QtWidgets import QApplication

  def test_properties_chmod(tmp_path):
      app = QApplication.instance() or QApplication([])
      f = tmp_path / "test_perm.txt"
      f.write_text("")
      os.chmod(f, 0o644)
      
      dlg = PropertiesDialog(str(f))
      # Simulate checking the execute bit for owner
      dlg.chk_owner_exec.setChecked(True)
      dlg.accept() # Or however saving is triggered
      
      mode = os.stat(f).st_mode
      assert bool(mode & stat.S_IXUSR) is True
  ```

- [ ] **Step 2: Run tests to verify failure**
  Run: `pytest tests/test_properties.py`
  Expected: FAIL.

- [ ] **Step 3: Implement Properties saving logic**
  In `src/atbcmder/ui/properties_dlg.py`, add logic to the OK button to read checkbox states and apply `os.chmod`. Ensure `MainWindow` correctly triggers this dialog via `cmd_SetFileProperties` and `cmd_Properties`.

- [ ] **Step 4: Run tests to verify passage**
  Run: `pytest tests/test_properties.py`
  Expected: PASS.

- [ ] **Step 5: Commit changes**
  Run: `git add src/atbcmder/ui/properties_dlg.py src/atbcmder/ui/main_window.py tests/test_properties.py && git commit -m "feat: complete file attributes and permissions editor"`

---

### Task 4: Viewer (F3) & Editor (F4) Enhancements

**Files:**
- Modify: `src/atbcmder/ui/viewer.py`
- Modify: `src/atbcmder/ui/editor.py`

**Interfaces:**
- Consumes: None
- Produces:
  - `ViewerDialog` with Hex view toggle.
  - `EditorDialog` with basic line numbers and robust save handling.

- [ ] **Step 1: Enhance ViewerDialog**
  Modify `src/atbcmder/ui/viewer.py` to add a button/toggle for "Hex View". When enabled, read the file in binary and format output as hex dump.

- [ ] **Step 2: Enhance EditorDialog**
  Modify `src/atbcmder/ui/editor.py` to ensure file saving handles permissions errors gracefully (show `QMessageBox.critical`). Add a dirty flag to warn on close if unsaved changes exist.

- [ ] **Step 3: Commit changes**
  Run: `git add src/atbcmder/ui/viewer.py src/atbcmder/ui/editor.py && git commit -m "feat: enhance Viewer with Hex mode and Editor with save protections"`


---

<!-- Source: docs/superpowers/plans/2026-07-06-doublecmd-refactor-plan.md -->

# ATBCmder macOS Refactor Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Refactor the ATBCmder Python/PySide6 implementation on macOS to replicate the Pascal version's original features (XML configuration compatibility, context-aware hotkeys, robust file actions, and native macOS integrations).

**Architecture:** A decoupled Command Registry distributes commands (`cm_*`) to context-aware listeners; a native XML engine replaces the current simple JSON config; background workers are augmented with macOS-native utilities (send2trash, qlmanage, mdfind).

**Tech Stack:** Python 3, PySide6, xml.etree.ElementTree, pytest, pytest-qt, send2trash.

## Global Constraints
- Target macOS native patterns, using PySide6's automatically mapped Command key modifier for control sequences where appropriate.
- Save configuration compatibility in XML format at `~/Library/Application Support/atbcmder/atbcmder.xml`.
- DRY, YAGNI, TDD, frequent commits.

---

### Task 1: XML Config Integration & Commands Registry

**Files:**
- Create: `src/atbcmder/core/commands.py`
- Modify: `src/atbcmder/core/config.py`
- Test: `tests/test_config.py`, `tests/test_commands.py`

**Interfaces:**
- Consumes: None
- Produces: 
  - `Config` class methods: `get(*keys, default=None)`, `set(*keys, value)`, `save()`, `load()`
  - `CommandRegistry` class methods: `register(name, callback)`, `execute(name, *args, **kwargs)`

- [ ] **Step 1: Write config and command tests**
  Create `tests/test_config.py`:
  ```python
  import os
  from atbcmder.core.config import Config
  def test_xml_config_get_set(tmp_path):
      cfg_file = tmp_path / "atbcmder.xml"
      # Mock the configuration path
      import atbcmder.core.config as config_mod
      config_mod._CONFIG_FILE = cfg_file
      config_mod._CONFIG_DIR = tmp_path
      cfg = Config()
      cfg._data = {}
      cfg.set("MainWindow", "Width", 1000)
      assert cfg.get("MainWindow", "Width") == 1000
      cfg.save()
      assert os.path.exists(cfg_file)
  ```
  Create `tests/test_commands.py`:
  ```python
  from atbcmder.core.commands import CommandRegistry
  def test_command_registry():
      reg = CommandRegistry()
      called = []
      reg.register("cm_Test", lambda x: called.append(x))
      reg.execute("cm_Test", "hello")
      assert called == ["hello"]
  ```

- [ ] **Step 2: Run tests to verify failure**
  Run: `pytest tests/test_config.py tests/test_commands.py`
  Expected: Failure due to missing files/modules.

- [ ] **Step 3: Implement XML config file and commands**
  Modify `src/atbcmder/core/config.py` to replace JSON serialization with standard `xml.etree.ElementTree` parsing and serialization. Implement `src/atbcmder/core/commands.py` with `CommandRegistry`.

- [ ] **Step 4: Run tests to verify passage**
  Run: `pytest tests/test_config.py tests/test_commands.py`
  Expected: PASS.

- [ ] **Step 5: Commit changes**
  Run: `git add src/atbcmder/core/config.py src/atbcmder/core/commands.py tests/test_config.py tests/test_commands.py && git commit -m "feat: implement XML config engine and CommandRegistry"`

---

### Task 2: Context-Aware Hotkeys System

**Files:**
- Modify: `src/atbcmder/core/hotkeys.py`, `src/atbcmder/ui/main_window.py`
- Test: `tests/test_hotkeys.py`

**Interfaces:**
- Consumes: `Config`, `CommandRegistry`
- Produces:
  - `HotkeyManager` methods: `bind(context, key_seq, command)`, `resolve_key(context, event) -> str | None`

- [ ] **Step 1: Write context-aware hotkeys test**
  Create `tests/test_hotkeys.py`:
  ```python
  from PySide6.QtGui import QKeyEvent
  from PySide6.QtCore import Qt
  from atbcmder.core.hotkeys import HotkeyManager
  def test_hotkeys_resolution():
      mgr = HotkeyManager()
      mgr.bind("Main", "F3", "cm_View")
      mgr.bind("FilePanel", "Space", "cm_SelectOrDeselectFile")
      # Resolution test logic
      assert mgr.resolve_key("Main", "F3") == "cm_View"
      assert mgr.resolve_key("FilePanel", "Space") == "cm_SelectOrDeselectFile"
  ```

- [ ] **Step 2: Run tests to verify failure**
  Run: `pytest tests/test_hotkeys.py`
  Expected: FAIL.

- [ ] **Step 3: Implement context resolution in HotkeyManager**
  Modify `src/atbcmder/core/hotkeys.py` to support dictionary mapping grouped by context. Update `MainWindow` and `FilePanel` keyPressEvent handlers to forward checks to the `HotkeyManager`.

- [ ] **Step 4: Run tests to verify passage**
  Run: `pytest tests/test_hotkeys.py`
  Expected: PASS.

- [ ] **Step 5: Commit changes**
  Run: `git add src/atbcmder/core/hotkeys.py src/atbcmder/ui/main_window.py tests/test_hotkeys.py && git commit -m "feat: implement context-aware hotkeys system"`

---

### Task 3: File Operations & Dialogs Completion

**Files:**
- Modify: `src/atbcmder/core/file_ops.py`, `src/atbcmder/ui/main_window.py`, `src/atbcmder/ui/file_panel.py`
- Create: `src/atbcmder/ui/options/` options pages (options_dialog.py, page_general.py, page_hotkeys.py)
- Test: `tests/test_file_ops_completion.py`

**Interfaces:**
- Consumes: `CommandRegistry`, `Config`
- Produces:
  - Robust Copy/Move/Delete operations showing dynamic speeds, ETA, and proper macOS Trash support.
  - Multi-pass File Wiping algorithm.
  - Dynamic directory size calculations (`cm_CalculateSpace`).

- [ ] **Step 1: Write wipe and space calculation tests**
  Create `tests/test_file_ops_completion.py`:
  ```python
  import os
  from atbcmder.core.file_ops import calc_dir_size
  def test_calc_dir_size(tmp_path):
      d = tmp_path / "subdir"
      d.mkdir()
      f = d / "file.txt"
      f.write_text("12345")
      assert calc_dir_size(str(d)) == 5
  ```

- [ ] **Step 2: Run tests to verify failure**
  Run: `pytest tests/test_file_ops_completion.py`
  Expected: Failure or stub behavior.

- [ ] **Step 3: Implement file operations, preferences dialogues, wipe, and calculation**
  Update `file_ops.py` with multi-pass wipe and recursive dir size calculator. Fill out the `cmd_Wipe` and `cmd_CalculateSpace` methods in `MainWindow`. Create preference pages under `src/atbcmder/ui/options/`.

- [ ] **Step 4: Run tests to verify passage**
  Run: `pytest tests/test_file_ops_completion.py`
  Expected: PASS.

- [ ] **Step 5: Commit changes**
  Run: `git add src/atbcmder/core/file_ops.py src/atbcmder/ui/main_window.py src/atbcmder/ui/file_panel.py src/atbcmder/ui/options/ tests/test_file_ops_completion.py && git commit -m "feat: complete file operations, wipe, bookmarks, and space calculations"`

---

### Task 4: macOS Integrations

**Files:**
- Create: `src/atbcmder/platform/macos.py`
- Modify: `src/atbcmder/main.py`, `src/atbcmder/ui/main_window.py`
- Test: `tests/test_macos.py`

**Interfaces:**
- Consumes: None
- Produces:
  - `macos.py` helper functions: `show_quicklook(filepath)`, `spotlight_search(query)`, `send_to_trash(filepath)`

- [ ] **Step 1: Write macOS integration tests**
  Create `tests/test_macos.py`:
  ```python
  from atbcmder.platform.macos import send_to_trash
  def test_send_to_trash(tmp_path):
      f = tmp_path / "test_trash.txt"
      f.write_text("garbage")
      assert f.exists()
      send_to_trash(str(f))
      assert not f.exists()
  ```

- [ ] **Step 2: Run tests to verify failure**
  Run: `pytest tests/test_macos.py`
  Expected: FAIL (missing `platform/macos.py` module).

- [ ] **Step 3: Implement macOS native bindings**
  Create `src/atbcmder/platform/macos.py` using `send2trash` or subprocess command mappings. Modify `main.py` to target macOS native menu configurations. Wire `qlmanage -p` inside `MainWindow` for QuickLook triggers.

- [ ] **Step 4: Run tests to verify passage**
  Run: `pytest tests/test_macos.py`
  Expected: PASS.

- [ ] **Step 5: Commit changes**
  Run: `git add src/atbcmder/platform/macos.py src/atbcmder/main.py src/atbcmder/ui/main_window.py tests/test_macos.py && git commit -m "feat: add native macOS QuickLook, Spotlight, Trash, and menu integrations"`


---

<!-- Source: docs/superpowers/specs/2026-07-06-doublecmd-refactor-design.md -->

# Design Spec: Python + PySide6 ATBCmder macOS Refactor

## 1. Project Overview & Scope
We are refactoring a dual-panel file manager written in Pascal, adapting it for macOS using Python and PySide6. The project consists of porting and aligning the functionality while keeping the existing UI structure, ensuring native macOS compatibility, high-fidelity shortcuts, and configuration persistence.

The source files of the Pascal version are in `src/` and the new Python codebase resides in `src/atbcmder/`.

### Architecture Directory Structure
```
src/atbcmder/
├── main.py                    # App entrypoint (macOS NSApplication configuration)
├── core/
│   ├── config.py              # XML configuration manager compatible with atbcmder.xml
│   ├── hotkeys.py             # Context-aware hotkey management system
│   ├── commands.py            # Global command registry for cm_* actions
│   ├── file_ops.py            # Complete file operations (Copy, Move, Delete, Wipe, Link, Permissions)
│   └── fs_model.py            # Data model supporting flat view, sorting, and filtering
├── ui/
│   ├── main_window.py         # Main container, coordinates command execution and panel layout
│   ├── file_panel.py          # Panel controller with drive bar, tabs, QuickSearch, QuickFilter
│   ├── viewer.py              # Integrated multi-mode file viewer (Text, Hex, Image)
│   ├── editor.py              # Integrated text editor
│   ├── options/               # Preferences pages (General, Colors, Fonts, Hotkeys, etc.)
│   │   ├── options_dialog.py
│   │   ├── page_general.py
│   │   └── page_hotkeys.py
│   └── dialogs.py             # Common action progress and prompt dialogs
└── platform/
    └── macos.py               # macOS specific system API helper methods
```

---

## 2. XML Configuration System
The Python application will read and write a `atbcmder.xml` configuration file compatible with the Pascal version.
- **Location:** `~/Library/Application Support/atbcmder/atbcmder.xml` (macOS default path)
- **Engine:** Python's standard `xml.etree.ElementTree`.
- **Properties Mapping:**
  - `<MainWindow>`: Geometry, maximize state, splitter position.
  - `<LeftPanel>` / `<RightPanel>`: Path history, column structures, sorting status, open tabs.
  - `<Colors>`: UI colors mapping.
  - `<Fonts>`: Typography settings for main view, editor, viewer, logs, and console.
  - `<Operations>`: Boolean flags for confirmation dialogs.
  - `<HotKeys>`: Saved custom keybindings grouped by contexts.
  - `<Tools>`: Executable paths for external helper applications.

---

## 3. Context-Aware Hotkeys & Commands
A flexible shortcuts framework is needed to route user interactions depending on active focus.

### Command Registry
All actions will be encapsulated in commands starting with `cm_` (e.g., `cm_Copy`, `cm_Delete`, `cm_Open`).
```python
class CommandRegistry:
    def register(self, name: str, handler: Callable[..., None]):
        ...
    def execute(self, name: str, *args, **kwargs):
        ...
```

### Context Isolation
Hotkeys are resolved per UI context to ensure focus-dependent behaviors:
- **`Main`**: Applies globally when main window is active (e.g., `F3` for view, `Cmd+,` for options).
- **`FilePanel`**: Evaluated when file lists are focused (e.g., `Space` to select, `Enter` to navigate).
- **`Viewer`/`Editor`**: Specific text navigation and editing shortcut layouts.

---

## 4. File Panel & File Operations Completion
We will fully implement the following core features:
- **QuickSearch:** Direct typing in the file view focuses/highlights matches dynamically.
- **QuickFilter:** Triggered by `/`, matches are dynamically filtered from the model.
- **Wipe (Secure Delete):** Multi-pass random data rewrite before deletion.
- **Drive/Volume Bar:** Volume selection dropdowns showing mount names and remaining space.
- **Space Calculation (`cm_CalculateSpace`):** Background recursive calculation with a cancellation model.
- **Attributes Editor (`cm_SetFileProperties`):** UI dialog updating timestamp, permissions (chmod/chown).

---

## 5. macOS Deep Integration
To make the application feel premium and native on macOS:
- **Top Menu Bar Integration:** Bind standard settings and about screens to the OS status bar menu.
- **QuickLook (`Space`):** Call `qlmanage -p` asynchronously.
- **Spotlight Search:** Interface within the Search Dialog using `mdfind`.
- **Trash Integration:** Move files to trash via `send2trash` package or `osascript`.
- **Key Mappings:** Standardize Command (`Cmd`) key mappings for standard shortcuts (`Cmd+C` / `Cmd+V` etc).

---

## 6. Implementation Stages
We will implement this refactoring sequentially across the following phases:
1. **Phase 1: XML Config Integration & Commands Registry.** Migrate configuration backend to XML format and build command dispatcher.
2. **Phase 2: Context Hotkeys System.** Implement key event dispatcher and tie commands to actions.
3. **Phase 3: File Ops Completion & Dialog UI.** Complete wipe, links, search, filtering, and calculate-space.
4. **Phase 4: macOS Integrations & Final Polish.** Integrate Apple QuickLook, Spotlight, Dock, Trash, and top menu configurations.


---

<!-- Source: docs/superpowers/plans/2026-07-12-repository-reorganization.md -->

# Repository Reorganization Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Move the ATBCmder Python port codebase to the ATBCmder repository using a standard `src/` layout.

**Architecture:** Use `src/atbcmder` as the root package, separating `tests`, `docs`, and `scripts` at the top level.

**Tech Stack:** Python 3.12+, PySide6, pytest

## Global Constraints

- Use `cp -a` or `rsync` to preserve file attributes when copying.
- Do not modify logic; only paths and imports if necessary.

---

### Task 1: Scaffolding and Top-Level Files

**Files:**
- Create: `pyproject.toml`
- Create: `src/atbcmder/__init__.py`

- [ ] **Step 1: Create directory structure**

```bash
mkdir -p /Users/brainzhang/work/aitobox/ATBCmder/src/atbcmder
```

- [ ] **Step 2: Write basic pyproject.toml**

```toml
[build-system]
requires = ["setuptools>=61.0.0", "wheel"]
build-backend = "setuptools.build_meta"

[project]
name = "atbcmder"
version = "0.1.0"
description = "A modern, keyboard-native dual-panel file manager"
dependencies = [
    "PySide6>=6.6.0",
]

[tool.setuptools.packages.find]
where = ["src"]
```
Write this to `/Users/brainzhang/work/aitobox/ATBCmder/pyproject.toml`

- [ ] **Step 3: Copy __init__.py**

```bash
cp /Users/brainzhang/work/aitobox/doublecmd/src/atbcmder/__init__.py /Users/brainzhang/work/aitobox/ATBCmder/src/atbcmder/
```

- [ ] **Step 4: Commit**

```bash
cd /Users/brainzhang/work/aitobox/ATBCmder
git add pyproject.toml src/atbcmder/__init__.py
git commit -m "chore: initial pyproject.toml and src structure"
```

### Task 2: Migrate Non-Source Files

**Files:**
- Copy: `tests`, `docs`, `scripts`, `.agents`, `.omo`, `.superpowers`, `AGENTS.md`, `opencode.json`

- [ ] **Step 1: Copy top-level metadata and tools**

```bash
cd /Users/brainzhang/work/aitobox/ATBCmder
cp -a ../doublecmd/src/atbcmder/.agents .
cp -a ../doublecmd/src/atbcmder/.omo .
cp -a ../doublecmd/src/atbcmder/.superpowers .
cp ../doublecmd/src/atbcmder/AGENTS.md .
cp ../doublecmd/src/atbcmder/opencode.json .
```

- [ ] **Step 2: Copy docs, tests, and scripts**

```bash
cd /Users/brainzhang/work/aitobox/ATBCmder
cp -a ../doublecmd/src/atbcmder/docs/* docs/
cp -a ../doublecmd/src/atbcmder/scripts .
cp -a ../doublecmd/src/atbcmder/tests .
cp ../doublecmd/src/atbcmder/doublecmd_py.sh scripts/
```

- [ ] **Step 3: Commit**

```bash
cd /Users/brainzhang/work/aitobox/ATBCmder
git add .agents .omo .superpowers AGENTS.md opencode.json docs scripts tests
git commit -m "chore: migrate tests, docs, and top-level configs"
```

### Task 3: Migrate Source Code

**Files:**
- Copy: `core`, `ui`, `vfs`, `plugins`, `utils`, `deep`, `resources`, `locale`, `main.py`

- [ ] **Step 1: Copy main source folders**

```bash
cd /Users/brainzhang/work/aitobox/ATBCmder
cp -a ../doublecmd/src/atbcmder/core src/atbcmder/
cp -a ../doublecmd/src/atbcmder/ui src/atbcmder/
cp -a ../doublecmd/src/atbcmder/vfs src/atbcmder/
cp -a ../doublecmd/src/atbcmder/plugins src/atbcmder/
cp -a ../doublecmd/src/atbcmder/utils src/atbcmder/
cp -a ../doublecmd/src/atbcmder/deep src/atbcmder/
cp -a ../doublecmd/src/atbcmder/resources src/atbcmder/
cp -a ../doublecmd/src/atbcmder/locale src/atbcmder/
cp ../doublecmd/src/atbcmder/main.py src/atbcmder/
```

- [ ] **Step 2: Update doublecmd_py.sh launch path**

Modify `/Users/brainzhang/work/aitobox/ATBCmder/scripts/doublecmd_py.sh`:
```bash
sed -i '' 's/src/atbcmder/atbcmder/g' /Users/brainzhang/work/aitobox/ATBCmder/scripts/doublecmd_py.sh
sed -i '' 's/python -m atbcmder.main/PYTHONPATH=src python -m atbcmder.main/g' /Users/brainzhang/work/aitobox/ATBCmder/scripts/doublecmd_py.sh
```

- [ ] **Step 3: Update `tests/` imports**
```bash
cd /Users/brainzhang/work/aitobox/ATBCmder
find tests -name "*.py" -type f -exec sed -i '' 's/src/atbcmder/atbcmder/g' {} +
```

- [ ] **Step 4: Verify with Pytest**

```bash
cd /Users/brainzhang/work/aitobox/ATBCmder
PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/
```
Expected: Tests should run and pass (or have the same 1 failure as before).

- [ ] **Step 5: Commit**

```bash
cd /Users/brainzhang/work/aitobox/ATBCmder
git add src/atbcmder scripts/doublecmd_py.sh tests/
git commit -m "refactor: migrate source code and rename atbcmder to atbcmder"
```


---

<!-- Source: docs/superpowers/specs/2026-07-12-repository-reorganization-design.md -->

# Repository Reorganization Design

## Overview
This document outlines the directory structure and file migration plan for moving the Python port of ATBCmder (`atbcmder`) from the `aitobox/doublecmd` repository to the new `aitobox/ATBCmder` repository.

## Approach
The reorganization will use the **`src/` layout** pattern, which is the recommended best practice for modern Python projects. This pattern separates the package source code from tests, scripts, and documentation, ensuring reliable packaging and testing.

## Directory Structure
The new repository (`aitobox/ATBCmder`) will be structured as follows:

```text
ATBCmder/
├── pyproject.toml       # Modern Python packaging configuration
├── README.md            # Project documentation (exists)
├── .gitignore           # Git ignore rules (exists)
├── docs/                # Project documentation
│   ├── superpowers/     # Agent/Design specifications
│   └── ...              # Other docs copied from atbcmder
├── scripts/             # Development, build, and CI/CD scripts
│   └── doublecmd_py.sh  # Launch script (renamed/adapted if necessary)
├── tests/               # Pytest test suite
└── src/                 # Source root
    └── atbcmder/        # Main application package
        ├── __init__.py
        ├── main.py      # Entrypoint
        ├── core/        # Core business logic and VFS
        ├── ui/          # PySide6 user interface
        ├── vfs/         # Virtual file systems
        ├── plugins/     # Application plugins
        ├── utils/       # Utility functions
        ├── deep/        # Background/deep scan tasks
        ├── resources/   # Packaged static assets (icons, styles)
        └── locale/      # Packaged translation files (.po/.mo)
```

## Migration Steps
1. **Prepare ATBCmder**: Ensure `.gitignore` and other root files are updated.
2. **Copy Non-Source Files**: 
   - Copy `tests/`, `docs/`, `scripts/` from `doublecmd/src/atbcmder/` to `ATBCmder/`.
   - Copy `.agents`, `.omo`, `.superpowers`, `AGENTS.md`, `opencode.json` if applicable.
3. **Copy Source Files**:
   - Create `src/atbcmder/`.
   - Copy `core/`, `ui/`, `vfs/`, `plugins/`, `utils/`, `deep/`, `resources/`, `locale/` into `src/atbcmder/`.
   - Copy `main.py` and `__init__.py` into `src/atbcmder/`.
4. **Update Imports and Paths**:
   - Change package imports (if they use absolute imports referring to `atbcmder`). Since the original code often used relative imports (e.g. `from .core import i18n`), many will work out-of-the-box. Any absolute imports will be updated from `atbcmder` to `atbcmder`.
   - Update launch scripts (like `doublecmd_py.sh`) to point to `src/atbcmder/main.py`.
5. **Configuration Files**:
   - Create a basic `pyproject.toml` to define dependencies and package structure.

## Verification
- Run tests using `pytest tests/` (with `PYTHONPATH=src`).
- Run the application using the updated launch script to verify successful execution and resource loading.


---

