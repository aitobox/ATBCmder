# Per-Tab Independent View Settings & Session Persistence Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make file display modes (Brief, Full/Columns, Thumbnails), Flat view, and Tree view settings completely independent per tab, keep menu/toolbar checkmarks synchronized with the active tab, and persist each tab's individual view settings across "Save Position" and application exit.

**Architecture:** Encapsulate view mode, flat view, and tree mode state inside `FilePanelTab`. Eliminate global/panel-level view mode overrides in `FilePanel`. Update `MainWindow` command actions to modify only the active tab and synchronize menu checkmarks with the active tab's properties. Use `SessionManager` to serialize/deserialize each tab's independent state to/from `atbcmder_session.xml`.

**Tech Stack:** Python 3.12+, PySide6 (Qt6), pytest, XML persistence (`xml.etree.ElementTree`).

## Global Constraints

- Tech Stack: Python 3.12+ with full type annotations.
- GUI: PySide6 (Qt6), macOS/Fusion style.
- Test Environment: `conda run -n ATBCmder pytest`.
- New tabs created without explicit state default to Full Columns view (`view_mode="columns"`, `flat_view=False`, `tree_mode="none"`).
- All user-facing strings must use `tr(...)`.

---

### Task 1: Tab-Level View State Encapsulation in `FilePanelTab` and `FilePanel`

**Files:**
- Modify: `src/atbcmder/ui/file_panel.py`
- Test: `tests/test_tab_view_modes.py`

**Interfaces:**
- Consumes: `TabState` from `atbcmder.core.session_manager`
- Produces on `FilePanelTab`:
  - `set_view_mode(mode: str) -> None` ("columns" | "brief" | "thumbnail")
  - `set_flat_view(enabled: bool) -> None`
  - `set_tree_mode(mode: str) -> None` ("none" | "tree_only" | "split")
  - `is_brief_view() -> bool`
  - `is_thumbnail_view() -> bool`
  - `is_columns_view() -> bool`
  - `is_flat_view() -> bool`
  - `get_tree_mode() -> str`
  - `collect_tab_state() -> TabState`
  - `restore_tab_state(state: TabState, load_path: bool = True) -> None`

- [ ] **Step 1: Write failing unit test for `FilePanelTab` view independence**

```python
# tests/test_tab_view_modes.py
import pytest
from PySide6.QtWidgets import QApplication
from atbcmder.ui.file_panel import FilePanel, FilePanelTab
from atbcmder.core.session_manager import TabState, PanelState

@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app

def test_file_panel_tab_independent_view_modes(qapp, tmp_path):
    panel = FilePanel(str(tmp_path), side="left")
    tab1 = panel.current_tab()
    
    # tab1 starts in default columns view
    assert tab1.is_columns_view() is True
    assert tab1.is_brief_view() is False
    assert tab1.is_thumbnail_view() is False
    assert tab1.is_flat_view() is False
    assert tab1.get_tree_mode() == "none"

    # Set tab1 to brief view
    tab1.set_view_mode("brief")
    assert tab1.is_brief_view() is True
    assert tab1.is_columns_view() is False

    # Add new tab without state -> should default to columns view
    panel.add_tab(str(tmp_path))
    assert len(panel.tabs) == 2
    tab2 = panel.tabs[1]
    assert tab2.is_columns_view() is True
    assert tab2.is_brief_view() is False

    # Setting tab2 to thumbnail view shouldn't affect tab1
    tab2.set_view_mode("thumbnail")
    assert tab2.is_thumbnail_view() is True
    assert tab1.is_brief_view() is True
    assert tab1.is_thumbnail_view() is False

    # Flat view and tree mode independence
    tab1.set_flat_view(True)
    tab2.set_flat_view(False)
    assert tab1.is_flat_view() is True
    assert tab2.is_flat_view() is False

    tab1.set_tree_mode("split")
    assert tab1.get_tree_mode() == "split"
    assert tab2.get_tree_mode() == "none"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_tab_view_modes.py -v`
