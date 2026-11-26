"""Theme manager for handling application styles and QSS."""
from __future__ import annotations

import logging
from pathlib import Path
from PySide6.QtCore import QObject, Signal, Qt, QEvent
from PySide6.QtWidgets import QApplication, QLabel
from PySide6.QtGui import QPalette, QColor

from .theme_tokens import AppearanceState, ThemeTokens, resolve_tokens
from .theme_styles import build_stylish_qss, build_palette

STYLISH_LIGHT_QSS = build_stylish_qss(resolve_tokens(AppearanceState()))
STYLISH_DARK_QSS = build_stylish_qss(resolve_tokens(AppearanceState(dark=True)))
STYLISH_QSS = STYLISH_LIGHT_QSS
from ..platform.appearance import AppearanceProvider

logger = logging.getLogger(__name__)

_ICONS_DIR = Path(__file__).parent.parent / "resources" / "icons"
_CHEVRON_DOWN_SVG = (_ICONS_DIR / "chevron_down.svg").as_posix()
_CHEVRON_DOWN_HOVER_SVG = (_ICONS_DIR / "chevron_down_hover.svg").as_posix()
_CHEVRON_DOWN_DARK_SVG = (_ICONS_DIR / "chevron_down_dark.svg").as_posix()
_CHEVRON_DOWN_DARK_HOVER_SVG = (_ICONS_DIR / "chevron_down_dark_hover.svg").as_posix()
_CHEVRON_UP_SVG = (_ICONS_DIR / "chevron_up.svg").as_posix()
_CHEVRON_UP_HOVER_SVG = (_ICONS_DIR / "chevron_up_hover.svg").as_posix()
_CHEVRON_UP_DARK_SVG = (_ICONS_DIR / "chevron_up_dark.svg").as_posix()
_CHEVRON_UP_DARK_HOVER_SVG = (_ICONS_DIR / "chevron_up_dark_hover.svg").as_posix()


def create_dark_palette() -> QPalette:
    """Create a native macOS dark mode QPalette for Fusion style."""
    palette = QPalette()
    # Base backgrounds & text - macOS Native Dark Depth Palette
    palette.setColor(QPalette.ColorRole.Window, QColor("#1C1C1E"))
    palette.setColor(QPalette.ColorRole.WindowText, QColor("#F5F5F7"))
    palette.setColor(QPalette.ColorRole.Base, QColor("#1E1E1E"))
    palette.setColor(QPalette.ColorRole.AlternateBase, QColor("#242426"))
    palette.setColor(QPalette.ColorRole.ToolTipBase, QColor("#2C2C2E"))
    palette.setColor(QPalette.ColorRole.ToolTipText, QColor("#F5F5F7"))
    palette.setColor(QPalette.ColorRole.Text, QColor("#F5F5F7"))
    palette.setColor(QPalette.ColorRole.Button, QColor("#2C2C2E"))
    palette.setColor(QPalette.ColorRole.ButtonText, QColor("#F5F5F7"))
    palette.setColor(QPalette.ColorRole.BrightText, QColor("#FFFFFF"))
    palette.setColor(QPalette.ColorRole.Link, QColor("#0A84FF"))
    palette.setColor(QPalette.ColorRole.Highlight, QColor("#0A84FF"))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor("#FFFFFF"))

    # Disabled states
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.WindowText, QColor("#636366"))
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text, QColor("#636366"))
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText, QColor("#636366"))
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Highlight, QColor("#3A3A3C"))
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.HighlightedText, QColor("#636366"))
    return palette


