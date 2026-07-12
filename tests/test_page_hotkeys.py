import pytest
from unittest.mock import patch, MagicMock
from PySide6.QtWidgets import QDialog, QMessageBox
from atbcmder.ui.options.page_hotkeys import HotkeysPage
from atbcmder.core.config import Config

@pytest.fixture(autouse=True)
def _isolate_config(tmp_path, monkeypatch):
    """Isolate config to a temp file so tests don't pollute the real config."""
    import atbcmder.core.config as cfg_mod
    monkeypatch.setattr(cfg_mod, "_CONFIG_DIR", tmp_path)
    monkeypatch.setattr(cfg_mod, "_CONFIG_FILE", tmp_path / "test_config.xml")
    Config._instance = None
    yield
    Config._instance = None

def test_hotkeys_page_contexts(qtbot):
    page = HotkeysPage()
    qtbot.addWidget(page)
    
    # Verify combo box items
    expected_contexts = ["Main", "FilePanel", "Viewer", "Editor", "Differ", "FindFiles", "MultiRename"]
    combo_items = [page.context_combo.itemText(i) for i in range(page.context_combo.count())]
    assert combo_items == expected_contexts
    
    # Verify local bindings dictionary loaded all contexts
    assert list(page._bindings.keys()) == expected_contexts

def test_hotkeys_page_load_save(qtbot):
    page = HotkeysPage()
    qtbot.addWidget(page)
    
    # Should run load and save without crash
    page.load_settings()
    page.save_settings()

def test_conflict_on_add_overwrite(qtbot):
    page = HotkeysPage()
    qtbot.addWidget(page)
    
    page._bindings["Main"] = {"Ctrl+P": "cm_Edit"}
    page.context_combo.setCurrentText("Main")
    
    with patch("atbcmder.ui.options.page_hotkeys.HotkeyEditDialog") as MockDlgClass, \
         patch("PySide6.QtWidgets.QMessageBox.question") as mock_question:
        
        mock_dlg = MagicMock()
        mock_dlg.exec.return_value = QDialog.DialogCode.Accepted
        mock_dlg.get_data.return_value = ("Ctrl+P", "cm_PackFiles")
        MockDlgClass.return_value = mock_dlg
        
        mock_question.return_value = QMessageBox.StandardButton.Yes
        
        page._on_add()
        
        # MessageBox question should have been prompted
        mock_question.assert_called_once()
        # Bindings should be overwritten
        assert page._bindings["Main"]["Ctrl+P"] == "cm_PackFiles"

def test_conflict_on_add_cancel(qtbot):
    page = HotkeysPage()
    qtbot.addWidget(page)
    
    page._bindings["Main"] = {"Ctrl+P": "cm_Edit"}
    page.context_combo.setCurrentText("Main")
    
    with patch("atbcmder.ui.options.page_hotkeys.HotkeyEditDialog") as MockDlgClass, \
         patch("PySide6.QtWidgets.QMessageBox.question") as mock_question:
        
        mock_dlg = MagicMock()
        mock_dlg.exec.return_value = QDialog.DialogCode.Accepted
        mock_dlg.get_data.return_value = ("Ctrl+P", "cm_PackFiles")
        MockDlgClass.return_value = mock_dlg
        
        mock_question.return_value = QMessageBox.StandardButton.No
        
        page._on_add()
        
        mock_question.assert_called_once()
        # Bindings should NOT change
        assert page._bindings["Main"]["Ctrl+P"] == "cm_Edit"

def test_conflict_on_edit_overwrite(qtbot):
    page = HotkeysPage()
    qtbot.addWidget(page)
    
    page._bindings["Main"] = {"Ctrl+E": "cm_Edit", "Ctrl+P": "cm_PackFiles"}
    page.context_combo.setCurrentText("Main")
    # Refresh table to populate rows
    page._on_context_changed("Main")
    
    # Select the row for Ctrl+E (row 0 in sorted bindings: Ctrl+E is before Ctrl+P)
    page.table.selectRow(0)
    
    with patch("atbcmder.ui.options.page_hotkeys.HotkeyEditDialog") as MockDlgClass, \
         patch("PySide6.QtWidgets.QMessageBox.question") as mock_question:
        
        mock_dlg = MagicMock()
        mock_dlg.exec.return_value = QDialog.DialogCode.Accepted
        # Edit Ctrl+E to become Ctrl+P with command cm_Edit
        mock_dlg.get_data.return_value = ("Ctrl+P", "cm_Edit")
        MockDlgClass.return_value = mock_dlg
        
        mock_question.return_value = QMessageBox.StandardButton.Yes
        
        page._on_edit()
        
        mock_question.assert_called_once()
        # Ctrl+E should be removed, Ctrl+P should be updated to cm_Edit
        assert "Ctrl+E" not in page._bindings["Main"]
        assert page._bindings["Main"]["Ctrl+P"] == "cm_Edit"

def test_conflict_on_edit_cancel(qtbot):
    page = HotkeysPage()
    qtbot.addWidget(page)
    
    page._bindings["Main"] = {"Ctrl+E": "cm_Edit", "Ctrl+P": "cm_PackFiles"}
    page.context_combo.setCurrentText("Main")
    page._on_context_changed("Main")
    
    page.table.selectRow(0)
    
    with patch("atbcmder.ui.options.page_hotkeys.HotkeyEditDialog") as MockDlgClass, \
         patch("PySide6.QtWidgets.QMessageBox.question") as mock_question:
        
        mock_dlg = MagicMock()
        mock_dlg.exec.return_value = QDialog.DialogCode.Accepted
        mock_dlg.get_data.return_value = ("Ctrl+P", "cm_Edit")
        MockDlgClass.return_value = mock_dlg
        
        mock_question.return_value = QMessageBox.StandardButton.No
        
        page._on_edit()
        
        mock_question.assert_called_once()
        # Bindings should NOT change
        assert page._bindings["Main"]["Ctrl+E"] == "cm_Edit"
        assert page._bindings["Main"]["Ctrl+P"] == "cm_PackFiles"

def test_no_conflict_on_edit_same_key(qtbot):
    page = HotkeysPage()
    qtbot.addWidget(page)
    
    page._bindings["Main"] = {"Ctrl+E": "cm_Edit"}
    page.context_combo.setCurrentText("Main")
    page._on_context_changed("Main")
    
    page.table.selectRow(0)
    
    with patch("atbcmder.ui.options.page_hotkeys.HotkeyEditDialog") as MockDlgClass, \
         patch("PySide6.QtWidgets.QMessageBox.question") as mock_question:
        
        mock_dlg = MagicMock()
        mock_dlg.exec.return_value = QDialog.DialogCode.Accepted
        # Same key Ctrl+E, but change command to cm_EditFile
        mock_dlg.get_data.return_value = ("Ctrl+E", "cm_EditFile")
        MockDlgClass.return_value = mock_dlg
        
        page._on_edit()
        
        # QMessageBox should NOT be prompted
        mock_question.assert_not_called()
        assert page._bindings["Main"]["Ctrl+E"] == "cm_EditFile"
