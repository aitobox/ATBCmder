import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication
from atbcmder.ui.segmented_control import MacSegmentedControl

def test_mac_segmented_control(qtbot):
    ctrl = MacSegmentedControl(items=["List", "Details", "Thumbs"])
    qtbot.addWidget(ctrl)
    
    assert ctrl.count() == 3
    assert ctrl.current_index() == 0
    
    events = []
    ctrl.selection_changed.connect(lambda idx: events.append(idx))
    
    ctrl.set_current_index(2)
    assert ctrl.current_index() == 2
    assert events == [2]
