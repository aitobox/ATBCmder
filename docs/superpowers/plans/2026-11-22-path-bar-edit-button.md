# Path Bar "Enter Full Path and Go" Button Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add an "Enter Full Path and Go" (`btn_edit_path`) button immediately to the left of `btn_up` on both left and right file panels that switches `MacBreadcrumbBar` into inline text-input mode with path normalization, local file parent+focus navigation, Option A error retention (red border + status message), `cm_EditPath` (`Ctrl+Shift+G` / `⌘⇧G`) command wiring, and full i18n.

**Architecture:** Place `btn_edit_path` as the first button in `FilePanel`'s navigation button group so it inherits cross-theme placement (`_navigation_row` in `stylish`, `drive_layout` in classic/other themes), icon refresh, and `retranslate_ui`, while keeping `MacBreadcrumbBar` as a pure UI view managing breadcrumbs ↔ `BreadcrumbLineEdit`, error styling, and toggle-buddy focus coordination. `FilePanel` handles path normalization, off-GUI-thread local target classification via `BackgroundCall`, navigation/error state, and locked-tab handling.

**Tech Stack:** Python 3.12+, PySide6 (Qt6), pytest + pytest-qt (`qtbot`), GNU gettext (`scripts.sync_catalogs`), ruff.

**Spec:** `docs/superpowers/specs/2026-11-22-path-bar-edit-button-design.md`

## Global Constraints

- Keep `FilePanel.path_edit` hidden across all themes (`panel.path_edit.isHidden()` is `True`) and keep `focusPolicy() != Qt.FocusPolicy.NoFocus`.
- Keep `btn_up.width() >= 28` and `breadcrumb_bar` visible across themes; in `stylish` theme with panel width `< 560px`, keep both `btn_edit_path` and `btn_up` visible while collapsing `btn_home..btn_equal` into `btn_navigation`.
- Never run synchronous filesystem `stat`/`isdir`/`isfile` calls on the GUI thread during path submission; use `BackgroundCall` off-thread classification with a monotonic token to ignore stale results.
- Never discard user input on invalid path or load failure (Option A: keep `_line_edit` open, show red error border, show status bar error, clear error border on `textEdited`).
- Wrap 100% of new UI strings in `tr()` / `safe_tr()`, wire `retranslate_ui()`, use `enhance_tooltip_with_dual_shortcuts()`, and sync catalogs with `PYTHONPATH=src:. conda run -n ATBCmder python -m scripts.sync_catalogs`.
- Test commands always run under `QT_QPA_PLATFORM=offscreen PYTHONPATH=src conda run -n ATBCmder python -m pytest ...` and pass `conda run -n ATBCmder ruff check src`.

## Review Focus

1. Right-clicking the path input to choose "Paste" (`Qt.FocusReason.PopupFocusReason`) or switching apps via `⌘Tab` to copy a path (`Qt.FocusReason.ActiveWindowFocusReason`) must keep edit mode open, while clicking another in-app widget (`MouseFocusReason` / `OtherFocusReason`) cancels edit mode without stealing focus. *(Pinned in Task 2)*
2. Pressing `Esc` or switching tabs while an async `BackgroundCall` local-path check is still in flight must discard the stale result (via monotonic `_path_submit_token`) so it neither navigates the new tab nor paints a stale error border. *(Pinned in Task 3)*
3. Pasting paths with matching outer single/double quotes (including spaces inside), mismatched quotes (e.g. `"/unclosed`), or trailing slashes must strip at most one matching outer quote pair, preserve spaces and mismatched quotes verbatim, and normalize trailing slashes. *(Pinned in Task 1)*
4. Submitting the path of a local file located in the *already-open* directory must immediately focus/scroll to that file and exit edit mode without hanging on a `path_changed` signal that will never fire. *(Pinned in Task 3)*
5. Submitting a failing `vfs://` URI must keep edit mode open with red error border (Option A), whereas submitting a valid directory in a `LOCK_DIRS_IN_NEW_TAB` or `LOCK_NO_NAVIGATION` locked tab must exit edit mode cleanly on the original panel. *(Pinned in Task 3)*

---

## File Structure

- `src/atbcmder/utils/path_utils.py` (modify) — add pure `normalize_entered_path(raw: str, base_dir: str = "") -> str`.
- `src/atbcmder/ui/icons.py` (modify) — add monochrome vector `"edit_path"` / `"pencil"` glyph in `get_symbol_icon()`.
- `src/atbcmder/ui/breadcrumb_bar.py` (modify) — update `BreadcrumbLineEdit` focus-out reasons & toggle-buddy handling; add `path_submitted` / `edit_cancelled_by_escape`, `is_editing`, `has_input_error`, `set_toggle_buddy`, `consume_buddy_cancel`, `set_input_error`, `textEdited` error clear, `disable_edit_mode` relayout, and `_on_theme_changed` line-edit style refresh to `MacBreadcrumbBar`.
- `src/atbcmder/ui/file_panel.py` (modify) — add `btn_edit_path` before `btn_up`, cross-theme & compact `< 560px` layout, `start_edit_path` / `cancel_edit_path` / `toggle_edit_path`, async `_classify_local_path` via `BackgroundCall`, file parent+focus navigation, Option A error feedback on missing/invalid/`load_error`, locked-tab handling, and `retranslate_ui` updates.
- `src/atbcmder/core/commands/panel_commands.py` (modify) — register `cm_EditPath` (`['Ctrl+Shift+G']`).
- `src/atbcmder/ui/tooltip_registry.py` (modify) — add `"cm_EditPath"` `TooltipData`.
- `src/atbcmder/ui/main_window_panel_commands.py` (modify) — update `cmd_EditPath()` to call `active_panel.start_edit_path()` with fallback to `path_edit`.
- `src/atbcmder/ui/main_window_menus.py` (modify) — add `act_edit_path` action before `act_parent` in Commands menu.
- `src/atbcmder/ui/options/page_hotkeys.py` (modify) — add `"cm_EditPath"` display label.
- `src/atbcmder/locale/` (modify) — regenerate `atbcmder.pot`, fill idiomatic `zh_CN`/`zh_TW` translations, compile `.mo` catalogs.
- `tests/test_path_bar_edit_button.py` (create) — unit and QtBot integration test suite covering all 5 tasks and all 5 Review Focus items.

---

### Task 1: Path Input Normalization Helper & `edit_path` Vector Icon

**Files:**
- Modify: `src/atbcmder/utils/path_utils.py:170-185`
- Modify: `src/atbcmder/ui/icons.py:225-251`
- Test: `tests/test_path_bar_edit_button.py`

