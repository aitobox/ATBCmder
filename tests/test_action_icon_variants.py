"""Actions retain the original colorful assets at compact Retina sizes."""
from PySide6.QtCore import QSize
from atbcmder.core.theme_manager import ThemeManager
from atbcmder.ui.utils import get_action_icon, get_app_icon_by_name, _render_svg_icon, invalidate_icon_cache


def test_stylish_action_icons_keep_original_colors_and_sharpness(qapp):
    manager = ThemeManager.instance()
    manager.apply("stylish")
    for command, asset in (("cm_Copy", "edit-copy"), ("cm_Move", "edit-cut"),
                           ("cm_Refresh", "view-refresh"), ("cm_ColumnsView", "view-list-details")):
        icon = get_action_icon(command, size=22)
        assert not icon.isNull()
        image = icon.pixmap(QSize(22, 22), 2).toImage()
        assert image.width() == 44
        colors = [image.pixelColor(x, y) for x in range(image.width()) for y in range(image.height()) if image.pixelColor(x, y).alpha() > 230]
        assert colors
        assert any(max(c.red(), c.green(), c.blue()) - min(c.red(), c.green(), c.blue()) > 40 for c in colors)
        assert image == get_app_icon_by_name(asset, 22).pixmap(QSize(22, 22), 2).toImage()


def test_classic_keeps_original_asset(qapp):
    ThemeManager.instance().apply("classic")
    action = get_action_icon("cm_Copy", size=22).pixmap(22, 22).toImage()
    content = get_app_icon_by_name("edit-copy", size=22).pixmap(22, 22).toImage()
    assert action == content
    assert any(action.pixelColor(x, y).blue() > action.pixelColor(x, y).red() + 40 for x in range(action.width()) for y in range(action.height()))


def test_more_action_has_visible_color_icon(qapp):
    ThemeManager.instance().apply("stylish")
    icon = get_action_icon(None, "more", 22)
    assert not icon.isNull()
    image = icon.pixmap(22, 22).toImage()
    assert any(image.pixelColor(x, y).alpha() > 230 and
               image.pixelColor(x, y).blue() - image.pixelColor(x, y).red() > 30
               for x in range(image.width()) for y in range(image.height()))


def test_theme_refresh_invalidates_icon_cache(qapp):
    ThemeManager.instance().apply("stylish")
    get_action_icon("cm_Copy", size=22)
    assert _render_svg_icon.cache_info().currsize > 0
    invalidate_icon_cache()
    assert _render_svg_icon.cache_info().currsize == 0
    assert _render_svg_icon.cache_info().maxsize == 128


def test_custom_icons_keep_original_asset(qapp, tmp_path):
    from PySide6.QtGui import QPixmap, QColor
    path = tmp_path / "custom.png"
    pixmap = QPixmap(22, 22)
    pixmap.fill(QColor("#EE2244"))
    pixmap.save(str(path))
    ThemeManager.instance().apply("stylish")
    assert get_action_icon("cm_Copy", str(path), 22).pixmap(22, 22).toImage().pixelColor(10, 10).name() == "#ee2244"


def test_missing_action_asset_has_recognizable_fallback(qapp):
    ThemeManager.instance().apply("stylish")
    image = get_action_icon("cm_UnknownCommand", "missing", 22).pixmap(22, 22).toImage()
    assert any(image.pixelColor(x, y).alpha() > 0 for x in range(image.width()) for y in range(image.height()))
