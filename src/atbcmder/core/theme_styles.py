"""Flat, semantic Qt styles for the default desktop theme."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtGui import QColor, QPalette

from .theme_tokens import ThemeTokens, contrast_ratio, ensure_contrast

_ICONS = Path(__file__).resolve().parent.parent / "resources" / "icons"


def build_palette(tokens: ThemeTokens) -> QPalette:
    palette = QPalette()
    roles = {"Window": tokens.window, "WindowText": tokens.text, "Base": tokens.surface,
             "AlternateBase": tokens.hover, "Text": tokens.text, "Button": tokens.surface,
             "ButtonText": tokens.text, "ToolTipBase": tokens.surface, "ToolTipText": tokens.text,
             "Highlight": tokens.selection, "HighlightedText": tokens.selection_text, "Link": tokens.accent}
    for name, color in roles.items():
        palette.setColor(getattr(QPalette.ColorRole, name), QColor(color))
    for name in ("Text", "WindowText", "ButtonText"):
        palette.setColor(QPalette.ColorGroup.Disabled, getattr(QPalette.ColorRole, name), QColor(tokens.disabled_text))
    palette.setColor(QPalette.ColorGroup.Inactive, QPalette.ColorRole.Highlight, QColor(tokens.inactive))
    palette.setColor(QPalette.ColorGroup.Inactive, QPalette.ColorRole.HighlightedText, QColor(tokens.inactive_text))
    return palette


def accent_button_qss(tokens: ThemeTokens, *, selector: str = "QPushButton", radius: int = 6,
                      padding: str = "6px 16px", extra: str = "") -> str:
    """QSS for a prominent button filled with the system accent (selection) colour."""
    base = QColor(tokens.selection)
    return (
        f"{selector} {{ background-color: {tokens.selection}; color: {tokens.selection_text}; "
        f"border: none; border-radius: {radius}px; padding: {padding}; font-weight: bold; {extra} }}"
        f"{selector}:hover {{ background-color: {base.darker(112).name()}; }}"
        f"{selector}:pressed {{ background-color: {base.darker(125).name()}; }}"
        f"{selector}:disabled {{ background-color: {tokens.inactive}; color: {tokens.disabled_text}; }}"
    )


def build_stylish_qss(tokens: ThemeTokens, *, font_size: int = 14) -> str:
    """Build supported QSS without web-only effects or fixed text heights."""
    t = tokens
    control, caption = max(10, font_size - 1), max(10, font_size - 2)
    check = (_ICONS / "monochrome" / "check.svg").as_posix()
    minus = (_ICONS / "monochrome" / "minus.svg").as_posix()
    dot = (_ICONS / "monochrome" / "radio-dot.svg").as_posix()
    close = (_ICONS / "monochrome" / "close.svg").as_posix()
    dark = QColor(t.surface).lightness() < 128
    down = (_ICONS / ("chevron_down_dark.svg" if dark else "chevron_down.svg")).as_posix()
    up = (_ICONS / ("chevron_up_dark.svg" if dark else "chevron_up.svg")).as_posix()
    high_contrast = t.hairline == t.border
    control_border = t.border if high_contrast else t.separator
    sel_base = QColor(t.selection)
    sel_hover = sel_base.darker(110).name()
    sel_press = sel_base.darker(122).name()
    danger_base = QColor(t.danger)
    danger_hover = danger_base.darker(110).name()
    danger_press = danger_base.darker(122).name()
    danger_tint = f"rgba({danger_base.red()}, {danger_base.green()}, {danger_base.blue()}, 0.12)"
    danger_border = f"rgba({danger_base.red()}, {danger_base.green()}, {danger_base.blue()}, 0.45)"
    danger_fg = t.selection_text if contrast_ratio(t.selection_text, t.danger) >= 4.5 else ensure_contrast(t.text, t.danger, 4.5)
    return f"""
