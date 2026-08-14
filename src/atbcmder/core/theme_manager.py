"""Theme manager for handling application styles and QSS."""
from __future__ import annotations

import logging
from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication

logger = logging.getLogger(__name__)

STYLISH_QSS = """
/* Window & Dialog Base */
QMainWindow, QDialog {
    background-color: #F5F5F7;
    color: #1C1C1E;
}
QSplitter::handle {
    background-color: #D0D0D4;
}
QSplitter::handle:horizontal {
    width: 1px;
}
QSplitter::handle:vertical {
    height: 1px;
}

/* QTabWidget & QTabBar - macOS Finder / Chrome style tabs */
QTabWidget::tab-bar {
    alignment: left;
}
QTabWidget::pane {
    border: 1px solid #D0D0D4;
    border-radius: 6px;
    top: -1px;
    background: #FFFFFF;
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
    padding: 2px 20px 2px 10px;
    margin-right: 2px;
    font-size: 12px;
}
QTabBar::tab:selected {
    background: #FFFFFF;
    color: #1C1C1E;
    font-weight: 600;
    border-bottom: 1px solid #FFFFFF;
}
QTabBar::tab:hover:!selected {
    background: #DFDFE3;
}

/* QMenu - macOS Finder Inspector style */
QMenu {
    background-color: #FFFFFF;
    border: 1px solid #D0D0D4;
    border-radius: 8px;
    padding: 4px 0px;
    font-family: -apple-system, "SF Pro Text", "Helvetica Neue", sans-serif;
    font-size: 13px;
}
QMenu::item {
    height: 22px;
    padding: 2px 20px 2px 28px;
    color: #1C1C1E;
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
    background-color: #E5E5EA;
    margin: 4px 10px;
}

/* Inputs & Text Fields */
QLineEdit, QTextEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox {
    background-color: #FFFFFF;
    color: #1C1C1E;
    border: 1px solid #C8C8CC;
    border-radius: 6px;
    padding: 3px 8px;
    selection-background-color: #007AFF;
    selection-color: #FFFFFF;
}
QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus {
    border: 1px solid #007AFF;
}
QLineEdit:disabled, QTextEdit:disabled, QPlainTextEdit:disabled, QSpinBox:disabled {
    background-color: #F0F0F2;
    color: #8E8E93;
    border-color: #D8D8DC;
}

/* Buttons */
QPushButton {
    background-color: #FFFFFF;
    color: #1C1C1E;
    border: 1px solid #C8C8CC;
    border-radius: 6px;
    padding: 4px 14px;
    font-size: 12px;
    font-weight: 500;
}
QPushButton:hover {
    background-color: #F2F2F7;
    border-color: #B0B0B4;
}
QPushButton:pressed {
    background-color: #E5E5EA;
}
QPushButton:default, QPushButton[default="true"], QPushButton#primaryButton {
    background-color: #007AFF;
    color: #FFFFFF;
    border: 1px solid #0062E3;
}
QPushButton:default:hover, QPushButton[default="true"]:hover, QPushButton#primaryButton:hover {
    background-color: #0062E3;
}
QPushButton:default:pressed, QPushButton[default="true"]:pressed, QPushButton#primaryButton:pressed {
    background-color: #004BB5;
}
QPushButton:disabled {
    background-color: #F2F2F7;
    color: #A0A0A4;
    border-color: #E0E0E4;
}

QToolButton {
    border: none;
    background: transparent;
    border-radius: 4px;
    padding: 3px;
}
QToolButton:hover {
    background-color: rgba(0, 122, 255, 0.08);
}
QToolButton:pressed {
    background-color: rgba(0, 122, 255, 0.16);
}
QToolButton:checked {
    background-color: rgba(0, 122, 255, 0.14);
    border: 1px solid rgba(0, 122, 255, 0.30);
}

/* CheckBoxes & RadioButtons */
QCheckBox, QRadioButton {
    color: #1C1C1E;
    spacing: 6px;
}
QCheckBox::indicator {
    width: 14px;
    height: 14px;
    border: 1px solid #C8C8CC;
    border-radius: 4px;
    background: #FFFFFF;
}
QCheckBox::indicator:hover {
    border-color: #007AFF;
}
QCheckBox::indicator:checked {
    background-color: #007AFF;
    border-color: #007AFF;
}
QRadioButton::indicator {
    width: 14px;
    height: 14px;
    border: 1px solid #C8C8CC;
    border-radius: 7px;
    background: #FFFFFF;
}
QRadioButton::indicator:hover {
    border-color: #007AFF;
}
QRadioButton::indicator:checked {
    background-color: #007AFF;
    border-color: #007AFF;
}

/* QComboBox */
QComboBox {
    background-color: #FFFFFF;
    color: #1C1C1E;
    border: 1px solid #C8C8CC;
    border-radius: 6px;
    padding: 3px 8px;
    min-height: 20px;
}
QComboBox:hover {
    border-color: #B0B0B4;
}
QComboBox:focus {
    border-color: #007AFF;
}
QComboBox::drop-down {
    border: none;
    width: 18px;
}
QComboBox QAbstractItemView {
    background-color: #FFFFFF;
    color: #1C1C1E;
    border: 1px solid #D0D0D4;
    border-radius: 6px;
    selection-background-color: #007AFF;
    selection-color: #FFFFFF;
    padding: 2px;
}

/* QGroupBox */
QGroupBox {
    border: 1px solid #D0D0D4;
    border-radius: 8px;
    margin-top: 10px;
    padding-top: 10px;
    background-color: #FFFFFF;
    font-weight: 600;
}
QGroupBox::title {
    subcontrol-origin: margin;
    subcontrol-position: top left;
    padding: 0 6px;
    color: #1C1C1E;
}

/* QTableView file list */
QTableView {
    background-color: #FFFFFF;
    gridline-color: transparent;
    outline: 0;
    selection-background-color: transparent;
    alternate-background-color: #FBFBFC;
    color: #1C1C1E;
    font-size: 13px;
}
QTableView::item {
    border: none;
    padding: 2px 4px;
}
QHeaderView::section {
    background-color: #F0F0F3;
    color: #6E6E73;
    border: none;
    border-bottom: 1px solid #D0D0D4;
    border-right: 1px solid #E5E5EA;
    padding: 4px 8px;
    font-weight: 500;
    font-size: 12px;
}
QHeaderView::section:hover {
    background-color: #E8E8EC;
    color: #1C1C1E;
}

/* QSlider - macOS Media Scrubber & Volume */
QSlider::groove:horizontal {
    height: 4px;
    background: #E5E5EA;
    border-radius: 2px;
}
QSlider::sub-page:horizontal {
    background: #007AFF;
    border-radius: 2px;
}
QSlider::handle:horizontal {
    background: #FFFFFF;
    border: 1px solid #C8C8CC;
    width: 14px;
    margin-top: -5px;
    margin-bottom: -5px;
    border-radius: 7px;
}
QSlider::handle:horizontal:hover {
    background: #FFFFFF;
    border-color: #007AFF;
}

/* QProgressBar */
QProgressBar {
    background-color: #E5E5EA;
    border-radius: 4px;
    height: 8px;
    text-align: center;
    font-size: 10px;
    color: #1C1C1E;
}
QProgressBar::chunk {
    background-color: #007AFF;
    border-radius: 4px;
}

/* QToolTip - macOS frosted dark glass */
QToolTip {
    background-color: rgba(32, 32, 36, 0.90);
    color: #F2F2F7;
    border: 1px solid rgba(255, 255, 255, 0.15);
    border-radius: 6px;
    padding: 4px 8px;
    font-size: 11px;
    font-family: -apple-system, "SF Pro Text", "Helvetica Neue", sans-serif;
}

/* QScrollBar overlay style */
QScrollBar:vertical {
    width: 6px;
    background: transparent;
    margin: 0;
}
QScrollBar::handle:vertical {
    background: rgba(0, 0, 0, 0.22);
    border-radius: 3px;
    min-height: 30px;
}
QScrollBar::handle:vertical:hover {
    background: rgba(0, 122, 255, 0.50);
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0;
}
QScrollBar:horizontal {
    height: 6px;
    background: transparent;
}
QScrollBar::handle:horizontal {
    background: rgba(0, 0, 0, 0.22);
    border-radius: 3px;
    min-width: 30px;
}
QScrollBar::handle:horizontal:hover {
    background: rgba(0, 122, 255, 0.50);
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

/* Header - Modern macOS Toolbar */
QToolBar#MainToolBar, QToolBar {
    background-color: #F5F5F7;
    border: none;
    border-bottom: 1px solid #D0D0D4;
    padding: 4px 8px;
    spacing: 4px;
}
QToolBar QToolButton {
    border: 1px solid transparent;
    border-radius: 5px;
    padding: 3px 4px;
    background: transparent;
    color: #1C1C1E;
}
QToolBar QToolButton:hover {
    background-color: rgba(0, 122, 255, 0.08);
    border-color: rgba(0, 122, 255, 0.25);
}
QToolBar QToolButton:pressed {
    background-color: rgba(0, 122, 255, 0.16);
    border-color: rgba(0, 122, 255, 0.40);
}
QToolBar QToolButton:checked {
    background-color: rgba(0, 122, 255, 0.14);
    border-color: rgba(0, 122, 255, 0.35);
}

/* Footer - Command Line & Function Buttons */
QWidget#CmdLineWidget {
    background-color: #F5F5F7;
    border-top: 1px solid #D0D0D4;
    padding: 4px 0px;
}
QLabel#CmdPrompt {
    color: #007AFF;
    font-weight: 600;
    padding-left: 2px;
}
QPushButton#FKeyButton {
    background-color: #FFFFFF;
    color: #1C1C1E;
    border: 1px solid #C8C8CC;
    border-radius: 5px;
    padding: 4px 8px;
    font-size: 11px;
    font-weight: 500;
    min-height: 22px;
}
QPushButton#FKeyButton:hover {
    background-color: rgba(0, 122, 255, 0.08);
    border-color: #007AFF;
    color: #007AFF;
}
QPushButton#FKeyButton:pressed {
    background-color: rgba(0, 122, 255, 0.16);
    border-color: #0062E3;
    color: #0062E3;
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
    padding: 2px 20px 2px 10px;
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
    padding: 2px 20px 2px 10px;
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
    padding: 2px 20px 2px 10px;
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
