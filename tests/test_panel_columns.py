"""Tests for user-configurable file panel column order and visibility (issue #237)."""
from __future__ import annotations

import pytest
from PySide6.QtCore import Qt

from atbcmder.core.config import Config
from atbcmder.core.fs_model import COL_IDX, FileSystemModel
from atbcmder.core.panel_columns import (
    DEFAULT_ORDER,
    DEFAULT_VISIBLE,
    ORDER_KEY,
    VISIBLE_KEY,
    load_column_config,
    normalize_order,
    normalize_visible,
)


@pytest.fixture(autouse=True)
def _isolate_config(tmp_path, monkeypatch):
    import atbcmder.core.config as cfg_mod
    monkeypatch.setattr(cfg_mod, "_CONFIG_DIR", tmp_path)
    monkeypatch.setattr(cfg_mod, "_CONFIG_FILE", tmp_path / "test_config.xml")
    Config._instance = None
    yield
    Config._instance = None


def _visual_keys(view) -> list[str]:
    """Visible column keys in visual (on-screen) order."""
    header = view.horizontalHeader()
    names = {idx: key for key, idx in COL_IDX.items()}
    keys = []
    for visual in range(header.count()):
        logical = header.logicalIndex(visual)
        if not view.isColumnHidden(logical):
            keys.append(names[logical])
    return keys


def _make_view(qtbot, side: str = "left"):
    from atbcmder.ui.file_table_view import FileTableView
    view = FileTableView(FileSystemModel(), side=side)
    qtbot.addWidget(view)
    return view


# ---------------------------------------------------------------------------
# Normalization
# ---------------------------------------------------------------------------

class TestNormalization:
    def test_order_none_falls_back_to_default(self) -> None:
        assert normalize_order(None) == DEFAULT_ORDER

    def test_order_drops_unknown_and_duplicates_and_appends_missing(self) -> None:
        raw = ["owner", "name", "bogus", "owner", "size", "path"]
        assert normalize_order(raw) == ["owner", "size", "ext", "modified", "permissions"]

    def test_order_wrong_type(self) -> None:
        assert normalize_order("ext,size") == DEFAULT_ORDER

    def test_visible_defaults_and_coercion(self) -> None:
        raw = {"ext": False, "owner": "no", "bogus": False}
        visible = normalize_visible(raw)
        assert visible == {**DEFAULT_VISIBLE, "ext": False}

    def test_visible_wrong_type(self) -> None:
        assert normalize_visible(["ext"]) == DEFAULT_VISIBLE


# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

class TestConfig:
    def test_defaults(self) -> None:
        order, visible = load_column_config(Config())
        assert order == DEFAULT_ORDER
        assert visible == DEFAULT_VISIBLE
        assert Config().get("view", "columns_left", default=None) is None
        assert Config().get("view", "columns_right", default=None) is None

    def test_persists_across_restart(self) -> None:
        cfg = Config()
        cfg.set("view", ORDER_KEY, ["owner", "ext", "size", "modified", "permissions"])
        cfg.set("view", VISIBLE_KEY, {**DEFAULT_VISIBLE, "permissions": False})
        cfg.save()
        Config._instance = None
        order, visible = load_column_config(Config())
        assert order == ["owner", "ext", "size", "modified", "permissions"]
        assert visible["permissions"] is False
        assert visible["owner"] is True

    def test_legacy_column_stubs_are_dropped_on_load(self, tmp_path) -> None:
        import atbcmder.core.config as cfg_mod
        cfg_mod._CONFIG_FILE.write_text(
            '<?xml version="1.0" encoding="utf-8"?>\n<atbcmder><view>'
            '<columns_left><Item Value="name"/></columns_left>'
            '<columns_right><Item Value="name"/></columns_right>'
            '</view></atbcmder>',
            encoding="utf-8",
        )
        Config._instance = None
        cfg = Config()
        assert cfg.get("view", "columns_left", default=None) is None
        assert cfg.get("view", "columns_right", default=None) is None
        assert "columns_left" not in cfg_mod._CONFIG_FILE.read_text(encoding="utf-8")

    def test_bundled_templates_have_no_legacy_stubs(self) -> None:
        import importlib.resources
        for name in ("default_config.xml", "test_config.xml"):
            text = importlib.resources.files("atbcmder.resources").joinpath(name).read_text("utf-8")
            assert "columns_left" not in text and "columns_right" not in text
            assert "panel_column_order" in text and "panel_column_visible" in text


