import os
from PySide6.QtCore import Qt
from atbcmder.ui.file_panel import FileTableView
from atbcmder.core.fs_model import FileSystemModel

def test_brief_view_columns_hidden(qtbot):
    model = FileSystemModel()
    view = FileTableView(model)
    qtbot.addWidget(view)
    
    # Default view should show all columns
    assert not view.isColumnHidden(1)
    
    # Toggle brief view mode (only column 0 should be visible)
    view.set_brief_view(True)
    assert view.isColumnHidden(1)
    assert view.isColumnHidden(2)

def test_file_panel_right_click_immediate(qtbot, tmp_path):
    from PySide6.QtCore import Qt
    
    # Create some dummy files so the model has rows
    (tmp_path / "test1.txt").touch()
    
    model = FileSystemModel()
    model.navigate_to(str(tmp_path))
    qtbot.waitUntil(lambda: model.rowCount() > 1, timeout=1000)
    
    file_panel = FileTableView(model)
    qtbot.addWidget(file_panel)
    
    window = file_panel.window()
    context_menu_called = False
    context_menu_background = None
    
    def mock_show(pos, panel=None, background=False, *args, **kwargs):
        nonlocal context_menu_called, context_menu_background
        context_menu_called = True
        context_menu_background = background
        
    window.show_context_menu = mock_show
    
    space_pressed_calls = []
    file_panel.space_pressed.connect(lambda row: space_pressed_calls.append(row))
    
    # Click on the first row (index 1 since 0 is "..")
    rect = file_panel.visualRect(file_panel.model().index(1, 0))
    center = rect.center()
    
    try:
        qtbot.mousePress(file_panel.viewport(), Qt.MouseButton.RightButton, pos=center)
        # Check before releasing: the menu must open on press, not release.
        assert context_menu_called is True
        assert context_menu_background is False
        assert len(space_pressed_calls) == 0
        assert file_panel.currentIndex().row() == 1
    finally:
        qtbot.mouseRelease(file_panel.viewport(), Qt.MouseButton.RightButton, pos=center)

def test_file_panel_right_click_background(qtbot, tmp_path):
    from PySide6.QtCore import Qt, QPoint
    
    model = FileSystemModel()
    model.navigate_to(str(tmp_path))
    qtbot.waitUntil(lambda: model.rowCount() >= 1, timeout=1000)
    
    file_panel = FileTableView(model)
    qtbot.addWidget(file_panel)
    
    window = file_panel.window()
    context_menu_called = False
    context_menu_background = None
    
    def mock_show(pos, panel=None, background=False, *args, **kwargs):
        nonlocal context_menu_called, context_menu_background
        context_menu_called = True
        context_menu_background = background
        
    window.show_context_menu = mock_show
    
    # Click on empty background area below rows
    empty_pos = QPoint(file_panel.viewport().width() - 10, file_panel.viewport().height() - 10)
    try:
        qtbot.mousePress(file_panel.viewport(), Qt.MouseButton.RightButton, pos=empty_pos)
        assert context_menu_called is True
        assert context_menu_background is True
    finally:
        qtbot.mouseRelease(file_panel.viewport(), Qt.MouseButton.RightButton, pos=empty_pos)



def test_path_column_hidden_by_default_shown_in_flat(qtbot, tmp_path):
    from atbcmder.ui.file_panel import FilePanelTab
    from atbcmder.core.fs_model import COL_IDX
    tab = FilePanelTab(str(tmp_path))
    qtbot.addWidget(tab)
    try:
        col = COL_IDX["path"]
        assert tab.table_view.isColumnHidden(col) is True
        tab.set_flat_view(True)
        assert tab.table_view.isColumnHidden(col) is False
        tab.set_flat_view(False)
        assert tab.table_view.isColumnHidden(col) is True
    finally:
        tab.model.shutdown()


def test_backspace_exits_flat_view(qtbot, tmp_path):
    from atbcmder.ui.file_panel import FilePanelTab
    from PySide6.QtCore import Qt, QEvent
    from PySide6.QtGui import QKeyEvent
    tab = FilePanelTab(str(tmp_path))
    qtbot.addWidget(tab)
    qtbot.waitUntil(lambda: not tab.model._is_loading_flag, timeout=2000)
    try:
        tab.set_flat_view(True)
        qtbot.wait(200)
        view = tab.table_view
        view.setFocus()
        before = tab.model._flat_view
        assert before is True
        # simulate Backspace
        ev = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Backspace, Qt.KeyboardModifier.NoModifier)
        view.keyPressEvent(ev)
        assert tab.model._flat_view is False
    finally:
        tab.model.shutdown()

def test_backspace_navigates_parent_when_not_flat(qtbot, tmp_path):
    from atbcmder.ui.file_panel import FilePanelTab
    from PySide6.QtCore import Qt, QEvent
    from PySide6.QtGui import QKeyEvent
    sub = tmp_path / "child"
    sub.mkdir()
    tab = FilePanelTab(str(sub))
    qtbot.addWidget(tab)
    try:
        qtbot.waitUntil(lambda: len(tab.model.entries) > 0, timeout=5000)
        view = tab.table_view
        view.setFocus()
        parent_before = tab.model.current_path
        ev = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Backspace, Qt.KeyboardModifier.NoModifier)
        view.keyPressEvent(ev)
        qtbot.wait(100)
        assert tab.model.current_path != parent_before  # navigated to parent
    finally:
        tab.model.shutdown()


def test_backspace_exit_hides_path_column(qtbot, tmp_path):
    from atbcmder.ui.file_panel import FilePanelTab
    from atbcmder.core.fs_model import COL_IDX
    from PySide6.QtCore import Qt, QEvent
    from PySide6.QtGui import QKeyEvent
    tab = FilePanelTab(str(tmp_path))
    qtbot.addWidget(tab)
    try:
        tab.set_flat_view(True)
        assert tab.table_view.isColumnHidden(COL_IDX["path"]) is False
        view = tab.table_view
        view.setFocus()
        ev = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Backspace, Qt.KeyboardModifier.NoModifier)
        view.keyPressEvent(ev)
        assert tab.model._flat_view is False
        assert tab.table_view.isColumnHidden(COL_IDX["path"]) is True
    finally:
        tab.model.shutdown()