**Interfaces:**
- Consumes: `expand_path(path: str) -> str` (`src/atbcmder/utils/path_utils.py:138`), `real_home() -> str` (`src/atbcmder/utils/path_utils.py:43`), `get_symbol_icon(name: str, size: int = 32, color: QColor | str | None = None) -> QIcon` (`src/atbcmder/ui/icons.py:34`)
- Produces:
  - `normalize_entered_path(raw: str, base_dir: str = "") -> str`
  - `get_symbol_icon("edit_path", size=32)` and alias `"pencil"`

- [ ] **Step 1: Write the failing tests**

Create `tests/test_path_bar_edit_button.py` with tests covering quote/whitespace stripping, mismatched quotes, scheme preservation, env/`~` expansion, relative paths, and vector icon rendering:

```python
import os
from PySide6.QtGui import QColor

from atbcmder.ui.icons import clear_symbol_icon_cache, get_symbol_icon
from atbcmder.utils.path_utils import normalize_entered_path, real_home


def test_normalize_entered_path_quotes_whitespace_and_schemes(monkeypatch, tmp_path):
    assert normalize_entered_path("") == ""
    assert normalize_entered_path("   \t\n  ") == ""

    assert normalize_entered_path('"/tmp/my dir/"') == os.path.normpath("/tmp/my dir/")
    assert normalize_entered_path("  '/tmp/a dir/'  ") == os.path.normpath("/tmp/a dir/")
    assert normalize_entered_path('"/unclosed') == '"/unclosed'
    assert normalize_entered_path("'/unclosed", base_dir=str(tmp_path)) == "'/unclosed"

    assert normalize_entered_path("vfs://sftp/host/dir/") == "vfs://sftp/host/dir/"
    assert normalize_entered_path("  'vfs://conn/a b'  ") == "vfs://conn/a b"
    assert normalize_entered_path("search://query") == "search://query"

    assert normalize_entered_path("~/Downloads") == os.path.join(real_home(), "Downloads")

    monkeypatch.setenv("TEST_PATH_VAR", str(tmp_path))
    assert normalize_entered_path("$TEST_PATH_VAR/sub/") == str(tmp_path / "sub")
    assert normalize_entered_path("%TEST_PATH_VAR%/sub") == str(tmp_path / "sub")

    assert normalize_entered_path("sub/child/", base_dir=str(tmp_path)) == str(tmp_path / "sub" / "child")
    assert normalize_entered_path("sub", base_dir="vfs://conn/root") == "sub"


def test_edit_path_symbol_icon_renders_non_null(qapp):
    clear_symbol_icon_cache()
    for name in ("edit_path", "pencil"):
        light_icon = get_symbol_icon(name, size=32, color=QColor("#2C2C2E"))
        dark_icon = get_symbol_icon(name, size=32, color=QColor("#E5E5EA"))
        assert not light_icon.isNull()
        assert not dark_icon.isNull()
        assert not light_icon.pixmap(18, 18).toImage().isNull()
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `QT_QPA_PLATFORM=offscreen PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_path_bar_edit_button.py -v`
Expected: FAIL with `ImportError: cannot import name 'normalize_entered_path'` (and if icon test runs alone, fallback square would differ once we verify `"edit_path"` branch exists).

- [ ] **Step 3: Implement `normalize_entered_path` in `src/atbcmder/utils/path_utils.py` and `"edit_path"` icon in `src/atbcmder/ui/icons.py`**

In `src/atbcmder/utils/path_utils.py`, add `normalize_entered_path(raw: str, base_dir: str = "") -> str`:
1. Strip leading/trailing whitespace; return `""` if empty.
2. If `len(cleaned) >= 2 and cleaned[0] == cleaned[-1] and cleaned[0] in ('"', "'")`, strip that single outer matching quote pair and `.strip()` again; return `""` if empty. (Do NOT strip mismatched single/double quotes.)
3. If `cleaned.startswith(("vfs://", "search://"))`, return `cleaned` verbatim without running local `os.path.normpath`.
4. Otherwise call `expanded = expand_path(cleaned)`.
5. If `base_dir` is provided and not `base_dir.startswith(("vfs://", "search://"))`, and `expanded` does not start with `'/'`, `'\\'`, `'"'`, `"'"`, or a Windows drive prefix (`len(expanded) >= 2 and expanded[1] == ":" and expanded[0].isalpha()`), join `os.path.join(base_dir, expanded)` when `not os.path.isabs(expanded)`.
6. Return `expanded` as-is if it still carries an unmatched leading quote (`'"'` or `"'"`), otherwise return `os.path.normpath(expanded)`.

In `src/atbcmder/ui/icons.py`, add `elif name in ("edit_path", "pencil"):` before the `else:` fallback in `get_symbol_icon()`:
- Draw a crisp monochrome angled pencil + underline prompt stroke with `pen.setWidthF(max(1.8, s * 0.085))`, matching `home`/`star`/`history` line weight and `Qt.BrushStyle.NoBrush`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `QT_QPA_PLATFORM=offscreen PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_path_bar_edit_button.py -v`
Expected: PASS (`2 passed`).

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/utils/path_utils.py src/atbcmder/ui/icons.py tests/test_path_bar_edit_button.py
git commit -m "feat(path-bar): add entered path normalizer and edit_path vector icon"
```

---

### Task 2: `MacBreadcrumbBar` Edit-Mode Signals, Error Border & Toggle-Buddy Focus Handling

**Files:**
- Modify: `src/atbcmder/ui/breadcrumb_bar.py:131-145,983-1291`
- Test: `tests/test_path_bar_edit_button.py`

**Interfaces:**
- Consumes: `ThemeManager.instance()` (`src/atbcmder/core/theme_manager.py`)
- Produces on `MacBreadcrumbBar`:
  - `path_submitted = Signal(str)` (keep `path_selected = Signal(str)` intact for breadcrumb segment/chevron clicks)
  - `edit_cancelled_by_escape = Signal()`
  - `is_editing` (`@property -> bool`)
  - `has_input_error` (`@property -> bool`)
  - `set_toggle_buddy(widget: QWidget | None) -> None`
  - `consume_buddy_cancel() -> bool`
  - `enable_edit_mode() -> None`
  - `disable_edit_mode() -> None`
  - `set_input_error(has_error: bool, message: str = "") -> None`

- [ ] **Step 1: Write the failing tests**

Append tests to `tests/test_path_bar_edit_button.py` covering Enter keeping edit mode open, red error border + `textEdited` clear, `PopupFocusReason`/`ActiveWindowFocusReason` preservation vs widget click cancel, `Esc` cancel, and theme switch style refresh:

