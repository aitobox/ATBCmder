import pytest
from unittest.mock import patch, MagicMock
from PySide6.QtWidgets import QDialog, QMessageBox
from atbcmder.ui.options.page_hotkeys import HotkeysPage
from atbcmder.core.config import Config

@pytest.fixture(autouse=True)
def _isolate_config(tmp_path, monkeypatch):
    """Isolate config to a temp file so tests don't pollute the real config."""
    import atbcmder.core.config as cfg_mod
    import atbcmder.core.hotkeys as hk_mod
    monkeypatch.setenv("ATBCMDER_CONFIG_PATH", str(tmp_path))
    monkeypatch.setenv("ATMCMDER_CONFIG_PATH", str(tmp_path))
    monkeypatch.setattr(cfg_mod, "_CONFIG_DIR", tmp_path)
    monkeypatch.setattr(cfg_mod, "_CONFIG_FILE", tmp_path / "test_config.xml")
    monkeypatch.setattr(hk_mod, "hotkey_config_path", lambda: tmp_path / "atbcmder_hotkeys.xml")
    Config._instance = None
    hk_mod.HotkeyManager._reset_instance()
    yield
    Config._instance = None
    hk_mod.HotkeyManager._reset_instance()

def test_hotkeys_page_contexts(qtbot):
    from atbcmder.core.i18n import tr
    page = HotkeysPage()
    qtbot.addWidget(page)
    
    # Verify combo box items
    expected_contexts = [
        tr("Main"), tr("File Panel"), tr("Viewer"), tr("Editor"), 
        tr("Differ"), tr("Find Files"), tr("Multi-Rename Tool")
    ]
    combo_items = [page.context_combo.itemText(i) for i in range(page.context_combo.count())]
    
    # Depending on translation state, check either original or translated
    expected_contexts_orig = ["Main", "File Panel", "Viewer", "Editor", "Differ", "Find Files", "Multi-Rename Tool"]
    expected_contexts_internal = ["Main", "FilePanel", "Viewer", "Editor", "Differ", "FindFiles", "MultiRename"]
    assert combo_items == expected_contexts or combo_items == expected_contexts_orig
    
    # Verify local bindings dictionary loaded all contexts
    assert list(page._bindings.keys()) == expected_contexts_internal

def test_hotkeys_page_load_save(qtbot):
    import atbcmder.core.hotkeys as hk_mod

    page = HotkeysPage()
    qtbot.addWidget(page)

    page.load_settings()
    assert page.table.rowCount() > 0

    page._bindings["Main"]["Ctrl+Alt+Shift+Y"] = "cm_About"
    page.save_settings()

    hk_mod.HotkeyManager._reset_instance()

    fresh_page = HotkeysPage()
    qtbot.addWidget(fresh_page)
    fresh_page.load_settings()
    assert fresh_page._bindings["Main"].get("Ctrl+Alt+Shift+Y") == "cm_About"
    assert hk_mod.HotkeyManager().command_for_key("Ctrl+Alt+Shift+Y", "Main") == "cm_About"

def get_row_for_cmd(page, cmd):
    for i in range(page.table.rowCount()):
        if page.table.item(i, 0).text() == cmd:
            return i
    return -1

