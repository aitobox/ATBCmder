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

def test_file_panel_right_click_timer(qtbot, tmp_path):
    from PySide6.QtCore import Qt, QPoint
    from PySide6.QtGui import QMouseEvent
    
    # Create some dummy files so the model has rows
    (tmp_path / "test1.txt").touch()
    
    model = FileSystemModel()
    model.navigate_to(str(tmp_path))
    
    # wait for model to load
    qtbot.waitUntil(lambda: model.rowCount() > 1, timeout=1000)
    
    file_panel = FileTableView(model)
    qtbot.addWidget(file_panel)
    
    # We mock show_context_menu on the window
    window = file_panel.window()
    context_menu_called = False
    
    def mock_show(*args, **kwargs):
        nonlocal context_menu_called
        context_menu_called = True
        
    window.show_context_menu = mock_show
    
    # Click on the first row (e.g. index 1 since 0 is "..")
    rect = file_panel.visualRect(file_panel.model().index(1, 0))
    center = rect.center()
    
    # Use a signal catcher for space_pressed
    with qtbot.waitSignal(file_panel.space_pressed, timeout=1000) as blocker:
        # Right click (press without release to simulate long press)
        qtbot.mousePress(file_panel.viewport(), Qt.MouseButton.RightButton, pos=center)

    assert blocker.args == [1]  # row 1

    # Context menu shouldn't be shown immediately
    assert not context_menu_called
    
    # Wait for timer (500ms)
    qtbot.wait(600)
    
    # Now it should be called
    assert context_menu_called

def test_file_panel_right_click_short_press(qtbot, tmp_path):
    from PySide6.QtCore import Qt
    
    (tmp_path / "test1.txt").touch()
    
    model = FileSystemModel()
    model.navigate_to(str(tmp_path))
    qtbot.waitUntil(lambda: model.rowCount() > 1, timeout=1000)
    
    file_panel = FileTableView(model)
    qtbot.addWidget(file_panel)
    
    window = file_panel.window()
    context_menu_called = False
    
    def mock_show(*args, **kwargs):
        nonlocal context_menu_called
        context_menu_called = True
        
    window.show_context_menu = mock_show
    
    rect = file_panel.visualRect(file_panel.model().index(1, 0))
    center = rect.center()
    
    qtbot.mousePress(file_panel.viewport(), Qt.MouseButton.RightButton, pos=center)
    
    # Wait a little, but less than 500ms
    qtbot.wait(100)
    
    qtbot.mouseRelease(file_panel.viewport(), Qt.MouseButton.RightButton, pos=center)
    
    # Wait remaining time to ensure timer doesn't fire
    qtbot.wait(600)
    
    assert not context_menu_called

def test_file_panel_right_click_mouse_move(qtbot, tmp_path):
    from PySide6.QtCore import Qt, QPointF
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QApplication
    
    (tmp_path / "test1.txt").touch()
    
    model = FileSystemModel()
    model.navigate_to(str(tmp_path))
    qtbot.waitUntil(lambda: model.rowCount() > 1, timeout=1000)
    
    file_panel = FileTableView(model)
    qtbot.addWidget(file_panel)
    
    window = file_panel.window()
    context_menu_called = False
    
    def mock_show(*args, **kwargs):
        nonlocal context_menu_called
        context_menu_called = True
        
    window.show_context_menu = mock_show
    
    rect = file_panel.visualRect(file_panel.model().index(1, 0))
    center = rect.center()
    
    qtbot.mousePress(file_panel.viewport(), Qt.MouseButton.RightButton, pos=center)
    
    # Small move (jitter, should NOT cancel)
    global_pos_small = file_panel.viewport().mapToGlobal(center)
    global_pos_small.setX(global_pos_small.x() + 2) # small jitter
    
    # Simulate small move
    jitter_event = QMouseEvent(
        QMouseEvent.Type.MouseMove,
        QPointF(center.x() + 2, center.y()),
        QPointF(global_pos_small.x(), global_pos_small.y()),
        Qt.MouseButton.RightButton,
        Qt.MouseButton.RightButton,
        Qt.KeyboardModifier.NoModifier
    )
    file_panel.mouseMoveEvent(jitter_event)
    
    # Large move (should cancel)
    drag_dist = QApplication.startDragDistance()
    global_pos_large = file_panel.viewport().mapToGlobal(center)
    global_pos_large.setX(global_pos_large.x() + drag_dist + 5)
    
    move_event = QMouseEvent(
        QMouseEvent.Type.MouseMove,
        QPointF(center.x() + drag_dist + 5, center.y()),
        QPointF(global_pos_large.x(), global_pos_large.y()),
        Qt.MouseButton.RightButton,
        Qt.MouseButton.RightButton,
        Qt.KeyboardModifier.NoModifier
    )
    file_panel.mouseMoveEvent(move_event)
    
    # Wait for timer (500ms)
    qtbot.wait(600)
    
    # Context menu should NOT be shown
    assert not context_menu_called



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


def test_vfs_navigation_updates_tab_text_and_path_edit(qtbot, tmp_path):
    from atbcmder.ui.file_panel import FilePanel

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
    assert panel.drive_combo.minimumWidth() == 150
    assert panel.drive_combo.maximumWidth() == 180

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


