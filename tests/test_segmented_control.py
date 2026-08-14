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


def test_middle_toolbar_segmented_control_integration(qtbot):
    from PySide6.QtWidgets import QWidget
    from atbcmder.ui.middle_toolbar import MiddleToolBarWidget
    from atbcmder.core.theme_manager import ThemeManager

    left = QWidget()
    right = QWidget()
    qtbot.addWidget(left)
    qtbot.addWidget(right)

    toolbar = MiddleToolBarWidget(left, right)
    qtbot.addWidget(toolbar)
    toolbar.show()

    # Test stylish theme
    ThemeManager.instance().apply("stylish")
    assert hasattr(toolbar, "segmented_control")
    assert not toolbar.segmented_control.isHidden()

    ratios = []
    toolbar.panel_ratio_changed.connect(lambda r: ratios.append(r))

    # Select ratio 70:30 (index 1 -> 0.7)
    toolbar.segmented_control.set_current_index(1)
    assert abs(toolbar.get_ratio() - 0.7) < 0.01
    assert len(ratios) > 0 and abs(ratios[-1] - 0.7) < 0.01

    # Select ratio 30:70 (index 2 -> 0.3)
    toolbar.segmented_control.set_current_index(2)
    assert abs(toolbar.get_ratio() - 0.3) < 0.01

    # Test classic theme fallback
    ThemeManager.instance().apply("classic")
    assert toolbar.segmented_control.isHidden()

