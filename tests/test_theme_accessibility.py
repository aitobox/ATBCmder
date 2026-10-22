"""Default theme controls expose names and keyboard operation."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QToolButton
from atbcmder.core.theme_tokens import AppearanceState
from atbcmder.core.theme_manager import ThemeManager
from atbcmder.ui.rich_tooltip import attach_rich_tooltip, update_rich_tooltip
from atbcmder.ui.tooltip_registry import TooltipData
from atbcmder.ui.segmented_control import MacSegmentedControl


def test_rich_tooltip_keeps_accessible_name_when_native_tip_cleared(qtbot):
    button = QToolButton()
    qtbot.addWidget(button)
    attach_rich_tooltip(button, TooltipData("Copy", "Copy selected files", "F5", ""))
    assert button.toolTip() == ""
    assert button.accessibleName() == "Copy"
    assert button.accessibleDescription() == "Copy selected files"
    update_rich_tooltip(button, TooltipData("复制", "复制选中文件", "F5", ""))
    assert button.accessibleName() == "复制"
    button.setAccessibleName("Custom name")
    update_rich_tooltip(button, TooltipData("Copy", "Copy selected files", "F5", ""))
    assert button.accessibleName() == "Custom name"


def test_segmented_control_keyboard_and_reduced_motion(qtbot, monkeypatch):
    ctrl = MacSegmentedControl(["List", "Details", "Thumbs"])
    qtbot.addWidget(ctrl)
    ctrl.show()
    monkeypatch.setattr(ThemeManager.instance(), "appearance", lambda: AppearanceState(reduce_motion=True))
    ctrl.setFocus()
    qtbot.keyClick(ctrl, Qt.Key.Key_End)
    assert ctrl.current_index() == 2
    assert ctrl._pill_pos == 2.0
    assert ctrl.accessibleDescription() == "Thumbs"
    qtbot.keyClick(ctrl, Qt.Key.Key_Left)
    assert ctrl.current_index() == 1
    qtbot.keyClick(ctrl, Qt.Key.Key_Home)
    assert ctrl.current_index() == 0
