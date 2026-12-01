"""ArchiveInspectorPanel — Fast archive manifest and compression summary viewer."""
from __future__ import annotations

import logging
import os
import stat
import sys
import threading
import warnings
from typing import Optional

from PySide6.QtCore import QEvent, QObject, QRunnable, QThreadPool, Qt, Signal
from PySide6.QtGui import QAction, QFontDatabase, QKeySequence, QPalette, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMenu,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from atbcmder.core.i18n import safe_tr, tr
from atbcmder.core.theme_manager import ThemeManager
from .base_panel import BaseViewerPanel, ViewerCapabilities
from .archive_listing import (
    MAX_ENTRIES as MAX_LISTED_ENTRIES,
    SUPPORTED_EXTENSIONS as LISTABLE_EXTENSIONS,
    ArchiveListing,
    ListingCancelled,
    list_archive,
)
from atbcmder.core.theme_metrics import font_px, insets, space

_log = logging.getLogger(__name__)


class _ListingSignals(QObject):
    finished = Signal(int, object)  # generation, ArchiveListing
    failed = Signal(int, str)       # generation, message


class _ListingRunnable(QRunnable):
    """Lists an archive on a pool thread; stops early when *cancel* is set."""

    def __init__(self, filepath: str, generation: int, cancel: threading.Event, max_entries: int) -> None:
        super().__init__()
        self.signals = _ListingSignals()
        self._filepath = filepath
        self._generation = generation
        self._cancel = cancel
        self._max_entries = max_entries

    def run(self) -> None:
        try:
            listing = list_archive(self._filepath, cancelled=self._cancel.is_set,
                                   max_entries=self._max_entries)
        except ListingCancelled:
            return
        except Exception as exc:  # Reported to the panel as an inline error.
            self.signals.failed.emit(self._generation, str(exc))
            return
        if not self._cancel.is_set():
            self.signals.finished.emit(self._generation, listing)


