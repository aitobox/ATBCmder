# F3 文本查看器增强实现计划 (F3 Text Viewer Enhancement Implementation Plan)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 为 ATBCmder 构建现代化、高性能、功能完备的 F3 文本查看器，包含行号边栏、交互式搜索栏（高亮/计数/正则）、状态栏与动态编码切换、多语言语法高亮、Tail -f 实时日志追踪、目录文件切换（N/P）以及超大文件流畅浏览。

**Architecture:** 采用高内聚、松耦合的模块化组件体系，将视图拆解为 `CodeViewerWidget`、`ViewerSearchBar`、`ViewerStatusBar`、`PygmentsHighlighter`、`FileTailWatcher` 和 `ViewerFileNavigator`，并由 `TextPanel` 和 `UniversalViewerDialog` 进行组装和快捷键调度。

**Tech Stack:** Python 3.12+, PySide6 (Qt6), Pygments (with built-in fallback), pytest, pytest-qt.

## Global Constraints

- Source files strictly in `src/atbcmder/ui/universal_viewer/` and `src/atbcmder/ui/`.
- All user-facing strings must be wrapped with `tr()` / `self.tr()` for i18n.
- Fully typed annotations (`-> None`, `def foo(x: int) -> str:`).
- Robust edge-case handling: no bare `except:`, safe handling of file locks, deletions, large files, thread cancellations.
- Zero required binary dependencies: Pygments is optional and gracefully falls back to `CodeHighlighter`.

---

### Task 1: CodeViewerWidget (行号边栏、当前行高亮、自动换行、字体缩放)

**Files:**
- Create: `src/atbcmder/ui/universal_viewer/code_viewer.py`
- Test: `tests/test_viewer_code_widget.py`

**Interfaces:**
- Produces:
  - `CodeViewerWidget(QPlainTextEdit)`
    - `toggle_line_numbers(visible: bool) -> None`
    - `toggle_word_wrap(wrap: bool) -> None`
    - `zoom_in() -> None`
    - `zoom_out() -> None`
    - `zoom_reset() -> None`
    - `goto_line(line_number: int) -> bool`
    - `line_number_area_width() -> int`
    - `line_number_area_paint_event(event: QPaintEvent) -> None`

- [ ] **Step 1: Write the failing test for CodeViewerWidget**

```python
# tests/test_viewer_code_widget.py
import pytest
from PySide6.QtWidgets import QApplication
from atbcmder.ui.universal_viewer.code_viewer import CodeViewerWidget

def test_code_viewer_widget_init_and_line_numbers(qtbot):
    widget = CodeViewerWidget()
    qtbot.addWidget(widget)
    widget.setPlainText("Line 1\nLine 2\nLine 3\nLine 4\nLine 5")
    
    assert widget.line_numbers_visible is True
    assert widget.line_number_area_width() > 0
    
    widget.toggle_line_numbers(False)
    assert widget.line_numbers_visible is False
    assert widget.line_number_area_width() == 0

def test_code_viewer_word_wrap_and_zoom(qtbot):
    widget = CodeViewerWidget()
    qtbot.addWidget(widget)
    
    # Test wrap toggle
    widget.toggle_word_wrap(True)
    assert widget.is_word_wrap_enabled is True
    widget.toggle_word_wrap(False)
    assert widget.is_word_wrap_enabled is False
    
    # Test zoom
    initial_size = widget.font().pointSize()
    widget.zoom_in()
    assert widget.font().pointSize() == initial_size + 1
    widget.zoom_out()
    assert widget.font().pointSize() == initial_size
    widget.zoom_reset()
    assert widget.font().pointSize() == 12

def test_code_viewer_goto_line(qtbot):
    widget = CodeViewerWidget()
    qtbot.addWidget(widget)
    widget.setPlainText("Line 1\nLine 2\nLine 3")
    
    success = widget.goto_line(2)
    assert success is True
    assert widget.textCursor().blockNumber() == 1
    
    invalid = widget.goto_line(999)
    assert invalid is False
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBDoubleCMD python -m pytest tests/test_viewer_code_widget.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'atbcmder.ui.universal_viewer.code_viewer'`

- [ ] **Step 3: Write minimal implementation for CodeViewerWidget**

