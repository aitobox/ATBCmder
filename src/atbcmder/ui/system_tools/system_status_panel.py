"""Comprehensive macOS-styled System Status & Resource Monitor Panel.

Provides real-time visualization of CPU load & history sparkline, Memory distribution &
pressure, mounted storage volumes, network interfaces & throughput, and a searchable/sortable
top process monitor.

In the macOS App Store sandbox environment, the bottom section presents a dual-tab
``QTabWidget`` hosting "Top Processes" as the default tab alongside a filtered,
non-blocking "Running Applications" view powered by
``NSWorkspace.sharedWorkspace().runningApplications()``.
"""

from __future__ import annotations

from collections import deque
import contextlib
from dataclasses import dataclass
import logging
import os
import signal
import subprocess
import sys
from typing import Any, Optional

from PySide6.QtCore import QEvent, QFileInfo, QPoint, QPointF, QRect, QSize, Qt, QThread, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QIcon,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
)
from PySide6.QtWidgets import (
    QDialog,
    QFileIconProvider,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QStyle,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)
import shiboken6

from atbcmder.core.i18n import safe_tr, tr
from atbcmder.core.theme_manager import ThemeManager
from atbcmder.core.atbsys.bridge import AtbSysBridge
from atbcmder.platform.macos_sandbox import is_sandboxed
from atbcmder.core.atbsys.schemas import (
    DiskInfo,
    ProcessInfo,
    StatusSnapshot,
    format_bytes,
)
from atbcmder.ui.dialog_chrome import DialogHeaderBar, make_hairline_divider
from atbcmder.ui.system_tools.status_popup import format_rate_compact, get_threshold_color
from atbcmder.utils.qt_utils import clear_layout, safe_disconnect, safe_qthread_cleanup
from atbcmder.core.theme_metrics import font_px, insets, space

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Running Applications data model (sandbox mode)
# ---------------------------------------------------------------------------


@dataclass
class RunningAppInfo:
    """Metadata for a running macOS application (sandbox-safe, NSWorkspace-based)."""

    name: str
    pid: int
    bundle_id: str = ""
    status: str = "Background"   # "Active" | "Background" | "Accessory"
    icon_pixmap: Optional[Any] = None  # QPixmap or None
    launch_date: str = ""
    bundle_path: str = ""


class RunningAppsWorker(QThread):
    """Background thread that polls NSWorkspace for running applications every 3 s.

    Emits ``apps_updated`` with a list of :class:`RunningAppInfo` objects.
    Falls back gracefully to an empty list when PyObjC / AppKit is unavailable
    (e.g. non-Darwin platform, CI test environment without Objective-C bridge).
    """

    apps_updated: Signal = Signal(list)

    def __init__(self, parent: Optional[QWidget | QThread] = None) -> None:
        super().__init__(parent)
        self._stop_flag = False

    def stop(self) -> None:
        """Signal the worker loop to exit on the next iteration."""
        self._stop_flag = True
        self.requestInterruption()

    def cancel(self) -> None:
        """Alias for stop() compatible with standard QThread cleanup protocols."""
        self.stop()

    def run(self) -> None:
        """Poll loop — fetches apps every 3 s until stop() is called."""
        while not self._stop_flag and not self.isInterruptionRequested():
            try:
                apps = self._fetch_apps()
                if not self._stop_flag and not self.isInterruptionRequested():
                    self.apps_updated.emit(apps)
            except Exception as exc:
                logger.warning("RunningAppsWorker poll error: %s", exc)
                self.apps_updated.emit([])
            # Sleep in 100 ms slices so stop() is responsive
            for _ in range(30):
                if self._stop_flag or self.isInterruptionRequested():
                    break
                self.msleep(100)

    def _fetch_apps(self) -> list[RunningAppInfo]:
        """Query NSWorkspace for running Regular/Accessory apps and return metadata-only RunningAppInfo list."""
        if sys.platform != "darwin":
            return []
        try:
            from AppKit import NSWorkspace, NSApplicationActivationPolicyRegular  # type: ignore[import]
            from AppKit import NSApplicationActivationPolicyAccessory  # type: ignore[import]
        except ImportError:
            logger.debug("AppKit not available — running apps list empty")
            return []

        try:
            import objc  # type: ignore[import]

            pool_ctx = objc.autorelease_pool()
        except ImportError:
            pool_ctx = contextlib.nullcontext()

        result: list[RunningAppInfo] = []
        with pool_ctx:
            try:
                workspace = NSWorkspace.sharedWorkspace()
                running_apps = workspace.runningApplications()
            except Exception as exc:
                logger.warning("NSWorkspace query failed: %s", exc)
                return []

            for app in running_apps or []:
                if self._stop_flag or self.isInterruptionRequested():
                    break
                try:
                    # Drop NSApplicationActivationPolicyProhibited (Widget/XPC extensions)
                    policy = app.activationPolicy()
                    if policy not in (
                        NSApplicationActivationPolicyRegular,
                        NSApplicationActivationPolicyAccessory,
                    ):
                        continue

                    if policy == NSApplicationActivationPolicyRegular:
                        status = "Active" if app.isActive() else "Background"
                    else:
                        status = "Accessory"

                    name: str = str(app.localizedName() or "") or str(app.bundleIdentifier() or "Unknown")
                    pid: int = int(app.processIdentifier())
                    bundle_id: str = str(app.bundleIdentifier() or "")
                    bundle_path: str = ""
                    try:
                        url = app.bundleURL()
                        if url:
                            p = url.path()
                            if p:
                                bundle_path = str(p)
                    except Exception as exc:  # Optional info row; left blank.
                        logger.debug("Error reading app bundleURL: %s", exc)

                    # Launch date
                    launch_date = ""
                    try:
                        ld = app.launchDate()
                        if ld:
                            launch_date = str(ld.descriptionWithLocale_(None) or "")
                            # Truncate to date+time only (first 19 chars of ISO-like repr)
                            if len(launch_date) > 19:
                                launch_date = launch_date[:19]
                    except Exception as exc:  # Optional info row; left blank.
                        logger.debug("Error reading app launchDate: %s", exc)

                    result.append(RunningAppInfo(
                        name=name,
                        pid=pid,
                        bundle_id=bundle_id,
                        status=status,
                        icon_pixmap=None,
                        launch_date=launch_date,
                        bundle_path=bundle_path,
                    ))
                except Exception as exc:
                    logger.warning("Error reading app info: %s", exc)

        # Sort: Active first, then alphabetically
        result.sort(key=lambda a: (0 if a.status == "Active" else 1, a.name.lower()))
        return result


class NumericTableWidgetItem(QTableWidgetItem):
    """Table widget item that sorts numerically based on stored UserRole data."""

    def __lt__(self, other: QTableWidgetItem) -> bool:
        v1 = self.data(Qt.ItemDataRole.UserRole)
        v2 = other.data(Qt.ItemDataRole.UserRole)
        if v1 is not None and v2 is not None:
            try:
                return float(v1) < float(v2)
            except (ValueError, TypeError):
                pass
        return (self.text() or "") < (other.text() or "")


