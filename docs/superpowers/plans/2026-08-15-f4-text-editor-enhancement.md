# F4 文本编辑器增强实现计划 (F4 Text Editor Enhancement Implementation Plan)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 为 ATBCmder 构建现代化、高性能、高扩展性的内置文本编辑器（`EditorWindow` / `EditorDialog`），包含智能缩进（Enter/Tab/Shift+Tab）、查找与替换条（正则/捕获组/替换全部）、Pygments 多语言语法高亮、状态栏与编码/换行格式转换、原子安全保存与未保存防丢防护。

**Architecture:** 采用高内聚、模块化架构，在 `src/atbcmder/ui/editor/` 中构建 `CodeEditorWidget`、`EditorReplaceBar`、`EditorStatusBar` 和 `EditorWindow`，并在 `src/atbcmder/ui/editor.py` 中导出 `EditorWindow` 与兼容性别名 `EditorDialog`。

**Tech Stack:** Python 3.12+, PySide6 (Qt6), Pygments, pytest, pytest-qt.

## Global Constraints

- Source files strictly in `src/atbcmder/ui/editor/` and `src/atbcmder/ui/editor.py`.
- All user-facing strings must be wrapped with `tr()` / `self.tr()` for i18n.
- Fully typed annotations (`-> None`, `def foo(x: int) -> str:`).
- Robust edge-case handling: no bare `except:`, safe handling of file locks, deletions, permission errors, atomic save.
- Run tests via: `PYTHONPATH=src conda run -n ATBCmder python -m pytest ...`

---

### Task 1: CodeEditorWidget (智能缩进、Tab/Shift+Tab 块缩进、编辑与高亮)

**Files:**
- Create: `src/atbcmder/ui/editor/code_editor.py`
- Test: `tests/test_code_editor_widget.py`

**Interfaces:**
- Produces:
  - `CodeEditorWidget(CodeViewerWidget)`
    - `indent_selection() -> None` (Tab 多行块缩进)
    - `unindent_selection() -> None` (Shift+Tab 多行块反缩进)
    - `insert_tab() -> None` (插入 4 个空格)
    - `auto_indent_newline() -> None` (回车自动对齐前一行缩进)
    - `highlighter -> PygmentsHighlighter`

- [ ] **Step 1: Write the failing test for CodeEditorWidget**

```python
# tests/test_code_editor_widget.py
import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QKeyEvent
from atbcmder.ui.editor.code_editor import CodeEditorWidget

def test_code_editor_widget_init_and_indentation(qtbot):
    editor = CodeEditorWidget()
    qtbot.addWidget(editor)
    assert editor.isReadOnly() is False
    
    # Test text indentation
    editor.setPlainText("line1\nline2")
    cursor = editor.textCursor()
    cursor.select(cursor.SelectionType.Document)
    editor.setTextCursor(cursor)
    
    editor.indent_selection()
    assert editor.toPlainText() == "    line1\n    line2"
    
    editor.unindent_selection()
    assert editor.toPlainText() == "line1\nline2"

def test_code_editor_auto_indent_newline(qtbot):
    editor = CodeEditorWidget()
    qtbot.addWidget(editor)
    editor.setPlainText("    def foo():")
    cursor = editor.textCursor()
    cursor.movePosition(cursor.MoveOperation.End)
    editor.setTextCursor(cursor)
    
    editor.auto_indent_newline()
    assert editor.toPlainText() == "    def foo():\n    "
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_code_editor_widget.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Write implementation for CodeEditorWidget**

Create `src/atbcmder/ui/editor/code_editor.py` inheriting from `CodeViewerWidget`:
- Set readOnly to False.
- Intercept `keyPressEvent` for Tab, Shift+Tab, and Enter/Return.
- Implement `indent_selection` (block indent), `unindent_selection` (block unindent), and `auto_indent_newline`.
- Mount `PygmentsHighlighter` with filetype auto-detection.

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_code_editor_widget.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/ui/editor/code_editor.py tests/test_code_editor_widget.py
git commit -m "feat(editor): implement CodeEditorWidget with smart and block indentation"
```

---

### Task 2: EditorReplaceBar (查找与替换条、单处/全部替换、正则捕获组)

**Files:**
- Create: `src/atbcmder/ui/editor/replace_bar.py`
- Test: `tests/test_editor_replace_bar.py`

**Interfaces:**
- Produces:
  - `EditorReplaceBar(QWidget)`
    - `search_text_changed = Signal(str)`
    - `find_next_requested = Signal()`
    - `find_prev_requested = Signal()`
    - `replace_requested = Signal(str, str)` # (find_str, replace_str)
    - `replace_all_requested = Signal(str, str)` # (find_str, replace_str)
    - `options_changed = Signal(bool, bool, bool)` # (case_sensitive, whole_word, regex)
    - `closed = Signal()`
    - `show_find() -> None`
    - `show_replace() -> None`
    - `set_match_info(current_idx: int, total_count: int) -> None`

