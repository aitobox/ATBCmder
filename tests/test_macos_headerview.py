import pytest
from PySide6.QtCore import Qt, QEvent, QPointF
from PySide6.QtGui import QStandardItemModel, QStandardItem
from PySide6.QtWidgets import QTableView, QHeaderView
from atbcmder.ui.macos_headerview import MacHeaderView


def test_mac_headerview_height(qtbot):
    """MacHeaderView sizeHint height should be >= HEADER_HEIGHT."""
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

    assert header.sizeHint().height() >= MacHeaderView.HEADER_HEIGHT
    assert header.minimumSectionSize() >= 18


def test_mac_headerview_boundary_detection(qtbot):
    """_section_at_boundary should return True within RESIZE_HIT_THRESHOLD of a boundary."""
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

    # Section 0 right boundary
    boundary = header.sectionViewportPosition(0) + header.sectionSize(0)
    assert boundary > 0

    # Within threshold: should be True
    assert header._section_at_boundary(boundary - 2) is True
    assert header._section_at_boundary(boundary + 2) is True
    assert header._section_at_boundary(boundary) is True

    # Far outside threshold: should be False
    assert header._section_at_boundary(boundary - 50) is False
