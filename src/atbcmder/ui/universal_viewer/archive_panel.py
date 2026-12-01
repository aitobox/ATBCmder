"""ArchiveInspectorPanel — Fast archive manifest and compression summary viewer."""
from __future__ import annotations

import bz2
import datetime
import gzip
import logging
import lzma
import os
import stat
import struct
import sys
import tarfile
import warnings
import zipfile
from typing import Optional

from PySide6.QtCore import QEvent, Qt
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

from atbcmder.core.archive_drivers import decode_tar_filename, decode_zip_filename, get_driver
from atbcmder.core.i18n import safe_tr, tr
from atbcmder.core.theme_manager import ThemeManager
from .base_panel import BaseViewerPanel, ViewerCapabilities
from atbcmder.core.theme_metrics import font_px, insets, space

_log = logging.getLogger(__name__)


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

    SUPPORTED_EXTENSIONS = frozenset({
        ".zip", ".tar", ".gz", ".tgz", ".bz2", ".tbz2", ".xz", ".txz", ".7z", ".rar", ".whl", ".jar", ".apk"
    })
    _ZIP_EXTENSIONS = frozenset({".zip", ".whl", ".jar", ".apk"})
    _TAR_EXTENSIONS = frozenset({".tar", ".tgz", ".tbz2", ".txz"})
    _SINGLE_STREAM_EXTENSIONS = frozenset({".gz", ".bz2", ".xz"})
    _TAR_COMPOUND_SUFFIXES = (".tar.gz", ".tar.bz2", ".tar.xz")

    CAPABILITIES = ViewerCapabilities.SEARCH

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("ArchiveInspectorPanel")

        self._entries: list[tuple[str, int, int, str, str, bool]] = []
        self._all_items: list[QTreeWidgetItem] = []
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
        self.filepath = filepath
        self._is_loaded = True
        self.error_banner.hide()
        self.tree.clear()
        self._entries.clear()
        self._all_items.clear()
        self._summary_stats = None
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
        lower_name = os.path.basename(filepath).lower()
        file_size = st.st_size

        try:
            if ext in self._ZIP_EXTENSIONS:
                self._load_zip(filepath)
            elif ext == ".7z":
                self._load_7z(filepath)
            elif ext == ".rar":
                self._load_rar(filepath)
            elif ext in self._TAR_EXTENSIONS or lower_name.endswith(self._TAR_COMPOUND_SUFFIXES):
                self._load_tar(filepath, allow_single_stream=False)
            elif ext in self._SINGLE_STREAM_EXTENSIONS:
                self._load_tar(filepath, allow_single_stream=True)
            else:
                self._load_via_driver(filepath, ext)

            self._populate_tree(file_size, ext)
        except Exception as e:
            _log.warning("Failed to inspect archive %s: %s", filepath, e)
            self.format_badge.setText(ext.upper().replace(".", "") or "-")
            self.summary_stats_label.setText("")
            self._summary_stats = None
            self._show_error(safe_tr("Could not read archive: %s", str(e)))

    def _load_via_driver(self, filepath: str, ext: str) -> None:
        """Delegate supported archive formats to archive_drivers or fail cleanly on unsupported ones."""
        try:
            driver_cls = get_driver(filepath)
        except ValueError as exc:
            raise ValueError(f"{exc} ({ext or os.path.basename(filepath)})") from exc
        driver = driver_cls(filepath, "r")
        try:
            for member in driver.get_members():
                dt = (
                    datetime.datetime.fromtimestamp(member.mtime).strftime("%Y-%m-%d %H:%M:%S")
                    if member.mtime > 0
                    else "-"
                )
                self._entries.append((
                    member.name,
                    member.size,
                    member.size,
                    dt,
                    "-",
                    member.is_dir,
                ))
        finally:
            driver.close()

    def _load_zip(self, filepath: str) -> None:
        with zipfile.ZipFile(filepath, "r") as zf:
            for info in zf.infolist():
                is_dir = info.is_dir()
                try:
                    dt = datetime.datetime(*info.date_time).strftime("%Y-%m-%d %H:%M:%S")
                except Exception:
                    dt = "-"
                crc_str = f"{info.CRC:08X}" if info.CRC else "-"
                filename = decode_zip_filename(info)
                self._entries.append((
                    filename,
                    info.file_size,
                    info.compress_size,
                    dt,
                    crc_str,
                    is_dir,
                ))

    def _load_tar(self, filepath: str, *, allow_single_stream: bool = False) -> None:
        try:
            with tarfile.open(filepath, "r:*", encoding="utf-8", errors="surrogateescape") as tf:
                for member in tf.getmembers():
                    is_dir = member.isdir()
                    try:
                        dt = datetime.datetime.fromtimestamp(member.mtime).strftime("%Y-%m-%d %H:%M:%S")
                    except Exception:
                        dt = "-"
                    mode_str = oct(member.mode)[-4:]
                    member_name = decode_tar_filename(member.name)
                    self._entries.append((
                        member_name,
                        member.size,
                        member.size,  # TAR members are uncompressed within container
                        dt,
                        mode_str,
                        is_dir,
                    ))
        except (tarfile.ReadError, tarfile.CompressionError):
            if not allow_single_stream:
                raise
            self._load_single_compressed(filepath)

    def _load_single_compressed(self, filepath: str) -> None:
        ext = os.path.splitext(filepath)[1].lower()
        if ext not in self._SINGLE_STREAM_EXTENSIONS:
            raise ValueError(f"Unsupported single-stream format: {ext or os.path.basename(filepath)}")

        packed_size = os.path.getsize(filepath)
        try:
            dt = datetime.datetime.fromtimestamp(os.path.getmtime(filepath)).strftime("%Y-%m-%d %H:%M:%S")
        except Exception:
            dt = "-"

        uncompressed_size = packed_size
        inner_name = os.path.basename(filepath)
        if inner_name.lower().endswith(ext):
            inner_name = inner_name[:-len(ext)]

        if ext == ".gz":
            with gzip.open(filepath, "rb") as gf:
                gf.read(1)
            try:
                with open(filepath, "rb") as raw:
                    if packed_size >= 4:
                        raw.seek(-4, os.SEEK_END)
                        uncompressed_size = struct.unpack("<I", raw.read(4))[0]
            except OSError:
                uncompressed_size = packed_size
        elif ext == ".bz2":
            with bz2.open(filepath, "rb") as bf:
                bf.read(1)
        elif ext == ".xz":
            with lzma.open(filepath, "rb") as xf:
                xf.read(1)

        self._entries.append((
            inner_name,
            uncompressed_size,
            packed_size,
            dt,
            "-",
            False,
        ))

    def _load_7z(self, filepath: str) -> None:
        import py7zr

        with py7zr.SevenZipFile(filepath, "r") as sz:
            for f in sz.list():
                is_dir = f.is_directory
                dt = f.creationtime.strftime("%Y-%m-%d %H:%M:%S") if f.creationtime else "-"
                crc_str = f"{f.crc32:08X}" if f.crc32 else "-"
                self._entries.append((
                    f.filename,
                    f.uncompressed or 0,
                    f.compressed or 0,
                    dt,
                    crc_str,
                    is_dir,
                ))

    def _load_rar(self, filepath: str) -> None:
        from atbcmder.core.archive_drivers import RarDriver

        driver = RarDriver(filepath, "r")
        try:
            for member in driver.get_members():
                packed, crc, encrypted = driver.member_details(member)
                dt = (
                    datetime.datetime.fromtimestamp(member.mtime).strftime("%Y-%m-%d %H:%M:%S")
                    if member.mtime > 0
                    else "-"
                )
                crc_str = f"{crc:08X}" if crc and not member.is_dir else "-"
                if encrypted:
                    crc_str = f"🔒 {crc_str}"
                self._entries.append((
                    member.name.rstrip("/"),
                    member.size,
                    0 if member.is_dir else packed,
                    dt,
                    crc_str,
                    member.is_dir,
                ))
        finally:
            driver.close()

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
