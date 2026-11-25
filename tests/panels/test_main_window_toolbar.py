from typing import Any
from unittest.mock import patch, PropertyMock
from PySide6.QtWidgets import QApplication, QToolButton, QMenu
from atbcmder.ui.main_window import MainWindow
from atbcmder.core.toolbar_manager import ToolbarItem, ToolbarDef

def test_toolbar_menu_rendering(qtbot) -> None:
    win = MainWindow()
    qtbot.addWidget(win)
    
    # Override toolbar config
    menu_item = ToolbarItem(item_type="menu", tooltip="MyMenu", children=[
        ToolbarItem(item_type="button", command_id="cm_Refresh")
    ])
    win.toolbar_mgr._toolbars["main"] = ToolbarDef(name="main", items=[menu_item])
    win.populate_toolbar()
    
    QApplication.processEvents()
    menu_actions = [action for action in win.main_toolbar.actions() if action.menu()]
    assert len(menu_actions) == 1
    assert len(menu_actions[0].menu().actions()) == 1
    assert win.main_toolbar.widgetForAction(menu_actions[0]).defaultAction() is menu_actions[0]


def test_toolbar_execute_external(qtbot) -> None:
    win = MainWindow()
    qtbot.addWidget(win)
    
    # Simulate an external tool item
    ext_item = ToolbarItem(item_type="external", command_id="echo", command_args="%p")
    
    # Set up some state for macro expansion
    win._set_active_panel(win.left_panel)
    
    with patch('atbcmder.core.fs_model.FileSystemModel.current_path', new_callable=PropertyMock) as mock_path:
        mock_path.return_value = "/test/active/path"
        with patch('atbcmder.ui.main_window.QProcess.startDetached') as mock_start:
            win._execute_external(ext_item)
            mock_start.assert_called_once_with("echo", ["/test/active/path"])
