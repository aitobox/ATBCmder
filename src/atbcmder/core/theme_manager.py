"""Theme manager for handling application styles and QSS."""
from __future__ import annotations

import logging
from pathlib import Path
from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication

logger = logging.getLogger(__name__)

_ICONS_DIR = Path(__file__).parent.parent / "resources" / "icons"
_CHEVRON_DOWN_SVG = (_ICONS_DIR / "chevron_down.svg").as_posix()
_CHEVRON_DOWN_HOVER_SVG = (_ICONS_DIR / "chevron_down_hover.svg").as_posix()
_CHEVRON_DOWN_DARK_SVG = (_ICONS_DIR / "chevron_down_dark.svg").as_posix()

_STYLISH_TEMPLATE = """
/* Window & Dialog Base - macOS Native Depth Palette */
QMainWindow, QDialog {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 #F9FBFC, stop:0.5 #F2F5F9, stop:1 #E9EEF5);
    color: #1D1D1F;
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

/* QTabWidget & QTabBar - macOS Finder / Safari style tabs */
QTabWidget::tab-bar {
    alignment: left;
}
QTabWidget::pane {
    border: 1px solid #D8DFE8;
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
                                stop:0 #F0F3F7, stop:1 #E5EBF2);
    color: #4A5568;
    border: 1px solid #D0D8E4;
    border-bottom: 1px solid #D8DFE8;
    border-top-left-radius: 5px;
    border-top-right-radius: 5px;
    min-width: 70px;
    max-width: 220px;
    height: 24px;
    padding: 1px 20px 1px 10px;
    margin-right: 2px;
    font-size: 12.5px;
    font-weight: 500;
}
QTabBar::tab:selected {
    background: #FFFFFF;
    color: #1D1D1F;
    font-weight: 600;
    border-bottom: 1px solid #FFFFFF;
    border-color: #C0CCE0;
}
QTabBar::tab:hover:!selected {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 #F7FAFD, stop:1 #ECF2F8);
    color: #1D1D1F;
}

/* QMenu - macOS Context Menu Polish */
QMenu {
    background-color: #FFFFFF;
    border: 1px solid #D5DDE6;
    border-radius: 8px;
    padding: 5px 0px;
    font-family: -apple-system, "SF Pro Text", "Helvetica Neue", sans-serif;
    font-size: 13.5px;
}
QMenu::item {
    height: 26px;
    padding: 3px 20px 3px 28px;
    color: #1D1D1F;
    border-radius: 5px;
    margin: 1px 5px;
    font-size: 13px;
}
QMenu::item:selected {
    background-color: #007AFF;
    color: #FFFFFF;
}
QMenu::item:disabled {
    color: #A0AEC0;
}
QMenu::separator {
    height: 1px;
    background-color: #EDF2F7;
    margin: 4px 10px;
}

/* Inputs & Text Fields */
QLineEdit, QTextEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox {
    background-color: #FFFFFF;
    color: #1D1D1F;
    border: 1px solid #D0D8E4;
    border-radius: 6px;
    padding: 4px 8px;
    font-size: 13px;
    min-height: 24px;
    selection-background-color: #007AFF;
    selection-color: #FFFFFF;
}
QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus {
    border: 1px solid #007AFF;
}
QLineEdit:disabled, QTextEdit:disabled, QPlainTextEdit:disabled, QSpinBox:disabled {
    background-color: #F7FAFD;
    color: #A0AEC0;
    border-color: #E2E8F0;
}

/* Buttons */
QPushButton {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 #FFFFFF, stop:1 #F5F8FC);
    color: #1D1D1F;
    border: 1px solid #D0D8E4;
    border-radius: 6px;
    padding: 5px 16px;
    font-size: 13px;
    font-weight: 500;
    min-height: 24px;
}
QPushButton:hover {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 #FAFCFF, stop:1 #EDF3FA);
    border-color: #8EBCEB;
}
QPushButton:pressed {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 #E0ECF8, stop:1 #D2E3F4);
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
    background-color: #F7FAFD;
    color: #A0AEC0;
    border-color: #E2E8F0;
}

QToolButton {
    border: 1px solid transparent;
    background: transparent;
    border-radius: 5px;
    padding: 3px;
    color: #1D1D1F;
}
QToolButton:hover {
    background-color: rgba(0, 122, 255, 0.08);
    border-color: rgba(0, 122, 255, 0.20);
}
QToolButton:pressed {
    background-color: rgba(0, 122, 255, 0.16);
    border-color: rgba(0, 122, 255, 0.35);
}
QToolButton:checked {
    background-color: rgba(0, 122, 255, 0.14);
    border: 1px solid rgba(0, 122, 255, 0.30);
}

/* CheckBoxes & RadioButtons */
QCheckBox, QRadioButton {
    color: #1D1D1F;
    spacing: 6px;
    font-size: 13px;
}
QCheckBox::indicator {
    width: 14px;
    height: 14px;
    border: 1px solid #D0D8E4;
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
    border: 1px solid #D0D8E4;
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

/* QComboBox - Apple Native Style */
QComboBox {
    combobox-popup: 0;
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 #FFFFFF, stop:1 #F7FAFE);
    color: #1D1D1F;
    border: 1px solid #D0D8E4;
    border-radius: 6px;
    padding: 2px 22px 2px 8px;
    font-size: 12.5px;
    min-height: 24px;
    max-height: 26px;
}
QComboBox:hover {
    border-color: #8EBCEB;
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 #FFFFFF, stop:1 #F0F6FD);
}
QComboBox:focus {
    border-color: #007AFF;
}
QComboBox::drop-down {
    subcontrol-origin: padding;
    subcontrol-position: top right;
    width: 20px;
    border: none;
    background: transparent;
}
QComboBox::down-arrow {
    image: url("__CHEVRON_DOWN_SVG__");
    width: 10px;
    height: 10px;
    margin-right: 6px;
}
QComboBox::down-arrow:hover {
    image: url("__CHEVRON_DOWN_HOVER_SVG__");
}

QComboBox QAbstractItemView,
QComboBox QListView {
    background-color: #FFFFFF;
    color: #1D1D1F;
    border: 1px solid #D8DFE8;
    border-radius: 6px;
    outline: none;
    padding: 4px;
    show-decoration-selected: 1;
    selection-background-color: #DCEBFC;
    selection-color: #1D1D1F;
}
QComboBox QAbstractItemView::item {
    background-color: transparent;
    color: #1D1D1F;
    padding: 4px 8px;
    min-height: 24px;
    border-radius: 4px;
}
QComboBox QAbstractItemView::item:selected {
    background-color: #DCEBFC;
    color: #1D1D1F;
}
QComboBox QAbstractItemView::item:hover {
    background-color: #EEF5FD;
    color: #1D1D1F;
}

/* QGroupBox - Apple Settings Card Style */
QGroupBox {
    border: 1px solid #D8DFE8;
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
    color: #1D1D1F;
    font-weight: 600;
    font-size: 13.5px;
}

/* Options dialog category sidebar */
QListWidget#optionsCategoryList {
    font-size: 14px;
    background-color: transparent;
    border: none;
    outline: none;
    padding: 4px;
}
QListWidget#optionsCategoryList::item {
    font-size: 14px;
    padding: 6px 10px;
    border-radius: 6px;
    min-height: 24px;
    color: #1D1D1F;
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
    gridline-color: #F0F4F8;
    outline: 0;
    selection-background-color: #DCEBFC;
    selection-color: #1D1D1F;
    alternate-background-color: #FAFCFE;
    color: #1D1D1F;
    font-size: 13px;
}
QTableView::item, QTableWidget::item {
    border: none;
    padding: 2px 4px;
}
QTableView::item:selected, QTableWidget::item:selected {
    background-color: #DCEBFC;
    color: #1D1D1F;
}
QTableView::item:hover, QTableWidget::item:hover {
    background-color: #EEF5FD;
}
QHeaderView::section {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 #FAFBFD, stop:1 #EEF2F7);
    color: #4A5568;
    border: none;
    border-bottom: 1px solid #D8DFE8;
    border-right: 1px solid #E2E8F0;
    padding: 4px 8px;
    min-height: 24px;
    font-weight: 500;
    font-size: 12.5px;
}
QHeaderView::section:hover {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 #EEF3FA, stop:1 #E2EAF4);
    color: #1D1D1F;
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
QProgressBar, QProgressBar#LoadingBar {
    background-color: #E2EAF4;
    border-radius: 4px;
    height: 10px;
    text-align: center;
    font-size: 11px;
    color: #1D1D1F;
    border: none;
}
QProgressBar::chunk, QProgressBar#LoadingBar::chunk {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                                stop:0 #38A2FF, stop:1 #007AFF);
    border-radius: 4px;
}

/* QToolTip - macOS native clean card style */
QToolTip {
    background-color: #FFFFFF;
    color: #1D1D1F;
    border: 1px solid #D0D8E4;
    border-radius: 6px;
    padding: 5px 9px;
    font-size: 12px;
    font-family: -apple-system, "SF Pro Text", "Helvetica Neue", sans-serif;
}

/* QScrollBar overlay style */
QScrollBar:vertical {
    width: 6px;
    background: transparent;
    margin: 0;
}
QScrollBar::handle:vertical {
    background: rgba(0, 40, 100, 0.18);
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
    background: rgba(0, 40, 100, 0.18);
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
    border-bottom: 1px solid #D8DFE8;
    padding-bottom: 3px;
    margin-bottom: 1px;
}
MacBreadcrumbBar {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 #FFFFFF, stop:1 #F7FAFD);
    border: 1px solid #D8DFE8;
    border-radius: 6px;
    min-height: 28px;
    max-height: 32px;
    padding: 0px 4px;
}
MacBreadcrumbBar[activePanel="true"] {
    border: 1px solid #007AFF;
}
#StatusContainer {
    border-top: 1px solid #D8DFE8;
    padding-top: 2px;
}

/* Header - Modern macOS Gradient Toolbar */
QToolBar#MainToolBar, QToolBar {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 #FAFBFD, stop:1 #EEF2F7);
    border: none;
    border-bottom: 1px solid #D8DFE8;
    padding: 4px 8px;
    spacing: 4px;
}
QToolBar QToolButton {
    border: 1px solid transparent;
    border-radius: 5px;
    padding: 3px 4px;
    background: transparent;
    color: #1D1D1F;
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
    border: 1px solid #8EBCEB;
}

/* Footer - Command Line & Function Buttons */
QWidget#CmdLineWidget {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 #F7FAFD, stop:1 #EEF2F7);
    border-top: 1px solid #D8DFE8;
    padding: 3px 6px;
}
QLabel#CmdPrompt {
    color: #007AFF;
    font-weight: 600;
    font-size: 13px;
    padding: 0px 4px;
}
QPushButton#FKeyButton {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 #FFFFFF, stop:1 #F5F8FC);
    color: #1D1D1F;
    border: 1px solid #D0D8E4;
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

/* Quick Search Overlay */
#QuickSearchOverlay {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 #FAFBFD, stop:1 #EEF2F7);
    border: 1px solid #D8DFE8;
    border-radius: 6px;
    padding: 3px;
}
#QuickSearchOverlay QToolButton {
    border: 1px solid #D0D8E4;
    border-radius: 4px;
    background: #FFFFFF;
    color: #1D1D1F;
    padding: 2px 6px;
}
#QuickSearchOverlay QToolButton:hover {
    background: #EEF5FD;
    border-color: #8EBCEB;
}
#QuickSearchOverlay QToolButton:checked {
    background: #DCEBFC;
    border-color: #007AFF;
    color: #007AFF;
}
#QuickSearchOverlay QLineEdit {
    padding: 2px 6px;
    min-height: 22px;
}

/* Image Editor Scoped Panels */
#ImageEditorRightPanel {
    background-color: #FAFBFD;
    border-left: 1px solid #D8DFE8;
}
#ImageEditorIconStrip {
    background-color: #FFFFFF;
    border-left: 1px solid #E2E8F0;
}
#ImageEditorIconStrip QPushButton {
    border: 1px solid transparent;
    background: transparent;
    border-radius: 6px;
}
#ImageEditorIconStrip QPushButton:hover {
    background: rgba(0, 122, 255, 0.08);
    border-color: rgba(0, 122, 255, 0.20);
}
#ImageEditorStatusBar {
    background-color: #FAFBFD;
    border-top: 1px solid #D8DFE8;
    font-size: 11px;
}
"""