class MetricHistoryGraphWidget(QWidget):
    """Activity Monitor-styled real-time rolling sparkline graph for system metrics."""

    def __init__(self, max_points: int = 120, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._max_points = max_points
        self._history: deque[float] = deque(maxlen=max_points)
        self.setFixedHeight(90)
        self.setMinimumWidth(220)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        ThemeManager.instance().theme_changed.connect(self._on_theme_changed)

    def _on_theme_changed(self, _theme: str) -> None:
        if shiboken6.isValid(self):
            self.update()

    def changeEvent(self, event: QEvent) -> None:
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.ThemeChange):
            self.update()
        super().changeEvent(event)

    def add_sample(self, value: float) -> None:
        """Push a new CPU utilization sample [0.0 - 100.0] and schedule repaint."""
        val = max(0.0, min(100.0, float(value)))
        self._history.append(val)
        self.update()

    def clear(self) -> None:
        """Clear all historical samples."""
        self._history.clear()
        self.update()

    def paintEvent(self, event) -> None:
        """Render grid lines, smooth gradient wave, and current line."""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        w = self.width()
        h = self.height()
        tokens = ThemeManager.instance().tokens()

        # 1. Theme-aware background
        bg_rect = QRect(0, 0, w, h)
        painter.fillRect(bg_rect, QColor(tokens.surface))

        # 2. Subtle horizontal grid lines (25%, 50%, 75%)
        grid_color = QColor(tokens.separator)
        grid_color.setAlpha(160)
        painter.setPen(QPen(grid_color, 1, Qt.PenStyle.DashLine))
        for pct in (0.25, 0.5, 0.75):
            y = int(h * (1.0 - pct))
            painter.drawLine(0, y, w, y)

        # Subtle frame border so chart edges stay distinct in light and dark themes
        if w > 1 and h > 1:
            painter.setPen(QPen(QColor(tokens.separator), 1))
            painter.drawRect(0, 0, w - 1, h - 1)

        if not self._history:
            return

        # 3. Path calculation
        step_x = w / max(1, self._max_points - 1)
        points: list[QPointF] = []
        offset_idx = self._max_points - len(self._history)

        for i, val in enumerate(self._history):
            x = (offset_idx + i) * step_x
            y = h - (val / 100.0) * (h - 6) - 3  # Keep 3px margin
            points.append(QPointF(x, y))

        if len(points) == 1:
            points.insert(0, QPointF(0, points[0].y()))

        # 4. Fill gradient under stroke
        fill_path = QPainterPath()
        fill_path.moveTo(points[0].x(), h)
        for pt in points:
            fill_path.lineTo(pt)
        fill_path.lineTo(points[-1].x(), h)
        fill_path.closeSubpath()

        latest_val = self._history[-1]
        stroke_hex = get_threshold_color(latest_val)
        stroke_color = QColor(stroke_hex)

        gradient = QLinearGradient(0, 0, 0, h)
        fill_start = QColor(stroke_color)
        fill_start.setAlpha(120)
        fill_end = QColor(stroke_color)
        fill_end.setAlpha(15)
        gradient.setColorAt(0.0, fill_start)
        gradient.setColorAt(1.0, fill_end)

        painter.fillPath(fill_path, QBrush(gradient))

        # 5. Stroke line
        line_path = QPainterPath()
        line_path.moveTo(points[0])
        for pt in points[1:]:
            line_path.lineTo(pt)

        painter.setPen(QPen(stroke_color, 2))
        painter.drawPath(line_path)


# Backward-compatibility alias
CpuHistoryGraphWidget = MetricHistoryGraphWidget


