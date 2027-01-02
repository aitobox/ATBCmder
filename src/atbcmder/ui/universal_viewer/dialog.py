"""UniversalViewerDialog — Top-level non-modal viewer window with toolbar, navigation, and panel stack."""
from __future__ import annotations

import logging
import os
import sys
import weakref
from pathlib import Path
from typing import Callable, Optional

from PySide6.QtCore import QEvent, Qt, QSize, QTimer, Signal
from PySide6.QtGui import QAction, QActionGroup, QKeyEvent, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QComboBox,
    QLineEdit,
    QMainWindow,
    QMenu,
    QPlainTextEdit,
    QStackedWidget,
    QTextEdit,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from atbcmder.core.i18n import on_language_changed, safe_tr, tr
from atbcmder.utils.shortcut_formatter import enhance_tooltip_with_dual_shortcuts
from ..utils import get_app_icon_by_name
from ..in_window_feedback import notify_in_window
from ..overflow_toolbar import OverflowController
from ..window_geometry import clamp_window_to_screen, restore_window_geometry, save_window_geometry
from . import latency
from .base_panel import BaseViewerPanel, ViewerCapabilities
from .panel_pool import PanelPool, on_memory_reclaim, release_panel
from .file_navigator import ViewerFileNavigator, is_uri, normalize_viewer_path, prefetch_file_head
from .opposite_file import find_opposite_file
from .panel_factory import panel_class_for_file
from .quick_copy import QuickCopy, ViewedFile
from .search_bar import ViewerSearchBar
from .text_panel import TextPanel

_log = logging.getLogger(__name__)

_MAC = sys.platform == "darwin"

#: Config section holding the viewer's persisted window geometry.
GEOMETRY_SECTION = "viewer"

# View modes offered by the [Rich Preview | Text | Hex] selector.
MODE_PREVIEW = "preview"
MODE_TEXT = "text"
MODE_HEX = "hex"


def _is_text_entry(widget: Optional[QWidget]) -> bool:
    """True when *widget* consumes plain keystrokes (single-key shortcuts must yield)."""
    if widget is None:
        return False
    if isinstance(widget, (QLineEdit, QAbstractSpinBox, QComboBox)):
        return True
    if isinstance(widget, (QTextEdit, QPlainTextEdit)):
        return not widget.isReadOnly()
    # QAbstractSpinBox focus usually lands on its embedded line edit.
    parent = widget.parentWidget()
    return isinstance(parent, (QAbstractSpinBox, QComboBox))


def _request_editor_reclaim() -> None:
    """Ask the memory reclaim coordinator to trim after a standalone editor closes."""
    from PySide6.QtWidgets import QApplication

    from atbcmder.core.memory_reclaim import ReclaimReason, get_memory_reclaim_coordinator

    app = QApplication.instance()
    if isinstance(app, QApplication):
        get_memory_reclaim_coordinator(app).request_reclaim(ReclaimReason.EDITOR_CLOSED)


#: Pause before the neighbouring files are prepared, so quick N/P presses skip it.
PREFETCH_DELAY_MS = 40
#: Below every load the user is waiting for.
PREFETCH_PRIORITY = -10


