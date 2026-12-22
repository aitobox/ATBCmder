"""Middle toolbar icons render at full size with a comfortable hit target (#302)."""
from __future__ import annotations

import pytest
from PySide6.QtWidgets import QToolButton

from atbcmder.core.config import Config
from atbcmder.core.theme_manager import ThemeManager
from atbcmder.core.toolbar_manager import ToolbarManager
from atbcmder.ui.middle_toolbar import MiddleToolBarWidget

MIN_HIT_TARGET = 24


def _drawn_ink(button: QToolButton) -> tuple[int, int]:
    """Size of the painted icon: pixels that differ clearly from the button background."""
    image = button.grab().toImage()
    background = image.pixelColor(image.width() // 2, 1)
    xs: list[int] = []
    ys: list[int] = []
    # Skip the 2px frame so focus/hover borders are not counted as ink.
    for y in range(2, image.height() - 2):
        for x in range(2, image.width() - 2):
            c = image.pixelColor(x, y)
            diff = abs(c.red() - background.red()) + abs(c.green() - background.green()) + abs(c.blue() - background.blue())
            if diff > 120:
                xs.append(x)
                ys.append(y)
    assert xs, "no icon pixels painted"
    return max(xs) - min(xs) + 1, max(ys) - min(ys) + 1


def _pixmap_ink(button: QToolButton) -> tuple[int, int]:
    """Ink size of the icon pixmap at the configured icon size (unscaled)."""
    image = button.icon().pixmap(button.iconSize()).toImage()
    xs = [x for y in range(image.height()) for x in range(image.width()) if image.pixelColor(x, y).alpha() > 40]
    ys = [y for y in range(image.height()) for x in range(image.width()) if image.pixelColor(x, y).alpha() > 40]
    return max(xs) - min(xs) + 1, max(ys) - min(ys) + 1


def _toolbar(qtbot, *, horizontal: bool) -> MiddleToolBarWidget:
    widget = MiddleToolBarWidget(None, None)
    qtbot.addWidget(widget)
    widget.set_horizontal_panels_mode(horizontal)
    tdef = ToolbarManager().get_toolbar("middle")
    assert tdef is not None
    widget.populate(tdef, lambda *_a: None, None)
    widget.apply_appearance(Config())
    widget.resize(widget.sizeHint())
    widget.show()
    return widget


@pytest.mark.parametrize("theme", ["stylish", "classic"])
@pytest.mark.parametrize("horizontal", [False, True])
def test_default_icons_render_at_least_20px(qtbot, theme, horizontal):
    ThemeManager.instance().apply(theme)
    try:
        widget = _toolbar(qtbot, horizontal=horizontal)
        buttons = [b for b in widget.findChildren(QToolButton) if not b.icon().isNull()]
        assert buttons
        for button in buttons[:4]:
            assert button.width() >= MIN_HIT_TARGET and button.height() >= MIN_HIT_TARGET
            assert button.iconSize().width() == 24
            ink_w, ink_h = _drawn_ink(button)
            assert max(ink_w, ink_h) >= 20, f"icon drawn at {ink_w}x{ink_h}px"
            # Not scaled down by padding: the painted icon is as large as its pixmap.
            assert max(ink_w, ink_h) >= max(_pixmap_ink(button)) - 1
    finally:
        ThemeManager.instance().apply("stylish")


def test_button_grows_with_a_larger_icon_size(qtbot):
    Config().set("middle_toolbar", "icon_size", 32)
    widget = _toolbar(qtbot, horizontal=False)
    button = next(b for b in widget.findChildren(QToolButton) if not b.icon().isNull())
    assert button.iconSize().width() == 32
    assert button.width() >= 32 + 4
    assert widget.width() >= button.width()


def test_directional_icons_keep_full_size_at_retina_2x(qapp):
    from PySide6.QtCore import QSize
    from PySide6.QtGui import QColor
    from atbcmder.ui.middle_toolbar import directional_icon
    from atbcmder.ui.utils import get_action_icon

    def _top_half_ink_width(pixmap) -> int:
        image = pixmap.toImage()
        xs = [
            x
            for y in range(image.height() // 2)
            for x in range(image.width())
            if image.pixelColor(x, y).alpha() > 20
        ]
        assert xs, "no ink pixels in top half"
        return max(xs) - min(xs) + 1

    base = get_action_icon("cm_Copy", "edit-copy", size=24)
    d_icon = directional_icon(base, 24, "right", QColor("#0062CC"), QColor("#FFFFFF"))
    for dpr in (1.0, 2.0):
        base_w = _top_half_ink_width(base.pixmap(QSize(24, 24), dpr))
        dir_w = _top_half_ink_width(d_icon.pixmap(QSize(24, 24), dpr))
        assert abs(dir_w - base_w) <= 1, f"dpr={dpr}: directional={dir_w} vs base={base_w}"
