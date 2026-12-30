"""App Uninstaller and Remnant Discovery Panel.

Provides application uninstallation with deep remnant discovery across
Preferences, Caches, Application Support, Saved Application State, and LaunchAgents.
Features instant filtering, dry-run remnant inspection, and safe two-stage deletion.
"""

from __future__ import annotations

import logging
import os
import re
import stat
import time
import weakref
from typing import Any, Optional
from shiboken6 import isValid as shiboken_is_valid

from PySide6.QtCore import QEvent, Qt, QThread, Signal
from PySide6.QtGui import QColor, QFont, QIcon
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from atbcmder.ui.system_tools.translation import remember_translation, retranslate_widgets
from atbcmder.core.i18n import on_language_changed, tr
from atbcmder.core.theme_manager import ThemeManager
from atbcmder.platform.macos import open_full_disk_access_settings, send_to_trash
from atbcmder.platform.macos_sandbox import has_full_disk_access, is_sandboxed
from atbcmder.core.atbsys.bridge import AtbSysBridge
from atbcmder.core.atbsys.schemas import AppInfo, UninstallPreview, format_bytes
from atbcmder.ui.dialog_chrome import DialogCardFrame, DialogHeaderBar, make_hairline_divider
from atbcmder.ui.system_tools.system_status_panel import NumericTableWidgetItem
from atbcmder.utils.qt_utils import delete_thread_when_finished, safe_disconnect
from atbcmder.core.theme_metrics import font_px, insets, space
from ..in_window_feedback import notify_in_window

logger = logging.getLogger(__name__)


class _AppTrashWorker(QThread):
    """Move an app bundle to macOS Trash off the GUI thread."""

    finished_trash = Signal(bool, str)

    def __init__(self, app_path: str, trash_fn, parent=None) -> None:
        super().__init__(parent)
        self._app_path = app_path
        self._trash_fn = trash_fn

    def run(self) -> None:
        try:
            self._trash_fn(self._app_path)
            self.finished_trash.emit(True, "")
        except Exception as exc:
            self.finished_trash.emit(False, str(exc))


def _reviewed_app_is_current(preview: UninstallPreview) -> bool:
    """Validate native Trash's target before the bridge can consume its plan."""
    app_path = preview.app.path
    info_path = preview.info_path
    if not preview.plan_id or preview.expires <= time.time():
        return False
    try:
        if not os.path.isabs(app_path) or not os.path.isabs(info_path):
            return False
        if os.path.commonpath((app_path, info_path)) != app_path or info_path == app_path:
            return False
        if os.path.realpath(app_path) != app_path or os.path.realpath(info_path) != info_path:
            return False
        app_info, plist_info = os.lstat(app_path), os.lstat(info_path)
        if not stat.S_ISDIR(app_info.st_mode) or not stat.S_ISREG(plist_info.st_mode):
            return False
        return (
            preview.app_identity == f"{app_info.st_dev}:{app_info.st_ino}:{app_info.st_mtime_ns}"
            and preview.info_identity == f"{plist_info.st_dev}:{plist_info.st_ino}:{plist_info.st_mtime_ns}"
        )
    except (OSError, ValueError):  # unverifiable identity: treat the preview as stale (refuse)
        return False


def _parse_version_key(v: str) -> tuple:
    if not v or v == "-":
        return ()
    parts = []
    for part in re.split(r"([0-9]+)", v):
        if not part or part in (".", "-", "_"):
            continue
        if part.isdecimal():
            parts.append(int(part))
        else:
            parts.append(part.lower())
    return tuple(parts)


class VersionTableWidgetItem(QTableWidgetItem):
    """Table widget item that sorts version strings using natural/semver component comparison."""

    def __lt__(self, other: QTableWidgetItem) -> bool:
        v1 = _parse_version_key(self.text())
        v2 = _parse_version_key(other.text())
        if v1 != v2:
            return v1 < v2
        return (self.text() or "") < (other.text() or "")


class DateTableWidgetItem(QTableWidgetItem):
    """Table widget item that sorts ISO date strings (YYYY-MM-DD) correctly.
    Empty or '-' values sort after all real dates.
    """

    def __lt__(self, other: QTableWidgetItem) -> bool:
        t1 = self.text().strip()
        t2 = other.text().strip()
        # Push missing dates to the bottom
        if not t1 or t1 == "-":
            return False
        if not t2 or t2 == "-":
            return True
        return t1 < t2


