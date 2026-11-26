"""Quick filter is cleared on directory change and manual refresh (issue #254)."""
from __future__ import annotations

import os
from types import SimpleNamespace

import pytest

from atbcmder.core.config import Config
from atbcmder.ui.file_panel import FilePanel
from atbcmder.ui.main_window_file_commands import FileCommandsMixin


@pytest.fixture(autouse=True)
def _isolate_config(tmp_path, monkeypatch):
    import atbcmder.core.config as config_module

    monkeypatch.setattr(config_module, "_CONFIG_DIR", tmp_path / "cfg")
    monkeypatch.setattr(config_module, "_CONFIG_FILE", tmp_path / "cfg" / "atbcmder.xml")
    (tmp_path / "cfg").mkdir()
    Config._instance = None
    Config().set("quick_search", "filter_only", True)
    yield
    Config._instance = None


@pytest.fixture
def tree(tmp_path):
    root = tmp_path / "data"
    root.mkdir()
    for name in ("report_alpha.txt", "notes.md", "image.png"):
        (root / name).write_text("x")
    sub = root / "report_dir"
    sub.mkdir()
    for name in ("inner_a.txt", "inner_b.md", "readme.txt"):
        (sub / name).write_text("x")
    (root / "other_dir").mkdir()
    return root


def _make_panel(qtbot, path) -> FilePanel:
    panel = FilePanel(str(path))
    qtbot.addWidget(panel)
    panel.show()
    model = panel.current_model()
    qtbot.waitUntil(lambda: any(e.name == "notes.md" for e in model._all_entries), timeout=5000)
    return panel


def _names(panel: FilePanel) -> set[str]:
    return {e.name for e in panel.current_model()._entries if e.name != ".."}


def _wait_listing(qtbot, panel: FilePanel, path, expected: str) -> None:
    model = panel.current_model()
    qtbot.waitUntil(
        lambda: model.current_path == str(path)
        and any(e.name == expected for e in model._all_entries)
        and not model._is_loading_flag,
        timeout=5000,
    )


def _apply_filter(panel: FilePanel, text: str = "report") -> None:
    panel._on_quick_search_triggered(text)
    assert panel.quick_search_overlay.mode == "filter"
    assert panel.current_model()._filter_text == text
    assert panel.quick_status_label.isVisibleTo(panel)


def _assert_cleared(panel: FilePanel) -> None:
    assert panel.current_model()._filter_text == ""
    assert panel.quick_search_overlay.edit.text() == ""
    assert not panel.quick_search_overlay.isVisible()
    assert not panel.quick_status_label.isVisibleTo(panel)
    assert panel._background_filter is None


def test_entering_subdirectory_clears_filter(qtbot, tree) -> None:
    panel = _make_panel(qtbot, tree)
    _apply_filter(panel)

    panel.current_model().navigate_to(str(tree / "report_dir"))
    _wait_listing(qtbot, panel, tree / "report_dir", "readme.txt")

    _assert_cleared(panel)
    assert _names(panel) == {"inner_a.txt", "inner_b.md", "readme.txt"}


def test_parent_and_history_back_clear_filter(qtbot, tree) -> None:
    panel = _make_panel(qtbot, tree)
    model = panel.current_model()
    model.navigate_to(str(tree / "report_dir"))
    _wait_listing(qtbot, panel, tree / "report_dir", "readme.txt")

    _apply_filter(panel, "inner")
    model.navigate_parent()
    _wait_listing(qtbot, panel, tree, "notes.md")
    _assert_cleared(panel)
    assert {"report_alpha.txt", "notes.md", "image.png", "other_dir", "report_dir"} <= _names(panel)

    model.navigate_to(str(tree / "report_dir"))
    _wait_listing(qtbot, panel, tree / "report_dir", "readme.txt")
    _apply_filter(panel, "inner")
    assert model.history_back()
    _wait_listing(qtbot, panel, tree, "notes.md")
    _assert_cleared(panel)
    assert "image.png" in _names(panel)