```python
from PySide6.QtCore import Qt
from PySide6.QtGui import QFocusEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QPushButton, QToolButton, QVBoxLayout, QWidget

from atbcmder.core.theme_manager import ThemeManager
from atbcmder.ui.breadcrumb_bar import MacBreadcrumbBar


def test_breadcrumb_edit_mode_submit_stays_open_and_error_clears_on_edit(qtbot):
    bar = MacBreadcrumbBar("/tmp")
    qtbot.addWidget(bar)
    bar.show()

    submitted = []
    selected = []
    bar.path_submitted.connect(submitted.append)
    bar.path_selected.connect(selected.append)

    bar.enable_edit_mode()
    assert bar.is_editing is True
    assert bar._line_edit.selectedText() == "/tmp"

    bar._line_edit.setText("/nonexistent/path")
    QTest.keyClick(bar._line_edit, Qt.Key.Key_Return)

    assert submitted == ["/nonexistent/path"]
    assert selected == []
    assert bar.is_editing is True

    bar.set_input_error(True, "Path does not exist")
    assert bar.has_input_error is True
    assert bar.is_editing is True
    assert "#FF" in bar._line_edit.styleSheet()

    QTest.keyClick(bar._line_edit, Qt.Key.Key_A)
    assert bar.has_input_error is False
    assert "#FF" not in bar._line_edit.styleSheet()


def test_breadcrumb_focus_out_preserves_popup_and_window_switch_cancels_on_widget_click(qtbot):
    host = QWidget()
    layout = QVBoxLayout(host)
    bar = MacBreadcrumbBar("/tmp", host)
    other = QPushButton("Other", host)
    buddy = QToolButton(host)
    layout.addWidget(bar)
    layout.addWidget(other)
    layout.addWidget(buddy)
    qtbot.addWidget(host)
    host.show()

    bar.set_toggle_buddy(buddy)
    bar.enable_edit_mode()
    assert bar.is_editing is True

    bar._line_edit.focusOutEvent(QFocusEvent(QFocusEvent.Type.FocusOut, Qt.FocusReason.PopupFocusReason))
    assert bar.is_editing is True

    bar._line_edit.focusOutEvent(QFocusEvent(QFocusEvent.Type.FocusOut, Qt.FocusReason.ActiveWindowFocusReason))
    assert bar.is_editing is True

    other.setFocus()
    bar._line_edit.focusOutEvent(QFocusEvent(QFocusEvent.Type.FocusOut, Qt.FocusReason.MouseFocusReason))
    qtbot.waitUntil(lambda: not bar.is_editing)
    assert bar.consume_buddy_cancel() is False


def test_breadcrumb_escape_cancels_and_emits_escape_signal(qtbot):
    bar = MacBreadcrumbBar("/tmp")
    qtbot.addWidget(bar)
    bar.show()

    esc_calls = []
    bar.edit_cancelled_by_escape.connect(lambda: esc_calls.append(True))
    bar.enable_edit_mode()
    QTest.keyClick(bar._line_edit, Qt.Key.Key_Escape)

    assert esc_calls == [True]
    assert bar.is_editing is False


def test_breadcrumb_theme_switch_refreshes_line_edit_error_style(qtbot):
    ThemeManager.instance().apply("stylish")
    bar = MacBreadcrumbBar("/tmp")
    qtbot.addWidget(bar)
    bar.show()
    bar.enable_edit_mode()
    bar.set_input_error(True, "Missing")
    assert "#FF3B30" in bar._line_edit.styleSheet() or "#FF453A" in bar._line_edit.styleSheet()

    ThemeManager.instance().apply("classic")
    assert bar.has_input_error is True
    assert "#FF" in bar._line_edit.styleSheet()
    bar.disable_edit_mode()
    assert "#FF" not in bar._line_edit.styleSheet()
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `QT_QPA_PLATFORM=offscreen PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_path_bar_edit_button.py -v`
Expected: FAIL with `AttributeError: 'MacBreadcrumbBar' object has no attribute 'path_submitted'` (and `is_editing`, `set_input_error`, `set_toggle_buddy`).

- [ ] **Step 3: Implement `BreadcrumbLineEdit` and `MacBreadcrumbBar` changes in `src/atbcmder/ui/breadcrumb_bar.py`**

Implement cleanly without breaking any existing `MacBreadcrumbBar` callers (`tests/test_breadcrumb_bar.py`, `tests/test_panel_header_layout.py`):
1. On `BreadcrumbLineEdit`:
   - Add signals `escape_pressed = Signal()` and `buddy_focus_out = Signal()`, plus `self._toggle_buddy: QWidget | None = None` and `set_toggle_buddy(self, widget: QWidget | None) -> None`.
   - In `keyPressEvent`: on `Qt.Key.Key_Escape`, emit `self.escape_pressed.emit()`, accept event, and return (do NOT double-emit `editing_cancelled` on Escape).
   - In `focusOutEvent(self, event)`: call `super().focusOutEvent(event)`. If `event.reason() in (Qt.FocusReason.PopupFocusReason, Qt.FocusReason.ActiveWindowFocusReason)`: return without cancelling. Otherwise check whether `self._toggle_buddy is not None` and (`QApplication.focusWidget() is self._toggle_buddy` or (hasattr(self._toggle_buddy, "isDown") and self._toggle_buddy.isDown())): if true, emit `self.buddy_focus_out.emit()`. Then emit `self.editing_cancelled.emit()`.
2. On `MacBreadcrumbBar`:
   - Add signals `path_submitted = Signal(str)` and `edit_cancelled_by_escape = Signal()`.
   - Track `self._has_input_error: bool = False`, `self._toggle_buddy: QWidget | None = None`, `self._buddy_cancelled: bool = False`.
   - Connect `self._line_edit.escape_pressed.connect(self._on_line_edit_escape)` and `self._line_edit.buddy_focus_out.connect(self._on_buddy_focus_out)` and `self._line_edit.textEdited.connect(self._on_line_edit_text_edited)`.
   - Implement `@property def is_editing(self) -> bool`, `@property def has_input_error(self) -> bool`.
   - Implement `set_toggle_buddy(self, widget: QWidget | None) -> None`, `_on_buddy_focus_out(self) -> None`, `_clear_buddy_cancel(self) -> None`, `consume_buddy_cancel(self) -> bool`. Connect `widget.released` (if present, e.g. `QAbstractButton`) with `Qt.ConnectionType.UniqueConnection` or explicit disconnect/connect so clicking & releasing outside or after cancel resets `_buddy_cancelled` via `QTimer.singleShot(0, self._clear_buddy_cancel)`.
   - Implement `_apply_line_edit_style(self) -> None` using `ThemeManager.instance()`:
     - When `self._has_input_error` is `True`: apply red error border QSS (`#FF453A` when `is_dark()`, else `#FF3B30`) with `2px solid` border and clean `4px`/`6px` radius.
     - When `self._has_input_error` is `False`: `""` when `theme == "stylish"`, otherwise the existing `#3498DB` QLineEdit QSS.
     - Call `_apply_line_edit_style()` in `__init__`, `set_input_error()`, and `_on_theme_changed()`.
   - Update `enable_edit_mode(self) -> None`: clear any previous error via `self.set_input_error(False)`, set text to `self._current_path`, switch `_stack` to `_line_edit`, `selectAll()`, `setFocus()`.
   - Update `disable_edit_mode(self) -> None`: clear error via `self.set_input_error(False)`, switch `_stack` to `_container`, and call `self._relayout_for_width(self._container.width() or self.width() or 800)`.
   - Add `set_input_error(self, has_error: bool, message: str = "") -> None`: update `_has_input_error`, set `_line_edit.setProperty("pathError", has_error)`, call `_apply_line_edit_style()`, set `_line_edit.setToolTip(message if has_error else "")`, and when `has_error` is `True` ensure `_stack.setCurrentWidget(self._line_edit)` and `_line_edit.setFocus()` without overwriting its text.
   - `_on_line_edit_text_edited(self, _text: str) -> None`: if `self._has_input_error`, call `self.set_input_error(False)`.
   - `_on_line_edit_return(self) -> None`: emit `self.path_submitted.emit(self._line_edit.text())` without disabling edit mode.
   - `_on_line_edit_escape(self) -> None`: call `self.disable_edit_mode()` and emit `self.edit_cancelled_by_escape.emit()`.

