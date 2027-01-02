"""ArchiveInspectorPanel — Hierarchical archive browser, safe preview, and extraction viewer."""
from __future__ import annotations

import logging
import os
import shutil
import stat
import sys
import threading
import warnings
from collections import deque
from dataclasses import dataclass
from typing import Iterator, Optional, Sequence

from PySide6.QtCore import QEvent, QObject, QRunnable, Qt, QThreadPool, QTimer, Signal
from PySide6.QtGui import QAction, QFontDatabase, QKeySequence, QPalette, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from atbcmder.core.archive_drivers import (
    ArchivePasswordError,
    ArchivePasswordRequired,
    ArchiveWrongPassword,
)
from atbcmder.core.fs_loaders import archive_vfs_uri
from atbcmder.core.i18n import safe_tr, tr
from atbcmder.core.theme_manager import ThemeManager
from atbcmder.core.theme_metrics import font_px, insets, space
from atbcmder.core.vfs_temp import make_archive_temp_dir
from .archive_listing import (
    MAX_ENTRIES as MAX_LISTED_ENTRIES,
    SUPPORTED_EXTENSIONS as LISTABLE_EXTENSIONS,
    ArchiveListing,
    Entry,
    ListingCancelled,
    is_archive_name,
    list_archive,
)
from .archive_trail import MAX_NESTING, ArchiveLevel, ArchiveTrail
from .archive_tree_helper import (
    MAX_PREVIEW_MEMBER_BYTES,
    ArchivePreviewTooLargeError,
    ArchiveTreeNode,
    ExtractionCancelled,
    UnsafeArchivePathError,
    build_archive_tree,
    extract_archive_members,
    extract_member_for_preview,
)
from .archive_type_bar import ArchiveTypeBar
from .archive_types import shares_by_kind
from .fact_card import CardArea, Fact
from .base_panel import BaseViewerPanel, ViewerCapabilities
from .compressed_stream import library_format
from .optional_package import MissingPackageError
from .panel_job import JobCancelled, JobContext, PanelJobSlot
from .viewer_palette import viewer_palette

_log = logging.getLogger(__name__)

ROLE_FULL_PATH = Qt.ItemDataRole.UserRole
ROLE_IS_DIR = Qt.ItemDataRole.UserRole + 1
ROLE_ENCRYPTED = Qt.ItemDataRole.UserRole + 2
ROLE_ITEM_COUNT = Qt.ItemDataRole.UserRole + 3


@dataclass(frozen=True)
class _ListingBatch:
    """Members listed so far while the rest of the archive is still being read."""

    entries: list[Entry]
    encrypted_names: set[str]


class _ExtractSignals(QObject):
    progress = Signal(int, int, int, str)  # generation, done, total, current_name
    finished = Signal(int, int, str)       # generation, extracted_count, dest_dir
    failed = Signal(int, str, bool)        # generation, message, needs_password


class _ExtractRunnable(QRunnable):
    """Extracts selected or all archive members safely on a pool thread."""

    def __init__(
        self,
        archive_path: str,
        dest_dir: str,
        member_names: Optional[Sequence[str]],
        generation: int,
        cancel: threading.Event,
        password: Optional[str] = None,
    ) -> None:
        super().__init__()
        self.setAutoDelete(True)
        self.signals = _ExtractSignals()
        self._archive_path = archive_path
        self._dest_dir = dest_dir
        self._member_names = list(member_names) if member_names is not None else None
        self._generation = generation
        self._cancel = cancel
        self._password = password

    def run(self) -> None:
        if self._cancel.is_set():
            return
        try:
            extracted = extract_archive_members(
                self._archive_path,
                self._dest_dir,
                self._member_names,
                password=self._password,
                cancelled=self._cancel.is_set,
                progress_cb=lambda done, total, name: (
                    None if self._cancel.is_set()
                    else self.signals.progress.emit(self._generation, done, total, name)
                ),
            )
        except ExtractionCancelled:
            return
        except ArchivePasswordError as exc:
            if not self._cancel.is_set():
                self.signals.failed.emit(self._generation, str(exc), True)
            return
        except Exception as exc:
            if not self._cancel.is_set():
                self.signals.failed.emit(self._generation, str(exc), False)
            return
        if not self._cancel.is_set():
            self.signals.finished.emit(self._generation, len(extracted), self._dest_dir)


def _format_size(size_bytes: int) -> str:
    """Format bytes to human readable string (B, KB, MB, GB)."""
    if size_bytes < 0:
        return "-"
    if size_bytes < 1024:
        return f"{size_bytes} B"
    val = float(size_bytes)
    for unit in ["KB", "MB", "GB", "TB"]:
        val /= 1024.0
        if val < 1024.0 or unit == "TB":
            return f"{val:.1f} {unit}"
    return f"{val:.1f} PB"


class ArchiveTreeWidgetItem(QTreeWidgetItem):
    """QTreeWidgetItem supporting accurate numerical comparison for size and ratio columns."""

    def __lt__(self, other: QTreeWidgetItem) -> bool:
        tree = self.treeWidget()
        col = tree.sortColumn() if tree else 0
        if col in (1, 2, 3):
            val1 = self.data(col, Qt.ItemDataRole.UserRole)
            val2 = other.data(col, Qt.ItemDataRole.UserRole)
            if val1 is not None and val2 is not None:
                try:
                    return float(val1) < float(val2)
                except (ValueError, TypeError):
                    pass
        return self.text(col) < other.text(col)


