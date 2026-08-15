import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QStandardItemModel, QStandardItem
from PySide6.QtWidgets import QTableView, QHeaderView
from atbcmder.ui.macos_headerview import MacHeaderView


def test_mac_headerview_is_native(qtbot):
    """MacHeaderView should be a pure QHeaderView subclass with no behavior overrides."""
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

    # MacHeaderView must be a QHeaderView instance
    assert isinstance(header, QHeaderView)

    # Interactive resize mode must be preserved
    assert header.sectionResizeMode(0) == QHeaderView.ResizeMode.Interactive

    # Must have sections
    assert header.count() == 4
