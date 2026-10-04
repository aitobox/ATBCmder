# Interactive Rich Tooltip System & Localization Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a reusable interactive rich tooltip card widget with clickable documentation URLs, attach it across ATBCmder's core interface (Fx bar, toolbars, breadcrumbs), and provide full English-first content and 31-language i18n support.

**Architecture:** A standalone floating `InteractiveToolTip` card managed by `RichToolTipManager` with hover delay, leave grace period, screen clamping, and accessibility fallback, coupled with a central `tooltip_registry.py` metadata catalog and hierarchical `retranslate_ui()` live translation.

**Tech Stack:** Python 3.12, PySide6 (Qt6), gettext i18n, pytest, pytest-qt.

**Spec:** [`docs/superpowers/specs/2026-10-04-interactive-tooltips-design.md`](file:///Users/brainzhang/work/aitobox/ATBCmder/docs/superpowers/specs/2026-10-04-interactive-tooltips-design.md)

## Global Constraints

- Python 3.12+ with type hints everywhere (`-> None`, typed parameters).
- PySide6 Qt6 widgets; no external UI dependencies.
- AST-safe string extraction: all translatable texts must use direct literal `tr("...")` calls.
- Child widgets must NOT subscribe directly to `on_language_changed`; dynamic retranslation must follow `retranslate_ui()`.
- QPointer references for target widgets to prevent Shiboken C++ deletion crashes.

---

### Task 1: Central Tooltip & Documentation Registry

**Files:**
- Create: `src/atbcmder/ui/tooltip_registry.py`
- Test: `tests/test_tooltip_registry.py`

**Interfaces:**
- Produces:
  - `class TooltipData(NamedTuple)`: `title: str`, `description: str`, `shortcut: str`, `doc_url: str`
  - `def get_tooltip_data(key: str) -> Optional[TooltipData]`
  - `TOOLTIP_DEFINITIONS: dict[str, TooltipData]`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_tooltip_registry.py
import pytest
from atbcmder.ui.tooltip_registry import get_tooltip_data, TooltipData, TOOLTIP_DEFINITIONS

def test_registry_contains_fkeys():
    for fkey in ["fkey_F3", "fkey_F4", "fkey_F5", "fkey_F6", "fkey_F7", "fkey_F8", "fkey_F9", "fkey_F10"]:
        data = get_tooltip_data(fkey)
        assert data is not None, f"Missing definition for {fkey}"
        assert isinstance(data, TooltipData)
        assert len(data.title) > 0
        assert len(data.description) > 0
        assert data.doc_url.startswith("https://cmder.aitobox.com")

def test_registry_contains_toolbar_commands():
    core_cmds = [
        "cm_ChangeDirToParent",
        "cm_ChangeDirToHome",
        "cm_ChangeDirToRoot",
        "cm_BriefView",
        "cm_ColumnsView",
        "cm_ThumbnailsView",
        "cm_Search",
        "cm_MultiRename",
        "cm_PackFiles",
        "cm_ExtractFiles",
        "cm_CompareDirs",
        "cm_Options",
    ]
    for cmd in core_cmds:
        data = get_tooltip_data(cmd)
        assert data is not None, f"Missing definition for {cmd}"
        assert len(data.title) > 0
        assert len(data.description) > 0
        assert data.doc_url.startswith("https://cmder.aitobox.com")
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder pytest tests/test_tooltip_registry.py -v`
Expected: FAIL (ModuleNotFoundError: No module named 'atbcmder.ui.tooltip_registry')

- [ ] **Step 3: Write minimal implementation**

```python
# src/atbcmder/ui/tooltip_registry.py
"""Central tooltip and documentation link metadata registry."""
from __future__ import annotations

from typing import NamedTuple, Optional
from atbcmder.core.i18n import tr


class TooltipData(NamedTuple):
    title: str
    description: str
    shortcut: str
    doc_url: str


def _build_definitions() -> dict[str, TooltipData]:
    base_url = "https://cmder.aitobox.com"
    return {
        # Fx bar
        "fkey_F3": TooltipData(
            title=tr("View File"),
            description=tr("Open selected file in read-only viewer. Supports syntax highlighting, hex, images, markdown, and audio preview."),
            shortcut="F3",
            doc_url=f"{base_url}/docs/features#viewer",
        ),
        "fkey_F4": TooltipData(
            title=tr("Edit File"),
            description=tr("Open selected file in built-in code and text editor with search/replace, line numbers, and multi-tab editing."),
            shortcut="F4",
            doc_url=f"{base_url}/docs/features#editor",
        ),
        "fkey_F5": TooltipData(
            title=tr("Copy Files"),
            description=tr("Copy selected files and folders to the opposite panel or a custom target with background queue and collision resolution."),
            shortcut="F5",
            doc_url=f"{base_url}/docs/features#file-ops",
        ),
        "fkey_F6": TooltipData(
            title=tr("Move / Rename"),
            description=tr("Move selected items to the opposite panel, or rename in-place without copying data across disks."),
            shortcut="F6",
            doc_url=f"{base_url}/docs/features#file-ops",
        ),
        "fkey_F7": TooltipData(
            title=tr("Create Directory"),
            description=tr("Create one or multiple nested directories at the current path (e.g. src/utils)."),
            shortcut="F7",
            doc_url=f"{base_url}/docs/features#file-ops",
        ),
        "fkey_F8": TooltipData(
            title=tr("Delete Files"),
            description=tr("Move selected files to the system Trash. Hold Shift to permanently delete immediately."),
            shortcut="F8",
            doc_url=f"{base_url}/docs/features#file-ops",
        ),
        "fkey_F9": TooltipData(
            title=tr("Refresh List"),
            description=tr("Reload directory contents, file attributes, and disk storage stats to reflect filesystem updates."),
            shortcut="F9",
            doc_url=f"{base_url}/docs/features#panels",
        ),
        "fkey_F10": TooltipData(
            title=tr("Exit ATBCmder"),
            description=tr("Save active tabs, open directories, and window layout, then cleanly quit the application."),
            shortcut="F10",
            doc_url=f"{base_url}/docs",
        ),
        # Main Toolbar
        "cm_ChangeDirToParent": TooltipData(
            title=tr("Parent Directory"),
            description=tr("Navigate up one level in the folder hierarchy."),
            shortcut="Backspace",
            doc_url=f"{base_url}/docs/features#navigation",
        ),
        "cm_ChangeDirToHome": TooltipData(
            title=tr("Home Directory"),
            description=tr("Jump directly to the current user's home folder (~)."),
            shortcut="⌘~",
            doc_url=f"{base_url}/docs/features#navigation",
        ),
        "cm_ChangeDirToRoot": TooltipData(
            title=tr("Root Directory"),
            description=tr("Jump directly to the system root volume (/ )."),
            shortcut="⌘\\",
            doc_url=f"{base_url}/docs/features#navigation",
        ),
        "cm_BriefView": TooltipData(
            title=tr("Brief View"),
            description=tr("Display items in a compact multi-column list layout."),
            shortcut="Ctrl+1",
            doc_url=f"{base_url}/docs/features#views",
        ),
        "cm_ColumnsView": TooltipData(
            title=tr("Detailed Columns"),
            description=tr("Display full file metadata including size, modification date, and permissions."),
            shortcut="Ctrl+2",
            doc_url=f"{base_url}/docs/features#views",
        ),
        "cm_ThumbnailsView": TooltipData(
            title=tr("Thumbnails View"),
            description=tr("Display photo and media thumbnails in an adaptive grid."),
            shortcut="Ctrl+3",
            doc_url=f"{base_url}/docs/features#views",
        ),
        "cm_Search": TooltipData(
            title=tr("Search Files"),
            description=tr("Find files by filename pattern, regex, text content, file size, or modified dates."),
            shortcut="⌘F",
            doc_url=f"{base_url}/docs/features#search",
        ),
        "cm_MultiRename": TooltipData(
            title=tr("Multi-Rename Tool"),
            description=tr("Batch rename multiple files using numbered sequences, string replacements, and regex patterns."),
            shortcut="⌘M",
            doc_url=f"{base_url}/docs/features#tools",
        ),
        "cm_PackFiles": TooltipData(
            title=tr("Pack Files"),
            description=tr("Compress selected items into ZIP, 7z, TAR, or GZ archives."),
            shortcut="⌥F5",
            doc_url=f"{base_url}/docs/features#archives",
        ),
        "cm_ExtractFiles": TooltipData(
            title=tr("Extract Files"),
            description=tr("Unpack archive contents into the active or opposite panel."),
            shortcut="⌥F9",
            doc_url=f"{base_url}/docs/features#archives",
        ),
        "cm_CompareDirs": TooltipData(
            title=tr("Compare Directories"),
            description=tr("Highlight missing, extra, and modified files between the left and right panels."),
            shortcut="Ctrl+Shift+C",
            doc_url=f"{base_url}/docs/features#tools",
        ),
        "cm_Options": TooltipData(
            title=tr("Preferences"),
            description=tr("Configure appearance, keyboard shortcuts, file associations, and plugin extensions."),
            shortcut="⌘,",
            doc_url=f"{base_url}/docs/features#config",
        ),
        # Middle Toolbar & Breadcrumbs
        "mid_equal": TooltipData(
            title=tr("Sync Paths"),
            description=tr("Synchronize the opposite panel's directory into the current active panel."),
            shortcut="=",
            doc_url=f"{base_url}/docs/features#panels",
        ),
        "mid_swap": TooltipData(
            title=tr("Swap Panels"),
            description=tr("Exchange directories, tabs, and selection state between left and right panels."),
            shortcut="Ctrl+U",
            doc_url=f"{base_url}/docs/features#panels",
        ),
        "breadcrumb_seg": TooltipData(
            title=tr("Directory Segment"),
            description=tr("Jump directly to this folder level. Right-click to copy path or open terminal."),
            shortcut="",
            doc_url=f"{base_url}/docs/features#navigation",
        ),
        "drive_button": TooltipData(
            title=tr("Mounted Volume"),
            description=tr("Switch the panel to this mounted disk or volume. Displays free space indicator."),
            shortcut="",
            doc_url=f"{base_url}/docs/features#navigation",
        ),
    }


TOOLTIP_DEFINITIONS: dict[str, TooltipData] = _build_definitions()


def get_tooltip_data(key: str) -> Optional[TooltipData]:
    """Retrieve tooltip metadata by key. Re-evaluates translations dynamically."""
    defs = _build_definitions()
    return defs.get(key)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder pytest tests/test_tooltip_registry.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add tests/test_tooltip_registry.py src/atbcmder/ui/tooltip_registry.py
git commit -m "feat(ui): add central tooltip and doc registry with core metadata"
```

---

### Task 2: Interactive Tooltip Card & Manager Widget

**Files:**
- Create: `src/atbcmder/ui/rich_tooltip.py`
- Test: `tests/test_rich_tooltip.py`

**Interfaces:**
- Produces:
  - `class InteractiveToolTip(QFrame)`
  - `class RichToolTipManager(QObject)`
  - `def attach_rich_tooltip(target: QWidget, key_or_data: str | TooltipData) -> None`
  - `def update_rich_tooltip(target: QWidget, key_or_data: str | TooltipData) -> None`
  - `def hide_rich_tooltip() -> None`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_rich_tooltip.py
import pytest
from PySide6.QtCore import Qt, QPoint
from PySide6.QtWidgets import QPushButton, QApplication
from atbcmder.ui.rich_tooltip import (
    InteractiveToolTip,
    RichToolTipManager,
    attach_rich_tooltip,
    update_rich_tooltip,
    hide_rich_tooltip,
)
from atbcmder.ui.tooltip_registry import TooltipData

def test_interactive_tooltip_widget_content(qapp):
    data = TooltipData(
        title="Test Feature",
        description="A vivid test description for rich tooltip.",
        shortcut="⌘T",
        doc_url="https://cmder.aitobox.com/docs/test",
    )
    tip = InteractiveToolTip()
    tip.set_data(data)
    
    assert tip.title_label.text() == "Test Feature"
    assert tip.desc_label.text() == "A vivid test description for rich tooltip."
    assert "⌘T" in tip.shortcut_badge.text()
    assert "https://cmder.aitobox.com/docs/test" in tip.link_label.text()

def test_attach_and_update_rich_tooltip(qapp):
    btn = QPushButton("Test Button")
    attach_rich_tooltip(btn, "fkey_F3")
    
    # Verify fallback plain tooltip is set
    fallback = btn.toolTip()
    assert "View File" in fallback
    assert "F3" in fallback

    # Update tooltip
    update_rich_tooltip(btn, "fkey_F4")
    new_fallback = btn.toolTip()
    assert "Edit File" in new_fallback

def test_link_activation_opens_url(qapp, monkeypatch):
    data = TooltipData(
        title="Test",
        description="Desc",
        shortcut="",
        doc_url="https://cmder.aitobox.com/docs/test",
    )
    tip = InteractiveToolTip()
    tip.set_data(data)
    
    opened_urls = []
    from PySide6.QtGui import QDesktopServices
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: opened_urls.append(url.toString()))
    
    tip._on_link_activated("https://cmder.aitobox.com/docs/test")
    assert len(opened_urls) == 1
    assert opened_urls[0] == "https://cmder.aitobox.com/docs/test"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder pytest tests/test_rich_tooltip.py -v`
Expected: FAIL (ModuleNotFoundError: No module named 'atbcmder.ui.rich_tooltip')

- [ ] **Step 3: Write minimal implementation**

```python
# src/atbcmder/ui/rich_tooltip.py
"""Interactive Rich Tooltip component with clickable links and hover grace periods."""
from __future__ import annotations

from typing import Optional, Union
from PySide6.QtCore import QEvent, QObject, QPoint, QPointer, QRect, QTimer, QUrl, Qt
from PySide6.QtGui import QCursor, QDesktopServices, QGuiApplication
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from atbcmder.core.i18n import tr
from atbcmder.ui.tooltip_registry import TooltipData, get_tooltip_data


class InteractiveToolTip(QFrame):
    """Floating card tooltip displaying title, shortcut badge, description, and doc link."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(
            parent,
            Qt.WindowType.ToolTip
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.NoDropShadowWindowHint,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setMouseTracking(True)
        self._doc_url: str = ""

        # Outer styling
        self.setStyleSheet("""
            InteractiveToolTip {
                background-color: rgba(36, 36, 38, 0.95);
                border: 1px solid rgba(255, 255, 255, 0.18);
                border-radius: 8px;
            }
            QLabel {
                color: #F2F2F7;
            }
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(6)

        # Header: Title + Shortcut Badge
        header_layout = QHBoxLayout()
        header_layout.setContentsMargins(0, 0, 0, 0)
        header_layout.setSpacing(8)

        self.title_label = QLabel(self)
        self.title_label.setStyleSheet("font-weight: 600; font-size: 13px; color: #FFFFFF;")
        header_layout.addWidget(self.title_label)

        header_layout.addStretch()

        self.shortcut_badge = QLabel(self)
        self.shortcut_badge.setStyleSheet("""
            background-color: rgba(255, 255, 255, 0.12);
            border: 1px solid rgba(255, 255, 255, 0.2);
            border-radius: 4px;
            padding: 2px 5px;
            font-size: 11px;
            font-family: Menlo, Monaco, monospace;
            color: #E5E5EA;
        """)
        header_layout.addWidget(self.shortcut_badge)
        layout.addLayout(header_layout)

        # Description
        self.desc_label = QLabel(self)
        self.desc_label.setWordWrap(True)
        self.desc_label.setMaximumWidth(280)
        self.desc_label.setStyleSheet("font-size: 12px; line-height: 1.4; color: #D1D1D6;")
        layout.addWidget(self.desc_label)

        # Footer Link
        self.link_label = QLabel(self)
        self.link_label.setStyleSheet("font-size: 11px; color: #0A84FF;")
        self.link_label.setOpenExternalLinks(False)
        self.link_label.linkActivated.connect(self._on_link_activated)
        layout.addWidget(self.link_label)

    def set_data(self, data: TooltipData) -> None:
        self._doc_url = data.doc_url
        self.title_label.setText(data.title)
        if data.shortcut:
            self.shortcut_badge.setText(data.shortcut)
            self.shortcut_badge.setVisible(True)
        else:
            self.shortcut_badge.setVisible(False)

        self.desc_label.setText(data.description)
        if data.doc_url:
            learn_more = tr("Learn more ↗")
            self.link_label.setText(f'<a href="{data.doc_url}" style="color: #0A84FF; text-decoration: none;">{learn_more}</a>')
            self.link_label.setVisible(True)
        else:
            self.link_label.setVisible(False)
        self.adjustSize()

    def _on_link_activated(self, link: str) -> None:
        RichToolTipManager.instance().hide_tooltip()
        QDesktopServices.openUrl(QUrl(link))


class RichToolTipManager(QObject):
    """Singleton managing rich tooltip hover tracking, delay, and grace periods."""

    _instance: Optional[RichToolTipManager] = None

    @classmethod
    def instance(cls) -> RichToolTipManager:
        if cls._instance is None:
            cls._instance = RichToolTipManager()
        return cls._instance

    def __init__(self) -> None:
        super().__init__()
        self._tooltip_widget: Optional[InteractiveToolTip] = None
        self._current_target: Optional[QPointer[QWidget]] = None
        self._pending_target: Optional[QPointer[QWidget]] = None
        self._pending_data: Optional[TooltipData] = None

        self._show_timer = QTimer(self)
        self._show_timer.setSingleShot(True)
        self._show_timer.setInterval(400)
        self._show_timer.timeout.connect(self._do_show_tooltip)

        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.setInterval(250)
        self._hide_timer.timeout.connect(self.hide_tooltip)

    def get_widget(self) -> InteractiveToolTip:
        if self._tooltip_widget is None:
            self._tooltip_widget = InteractiveToolTip()
            self._tooltip_widget.installEventFilter(self)
        return self._tooltip_widget

    def show_for_widget(self, widget: QWidget, data: TooltipData) -> None:
        self._pending_target = QPointer(widget)
        self._pending_data = data
        self._hide_timer.stop()
        self._show_timer.start()

    def hide_tooltip(self) -> None:
        self._show_timer.stop()
        self._hide_timer.stop()
        if self._tooltip_widget and self._tooltip_widget.isVisible():
            self._tooltip_widget.hide()
        self._current_target = None
        self._pending_target = None

    def _do_show_tooltip(self) -> None:
        if not self._pending_target or not self._pending_target.data():
            return
        widget = self._pending_target.data()
        if not widget.isVisible() or self._pending_data is None:
            return

        tip = self.get_widget()
        tip.set_data(self._pending_data)
        self._current_target = self._pending_target

        # Screen boundary calculation
        pos = widget.mapToGlobal(QPoint(0, widget.height() + 4))
        screen = QGuiApplication.screenAt(pos) or QGuiApplication.primaryScreen()
        if screen:
            screen_geo = screen.availableGeometry()
            # If overflowing bottom, show above widget
            if pos.y() + tip.height() > screen_geo.bottom():
                pos.setY(widget.mapToGlobal(QPoint(0, 0)).y() - tip.height() - 4)
            # If overflowing right, shift left
            if pos.x() + tip.width() > screen_geo.right():
                pos.setX(screen_geo.right() - tip.width() - 8)
            if pos.x() < screen_geo.left():
                pos.setX(screen_geo.left() + 8)

        tip.move(pos)
        tip.show()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() in (QEvent.Type.MouseButtonPress, QEvent.Type.WindowDeactivate):
            self.hide_tooltip()
            return False

        tip = self._tooltip_widget
        if watched == tip:
            if event.type() == QEvent.Type.Enter:
                self._hide_timer.stop()
            elif event.type() == QEvent.Type.Leave:
                self._hide_timer.start()
            return False

        if isinstance(watched, QWidget):
            if event.type() == QEvent.Type.Enter:
                data = getattr(watched, "_rich_tooltip_data", None)
                if data:
                    self.show_for_widget(watched, data)
            elif event.type() == QEvent.Type.Leave:
                self._show_timer.stop()
                self._hide_timer.start()
            elif event.type() == QEvent.Type.MouseButtonPress:
                self.hide_tooltip()

        return False


def attach_rich_tooltip(target: QWidget, key_or_data: Union[str, TooltipData]) -> None:
    """Attach rich tooltip data and install event filter on target widget."""
    if isinstance(key_or_data, str):
        data = get_tooltip_data(key_or_data)
    else:
        data = key_or_data

    if not data:
        return

    setattr(target, "_rich_tooltip_data", data)
    target.setToolTip(f"{data.title} ({data.shortcut})\n{data.description}" if data.shortcut else f"{data.title}\n{data.description}")
    mgr = RichToolTipManager.instance()
    target.installEventFilter(mgr)


def update_rich_tooltip(target: QWidget, key_or_data: Union[str, TooltipData]) -> None:
    """Update tooltip content on target widget (e.g. on retranslation)."""
    attach_rich_tooltip(target, key_or_data)


def hide_rich_tooltip() -> None:
    """Explicitly hide any active rich tooltip."""
    RichToolTipManager.instance().hide_tooltip()
```

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder pytest tests/test_rich_tooltip.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add tests/test_rich_tooltip.py src/atbcmder/ui/rich_tooltip.py
git commit -m "feat(ui): add interactive rich tooltip card and manager"
```

---

### Task 3: Integration with Bottom Function Key Bar (Fx Bar)

**Files:**
- Modify: `src/atbcmder/ui/main_window.py:2540-2565` (`_init_fkeys`), `1248-1258` (`retranslate_ui`)
- Test: `tests/test_fkeys_rich_tooltip.py`

**Interfaces:**
- Consumes: `attach_rich_tooltip`, `update_rich_tooltip` from `src/atbcmder/ui/rich_tooltip.py`
- Produces: F3–F10 buttons bound with rich tooltips and dynamic retranslation.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_fkeys_rich_tooltip.py
import pytest
from PySide6.QtWidgets import QWidget
from atbcmder.ui.main_window import MainWindow

def test_fkeys_have_rich_tooltips(qapp, monkeypatch):
    monkeypatch.setattr(MainWindow, "check_first_run_tutorial", lambda self: None)
    window = MainWindow()
    assert hasattr(window, "_fkey_buttons")
    for item in window._fkey_buttons:
        key_id, tip_desc, btn = item
        data = getattr(btn, "_rich_tooltip_data", None)
        assert data is not None, f"Button {btn.text()} has no rich tooltip data"
        assert len(data.title) > 0
        assert data.doc_url.startswith("https://cmder.aitobox.com")
    window.close()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder pytest tests/test_fkeys_rich_tooltip.py -v`
Expected: FAIL (Button has no rich tooltip data)

- [ ] **Step 3: Modify MainWindow to attach and retranslate Fx tooltips**

In [`src/atbcmder/ui/main_window.py`](file:///Users/brainzhang/work/aitobox/ATBCmder/src/atbcmder/ui/main_window.py):
1. In `_init_fkeys()`:
   Attach rich tooltip using `f"fkey_{fkey_id}"` for each button.
2. In `retranslate_ui()`:
   Update rich tooltip on each `_fkey_buttons` entry.

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder pytest tests/test_fkeys_rich_tooltip.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add tests/test_fkeys_rich_tooltip.py src/atbcmder/ui/main_window.py
git commit -m "feat(ui): attach interactive rich tooltips to Fx function key bar"
```

---

### Task 4: Integration with Toolbars, Breadcrumbs & Drives

**Files:**
- Modify: `src/atbcmder/ui/main_window.py` (`_create_toolbar_action`)
- Modify: `src/atbcmder/ui/middle_toolbar.py`
- Modify: `src/atbcmder/ui/breadcrumb_bar.py`
- Test: `tests/test_toolbars_rich_tooltip.py`

**Interfaces:**
- Consumes: `attach_rich_tooltip` from `src/atbcmder/ui/rich_tooltip.py`
- Produces: Rich tooltips attached to middle toolbar buttons and breadcrumb/drive items.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_toolbars_rich_tooltip.py
import pytest
from atbcmder.ui.middle_toolbar import MiddleToolBar

def test_middle_toolbar_rich_tooltips(qapp):
    bar = MiddleToolBar()
    for btn in [bar.btn_equal_left, bar.btn_equal_right, bar.btn_swap]:
        data = getattr(btn, "_rich_tooltip_data", None)
        assert data is not None
        assert len(data.title) > 0
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder pytest tests/test_toolbars_rich_tooltip.py -v`
Expected: FAIL

- [ ] **Step 3: Modify MiddleToolBar and BreadcrumbBar**

Attach rich tooltips to `btn_equal_left`, `btn_equal_right`, and `btn_swap` in `MiddleToolBar`, and drive buttons in `BreadcrumbBar`.

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder pytest tests/test_toolbars_rich_tooltip.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add tests/test_toolbars_rich_tooltip.py src/atbcmder/ui/middle_toolbar.py src/atbcmder/ui/breadcrumb_bar.py src/atbcmder/ui/main_window.py
git commit -m "feat(ui): bind rich tooltips to middle toolbar and navigation controls"
```

---

### Task 5: String Extraction, Translation Catalog Sync & Compilation

**Files:**
- Modify: `src/atbcmder/locale/atbcmder.pot`
- Modify: `src/atbcmder/locale/*/LC_MESSAGES/atbcmder.po`
- Modify: `src/atbcmder/locale/*/LC_MESSAGES/atbcmder.mo`
- Test: `tests/test_tooltip_i18n.py`

**Interfaces:**
- Consumes: `scripts/extract_strings.py`, `scripts/compile_mo.py`
- Produces: Compiled translation catalogs covering all new tooltip strings.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_tooltip_i18n.py
import pytest
from atbcmder.core.i18n import change_language, tr
from atbcmder.ui.tooltip_registry import get_tooltip_data

def test_tooltip_chinese_translation(qapp):
    change_language("zh_CN")
    data = get_tooltip_data("fkey_F3")
    assert data is not None
    # Verify title is translated
    assert "查看" in data.title or "查看文件" in data.title
    # Reset back to en
    change_language("en")
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder pytest tests/test_tooltip_i18n.py -v`
Expected: FAIL (Chinese translation not present in `.mo`)

- [ ] **Step 3: Extract strings and compile translations**

1. Extract strings:
   `PYTHONPATH=src conda run -n ATBCmder python -m scripts.extract_strings --source src/atbcmder --output src/atbcmder/locale/atbcmder.pot`
2. Sync and translate `zh_CN` and Tier-1 languages.
3. Compile `.mo`:
   `PYTHONPATH=src conda run -n ATBCmder python -m scripts.compile_mo`

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder pytest tests/test_tooltip_i18n.py -v`
Expected: PASS

- [ ] **Step 5: Run full test suite regression**

Run: `PYTHONPATH=src conda run -n ATBCmder pytest tests/`
Expected: ALL PASS

- [ ] **Step 6: Commit**

```bash
git add src/atbcmder/locale/ tests/test_tooltip_i18n.py
git commit -m "i18n: extract and compile translations for interactive tooltips"
```