def create_light_palette() -> QPalette:
    """Create a native macOS light mode QPalette for Fusion style."""
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, QColor("#F2F5F9"))
    palette.setColor(QPalette.ColorRole.WindowText, QColor("#1D1D1F"))
    palette.setColor(QPalette.ColorRole.Base, QColor("#FFFFFF"))
    palette.setColor(QPalette.ColorRole.AlternateBase, QColor("#F7FAFE"))
    palette.setColor(QPalette.ColorRole.ToolTipBase, QColor("#FFFFFF"))
    palette.setColor(QPalette.ColorRole.ToolTipText, QColor("#1D1D1F"))
    palette.setColor(QPalette.ColorRole.Text, QColor("#1D1D1F"))
    palette.setColor(QPalette.ColorRole.Button, QColor("#F5F8FC"))
    palette.setColor(QPalette.ColorRole.ButtonText, QColor("#1D1D1F"))
    palette.setColor(QPalette.ColorRole.BrightText, QColor("#FFFFFF"))
    palette.setColor(QPalette.ColorRole.Link, QColor("#007AFF"))
    palette.setColor(QPalette.ColorRole.Highlight, QColor("#007AFF"))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor("#FFFFFF"))

    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.WindowText, QColor("#A0AEC0"))
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text, QColor("#A0AEC0"))
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText, QColor("#A0AEC0"))
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Highlight, QColor("#DCEBFC"))
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.HighlightedText, QColor("#A0AEC0"))
    return palette






_CLASSIC_TEMPLATE = """
QTabWidget::tab-bar { alignment: left; }
QTabWidget::pane {
    border: none;
    top: 0px;
}
QTabBar {
    background: #F0F0F3;
    qproperty-drawBase: 0;
    border: none;
}
QTabBar::tab, QTabBar::tab:top, QTabBar::tab:top:first, QTabBar::tab:top:only-one {
    background: rgba(0, 0, 0, 0.03);
    color: #6E6E73;
    border: 1px solid #D1D1D6;
    border-radius: 6px;
    height: 26px;
    min-height: 26px;
    max-height: 26px;
    padding: 0 22px 0 8px;
    margin: 0px 3px 0px 0px;
    min-width: 60px;
    max-width: 220px;
}
QTabBar::tab:selected, QTabBar::tab:top:selected {
    background: #FFFFFF;
    color: #1D1D1F;
    font-weight: 600;
    border: 1px solid #B0B0B6;
    border-radius: 6px;
}
QTabBar::tab:hover:!selected, QTabBar::tab:top:hover:!selected {
    background: rgba(0, 0, 0, 0.06);
    border-color: #A0A0A6;
    color: #1D1D1F;
}
/* DriveComboBox and TabBar unified height: 28px; */
QComboBox#DriveComboBox {
    border: 1px solid rgba(0, 0, 0, 0.15);
    border-radius: 6px;
    height: 20px;
    min-height: 20px;
    max-height: 20px;
    padding: 3px 24px 3px 10px;
    margin-right: 8px;
    background: #FFFFFF;
    color: #1D1D1F;
}
QComboBox#DriveComboBox:hover {
    background: rgba(0, 0, 0, 0.05);
    border-color: #007AFF;
}
QComboBox#DriveComboBox:focus {
    border: 2px solid #007AFF;
    padding: 2px 23px 2px 9px;
}
#DriveCornerContainer {
    background: transparent;
    border: none;
}
#DriveContainer {
    border: none;
    padding-bottom: 2px;
    margin-bottom: 0px;
}
#DriveContainer QToolButton {
    border: none;
    background: transparent;
    border-radius: 5px;
    padding: 2px;
}
#DriveContainer QToolButton:hover {
    background: rgba(0, 0, 0, 0.05);
}
#DriveContainer QToolButton:pressed {
    background: rgba(0, 0, 0, 0.10);
}
#ToolbarOverflowButton {
    border: 1px solid transparent;
    background: transparent;
    border-radius: 5px;
    padding: 2px 6px;
    font-weight: 600;
}
#ToolbarOverflowButton:hover {
    background: rgba(0, 0, 0, 0.05);
}
#ToolbarOverflowButton:pressed {
    background: rgba(0, 0, 0, 0.10);
}
#ToolbarOverflowButton:focus {
    border: 1px solid #007AFF;
}
#ToolbarOverflowButton::menu-indicator {
    image: none;
    width: 0px;
}
#StatusContainer {
    border-top: 1px solid #D0D0D4;
    padding-top: 2px;
}
#StatusContainer[activePanel="true"] {
    border-top: 2px solid #007AFF;
    padding-top: 2px;
}
FilePanel[activePanel="true"] QTabBar::tab:selected {
    border: 1px solid #007AFF;
    color: #007AFF;
}
QComboBox::drop-down {
    border: none;
    background: transparent;
}
QComboBox::down-arrow {
    image: url("__CHEVRON_DOWN_SVG__");
    width: 10px;
    height: 10px;
    margin-right: 6px;
}
/* QToolTip - macOS native light capsule pill style */
QToolTip {
    background-color: #FFFFFF;
    color: #1D1D1F;
    border: 1px solid rgba(0, 0, 0, 0.15);
    border-radius: 12px;
    padding: 4px 12px;
    qproperty-alignment: AlignCenter;
    qproperty-margin: 0;
    font-family: "SF Pro Text", "PingFang SC", "Helvetica Neue", sans-serif;
    font-size: 13px;
    font-weight: 500;
}
"""

