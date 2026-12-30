"""Main toolbar status bar HUD widget.

Displays compact mini gauges for CPU, memory, and network throughput in the toolbar.
Clicking the widget toggles the floating StatusPopup popover.
"""

from __future__ import annotations

import logging
from typing import Optional

from PySide6.QtCore import QEvent, QObject, QRect, QSize, Qt, Signal
from PySide6.QtGui import QCloseEvent, QContextMenuEvent, QGuiApplication, QMouseEvent
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QProgressBar,
    QToolButton,
    QWidget,
)

from atbcmder.core.i18n import safe_tr, tr
from atbcmder.core.atbsys.schemas import StatusSnapshot
from atbcmder.core.theme_manager import ThemeManager
from atbcmder.core.theme_tokens import contrast_ratio, ensure_contrast
from atbcmder.ui.system_tools.status_popup import StatusPopup, format_rate_compact, get_threshold_color
from atbcmder.ui.theme_binding import bind_theme
from atbcmder.core.theme_metrics import font_px, insets, space

logger = logging.getLogger(__name__)


class StatusBarWidget(QWidget):
    """Compact system resource monitor widget designed for the main toolbar."""

    open_full_requested = Signal()
    hide_requested = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._last_snapshot: Optional[StatusSnapshot] = None

        self.setMinimumWidth(280)
        self.setMaximumWidth(360)
        self.setMinimumHeight(28)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._compact = False
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        self._build_ui()

        # Companion floating popup (lazy-initialized on demand)
        self._popup: Optional[StatusPopup] = None
        self._last_theme_sig: tuple[str, bool, str] | None = None
        self.retranslate_ui()
        bind_theme(self, self._apply_visual_metrics)

    def _on_theme_changed(self, theme: str) -> None:
        self._apply_visual_metrics()

    def sizeHint(self) -> QSize:
        """Include the space around the currently visible toolbar control."""
        if not hasattr(self, "compact_button"):
            return QSize(320, 36)
        return self._size_for_mode(self._compact)

    def _size_for_mode(self, compact: bool) -> QSize:
        """Measure a control with the outer layout's breathing room."""
        widget = self.compact_button if compact else self.container
        hint = widget.sizeHint().expandedTo(widget.minimumSize())
        margins = self.layout().contentsMargins()
        return hint + QSize(
            margins.left() + margins.right(), margins.top() + margins.bottom(),
        )

    def expanded_size_hint(self) -> QSize:
        """Reserve the full capsule and its margins even when currently compact."""
        return self._size_for_mode(False)

    def _apply_visual_metrics(self) -> None:
        from PySide6.QtGui import QFontMetrics

        from ...core.config import Config
        from ..typography import font_for
        from ..utils import get_action_icon

        font = font_for("caption", Config().get("ui", "font_size", default=14))
        font.setPointSize(max(10, font.pointSize() - 1))
        tm = ThemeManager.instance()
        t = tm.tokens()
        self.compact_button.setIcon(get_action_icon(None, "opt-general", size=18))
        self.container.setStyleSheet(
            f"QFrame#statusBarContainer {{ background-color: {t.surface}; "
            f"border: 1px solid {t.hairline}; border-radius: 7px; }}"
            f"QFrame#statusBarContainer:hover {{ background-color: {t.chrome_hover}; "
            f"border: 1px solid {t.separator}; }}"
            f"QLabel {{ color: {t.secondary}; background: transparent; border: none; }}"
        )
        for label in self.container.findChildren(QLabel):
            label.setFont(font)
            if label in (self.cpu_tag, self.mem_tag):
                label.setStyleSheet(f"color: {t.secondary}; font-weight: 600;")
            elif label in (self._sep1, self._sep2):
                label.setStyleSheet(f"color: {t.secondary}; font-weight: bold;")
            else:
                label.setStyleSheet(f"color: {t.secondary};")

        danger_fg = (
            t.selection_text
            if contrast_ratio(t.selection_text, t.danger) >= 4.5
            else ensure_contrast(t.text, t.danger, 4.5)
        )
        self.close_btn.setStyleSheet(
            f"QToolButton#statusCloseBtn {{ border: none; border-radius: 6px; "
            f"color: {t.secondary}; font-size: {font_px('caption')}px; font-weight: bold; "
            f"background: transparent; padding: 0px; margin: 0px; }}"
            f"QToolButton#statusCloseBtn:hover {{ color: {danger_fg}; background: {t.danger}; }}"
        )

        theme_sig = (tm.get_theme(), tm.is_dark(), t.inactive)
        if self._last_theme_sig is not None and self._last_theme_sig != theme_sig:
            self.cpu_bar.setProperty("_last_tier_color", None)
            self.mem_bar.setProperty("_last_tier_color", None)
            if self._last_snapshot is not None:
                self._style_bar(self.cpu_bar, max(0.0, min(100.0, self._last_snapshot.cpu.usage)))
                self._style_bar(self.mem_bar, self._last_snapshot.memory.percent)
            else:
                self._style_bar(self.cpu_bar, 0.0)
                self._style_bar(self.mem_bar, 0.0)
        self._last_theme_sig = theme_sig

        metrics = QFontMetrics(font)
        for label in (self.cpu_label, self.mem_label):
            label.setFixedWidth(metrics.horizontalAdvance("100%") + 2)
        self.net_label.setMinimumWidth(metrics.horizontalAdvance("↓999M ↑999M") + 4)
        self.setFixedWidth(self.sizeHint().width())
        self.updateGeometry()

    def set_compact(self, compact: bool) -> None:
        if self._compact == compact:
            return
        self._compact = compact
        self.container.setVisible(not compact)
        self.compact_button.setVisible(compact)
        self.setFixedWidth(self.sizeHint().width())
        self.updateGeometry()

    def keyPressEvent(self, event) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.toggle_popup()
            event.accept()
            return
        super().keyPressEvent(event)

    @property
    def popup(self) -> StatusPopup:
        """Companion floating detailed status popover (lazy-initialized)."""
        if self._popup is None:
            from atbcmder.ui.system_tools.status_popup import StatusPopup
            self._popup = StatusPopup(parent=None, anchor_widget=self)
            self._popup.open_full_requested.connect(self.open_full_requested.emit)
        return self._popup

    @staticmethod
    def get_threshold_color(val: float) -> str:
        """Return hex color according to resource usage thresholds."""
        return get_threshold_color(val)

    def _build_ui(self) -> None:
        """Build toolbar HUD layout."""
        # Container frame for pill background (styled via _apply_visual_metrics / bind_theme)
        self.container = QFrame(self)
        self.container.setObjectName("statusBarContainer")

        root_layout = QHBoxLayout(self)
        root_layout.setContentsMargins(*insets("xs"))
        root_layout.setSpacing(0)
        root_layout.addWidget(self.container, 0, Qt.AlignmentFlag.AlignVCenter)
        self.compact_button = QToolButton(self)
        from ..utils import get_action_icon
        self.compact_button.setIcon(get_action_icon(None, "opt-general", size=18))
        self.compact_button.setIconSize(QSize(20, 20))
        self.compact_button.setMinimumSize(32, 32)
        self.compact_button.clicked.connect(self.toggle_popup)
        root_layout.addWidget(self.compact_button, 0, Qt.AlignmentFlag.AlignVCenter)
        self.compact_button.hide()

        layout = QHBoxLayout(self.container)
        layout.setContentsMargins(*insets("md", "xxs"))
        layout.setSpacing(space("xs"))

        # 1. CPU
        self.cpu_tag = QLabel(tr("CPU"))
        layout.addWidget(self.cpu_tag)

        self.cpu_bar = QProgressBar()
        self.cpu_bar.setRange(0, 100)
        self.cpu_bar.setTextVisible(False)
        self.cpu_bar.setFixedWidth(24)
        self.cpu_bar.setFixedHeight(5)
        self._style_bar(self.cpu_bar, 0.0)
        layout.addWidget(self.cpu_bar)

        self.cpu_label = QLabel("0%")
        self.cpu_label.setFixedWidth(30)
        self.cpu_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(self.cpu_label)

        # Separator
        self._sep1 = QLabel("·")
        layout.addWidget(self._sep1)

        # 2. RAM
        self.mem_tag = QLabel(tr("RAM"))
        layout.addWidget(self.mem_tag)

        self.mem_bar = QProgressBar()
        self.mem_bar.setRange(0, 100)
        self.mem_bar.setTextVisible(False)
        self.mem_bar.setFixedWidth(24)
        self.mem_bar.setFixedHeight(5)
        self._style_bar(self.mem_bar, 0.0)
        layout.addWidget(self.mem_bar)

        self.mem_label = QLabel("0%")
        self.mem_label.setFixedWidth(30)
        self.mem_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(self.mem_label)

        # Separator
        self._sep2 = QLabel("·")
        layout.addWidget(self._sep2)

        # 3. Network
        self.net_label = QLabel("↓0B ↑0B")
        self.net_label.setMinimumWidth(86)
        self.net_label.setAlignment(Qt.AlignmentFlag.AlignCenter | Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(self.net_label)

        # 4. Quick close button
        self.close_btn = QToolButton(self.container)
        self.close_btn.setObjectName("statusCloseBtn")
        self.close_btn.setText("×")
        self.close_btn.setFixedSize(24, 24)
        self.close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.close_btn.setToolTip(tr("Hide System Monitor"))
        self.close_btn.clicked.connect(self._on_hide_clicked)
        layout.addWidget(self.close_btn)

        self.setToolTip(tr("System Status (Click for details)"))

        # Install event filter to capture clicks and context menu anywhere on the capsule
        self.container.installEventFilter(self)
        for child in self.container.findChildren(QWidget):
            if child is not self.close_btn:
                child.installEventFilter(self)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        """Forward mouse clicks and context menu events from child widgets."""
        if hasattr(self, "close_btn") and watched is self.close_btn:
            if event.type() == QEvent.Type.ContextMenu:
                if isinstance(event, QContextMenuEvent):
                    self.contextMenuEvent(event)
                    return True
            return False

        if event.type() == QEvent.Type.MouseButtonPress:
            if isinstance(event, QMouseEvent) and event.button() == Qt.MouseButton.LeftButton:
                self.toggle_popup()
                return True
        elif event.type() == QEvent.Type.ContextMenu:
            if isinstance(event, QContextMenuEvent):
                self.contextMenuEvent(event)
                return True
        return super().eventFilter(watched, event)

    def _style_bar(self, bar: QProgressBar, percent: float) -> None:
        """Apply adaptive threshold coloring to mini progress bar with tier caching."""
        color = get_threshold_color(percent)
        if bar.property("_last_tier_color") == color:
            return
        bar.setProperty("_last_tier_color", color)
        track = ThemeManager.instance().tokens().inactive
        bar.setStyleSheet(
            f"""
            QProgressBar {{
                border: none;
                border-radius: 2px;
                background: {track};
                max-height: 5px;
            }}
            QProgressBar::chunk {{
                border-radius: 2px;
                background: {color};
            }}
            """
        )

    def retranslate_ui(self) -> None:
        """Update translated strings when application locale changes."""
        self.cpu_tag.setText(tr("CPU"))
        self.mem_tag.setText(tr("RAM"))
        self.setToolTip(tr("System Status (Click for details)"))
        if hasattr(self, "close_btn"):
            self.close_btn.setToolTip(tr("Hide System Monitor"))
        self._apply_visual_metrics()
        self.setAccessibleName(tr("System Status (Click for details)"))
        self.compact_button.setAccessibleName(self.accessibleName())
        self.compact_button.setToolTip(self.accessibleName())
        self.close_btn.setAccessibleName(tr("Hide System Monitor"))
        if self._popup:
            self._popup.retranslate_ui()

    def update_status(self, snap: StatusSnapshot) -> None:
        """Update toolbar status indicators with current system metrics."""
        if not isinstance(snap, StatusSnapshot):
            return

        self._last_snapshot = snap

        # 1. CPU
        cpu_usage = max(0.0, min(100.0, snap.cpu.usage))
        cpu_round = int(round(cpu_usage))
        self.cpu_bar.setValue(cpu_round)
        self.cpu_label.setText(f"{cpu_round}%" if snap.cpu.available else "—")
        self._style_bar(self.cpu_bar, cpu_usage)

        # 2. RAM
        mem_pct = snap.memory.percent
        mem_round = int(round(mem_pct))
        self.mem_bar.setValue(mem_round)
        self.mem_label.setText(f"{mem_round}%" if snap.memory.available else "—")
        self._style_bar(self.mem_bar, mem_pct)

        # 3. Network
        rx_str = format_rate_compact(snap.network.rx_bps)
        tx_str = format_rate_compact(snap.network.tx_bps)
        self.net_label.setText(f"↓{rx_str} ↑{tx_str}" if snap.network.available else "—")

        # Tooltip
        iface = getattr(snap.network, "interface", "") or "en0"
        net_line = (
            safe_tr("Network (%s): ↓%s/s ↑%s/s", iface, rx_str, tx_str)
            if snap.network.available
            else f"{tr('Network')}: —"
        )
        self.setToolTip(
            f"{tr('CPU')}: {cpu_round}% | {tr('RAM')}: {snap.memory.used_gb:.1f}/{snap.memory.total_gb:.1f} GB ({mem_round}%)\n"
            f"{net_line}\n"
            f"{tr('Click for System Details')}"
        )

        # Forward live update to popup if active
        if self._popup is not None and self._popup.isVisible():
            self._popup.update_status(snap)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        """Toggle floating StatusPopup on left click."""
        if event.button() == Qt.MouseButton.LeftButton:
            self.toggle_popup()
            event.accept()
            return
        super().mousePressEvent(event)

    def toggle_popup(self) -> None:
        """Toggle visibility of floating status popover."""
        if self._popup is not None and self._popup.isVisible():
            self._popup.hide()
        else:
            p = self.popup
            if self._last_snapshot:
                p.update_status(self._last_snapshot)
            self._position_popup()
            p.show()
            p.raise_()
            p.activateWindow()

    def _position_popup(self) -> None:
        """Calculate and position floating popup directly below the widget."""
        widget_rect = self.rect()
        bottom_right = self.mapToGlobal(widget_rect.bottomRight())
        bottom_left = self.mapToGlobal(widget_rect.bottomLeft())

        p = self.popup
        popup_w = max(380, p.sizeHint().width())
        popup_h = max(420, p.sizeHint().height())

        screen = self.screen() or QGuiApplication.primaryScreen()
        screen_geo = screen.availableGeometry() if screen else QRect(0, 0, 1920, 1080)

        # Right-align with status widget by default
        x = bottom_right.x() - popup_w
        y = bottom_left.y() + 4

        # Boundary checks
        if x < screen_geo.left() + 8:
            x = screen_geo.left() + 8
        if x + popup_w > screen_geo.right() - 8:
            x = screen_geo.right() - popup_w - 8

        if y + popup_h > screen_geo.bottom() - 8:
            # Shift above widget if overflowing bottom edge
            y = self.mapToGlobal(widget_rect.topLeft()).y() - popup_h - 4

        self._popup.move(x, y)

    def _create_context_menu(self) -> QMenu:
        """Create and populate the right-click context menu."""
        from atbcmder.core.atbsys.bridge import AtbSysBridge

        menu = QMenu(self)
        bridge = AtbSysBridge.instance()

        if bridge.is_status_watching():
            act_toggle = menu.addAction(tr("Pause Monitoring"))
            act_toggle.triggered.connect(bridge.stop_status_watch)
        else:
            act_toggle = menu.addAction(tr("Resume Monitoring"))
            interval = bridge.get_status_interval()
            act_toggle.triggered.connect(lambda: bridge.start_status_watch(interval))

        interval_menu = menu.addMenu(tr("Refresh Interval"))
        current_interval = bridge.get_status_interval()
        for sec in [1, 2, 5]:
            label = tr("%1 Second").replace("%1", str(sec)) if sec == 1 else tr("%1 Seconds").replace("%1", str(sec))
            act_sec = interval_menu.addAction(label)
            act_sec.setCheckable(True)
            act_sec.setChecked(current_interval == sec)
            act_sec.triggered.connect(lambda checked=False, s=sec: bridge.start_status_watch(s))

        menu.addSeparator()
        act_details = menu.addAction(tr("Open Detailed Monitor..."))
        act_details.triggered.connect(self.open_full_requested.emit)

        menu.addSeparator()
        act_hide = menu.addAction(tr("Hide System Monitor"))
        act_hide.triggered.connect(self._on_hide_clicked)

        return menu

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        """Provide options to pause/resume monitoring, set refresh interval, and hide widget."""
        menu = self._create_context_menu()
        try:
            menu.exec(event.globalPos())
            event.accept()
        finally:
            menu.deleteLater()

    def hide_popup(self) -> None:
        """Close companion floating status popup if currently open."""
        if self._popup is not None and self._popup.isVisible():
            self._popup.close()

    def _on_hide_clicked(self) -> None:
        self.hide_popup()
        self.hide()
        self.hide_requested.emit()

    def closeEvent(self, event: QCloseEvent) -> None:
        """Close companion popup when status bar widget is closed."""
        if self._popup:
            self._popup.close()
        super().closeEvent(event)