Expected: FAIL (missing methods or state leakage)

- [ ] **Step 3: Refactor `FilePanelTab` and `FilePanel` in `src/atbcmder/ui/file_panel.py`**

Refactor `FilePanelTab`:
```python
    def set_view_mode(self, mode: str) -> None:
        """Set base view mode: 'columns', 'brief', or 'thumbnail'."""
        if mode == "thumbnail":
            self.set_thumbnail_view(True)
            self.table_view.set_brief_view(False)
        elif mode == "brief":
            self.set_thumbnail_view(False)
            self.set_brief_view(True)
        else:  # "columns" / "normal"
            self.set_thumbnail_view(False)
            self.set_brief_view(False)

    def is_brief_view(self) -> bool:
        return bool(getattr(self.table_view, "_brief_view", False)) and not self.is_thumbnail_view()

    def is_thumbnail_view(self) -> bool:
        return bool(getattr(self.model, "_thumbnail_mode", False))

    def is_columns_view(self) -> bool:
        return not self.is_brief_view() and not self.is_thumbnail_view()

    def is_flat_view(self) -> bool:
        return bool(getattr(self.model, "_flat_view", False))

    def get_tree_mode(self) -> str:
        return getattr(self, "tree_mode", "none")
```

Refactor `FilePanel`:
- Remove `self._brief_view` and `self._thumbnail_view` from `FilePanel.__init__`.
- Update `add_tab(self, path: str, tab_state: TabState | None = None)`:
  - If `tab_state` is None, initialize standard view (`view_mode="columns"`, `tree_mode="none"`). Do NOT overwrite with panel flags or other tab's tree mode.
- Update `set_brief_view`, `set_thumbnail_view`, `set_flat_view` to delegate to `current_tab()`.

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_tab_view_modes.py -v`
Expected: PASS

- [ ] **Step 5: Commit changes**

```bash
git add src/atbcmder/ui/file_panel.py tests/test_tab_view_modes.py
git commit -m "feat: encapsulate independent view mode and tree state in FilePanelTab"
```

---

### Task 2: MainWindow View Command Dispatch and Action State Synchronization

**Files:**
- Modify: `src/atbcmder/ui/main_window.py`
- Test: `tests/test_tab_view_modes.py`

**Interfaces:**
- Consumes: `FilePanelTab` helper query & setter methods
- Produces: Synchronized `_cmd_actions` checkmarks for all view options on active tab change or mode toggle.

- [ ] **Step 1: Write failing test for MainWindow View menu checkmark synchronization**

```python
# Append to tests/test_tab_view_modes.py
from atbcmder.ui.main_window import MainWindow

