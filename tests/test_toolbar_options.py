from typing import Any
from PySide6.QtWidgets import QDialog, QTreeWidget, QLineEdit, QRadioButton, QTreeWidgetItem
from PySide6.QtCore import Qt
from atbcmder.ui.options.options_dialog import OptionsDialog
from atbcmder.ui.options.page_toolbar import ToolbarOptionsPage
from atbcmder.core.toolbar_manager import ToolbarItem

def test_toolbar_page_in_options(qtbot: Any) -> None:
    """Test that the toolbar options page is registered in the OptionsDialog."""
    dialog = OptionsDialog()
    qtbot.addWidget(dialog)
    pages = dialog.findChildren(ToolbarOptionsPage)
    assert len(pages) > 0

def test_toolbar_tree_populated(qtbot: Any) -> None:
    page = ToolbarOptionsPage()
    qtbot.addWidget(page)
    tree = page.findChild(QTreeWidget)
    assert tree is not None
    assert tree.topLevelItemCount() > 5 # Default items

def test_properties_form_sync(qtbot: Any) -> None:
    page = ToolbarOptionsPage()
    qtbot.addWidget(page)
    
    # Select first item
    item = page.tree.topLevelItem(0)
    page.tree.setCurrentItem(item)
    # Assuming first item is a button (internal command)
    assert page.rb_int.isChecked()
    
    tooltip_edit = page.findChild(QLineEdit, "tooltip_edit")
    assert tooltip_edit is not None
    
    # Modify tooltip
    tooltip_edit.setText("New Tooltip")
    tooltip_edit.textEdited.emit("New Tooltip")
    assert item.text(0) == "New Tooltip"
    
    # Find a separator item
    sep_item = None
    for i in range(page.tree.topLevelItemCount()):
        it = page.tree.topLevelItem(i)
        if it.data(0, Qt.ItemDataRole.UserRole).item_type == "separator":
            sep_item = it
            break
            
    assert sep_item is not None
    page.tree.setCurrentItem(sep_item)
    assert page.rb_sep.isChecked()
    
    # Modify type (form -> tree)
    page.rb_ext.setChecked(True)
    assert sep_item.data(0, Qt.ItemDataRole.UserRole).item_type == "external"

def test_save_settings_serializes_tree(qtbot: Any, monkeypatch: Any) -> None:
    page = ToolbarOptionsPage()
    qtbot.addWidget(page)
    
    save_called = False
    def mock_save(*args: Any, **kwargs: Any) -> None:
        nonlocal save_called
        save_called = True
        
    monkeypatch.setattr(page.toolbar_mgr, 'save', mock_save)
    
    item = page.tree.topLevelItem(0)
    page.tree.setCurrentItem(item)
    page.rb_menu.setChecked(True)
    
    child_item = QTreeWidgetItem(item)
    child_data = ToolbarItem(item_type="button", command_id="cm_About")
    child_item.setData(0, Qt.ItemDataRole.UserRole, child_data)
    
    page.save_settings()
    
    assert save_called
    tb = page.toolbar_mgr.get_toolbar("main")
    assert tb is not None
    assert tb.items[0].item_type == "menu"
    assert len(tb.items[0].children) == 1
    assert tb.items[0].children[0].item_type == "button"
    assert tb.items[0].children[0].command_id == "cm_About"
