"""Copy and Move in the centre toolbar point from the active panel to the target (issue #451)."""
from types import SimpleNamespace

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QBoxLayout, QWidget

from atbcmder.core.toolbar_manager import ToolbarDef, ToolbarItem
from atbcmder.ui.middle_toolbar import MiddleToolBarWidget, directional_accessible_name


class _Panel(QWidget):
    def __init__(self):
        super().__init__()
        self.is_active = False


def _toolbar_def(copy_icon="edit-copy", move_icon="edit-cut", icon_path=None):
    return ToolbarDef(name="middle", visible=True, items=[
        ToolbarItem(item_type="button", command_id="cm_Copy", icon_name=copy_icon, icon_path=icon_path),
        ToolbarItem(item_type="button", command_id="cm_Move", icon_name=move_icon),
        ToolbarItem(item_type="button", command_id="cm_Delete", icon_name="edit-delete"),
    ])


@pytest.fixture
def layout(qtbot):
    host = QWidget()
    qtbot.addWidget(host)
    box = QBoxLayout(QBoxLayout.Direction.LeftToRight, host)
    left, right = _Panel(), _Panel()
    bar = MiddleToolBarWidget(left, right, host)
    box.addWidget(left, 1)
    box.addWidget(bar)
    box.addWidget(right, 1)
    host.resize(900, 400)
    window = SimpleNamespace(command_registry=SimpleNamespace(get_info=lambda _c: None), _cfg=None)
    bar.populate(_toolbar_def(), lambda _c: None, window)
    host.show()
    qtbot.waitExposed(host)
    return SimpleNamespace(host=host, box=box, left=left, right=right, bar=bar, window=window)


def _activate(env, panel):
    env.left.is_active = panel is env.left
    env.right.is_active = panel is env.right
    env.bar.update_direction()


def _names(env):
    return [b.accessibleName() for b in env.bar.directional_buttons()]


def test_icons_flip_with_the_active_panel(layout):
    _activate(layout, layout.left)
    assert layout.bar.transfer_direction() == "right"
    assert _names(layout) == ["Copy to right panel", "Move to right panel"]
    first_icon = layout.bar.directional_buttons()[0].icon().cacheKey()
    _activate(layout, layout.right)
    assert layout.bar.transfer_direction() == "left"
    assert _names(layout) == ["Copy to left panel", "Move to left panel"]
    assert layout.bar.directional_buttons()[0].icon().cacheKey() != first_icon


def test_stacked_panels_point_down_and_up(layout, qtbot):
    layout.box.setDirection(QBoxLayout.Direction.TopToBottom)
    layout.bar.set_horizontal_panels_mode(True)
    layout.host.resize(600, 900)
    qtbot.wait(20)
    _activate(layout, layout.left)
    assert layout.bar.transfer_direction() == "down"
    _activate(layout, layout.right)
    assert layout.bar.transfer_direction() == "up"
    assert _names(layout)[0] == "Copy to top panel"


def test_right_to_left_layout_points_at_the_visual_target(layout, qtbot):
    layout.host.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
    qtbot.wait(20)
    _activate(layout, layout.left)
    # The left panel is drawn on the right in right-to-left languages.
    assert layout.bar.transfer_direction() == "left"


def test_custom_icons_are_left_alone(qtbot):
    bar = MiddleToolBarWidget(_Panel(), _Panel())
    qtbot.addWidget(bar)
    window = SimpleNamespace(command_registry=SimpleNamespace(get_info=lambda _c: None), _cfg=None)
    bar.populate(_toolbar_def(copy_icon="star", icon_path=None), lambda _c: None, window)
    commands = [b.property("directionalCommand") for b in bar.directional_buttons()]
    assert commands == ["cm_Move"]
    bar.populate(_toolbar_def(icon_path="/tmp/custom.png"), lambda _c: None, window)
    assert [b.property("directionalCommand") for b in bar.directional_buttons()] == ["cm_Move"]


def test_other_buttons_keep_their_icons(layout):
    _activate(layout, layout.right)
    from PySide6.QtWidgets import QToolButton
    others = [b for b in layout.bar.findChildren(QToolButton) if not b.property("directionalCommand")]
    assert others and all(not b.property("transferDirection") for b in others)


@pytest.mark.parametrize("direction", ["left", "right", "up", "down"])
def test_accessible_names_name_the_target(direction):
    assert directional_accessible_name("cm_Copy", direction).startswith("Copy to ")
    assert directional_accessible_name("cm_Move", direction).startswith("Move to ")


def test_main_window_updates_direction_on_panel_switch(qtbot):
    from atbcmder.core.config import Config
    from atbcmder.ui.main_window import MainWindow
    cfg = Config()
    cfg.set("middle_toolbar", "show_toolbar", None)
    cfg.set("middle_toolbar", "use_classic_splitter", False)
    w = MainWindow()
    qtbot.addWidget(w)
    w.resize(1280, 800)
    w.show()
    qtbot.waitExposed(w)
    w._set_active_panel(w.left_panel)
    assert w.middle_toolbar_bar.transfer_direction() == "right"
    w._set_active_panel(w.right_panel)
    assert w.middle_toolbar_bar.transfer_direction() == "left"