Create `src/atbcmder/ui/universal_viewer/code_viewer.py` implementing `LineNumberArea` with `QPainter`, current line highlighting, word wrap toggle, font zoom in/out/reset with `Ctrl+Wheel` handling, and `goto_line`.

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBDoubleCMD python -m pytest tests/test_viewer_code_widget.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/ui/universal_viewer/code_viewer.py tests/test_viewer_code_widget.py
git commit -m "feat(viewer): implement CodeViewerWidget with line numbers and zoom"
```

---

### Task 2: PygmentsHighlighter (多语言高亮引擎与优雅回退)

**Files:**
- Create: `src/atbcmder/ui/universal_viewer/highlighter_pygments.py`
- Test: `tests/test_viewer_highlighter.py`

**Interfaces:**
- Produces:
  - `PygmentsHighlighter(QSyntaxHighlighter)`
    - `set_language(filepath_or_ext: str) -> None`
    - `set_theme(is_dark: bool) -> None`
    - `highlightBlock(text: str) -> None`

- [ ] **Step 1: Write the failing test for PygmentsHighlighter**

```python
# tests/test_viewer_highlighter.py
import pytest
from PySide6.QtGui import QTextDocument
from atbcmder.ui.universal_viewer.highlighter_pygments import PygmentsHighlighter

def test_pygments_highlighter_detection():
    doc = QTextDocument()
    doc.setPlainText("def hello_world():\n    return 42\n")
    
    highlighter = PygmentsHighlighter(doc)
    highlighter.set_language("sample.py")
    assert highlighter.current_language in ("python", "Python", "py")
    
    # Switch to JSON
    highlighter.set_language("data.json")
    assert highlighter.current_language in ("json", "JSON")
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBDoubleCMD python -m pytest tests/test_viewer_highlighter.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Write implementation for PygmentsHighlighter**

Create `src/atbcmder/ui/universal_viewer/highlighter_pygments.py`:
- Use `pygments.lexers.get_lexer_for_filename` / `get_lexer_by_name`.
- Convert Pygments token types to `QTextCharFormat` with dark/light themes.
- If `pygments` is not installed, fallback to delegating to `CodeHighlighter` rules.

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBDoubleCMD python -m pytest tests/test_viewer_highlighter.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/ui/universal_viewer/highlighter_pygments.py tests/test_viewer_highlighter.py
git commit -m "feat(viewer): implement PygmentsHighlighter with auto fallback"
```

---

### Task 3: ViewerSearchBar (交互式搜索栏、匹配计数、高亮标记、正则)

**Files:**
- Create: `src/atbcmder/ui/universal_viewer/search_bar.py`
- Test: `tests/test_viewer_search_bar.py`

**Interfaces:**
- Produces:
  - `ViewerSearchBar(QWidget)`
    - `search_text_changed = Signal(str)`
    - `find_next_requested = Signal()`
    - `find_prev_requested = Signal()`
    - `options_changed = Signal(bool, bool, bool)` # (case_sensitive, whole_word, regex)
    - `closed = Signal()`
    - `set_match_info(current_idx: int, total_count: int) -> None`
    - `show_and_focus() -> None`
    - `case_sensitive -> bool`
    - `whole_word -> bool`
    - `is_regex -> bool`

- [ ] **Step 1: Write the failing test for ViewerSearchBar**

```python
# tests/test_viewer_search_bar.py
import pytest
from PySide6.QtCore import Qt
from atbcmder.ui.universal_viewer.search_bar import ViewerSearchBar

def test_viewer_search_bar_signals(qtbot):
    bar = ViewerSearchBar()
    qtbot.addWidget(bar)
    
    with qtbot.waitSignal(bar.search_text_changed) as blocker:
        bar.search_input.setText("keyword")
    assert blocker.args == ["keyword"]
    
    bar.set_match_info(3, 10)
    assert bar.match_label.text() == "3/10"
    
    bar.set_match_info(0, 0)
    assert bar.match_label.text() == "0/0"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBDoubleCMD python -m pytest tests/test_viewer_search_bar.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Write implementation for ViewerSearchBar**