QMainWindow, QDialog {{ background: {t.window}; color: {t.text}; }}
QDialog QLabel, QCheckBox, QRadioButton {{ color: {t.text}; font-size: {control}pt; }}
QStackedWidget, QScrollArea, QScrollArea > QWidget > QWidget, QWidget#centralWidget {{ background: transparent; }}
QSplitter::handle {{ background: transparent; width: 8px; height: 8px; }}
QSplitter::handle:hover {{ background: {t.separator}; }}
QToolBar {{ background: {t.window}; border: none; border-bottom: 1px solid {t.hairline}; padding: 4px 8px; spacing: 4px; }}
QToolBar::separator {{ width: 1px; background: {t.hairline}; margin: 7px 4px; }}
QToolButton {{ color: {t.text}; background: transparent; border: 1px solid transparent; border-radius: 7px; padding: 3px; }}
QToolButton:hover {{ background: {t.chrome_hover}; }}
QToolButton:pressed, QToolButton:checked {{ background: {t.inactive}; }}
QToolButton:focus, QPushButton:focus {{ border: 2px solid {t.focus}; }}
QToolBar QToolButton {{ min-width: 24px; min-height: 24px; padding: 3px 4px; }}
QToolButton[popupMode="1"] {{ padding-right: 22px; }}
QToolButton[popupMode="2"] {{ padding-right: 14px; }}
QToolButton::menu-button {{ background: transparent; border: none; border-left: 1px solid transparent; border-top-right-radius: 6px; border-bottom-right-radius: 6px; width: 18px; }}
QToolButton::menu-button:hover {{ background: {t.hover}; }}
QToolButton::menu-button:pressed, QToolButton::menu-button:open {{ background: {t.inactive}; }}
QToolButton::menu-arrow {{ image: url("{down}"); width: 10px; height: 10px; }}
QToolButton::menu-indicator {{ image: url("{down}"); width: 8px; height: 8px; subcontrol-origin: padding; subcontrol-position: center right; right: 2px; }}
QToolButton::menu-indicator:pressed, QToolButton::menu-indicator:open {{ top: 1px; }}
#PanelNavigationRow QToolButton[popupMode="2"] {{ padding: 3px; }}
#PanelNavigationRow QToolButton::menu-indicator {{ image: none; width: 0; }}
#ToolbarOverflowButton, QToolBar #ToolbarOverflowButton {{ padding: 3px 6px; font-weight: 600; }}
#ToolbarOverflowButton::menu-indicator {{ image: none; width: 0; }}
QDialog QToolButton[popupMode="1"] {{ background: {t.surface}; border: 1px solid {control_border}; border-radius: 8px; padding: 6px 30px 6px 14px; min-height: 20px; font-size: {control}pt; }}
QDialog QToolButton[popupMode="1"]:hover {{ background: {t.hover}; border-color: {t.border}; }}
QDialog QToolButton[popupMode="1"]:pressed {{ background: {t.inactive}; }}
QDialog QToolButton[popupMode="1"]:focus {{ border: 2px solid {t.focus}; }}
QDialog QToolButton[popupMode="1"]::menu-button {{ border-left: 1px solid {control_border}; width: 22px; }}
QPushButton {{ background: {t.surface}; color: {t.text}; border: 1px solid {control_border}; border-radius: 8px; padding: 6px 16px; min-height: 20px; font-size: {control}pt; }}
QPushButton:hover {{ background: {t.chrome_hover}; border-color: {t.border}; }}
QPushButton:pressed {{ background: {t.inactive}; }}
QPushButton:checked {{ background: {t.file_current}; color: {t.file_current_text}; border-color: {t.focus}; }}
QPushButton:checked:hover {{ background: {t.file_current}; border-color: {t.focus}; }}
QPushButton:default, QPushButton[default="true"], QPushButton#primaryButton {{ background: {t.selection}; color: {t.selection_text}; border: 1px solid {t.selection}; border-radius: 8px; font-weight: 600; }}
QPushButton:default:hover, QPushButton[default="true"]:hover, QPushButton#primaryButton:hover {{ background: {sel_hover}; border-color: {sel_hover}; }}
QPushButton:default:pressed, QPushButton[default="true"]:pressed, QPushButton#primaryButton:pressed {{ background: {sel_press}; border-color: {sel_press}; }}
QPushButton:default:disabled, QPushButton[default="true"]:disabled, QPushButton#primaryButton:disabled {{ background: {t.inactive}; color: {t.disabled_text}; border-color: {t.hairline}; }}
QPushButton[role="destructive"] {{ color: {t.danger}; }}
QPushButton[role="destructive"]:hover {{ background: {danger_tint}; border-color: {danger_border}; color: {t.danger}; }}
QPushButton[role="destructive"]:pressed {{ background: {danger_tint}; border-color: {t.danger}; color: {t.danger}; }}
QPushButton[role="destructive"][prominent="true"] {{ background: {t.danger}; color: {danger_fg}; border: 1px solid {t.danger}; border-radius: 8px; font-weight: 600; }}
QPushButton[role="destructive"][prominent="true"]:hover {{ background: {danger_hover}; border-color: {danger_hover}; color: {danger_fg}; }}
QPushButton[role="destructive"][prominent="true"]:pressed {{ background: {danger_press}; border-color: {danger_press}; color: {danger_fg}; }}
QPushButton[variant="inline"] {{ padding: 4px 10px; min-height: 20px; border-radius: 7px; }}
QPushButton:disabled, QToolButton:disabled {{ color: {t.disabled_text}; }}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QDateTimeEdit {{ background: {t.surface}; color: {t.text}; border: 1px solid {control_border}; border-radius: 8px; padding: 5px 10px; min-height: 20px; font-size: {control}pt; selection-background-color: {t.selection}; selection-color: {t.selection_text}; }}
QLineEdit:hover, QComboBox:hover, QSpinBox:hover, QDoubleSpinBox:hover, QDateTimeEdit:hover {{ border-color: {t.border}; }}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus, QDateTimeEdit:focus {{ border: 2px solid {t.focus}; padding: 4px 9px; }}
QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled, QDateTimeEdit:disabled {{ color: {t.disabled_text}; background: {t.window}; }}
QGroupBox QLineEdit, QGroupBox QComboBox, QGroupBox QSpinBox, QGroupBox QDoubleSpinBox, QGroupBox QDateTimeEdit, QFrame#DialogCard QLineEdit, QFrame#DialogCard QComboBox, QFrame#DialogCard QSpinBox, QFrame#DialogCard QDoubleSpinBox, QFrame#DialogCard QDateTimeEdit {{ background: {t.zebra}; }}
QGroupBox QLineEdit:disabled, QGroupBox QComboBox:disabled, QGroupBox QSpinBox:disabled, QGroupBox QDoubleSpinBox:disabled, QGroupBox QDateTimeEdit:disabled, QFrame#DialogCard QLineEdit:disabled, QFrame#DialogCard QComboBox:disabled, QFrame#DialogCard QSpinBox:disabled, QFrame#DialogCard QDoubleSpinBox:disabled, QFrame#DialogCard QDateTimeEdit:disabled {{ background: {t.window}; }}
QComboBox QLineEdit, QComboBox QLineEdit:hover, QComboBox QLineEdit:focus, QComboBox QLineEdit:disabled, QGroupBox QComboBox QLineEdit, QGroupBox QComboBox QLineEdit:hover, QGroupBox QComboBox QLineEdit:focus, QGroupBox QComboBox QLineEdit:disabled, QFrame#DialogCard QComboBox QLineEdit, QFrame#DialogCard QComboBox QLineEdit:hover, QFrame#DialogCard QComboBox QLineEdit:focus, QFrame#DialogCard QComboBox QLineEdit:disabled {{ border: none; background: transparent; padding: 0; margin: 0; min-height: 0; }}
QTextEdit, QPlainTextEdit {{ border: 1px solid {t.border}; border-radius: 6px; padding: 4px 6px; font-size: {control}pt; selection-background-color: {t.selection}; selection-color: {t.selection_text}; }}
QTextEdit:focus, QPlainTextEdit:focus {{ border: 2px solid {t.focus}; padding: 3px 5px; }}
QTextEdit:disabled, QPlainTextEdit:disabled {{ color: {t.disabled_text}; background: {t.window}; border: 1px solid {t.border}; }}
QGroupBox QTextEdit, QGroupBox QPlainTextEdit {{ background: {t.surface}; color: {t.text}; }}
QGroupBox QTextEdit:disabled, QGroupBox QPlainTextEdit:disabled {{ color: {t.disabled_text}; background: {t.window}; }}
QComboBox {{ combobox-popup: 0; padding-right: 26px; }}
QComboBox::drop-down {{ width: 22px; border: none; }}
QComboBox::down-arrow {{ image: url("{down}"); width: 10px; height: 10px; }}
QComboBox QAbstractItemView {{ background: {t.surface}; color: {t.text}; selection-background-color: {t.selection}; selection-color: {t.selection_text}; border: 1px solid {t.separator}; padding: 4px; }}
QComboBox QAbstractItemView::item {{ padding: 4px 8px; min-height: 24px; }}
QSpinBox, QDoubleSpinBox, QDateTimeEdit {{ padding: 2px 2px 2px 6px; padding-right: 22px; }}
QSpinBox::up-button, QDoubleSpinBox::up-button, QDateTimeEdit::up-button {{ subcontrol-origin: border; subcontrol-position: top right; width: 20px; border: none; }}
QSpinBox::down-button, QDoubleSpinBox::down-button, QDateTimeEdit::down-button {{ subcontrol-origin: border; subcontrol-position: bottom right; width: 20px; border: none; }}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow, QDateTimeEdit::up-arrow {{ image: url("{up}"); width: 10px; height: 7px; }}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow, QDateTimeEdit::down-arrow {{ image: url("{down}"); width: 10px; height: 7px; }}
QDateTimeEdit::drop-down {{ subcontrol-origin: padding; subcontrol-position: top right; width: 20px; border: none; }}
QCheckBox, QRadioButton {{ spacing: 7px; min-height: 28px; }}
QCheckBox::indicator, QRadioButton::indicator {{ width: 16px; height: 16px; background: {t.surface}; border: 1px solid {t.border}; border-radius: 4px; }}
QRadioButton::indicator {{ border-radius: 9px; }}
QCheckBox::indicator:checked, QCheckBox::indicator:indeterminate, QRadioButton::indicator:checked {{ background: {t.selection}; border-color: {t.selection}; }}
QCheckBox::indicator:checked {{ image: url("{check}"); }}
QCheckBox::indicator:indeterminate {{ image: url("{minus}"); }}
QRadioButton::indicator:checked {{ image: url("{dot}"); }}
QCheckBox::indicator:disabled, QRadioButton::indicator:disabled {{ border-color: {t.disabled_text}; }}
QCheckBox::indicator:checked:disabled, QRadioButton::indicator:checked:disabled {{ background: {t.disabled_text}; }}
QCheckBox:focus, QRadioButton:focus {{ outline: 2px solid {t.focus}; }}
QTabWidget::pane {{ border: 1px solid {t.hairline}; border-radius: 6px; background: {t.surface}; }}
QTabWidget::tab-bar {{ alignment: left; }}
QTabBar {{ background: {t.window}; qproperty-drawBase: 0; border: none; }}
QTabBar::tab {{ background: transparent; color: {t.secondary}; border: 1px solid transparent; border-radius: 6px; height: 26px; min-height: 26px; max-height: 26px; padding: 0 22px 0 8px; margin: 0px 3px 0px 0px; min-width: 60px; max-width: 220px; font-size: {control}pt; }}
QTabBar::tab:selected {{ background: {t.surface}; color: {t.text}; font-weight: 600; border: 1px solid {t.hairline}; }}
QTabBar::tab:hover:!selected {{ background: {t.chrome_hover}; color: {t.text}; border-color: transparent; }}
QDialog QTabWidget::pane {{ border: 1px solid {t.hairline}; border-radius: 10px; background: {t.surface}; }}
QDialog QTabBar {{ background: transparent; qproperty-drawBase: 0; border: none; }}
QDialog QTabBar::tab {{ background: transparent; color: {t.secondary}; border: 1px solid transparent; border-radius: 7px; padding: 0 14px; margin: 0px 4px 0px 0px; min-width: 60px; max-width: 220px; font-size: {control}pt; }}
QDialog QTabBar::tab:selected {{ background: {t.surface}; color: {t.text}; font-weight: 600; border: 1px solid {t.hairline}; }}
QDialog QTabBar::tab:hover:!selected {{ background: {t.chrome_hover}; color: {t.text}; border-color: transparent; }}
FilePanel QTabWidget::pane {{ border: none; border-radius: 0px; background: transparent; }}
FilePanel QTabBar {{ background: transparent; qproperty-drawBase: 0; border: none; }}
FilePanel QTabBar::tab {{ background: transparent; color: {t.secondary}; border: none; border-radius: 7px; height: 28px; min-height: 28px; max-height: 28px; padding: 0 22px 0 10px; margin: 0px; min-width: 60px; max-width: 220px; font-size: {control}pt; }}
FilePanel QTabBar::tab:selected, FilePanel[activePanel="true"] QTabBar::tab:selected {{ background: transparent; color: {t.text}; border: none; font-weight: 600; }}
FilePanel QTabBar::tab:hover:!selected {{ background: transparent; color: {t.text}; border: none; }}
QTabBar::close-button {{ image: url("{close}"); width: 16px; height: 16px; border-radius: 8px; margin-right: 4px; }}
QTabBar::close-button:hover {{ background: {t.inactive}; border-radius: 8px; }}
QToolButton#TabBarNewTabButton {{ background: transparent; color: {t.secondary}; border: 1px solid transparent; border-radius: 6px; padding: 2px; }}
QToolButton#TabBarNewTabButton:hover {{ background: {t.chrome_hover}; color: {t.text}; }}
QToolButton#TabBarNewTabButton:pressed {{ background: {t.inactive}; color: {t.text}; }}
QToolButton#TabBarNewTabButton:focus {{ border: 2px solid {t.focus}; }}
/* Compact drive chip inside #PanelNavigationRow */
QComboBox#DriveComboBox {{ background: {t.pill_bg}; color: {t.text}; border: 1px solid {t.hairline}; border-radius: 6px; height: 20px; min-height: 20px; max-height: 20px; padding: 1px 2px 1px 7px; margin-right: 2px; font-size: {control}pt; }}
QComboBox#DriveComboBox:hover {{ background: {t.chrome_hover}; border-color: {t.separator}; }}
QComboBox#DriveComboBox:focus {{ border: 2px solid {t.focus}; padding: 0px 1px 0px 6px; }}
QComboBox#DriveComboBox::drop-down {{ subcontrol-origin: border; subcontrol-position: center right; width: 18px; border: none; }}
QComboBox#DriveComboBox::down-arrow {{ image: url("{down}"); width: 10px; height: 10px; }}
#DriveCornerContainer {{ background: transparent; border: none; }}
QTableView, QTableWidget, QTreeView, QListView {{ background: {t.surface}; color: {t.text}; alternate-background-color: {t.zebra}; selection-background-color: {t.selection}; selection-color: {t.selection_text}; gridline-color: {t.separator}; font-size: {font_size}pt; outline: 0; }}
QListWidget, QGroupBox QListWidget, QGroupBox QTableView, QGroupBox QTableWidget {{ background: {t.surface}; color: {t.text}; border: 1px solid {t.border}; border-radius: 6px; }}
QListWidget:disabled, QGroupBox QListWidget:disabled, QGroupBox QTableView:disabled, QGroupBox QTableWidget:disabled {{ color: {t.disabled_text}; background: {t.window}; border: 1px solid {t.border}; }}
QDialog QTableView, QDialog QTableWidget, QDialog QTreeView, QDialog QListWidget {{ background: {t.surface}; border: 1px solid {t.hairline}; border-radius: 10px; gridline-color: transparent; }}
QDialog QTableView:disabled, QDialog QTableWidget:disabled, QDialog QTreeView:disabled, QDialog QListWidget:disabled {{ color: {t.disabled_text}; background: {t.window}; border: 1px solid {t.hairline}; }}
QTableView::item, QTableWidget::item {{ border: none; padding: 2px 4px; }}
QHeaderView::section {{ background: {t.header}; color: {t.secondary}; font-weight: 500; border: none; border-bottom: 1px solid {t.hairline}; padding: 5px 4px; min-height: 20px; font-size: {control}pt; }}
QHeaderView::section:hover {{ background: {t.hover}; color: {t.text}; }}
QDialog QHeaderView::section {{ background: {t.header}; color: {t.secondary}; border-bottom: 1px solid {t.hairline}; padding: 6px 8px; }}
QTreeView#DirTreeSidebar {{ background: {t.sidebar}; color: {t.text}; border: none; border-right: 1px solid {t.hairline}; outline: 0; padding: 4px 0; font-size: {control}pt; }}
QTreeView#DirTreeSidebar::branch {{ background: transparent; border-image: none; image: none; }}
#FinderSidebarContainer {{ background: {t.sidebar}; border: none; border-right: 1px solid {t.hairline}; }}
#SidebarPlacesScroll, #SidebarPlacesScroll > QWidget > QWidget, #SidebarPlacesContent, #SidebarFoldersContainer {{ background: {t.sidebar}; border: none; }}
#SidebarVerticalSplitter::handle {{ background: {t.hairline}; height: 1px; }}
#FinderSidebarContainer QTreeView#DirTreeSidebar {{ border-right: none; padding: 2px 0; }}
#optionsSidebarPane {{ background: {t.sidebar}; border: none; border-right: 1px solid {t.hairline}; }}
QListWidget#optionsCategoryList {{ background: transparent; border: none; outline: 0; padding: 4px; font-size: {control}pt; }}
QListWidget#optionsCategoryList::item {{ padding: 6px 10px; min-height: 24px; border-radius: 6px; }}
QListWidget#optionsCategoryList::item:selected {{ background: {t.file_current}; color: {t.file_current_text}; font-weight: 600; }}
QMenu {{ background: {t.surface}; color: {t.text}; border: 1px solid {t.hairline}; border-radius: 8px; padding: 5px 0; font-size: {control}pt; }}
QMenu::item {{ padding: 5px 20px 5px 10px; margin: 1px 5px; border-radius: 5px; }}
QMenu::item:selected {{ background: {t.selection}; color: {t.selection_text}; }}
QMenu::item:disabled {{ color: {t.disabled_text}; }}
QMenu::separator {{ height: 1px; background: {t.hairline}; margin: 4px 10px; }}
QFrame#DialogCard {{ background: {t.surface}; border: 1px solid {t.hairline}; border-radius: 10px; }}
QGroupBox {{ background: {t.surface}; color: {t.text}; border: 1px solid {t.hairline}; border-radius: 10px; margin-top: 22px; padding: 14px 12px 12px 12px; font-size: {control}pt; }}
QGroupBox::title {{ subcontrol-origin: margin; subcontrol-position: top left; left: 4px; padding: 0 4px; font-weight: 600; color: {t.secondary}; }}
QFrame#DialogHairline {{ background: {t.hairline}; border: none; min-height: 1px; max-height: 1px; }}
QLabel#SheetHeadingLabel {{ font-size: {font_size}pt; font-weight: 600; color: {t.text}; }}
QMessageBox QLabel#qt_msgbox_informativelabel {{ color: {t.secondary}; font-size: {control}pt; }}
#ConnectionSidebarPane {{ background: {t.sidebar}; border: none; border-right: 1px solid {t.hairline}; }}
QListWidget#ConnectionSidebarList {{ background: transparent; border: none; outline: 0; padding: 4px 0; }}
QToolBar#DiffToolbar {{ background: {t.window}; border: none; border-bottom: 1px solid {t.hairline}; padding: 4px 8px; spacing: 4px; }}
QToolBar#DiffToolbar QPushButton {{ background: transparent; color: {t.text}; border: 1px solid transparent; border-radius: 6px; padding: 4px 9px; min-height: 22px; }}
QToolBar#DiffToolbar QPushButton:hover {{ background: {t.chrome_hover}; border-color: {t.hairline}; }}
QToolBar#DiffToolbar QPushButton:pressed {{ background: {t.inactive}; }}
QToolBar#DiffToolbar QPushButton:disabled {{ color: {t.disabled_text}; }}
QLabel#DiffPaneHeader {{ background: {t.header}; color: {t.text}; border: none; border-bottom: 1px solid {t.hairline}; padding: 6px 10px; font-weight: 600; font-size: {control}pt; }}
QStatusBar#DiffStatusBar {{ background: {t.window}; color: {t.secondary}; border-top: 1px solid {t.hairline}; font-size: {caption}pt; }}
QTableWidget#SyncDiffTable {{ border: 1px solid {t.hairline}; border-radius: 8px; gridline-color: transparent; }}
QToolTip {{ background: {t.surface}; color: {t.text}; border: 1px solid {t.hairline}; border-radius: 8px; padding: 5px 10px; qproperty-margin: 0; font-size: {caption}pt; }}
QSlider::groove:horizontal {{ height: 4px; background: {t.separator}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {t.accent}; border-radius: 2px; }}
QSlider::handle:horizontal {{ width: 14px; margin: -5px 0; background: {t.surface}; border: 1px solid {t.border}; border-radius: 7px; }}
QProgressBar {{ background: {t.inactive}; color: {t.text}; border: none; border-radius: 3px; text-align: center; }}
QProgressBar::chunk {{ background: {t.accent}; border-radius: 3px; }}
QScrollBar:vertical {{ background: transparent; width: 8px; margin: 2px 1px; }}
QScrollBar:horizontal {{ background: transparent; height: 8px; margin: 1px 2px; }}
QScrollBar::handle {{ background: {t.separator}; border-radius: 3px; min-height: 24px; min-width: 24px; }}
QScrollBar::handle:hover {{ background: {t.secondary}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
#PanelNavigationRow {{ background: {t.surface}; border: none; border-bottom: 1px solid {t.hairline}; }}
#FKeysWidget {{ background: {t.window}; }}
#StatusContainer {{ background: {t.surface}; border: none; border-top: 1px solid {t.hairline}; }}
#StatusContainer[bottomTabs="true"] {{ background: {t.window}; border: none; }}
#StatusLabel, #MaskStatusLabel, #QuickStatusLabel, #CmdPrompt {{ color: {t.secondary}; font-size: {caption}pt; }}
#CmdLineWidget {{ background: {t.window}; border: none; }}
#FKeyButton {{ background: {t.surface}; color: {t.text}; border: 1px solid {t.hairline}; border-radius: 6px; padding: 3px 6px; min-height: 22px; font-size: {caption}pt; }}
#FKeyButton:hover {{ background: {t.chrome_hover}; border-color: {t.separator}; }}
#FKeyButton:pressed {{ background: {t.file_current}; color: {t.file_current_text}; border-color: {t.focus}; }}
#FKeyButton:focus {{ border: 2px solid {t.focus}; padding: 2px 5px; }}
#FKeyButton:disabled {{ color: {t.disabled_text}; background: {t.window}; border-color: {t.separator}; }}
#QuickSearchOverlay {{ background: {t.window}; border: 1px solid {t.border}; border-radius: 6px; padding: 3px; }}
"""
