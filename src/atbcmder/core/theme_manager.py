"""Theme manager for handling application styles and QSS."""
from __future__ import annotations

import logging
from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication

logger = logging.getLogger(__name__)

STYLISH_QSS = """
/* Window & Dialog Base - Ultra-Light Airy Sky Blue Gradient */
QMainWindow, QDialog {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 #F7FAFE, stop:0.5 #F1F6FC, stop:1 #EAF2FA);
    color: #1A2B42;
}
QWidget#centralWidget {
    background: transparent;
}
QSplitter::handle {
    background-color: transparent;
}
QSplitter::handle:horizontal {
    width: 8px;
    background: transparent;
}
QSplitter::handle:vertical {
    height: 8px;
    background: transparent;
}
QSplitter::handle:hover,
QSplitter::handle:pressed {
    background-color: #007AFF;
}

/* QTabWidget & QTabBar - macOS Finder / Chrome style tabs with delicate light blue tabs */
QTabWidget::tab-bar {
    alignment: left;
}
QTabWidget::pane {
    border: 1px solid #D8E6F5;
    border-radius: 6px;
    top: -1px;
    background: #FFFFFF;
}
QTabBar {
    background: transparent;
    qproperty-drawBase: 0;
}
QTabBar::tab {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 #F3F7FC, stop:1 #EBF2F9);
    color: #33475B;
    border: 1px solid #D4E3F3;
    border-bottom: 1px solid #D8E6F5;
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
    min-width: 80px;
    max-width: 220px;
    height: 28px;
    padding: 2px 20px 2px 12px;
    margin-right: 2px;
    font-size: 13px;
}
QTabBar::tab:selected {
    background: #FFFFFF;
    color: #0F2035;
    font-weight: 600;
    border-bottom: 1px solid #FFFFFF;
    border-color: #C2DAF2;
}
QTabBar::tab:hover:!selected {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 #F8FBFF, stop:1 #EEF5FC);
}

/* QMenu - macOS Finder Inspector style */
QMenu {
    background-color: #FFFFFF;
    border: 1px solid #D8E6F5;
    border-radius: 8px;
    padding: 4px 0px;
    font-family: -apple-system, "SF Pro Text", "Helvetica Neue", sans-serif;
    font-size: 14px;
}
QMenu::item {
    height: 26px;
    padding: 2px 20px 2px 28px;
    color: #1A2B42;
    border-radius: 4px;
    margin: 1px 4px;
    font-size: 13.5px;
}
QMenu::item:selected {
    background-color: #007AFF;
    color: #FFFFFF;
}
QMenu::item:disabled {
    color: #A8B8C8;
}
QMenu::separator {
    height: 1px;
    background-color: #EAF1F8;
    margin: 4px 10px;
}

/* Inputs & Text Fields */
QLineEdit, QTextEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox {
    background-color: #FFFFFF;
    color: #1A2B42;
    border: 1px solid #D2E3F4;
    border-radius: 6px;
    padding: 4px 8px;
    font-size: 13.5px;
    min-height: 24px;
    selection-background-color: #007AFF;
    selection-color: #FFFFFF;
}
QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus {
    border: 1px solid #007AFF;
}
QLineEdit:disabled, QTextEdit:disabled, QPlainTextEdit:disabled, QSpinBox:disabled {
    background-color: #F4F8FC;
    color: #98AABF;
    border-color: #DEE8F4;
}

/* Buttons */
QPushButton {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 #FFFFFF, stop:1 #F6F9FD);
    color: #1A2B42;
    border: 1px solid #D2E3F4;
    border-radius: 6px;
    padding: 5px 16px;
    font-size: 13.5px;
    font-weight: 500;
    min-height: 24px;
}
QPushButton:hover {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 #F9FBFF, stop:1 #EDF4FD);
    border-color: #9AC4EE;
}
QPushButton:pressed {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 #E2EEFB, stop:1 #D6E6F7);
}
QPushButton:default, QPushButton[default="true"], QPushButton#primaryButton {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 #0A84FF, stop:1 #006CE6);
    color: #FFFFFF;
    border: 1px solid #005FCE;
}
QPushButton:default:hover, QPushButton[default="true"]:hover, QPushButton#primaryButton:hover {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 #1A8CFF, stop:1 #0077FF);
}
QPushButton:default:pressed, QPushButton[default="true"]:pressed, QPushButton#primaryButton:pressed {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 #005FCE, stop:1 #004FAE);
}
QPushButton:disabled {
    background-color: #F4F8FC;
    color: #A8B8C8;
    border-color: #E2ECF6;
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
    color: #1A2B42;
    spacing: 6px;
    font-size: 13.5px;
}
QCheckBox::indicator {
    width: 14px;
    height: 14px;
    border: 1px solid #D2E3F4;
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
    border: 1px solid #D2E3F4;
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
    combobox-popup: 0;
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 #FFFFFF, stop:1 #F8FBFE);
    color: #1A2B42;
    border: 1px solid #D2E3F4;
    border-radius: 6px;
    padding: 4px 8px;
    font-size: 13.5px;
    min-height: 24px;
}
QComboBox:hover {
    border-color: #9AC4EE;
}
QComboBox:focus {
    border-color: #007AFF;
}
QComboBox::drop-down {
    border: none;
    width: 18px;
}
QComboBox QAbstractItemView,
QComboBox QListView {
    background-color: #FFFFFF;
    color: #1A2B42;
    border: 1px solid #D8E6F5;
    border-radius: 6px;
    outline: none;
    padding: 4px;
    show-decoration-selected: 1;
    selection-background-color: #DCEBFC;
    selection-color: #1A2B42;
}
QComboBox QAbstractItemView::item {
    background-color: transparent;
    color: #1A2B42;
    padding: 4px 8px;
    min-height: 26px;
    border-radius: 4px;
}
QComboBox QAbstractItemView::item:selected {
    background-color: #DCEBFC;
    color: #000000;
}
QComboBox QAbstractItemView::item:hover {
    background-color: #EEF5FD;
    color: #1A2B42;
}

/* QGroupBox - Crystal Light Blue Container Card */
QGroupBox {
    border: 1px solid #D8E6F5;
    border-radius: 8px;
    margin-top: 24px;
    padding: 12px 10px 8px 10px;
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 #FFFFFF, stop:1 #FAFCFE);
    font-weight: 600;
    font-size: 13.5px;
}
QGroupBox::title {
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: 4px;
    top: 2px;
    padding: 0 4px;
    color: #1A2B42;
    font-weight: 600;
    font-size: 13.5px;
}

/* Options dialog category sidebar */
QListWidget#optionsCategoryList {
    font-size: 14.5px;
    background-color: transparent;
    border: none;
    outline: none;
    padding: 4px;
}
QListWidget#optionsCategoryList::item {
    font-size: 14.5px;
    padding: 6px 10px;
    border-radius: 6px;
    min-height: 24px;
    color: #1A2B42;
}
QListWidget#optionsCategoryList::item:selected {
    background-color: #007AFF;
    color: #FFFFFF;
}
QListWidget#optionsCategoryList::item:hover:!selected {
    background-color: rgba(0, 122, 255, 0.08);
}

/* QTableView & QTableWidget tables */
QTableView, QTableWidget {
    background-color: #FFFFFF;
    gridline-color: #EDF3FA;
    outline: 0;
    selection-background-color: #DCEBFC;
    selection-color: #1A2B42;
    alternate-background-color: #FAFCFE;
    color: #1A2B42;
    font-size: 13.5px;
}
QTableView::item, QTableWidget::item {
    border: none;
    padding: 2px 4px;
}
QTableView::item:selected, QTableWidget::item:selected {
    background-color: #DCEBFC;
    color: #1A2B42;
}
QTableView::item:hover, QTableWidget::item:hover {
    background-color: #EEF5FD;
}
QHeaderView::section {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 #F8FBFF, stop:1 #F0F5FC);
    color: #486581;
    border: none;
    border-bottom: 1px solid #D8E6F5;
    border-right: 1px solid #C8DCF0;
    padding: 4px 8px;
    min-height: 24px;
    font-weight: 500;
    font-size: 13px;
}
QHeaderView::section:hover {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 #EEF5FD, stop:1 #E4EDF8);
    color: #1A2B42;
}

/* QSlider - macOS Media Scrubber & Volume */
QSlider::groove:horizontal {
    height: 4px;
    background: #DEEAF7;
    border-radius: 2px;
}
QSlider::sub-page:horizontal {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                                stop:0 #38A2FF, stop:1 #007AFF);
    border-radius: 2px;
}
QSlider::handle:horizontal {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 #FFFFFF, stop:1 #F2F7FD);
    border: 1px solid #B8D5F2;
    width: 14px;
    margin-top: -5px;
    margin-bottom: -5px;
    border-radius: 7px;
}
QSlider::handle:horizontal:hover {
    border-color: #007AFF;
}

/* QProgressBar */
QProgressBar {
    background-color: #E2EEFA;
    border-radius: 4px;
    height: 10px;
    text-align: center;
    font-size: 11px;
    color: #1A2B42;
}
QProgressBar::chunk {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                                stop:0 #38A2FF, stop:1 #007AFF);
    border-radius: 4px;
}

/* QToolTip - macOS frosted dark ice glass */
QToolTip {
    background-color: rgba(26, 43, 66, 0.94);
    color: #F0F6FD;
    border: 1px solid rgba(132, 186, 240, 0.35);
    border-radius: 6px;
    padding: 6px 12px;
    font-size: 13px;
    font-family: -apple-system, "SF Pro Text", "Helvetica Neue", sans-serif;
}

/* QScrollBar overlay style */
QScrollBar:vertical {
    width: 6px;
    background: transparent;
    margin: 0;
}
QScrollBar::handle:vertical {
    background: rgba(0, 80, 180, 0.18);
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
    background: rgba(0, 80, 180, 0.18);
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
    border-bottom: 1px solid #D8E6F5;
    padding-bottom: 3px;
    margin-bottom: 1px;
}
MacBreadcrumbBar {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 #FFFFFF, stop:1 #F7FAFE);
    border: 1px solid #D8E6F5;
    border-radius: 5px;
    min-height: 28px;
    max-height: 30px;
    padding: 0px 4px;
}
#StatusContainer {
    border-top: 1px solid #D8E6F5;
    padding-top: 2px;
}

/* Header - Modern macOS Gradient Toolbar */
QToolBar#MainToolBar, QToolBar {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 #FAFCFF, stop:1 #F2F7FD);
    border: none;
    border-bottom: 1px solid #D8E6F5;
    padding: 4px 8px;
    spacing: 4px;
}
QToolBar QToolButton {
    border: 1px solid transparent;
    border-radius: 5px;
    padding: 3px 4px;
    background: transparent;
    color: #1A2B42;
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
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 #E2F0FD, stop:1 #D2E7FA);
    border: 1px solid #9AC4EE;
}

/* Footer - Command Line & Function Buttons */
QWidget#CmdLineWidget {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 #F7FAFE, stop:1 #F0F6FC);
    border-top: 1px solid #D8E6F5;
    padding: 2px 4px;
}
QLabel#CmdPrompt {
    color: #007AFF;
    font-weight: 600;
    font-size: 13.5px;
    padding: 0px 4px;
}
QPushButton#FKeyButton {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 #FFFFFF, stop:1 #F5F9FD);
    color: #1A2B42;
    border: 1px solid #D2E3F4;
    border-radius: 5px;
    padding: 4px 10px;
    font-size: 12px;
    font-weight: 500;
    min-height: 26px;
}
QPushButton#FKeyButton:hover {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 #F0F7FE, stop:1 #E2EEFA);
    border-color: #007AFF;
    color: #007AFF;
}
QPushButton#FKeyButton:pressed {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 #D0E6FC, stop:1 #C0DCF9);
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
        self._current_theme = "stylish"

    @classmethod
    def instance(cls) -> ThemeManager:
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def get_theme(self) -> str:
        return self._current_theme

    def apply(self, theme: str) -> None:
        """Apply theme by name: 'stylish', 'classic', 'dark', or 'light'."""
        app = QApplication.instance()
        if not theme:
            theme = "stylish"

        self._current_theme = theme

        if app is not None:
            if theme == "classic":
                app.setStyle("Fusion")
                app.setPalette(app.style().standardPalette())
                app.setStyleSheet(CLASSIC_QSS)
            elif theme == "stylish":
                app.setStyle("Fusion")
                app.setPalette(app.style().standardPalette())
                app.setStyleSheet(STYLISH_QSS)
            elif theme in ("dark", "light"):
                try:
                    import qdarktheme
                    extra_qss = DARK_EXTRA_QSS if theme == "dark" else LIGHT_EXTRA_QSS
                    qdarktheme.setup_theme(theme, additional_qss=extra_qss)
                except ImportError:
                    logger.warning(f"qdarktheme not installed, cannot apply {theme} theme. Falling back to stylish.")
                    self._current_theme = "stylish"
                    app.setStyle("Fusion")
                    app.setPalette(app.style().standardPalette())
                    app.setStyleSheet(STYLISH_QSS)
            else:
                logger.warning(f"Unrecognized theme: '{theme}'. Falling back to stylish.")
                self._current_theme = "stylish"
                app.setStyle("Fusion")
                app.setPalette(app.style().standardPalette())
                app.setStyleSheet(STYLISH_QSS)

        self.theme_changed.emit(self._current_theme)
