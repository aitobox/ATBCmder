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
    assert [e.name for e in model.entries] == ["..", "b.txt", "a.txt"]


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