import pytest
from unittest.mock import patch

@pytest.fixture
def mock_config():
    from atbcmder.core.config import Config
    
    cfg = Config()
    original_get = cfg.get
    
    class MockConfig:
        def __init__(self):
            self.overrides = {}
            
        def set(self, section, key, value):
            if section not in self.overrides:
                self.overrides[section] = {}
            self.overrides[section][key] = value
            
        def get(self, *keys, default=None):
            if len(keys) == 2:
                section, key = keys
                if section in self.overrides and key in self.overrides[section]:
                    return self.overrides[section][key]
            return original_get(*keys, default=default)

    m = MockConfig()
    with patch.object(cfg, "get", side_effect=m.get):
        yield m

def test_quick_search_activation(qtbot, tmp_path, mock_config):
    from atbcmder.ui.file_panel import FilePanel
    from PySide6.QtCore import Qt
    
    mock_config.set("quick_search", "trigger_mode", "letter_implicit")
    
    panel = FilePanel(str(tmp_path))
    qtbot.addWidget(panel)
    panel.show()
    
    view = panel.current_view()
    qtbot.keyClick(view, Qt.Key.Key_A)
    
    assert panel.quick_search_overlay.isVisible()


def test_quick_search_restores_background_filter(qtbot, tmp_path, monkeypatch, request):
    import atbcmder.core.config as config_module
    from atbcmder.core.config import Config
    from atbcmder.ui.file_panel import FilePanel

    monkeypatch.setattr(config_module, "_CONFIG_DIR", tmp_path / "config")
    monkeypatch.setattr(config_module, "_CONFIG_FILE", tmp_path / "config" / "atbcmder.xml")
    Config._instance = None
    request.addfinalizer(lambda: setattr(Config, "_instance", None))
    (tmp_path / "alpha.txt").touch()
    (tmp_path / "banana.md").touch()
    panel = FilePanel(str(tmp_path))
    qtbot.addWidget(panel)
    panel.show()
    model = panel.current_model()
    assert model is not None
    qtbot.waitUntil(lambda: model.rowCount() >= 2, timeout=3000)

    panel.quick_search_overlay.show_for_mode("filter")
    panel.quick_search_overlay.match_beginning_button.setChecked(False)
    options = panel.quick_search_overlay.current_options()
    panel.quick_search_overlay.edit.setText("txt")
    assert model._filter_text == "txt"

    panel.quick_search_overlay.hide()
    panel.show_quick_search()
    panel.quick_search_overlay.edit.setText("banana")
    panel._cancel_quick_search()

    assert model._filter_text == "txt"
    assert model._filter_options == options
    assert [entry.name for entry in model.entries] == ["..", "alpha.txt"]


def test_file_panel_on_demand_access_request(qtbot, tmp_path, monkeypatch):
    from atbcmder.ui.file_panel import FilePanel
    from atbcmder.platform import macos_sandbox
    from atbcmder.ui.permission_onboarding import PermissionOnboardingDialog

    monkeypatch.setattr(macos_sandbox, "is_sandboxed", lambda: True)

    dialog_info = {}

    def mock_exec(self):
        dialog_info["exec_called"] = True
        dialog_info["target_path"] = self.target_path
        return 1

    monkeypatch.setattr(PermissionOnboardingDialog, "exec", mock_exec)

    panel = FilePanel(str(tmp_path))
    qtbot.addWidget(panel)
    panel.show()

    model = panel.current_model()
    model._path = "/restricted/path"

    # Emit a load error that contains "Permission denied"
    model.load_error.emit("Permission denied: '/restricted/path'")

    assert dialog_info.get("exec_called") is True
    assert dialog_info.get("target_path") == "/restricted/path"


def test_permission_onboarding_dialog_buttons(qtbot, monkeypatch):
    from atbcmder.ui.permission_onboarding import PermissionOnboardingDialog

    monkeypatch.setattr("atbcmder.ui.permission_onboarding.is_sandboxed", lambda: True)
    monkeypatch.setattr(
        "atbcmder.ui.permission_onboarding.open_full_disk_access_settings",
        lambda: True,
    )

    class MockBookmarkManager:
        def __init__(self):
            self.requested = []

        def request_access(self, path, widget):
            self.requested.append(path)
            return True

        def has_access_to(self, path):
            return path in self.requested

    mock_mgr = MockBookmarkManager()
    monkeypatch.setattr("atbcmder.ui.permission_onboarding.get_bookmark_manager", lambda: mock_mgr)

    dlg = PermissionOnboardingDialog(target_path="/custom/restricted")
    qtbot.addWidget(dlg)

    assert dlg.target_path == "/custom/restricted"
    assert dlg.btn_target is not None
    # btn_root has been removed (Guideline 2.4.5v — no root/admin access requests)
    assert not hasattr(dlg, "btn_root")

    dlg._request_full_disk_access()

    dlg._grant_volumes()
    assert "/Volumes" in mock_mgr.requested

    # _grant_target is the actual NSOpenPanel call (deferred by _grant_target_deferred)
    dlg._grant_target()
    assert "/custom/restricted" in mock_mgr.requested


def test_file_table_view_alternating_row_colors_disabled(qtbot):
    model = FileSystemModel()
    view = FileTableView(model)
    qtbot.addWidget(view)
    assert view.alternatingRowColors() is False


def test_is_dir_readable(tmp_path):
    from atbcmder.platform.macos_sandbox import is_dir_readable

    # Valid readable directory returns True
    assert is_dir_readable(str(tmp_path)) is True

    # Non-existent directory returns False
    assert is_dir_readable(str(tmp_path / "non_existent_dir")) is False