def test_path_edit_navigation_clears_hidden_overlay_filter(qtbot, tree) -> None:
    panel = _make_panel(qtbot, tree)
    _apply_filter(panel)
    panel.quick_search_overlay.hide()  # auto-hidden on focus loss; filter stays active
    assert panel.current_model()._filter_text == "report"

    panel.path_edit.setText(str(tree / "other_dir"))
    panel._on_path_edit_return_pressed()
    qtbot.waitUntil(lambda: panel.current_model().current_path == str(tree / "other_dir"), timeout=5000)
    qtbot.waitUntil(lambda: not panel.current_model()._is_loading_flag, timeout=5000)

    _assert_cleared(panel)


def test_navigation_keeps_custom_file_mask(qtbot, tree) -> None:
    panel = _make_panel(qtbot, tree)
    panel.set_file_mask("*.txt")
    _apply_filter(panel, "alpha")

    panel.current_model().navigate_to(str(tree / "report_dir"))
    _wait_listing(qtbot, panel, tree / "report_dir", "readme.txt")

    _assert_cleared(panel)
    assert panel.current_model().file_mask == "*.txt"
    assert _names(panel) == {"inner_a.txt", "readme.txt"}


def test_failed_navigation_keeps_filter(qtbot, tree) -> None:
    panel = _make_panel(qtbot, tree)
    _apply_filter(panel)

    panel.current_model().navigate_to(str(tree / "notes.md"))  # not a directory
    qtbot.waitUntil(lambda: panel.current_model().last_failed_path == str(tree / "notes.md"), timeout=5000)

    assert panel.current_model().current_path == str(tree)
    assert panel.current_model()._filter_text == "report"
    assert _names(panel) == {"report_alpha.txt", "report_dir"}


def test_rollback_after_commit_shows_old_listing_unfiltered(qtbot, tree) -> None:
    locked = tree / "other_dir"
    os.chmod(locked, 0)
    try:
        if os.access(locked, os.R_OK):
            pytest.skip("cannot make a directory unreadable (running as root?)")
        panel = _make_panel(qtbot, tree)
        model = panel.current_model()
        _apply_filter(panel)

        model.navigate_to(str(locked))  # is a directory, but listing it fails
        qtbot.waitUntil(lambda: model.last_failed_path == str(locked), timeout=5000)

        assert model.current_path == str(tree)
        assert {"report_alpha.txt", "notes.md", "image.png", "other_dir", "report_dir"} <= _names(panel)
        _assert_cleared(panel)
    finally:
        os.chmod(locked, 0o755)


def test_manual_refresh_clears_filter(qtbot, tree) -> None:
    panel = _make_panel(qtbot, tree)
    _apply_filter(panel)
    assert _names(panel) == {"report_alpha.txt", "report_dir"}

    window = SimpleNamespace(active_panel=panel)
    FileCommandsMixin.cmd_Refresh(window)
    qtbot.waitUntil(lambda: not panel.current_model()._is_loading_flag, timeout=5000)

    _assert_cleared(panel)
    assert {"report_alpha.txt", "notes.md", "image.png", "other_dir", "report_dir"} <= _names(panel)


def test_manual_refresh_clears_background_filter_in_search_mode(qtbot, tree) -> None:
    panel = _make_panel(qtbot, tree)
    _apply_filter(panel)
    panel.quick_search_overlay.hide()
    Config().set("quick_search", "filter_only", False)
    panel.show_quick_search()  # search overlay over a background filter
    assert panel._background_filter is not None

    FileCommandsMixin.cmd_Refresh(SimpleNamespace(active_panel=panel))

    _assert_cleared(panel)


def test_watcher_refresh_keeps_filter(qtbot, tree) -> None:
    panel = _make_panel(qtbot, tree)
    model = panel.current_model()
    _apply_filter(panel)

    (tree / "report_new.txt").write_text("x")
    model.refresh()  # the directory watcher path
    qtbot.waitUntil(lambda: any(e.name == "report_new.txt" for e in model._all_entries), timeout=5000)

    assert model._filter_text == "report"
    assert panel.quick_search_overlay.edit.text() == "report"
    assert _names(panel) == {"report_alpha.txt", "report_dir", "report_new.txt"}
    assert os.path.exists(tree / "report_new.txt")
