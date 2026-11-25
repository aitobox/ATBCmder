import pytest
from PySide6.QtWidgets import QApplication
from PySide6.QtTest import QTest
from PySide6.QtCore import Qt, QPoint
from atbcmder.ui.file_panel import FileTableView
from atbcmder.core.fs_model import FileSystemModel, FileEntry


def test_file_table_view_header_sections_clickable(qtbot):
    model = FileSystemModel()
    model._entries = [
        FileEntry.virtual("..", is_dir=True, size=-1, mtime=0.0),
        FileEntry.virtual("b.txt", is_dir=False, size=200, mtime=100.0),
        FileEntry.virtual("a.txt", is_dir=False, size=500, mtime=200.0),
    ]
    view = FileTableView(model)
    qtbot.addWidget(view)
    header = view.horizontalHeader()

    assert header.sectionsClickable() is True


def test_file_table_view_header_click_triggers_sorting(qtbot):
    model = FileSystemModel()
    model._entries = [
        FileEntry.virtual("..", is_dir=True, size=-1, mtime=0.0),
        FileEntry.virtual("b.txt", is_dir=False, size=200, mtime=100.0),
        FileEntry.virtual("a.txt", is_dir=False, size=500, mtime=200.0),
    ]
    view = FileTableView(model)
    qtbot.addWidget(view)
    view.resize(600, 400)
    view.show()
    header = view.horizontalHeader()
    header.resizeSection(0, 100)
    header.resizeSection(1, 100)
    header.resizeSection(2, 100)

    # Click section 2 (Size column) body (pos 250 is inside section 2 [200, 300])
    pos = QPoint(header.sectionViewportPosition(2) + 50, 10)
    QTest.mouseClick(header.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, pos)

    assert model._sort_col == 2
    assert model._sort_order == Qt.SortOrder.AscendingOrder
    assert [e.name for e in model.entries] == ["..", "b.txt", "a.txt"]

    # Repeated click toggles sort order to descending
    QTest.mouseClick(header.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, pos)
    assert model._sort_col == 2
    assert model._sort_order == Qt.SortOrder.DescendingOrder
    assert [e.name for e in model.entries] == ["..", "a.txt", "b.txt"]


def test_file_table_view_header_boundary_click_does_not_sort(qtbot):
    model = FileSystemModel()
    model._entries = [
        FileEntry.virtual("..", is_dir=True, size=-1, mtime=0.0),
        FileEntry.virtual("b.txt", is_dir=False, size=200, mtime=100.0),
        FileEntry.virtual("a.txt", is_dir=False, size=500, mtime=200.0),
    ]
    view = FileTableView(model)
    qtbot.addWidget(view)
    view.resize(600, 400)
    view.show()
    header = view.horizontalHeader()
    header.resizeSection(0, 100)
    header.resizeSection(1, 100)
    header.resizeSection(2, 100)

    # Click within 8px HIT_RADIUS boundary of section 0 (e.g. x=98)
    initial_col = model._sort_col
    initial_order = model._sort_order
    boundary_pos = QPoint(header.sectionViewportPosition(0) + header.sectionSize(0) - 2, 10)
    QTest.mouseClick(header.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, boundary_pos)

    # HeaderResizeCursorController consumes boundary clicks; sort order must not change
    assert model._sort_col == initial_col
    assert model._sort_order == initial_order


from atbcmder.ui.main_window import MainWindow

def test_main_window_sort_shortcuts_update_header_indicator(qtbot, monkeypatch, tmp_path):
    monkeypatch.setattr("atbcmder.core.session_manager.SessionManager.load", lambda: None)
    monkeypatch.setattr("atbcmder.ui.main_window.MainWindow._show_release_notes", lambda *a, **kw: None)

    (tmp_path / "b.txt").write_text("bbb")
    (tmp_path / "a.txt").write_text("a")

    window = MainWindow()
    qtbot.addWidget(window)
    window.resize(800, 600)
    window.show()

    tab = window.active_panel.current_tab()
    tab.model.navigate_to(str(tmp_path))
    if tab.model._loader:
        tab.model._loader.wait(2000)

    header = tab.table_view.horizontalHeader()

    # Sort by Size via command
    window.cmd_SortBySize()
    assert tab.model._sort_col == 2
    assert header.sortIndicatorSection() == 2
    assert header.sortIndicatorOrder() == Qt.SortOrder.AscendingOrder

    # Sort by Name via command
    window.cmd_SortByName()
    assert tab.model._sort_col == 0
    assert header.sortIndicatorSection() == 0


from unittest.mock import MagicMock, patch
from atbcmder.vfs.base_network import RemoteEntry
from atbcmder.vfs.session_cache import VFSSessionCache
from atbcmder.ui.file_panel import FilePanel

def test_network_vfs_panel_mouse_click_sorting_e2e(qtbot):
    mock_driver = MagicMock()
    mock_driver.listdir.return_value = [
        RemoteEntry(name="zeta.txt", path="/remote/zeta.txt", is_dir=False, size=100, mtime=1000.0),
        RemoteEntry(name="alpha.txt", path="/remote/alpha.txt", is_dir=False, size=5000, mtime=500.0),
        RemoteEntry(name="beta_dir", path="/remote/beta_dir", is_dir=True, size=-1, mtime=2000.0),
    ]

    with patch("atbcmder.vfs.vfs_manager.VFSManager.get_instance") as mock_vm:
        mock_vm.return_value.get_fs.side_effect = Exception("Force fallback")
        with patch.object(VFSSessionCache, "get_or_connect", return_value=mock_driver):
            panel = FilePanel("/tmp")
            qtbot.addWidget(panel)
            panel.resize(800, 600)
            panel.show()
            tab = panel.current_tab()
            tab.model.navigate_to("vfs://sftp://user@host/remote")
            qtbot.waitUntil(lambda: len(tab.model.entries) == 4, timeout=5000)

            header = tab.table_view.horizontalHeader()
            assert header.sectionsClickable() is True

            # Click Size column header body (section 2)
            pos_size = QPoint(header.sectionViewportPosition(2) + 50, 10)
            QTest.mouseClick(header.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, pos_size)

            assert tab.model._sort_col == 2
            assert [e.name for e in tab.model.entries] == ["..", "beta_dir", "zeta.txt", "alpha.txt"]
            assert header.sortIndicatorSection() == 2
