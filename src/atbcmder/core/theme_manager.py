"""Theme manager for handling application styles and QSS."""
from __future__ import annotations

import logging
from pathlib import Path
from PySide6.QtCore import QObject, Signal, Qt, QEvent
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QPalette, QColor

from .theme_tokens import AppearanceState, ThemeTokens, resolve_tokens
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


_STYLISH_TEMPLATE = """
/* Window & Dialog Base - macOS Native Depth Palette */
QMainWindow, QDialog {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 #F9FBFC, stop:0.5 #F2F5F9, stop:1 #E9EEF5);
    color: #1D1D1F;
}
QDialog QLabel {
    color: #1D1D1F;
}
QStackedWidget, QScrollArea, QScrollArea > QWidget > QWidget {
    background: transparent;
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
    border: none;
    top: 0px;
    background: #FFFFFF;
}
QTabBar {
    background: transparent;
    qproperty-drawBase: 0;
}
QTabBar::tab {
    background: transparent;
    color: #6E6E73;
    border: none;
    border-radius: 6px;
    min-width: 70px;
    max-width: 220px;
    height: 25px;
    padding: 2px 20px 2px 10px;
    margin-right: 3px;
    font-size: 12.5px;
    font-weight: 500;
}
QTabBar::tab:selected {
    background: #FFFFFF;
    color: #1D1D1F;
    font-weight: 600;
    border: none;
    border-radius: 6px;
}
QTabBar::tab:hover:!selected {
    background: rgba(0, 0, 0, 0.05);
    color: #1D1D1F;
}

/* QMenu - macOS Context Menu Polish */
QMenu {
    background-color: #FFFFFF;
    border: 1px solid #D5DDE6;
    border-radius: 8px;
    padding: 5px 0px;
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
QLineEdit, QTextEdit, QPlainTextEdit {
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
QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus {
    border: 1px solid #007AFF;
}
QLineEdit:disabled, QTextEdit:disabled, QPlainTextEdit:disabled {
    background-color: #F7FAFD;
    color: #A0AEC0;
    border-color: #E2E8F0;
}

/* SpinBox & DoubleSpinBox - macOS Native Integrated Stepper */
QSpinBox, QDoubleSpinBox {
    background-color: #FFFFFF;
    color: #1D1D1F;
    border: 1px solid #D0D8E4;
    border-radius: 6px;
    padding: 2px 2px 2px 6px;
    font-size: 13px;
    min-height: 24px;
    selection-background-color: #007AFF;
    selection-color: #FFFFFF;
}
QSpinBox:hover, QDoubleSpinBox:hover {
    border-color: #8EBCEB;
}
QSpinBox:focus, QDoubleSpinBox:focus {
    border: 1px solid #007AFF;
}
QSpinBox:disabled, QDoubleSpinBox:disabled {
    background-color: #F7FAFD;
    color: #A0AEC0;
    border-color: #E2E8F0;
}
QSpinBox::up-button, QDoubleSpinBox::up-button {
    subcontrol-origin: border;
    subcontrol-position: top right;
    width: 18px;
    height: 12px;
    border-top-right-radius: 5px;
    border-left: 1px solid rgba(0, 0, 0, 0.08);
    border-bottom: 0.5px solid rgba(0, 0, 0, 0.06);
    background-color: transparent;
    margin-top: 1px;
    margin-right: 1px;
}
QSpinBox::up-button:hover, QDoubleSpinBox::up-button:hover {
    background-color: rgba(0, 0, 0, 0.06);
}
QSpinBox::up-button:pressed, QDoubleSpinBox::up-button:pressed {
    background-color: rgba(0, 0, 0, 0.12);
}
QSpinBox::up-button:disabled, QDoubleSpinBox::up-button:disabled {
    border-left-color: transparent;
    border-bottom-color: transparent;
}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {
    image: url("__CHEVRON_UP_SVG__");
    width: 8px;
    height: 8px;
}
QSpinBox::up-arrow:hover, QDoubleSpinBox::up-arrow:hover {
    image: url("__CHEVRON_UP_HOVER_SVG__");
}
QSpinBox::up-arrow:disabled, QDoubleSpinBox::up-arrow:disabled {
    image: none;
}
QSpinBox::down-button, QDoubleSpinBox::down-button {
    subcontrol-origin: border;
    subcontrol-position: bottom right;
    width: 18px;
    height: 12px;
    border-bottom-right-radius: 5px;
    border-left: 1px solid rgba(0, 0, 0, 0.08);
    border-top: 0.5px solid rgba(0, 0, 0, 0.06);
    background-color: transparent;
    margin-bottom: 1px;
    margin-right: 1px;
}
QSpinBox::down-button:hover, QDoubleSpinBox::down-button:hover {
    background-color: rgba(0, 0, 0, 0.06);
}
QSpinBox::down-button:pressed, QDoubleSpinBox::down-button:pressed {
    background-color: rgba(0, 0, 0, 0.12);
}
QSpinBox::down-button:disabled, QDoubleSpinBox::down-button:disabled {
    border-left-color: transparent;
    border-top-color: transparent;
}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {
    image: url("__CHEVRON_DOWN_SVG__");
    width: 8px;
    height: 8px;
}
QSpinBox::down-arrow:hover, QDoubleSpinBox::down-arrow:hover {
    image: url("__CHEVRON_DOWN_HOVER_SVG__");
}
QSpinBox::down-arrow:disabled, QDoubleSpinBox::down-arrow:disabled {
    image: none;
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
    background-color: rgba(0, 0, 0, 0.04);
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
MacBreadcrumbBar {
    background: transparent;
    border: none;
    border-radius: 6px;
    min-height: 26px;
    max-height: 30px;
    padding: 0px 2px;
}
#StatusContainer {
    border-top: 1px solid #D8DFE8;
    padding-top: 2px;
}
#StatusContainer[activePanel="true"] {
    border-top: 2px solid #007AFF;
    padding-top: 2px;
}
FilePanel[activePanel="true"] QTabBar::tab:selected {
    border-bottom: 2px solid #007AFF;
    color: #007AFF;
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
    padding: 1px 4px;
}
QWidget#CmdLineWidget QLineEdit {
    min-height: 20px;
    max-height: 24px;
    padding: 1px 6px;
    font-size: 12px;
    border-radius: 4px;
}
QLabel#CmdPrompt {
    color: #007AFF;
    font-weight: 600;
    font-size: 12px;
    padding: 0px 2px;
}
QPushButton#FKeyButton {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 #FFFFFF, stop:1 #F5F8FC);
    color: #1D1D1F;
    border: 1px solid #D0D8E4;
    border-radius: 4px;
    padding: 2px 6px;
    font-size: 11px;
    font-weight: 500;
    min-height: 20px;
    max-height: 24px;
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
#ImageEditorStatusBar QPushButton {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 #FFFFFF, stop:1 #F5F8FC);
    color: #1D1D1F;
    border: 1px solid #D0D8E4;
    border-radius: 4px;
    padding: 0 4px;
    min-height: 0px;
    max-height: 22px;
    height: 22px;
    font-size: 11px;
    font-weight: 500;
}
#ImageEditorStatusBar QPushButton:hover {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 #FAFCFF, stop:1 #EDF3FA);
    border-color: #8EBCEB;
}
#ImageEditorStatusBar QPushButton:pressed {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 #E0ECF8, stop:1 #D2E3F4);
}
"""