def test_conflict_on_edit_overwrite(qtbot):
    page = HotkeysPage()
    qtbot.addWidget(page)
    
    page._bindings["Main"] = {"Ctrl+E": "cm_Edit", "Ctrl+P": "cm_PackFiles"}
    page.context_combo.setCurrentText("Main")
    # Refresh table to populate rows
    page._on_context_changed("Main")
    
    row = get_row_for_cmd(page, "cm_Edit")
    page.table.selectRow(row)
    
    with patch("atbcmder.ui.options.page_hotkeys.HotkeyEditDialog") as MockDlgClass, \
         patch("PySide6.QtWidgets.QMessageBox.question") as mock_question:
        
        mock_dlg = MagicMock()
        mock_dlg.exec.return_value = QDialog.DialogCode.Accepted
        # Edit cm_Edit to use Ctrl+P (conflict with cm_PackFiles)
        mock_dlg.get_data.return_value = ("cm_Edit", "Ctrl+P", "")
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
    
    row = get_row_for_cmd(page, "cm_Edit")
    page.table.selectRow(row)
    
    with patch("atbcmder.ui.options.page_hotkeys.HotkeyEditDialog") as MockDlgClass, \
         patch("PySide6.QtWidgets.QMessageBox.question") as mock_question:
        
        mock_dlg = MagicMock()
        mock_dlg.exec.return_value = QDialog.DialogCode.Accepted
        mock_dlg.get_data.return_value = ("cm_Edit", "Ctrl+P", "")
        MockDlgClass.return_value = mock_dlg
        
        mock_question.return_value = QMessageBox.StandardButton.No
        
        page._on_edit()
        
        mock_question.assert_called_once()
        # Bindings should NOT change
        assert page._bindings["Main"].get("Ctrl+E") == "cm_Edit"
        assert page._bindings["Main"].get("Ctrl+P") == "cm_PackFiles"

def test_no_conflict_on_edit_same_key(qtbot):
    page = HotkeysPage()
    qtbot.addWidget(page)
    
    page._bindings["Main"] = {"Ctrl+E": "cm_Edit"}
    page.context_combo.setCurrentText("Main")
    page._on_context_changed("Main")
    
    row = get_row_for_cmd(page, "cm_Edit")
    page.table.selectRow(row)
    
    with patch("atbcmder.ui.options.page_hotkeys.HotkeyEditDialog") as MockDlgClass, \
         patch("PySide6.QtWidgets.QMessageBox.question") as mock_question:
        
        mock_dlg = MagicMock()
        mock_dlg.exec.return_value = QDialog.DialogCode.Accepted
        # Same key Ctrl+E, add a secondary key Ctrl+Shift+E
        mock_dlg.get_data.return_value = ("cm_Edit", "Ctrl+E", "Ctrl+Shift+E")
        MockDlgClass.return_value = mock_dlg
        
        page._on_edit()
        
        # QMessageBox should NOT be prompted
        mock_question.assert_not_called()
        assert page._bindings["Main"]["Ctrl+E"] == "cm_Edit"
        assert page._bindings["Main"]["Ctrl+Shift+E"] == "cm_Edit"


def test_hotkeys_page_saves_user_overrides_to_xml(qtbot, tmp_path, monkeypatch):
    import atbcmder.core.hotkeys as hk_mod
    monkeypatch.setattr(hk_mod, "hotkey_config_path", lambda: tmp_path / "atbcmder_hotkeys.xml")
    hk_mod.HotkeyManager._reset_instance()

    page = HotkeysPage()
    qtbot.addWidget(page)

    page._bindings["Main"]["Ctrl+Alt+Shift+Z"] = "cm_About"
    page.save_settings()

    xml_path = tmp_path / "atbcmder_hotkeys.xml"
    assert xml_path.exists()
    content = xml_path.read_text(encoding="utf-8")
    assert "Ctrl+Alt+Shift+Z" in content
    assert "cm_About" in content
    assert hk_mod.HotkeyManager().command_for_key("Ctrl+Alt+Shift+Z", "Main") == "cm_About"


def test_hotkeys_page_reset_defaults_saves_clean_xml(qtbot, tmp_path, monkeypatch):
    import atbcmder.core.hotkeys as hk_mod
    monkeypatch.setattr(hk_mod, "hotkey_config_path", lambda: tmp_path / "atbcmder_hotkeys.xml")
    hk_mod.HotkeyManager._reset_instance()

    page = HotkeysPage()
    qtbot.addWidget(page)

    page._bindings["Main"]["Ctrl+Alt+Shift+Z"] = "cm_About"
    page.save_settings()

    # Now reset Main context
    page.context_combo.setCurrentIndex(0)  # Main
    page._on_reset()
    page.save_settings()

    xml_path = tmp_path / "atbcmder_hotkeys.xml"
    assert xml_path.exists()
    content = xml_path.read_text(encoding="utf-8")
    assert "Ctrl+Alt+Shift+Z" not in content
    assert hk_mod.HotkeyManager().command_for_key("Ctrl+Alt+Shift+Z", "Main") is None