- [ ] **Step 1: Write the failing test for EditorReplaceBar**

```python
# tests/test_editor_replace_bar.py
import pytest
from atbcmder.ui.editor.replace_bar import EditorReplaceBar

def test_editor_replace_bar_modes_and_signals(qtbot):
    bar = EditorReplaceBar()
    qtbot.addWidget(bar)
    
    # Test Find mode
    bar.show_find()
    assert bar.isVisible() is True
    assert bar.replace_widget.isVisible() is False
    
    # Test Replace mode
    bar.show_replace()
    assert bar.replace_widget.isVisible() is True
    
    # Test replace signals
    bar.search_input.setText("old")
    bar.replace_input.setText("new")
    
    with qtbot.waitSignal(bar.replace_requested) as blocker:
        bar.replace_btn.click()
    assert blocker.args == ["old", "new"]
    
    with qtbot.waitSignal(bar.replace_all_requested) as blocker:
        bar.replace_all_btn.click()
    assert blocker.args == ["old", "new"]
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_editor_replace_bar.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Write implementation for EditorReplaceBar**

Create `src/atbcmder/ui/editor/replace_bar.py` with:
- Row 1: Search QLineEdit, match count label, Prev/Next buttons, Case/Word/Regex checkboxes, Close button.
- Row 2: Replace QLineEdit, Replace button, Replace All button.
- Methods: `show_find()`, `show_replace()`, `set_match_info()`, `close_bar()`.

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_editor_replace_bar.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/ui/editor/replace_bar.py tests/test_editor_replace_bar.py
git commit -m "feat(editor): implement EditorReplaceBar with find and replace rows"
```

---

### Task 3: EditorStatusBar (光标/选区统计、已修改徽章、编码转换保存、换行符转换)

**Files:**
- Create: `src/atbcmder/ui/editor/status_bar.py`
- Test: `tests/test_editor_status_bar.py`

**Interfaces:**
- Produces:
  - `EditorStatusBar(QWidget)`
    - `reload_encoding_changed = Signal(str)`
    - `save_encoding_changed = Signal(str)`
    - `eol_format_changed = Signal(str)`
    - `update_position(line: int, col: int, total_lines: int) -> None`
    - `update_selection(char_count: int, byte_count: int) -> None`
    - `set_dirty(is_dirty: bool) -> None`
    - `update_encoding(encoding_name: str) -> None`
    - `update_eol_format(eol_str: str) -> None`
    - `update_file_size(size_bytes: int) -> None`

- [ ] **Step 1: Write the failing test for EditorStatusBar**

```python
# tests/test_editor_status_bar.py
import pytest
from atbcmder.ui.editor.status_bar import EditorStatusBar

def test_editor_status_bar_updates_and_dirty(qtbot):
    bar = EditorStatusBar()
    qtbot.addWidget(bar)
    
    bar.update_position(10, 5, 50)
    assert "10" in bar.pos_label.text()
    assert "5" in bar.pos_label.text()
    
    bar.set_dirty(True)
    assert bar.dirty_label.isVisible() is True
    bar.set_dirty(False)
    assert bar.dirty_label.isVisible() is False
    
    bar.update_eol_format("LF")
    assert bar.eol_btn.text() == "LF ▾"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_editor_status_bar.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Write implementation for EditorStatusBar**

Create `src/atbcmder/ui/editor/status_bar.py` with position, selection, dirty badge, encoding dropdown (with Reload & Save options), EOL dropdown (LF / CRLF), and file size label.

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_editor_status_bar.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/ui/editor/status_bar.py tests/test_editor_status_bar.py
git commit -m "feat(editor): implement EditorStatusBar with encoding and EOL conversion"
```

---

### Task 4: EditorWindow & EditorDialog 组装 (QMainWindow 顶层窗口、菜单栏、工具栏、原子保存、未保存防护)

**Files:**
- Create: `src/atbcmder/ui/editor/window.py`
- Create: `src/atbcmder/ui/editor/__init__.py`
- Modify: `src/atbcmder/ui/editor.py`
- Test: `tests/test_editor_window.py`

**Interfaces:**
- Produces:
  - `EditorWindow(QMainWindow)`
    - `load_file(filepath: str, encoding: str | None = None) -> bool`
    - `save_file(filepath: str | None = None) -> bool`
    - `save_file_as() -> bool`
    - `reload_file(encoding: str | None = None) -> bool`
    - `show_find() -> None`
    - `show_replace() -> None`
    - `perform_find(forward: bool = True) -> bool`
    - `perform_replace() -> bool`
    - `perform_replace_all() -> int`
    - `retranslate_ui() -> None`
  - `EditorDialog = EditorWindow` (compatibility alias)