def test_main_window_view_actions_state_sync_on_tab_change(qapp, tmp_path):
    win = MainWindow()
    win.left_panel.restore_state(PanelState(
        tabs=[
            TabState(path=str(tmp_path), view_mode="brief", sort_col=0, sort_order="asc", flat_view=True, tree_mode="split"),
            TabState(path=str(tmp_path), view_mode="thumbnail", sort_col=0, sort_order="asc", flat_view=False, tree_mode="none"),
        ],
        active_tab=0
    ))
    
    # Left panel tab 0 is active
    win._set_active_panel(win.left_panel)
    win._update_view_actions_state()
    
    def is_act_checked(cmd_id: str) -> bool:
        actions = win._cmd_actions.get(cmd_id, [])
        return any(a.isChecked() for a in actions if a.isCheckable())

    assert is_act_checked("cm_BriefView") is True
    assert is_act_checked("cm_ColumnsView") is False
    assert is_act_checked("cm_ThumbnailsView") is False
    assert is_act_checked("cm_FlatView") is True
    assert is_act_checked("cm_TreeViewSplit") is True

    # Switch to tab 1
    win.left_panel.tab_widget.setCurrentIndex(1)
    win._update_view_actions_state()

    assert is_act_checked("cm_BriefView") is False
    assert is_act_checked("cm_ColumnsView") is False
    assert is_act_checked("cm_ThumbnailsView") is True
    assert is_act_checked("cm_FlatView") is False
    assert is_act_checked("cm_TreeViewSplit") is False
    assert is_act_checked("cm_TreeView") is False

    win.close()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_tab_view_modes.py::test_main_window_view_actions_state_sync_on_tab_change -v`
Expected: FAIL

- [ ] **Step 3: Update `MainWindow` command handlers and `_update_view_actions_state`**

In `src/atbcmder/ui/main_window.py`:
1. Modify `_update_view_actions_state()`:
```python
    def _update_view_actions_state(self) -> None:
        if not self.active_panel:
            return
        tab = self.active_panel.current_tab()
        if not tab:
            return

        is_brief = tab.is_brief_view()
        is_thumb = tab.is_thumbnail_view()
        is_cols = tab.is_columns_view()
        is_flat = tab.is_flat_view()
        tree_mode = tab.get_tree_mode()

        left_tab = self.left_panel.current_tab()
        right_tab = self.right_panel.current_tab()
        is_tree_both = (
            left_tab is not None and left_tab.get_tree_mode() == "split" and
            right_tab is not None and right_tab.get_tree_mode() == "split"
        )

        opp = self._opposite_panel()
        is_quick = opp.is_quick_view_active() if opp else False

        if not hasattr(self, '_cmd_actions'):
            return

        def set_checked(cmd_id: str, checked: bool):
            for act in self._cmd_actions.get(cmd_id, []):
                if act.isCheckable():
                    was_blocked = act.blockSignals(True)
                    act.setChecked(checked)
                    act.blockSignals(was_blocked)

        set_checked("cm_BriefView", is_brief)
        set_checked("cm_ColumnsView", is_cols)
        set_checked("cm_ThumbnailsView", is_thumb)
        set_checked("cm_FlatView", is_flat)
        set_checked("cm_TreeView", tree_mode == "tree_only")
        set_checked("cm_TreeViewSplit", tree_mode == "split")
        set_checked("cm_TreeViewBoth", is_tree_both)
        set_checked("cm_QuickView", is_quick)
```
2. Modify view command triggers:
```python
    def cmd_BriefView(self, checked: bool = True) -> None:
        tab = self.active_panel.current_tab()
        if tab:
            tab.set_view_mode("brief")
        self._update_view_actions_state()

    def cmd_ColumnsView(self, checked: bool = True) -> None:
        tab = self.active_panel.current_tab()
        if tab:
            tab.set_view_mode("columns")
        self._update_view_actions_state()

    def cmd_ThumbnailsView(self, checked: bool = True) -> None:
        tab = self.active_panel.current_tab()
        if tab:
            tab.set_view_mode("thumbnail")
        self._update_view_actions_state()

    def cmd_FlatView(self, checked: bool = True) -> None:
        tab = self.active_panel.current_tab()
        if tab:
            tab.set_flat_view(not tab.is_flat_view())
        self._update_view_actions_state()

    def cmd_TreeView(self, checked: bool = True) -> None:
        tab = self.active_panel.current_tab()
        if tab:
            tab.set_tree_mode("tree_only" if (tab.get_tree_mode() != "tree_only") else "none")
        self._update_view_actions_state()

    def cmd_TreeViewSplit(self, checked: bool = True) -> None:
        tab = self.active_panel.current_tab()
        if tab:
            tab.set_tree_mode("split" if (tab.get_tree_mode() != "split") else "none")
        self._update_view_actions_state()

    def cmd_TreeViewBoth(self, checked: bool = True) -> None:
        left_tab = self.left_panel.current_tab()
        right_tab = self.right_panel.current_tab()
        is_both = (left_tab and left_tab.get_tree_mode() == "split" and right_tab and right_tab.get_tree_mode() == "split")
        target_mode = "none" if is_both else "split"
        if left_tab:
            left_tab.set_tree_mode(target_mode)
        if right_tab:
            right_tab.set_tree_mode(target_mode)
        self._update_view_actions_state()