- [ ] **Step 4: Run tests to verify Task 2 and existing breadcrumb tests pass**

Run: `QT_QPA_PLATFORM=offscreen PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_path_bar_edit_button.py tests/test_breadcrumb_bar.py tests/test_panel_header_layout.py -v`
Expected: PASS (all new and existing tests pass).

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/ui/breadcrumb_bar.py tests/test_path_bar_edit_button.py
git commit -m "feat(path-bar): support Option A error state and focus coordination in MacBreadcrumbBar"
```

---

### Task 3: `FilePanel` `btn_edit_path`, Cross-Theme Layout, Toggle & Async Option-A Submission

**Files:**
- Modify: `src/atbcmder/ui/file_panel.py:159-217,293-415,658-685,1363-1372,1435-1452,1570-1669,1673-1765`
- Test: `tests/test_path_bar_edit_button.py`

**Interfaces:**
- Consumes:
  - `normalize_entered_path(raw: str, base_dir: str = "") -> str` (Task 1)
  - `get_symbol_icon("edit_path", size=32)` (Task 1)
  - `BackgroundCall(fn, parent=self)` (`src/atbcmder/core/background_call.py`)
  - `MacBreadcrumbBar` methods/signals from Task 2 (`is_editing`, `set_toggle_buddy`, `consume_buddy_cancel`, `path_submitted`, `edit_cancelled_by_escape`, `enable_edit_mode`, `disable_edit_mode`, `set_input_error`)
- Produces on `FilePanel`:
  - `btn_edit_path: QToolButton` (placed immediately before `btn_up`)
  - `start_edit_path() -> None`
  - `cancel_edit_path(*, restore_focus: bool = False) -> None`
  - `toggle_edit_path() -> None`

- [ ] **Step 1: Write the failing tests**

Append tests to `tests/test_path_bar_edit_button.py` covering cross-theme button position (`btn_edit_path` left of `btn_up`), narrow panel (`500px`) visibility, `path_edit.isHidden()`, click-toggle without reopen race, quoted directory jump, file path jump in other dir & same dir (Review Focus #4), Option A error retention & recovery, stale `BackgroundCall` cancellation on Escape / tab switch (Review Focus #2), and `vfs://` error vs locked tabs (`LOCK_DIRS_IN_NEW_TAB`, `LOCK_NO_NAVIGATION`) (Review Focus #5):