Create `src/atbcmder/ui/universal_viewer/search_bar.py` with:
- `QLineEdit` with placeholder text and Return key handling.
- Match count `QLabel`.
- Previous (`Shift+F3`), Next (`F3`), Case Sensitive checkbox, Whole Word checkbox, Regex checkbox.
- Close button (`✖`), keyPressEvent handling for `Esc` to emit `closed`.

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBDoubleCMD python -m pytest tests/test_viewer_search_bar.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/ui/universal_viewer/search_bar.py tests/test_viewer_search_bar.py
git commit -m "feat(viewer): implement ViewerSearchBar with match counts and options"
```

---

### Task 4: ViewerStatusBar (光标位置、选中统计、编码切换菜单、换行格式、大小进度)

**Files:**
- Create: `src/atbcmder/ui/universal_viewer/status_bar.py`
- Test: `tests/test_viewer_status_bar.py`

**Interfaces:**
- Produces:
  - `ViewerStatusBar(QWidget)`
    - `encoding_changed = Signal(str)` # emitted when user selects new encoding from dropdown
    - `update_position(line: int, col: int, total_lines: int) -> None`
    - `update_selection(char_count: int, byte_count: int) -> None`
    - `update_encoding(encoding_name: str) -> None`
    - `update_eol_format(eol_str: str) -> None`
    - `update_file_info(file_size: int, progress_pct: float) -> None`
    - `set_tail_status(active: bool) -> None`

- [ ] **Step 1: Write the failing test for ViewerStatusBar**

```python
# tests/test_viewer_status_bar.py
import pytest
from atbcmder.ui.universal_viewer.status_bar import ViewerStatusBar

def test_viewer_status_bar_updates(qtbot):
    bar = ViewerStatusBar()
    qtbot.addWidget(bar)
    
    bar.update_position(15, 3, 100)
    assert "15" in bar.pos_label.text()
    assert "3" in bar.pos_label.text()
    
    bar.update_encoding("GB18030")
    assert bar.encoding_btn.text() == "GB18030 ▾"
    
    bar.update_eol_format("CRLF")
    assert bar.eol_label.text() == "CRLF"
    
    bar.set_tail_status(True)
    assert "TAIL" in bar.tail_label.text()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBDoubleCMD python -m pytest tests/test_viewer_status_bar.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Write implementation for ViewerStatusBar**

Create `src/atbcmder/ui/universal_viewer/status_bar.py` with position, selection, encoding selector button triggering a `QMenu` of standard encodings (UTF-8, GB18030, Big5, Shift-JIS, EUC-KR, Windows-1252, ISO-8859-1, UTF-16 LE/BE), EOL indicator, file size/progress, and tail status label.

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBDoubleCMD python -m pytest tests/test_viewer_status_bar.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/ui/universal_viewer/status_bar.py tests/test_viewer_status_bar.py
git commit -m "feat(viewer): implement ViewerStatusBar with dynamic encoding menu"
```

---

### Task 5: FileTailWatcher & ViewerFileNavigator (日志实时监听与同目录文件切换)

**Files:**
- Create: `src/atbcmder/ui/universal_viewer/tail_watcher.py`
- Create: `src/atbcmder/ui/universal_viewer/file_navigator.py`
- Test: `tests/test_viewer_tail_and_navigator.py`

**Interfaces:**
- Produces:
  - `FileTailWatcher(QObject)`
    - `tail_appended = Signal(str)`
    - `file_truncated = Signal()`
    - `file_deleted = Signal()`
    - `start_tail(filepath: str, initial_offset: int, encoding: str) -> None`
    - `stop_tail() -> None`
    - `is_tailing -> bool`
  - `ViewerFileNavigator`
    - `set_context(current_path: str, file_list: list[str] | None = None) -> None`
    - `next_file() -> str | None`
    - `prev_file() -> str | None`
    - `has_next() -> bool`
    - `has_prev() -> bool`

- [ ] **Step 1: Write the failing test for TailWatcher and FileNavigator**

```python
# tests/test_viewer_tail_and_navigator.py
import pytest
import os
from atbcmder.ui.universal_viewer.file_navigator import ViewerFileNavigator
from atbcmder.ui.universal_viewer.tail_watcher import FileTailWatcher

def test_file_navigator(tmp_path):
    f1 = tmp_path / "a.txt"
    f2 = tmp_path / "b.txt"
    f3 = tmp_path / "c.txt"
    f1.write_text("1")
    f2.write_text("2")
    f3.write_text("3")
    
    nav = ViewerFileNavigator()
    nav.set_context(str(f2), [str(f1), str(f2), str(f3)])
    
    assert nav.has_next() is True
    assert nav.has_prev() is True
    assert nav.next_file() == str(f3)
    assert nav.has_next() is False
    assert nav.prev_file() == str(f2)

