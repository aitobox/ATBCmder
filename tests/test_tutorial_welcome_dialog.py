"""
Tests for TutorialWelcomeDialog.
"""

from unittest.mock import MagicMock, patch
from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import QDialog
from atbcmder.ui.tutorial import TutorialWelcomeDialog


def test_tutorial_welcome_dialog_modal_and_components(qtbot):
    dlg = TutorialWelcomeDialog()
    qtbot.addWidget(dlg)

    assert dlg.isModal()
    assert dlg.start_btn is not None
    assert dlg.later_btn is not None
    assert dlg.start_btn.isDefault()
    assert dlg.header_label is not None
    assert dlg.subtitle_label is not None
    assert dlg.reminder_label is not None
    assert dlg.icon_label is not None
    assert len(dlg.bullet_labels) == 8

    # Check that text is populated
    assert "ATBCmder" in dlg.header_label.text()
    assert len(dlg.subtitle_label.text()) > 0
    assert len(dlg.start_btn.text()) > 0
    assert len(dlg.later_btn.text()) > 0
    assert any(
        kw in dlg.reminder_label.text()
        for kw in ("Help", "Interactive Tutorial", "帮助", "教程")
    )


def test_tutorial_welcome_dialog_accept(qtbot):
    dlg = TutorialWelcomeDialog()
    qtbot.addWidget(dlg)

    assert dlg._unsubscribe_i18n is not None
    dlg.start_btn.click()
    assert dlg.result() == QDialog.DialogCode.Accepted
    assert dlg._unsubscribe_i18n is None


def test_tutorial_welcome_dialog_reject(qtbot):
    dlg = TutorialWelcomeDialog()
    qtbot.addWidget(dlg)

    assert dlg._unsubscribe_i18n is not None
    dlg.later_btn.click()
    assert dlg.result() == QDialog.DialogCode.Rejected
    assert dlg._unsubscribe_i18n is None


def test_tutorial_welcome_dialog_retranslate_ui(qtbot):
    dlg = TutorialWelcomeDialog()
    qtbot.addWidget(dlg)

    dlg.retranslate_ui()
    assert "ATBCmder" in dlg.header_label.text()
    assert len(dlg.bullet_labels) == 8
    for lbl in dlg.bullet_labels:
        assert len(lbl.text()) > 0


def test_tutorial_welcome_dialog_cleanup_on_close(qtbot):
    dlg = TutorialWelcomeDialog()
    qtbot.addWidget(dlg)

    assert dlg._unsubscribe_i18n is not None
    dlg.close()
    assert dlg._unsubscribe_i18n is None


def test_tutorial_welcome_dialog_theme_styles(qtbot):
    dlg = TutorialWelcomeDialog()
    qtbot.addWidget(dlg)

    # Test dark theme styling
    with patch.object(dlg, "_is_dark_theme", return_value=True):
        dlg._apply_theme_style()
        assert "#1E1E1E" in dlg.styleSheet()

    # Test light theme styling
    with patch.object(dlg, "_is_dark_theme", return_value=False):
        dlg._apply_theme_style()
        assert "#FAFAFC" in dlg.styleSheet()

    # Test changeEvent handles PaletteChange
    ev = QEvent(QEvent.Type.PaletteChange)
    dlg.changeEvent(ev)


def test_tutorial_welcome_dialog_with_custom_icon(qtbot):
    pix = QPixmap(32, 32)
    pix.fill(Qt.GlobalColor.red)
    icon = QIcon(pix)

    with patch("atbcmder.ui.tutorial.tutorial_welcome_dialog.get_app_icon", return_value=icon):
        dlg = TutorialWelcomeDialog()
        qtbot.addWidget(dlg)
        assert not dlg.icon_label.pixmap().isNull()