# ---------------------------------------------------------------------------
# FileTableView
# ---------------------------------------------------------------------------

class TestFileTableView:
    def test_default_layout(self, qtbot) -> None:
        view = _make_view(qtbot)
        assert _visual_keys(view) == ["name", *DEFAULT_ORDER]

    def test_applied_at_construction(self, qtbot) -> None:
        Config().set("view", ORDER_KEY, ["owner", "size", "ext", "modified", "permissions"])
        Config().set("view", VISIBLE_KEY, {**DEFAULT_VISIBLE, "modified": False})
        view = _make_view(qtbot)
        assert _visual_keys(view) == ["name", "owner", "size", "ext", "permissions"]

    def test_apply_column_config_live(self, qtbot) -> None:
        view = _make_view(qtbot)
        Config().set("view", ORDER_KEY, ["permissions", "ext"])
        Config().set("view", VISIBLE_KEY, {"owner": False, "size": False})
        view.apply_column_config()
        assert _visual_keys(view) == ["name", "permissions", "ext", "modified"]
        # Restoring defaults puts everything back.
        Config().set("view", ORDER_KEY, list(DEFAULT_ORDER))
        Config().set("view", VISIBLE_KEY, dict(DEFAULT_VISIBLE))
        view.apply_column_config()
        assert _visual_keys(view) == ["name", *DEFAULT_ORDER]

    def test_all_secondary_hidden_keeps_name(self, qtbot) -> None:
        Config().set("view", VISIBLE_KEY, {k: False for k in DEFAULT_ORDER})
        view = _make_view(qtbot)
        assert _visual_keys(view) == ["name"]

    def test_path_and_tag_columns_untouched(self, qtbot) -> None:
        Config().set("view", ORDER_KEY, ["owner", "ext", "size", "modified", "permissions"])
        view = _make_view(qtbot)
        assert view.isColumnHidden(COL_IDX["path"])
        assert view.isColumnHidden(COL_IDX["color_tag"])
        header = view.horizontalHeader()
        assert header.visualIndex(COL_IDX["path"]) > len(DEFAULT_ORDER)
        assert header.visualIndex(COL_IDX["color_tag"]) > len(DEFAULT_ORDER)

    def test_brief_view_precedence_and_restore(self, qtbot) -> None:
        Config().set("view", ORDER_KEY, ["size", "ext", "modified", "permissions", "owner"])
        Config().set("view", VISIBLE_KEY, {**DEFAULT_VISIBLE, "owner": False})
        view = _make_view(qtbot)
        view.set_brief_view(True)
        assert _visual_keys(view) == ["name"]
        # Options applied while brief view is on must not reveal columns.
        Config().set("view", VISIBLE_KEY, {**DEFAULT_VISIBLE, "owner": False, "ext": False})
        view.apply_column_config()
        assert _visual_keys(view) == ["name"]
        view.set_brief_view(False)
        assert _visual_keys(view) == ["name", "size", "modified", "permissions"]

    def test_name_stays_pinned_on_user_drag(self, qtbot) -> None:
        view = _make_view(qtbot)
        header = view.horizontalHeader()
        header.moveSection(0, 3)  # simulate a user dragging Name
        assert header.visualIndex(COL_IDX["name"]) == 0
        # Other sections may still be reordered by drag.
        header.moveSection(header.visualIndex(COL_IDX["owner"]), 1)
        assert header.visualIndex(COL_IDX["owner"]) == 1
        assert header.visualIndex(COL_IDX["name"]) == 0

    def test_stretch_detection_uses_visual_order(self, qtbot) -> None:
        """An auto-stretch of the visually-last column must not persist widths."""
        Config().set("view", "auto_fit_mode", "fixed")
        Config().set("view", ORDER_KEY, ["owner", "ext", "size", "modified", "permissions"])
        view = _make_view(qtbot)
        view._init_done = True
        view._simulating_user_drag = True
        last = COL_IDX["permissions"]
        view._on_section_resized(last, 100, 150)
        assert not view._persist_timer.isActive()
        # A real drag on a non-last column is still persisted.
        view._on_section_resized(COL_IDX["owner"], 100, 150)
        assert view._persist_timer.isActive()


