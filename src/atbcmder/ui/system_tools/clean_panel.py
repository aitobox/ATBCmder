"""Two-Stage Safe System CleanPanel.

Provides system cache, log, trash, and dev artifact cleaning with two-stage
safety workflow: mandatory dry-run scan before execution, risk-based category
selection, custom whitelist exclusions, and real-time streaming progress.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path
import subprocess
import sys
import weakref
from typing import Optional
from shiboken6 import isValid as shiboken_is_valid

from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QListWidget,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from atbcmder.ui.system_tools.translation import remember_translation, retranslate_widgets
from atbcmder.core.i18n import on_language_changed, tr
from atbcmder.core.theme_manager import ThemeManager
from atbcmder.core.theme_tokens import ensure_contrast
from atbcmder.platform.macos import open_full_disk_access_settings
from atbcmder.platform.macos_sandbox import has_full_disk_access, is_sandboxed
from atbcmder.utils.path_utils import expand_user, real_home
from atbcmder.utils.qt_utils import safe_disconnect
from atbcmder.core.atbsys.bridge import AtbSysBridge
from atbcmder.core.atbsys.schemas import CleanCategory, CleanResult, CleanScanResult, format_bytes
from atbcmder.ui.dialog_chrome import DialogCardFrame, DialogHeaderBar, make_hairline_divider
from atbcmder.ui.system_tools.system_status_panel import NumericTableWidgetItem
from atbcmder.ui.system_tools.application_clean_view import ApplicationCleanView
from atbcmder.core.theme_metrics import font_px, insets, space
from ..in_window_feedback import notify_in_window

logger = logging.getLogger(__name__)

# Static references for gettext pot extractor
_STATIC_CLEAN_STRINGS = (
    tr("User Caches"),
    tr("Application and user temporary cache files"),
    tr("Trash"),
    tr("Files and folders moved to user Trash bin"),
    tr("System & App Logs"),
    tr("Old system diagnostics and application log files"),
    tr("Browser Caches"),
    tr("Web browser page cache, media, and temporary download files"),
    tr("Development Artifacts"),
    tr("Package manager download caches and build artifacts (may need re-downloading)"),
    tr("Homebrew Caches"),
    tr("Completed Homebrew downloads; API data and locks are kept"),
    tr("CocoaPods Caches"),
    tr("Downloaded iOS/macOS pod dependencies in CocoaPods cache"),
    tr("Docker Data & Caches"),
    tr("Docker build caches, temporary logs, and container caches"),
    tr("Safe"),
    tr("Warning"),
    tr("Danger"),
)


class WhitelistDialog(QDialog):
    """Dialog for managing folders excluded from cleanup."""

    def __init__(self, current_whitelist: list[str] | None = None, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Manage Clean Whitelist"))
        self.resize(520, 360)
        self._whitelist: list[str] = list(current_whitelist or [])

        self._init_ui()

    def _init_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(*insets("window"))
        layout.setSpacing(space("md"))

        info_label = remember_translation(QLabel(
            tr("Directories and paths listed below will never be removed during system cleanup:"),
            self,
        ), 'Directories and paths listed below will never be removed during system cleanup:')
        info_label.setWordWrap(True)
        layout.addWidget(info_label)

        self.list_widget = QListWidget(self)
        self.list_widget.setAlternatingRowColors(True)
        for path in self._whitelist:
            self.list_widget.addItem(path)
        layout.addWidget(self.list_widget, 1)

        layout.addWidget(make_hairline_divider(self))

        # Buttons bar
        btn_layout = QHBoxLayout()
        btn_layout.setSpacing(space("md"))
        self.btn_add = remember_translation(QPushButton(tr("Add Folder..."), self), 'Add Folder...')
        self.btn_add.clicked.connect(self._on_add_folder)
        btn_layout.addWidget(self.btn_add)

        self.btn_remove = remember_translation(QPushButton(tr("Remove"), self), 'Remove')
        self.btn_remove.clicked.connect(self._on_remove_selected)
        btn_layout.addWidget(self.btn_remove)

        btn_layout.addStretch(1)

        self.btn_close = remember_translation(QPushButton(tr("Done"), self), 'Done')
        self.btn_close.setDefault(True)
        self.btn_close.clicked.connect(self.accept)
        btn_layout.addWidget(self.btn_close)

        layout.addLayout(btn_layout)

    def _on_add_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, tr("Select Folder to Exclude"), real_home())
        if folder:
            norm = os.path.abspath(folder)
            self.add_path(norm)

    def add_path(self, path: str) -> None:
        if path and path not in self._whitelist:
            self._whitelist.append(path)
            self.list_widget.addItem(path)

    def _on_remove_selected(self) -> None:
        selected_items = self.list_widget.selectedItems()
        if not selected_items:
            return
        for item in selected_items:
            row = self.list_widget.row(item)
            text = item.text()
            if text in self._whitelist:
                self._whitelist.remove(text)
            self.list_widget.takeItem(row)

    def retranslate_ui(self) -> None:
        self.setWindowTitle(tr("Manage Clean Whitelist"))
        retranslate_widgets(self)

    def get_whitelist(self) -> list[str]:
        return list(self._whitelist)


class CleanPanel(QDialog):
    """Two-Stage Safe System Cleaner Dialog."""

    open_in_panel_requested = Signal(str)

    def __init__(
        self,
        parent: Optional[QWidget] = None,
        whitelist_file: Path | str | None = None,
    ) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.setWindowTitle(tr("System Cleaner"))
        self.resize(1020, 680)
        self.setMinimumSize(720, 480)

        self._whitelist_path = (
            Path(expand_user(str(whitelist_file))).resolve()
            if whitelist_file
            else Path(real_home()) / ".config" / "atbsys" / "whitelist"
        )
        self._categories: list[CleanCategory] = []
        self._full_scan: CleanScanResult | None = None
        self._whitelist: list[str] = []
        self._whitelist_real: list[str] = []
        self._realpath_cache: dict[str, str] = {}
        self._load_whitelist()
        self._bridge_connected = False
        self._theme_connected = False
        self._is_cleaning = False
        self._is_scanning = False
        self._step_state = "ready"

        self._init_ui()
        self._apply_theme_colors()
        ThemeManager.instance().theme_changed.connect(self._on_theme_changed)
        self._theme_connected = True
        self._connect_bridge()
        panel_ref = weakref.ref(self)
        active = [True]

        def _on_lang(_lang: str) -> None:
            panel = panel_ref()
            if panel is not None and shiboken_is_valid(panel):
                panel.retranslate_ui()

        unsub = on_language_changed(_on_lang)

        def _disconnect_i18n(*_args: object) -> None:
            if active[0]:
                active[0] = False
                unsub()

        self._unsubscribe_i18n = _disconnect_i18n
        self.destroyed.connect(_disconnect_i18n)

    def _cleanup_i18n(self, *_args: object) -> None:
        unsub = getattr(self, "_unsubscribe_i18n", None)
        if unsub is not None:
            self._unsubscribe_i18n = None
            unsub()

    def _load_whitelist(self) -> None:
        """Load whitelist exclusions from disk (~/.config/atbsys/whitelist)."""
        self._whitelist = []
        if self._whitelist_path.exists():
            try:
                with open(self._whitelist_path, "r", encoding="utf-8") as f:
                    for line in f:
                        p = line.strip()
                        if p and not p.startswith("#") and p not in self._whitelist:
                            self._whitelist.append(os.path.abspath(p))
            except Exception as exc:
                logger.warning("Failed reading whitelist %s: %s", self._whitelist_path, exc)
        self._whitelist_real = [os.path.realpath(w) for w in self._whitelist]
        self._realpath_cache.clear()

    def _save_whitelist(self) -> None:
        """Persist whitelist exclusions to disk (~/.config/atbsys/whitelist)."""
        try:
            self._whitelist_path.parent.mkdir(parents=True, exist_ok=True)
            with open(self._whitelist_path, "w", encoding="utf-8") as f:
                for p in self._whitelist:
                    f.write(f"{p}\n")
        except Exception as exc:
            logger.warning("Failed saving whitelist %s: %s", self._whitelist_path, exc)

    def _init_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(*insets("window"))
        layout.setSpacing(space("md"))

        # Header bar + description alias
        self._header_bar = DialogHeaderBar(
            symbol_name="empty_box",
            title=tr("System Cleaner"),
            subtitle=tr(
                "Scan your system to identify reclaimable space from temporary caches, logs, and development artifacts."
            ),
            parent=self,
        )
        remember_translation(self._header_bar.title_label, 'System Cleaner')
        self.desc_label = remember_translation(
            self._header_bar.subtitle_label,
            'Scan your system to identify reclaimable space from temporary caches, logs, and development artifacts.',
        )
        layout.addWidget(self._header_bar)

        # App Sandbox / Full Disk Access Guidance Banner
        self.fda_banner = QFrame(self)
        self.fda_banner.setObjectName("cleanFdaBanner")
        self.fda_banner.setFrameShape(QFrame.Shape.NoFrame)
        fda_layout = QHBoxLayout(self.fda_banner)
        fda_layout.setContentsMargins(*insets("md", "sm"))
        fda_layout.setSpacing(space("md"))

        fda_icon = QLabel("⚠️", self.fda_banner)
        fda_icon.setStyleSheet(f"font-size: {font_px('callout')}px;")
        fda_layout.addWidget(fda_icon)

        self.fda_label = remember_translation(QLabel(
            tr(
                "App Sandbox Notice: In the App Store edition, Full Disk Access is required "
                "to discover and clean user caches, logs, and trash."
            ),
            self.fda_banner,
        ), 'App Sandbox Notice: In the App Store edition, Full Disk Access is required to discover and clean user caches, logs, and trash.')
        self.fda_label.setWordWrap(True)
        fda_layout.addWidget(self.fda_label, 1)

        self.btn_open_fda = remember_translation(QPushButton(tr("Grant Access in Settings…"), self.fda_banner), 'Grant Access in Settings…')
        self.btn_open_fda.setAutoDefault(False)
        self.btn_open_fda.clicked.connect(self._on_open_fda_clicked)
        fda_layout.addWidget(self.btn_open_fda)

        self.btn_check_fda = remember_translation(QPushButton(tr("Re-check"), self.fda_banner), 'Re-check')
        self.btn_check_fda.setAutoDefault(False)
        self.btn_check_fda.clicked.connect(self._check_fda_status)
        fda_layout.addWidget(self.btn_check_fda)

        layout.addWidget(self.fda_banner)
        self._check_fda_status()

        self.application_view = ApplicationCleanView(self._is_path_whitelisted, self)
        self.application_view.selection_changed.connect(self._update_total_size)
        self.application_view.current_path_changed.connect(self._on_current_path_changed)
        self.application_view.path_activated.connect(self._reveal_in_finder)
        layout.addWidget(self.application_view, 1)

        # Category Table
        self.category_table = QTableWidget(self)
        self.category_table.setColumnCount(5)
        self.category_table.setHorizontalHeaderLabels([
            tr("Category"),
            tr("Risk"),
            tr("Items"),
            tr("Size"),
            tr("Description"),
        ])
        header = self.category_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        header.setSectionsClickable(True)
        header.setSortIndicatorShown(True)
        self.category_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.category_table.setAlternatingRowColors(True)
        self.category_table.setShowGrid(False)
        self.category_table.verticalHeader().setVisible(False)
        self.category_table.setSortingEnabled(True)
        self.category_table.itemChanged.connect(self._on_table_item_changed)
        layout.addWidget(self.category_table, 1)
        self.category_table.hide()

        # Progress and status section
        prog_frame = DialogCardFrame(self)
        prog_layout = QVBoxLayout(prog_frame)
        prog_layout.setContentsMargins(*insets("md", "sm"))
        prog_layout.setSpacing(space("xs"))

        status_line = QHBoxLayout()
        self.step_label = remember_translation(QLabel(tr("Ready to scan"), self), 'Ready to scan')
        status_line.addWidget(self.step_label, 1)

        self.freed_label = QLabel("", self)
        status_line.addWidget(self.freed_label)
        prog_layout.addLayout(status_line)

        self.progress_bar = QProgressBar(self)
        self.progress_bar.setFixedHeight(12)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setTextVisible(False)
        prog_layout.addWidget(self.progress_bar)

        layout.addWidget(prog_frame)
        layout.addWidget(make_hairline_divider(self))

        # Bottom Bar: Summary + Actions
        bottom_layout = QHBoxLayout()
        bottom_layout.setSpacing(space("md"))

        self.total_size_label = remember_translation(QLabel(tr("Total Reclaimable: 0 B"), self), 'Total Reclaimable: 0 B')
        bottom_layout.addWidget(self.total_size_label)

        bottom_layout.addStretch(1)

        self.whitelist_button = remember_translation(QPushButton(tr("Whitelist..."), self), 'Whitelist...')
        self.whitelist_button.setAutoDefault(False)
        self.whitelist_button.setDefault(False)
        self.whitelist_button.clicked.connect(self._on_manage_whitelist)
        bottom_layout.addWidget(self.whitelist_button)

        self.btn_reveal_finder = remember_translation(QPushButton(tr("Reveal in Finder"), self), 'Reveal in Finder')
        self.btn_reveal_finder.setAutoDefault(False)
        self.btn_reveal_finder.setEnabled(False)
        self.btn_reveal_finder.clicked.connect(self._on_reveal_finder)
        bottom_layout.addWidget(self.btn_reveal_finder)

        self.btn_open_in_panel = remember_translation(QPushButton(tr("Open in ATBCmder Panel"), self), 'Open in ATBCmder Panel')
        self.btn_open_in_panel.setAutoDefault(False)
        self.btn_open_in_panel.setEnabled(False)
        self.btn_open_in_panel.clicked.connect(self._on_open_in_panel)
        bottom_layout.addWidget(self.btn_open_in_panel)

        self.scan_button = remember_translation(QPushButton(tr("Scan System"), self), 'Scan System')
        self.scan_button.setDefault(True)
        self.scan_button.clicked.connect(self.start_scan)
        bottom_layout.addWidget(self.scan_button)

        self.execute_button = remember_translation(QPushButton(tr("Clean Selected"), self), 'Clean Selected')
        self.execute_button.setAutoDefault(False)
        self.execute_button.setEnabled(False)  # Strictly gated before scan and selection!
        self.execute_button.setProperty("role", "destructive")
        self.execute_button.setProperty("prominent", True)
        self.execute_button.clicked.connect(self._on_execute_clicked)
        bottom_layout.addWidget(self.execute_button)

        self.close_button = remember_translation(QPushButton(tr("Close"), self), 'Close')
        self.close_button.setAutoDefault(False)
        self.close_button.clicked.connect(self.accept)
        bottom_layout.addWidget(self.close_button)

        layout.addLayout(bottom_layout)

    def _risk_color(self, risk: str) -> QColor:
        """Return theme-aware WCAG-legible color for category risk tier."""
        tokens = ThemeManager.instance().tokens()
        norm = risk.lower()
        if norm == "safe":
            base = tokens.success
        elif norm == "warning":
            base = tokens.warning
        else:
            base = tokens.danger
        return QColor(ensure_contrast(base, tokens.surface))

    def _on_theme_changed(self, _theme: str) -> None:
        self._apply_theme_colors()

    def _apply_theme_colors(self) -> None:
        """Apply theme-aware tokens across CleanPanel labels, banners, and risk badges."""
        tokens = ThemeManager.instance().tokens()
        self.desc_label.setStyleSheet(
            f"color: {tokens.secondary}; font-size: {font_px('footnote')}px;"
        )
        self.step_label.setStyleSheet(f"font-weight: bold; color: {tokens.text};")
        self.freed_label.setStyleSheet(f"font-weight: bold; color: {tokens.accent};")
        self.total_size_label.setStyleSheet(
            f"font-weight: bold; font-size: {font_px('body')}px; color: {tokens.text};"
        )
        self.fda_banner.setStyleSheet(
            f"QFrame#cleanFdaBanner {{ background-color: {tokens.marked}; "
            f"border: 1px solid {tokens.marked_border}; border-radius: 10px; }}"
            f"QFrame#cleanFdaBanner QLabel {{ color: {tokens.text}; "
            f"font-size: {font_px('footnote')}px; background: transparent; border: none; }}"
        )
        was_blocked = self.category_table.signalsBlocked()
        self.category_table.blockSignals(True)
        for row in range(self.category_table.rowCount()):
            risk_item = self.category_table.item(row, 1)
            if risk_item is not None:
                risk_key = risk_item.data(Qt.ItemDataRole.UserRole + 1)
                if isinstance(risk_key, str):
                    risk_item.setForeground(self._risk_color(risk_key))
        self.category_table.blockSignals(was_blocked)

    def changeEvent(self, event: QEvent) -> None:
        if event.type() in (QEvent.Type.ThemeChange, QEvent.Type.PaletteChange):
            self._apply_theme_colors()
        elif event.type() == QEvent.Type.LanguageChange:
            self.retranslate_ui()
        super().changeEvent(event)

    def _connect_bridge(self) -> None:
        bridge = AtbSysBridge.instance()
        bridge.clean_scan_completed.connect(self._on_scan_completed)
        bridge.clean_scan_ready.connect(self._on_full_scan_completed)
        bridge.clean_progress.connect(self._on_clean_progress)
        bridge.clean_result_ready.connect(self._on_clean_result)
        bridge.clean_error.connect(self._on_bridge_error)
        bridge.clean_unavailable.connect(self._on_bridge_unavailable)
        self._bridge_connected = True

    def _cleanup_on_close(self) -> None:
        self._cleanup_i18n()
        if self._is_cleaning or self._is_scanning:
            try:
                AtbSysBridge.instance().cancel_clean()
            except Exception as exc:  # Best-effort teardown; nothing left to clean up.
                logger.debug("Failed to cancel clean on close: %s", exc)
        if self._theme_connected:
            self._theme_connected = False
            safe_disconnect(ThemeManager.instance().theme_changed, self._on_theme_changed)
        if self._bridge_connected:
            self._bridge_connected = False
            bridge = AtbSysBridge.instance()
            for sig, slot in (
                (bridge.clean_scan_completed, self._on_scan_completed),
                (bridge.clean_scan_ready, self._on_full_scan_completed),
                (bridge.clean_progress, self._on_clean_progress),
                (bridge.clean_result_ready, self._on_clean_result),
                (bridge.clean_error, self._on_bridge_error),
                (bridge.clean_unavailable, self._on_bridge_unavailable),
            ):
                safe_disconnect(sig, slot)
        self._categories = []
        self._full_scan = None
        self._is_scanning = False
        self.application_view.clear()

    def done(self, result: int) -> None:
        self._cleanup_on_close()
        super().done(result)
        self.deleteLater()

    def closeEvent(self, event) -> None:
        self._cleanup_on_close()
        super().closeEvent(event)
        self.deleteLater()

    # -------------------------------------------------------------------------
    # Whitelist
    # -------------------------------------------------------------------------

    def set_whitelist(self, paths: list[str]) -> None:
        self._whitelist = [os.path.abspath(p) for p in paths]
        self._whitelist_real = [os.path.realpath(w) for w in self._whitelist]
        self._realpath_cache.clear()
        self._save_whitelist()
        self.application_view.refresh_exclusions()
        self._update_total_size()

    def get_whitelist(self) -> list[str]:
        return list(self._whitelist)

    def _on_manage_whitelist(self) -> None:
        dlg = WhitelistDialog(self._whitelist, parent=self)
        try:
            if dlg.exec() == QDialog.DialogCode.Accepted:
                self.set_whitelist(dlg.get_whitelist())
        finally:
            dlg.deleteLater()

    def _is_path_whitelisted(self, path: str) -> bool:
        cache = getattr(self, "_realpath_cache", None)
        if cache is not None:
            abs_p = cache.get(path)
            if abs_p is None:
                abs_p = os.path.realpath(path)
                if len(cache) > 8192:
                    cache.clear()
                cache[path] = abs_p
        else:
            abs_p = os.path.realpath(path)
        whitelist_real = getattr(self, "_whitelist_real", None)
        if whitelist_real is None:
            whitelist_real = [os.path.realpath(w) for w in getattr(self, "_whitelist", ())]
        for w in whitelist_real:
            if abs_p == w or abs_p.startswith(w + os.sep) or w.startswith(abs_p + os.sep):
                return True
        return False

    def _on_current_path_changed(self, path: str) -> None:
        """Update Reveal in Finder and Open in ATBCmder Panel button availability when tree focus changes."""
        enabled = bool(path)
        self.btn_reveal_finder.setEnabled(enabled)
        self.btn_open_in_panel.setEnabled(enabled)

    def _on_open_in_panel(self) -> None:
        """Emit open_in_panel_requested signal for navigation in ATBCmder panel."""
        path = self.application_view.current_selected_path()
        if not path:
            return
        self.open_in_panel_requested.emit(path)
        parent = self.parent()
        if parent:
            parent.raise_()
            parent.activateWindow()

    def _on_reveal_finder(self) -> None:
        """Handle Reveal in Finder button click."""
        path = self.application_view.current_selected_path()
        if path:
            self._reveal_in_finder(path)

    def _reveal_in_finder(self, path: str) -> None:
        """Reveal target file/directory in macOS Finder or system file manager."""
        if not path:
            return
        try:
            if sys.platform == "darwin":
                subprocess.Popen(["open", "-R", path])
            elif sys.platform == "win32":
                subprocess.Popen(["explorer", f"/select,{os.path.normpath(path)}"])
            else:
                subprocess.Popen(["xdg-open", os.path.dirname(path) if os.path.isfile(path) else path])
        except Exception as exc:
            logger.error("Failed to reveal %s in file manager: %s", path, exc)

    # -------------------------------------------------------------------------
    # Stage 1: Scanning
    # -------------------------------------------------------------------------

    def _check_fda_status(self) -> bool:
        """Check if running in sandbox and whether Full Disk Access is granted."""
        if not is_sandboxed():
            self.fda_banner.hide()
            return True

        has_fda = has_full_disk_access()
        if has_fda:
            self.fda_banner.hide()
        else:
            self.fda_banner.show()
        return has_fda

    def _on_open_fda_clicked(self) -> None:
        """Open macOS System Settings to Full Disk Access pane."""
        open_full_disk_access_settings()

    def start_scan(self) -> None:
        if self._is_cleaning:
            return

        # Pre-scan check under App Sandbox: if Full Disk Access is not granted,
        # prompt the user with a guidance dialog so reviewers and users understand
        # why system caches require FDA.
        if is_sandboxed() and not self._check_fda_status():
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Icon.Information)
            box.setWindowTitle(tr("Full Disk Access Required"))
            box.setText(tr("Full Disk Access is Required for System Cleaner"))
            box.setInformativeText(
                tr(
                    "In the Mac App Store edition, macOS App Sandbox prevents scanning user "
                    "caches, logs, and trash without Full Disk Access.\n\n"
                    "Would you like to open System Settings to grant access now?"
                )
            )
            btn_settings = box.addButton(tr("Open System Settings"), QMessageBox.ButtonRole.AcceptRole)
            btn_scan_anyway = box.addButton(tr("Scan Anyway"), QMessageBox.ButtonRole.ActionRole)
            btn_cancel = box.addButton(tr("Cancel"), QMessageBox.ButtonRole.RejectRole)
            box.setDefaultButton(btn_settings)
            box.setEscapeButton(btn_cancel)
            box.exec()

            clicked = box.clickedButton()
            if clicked == btn_settings:
                open_full_disk_access_settings()
                return
            elif clicked != btn_scan_anyway:
                return
            # Only proceed if explicitly clicked btn_scan_anyway

        self._full_scan = None
        self._categories = []
        self.application_view.clear()
        self._step_state = "scanning"
        self.step_label.setText(tr("Scanning system for cleanable files..."))
        self.freed_label.setText("")
        self.progress_bar.setRange(0, 0)  # Indeterminate animation
        self.scan_button.setEnabled(False)
        self.execute_button.setEnabled(False)

        bridge = AtbSysBridge.instance()
        success = bridge.run_clean_scan()
        self._is_scanning = success
        if not success:
            self.progress_bar.setRange(0, 100)
            self.progress_bar.setValue(0)
            self.scan_button.setEnabled(True)
            self.step_label.setText(tr("Scan could not be started."))

    def _format_scan_step_label(self, scan: CleanScanResult) -> str:
        if scan.scan_status == "complete":
            return tr("Scan completed. Select items to clean.")
        incomplete_count = sum(
            1
            for item in scan.items
            if item.reason_code in ("scan_incomplete", "too_many_files", "unavailable")
        )
        if incomplete_count > 0:
            return tr(
                "Scan completed (%1 item(s) could not be fully verified). Select items to clean."
            ).replace("%1", str(incomplete_count))
        return tr("Scan incomplete (limit reached). Select available items to clean.")

    def _on_full_scan_completed(self, scan: CleanScanResult) -> None:
        self._on_scan_completed(scan.categories)
        if scan.protocol_version >= 2:
            self.load_scan_result(scan)
            self._step_state = "scanned"
            self.step_label.setText(self._format_scan_step_label(scan))

    def load_scan_result(self, scan: CleanScanResult) -> None:
        """Use the full reviewed result; grouping never changes execution scope."""
        self.load_scan_results(scan.categories)
        self._full_scan = scan
        self.application_view.set_scan(scan)
        self.application_view.show()
        self.category_table.hide()
        self._update_total_size()

    def _on_scan_completed(self, categories: list[CleanCategory]) -> None:
        self._is_scanning = False
        if self._full_scan is not None and categories is self._full_scan.categories:
            return
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(100)
        self.scan_button.setEnabled(True)

        total_bytes = sum(c.size_bytes for c in categories)
        if total_bytes == 0 and is_sandboxed() and not has_full_disk_access():
            self.step_label.setText(
                tr("No cleanable files found. In the App Store edition, Full Disk Access is required to scan system caches.")
            )
            self.fda_banner.show()
        else:
            self.step_label.setText(tr("Scan completed. Select categories to clean."))

        self.load_scan_results(categories)

    def load_scan_results(self, categories: list[CleanCategory]) -> None:
        self._full_scan = None
        self.application_view.hide()
        self.category_table.show()
        self._categories = list(categories)
        self.category_table.blockSignals(True)
        self.category_table.setSortingEnabled(False)
        self.category_table.setRowCount(len(categories))

        risk_order = {"safe": 1, "warning": 2, "danger": 3}

        for row, cat in enumerate(categories):
            # Column 0: Checkbox + Name
            name_item = QTableWidgetItem(tr(cat.name))  # i18n: dynamic
            name_item.setFlags(
                Qt.ItemFlag.ItemIsSelectable
                | Qt.ItemFlag.ItemIsEnabled
                | Qt.ItemFlag.ItemIsUserCheckable
            )
            # Safe checked by default; warning unchecked by default
            check_state = Qt.CheckState.Checked if cat.risk == "safe" and cat.selected else Qt.CheckState.Unchecked
            name_item.setCheckState(check_state)
            name_item.setData(Qt.ItemDataRole.UserRole, cat.id)
            self.category_table.setItem(row, 0, name_item)

            # Column 1: Risk badge (severity-weighted numeric sort)
            risk_item = NumericTableWidgetItem(tr(cat.risk.capitalize()))  # i18n: dynamic
            risk_item.setFlags(Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled)
            risk_item.setData(Qt.ItemDataRole.UserRole, risk_order.get(cat.risk.lower(), 99))
            risk_item.setData(Qt.ItemDataRole.UserRole + 1, cat.risk.lower())
            risk_item.setForeground(self._risk_color(cat.risk))
            if cat.risk == "warning":
                font = risk_item.font()
                font.setBold(True)
                risk_item.setFont(font)
            self.category_table.setItem(row, 1, risk_item)

            # Column 2: Items (numeric sort)
            items_item = NumericTableWidgetItem(str(cat.items))
            items_item.setFlags(Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled)
            items_item.setData(Qt.ItemDataRole.UserRole, cat.items)
            items_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.category_table.setItem(row, 2, items_item)

            # Column 3: Size (numeric sort by raw bytes)
            size_item = NumericTableWidgetItem(cat.human_size)
            size_item.setFlags(Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled)
            size_item.setData(Qt.ItemDataRole.UserRole, cat.size_bytes)
            size_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.category_table.setItem(row, 3, size_item)

            # Column 4: Description
            desc_item = QTableWidgetItem(tr(cat.description))  # i18n: dynamic
            desc_item.setFlags(Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled)
            self.category_table.setItem(row, 4, desc_item)

        self.category_table.setSortingEnabled(True)
        self.category_table.blockSignals(False)
        self._update_total_size()

    def _on_table_item_changed(self, item: QTableWidgetItem) -> None:
        if item.column() == 0:
            self._update_total_size()

    def _update_total_size(self) -> None:
        if self._full_scan is not None:
            size = self.application_view.selected_bytes()
            self.total_size_label.setText(tr("Total Reclaimable: %1").replace("%1", format_bytes(size)))
            self.execute_button.setEnabled(bool(self._full_scan.plan_id and self.get_selected_clean_paths()) and not self._is_cleaning)
            return
        selected_bytes = 0
        selected_count = 0

        for row in range(self.category_table.rowCount()):
            item = self.category_table.item(row, 0)
            if item and item.checkState() == Qt.CheckState.Checked:
                cat_id = item.data(Qt.ItemDataRole.UserRole)
                for cat in self._categories:
                    if cat.id == cat_id:
                        allowed = [p for p in cat.paths if not self._is_path_whitelisted(p)]
                        selected_count += len(allowed)
                        if cat.path_bytes:
                            selected_bytes += sum(cat.path_bytes.get(p, 0) for p in allowed)
                        elif allowed:
                            if len(allowed) == len(cat.paths):
                                selected_bytes += cat.size_bytes
                            elif cat.size_bytes > 0:
                                selected_bytes += max(1, int(cat.size_bytes * len(allowed) / len(cat.paths)))

        text = tr("Total Reclaimable: %1").replace("%1", format_bytes(selected_bytes))
        self.total_size_label.setText(text)

        # Gating: execute strictly disabled before scan, or if 0 categories selected, or if cleaning
        can_execute = selected_bytes > 0 and len(self._categories) > 0 and not self._is_cleaning
        self.execute_button.setEnabled(can_execute)

    def get_selected_clean_paths(self) -> list[str]:
        if self._full_scan is not None:
            return self.application_view.selected_paths()
        paths: list[str] = []
        for row in range(self.category_table.rowCount()):
            item = self.category_table.item(row, 0)
            if item and item.checkState() == Qt.CheckState.Checked:
                cat_id = item.data(Qt.ItemDataRole.UserRole)
                for cat in self._categories:
                    if cat.id == cat_id:
                        for p in cat.paths:
                            if not self._is_path_whitelisted(p):
                                paths.append(p)
        return paths

    # -------------------------------------------------------------------------
    # Stage 2: Execution
    # -------------------------------------------------------------------------

    def _on_execute_clicked(self) -> None:
        selected_paths = self.get_selected_clean_paths()
        if not selected_paths:
            notify_in_window(self, tr("No files or categories selected to clean."))
            return

        selected = set(selected_paths)
        total_bytes = 0
        for cat in self._categories:
            chosen = [path for path in cat.paths if path in selected]
            if cat.path_bytes:
                total_bytes += sum(cat.path_bytes.get(path, 0) for path in chosen)
            elif chosen and len(chosen) == len(cat.paths):
                total_bytes += cat.size_bytes

        if self._full_scan is not None:
            total_bytes = self.application_view.selected_bytes()

        msg = tr(
            "Are you sure you want to permanently clean %1 item(s) (%2)?\nThis action cannot be undone."
        ).replace("%1", str(len(selected_paths))).replace("%2", format_bytes(total_bytes))

        ans = QMessageBox.question(
            self,
            tr("Confirm Cleanup"),
            msg,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if ans != QMessageBox.StandardButton.Yes:
            return

        self._start_execution(selected_paths)

    def _start_execution(self, paths: list[str]) -> None:
        self._is_cleaning = True
        self.scan_button.setEnabled(False)
        self.execute_button.setEnabled(False)
        self.whitelist_button.setEnabled(False)
        self.category_table.setEnabled(False)
        self.application_view.setEnabled(False)

        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self._step_state = "cleaning"
        self.step_label.setText(tr("Starting cleanup..."))
        self.freed_label.setText(tr("Freed: 0 B"))

        bridge = AtbSysBridge.instance()
        success = bridge.run_clean_execute(paths)
        if not success:
            self._is_cleaning = False
            self._step_state = "error"
            self.scan_button.setEnabled(True)
            self.whitelist_button.setEnabled(True)
            self.category_table.setEnabled(True)
            self.application_view.setEnabled(True)
            self.step_label.setText(tr("Cleanup could not be started."))
            self._update_total_size()

    def _on_clean_progress(self, done: int, total: int, freed_bytes: int) -> None:
        if total > 0:
            pct = int((done / total) * 100)
            self.progress_bar.setValue(pct)
        self.step_label.setText(tr("Cleaning item %1 of %2...").replace("%1", str(done)).replace("%2", str(total)))
        self.freed_label.setText(tr("Freed: %1").replace("%1", format_bytes(freed_bytes)))

    def retranslate_ui(self) -> None:
        """Refresh controls and category translations after a live language change."""
        self.setWindowTitle(tr("System Cleaner"))
        retranslate_widgets(self)
        self.category_table.setHorizontalHeaderLabels([tr("Category"), tr("Risk"), tr("Items"), tr("Size"), tr("Description")])
        self.application_view.retranslate_ui()
        if self._full_scan is not None:
            if self._step_state == "scanned" and not self._is_cleaning:
                self.step_label.setText(self._format_scan_step_label(self._full_scan))
            self._update_total_size()
            return
        if not self._is_cleaning:
            states = {}
            for row in range(self.category_table.rowCount()):
                item = self.category_table.item(row, 0)
                if item is not None:
                    states[item.data(Qt.ItemDataRole.UserRole)] = item.checkState()
            self.load_scan_results(self._categories)
            self.category_table.blockSignals(True)
            for row in range(self.category_table.rowCount()):
                item = self.category_table.item(row, 0)
                if item is not None and item.data(Qt.ItemDataRole.UserRole) in states:
                    item.setCheckState(states[item.data(Qt.ItemDataRole.UserRole)])
            self.category_table.blockSignals(False)
            self._update_total_size()

    def _on_clean_result(self, result: CleanResult) -> None:
        """Keep partial cleanup failures visible and audit their actual outcome."""
        if not result.errors and result.status == "complete":
            self._on_clean_completed(result.freed_bytes, result=result)
            return
        self._is_cleaning = False
        self._step_state = "clean_partial"
        self.scan_button.setEnabled(True)
        self.whitelist_button.setEnabled(True)
        self.category_table.setEnabled(True)
        self.application_view.setEnabled(True)
        self.execute_button.setEnabled(False)
        total_finished = len(result.completed_paths) + len(result.failed_paths)
        if total_finished > 0 and len(result.failed_paths) > 0:
            pct = int((len(result.completed_paths) / total_finished) * 100)
            self.progress_bar.setValue(pct)
            self.step_label.setText(
                tr("Cleanup incomplete (%1 failed). Scan again before retrying.")
                .replace("%1", str(len(result.failed_paths)))
            )
        else:
            self.progress_bar.setValue(0)
            self.step_label.setText(tr("Cleanup was incomplete. Scan again before retrying."))
        self.freed_label.setText(tr("Total Freed: %1").replace("%1", format_bytes(result.freed_bytes)))
        from atbcmder.core.atbsys.audit import log_clean_operation
        log_clean_operation(self._categories, result.freed_bytes, success=False, result=result)
        if self._full_scan is not None:
            self.application_view.update_execution_results(
                result.completed_paths,
                result.failed_paths,
                result.errors,
            )
            self._update_total_size()
        else:
            self._categories = []
            self.category_table.blockSignals(True)
            self.category_table.setSortingEnabled(False)
            self.category_table.setRowCount(0)
            self.category_table.setSortingEnabled(True)
            self.category_table.blockSignals(False)

    def _on_clean_completed(self, freed_bytes: int, result: CleanResult | None = None) -> None:
        self._is_cleaning = False
        self._step_state = "clean_complete"
        self.progress_bar.setValue(100)
        self.scan_button.setEnabled(True)
        self.whitelist_button.setEnabled(True)
        self.category_table.setEnabled(True)
        self.application_view.setEnabled(True)
        self.step_label.setText(tr("Cleanup complete!"))
        self.freed_label.setText(tr("Total Freed: %1").replace("%1", format_bytes(freed_bytes)))

        # Record operation in audit log
        try:
            from atbcmder.core.atbsys.audit import log_clean_operation
            log_clean_operation(self._categories, freed_bytes, success=True, result=result)
        except Exception as exc:
            logger.error("Failed to log clean operation: %s", exc)

        if self._full_scan is not None and result is not None:
            self.application_view.update_execution_results(
                result.completed_paths,
                result.failed_paths,
                result.errors,
            )
            self._update_total_size()
        else:
            self._categories = []
            self._full_scan = None
            self.application_view.clear()
            self.category_table.blockSignals(True)
            self.category_table.setSortingEnabled(False)
            self.category_table.setRowCount(0)
            self.category_table.setSortingEnabled(True)
            self.category_table.blockSignals(False)
        self.total_size_label.setText(tr("Cleaned: %1").replace("%1", format_bytes(freed_bytes)))
        self.execute_button.setEnabled(False)

    def _on_bridge_error(self, err_msg: str) -> None:
        was_cleaning = self._is_cleaning
        self._is_scanning = False
        self._is_cleaning = False
        self._step_state = "error"
        if not was_cleaning:
            self._full_scan = None
            self._categories = []
            self.application_view.clear()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.scan_button.setEnabled(True)
        self.whitelist_button.setEnabled(True)
        self.category_table.setEnabled(True)
        self.application_view.setEnabled(True)
        self.step_label.setText(tr("Error: %1").replace("%1", err_msg))
        self._update_total_size()

    def _on_bridge_unavailable(self, msg: str) -> None:
        self._is_scanning = False
        self._is_cleaning = False
        self._step_state = "unavailable"
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.scan_button.setEnabled(True)
        self.whitelist_button.setEnabled(True)
        self.category_table.setEnabled(True)
        self.application_view.setEnabled(True)
        self.step_label.setText(tr("ATBSys bridge is unavailable."))
        QMessageBox.warning(self, tr("Bridge Unavailable"), msg)