```python
import time
from atbcmder.core.tab_lock import LOCK_DIRS_IN_NEW_TAB, LOCK_NO_NAVIGATION
from atbcmder.ui.file_panel import FilePanel


def test_btn_edit_path_position_and_compact_visibility_across_themes(qtbot, tmp_path):
    for theme in ("stylish", "classic"):
        ThemeManager.instance().apply(theme)
        panel = FilePanel(str(tmp_path))
        qtbot.addWidget(panel)
        panel.resize(800, 600)
        panel.show()
        qtbot.waitUntil(lambda: not panel.current_model().is_loading)

        assert panel.path_edit.isHidden() is True
        assert panel.btn_edit_path.width() == 28
        assert panel.btn_edit_path.height() == 28

        if theme == "stylish":
            nav_layout = panel._navigation_row.layout()
            idx_edit = nav_layout.indexOf(panel.btn_edit_path)
            idx_up = nav_layout.indexOf(panel.btn_up)
            assert idx_edit >= 0 and idx_up == idx_edit + 1

            panel.resize(500, 600)
            qtbot.wait(20)
            assert panel.btn_edit_path.isVisible() is True
            assert panel.btn_up.isVisible() is True
            assert panel.btn_home.isVisible() is False
        else:
            drive_layout = panel.drive_layout
            idx_edit = drive_layout.indexOf(panel.btn_edit_path)
            idx_up = drive_layout.indexOf(panel.btn_up)
            assert idx_edit >= 0 and idx_up == idx_edit + 1
            assert panel.btn_edit_path.isVisible() is True

    ThemeManager.instance().apply("stylish")


def test_btn_edit_path_toggle_click_and_mouse_click_no_reopen_race(qtbot, tmp_path):
    panel = FilePanel(str(tmp_path))
    qtbot.addWidget(panel)
    panel.resize(800, 600)
    panel.show()
    qtbot.waitUntil(lambda: not panel.current_model().is_loading)

    QTest.mouseClick(panel.btn_edit_path, Qt.MouseButton.LeftButton)
    assert panel.breadcrumb_bar.is_editing is True

    # Simulate clicking btn_edit_path again while line_edit has focus
    panel.btn_edit_path.setFocus()
    panel.breadcrumb_bar._line_edit.focusOutEvent(
        QFocusEvent(QFocusEvent.Type.FocusOut, Qt.FocusReason.MouseFocusReason)
    )
    QTest.mouseClick(panel.btn_edit_path, Qt.MouseButton.LeftButton)
    assert panel.breadcrumb_bar.is_editing is False


def test_submit_quoted_directory_navigates_and_exits_edit_mode(qtbot, tmp_path):
    target = tmp_path / "target dir"
    target.mkdir()
    panel = FilePanel(str(tmp_path))
    qtbot.addWidget(panel)
    panel.show()
    qtbot.waitUntil(lambda: not panel.current_model().is_loading)

    panel.start_edit_path()
    panel.breadcrumb_bar._line_edit.setText(f'  "{target}/"  ')
    QTest.keyClick(panel.breadcrumb_bar._line_edit, Qt.Key.Key_Return)

    qtbot.waitUntil(lambda: panel.current_model().current_path == str(target) and not panel.current_model().is_loading)
    assert panel.breadcrumb_bar.is_editing is False


def test_submit_file_path_in_other_dir_jumps_and_focuses_file(qtbot, tmp_path):
    sub = tmp_path / "sub"
    sub.mkdir()
    target_file = sub / "hello.txt"
    target_file.write_text("hi")

    panel = FilePanel(str(tmp_path))
    qtbot.addWidget(panel)
    panel.show()
    qtbot.waitUntil(lambda: not panel.current_model().is_loading)

    panel.start_edit_path()
    panel.breadcrumb_bar._line_edit.setText(str(target_file))
    QTest.keyClick(panel.breadcrumb_bar._line_edit, Qt.Key.Key_Return)

    qtbot.waitUntil(lambda: panel.current_model().current_path == str(sub) and not panel.current_model().is_loading)
    assert panel.breadcrumb_bar.is_editing is False
    active = panel.current_model().get_active_entry()
    assert active is not None and active.name == "hello.txt"


def test_submit_file_path_in_same_dir_focuses_file_and_exits_edit_mode(qtbot, tmp_path):
    target_file = tmp_path / "already_here.txt"
    target_file.write_text("hi")

    panel = FilePanel(str(tmp_path))
    qtbot.addWidget(panel)
    panel.show()
    qtbot.waitUntil(lambda: not panel.current_model().is_loading)

    panel.start_edit_path()
    panel.breadcrumb_bar._line_edit.setText(str(target_file))
    QTest.keyClick(panel.breadcrumb_bar._line_edit, Qt.Key.Key_Return)

    qtbot.waitUntil(lambda: not panel.breadcrumb_bar.is_editing)
    idx = panel.current_view().currentIndex()
    assert panel.current_model().get_entry(idx.row()).name == "already_here.txt"


def test_submit_missing_path_keeps_edit_open_with_red_error_and_recovers(qtbot, tmp_path):
    missing = str(tmp_path / "does-not-exist")
    panel = FilePanel(str(tmp_path))
    qtbot.addWidget(panel)
    panel.show()
    qtbot.waitUntil(lambda: not panel.current_model().is_loading)

    panel.start_edit_path()
    panel.breadcrumb_bar._line_edit.setText(missing)
    QTest.keyClick(panel.breadcrumb_bar._line_edit, Qt.Key.Key_Return)

    qtbot.waitUntil(lambda: panel.breadcrumb_bar.has_input_error)
    assert panel.breadcrumb_bar.is_editing is True
    assert panel.breadcrumb_bar._line_edit.text() == missing
    assert not panel.status_notify_label.isHidden()

    # Fixing input clears error and succeeds
    panel.breadcrumb_bar._line_edit.setText(str(tmp_path))
    QTest.keyClick(panel.breadcrumb_bar._line_edit, Qt.Key.Key_Return)
    qtbot.waitUntil(lambda: not panel.breadcrumb_bar.is_editing)


def test_stale_async_classification_ignored_after_escape_or_tab_switch(qtbot, tmp_path, monkeypatch):
    import atbcmder.ui.file_panel as fp_mod

    other = tmp_path / "other"
    other.mkdir()
    panel = FilePanel(str(tmp_path))
    qtbot.addWidget(panel)
    panel.add_tab(str(other))
    panel.tab_widget.setCurrentIndex(0)
    panel.show()
    qtbot.waitUntil(lambda: not panel.current_model().is_loading)

    def slow_classify(path):
        time.sleep(0.25)
        return ("missing", path)

    monkeypatch.setattr(fp_mod, "_classify_local_path", slow_classify)

    panel.start_edit_path()
    panel.breadcrumb_bar._line_edit.setText(str(tmp_path / "slow-missing"))
    QTest.keyClick(panel.breadcrumb_bar._line_edit, Qt.Key.Key_Return)

    # Switch tab immediately before slow_classify completes
    panel.tab_widget.setCurrentIndex(1)
    qtbot.wait(350)
    assert panel.breadcrumb_bar.has_input_error is False
    assert panel.breadcrumb_bar.is_editing is False
    assert panel.current_model().current_path == str(other)


def test_submit_vfs_failure_keeps_edit_open_with_error(qtbot, tmp_path):
    panel = FilePanel(str(tmp_path))
    qtbot.addWidget(panel)
    panel.show()
    qtbot.waitUntil(lambda: not panel.current_model().is_loading)

    panel.start_edit_path()
    panel.breadcrumb_bar._line_edit.setText("vfs:///nonexistent/archive.zip")
    QTest.keyClick(panel.breadcrumb_bar._line_edit, Qt.Key.Key_Return)

    qtbot.waitUntil(lambda: panel.breadcrumb_bar.has_input_error)
    assert panel.breadcrumb_bar.is_editing is True
    assert panel.breadcrumb_bar._line_edit.text() == "vfs:///nonexistent/archive.zip"


def test_submit_path_on_locked_tabs_exits_edit_mode_cleanly(qtbot, tmp_path):
    target = tmp_path / "dest"
    target.mkdir()

    panel = FilePanel(str(tmp_path))
    qtbot.addWidget(panel)
    panel.show()
    qtbot.waitUntil(lambda: not panel.current_model().is_loading)

    panel.set_tab_lock_mode(0, LOCK_DIRS_IN_NEW_TAB)
    panel.start_edit_path()
    panel.breadcrumb_bar._line_edit.setText(str(target))
    QTest.keyClick(panel.breadcrumb_bar._line_edit, Qt.Key.Key_Return)
    qtbot.waitUntil(lambda: len(panel.tabs) == 2 and not panel.breadcrumb_bar.is_editing)

    panel.tab_widget.setCurrentIndex(0)
    panel.set_tab_lock_mode(0, LOCK_NO_NAVIGATION)
    panel.start_edit_path()
    panel.breadcrumb_bar._line_edit.setText(str(target))
    QTest.keyClick(panel.breadcrumb_bar._line_edit, Qt.Key.Key_Return)
    qtbot.waitUntil(lambda: not panel.breadcrumb_bar.is_editing)
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `QT_QPA_PLATFORM=offscreen PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_path_bar_edit_button.py -v`
Expected: FAIL with `AttributeError: 'FilePanel' object has no attribute 'btn_edit_path'`.

- [ ] **Step 3: Implement `FilePanel` integration in `src/atbcmder/ui/file_panel.py`**

Implement the exact behavior from the spec and interfaces:
1. Add module-level helper `_classify_local_path(target: str) -> tuple[str, str]`:
   - `if os.path.isdir(target): return ("dir", target)`
   - `if os.path.isfile(target): return ("file", target)`
   - `try: os.stat(target)` catching `PermissionError` → `("permission", target)` and `OSError` → `("missing", target)`; if `stat` succeeds (e.g., special file/broken link edge), treat non-dir as `("missing", target)`.
2. In `FilePanel.__init__`:
   - Initialize `self._path_submit_token: int = 0`, `self._pending_path_submit_tab: FilePanelTab | None = None`, `self._path_classify_calls: list[BackgroundCall] = []`.
   - Connect `self.breadcrumb_bar.path_submitted.connect(self._on_breadcrumb_path_submitted)` and `self.breadcrumb_bar.edit_cancelled_by_escape.connect(self._on_breadcrumb_edit_cancelled_by_escape)`.
   - Create `self.btn_edit_path = QToolButton(self)` (`objectName="BtnEditPath"`, `get_symbol_icon("edit_path", size=32)`, iconSize `QSize(18, 18)`, fixedSize `28, 28`, `StrongFocus`, tooltip with `enhance_tooltip_with_dual_shortcuts(...)`, clicked → `self.toggle_edit_path`) immediately **before** `self.btn_up` in `drive_layout`, add `self.btn_edit_path` to the `autoRaise` / `PointingHandCursor` loop, and call `self.breadcrumb_bar.set_toggle_buddy(self.btn_edit_path)`.
3. In `_apply_header_layout`, `_update_header_compactness`, `_update_theme_style`, and `retranslate_ui`:
   - Put `self.btn_edit_path` first (immediately left of `self.btn_up`) in `buttons`.
   - Keep `self.btn_edit_path` visible alongside `self.btn_up` in `_update_header_compactness()` (only hide `btn_home, btn_root, btn_hotlist, btn_history, btn_equal` when `width < 560`).
   - Refresh `self.btn_edit_path.setIcon(get_symbol_icon("edit_path", size=32))` in `_update_theme_style()`.
   - Include `(self.btn_edit_path, "cm_EditPath")` in `retranslate_ui()` `commands` (fallback `tr("Enter Full Path and Go")`) and update `btn_edit_path.setToolTip(enhance_tooltip_with_dual_shortcuts(tr("Enter Full Path and Go.\n\nShortcut: Ctrl+Shift+G\nPaste or type a full path and press Enter to jump.")))`.
4. Add `start_edit_path(self) -> None`, `cancel_edit_path(self, *, restore_focus: bool = False) -> None`, `toggle_edit_path(self) -> None`, `_on_breadcrumb_edit_cancelled_by_escape(self) -> None`:
   - `toggle_edit_path`: if `self.breadcrumb_bar.consume_buddy_cancel()` or `self.breadcrumb_bar.is_editing`, call `self.cancel_edit_path(restore_focus=True)`; else `self.start_edit_path()`.
   - `start_edit_path`: call `self.breadcrumb_bar.enable_edit_mode()`.
   - `cancel_edit_path`: bump `self._path_submit_token += 1`, clear `self._pending_path_submit_tab = None`, call `self.breadcrumb_bar.disable_edit_mode()`, and if `restore_focus` and `self.current_view()`, call `self.current_view().setFocus()`.
5. Implement `_on_breadcrumb_path_submitted(self, raw_text: str) -> None` and `_handle_classified_local_path(self, token: int, tab: FilePanelTab, kind: str, target: str) -> None`:
   - `model = self.current_model()`, `tab = self.current_tab()`; `base_dir = model.current_path if model else ""`; `target = normalize_entered_path(raw_text, base_dir=base_dir)`.
   - Empty `target` or no `tab`/`model`: `self.cancel_edit_path(restore_focus=True)`; return.
   - `target.startswith("search://")`: set Option A error `safe_tr("Unsupported path scheme: %s", target)`.
   - `target.startswith("vfs://")`: if `same_path(target, model.current_path)` → `cancel_edit_path(restore_focus=True)`; else `self._pending_path_submit_tab = tab`, `model.navigate_to(target)`.
   - Otherwise local path: bump `self._path_submit_token += 1`, `token = self._path_submit_token`, run `BackgroundCall(lambda p=target: _classify_local_path(p), parent=self)`, store in `self._path_classify_calls` until finished, call `start(grace_ms=150)`, either handle synchronously if `done` or wire `finished` signal to `_handle_classified_local_path` (guarding `token == self._path_submit_token and tab is self.current_tab()`).
   - In `_handle_classified_local_path`:
     - `"dir"` or `"permission"`: if `"dir"` and `same_path(target, model.current_path)` → `cancel_edit_path(restore_focus=True)`; else `self._pending_path_submit_tab = tab`, `model.navigate_to(target)`.
     - `"file"`: `parent_dir = os.path.dirname(target)`, `filename = os.path.basename(target)`. If `same_path(parent_dir, model.current_path)`: locate `idx = model.index_of_name(filename)`, select/scroll in `current_view()` if `idx >= 0`, and `cancel_edit_path(restore_focus=True)`. Else `self._pending_path_submit_tab = tab`, `model.request_focus(filename)`, `model.navigate_to(parent_dir)`.
     - `"missing"`: `msg = safe_tr("Path does not exist: %s", target)`, `self._pending_path_submit_tab = None`, `self.breadcrumb_bar.set_input_error(True, msg)`, `self.show_status_message(msg, timeout_ms=5000)`.
6. Wire lifecycle updates:
   - `_on_tab_path_changed`: when `sender == self.current_tab()`, if `self._pending_path_submit_tab is sender`, clear `_pending_path_submit_tab`, let `breadcrumb_bar.set_path(path)` exit edit mode, and return focus to `self.current_view()`.
   - `_on_load_error`: if `self._pending_path_submit_tab is self.current_tab()` and `self.breadcrumb_bar.is_editing`: clear `_pending_path_submit_tab` and call `self.breadcrumb_bar.set_input_error(True, msg)` (in both non-sandbox error branch and cancelled sandbox onboarding branch; if permission was granted and retry starts, re-arm or let `_on_tab_path_changed` exit). Note: if `navigate_to` caused a rollback (`model._nav_rollback` ran `path_changed.emit(old_path)` BEFORE `load_error.emit`), check `fs_model.py` ordering! In `fs_model.py:920-996`: for `_on_isdir_result(..., is_dir=False)`, `_rollback_navigation` emits `path_changed` ONLY when `old_path != self._path`, and for `load_error` in worker failure `_rollback_navigation` DOES emit `path_changed.emit(old_path)` BEFORE `load_error`! Therefore, in `_on_tab_path_changed`, ONLY clear `_pending_path_submit_tab` and exit edit mode if `not model.last_failed_path` OR when `path` is NOT a rollback — specifically, compare or check `model.last_failed_path`: better yet, track `self._pending_path_submit_target: str | None = None`, or only close edit mode in `_on_tab_path_changed` when `same_path(path, self._pending_path_submit_target)` (or for `vfs://` archives where resolved inner path starts with it, or check `getattr(sender.model, "_nav_rollback", None)` — wait: `sender.model._nav_rollback` is `None` during rollback!). **Exact clean guard**: store `self._pending_path_submit_target: str | None` alongside `_pending_path_submit_tab`; when `_on_tab_path_changed(path)` fires for `_pending_path_submit_tab`: if `path == old_path` from rollback (i.e. `not same_path(path, self._pending_path_submit_target)` AND `getattr(sender.model, "last_failed_path", "")` is non-empty after rollback — wait: `last_failed_path` is set at the start of `_rollback_navigation` right BEFORE `self.path_changed.emit(self._path)`!), verify in `fs_model.py:924,962` (`self.last_failed_path = failed_path` runs on line 924 BEFORE `self.path_changed.emit(self._path)` on line 962!). Still, `last_failed_path` stays non-empty from an earlier error unless cleared or compared against `_pending_path_submit_target`. So set `self._pending_path_submit_target` when starting `navigate_to`, and in `_on_tab_path_changed(path)`: if `self._pending_path_submit_target` and `not same_path(path, self._pending_path_submit_target)` and `getattr(sender.model, "last_failed_path", "") == self._pending_path_submit_target` (or `not path.startswith("vfs://")` rollback): DO NOT call `breadcrumb_bar.set_path(path)` if `breadcrumb_bar.is_editing` on a rollback — keep edit mode open so `_on_load_error` immediately marks it red! Otherwise clear `_pending_path_submit_tab` & `_pending_path_submit_target`, call `breadcrumb_bar.set_path(path)`, and focus `current_view()`.
   - `_on_tab_changed`, `_on_locked_navigation`, `_on_locked_navigation_refused`: bump `self._path_submit_token += 1`, clear `_pending_path_submit_tab` and `_pending_path_submit_target`; in `_on_locked_navigation` and `_on_locked_navigation_refused`, if `self.breadcrumb_bar.is_editing`, call `self.cancel_edit_path(restore_focus=True)`.

