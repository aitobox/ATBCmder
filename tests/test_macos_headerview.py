import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QStandardItemModel, QStandardItem
from PySide6.QtWidgets import QTableView, QHeaderView
from atbcmder.ui.macos_headerview import MacHeaderView


def test_mac_headerview_height(qtbot):
    """MacHeaderView should report at least HEADER_HEIGHT in sizeHint."""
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

    # sizeHint height should be at least HEADER_HEIGHT
    assert header.sizeHint().height() >= MacHeaderView.HEADER_HEIGHT

    # minimumSectionSize should be reasonable
    assert header.minimumSectionSize() >= 18
