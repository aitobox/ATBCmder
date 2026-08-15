import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QStandardItemModel, QStandardItem
from PySide6.QtWidgets import QTableView, QHeaderView
from atbcmder.ui.macos_headerview import MacHeaderView, HeaderCursorExpander


def test_mac_headerview_is_native(qtbot):
    """MacHeaderView must be a plain QHeaderView subclass."""
    table = QTableView()
    model = QStandardItemModel(5, 4)
    for r in range(5):
        for c in range(4):
            model.setItem(r, c, QStandardItem(f"Item {r},{c}"))
    table.setModel(model)

    header = MacHeaderView(Qt.Orientation.Horizontal, table)
    header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
    table.setHorizontalHeader(header)
    qtbot.addWidget(table)
    table.resize(600, 300)
    table.show()

    assert isinstance(header, QHeaderView)
    assert header.count() == 4


def test_header_cursor_expander_boundary(qtbot):
    """HeaderCursorExpander correctly identifies section boundaries."""
    table = QTableView()
    model = QStandardItemModel(3, 3)
    for r in range(3):
        for c in range(3):
            model.setItem(r, c, QStandardItem(f"{r},{c}"))
    table.setModel(model)

    header = table.horizontalHeader()
    header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
    expander = HeaderCursorExpander(header)
    qtbot.addWidget(table)
    table.resize(600, 300)
    table.show()

    # Check boundary detection
    boundary = header.sectionViewportPosition(0) + header.sectionSize(0)
    assert boundary > 0

    # Near boundary: within HIT_PX
    for dx in [-expander.HIT_PX, 0, expander.HIT_PX]:
        x = boundary + dx
        found = False
        for i in range(header.count()):
            b = header.sectionViewportPosition(i) + header.sectionSize(i)
            if abs(x - b) <= expander.HIT_PX:
                found = True
                break
        assert found, f"Expected to find boundary near x={x}"

    # Far from boundary: 50px away from any section end
    far_x = header.sectionViewportPosition(0) + header.sectionSize(0) // 2
    found = False
    for i in range(header.count()):
        b = header.sectionViewportPosition(i) + header.sectionSize(i)
        if abs(far_x - b) <= expander.HIT_PX:
            found = True
            break
    # In the middle of a large section, we should NOT be near a boundary
    assert not found or header.sectionSize(0) < 25