def test_file_table_view_shift_page_down(qtbot, tmp_path):
    from PySide6.QtCore import Qt, QEvent
    from PySide6.QtGui import QKeyEvent
    from atbcmder.core.fs_model import FileSystemModel
    from atbcmder.ui.file_panel import FileTableView

    for i in range(20):
        (tmp_path / f"test_file_{i:02d}.txt").touch()

    model = FileSystemModel()
    model.navigate_to(str(tmp_path))
    qtbot.waitUntil(lambda: model.rowCount() > 1, timeout=1000)

    table = FileTableView(model)
    table.resize(400, 300)
    table.show()
    qtbot.addWidget(table)

    table.setCurrentIndex(model.index(0, 0))

    # Press Shift+PageDown
    event = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_PageDown, Qt.KeyboardModifier.ShiftModifier)
    table.keyPressEvent(event)

    assert len(model.selected_indices) > 1


def test_vfs_navigation_updates_tab_text_and_path_edit(qtbot, tmp_path, monkeypatch):
    from atbcmder.ui.file_panel import FilePanel
    from atbcmder.vfs.vfs_manager import VFSManager
    from atbcmder.core.fs_model import DirectoryLoader
    from unittest.mock import MagicMock

    mock_fs = MagicMock()
    mock_fs.ls.return_value = []
    monkeypatch.setattr(VFSManager, "get_fs", lambda self, path, **kwargs: (mock_fs, "/"))
    monkeypatch.setattr(DirectoryLoader, "start", lambda self: None)

    panel = FilePanel(str(tmp_path))
    qtbot.addWidget(panel)

    vfs_path = "vfs://smb://share@192.168.100.112:445/NASPool/"
    panel.current_model().navigate_to(vfs_path)

    assert panel.path_edit.text() == vfs_path
    assert panel.tab_widget.tabText(0) == "NASPool"
    assert panel.tab_widget.tabToolTip(0) == vfs_path
    panel.current_model().shutdown()


def test_file_table_view_home_end_navigation(qtbot, tmp_path):
    from PySide6.QtCore import Qt, QEvent
    from PySide6.QtGui import QKeyEvent
    from atbcmder.core.fs_model import FileSystemModel
    from atbcmder.ui.file_panel import FileTableView

    for i in range(25):
        (tmp_path / f"file_{i:02d}.txt").touch()

    model = FileSystemModel()
    model.navigate_to(str(tmp_path))
    qtbot.waitUntil(lambda: model.rowCount() > 20, timeout=1000)

    table = FileTableView(model)
    table.resize(400, 300)
    table.show()
    qtbot.addWidget(table)

    total_rows = model.rowCount()

    # Start at row 0
    table.setCurrentIndex(model.index(0, 0))

    # Test End (Fn+Right)
    event_end = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_End, Qt.KeyboardModifier.NoModifier)
    table.keyPressEvent(event_end)
    assert table.currentIndex().row() == total_rows - 1

    # Test Home (Fn+Left)
    event_home = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Home, Qt.KeyboardModifier.NoModifier)
    table.keyPressEvent(event_home)
    assert table.currentIndex().row() == 0

    # Test Cmd+Down
    event_cmd_down = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Down, Qt.KeyboardModifier.MetaModifier)
    table.keyPressEvent(event_cmd_down)
    assert table.currentIndex().row() == total_rows - 1

    # Test Cmd+Up
    event_cmd_up = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Up, Qt.KeyboardModifier.MetaModifier)
    table.keyPressEvent(event_cmd_up)
    assert table.currentIndex().row() == 0


def test_drive_combo_box_auto_expands_popup_width(qtbot):
    from atbcmder.ui.file_panel import DriveComboBox

    combo = DriveComboBox()
    combo.setMaximumWidth(120)
    combo.resize(120, 26)
    qtbot.addWidget(combo)

    # Initially empty
    combo.showPopup()
    assert combo.view().minimumWidth() >= 120
    combo.hidePopup()

    # Add long path items
    combo.addItem("[/dev/disk3s1] /", "/")
    combo.addItem("[/dev/disk1s2] /System/Volumes/Recovery/Very/Long/Path", "/Recovery")
    combo.showPopup()

    view_min_w = combo.view().minimumWidth()
    # Should automatically expand significantly beyond 120px
    assert view_min_w > 200
    combo.hidePopup()


def test_drive_combo_box_many_items_and_file_panel_integration(qtbot, tmp_path):
    from atbcmder.ui.file_panel import FilePanel, DriveComboBox
    from PySide6.QtGui import QIcon, QPixmap

    panel = FilePanel(str(tmp_path))
    qtbot.addWidget(panel)

    assert isinstance(panel.drive_combo, DriveComboBox)
    assert panel.drive_combo.minimumWidth() in (80, 100, 150)
    assert panel.drive_combo.maximumWidth() == DriveComboBox.MAX_WIDTH

    # Populate panel drive combo with long item
    panel.drive_combo.addItem("[//share/StoragePoolFast] Network Storage Pool Fast Access", "smb://share")
    panel.drive_combo.showPopup()

    view_min_w = panel.drive_combo.view().minimumWidth()
    assert view_min_w > 250
    panel.drive_combo.hidePopup()

    panel.current_model().shutdown()


