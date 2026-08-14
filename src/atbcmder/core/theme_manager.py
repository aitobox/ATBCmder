"""Theme manager for handling application styles and QSS."""
from __future__ import annotations

import logging
from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication

logger = logging.getLogger(__name__)

STYLISH_QSS = """
/* macOS Native (Stylish) Theme QSS */
QTabWidget::tab-bar {
    alignment: left;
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

/* Tree Sidebar */
#TreeSidebar {
    background-color: #F6F6F6;
    border-right: 1px solid #D8D8D8;
}
QTreeView#DirTree {
    background-color: #F6F6F6;
    border: none;
    font-size: 12px;
}
QTreeView#DirTree::item {
    height: 22px;
    padding-left: 4px;
    border-radius: 4px;
}
QTreeView#DirTree::item:hover {
    background-color: rgba(0, 122, 255, 0.12);
}
QTreeView#DirTree::item:selected {
    background-color: #007AFF;
    color: #FFFFFF;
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
                app.setStyleSheet("QTabWidget::tab-bar { alignment: left; }")
            elif theme == "stylish":
                app.setStyle("Fusion")
                app.setStyleSheet(STYLISH_QSS)
            elif theme in ("dark", "light"):
                try:
                    import qdarktheme
                    qdarktheme.setup_theme(theme, additional_qss="QTabWidget::tab-bar { alignment: left; }")
                except ImportError:
                    logger.warning(f"qdarktheme not installed, cannot apply {theme} theme. Falling back to classic.")
                    self._current_theme = "classic"
                    app.setStyle("Fusion")
                    app.setStyleSheet("QTabWidget::tab-bar { alignment: left; }")
            else:
                logger.warning(f"Unrecognized theme: '{theme}'. Falling back to classic.")
                self._current_theme = "classic"
                app.setStyle("Fusion")
                app.setStyleSheet("QTabWidget::tab-bar { alignment: left; }")

        self.theme_changed.emit(self._current_theme)
