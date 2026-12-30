"""Floating system status popup window.

Provides a detailed, frameless popover displaying real-time CPU, memory,
GPU, battery, disk usage, network throughput, and top processes.
"""

from __future__ import annotations

import contextlib
import logging
import sys
import time
from typing import Any, Optional

from PySide6.QtCore import QEvent, QObject, Qt, Signal
from PySide6.QtGui import QCloseEvent, QColor, QHideEvent, QKeyEvent, QMouseEvent, QShowEvent
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QProgressBar,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from atbcmder.core.i18n import safe_tr, tr
from atbcmder.core.atbsys.schemas import DiskInfo, ProcessInfo, StatusSnapshot
from atbcmder.core.theme_manager import ThemeManager
from atbcmder.platform.macos_sandbox import is_sandboxed
from atbcmder.ui.dialog_chrome import make_hairline_divider
from atbcmder.ui.theme_binding import bind_theme
from atbcmder.core.theme_metrics import font_px, insets, space

logger = logging.getLogger(__name__)


def format_rate_compact(bps: int) -> str:
    """Format bytes-per-second to compact human-readable rate."""
    if bps <= 0:
        return "0B"
    if bps < 1024:
        return f"{bps}B"
    if bps < 1024 * 1024:
        val = bps / 1024.0
        return f"{val:.1f}K" if val < 10.0 and (val % 1 != 0) else f"{int(round(val))}K"
    if bps < 1024 * 1024 * 1024:
        val = bps / (1024.0 * 1024.0)
        return f"{val:.1f}M" if val < 10.0 or (val % 1 != 0 and val < 100.0) else f"{int(round(val))}M"
    val = bps / (1024.0 * 1024.0 * 1024.0)
    return f"{val:.1f}G"


# macOS systemRed / systemOrange / systemGreen for the light and dark appearance.
_THRESHOLD_COLORS = {
    False: ("#ff3b30", "#ff9500", "#34c759"),
    True: ("#ff453a", "#ff9f0a", "#30d158"),
}


def get_threshold_color(val: float) -> str:
    """Return color hex code based on resource utilization percentage."""
    from atbcmder.core.theme_manager import ThemeManager

    red, orange, green = _THRESHOLD_COLORS[ThemeManager.instance().is_dark()]
    if val > 90.0:
        return red
    if val >= 75.0:
        return orange
    return green


