"""
Tests for unified dialog button order across the application:
Ensures 'Yes' ('是') is always placed before 'No' ('否') in all confirmation dialogs,
and verifies return values and default button behavior.
"""
from __future__ import annotations

import pytest
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QDialogButtonBox,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from atbcmder.core import i18n
from atbcmder.core.i18n import retranslate_standard_buttons_in_widget, set_language, tr
from atbcmder.utils.qmessagebox_patch import (
    UnifiedDialogButtonStyle,
    _ensure_button_order,
    apply_unified_button_style,
)


@pytest.fixture(autouse=True)
def restore_language():
    yield
    set_language("en")


def _get_button_texts(widget: QMessageBox | QDialogButtonBox | QDialog) -> list[str]:
    """Helper to retrieve button texts in their actual visual layout order."""
    bb = None
    if isinstance(widget, QDialogButtonBox):
        bb = widget
    elif isinstance(widget, QMessageBox):
        bb = widget.findChild(QDialogButtonBox)
    elif hasattr(widget, "findChild"):
        bb = widget.findChild(QDialogButtonBox)

    if not bb or not bb.layout():
        return []
    lay = bb.layout()
    res = []
    for i in range(lay.count()):
        item = lay.itemAt(i)
        w = item.widget() if item else None
        if isinstance(w, QPushButton):
            res.append(w.text())
    return res


def test_qmessagebox_yes_before_no_in_english(qapp):
    """QMessageBox with Yes|No must have 'Yes' before 'No' in visual layout order."""
    apply_unified_button_style(qapp)
    set_language("en")

    msg = QMessageBox()
    msg.setWindowTitle("Confirm")
    msg.setText("Do you want to proceed?")
    msg.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)

    _ensure_button_order(msg)
    texts = _get_button_texts(msg)
    assert len(texts) == 2
    assert "Yes" in texts[0]
    assert "No" in texts[1]


def test_qmessagebox_yes_before_no_in_chinese(qapp):
    """In Chinese, QMessageBox Yes|No buttons must show '是' before '否'."""
    apply_unified_button_style(qapp)
    set_language("zh_CN")

    msg = QMessageBox()
    msg.setWindowTitle(tr("Confirm"))
    msg.setText(tr("Do you want to proceed?"))
    msg.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)

    _ensure_button_order(msg)
    retranslate_standard_buttons_in_widget(msg)
    _ensure_button_order(msg)

    texts = _get_button_texts(msg)
    assert len(texts) == 2
    assert "是" in texts[0]
    assert "否" in texts[1]


def test_qdialogbuttonbox_yes_before_no(qapp):
    """Standalone QDialogButtonBox with Yes|No must order Yes before No."""
    apply_unified_button_style(qapp)

    box = QDialogButtonBox(QDialogButtonBox.StandardButton.Yes | QDialogButtonBox.StandardButton.No)
    _ensure_button_order(box)
    texts = _get_button_texts(box)
    assert len(texts) == 2
    assert "Yes" in texts[0]
    assert "No" in texts[1]


def test_qdialogbuttonbox_ok_before_cancel(qapp):
    """Standalone QDialogButtonBox with Ok|Cancel must order Ok before Cancel."""
    apply_unified_button_style(qapp)

    box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
    texts = _get_button_texts(box)
    assert len(texts) == 2
    assert "OK" in texts[0]
    assert "Cancel" in texts[1]


def test_multi_button_order_with_yes_to_all(qapp):
    """Multi-button confirmation must place Yes and YesToAll before No and Cancel."""
    apply_unified_button_style(qapp)

    msg = QMessageBox()
    msg.setStandardButtons(
        QMessageBox.StandardButton.Yes
        | QMessageBox.StandardButton.YesToAll
        | QMessageBox.StandardButton.No
        | QMessageBox.StandardButton.Cancel
    )
    _ensure_button_order(msg)
    texts = _get_button_texts(msg)
    assert len(texts) == 4

    # Yes should appear before No and Cancel
    yes_idx = next(i for i, t in enumerate(texts) if "Yes" in t and "All" not in t)
    no_idx = next(i for i, t in enumerate(texts) if "No" in t)
    cancel_idx = next(i for i, t in enumerate(texts) if "Cancel" in t)

    assert yes_idx < no_idx
    assert yes_idx < cancel_idx


def test_button_clicks_preserve_return_values(qapp):
    """Reordering buttons inside layout does not affect their return codes."""
    apply_unified_button_style(qapp)

    msg = QMessageBox()
    msg.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
    _ensure_button_order(msg)

    yes_btn = msg.button(QMessageBox.StandardButton.Yes)
    assert yes_btn is not None
    QTimer.singleShot(10, yes_btn.click)
    res = msg.exec()
    assert res == QMessageBox.StandardButton.Yes

    msg2 = QMessageBox()
    msg2.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
    _ensure_button_order(msg2)

    no_btn = msg2.button(QMessageBox.StandardButton.No)
    assert no_btn is not None
    QTimer.singleShot(10, no_btn.click)
    res2 = msg2.exec()
    assert res2 == QMessageBox.StandardButton.No


def test_import_configuration_dialog_has_yes_before_no_and_default_yes(qapp):
    """The 'Import Configuration' dialog must have Yes on the left and default to Yes."""
    apply_unified_button_style(qapp)
    set_language("zh_CN")

    msg = QMessageBox()
    msg.setWindowTitle(tr("Import Configuration"))
    msg.setText(
        tr("Importing will replace all current XML settings and merge "
           "saved connection passwords and cloud tokens into your Keychain. Continue?")
    )
    msg.setIcon(QMessageBox.Icon.Warning)
    msg.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
    msg.setDefaultButton(QMessageBox.StandardButton.Yes)

    _ensure_button_order(msg)
    retranslate_standard_buttons_in_widget(msg)
    _ensure_button_order(msg)

    texts = _get_button_texts(msg)
    assert len(texts) == 2
    assert "是" in texts[0]
    assert "否" in texts[1]
    assert msg.defaultButton() == msg.button(QMessageBox.StandardButton.Yes)


def test_theme_manager_preserves_unified_button_style(qapp):
    """ThemeManager applying classic or stylish theme preserves WinLayout style hint."""
    from atbcmder.core.theme_manager import ThemeManager

    manager = ThemeManager.instance()
    for theme_name in ("classic", "stylish"):
        manager.apply(theme_name)
        assert qapp.style().styleHint(qapp.style().StyleHint.SH_DialogButtonLayout) == QDialogButtonBox.ButtonLayout.WinLayout.value