class UniversalViewerDialog(QMainWindow):
    """Non-modal, multi-instance file viewer window.

    Replaces the old QDialog-based modal viewer. Multiple instances can be
    open at the same time. Pass ``parent`` so Qt keeps a proper object-tree
    reference; the window uses ``Qt.Window`` flags so it appears as an
    independent top-level window, not a child sheet.

    The compact top bar is shown for every panel; what it offers is driven by
    the panel's :class:`ViewerCapabilities`.
    """

    closed = Signal()
    browse_archive_requested = Signal(str)

    def __init__(
        self,
        filepath: str,
        parent: Optional[QWidget] = None,
        file_list: Optional[list[str]] = None,
    ) -> None:
        super().__init__(parent, Qt.WindowType.Window | Qt.WindowType.WindowFullscreenButtonHint)
        from ...core.config import Config
        cfg = Config()
        self.filepath: str = normalize_viewer_path(filepath)
        # Where a downloaded or extracted copy comes from, and that copy.
        self._source_uri, self._source_copy = "", ""
        self.navigator: ViewerFileNavigator = ViewerFileNavigator(
            self.filepath, file_list, wrap=bool(cfg.get("viewer", "navigator_wrap", default=False)))
        self._sync_panel_cursor = bool(cfg.get("viewer", "sync_panel_cursor", default=False))
        self._prefetch_adjacent = bool(cfg.get("viewer", "prefetch_adjacent", default=True))
        self._prefetch_timer = QTimer(self)
        self._prefetch_timer.setSingleShot(True)
        self._prefetch_timer.timeout.connect(self._prefetch_neighbors)
        self._pool = PanelPool(self)
        self._connected_panels: weakref.WeakSet[BaseViewerPanel] = weakref.WeakSet()
        self._panel_actions: list[QAction] = []
        self._latency_trace: Optional[latency.LoadTrace] = None
        # User view choices (e.g. image zoom) of retired panels, by panel class.
        self._panel_view_states: dict[type[BaseViewerPanel], object] = {}

        self.resize(800, 600)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)

        # Central widget + layout
        central = QWidget(self)
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.stack = QStackedWidget(central)
        # Name icon-only controls of whichever viewer panel becomes current.
        self.stack.currentChanged.connect(self._apply_panel_accessibility)
        layout.addWidget(self.stack)

        self._setup_toolbar()
        self._setup_menu_bar()
        self._update_title()
        self._update_nav_actions()
        self._setup_shortcuts()

        # Restore saved geometry after chrome construction so synchronous
        # WindowStateChange events (e.g. maximized state) see a complete window.
        if not restore_window_geometry(self, GEOMETRY_SECTION):
            clamp_window_to_screen(self)

        self._load_file()
        on_memory_reclaim(self._release_warm_state)

        self._unsubscribe_i18n = on_language_changed(self.retranslate_ui)

    # ------------------------------------------------------------------
    # Chrome construction
    # ------------------------------------------------------------------

    def _make_action(self, icon: str, slot: Callable[[], object], *, checkable: bool = False) -> QAction:
        action = QAction(get_app_icon_by_name(icon, 20), "", self)
        action.setCheckable(checkable)
        action.setData(icon)
        action.triggered.connect(lambda *_: slot())
        return action

    def _setup_toolbar(self) -> None:
        """Build the compact top bar: navigation, view mode, tools, panel zone, file actions."""
        self.toolbar = self.addToolBar(tr("Viewer"))
        self.toolbar.setObjectName("ViewerToolBar")
        self.toolbar.setMovable(False)
        self.toolbar.setIconSize(QSize(20, 20))

        # Navigation
        self._action_prev = self._make_action("viewer-prev", self.navigate_prev_file)
        self._action_next = self._make_action("viewer-next", self.navigate_next_file)
        self.toolbar.addAction(self._action_prev)
        self.toolbar.addAction(self._action_next)
        self.toolbar.addSeparator()

        # [Rich Preview | Text | Hex] mode selector
        self._mode_group = QActionGroup(self)
        self._mode_group.setExclusive(True)
        self._action_preview_mode = self._make_action(
            "view-preview", lambda: self.set_view_mode(MODE_PREVIEW), checkable=True)
        self._action_text_mode = self._make_action(
            "viewer-text", lambda: self.set_view_mode(MODE_TEXT), checkable=True)
        self._action_hex_mode = self._make_action(
            "viewer-hex", lambda: self.set_view_mode(MODE_HEX), checkable=True)
        for action in (self._action_preview_mode, self._action_text_mode, self._action_hex_mode):
            self._mode_group.addAction(action)
            self.toolbar.addAction(action)
        self.toolbar.addSeparator()

        # Text tools
        from ...core.config import Config
        initial_wrap = bool(Config().get("viewer", "wrap_text", default=False))
        self._action_wrap = self._make_action("viewer-wrap", self._toggle_word_wrap, checkable=True)
        self._action_wrap.setChecked(initial_wrap)
        self._action_line_nums = self._make_action("viewer-linenums", self._toggle_line_numbers)
        self._action_tail = self._make_action("viewer-tail", self._toggle_tail_mode)
        self._action_goto_line = self._make_action("viewer-goto", self._goto_line_dialog)
        for action in (self._action_wrap, self._action_line_nums, self._action_tail, self._action_goto_line):
            self.toolbar.addAction(action)

        self._action_search = self._make_action("viewer-search", self._show_search_bar)
        self.toolbar.addAction(self._action_search)

        # Panel-injected action zone sits between these two separators.
        self._panel_zone_start = self.toolbar.addSeparator()
        self._panel_zone_end = self.toolbar.addSeparator()

        # File actions
        self._action_edit = self._make_action("document-edit", self.edit_current_file)
        self._action_edit.setShortcut(QKeySequence(Qt.Key.Key_F4))
        self._action_edit.setShortcutContext(Qt.ShortcutContext.WindowShortcut)
        self.toolbar.addAction(self._action_edit)
        self.addAction(self._action_edit)  # F4 also works while the toolbar is hidden

        self._quick_copy = QuickCopy(self, self._viewed_file)
        for action in self._quick_copy.actions:
            action.setShortcutContext(Qt.ShortcutContext.WindowShortcut)
            self.addAction(action)
        self._copy_menu = QMenu(self)
        self._copy_menu.addActions(self._quick_copy.actions)
        self._action_copy = self._make_action("edit-copy", lambda: None)
        self._action_copy.setMenu(self._copy_menu)
        self.toolbar.addAction(self._action_copy)

        self._action_compare = self._make_action("cm_comparecontents", self.compare_with_opposite)
        self._action_compare.setShortcut(QKeySequence("Ctrl+Shift+D"))
        self._action_compare.setShortcutContext(Qt.ShortcutContext.WindowShortcut)
        self.toolbar.addAction(self._action_compare)
        self.addAction(self._action_compare)

        self._action_open_system = self._make_action("viewer-system", self.open_with_system)
        self.toolbar.addAction(self._action_open_system)

        self._action_fullscreen = self._make_action("viewer-fullscreen", self._toggle_fullscreen)
        self.toolbar.addAction(self._action_fullscreen)

        # Hidden buttons collapse into a rightmost dropdown on narrow windows.
        self._toolbar_overflow = OverflowController(self.toolbar)
        self._toolbar_overflow.widgets_recreated.connect(self._open_copy_menu_at_once)
        self._open_copy_menu_at_once()

        # Close (⌘W) lives in the File menu; registered on the window so it also
        # works while the toolbar is auto-hidden in fullscreen.
        self._action_close = QAction(self)
        self._action_close.setShortcut(QKeySequence.StandardKey.Close)
        self._action_close.setShortcutContext(Qt.ShortcutContext.WindowShortcut)
        self._action_close.triggered.connect(self.close)
        self.addAction(self._action_close)

        self._retranslate_actions()

    def _setup_menu_bar(self) -> None:
        """macOS menu bar: File / View / Go menus reusing the toolbar actions."""
        bar = self.menuBar()
        self._menu_file = bar.addMenu("")
        self._menu_file.addAction(self._action_edit)
        self._menu_file.addAction(self._action_open_system)
        self._menu_file.addAction(self._action_compare)
        self._menu_file.aboutToShow.connect(self._update_compare_action)
        self._menu_file.addSeparator()
        self._menu_file.addActions(self._quick_copy.actions)
        self._menu_file.addSeparator()
        self._menu_file.addAction(self._action_close)

        self._menu_view = bar.addMenu("")
        for action in (self._action_preview_mode, self._action_text_mode, self._action_hex_mode):
            self._menu_view.addAction(action)
        self._menu_view.addSeparator()
        for action in (self._action_wrap, self._action_line_nums, self._action_tail):
            self._menu_view.addAction(action)
        self._menu_view.addSeparator()
        self._action_zoom_in = QAction(self)
        self._action_zoom_in.triggered.connect(lambda: self._current_panel_call("zoom_in"))
        self._action_zoom_out = QAction(self)
        self._action_zoom_out.triggered.connect(lambda: self._current_panel_call("zoom_out"))
        self._action_zoom_reset = QAction(self)
        self._action_zoom_reset.triggered.connect(lambda: self._current_panel_call("reset_zoom"))
        for action in (self._action_zoom_in, self._action_zoom_out, self._action_zoom_reset):
            self._menu_view.addAction(action)
        self._menu_view.addSeparator()
        self._menu_view.addAction(self._action_fullscreen)

        self._menu_go = bar.addMenu("")
        self._menu_go.addAction(self._action_prev)
        self._menu_go.addAction(self._action_next)
        self._menu_go.addSeparator()
        self._menu_go.addAction(self._action_search)
        self._menu_go.addAction(self._action_goto_line)

        self._retranslate_menus()

    def _retranslate_actions(self) -> None:
        # Literal msgids per platform keep the existing catalog translations.
        if _MAC:
            wrap = (tr("Wrap (⌥W)"), tr("Toggle Word Wrap (⌥W)"))
            line_nums = (tr("Line Numbers (⌥L)"), tr("Toggle Line Numbers (⌥L)"))
            goto = (tr("Go to Line (⌘G)"), tr("Go to Line (⌘G)"))
            search = (tr("Search (⌘F)"), tr("Search (⌘F)"))
            open_sys = (tr("Open in System (⌘O)"), tr("Open file in default system application (⌘O)"))
            fullscreen_tip = tr("Toggle Fullscreen (F11 / ⌥↩)")
        else:
            wrap = (tr("Wrap (Alt+W)"), tr("Toggle Word Wrap (Alt+W)"))
            line_nums = (tr("Line Numbers (Alt+L)"), tr("Toggle Line Numbers (Alt+L)"))
            goto = (tr("Go to Line (Ctrl+G)"), tr("Go to Line (Ctrl+G)"))
            search = (tr("Search (Ctrl+F)"), tr("Search (Ctrl+F)"))
            open_sys = (tr("Open in System (Ctrl+O)"), tr("Open file in default system application (Ctrl+O)"))
            fullscreen_tip = tr("Toggle Fullscreen (F11 / Alt+Enter)")
        specs: list[tuple[QAction, str, str]] = [
            (self._action_prev, tr("Prev (P)"), tr("Previous File (P)")),
            (self._action_next, tr("Next (N)"), tr("Next File (N)")),
            (self._action_preview_mode, tr("Preview (3)"), tr("Switch back to the rich preview (3)")),
            (self._action_text_mode, tr("Text (1)"), tr("Switch to Text Mode (1)")),
            (self._action_hex_mode, tr("Hex (2)"), tr("Switch to Hex Mode (2)")),
            (self._action_wrap, *wrap),
            (self._action_line_nums, *line_nums),
            (self._action_tail, tr("Tail (F5)"), tr("Toggle Tail Mode (F5)")),
            (self._action_goto_line, *goto),
            (self._action_search, *search),
            (self._action_edit, tr("Edit (F4)"), tr("Open this file in the editor (F4)")),
            (self._action_open_system, *open_sys),
            (self._action_fullscreen, tr("Fullscreen (F11)"), fullscreen_tip),
        ]
        for action, text, tip in specs:
            action.setText(text)
            action.setToolTip(enhance_tooltip_with_dual_shortcuts(tip))
            icon_name = action.data()
            if isinstance(icon_name, str) and icon_name:
                action.setIcon(get_app_icon_by_name(icon_name, 20))
        self._action_close.setText(tr("Close Window"))
        self._action_copy.setText(tr("Copy"))
        self._quick_copy.retranslate_ui()
        self._action_compare.setText(tr("Compare with Opposite Panel"))
        self._update_compare_action()

    def _retranslate_menus(self) -> None:
        self._menu_file.setTitle(tr("&File"))
        self._menu_view.setTitle(tr("&View"))
        self._menu_go.setTitle(tr("&Go"))
        self._action_zoom_in.setText(tr("Zoom In"))
        self._action_zoom_out.setText(tr("Zoom Out"))
        self._action_zoom_reset.setText(tr("Actual Size"))

    # ------------------------------------------------------------------
    # Editing hand-off
    # ------------------------------------------------------------------

    def _can_edit_current_file(self) -> bool:
        """F4 handoff is offered for editable files that are not VFS temp copies."""
        from atbcmder.core.external_app_finder import is_builtin_editable
        from atbcmder.core.vfs_temp import vfs_temp_root
        try:
            is_temp = os.path.commonpath([self.filepath, str(vfs_temp_root())]) == str(vfs_temp_root())
        except ValueError:
            is_temp = False
        return not is_temp and is_builtin_editable(self.filepath)

    def edit_current_file(self) -> None:
        """Open the viewed file in the image, Office or text editor (F4)."""
        if not self._can_edit_current_file():
            return
        owner = self.parent()
        if owner is not None and hasattr(owner, "_open_editor"):
            owner._open_editor(self.filepath)
            return
        from atbcmder.core import office_bridge
        from atbcmder.core.file_type_registry import EditorKind, resolve_editor_kind
        if resolve_editor_kind(self.filepath) is EditorKind.IMAGE:
            from ..image_editor import ImageEditorDialog
            image_editor = ImageEditorDialog(self.filepath, owner)
            # No MainWindow owner routes this editor through _show_editor(), so
            # submit its reclaim hint here (exactly once, on accepted close).
            image_editor.closed.connect(_request_editor_reclaim, Qt.ConnectionType.SingleShotConnection)
            editor: QWidget = image_editor
        elif office_bridge.can_edit(self.filepath):
            from ..office_editor import OfficeEditorDialog
            office_editor = OfficeEditorDialog(self.filepath, owner)
            office_editor.closed.connect(_request_editor_reclaim, Qt.ConnectionType.SingleShotConnection)
            editor = office_editor
        else:
            from ..editor import EditorWindow
            text_editor = EditorWindow(self.filepath, owner)
            text_editor.closed.connect(_request_editor_reclaim, Qt.ConnectionType.SingleShotConnection)
            editor = text_editor
        editor.show()

    # ------------------------------------------------------------------
    # Copying and comparing
    # ------------------------------------------------------------------

    def set_source_uri(self, uri: str) -> None:
        """The current file is a temporary copy of *uri*, which the user knows it by."""
        self._source_uri, self._source_copy = uri, self.filepath
        self._update_title()
        self._update_compare_action()

    @property
    def source_path(self) -> str:
        """Path or URI of the viewed file as the file panel shows it."""
        return self._source_uri if self._source_uri and self._source_copy == self.filepath else self.filepath

    def _viewed_file(self) -> ViewedFile:
        return self.source_path, self.filepath, self._current_panel()

    def _open_copy_menu_at_once(self) -> None:
        button = self.toolbar.widgetForAction(self._action_copy)
        if isinstance(button, QToolButton):
            button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)

    def _update_compare_action(self) -> None:
        """Allow comparing while the other panel has a file to compare with; else the tooltip says why not."""
        opposite = find_opposite_file(self.parent(), self.source_path, self.filepath)
        self._action_compare.setEnabled(bool(opposite.path))
        self._action_compare.setToolTip(
            opposite.reason or f"{self._action_compare.text()}: {os.path.basename(opposite.path)}")

    def compare_with_opposite(self) -> Optional[QWidget]:
        """Show the differences between this file and the one under the other panel's cursor."""
        opposite = find_opposite_file(self.parent(), self.source_path, self.filepath)
        if not opposite.path:
            notify_in_window(self, opposite.reason)
            return None
        from ..diff_viewer import DiffViewerDialog
        pair = (self.filepath, opposite.path) if opposite.viewed_is_left else (opposite.path, self.filepath)
        window = DiffViewerDialog(*pair, self)
        window.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        window.show()
        return window

    # ------------------------------------------------------------------
    # Title / navigation state
    # ------------------------------------------------------------------

    def _update_title(self) -> None:
        """Update window title with filename and current index / total files if multiple."""
        filename = os.path.basename(self.source_path.rstrip("/"))
        if self.navigator.total_files > 1:
            idx = self.navigator.current_index + 1
            total = self.navigator.total_files
            self.setWindowTitle(safe_tr("View - %s (%d/%d)", filename, idx, total))
        else:
            self.setWindowTitle(safe_tr("View - %s", filename))

    def _update_nav_actions(self) -> None:
        """Enable or disable previous/next file buttons based on navigator boundaries."""
        self._action_prev.setEnabled(self.navigator.has_prev())
        self._action_next.setEnabled(self.navigator.has_next())

    def retranslate_ui(self, lang: Optional[str] = None) -> None:
        """Re-apply translations to window title, toolbar, menus and the current panel."""
        if getattr(self, "_toolbar_overflow", None) is not None:
            self._toolbar_overflow.retranslate_ui()
        self._update_title()
        self.toolbar.setWindowTitle(tr("Viewer"))
        self._retranslate_actions()
        self._retranslate_menus()
        current = self._current_panel()
        if current is not None:
            current.retranslate_ui()
        for parked in self._pool.panels():
            parked.retranslate_ui()

    # ------------------------------------------------------------------
    # Panel management
    # ------------------------------------------------------------------

    def _current_panel(self) -> Optional[BaseViewerPanel]:
        current = self.stack.currentWidget()
        return current if isinstance(current, BaseViewerPanel) else None

    def _current_panel_call(self, method: str) -> None:
        panel = self._current_panel()
        if panel is not None:
            getattr(panel, method)()

    def _panel_class_for_file(self, filepath: str) -> type[BaseViewerPanel]:
        """Panel class for *filepath* from the shared registry, honouring size caps.

        Panels that render whole files on the GUI thread declare a size cap;
        larger files fall back to TextPanel, which loads in chunks.
        """
        return panel_class_for_file(filepath, context="viewer")

    def _connect_panel(self, panel: BaseViewerPanel) -> None:
        if panel in self._connected_panels:  # a reused panel keeps its connections
            return
        self._connected_panels.add(panel)
        panel.request_prev_file.connect(self.navigate_prev_file)
        panel.request_next_file.connect(self.navigate_next_file)
        panel.chrome_visibility_requested.connect(self._on_chrome_visibility_requested)
        if hasattr(panel, "compare_candidates"):
            panel.compare_candidates = lambda: self.navigator.file_list
        browse_sig = getattr(panel, "browse_archive_requested", None)
        if browse_sig is not None:
            browse_sig.connect(self._on_browse_archive_requested)

    def _on_browse_archive_requested(self, vfs_uri: str) -> None:
        """Forward archive VFS navigation to the parent MainWindow's active panel if available."""
        self.browse_archive_requested.emit(vfs_uri)
        owner = self.parent()
        active_panel = getattr(owner, "active_panel", None) if owner is not None else None
        if active_panel is None:
            return
        current_model = active_panel.current_model() if callable(getattr(active_panel, "current_model", None)) else None
        if current_model is not None and callable(getattr(current_model, "navigate_to", None)):
            current_model.navigate_to(vfs_uri)
            if callable(getattr(owner, "raise_", None)):
                owner.raise_()
                owner.activateWindow()
        elif callable(getattr(active_panel, "navigate_to", None)):
            active_panel.navigate_to(vfs_uri)

    def _detect_panel(self, ext: str) -> BaseViewerPanel:
        """Instantiate the viewer panel for the current file (*ext* kept for overrides)."""
        panel = self._panel_class_for_file(self.filepath)(self)
        self._connect_panel(panel)
        return panel

    def _obtain_panel(self, panel_cls: type[BaseViewerPanel]) -> BaseViewerPanel:
        """A parked panel of *panel_cls*, or a new one."""
        return self._pool.take(panel_cls) or panel_cls(self)

    def viewer_panels(self) -> list[BaseViewerPanel]:
        """The panel on screen and the parked ones, e.g. to push changed settings into."""
        current = self._current_panel()
        return ([current] if current is not None else []) + self._pool.panels()

    def _release_warm_state(self) -> None:
        """Memory is being reclaimed: drop what only makes the next switch faster."""
        self._pool.clear()
        current = self._current_panel()
        if current is not None:
            current.release_caches()

    def current_view_mode(self) -> str:
        """Return the active mode of the [Rich Preview | Text | Hex] selector."""
        panel = self._current_panel()
        if isinstance(panel, TextPanel):
            return MODE_HEX if panel.is_hex_mode else MODE_TEXT
        return MODE_PREVIEW

    def _has_rich_preview(self) -> bool:
        """True when the file's native panel is something other than the text panel."""
        return not issubclass(self._panel_class_for_file(self.filepath), TextPanel)

    def _sync_mode_actions(self) -> None:
        has_preview = self._has_rich_preview()
        self._action_preview_mode.setVisible(has_preview)
        self._action_preview_mode.setEnabled(has_preview)
        mode = self.current_view_mode()
        target = {
            MODE_PREVIEW: self._action_preview_mode,
            MODE_TEXT: self._action_text_mode,
            MODE_HEX: self._action_hex_mode,
        }[mode]
        target.setChecked(True)

    def _install_panel_actions(self, panel: Optional[BaseViewerPanel]) -> None:
        """Swap the panel-injected actions shown between the zone separators."""
        for action in self._panel_actions:
            self.toolbar.removeAction(action)
        self._panel_actions = []
        if panel is not None and panel.supports(ViewerCapabilities.NATIVE_TOOLBAR):
            self._panel_actions = list(panel.get_toolbar_actions())
            self.toolbar.insertActions(self._panel_zone_end, self._panel_actions)

    def _prune_separators(self) -> None:
        """Hide separators that would sit at an edge or next to another separator."""
        actions = self.toolbar.actions()
        seen_item = False
        pending: Optional[QAction] = None
        for action in actions:
            if action.isSeparator():
                action.setVisible(False)
                if seen_item and pending is None:
                    pending = action
                continue
            if not action.isVisible():
                continue
            if pending is not None:
                pending.setVisible(True)
                pending = None
            seen_item = True

    def _update_toolbar_for_panel(self, panel: Optional[BaseViewerPanel]) -> None:
        """Sync top bar contents with the current panel's capabilities."""
        if not hasattr(self, "toolbar") or not self.toolbar:
            return

        is_text = isinstance(panel, TextPanel)
        caps = panel.CAPABILITIES if panel is not None else ViewerCapabilities.NONE

        can_edit = self._can_edit_current_file() and (
            is_text or ViewerCapabilities.EDIT_HANDOFF in caps
        )
        self._action_edit.setVisible(can_edit)
        self._action_edit.setEnabled(can_edit)

        for action in (self._action_wrap, self._action_line_nums, self._action_tail, self._action_goto_line):
            action.setVisible(is_text)
        self._action_search.setVisible(ViewerCapabilities.SEARCH in caps)
        search_widget = panel.get_search_widget() if panel is not None else None
        if isinstance(search_widget, ViewerSearchBar):
            search_widget.set_options_visible(ViewerCapabilities.SEARCH_OPTIONS in caps)
        zoom = ViewerCapabilities.ZOOM in caps
        for action in (self._action_zoom_in, self._action_zoom_out, self._action_zoom_reset):
            action.setEnabled(zoom)

        if is_text and isinstance(panel, TextPanel):
            self._action_wrap.setChecked(panel.code_viewer.is_word_wrap_enabled)

        self._sync_mode_actions()
        self._install_panel_actions(panel)
        self._prune_separators()
        self._toolbar_overflow.refresh()
        if not self.isFullScreen() or panel is None or not panel.supports(ViewerCapabilities.FULLSCREEN_AUTO_HIDE):
            self.toolbar.show()

    def _on_chrome_visibility_requested(self, visible: bool) -> None:
        """Mirror a fullscreen panel's OSD visibility on the top bar."""
        panel = self._current_panel()
        if panel is None or self.sender() is not panel:
            return
        if visible or not self.isFullScreen():
            self.toolbar.show()
        elif panel.supports(ViewerCapabilities.FULLSCREEN_AUTO_HIDE):
            self.toolbar.hide()

    def _load_file(self) -> None:
        """Initial load of current file into panel stack."""
        trace = self._begin_trace()
        ext = Path(self.filepath).suffix.lower()
        panel = self._detect_panel(ext)
        self.stack.addWidget(panel)
        self.stack.setCurrentWidget(panel)
        self._update_toolbar_for_panel(panel)
        if trace is not None:
            trace.mark("mount")

    def _begin_trace(self) -> Optional[latency.LoadTrace]:
        """Start timing a load when the latency log is on."""
        if self._latency_trace is not None:
            self._latency_trace.stop()
        self._latency_trace = latency.begin(self.filepath)
        return self._latency_trace

    def _retire_panel(self, panel: QWidget) -> None:
        if isinstance(panel, BaseViewerPanel):
            try:
                self._panel_view_states[type(panel)] = panel.view_state()
            except Exception:
                _log.exception("Error saving view state of panel %s", type(panel).__name__)
        self.stack.removeWidget(panel)
        self._pool.retire(panel)

    def _mount_panel(
        self,
        panel: BaseViewerPanel,
        previous: Optional[QWidget] = None,
    ) -> BaseViewerPanel:
        """Retire *previous* cleanly, mount *panel* on the stack, and sync toolbar state."""
        if previous is not None and previous is not panel:
            self._retire_panel(previous)

        state = self._panel_view_states.get(type(panel))
        if state is not None:
            panel.restore_view_state(state)
        self._connect_panel(panel)
        self.stack.addWidget(panel)
        self.stack.setCurrentWidget(panel)
        self._update_toolbar_for_panel(panel)
        self._reset_panel_search_state(panel)
        return panel

    def _load_into(self, panel: BaseViewerPanel) -> BaseViewerPanel:
        """Load the current file into *panel*, falling back to TextPanel on failure."""
        if self._latency_trace is not None:
            self._latency_trace.watch(panel)
        try:
            panel.load(self.filepath)
            return panel
        except Exception:
            _log.exception(
                "Panel %s failed to load %r — falling back to TextPanel",
                type(panel).__name__,
                self.filepath,
            )
            if isinstance(panel, TextPanel):
                return panel
            fallback = self._mount_panel(self._obtain_panel(TextPanel), previous=panel)
            fallback.load(self.filepath)
            return fallback

    def _confirm_leave_panel(self) -> bool:
        """Let the current panel save, discard, or keep unsaved work before it is replaced."""
        panel = self._current_panel()
        return panel is None or panel.confirm_close()

    def open_file(self, filepath: str) -> bool:
        """Open a new file, reusing or switching panels; False when unsaved work keeps the current one."""
        if not self._confirm_leave_panel():
            return False
        self.filepath = normalize_viewer_path(filepath)
        self._quick_copy.cancel()
        self._update_title()
        self._update_nav_actions()
        self._update_compare_action()

        trace = self._begin_trace()
        needed_cls = self._panel_class_for_file(self.filepath)
        if trace is not None:
            trace.mark("sniff")
        current = self.stack.currentWidget()

        if isinstance(current, needed_cls):
            panel = current
            self._update_toolbar_for_panel(panel)
            self._reset_panel_search_state(panel)
        else:
            panel = self._mount_panel(self._obtain_panel(needed_cls), previous=current)
        if trace is not None:
            trace.mark("mount")

        panel = self._load_into(panel)
        self._sync_mode_actions()
        if self.isVisible():
            panel.focus_content()
        return True

    def _reset_panel_search_state(self, panel: Optional[QWidget]) -> None:
        """Reset and hide any search bar or filter field on the panel when switching files."""
        if isinstance(panel, BaseViewerPanel):
            panel.reset_search()

    def navigate_next_file(self) -> None:
        """Advance to next file in navigator and load it."""
        next_path = self.navigator.next_file()
        if next_path:
            if self.open_file(next_path):
                self._after_navigation()
            else:
                self.navigator.select(self.filepath)

    def navigate_prev_file(self) -> None:
        """Move to previous file in navigator and load it."""
        prev_path = self.navigator.prev_file()
        if prev_path:
            if self.open_file(prev_path):
                self._after_navigation()
            else:
                self.navigator.select(self.filepath)

    def sync_current_file(self, filepath: str) -> None:
        """A panel switched files on its own (e.g. a video playlist); follow it."""
        self.filepath = normalize_viewer_path(filepath)
        self.navigator.select(self.filepath)
        self._update_title()
        self._update_nav_actions()
        self._after_navigation()

    def _after_navigation(self) -> None:
        """Optionally move the file panel cursor and prepare the neighbouring files."""
        if self._sync_panel_cursor:
            panel = getattr(self.parent(), "active_panel", None)
            focus_file = getattr(panel, "focus_file", None)
            if callable(focus_file):
                try:
                    focus_file(self.filepath)
                except Exception:  # The panel may be mid-navigation; never block viewing.
                    _log.debug("File panel cursor sync failed", exc_info=True)
        self._schedule_prefetch()

    def _schedule_prefetch(self) -> None:
        if self._prefetch_adjacent:
            self._prefetch_timer.start(PREFETCH_DELAY_MS)

    def _prefetch_neighbors(self) -> None:
        """Warm the next and previous file once the current one is on screen."""
        panel = self._current_panel()
        if panel is None:
            return
        if panel.is_loading:
            self._prefetch_timer.start(PREFETCH_DELAY_MS)
            return
        from PySide6.QtCore import QThreadPool
        for neighbour in dict.fromkeys((self.navigator.peek_next(), self.navigator.peek_prev())):
            if neighbour and neighbour != self.filepath:
                QThreadPool.globalInstance().start(
                    lambda path=neighbour: prefetch_file_head(path), PREFETCH_PRIORITY)
                if not is_uri(neighbour):
                    panel.prefetch_neighbor(neighbour)

    def _apply_panel_accessibility(self, *_args: object) -> None:
        from ..accessibility import apply_accessibility
        apply_accessibility(self)

    def _ensure_independent_fullscreen_window(self) -> None:
        """Detach transient/child NSWindow linkage so macOS enters true fullscreen Space.

        Keeping the Qt QObject parent preserves ownership/lookup, while clearing
        the QWindow transientParent and enabling
        ``NSWindowCollectionBehaviorFullScreenPrimary`` lets macOS present this
        window edge-to-edge without stuck titlebar, menu bar, or dock chrome.
        """
        handle = self.windowHandle()
        if handle is not None and handle.transientParent() is not None:
            handle.setTransientParent(None)

        if not _MAC:
            return
        from PySide6.QtGui import QGuiApplication

        app = QGuiApplication.instance()
        if app is None or app.platformName() != "cocoa":
            return
        try:
            win_id = int(self.winId())
            if win_id <= 4096:
                return
            import AppKit
            import objc

            ns_view = objc.objc_object(c_void_p=win_id)
            ns_win = ns_view.window()
            if ns_win is None:
                return
            parent_win = ns_win.parentWindow()
            if parent_win is not None:
                parent_win.removeChildWindow_(ns_win)
            primary = int(getattr(AppKit, "NSWindowCollectionBehaviorFullScreenPrimary", 1 << 7))
            auxiliary = int(getattr(AppKit, "NSWindowCollectionBehaviorFullScreenAuxiliary", 1 << 8))
            behavior = (int(ns_win.collectionBehavior()) & ~auxiliary) | primary
            ns_win.setCollectionBehavior_(behavior)
        except Exception as exc:  # Best-effort native macOS hint; never block fullscreen.
            _log.debug("macOS fullscreen collectionBehavior setup skipped: %s", exc)

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.ActivationChange and self.isActiveWindow() and hasattr(self, "_action_compare"):
            self._update_compare_action()  # the cursor in the file panel may have moved
        if event.type() == QEvent.Type.WindowStateChange and not self.isFullScreen():
            toolbar = getattr(self, "toolbar", None)
            if toolbar is not None:
                toolbar.show()

    def showEvent(self, event) -> None:
        """Trigger file loading when the window is shown if not yet loaded."""
        super().showEvent(event)
        self._ensure_independent_fullscreen_window()
        self._apply_panel_accessibility()
        panel = self._current_panel()
        if panel is not None and not panel.is_loaded:
            self._load_into(panel)
            self._sync_mode_actions()
            self._schedule_prefetch()

        current = self._current_panel()
        if current is not None:
            current.focus_content()

    def closeEvent(self, event) -> None:
        """Clean up background workers and unsubscribe event listeners."""
        if not self._confirm_leave_panel():
            event.ignore()
            return
        super().closeEvent(event)
        if not event.isAccepted():
            return

        save_window_geometry(self, GEOMETRY_SECTION)

        if hasattr(self, "_unsubscribe_i18n") and callable(self._unsubscribe_i18n):
            try:
                self._unsubscribe_i18n()
                self._unsubscribe_i18n = None
            except Exception:
                _log.exception("Error unsubscribing i18n in UniversalViewerDialog")

        self._prefetch_timer.stop()
        for i in range(self.stack.count()):
            release_panel(self.stack.widget(i))
        self._pool.clear()
        if self._latency_trace is not None:
            self._latency_trace.stop()
        self.closed.emit()
        if not getattr(self, "_reclaim_managed_by_host", False):
            from PySide6.QtWidgets import QApplication
            from atbcmder.core.memory_reclaim import ReclaimReason, get_memory_reclaim_coordinator
            app = QApplication.instance()
            if isinstance(app, QApplication):
                get_memory_reclaim_coordinator(app).request_reclaim(ReclaimReason.VIEWER_CLOSED)
        self.deleteLater()

    def open_with_system(self) -> bool:
        """Open the currently viewed file with the operating system default application."""
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        return QDesktopServices.openUrl(QUrl.fromLocalFile(self.filepath))

    # ------------------------------------------------------------------
    # Toolbar / Panel action helpers
    # ------------------------------------------------------------------

    def set_view_mode(self, mode: str) -> None:
        """Switch between the rich preview, plain text and hex views."""
        if mode == MODE_PREVIEW:
            self._show_rich_preview()
        else:
            self._set_hex_mode(mode == MODE_HEX)
        self._sync_mode_actions()

    def _show_rich_preview(self) -> None:
        """Return from Text/Hex to the file's native panel."""
        native_cls = self._panel_class_for_file(self.filepath)
        current = self.stack.currentWidget()
        if issubclass(native_cls, TextPanel):
            self._set_hex_mode(False)
            return
        if isinstance(current, native_cls) or not self._confirm_leave_panel():
            return
        panel = self._mount_panel(self._obtain_panel(native_cls), previous=current)
        self._load_into(panel)

    def _set_hex_mode(self, hex_mode: bool) -> None:
        current = self.stack.currentWidget()
        if isinstance(current, TextPanel):
            current.toggle_hex_mode(hex_mode)
        elif self._confirm_leave_panel():
            text_panel = self._mount_panel(self._obtain_panel(TextPanel), previous=current)
            text_panel.load(self.filepath, hex_mode=hex_mode)
            self._update_toolbar_for_panel(text_panel)
        self._sync_mode_actions()

    def _toggle_word_wrap(self) -> None:
        current = self.stack.currentWidget()
        if isinstance(current, TextPanel):
            current.toggle_word_wrap()
            self._action_wrap.setChecked(current.code_viewer.is_word_wrap_enabled)

    def _toggle_line_numbers(self) -> None:
        current = self.stack.currentWidget()
        if isinstance(current, TextPanel):
            current.toggle_line_numbers()

    def _toggle_tail_mode(self) -> None:
        current = self.stack.currentWidget()
        if isinstance(current, TextPanel):
            current.toggle_tail_mode()

    def _show_search_bar(self) -> None:
        self._current_panel_call("show_search_bar")

    def _goto_line_dialog(self) -> None:
        current = self.stack.currentWidget()
        if isinstance(current, TextPanel):
            current.goto_line_dialog()

    def _toggle_fullscreen(self) -> None:
        if self.isFullScreen():
            self.showNormal()
        else:
            self._ensure_independent_fullscreen_window()
            self.showFullScreen()

    def _setup_shortcuts(self) -> None:
        """Register window-level shortcuts to guarantee uniform behavior."""
        self._esc_shortcut = QShortcut(QKeySequence(Qt.Key.Key_Escape), self)
        self._esc_shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
        self._esc_shortcut.activated.connect(self._handle_escape)

    def _handle_escape(self) -> None:
        """Centralized Escape key handler for all viewer formats.

        Tiered exit behavior:
        1. The panel consumes it (closes its search bar or clears a filter).
        2. If window is in fullscreen -> exit fullscreen.
        3. Otherwise -> close the viewer dialog.
        """
        current = self._current_panel()
        if current is not None and current.handle_escape():
            return

        if self.isFullScreen():
            self.showNormal()
            return

        self.close()

    # ------------------------------------------------------------------
    # Central keyboard shortcut dispatching
    # ------------------------------------------------------------------

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        modifiers = event.modifiers()
        ctrl = bool(modifiers & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.MetaModifier))
        alt = bool(modifiers & Qt.KeyboardModifier.AltModifier)
        shift = bool(modifiers & Qt.KeyboardModifier.ShiftModifier)

        current = self._current_panel()
        is_text = isinstance(current, TextPanel)

        # 1. Esc: delegate to central _handle_escape()
        if key == Qt.Key.Key_Escape:
            self._handle_escape()
            event.accept()
            return

        # 2. F3 / Shift+F3 (Find next / prev)
        if key == Qt.Key.Key_F3 and current is not None:
            if shift:
                current.find_prev()
            else:
                current.find_next()
            event.accept()
            return

        # 3. Ctrl+F (Show search bar)
        if ctrl and key == Qt.Key.Key_F and current is not None:
            current.show_search_bar()
            event.accept()
            return

        # 4. ⌘G / ⇧⌘G find again while searching; otherwise ⌘G is Go to Line.
        if ctrl and key == Qt.Key.Key_G and current is not None:
            if current.is_search_visible():
                if shift:
                    current.find_prev()
                else:
                    current.find_next()
                event.accept()
                return
            if is_text:
                self._goto_line_dialog()
                event.accept()
                return

        # 4b. Ctrl+O (Open with system default application)
        if ctrl and key == Qt.Key.Key_O:
            self.open_with_system()
            event.accept()
            return

        # 5. Alt+W / Alt+L / F5 / F6 (text panel tools)
        if is_text and alt and key == Qt.Key.Key_W:
            self._toggle_word_wrap()
            event.accept()
            return
        if is_text and alt and key == Qt.Key.Key_L:
            self._toggle_line_numbers()
            event.accept()
            return
        if is_text and key == Qt.Key.Key_F5:
            self._toggle_tail_mode()
            event.accept()
            return
        if is_text and key == Qt.Key.Key_F6 and isinstance(current, TextPanel):
            current.code_viewer.toggle_caret()
            event.accept()
            return

        # 8. Fullscreen: F11 or Alt+Enter
        if key == Qt.Key.Key_F11 or (alt and key in (Qt.Key.Key_Return, Qt.Key.Key_Enter)):
            self._toggle_fullscreen()
            event.accept()
            return

        # 9. Zoom: Ctrl++, Ctrl+-, Ctrl+0
        if current is not None and current.supports(ViewerCapabilities.ZOOM):
            if ctrl and key in (Qt.Key.Key_Plus, Qt.Key.Key_Equal):
                current.zoom_in()
                event.accept()
                return
            if ctrl and key == Qt.Key.Key_Minus:
                current.zoom_out()
                event.accept()
                return
            if ctrl and key == Qt.Key.Key_0:
                current.reset_zoom()
                event.accept()
                return

        # Single key shortcuts (1, 2, 3, N, P) yield to widgets that take typing:
        # line edits, editable text, spin boxes (e.g. PaginationSpinBox), combo boxes.
        if not _is_text_entry(self.focusWidget()):
            mode_keys = {Qt.Key.Key_1: MODE_TEXT, Qt.Key.Key_2: MODE_HEX, Qt.Key.Key_3: MODE_PREVIEW}
            if key in mode_keys and (not modifiers or ctrl):
                self.set_view_mode(mode_keys[key])
                event.accept()
                return

            plain = not modifiers or modifiers == Qt.KeyboardModifier.KeypadModifier
            if plain and key == Qt.Key.Key_N:
                self.navigate_next_file()
                event.accept()
                return
            if plain and key == Qt.Key.Key_P:
                self.navigate_prev_file()
                event.accept()
                return

            # Delegate to child panel (e.g. MediaPanel for video controls)
            if current is not None and current.handle_key_event(event):
                event.accept()
                return

        super().keyPressEvent(event)
