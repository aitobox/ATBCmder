"""Tests for Wave 1 Stylish dialog design system, shared chrome, and segmented control."""
from __future__ import annotations

import inspect

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QImage, QPalette
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFrame,
    QLineEdit,
    QTextEdit,
    QVBoxLayout,
)

from atbcmder.core.theme_manager import CLASSIC_QSS, ThemeManager
from atbcmder.core.theme_metrics import font_px
from atbcmder.core.theme_styles import build_stylish_qss
from atbcmder.core.theme_tokens import AppearanceState, resolve_tokens
from atbcmder.ui.dialog_chrome import DialogCardFrame, DialogHeaderBar
from atbcmder.ui.segmented_control import MacSegmentedControl


def _pixel_hex(image: QImage, x: int, y: int) -> str:
    dpr = image.devicePixelRatio()
    return image.pixelColor(round(x * dpr), round(y * dpr)).name().upper()


def _close_color(a: QColor, b: QColor, tol: int = 8) -> bool:
    return (
        abs(a.red() - b.red()) <= tol
        and abs(a.green() - b.green()) <= tol
        and abs(a.blue() - b.blue()) <= tol
    )


# ---------------------------------------------------------------------------
# DialogHeaderBar
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("mode", ["light", "dark"])
def test_dialog_header_bar_symbol_badge_stylish_and_classic_fallback(
    qapp, qtbot, mode: str
) -> None:
    tm = ThemeManager.instance()
    tm.apply("stylish", mode)
    tokens = tm.tokens()

    header = DialogHeaderBar(
        symbol_name="search",
        title="Find Files",
        subtitle="Search across folders",
    )
    qtbot.addWidget(header)
    header.show()
    qapp.processEvents()

    assert header.title_label.text() == "Find Files"
    assert header.subtitle_label.text() == "Search across folders"
    assert not header.subtitle_label.isHidden()
    assert f"font-size: {font_px('title3')}px" in header.title_label.styleSheet()
    assert tokens.text in header.title_label.styleSheet()
    assert tokens.secondary in header.subtitle_label.styleSheet()
    assert f"font-size: {font_px('footnote')}px" in header.subtitle_label.styleSheet()

    # In Stylish mode, the 36x36 rounded-square badge fills with tokens.file_current.
    pm = header.icon_label.pixmap()
    assert not pm.isNull()
    img = pm.toImage()
    dpr = img.devicePixelRatio()
    assert round(img.width() / dpr) == DialogHeaderBar.ICON_SIZE
    assert round(img.height() / dpr) == DialogHeaderBar.ICON_SIZE
    # Interior near top-left (inside r=10 corner) is filled with tokens.file_current
    assert _close_color(
        img.pixelColor(round(6 * dpr), round(6 * dpr)),
        QColor(tokens.file_current),
    )
    # Top edge midpoint is the 1px hairline border
    assert _close_color(
        img.pixelColor(round(18 * dpr), 0),
        QColor(tokens.hairline),
        tol=16,
    )

    # Updating symbol_name re-renders cleanly.
    header.set_symbol_name("settings")
    qapp.processEvents()
    assert not header.icon_label.pixmap().isNull()

    # In Classic mode, suppress rounded-square tinted tile and keep header visible.
    tm.apply("classic", mode)
    qapp.processEvents()
    assert not header.isHidden()
    assert not header.title_label.isHidden()
    assert not header.subtitle_label.isHidden()
    classic_pm = header.icon_label.pixmap()
    assert not classic_pm.isNull()
    classic_img = classic_pm.toImage()
    c_dpr = classic_img.devicePixelRatio()
    assert round(classic_img.width() / c_dpr) == DialogHeaderBar.CLASSIC_ICON_SIZE
    assert classic_img.pixelColor(0, 0).alpha() == 0

    tm.apply("stylish", "light")


def test_dialog_header_bar_protocol_badge_and_classic_fallback(qapp, qtbot) -> None:
    tm = ThemeManager.instance()
    tm.apply("stylish", "dark")
    tokens = tm.tokens()

    header = DialogHeaderBar(
        "sftp",
        "Connect to Server",
        "Encrypted SSH file transfer",
        icon_is_protocol=True,
    )
    qtbot.addWidget(header)
    header.show()
    qapp.processEvents()

    pm = header.icon_label.pixmap()
    assert not pm.isNull()
    img = pm.toImage()
    dpr = img.devicePixelRatio()
    assert round(img.width() / dpr) == DialogHeaderBar.ICON_SIZE
    assert _close_color(
        img.pixelColor(round(6 * dpr), round(6 * dpr)),
        QColor(tokens.file_current),
    )

    # Switching protocol updates icon without losing badge.
    header.set_icon_kind("webdav")
    qapp.processEvents()
    assert not header.icon_label.pixmap().isNull()

    # Classic renders plain 24x24 protocol icon with transparent corners.
    tm.apply("classic", "dark")
    qapp.processEvents()
    c_img = header.icon_label.pixmap().toImage()
    c_dpr = c_img.devicePixelRatio()
    assert round(c_img.width() / c_dpr) == DialogHeaderBar.CLASSIC_ICON_SIZE
    assert c_img.pixelColor(0, 0).alpha() == 0

    tm.apply("stylish", "light")