def test_tail_watcher(tmp_path, qtbot):
    log_file = tmp_path / "app.log"
    log_file.write_text("line 1\n")
    
    watcher = FileTailWatcher()
    watcher.start_tail(str(log_file), initial_offset=len("line 1\n"), encoding="utf-8")
    assert watcher.is_tailing is True
    
    with qtbot.waitSignal(watcher.tail_appended, timeout=2000) as blocker:
        with open(log_file, "a") as f:
            f.write("line 2\n")
            f.flush()
        watcher.poll_now()
        
    assert "line 2" in blocker.args[0]
    watcher.stop_tail()
    assert watcher.is_tailing is False
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBDoubleCMD python -m pytest tests/test_viewer_tail_and_navigator.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Write implementation for FileTailWatcher and ViewerFileNavigator**

Create `src/atbcmder/ui/universal_viewer/tail_watcher.py` and `src/atbcmder/ui/universal_viewer/file_navigator.py`.

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBDoubleCMD python -m pytest tests/test_viewer_tail_and_navigator.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/ui/universal_viewer/tail_watcher.py src/atbcmder/ui/universal_viewer/file_navigator.py tests/test_viewer_tail_and_navigator.py
git commit -m "feat(viewer): implement FileTailWatcher and ViewerFileNavigator"
```

---

### Task 6: TextPanel 组装与重构 (集成 CodeViewer, Search, Status, Tail, Pygments)

**Files:**
- Modify: `src/atbcmder/ui/universal_viewer/text_panel.py`
- Test: `tests/test_universal_viewer_text.py`

**Interfaces:**
- Integrates `CodeViewerWidget`, `ViewerSearchBar`, `ViewerStatusBar`, `PygmentsHighlighter`, `FileTailWatcher`.
- Provides unified API for TextPanel:
  - `load(filepath: str, hex_mode: bool = False, encoding: str | None = None) -> None`
  - `toggle_hex_mode() -> None`
  - `toggle_word_wrap() -> None`
  - `toggle_line_numbers() -> None`
  - `toggle_tail_mode() -> None`
  - `show_search_bar() -> None`
  - `find_next() -> None`
  - `find_prev() -> None`
  - `goto_line_dialog() -> None`
  - `change_encoding(encoding_name: str) -> None`

- [ ] **Step 1: Write the failing / comprehensive test for TextPanel**

```python
# tests/test_universal_viewer_text.py
import pytest
from atbcmder.ui.universal_viewer.text_panel import TextPanel

def test_text_panel_load_and_search(tmp_path, qtbot):
    f = tmp_path / "test.py"
    f.write_text("def foo():\n    return 100\ndef bar():\n    return 200\n")
    
    panel = TextPanel()
    qtbot.addWidget(panel)
    panel.load(str(f))
    
    assert panel.code_viewer.toPlainText() != ""
    assert panel.status_bar.encoding_btn.text().startswith("utf-8") or panel.status_bar.encoding_btn.text().startswith("UTF-8")
    
    # Search
    panel.show_search_bar()
    assert panel.search_bar.isVisible() is True
    panel.search_bar.search_input.setText("return")
    panel._perform_search()
    assert panel.search_bar.match_label.text() == "1/2"
```

- [ ] **Step 2: Run test to verify it fails or exposes missing features**

Run: `PYTHONPATH=src conda run -n ATBDoubleCMD python -m pytest tests/test_universal_viewer_text.py -v`

- [ ] **Step 3: Refactor and integrate TextPanel**

Update `src/atbcmder/ui/universal_viewer/text_panel.py` to assemble:
- `CodeViewerWidget` as main view.
- `ViewerSearchBar` overlay/docked above status bar with full document highlight (`ExtraSelection`).
- `ViewerStatusBar` tracking cursor position, selection, encoding switches, and tail state.
- `FileTailWatcher` for live log tailing.
- `PygmentsHighlighter` for syntax highlighting.
- Maintain existing > 1MB chunk slider support for massive files.

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBDoubleCMD python -m pytest tests/test_universal_viewer_text.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/ui/universal_viewer/text_panel.py tests/test_universal_viewer_text.py
git commit -m "feat(viewer): fully integrate TextPanel with search, status, tail, and highlighting"
```