class ArchiveInspectorPanel(BaseViewerPanel):
    """Panel displaying archive manifest, hierarchical tree view, safe preview, and extraction."""

    SUPPORTED_EXTENSIONS = LISTABLE_EXTENSIONS
    #: Tree rows added per event-loop turn while a listing arrives.
    ROWS_PER_TURN: int = 500
    #: Most entries shown for one archive.
    MAX_ENTRIES: int = MAX_LISTED_ENTRIES
    #: Maximum single-member size allowed for in-archive preview.
    MAX_PREVIEW_MEMBER_BYTES: int = MAX_PREVIEW_MEMBER_BYTES

    CAPABILITIES = ViewerCapabilities.SEARCH
    REUSABLE = True

    #: Emitted with ``vfs://{abs_path}/`` when user clicks "Browse in Panel".
    browse_archive_requested = Signal(str)
    #: Emitted with the extracted temp path when an in-archive preview opens.
    preview_opened = Signal(str)
    #: Emitted with ``(extracted_count, dest_dir)`` when extraction completes.
    extraction_finished = Signal(int, str)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("ArchiveInspectorPanel")

        self.filepath: str = ""
        self._entries: list[tuple[str, int, int, str, str, bool]] = []
        self._encrypted_names: set[str] = set()
        self._all_items: list[QTreeWidgetItem] = []
        self._truncated: bool = False
        self._package: dict[str, str] = {}
        self._tree_mode: bool = False
        self._archive_file_size: int = 0
        self._archive_ext: str = ""

        # Session password cache (cleared on load of different archive or cleanup)
        self._password: Optional[str] = None
        self._needs_password_for_listing: bool = False

        # Background listing state
        self._listing_job = PanelJobSlot(self)
        # Members waiting for a tree row; added in slices so the window stays responsive.
        self._pending_rows: deque[Entry] = deque()
        self._finished_listing: Optional[tuple[ArchiveListing, int, str]] = None
        self._row_timer = QTimer(self)
        self._row_timer.timeout.connect(self._add_pending_rows)

        # Archives inside this one
        self._nested_job = PanelJobSlot(self)
        self._member_to_reveal: str = ""

        # Background extraction state
        self._extract_generation: int = 0
        self._extract_cancel: Optional[threading.Event] = None
        self._extract_signals: dict[int, QObject] = {}
        self._pending_extract_request: Optional[tuple[str, Optional[list[str]]]] = None

        # Managed preview temp dirs & child preview windows
        self._preview_temp_dirs: list[str] = []
        self._preview_dialogs: list[QWidget] = []

        self._summary_stats: Optional[tuple[int, int, int, int]] = None
        self._updating_theme: bool = False
        self._theme_connected: bool = False

        self._setup_ui()
        self._connect_signals()

    def _is_dark_theme(self) -> bool:
        if ThemeManager.instance().is_dark():
            return True
        app = QApplication.instance()
        if app is not None and app.palette().window().color().lightness() < 128:
            return True
        return self.palette().color(QPalette.ColorRole.Window).lightness() < 128

    def _apply_theme(self) -> None:
        """Apply theme-aware colors to error banner, summary header, and labels."""
        if self._updating_theme:
            return
        self._updating_theme = True
        try:
            dark = self._is_dark_theme()
            if dark:
                err_bg, err_border, err_fg = "#3b1d20", "#7f2f35", "#ffb4ab"
                card_bg, card_border = "#25272b", "#3a3d42"
                badge_bg, badge_fg = "#006bd6", "#ffffff"
                stats_fg = "#f2f2f7"
            else:
                err_bg, err_border, err_fg = "#ffebe9", "#ff8182", "#cf222e"
                card_bg, card_border = "#f6f8fa", "#d0d7de"
                badge_bg, badge_fg = "#0969da", "#ffffff"
                stats_fg = "#24292e"

            self.error_banner.setStyleSheet(
                f"QFrame#ArchiveErrorBanner {{ background-color: {err_bg}; border-bottom: 1px solid {err_border}; }}"
            )
            self.error_label.setStyleSheet(f"color: {err_fg}; font-weight: 500; background: transparent;")
            self.summary_card.setStyleSheet(
                f"QFrame#ArchiveSummaryCard {{ background-color: {card_bg}; border-bottom: 1px solid {card_border}; padding: 4px; }}"
            )
            self.format_badge.setStyleSheet(
                f"background-color: {badge_bg}; color: {badge_fg}; font-weight: 600; "
                f"border-radius: 4px; padding: 3px 8px; font-size: {font_px('caption')}px;"
            )
            self.summary_stats_label.setStyleSheet(
                f"color: {stats_fg}; font-size: {font_px('body')}px; font-weight: 500; background: transparent;"
            )
            self.package_card.apply_palette(viewer_palette())
            self.type_bar.apply_palette(viewer_palette())
            self.trail.apply_palette(viewer_palette())
            self.action_status_label.setStyleSheet(
                f"color: {stats_fg}; font-size: {font_px('footnote')}px; background: transparent;"
            )
        finally:
            self._updating_theme = False

    def _connect_theme_signal(self) -> None:
        if self._theme_connected:
            return
        ThemeManager.instance().theme_changed.connect(self._on_theme_changed)
        self._theme_connected = True

    def _disconnect_theme_signal(self) -> None:
        if not self._theme_connected:
            return
        self._theme_connected = False
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            try:
                ThemeManager.instance().theme_changed.disconnect(self._on_theme_changed)
            except (RuntimeError, TypeError):
                pass

    def _on_theme_changed(self, _theme: str = "") -> None:
        self._apply_theme()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.ThemeChange):
            self._apply_theme()

    def closeEvent(self, event) -> None:
        self._disconnect_theme_signal()
        super().closeEvent(event)

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # 1. Error Banner (with optional Enter Password button for encrypted headers)
        self.error_banner = QFrame(self)
        self.error_banner.setObjectName("ArchiveErrorBanner")
        eb_layout = QHBoxLayout(self.error_banner)
        eb_layout.setContentsMargins(*insets("lg", "sm"))
        self.error_label = QLabel(self.error_banner)
        self.error_label.setWordWrap(True)
        eb_layout.addWidget(self.error_label, 1)

        self.btn_enter_password = QPushButton(tr("Enter Password…"), self.error_banner)
        self.btn_enter_password.setObjectName("ArchivePasswordButton")
        self.btn_enter_password.hide()
        eb_layout.addWidget(self.btn_enter_password)

        self.error_banner.hide()
        layout.addWidget(self.error_banner)

        self.trail = ArchiveTrail(self)
        layout.addWidget(self.trail)

        # 2. Summary Card Header + Action Toolbar Row
        self.summary_card = QFrame(self)
        self.summary_card.setObjectName("ArchiveSummaryCard")
        card_vbox = QVBoxLayout(self.summary_card)
        card_vbox.setContentsMargins(*insets("lg", "sm"))
        card_vbox.setSpacing(space("sm"))

        sc_layout = QHBoxLayout()
        sc_layout.setContentsMargins(0, 0, 0, 0)
        sc_layout.setSpacing(space("lg"))

        self.format_badge = QLabel(self.summary_card)
        sc_layout.addWidget(self.format_badge)

        self.summary_stats_label = QLabel("", self.summary_card)
        sc_layout.addWidget(self.summary_stats_label)

        sc_layout.addStretch(1)

        self.filter_edit = QLineEdit(self.summary_card)
        filter_holder = tr("Filter files (⌘F)...") if sys.platform == "darwin" else tr("Filter files (Ctrl+F)...")
        self.filter_edit.setPlaceholderText(filter_holder)
        self.filter_edit.setClearButtonEnabled(True)
        self.filter_edit.setMaximumWidth(260)
        sc_layout.addWidget(self.filter_edit)
        card_vbox.addLayout(sc_layout)

        # Action toolbar row
        actions_layout = QHBoxLayout()
        actions_layout.setContentsMargins(0, 0, 0, 0)
        actions_layout.setSpacing(space("sm"))

        self.btn_view_mode = QPushButton(tr("Tree View"), self.summary_card)
        self.btn_view_mode.setObjectName("ArchiveViewModeButton")
        self.btn_view_mode.setCheckable(True)
        self.btn_view_mode.setChecked(False)
        actions_layout.addWidget(self.btn_view_mode)

        self.btn_preview = QPushButton(tr("Preview"), self.summary_card)
        self.btn_preview.setObjectName("ArchivePreviewButton")
        actions_layout.addWidget(self.btn_preview)

        self.btn_extract_selected = QPushButton(tr("Extract Selected…"), self.summary_card)
        self.btn_extract_selected.setObjectName("ArchiveExtractSelectedButton")
        actions_layout.addWidget(self.btn_extract_selected)

        self.btn_extract_all = QPushButton(tr("Extract All…"), self.summary_card)
        self.btn_extract_all.setObjectName("ArchiveExtractAllButton")
        actions_layout.addWidget(self.btn_extract_all)

        self.btn_browse_vfs = QPushButton(tr("Browse in Panel"), self.summary_card)
        self.btn_browse_vfs.setObjectName("ArchiveBrowseVfsButton")
        actions_layout.addWidget(self.btn_browse_vfs)

        actions_layout.addStretch(1)

        self.action_status_label = QLabel("", self.summary_card)
        self.action_status_label.setObjectName("ArchiveActionStatusLabel")
        actions_layout.addWidget(self.action_status_label)
        card_vbox.addLayout(actions_layout)

        layout.addWidget(self.summary_card)

        self.type_bar = ArchiveTypeBar(self.summary_card)
        card_vbox.addWidget(self.type_bar)

        self.package_card = CardArea(1, self)
        self.package_card.setFixedHeight(150)
        self.package_card.hide()
        layout.addWidget(self.package_card)

        # 3. File List / Hierarchical Tree Widget
        self.tree = QTreeWidget(self)
        self.tree.setHeaderLabels([
            tr("Name"),
            tr("Size"),
            tr("Packed"),
            tr("Ratio"),
            tr("Modified"),
            tr("CRC / Mode"),
        ])
        self.tree.setAlternatingRowColors(True)
        self.tree.setSortingEnabled(True)
        # Archive order until a header is clicked; sorting 100,000 members takes seconds.
        self.tree.sortByColumn(-1, Qt.SortOrder.AscendingOrder)
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.tree.setRootIsDecorated(False)

        header = self.tree.header()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)

        self.tree.setColumnWidth(1, 100)
        self.tree.setColumnWidth(2, 100)
        self.tree.setColumnWidth(3, 80)
        self.tree.setColumnWidth(4, 150)

        mono_font = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        mono_font.setPointSize(11)
        self.tree.setFont(mono_font)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)

        layout.addWidget(self.tree, 1)
        self._apply_theme()

    def _connect_signals(self) -> None:
        self.filter_edit.textChanged.connect(self._apply_filter)
        self.tree.customContextMenuRequested.connect(self._show_context_menu)
        self.tree.itemDoubleClicked.connect(self._on_item_double_clicked)
        self.btn_view_mode.toggled.connect(self.set_view_mode)
        self.btn_preview.clicked.connect(self.preview_selected_member)
        self.btn_extract_selected.clicked.connect(self.extract_selected_dialog)
        self.btn_extract_all.clicked.connect(self.extract_all_dialog)
        self.btn_browse_vfs.clicked.connect(self.request_browse_in_panel)
        self.btn_enter_password.clicked.connect(self.request_password_and_reload)
        self.type_bar.changed.connect(self._apply_filter)
        self.trail.level_chosen.connect(self.return_to_level)
        QShortcut(QKeySequence.StandardKey.Find, self, self.show_search_bar)
        self._connect_theme_signal()

    # ------------------------------------------------------------------
    # View mode (Tree vs Flat)
    # ------------------------------------------------------------------

    @property
    def is_tree_mode(self) -> bool:
        return self._tree_mode

    def set_view_mode(self, tree_mode: bool) -> None:
        """Toggle between hierarchical Tree View (True) and Flat List View (False)."""
        tree_mode = bool(tree_mode)
        if self._tree_mode == tree_mode:
            return
        self._tree_mode = tree_mode
        self.btn_view_mode.blockSignals(True)
        try:
            self.btn_view_mode.setChecked(tree_mode)
        finally:
            self.btn_view_mode.blockSignals(False)
        self._update_view_mode_button_text()
        self.tree.setRootIsDecorated(tree_mode)
        if self._finished_listing is not None:
            listing, size, ext = self._finished_listing
            self._drop_pending_rows()
            self._show_listing(listing, size, ext)
        elif self._entries:
            self._drop_pending_rows()
            self._rebuild_tree_view()
            self._apply_filter()

    def _update_view_mode_button_text(self) -> None:
        if self._tree_mode:
            self.btn_view_mode.setText(tr("Flat List"))
            self.btn_view_mode.setToolTip(tr("Switch to flat file list view"))
        else:
            self.btn_view_mode.setText(tr("Tree View"))
            self.btn_view_mode.setToolTip(tr("Switch to hierarchical directory tree view"))

    # ------------------------------------------------------------------
    # Search / Filter
    # ------------------------------------------------------------------

    def show_search_bar(self) -> None:
        self.filter_edit.setFocus()
        self.filter_edit.selectAll()

    def _is_wanted(self, item: QTreeWidgetItem, query: str) -> bool:
        """True when the filters let *item* itself through."""
        name = str(item.data(0, ROLE_FULL_PATH) or "")
        if query and query not in name.lower():
            return False
        if not self.type_bar.is_filtering:
            return True
        return not item.data(0, ROLE_IS_DIR) and self.type_bar.accepts(
            name, item.data(1, Qt.ItemDataRole.UserRole) or 0)

    def _apply_filter(self) -> None:
        query = self.filter_edit.text().strip().lower()
        if not self._tree_mode:
            for item in self._all_items:
                item.setHidden(not self._is_wanted(item, query))
            return

        def _filter_node(item: QTreeWidgetItem) -> bool:
            own_match = self._is_wanted(item, query)
            child_match = False
            for i in range(item.childCount()):
                if _filter_node(item.child(i)):
                    child_match = True
            visible = own_match or child_match
            item.setHidden(not visible)
            if child_match and (query or self.type_bar.is_filtering):
                item.setExpanded(True)
            return visible

        for i in range(self.tree.topLevelItemCount()):
            _filter_node(self.tree.topLevelItem(i))

    # ------------------------------------------------------------------
    # Password prompt & session cache
    # ------------------------------------------------------------------

    @property
    def session_password(self) -> Optional[str]:
        return self._password

    def prompt_for_password(self, reason: str = "") -> Optional[str]:
        """Ask the user for an archive password using QInputDialog in Password echo mode."""
        prompt_text = reason or tr("Enter password for archive:")
        pwd, ok = QInputDialog.getText(
            self,
            tr("Archive Password"),
            prompt_text,
            QLineEdit.EchoMode.Password,
            "",
        )
        if not ok or not pwd:
            return None
        self._password = pwd
        return pwd

    def request_password_and_reload(self) -> bool:
        """Prompt for a password and reload the current archive."""
        if not self.filepath:
            return False
        pwd = self.prompt_for_password(
            safe_tr("Enter password to open '%s':", os.path.basename(self.filepath))
        )
        if not pwd:
            return False
        self.load(self.filepath, _preserve_password=True)
        return True

    # ------------------------------------------------------------------
    # Safe single-file in-archive preview
    # ------------------------------------------------------------------

    def _selected_member_names(self) -> list[str]:
        names: list[str] = []
        for item in self.tree.selectedItems():
            full_path = item.data(0, ROLE_FULL_PATH)
            if isinstance(full_path, str) and full_path:
                names.append(full_path)
        return names

    def _on_item_double_clicked(self, item: QTreeWidgetItem, _column: int) -> None:
        if not item:
            return
        is_dir = bool(item.data(0, ROLE_IS_DIR))
        if is_dir:
            return
        member_name = item.data(0, ROLE_FULL_PATH)
        if isinstance(member_name, str) and member_name:
            self.open_member(member_name)

    def open_member(self, member_name: str) -> Optional[str]:
        """List an archive inside this archive, or preview any other file."""
        if is_archive_name(member_name):
            self.open_nested(member_name)
            return None
        return self.preview_member(member_name)

    # ------------------------------------------------------------------
    # Archives inside archives
    # ------------------------------------------------------------------

    def open_nested(self, member_name: str, password: Optional[str] = None) -> None:
        """Unpack the archive *member_name* to a temporary folder and list it in this panel."""
        self.error_banner.hide()
        if len(self.trail.levels) > MAX_NESTING:
            self._show_error(safe_tr("Archives inside archives open only %d levels deep.", MAX_NESTING))
            return
        outer, limit = self.filepath, max(0, self.trail.remaining_bytes)
        password = password or self._password
        temp_dir = make_archive_temp_dir()

        def work(context: JobContext) -> str:
            try:
                _dir, path = extract_member_for_preview(
                    outer, member_name, password=password, max_bytes=limit, temp_dir=temp_dir)
                context.check()
                return path
            except BaseException:
                shutil.rmtree(temp_dir, ignore_errors=True)
                raise

        def show(path: str) -> None:
            self._preview_temp_dirs.remove(temp_dir)
            self.trail.levels[-1].password = password
            self.trail.enter(ArchiveLevel(path, member_name, temp_dir, os.path.getsize(path)))
            self._reset_filters()
            self.load(path)

        def fail(error: Exception) -> None:
            self._preview_temp_dirs.remove(temp_dir)
            self.action_status_label.setText("")
            if isinstance(error, ArchivePasswordError):
                entered = self.prompt_for_password(
                    safe_tr("Enter password to open '%s':", os.path.basename(member_name)))
                if entered:
                    self.open_nested(member_name, entered)
                return
            self._show_member_error(error, member_name, limit)

        self._preview_temp_dirs.append(temp_dir)
        self.action_status_label.setText(tr("Reading archive…"))
        self._nested_job.start(work, on_done=show, on_error=fail)

    def return_to_level(self, index: int) -> None:
        """Go back to an outer archive, to the member that was opened there."""
        if not 0 <= index < len(self.trail.levels) - 1:
            return
        self._cancel_listing()
        self._cancel_extraction()
        left = self.trail.cut(index + 1)
        level = self.trail.levels[-1]
        self._reset_filters()
        self.filepath, self._password = level.path, level.password
        self.load(level.path, _preserve_password=True)
        self._member_to_reveal = left.member if left is not None else ""

    def _reset_filters(self) -> None:
        self.filter_edit.clear()
        self.type_bar.reset()

    def _reveal_member(self) -> None:
        name, self._member_to_reveal = self._member_to_reveal, ""
        item = next((i for i in self._all_items if i.data(0, ROLE_FULL_PATH) == name), None) if name else None
        if item is not None:
            self.tree.setCurrentItem(item)
            self.tree.scrollToItem(item, QAbstractItemView.ScrollHint.PositionAtCenter)

    def _show_member_error(self, error: Exception, member_name: str, limit: int) -> None:
        if isinstance(error, UnsafeArchivePathError):
            _log.warning("Rejected unsafe archive path %r: %s", member_name, error)
            self._show_error(safe_tr("Blocked unsafe archive path: %s", member_name))
        elif isinstance(error, ArchivePreviewTooLargeError):
            self._show_error(
                safe_tr("Cannot preview '%s': exceeds %s preview limit. Extract the file instead.",
                        os.path.basename(member_name), _format_size(limit)))
        else:
            _log.warning("Failed to extract preview for %r: %s", member_name, error)
            self._show_error(safe_tr("Could not preview file: %s", str(error)))

    def preview_selected_member(self) -> Optional[str]:
        """Preview the currently selected file member in a safe UniversalViewerDialog."""
        item = self.tree.currentItem()
        if item is None:
            selected = self.tree.selectedItems()
            item = selected[0] if selected else None
        if item is None or bool(item.data(0, ROLE_IS_DIR)):
            return None
        member_name = item.data(0, ROLE_FULL_PATH)
        if not isinstance(member_name, str) or not member_name:
            return None
        return self.open_member(member_name)

    def preview_member(self, member_name: str, *, open_dialog: bool = True) -> Optional[str]:
        """Safely extract *member_name* (with Zip-Slip & size cap checks) and preview it.

        Returns the extracted file path on success, or ``None`` if rejected/cancelled.
        """
        if not self.filepath or not member_name:
            return None

        self.error_banner.hide()
        self.btn_enter_password.hide()

        attempt_pwd = self._password
        for attempt in range(2):
            try:
                temp_dir, extracted_path = extract_member_for_preview(
                    self.filepath,
                    member_name,
                    password=attempt_pwd,
                    max_bytes=self.MAX_PREVIEW_MEMBER_BYTES,
                )
            except ArchivePasswordRequired:
                if attempt > 0:
                    self._show_error(tr("Password is required to preview this encrypted file."))
                    return None
                attempt_pwd = self.prompt_for_password(
                    safe_tr("Enter password to preview '%s':", os.path.basename(member_name))
                )
                if not attempt_pwd:
                    return None
                continue
            except ArchiveWrongPassword:
                self._password = None
                if attempt > 0:
                    self._show_error(tr("Incorrect password for encrypted archive member."))
                    return None
                attempt_pwd = self.prompt_for_password(
                    safe_tr("Incorrect password. Enter password for '%s':", os.path.basename(member_name))
                )
                if not attempt_pwd:
                    self._show_error(tr("Incorrect password for encrypted archive member."))
                    return None
                continue
            except Exception as exc:
                self._show_member_error(exc, member_name, self.MAX_PREVIEW_MEMBER_BYTES)
                return None

            self._preview_temp_dirs.append(temp_dir)
            if open_dialog:
                self._open_preview_dialog(extracted_path, temp_dir)
            self.preview_opened.emit(extracted_path)
            return extracted_path
        return None

    def _open_preview_dialog(self, extracted_path: str, temp_dir: str) -> None:
        from .dialog import UniversalViewerDialog

        dlg = UniversalViewerDialog(extracted_path, parent=self.window())
        self._preview_dialogs.append(dlg)

        def _on_preview_closed() -> None:
            if dlg in self._preview_dialogs:
                self._preview_dialogs.remove(dlg)
            self._remove_preview_temp_dir(temp_dir)

        dlg.closed.connect(_on_preview_closed, Qt.ConnectionType.SingleShotConnection)
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()

    def _remove_preview_temp_dir(self, temp_dir: str) -> None:
        if temp_dir in self._preview_temp_dirs:
            self._preview_temp_dirs.remove(temp_dir)
        shutil.rmtree(temp_dir, ignore_errors=True)

    def _cleanup_preview_resources(self) -> None:
        for dlg in list(self._preview_dialogs):
            try:
                dlg.close()
            except RuntimeError:
                pass
        self._preview_dialogs.clear()
        for temp_dir in list(self._preview_temp_dirs):
            shutil.rmtree(temp_dir, ignore_errors=True)
        self._preview_temp_dirs.clear()

    # ------------------------------------------------------------------
    # Extract Selected / Extract All
    # ------------------------------------------------------------------

    @property
    def is_extracting(self) -> bool:
        return self._extract_cancel is not None and not self._extract_cancel.is_set()

    def _cancel_extraction(self) -> None:
        if self._extract_cancel is not None:
            self._extract_cancel.set()
            self._extract_cancel = None
        self._extract_generation += 1
        self._extract_signals.clear()

    def _default_destination(self) -> str:
        """The folder of the archive file, also while an archive inside it is shown."""
        return os.path.dirname(self.trail.levels[0].path) if self.trail.levels else ""

    def extract_selected_dialog(self) -> None:
        selected = self._selected_member_names()
        if not selected:
            return
        dest = QFileDialog.getExistingDirectory(
            self,
            tr("Extract Selected Items To…"),
            self._default_destination(),
        )
        if dest:
            self.extract_to_directory(dest, member_names=selected)

    def extract_all_dialog(self) -> None:
        if not self.filepath:
            return
        dest = QFileDialog.getExistingDirectory(
            self,
            tr("Extract All Files To…"),
            self._default_destination(),
        )
        if dest:
            self.extract_to_directory(dest, member_names=None)

    def extract_to_directory(
        self,
        dest_dir: str,
        member_names: Optional[Sequence[str]] = None,
    ) -> None:
        """Run safe background extraction of *member_names* (or all entries) into *dest_dir*."""
        if not self.filepath or not dest_dir:
            return
        self._cancel_extraction()
        self.error_banner.hide()
        self.btn_enter_password.hide()

        self._extract_generation += 1
        gen = self._extract_generation
        cancel_ev = threading.Event()
        self._extract_cancel = cancel_ev
        self._pending_extract_request = (
            dest_dir,
            list(member_names) if member_names is not None else None,
        )

        job = _ExtractRunnable(
            self.filepath,
            dest_dir,
            member_names,
            gen,
            cancel_ev,
            password=self._password,
        )
        self._extract_signals[gen] = job.signals
        job.signals.progress.connect(self._on_extract_progress, Qt.ConnectionType.QueuedConnection)
        job.signals.finished.connect(self._on_extract_finished, Qt.ConnectionType.QueuedConnection)
        job.signals.failed.connect(self._on_extract_failed, Qt.ConnectionType.QueuedConnection)

        self.action_status_label.setText(tr("Extracting…"))
        QThreadPool.globalInstance().start(job)

    def _on_extract_progress(self, generation: int, done: int, total: int, _name: str) -> None:
        if generation != self._extract_generation:
            return
        self.action_status_label.setText(safe_tr("Extracting %d/%d…", done, total))

    def _on_extract_finished(self, generation: int, count: int, dest_dir: str) -> None:
        self._extract_signals.pop(generation, None)
        if generation != self._extract_generation:
            return
        self._extract_cancel = None
        self._pending_extract_request = None
        self.action_status_label.setText(safe_tr("Extracted %d items", count))
        self.extraction_finished.emit(count, dest_dir)

    def _on_extract_failed(self, generation: int, message: str, needs_password: bool) -> None:
        self._extract_signals.pop(generation, None)
        if generation != self._extract_generation:
            return
        self._extract_cancel = None
        pending = self._pending_extract_request
        self._pending_extract_request = None
        self.action_status_label.setText("")

        if needs_password and pending is not None:
            self._password = None
            pwd = self.prompt_for_password(
                safe_tr("Enter password to extract from '%s':", os.path.basename(self.filepath))
            )
            if pwd:
                dest_dir, member_names = pending
                self.extract_to_directory(dest_dir, member_names=member_names)
                return

        self._show_error(safe_tr("Extraction failed: %s", message))

    # ------------------------------------------------------------------
    # Browse in Panel (vfs://)
    # ------------------------------------------------------------------

    def get_vfs_uri(self) -> Optional[str]:
        if not self.filepath:
            return None
        uri = archive_vfs_uri(self.filepath)
        if uri:
            return uri
        return f"vfs://{os.path.abspath(self.filepath)}/"

    def request_browse_in_panel(self) -> Optional[str]:
        """Emit ``browse_archive_requested`` with the archive's ``vfs://`` URI."""
        uri = self.get_vfs_uri()
        if uri:
            self.browse_archive_requested.emit(uri)
        return uri

    # ------------------------------------------------------------------
    # Context Menu & Clipboard
    # ------------------------------------------------------------------

    def _show_context_menu(self, pos) -> None:
        item = self.tree.itemAt(pos)
        menu = QMenu(self)

        if item is not None:
            is_dir = bool(item.data(0, ROLE_IS_DIR))
            full_path = str(item.data(0, ROLE_FULL_PATH) or item.text(0))

            if not is_dir:
                action_preview = QAction(tr("Preview File"), menu)
                action_preview.triggered.connect(lambda: self.open_member(full_path))
                menu.addAction(action_preview)

            action_extract_sel = QAction(
                tr("Extract Folder…") if is_dir else tr("Extract Selected…"),
                menu,
            )
            action_extract_sel.triggered.connect(self.extract_selected_dialog)
            menu.addAction(action_extract_sel)

            menu.addSeparator()

            action_copy_name = QAction(tr("Copy Name"), menu)
            action_copy_name.triggered.connect(lambda: self._copy_to_clipboard(full_path))
            menu.addAction(action_copy_name)

            size_text = item.text(1)
            if size_text and size_text != "-":
                action_copy_size = QAction(safe_tr("Copy Size (%s)", size_text), menu)
                action_copy_size.triggered.connect(lambda: self._copy_to_clipboard(size_text))
                menu.addAction(action_copy_size)

            menu.addSeparator()

        action_extract_all = QAction(tr("Extract All…"), menu)
        action_extract_all.triggered.connect(self.extract_all_dialog)
        menu.addAction(action_extract_all)

        if self._can_browse():
            action_browse = QAction(tr("Browse in Panel (vfs://)"), menu)
            action_browse.triggered.connect(self.request_browse_in_panel)
            menu.addAction(action_browse)

        menu.exec(self.tree.viewport().mapToGlobal(pos))

    def _copy_to_clipboard(self, text: str) -> None:
        if text:
            clipboard = QApplication.clipboard()
            if clipboard:
                clipboard.setText(text)

    def _show_error(self, message: str, *, show_password_button: bool = False) -> None:
        self.error_label.setText(message)
        self.btn_enter_password.setVisible(show_password_button)
        self.error_banner.show()

    # ------------------------------------------------------------------
    # Loading & Listing
    # ------------------------------------------------------------------

    def load(self, filepath: str, *, _preserve_password: bool = False) -> None:
        self._connect_theme_signal()
        self._cancel_listing()
        self._cancel_extraction()
        self._nested_job.cancel()
        self._member_to_reveal = ""
        if not self.trail.levels or self.trail.levels[-1].path != filepath:
            self.trail.start(filepath)
        self.type_bar.set_shares([])
        if not _preserve_password or filepath != self.filepath:
            self._password = None
        self._needs_password_for_listing = False

        self.filepath = filepath
        self._is_loaded = True
        self.error_banner.hide()
        self.btn_enter_password.hide()
        self.action_status_label.setText("")
        self.tree.clear()
        self._entries.clear()
        self._encrypted_names.clear()
        self._all_items.clear()
        self._summary_stats = None
        self._truncated = False
        self._show_package({})
        self.btn_browse_vfs.setVisible(self._can_browse())
        self.summary_stats_label.setText("")
        self.format_badge.setText("")

        try:
            st = os.stat(filepath)
        except OSError:
            self._show_error(tr("Archive file is empty or missing."))
            return

        if not stat.S_ISREG(st.st_mode):
            self._show_error(safe_tr("Skipped special file '%s': not a regular file", filepath))
            return

        if st.st_size == 0:
            self._show_error(tr("Archive file is empty or missing."))
            return

        ext = os.path.splitext(filepath)[1].lower()
        self._archive_file_size = st.st_size
        self._archive_ext = ext
        self.format_badge.setText(ext.upper().replace(".", "") or "-")

        password = self._password
        self.summary_stats_label.setText(tr("Reading archive…"))
        self._listing_job.start(
            lambda ctx: self._read_listing(ctx, filepath, self.MAX_ENTRIES, password),
            on_partial=self._append_batch,
            on_done=lambda listing: self._on_listing_finished(listing, st.st_size, ext),
            on_error=self._on_listing_failed,
        )

    @staticmethod
    def _read_listing(
        ctx: JobContext, filepath: str, max_entries: int, password: Optional[str]
    ) -> ArchiveListing:
        """Worker side of :meth:`load`."""
        try:
            return list_archive(
                filepath,
                cancelled=ctx.cancelled,
                max_entries=max_entries,
                password=password,
                on_batch=lambda entries, names: ctx.publish(_ListingBatch(entries, names)),
            )
        except ListingCancelled:
            raise JobCancelled from None

    @property
    def is_listing(self) -> bool:
        """True while a background listing is running."""
        return self._listing_job.is_running

    @property
    def is_loading(self) -> bool:
        return self._listing_job.is_running or self._row_timer.isActive()

    def _cancel_listing(self) -> None:
        self._listing_job.cancel()
        self._drop_pending_rows()

    def _drop_pending_rows(self) -> None:
        self._row_timer.stop()
        self._pending_rows.clear()
        self._finished_listing = None

    def _append_batch(self, batch: _ListingBatch) -> None:
        """Show members as they arrive; folder totals need the whole archive, so the tree waits."""
        self._entries.extend(batch.entries)
        self._encrypted_names |= batch.encrypted_names
        if not self._tree_mode:
            self._pending_rows.extend(batch.entries)
            self._row_timer.start(0)

    def _add_pending_rows(self) -> None:
        count = min(self.ROWS_PER_TURN, len(self._pending_rows))
        if count:
            self.tree.setSortingEnabled(False)
            self._populate_flat_list([self._pending_rows.popleft() for _ in range(count)])
            if self.filter_edit.text() or self.type_bar.is_filtering:
                self._apply_filter()
        if not self._pending_rows:
            self._row_timer.stop()
            if self._finished_listing is not None:
                finished, self._finished_listing = self._finished_listing, None
                self._show_listing(*finished)

    def _on_listing_finished(self, listing: ArchiveListing, size: int, ext: str) -> None:
        streamed = len(self._all_items) + len(self._pending_rows)
        if not self._tree_mode and 0 < streamed <= len(listing.entries):
            # Rows follow the listing's order, so only the tail is missing.
            self._pending_rows.extend(listing.entries[streamed:])
            self._encrypted_names = set(listing.encrypted_names)
            self._finished_listing = (listing, size, ext)
            self._row_timer.start(0)
            return
        self._drop_pending_rows()
        self._show_listing(listing, size, ext)

    def _on_listing_failed(self, error: Exception) -> None:
        needs_password = isinstance(error, ArchivePasswordError)
        _log.warning("Failed to inspect archive %s: %s", self.filepath, error)
        self.summary_stats_label.setText("")
        self._summary_stats = None
        self._needs_password_for_listing = needs_password
        message = str(error) if isinstance(error, MissingPackageError) else safe_tr("Could not read archive: %s", str(error))
        self._show_error(message, show_password_button=needs_password)
        if needs_password:
            self._password = None
            # Only auto-prompt when interactively visible; hidden loads keep banner non-blocking.
            if self.isVisible():
                self.request_password_and_reload()

    def _show_listing(self, listing: ArchiveListing, size: int, ext: str) -> None:
        streamed = not self._tree_mode and len(self._all_items) == len(listing.entries)
        self._entries = list(listing.entries)
        self._encrypted_names = set(listing.encrypted_names)
        self._truncated = listing.truncated
        self._show_package(listing.package)
        self._archive_file_size = size
        self._archive_ext = ext
        if streamed and self._all_items:
            self.tree.setSortingEnabled(True)
            self._count_entries()
        else:
            # Short archives finish before the first batch.
            self._rebuild_tree_view()
        if not self.type_bar.is_filtering:
            self.type_bar.set_shares(shares_by_kind(self._entries))
        self._apply_filter()
        self._reveal_member()
        if listing.truncated:
            self._show_error(safe_tr("Showing the first %d entries only.", self.MAX_ENTRIES))

    def _can_browse(self) -> bool:
        """File panels cannot open packages, or archives inside archives, as folders."""
        packages = self.filepath.lower().endswith((".deb", ".rpm"))
        return not self.trail.is_nested and not packages and not library_format(self.filepath)

    def _show_package(self, package: dict[str, str]) -> None:
        """Show what a package says about itself above its files."""
        self._package = package
        self.package_card.setVisible(bool(package))
        if not package:
            self.package_card.clear_cards()
            return
        size = package.get("Installed-Size", "")
        size = _format_size(int(size) * 1024) if size.isdecimal() else size
        self.package_card.set_card(0, package.get("Package", ""), [
            Fact(tr("Version"), package.get("Version", "")),
            Fact(tr("Architecture"), package.get("Architecture", "")),
            Fact(tr("Maintainer"), package.get("Maintainer", "")),
            Fact(tr("Installed size"), size),
            Fact(tr("License"), package.get("License", "")),
            Fact("URL", package.get("Homepage", "")),
            Fact(tr("Requires"), package.get("Depends", "")),
            Fact(tr("Description"), package.get("Description", "")),
        ])

    def _rebuild_tree_view(self) -> None:
        self.tree.clear()
        self._all_items.clear()
        self.format_badge.setText(self._archive_ext.upper().replace(".", ""))

        self.tree.setSortingEnabled(False)
        self.tree.setUpdatesEnabled(False)
        try:
            if self._tree_mode:
                self._populate_hierarchical_tree()
            else:
                self._populate_flat_list(self._entries)
        finally:
            self.tree.setUpdatesEnabled(True)
            self.tree.setSortingEnabled(True)

        self._count_entries()

    def _count_entries(self) -> None:
        total_uncompressed = 0
        total_files = 0
        total_dirs = 0
        for _name, size, _packed, _dt, _crc_mode, is_dir in self._entries:
            if is_dir:
                total_dirs += 1
            else:
                total_files += 1
                total_uncompressed += size
        self._summary_stats = (total_files, total_dirs, total_uncompressed, self._archive_file_size)
        self._update_summary_stats()

    def _populate_flat_list(self, entries: Sequence[Entry]) -> None:
        for name, size, packed, dt, crc_mode, is_dir in entries:
            pct = 0.0
            is_encrypted = (name in self._encrypted_names) or ("🔒" in crc_mode)
            if is_dir:
                ratio_str = "-"
                size_str = "-"
                packed_str = "-"
            else:
                size_str = _format_size(size)
                packed_str = _format_size(packed)
                if size > 0:
                    pct = max(0.0, min(100.0, (1.0 - (packed / size)) * 100.0))
                    ratio_str = f"{pct:.1f}%"
                else:
                    ratio_str = "0%"

            if is_dir:
                display_name = f"📁 {name}"
            elif is_encrypted:
                display_name = f"🔒 {name}"
            else:
                display_name = f"📄 {name}"

            item = ArchiveTreeWidgetItem([
                display_name,
                size_str,
                packed_str,
                ratio_str,
                dt,
                crc_mode,
            ])
            item.setTextAlignment(1, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            item.setTextAlignment(2, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            item.setTextAlignment(3, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            item.setData(0, ROLE_FULL_PATH, name)
            item.setData(0, ROLE_IS_DIR, is_dir)
            item.setData(0, ROLE_ENCRYPTED, is_encrypted)
            item.setData(1, Qt.ItemDataRole.UserRole, size if not is_dir else -1)
            item.setData(2, Qt.ItemDataRole.UserRole, packed if not is_dir else -1)
            item.setData(3, Qt.ItemDataRole.UserRole, pct if not is_dir else -1.0)

            self.tree.addTopLevelItem(item)
            self._all_items.append(item)

    def _populate_hierarchical_tree(self) -> None:
        root_node = build_archive_tree(self._entries, self._encrypted_names)

        def _make_item(node: ArchiveTreeNode) -> ArchiveTreeWidgetItem:
            if node.is_dir:
                size_val = node.total_size
                packed_val = node.total_packed
                if size_val > 0:
                    pct = max(0.0, min(100.0, (1.0 - (packed_val / size_val)) * 100.0))
                    ratio_str = f"{pct:.1f}%"
                else:
                    pct = 0.0
                    ratio_str = "-"
                count_suffix = safe_tr("(%d files)", node.file_count)
                display_name = f"📁 {node.name} {count_suffix}"
                item = ArchiveTreeWidgetItem([
                    display_name,
                    _format_size(size_val),
                    _format_size(packed_val),
                    ratio_str,
                    node.modified,
                    node.crc_mode,
                ])
                item.setData(0, ROLE_ITEM_COUNT, node.file_count)
            else:
                size_val = node.size
                packed_val = node.packed
                if size_val > 0:
                    pct = max(0.0, min(100.0, (1.0 - (packed_val / size_val)) * 100.0))
                    ratio_str = f"{pct:.1f}%"
                else:
                    pct = 0.0
                    ratio_str = "0%"
                display_name = f"🔒 {node.name}" if node.encrypted else f"📄 {node.name}"
                item = ArchiveTreeWidgetItem([
                    display_name,
                    _format_size(size_val),
                    _format_size(packed_val),
                    ratio_str,
                    node.modified,
                    node.crc_mode,
                ])

            item.setTextAlignment(1, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            item.setTextAlignment(2, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            item.setTextAlignment(3, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            item.setData(0, ROLE_FULL_PATH, node.full_path)
            item.setData(0, ROLE_IS_DIR, node.is_dir)
            item.setData(0, ROLE_ENCRYPTED, node.encrypted)
            item.setData(1, Qt.ItemDataRole.UserRole, size_val)
            item.setData(2, Qt.ItemDataRole.UserRole, packed_val)
            item.setData(3, Qt.ItemDataRole.UserRole, pct)

            self._all_items.append(item)
            for child in node.sorted_children():
                item.addChild(_make_item(child))
            return item

        for child in root_node.sorted_children():
            self.tree.addTopLevelItem(_make_item(child))

    def _update_summary_stats(self) -> None:
        if self._summary_stats is None:
            self.summary_stats_label.setText("")
            return
        total_files, total_dirs, total_uncompressed, archive_file_size = self._summary_stats
        if total_uncompressed > 0 and archive_file_size > 0:
            saved_pct = max(0.0, min(100.0, (1.0 - (archive_file_size / total_uncompressed)) * 100.0))
            ratio_text = safe_tr("Saved %0.1f%%", saved_pct)
        else:
            ratio_text = "-"

        self.summary_stats_label.setText(
            safe_tr(
                "%d files, %d folders | Total: %s | Packed: %s | %s",
                total_files,
                total_dirs,
                _format_size(total_uncompressed),
                _format_size(archive_file_size),
                ratio_text,
            )
        )

    def cleanup(self) -> None:
        super().cleanup()
        self._cancel_listing()
        self._cancel_extraction()
        self._nested_job.cancel()
        self.trail.start("")
        self.type_bar.set_shares([])
        self._cleanup_preview_resources()
        self._disconnect_theme_signal()
        self._password = None
        self._needs_password_for_listing = False
        self.filter_edit.clear()
        self.tree.clear()
        self._entries.clear()
        self._encrypted_names.clear()
        self._all_items.clear()
        self._summary_stats = None
        self.summary_stats_label.setText("")
        self.action_status_label.setText("")
        self.format_badge.setText("")

    def text_parts(self) -> Iterator[str]:
        yield "\n".join(entry[0] for entry in self._entries)

    def summary_lines(self) -> list[str]:
        return [self.summary_stats_label.text(), *super().summary_lines()]

    def retranslate_ui(self) -> None:
        filter_holder = tr("Filter files (⌘F)...") if sys.platform == "darwin" else tr("Filter files (Ctrl+F)...")
        self.filter_edit.setPlaceholderText(filter_holder)
        self.btn_enter_password.setText(tr("Enter Password…"))
        self._update_view_mode_button_text()
        self.btn_preview.setText(tr("Preview"))
        self.btn_extract_selected.setText(tr("Extract Selected…"))
        self.btn_extract_all.setText(tr("Extract All…"))
        self.btn_browse_vfs.setText(tr("Browse in Panel"))
        self.tree.setHeaderLabels([
            tr("Name"),
            tr("Size"),
            tr("Packed"),
            tr("Ratio"),
            tr("Modified"),
            tr("CRC / Mode"),
        ])
        if self._tree_mode and self._entries:
            self._rebuild_tree_view()
            self._apply_filter()
        self._show_package(self._package)
        self._update_summary_stats()
        self.type_bar.retranslate_ui()
        self.trail.retranslate_ui()
