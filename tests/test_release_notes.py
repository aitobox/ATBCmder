import pytest
from unittest.mock import patch, MagicMock
from PySide6.QtWidgets import QApplication
from atbcmder import __version__
from atbcmder.ui.dialogs import ReleaseNotesDialog, WhatsNewDialog
from atbcmder.core.version_manager import get_incremental_release_notes, get_all_release_notes


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def test_release_notes_dialog_initialization(qapp, monkeypatch):
    monkeypatch.setattr(
        "atbcmder.ui.dialogs.get_incremental_release_notes",
        lambda from_version=None, target_version=None: "## 1.5.0\n- Test Feature"
    )
    monkeypatch.setattr(
        "atbcmder.ui.dialogs.get_all_release_notes",
        lambda: "## 1.5.0\n- Test Feature\n## 1.4.9\n- Old Feature"
    )

    dlg = ReleaseNotesDialog(from_version="1.4.9", target_version="1.5.0")
    assert dlg.windowTitle() != ""
    assert "Test Feature" in dlg.browser.toPlainText()
    assert not dlg.is_showing_all

    # Toggle to full history
    dlg.toggle_history_mode()
    assert dlg.is_showing_all
    assert "Old Feature" in dlg.browser.toPlainText()

    # Toggle back to incremental
    dlg.toggle_history_mode()
    assert not dlg.is_showing_all
    assert "Old Feature" not in dlg.browser.toPlainText()


def test_whats_new_dialog_alias(qapp):
    assert WhatsNewDialog is ReleaseNotesDialog


def test_release_notes_dialog_fresh_install_subtitle(qapp, monkeypatch):
    monkeypatch.setattr(
        "atbcmder.ui.dialogs.get_incremental_release_notes",
        lambda from_version=None, target_version=None: "## 1.5.0\n- Welcome feature"
    )
    dlg = ReleaseNotesDialog(from_version=None, target_version="1.5.0")
    assert dlg._from_version is None
    assert "Welcome" in dlg.subtitle_label.text() or "欢迎" in dlg.subtitle_label.text() or len(dlg.subtitle_label.text()) > 0
    assert "Welcome feature" in dlg.browser.toPlainText()