```

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_tab_view_modes.py -v`
Expected: PASS

- [ ] **Step 5: Commit changes**

```bash
git add src/atbcmder/ui/main_window.py tests/test_tab_view_modes.py
git commit -m "feat: synchronize Show menu checkmarks with active tab view state"
```

---

### Task 3: Session Persistence for Per-Tab View Settings & Verification

**Files:**
- Modify: `src/atbcmder/ui/file_panel.py`
- Modify: `src/atbcmder/ui/main_window.py`
- Test: `tests/test_tab_view_modes.py`

**Interfaces:**
- Consumes: `SessionManager`, `SessionState`, `PanelState`, `TabState`
- Produces: Full session save in `cmd_ConfigSavePos` and `closeEvent`, exact restoration on startup.

- [ ] **Step 1: Write test for saving and restoring multi-tab view states in session**

```python
# Append to tests/test_tab_view_modes.py
from atbcmder.core.session_manager import SessionManager, SessionState

def test_session_save_and_restore_independent_tabs(qapp, tmp_path, monkeypatch):
    session_file = tmp_path / "atbcmder_session.xml"
    monkeypatch.setattr(SessionManager, "SESSION_FILE", session_file)

    p1 = str(tmp_path / "d1")
    p2 = str(tmp_path / "d2")
    p3 = str(tmp_path / "d3")
    import os
    for p in (p1, p2, p3):
        os.makedirs(p, exist_ok=True)

    win = MainWindow()
    # Configure left panel with 2 tabs
    win.left_panel.restore_state(PanelState(
        tabs=[
            TabState(path=p1, view_mode="brief", sort_col=1, sort_order="desc", flat_view=True, tree_mode="split"),
            TabState(path=p2, view_mode="thumbnail", sort_col=0, sort_order="asc", flat_view=False, tree_mode="none"),
        ],
        active_tab=1
    ))
    # Configure right panel with 1 tab
    win.right_panel.restore_state(PanelState(
        tabs=[
            TabState(path=p3, view_mode="columns", sort_col=2, sort_order="asc", flat_view=False, tree_mode="tree_only"),
        ],
        active_tab=0
    ))

    # Save session via cmd_ConfigSavePos
    win.cmd_ConfigSavePos()
    assert session_file.exists()

    # Load session and verify data in SessionState
    loaded = SessionManager.load()
    assert loaded is not None
    assert len(loaded.left.tabs) == 2
    assert loaded.left.tabs[0].view_mode == "brief"
    assert loaded.left.tabs[0].flat_view is True
    assert loaded.left.tabs[0].tree_mode == "split"
    assert loaded.left.tabs[1].view_mode == "thumbnail"
    assert loaded.left.tabs[1].flat_view is False

    assert len(loaded.right.tabs) == 1
    assert loaded.right.tabs[0].view_mode in ("columns", "normal")
    assert loaded.right.tabs[0].tree_mode == "tree_only"

    # Create new window and restore
    win2 = MainWindow()
    win2.left_panel.restore_state(loaded.left)
    win2.right_panel.restore_state(loaded.right)

    assert win2.left_panel.tabs[0].is_brief_view() is True
    assert win2.left_panel.tabs[0].is_flat_view() is True
    assert win2.left_panel.tabs[0].get_tree_mode() == "split"
    assert win2.left_panel.tabs[1].is_thumbnail_view() is True
    assert win2.left_panel.tabs[1].is_flat_view() is False

    assert win2.right_panel.tabs[0].is_columns_view() is True
    assert win2.right_panel.tabs[0].get_tree_mode() == "tree_only"

    win.close()
    win2.close()
```

- [ ] **Step 2: Run test to verify it passes or check edge cases**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_tab_view_modes.py -v`
Expected: PASS

- [ ] **Step 3: Run the full test suite to check for regressions**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/`
Expected: All tests pass (33+ test files).

- [ ] **Step 4: Commit changes**

```bash
git add src/atbcmder/ tests/
git commit -m "feat: complete per-tab view settings persistence and session restore"
```
