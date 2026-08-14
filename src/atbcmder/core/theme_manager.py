"""Theme manager for handling application styles and QSS."""
from __future__ import annotations

import logging
from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication

logger = logging.getLogger(__name__)

STYLISH_QSS = """
/* QTabWidget & QTabBar - macOS Finder / Chrome style tabs */
QTabWidget::tab-bar {
    alignment: left;
}
QTabWidget::pane {
    border: 1px solid #D0D0D0;
    border-radius: 6px;
    top: -1px;
    background: transparent;
}
QTabBar {
    background: transparent;
    qproperty-drawBase: 0;
}
QTabBar::tab {
    background: #E8E8EC;
    color: #4A4A4A;
    border: 1px solid #C8C8CC;
    border-bottom: 1px solid #D0D0D0;
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
    min-width: 80px;
    max-width: 220px;
    height: 24px;
    padding: 2px 14px 2px 10px;
    margin-right: 2px;
    font-size: 12px;
}
QTabBar::tab:selected {
    background: #FFFFFF;
    color: #000000;
    font-weight: 600;
    border-bottom: 1px solid #FFFFFF;
}
QTabBar::tab:hover:!selected {
    background: #DFDFE3;
}
QTabBar::close-button {
    subcontrol-position: right;
    subcontrol-origin: padding;
    right: 8px;
}

/* QMenu - macOS Finder Inspector style */
QMenu {
    background-color: #FFFFFF;
    border: 1px solid #D0D0D0;
    border-radius: 8px;
    padding: 4px 0px;
    font-family: -apple-system, "SF Pro Text", "Helvetica Neue", sans-serif;
    font-size: 13px;
}
QMenu::item {
    height: 22px;
    padding: 2px 20px 2px 28px;
    color: #1A1A1A;
    border-radius: 4px;
    margin: 1px 4px;
}
QMenu::item:selected {
    background-color: #007AFF;
    color: #FFFFFF;
}
QMenu::item:disabled {
    color: #A0A0A0;
}
QMenu::separator {
    height: 1px;
    background-color: #E0E0E0;
    margin: 4px 10px;
}

/* QLineEdit path bar & input fields */
QLineEdit {
    border: 1px solid #C8C8C8;
    border-radius: 6px;
    padding: 3px 8px;
    background: #FAFAFA;
    selection-background-color: #007AFF;
}
QLineEdit:focus {
    border-color: #007AFF;
}

/* QTableView file list */
QTableView {
    gridline-color: transparent;
    outline: 0;
    selection-background-color: transparent;
    alternate-background-color: #FBFBFB;
    font-size: 13px;
}
QTableView::item {
    border: none;
    padding: 2px 4px;
}
QHeaderView::section {
    background-color: #F0F0F0;
    border: none;
    border-bottom: 1px solid #D0D0D0;
    padding: 4px 8px;
    font-weight: 500;
}

/* QToolButton */
QToolButton {
    border: none;
    background: transparent;
    border-radius: 4px;
    padding: 3px;
}
QToolButton:hover {
    background-color: rgba(0, 0, 0, 0.07);
}
QToolButton:pressed {
    background-color: rgba(0, 0, 0, 0.12);
}

/* QScrollBar overlay style */
QScrollBar:vertical {
    width: 6px;
    background: transparent;
    margin: 0;
}
QScrollBar::handle:vertical {
    background: rgba(0, 0, 0, 0.25);
    border-radius: 3px;
    min-height: 30px;
}
QScrollBar::handle:vertical:hover {
    background: rgba(0, 0, 0, 0.4);
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0;
}
QScrollBar:horizontal {
    height: 6px;
    background: transparent;
}
QScrollBar::handle:horizontal {
    background: rgba(0, 0, 0, 0.25);
    border-radius: 3px;
    min-width: 30px;
}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {
    width: 0;
}

/* Panel Horizontal Dividers & Containers */
#DriveContainer {
    border-bottom: 1px solid #D0D0D4;
    padding-bottom: 3px;
    margin-bottom: 1px;
}
MacBreadcrumbBar {
    background-color: #F8F8FA;
    border: 1px solid #D0D0D4;
    border-radius: 5px;
    min-height: 26px;
    max-height: 28px;
    padding: 0px 4px;
}
#StatusContainer {
    border-top: 1px solid #D0D0D4;
    padding-top: 2px;
}
"""