class UninstallPanel(QDialog):
    """Application Uninstaller with leftover remnant discovery and removal."""

    def __init__(self, parent: Optional[QWidget] = None, auto_load: bool = False) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.setWindowTitle(tr("Application Uninstaller"))
        self.resize(1120, 640)
        self.setMinimumSize(780, 480)

        self._apps: list[AppInfo] = []
        self._current_preview: Optional[UninstallPreview] = None
        self._selected_app: Optional[AppInfo] = None
        self._is_uninstalling: bool = False
        self._is_remnants_only: bool = False
        # True while the app bundle is already in the Trash and remnant cleanup is pending,
        # so a cleanup failure is reported as partial success rather than a failed uninstall.
        self._app_trashed: bool = False
        self._starting_remnant_cleanup: bool = False
        self._bridge_connected: bool = False
        self._theme_connected: bool = False
        self._pending_completed_ack: tuple[str, int, bool] | None = None
        self._trash_worker: _AppTrashWorker | None = None
        self._pending_trash_ctx: tuple[AppInfo, Any, AtbSysBridge] | None = None
        self._closed: bool = False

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

        if auto_load:
            self.start_load_apps()

    def _cleanup_i18n(self, *_args: object) -> None:
        unsub = getattr(self, "_unsubscribe_i18n", None)
        if unsub is not None:
            self._unsubscribe_i18n = None
            unsub()

    def _init_ui(self) -> None:
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(*insets("window"))
        main_layout.setSpacing(space("md"))

        # Header bar
        self._header_bar = DialogHeaderBar(
            symbol_name="applications",
            title=tr("Application Uninstaller"),
            subtitle=tr("Application Details & Leftovers"),
            parent=self,
        )
        remember_translation(self._header_bar.title_label, 'Application Uninstaller')
        remember_translation(self._header_bar.subtitle_label, 'Application Details & Leftovers')
        main_layout.addWidget(self._header_bar)

        # Top Bar: Search / filter card
        self._filter_card = DialogCardFrame(self)
        top_bar = QHBoxLayout(self._filter_card)
        top_bar.setContentsMargins(*insets("md", "sm"))
        top_bar.setSpacing(space("md"))

        search_label = remember_translation(QLabel(tr("Filter:"), self._filter_card), 'Filter:')
        top_bar.addWidget(search_label)

        self.search_edit = QLineEdit(self._filter_card)
        self.search_edit.setPlaceholderText(tr("Search applications by name or bundle ID..."))
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.textChanged.connect(self._on_search_text_changed)
        top_bar.addWidget(self.search_edit, 1)

        self.refresh_button = remember_translation(QPushButton(tr("Refresh List"), self._filter_card), 'Refresh List')
        self.refresh_button.clicked.connect(self.start_load_apps)
        top_bar.addWidget(self.refresh_button)

        main_layout.addWidget(self._filter_card)

        # App Sandbox / Full Disk Access Guidance Banner
        self.fda_banner = QFrame(self)
        self.fda_banner.setObjectName("uninstallFdaBanner")
        self.fda_banner.setFrameShape(QFrame.Shape.NoFrame)
        fda_layout = QHBoxLayout(self.fda_banner)
        fda_layout.setContentsMargins(*insets("md", "sm"))
        fda_layout.setSpacing(space("md"))

        fda_icon = QLabel("⚠️", self.fda_banner)
        fda_icon.setStyleSheet(f"font-size: {font_px('callout')}px;")
        fda_layout.addWidget(fda_icon)

        self.fda_label = remember_translation(QLabel(
            tr(
                "App Sandbox Notice: In the App Store edition, Full Disk Access is recommended "
                "to discover and clean application caches and remnants in Library."
            ),
            self.fda_banner,
        ), 'App Sandbox Notice: In the App Store edition, Full Disk Access is recommended to discover and clean application caches and remnants in Library.')
        self.fda_label.setWordWrap(True)
        fda_layout.addWidget(self.fda_label, 1)

        self.btn_open_fda = remember_translation(QPushButton(tr("Grant Access in Settings…"), self.fda_banner), 'Grant Access in Settings…')
        self.btn_open_fda.clicked.connect(open_full_disk_access_settings)
        fda_layout.addWidget(self.btn_open_fda)

        self.btn_check_fda = remember_translation(QPushButton(tr("Re-check"), self.fda_banner), 'Re-check')
        self.btn_check_fda.clicked.connect(self._check_fda_status)
        fda_layout.addWidget(self.btn_check_fda)

        main_layout.addWidget(self.fda_banner)
        self._check_fda_status()

        # Splitter: Left = App Table, Right = Detail Preview
        self.splitter = QSplitter(Qt.Orientation.Horizontal, self)

        # Left Widget: App List
        left_widget = QWidget(self.splitter)
        left_layout = QVBoxLayout(left_widget)
        left_layout.setContentsMargins(*insets("none"))
        left_layout.setSpacing(space("sm"))

        self.left_header = remember_translation(QLabel(tr("Installed Applications"), left_widget), 'Installed Applications')
        left_layout.addWidget(self.left_header)

        self.app_table = QTableWidget(left_widget)
        self.app_table.setColumnCount(4)
        self.app_table.setHorizontalHeaderLabels([
            tr("Application"),
            tr("Version"),
            tr("Size"),
            tr("Installed Date"),
        ])
        header = self.app_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Interactive)
        header.setMinimumSectionSize(40)
        header.resizeSection(1, 75)   # e.g. "25.3.1" / "2024.1"
        header.resizeSection(2, 68)   # e.g. "689.5 MB" / "1.2 GB"
        header.resizeSection(3, 112)  # "Installed Date" + sort arrow fits cleanly
        header.setSectionsClickable(True)
        header.setSortIndicatorShown(True)
        self.app_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.app_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.app_table.setAlternatingRowColors(True)
        self.app_table.setShowGrid(False)
        self.app_table.verticalHeader().setVisible(False)
        self.app_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.app_table.setSortingEnabled(True)
        self.app_table.itemSelectionChanged.connect(self._on_app_selection_changed)
        left_layout.addWidget(self.app_table, 1)

        self.splitter.addWidget(left_widget)

        # Right Widget: Detail & Remnants Preview wrapped in DialogCardFrame
        right_widget = QWidget(self.splitter)
        right_layout = QVBoxLayout(right_widget)
        right_layout.setContentsMargins(*insets("none"))
        right_layout.setSpacing(space("sm"))

        self.right_header = remember_translation(QLabel(tr("Application Details & Leftovers"), right_widget), 'Application Details & Leftovers')
        right_layout.addWidget(self.right_header)

        self.detail_card = DialogCardFrame(right_widget)
        detail_card_layout = QVBoxLayout(self.detail_card)
        detail_card_layout.setContentsMargins(*insets("md"))
        detail_card_layout.setSpacing(space("sm"))

        info_layout = QVBoxLayout()
        info_layout.setContentsMargins(*insets("none"))
        info_layout.setSpacing(space("xs"))

        self.detail_name_label = remember_translation(QLabel(tr("No application selected"), self.detail_card), 'No application selected')
        name_font = QFont()
        name_font.setPointSize(13)
        name_font.setBold(True)
        self.detail_name_label.setFont(name_font)
        info_layout.addWidget(self.detail_name_label)

        self.detail_bundle_label = QLabel("", self.detail_card)
        info_layout.addWidget(self.detail_bundle_label)

        self.detail_path_label = QLabel("", self.detail_card)
        self.detail_path_label.setWordWrap(True)
        info_layout.addWidget(self.detail_path_label)

        self.total_footprint_label = QLabel("", self.detail_card)
        info_layout.addWidget(self.total_footprint_label)

        detail_card_layout.addLayout(info_layout)
        detail_card_layout.addWidget(make_hairline_divider(self.detail_card))

        # Remnants table
        self.remnants_title = remember_translation(QLabel(tr("Discovered Remnant Files:"), self.detail_card), 'Discovered Remnant Files:')
        detail_card_layout.addWidget(self.remnants_title)

        self.remnants_table = QTableWidget(self.detail_card)
        self.remnants_table.setColumnCount(3)
        self.remnants_table.setHorizontalHeaderLabels([
            tr("Remnant Path"),
            tr("Category"),
            tr("Size"),
        ])
        header_rem = self.remnants_table.horizontalHeader()
        header_rem.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header_rem.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header_rem.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        header_rem.setSectionsClickable(True)
        header_rem.setSortIndicatorShown(True)
        self.remnants_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.remnants_table.setAlternatingRowColors(True)
        self.remnants_table.setShowGrid(False)
        self.remnants_table.verticalHeader().setVisible(False)
        self.remnants_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.remnants_table.setSortingEnabled(True)
        detail_card_layout.addWidget(self.remnants_table, 1)

        right_layout.addWidget(self.detail_card, 1)

        self.splitter.addWidget(right_widget)
        self.splitter.setChildrenCollapsible(False)
        self.splitter.setStretchFactor(0, 3)
        self.splitter.setStretchFactor(1, 2)
        self.splitter.setSizes([640, 440])

        main_layout.addWidget(self.splitter, 1)

        # Progress bar & status line
        prog_frame = DialogCardFrame(self)
        prog_layout = QVBoxLayout(prog_frame)
        prog_layout.setContentsMargins(*insets("md", "sm"))
        prog_layout.setSpacing(space("xs"))

        self.step_label = remember_translation(QLabel(tr("Ready"), self), 'Ready')
        prog_layout.addWidget(self.step_label)

        self.progress_bar = QProgressBar(self)
        self.progress_bar.setFixedHeight(12)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setTextVisible(False)
        prog_layout.addWidget(self.progress_bar)

        main_layout.addWidget(prog_frame)
        main_layout.addWidget(make_hairline_divider(self))

        # Bottom Actions Bar
        bottom_bar = QHBoxLayout()
        bottom_bar.setSpacing(space("md"))

        self.app_count_label = QLabel("", self)
        bottom_bar.addWidget(self.app_count_label)

        bottom_bar.addStretch(1)

        self.remnants_only_button = remember_translation(QPushButton(tr("Delete Remnants Only"), self), 'Delete Remnants Only')
        self.remnants_only_button.setEnabled(False)
        self.remnants_only_button.clicked.connect(self._on_delete_remnants_only_clicked)
        bottom_bar.addWidget(self.remnants_only_button)

        self.delete_button = remember_translation(QPushButton(tr("Delete App & Remnants").replace("&", "&&"), self), 'Delete App & Remnants')
        self.delete_button.setEnabled(False)
        self.delete_button.setProperty("role", "destructive")
        self.delete_button.setProperty("prominent", True)
        self.delete_button.clicked.connect(self._on_delete_full_clicked)
        bottom_bar.addWidget(self.delete_button)

        self.close_button = remember_translation(QPushButton(tr("Close"), self), 'Close')
        self.close_button.clicked.connect(self.accept)
        bottom_bar.addWidget(self.close_button)

        main_layout.addLayout(bottom_bar)

    def _on_theme_changed(self, _theme: str) -> None:
        self._apply_theme_colors()

    def _apply_theme_colors(self) -> None:
        """Apply theme-aware tokens across UninstallPanel labels, banners, and table cells."""
        tokens = ThemeManager.instance().tokens()
        self.fda_banner.setStyleSheet(
            f"QFrame#uninstallFdaBanner {{ background-color: {tokens.marked}; "
            f"border: 1px solid {tokens.marked_border}; border-radius: 10px; }}"
            f"QFrame#uninstallFdaBanner QLabel {{ color: {tokens.text}; "
            f"font-size: {font_px('footnote')}px; background: transparent; border: none; }}"
        )
        self.left_header.setStyleSheet(f"font-weight: bold; color: {tokens.text};")
        self.right_header.setStyleSheet(f"font-weight: bold; color: {tokens.text};")
        self.detail_bundle_label.setStyleSheet(f"color: {tokens.secondary}; font-size: {font_px('caption')}px;")
        self.detail_path_label.setStyleSheet(f"color: {tokens.secondary}; font-size: {font_px('caption')}px;")
        self.total_footprint_label.setStyleSheet(f"font-weight: bold; color: {tokens.accent}; margin-top: 4px;")
        self.remnants_title.setStyleSheet(f"font-weight: 500; font-size: {font_px('caption')}px; color: {tokens.secondary};")
        self.step_label.setStyleSheet(f"font-weight: 500; color: {tokens.text};")
        self.app_count_label.setStyleSheet(f"color: {tokens.secondary}; font-size: {font_px('caption')}px;")

        sec_color = QColor(tokens.secondary)
        app_blocked = self.app_table.signalsBlocked()
        self.app_table.blockSignals(True)
        for row in range(self.app_table.rowCount()):
            for col in (1, 3):
                item = self.app_table.item(row, col)
                if item is not None:
                    item.setForeground(sec_color)
        self.app_table.blockSignals(app_blocked)

        rem_blocked = self.remnants_table.signalsBlocked()
        self.remnants_table.blockSignals(True)
        for row in range(self.remnants_table.rowCount()):
            cat_item = self.remnants_table.item(row, 1)
            if cat_item is not None:
                cat_item.setForeground(sec_color)
        self.remnants_table.blockSignals(rem_blocked)

    def changeEvent(self, event: QEvent) -> None:
        if event.type() in (QEvent.Type.ThemeChange, QEvent.Type.PaletteChange):
            self._apply_theme_colors()
        elif event.type() == QEvent.Type.LanguageChange:
            self.retranslate_ui()
        super().changeEvent(event)

    def _connect_bridge(self) -> None:
        bridge = AtbSysBridge.instance()
        bridge.uninstall_apps_loaded.connect(self._on_apps_loaded)
        bridge.uninstall_preview_ready.connect(self._on_preview_ready)
        bridge.uninstall_progress.connect(self._on_uninstall_progress)
        bridge.uninstall_result_ready.connect(self._on_uninstall_result_ready)
        bridge.uninstall_completed.connect(self._on_uninstall_completed_signal)
        bridge.uninstall_error.connect(self._on_bridge_error)
        bridge.uninstall_unavailable.connect(self._on_bridge_unavailable)
        self._bridge_connected = True

    def _cleanup_on_close(self) -> None:
        self._cleanup_i18n()
        self._closed = True
        worker = getattr(self, "_trash_worker", None)
        self._trash_worker = None
        self._pending_trash_ctx = None
        if worker is not None:
            safe_disconnect(worker.finished_trash, self._on_app_trash_finished)
            delete_thread_when_finished(worker)
        try:
            AtbSysBridge.instance().cancel_uninstall()
        except Exception as exc:  # Best-effort teardown; nothing left to clean up.
            logger.debug("Failed to cancel uninstall on close: %s", exc)
        if self._theme_connected:
            self._theme_connected = False
            safe_disconnect(ThemeManager.instance().theme_changed, self._on_theme_changed)
        if self._bridge_connected:
            self._bridge_connected = False
            bridge = AtbSysBridge.instance()
            for sig, slot in (
                (bridge.uninstall_apps_loaded, self._on_apps_loaded),
                (bridge.uninstall_preview_ready, self._on_preview_ready),
                (bridge.uninstall_progress, self._on_uninstall_progress),
                (bridge.uninstall_result_ready, self._on_uninstall_result_ready),
                (bridge.uninstall_completed, self._on_uninstall_completed_signal),
                (bridge.uninstall_error, self._on_bridge_error),
                (bridge.uninstall_unavailable, self._on_bridge_unavailable),
            ):
                safe_disconnect(sig, slot)
        self._apps = []

    def done(self, result: int) -> None:
        self._cleanup_on_close()
        super().done(result)
        self.deleteLater()

    def closeEvent(self, event) -> None:
        self._cleanup_on_close()
        super().closeEvent(event)
        self.deleteLater()

    # -------------------------------------------------------------------------
    # App List Loading & Filtering
    # -------------------------------------------------------------------------

    def start_load_apps(self) -> None:
        if self._is_uninstalling:
            return

        self.step_label.setText(tr("Scanning installed applications..."))
        self.progress_bar.setRange(0, 0)
        self.refresh_button.setEnabled(False)
        self.delete_button.setEnabled(False)
        self.remnants_only_button.setEnabled(False)

        bridge = AtbSysBridge.instance()
        success = bridge.run_uninstall_list()
        if not success:
            self.progress_bar.setRange(0, 100)
            self.progress_bar.setValue(0)
            self.refresh_button.setEnabled(True)
            self.step_label.setText(tr("Could not scan applications."))

    def _on_apps_loaded(self, apps: list[AppInfo]) -> None:
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(100)
        self.refresh_button.setEnabled(True)
        self.populate_apps(apps)

    def populate_apps(self, apps: list[AppInfo]) -> None:
        self._apps = list(apps)
        self.app_table.blockSignals(True)
        self.app_table.setSortingEnabled(False)
        self.app_table.setRowCount(len(apps))

        for row, app in enumerate(apps):
            # Column 0: Icon + Name
            name_item = QTableWidgetItem(app.name)
            if app.icon_path and os.path.exists(app.icon_path):
                name_item.setIcon(QIcon(app.icon_path))
            name_item.setToolTip(f"{app.name} ({app.path})" if app.path else app.name)
            name_item.setData(Qt.ItemDataRole.UserRole, app)
            self.app_table.setItem(row, 0, name_item)

            # Column 1: Version (natural semver sorting)
            sec_color = QColor(ThemeManager.instance().tokens().secondary)
            ver_item = VersionTableWidgetItem(app.version or "-")
            ver_item.setForeground(sec_color)
            self.app_table.setItem(row, 1, ver_item)

            # Column 2: Size (numeric sorting by raw bytes)
            size_item = NumericTableWidgetItem(app.human_size)
            size_item.setData(Qt.ItemDataRole.UserRole, app.size_bytes)
            size_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.app_table.setItem(row, 2, size_item)

            # Column 3: Install date (ISO YYYY-MM-DD, sorts lexicographically)
            date_text = app.install_date if app.install_date else "-"
            date_item = DateTableWidgetItem(date_text)
            date_item.setForeground(sec_color)
            date_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter | Qt.AlignmentFlag.AlignVCenter)
            self.app_table.setItem(row, 3, date_item)

        self.app_table.setSortingEnabled(True)
        self.app_table.blockSignals(False)
        self.app_count_label.setText(tr("%1 applications").replace("%1", str(len(apps))))
        self.step_label.setText(tr("Loaded %1 applications.").replace("%1", str(len(apps))))
        self._apply_filter()

    def _on_search_text_changed(self, text: str) -> None:
        self._apply_filter()

    def _apply_filter(self) -> None:
        query = self.search_edit.text().strip().lower()
        for row in range(self.app_table.rowCount()):
            item = self.app_table.item(row, 0)
            if not item:
                continue
            app: Optional[AppInfo] = item.data(Qt.ItemDataRole.UserRole)
            if not app:
                continue
            matches = (
                not query
                or query in app.name.lower()
                or query in app.bundle_id.lower()
            )
            self.app_table.setRowHidden(row, not matches)

    # -------------------------------------------------------------------------
    # App Selection & Preview
    # -------------------------------------------------------------------------

    def _on_app_selection_changed(self) -> None:
        if self._is_uninstalling:
            return
        selected_rows = self.app_table.selectedItems()
        if not selected_rows:
            self._selected_app = None
            self._current_preview = None
            self.delete_button.setEnabled(False)
            self.remnants_only_button.setEnabled(False)
            return

        row = self.app_table.currentRow()
        item = self.app_table.item(row, 0)
        if not item:
            return

        app: Optional[AppInfo] = item.data(Qt.ItemDataRole.UserRole)
        if not app:
            return

        self._selected_app = app
        self._current_preview = None
        self.delete_button.setEnabled(False)
        self.remnants_only_button.setEnabled(False)
        self.step_label.setText(tr("Searching remnant files for %1...").replace("%1", app.name))
        self.progress_bar.setRange(0, 0)

        bridge = AtbSysBridge.instance()
        try:
            bridge.cancel_uninstall()
        except Exception as exc:  # No previous preview to cancel.
            logger.debug("Failed to cancel previous uninstall preview: %s", exc)

        if app.path and os.path.exists(app.path) and app.path.endswith(".app"):
            target = app.path
        elif app.bundle_id:
            target = app.bundle_id
        else:
            target = app.name
        bridge.run_uninstall_preview(target)

    def _on_preview_ready(self, preview: UninstallPreview) -> None:
        if self._is_uninstalling or not self._selected_app:
            return

        target_match = False
        if preview.app:
            if preview.app.path and self._selected_app.path:
                target_match = os.path.realpath(preview.app.path) == os.path.realpath(self._selected_app.path)
            elif preview.app.bundle_id and self._selected_app.bundle_id and preview.app.bundle_id == self._selected_app.bundle_id:
                target_match = True
            elif preview.app.name and preview.app.name == self._selected_app.name:
                target_match = True
            elif preview.app.path and preview.app.path == self._selected_app.path:
                target_match = True

        if not target_match:
            return

        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(100)
        self.step_label.setText(tr("Preview ready for %1.").replace("%1", preview.app.name))
        self.display_preview(preview)

    def retranslate_ui(self) -> None:
        """Refresh static controls and retained-data labels without restarting work."""
        self.setWindowTitle(tr("Application Uninstaller"))
        retranslate_widgets(self)
        self.search_edit.setPlaceholderText(tr("Search applications by name or bundle ID..."))
        self.app_table.setHorizontalHeaderLabels([tr("Application"), tr("Version"), tr("Size"), tr("Installed Date")])
        self.remnants_table.setHorizontalHeaderLabels([tr("Remnant Path"), tr("Category"), tr("Size")])
        if self._current_preview and not self._is_uninstalling:
            self.display_preview(self._current_preview)

    def display_preview(self, preview: UninstallPreview) -> None:
        self._current_preview = preview
        if preview.app and preview.app.name:
            self._selected_app = preview.app
        app = preview.app

        self.detail_name_label.setText(app.name or tr("Unknown Application"))
        self.detail_bundle_label.setText(app.bundle_id or tr("No Bundle Identifier"))
        self.detail_path_label.setText(app.path or tr("App path unknown"))

        footprint_str = tr("Total Disk Footprint: %1 (%2 remnants)").replace(
            "%1", preview.human_size
        ).replace("%2", str(len(preview.remnants)))
        self.total_footprint_label.setText(footprint_str)

        self.remnants_table.blockSignals(True)
        self.remnants_table.setSortingEnabled(False)
        self.remnants_table.setRowCount(len(preview.remnants))

        for row, remnant in enumerate(preview.remnants):
            path_item = QTableWidgetItem(remnant.path)
            path_item.setToolTip(remnant.path)
            self.remnants_table.setItem(row, 0, path_item)

            cat_item = QTableWidgetItem(tr(remnant.category))  # i18n: dynamic
            if not remnant.selected:
                cat_item.setText(tr("Kept") + " — " + cat_item.text())
            cat_item.setForeground(QColor(ThemeManager.instance().tokens().secondary))
            self.remnants_table.setItem(row, 1, cat_item)

            size_item = NumericTableWidgetItem(remnant.human_size)
            size_item.setData(Qt.ItemDataRole.UserRole, remnant.size_bytes)
            size_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.remnants_table.setItem(row, 2, size_item)

        self.remnants_table.setSortingEnabled(True)
        self.remnants_table.blockSignals(False)

        self.delete_button.setEnabled(bool(preview.plan_id))
        self.remnants_only_button.setEnabled(bool(preview.plan_id) and any(r.selected for r in preview.remnants))

    # -------------------------------------------------------------------------
    # Execution & Confirmation
    # -------------------------------------------------------------------------

    def _on_delete_full_clicked(self) -> None:
        if not self._current_preview and not self._selected_app:
            return

        app = self._current_preview.app if (self._current_preview and self._current_preview.app.name) else self._selected_app
        if not app:
            return

        msg = tr(
            "Are you sure you want to completely uninstall '%1'?\n\n"
            "This will permanently delete the application bundle:\n%2\n\n"
            "Along with %3 remnant item(s) (%4 total space to reclaim)."
        ).replace("%1", app.name).replace("%2", app.path).replace(
            "%3", str(sum(r.selected for r in self._current_preview.remnants)) if self._current_preview else "0"
        ).replace("%4", format_bytes(app.size_bytes + sum(r.size_bytes for r in self._current_preview.remnants if r.selected)) if self._current_preview else app.human_size)

        reply = QMessageBox.question(
            self,
            tr("Confirm Application Uninstallation"),
            msg,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self._execute_uninstall(remnants_only=False)

    def _on_delete_remnants_only_clicked(self) -> None:
        if not self._current_preview or not self._current_preview.plan_id:
            return

        app = self._current_preview.app if (self._current_preview and self._current_preview.app.name) else self._selected_app
        if not app:
            return
        remnants_count = sum(r.selected for r in self._current_preview.remnants)
        if remnants_count == 0:
            notify_in_window(self, tr("No leftover remnant files were found for this application."))
            return

        msg = tr(
            "Are you sure you want to delete only the %1 leftover remnant file(s) for '%2'?\n\n"
            "The main application bundle will remain untouched."
        ).replace("%1", str(remnants_count)).replace("%2", app.name)

        reply = QMessageBox.question(
            self,
            tr("Confirm Remnant Removal"),
            msg,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self._execute_uninstall(remnants_only=True)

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

    def _execute_uninstall(self, remnants_only: bool) -> None:
        if not self._selected_app and not self._current_preview:
            return

        if not self._current_preview or not self._current_preview.plan_id:
            self.step_label.setText(tr("Scan again before continuing."))
            return

        app = self._current_preview.app if self._current_preview and self._current_preview.app.name else self._selected_app
        if not remnants_only and is_sandboxed() and not _reviewed_app_is_current(self._current_preview):
            self.step_label.setText(tr("Scan again before continuing."))
            self.delete_button.setEnabled(False)
            self.remnants_only_button.setEnabled(False)
            return
        if app.path and os.path.exists(app.path) and app.path.endswith(".app"):
            target = app.path
        elif app.bundle_id:
            target = app.bundle_id
        else:
            target = app.name

        self._is_uninstalling = True
        self._is_remnants_only = remnants_only
        self._app_trashed = False
        self._pending_completed_ack = None
        self.delete_button.setEnabled(False)
        self.remnants_only_button.setEnabled(False)
        self.refresh_button.setEnabled(False)
        self.app_table.setEnabled(False)
        self.search_edit.setEnabled(False)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.step_label.setText(tr("Starting uninstallation of %1...").replace("%1", app.name))

        bridge = AtbSysBridge.instance()

        # In macOS App Sandbox, directly deleting /Applications/Foo.app via POSIX
        # syscalls fails with Permission Denied. Use macOS native Trash (send_to_trash)
        # for the main application bundle, allowing macOS to prompt for Touch ID/password,
        # then proceed to clean leftover remnants via bridge.
        if not remnants_only and is_sandboxed() and app.path and os.path.exists(app.path):
            self.step_label.setText(tr("Moving %1 to Trash...").replace("%1", app.name))
            self._pending_trash_ctx = (app, target, bridge)
            worker = _AppTrashWorker(app.path, send_to_trash, self)
            worker.finished_trash.connect(self._on_app_trash_finished)
            worker.finished.connect(lambda w=worker: self._on_trash_worker_done(w))
            self._trash_worker = worker
            worker.start()
            return

        ok = bridge.run_uninstall_execute(target, remnants_only=remnants_only, preview=self._current_preview)
        if not ok:
            self._handle_uninstall_start_failure()

    def _on_trash_worker_done(self, worker: _AppTrashWorker) -> None:
        if self._trash_worker is worker:
            self._trash_worker = None
        delete_thread_when_finished(worker)

    def _handle_uninstall_start_failure(self) -> None:
        self._is_uninstalling = False
        self.refresh_button.setEnabled(True)
        self.app_table.setEnabled(True)
        self.search_edit.setEnabled(True)
        self.delete_button.setEnabled(True)
        self.remnants_only_button.setEnabled(True)
        self.step_label.setText(tr("Failed to start uninstallation."))

    def _on_app_trash_finished(self, ok: bool, err_msg: str) -> None:
        ctx = self._pending_trash_ctx
        self._pending_trash_ctx = None
        if self._closed or ctx is None:
            return
        app, target, bridge = ctx
        if ok:
            remnants_count = sum(r.selected for r in self._current_preview.remnants) if self._current_preview else 0
            if remnants_count > 0:
                self._app_trashed = True
                self._starting_remnant_cleanup = True
                try:
                    started = bridge.run_uninstall_execute(target, remnants_only=True, preview=self._current_preview)
                finally:
                    self._starting_remnant_cleanup = False
                if started:
                    return
                self._on_app_trashed_remnants_failed(app.name, app.size_bytes, plan_consumed=False)
                return
            self._on_uninstall_completed(app.name, app.size_bytes, success=True)
            return

        logger.warning("send_to_trash failed for %s: %s", app.path, err_msg)
        started = bridge.run_uninstall_execute(target, remnants_only=False, preview=self._current_preview)
        if not started:
            self._handle_uninstall_start_failure()

    def _on_uninstall_progress(self, app_name: str, done: int, total: int) -> None:
        if total > 0:
            pct = int((done / total) * 100)
            self.progress_bar.setValue(pct)
            self.step_label.setText(
                tr("Uninstalling %1 (%2 / %3 items)...").replace("%1", app_name).replace(
                    "%2", str(done)
                ).replace("%3", str(total))
            )

    def _on_app_trashed_remnants_failed(
        self,
        app_name: str,
        freed_bytes: int,
        plan_consumed: bool,
        errors: list[str] | None = None,
    ) -> None:
        """Report partial success: the app is in the Trash but its remnants were not removed."""
        if not self._app_trashed:
            return
        self._app_trashed = False
        self._is_uninstalling = False
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(100)
        self.refresh_button.setEnabled(True)
        self.app_table.setEnabled(True)
        self.search_edit.setEnabled(True)
        self.delete_button.setEnabled(False)
        self._record_audit(app_name, freed_bytes, success=False)
        self._is_remnants_only = False

        preview = self._current_preview
        if plan_consumed and preview:
            # The bridge received the single-use plan; a retry needs a fresh scan.
            preview.plan_id = ""
        can_retry = bool(preview and preview.plan_id and any(r.selected for r in preview.remnants))
        self.remnants_only_button.setEnabled(can_retry)
        if can_retry:
            msg = tr(
                "%1 was moved to the Trash, but its leftover files could not be removed. "
                "Click \"Delete Remnants Only\" to try again."
            ).replace("%1", app_name)
        else:
            msg = tr(
                "%1 was moved to the Trash, but its leftover files could not be removed. "
                "Scan again to remove them."
            ).replace("%1", app_name)
        self.step_label.setText(msg)
        error_list = [str(err) for err in (errors or []) if str(err)]
        warning_msg = f"{msg}\n\n" + "\n".join(error_list) if error_list else msg
        QMessageBox.warning(self, tr("Uninstall Partially Completed"), warning_msg)

    def _on_uninstall_result_ready(self, result: object) -> None:
        """Handle structured uninstall completion details without duplicate audit or popups."""
        if not isinstance(result, dict):
            return
        app_name = str(result.get("app_name", ""))
        freed_bytes = int(result.get("freed_bytes", 0))
        success = bool(result.get("success", False))
        raw_errors = result.get("errors") or []
        errors = (
            [str(err) for err in raw_errors if str(err)]
            if isinstance(raw_errors, (list, tuple))
            else [str(raw_errors)]
        )
        self._pending_completed_ack = (app_name, freed_bytes, success)
        self._on_uninstall_completed(app_name, freed_bytes, success, errors=errors)

    def _on_uninstall_completed_signal(self, app_name: str, freed_bytes: int, success: bool) -> None:
        """Handle legacy 3-arg uninstall_completed if not already handled by uninstall_result_ready."""
        if self._pending_completed_ack == (app_name, freed_bytes, success):
            self._pending_completed_ack = None
            return
        self._pending_completed_ack = None
        self._on_uninstall_completed(app_name, freed_bytes, success)

    def _on_uninstall_completed(
        self,
        app_name: str,
        freed_bytes: int,
        success: bool,
        errors: list[str] | None = None,
    ) -> None:
        error_list = [str(err) for err in (errors or []) if str(err)]
        effective_success = bool(success) and not error_list
        if not effective_success and self._app_trashed:
            self._on_app_trashed_remnants_failed(
                app_name, freed_bytes, plan_consumed=True, errors=error_list
            )
            return
        self._app_trashed = False
        self._is_uninstalling = False
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(100)
        self.refresh_button.setEnabled(True)
        self.app_table.setEnabled(True)
        self.search_edit.setEnabled(True)
        self.delete_button.setEnabled(False)
        self.remnants_only_button.setEnabled(False)
        self._record_audit(app_name, freed_bytes, effective_success)

        if effective_success:
            freed_str = format_bytes(freed_bytes)
            if self._is_remnants_only:
                self.step_label.setText(
                    tr("Successfully removed remnants for %1 (freed %2).").replace(
                        "%1", app_name
                    ).replace("%2", freed_str)
                )
                if self._current_preview:
                    self._current_preview.remnants = [r for r in self._current_preview.remnants if not r.selected]
                    self._current_preview.plan_id = ""
                    self._current_preview.total_bytes = self._current_preview.app.size_bytes + sum(r.size_bytes for r in self._current_preview.remnants)
                    self.display_preview(self._current_preview)
                self.delete_button.setEnabled(False)
                self.remnants_only_button.setEnabled(False)
            else:
                self.step_label.setText(
                    tr("Successfully uninstalled %1 (freed %2).").replace("%1", app_name).replace(
                        "%2", freed_str
                    )
                )
                # Remove uninstalled app from our list and table
                self._apps = [
                    a for a in self._apps
                    if not (self._current_preview and a.path == self._current_preview.app.path)
                ]
                self.populate_apps(self._apps)

                # Clear details
                self.detail_name_label.setText(tr("Uninstalled %1").replace("%1", app_name))
                self.detail_bundle_label.setText("")
                self.detail_path_label.setText("")
                self.total_footprint_label.setText(tr("Reclaimed: %1").replace("%1", freed_str))
                self.remnants_table.setRowCount(0)

            if not self._is_remnants_only:
                self._current_preview = None
                self._selected_app = None
        else:
            if self._current_preview:
                self._current_preview.plan_id = ""
            self.step_label.setText(tr("Uninstallation of %1 encountered an error.").replace("%1", app_name))
            warning_msg = tr("Uninstallation of '%1' could not be completed.").replace("%1", app_name)
            if error_list:
                details = tr("Uninstallation was incomplete: %1").replace("%1", "\n".join(error_list))
                warning_msg = f"{warning_msg}\n\n{details}"
            QMessageBox.warning(
                self,
                tr("Uninstall Failed"),
                warning_msg,
            )

    def _record_audit(self, app_name: str, freed_bytes: int, success: bool) -> None:
        """Record the uninstall operation in the audit log."""
        try:
            from atbcmder.core.atbsys.audit import log_uninstall_operation
            app_info = self._selected_app or (self._current_preview.app if self._current_preview else None)
            bundle_id = app_info.bundle_id if app_info else ""
            app_path = app_info.path if app_info else ""
            remnants_count = sum(r.selected for r in self._current_preview.remnants) if self._current_preview else 0
            log_uninstall_operation(
                app_name=app_name,
                bundle_id=bundle_id,
                app_path=app_path,
                remnants_count=remnants_count,
                freed_bytes=freed_bytes,
                remnants_only=self._is_remnants_only,
                success=success,
            )
        except Exception as exc:
            logger.error("Failed to log uninstall operation: %s", exc)

    def _on_bridge_error(self, message: str) -> None:
        if self._app_trashed and self._is_uninstalling and not self._starting_remnant_cleanup:
            # Remnant cleanup failed after it started; the app itself is already in the Trash.
            logger.warning("Remnant cleanup failed after moving the app to the Trash: %s", message)
            app_name = self._current_preview.app.name if self._current_preview else ""
            self._on_app_trashed_remnants_failed(app_name, 0, plan_consumed=True)
            return
        self._is_uninstalling = False
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.refresh_button.setEnabled(True)
        self.app_table.setEnabled(True)
        self.search_edit.setEnabled(True)
        if self._current_preview:
            self.delete_button.setEnabled(bool(self._current_preview.plan_id))
            self.remnants_only_button.setEnabled(bool(self._current_preview.plan_id) and any(r.selected for r in self._current_preview.remnants))
        self.step_label.setText(tr("Error: %1").replace("%1", message))

    def _on_bridge_unavailable(self, _msg: str = "") -> None:
        self._is_uninstalling = False
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.refresh_button.setEnabled(True)
        self.app_table.setEnabled(True)
        self.search_edit.setEnabled(True)
        self.step_label.setText(tr("ATBSys bridge executable is unavailable."))
