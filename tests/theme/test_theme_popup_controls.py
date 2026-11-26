"""Popup tool buttons, checked buttons, combo editors and date inputs under the stylish QSS."""
from __future__ import annotations

import pytest
from PySide6.QtWidgets import (
    QComboBox, QDateTimeEdit, QPushButton, QStyle, QStyleOptionToolButton, QToolButton,
)

from atbcmder.core.theme_styles import build_stylish_qss
from atbcmder.core.theme_tokens import AppearanceState, resolve_tokens

THEMES = {"light": AppearanceState(), "dark": AppearanceState(dark=True)}


@pytest.fixture(params=sorted(THEMES))
def stylish(request, qapp):
    tokens = resolve_tokens(THEMES[request.param])
    previous = qapp.styleSheet()
    qapp.setStyleSheet(build_stylish_qss(tokens))
    yield tokens
    qapp.setStyleSheet(previous)


def _dark_fraction(widget, rect) -> float:
    image = widget.grab().toImage()
    ratio = image.devicePixelRatio()
    pixels = [image.pixelColor(round(x * ratio), round(y * ratio))
              for x in range(rect.left(), rect.right() + 1)
              for y in range(rect.top(), rect.bottom() + 1)]
    return sum(c.lightness() < 25 for c in pixels) / max(1, len(pixels))


def test_qss_covers_popup_checked_combo_and_datetime_rules():
    qss = build_stylish_qss(resolve_tokens(AppearanceState()))
    for selector in ("QToolButton::menu-button", "QToolButton::menu-arrow",
                     "QToolButton::menu-indicator", 'QDialog QToolButton[popupMode="1"]',
                     "QPushButton:checked", "QComboBox QLineEdit", "QDateTimeEdit::drop-down",
                     "QDateTimeEdit::up-button", "QDateTimeEdit:focus"):
        assert selector in qss, selector


def test_copy_dialog_split_button_has_no_black_menu_button(stylish, qapp, qtbot):
    from atbcmder.ui.copy_dialog import CopyDialog

    dlg = CopyDialog(sources=["/tmp/test.txt"], dest_dir="/tmp/dest", move=False)
    qtbot.addWidget(dlg)
    dlg.show()
    qapp.processEvents()
    tool = dlg.queue_tool
    assert tool.styleSheet() == ""
    option = QStyleOptionToolButton()
    tool.initStyleOption(option)
    rect = tool.style().subControlRect(QStyle.ComplexControl.CC_ToolButton, option,
                                       QStyle.SubControl.SC_ToolButtonMenu, tool)
    assert rect.isValid() and rect.width() > 0
    # Only the thin chevron may be dark; a solid black rectangle is the regression.
    assert _dark_fraction(tool, rect.adjusted(1, 1, -1, -1)) < 0.25
    # Matches the neighbouring push buttons' height.
    assert abs(tool.sizeHint().height() - dlg.cancel_btn.sizeHint().height()) <= 4


def test_checked_push_button_differs_from_unchecked(stylish, qapp, qtbot):
    buttons = []
    for checked in (False, True):
        btn = QPushButton("Options")
        btn.setCheckable(True)
        btn.setChecked(checked)
        btn.resize(120, 32)
        qtbot.addWidget(btn)
        btn.show()
        buttons.append(btn)
    qapp.processEvents()
    colors = [b.grab().toImage().pixelColor(10, 16).name() for b in buttons]
    assert colors[0] != colors[1]


def test_editable_combo_line_edit_has_no_nested_border(stylish, qapp, qtbot):
    combo = QComboBox()
    combo.setEditable(True)
    combo.addItem("Wide text")
    qtbot.addWidget(combo)
    combo.show()
    qapp.processEvents()
    edit = combo.lineEdit()
    assert edit.geometry().left() >= 0
    # The embedded editor must keep the full frame width (no 1px border + 8px padding of its own).
    assert edit.contentsRect().left() <= 2
    assert edit.textMargins().left() == 0


def test_datetime_edit_matches_spinbox_height(stylish, qapp, qtbot):
    from PySide6.QtWidgets import QSpinBox

    edit, spin = QDateTimeEdit(), QSpinBox()
    for w in (edit, spin):
        qtbot.addWidget(w)
        w.show()
    qapp.processEvents()
    assert abs(edit.sizeHint().height() - spin.sizeHint().height()) <= 2
    assert edit.font().pointSize() == spin.font().pointSize()


def test_instant_popup_tool_button_reserves_indicator_space(stylish, qapp, qtbot):
    plain, popup = QToolButton(), QToolButton()
    popup.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
    for b in (plain, popup):
        b.setText("Go")
        qtbot.addWidget(b)
        b.show()
    qapp.processEvents()
    assert popup.sizeHint().width() > plain.sizeHint().width()


def test_search_dialog_case_checkbox_does_not_overlap_content_input(qapp, qtbot, tmp_path):
    from atbcmder.ui.search_dlg import SearchDialog

    qapp.setStyleSheet(build_stylish_qss(resolve_tokens(AppearanceState())))
    try:
        dlg = SearchDialog(str(tmp_path))
        qtbot.addWidget(dlg)
        dlg.resize(900, 700)
        dlg.show()
        qapp.processEvents()
        top = dlg.case_sensitive_cb.mapTo(dlg, dlg.case_sensitive_cb.rect().topLeft()).y()
        bottom = dlg.content_input.mapTo(dlg, dlg.content_input.rect().bottomLeft()).y()
        assert bottom < top
    finally:
        qapp.setStyleSheet("")



def test_panel_navigation_more_button_keeps_icon_room(stylish, qapp, qtbot):
    """The fixed 28px panel "more" button must not lose icon room to popup padding."""
    from PySide6.QtCore import QSize
    from PySide6.QtWidgets import QWidget

    hints = []
    for name in ("PanelNavigationRow", "Elsewhere"):
        row = QWidget()
        row.setObjectName(name)
        btn = QToolButton(row)
        btn.setIconSize(QSize(18, 18))
        btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        qtbot.addWidget(row)
        row.show()
        hints.append(btn.sizeHint().width())
    qapp.processEvents()
    in_panel, elsewhere = hints
    assert in_panel < elsewhere