class SystemStatusPanel(QDialog):
    """Full system status and monitor window."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.setWindowTitle(tr("System Status"))
        self.resize(1020, 780)
        self.setMinimumSize(880, 640)

        self._total_rx_bytes: int = 0
        self._total_tx_bytes: int = 0
        self._last_rx_bps: int = 0
        self._last_tx_bps: int = 0
        self._apps_worker: Optional[RunningAppsWorker] = None  # initialized below if sandboxed
        self._running_apps_by_pid: dict[int, RunningAppInfo] = {}
        self._last_apps: list[RunningAppInfo] = []
        self._theme_connected: bool = False
        self._bridge_connected: bool = False
        self._status_watch_consumer: str = f"status_panel:{id(self)}"
        self._status_watch_acquired: bool = False

        self._build_ui()
        self._apply_theme_colors()
        ThemeManager.instance().theme_changed.connect(self._on_theme_changed)
        self._theme_connected = True

        # Sandbox: start running apps worker
        if is_sandboxed():
            self._apps_worker = RunningAppsWorker()
            self._apps_worker.apps_updated.connect(self.slot_apps_updated)
            self._apps_worker.start()

        # Connect to live AtbSysBridge status feed
        self._bridge = AtbSysBridge.instance()
        self._history: deque[StatusSnapshot] = deque(maxlen=120)

        # Pre-seed history and charts from existing bridge history
        for prior_snap in self._bridge.get_history():
            self._history.append(prior_snap)
            if hasattr(self, "cpu_chart") and hasattr(prior_snap, "cpu") and prior_snap.cpu:
                self.cpu_chart.add_sample(prior_snap.cpu.usage)
            if hasattr(self, "mem_chart") and hasattr(prior_snap, "memory") and prior_snap.memory:
                self.mem_chart.add_sample(prior_snap.memory.percent)

        self._bridge.status_updated.connect(self.update_status)
        self._bridge.status_error.connect(self._on_status_error)
        self._bridge.status_unavailable.connect(self._on_status_unavailable)
        self._bridge_connected = True
        from atbcmder.core.atbsys import bridge as atbsys_bridge_mod
        if atbsys_bridge_mod.is_auto_status_watch_allowed():
            self._status_watch_acquired = self._bridge.acquire_status_watch(self._status_watch_consumer)
        if self._history:
            self._render_snapshot(self._history[-1])

    def _build_ui(self) -> None:
        """Construct all monitor cards and tabular views."""
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(*insets("lg"))
        main_layout.setSpacing(space("md"))

        # Compact DialogHeaderBar + quick actions
        header_layout = QHBoxLayout()
        header_layout.setContentsMargins(*insets("none"))
        header_layout.setSpacing(space("md"))
        self._header_bar = DialogHeaderBar(
            symbol_name="desktop",
            title=tr("System Monitor"),
            subtitle=tr("System Status & Live Monitor"),
            parent=self,
        )
        self.header_title = self._header_bar.title_label
        header_layout.addWidget(self._header_bar, 1)

        if is_sandboxed():
            self.btn_activity_monitor = QPushButton(tr("Activity Monitor"))
            self.btn_activity_monitor.setToolTip(tr("Open macOS Activity Monitor for system process management"))
            self.btn_activity_monitor.setCursor(Qt.CursorShape.PointingHandCursor)
            self.btn_activity_monitor.clicked.connect(self._open_activity_monitor)
            header_layout.addWidget(self.btn_activity_monitor, 0, Qt.AlignmentFlag.AlignVCenter)

        self.btn_refresh = QPushButton(tr("Refresh"))
        self.btn_refresh.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_refresh.clicked.connect(self._manual_refresh)
        header_layout.addWidget(self.btn_refresh, 0, Qt.AlignmentFlag.AlignVCenter)

        self.btn_close = QPushButton(tr("Close"))
        self.btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_close.clicked.connect(self.close)
        header_layout.addWidget(self.btn_close, 0, Qt.AlignmentFlag.AlignVCenter)

        main_layout.addLayout(header_layout)
        main_layout.addWidget(make_hairline_divider(self))

        self.status_error_label = QLabel()
        self.status_error_label.setWordWrap(True)
        self.status_error_label.hide()
        main_layout.addWidget(self.status_error_label)

        # Top section grid: CPU & Memory cards
        top_grid = QGridLayout()
        top_grid.setSpacing(space("lg"))
        top_grid.setColumnStretch(0, 1)
        top_grid.setColumnStretch(1, 1)

        # 1. CPU Section
        self.cpu_section = self._create_cpu_card()
        top_grid.addWidget(self.cpu_section, 0, 0)

        # 2. Memory Section
        self.mem_section = self._create_mem_card()
        top_grid.addWidget(self.mem_section, 0, 1)

        main_layout.addLayout(top_grid)

        # Middle section: Disks & Network
        mid_grid = QGridLayout()
        mid_grid.setSpacing(space("lg"))
        mid_grid.setColumnStretch(0, 1)
        mid_grid.setColumnStretch(1, 1)

        # 3. Disks Section
        self.disk_section = self._create_disk_card()
        mid_grid.addWidget(self.disk_section, 0, 0)

        # 4. Network & Hardware Section
        self.net_section = self._create_net_card()
        mid_grid.addWidget(self.net_section, 0, 1)

        main_layout.addLayout(mid_grid)

        # Bottom section: Dual-tab Top Processes + Running Applications in sandbox,
        # or Top Processes card alone outside sandbox.
        if is_sandboxed():
            self.bottom_tabs = QTabWidget()
            self.bottom_tabs.setObjectName("statusBottomTabs")
            self.proc_section = self._create_processes_card()
            self.proc_section.setFlat(True)
            self.apps_section = self._create_running_apps_card()
            self.apps_section.setFlat(True)
            self.bottom_tabs.addTab(self.proc_section, tr("Top Processes"))
            self.bottom_tabs.addTab(self.apps_section, tr("Running Applications"))
            main_layout.addWidget(self.bottom_tabs, 1)
        else:
            self.proc_section = self._create_processes_card()
            main_layout.addWidget(self.proc_section, 1)

    # -------------------------------------------------------------------------
    # Card Creators
    # -------------------------------------------------------------------------

    def _create_running_apps_card(self) -> QGroupBox:
        """Construct sandbox-mode Running Applications card with NSWorkspace data.

        Displays running apps with icon, name, PID, status, launch time, and bundle ID.
        Right-click context menu uses NSRunningApplication for sandbox-compliant management.
        """
        box = QGroupBox(tr("Running Applications"))
        box.setObjectName("appsSection")
        layout = QVBoxLayout(box)
        layout.setContentsMargins(*insets("md"))
        layout.setSpacing(space("md"))

        # Search bar
        search_layout = QHBoxLayout()
        self.apps_filter_label = QLabel(tr("Filter:"))
        search_layout.addWidget(self.apps_filter_label)

        self.apps_search_input = QLineEdit()
        self.apps_search_input.setPlaceholderText(tr("Search by name, PID, or bundle ID…"))
        self.apps_search_input.setClearButtonEnabled(True)
        self.apps_search_input.textChanged.connect(self._on_apps_search_changed)
        search_layout.addWidget(self.apps_search_input)
        layout.addLayout(search_layout)

        # Running apps table
        self.apps_table = QTableWidget()
        self.apps_table.setColumnCount(6)
        self.apps_table.setHorizontalHeaderLabels([
            "",              # Icon (col 0)
            tr("Name"),      # col 1
            tr("PID"),       # col 2
            tr("Status"),    # col 3
            tr("Launch Time"),  # col 4
            tr("Bundle ID"), # col 5
        ])
        hh = self.apps_table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self.apps_table.setColumnWidth(0, 32)
        hh.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        hh.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)

        self.apps_table.verticalHeader().setVisible(False)
        self.apps_table.setAlternatingRowColors(True)
        self.apps_table.setShowGrid(False)
        self.apps_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.apps_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.apps_table.setSortingEnabled(True)
        self.apps_table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.apps_table.customContextMenuRequested.connect(self._show_apps_context_menu)
        self.apps_table.verticalHeader().setDefaultSectionSize(28)
        self.apps_table.setIconSize(QSize(20, 20))

        self._icon_provider = QFileIconProvider()
        self._app_icon_cache: dict[str, QIcon] = {}

        layout.addWidget(self.apps_table)
        return box

    def _resolve_app_icon(self, app_info: RunningAppInfo) -> QIcon:
        """Resolve an app icon on the GUI thread using bounded QFileIconProvider caching."""
        if app_info.icon_pixmap is not None and not (
            hasattr(app_info.icon_pixmap, "isNull") and app_info.icon_pixmap.isNull()
        ):
            return QIcon(app_info.icon_pixmap)

        bundle_path = app_info.bundle_path
        if bundle_path:
            cached = self._app_icon_cache.get(bundle_path)
            if cached is not None:
                return cached

            icon = self._icon_provider.icon(QFileInfo(bundle_path))
            if icon.isNull():
                icon = self.style().standardIcon(QStyle.StandardPixmap.SP_FileIcon)

            if len(self._app_icon_cache) >= 512:
                self._app_icon_cache.pop(next(iter(self._app_icon_cache)))
            self._app_icon_cache[bundle_path] = icon
            return icon

        return self.style().standardIcon(QStyle.StandardPixmap.SP_FileIcon)

    def slot_apps_updated(self, apps: list) -> None:
        """Receive updated running applications list from RunningAppsWorker."""
        self._last_apps = list(apps or [])
        self._running_apps_by_pid = {
            a.pid: a for a in self._last_apps if isinstance(a, RunningAppInfo) and a.pid > 0
        }
        self._populate_running_apps_table(self._last_apps)

    def _populate_running_apps_table(self, apps: list) -> None:
        """Batch-update apps_table from a list of RunningAppInfo objects."""
        if not hasattr(self, "apps_table"):
            return

        # Save scroll position and sort column
        vscroll = self.apps_table.verticalScrollBar().value()
        sort_col = self.apps_table.horizontalHeader().sortIndicatorSection()
        sort_order = self.apps_table.horizontalHeader().sortIndicatorOrder()
        search_filter = self.apps_search_input.text().strip().lower() if hasattr(self, "apps_search_input") else ""

        self.apps_table.setSortingEnabled(False)
        self.apps_table.setUpdatesEnabled(False)

        try:
            # Adjust row count
            current_count = self.apps_table.rowCount()
            target_count = len(apps)
            if current_count < target_count:
                for r in range(current_count, target_count):
                    self.apps_table.insertRow(r)
            elif current_count > target_count:
                for _ in range(current_count - target_count):
                    self.apps_table.removeRow(self.apps_table.rowCount() - 1)

            for row, app_info in enumerate(apps):
                # Col 0: Icon (reused non-editable QTableWidgetItem)
                icon_item = self.apps_table.item(row, 0)
                if icon_item is None:
                    icon_item = QTableWidgetItem()
                    icon_item.setFlags(icon_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                    self.apps_table.setItem(row, 0, icon_item)
                icon_item.setIcon(self._resolve_app_icon(app_info))

                # Col 1: Name — store RunningAppInfo in UserRole for context menu
                name_item = self.apps_table.item(row, 1)
                if name_item is None:
                    name_item = QTableWidgetItem(app_info.name)
                    self.apps_table.setItem(row, 1, name_item)
                else:
                    name_item.setText(app_info.name)
                name_item.setData(Qt.ItemDataRole.UserRole, app_info)

                # Col 2: PID (numeric sort)
                pid_item = self.apps_table.item(row, 2)
                if pid_item is None:
                    pid_item = NumericTableWidgetItem(str(app_info.pid))
                    pid_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                    self.apps_table.setItem(row, 2, pid_item)
                else:
                    pid_item.setText(str(app_info.pid))
                pid_item.setData(Qt.ItemDataRole.UserRole, app_info.pid)

                # Col 3: Status
                status_item = self.apps_table.item(row, 3)
                status_str = self._translate_app_status(app_info.status)
                if status_item is None:
                    status_item = QTableWidgetItem(status_str)
                    status_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    self.apps_table.setItem(row, 3, status_item)
                else:
                    status_item.setText(status_str)
                # Color-code status using semantic theme tokens
                tokens = ThemeManager.instance().tokens()
                if app_info.status == "Active":
                    status_item.setForeground(QColor(tokens.success))
                elif app_info.status == "Accessory":
                    status_item.setForeground(QColor(tokens.warning))
                else:
                    status_item.setForeground(QColor(tokens.secondary))

                # Col 4: Launch Time
                lt_item = self.apps_table.item(row, 4)
                lt_text = app_info.launch_date if app_info.launch_date else "—"
                if lt_item is None:
                    lt_item = QTableWidgetItem(lt_text)
                    self.apps_table.setItem(row, 4, lt_item)
                else:
                    lt_item.setText(lt_text)

                # Col 5: Bundle ID
                bid_item = self.apps_table.item(row, 5)
                bid_text = app_info.bundle_id if app_info.bundle_id else "—"
                if bid_item is None:
                    bid_item = QTableWidgetItem(bid_text)
                    self.apps_table.setItem(row, 5, bid_item)
                else:
                    bid_item.setText(bid_text)

                # Apply search filter
                if search_filter:
                    match = (
                        search_filter in app_info.name.lower()
                        or search_filter in str(app_info.pid)
                        or search_filter in app_info.bundle_id.lower()
                    )
                    self.apps_table.setRowHidden(row, not match)
                else:
                    self.apps_table.setRowHidden(row, False)

        finally:
            self.apps_table.setUpdatesEnabled(True)
            self.apps_table.setSortingEnabled(True)
            self.apps_table.horizontalHeader().setSortIndicator(sort_col, sort_order)
            self.apps_table.verticalScrollBar().setValue(vscroll)
            self.apps_table.viewport().update()

    def _translate_app_status(self, status: str) -> str:
        """Return i18n-translated status string."""
        mapping = {
            "Active": tr("Active"),
            "Background": tr("Background"),
            "Accessory": tr("Accessory"),
        }
        return mapping.get(status, status)

    def _on_apps_search_changed(self, text: str) -> None:
        """Filter running apps table rows by substring match on name, PID, or bundle ID."""
        keyword = text.strip().lower()
        for row in range(self.apps_table.rowCount()):
            if not keyword:
                self.apps_table.setRowHidden(row, False)
                continue
            name_item = self.apps_table.item(row, 1)
            pid_item = self.apps_table.item(row, 2)
            bid_item = self.apps_table.item(row, 5)
            name_txt = name_item.text().lower() if name_item else ""
            pid_txt = pid_item.text().lower() if pid_item else ""
            bid_txt = bid_item.text().lower() if bid_item else ""
            matches = keyword in name_txt or keyword in pid_txt or keyword in bid_txt
            self.apps_table.setRowHidden(row, not matches)

    def _append_app_actions(self, menu: QMenu, app_info: RunningAppInfo) -> None:
        """Append sandbox-compliant NSRunningApplication actions for a GUI app."""
        act_quit = menu.addAction(tr("Quit %1").replace("%1", app_info.name))
        act_force = menu.addAction(tr("Force Quit %1").replace("%1", app_info.name))
        menu.addSeparator()
        act_front = menu.addAction(tr("Bring to Front"))
        from atbcmder.platform.file_manager import reveal_in_file_manager_label
        act_finder = menu.addAction(reveal_in_file_manager_label())

        act_quit.triggered.connect(lambda: self._quit_app(app_info, force=False))
        act_force.triggered.connect(lambda: self._quit_app(app_info, force=True))
        act_front.triggered.connect(lambda: self._bring_app_to_front(app_info))
        act_finder.triggered.connect(lambda: self._reveal_app_in_finder(app_info))

        if not app_info.bundle_path:
            act_finder.setEnabled(False)

    def _show_apps_context_menu(self, pos: QPoint) -> None:
        """Show context menu for the running apps table."""
        item = self.apps_table.itemAt(pos)
        if not item:
            return
        row = item.row()
        name_item = self.apps_table.item(row, 1)
        if not name_item:
            return
        app_info: Optional[RunningAppInfo] = name_item.data(Qt.ItemDataRole.UserRole)
        if not isinstance(app_info, RunningAppInfo):
            return

        menu = QMenu(self)
        self._append_app_actions(menu, app_info)

        try:
            menu.exec(self.apps_table.viewport().mapToGlobal(pos))
        finally:
            menu.deleteLater()

    @staticmethod
    def _find_running_ns_app(app_info: "RunningAppInfo") -> Optional[Any]:
        """Locate the NSRunningApplication matching PID and bundleIdentifier (guards PID reuse)."""
        from AppKit import NSWorkspace  # type: ignore[import]

        workspace = NSWorkspace.sharedWorkspace()
        for app in workspace.runningApplications() or []:
            if int(app.processIdentifier()) == app_info.pid and (
                not app_info.bundle_id or str(app.bundleIdentifier() or "") == app_info.bundle_id
            ):
                return app
        return None

    def _quit_app(self, app_info: "RunningAppInfo", force: bool = False) -> None:
        """Quit or force-quit an application using NSRunningApplication (no POSIX signals)."""
        title = tr("Force Quit %1").replace("%1", app_info.name) if force else tr("Quit %1").replace("%1", app_info.name)
        prompt = (
            tr("Force quit '%1'?").replace("%1", app_info.name)
            if force else
            tr("Quit application '%1'?").replace("%1", app_info.name)
        )
        reply = QMessageBox.question(
            self,
            title,
            prompt,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        try:
            app = self._find_running_ns_app(app_info)
            if app is not None:
                if force:
                    app.forceTerminate()
                else:
                    app.terminate()
        except Exception as exc:
            logger.warning("Failed to quit app '%s': %s", app_info.name, exc)
            QMessageBox.warning(
                self,
                title,
                tr("Failed to quit '%1': %2").replace("%1", app_info.name).replace("%2", str(exc)),
            )

    def _bring_app_to_front(self, app_info: "RunningAppInfo") -> None:
        """Activate an application and bring its windows to the front."""
        try:
            app = self._find_running_ns_app(app_info)
            if app is not None:
                app.activateWithOptions_(0)
        except Exception as exc:
            logger.warning("Failed to bring '%s' to front: %s", app_info.name, exc)

    def _reveal_app_in_finder(self, app_info: "RunningAppInfo") -> None:
        """Open Finder and reveal the application bundle."""
        if not app_info.bundle_path:
            return
        try:
            if sys.platform == "darwin":
                subprocess.Popen(["open", "-R", app_info.bundle_path])
            else:
                from atbcmder.platform.file_manager import reveal_path_in_file_manager
                reveal_path_in_file_manager(app_info.bundle_path)
        except Exception as exc:
            logger.warning("Failed to reveal '%s' in Finder: %s", app_info.bundle_path, exc)

    def _create_cpu_card(self) -> QGroupBox:
        """Construct CPU monitor card with model, usage progress, and rolling graph."""
        box = QGroupBox(tr("Processor (CPU)"))
        box.setObjectName("cpuSection")
        layout = QVBoxLayout(box)
        layout.setContentsMargins(*insets("md"))
        layout.setSpacing(space("sm"))

        # Details line
        top_line = QHBoxLayout()
        self.cpu_model_label = QLabel(tr("Detecting..."))
        self.cpu_model_label.setStyleSheet("font-weight: bold;")
        top_line.addWidget(self.cpu_model_label)
        top_line.addStretch()

        self.cpu_cores_label = QLabel(tr("%1 Cores").replace("%1", "0"))
        top_line.addWidget(self.cpu_cores_label)
        layout.addLayout(top_line)

        # Progress bar + percentage
        gauge_line = QHBoxLayout()
        self.cpu_bar = QProgressBar()
        self.cpu_bar.setRange(0, 100)
        self.cpu_bar.setTextVisible(False)
        self.cpu_bar.setFixedHeight(10)
        gauge_line.addWidget(self.cpu_bar, 1)

        self.cpu_usage_label = QLabel("0%")
        self.cpu_usage_label.setFixedWidth(46)
        self.cpu_usage_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.cpu_usage_label.setStyleSheet(f"font-weight: bold; font-size: {font_px('footnote')}px;")
        gauge_line.addWidget(self.cpu_usage_label)
        layout.addLayout(gauge_line)

        # History sparkline chart
        self.cpu_chart = MetricHistoryGraphWidget(max_points=120, parent=box)
        layout.addWidget(self.cpu_chart)

        return box

    def _create_mem_card(self) -> QGroupBox:
        """Construct Memory card with total, used, free, pressure badge, and progress bar."""
        box = QGroupBox(tr("Memory (RAM)"))
        box.setObjectName("memSection")
        layout = QVBoxLayout(box)
        layout.setContentsMargins(*insets("md"))
        layout.setSpacing(space("sm"))

        # Header info line with pressure badge
        top_line = QHBoxLayout()
        self.mem_percent_label = QLabel("0%")
        self.mem_percent_label.setStyleSheet(f"font-weight: bold; font-size: {font_px('body')}px;")
        top_line.addWidget(self.mem_percent_label)
        top_line.addStretch()

        self.mem_pressure_title_label = QLabel(tr("Pressure:"))
        self.mem_pressure_title_label.setStyleSheet(f"font-size: {font_px('caption')}px;")
        top_line.addWidget(self.mem_pressure_title_label)

        self.mem_pressure_label = QLabel(tr("Normal"))
        self.mem_pressure_label.setStyleSheet(
            f"padding: 2px 6px; border-radius: 4px; font-size: {font_px('caption')}px; font-weight: bold; "
            "background-color: #34c759; color: white;"
        )
        top_line.addWidget(self.mem_pressure_label)
        layout.addLayout(top_line)

        # Progress bar
        self.mem_bar = QProgressBar()
        self.mem_bar.setRange(0, 100)
        self.mem_bar.setTextVisible(False)
        self.mem_bar.setFixedHeight(10)
        layout.addWidget(self.mem_bar)

        # Metrics breakdown grid
        metrics_grid = QGridLayout()
        metrics_grid.setHorizontalSpacing(space("lg"))
        metrics_grid.setVerticalSpacing(space("sm"))
        metrics_grid.setColumnMinimumWidth(2, 16)
        metrics_grid.setColumnStretch(1, 1)
        metrics_grid.setColumnStretch(4, 1)

        self.mem_used_title_label = QLabel(tr("Used:"))
        metrics_grid.addWidget(self.mem_used_title_label, 0, 0)
        self.mem_used_label = QLabel(safe_tr("%.1f GB", 0.0))
        self.mem_used_label.setStyleSheet("font-weight: bold;")
        metrics_grid.addWidget(self.mem_used_label, 0, 1)

        self.mem_free_title_label = QLabel(tr("Free:"))
        metrics_grid.addWidget(self.mem_free_title_label, 0, 3)
        self.mem_free_label = QLabel(safe_tr("%.1f GB", 0.0))
        self.mem_free_label.setStyleSheet("font-weight: bold;")
        metrics_grid.addWidget(self.mem_free_label, 0, 4)

        self.mem_total_title_label = QLabel(tr("Total:"))
        metrics_grid.addWidget(self.mem_total_title_label, 1, 0)
        self.mem_total_label = QLabel(safe_tr("%.1f GB", 0.0))
        metrics_grid.addWidget(self.mem_total_label, 1, 1)

        self.mem_swap_title_label = QLabel(tr("Swap / Pressure:"))
        metrics_grid.addWidget(self.mem_swap_title_label, 1, 3)
        self.mem_swap_label = QLabel(tr("Normal"))
        metrics_grid.addWidget(self.mem_swap_label, 1, 4)

        layout.addLayout(metrics_grid)

        # History sparkline chart
        self.mem_chart = MetricHistoryGraphWidget(max_points=120, parent=box)
        layout.addWidget(self.mem_chart)

        layout.addStretch()

        return box

    def _create_disk_card(self) -> QGroupBox:
        """Construct Mounted Storage Volumes table."""
        box = QGroupBox(tr("Storage Volumes"))
        box.setObjectName("diskSection")
        layout = QVBoxLayout(box)
        layout.setContentsMargins(*insets("md"))
        layout.setSpacing(space("sm"))

        self.disk_table = QTableWidget()
        self.disk_table.setColumnCount(5)
        self.disk_table.setHorizontalHeaderLabels([
            tr("Mount Point"),
            tr("Total"),
            tr("Used"),
            tr("Free"),
            tr("Usage"),
        ])
        # A Stretch mount column collapses to the minimum section size when the card is
        # narrower than the other columns; size it to its contents and let the usage gauge
        # (last column, at least 110px) take any spare width instead.
        self.disk_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.disk_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.disk_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.disk_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.disk_table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.Fixed)
        self.disk_table.setColumnWidth(4, 110)
        self.disk_table.horizontalHeader().setStretchLastSection(True)
        self.disk_table.verticalHeader().setVisible(False)
        self.disk_table.setAlternatingRowColors(True)
        self.disk_table.setShowGrid(False)
        self.disk_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.disk_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.disk_table.setFixedHeight(140)
        layout.addWidget(self.disk_table)

        return box

    def _create_net_card(self) -> QGroupBox:
        """Construct Network & Hardware card."""
        box = QGroupBox(tr("Network & Hardware").replace("&", "&&"))
        box.setObjectName("netSection")
        layout = QVBoxLayout(box)
        layout.setContentsMargins(*insets("md"))
        layout.setSpacing(space("sm"))

        net_grid = QGridLayout()
        net_grid.setHorizontalSpacing(space("lg"))
        net_grid.setVerticalSpacing(space("sm"))
        net_grid.setColumnMinimumWidth(2, 16)
        net_grid.setColumnStretch(1, 1)
        net_grid.setColumnStretch(4, 1)

        # Interface
        self.net_interface_title_label = QLabel(tr("Interface:"))
        net_grid.addWidget(self.net_interface_title_label, 0, 0)
        self.net_interface_label = QLabel("N/A")
        self.net_interface_label.setStyleSheet('font-weight: bold; font-family: "Menlo", "Monaco", "Consolas", monospace;')
        net_grid.addWidget(self.net_interface_label, 0, 1)

        # Battery / Hardware
        self.battery_title_label = QLabel(tr("Battery:"))
        net_grid.addWidget(self.battery_title_label, 0, 3)
        self.battery_label = QLabel("N/A")
        net_grid.addWidget(self.battery_label, 0, 4)

        # Live Rx
        self.net_rx_title_label = QLabel(tr("Download Rate:"))
        net_grid.addWidget(self.net_rx_title_label, 1, 0)
        self.net_rx_label = QLabel("↓ 0 B/s")
        net_grid.addWidget(self.net_rx_label, 1, 1)

        # Live Tx
        self.net_tx_title_label = QLabel(tr("Upload Rate:"))
        net_grid.addWidget(self.net_tx_title_label, 1, 3)
        self.net_tx_label = QLabel("↑ 0 B/s")
        net_grid.addWidget(self.net_tx_label, 1, 4)

        # GPU
        self.gpu_title_label = QLabel(tr("GPU:"))
        net_grid.addWidget(self.gpu_title_label, 2, 0)
        self.gpu_label = QLabel("N/A")
        self.gpu_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.gpu_label.setMinimumWidth(0)
        net_grid.addWidget(self.gpu_label, 2, 1)

        # Session Total
        self.net_total_title_label = QLabel(tr("Session Transfer:"))
        net_grid.addWidget(self.net_total_title_label, 2, 3)
        self.net_total_label = QLabel("↓ 0 B  ↑ 0 B")
        net_grid.addWidget(self.net_total_label, 2, 4)

        layout.addLayout(net_grid)
        layout.addStretch()

        return box

    def _create_processes_card(self) -> QGroupBox:
        """Construct searchable, sortable processes table card."""
        box = QGroupBox(tr("Top Processes"))
        box.setObjectName("procSection")
        layout = QVBoxLayout(box)
        layout.setContentsMargins(*insets("md"))
        layout.setSpacing(space("md"))

        # Search bar
        search_layout = QHBoxLayout()
        self.proc_filter_label = QLabel(tr("Filter:"))
        search_layout.addWidget(self.proc_filter_label)

        self.proc_search_input = QLineEdit()
        self.proc_search_input.setPlaceholderText(tr("Search by name or PID..."))
        self.proc_search_input.setClearButtonEnabled(True)
        self.proc_search_input.textChanged.connect(self._on_search_text_changed)
        search_layout.addWidget(self.proc_search_input)

        self.proc_scope_label = QLabel(tr("Current user processes (App Sandbox)"))
        self.proc_scope_label.setVisible(is_sandboxed())
        search_layout.addWidget(self.proc_scope_label)

        layout.addLayout(search_layout)

        # Processes table
        self.proc_table = QTableWidget()
        self.proc_table.setColumnCount(4)
        self.proc_table.setHorizontalHeaderLabels([
            tr("PID"),
            tr("Process Name"),
            tr("CPU %"),
            tr("Memory (MB)"),
        ])
        self.proc_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.proc_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.proc_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.proc_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.proc_table.verticalHeader().setVisible(False)
        self.proc_table.setAlternatingRowColors(True)
        self.proc_table.setShowGrid(False)
        self.proc_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.proc_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.proc_table.setSortingEnabled(True)
        self.proc_table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.proc_table.customContextMenuRequested.connect(self._show_process_context_menu)

        layout.addWidget(self.proc_table)

        return box

    def _create_process_context_menu(self, pid: int, name: str) -> QMenu:
        """Create right-click context menu for a Top Processes row.

        In the Mac App Store sandbox, POSIX signal actions (SIGTERM/SIGKILL) are
        omitted for Guideline 2.4.5(v) compliance. When the PID corresponds to a
        known GUI app, compliant NSRunningApplication actions are added alongside
        "View in Activity Monitor…"; otherwise only "View in Activity Monitor…"
        is offered.
        """
        menu = QMenu(self)
        if is_sandboxed():
            if (app_info := self._running_apps_by_pid.get(pid)) is not None:
                self._append_app_actions(menu, app_info)
                menu.addSeparator()
            act_am = menu.addAction(tr("View in Activity Monitor…"))
            act_am.triggered.connect(self._open_activity_monitor)
        else:
            act_term = menu.addAction(tr("Terminate Process (SIGTERM)"))
            act_term.triggered.connect(lambda: self._kill_process(pid, name, force=False))
            act_kill = menu.addAction(tr("Force Kill Process (SIGKILL)"))
            act_kill.triggered.connect(lambda: self._kill_process(pid, name, force=True))
        return menu

    def _open_activity_monitor(self) -> None:
        """Open macOS Activity Monitor (sandbox-safe alternative to sending signals)."""
        import subprocess
        try:
            subprocess.Popen(["open", "-a", "Activity Monitor"])
        except Exception as exc:
            logger.warning("Failed to open Activity Monitor: %s", exc)

    def _show_process_context_menu(self, pos: QPoint) -> None:
        item = self.proc_table.itemAt(pos)
        if not item:
            return
        row = item.row()
        pid_item = self.proc_table.item(row, 0)
        name_item = self.proc_table.item(row, 1)
        if not pid_item or not name_item:
            return

        try:
            pid = int(pid_item.text())
        except ValueError:
            return
        name = name_item.text()

        menu = self._create_process_context_menu(pid, name)
        try:
            menu.exec(self.proc_table.viewport().mapToGlobal(pos))
        finally:
            menu.deleteLater()

    def _kill_process(self, pid: int, name: str, force: bool = False) -> None:
        """Send SIGTERM or SIGKILL to a process (non-sandbox only)."""
        if is_sandboxed():
            return
        title = tr("Force Kill Process") if force else tr("Terminate Process")
        prompt = (
            tr("Are you sure you want to force kill process '%1' (PID: %2)?").replace("%1", name).replace("%2", str(pid))
            if force else
            tr("Are you sure you want to terminate process '%1' (PID: %2)?").replace("%1", name).replace("%2", str(pid))
        )
        reply = QMessageBox.question(
            self,
            title,
            prompt,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        try:
            sig = signal.SIGKILL if force else signal.SIGTERM
            os.kill(pid, sig)
            for r in range(self.proc_table.rowCount()):
                it = self.proc_table.item(r, 0)
                if it and it.text() == str(pid):
                    self.proc_table.removeRow(r)
                    break
        except ProcessLookupError:
            for r in range(self.proc_table.rowCount()):
                it = self.proc_table.item(r, 0)
                if it and it.text() == str(pid):
                    self.proc_table.removeRow(r)
                    break
        except PermissionError:
            QMessageBox.warning(
                self,
                tr("Permission Denied"),
                tr("Could not terminate process '%1' (PID: %2): Permission denied.").replace("%1", name).replace("%2", str(pid)),
            )
        except OSError as exc:
            QMessageBox.warning(
                self,
                tr("Error"),
                tr("Could not terminate process '%1': %2").replace("%1", name).replace("%2", str(exc)),
            )

    # -------------------------------------------------------------------------
    # Update & Event Handlers
    # -------------------------------------------------------------------------

    def update_status(self, snap: StatusSnapshot | None) -> None:
        """Update all sections with latest snapshot data."""
        if not isinstance(snap, StatusSnapshot):
            return

        self.status_error_label.hide()
        self._history.append(snap)
        self.cpu_chart.add_sample(max(0.0, min(100.0, snap.cpu.usage)))
        self.mem_chart.add_sample(snap.memory.percent)
        self._total_rx_bytes += snap.network.rx_bps
        self._total_tx_bytes += snap.network.tx_bps
        self._render_snapshot(snap)

    def _render_snapshot(self, snap: StatusSnapshot) -> None:
        """Render a snapshot onto widgets without mutating history, charts, or session totals."""
        # 1. CPU
        cpu_usage = max(0.0, min(100.0, snap.cpu.usage))
        cpu_int = int(round(cpu_usage))
        self.cpu_usage_label.setText(f"{cpu_int}%" if snap.cpu.available else tr("Unknown"))
        self.cpu_bar.setValue(cpu_int)
        self._style_progress_bar(self.cpu_bar, cpu_usage)
        if snap.cpu.model:
            self.cpu_model_label.setText(snap.cpu.model)
        if snap.cpu.cores > 0:
            self.cpu_cores_label.setText(tr("%1 Cores").replace("%1", str(snap.cpu.cores)))

        # 2. Memory
        mem_pct = snap.memory.percent
        mem_int = int(round(mem_pct))
        self.mem_percent_label.setText(f"{mem_int}%")
        self.mem_bar.setValue(mem_int)
        self._style_progress_bar(self.mem_bar, mem_pct)

        self.mem_used_label.setText(safe_tr("%.1f GB", snap.memory.used_gb) if snap.memory.available else tr("Unknown"))
        self.mem_total_label.setText(safe_tr("%.1f GB", snap.memory.total_gb) if snap.memory.available else tr("Unknown"))
        free_gb = max(0.0, snap.memory.total_gb - snap.memory.used_gb)
        self.mem_free_label.setText(safe_tr("%.1f GB", free_gb))

        pressure_str = snap.memory.pressure.lower()
        if not snap.memory.available:
            bg_color = "#888888"
            text_disp = tr("Unknown")
        elif "crit" in pressure_str:
            bg_color = "#ff3b30"
            text_disp = tr("Critical")
        elif "warn" in pressure_str:
            bg_color = "#ff9500"
            text_disp = tr("Warning")
        else:
            bg_color = "#34c759"
            text_disp = tr("Normal")

        if self.mem_pressure_label.text() != text_disp:
            self.mem_pressure_label.setText(text_disp)
        if self.mem_pressure_label.property("_last_pressure_color") != bg_color:
            self.mem_pressure_label.setProperty("_last_pressure_color", bg_color)
            self.mem_pressure_label.setStyleSheet(
                f"padding: 2px 6px; border-radius: 4px; font-size: {font_px('caption')}px; font-weight: bold; "
                f"background-color: {bg_color}; color: white;"
            )
        self.mem_swap_label.setText(text_disp)

        # 3. Disks
        self._update_disks(snap.disk)

        # 4. Network & Hardware
        self.net_interface_label.setText(snap.network.interface or "N/A")
        rx_speed = format_rate_compact(snap.network.rx_bps)
        tx_speed = format_rate_compact(snap.network.tx_bps)
        self.net_rx_label.setText(f"↓ {rx_speed}/s" if snap.network.available else tr("Unknown"))
        self.net_tx_label.setText(f"↑ {tx_speed}/s" if snap.network.available else tr("Unknown"))
        self.net_total_label.setText(
            f"↓ {format_bytes(self._total_rx_bytes)}  ↑ {format_bytes(self._total_tx_bytes)}"
        )

        if snap.gpu and snap.gpu.model:
            self.gpu_label.setText(f"{snap.gpu.model} ({int(round(snap.gpu.usage))}%)" if snap.gpu.usage_available else f"{snap.gpu.model} ({tr('Unknown')})")
        else:
            self.gpu_label.setText("N/A")

        if snap.battery is not None:
            chg = " ⚡" if snap.battery.charging else ""
            health = tr("Normal") if snap.battery.health == "normal" else (tr("Unknown") if snap.battery.health == "unknown" else tr("Warning"))
            self.battery_label.setText(f"{snap.battery.pct}%{chg} ({health})")
        else:
            self.battery_label.setText("N/A")

        # 5. Top Processes
        self._update_processes(snap.top_processes)

    def _update_disks(self, disks: list[DiskInfo]) -> None:
        """Populate storage volumes table with progress gauges, reusing items in-place."""
        old_count = self.disk_table.rowCount()
        new_count = len(disks)
        if old_count > new_count:
            for r in range(new_count, old_count):
                w = self.disk_table.cellWidget(r, 4)
                if w:
                    clear_layout(w.layout())
                    w.setParent(None)
                    w.deleteLater()
            self.disk_table.setRowCount(new_count)
        elif old_count < new_count:
            self.disk_table.setRowCount(new_count)

        for row, d in enumerate(disks):
            # Mount
            item_mount = self.disk_table.item(row, 0)
            if item_mount is None:
                item_mount = QTableWidgetItem(d.mount)
                self.disk_table.setItem(row, 0, item_mount)
            elif item_mount.text() != d.mount:
                item_mount.setText(d.mount)

            # Total
            item_tot = self.disk_table.item(row, 1)
            tot_txt = safe_tr("%.1f GB", d.total_gb)
            if item_tot is None:
                item_tot = NumericTableWidgetItem(tot_txt)
                item_tot.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.disk_table.setItem(row, 1, item_tot)
            else:
                item_tot.setText(tot_txt)
            item_tot.setData(Qt.ItemDataRole.UserRole, d.total_gb)

            # Used
            item_used = self.disk_table.item(row, 2)
            used_txt = safe_tr("%.1f GB", d.used_gb)
            if item_used is None:
                item_used = NumericTableWidgetItem(used_txt)
                item_used.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.disk_table.setItem(row, 2, item_used)
            else:
                item_used.setText(used_txt)
            item_used.setData(Qt.ItemDataRole.UserRole, d.used_gb)

            # Free
            free_gb = max(0.0, d.free_gb if d.free_gb is not None else d.total_gb - d.used_gb)
            item_free = self.disk_table.item(row, 3)
            free_txt = safe_tr("%.1f GB", free_gb)
            if item_free is None:
                item_free = NumericTableWidgetItem(free_txt)
                item_free.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.disk_table.setItem(row, 3, item_free)
            else:
                item_free.setText(free_txt)
            item_free.setData(Qt.ItemDataRole.UserRole, free_gb)

            # Usage Progress Bar Container
            bar_container = self.disk_table.cellWidget(row, 4)
            if bar_container is None:
                bar_container = QWidget()
                bar_layout = QHBoxLayout(bar_container)
                bar_layout.setContentsMargins(*insets("xs", "xxs"))
                bar_layout.setSpacing(space("xs"))

                pbar = QProgressBar()
                pbar.setRange(0, 100)
                pbar.setValue(int(round(d.percent)))
                pbar.setFixedHeight(8)
                pbar.setTextVisible(False)
                self._style_progress_bar(pbar, d.percent)
                bar_layout.addWidget(pbar, 1)

                pct_lbl = QLabel(f"{int(round(d.percent))}%")
                pct_lbl.setFixedWidth(34)
                pct_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                pct_lbl.setStyleSheet(f"font-size: {font_px('caption2')}px; color: {ThemeManager.instance().tokens().secondary};")
                bar_layout.addWidget(pct_lbl)

                bar_container._pbar = pbar
                bar_container._pct_lbl = pct_lbl
                self.disk_table.setCellWidget(row, 4, bar_container)
            else:
                pbar = getattr(bar_container, "_pbar", None)
                pct_lbl = getattr(bar_container, "_pct_lbl", None)
                if pbar is None:
                    pbar = bar_container.findChild(QProgressBar)
                    bar_container._pbar = pbar
                if pct_lbl is None:
                    pct_lbl = bar_container.findChild(QLabel)
                    bar_container._pct_lbl = pct_lbl

                pct_val = int(round(d.percent))
                if pbar is not None:
                    pbar.setValue(pct_val)
                    self._style_progress_bar(pbar, d.percent)
                if pct_lbl is not None:
                    pct_lbl.setText(f"{pct_val}%")

    def _update_processes(self, procs: list[ProcessInfo]) -> None:
        """Populate top processes table with sorting, selection, and filtering preservation."""
        if not hasattr(self, "proc_table"):
            return

        selected_pid: Optional[str] = None
        cur_row = self.proc_table.currentRow()
        if cur_row >= 0:
            cur_pid_item = self.proc_table.item(cur_row, 0)
            if cur_pid_item is not None:
                selected_pid = cur_pid_item.text()

        self.proc_table.setSortingEnabled(False)
        old_count = self.proc_table.rowCount()
        new_count = len(procs)
        if old_count != new_count:
            self.proc_table.setRowCount(new_count)

        search_filter = self.proc_search_input.text().strip().lower()

        for row, p in enumerate(procs):
            # PID
            item_pid = self.proc_table.item(row, 0)
            if item_pid is None:
                item_pid = NumericTableWidgetItem(str(p.pid))
                item_pid.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.proc_table.setItem(row, 0, item_pid)
            else:
                item_pid.setText(str(p.pid))
            item_pid.setData(Qt.ItemDataRole.UserRole, p.pid)

            # Name
            item_name = self.proc_table.item(row, 1)
            if item_name is None:
                item_name = QTableWidgetItem(p.name)
                self.proc_table.setItem(row, 1, item_name)
            elif item_name.text() != p.name:
                item_name.setText(p.name)

            # CPU %
            item_cpu = self.proc_table.item(row, 2)
            cpu_txt = f"{p.cpu_pct:.1f}%"
            if item_cpu is None:
                item_cpu = NumericTableWidgetItem(cpu_txt)
                item_cpu.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.proc_table.setItem(row, 2, item_cpu)
            else:
                item_cpu.setText(cpu_txt)
            item_cpu.setData(Qt.ItemDataRole.UserRole, p.cpu_pct)

            # RAM (MB)
            item_mem = self.proc_table.item(row, 3)
            mem_txt = f"{p.mem_mb:.1f}"
            if item_mem is None:
                item_mem = NumericTableWidgetItem(mem_txt)
                item_mem.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.proc_table.setItem(row, 3, item_mem)
            else:
                item_mem.setText(mem_txt)
            item_mem.setData(Qt.ItemDataRole.UserRole, p.mem_mb)

            # Check search filter match
            if search_filter:
                match = search_filter in p.name.lower() or search_filter in str(p.pid)
                self.proc_table.setRowHidden(row, not match)
            else:
                self.proc_table.setRowHidden(row, False)

        self.proc_table.setSortingEnabled(True)

        if selected_pid is not None:
            for r in range(self.proc_table.rowCount()):
                it = self.proc_table.item(r, 0)
                if it is not None and it.text() == selected_pid:
                    if self.proc_table.currentRow() != r:
                        self.proc_table.selectRow(r)
                    break

    def _on_search_text_changed(self, text: str) -> None:
        """Filter process table rows by substring match on name or PID."""
        keyword = text.strip().lower()
        for row in range(self.proc_table.rowCount()):
            if not keyword:
                self.proc_table.setRowHidden(row, False)
                continue
            item_pid = self.proc_table.item(row, 0)
            item_name = self.proc_table.item(row, 1)
            pid_txt = item_pid.text().lower() if item_pid else ""
            name_txt = item_name.text().lower() if item_name else ""
            matches = keyword in pid_txt or keyword in name_txt
            self.proc_table.setRowHidden(row, not matches)

    def _style_progress_bar(self, bar: QProgressBar, percent: float) -> None:
        """Apply adaptive threshold coloring to progress bar with tier caching."""
        color = get_threshold_color(percent)
        if bar.property("_last_tier_color") == color:
            return
        bar.setProperty("_last_tier_color", color)
        track = ThemeManager.instance().tokens().inactive
        bar.setStyleSheet(
            f"""
            QProgressBar {{
                border: none;
                border-radius: 3px;
                background: {track};
            }}
            QProgressBar::chunk {{
                border-radius: 3px;
                background: {color};
            }}
            """
        )

    def _on_theme_changed(self, _theme: str) -> None:
        self._apply_theme_colors()

    def _apply_theme_colors(self) -> None:
        """Apply theme-aware colors across SystemStatusPanel labels."""
        tokens = ThemeManager.instance().tokens()
        self.cpu_cores_label.setStyleSheet(f"color: {tokens.secondary};")
        self.mem_pressure_title_label.setStyleSheet(f"color: {tokens.secondary}; font-size: {font_px('caption')}px;")
        self.mem_total_label.setStyleSheet(f"color: {tokens.secondary};")
        self.mem_swap_label.setStyleSheet(f"color: {tokens.secondary};")
        self.net_rx_label.setStyleSheet(
            f'font-family: "Menlo", "Monaco", "Consolas", monospace; color: {tokens.success}; font-weight: bold;'
        )
        self.net_tx_label.setStyleSheet(
            f'font-family: "Menlo", "Monaco", "Consolas", monospace; color: {tokens.accent}; font-weight: bold;'
        )
        self.net_total_label.setStyleSheet(
            f'font-family: "Menlo", "Monaco", "Consolas", monospace; color: {tokens.secondary};'
        )
        self.proc_scope_label.setStyleSheet(f"color: {tokens.secondary}; font-size: {font_px('caption')}px;")
        self.status_error_label.setStyleSheet(f"color: {tokens.danger}; font-size: {font_px('footnote')}px;")
        for row in range(self.disk_table.rowCount()):
            bar_container = self.disk_table.cellWidget(row, 4)
            pct_lbl = getattr(bar_container, "_pct_lbl", None) if bar_container is not None else None
            if pct_lbl is not None:
                pct_lbl.setStyleSheet(f"font-size: {font_px('caption2')}px; color: {tokens.secondary};")
        if hasattr(self, "apps_table") and self._last_apps:
            self._populate_running_apps_table(self._last_apps)

    def changeEvent(self, event: QEvent) -> None:
        if event.type() in (QEvent.Type.ThemeChange, QEvent.Type.PaletteChange):
            self._apply_theme_colors()
        super().changeEvent(event)

    def _on_status_error(self, message: str) -> None:
        """Display scoped status monitor error without affecting other tool dialogs."""
        logger.warning("SystemStatusPanel bridge error: %s", message)
        self.status_error_label.setText(message)
        self.status_error_label.show()

    def _on_status_unavailable(self, message: str) -> None:
        """Display scoped status monitor unavailability notice."""
        logger.warning("SystemStatusPanel bridge unavailable: %s", message)
        self.status_error_label.setText(message)
        self.status_error_label.show()

    def _manual_refresh(self) -> None:
        """Trigger an immediate status poll and sync any buffered bridge snapshot."""
        logger.debug("Manual refresh triggered in SystemStatusPanel")
        history = self._bridge.get_history()
        if history and (not self._history or history[-1] is not self._history[-1]):
            self.update_status(history[-1])
        interval = getattr(self._bridge, "_status_interval_sec", 1.0)
        if not isinstance(interval, (int, float)) or interval <= 0:
            interval = 1.0
        started = self._bridge.start_status_watch(interval)
        if started and self._bridge.is_status_watching():
            self._status_watch_acquired = self._bridge.acquire_status_watch(self._status_watch_consumer)

    def retranslate_ui(self) -> None:
        """Update all user-facing strings on language switch."""
        self.setWindowTitle(tr("System Status"))
        self._header_bar.set_title(tr("System Monitor"))
        self._header_bar.set_subtitle(tr("System Status & Live Monitor"))
        if hasattr(self, "btn_activity_monitor"):
            self.btn_activity_monitor.setText(tr("Activity Monitor"))
            self.btn_activity_monitor.setToolTip(tr("Open macOS Activity Monitor for system process management"))
        self.btn_refresh.setText(tr("Refresh"))
        self.btn_close.setText(tr("Close"))
        self.cpu_section.setTitle(tr("Processor (CPU)"))
        self.mem_section.setTitle(tr("Memory (RAM)"))
        self.disk_section.setTitle(tr("Storage Volumes"))
        self.net_section.setTitle(tr("Network & Hardware").replace("&", "&&"))

        self.mem_pressure_title_label.setText(tr("Pressure:"))
        self.mem_used_title_label.setText(tr("Used:"))
        self.mem_free_title_label.setText(tr("Free:"))
        self.mem_total_title_label.setText(tr("Total:"))
        self.mem_swap_title_label.setText(tr("Swap / Pressure:"))
        self.net_interface_title_label.setText(tr("Interface:"))
        self.battery_title_label.setText(tr("Battery:"))
        self.net_rx_title_label.setText(tr("Download Rate:"))
        self.net_tx_title_label.setText(tr("Upload Rate:"))
        self.gpu_title_label.setText(tr("GPU:"))
        self.net_total_title_label.setText(tr("Session Transfer:"))

        self.disk_table.setHorizontalHeaderLabels([
            tr("Mount Point"),
            tr("Total"),
            tr("Used"),
            tr("Free"),
            tr("Usage"),
        ])

        # Sandbox mode: bottom tabs and running apps card
        if hasattr(self, "bottom_tabs"):
            self.bottom_tabs.setTabText(0, tr("Top Processes"))
            self.bottom_tabs.setTabText(1, tr("Running Applications"))

        if hasattr(self, "apps_section"):
            self.apps_section.setTitle(tr("Running Applications"))
            self.apps_filter_label.setText(tr("Filter:"))
            self.apps_search_input.setPlaceholderText(tr("Search by name, PID, or bundle ID…"))
            self.apps_table.setHorizontalHeaderLabels([
                "",
                tr("Name"),
                tr("PID"),
                tr("Status"),
                tr("Launch Time"),
                tr("Bundle ID"),
            ])
            if self._last_apps:
                self._populate_running_apps_table(self._last_apps)

        # Top processes card (available in both sandbox and non-sandbox modes)
        if hasattr(self, "proc_section"):
            self.proc_section.setTitle(tr("Top Processes"))
            self.proc_filter_label.setText(tr("Filter:"))
            self.proc_search_input.setPlaceholderText(tr("Search by name or PID..."))
            if hasattr(self, "proc_scope_label"):
                self.proc_scope_label.setText(tr("Current user processes (App Sandbox)"))
            self.proc_table.setHorizontalHeaderLabels([
                tr("PID"),
                tr("Process Name"),
                tr("CPU %"),
                tr("Memory (MB)"),
            ])

        if self._history:
            self._render_snapshot(self._history[-1])
        else:
            self.cpu_model_label.setText(tr("Detecting..."))
            self.cpu_cores_label.setText(tr("%1 Cores").replace("%1", "0"))
            self.mem_pressure_label.setText(tr("Normal"))
            self.mem_swap_label.setText(tr("Normal"))

    def _cleanup_on_close(self) -> None:
        """Safely disconnect bridge signals, stop apps worker, and release retained snapshots."""
        # Stop sandbox running apps worker thread safely
        if self._apps_worker is not None:
            worker = self._apps_worker
            self._apps_worker = None
            safe_qthread_cleanup(worker, wait_ms=1000)

        if self._theme_connected:
            self._theme_connected = False
            safe_disconnect(ThemeManager.instance().theme_changed, self._on_theme_changed)

        if self._bridge_connected:
            self._bridge_connected = False
            for sig, slot in (
                (self._bridge.status_updated, self.update_status),
                (self._bridge.status_error, self._on_status_error),
                (self._bridge.status_unavailable, self._on_status_unavailable),
            ):
                safe_disconnect(sig, slot)
        if self._status_watch_acquired:
            self._status_watch_acquired = False
            self._bridge.release_status_watch(self._status_watch_consumer)
        self._history.clear()
        self._last_apps.clear()

    def done(self, result: int) -> None:
        self._cleanup_on_close()
        super().done(result)
        self.deleteLater()

    def closeEvent(self, event) -> None:
        """Safely disconnect bridge signals on panel close."""
        self._cleanup_on_close()
        super().closeEvent(event)
        self.deleteLater()