def _format_size(size_bytes: int) -> str:
    """Format bytes to human readable string (B, KB, MB, GB)."""
    if size_bytes < 0:
        return "-"
    if size_bytes < 1024:
        return f"{size_bytes} B"
    for unit in ["KB", "MB", "GB", "TB"]:
        size_bytes /= 1024.0
        if size_bytes < 1024.0 or unit == "TB":
            return f"{size_bytes:.1f} {unit}"
    return f"{size_bytes:.1f} PB"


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
    """Panel displaying archive manifest, compression ratios, and directory structure."""

    SUPPORTED_EXTENSIONS = LISTABLE_EXTENSIONS
    #: Archives up to this size are listed synchronously; larger ones (and
    #: compressed tarballs that must be decompressed to list) use a worker.
    SYNC_LIST_LIMIT: int = 1024 * 1024
    #: Most entries shown for one archive.
    MAX_ENTRIES: int = MAX_LISTED_ENTRIES

    CAPABILITIES = ViewerCapabilities.SEARCH

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("ArchiveInspectorPanel")

        self._entries: list[tuple[str, int, int, str, str, bool]] = []
        self._all_items: list[QTreeWidgetItem] = []
        self._truncated: bool = False
        self._listing_generation: int = 0
        self._listing_cancel: Optional[threading.Event] = None
        # Signal objects of running jobs, kept alive until they report back.
        self._listing_signals: dict[int, QObject] = {}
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

        # 1. Error Banner
        self.error_banner = QFrame(self)
        self.error_banner.setObjectName("ArchiveErrorBanner")
        eb_layout = QHBoxLayout(self.error_banner)
        eb_layout.setContentsMargins(*insets("lg", "sm"))
        self.error_label = QLabel(self.error_banner)
        eb_layout.addWidget(self.error_label)
        self.error_banner.hide()
        layout.addWidget(self.error_banner)

        # 2. Summary Card Header
        self.summary_card = QFrame(self)
        self.summary_card.setObjectName("ArchiveSummaryCard")
        sc_layout = QHBoxLayout(self.summary_card)
        sc_layout.setContentsMargins(*insets("lg", "md"))
        sc_layout.setSpacing(space("xl"))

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

        layout.addWidget(self.summary_card)

        # 3. File List Tree Widget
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
        QShortcut(QKeySequence.StandardKey.Find, self, self.show_search_bar)
        self._connect_theme_signal()

    def show_search_bar(self) -> None:
        self.filter_edit.setFocus()
        self.filter_edit.selectAll()

    def _show_context_menu(self, pos) -> None:
        item = self.tree.itemAt(pos)
        if not item:
            return

        menu = QMenu(self)
        name = item.data(0, Qt.ItemDataRole.UserRole) or item.text(0)
        action_copy_name = QAction(tr("Copy Name"), menu)
        action_copy_name.triggered.connect(lambda: self._copy_to_clipboard(str(name)))
        menu.addAction(action_copy_name)

        size_text = item.text(1)
        if size_text and size_text != "-":
            action_copy_size = QAction(safe_tr("Copy Size (%s)", size_text), menu)
            action_copy_size.triggered.connect(lambda: self._copy_to_clipboard(size_text))
            menu.addAction(action_copy_size)

        menu.exec(self.tree.viewport().mapToGlobal(pos))

    def _copy_to_clipboard(self, text: str) -> None:
        if text:
            clipboard = QApplication.clipboard()
            if clipboard:
                clipboard.setText(text)

    def _show_error(self, message: str) -> None:
        self.error_label.setText(message)
        self.error_banner.show()

    def load(self, filepath: str) -> None:
        self._connect_theme_signal()
        self._cancel_listing()
        self.filepath = filepath
        self._is_loaded = True
        self.error_banner.hide()
        self.tree.clear()
        self._entries.clear()
        self._all_items.clear()
        self._summary_stats = None
        self._truncated = False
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
        self.format_badge.setText(ext.upper().replace(".", "") or "-")
        if st.st_size <= self.SYNC_LIST_LIMIT:
            # Small archives list instantly; no "reading" flicker.
            try:
                listing = list_archive(filepath, max_entries=self.MAX_ENTRIES)
            except Exception as exc:
                self._on_listing_failed(self._listing_generation, filepath, str(exc))
                return
            self._show_listing(listing, st.st_size, ext)
            return

        self._listing_generation += 1
        generation = self._listing_generation
        cancel_flag = threading.Event()
        self._listing_cancel = cancel_flag
        job = _ListingRunnable(filepath, generation, cancel_flag, self.MAX_ENTRIES)
        job.signals.finished.connect(
            lambda gen, listing, size=st.st_size, ext=ext: self._on_listing_finished(gen, listing, size, ext),
            Qt.ConnectionType.QueuedConnection,
        )
        job.signals.failed.connect(
            lambda gen, message, path=filepath: self._on_listing_failed(gen, path, message),
            Qt.ConnectionType.QueuedConnection,
        )
        self._listing_signals[generation] = job.signals
        self.summary_stats_label.setText(tr("Reading archive…"))
        QThreadPool.globalInstance().start(job)

    @property
    def is_listing(self) -> bool:
        """True while a background listing is running."""
        return self._listing_cancel is not None and not self._listing_cancel.is_set()

    def _cancel_listing(self) -> None:
        if self._listing_cancel is not None:
            self._listing_cancel.set()
            self._listing_cancel = None
        self._listing_generation += 1

    def _on_listing_finished(self, generation: int, listing: object, size: int, ext: str) -> None:
        self._listing_signals.pop(generation, None)
        if generation != self._listing_generation or not isinstance(listing, ArchiveListing):
            return  # superseded by a newer load or cleanup
        self._listing_cancel = None
        self._show_listing(listing, size, ext)

    def _on_listing_failed(self, generation: int, filepath: str, message: str) -> None:
        self._listing_signals.pop(generation, None)
        if generation != self._listing_generation:
            return
        self._listing_cancel = None
        _log.warning("Failed to inspect archive %s: %s", filepath, message)
        self.summary_stats_label.setText("")
        self._summary_stats = None
        self._show_error(safe_tr("Could not read archive: %s", message))

    def _show_listing(self, listing: ArchiveListing, size: int, ext: str) -> None:
        self._entries = list(listing.entries)
        self._truncated = listing.truncated
        self._populate_tree(size, ext)
        if listing.truncated:
            self._show_error(safe_tr("Showing the first %d entries only.", self.MAX_ENTRIES))

    def _populate_tree(self, archive_file_size: int, ext: str) -> None:
        total_uncompressed = 0
        total_files = 0
        total_dirs = 0

        self.format_badge.setText(ext.upper().replace(".", ""))

        self.tree.setSortingEnabled(False)
        self.tree.setUpdatesEnabled(False)

        for name, size, packed, dt, crc_mode, is_dir in self._entries:
            pct = 0.0
            if is_dir:
                total_dirs += 1
                ratio_str = "-"
                size_str = "-"
                packed_str = "-"
            else:
                total_files += 1
                total_uncompressed += size
                size_str = _format_size(size)
                packed_str = _format_size(packed)
                if size > 0:
                    pct = max(0.0, min(100.0, (1.0 - (packed / size)) * 100.0))
                    ratio_str = f"{pct:.1f}%"
                else:
                    ratio_str = "0%"

            display_name = f"📁 {name}" if is_dir else f"📄 {name}"
            item = ArchiveTreeWidgetItem([
                display_name,
                size_str,
                packed_str,
                ratio_str,
                dt,
                crc_mode,
            ])
            # Right-align numeric columns
            item.setTextAlignment(1, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            item.setTextAlignment(2, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            item.setTextAlignment(3, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            item.setData(0, Qt.ItemDataRole.UserRole, name)
            item.setData(1, Qt.ItemDataRole.UserRole, size if not is_dir else -1)
            item.setData(2, Qt.ItemDataRole.UserRole, packed if not is_dir else -1)
            item.setData(3, Qt.ItemDataRole.UserRole, pct if not is_dir else -1.0)

            self.tree.addTopLevelItem(item)
            self._all_items.append(item)

        self.tree.setUpdatesEnabled(True)
        self.tree.setSortingEnabled(True)

        self._summary_stats = (total_files, total_dirs, total_uncompressed, archive_file_size)
        self._update_summary_stats()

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

    def _apply_filter(self) -> None:
        query = self.filter_edit.text().strip().lower()
        for item in self._all_items:
            name = str(item.data(0, Qt.ItemDataRole.UserRole) or "").lower()
            item.setHidden(bool(query and query not in name))

    def cleanup(self) -> None:
        super().cleanup()
        self._cancel_listing()
        self._disconnect_theme_signal()
        self.filter_edit.clear()
        self.tree.clear()
        self._entries.clear()
        self._all_items.clear()
        self._summary_stats = None
        self.summary_stats_label.setText("")
        self.format_badge.setText("")

    def retranslate_ui(self) -> None:
        filter_holder = tr("Filter files (⌘F)...") if sys.platform == "darwin" else tr("Filter files (Ctrl+F)...")
        self.filter_edit.setPlaceholderText(filter_holder)
        self.tree.setHeaderLabels([
            tr("Name"),
            tr("Size"),
            tr("Packed"),
            tr("Ratio"),
            tr("Modified"),
            tr("CRC / Mode"),
        ])
        self._update_summary_stats()