---

### Task 7: UniversalViewerDialog & MainWindow 快捷键与工具栏集成

**Files:**
- Modify: `src/atbcmder/ui/universal_viewer/dialog.py`
- Modify: `src/atbcmder/ui/main_window.py`
- Test: `tests/test_universal_viewer_dialog.py`

**Interfaces:**
- `UniversalViewerDialog(filepath: str, parent=None, file_list: list[str] | None = None)`
  - Quick action toolbar (Mode: 1-Text, 2-Hex, Wrap Alt+W, LineNums Alt+L, Tail F5, Prev P, Next N).
  - Central keyPressEvent dispatcher for `F3`, `Shift+F3`, `Ctrl+F`, `Ctrl+G`, `N`, `P`, `Alt+W`, `Alt+L`, `1`, `2`, `F5`, `Esc`.
  - Jump to Line Dialog (`Ctrl+G`).

- [ ] **Step 1: Write the failing test for UniversalViewerDialog**

```python
# tests/test_universal_viewer_dialog.py
import pytest
from atbcmder.ui.universal_viewer.dialog import UniversalViewerDialog

def test_universal_viewer_dialog_navigation_and_keys(tmp_path, qtbot):
    f1 = tmp_path / "file1.txt"
    f2 = tmp_path / "file2.txt"
    f1.write_text("Hello file 1")
    f2.write_text("Hello file 2")
    
    dlg = UniversalViewerDialog(str(f1), file_list=[str(f1), str(f2)])
    qtbot.addWidget(dlg)
    dlg.show()
    
    assert "file1.txt" in dlg.windowTitle()
    
    # Navigate next
    dlg.navigate_next_file()
    assert "file2.txt" in dlg.windowTitle()
    
    # Navigate prev
    dlg.navigate_prev_file()
    assert "file1.txt" in dlg.windowTitle()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBDoubleCMD python -m pytest tests/test_universal_viewer_dialog.py -v`

- [ ] **Step 3: Implement Toolbar, Navigator, and Actions in UniversalViewerDialog**

Update `src/atbcmder/ui/universal_viewer/dialog.py` and `src/atbcmder/ui/main_window.py` (passing current file panel entry list when opening viewer).

- [ ] **Step 4: Run all viewer tests to verify everything passes**

Run: `PYTHONPATH=src conda run -n ATBDoubleCMD python -m pytest tests/test_viewer_*.py tests/test_universal_viewer_*.py -v`
Expected: ALL PASS

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/ui/universal_viewer/dialog.py src/atbcmder/ui/main_window.py tests/test_universal_viewer_dialog.py
git commit -m "feat(viewer): integrate viewer toolbar, shortcuts, and file navigation"
```

---

## Verification Plan

### Automated Tests
- Run all new unit & integration tests:
  ```bash
  PYTHONPATH=src conda run -n ATBDoubleCMD python -m pytest tests/test_viewer_code_widget.py tests/test_viewer_highlighter.py tests/test_viewer_search_bar.py tests/test_viewer_status_bar.py tests/test_viewer_tail_and_navigator.py tests/test_universal_viewer_text.py tests/test_universal_viewer_dialog.py -v
  ```
- Run the full test suite to ensure zero regressions:
  ```bash
  PYTHONPATH=src conda run -n ATBDoubleCMD python -m pytest tests/
  ```

### Manual Verification
- Launch ATBCmder: `PYTHONPATH=src conda run -n ATBDoubleCMD python -m atbcmder.main`
- Highlight a Python/Text/Log file and press `F3`:
  - Check left line numbers (Alt+L toggle).
  - Press `Ctrl+F`, type query, verify match count (e.g. `2/5`), press `F3` / `Shift+F3` to jump.
  - Press `Alt+W` to toggle word wrap.
  - Click encoding dropdown on status bar, switch to `GB18030` or `UTF-8`.
  - Press `N` and `P` to cycle through files in folder.
  - Press `F5` to toggle Tail mode on a log file, append text from terminal, verify automatic tail update.
  - Press `Esc` to close search bar first, and close viewer on next `Esc`.