- [ ] **Step 4: Run tests to verify Task 3 and existing panel tests pass**

Run: `QT_QPA_PLATFORM=offscreen PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_path_bar_edit_button.py tests/test_breadcrumb_bar.py tests/test_panel_header_layout.py tests/test_active_panel_indicator.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/ui/file_panel.py tests/test_path_bar_edit_button.py
git commit -m "feat(path-bar): add btn_edit_path left of btn_up with async Option A navigation"
```

---

### Task 4: `cm_EditPath` Command, Shortcut (`Ctrl+Shift+G` / `⌘⇧G`), Menu, Tooltip & Hotkey Editor Wiring

**Files:**
- Modify: `src/atbcmder/core/commands/panel_commands.py:25-35`
- Modify: `src/atbcmder/ui/tooltip_registry.py:74-93`
- Modify: `src/atbcmder/ui/main_window_panel_commands.py:175-180`
- Modify: `src/atbcmder/ui/main_window_menus.py:310-325`
- Modify: `src/atbcmder/ui/options/page_hotkeys.py:170-185`
- Test: `tests/test_path_bar_edit_button.py`

**Interfaces:**
- Consumes: `FilePanel.start_edit_path()` (Task 3)
- Produces:
  - Command `"cm_EditPath"` registered in `panel_commands.py` with `default_shortcuts=['Ctrl+Shift+G']`
  - `"cm_EditPath"` entry in `tooltip_registry.py` and `page_hotkeys.py`
  - `act_edit_path` in `main_window_menus.py` Commands menu before `act_parent`
  - Updated `MainWindow.cmd_EditPath()` triggering `active_panel.start_edit_path()` (with fallback to `path_edit` for mock panels lacking `start_edit_path`)