_DARK_EXTRA_TEMPLATE = """
QTabWidget::tab-bar { alignment: left; }
QTabWidget::pane {
    border: none;
    top: 0px;
}
QTabBar {
    background: #1C1C1E;
    qproperty-drawBase: 0;
    border: none;
}
QTabBar::tab, QTabBar::tab:top, QTabBar::tab:top:first, QTabBar::tab:top:only-one {
    background: rgba(255, 255, 255, 0.04);
    color: #8E8E93;
    border: 1px solid #3A3A3C;
    border-radius: 6px;
    height: 26px;
    min-height: 26px;
    max-height: 26px;
    padding: 0 22px 0 8px;
    margin: 0px 3px 0px 0px;
    min-width: 60px;
    max-width: 220px;
}
QTabBar::tab:selected, QTabBar::tab:top:selected {
    background: #2C2C2E;
    color: #F5F5F7;
    font-weight: 600;
    border: 1px solid #545458;
    border-radius: 6px;
}
QTabBar::tab:hover:!selected, QTabBar::tab:top:hover:!selected {
    background: rgba(255, 255, 255, 0.08);
    border-color: #636366;
    color: #FFFFFF;
}
/* DriveComboBox and TabBar unified height: 28px; */
QComboBox#DriveComboBox {
    border: 1px solid rgba(255, 255, 255, 0.16);
    border-radius: 6px;
    height: 20px;
    min-height: 20px;
    max-height: 20px;
    padding: 3px 24px 3px 10px;
    margin-right: 8px;
    background: #2C2C2E;
    color: #F5F5F7;
}
QComboBox#DriveComboBox:hover {
    background: rgba(255, 255, 255, 0.08);
    border-color: #0A84FF;
}
QComboBox#DriveComboBox:focus {
    border: 2px solid #0A84FF;
    padding: 2px 23px 2px 9px;
}
#DriveCornerContainer {
    background: transparent;
    border: none;
}
#DriveContainer {
    border: none;
    padding-bottom: 2px;
    margin-bottom: 0px;
}
#DriveContainer QToolButton {
    border: none;
    background: transparent;
    border-radius: 5px;
    padding: 2px;
}
#DriveContainer QToolButton:hover {
    background: rgba(255, 255, 255, 0.08);
}
#DriveContainer QToolButton:pressed {
    background: rgba(255, 255, 255, 0.14);
}
#ToolbarOverflowButton {
    border: 1px solid transparent;
    background: transparent;
    border-radius: 5px;
    padding: 2px 6px;
    font-weight: 600;
}
#ToolbarOverflowButton:hover {
    background: rgba(255, 255, 255, 0.08);
}
#ToolbarOverflowButton:pressed {
    background: rgba(255, 255, 255, 0.14);
}
#ToolbarOverflowButton:focus {
    border: 1px solid #007AFF;
}
#ToolbarOverflowButton::menu-indicator {
    image: none;
    width: 0px;
}
#StatusContainer {
    border-top: 1px solid #3A3A3C;
    padding-top: 2px;
}
#StatusContainer[activePanel="true"] {
    border-top: 2px solid #0A84FF;
    padding-top: 2px;
}
FilePanel[activePanel="true"] QTabBar::tab:selected {
    border: 1px solid #0A84FF;
    color: #0A84FF;
}
QComboBox::drop-down {
    border: none;
    background: transparent;
}
QComboBox::down-arrow {
    image: url("__CHEVRON_DOWN_DARK_SVG__");
    width: 10px;
    height: 10px;
    margin-right: 6px;
}
/* QToolTip - macOS native dark capsule pill style */
QToolTip {
    background-color: #2C2C2E;
    color: #F5F5F7;
    border: 1px solid rgba(255, 255, 255, 0.16);
    border-radius: 12px;
    padding: 4px 12px;
    qproperty-alignment: AlignCenter;
    qproperty-margin: 0;
    font-family: "SF Pro Text", "PingFang SC", "Helvetica Neue", sans-serif;
    font-size: 13px;
    font-weight: 500;
}
"""

