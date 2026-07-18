from unittest.mock import patch
import pytest
from PySide6.QtWidgets import QApplication

from atbcmder.ui.dialogs import WhatsNewDialog
from atbcmder import __version__


@pytest.fixture
def app():
    _app = QApplication.instance()
    if not _app:
        _app = QApplication([])
    return _app


@patch('atbcmder.ui.dialogs.get_release_notes')
def test_whats_new_dialog_init(mock_get_release_notes, app):
    mock_get_release_notes.return_value = "# Release Notes"
    dialog = WhatsNewDialog()
    assert dialog.windowTitle() == "What's New in ATBCmder"
    assert dialog.browser.toMarkdown().strip() == "# Release Notes"
    mock_get_release_notes.assert_called_once_with(__version__)


@patch('atbcmder.ui.dialogs.get_release_notes')
def test_whats_new_dialog_fallback(mock_get_release_notes, app):
    mock_get_release_notes.return_value = ""
    dialog = WhatsNewDialog(version="0.0.0")
    expected_fallback = "No release notes found for version 0.0.0."
    assert expected_fallback in dialog.browser.toMarkdown()
    mock_get_release_notes.assert_called_once_with("0.0.0")


@patch('atbcmder.ui.dialogs.get_release_notes')
def test_whats_new_dialog_retranslate_ui(mock_get_release_notes, app):
    mock_get_release_notes.return_value = ""
    dialog = WhatsNewDialog(version="1.0.0")
    dialog.retranslate_ui()
    assert dialog.windowTitle() == "What's New in ATBCmder"
    assert dialog.ok_btn.text() == "OK"
    expected_fallback = "No release notes found for version 1.0.0."
    assert expected_fallback in dialog.browser.toMarkdown()