- [ ] **Step 1: Write the failing test**

Append to `tests/test_path_bar_edit_button.py`:

```python
from PySide6.QtWidgets import QApplication
from atbcmder.core.cmd_registry import get_registry
from atbcmder.ui.main_window import MainWindow
from atbcmder.ui.tooltip_registry import get_tooltip_data


def test_cm_edit_path_command_registration_tooltip_and_mainwindow_dispatch(qtbot, monkeypatch, tmp_path):
    monkeypatch.setattr(MainWindow, "check_first_run_tutorial", lambda self: None)
    win = MainWindow()
    qtbot.addWidget(win)
    win.show()
    qtbot.waitUntil(
        lambda: not win.left_panel.current_model().is_loading
        and not win.right_panel.current_model().is_loading
    )

    info = get_registry().get_info("cm_EditPath")
    assert info is not None
    assert "Ctrl+Shift+G" in info.default_shortcuts
    assert info.status == "implemented"

    tip = get_tooltip_data("cm_EditPath")
    assert tip is not None
    assert tip.title == "Enter Full Path and Go"
    assert tip.shortcut == "⌘⇧G"

    # Left panel active
    win._set_active_panel(win.left_panel)
    win.execute_command("cm_EditPath")
    assert win.left_panel.breadcrumb_bar.is_editing is True
    assert win.right_panel.breadcrumb_bar.is_editing is False
    assert win.left_panel.path_edit.focusPolicy() != Qt.FocusPolicy.NoFocus

    # Cancel left, switch active to right panel
    win.left_panel.cancel_edit_path()
    win._set_active_panel(win.right_panel)
    win.execute_command("cm_EditPath")
    assert win.right_panel.breadcrumb_bar.is_editing is True
    assert win.left_panel.breadcrumb_bar.is_editing is False
    QApplication.processEvents()
    win.close()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `QT_QPA_PLATFORM=offscreen PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_path_bar_edit_button.py::test_cm_edit_path_command_registration_tooltip_and_mainwindow_dispatch -v`
Expected: FAIL (`get_registry().get_info("cm_EditPath")` is `None` or missing shortcut/tooltip/edit mode).

- [ ] **Step 3: Wire `cm_EditPath` across registry, tooltips, menu, hotkeys, and `MainWindow`**

1. `src/atbcmder/core/commands/panel_commands.py`: add `("cm_EditPath", "Enter full path and go", ['Ctrl+Shift+G'], "Main", ""),` right above `"cm_ChangeDirToParent"`.
2. `src/atbcmder/ui/tooltip_registry.py`: add `"cm_EditPath": TooltipData(title=tr("Enter Full Path and Go"), description=tr("Switch the path bar to text input mode so you can type or paste a full path and press Enter to jump."), shortcut="⌘⇧G", doc_url=f"{base_url}/docs/features#navigation"),` right above `"cm_ChangeDirToParent"`.
3. `src/atbcmder/ui/main_window_panel_commands.py`: update `cmd_EditPath(self) -> None`:
   - If `self.active_panel` has `start_edit_path`, call `self.active_panel.start_edit_path()`.
   - Else keep fallback to `path_edit.setFocus(); path_edit.selectAll()`.
4. `src/atbcmder/ui/main_window_menus.py`: add `act_edit_path = QAction(tr("Enter Full Path and Go"), self)` immediately before `act_parent`, triggered via `lambda: self.execute_command("cm_EditPath")`, added to `commands_menu` and `add_act("cm_EditPath", act_edit_path)`.
5. `src/atbcmder/ui/options/page_hotkeys.py`: add `"cm_EditPath": tr("Enter Full Path and Go"),` in alphabetical order around line 177.

- [ ] **Step 4: Run tests to verify Task 4 and command/tooltip regressions pass**

Run: `QT_QPA_PLATFORM=offscreen PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_path_bar_edit_button.py tests/test_navigation_commands.py tests/test_toolbars_rich_tooltip.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/core/commands/panel_commands.py src/atbcmder/ui/tooltip_registry.py src/atbcmder/ui/main_window_panel_commands.py src/atbcmder/ui/main_window_menus.py src/atbcmder/ui/options/page_hotkeys.py tests/test_path_bar_edit_button.py
git commit -m "feat(path-bar): register cm_EditPath shortcut, menu action, tooltip, and dispatch"
```

---

### Task 5: i18n Catalog Sync, Idiomatic `zh_CN`/`zh_TW` Translations & Full Regression Verification

**Files:**
- Modify: `src/atbcmder/locale/atbcmder.pot`
- Modify: `src/atbcmder/locale/*/LC_MESSAGES/atbcmder.po`
- Modify: `src/atbcmder/locale/*/LC_MESSAGES/atbcmder.mo`
- Modify: `tests/test_path_bar_edit_button.py`

**Interfaces:**
- Consumes: all `tr()` / `safe_tr()` strings added in `src/atbcmder/ui/file_panel.py`, `src/atbcmder/ui/tooltip_registry.py`, `src/atbcmder/ui/main_window_menus.py`, `src/atbcmder/ui/options/page_hotkeys.py`

- [ ] **Step 1: Write the failing i18n test**

Append to `tests/test_path_bar_edit_button.py` (with an `autouse` or local `finally` restoring `set_language("en")`):

```python
from atbcmder.core.i18n import set_language