_LIGHT_EXTRA_TEMPLATE = """
QTabWidget::tab-bar { alignment: left; }
QTabWidget::pane {
    border: none;
    top: 0px;
}
QTabBar {
    background: #F0F0F3;
    qproperty-drawBase: 0;
    border: none;
}
QTabBar::tab, QTabBar::tab:top, QTabBar::tab:top:first, QTabBar::tab:top:only-one {
    background: rgba(0, 0, 0, 0.03);
    color: #6E6E73;
    border: 1px solid #D1D1D6;
    border-radius: 6px;
    height: 26px;
    min-height: 26px;
    max-height: 26px;
    padding: 0 22px 0 8px;
    margin: 0px 3px 0px 0px;
    min-width: 60px;
    max-width: 220px;
}
QTabBar::tab:selected, QTabBar::tab:top:selected {
    background: #FFFFFF;
    color: #1D1D1F;
    font-weight: 600;
    border: 1px solid #B0B0B6;
    border-radius: 6px;
}
QTabBar::tab:hover:!selected, QTabBar::tab:top:hover:!selected {
    background: rgba(0, 0, 0, 0.06);
    border-color: #A0A0A6;
    color: #1D1D1F;
}
/* DriveComboBox and TabBar unified height: 28px; */
QComboBox#DriveComboBox {
    border: 1px solid rgba(0, 0, 0, 0.15);
    border-radius: 6px;
    height: 20px;
    min-height: 20px;
    max-height: 20px;
    padding: 3px 24px 3px 10px;
    margin-right: 8px;
    background: #FFFFFF;
    color: #1D1D1F;
}
QComboBox#DriveComboBox:hover {
    background: rgba(0, 0, 0, 0.05);
    border-color: #007AFF;
}
QComboBox#DriveComboBox:focus {
    border: 2px solid #007AFF;
    padding: 2px 23px 2px 9px;
}
#DriveCornerContainer {
    background: transparent;
    border: none;
}
#DriveContainer {
    border: none;
    padding-bottom: 2px;
    margin-bottom: 0px;
}
#DriveContainer QToolButton {
    border: none;
    background: transparent;
    border-radius: 5px;
    padding: 2px;
}
#DriveContainer QToolButton:hover {
    background: rgba(0, 0, 0, 0.05);
}
#DriveContainer QToolButton:pressed {
    background: rgba(0, 0, 0, 0.10);
}
#ToolbarOverflowButton {
    border: 1px solid transparent;
    background: transparent;
    border-radius: 5px;
    padding: 2px 6px;
    font-weight: 600;
}
#ToolbarOverflowButton:hover {
    background: rgba(0, 0, 0, 0.05);
}
#ToolbarOverflowButton:pressed {
    background: rgba(0, 0, 0, 0.10);
}
#ToolbarOverflowButton:focus {
    border: 1px solid #007AFF;
}
#ToolbarOverflowButton::menu-indicator {
    image: none;
    width: 0px;
}
#StatusContainer {
    border-top: 1px solid #D0D0D4;
    padding-top: 2px;
}
#StatusContainer[activePanel="true"] {
    border-top: 2px solid #007AFF;
    padding-top: 2px;
}
FilePanel[activePanel="true"] QTabBar::tab:selected {
    border: 1px solid #007AFF;
    color: #007AFF;
}
QComboBox::drop-down {
    border: none;
    background: transparent;
}
QComboBox::down-arrow {
    image: url("__CHEVRON_DOWN_SVG__");
    width: 10px;
    height: 10px;
    margin-right: 6px;
}
/* QToolTip - macOS native light capsule pill style */
QToolTip {
    background-color: #FFFFFF;
    color: #1D1D1F;
    border: 1px solid rgba(0, 0, 0, 0.15);
    border-radius: 12px;
    padding: 4px 12px;
    qproperty-alignment: AlignCenter;
    qproperty-margin: 0;
    font-family: "SF Pro Text", "PingFang SC", "Helvetica Neue", sans-serif;
    font-size: 13px;
    font-weight: 500;
}
"""