class StatusPopup(QWidget):
    """Floating popover displaying rich system hardware metrics and top processes."""

    open_full_requested = Signal()

    def __init__(
        self,
        parent: Optional[QWidget] = None,
        anchor_widget: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._anchor_widget = anchor_widget

        self.setWindowFlags(Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setMinimumWidth(440)
        self.setMaximumWidth(500)
        self._last_snapshot: Optional[StatusSnapshot] = None
        self._event_filter_installed: bool = False
        self._suppress_reopen_until: float = 0.0
        self._disk_rows: list[dict[str, Any]] = []
        self._last_theme_sig: tuple[str, bool, str] | None = None

        self._build_ui()

    def _build_ui(self) -> None:
        """Construct the popup card layout and inner widgets."""
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(*insets("md"))
        root_layout.setSpacing(0)

        # Card container with rounded border and drop shadow
        self.card = QFrame(self)
        self.card.setObjectName("statusPopupCard")

        self._shadow = QGraphicsDropShadowEffect(self.card)
        self._shadow.setBlurRadius(20)
        self._shadow.setColor(QColor(0, 0, 0, 110))
        self._shadow.setOffset(0, 4)
        self.card.setGraphicsEffect(self._shadow)

        card_layout = QVBoxLayout(self.card)
        card_layout.setContentsMargins(*insets("xl", "lg"))
        card_layout.setSpacing(space("md"))

        # 1. Header row
        header_row = QHBoxLayout()
        header_row.setContentsMargins(*insets("none"))
        self.header_title = QLabel(tr("System Overview"))
        title_font = self.header_title.font()
        title_font.setBold(True)
        title_font.setPointSize(title_font.pointSize() + 1)
        self.header_title.setFont(title_font)
        header_row.addWidget(self.header_title)
        header_row.addStretch()

        self.btn_close = QPushButton("✕")
        self.btn_close.setFixedSize(20, 20)
        self.btn_close.setFlat(True)
        self.btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_close.clicked.connect(self._dismiss_explicitly)
        header_row.addWidget(self.btn_close)
        card_layout.addLayout(header_row)

        # Separator line
        self._sep1 = make_hairline_divider(self.card)
        card_layout.addWidget(self._sep1)

        # 2. CPU Section
        cpu_header_row = QHBoxLayout()
        self.cpu_title_label = QLabel(tr("CPU: -"))
        cpu_header_row.addWidget(self.cpu_title_label)
        cpu_header_row.addStretch()
        self.cpu_usage_label = QLabel("0%")
        self.cpu_usage_label.setFont(title_font)
        cpu_header_row.addWidget(self.cpu_usage_label)
        card_layout.addLayout(cpu_header_row)

        self.cpu_bar = QProgressBar()
        self.cpu_bar.setRange(0, 100)
        self.cpu_bar.setTextVisible(False)
        self.cpu_bar.setFixedHeight(8)
        self._style_bar(self.cpu_bar, 0.0)
        card_layout.addWidget(self.cpu_bar)

        # 3. Memory Section
        mem_header_row = QHBoxLayout()
        self.mem_title_label = QLabel(tr("Memory"))
        mem_header_row.addWidget(self.mem_title_label)
        mem_header_row.addStretch()
        self.mem_usage_label = QLabel("0 GB / 0 GB (0%)")
        mem_header_row.addWidget(self.mem_usage_label)
        card_layout.addLayout(mem_header_row)

        self.mem_bar = QProgressBar()
        self.mem_bar.setRange(0, 100)
        self.mem_bar.setTextVisible(False)
        self.mem_bar.setFixedHeight(8)
        self._style_bar(self.mem_bar, 0.0)
        card_layout.addWidget(self.mem_bar)

        # 4. GPU & Battery Row
        gpu_batt_row = QHBoxLayout()
        self.gpu_label = QLabel(tr("GPU: N/A"))
        self.battery_label = QLabel(tr("Battery: N/A"))
        gpu_batt_row.addWidget(self.gpu_label)
        gpu_batt_row.addStretch()
        gpu_batt_row.addWidget(self.battery_label)
        card_layout.addLayout(gpu_batt_row)

        # 5. Network & Disks
        self.net_label = QLabel(tr("Network: -"))
        card_layout.addWidget(self.net_label)

        # Disk Container
        self.disk_container = QWidget()
        self.disk_layout = QVBoxLayout(self.disk_container)
        self.disk_layout.setContentsMargins(*insets("none", "xxs"))
        self.disk_layout.setSpacing(space("xs"))
        card_layout.addWidget(self.disk_container)

        # Separator line
        self._sep2 = make_hairline_divider(self.card)
        card_layout.addWidget(self._sep2)

        # 6. Top Processes Section
        proc_header_row = QHBoxLayout()
        proc_header_row.setContentsMargins(*insets("none"))
        self.proc_title_label = QLabel(tr("Top Processes"))
        proc_font = self.proc_title_label.font()
        proc_font.setBold(True)
        self.proc_title_label.setFont(proc_font)
        proc_header_row.addWidget(self.proc_title_label)
        proc_header_row.addStretch()
        self.proc_scope_label = QLabel(tr("Current user processes"))
        self.proc_scope_label.setVisible(is_sandboxed())
        proc_header_row.addWidget(self.proc_scope_label)
        card_layout.addLayout(proc_header_row)

        self.proc_table = QTableWidget(0, 4)
        self.proc_table.setHorizontalHeaderLabels([
            tr("PID"),
            tr("Name"),
            tr("CPU %"),
            tr("RAM"),
        ])
        self.proc_table.horizontalHeader().setStretchLastSection(True)
        self.proc_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.proc_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.proc_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.proc_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.proc_table.verticalHeader().setVisible(False)
        self.proc_table.setAlternatingRowColors(True)
        self.proc_table.setShowGrid(False)
        self.proc_table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        self.proc_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.proc_table.setFixedHeight(145)
        card_layout.addWidget(self.proc_table)

        # 7. Action Button
        self.btn_open_full = QPushButton(tr("Open Full System Monitor →"))
        self.btn_open_full.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_open_full.clicked.connect(self._on_open_full)
        card_layout.addWidget(self.btn_open_full)

        root_layout.addWidget(self.card)
        bind_theme(self, self._apply_theme)

    def _apply_theme(self) -> None:
        from atbcmder.core.theme_styles import accent_button_qss

        tm = ThemeManager.instance()
        tokens = tm.tokens()
        self.card.setStyleSheet(
            f"QFrame#statusPopupCard {{ background-color: {tokens.surface}; "
            f"border: 1px solid {tokens.hairline}; border-radius: 10px; }}"
            f"QLabel {{ color: {tokens.text}; background: transparent; }}"
        )
        self.btn_close.setStyleSheet(
            f"QPushButton {{ border: none; background: transparent; min-height: 0px; padding: 0px; "
            f"font-size: {font_px('caption')}px; color: {tokens.secondary}; border-radius: 10px; }}"
            f"QPushButton:hover {{ background-color: {tokens.chrome_hover}; color: {tokens.text}; }}"
        )
        sep_qss = (
            f"background-color: {tokens.hairline}; border: none; min-height: 1px; max-height: 1px;"
        )
        self._sep1.setStyleSheet(sep_qss)
        self._sep2.setStyleSheet(sep_qss)
        self.mem_usage_label.setStyleSheet(f"color: {tokens.secondary};")
        self.gpu_label.setStyleSheet(f"color: {tokens.secondary};")
        self.battery_label.setStyleSheet(f"color: {tokens.secondary};")
        self.net_label.setStyleSheet(f"color: {tokens.secondary};")
        self.proc_scope_label.setStyleSheet(
            f"color: {tokens.secondary}; font-size: {font_px('caption')}px;"
        )
        for entry in self._disk_rows:
            entry["lbl"].setStyleSheet(
                f"color: {tokens.secondary}; font-size: {font_px('caption')}px;"
            )
        self.proc_table.setStyleSheet(
            f"QTableWidget {{ background-color: {tokens.surface}; "
            f"alternate-background-color: {tokens.zebra}; color: {tokens.text}; "
            f"border: 1px solid {tokens.hairline}; border-radius: 8px; "
            f"gridline-color: transparent; font-size: {font_px('caption')}px; }}"
            f"QHeaderView::section {{ background-color: {tokens.header}; "
            f"color: {tokens.secondary}; border: none; border-bottom: 1px solid {tokens.hairline}; "
            f"padding: 4px 6px; font-size: {font_px('caption')}px; }}"
        )
        self.btn_open_full.setStyleSheet(
            accent_button_qss(tokens, radius=8, padding="6px 12px", extra="font-weight: 600;")
        )

        theme_sig = (tm.get_theme(), tm.is_dark(), tokens.inactive)
        if self._last_theme_sig is not None and self._last_theme_sig != theme_sig:
            for bar in (self.cpu_bar, self.mem_bar, *(r["bar"] for r in self._disk_rows)):
                bar.setProperty("_last_tier_color", None)
            if self._last_snapshot is not None:
                self.update_status(self._last_snapshot)
            else:
                self._style_bar(self.cpu_bar, 0.0)
                self._style_bar(self.mem_bar, 0.0)
        self._last_theme_sig = theme_sig

    def _style_bar(self, bar: QProgressBar, percent: float) -> None:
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
                max-height: 6px;
            }}
            QProgressBar::chunk {{
                border-radius: 3px;
                background: {color};
            }}
            """
        )

    def update_status(self, snap: StatusSnapshot) -> None:
        """Populate the popup with live system hardware data."""
        if not isinstance(snap, StatusSnapshot):
            return

        self._last_snapshot = snap

        # 1. CPU
        cpu_usage = max(0.0, min(100.0, snap.cpu.usage))
        cpu_round = int(round(cpu_usage))
        model_name = snap.cpu.model.strip() if snap.cpu.model else tr("CPU")
        cores_suffix = safe_tr(" (%d cores)", snap.cpu.cores) if snap.cpu.cores > 0 else ""
        self.cpu_title_label.setText(f"{model_name}{cores_suffix}")
        self.cpu_usage_label.setText(f"{cpu_round}%" if snap.cpu.available else tr("Unknown"))
        self.cpu_bar.setValue(cpu_round)
        self._style_bar(self.cpu_bar, cpu_usage)

        # 2. Memory
        mem_pct = snap.memory.percent
        used_gb = snap.memory.used_gb
        total_gb = snap.memory.total_gb
        pressure = tr(snap.memory.pressure.strip().capitalize()) if snap.memory.pressure else tr("Nominal")  # i18n: dynamic
        self.mem_title_label.setText(f"{tr('Memory')} ({pressure})")
        self.mem_usage_label.setText(f"{used_gb:.1f} GB / {total_gb:.1f} GB ({int(round(mem_pct))}%)" if snap.memory.available else tr("Unknown"))
        self.mem_bar.setValue(int(round(mem_pct)))
        self._style_bar(self.mem_bar, mem_pct)

        # 3. GPU
        if snap.gpu and (snap.gpu.model or snap.gpu.usage > 0):
            gpu_name = snap.gpu.model or tr("GPU")
            self.gpu_label.setText(safe_tr("GPU: %s (%.0f%%)", gpu_name, snap.gpu.usage) if snap.gpu.usage_available else gpu_name + " — " + tr("Unknown"))
        else:
            self.gpu_label.setText(tr("GPU: N/A"))

        # 4. Battery
        if snap.battery is not None:
            batt_state = tr("Charging") if snap.battery.charging else tr("Battery")
            self.battery_label.setText(safe_tr("Battery: %d%% (%s)", snap.battery.pct, batt_state))
        else:
            self.battery_label.setText(tr("Battery: N/A"))

        # 5. Network
        rx_str = format_rate_compact(snap.network.rx_bps)
        tx_str = format_rate_compact(snap.network.tx_bps)
        iface = snap.network.interface or "en0"
        self.net_label.setText(safe_tr("Network (%s): ↓%s/s ↑%s/s", iface, rx_str, tx_str) if snap.network.available else tr("Unknown"))

        # 6. Disks
        self._update_disks(snap.disk)

        # 7. Top Processes
        self._update_processes(snap.top_processes)

    def _update_disks(self, disks: list[DiskInfo]) -> None:
        """Update mounted disk partition bars with in-place reuse."""
        primary_disks = disks[:3]
        needed_count = len(primary_disks)

        # Lazily instantiate rows up to needed_count
        tokens = ThemeManager.instance().tokens()
        while len(self._disk_rows) < needed_count:
            row = QHBoxLayout()
            row.setContentsMargins(*insets("none"))
            mount_lbl = QLabel()
            mount_lbl.setStyleSheet(
                f"color: {tokens.secondary}; font-size: {font_px('caption')}px;"
            )
            row.addWidget(mount_lbl)
            row.addStretch()

            d_bar = QProgressBar()
            d_bar.setRange(0, 100)
            d_bar.setTextVisible(False)
            d_bar.setFixedWidth(60)
            d_bar.setFixedHeight(5)
            row.addWidget(d_bar)

            self.disk_layout.addLayout(row)
            self._disk_rows.append({"layout": row, "lbl": mount_lbl, "bar": d_bar})

        # Update active rows in-place
        for i, d in enumerate(primary_disks):
            entry = self._disk_rows[i]
            lbl = entry["lbl"]
            bar = entry["bar"]
            lbl.setVisible(True)
            bar.setVisible(True)

            txt = f"{d.mount}: {d.used_gb:.1f} GB / {d.total_gb:.1f} GB ({int(round(d.percent))}%)"
            if lbl.text() != txt:
                lbl.setText(txt)

            pct_int = int(round(d.percent))
            bar.setValue(pct_int)
            self._style_bar(bar, d.percent)

        # Hide any unused surplus rows
        for j in range(needed_count, len(self._disk_rows)):
            self._disk_rows[j]["lbl"].setVisible(False)
            self._disk_rows[j]["bar"].setVisible(False)

    def _update_processes(self, procs: list[ProcessInfo]) -> None:
        """Populate top resource consumer table with in-place item reuse."""
        display_procs = procs[:5]
        if self.proc_table.rowCount() != len(display_procs):
            self.proc_table.setRowCount(len(display_procs))

        for row, proc in enumerate(display_procs):
            pid_str = str(proc.pid)
            it0 = self.proc_table.item(row, 0)
            if it0 is None:
                it0 = QTableWidgetItem(pid_str)
                it0.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.proc_table.setItem(row, 0, it0)
            elif it0.text() != pid_str:
                it0.setText(pid_str)

            it1 = self.proc_table.item(row, 1)
            if it1 is None:
                it1 = QTableWidgetItem(proc.name)
                self.proc_table.setItem(row, 1, it1)
            elif it1.text() != proc.name:
                it1.setText(proc.name)

            cpu_str = f"{proc.cpu_pct:.1f}%"
            it2 = self.proc_table.item(row, 2)
            if it2 is None:
                it2 = QTableWidgetItem(cpu_str)
                it2.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.proc_table.setItem(row, 2, it2)
            elif it2.text() != cpu_str:
                it2.setText(cpu_str)

            mem_str = f"{proc.mem_mb:.0f} MB"
            it3 = self.proc_table.item(row, 3)
            if it3 is None:
                it3 = QTableWidgetItem(mem_str)
                it3.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.proc_table.setItem(row, 3, it3)
            elif it3.text() != mem_str:
                it3.setText(mem_str)

    def retranslate_ui(self) -> None:
        """Update translated text when application locale changes."""
        self.header_title.setText(tr("System Overview"))
        self.proc_title_label.setText(tr("Top Processes"))
        self.proc_scope_label.setText(tr("Current user processes"))
        self.proc_table.setHorizontalHeaderLabels([
            tr("PID"),
            tr("Name"),
            tr("CPU %"),
            tr("RAM"),
        ])
        self.btn_open_full.setText(tr("Open Full System Monitor →"))
        if self._last_snapshot:
            self.update_status(self._last_snapshot)

    def _dismiss_explicitly(self) -> None:
        """Hide popup via explicit user action without suppressing the next reopen."""
        self._suppress_reopen_until = 0.0
        self.hide()

    def _on_open_full(self) -> None:
        """Hide popup and emit signal requesting opening the full system monitor."""
        self._dismiss_explicitly()
        self.open_full_requested.emit()

    # -------------------------------------------------------------------------
    # Auto-Dismissal & Event Handling
    # -------------------------------------------------------------------------

    def setVisible(self, visible: bool) -> None:
        """Avoid double-toggling when ActivationChange just hid the popup on anchor click."""
        if visible and self._suppress_reopen_until > 0.0:
            deadline = self._suppress_reopen_until
            self._suppress_reopen_until = 0.0
            if time.monotonic() < deadline:
                return
        super().setVisible(visible)

    def changeEvent(self, event: QEvent) -> None:
        """Auto-dismiss popup when active window focus is lost."""
        if event.type() == QEvent.Type.ActivationChange:
            if self.isVisible() and not self.isActiveWindow():
                if self._anchor_widget is not None:
                    self._suppress_reopen_until = time.monotonic() + 0.35
                self.hide()
        super().changeEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        """Dismiss popup when Escape is pressed."""
        if event.key() == Qt.Key.Key_Escape:
            self._dismiss_explicitly()
            event.accept()
            return
        super().keyPressEvent(event)

    def showEvent(self, event: QShowEvent) -> None:
        """Install event filter on application while visible to catch outside clicks."""
        super().showEvent(event)
        if not self._event_filter_installed:
            app = QApplication.instance()
            if app:
                app.installEventFilter(self)
                self._event_filter_installed = True

    def hideEvent(self, event: QHideEvent) -> None:
        """Remove event filter from application when hidden."""
        self._remove_filter()
        super().hideEvent(event)

    def closeEvent(self, event: QCloseEvent) -> None:
        """Cleanly dismiss popup on close and remove event filter."""
        self._remove_filter()
        self.hide()
        super().closeEvent(event)

    def _remove_filter(self) -> None:
        """Safely deregister event filter from QApplication instance."""
        if getattr(self, "_event_filter_installed", False):
            self._event_filter_installed = False
            app = QApplication.instance()
            if app:
                try:
                    app.removeEventFilter(self)
                except Exception as exc:  # Best-effort teardown; nothing left to clean up.
                    logger.debug("Failed to remove StatusPopup event filter: %s", exc)

    def __del__(self) -> None:
        if sys.is_finalizing():
            return
        with contextlib.suppress(Exception):
            self._remove_filter()

    def eventFilter(self, watched: QObject | None, event: QEvent | None) -> bool:
        """Intercept clicks to dismiss popover when clicking outside."""
        if watched is not None and event is not None:
            if event.type() == QEvent.Type.MouseButtonPress and isinstance(event, QMouseEvent):
                global_pos = event.globalPosition().toPoint()
                # If clicked inside anchor widget (StatusBarWidget), let it toggle naturally
                if (
                    self._anchor_widget
                    and self._anchor_widget.isVisible()
                    and self._anchor_widget.rect().contains(
                        self._anchor_widget.mapFromGlobal(global_pos)
                    )
                ):
                    return False
                # If clicked outside popup bounds, dismiss
                if self.isVisible() and not self.frameGeometry().contains(global_pos):
                    self._dismiss_explicitly()
                    return False
            return super().eventFilter(watched, event)
        return False