def test_dialog_header_bar_alert_badge_is_circular_without_square_wrapper(
    qapp, qtbot
) -> None:
    tm = ThemeManager.instance()
    tm.apply("stylish", "light")
    tokens = tm.tokens()

    # Positional backward-compatible call used by OverwriteDialog / DirConflictDialog.
    header = DialogHeaderBar("conflict", "File exists", "Overwrite?")
    qtbot.addWidget(header)
    header.show()
    qapp.processEvents()

    img = header.icon_label.pixmap().toImage()
    dpr = img.devicePixelRatio()
    # A circular alert badge leaves corner (4, 4) transparent instead of a file_current square.
    corner = img.pixelColor(round(4 * dpr), round(4 * dpr))
    assert corner.alpha() == 0
    assert not _close_color(corner, QColor(tokens.file_current))


def test_dialog_header_bar_empty_icon_hides_icon_label(qapp, qtbot) -> None:
    ThemeManager.instance().apply("stylish", "light")
    header = DialogHeaderBar(title="Plain Header", subtitle="")
    qtbot.addWidget(header)
    assert header.icon_label.isHidden()
    assert header.subtitle_label.isHidden()

    header.set_subtitle("Now visible")
    assert not header.subtitle_label.isHidden()


# ---------------------------------------------------------------------------
# DialogCardFrame
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("mode", ["light", "dark"])
def test_dialog_card_frame_stylish_surface_and_classic_neutral(
    qapp, qtbot, mode: str
) -> None:
    tm = ThemeManager.instance()
    tm.apply("stylish", mode)
    tokens = tm.tokens()

    dlg = QDialog()
    qtbot.addWidget(dlg)
    dlg.resize(360, 220)
    outer = QVBoxLayout(dlg)
    card = DialogCardFrame(dlg)
    card.setMinimumHeight(120)
    card_layout = QVBoxLayout(card)
    edit = QLineEdit("hello", card)
    combo = QComboBox(card)
    combo.setEditable(True)
    combo.addItem("alpha")
    card_layout.addWidget(edit)
    card_layout.addWidget(combo)
    outer.addWidget(card)

    assert card.objectName() == "DialogCard"
    assert card.frameShape() == QFrame.Shape.NoFrame

    dlg.show()
    qapp.processEvents()

    # In Stylish mode, card paints tokens.surface and border tokens.hairline.
    card_img = card.grab().toImage()
    assert _close_color(
        card_img.pixelColor(round(card.width() * 0.5 * card_img.devicePixelRatio()), round(4 * card_img.devicePixelRatio())),
        QColor(tokens.surface),
        tol=6,
    )
    # Editable QComboBox embedded QLineEdit remains borderless inside DialogCardFrame.
    inner_edit = combo.lineEdit()
    assert inner_edit is not None
    assert inner_edit.contentsRect().left() <= 2

    # Switching to Classic removes the Stylish card styling cleanly.
    tm.apply("classic", mode)
    qapp.processEvents()
    assert card.testAttribute(Qt.WidgetAttribute.WA_StyledBackground) is False

    tm.apply("stylish", "light")


# ---------------------------------------------------------------------------
# MacSegmentedControl
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("mode", ["light", "dark"])
def test_segmented_control_uses_stylish_tokens_and_no_hardcoded_colors(
    qapp, qtbot, mode: str
) -> None:
    source = inspect.getsource(MacSegmentedControl.paintEvent)
    assert "QColor(255" not in source
    assert "QColor(0," not in source

    tm = ThemeManager.instance()
    tm.apply("stylish", mode)
    tokens = tm.tokens()

    ctrl = MacSegmentedControl(["List", "Details", "Thumbs"])
    ctrl.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    qtbot.addWidget(ctrl)
    ctrl.resize(240, 32)
    ctrl.show()
    qapp.processEvents()

    img = ctrl.grab().toImage()
    # Active segment 0 interior (away from centered text) shows tokens.surface.
    assert _pixel_hex(img, 10, 16) == tokens.surface
    # Inactive segment 2 interior (away from centered text) shows tokens.pill_bg.
    assert _pixel_hex(img, 230, 16) == tokens.pill_bg
    # Track top rim uses tokens.hairline.
    dpr = img.devicePixelRatio()
    assert _close_color(
        img.pixelColor(round(120 * dpr), 0),
        QColor(tokens.hairline),
        tol=16,
    )

    tm.apply("stylish", "light")