CLASSIC_QSS = _CLASSIC_TEMPLATE.replace("__CHEVRON_DOWN_SVG__", _CHEVRON_DOWN_SVG)

DARK_EXTRA_QSS = _DARK_EXTRA_TEMPLATE.replace("__CHEVRON_DOWN_DARK_SVG__", _CHEVRON_DOWN_DARK_SVG)

LIGHT_EXTRA_QSS = _LIGHT_EXTRA_TEMPLATE.replace("__CHEVRON_DOWN_SVG__", _CHEVRON_DOWN_SVG)


class ThemeManager(QObject):
    """Singleton manager for applying application themes."""
    theme_changed = Signal(str)
    _instance: ThemeManager | None = None

    def __init__(self, appearance_provider: AppearanceProvider | None = None) -> None:
        super().__init__()
        self._current_theme = "stylish"
        self._connected_hints = False
        self._tooltip_filter_installed = False
        self._appearance_provider = appearance_provider or AppearanceProvider(self)
        self._appearance = self._appearance_provider.read()
        self._tokens = resolve_tokens(self._appearance)
        self._appearance_provider.changed.connect(self._appearance_changed)

    def tokens(self) -> ThemeTokens:
        return self._tokens

    def appearance(self) -> AppearanceState:
        return self._appearance

    def _appearance_changed(self, state: AppearanceState) -> None:
        self._appearance = state
        self.refresh()

    def refresh(self) -> None:
        if self._current_theme == "stylish":
            self.apply("stylish")

    def _setup_tooltip_filter(self) -> None:
        if self._tooltip_filter_installed:
            return
        app = QApplication.instance()
        if app is not None:
            app.installEventFilter(self)
            self._tooltip_filter_installed = True

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.Show:
            if isinstance(obj, QLabel) and (obj.windowFlags() & Qt.WindowType.ToolTip):
                obj.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, not self._appearance.reduce_transparency)
        elif event.type() == QEvent.Type.ToolTip:
            from PySide6.QtWidgets import QWidget, QAbstractItemView, QHeaderView, QToolTip
            from PySide6.QtGui import QFontMetrics
            from PySide6.QtCore import QPoint, QRect
            if (isinstance(obj, QWidget)
                    and not isinstance(obj, (QAbstractItemView, QHeaderView))
                    and not (obj.parentWidget() and isinstance(obj.parentWidget(), (QAbstractItemView, QHeaderView)))):
                tip_text = obj.toolTip()
                if tip_text:
                    from atbcmder.utils.shortcut_formatter import enhance_tooltip_with_dual_shortcuts
                    tip_text = enhance_tooltip_with_dual_shortcuts(tip_text)
                    g_rect = QRect(obj.mapToGlobal(QPoint(0, 0)), obj.size())
                    font = QToolTip.font()
                    fm = QFontMetrics(font)
                    lines = tip_text.splitlines() or [tip_text]
                    tw = max(fm.horizontalAdvance(line) for line in lines) + 28
                    target_x = g_rect.center().x() - tw // 2 - 21
                    target_y = g_rect.bottom() + 4
                    screen = obj.screen() if hasattr(obj, "screen") and obj.screen() else QApplication.primaryScreen()
                    if screen:
                        avail = screen.availableGeometry()
                        min_x = avail.left() + 4 - 21
                        max_x = avail.right() - 4 - tw - 21
                        target_x = max(min_x, min(target_x, max_x))
                        if target_y + 35 > avail.bottom():
                            target_y = max(avail.top() + 4, g_rect.top() - 32)
                    QToolTip.showText(QPoint(target_x, target_y), tip_text, obj, obj.rect())
                    app = QApplication.instance()
                    if app is not None:
                        for w in app.allWidgets():
                            if isinstance(w, QLabel) and (w.windowFlags() & Qt.WindowType.ToolTip):
                                obj_trans = not self._appearance.reduce_transparency
                                if w.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground) != obj_trans:
                                    w.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, obj_trans)
                    return True
        return super().eventFilter(obj, event)

    @classmethod
    def instance(cls) -> ThemeManager:
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def get_theme(self) -> str:
        return self._current_theme

    @staticmethod
    def is_system_dark() -> bool:
        """Check if the operating system is currently in dark mode."""
        app = QApplication.instance()
        if app is not None:
            hints = app.styleHints()
            if hasattr(hints, "colorScheme"):
                return hints.colorScheme() == Qt.ColorScheme.Dark
            palette = app.palette()
            return palette.color(QPalette.ColorRole.Window).lightness() < 128
        return False

    def is_dark(self) -> bool:
        """Return True if the current applied appearance should use dark mode styling."""
        if self._current_theme == "dark":
            return True
        if self._current_theme == "stylish":
            return self._appearance.dark
        return False

    def _setup_system_scheme_listener(self) -> None:
        if self._connected_hints:
            return
        self._appearance_provider.start()
        self._connected_hints = True

    def _on_system_color_scheme_changed(self, *args, **kwargs) -> None:
        if self._current_theme == "stylish":
            logger.info("System appearance changed, refreshing stylish theme (is_dark=%s)", self.is_dark())
            self.apply("stylish")

    def apply(self, theme: str) -> None:
        """Apply one of the existing themes, resolving default styles at runtime."""
        app = QApplication.instance()
        theme = theme or "stylish"
        if theme not in ("stylish", "classic", "dark", "light"):
            logger.warning("Unrecognized theme %r; falling back to stylish", theme)
            theme = "stylish"
        self._current_theme = theme
        self._appearance = self._appearance_provider.read()
        if theme == "stylish":
            self._tokens = resolve_tokens(self._appearance)
        else:
            self._tokens = resolve_tokens(AppearanceState(dark=theme == "dark"), stylish=False)
        if app is not None:
            self._setup_tooltip_filter()
            for w in app.allWidgets():
                if isinstance(w, QLabel) and (w.windowFlags() & Qt.WindowType.ToolTip):
                    obj_trans = not self._appearance.reduce_transparency
                    if w.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground) != obj_trans:
                        w.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, obj_trans)
            from ..utils.qmessagebox_patch import UnifiedDialogButtonStyle, apply_unified_button_style
            if theme == "classic":
                app.setStyle(UnifiedDialogButtonStyle("Fusion"))
                app.setPalette(app.style().standardPalette())
                app.setStyleSheet(CLASSIC_QSS)
            elif theme in ("dark", "light"):
                try:
                    import qdarktheme
                    qdarktheme.setup_theme(theme, additional_qss=DARK_EXTRA_QSS if theme == "dark" else LIGHT_EXTRA_QSS)
                    apply_unified_button_style(app)
                except ImportError:
                    logger.warning("qdarktheme unavailable; falling back to stylish")
                    self._current_theme = "stylish"
                    self._tokens = resolve_tokens(self._appearance)
            if self._current_theme == "stylish":
                from .config import Config
                self._setup_system_scheme_listener()
                app.setStyle(UnifiedDialogButtonStyle("Fusion"))
                app.setPalette(build_palette(self._tokens))
                size = int(Config().get("ui", "font_size", default=14))
                app.setStyleSheet(build_stylish_qss(self._tokens, font_size=size))
            apply_unified_button_style(app)
            from ..ui.utils import invalidate_icon_cache
            invalidate_icon_cache()
        self.theme_changed.emit(self._current_theme)
