import pytest
from PySide6.QtCore import Qt, QPoint
from PySide6.QtWidgets import QTabWidget, QWidget, QApplication
from atbcmder.ui.macos_tabbar import MacNativeTabBar

def test_mac_native_tab_bar(qtbot):
    tabs = QTabWidget()
    bar = MacNativeTabBar(tabs)
    tabs.setTabBar(bar)
    
    tab1 = QWidget()
    tab2 = QWidget()
    tabs.addTab(tab1, "Folder 1")
    tabs.addTab(tab2, "Folder 2")
    
    qtbot.addWidget(tabs)
    tabs.show()
    
    assert bar.count() == 2
    size_hint = bar.tabSizeHint(0)
    assert size_hint.height() == 28
    assert size_hint.width() >= 80
