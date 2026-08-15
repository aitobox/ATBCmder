import pytest
from PySide6.QtCore import Qt, QPoint
from PySide6.QtGui import QStandardItemModel, QStandardItem
from PySide6.QtWidgets import QTableView, QApplication, QHeaderView
from atbcmder.ui.macos_headerview import MacHeaderView


def test_mac_headerview_resize_hit_test(qtbot):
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

    # Section 0 right border position
    sec0_end = header.sectionViewportPosition(0) + header.sectionSize(0)
    assert sec0_end > 0

    # Within +/- 6px should hit section 0
    hit_pos = QPoint(sec0_end - 2, 10)
    assert header._get_resize_section_at(hit_pos) == 0

    # Far away should not hit
    no_hit_pos = QPoint(sec0_end - 20, 10)
    assert header._get_resize_section_at(no_hit_pos) == -1
