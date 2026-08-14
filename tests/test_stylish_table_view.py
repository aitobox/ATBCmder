import pytest
from PySide6.QtCore import Qt, QRect
from PySide6.QtWidgets import QTableView, QApplication
from atbcmder.ui.delegates import MacFileItemDelegate
from atbcmder.core.theme_manager import ThemeManager

def test_mac_file_item_delegate(qtbot):
    ThemeManager.instance().apply("stylish")
    view = QTableView()
    delegate = MacFileItemDelegate(view)
    view.setItemDelegate(delegate)
    qtbot.addWidget(view)
    
    assert delegate is not None
    assert delegate.CORNER_RADIUS == 5
    assert delegate.INSET_MARGIN_X == 4
    
    ThemeManager.instance().apply("classic")