# ---------------------------------------------------------------------------
# Options page
# ---------------------------------------------------------------------------

def _list_state(page) -> tuple[list[str], dict[str, bool]]:
    return page._columns_state()


class TestOptionsPage:
    def _page(self, qtbot):
        from atbcmder.ui.options.page_fileview import FileViewPage
        page = FileViewPage()
        qtbot.addWidget(page)
        return page

    def test_loads_config(self, qtbot) -> None:
        Config().set("view", ORDER_KEY, ["owner", "ext", "size", "modified", "permissions"])
        Config().set("view", VISIBLE_KEY, {**DEFAULT_VISIBLE, "size": False})
        page = self._page(qtbot)
        order, visible = _list_state(page)
        assert order == ["owner", "ext", "size", "modified", "permissions"]
        assert visible["size"] is False
        assert page._columns_list.count() == len(DEFAULT_ORDER)
        assert not page.is_dirty()

    def test_items_are_checkable_and_draggable(self, qtbot) -> None:
        page = self._page(qtbot)
        lst = page._columns_list
        assert lst.dragDropMode() == lst.DragDropMode.InternalMove
        for row in range(lst.count()):
            flags = lst.item(row).flags()
            assert flags & Qt.ItemFlag.ItemIsUserCheckable
            assert flags & Qt.ItemFlag.ItemIsDragEnabled
            assert "⠿" in lst.item(row).text()

    def test_uncheck_and_reorder_then_save(self, qtbot) -> None:
        page = self._page(qtbot)
        lst = page._columns_list
        lst.item(3).setCheckState(Qt.CheckState.Unchecked)  # permissions
        assert page.is_dirty()
        item = lst.takeItem(0)  # ext
        lst.insertItem(2, item)  # after size, modified
        page.save_settings()
        Config._instance = None
        order, visible = load_column_config(Config())
        assert order == ["size", "modified", "ext", "permissions", "owner"]
        assert visible["permissions"] is False

    def test_reset_to_defaults(self, qtbot) -> None:
        Config().set("view", ORDER_KEY, ["owner", "permissions", "modified", "size", "ext"])
        Config().set("view", VISIBLE_KEY, {k: False for k in DEFAULT_ORDER})
        page = self._page(qtbot)
        page._columns_reset_btn.click()
        assert _list_state(page) == (DEFAULT_ORDER, DEFAULT_VISIBLE)
        assert page.is_dirty()

    def test_retranslate_keeps_keys(self, qtbot) -> None:
        page = self._page(qtbot)
        before = _list_state(page)
        page.retranslate_ui()
        assert _list_state(page) == before
        assert page._columns_group.title()
        assert page._columns_reset_btn.text()


# ---------------------------------------------------------------------------
# Hot reload through MainWindow._apply_options_changes
# ---------------------------------------------------------------------------

def test_apply_options_changes_updates_all_tabs(qtbot, tmp_path) -> None:
    from unittest.mock import patch
    from atbcmder.ui.main_window import MainWindow
    with patch("atbcmder.core.config.Config.save"):
        window = MainWindow()
    qtbot.addWidget(window)
    window.left_panel.add_tab(str(tmp_path))
    views = [
        tab.table_view
        for panel in (window.left_panel, window.right_panel)
        for tab in panel.tabs
    ]
    assert len(views) >= 3
    Config().set("view", ORDER_KEY, ["owner", "ext", "size", "modified", "permissions"])
    Config().set("view", VISIBLE_KEY, {**DEFAULT_VISIBLE, "ext": False})
    with patch("atbcmder.core.config.Config.save"):
        window._apply_options_changes()
    window._background_ops.clear()
    for view in views:
        if view._brief_view:
            continue
        assert _visual_keys(view) == ["name", "owner", "size", "modified", "permissions"]
