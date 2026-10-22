"""Toolbar defaults and native overflow preserve action identity."""
from unittest.mock import patch
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QToolButton
from atbcmder.core.config import Config
from atbcmder.core.theme_manager import ThemeManager
from atbcmder.core.toolbar_manager import ToolbarManager, ToolbarItem, ToolbarDef
from atbcmder.ui.main_window import MainWindow


def test_stylish_default_groups_and_saved_layout():
    cfg = Config()
    cfg.set("ui", "theme", "stylish")
    manager = ToolbarManager()
    items = manager.get_toolbar("main").items
    assert [item.command_id for item in items if item.command_id] == [
        "cm_Refresh", "cm_RunTerm", "cm_Options", "cm_BriefView", "cm_ColumnsView",
        "cm_ThumbnailsView", "cm_FlatView", "cm_Exchange", "cm_ChangeDirToRoot",
        "cm_ChangeDirToParent", "cm_PackFiles", "cm_ExtractFiles", "cm_FileSearch",
        "cm_MultiRename", "cm_SyncDirs", "cm_Copy", "cm_Move", "cm_Delete",
        "cm_Rename", "cm_MkDir", "cm_View", "cm_Edit", "cm_FileProperties",
    ]
    assert all(item.item_type != "menu" for item in items)
    manager.save("main")
    cfg.save()
    cfg.load()
    manager.load()
    assert manager.get_toolbar("main").items == items
    cfg.set("ui", "theme", "classic")
    manager.load()
    assert manager.get_toolbar("main").items[2].command_id == "cm_Options"


def test_native_overflow_preserves_nested_actions_and_external_args(qtbot):
    ThemeManager.instance().apply("stylish")
    win = MainWindow()
    qtbot.addWidget(win)
    nested = ToolbarItem(item_type="menu", tooltip="Tools", children=[
        ToolbarItem(item_type="menu", tooltip="Nested", children=[
            ToolbarItem(item_type="external", command_id="echo", command_args='--keep "a b"'),
            ToolbarItem(command_id="cm_FlatView"),
        ])])
    items = [ToolbarItem(command_id="cm_Refresh") for _ in range(30)] + [nested]
    win.toolbar_mgr._toolbars["main"] = ToolbarDef(items=items)
    win.populate_toolbar()
    win.resize(1000, 700)
    win.show()
    qtbot.wait(50)
    assert not hasattr(win, "_overflow_btn")
    extension = win.main_toolbar.findChild(QToolButton, "qt_toolbar_ext_button")
    assert extension and extension.isVisible()
    original = next(a for a in win.main_toolbar.actions() if a.menu())
    extension.click()
    # Native in-place expansion is animated; 50 ms can precede its layout.
    qtbot.waitUntil(lambda: (extension.menu() is not None and original in extension.menu().actions())
                   or win.main_toolbar.widgetForAction(original).isVisible())
    # Qt can expand the toolbar in-place on macOS instead of opening a menu.
    popup = extension.menu()
    if popup:
        assert original in popup.actions()
    else:
        assert win.main_toolbar.widgetForAction(original).isVisible()
    assert win.main_toolbar.widgetForAction(original).defaultAction().menu() is original.menu()
    children = original.menu().actions()[0].menu().actions()
    children[1].setChecked(True)
    children[1].setEnabled(False)
    assert children[1].isChecked() and not children[1].isEnabled()
    with patch('atbcmder.ui.main_window.QProcess.startDetached') as launch:
        children[0].trigger()
        launch.assert_called_once_with("echo", ["--keep", "a b"])
    assert win.status_bar_widget._compact
    win.resize(2400, 800)
    qtbot.wait(50)
    assert not win.status_bar_widget._compact