# ---------------------------------------------------------------------------
# build_stylish_qss invariants
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("dark", [False, True])
def test_stylish_qss_normal_vs_high_contrast_control_borders(dark: bool) -> None:
    normal_tokens = resolve_tokens(AppearanceState(dark=dark, high_contrast=False))
    hc_tokens = resolve_tokens(AppearanceState(dark=dark, high_contrast=True))
    assert normal_tokens.hairline != normal_tokens.border
    assert hc_tokens.hairline == hc_tokens.border

    normal_qss = build_stylish_qss(normal_tokens)
    hc_qss = build_stylish_qss(hc_tokens)

    normal_input = next(
        line for line in normal_qss.splitlines() if line.startswith("QLineEdit, QComboBox,")
    )
    hc_input = next(
        line for line in hc_qss.splitlines() if line.startswith("QLineEdit, QComboBox,")
    )
    assert f"border: 1px solid {normal_tokens.separator};" in normal_input
    assert "border-radius: 8px;" in normal_input
    assert f"border: 1px solid {hc_tokens.border};" in hc_input

    normal_btn = next(
        line for line in normal_qss.splitlines() if line.startswith("QPushButton {")
    )
    hc_btn = next(
        line for line in hc_qss.splitlines() if line.startswith("QPushButton {")
    )
    assert f"border: 1px solid {normal_tokens.separator};" in normal_btn
    assert "border-radius: 8px;" in normal_btn
    assert f"border: 1px solid {hc_tokens.border};" in hc_btn


def test_stylish_qss_dialog_selectors_and_isolation_invariants(qapp, qtbot) -> None:
    tokens = resolve_tokens(AppearanceState(dark=False))
    qss = build_stylish_qss(tokens)

    # DialogCard, Options sidebar, Dialog tabs, Dialog views, and zebra striping.
    assert f"QFrame#DialogCard {{ background: {tokens.surface}; border: 1px solid {tokens.hairline}; border-radius: 10px; }}" in qss
    assert f"#optionsSidebarPane {{ background: {tokens.sidebar};" in qss
    assert f"border-right: 1px solid {tokens.hairline};" in qss
    assert f"QListWidget#optionsCategoryList::item:selected {{ background: {tokens.file_current}; color: {tokens.file_current_text}; font-weight: 600; }}" in qss
    assert "QListWidget#optionsCategoryList { background: transparent; border: none;" in qss
    assert "QListWidget#ConnectionSidebarList { background: transparent; border: none;" in qss
    assert f"alternate-background-color: {tokens.zebra};" in qss
    assert f"QDialog QTableView, QDialog QTableWidget, QDialog QTreeView, QDialog QListWidget {{ background: {tokens.surface}; border: 1px solid {tokens.hairline}; border-radius: 10px; gridline-color: transparent; }}" in qss
    assert f"QDialog QHeaderView::section {{ background: {tokens.header}; color: {tokens.secondary}; border-bottom: 1px solid {tokens.hairline}; padding: 6px 8px; }}" in qss
    assert f"QDialog QTabWidget::pane {{ border: 1px solid {tokens.hairline}; border-radius: 10px; background: {tokens.surface}; }}" in qss
    assert "QDialog QTabBar::tab {" in qss
    assert "border-radius: 7px; padding: 0 14px;" in qss

    # Isolation: main FilePanel tab/header, DriveComboBox, FKeyButton, and CLASSIC_QSS untouched.
    main_header = next(
        line for line in qss.splitlines() if line.startswith("QHeaderView::section {")
    )
    assert "padding: 5px 4px;" in main_header
    file_panel_pane = next(
        line for line in qss.splitlines() if line.startswith("FilePanel QTabWidget::pane {")
    )
    assert "border: none; border-radius: 0px; background: transparent;" in file_panel_pane
    fkey = next(line for line in qss.splitlines() if line.startswith("#FKeyButton {"))
    assert f"border: 1px solid {tokens.hairline}; border-radius: 6px;" in fkey
    drive = next(
        line for line in qss.splitlines() if line.startswith("QComboBox#DriveComboBox {")
    )
    assert f"background: {tokens.pill_bg};" in drive
    assert "border-radius: 6px;" in drive

    # Recessed card inputs + transparent QComboBox QLineEdit inside DialogCard / QGroupBox.
    assert "QFrame#DialogCard QLineEdit" in qss
    assert f"background: {tokens.zebra};" in qss
    assert "QFrame#DialogCard QComboBox QLineEdit" in qss

    # CLASSIC_QSS untouched.
    assert "DialogCard" not in CLASSIC_QSS
    assert "optionsSidebarPane" not in CLASSIC_QSS

    # Bare QTextEdit palette must remain un-overridden.
    prev = qapp.styleSheet()
    try:
        editor = QTextEdit()
        qtbot.addWidget(editor)
        pal = editor.palette()
        pal.setColor(QPalette.ColorRole.Base, QColor("#123456"))
        editor.setPalette(pal)
        qapp.setStyleSheet(qss)
        editor.show()
        qapp.processEvents()
        assert editor.palette().color(QPalette.ColorRole.Base).name() == "#123456"
    finally:
        qapp.setStyleSheet(prev)
