"""Comprehensive macOS-styled System Status & Resource Monitor Panel.

Provides real-time visualization of CPU load & history sparkline, Memory distribution &
pressure, mounted storage volumes, network interfaces & throughput, and a searchable/sortable
top process monitor.
"""

from __future__ import annotations

from collections import deque
import logging
import os
import signal
from typing import Optional

from PySide6.QtCore import QPoint, QPointF, QRect, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
)
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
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
    QScrollArea,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from atbcmder.core.i18n import tr
from atbcmder.core.atbsys.bridge import AtbSysBridge
from atbcmder.platform.macos_sandbox import is_sandboxed
from atbcmder.core.atbsys.schemas import (
    BatteryInfo,
    CpuInfo,
    DiskInfo,
    GpuInfo,
    MemInfo,
    NetworkInfo,
    ProcessInfo,
    StatusSnapshot,
    format_bytes,
)
from atbcmder.ui.system_tools.status_popup import format_rate_compact, get_threshold_color
from atbcmder.utils.qt_utils import clear_layout

logger = logging.getLogger(__name__)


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

        # 1. Background
        bg_rect = QRect(0, 0, w, h)
        painter.fillRect(bg_rect, QColor(24, 26, 30, 240))

        # 2. Subtle horizontal grid lines (25%, 50%, 75%)
        painter.setPen(QPen(QColor(60, 65, 75, 120), 1, Qt.PenStyle.DashLine))
        for pct in (0.25, 0.5, 0.75):
            y = int(h * (1.0 - pct))
            painter.drawLine(0, y, w, y)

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
        if is_sandboxed():
            self.resize(980, 500)
            self.setMinimumSize(840, 440)
        else:
            self.resize(1020, 780)
            self.setMinimumSize(880, 640)

        self._total_rx_bytes: int = 0
        self._total_tx_bytes: int = 0
        self._last_rx_bps: int = 0
        self._last_tx_bps: int = 0

        self._build_ui()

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

    def _build_ui(self) -> None:
        """Construct all monitor cards and tabular views."""
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(14, 14, 14, 14)
        main_layout.setSpacing(12)

        # Header bar
        header_layout = QHBoxLayout()
        header_title = QLabel(tr("System Monitor"))
        header_font = QFont()
        header_font.setPointSize(16)
        header_font.setBold(True)
        header_title.setFont(header_font)
        header_layout.addWidget(header_title)

        header_layout.addStretch()

        if is_sandboxed():
            self.btn_activity_monitor = QPushButton(tr("Activity Monitor"))
            self.btn_activity_monitor.setToolTip(tr("Open macOS Activity Monitor for system process management"))
            self.btn_activity_monitor.setCursor(Qt.CursorShape.PointingHandCursor)
            self.btn_activity_monitor.clicked.connect(self._open_activity_monitor)
            header_layout.addWidget(self.btn_activity_monitor)

        self.btn_refresh = QPushButton(tr("Refresh"))
        self.btn_refresh.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_refresh.clicked.connect(self._manual_refresh)
        header_layout.addWidget(self.btn_refresh)

        self.btn_close = QPushButton(tr("Close"))
        self.btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_close.clicked.connect(self.close)
        header_layout.addWidget(self.btn_close)

        main_layout.addLayout(header_layout)

        # Top section grid: CPU & Memory cards
        top_grid = QGridLayout()
        top_grid.setSpacing(12)

        # 1. CPU Section
        self.cpu_section = self._create_cpu_card()
        top_grid.addWidget(self.cpu_section, 0, 0)

        # 2. Memory Section
        self.mem_section = self._create_mem_card()
        top_grid.addWidget(self.mem_section, 0, 1)

        main_layout.addLayout(top_grid)

        # Middle section: Disks & Network
        mid_grid = QGridLayout()
        mid_grid.setSpacing(12)

        # 3. Disks Section
        self.disk_section = self._create_disk_card()
        mid_grid.addWidget(self.disk_section, 0, 0)

        # 4. Network & Hardware Section
        self.net_section = self._create_net_card()
        mid_grid.addWidget(self.net_section, 0, 1)

        main_layout.addLayout(mid_grid)

        # Bottom section: Searchable Top Processes Table
        self.proc_section = self._create_processes_card()
        main_layout.addWidget(self.proc_section, 1)

        if is_sandboxed():
            self.proc_section.setVisible(False)
            self.proc_section.hide()

    # -------------------------------------------------------------------------
    # Card Creators
    # -------------------------------------------------------------------------

    def _create_cpu_card(self) -> QGroupBox:
        """Construct CPU monitor card with model, usage progress, and rolling graph."""
        box = QGroupBox(tr("Processor (CPU)"))
        box.setObjectName("cpuSection")
        layout = QVBoxLayout(box)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(6)

        # Details line
        top_line = QHBoxLayout()
        self.cpu_model_label = QLabel(tr("Detecting..."))
        self.cpu_model_label.setStyleSheet("font-weight: bold;")
        top_line.addWidget(self.cpu_model_label)
        top_line.addStretch()

        self.cpu_cores_label = QLabel(tr("%1 Cores").replace("%1", "0"))
        self.cpu_cores_label.setStyleSheet("color: gray;")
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
        self.cpu_usage_label.setStyleSheet("font-weight: bold; font-size: 12px;")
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
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(6)

        # Header info line with pressure badge
        top_line = QHBoxLayout()
        self.mem_percent_label = QLabel("0%")
        self.mem_percent_label.setStyleSheet("font-weight: bold; font-size: 13px;")
        top_line.addWidget(self.mem_percent_label)
        top_line.addStretch()

        pressure_title = QLabel(tr("Pressure:"))
        pressure_title.setStyleSheet("color: gray; font-size: 11px;")
        top_line.addWidget(pressure_title)

        self.mem_pressure_label = QLabel(tr("Normal"))
        self.mem_pressure_label.setStyleSheet(
            "padding: 2px 6px; border-radius: 4px; font-size: 11px; font-weight: bold; "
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
        metrics_grid.setSpacing(4)

        metrics_grid.addWidget(QLabel(tr("Used:")), 0, 0)
        self.mem_used_label = QLabel("0.0 GB")
        self.mem_used_label.setStyleSheet("font-weight: bold;")
        metrics_grid.addWidget(self.mem_used_label, 0, 1)

        metrics_grid.addWidget(QLabel(tr("Free:")), 0, 2)
        self.mem_free_label = QLabel("0.0 GB")
        self.mem_free_label.setStyleSheet("font-weight: bold;")
        metrics_grid.addWidget(self.mem_free_label, 0, 3)

        metrics_grid.addWidget(QLabel(tr("Total:")), 1, 0)
        self.mem_total_label = QLabel("0.0 GB")
        self.mem_total_label.setStyleSheet("color: gray;")
        metrics_grid.addWidget(self.mem_total_label, 1, 1)

        metrics_grid.addWidget(QLabel(tr("Swap / Pressure:")), 1, 2)
        self.mem_swap_label = QLabel(tr("Normal"))
        self.mem_swap_label.setStyleSheet("color: gray;")
        metrics_grid.addWidget(self.mem_swap_label, 1, 3)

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
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(6)

        self.disk_table = QTableWidget()
        self.disk_table.setColumnCount(5)
        self.disk_table.setHorizontalHeaderLabels([
            tr("Mount Point"),
            tr("Total"),
            tr("Used"),
            tr("Free"),
            tr("Usage"),
        ])
        self.disk_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.disk_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.disk_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.disk_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.disk_table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.Fixed)
        self.disk_table.setColumnWidth(4, 110)
        self.disk_table.verticalHeader().setVisible(False)
        self.disk_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.disk_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.disk_table.setFixedHeight(140)
        layout.addWidget(self.disk_table)

        return box

    def _create_net_card(self) -> QGroupBox:
        """Construct Network & Hardware card."""
        box = QGroupBox(tr("Network & Hardware"))
        box.setObjectName("netSection")
        layout = QVBoxLayout(box)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(6)

        net_grid = QGridLayout()
        net_grid.setSpacing(4)

        # Interface
        net_grid.addWidget(QLabel(tr("Interface:")), 0, 0)
        self.net_interface_label = QLabel("N/A")
        self.net_interface_label.setStyleSheet('font-weight: bold; font-family: "Menlo", "Monaco", "Consolas", monospace;')
        net_grid.addWidget(self.net_interface_label, 0, 1)

        # Battery / Hardware
        net_grid.addWidget(QLabel(tr("Battery:")), 0, 2)
        self.battery_label = QLabel("N/A")
        net_grid.addWidget(self.battery_label, 0, 3)

        # Live Rx
        net_grid.addWidget(QLabel(tr("Download Rate:")), 1, 0)
        self.net_rx_label = QLabel("↓ 0 B/s")
        self.net_rx_label.setStyleSheet('font-family: "Menlo", "Monaco", "Consolas", monospace; color: #34c759; font-weight: bold;')
        net_grid.addWidget(self.net_rx_label, 1, 1)

        # Live Tx
        net_grid.addWidget(QLabel(tr("Upload Rate:")), 1, 2)
        self.net_tx_label = QLabel("↑ 0 B/s")
        self.net_tx_label.setStyleSheet('font-family: "Menlo", "Monaco", "Consolas", monospace; color: #007aff; font-weight: bold;')
        net_grid.addWidget(self.net_tx_label, 1, 3)

        # GPU
        net_grid.addWidget(QLabel(tr("GPU:")), 2, 0)
        self.gpu_label = QLabel("N/A")
        net_grid.addWidget(self.gpu_label, 2, 1)

        # Session Total
        net_grid.addWidget(QLabel(tr("Session Transfer:")), 2, 2)
        self.net_total_label = QLabel("↓ 0 B  ↑ 0 B")
        self.net_total_label.setStyleSheet('font-family: "Menlo", "Monaco", "Consolas", monospace; color: gray;')
        net_grid.addWidget(self.net_total_label, 2, 3)

        layout.addLayout(net_grid)
        layout.addStretch()

        return box

    def _create_processes_card(self) -> QGroupBox:
        """Construct searchable, sortable processes table card."""
        box = QGroupBox(tr("Top Processes"))
        box.setObjectName("procSection")
        layout = QVBoxLayout(box)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        # Search bar
        search_layout = QHBoxLayout()
        search_label = QLabel(tr("Filter:"))
        search_layout.addWidget(search_label)

        self.proc_search_input = QLineEdit()
        self.proc_search_input.setPlaceholderText(tr("Search by name or PID..."))
        self.proc_search_input.setClearButtonEnabled(True)
        self.proc_search_input.textChanged.connect(self._on_search_text_changed)
        search_layout.addWidget(self.proc_search_input)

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
        self.proc_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.proc_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.proc_table.setSortingEnabled(True)
        self.proc_table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.proc_table.customContextMenuRequested.connect(self._show_process_context_menu)

        layout.addWidget(self.proc_table)

        return box

    def _create_process_context_menu(self, pid: int, name: str) -> QMenu:
        """Create right-click context menu for terminating or force-killing a process.

        In the Mac App Store sandbox the app cannot send signals to processes
        owned by other users, and the menu labels "Force Kill (SIGKILL)" are
        likely to trigger Guideline 2.4.5(v) again (requesting admin access).
        When sandboxed, we therefore replace the kill actions with a read-only
        "View in Activity Monitor" shortcut.
        """
        from atbcmder.platform.macos_sandbox import is_sandboxed
        menu = QMenu(self)
        if is_sandboxed():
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
        except Exception as exc:  # noqa: BLE001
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

        self._history.append(snap)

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
        self.cpu_chart.add_sample(cpu_usage)

        # 2. Memory
        mem_pct = snap.memory.percent
        mem_int = int(round(mem_pct))
        self.mem_percent_label.setText(f"{mem_int}%")
        self.mem_bar.setValue(mem_int)
        self._style_progress_bar(self.mem_bar, mem_pct)

        self.mem_used_label.setText(f"{snap.memory.used_gb:.1f} GB" if snap.memory.available else tr("Unknown"))
        self.mem_total_label.setText(f"{snap.memory.total_gb:.1f} GB" if snap.memory.available else tr("Unknown"))
        free_gb = max(0.0, snap.memory.total_gb - snap.memory.used_gb)
        self.mem_free_label.setText(f"{free_gb:.1f} GB")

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
                f"padding: 2px 6px; border-radius: 4px; font-size: 11px; font-weight: bold; "
                f"background-color: {bg_color}; color: white;"
            )
        self.mem_swap_label.setText(snap.memory.pressure.title())
        self.mem_chart.add_sample(mem_pct)

        # 3. Disks
        self._update_disks(snap.disk)

        # 4. Network & Hardware
        self.net_interface_label.setText(snap.network.interface or "N/A")
        rx_speed = format_rate_compact(snap.network.rx_bps)
        tx_speed = format_rate_compact(snap.network.tx_bps)
        self.net_rx_label.setText(f"↓ {rx_speed}/s" if snap.network.available else tr("Unknown"))
        self.net_tx_label.setText(f"↑ {tx_speed}/s" if snap.network.available else tr("Unknown"))

        self._total_rx_bytes += snap.network.rx_bps
        self._total_tx_bytes += snap.network.tx_bps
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
            tot_txt = f"{d.total_gb:.1f} GB"
            if item_tot is None:
                item_tot = NumericTableWidgetItem(tot_txt)
                item_tot.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.disk_table.setItem(row, 1, item_tot)
            else:
                item_tot.setText(tot_txt)
            item_tot.setData(Qt.ItemDataRole.UserRole, d.total_gb)

            # Used
            item_used = self.disk_table.item(row, 2)
            used_txt = f"{d.used_gb:.1f} GB"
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
            free_txt = f"{free_gb:.1f} GB"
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
                bar_layout.setContentsMargins(4, 2, 4, 2)
                bar_layout.setSpacing(4)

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
                pct_lbl.setStyleSheet("font-size: 10px; color: gray;")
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
        if is_sandboxed():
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
        bar.setStyleSheet(
            f"""
            QProgressBar {{
                border: none;
                border-radius: 3px;
                background: rgba(128, 128, 128, 0.2);
            }}
            QProgressBar::chunk {{
                border-radius: 3px;
                background: {color};
            }}
            """
        )

    def _manual_refresh(self) -> None:
        """Trigger an on-demand status snapshot via MoleBridge."""
        # MoleBridge streaming handles periodic snapshots automatically.
        logger.debug("Manual refresh clicked in SystemStatusPanel")

    def retranslate_ui(self) -> None:
        """Update all user-facing strings on language switch."""
        self.setWindowTitle(tr("System Status"))
        if hasattr(self, "btn_activity_monitor"):
            self.btn_activity_monitor.setText(tr("Activity Monitor"))
            self.btn_activity_monitor.setToolTip(tr("Open macOS Activity Monitor for system process management"))
        self.btn_refresh.setText(tr("Refresh"))
        self.btn_close.setText(tr("Close"))
        self.cpu_section.setTitle(tr("Processor (CPU)"))
        self.mem_section.setTitle(tr("Memory (RAM)"))
        self.disk_section.setTitle(tr("Storage Volumes"))
        self.net_section.setTitle(tr("Network & Hardware"))
        self.proc_section.setTitle(tr("Top Processes"))
        self.proc_search_input.setPlaceholderText(tr("Search by name or PID..."))

        self.disk_table.setHorizontalHeaderLabels([
            tr("Mount Point"),
            tr("Total"),
            tr("Used"),
            tr("Free"),
            tr("Usage"),
        ])
        self.proc_table.setHorizontalHeaderLabels([
            tr("PID"),
            tr("Process Name"),
            tr("CPU %"),
            tr("Memory (MB)"),
        ])

    def _cleanup_on_close(self) -> None:
        """Safely disconnect bridge signals and release retained snapshots."""
        try:
            self._bridge.status_updated.disconnect(self.update_status)
        except (RuntimeError, TypeError):
            pass
        self._history.clear()

    def done(self, result: int) -> None:
        self._cleanup_on_close()
        super().done(result)
        self.deleteLater()

    def closeEvent(self, event) -> None:
        """Safely disconnect bridge signals on panel close."""
        self._cleanup_on_close()
        super().closeEvent(event)
        self.deleteLater()