- [ ] **Step 1: Write the failing / comprehensive test for EditorWindow**

```python
# tests/test_editor_window.py
import pytest
from atbcmder.ui.editor.window import EditorWindow

def test_editor_window_load_edit_and_save(tmp_path, qtbot):
    f = tmp_path / "sample.py"
    f.write_text("def hello():\n    return 42\n", encoding="utf-8")
    
    win = EditorWindow(str(f))
    qtbot.addWidget(win)
    win.show()
    
    assert "sample.py" in win.windowTitle()
    assert win.is_dirty is False
    
    # Edit text
    win.code_editor.insertPlainText("# comment\n")
    assert win.is_dirty is True
    assert "*" in win.windowTitle()
    
    # Save text
    saved = win.save_file()
    assert saved is True
    assert win.is_dirty is False
    assert "*" not in win.windowTitle()
    assert "# comment" in f.read_text(encoding="utf-8")
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_editor_window.py -v`

- [ ] **Step 3: Implement EditorWindow and integrate editor modules**

Create `src/atbcmder/ui/editor/window.py`, `src/atbcmder/ui/editor/__init__.py`, and update `src/atbcmder/ui/editor.py`:
- `EditorWindow` as `QMainWindow` with menu bar (File/Edit/Search/View/Help), Toolbar, central `CodeEditorWidget`, bottom `EditorReplaceBar`, bottom `EditorStatusBar`.
- Atomic safe file save and Save As (`QFileDialog.getSaveFileName`).
- Unsaved changes confirmation dialog on `closeEvent` (Save, Discard, Cancel).
- Find/Replace and Replace All logic with full document highlight (`ExtraSelection`) and regex capture substitution.
- Alias `EditorDialog = EditorWindow` in `src/atbcmder/ui/editor.py` for 100% backward compatibility.

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_editor_window.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/ui/editor/window.py src/atbcmder/ui/editor/__init__.py src/atbcmder/ui/editor.py tests/test_editor_window.py
git commit -m "feat(editor): assemble EditorWindow with menu bar, toolbar, atomic save, and replace"
```

---

### Task 5: MainWindow & F4 集成与全套回归测试

**Files:**
- Modify: `src/atbcmder/ui/main_window.py` (ensure proper non-modal editor instance tracking)
- Test: `tests/test_editor_integration.py`

**Interfaces:**
- Seamless launching of `EditorWindow` upon pressing `F4` or triggering `cm_Edit` in `MainWindow`.
- Multiple files can be opened and edited concurrently without blocking the main window.

- [ ] **Step 1: Write integration tests for MainWindow F4 editor command**

```python
# tests/test_editor_integration.py
import pytest
from atbcmder.ui.editor import EditorWindow, EditorDialog

def test_editor_export_and_compatibility():
    assert issubclass(EditorDialog, EditorWindow) or EditorDialog is EditorWindow
    win = EditorWindow()
    assert isinstance(win, EditorWindow)
```

- [ ] **Step 2: Run test to verify it passes and update main_window.py if needed**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_editor_*.py tests/test_code_editor_*.py -v`

- [ ] **Step 3: Run all viewer and editor test suites**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_editor_*.py tests/test_code_editor_*.py tests/test_viewer_*.py tests/test_universal_viewer_*.py -v`
Expected: ALL PASS

- [ ] **Step 4: Commit**

```bash
git add src/atbcmder/ui/main_window.py tests/test_editor_integration.py
git commit -m "feat(editor): verify MainWindow F4 editor integration and compatibility"
```

---

## Verification Plan

### Automated Tests
- Run all new editor unit and integration tests:
  ```bash
  PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_code_editor_widget.py tests/test_editor_replace_bar.py tests/test_editor_status_bar.py tests/test_editor_window.py tests/test_editor_integration.py -v
  ```
- Run viewer and editor suites:
  ```bash
  PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_viewer_*.py tests/test_universal_viewer_*.py tests/test_editor_*.py tests/test_code_editor_*.py -v
  ```

### Manual Verification
- Launch ATBCmder: `PYTHONPATH=src conda run -n ATBCmder python -m atbcmder.main`
- Highlight a file and press `F4`:
  - Verify non-modal window opens with file title and line numbers.
  - Type code, press Enter (verify indentation matches previous line).
  - Select multiple lines, press `Tab` (verify block indent) and `Shift+Tab` (verify block unindent).
  - Press `Ctrl+F` (verify search bar opens), type text, press `F3` (verify match jumps).
  - Press `Ctrl+H` (verify replace bar expands), test single replace and "Replace All".
  - Press `Ctrl+S` (verify file saves, asterisk removed from title).
  - Make a change, close window (verify "Unsaved Changes" prompt with Save / Discard / Cancel).