def test_file_table_view_background_click_deselects(qtbot, tmp_path):
    """Clicking empty space below rows deselects all items."""
    from PySide6.QtCore import Qt, QPointF
    from PySide6.QtGui import QMouseEvent

    for i in range(4):
        (tmp_path / f"test_{i}.txt").touch()

    model = FileSystemModel()
    model.navigate_to(str(tmp_path))
    qtbot.waitUntil(lambda: model.rowCount() >= 4, timeout=2000)

    view = FileTableView(model)
    view.resize(500, 400)
    view.show()
    qtbot.addWidget(view)

    model.select_all()
    assert len(model.selected_indices) >= 4

    # Click in empty area below the rows
    empty_pos = QPointF(50, 350)
    press_ev = QMouseEvent(QMouseEvent.Type.MouseButtonPress, empty_pos, empty_pos, Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    view.mousePressEvent(press_ev)

    assert len(model.selected_indices) == 0

    release_ev = QMouseEvent(QMouseEvent.Type.MouseButtonRelease, empty_pos, empty_pos, Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier)
    view.mouseReleaseEvent(release_ev)

    assert len(model.selected_indices) == 0
    model.shutdown()


def test_file_table_view_rubberband_drag_selection(qtbot, tmp_path):
    """Dragging on empty canvas draws a rubberband and selects items within rectangle."""
    from PySide6.QtCore import Qt, QPointF
    from PySide6.QtGui import QMouseEvent

    for i in range(5):
        (tmp_path / f"file_{i}.txt").touch()

    model = FileSystemModel()
    model.navigate_to(str(tmp_path))
    qtbot.waitUntil(lambda: model.rowCount() >= 5, timeout=2000)

    view = FileTableView(model)
    view.resize(500, 400)
    view.show()
    qtbot.addWidget(view)

    # Start rubberband from empty area below rows
    start_pos = QPointF(50, 350)
    press_ev = QMouseEvent(QMouseEvent.Type.MouseButtonPress, start_pos, start_pos, Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    view.mousePressEvent(press_ev)
    assert view._rubberband_active is True

    # Drag upwards to enclose row 1 and row 2 (row 0 is "..")
    r1_top = view.rowViewportPosition(1)
    end_pos = QPointF(300, r1_top + 2)
    move_ev = QMouseEvent(QMouseEvent.Type.MouseMove, end_pos, end_pos, Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    view.mouseMoveEvent(move_ev)

    assert 1 in model.selected_indices
    assert 2 in model.selected_indices

    # Release mouse
    release_ev = QMouseEvent(QMouseEvent.Type.MouseButtonRelease, end_pos, end_pos, Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier)
    view.mouseReleaseEvent(release_ev)
    assert view._rubberband_active is False
    assert 1 in model.selected_indices
    assert 2 in model.selected_indices

    model.shutdown()


def test_file_table_view_cmd_ctrl_and_shift_click(qtbot, tmp_path):
    """Cmd/Ctrl+Click toggles items and Shift+Click selects range."""
    from PySide6.QtCore import Qt, QPointF
    from PySide6.QtGui import QMouseEvent

    for i in range(6):
        (tmp_path / f"doc_{i}.txt").touch()

    model = FileSystemModel()
    model.navigate_to(str(tmp_path))
    qtbot.waitUntil(lambda: model.rowCount() >= 6, timeout=2000)

    view = FileTableView(model)
    view.space_pressed.connect(model.toggle_selection)
    view.resize(500, 400)
    view.show()
    qtbot.addWidget(view)

    pos1 = QPointF(view.visualRect(model.index(1, 0)).center())
    pos3 = QPointF(view.visualRect(model.index(3, 0)).center())

    # Ctrl+Click row 1
    ev_ctrl1 = QMouseEvent(QMouseEvent.Type.MouseButtonPress, pos1, pos1, Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ControlModifier)
    view.mousePressEvent(ev_ctrl1)
    assert 1 in model.selected_indices

    # Cmd+Click row 3 (MetaModifier)
    ev_cmd3 = QMouseEvent(QMouseEvent.Type.MouseButtonPress, pos3, pos3, Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.MetaModifier)
    view.mousePressEvent(ev_cmd3)
    assert 1 in model.selected_indices
    assert 3 in model.selected_indices

    # Deselect all by clicking background
    empty_pos = QPointF(50, 350)
    ev_bg = QMouseEvent(QMouseEvent.Type.MouseButtonPress, empty_pos, empty_pos, Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    view.mousePressEvent(ev_bg)
    assert len(model.selected_indices) == 0

    # Normal click row 1 sets anchor
    ev_click1 = QMouseEvent(QMouseEvent.Type.MouseButtonPress, pos1, pos1, Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    view.mousePressEvent(ev_click1)

    # Shift+Click row 3 selects range [1..3]
    ev_shift3 = QMouseEvent(QMouseEvent.Type.MouseButtonPress, pos3, pos3, Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ShiftModifier)
    view.mousePressEvent(ev_shift3)
    assert {1, 2, 3}.issubset(model.selected_indices)

    model.shutdown()


def test_file_panel_add_search_results_tab(qtbot, tmp_path):
    from atbcmder.ui.file_panel import FilePanel
    from atbcmder.core.fs_model import COL_IDX
    panel = FilePanel(str(tmp_path), side="left")
    qtbot.addWidget(panel)

    f1 = tmp_path / "a.txt"
    f2 = tmp_path / "b.log"
    f1.write_text("1")
    f2.write_text("2")

    panel.add_search_results_tab([str(f1), str(f2)], title="Custom Search")
    assert len(panel.tabs) == 2
    curr_tab = panel.current_tab()
    assert curr_tab.model.current_path == "search://Custom Search"
    assert curr_tab.model.rowCount() == 2

    # Verify path column is unhidden
    path_col = COL_IDX.get("path")
    if path_col is not None:
        assert not curr_tab.table_view.isColumnHidden(path_col)

    # Allow Qt event loop to run; verify search results tab does NOT get overwritten by IsDirChecker
    qtbot.wait(300)
    assert curr_tab.model.current_path == "search://Custom Search"
    assert curr_tab.model.rowCount() == 2

    # Test refresh after deleting one file
    f2.unlink()
    curr_tab.model.refresh()
    assert curr_tab.model.rowCount() == 1
    assert curr_tab.model.entry_at(0).path == str(f1)


def test_file_panel_search_and_semantic_key_events(qtbot, tmp_path):
    import sys
    from PySide6.QtCore import Qt, QEvent
    from PySide6.QtGui import QKeyEvent
    from PySide6.QtWidgets import QWidget
    from atbcmder.ui.file_panel import FilePanel
    from atbcmder.core.hotkeys import HotkeyManager

    HotkeyManager._reset_instance()
    try:
        class MockMainWindow(QWidget):
            def __init__(self):
                super().__init__()
                self.executed_commands = []
                self.semantic_filter_args = []

            def execute_command(self, cmd, event=None):
                self.executed_commands.append(cmd)

            def show_semantic_filter(self, initial_text=""):
                self.semantic_filter_args.append(initial_text)

        win = MockMainWindow()
        qtbot.addWidget(win)

        panel = FilePanel(str(tmp_path), side="left", parent=win)
        view = panel.current_view()

        # Option+F7 (Alt+F7) -> cm_SemanticFilter
        ev_opt_f7 = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_F7, Qt.KeyboardModifier.AltModifier)
        view.keyPressEvent(ev_opt_f7)
        assert win.executed_commands[-1] == "cm_SemanticFilter"

        # Cmd+F (ControlModifier) -> cm_Search
        ev_cmd_f = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_F, Qt.KeyboardModifier.ControlModifier)
        view.keyPressEvent(ev_cmd_f)
        assert win.executed_commands[-1] == "cm_Search"

        if sys.platform == "darwin":
            # On macOS, Qt MetaModifier corresponds to the physical Control key
            ev_ctrl_f = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_F, Qt.KeyboardModifier.MetaModifier)
            view.keyPressEvent(ev_ctrl_f)
            assert win.executed_commands[-1] == "cm_Search"

        # Slash without modifiers -> show_semantic_filter("/")
        ev_slash = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Slash, Qt.KeyboardModifier.NoModifier)
        view.keyPressEvent(ev_slash)
        assert win.semantic_filter_args[-1] == "/"
    finally:
        HotkeyManager._reset_instance()


def test_file_panel_create_context_menu_has_new_folder(qtbot, tmp_path):
    from atbcmder.ui.file_panel import FilePanel
    from atbcmder.core.i18n import tr

    (tmp_path / "file.txt").touch()
    panel = FilePanel(str(tmp_path), side="left")
    qtbot.addWidget(panel)

    called = []
    panel.cmd_MakeDir = lambda: called.append("panel_mkdir")

    # 1. Foreground menu (file selected)
    menu_fg = panel._create_context_menu(background=False)
    actions_fg = [a.text() for a in menu_fg.actions()]
    assert any("New Folder" in text or tr("New Folder") in text for text in actions_fg)

    # Trigger action
    new_folder_act = next(a for a in menu_fg.actions() if "New Folder" in a.text() or tr("New Folder") in a.text())
    new_folder_act.trigger()
    assert "panel_mkdir" in called

    # 2. Background menu (empty space)
    called.clear()
    menu_bg = panel._create_context_menu(background=True)
    actions_bg = [a.text() for a in menu_bg.actions()]
    assert any("New Folder" in text or tr("New Folder") in text for text in actions_bg)

    new_folder_act_bg = next(a for a in menu_bg.actions() if "New Folder" in a.text() or tr("New Folder") in a.text())
    new_folder_act_bg.trigger()
    assert "panel_mkdir" in called


def test_main_window_show_context_menu_has_new_folder(qtbot, tmp_path):
    from atbcmder.ui.main_window import MainWindow
    from atbcmder.core.i18n import tr

    win = MainWindow()
    qtbot.addWidget(win)

    called = []
    win.cmd_MakeDir = lambda: called.append("win_mkdir")

    # 1. Foreground context menu
    menu_fg = win.show_context_menu(pos=None, panel=win.left_panel, background=False, exec_menu=False)
    assert menu_fg is not None
    actions_fg = [a.text() for a in menu_fg.actions()]
    assert any("New Folder" in text or tr("New Folder") in text for text in actions_fg)

    act_fg = next(a for a in menu_fg.actions() if "New Folder" in a.text() or tr("New Folder") in a.text())
    assert act_fg.shortcut().toString() == "F7"
    act_fg.trigger()
    assert "win_mkdir" in called

    # 2. Background context menu
    called.clear()
    menu_bg = win.show_context_menu(pos=None, panel=win.left_panel, background=True, exec_menu=False)
    assert menu_bg is not None
    actions_bg = [a.text() for a in menu_bg.actions()]
    # Must have top-level New Folder in background menu
    assert any("New Folder" in text or tr("New Folder") in text for text in actions_bg)

    act_bg = next(a for a in menu_bg.actions() if "New Folder" in a.text() or tr("New Folder") in a.text())
    assert act_bg.shortcut().toString() == "F7"
    act_bg.trigger()
    assert "win_mkdir" in called


def test_file_panel_create_context_menu_has_new_file(qtbot, tmp_path):
    from atbcmder.ui.file_panel import FilePanel
    from atbcmder.core.i18n import tr

    (tmp_path / "file.txt").touch()
    panel = FilePanel(str(tmp_path), side="left")
    qtbot.addWidget(panel)

    called = []
    panel.cmd_EditNew = lambda: called.append("panel_newfile")

    # 1. Foreground menu (file selected)
    menu_fg = panel._create_context_menu(background=False)
    actions_fg = list(menu_fg.actions())
    action_texts_fg = [a.text() for a in actions_fg]
    assert any("New File" in text or tr("New File") in text for text in action_texts_fg)

    mkdir_idx = next(i for i, a in enumerate(actions_fg) if "New Folder" in a.text() or tr("New Folder") in a.text())
    newfile_idx = next(i for i, a in enumerate(actions_fg) if "New File" in a.text() or tr("New File") in a.text())
    assert newfile_idx == mkdir_idx + 1

    newfile_act = actions_fg[newfile_idx]
    assert newfile_act.shortcut().toString() == "Shift+F4"
    newfile_act.trigger()
    assert "panel_newfile" in called

    # 2. Background menu (empty space)
    called.clear()
    menu_bg = panel._create_context_menu(background=True)
    actions_bg = list(menu_bg.actions())
    action_texts_bg = [a.text() for a in actions_bg]
    assert any("New File" in text or tr("New File") in text for text in action_texts_bg)

    mkdir_bg_idx = next(i for i, a in enumerate(actions_bg) if "New Folder" in a.text() or tr("New Folder") in a.text())
    newfile_bg_idx = next(i for i, a in enumerate(actions_bg) if "New File" in a.text() or tr("New File") in a.text())
    assert newfile_bg_idx == mkdir_bg_idx + 1

    newfile_act_bg = actions_bg[newfile_bg_idx]
    assert newfile_act_bg.shortcut().toString() == "Shift+F4"
    newfile_act_bg.trigger()
    assert "panel_newfile" in called


def test_main_window_show_context_menu_has_new_file(qtbot, tmp_path):
    from atbcmder.ui.main_window import MainWindow
    from atbcmder.core.i18n import tr

    win = MainWindow()
    qtbot.addWidget(win)

    called = []
    win.cmd_EditNew = lambda: called.append("win_newfile")

    # 1. Foreground context menu
    menu_fg = win.show_context_menu(pos=None, panel=win.left_panel, background=False, exec_menu=False)
    assert menu_fg is not None
    actions_fg = list(menu_fg.actions())
    action_texts_fg = [a.text() for a in actions_fg]
    assert any("New File" in text or tr("New File") in text for text in action_texts_fg)

    mkdir_idx = next(i for i, a in enumerate(actions_fg) if "New Folder" in a.text() or tr("New Folder") in a.text())
    newfile_idx = next(i for i, a in enumerate(actions_fg) if "New File" in a.text() or tr("New File") in a.text())
    assert newfile_idx == mkdir_idx + 1

    act_fg = actions_fg[newfile_idx]
    assert act_fg.shortcut().toString() == "Shift+F4"
    act_fg.trigger()
    assert "win_newfile" in called

    # 2. Background context menu
    called.clear()
    menu_bg = win.show_context_menu(pos=None, panel=win.left_panel, background=True, exec_menu=False)
    assert menu_bg is not None
    actions_bg = list(menu_bg.actions())
    action_texts_bg = [a.text() for a in actions_bg]
    assert any("New File" in text or tr("New File") in text for text in action_texts_bg)

    mkdir_bg_idx = next(i for i, a in enumerate(actions_bg) if "New Folder" in a.text() or tr("New Folder") in a.text())
    newfile_bg_idx = next(i for i, a in enumerate(actions_bg) if "New File" in a.text() or tr("New File") in a.text())
    assert newfile_bg_idx == mkdir_bg_idx + 1

    act_bg = actions_bg[newfile_bg_idx]
    assert act_bg.shortcut().toString() == "Shift+F4"
    act_bg.trigger()
    assert "win_newfile" in called

    # Ensure no duplicate "New" submenu in background menu
    assert not any(a.menu() is not None and ("New" in a.text() or tr("New") in a.text()) for a in actions_bg)


def test_cmd_edit_new_behavior(qtbot, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QInputDialog, QMessageBox
    from atbcmder.ui.main_window import MainWindow

    win = MainWindow()
    qtbot.addWidget(win)

    win.left_panel.current_model()._path = str(tmp_path)
    opened_editors = []
    monkeypatch.setattr(win, "_open_editor", lambda path: opened_editors.append(path))

    # Case 1: Cancel input dialog
    monkeypatch.setattr(QInputDialog, "getText", staticmethod(lambda *args, **kwargs: ("", False)))
    win.cmd_EditNew()
    assert len(opened_editors) == 0

    # Case 2: Create new file successfully
    monkeypatch.setattr(QInputDialog, "getText", staticmethod(lambda *args, **kwargs: ("test_created.txt", True)))
    win.cmd_EditNew()
    target = tmp_path / "test_created.txt"
    assert target.exists()
    assert len(opened_editors) == 1
    assert opened_editors[0] == str(target)

    # Case 3: Conflicting directory name exists
    sub_dir = tmp_path / "existing_dir"
    sub_dir.mkdir()
    critical_shown = []
    monkeypatch.setattr(QMessageBox, "critical", staticmethod(lambda *args, **kwargs: critical_shown.append(args)))
    monkeypatch.setattr(QInputDialog, "getText", staticmethod(lambda *args, **kwargs: ("existing_dir", True)))
    opened_editors.clear()

    win.cmd_EditNew()
    assert len(critical_shown) == 1
    assert len(opened_editors) == 0


def test_drive_corner_container_and_panel_integration(qtbot, tmp_path):
    """Test DriveComboBox objectName, corner attachment, and parent relations."""
    from PySide6.QtCore import Qt
    from atbcmder.core.theme_manager import ThemeManager
    from atbcmder.ui.file_panel import FilePanel, DriveComboBox, DriveCornerContainer

    ThemeManager.instance().apply("stylish")
    panel = FilePanel(str(tmp_path))
    qtbot.addWidget(panel)

    # Check DriveComboBox objectName
    assert panel.drive_combo.objectName() == "DriveComboBox"
    assert hasattr(panel, "drive_corner_container")
    assert isinstance(panel.drive_corner_container, DriveComboBox)

    # Check in stylish mode (default) the corner widget of tab_widget is the drive combo
    corner_widget = panel.tab_widget.cornerWidget(Qt.Corner.TopLeftCorner)
    assert corner_widget is panel.drive_combo
    assert panel.drive_combo.parentWidget() is panel.tab_widget

    panel.current_model().shutdown()


def test_stylish_theme_tab_and_drive_combo_qss():
    from atbcmder.core.theme_tokens import AppearanceState, resolve_tokens
    from atbcmder.core.theme_styles import build_stylish_qss

    tokens = resolve_tokens(AppearanceState(dark=False))
    qss = build_stylish_qss(tokens, font_size=14)

    assert "QComboBox#DriveComboBox" in qss
    assert "margin-right: 8px;" in qss
    assert "height: 28px;" in qss


def test_theme_manager_templates_contain_drive_combo_rules():
    from atbcmder.core.theme_manager import _CLASSIC_TEMPLATE

    for tmpl in (_CLASSIC_TEMPLATE,):
        assert "QComboBox#DriveComboBox" in tmpl
        assert "height: 28px;" in tmpl
        assert "margin-right: 8px;" in tmpl


def test_drive_combo_and_tab_bar_alignment_and_spacing(qtbot, tmp_path):
    """Test DriveComboBox and TabBar 28px height, bottom baseline alignment, and spacing >= 6px."""
    from PySide6.QtWidgets import QApplication
    from atbcmder.core.theme_manager import ThemeManager
    from atbcmder.ui.file_panel import FilePanel

    ThemeManager.instance().apply("stylish")
    panel = FilePanel(str(tmp_path))
    qtbot.addWidget(panel)
    panel.resize(800, 500)
    panel.show()
    QApplication.processEvents()

    combo = panel.drive_combo
    tab_bar = panel.tab_bar
    tr0 = tab_bar.tabRect(0)

    # 1. Height unification (28px)
    assert combo.height() == 28
    assert tr0.height() == 28

    # 2. Bottom baseline alignment in tab_widget coordinate space
    combo_map = combo.mapTo(panel.tab_widget, combo.rect().topLeft())
    combo_bottom = combo_map.y() + combo.height() - 1
    tab0_bottom = tab_bar.geometry().top() + tr0.bottom()
    assert combo_bottom == tab0_bottom

    # 3. Horizontal spacing between DriveComboBox right edge and first tab left edge (>= 6px)
    combo_right = combo_map.x() + combo.width() - 1
    tab0_left = tab_bar.geometry().left() + tr0.left()
    spacing = tab0_left - combo_right - 1
    assert spacing >= 6
    assert spacing <= 50

    panel.current_model().shutdown()


def test_drive_combo_tab_bar_spacing_with_short_drive_names(qtbot, tmp_path):
    """Corner gap stays >= 6px when DriveComboBox is narrower than MAX_WIDTH, long, or compact."""
    from PySide6.QtWidgets import QApplication
    from atbcmder.core.theme_manager import ThemeManager
    from atbcmder.ui.file_panel import FilePanel

    ThemeManager.instance().apply("stylish")
    panel = FilePanel(str(tmp_path))
    qtbot.addWidget(panel)
    panel.resize(800, 500)
    panel.show()
    QApplication.processEvents()

    def _assert_aligned_and_spaced() -> None:
        combo = panel.drive_combo
        tab_bar = panel.tab_bar
        tr0 = tab_bar.tabRect(0)
        assert combo.height() == 28
        assert tr0.height() == 28
        combo_map = combo.mapTo(panel.tab_widget, combo.rect().topLeft())
        combo_bottom = combo_map.y() + combo.height() - 1
        tab0_bottom = tab_bar.geometry().top() + tr0.bottom()
        assert combo_bottom == tab0_bottom
        combo_right = combo_map.x() + combo.width() - 1
        tab0_left = tab_bar.geometry().left() + tr0.left()
        spacing = tab0_left - combo_right - 1
        assert 6 <= spacing <= 50

    # 1. Short drive name (< MAX_WIDTH)
    panel.drive_combo.blockSignals(True)
    panel.drive_combo.clear()
    panel.drive_combo.addItem("/", "/")
    panel.drive_combo.setCurrentIndex(0)
    panel.drive_combo.blockSignals(False)
    panel.drive_combo.updateGeometry()
    QApplication.processEvents()
    _assert_aligned_and_spaced()

    # 2. Long drive name (> MAX_WIDTH)
    panel.drive_combo.blockSignals(True)
    panel.drive_combo.addItem("Very Long External Thunderbolt Storage Volume Name", str(tmp_path))
    panel.drive_combo.setCurrentIndex(1)
    panel.drive_combo.blockSignals(False)
    panel.drive_combo.updateGeometry()
    QApplication.processEvents()
    _assert_aligned_and_spaced()

    # 3. Compact panel width (< 560px)
    panel.resize(400, 500)
    QApplication.processEvents()
    _assert_aligned_and_spaced()

    panel.current_model().shutdown()


def test_drive_combo_theme_switch_lifecycle(qtbot, tmp_path):
    """Test DriveComboBox lifecycle when switching between Stylish, Classic, Dark, and Light themes."""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    from atbcmder.core.theme_manager import ThemeManager
    from atbcmder.ui.file_panel import FilePanel

    ThemeManager.instance().apply("stylish")
    panel = FilePanel(str(tmp_path))
    qtbot.addWidget(panel)
    panel.resize(800, 500)
    panel.show()
    QApplication.processEvents()

    # 1. Start in stylish
    ThemeManager.instance().apply("stylish")
    QApplication.processEvents()
    assert panel.tab_widget.cornerWidget(Qt.Corner.TopLeftCorner) is panel.drive_combo
    assert panel.drive_combo.parentWidget() is panel.tab_widget

    # 2. Switch to classic
    ThemeManager.instance().apply("classic")
    QApplication.processEvents()
    assert panel.tab_widget.cornerWidget(Qt.Corner.TopLeftCorner) is None
    assert panel.drive_combo.parentWidget() is panel.drive_container

    # 3./4. Forced Dark and Light keep the stylish layout (retired qdarktheme themes).
    for appearance in ("dark", "light"):
        ThemeManager.instance().apply("stylish", appearance)
        QApplication.processEvents()
        assert panel.tab_widget.cornerWidget(Qt.Corner.TopLeftCorner) is panel.drive_combo
        assert panel.drive_combo.parentWidget() is panel.tab_widget

    # 5. Switch back to stylish
    ThemeManager.instance().apply("stylish")
    QApplication.processEvents()
    assert panel.tab_widget.cornerWidget(Qt.Corner.TopLeftCorner) is panel.drive_combo
    assert panel.drive_combo.parentWidget() is panel.tab_widget

    # Verify geometry still aligns after round-trip theme switching
    combo = panel.drive_combo
    tab_bar = panel.tab_bar
    tr0 = tab_bar.tabRect(0)
    combo_map = combo.mapTo(panel.tab_widget, combo.rect().topLeft())
    combo_bottom = combo_map.y() + combo.height() - 1
    tab0_bottom = tab_bar.geometry().top() + tr0.bottom()
    assert combo_bottom == tab0_bottom

    panel.current_model().shutdown()


def test_context_menu_actions_have_icons(qtbot, tmp_path):
    from unittest.mock import patch
    from PySide6.QtCore import QPoint
    from atbcmder.ui.main_window import MainWindow
    from atbcmder.core.fs_model import FileEntry

    win = MainWindow()
    qtbot.addWidget(win)

    # 1. Foreground menu (file selected)
    menu_fg = win.show_context_menu(pos=None, panel=win.left_panel, background=False, exec_menu=False)
    assert menu_fg is not None
    for a in menu_fg.actions():
        if not a.isSeparator():
            assert not a.icon().isNull(), f"Foreground action '{a.text()}' must have an icon"
            if a.menu():
                assert not a.menu().icon().isNull(), f"Submenu '{a.menu().title()}' must have an icon"
                for sub_a in a.menu().actions():
                    if not sub_a.isSeparator():
                        assert not sub_a.icon().isNull(), f"Submenu action '{sub_a.text()}' must have an icon"

    # 2. Background menu (empty space)
    menu_bg = win.show_context_menu(pos=None, panel=win.left_panel, background=True, exec_menu=False)
    assert menu_bg is not None
    for a in menu_bg.actions():
        if not a.isSeparator():
            assert not a.icon().isNull(), f"Background action '{a.text()}' must have an icon"
            if a.menu():
                assert not a.menu().icon().isNull(), f"Submenu '{a.menu().title()}' must have an icon"
                for sub_a in a.menu().actions():
                    if not sub_a.isSeparator():
                        assert not sub_a.icon().isNull(), f"Submenu action '{sub_a.text()}' must have an icon"

    # 3. Archive selected
    archive_entry = FileEntry.virtual("bundle.zip", path="/test/bundle.zip")
    with patch.object(win.left_panel.current_model(), "selected_entries", return_value=[archive_entry]):
        menu_zip = win.show_context_menu(QPoint(10, 10), panel=win.left_panel, exec_menu=False)
        for a in menu_zip.actions():
            if not a.isSeparator():
                assert not a.icon().isNull(), f"Archive action '{a.text()}' must have an icon"

    # 4. Directory selected
    dir_entry = FileEntry.virtual("sub_dir", path="/test/sub_dir")
    dir_entry.is_dir = True
    with patch.object(win.left_panel.current_model(), "selected_entries", return_value=[dir_entry]), \
         patch("os.path.isdir", return_value=True):
        menu_dir = win.show_context_menu(QPoint(10, 10), panel=win.left_panel, exec_menu=False)
        for a in menu_dir.actions():
            if not a.isSeparator():
                assert not a.icon().isNull(), f"Dir action '{a.text()}' must have an icon"

    # 5. FilePanel standalone / fallback context menu
    panel_fg = win.left_panel._create_context_menu(background=False)
    for a in panel_fg.actions():
        if not a.isSeparator():
            assert not a.icon().isNull(), f"Panel fallback FG action '{a.text()}' must have an icon"

    panel_bg = win.left_panel._create_context_menu(background=True)
    for a in panel_bg.actions():
        if not a.isSeparator():
            assert not a.icon().isNull(), f"Panel fallback BG action '{a.text()}' must have an icon"


def test_file_table_view_shift_click_batch_deselect(qtbot, tmp_path):
    """Shift+Click on an already-selected anchor deselects the range of items."""
    from PySide6.QtCore import Qt, QPointF
    from PySide6.QtGui import QMouseEvent

    for i in range(6):
        (tmp_path / f"doc_{i}.txt").touch()

    model = FileSystemModel()
    model.navigate_to(str(tmp_path))
    qtbot.waitUntil(lambda: model.rowCount() >= 6, timeout=2000)

    view = FileTableView(model)
    view.space_pressed.connect(model.toggle_selection)
    view.resize(500, 400)
    view.show()
    qtbot.addWidget(view)

    # Pre-select rows 1, 2, 3, 4
    model.select_indices({1, 2, 3, 4})
    assert {1, 2, 3, 4}.issubset(model.selected_indices)

    pos3 = QPointF(view.visualRect(model.index(3, 0)).center())

    # Set anchor to row 1 (which is selected)
    view._anchor_row = 1
    view.setCurrentIndex(model.index(1, 0))

    # Shift+Click on row 3: since anchor row 1 is selected, it should batch deselect [1..3]
    ev_shift3 = QMouseEvent(QMouseEvent.Type.MouseButtonPress, pos3, pos3, Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ShiftModifier)
    view.mousePressEvent(ev_shift3)

    # Rows 1, 2, 3 should be deselected, row 4 should remain selected
    assert 1 not in model.selected_indices
    assert 2 not in model.selected_indices
    assert 3 not in model.selected_indices
    assert 4 in model.selected_indices

    # Reverse range test:
    model.select_indices({1, 2, 3, 4})
    view._anchor_row = 4
    view.setCurrentIndex(model.index(4, 0))

    # Shift+Click on row 2: anchor 4 is selected, so rows 2, 3, 4 should be deselected
    pos2 = QPointF(view.visualRect(model.index(2, 0)).center())
    ev_shift2 = QMouseEvent(QMouseEvent.Type.MouseButtonPress, pos2, pos2, Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ShiftModifier)
    view.mousePressEvent(ev_shift2)

    assert 2 not in model.selected_indices
    assert 3 not in model.selected_indices
    assert 4 not in model.selected_indices
    assert 1 in model.selected_indices

    model.shutdown()









