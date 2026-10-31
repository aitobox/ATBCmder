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
