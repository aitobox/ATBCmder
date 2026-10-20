"""ArchiveInspectorPanel — Fast archive manifest and compression summary viewer."""
from __future__ import annotations

import datetime
import logging
import os
import sys
import tarfile
import zipfile
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QFontDatabase, QKeySequence, QShortcut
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

from atbcmder.core.archive_drivers import decode_tar_filename, decode_zip_filename
from atbcmder.core.i18n import tr
from .base_panel import BaseViewerPanel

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
        ".zip", ".tar", ".gz", ".tgz", ".bz2", ".tbz2", ".xz", ".txz", ".7z", ".whl", ".jar", ".apk"
    })

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("ArchiveInspectorPanel")

        self._entries: list[tuple[str, int, int, str, str, bool]] = []
        self._all_items: list[QTreeWidgetItem] = []

        self._setup_ui()
        self._connect_signals()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # 1. Error Banner
        self.error_banner = QFrame(self)
        self.error_banner.setObjectName("ArchiveErrorBanner")
        self.error_banner.setStyleSheet("background-color: #ffebe9; border-bottom: 1px solid #ff8182;")
        eb_layout = QHBoxLayout(self.error_banner)
        eb_layout.setContentsMargins(12, 6, 12, 6)
        self.error_label = QLabel(self.error_banner)
        self.error_label.setStyleSheet("color: #cf222e; font-weight: 500;")
        eb_layout.addWidget(self.error_label)
        self.error_banner.hide()
        layout.addWidget(self.error_banner)

        # 2. Summary Card Header
        self.summary_card = QFrame(self)
        self.summary_card.setStyleSheet(
            "background-color: #f6f8fa; border-bottom: 1px solid #d0d7de; padding: 4px;"
        )
        sc_layout = QHBoxLayout(self.summary_card)
        sc_layout.setContentsMargins(12, 8, 12, 8)
        sc_layout.setSpacing(16)

        self.format_badge = QLabel(self.summary_card)
        self.format_badge.setStyleSheet(
            "background-color: #0969da; color: white; font-weight: 600; "
            "border-radius: 4px; padding: 3px 8px; font-size: 11px;"
        )
        sc_layout.addWidget(self.format_badge)

        self.summary_stats_label = QLabel("", self.summary_card)
        self.summary_stats_label.setStyleSheet("color: #24292e; font-size: 13px; font-weight: 500;")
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

    def _connect_signals(self) -> None:
        self.filter_edit.textChanged.connect(self._apply_filter)
        self.tree.customContextMenuRequested.connect(self._show_context_menu)
        QShortcut(QKeySequence.StandardKey.Find, self, self.show_search_bar)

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
            action_copy_size = QAction(tr("Copy Size (%s)") % size_text, menu)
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
        self.filepath = filepath
        self._is_loaded = True
        self.error_banner.hide()
        self.tree.clear()
        self._entries.clear()
        self._all_items.clear()

        if not os.path.exists(filepath) or os.path.getsize(filepath) == 0:
            self._show_error(tr("Archive file is empty or missing."))
            return

        ext = os.path.splitext(filepath)[1].lower()
        file_size = os.path.getsize(filepath)

        try:
            if ext in (".zip", ".whl", ".jar", ".apk"):
                self._load_zip(filepath)
            elif ext == ".7z":
                self._load_7z(filepath)
            else:
                self._load_tar(filepath)

            self._populate_tree(file_size, ext)
        except Exception as e:
            _log.warning("Failed to inspect archive %s: %s", filepath, e)
            self._show_error(tr("Could not read archive: %s") % str(e))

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

    def _load_tar(self, filepath: str) -> None:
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
            self._load_single_compressed(filepath)

    def _load_single_compressed(self, filepath: str) -> None:
        ext = os.path.splitext(filepath)[1].lower()
        packed_size = os.path.getsize(filepath)
        try:
            dt = datetime.datetime.fromtimestamp(os.path.getmtime(filepath)).strftime("%Y-%m-%d %H:%M:%S")
        except Exception:
            dt = "-"

        uncompressed_size = packed_size
        inner_name = os.path.basename(filepath)
        if inner_name.lower().endswith(ext):
            inner_name = inner_name[:-len(ext)]

        if ext in (".gz", ".tgz"):
            try:
                with open(filepath, "rb") as raw:
                    raw.seek(-4, os.SEEK_END)
                    import struct
                    uncompressed_size = struct.unpack("<I", raw.read(4))[0]
            except Exception:
                uncompressed_size = packed_size
        elif ext in (".bz2", ".tbz2"):
            uncompressed_size = packed_size
        elif ext in (".xz", ".txz"):
            uncompressed_size = packed_size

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

        # Summary statistics
        if total_uncompressed > 0 and archive_file_size > 0:
            saved_pct = max(0.0, min(100.0, (1.0 - (archive_file_size / total_uncompressed)) * 100.0))
            ratio_text = tr("Saved %0.1f%%") % saved_pct
        else:
            ratio_text = "-"

        self.summary_stats_label.setText(
            tr("%d files, %d folders | Total: %s | Packed: %s | %s")
            % (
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
        self.filter_edit.clear()
        self.tree.clear()
        self._entries.clear()
        self._all_items.clear()
        self.summary_stats_label.setText("")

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
