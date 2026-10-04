"""Interactive Rich Tooltip component with clickable links and hover grace periods."""
from __future__ import annotations

import weakref
from typing import Optional, Union

import shiboken6
from PySide6.QtCore import QEvent, QObject, QPoint, QRect, QTimer, QUrl, Qt
from PySide6.QtGui import QCursor, QDesktopServices, QGuiApplication, QPainter, QPaintEvent, QPalette
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QStyle,
    QStyleOption,
    QVBoxLayout,
    QWidget,
)

from atbcmder.core.i18n import tr
from atbcmder.ui.tooltip_registry import TooltipData, get_tooltip_data


class InteractiveToolTip(QFrame):
    """Floating card tooltip displaying title, shortcut badge, description, and doc link."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(
            parent,
            Qt.WindowType.ToolTip
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.NoDropShadowWindowHint,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setMouseTracking(True)
        self._doc_url: str = ""

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(6)

        # Header: Title + Shortcut Badge
        header_layout = QHBoxLayout()
        header_layout.setContentsMargins(0, 0, 0, 0)
        header_layout.setSpacing(8)

        self.title_label = QLabel(self)
        header_layout.addWidget(self.title_label)

        header_layout.addStretch()

        self.shortcut_badge = QLabel(self)
        header_layout.addWidget(self.shortcut_badge)
        layout.addLayout(header_layout)

        # Description
        self.desc_label = QLabel(self)
        self.desc_label.setWordWrap(True)
        self.desc_label.setMaximumWidth(280)
        layout.addWidget(self.desc_label)

        # Footer Link
        self.link_label = QLabel(self)
        self.link_label.setOpenExternalLinks(False)
        self.link_label.linkActivated.connect(self._on_link_activated)
        layout.addWidget(self.link_label)

        self.apply_theme()

    def paintEvent(self, event: QPaintEvent) -> None:
        opt = QStyleOption()
        opt.initFrom(self)
        painter = QPainter(self)
        self.style().drawPrimitive(QStyle.PrimitiveElement.PE_Widget, opt, painter, self)

    def apply_theme(self) -> None:
        """Apply dynamic light or dark styling matching application palette with 80% opacity."""
        is_dark = True
        app = QApplication.instance()
        if app is not None:
            bg_color = app.palette().color(QPalette.ColorRole.Window)
            lum = 0.299 * bg_color.red() + 0.587 * bg_color.green() + 0.114 * bg_color.blue()
            is_dark = lum < 128

        if is_dark:
            self.setStyleSheet("""
                InteractiveToolTip {
                    background-color: rgba(30, 30, 32, 0.80);
                    border: 1px solid rgba(255, 255, 255, 0.18);
                    border-radius: 8px;
                }
                QLabel { color: #F2F2F7; }
            """)
            self.title_label.setStyleSheet("font-weight: 600; font-size: 13px; color: #FFFFFF;")
            self.shortcut_badge.setStyleSheet("""
                background-color: rgba(255, 255, 255, 0.12);
                border: 1px solid rgba(255, 255, 255, 0.20);
                border-radius: 4px;
                padding: 2px 5px;
                font-size: 11px;
                font-family: Menlo, Monaco, monospace;
                color: #E5E5EA;
            """)
            self.desc_label.setStyleSheet("font-size: 12px; line-height: 1.4; color: #D1D1D6;")
            self.link_label.setStyleSheet("font-size: 11px; color: #0A84FF;")
        else:
            self.setStyleSheet("""
                InteractiveToolTip {
                    background-color: rgba(250, 250, 252, 0.80);
                    border: 1px solid rgba(0, 0, 0, 0.15);
                    border-radius: 8px;
                }
                QLabel { color: #1C1C1E; }
            """)
            self.title_label.setStyleSheet("font-weight: 600; font-size: 13px; color: #1C1C1E;")
            self.shortcut_badge.setStyleSheet("""
                background-color: rgba(0, 0, 0, 0.06);
                border: 1px solid rgba(0, 0, 0, 0.12);
                border-radius: 4px;
                padding: 2px 5px;
                font-size: 11px;
                font-family: Menlo, Monaco, monospace;
                color: #3A3A3C;
            """)
            self.desc_label.setStyleSheet("font-size: 12px; line-height: 1.4; color: #3A3A3C;")
            self.link_label.setStyleSheet("font-size: 11px; color: #007AFF;")

    def set_data(self, data: TooltipData) -> None:
        self._doc_url = data.doc_url
        self.apply_theme()
        self.title_label.setText(data.title)
        if data.shortcut:
            self.shortcut_badge.setText(data.shortcut)
            self.shortcut_badge.setVisible(True)
        else:
            self.shortcut_badge.setVisible(False)

        self.desc_label.setText(data.description)
        if data.doc_url:
            learn_more = tr("Learn more ↗")
            is_dark = True
            app = QApplication.instance()
            if app is not None:
                bg = app.palette().color(QPalette.ColorRole.Window)
                is_dark = (0.299 * bg.red() + 0.587 * bg.green() + 0.114 * bg.blue()) < 128
            link_color = "#0A84FF" if is_dark else "#007AFF"
            self.link_label.setText(f'<a href="{data.doc_url}" style="color: {link_color}; text-decoration: none;">{learn_more}</a>')
            self.link_label.setVisible(True)
        else:
            self.link_label.setVisible(False)
        self.adjustSize()

    def _on_link_activated(self, link: str) -> None:
        RichToolTipManager.instance().hide_tooltip()
        QDesktopServices.openUrl(QUrl(link))


class RichToolTipManager(QObject):
    """Singleton managing rich tooltip hover tracking, delay, and grace periods."""

    _instance: Optional[RichToolTipManager] = None

    @classmethod
    def instance(cls) -> RichToolTipManager:
        if cls._instance is None:
            cls._instance = RichToolTipManager()
        return cls._instance

    def __init__(self) -> None:
        super().__init__()
        self._tooltip_widget: Optional[InteractiveToolTip] = None
        self._current_target: Optional[weakref.ReferenceType[QWidget]] = None
        self._pending_target: Optional[weakref.ReferenceType[QWidget]] = None
        self._pending_data: Optional[TooltipData] = None

        self._show_timer = QTimer(self)
        self._show_timer.setSingleShot(True)
        self._show_timer.setInterval(400)
        self._show_timer.timeout.connect(self._do_show_tooltip)

        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.setInterval(250)
        self._hide_timer.timeout.connect(self.hide_tooltip)

        self._auto_hide_timer = QTimer(self)
        self._auto_hide_timer.setSingleShot(True)
        self._auto_hide_timer.setInterval(8000)
        self._auto_hide_timer.timeout.connect(self.hide_tooltip)

    def _get_valid_widget(self, ref: Optional[weakref.ReferenceType[QWidget]]) -> Optional[QWidget]:
        if ref is None:
            return None
        w = ref()
        if w is not None and shiboken6.isValid(w):
            return w
        return None

    def get_widget(self) -> InteractiveToolTip:
        if self._tooltip_widget is None or not shiboken6.isValid(self._tooltip_widget):
            self._tooltip_widget = InteractiveToolTip()
            self._tooltip_widget.installEventFilter(self)
        return self._tooltip_widget

    def show_for_widget(self, widget: QWidget, data: TooltipData) -> None:
        self._pending_target = weakref.ref(widget)
        self._pending_data = data
        self._hide_timer.stop()
        self._show_timer.start()

    def hide_tooltip(self) -> None:
        self._show_timer.stop()
        self._hide_timer.stop()
        self._auto_hide_timer.stop()
        app = QApplication.instance()
        if app is not None:
            app.removeEventFilter(self)
        if (
            self._tooltip_widget is not None
            and shiboken6.isValid(self._tooltip_widget)
            and self._tooltip_widget.isVisible()
        ):
            self._tooltip_widget.hide()
        self._current_target = None
        self._pending_target = None

    def _do_show_tooltip(self) -> None:
        widget = self._get_valid_widget(self._pending_target)
        if widget is None or not widget.isVisible() or self._pending_data is None:
            return

        tip = self.get_widget()
        tip.set_data(self._pending_data)
        self._current_target = self._pending_target

        # Screen boundary calculation
        pos = widget.mapToGlobal(QPoint(0, widget.height() + 4))
        screen = QGuiApplication.screenAt(pos) or QGuiApplication.primaryScreen()
        if screen:
            screen_geo = screen.availableGeometry()
            # If overflowing bottom, show above widget
            if pos.y() + tip.height() > screen_geo.bottom():
                pos.setY(widget.mapToGlobal(QPoint(0, 0)).y() - tip.height() - 4)
            if pos.y() < screen_geo.top():
                pos.setY(screen_geo.top() + 4)
            # If overflowing right, shift left
            if pos.x() + tip.width() > screen_geo.right():
                pos.setX(screen_geo.right() - tip.width() - 8)
            if pos.x() < screen_geo.left():
                pos.setX(screen_geo.left() + 8)

        tip.move(pos)
        tip.show()
        app = QApplication.instance()
        if app is not None:
            app.removeEventFilter(self)
            app.installEventFilter(self)
        self._auto_hide_timer.start()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() in (QEvent.Type.KeyPress, QEvent.Type.WindowDeactivate):
            if (
                self._tooltip_widget is not None
                and shiboken6.isValid(self._tooltip_widget)
                and self._tooltip_widget.isVisible()
            ):
                self.hide_tooltip()
            return False

        if event.type() == QEvent.Type.MouseButtonPress:
            self.hide_tooltip()
            return False

        tip = self._tooltip_widget
        if tip is not None and shiboken6.isValid(tip) and watched == tip:
            if event.type() == QEvent.Type.Enter:
                self._hide_timer.stop()
                self._auto_hide_timer.stop()
            elif event.type() == QEvent.Type.Leave:
                self._hide_timer.start()
            return False

        if isinstance(watched, QWidget):
            if event.type() == QEvent.Type.ToolTip:
                # Suppress native tooltip for widgets that have rich tooltip attached
                if getattr(watched, "_rich_tooltip_data", None):
                    return True
            elif event.type() == QEvent.Type.Enter:
                data = getattr(watched, "_rich_tooltip_data", None)
                if data:
                    self.show_for_widget(watched, data)
            elif event.type() == QEvent.Type.Leave:
                self._show_timer.stop()
                self._hide_timer.start()
            elif event.type() == QEvent.Type.MouseButtonPress:
                self.hide_tooltip()

        return False


def attach_rich_tooltip(target: QWidget, key_or_data: Union[str, TooltipData]) -> None:
    """Attach rich tooltip data and install event filter on target widget."""
    if isinstance(key_or_data, str):
        data = get_tooltip_data(key_or_data)
    else:
        data = key_or_data

    if not data:
        return

    setattr(target, "_rich_tooltip_data", data)
    target.setToolTip(f"{data.title} ({data.shortcut})\n{data.description}" if data.shortcut else f"{data.title}\n{data.description}")
    mgr = RichToolTipManager.instance()
    target.removeEventFilter(mgr)
    target.installEventFilter(mgr)


def update_rich_tooltip(target: QWidget, key_or_data: Union[str, TooltipData]) -> None:
    """Update tooltip content on target widget (e.g. on retranslation)."""
    attach_rich_tooltip(target, key_or_data)


def hide_rich_tooltip() -> None:
    """Explicitly hide any active rich tooltip."""
    RichToolTipManager.instance().hide_tooltip()