_STYLISH_DARK_TEMPLATE = """
/* Window & Dialog Base - macOS Native Dark Depth Palette */
QMainWindow, QDialog {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 #28282A, stop:0.5 #232325, stop:1 #1C1C1E);
    color: #F5F5F7;
}
QDialog QLabel {
    color: #F5F5F7;
}
QStackedWidget, QScrollArea, QScrollArea > QWidget > QWidget {
    background: transparent;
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
    background-color: #0A84FF;
}

/* QTabWidget & QTabBar - macOS Finder / Safari style tabs */
QTabWidget::tab-bar {
    alignment: left;
}
QTabWidget::pane {
    border: none;
    top: 0px;
    background: #1E1E1E;
}
QTabBar {
    background: transparent;
    qproperty-drawBase: 0;
}
QTabBar::tab {
    background: transparent;
    color: #8E8E93;
    border: none;
    border-radius: 6px;
    min-width: 70px;
    max-width: 220px;
    height: 25px;
    padding: 2px 20px 2px 10px;
    margin-right: 3px;
    font-size: 12.5px;
    font-weight: 500;
}
QTabBar::tab:selected {
    background: #2C2C2E;
    color: #F5F5F7;
    font-weight: 600;
    border: none;
    border-radius: 6px;
}
QTabBar::tab:hover:!selected {
    background: rgba(255, 255, 255, 0.08);
    color: #F5F5F7;
}

/* QMenu - macOS Context Menu Polish */
QMenu {
    background-color: #28282A;
    border: 1px solid #3E3E42;
    border-radius: 8px;
    padding: 5px 0px;
    font-size: 13.5px;
}
QMenu::item {
    height: 26px;
    padding: 3px 20px 3px 28px;
    color: #F5F5F7;
    border-radius: 5px;
    margin: 1px 5px;
    font-size: 13px;
}
QMenu::item:selected {
    background-color: #0A84FF;
    color: #FFFFFF;
}
QMenu::item:disabled {
    color: #636366;
}
QMenu::separator {
    height: 1px;
    background-color: #38383A;
    margin: 4px 10px;
}

/* Inputs & Text Fields */
QLineEdit, QTextEdit, QPlainTextEdit {
    background-color: #1C1C1E;
    color: #F5F5F7;
    border: 1px solid #3A3A3C;
    border-radius: 6px;
    padding: 4px 8px;
    font-size: 13px;
    min-height: 24px;
    selection-background-color: #0A84FF;
    selection-color: #FFFFFF;
}
QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus {
    border: 1px solid #0A84FF;
}
QLineEdit:disabled, QTextEdit:disabled, QPlainTextEdit:disabled {
    background-color: #252528;
    color: #636366;
    border-color: #333336;
}

/* SpinBox & DoubleSpinBox - macOS Native Integrated Stepper (Dark) */
QSpinBox, QDoubleSpinBox {
    background-color: #1C1C1E;
    color: #F5F5F7;
    border: 1px solid #3A3A3C;
    border-radius: 6px;
    padding: 2px 2px 2px 6px;
    font-size: 13px;
    min-height: 24px;
    selection-background-color: #0A84FF;
    selection-color: #FFFFFF;
}
QSpinBox:hover, QDoubleSpinBox:hover {
    border-color: #636366;
}
QSpinBox:focus, QDoubleSpinBox:focus {
    border: 1px solid #0A84FF;
}
QSpinBox:disabled, QDoubleSpinBox:disabled {
    background-color: #252528;
    color: #636366;
    border-color: #333336;
}
QSpinBox::up-button, QDoubleSpinBox::up-button {
    subcontrol-origin: border;
    subcontrol-position: top right;
    width: 18px;
    height: 12px;
    border-top-right-radius: 5px;
    border-left: 1px solid rgba(255, 255, 255, 0.08);
    border-bottom: 0.5px solid rgba(255, 255, 255, 0.06);
    background-color: transparent;
    margin-top: 1px;
    margin-right: 1px;
}
QSpinBox::up-button:hover, QDoubleSpinBox::up-button:hover {
    background-color: rgba(255, 255, 255, 0.12);
}
QSpinBox::up-button:pressed, QDoubleSpinBox::up-button:pressed {
    background-color: rgba(255, 255, 255, 0.20);
}
QSpinBox::up-button:disabled, QDoubleSpinBox::up-button:disabled {
    border-left-color: transparent;
    border-bottom-color: transparent;
}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {
    image: url("__CHEVRON_UP_DARK_SVG__");
    width: 8px;
    height: 8px;
}
QSpinBox::up-arrow:hover, QDoubleSpinBox::up-arrow:hover {
    image: url("__CHEVRON_UP_DARK_HOVER_SVG__");
}
QSpinBox::up-arrow:disabled, QDoubleSpinBox::up-arrow:disabled {
    image: none;
}
QSpinBox::down-button, QDoubleSpinBox::down-button {
    subcontrol-origin: border;
    subcontrol-position: bottom right;
    width: 18px;
    height: 12px;
    border-bottom-right-radius: 5px;
    border-left: 1px solid rgba(255, 255, 255, 0.08);
    border-top: 0.5px solid rgba(255, 255, 255, 0.06);
    background-color: transparent;
    margin-bottom: 1px;
    margin-right: 1px;
}
QSpinBox::down-button:hover, QDoubleSpinBox::down-button:hover {
    background-color: rgba(255, 255, 255, 0.12);
}
QSpinBox::down-button:pressed, QDoubleSpinBox::down-button:pressed {
    background-color: rgba(255, 255, 255, 0.20);
}
QSpinBox::down-button:disabled, QDoubleSpinBox::down-button:disabled {
    border-left-color: transparent;
    border-top-color: transparent;
}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {
    image: url("__CHEVRON_DOWN_DARK_SVG__");
    width: 8px;
    height: 8px;
}
QSpinBox::down-arrow:hover, QDoubleSpinBox::down-arrow:hover {
    image: url("__CHEVRON_DOWN_DARK_HOVER_SVG__");
}
QSpinBox::down-arrow:disabled, QDoubleSpinBox::down-arrow:disabled {
    image: none;
}

/* Buttons */
QPushButton {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 #3A3A3C, stop:1 #323234);
    color: #F5F5F7;
    border: 1px solid #48484A;
    border-radius: 6px;
    padding: 5px 16px;
    font-size: 13px;
    font-weight: 500;
    min-height: 24px;
}
QPushButton:hover {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 #444446, stop:1 #3A3A3C);
    border-color: #636366;
}
QPushButton:pressed {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 #28282A, stop:1 #222224);
}
QPushButton:default, QPushButton[default="true"], QPushButton#primaryButton {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 #0A84FF, stop:1 #006CE6);
    color: #FFFFFF;
    border: 1px solid #0A84FF;
}
QPushButton:default:hover, QPushButton[default="true"]:hover, QPushButton#primaryButton:hover {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 #2691FF, stop:1 #0A7DF5);
}
QPushButton:default:pressed, QPushButton[default="true"]:pressed, QPushButton#primaryButton:pressed {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 #0056BD, stop:1 #00479E);
}
QPushButton:disabled {
    background-color: #252528;
    color: #636366;
    border-color: #333336;
}

QToolButton {
    border: 1px solid transparent;
    background: transparent;
    border-radius: 5px;
    padding: 3px;
    color: #F5F5F7;
}
QToolButton:hover {
    background-color: rgba(255, 255, 255, 0.08);
    border-color: rgba(255, 255, 255, 0.20);
}
QToolButton:pressed {
    background-color: rgba(255, 255, 255, 0.16);
    border-color: rgba(255, 255, 255, 0.35);
}
QToolButton:checked {
    background-color: rgba(10, 132, 255, 0.25);
    border: 1px solid rgba(10, 132, 255, 0.50);
}

/* CheckBoxes & RadioButtons */
QCheckBox, QRadioButton {
    color: #F5F5F7;
    spacing: 6px;
    font-size: 13px;
}
QCheckBox::indicator {
    width: 14px;
    height: 14px;
    border: 1px solid #48484A;
    border-radius: 4px;
    background: #2C2C2E;
}
QCheckBox::indicator:hover {
    border-color: #0A84FF;
}
QCheckBox::indicator:checked {
    background-color: #0A84FF;
    border-color: #0A84FF;
}
QRadioButton::indicator {
    width: 14px;
    height: 14px;
    border: 1px solid #48484A;
    border-radius: 7px;
    background: #2C2C2E;
}
QRadioButton::indicator:hover {
    border-color: #0A84FF;
}
QRadioButton::indicator:checked {
    background-color: #0A84FF;
    border-color: #0A84FF;
}

/* QComboBox - Apple Native Dark Style */
QComboBox {
    combobox-popup: 0;
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 #323234, stop:1 #28282A);
    color: #F5F5F7;
    border: 1px solid #48484A;
    border-radius: 6px;
    padding: 2px 22px 2px 8px;
    font-size: 12.5px;
    min-height: 24px;
    max-height: 26px;
}
QComboBox:hover {
    border-color: #636366;
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 #3A3A3C, stop:1 #2E2E30);
}
QComboBox:focus {
    border-color: #0A84FF;
}
QComboBox::drop-down {
    subcontrol-origin: padding;
    subcontrol-position: top right;
    width: 20px;
    border: none;
    background: transparent;
}
QComboBox::down-arrow {
    image: url("__CHEVRON_DOWN_DARK_SVG__");
    width: 10px;
    height: 10px;
    margin-right: 6px;
}
QComboBox::down-arrow:hover {
    image: url("__CHEVRON_DOWN_DARK_SVG__");
}

QComboBox QAbstractItemView,
QComboBox QListView {
    background-color: #252528;
    color: #F5F5F7;
    border: 1px solid #3A3A3C;
    border-radius: 6px;
    outline: none;
    padding: 4px;
    show-decoration-selected: 1;
    selection-background-color: #0A84FF;
    selection-color: #FFFFFF;
}
QComboBox QAbstractItemView::item {
    background-color: transparent;
    color: #F5F5F7;
    padding: 4px 8px;
    min-height: 24px;
    border-radius: 4px;
}
QComboBox QAbstractItemView::item:selected {
    background-color: #0A84FF;
    color: #FFFFFF;
}
QComboBox QAbstractItemView::item:hover {
    background-color: rgba(255, 255, 255, 0.08);
    color: #F5F5F7;
}

/* QGroupBox - Apple Settings Card Style */
QGroupBox {
    border: 1px solid #3A3A3C;
    border-radius: 8px;
    margin-top: 24px;
    padding: 12px 10px 8px 10px;
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 #2C2C2E, stop:1 #262628);
    font-weight: 600;
    font-size: 13.5px;
    color: #F5F5F7;
}
QGroupBox::title {
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: 4px;
    top: 2px;
    padding: 0 4px;
    color: #F5F5F7;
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
    color: #F5F5F7;
}
QListWidget#optionsCategoryList::item {
    font-size: 14px;
    padding: 6px 10px;
    border-radius: 6px;
    min-height: 24px;
    color: #F5F5F7;
}
QListWidget#optionsCategoryList::item:selected {
    background-color: #0A84FF;
    color: #FFFFFF;
}
QListWidget#optionsCategoryList::item:hover:!selected {
    background-color: rgba(255, 255, 255, 0.08);
}

/* QTableView & QTableWidget tables */
QTableView, QTableWidget {
    background-color: #1E1E1E;
    gridline-color: #2C2C2E;
    outline: 0;
    selection-background-color: #0A84FF;
    selection-color: #FFFFFF;
    alternate-background-color: #242426;
    color: #F5F5F7;
    font-size: 13px;
}
QTableView::item, QTableWidget::item {
    border: none;
    padding: 2px 4px;
}
QTableView::item:selected, QTableWidget::item:selected {
    background-color: #0A84FF;
    color: #FFFFFF;
}
QTableView::item:hover, QTableWidget::item:hover {
    background-color: rgba(255, 255, 255, 0.05);
}
QHeaderView::section {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 #2C2C2E, stop:1 #242426);
    color: #98989D;
    border: none;
    border-bottom: 1px solid #38383A;
    border-right: 1px solid #38383A;
    padding: 4px 8px;
    min-height: 24px;
    font-weight: 500;
    font-size: 12.5px;
}
QHeaderView::section:hover {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 #333336, stop:1 #2A2A2D);
    color: #F5F5F7;
}

/* QSlider - macOS Media Scrubber & Volume */
QSlider::groove:horizontal {
    height: 4px;
    background: #3A3A3C;
    border-radius: 2px;
}
QSlider::sub-page:horizontal {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                                stop:0 #0A84FF, stop:1 #409CFF);
    border-radius: 2px;
}
QSlider::handle:horizontal {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 #FFFFFF, stop:1 #E5E5EA);
    border: 1px solid #3A3A3C;
    width: 14px;
    margin-top: -5px;
    margin-bottom: -5px;
    border-radius: 7px;
}
QSlider::handle:horizontal:hover {
    border-color: #0A84FF;
}

/* QProgressBar */
QProgressBar, QProgressBar#LoadingBar {
    background-color: #2C2C2E;
    border-radius: 4px;
    height: 10px;
    text-align: center;
    font-size: 11px;
    color: #F5F5F7;
    border: none;
}
QProgressBar::chunk, QProgressBar#LoadingBar::chunk {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                                stop:0 #0A84FF, stop:1 #409CFF);
    border-radius: 4px;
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

/* QScrollBar overlay style */
QScrollBar:vertical {
    width: 6px;
    background: transparent;
    margin: 0;
}
QScrollBar::handle:vertical {
    background: rgba(255, 255, 255, 0.22);
    border-radius: 3px;
    min-height: 30px;
}
QScrollBar::handle:vertical:hover {
    background: rgba(10, 132, 255, 0.60);
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0;
}
QScrollBar:horizontal {
    height: 6px;
    background: transparent;
}
QScrollBar::handle:horizontal {
    background: rgba(255, 255, 255, 0.22);
    border-radius: 3px;
    min-width: 30px;
}
QScrollBar::handle:horizontal:hover {
    background: rgba(10, 132, 255, 0.60);
}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {
    width: 0;
}

/* Panel Horizontal Dividers & Containers */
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
MacBreadcrumbBar {
    background: transparent;
    border: none;
    border-radius: 6px;
    min-height: 26px;
    max-height: 30px;
    padding: 0px 2px;
}
#StatusContainer {
    border-top: 1px solid #38383A;
    padding-top: 2px;
}
#StatusContainer[activePanel="true"] {
    border-top: 2px solid #0A84FF;
    padding-top: 2px;
}
FilePanel[activePanel="true"] QTabBar::tab:selected {
    border-bottom: 2px solid #0A84FF;
    color: #0A84FF;
}

/* Header - Modern macOS Gradient Toolbar */
QToolBar#MainToolBar, QToolBar {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 #2C2C2E, stop:1 #242426);
    border: none;
    border-bottom: 1px solid #38383A;
    padding: 4px 8px;
    spacing: 4px;
}
QToolBar QToolButton {
    border: 1px solid transparent;
    border-radius: 5px;
    padding: 3px 4px;
    background: transparent;
    color: #F5F5F7;
}
QToolBar QToolButton:hover {
    background-color: rgba(255, 255, 255, 0.08);
    border-color: rgba(255, 255, 255, 0.25);
}
QToolBar QToolButton:pressed {
    background-color: rgba(255, 255, 255, 0.16);
    border-color: rgba(255, 255, 255, 0.40);
}
QToolBar QToolButton:checked {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 #1E3A5F, stop:1 #162E4D);
    border: 1px solid #0A84FF;
}

/* Middle Toolbar Divider Widget */
MiddleToolBarWidget {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                                stop:0 #2C2C2E, stop:1 #242426);
    border-left: 1px solid #38383A;
    border-right: 1px solid #38383A;
}

/* Footer - Command Line & Function Buttons */
QWidget#CmdLineWidget {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 #242426, stop:1 #1C1C1E);
    border-top: 1px solid #38383A;
    padding: 1px 4px;
}
QWidget#CmdLineWidget QLineEdit {
    min-height: 20px;
    max-height: 24px;
    padding: 1px 6px;
    font-size: 12px;
    border-radius: 4px;
}
QLabel#CmdPrompt {
    color: #0A84FF;
    font-weight: 600;
    font-size: 12px;
    padding: 0px 2px;
}
QPushButton#FKeyButton {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 #323234, stop:1 #28282A);
    color: #E5E5EA;
    border: 1px solid #3E3E42;
    border-radius: 4px;
    padding: 2px 6px;
    font-size: 11px;
    font-weight: 500;
    min-height: 20px;
    max-height: 24px;
}
QPushButton#FKeyButton:hover {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 #3D3D42, stop:1 #323236);
    border-color: #0A84FF;
    color: #0A84FF;
}
QPushButton#FKeyButton:pressed {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 #1E3048, stop:1 #152438);
    border-color: #006CE6;
    color: #0A84FF;
}

/* Quick Search Overlay */
#QuickSearchOverlay {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 #2C2C2E, stop:1 #242426);
    border: 1px solid #38383A;
    border-radius: 6px;
    padding: 3px;
}
#QuickSearchOverlay QToolButton {
    border: 1px solid #3E3E42;
    border-radius: 4px;
    background: #323234;
    color: #F5F5F7;
    padding: 2px 6px;
}
#QuickSearchOverlay QToolButton:hover {
    background: #3D3D42;
    border-color: #0A84FF;
}
#QuickSearchOverlay QToolButton:checked {
    background: #1E3A5F;
    border-color: #0A84FF;
    color: #0A84FF;
}
#QuickSearchOverlay QLineEdit {
    padding: 2px 6px;
    min-height: 22px;
}

/* Image Editor Scoped Panels */
#ImageEditorRightPanel {
    background-color: #242426;
    border-left: 1px solid #38383A;
}
#ImageEditorIconStrip {
    background-color: #1E1E1E;
    border-left: 1px solid #2C2C2E;
}
#ImageEditorIconStrip QPushButton {
    border: 1px solid transparent;
    background: transparent;
    border-radius: 6px;
}
#ImageEditorIconStrip QPushButton:hover {
    background: rgba(255, 255, 255, 0.08);
    border-color: rgba(255, 255, 255, 0.20);
}
#ImageEditorStatusBar {
    background-color: #242426;
    border-top: 1px solid #38383A;
    font-size: 11px;
}
#ImageEditorStatusBar QPushButton {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 #3A3A3C, stop:1 #323234);
    color: #F5F5F7;
    border: 1px solid #48484A;
    border-radius: 4px;
    padding: 0 4px;
    min-height: 0px;
    max-height: 22px;
    height: 22px;
    font-size: 11px;
    font-weight: 500;
}
#ImageEditorStatusBar QPushButton:hover {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 #444446, stop:1 #3C3C3E);
    border-color: #5A5A5C;
}
#ImageEditorStatusBar QPushButton:pressed {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 #2C2C2E, stop:1 #242426);
}
"""