_CLASSIC_TEMPLATE = """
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
QToolTip {
    background-color: #FFFFFF;
    color: #1D1D1F;
    border: 1px solid #D0D0D4;
    border-radius: 4px;
    padding: 4px 8px;
    font-size: 12px;
}
"""

_DARK_EXTRA_TEMPLATE = """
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
QToolTip {
    background-color: #2C2C2E;
    color: #F5F5F7;
    border: 1px solid #3A3A3C;
    border-radius: 6px;
    padding: 5px 9px;
    font-size: 12px;
}
"""

_LIGHT_EXTRA_TEMPLATE = """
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
QToolTip {
    background-color: #FFFFFF;
    color: #1D1D1F;
    border: 1px solid #D0D0D4;
    border-radius: 6px;
    padding: 5px 9px;
    font-size: 12px;
}
"""

STYLISH_QSS = (
    _STYLISH_TEMPLATE
    .replace("__CHEVRON_DOWN_SVG__", _CHEVRON_DOWN_SVG)
    .replace("__CHEVRON_DOWN_HOVER_SVG__", _CHEVRON_DOWN_HOVER_SVG)
)

CLASSIC_QSS = _CLASSIC_TEMPLATE.replace("__CHEVRON_DOWN_SVG__", _CHEVRON_DOWN_SVG)

DARK_EXTRA_QSS = _DARK_EXTRA_TEMPLATE.replace("__CHEVRON_DOWN_DARK_SVG__", _CHEVRON_DOWN_DARK_SVG)

LIGHT_EXTRA_QSS = _LIGHT_EXTRA_TEMPLATE.replace("__CHEVRON_DOWN_SVG__", _CHEVRON_DOWN_SVG)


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
