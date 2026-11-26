"""Toolbar defaults and the deterministic dropdown overflow preserve action identity."""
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


def _build_window(qtbot, items, width=1000):
    ThemeManager.instance().apply("stylish")
    win = MainWindow()
    qtbot.addWidget(win)
    win.toolbar_mgr._toolbars["main"] = ToolbarDef(items=items)
    win.populate_toolbar()
    win.resize(width, 700)
    win.show()
    qtbot.wait(50)
    return win


def _nested_menu_item():
    return ToolbarItem(item_type="menu", tooltip="Tools", children=[
        ToolbarItem(item_type="menu", tooltip="Nested", children=[
            ToolbarItem(item_type="external", command_id="echo", command_args='--keep "a b"'),
            ToolbarItem(command_id="cm_FlatView"),
        ])])


def _open_overflow_menu(win):
    button = win._toolbar_overflow.overflow_button
    button.menu().aboutToShow.emit()
    return button.menu().actions()


def test_dropdown_overflow_preserves_nested_actions_and_external_args(qtbot):
    items = [ToolbarItem(command_id="cm_Refresh") for _ in range(30)] + [_nested_menu_item()]
    win = _build_window(qtbot, items)
    toolbar = win.main_toolbar
    button = win._toolbar_overflow.overflow_button
    # The deterministic chevron replaces Qt's native in-place extension.
    assert button.isVisible()
    native = toolbar.findChild(QToolButton, "qt_toolbar_ext_button")
    assert native is None or not native.isVisible()
    # The chevron is the rightmost item, after the pinned auxiliary widgets.
    assert toolbar.actions()[-1] is win._toolbar_overflow.chevron_action
    aux = win._toolbar_aux_actions
    assert all(a in toolbar.actions() for a in aux if a.isVisible())
    assert button.geometry().left() >= max(
        toolbar.widgetForAction(a).geometry().right() for a in aux if a.isVisible())

    hidden = [item.action for item in win._toolbar_overflow.hidden_items()]
    original = next(a for a in hidden if a.menu())
    assert original in _open_overflow_menu(win)
    assert not set(hidden) & set(aux)
    # Hold the submenu: nested toolbar menus can be garbage-collected (pre-existing, tracked separately).
    nested_menu = original.menu().actions()[0].menu()
    children = nested_menu.actions()
    children[1].setChecked(True)
    children[1].setEnabled(False)
    assert children[1].isChecked() and not children[1].isEnabled()
    with patch('atbcmder.ui.main_window.QProcess.startDetached') as launch:
        children[0].trigger()
        launch.assert_called_once_with("echo", ["--keep", "a b"])
    assert win.status_bar_widget._compact

    win.resize(2400, 800)
    qtbot.waitUntil(lambda: not button.isVisible())
    assert win._toolbar_overflow.hidden_items() == []
    assert original in toolbar.actions()
    assert not win.status_bar_widget._compact
    # QToolBar created a new button for the re-inserted menu action: it is re-decorated.
    restored = toolbar.widgetForAction(original)
    assert restored.popupMode() == QToolButton.ToolButtonPopupMode.InstantPopup
    assert restored.property("_rich_tooltip_data") is not None


def test_narrow_window_hides_right_to_left_and_widening_restores(qtbot):
    items = [ToolbarItem(command_id=cmd) for cmd in (
        "cm_Refresh", "cm_RunTerm", "cm_Options", "cm_BriefView", "cm_ColumnsView",
        "cm_ThumbnailsView", "cm_Exchange", "cm_Copy", "cm_Move",
        "cm_Delete", "cm_Rename", "cm_MkDir", "cm_View", "cm_Edit", "cm_FlatView")]
    win = _build_window(qtbot, items, width=2400)
    overflow = win._toolbar_overflow
    assert not overflow.overflow_button.isVisible()
    order = [a for a in win.main_toolbar.actions() if a.property("toolbar_item_command") is not None]
    win.resize(420, 700)
    qtbot.waitUntil(lambda: overflow.overflow_button.isVisible())
    hidden = [item.action for item in overflow.hidden_items()]
    assert hidden and hidden == order[len(order) - len(hidden):]
    menu_actions = [a for a in _open_overflow_menu(win) if not a.isSeparator()]
    assert menu_actions == hidden
    # View toggles stay registered in _cmd_actions (and thus synced) while in the menu.
    flat = next(a for a in hidden if a.property("command_id") == "cm_FlatView")
    assert flat in win._cmd_actions["cm_FlatView"]
    win._sync_cmd_actions_checked("cm_FlatView", True)
    assert flat.isChecked()
    win._sync_cmd_actions_checked("cm_FlatView", False)
    win.resize(2400, 700)
    qtbot.waitUntil(lambda: not overflow.overflow_button.isVisible())
    assert [a for a in win.main_toolbar.actions() if a in order] == order


def test_repopulating_while_overflowing_keeps_chevron_and_drops_old_actions(qtbot):
    items = [ToolbarItem(command_id="cm_Refresh") for _ in range(30)]
    win = _build_window(qtbot, items)
    overflow = win._toolbar_overflow
    old_hidden = [item.action for item in overflow.hidden_items()]
    assert old_hidden
    win.populate_toolbar()
    qtbot.wait(20)
    assert overflow.chevron_action in win.main_toolbar.actions()
    assert overflow.overflow_button.isVisible()
    new_hidden = [item.action for item in overflow.hidden_items()]
    assert new_hidden and not set(map(id, new_hidden)) & set(map(id, old_hidden))
    refresh_actions = win._cmd_actions.get("cm_Refresh", [])
    assert all(a not in old_hidden for a in refresh_actions)


def test_caption_toggle_refits_overflow(qtbot):
    items = [ToolbarItem(command_id="cm_Refresh") for _ in range(12)]
    win = _build_window(qtbot, items, width=900)
    overflow = win._toolbar_overflow
    win._cfg.set("toolbar", "show_captions", False)
    win.apply_toolbar_appearance()
    qtbot.wait(30)
    without = len(overflow.hidden_items())
    win._cfg.set("toolbar", "show_captions", True)
    win.apply_toolbar_appearance()
    qtbot.wait(30)
    assert win.main_toolbar.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonTextUnderIcon
    assert len(overflow.hidden_items()) >= without
    assert overflow.overflow_button.isVisible() == bool(overflow.hidden_items())
    win._cfg.set("toolbar", "show_captions", False)
