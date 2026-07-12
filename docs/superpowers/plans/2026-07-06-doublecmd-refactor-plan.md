# Double Commander macOS Refactor Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Refactor the Double Commander Python/PySide6 implementation on macOS to replicate the Pascal version's original features (XML configuration compatibility, context-aware hotkeys, robust file actions, and native macOS integrations).

**Architecture:** A decoupled Command Registry distributes commands (`cm_*`) to context-aware listeners; a native XML engine replaces the current simple JSON config; background workers are augmented with macOS-native utilities (send2trash, qlmanage, mdfind).

**Tech Stack:** Python 3, PySide6, xml.etree.ElementTree, pytest, pytest-qt, send2trash.

## Global Constraints
- Target macOS native patterns, using PySide6's automatically mapped Command key modifier for control sequences where appropriate.
- Save configuration compatibility in XML format at `~/Library/Application Support/doublecmd/doublecmd.xml`.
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
      cfg_file = tmp_path / "doublecmd.xml"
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