CLASSIC_QSS = """
QTabWidget::tab-bar { alignment: left; }
QTabWidget::pane {
    border: 1px solid #D0D0D4;
    border-radius: 4px;
    top: -1px;
}
QTabBar::tab {
    padding: 2px 14px 2px 10px;
}
QTabBar::close-button {
    subcontrol-position: right;
    subcontrol-origin: padding;
    right: 8px;
}
#DriveContainer {
    border-bottom: 1px solid #D0D0D4;
    padding-bottom: 3px;
    margin-bottom: 1px;
}
#StatusContainer {
    border-top: 1px solid #D0D0D4;
    padding-top: 2px;
}
"""

DARK_EXTRA_QSS = """
QTabWidget::tab-bar { alignment: left; }
QTabWidget::pane {
    border: 1px solid #3A3A3C;
    border-radius: 4px;
    top: -1px;
}
QTabBar::tab {
    padding: 2px 14px 2px 10px;
}
QTabBar::close-button {
    subcontrol-position: right;
    subcontrol-origin: padding;
    right: 8px;
}
#DriveContainer {
    border-bottom: 1px solid #3A3A3C;
    padding-bottom: 3px;
    margin-bottom: 1px;
}
#StatusContainer {
    border-top: 1px solid #3A3A3C;
    padding-top: 2px;
}
"""

LIGHT_EXTRA_QSS = """
QTabWidget::tab-bar { alignment: left; }
QTabWidget::pane {
    border: 1px solid #D0D0D4;
    border-radius: 4px;
    top: -1px;
}
QTabBar::tab {
    padding: 2px 14px 2px 10px;
}
QTabBar::close-button {
    subcontrol-position: right;
    subcontrol-origin: padding;
    right: 8px;
}
#DriveContainer {
    border-bottom: 1px solid #D0D0D4;
    padding-bottom: 3px;
    margin-bottom: 1px;
}
#StatusContainer {
    border-top: 1px solid #D0D0D4;
    padding-top: 2px;
}
"""


class ThemeManager(QObject):
    """Singleton manager for applying application themes."""
    theme_changed = Signal(str)
    _instance: ThemeManager | None = None

    def __init__(self) -> None:
        super().__init__()
        self._current_theme = "classic"

    @classmethod
    def instance(cls) -> ThemeManager:
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def get_theme(self) -> str:
        return self._current_theme

    def apply(self, theme: str) -> None:
        """Apply theme by name: 'classic', 'stylish', 'dark', or 'light'."""
        app = QApplication.instance()
        if not theme:
            theme = "classic"

        self._current_theme = theme

        if app is not None:
            if theme == "classic":
                app.setStyle("Fusion")
                app.setStyleSheet(CLASSIC_QSS)
            elif theme == "stylish":
                app.setStyle("Fusion")
                app.setStyleSheet(STYLISH_QSS)
            elif theme in ("dark", "light"):
                try:
                    import qdarktheme
                    extra_qss = DARK_EXTRA_QSS if theme == "dark" else LIGHT_EXTRA_QSS
                    qdarktheme.setup_theme(theme, additional_qss=extra_qss)
                except ImportError:
                    logger.warning(f"qdarktheme not installed, cannot apply {theme} theme. Falling back to classic.")
                    self._current_theme = "classic"
                    app.setStyle("Fusion")
                    app.setStyleSheet(CLASSIC_QSS)
            else:
                logger.warning(f"Unrecognized theme: '{theme}'. Falling back to classic.")
                self._current_theme = "classic"
                app.setStyle("Fusion")
                app.setStyleSheet(CLASSIC_QSS)

        self.theme_changed.emit(self._current_theme)