def test_btn_edit_path_i18n_retranslate_zh_cn(qtbot, tmp_path):
    try:
        set_language("zh_CN")
        panel = FilePanel(str(tmp_path))
        qtbot.addWidget(panel)
        panel.retranslate_ui()

        assert panel.btn_edit_path.accessibleName() == "输入完整路径并跳转"
        assert "输入完整路径并跳转" in panel.btn_edit_path.toolTip()
        assert "快捷键" in panel.btn_edit_path.toolTip()

        panel.start_edit_path()
        panel.breadcrumb_bar._line_edit.setText(str(tmp_path / "missing_zh"))
        QTest.keyClick(panel.breadcrumb_bar._line_edit, Qt.Key.Key_Return)
        qtbot.waitUntil(lambda: panel.breadcrumb_bar.has_input_error)
        assert "路径不存在：" in panel.status_notify_label.text()
    finally:
        set_language("en")
```

- [ ] **Step 2: Run test to verify it fails before catalog update**

Run: `QT_QPA_PLATFORM=offscreen PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_path_bar_edit_button.py::test_btn_edit_path_i18n_retranslate_zh_cn -v`
Expected: FAIL (`AssertionError: assert 'Enter Full Path and Go' == '输入完整路径并跳转'`).

- [ ] **Step 3: Sync catalogs and add idiomatic `zh_CN` & `zh_TW` translations**

1. Run `PYTHONPATH=src:. conda run -n ATBCmder python -m scripts.sync_catalogs` so `atbcmder.pot` and all `.po` files pick up the new msgids.
2. Add these idiomatic translations in `src/atbcmder/locale/zh_CN/LC_MESSAGES/atbcmder.po` and `src/atbcmder/locale/zh_TW/LC_MESSAGES/atbcmder.po`:
   - `"Enter Full Path and Go"` → `zh_CN`: `"输入完整路径并跳转"` / `zh_TW`: `"輸入完整路徑並跳轉"`
   - `"Switch the path bar to text input mode so you can type or paste a full path and press Enter to jump."` → `zh_CN`: `"将路径栏切换为文本输入模式，支持输入或粘贴完整路径并按回车快速跳转。"` / `zh_TW`: `"將路徑列切換為文字輸入模式，支援輸入或貼上完整路徑並按 Enter 快速跳轉。"`
   - `"Enter Full Path and Go.\n\nShortcut: Ctrl+Shift+G\nPaste or type a full path and press Enter to jump."` → `zh_CN`: `"输入完整路径并跳转。\n\n快捷键：Ctrl+Shift+G\n粘贴或输入完整路径后按回车即可跳转。"` / `zh_TW`: `"輸入完整路徑並跳轉。\n\n快捷鍵：Ctrl+Shift+G\n貼上或輸入完整路徑後按 Enter 即可跳轉。"`
   - `"Path does not exist: %s"` → `zh_CN`: `"路径不存在：%s"` / `zh_TW`: `"路徑不存在：%s"`
   - `"Unsupported path scheme: %s"` → `zh_CN`: `"不支持的路径协议：%s"` / `zh_TW`: `"不支援的路徑協定：%s"`
3. Re-run `PYTHONPATH=src:. conda run -n ATBCmder python -m scripts.sync_catalogs` so all `.mo` files are compiled cleanly.

- [ ] **Step 4: Run targeted pytest suite, full relevant UI tests, and ruff lint**

Run:
1. `QT_QPA_PLATFORM=offscreen PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_path_bar_edit_button.py tests/test_breadcrumb_bar.py tests/test_panel_header_layout.py tests/test_navigation_commands.py tests/test_toolbars_rich_tooltip.py tests/test_active_panel_indicator.py -v`
2. `conda run -n ATBCmder ruff check src`
Expected: all tests PASS, ruff exits with code `0` and zero diagnostics.

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/locale/ tests/test_path_bar_edit_button.py
git commit -m "i18n(path-bar): sync translation catalogs and add zh_CN/zh_TW translations"
```