_CLASSIC_TEMPLATE = """
QTabWidget::tab-bar { alignment: left; }
QTabWidget::pane {
    border: none;
    top: 0px;
}
QTabBar::tab {
    background: transparent;
    color: #6E6E73;
    border: none;
    border-radius: 6px;
    padding: 2px 20px 2px 10px;
    margin-right: 3px;
}
QTabBar::tab:selected {
    background: #FFFFFF;
    color: #1D1D1F;
    font-weight: 600;
    border: none;
    border-radius: 6px;
}
QTabBar::tab:hover:!selected {
    background: rgba(0, 0, 0, 0.05);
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
#StatusContainer {
    border-top: 1px solid #D0D0D4;
    padding-top: 2px;
}
#StatusContainer[activePanel="true"] {
    border-top: 2px solid #007AFF;
    padding-top: 2px;
}
FilePanel[activePanel="true"] QTabBar::tab:selected {
    border-bottom: 2px solid #007AFF;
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
QTabBar::tab {
    background: transparent;
    color: #8E8E93;
    border: none;
    border-radius: 6px;
    padding: 2px 20px 2px 10px;
    margin-right: 3px;
}
QTabBar::tab:selected {
    background: #2C2C2E;
    color: #F5F5F7;
    font-weight: 600;
    border: none;
    border-radius: 6px;
}
QTabBar::tab:hover:!selected {
    background: rgba(255, 255, 255, 0.08);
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
#StatusContainer {
    border-top: 1px solid #3A3A3C;
    padding-top: 2px;
}
#StatusContainer[activePanel="true"] {
    border-top: 2px solid #0A84FF;
    padding-top: 2px;
}
FilePanel[activePanel="true"] QTabBar::tab:selected {
    border-bottom: 2px solid #0A84FF;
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
QTabBar::tab {
    background: transparent;
    color: #6E6E73;
    border: none;
    border-radius: 6px;
    padding: 2px 20px 2px 10px;
    margin-right: 3px;
}
QTabBar::tab:selected {
    background: #FFFFFF;
    color: #1D1D1F;
    font-weight: 600;
    border: none;
    border-radius: 6px;
}
QTabBar::tab:hover:!selected {
    background: rgba(0, 0, 0, 0.05);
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
#StatusContainer {
    border-top: 1px solid #D0D0D4;
    padding-top: 2px;
}
#StatusContainer[activePanel="true"] {
    border-top: 2px solid #007AFF;
    padding-top: 2px;
}
FilePanel[activePanel="true"] QTabBar::tab:selected {
    border-bottom: 2px solid #007AFF;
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

STYLISH_LIGHT_QSS = (
    _STYLISH_TEMPLATE
    .replace("__CHEVRON_DOWN_SVG__", _CHEVRON_DOWN_SVG)
    .replace("__CHEVRON_DOWN_HOVER_SVG__", _CHEVRON_DOWN_HOVER_SVG)
    .replace("__CHEVRON_UP_SVG__", _CHEVRON_UP_SVG)
    .replace("__CHEVRON_UP_HOVER_SVG__", _CHEVRON_UP_HOVER_SVG)
)

STYLISH_DARK_QSS = (
    _STYLISH_DARK_TEMPLATE
    .replace("__CHEVRON_DOWN_DARK_SVG__", _CHEVRON_DOWN_DARK_SVG)
    .replace("__CHEVRON_DOWN_DARK_HOVER_SVG__", _CHEVRON_DOWN_DARK_HOVER_SVG)
    .replace("__CHEVRON_UP_DARK_SVG__", _CHEVRON_UP_DARK_SVG)
    .replace("__CHEVRON_UP_DARK_HOVER_SVG__", _CHEVRON_UP_DARK_HOVER_SVG)
)

STYLISH_QSS = STYLISH_LIGHT_QSS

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
        self._tokens = resolve_tokens(state)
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
            from PySide6.QtWidgets import QLabel
            if isinstance(obj, QLabel) and (obj.windowFlags() & Qt.WindowType.ToolTip):
                obj.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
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
            return self.is_system_dark()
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
        """Apply theme by name: 'stylish', 'classic', 'dark', or 'light'."""
        app = QApplication.instance()
        if not theme:
            theme = "stylish"

        self._current_theme = theme
        self._appearance = self._appearance_provider.read()
        self._tokens = resolve_tokens(self._appearance)

        if app is not None:
            self._setup_tooltip_filter()
            if theme == "classic":
                app.setStyle("Fusion")
                app.setPalette(app.style().standardPalette())
                app.setStyleSheet(CLASSIC_QSS)
            elif theme == "stylish":
                self._setup_system_scheme_listener()
                app.setStyle("Fusion")
                if self.is_system_dark():
                    app.setPalette(create_dark_palette())
                    app.setStyleSheet(STYLISH_DARK_QSS)
                else:
                    app.setPalette(create_light_palette())
                    app.setStyleSheet(STYLISH_LIGHT_QSS)
            elif theme in ("dark", "light"):
                try:
                    import qdarktheme
                    extra_qss = DARK_EXTRA_QSS if theme == "dark" else LIGHT_EXTRA_QSS
                    qdarktheme.setup_theme(theme, additional_qss=extra_qss)
                except ImportError:
                    logger.warning(f"qdarktheme not installed, cannot apply {theme} theme. Falling back to stylish.")
                    self._current_theme = "stylish"
                    self._setup_system_scheme_listener()
                    app.setStyle("Fusion")
                    if self.is_system_dark():
                        app.setPalette(create_dark_palette())
                        app.setStyleSheet(STYLISH_DARK_QSS)
                    else:
                        app.setPalette(create_light_palette())
                        app.setStyleSheet(STYLISH_LIGHT_QSS)
            else:
                logger.warning(f"Unrecognized theme: '{theme}'. Falling back to stylish.")
                self._current_theme = "stylish"
                self._setup_system_scheme_listener()
                app.setStyle("Fusion")
                if self.is_system_dark():
                    app.setPalette(create_dark_palette())
                    app.setStyleSheet(STYLISH_DARK_QSS)
                else:
                    app.setPalette(create_light_palette())
                    app.setStyleSheet(STYLISH_LIGHT_QSS)

        self.theme_changed.emit(self._current_theme)

