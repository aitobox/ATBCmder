"""Tests for the "Only show matching files/directories" quick search option (Issue #178)."""
from __future__ import annotations

import pytest

from atbcmder.core.config import Config
from atbcmder.ui.file_panel import FilePanel
from atbcmder.ui.options.page_quicksearch import QuickSearchPage


@pytest.fixture(autouse=True)
def _isolate_config(tmp_path, monkeypatch):
    import atbcmder.core.config as config_module

    monkeypatch.setattr(config_module, "_CONFIG_DIR", tmp_path / "cfg")
    monkeypatch.setattr(config_module, "_CONFIG_FILE", tmp_path / "cfg" / "atbcmder.xml")
    (tmp_path / "cfg").mkdir()
    Config._instance = None
    yield
    Config._instance = None


@pytest.fixture
def populated_dir(tmp_path):
    root = tmp_path / "data"
    root.mkdir()
    for name in ("report_alpha.txt", "report_beta.txt", "notes.md", "image.png"):
        (root / name).write_text("x")
    (root / "report_dir").mkdir()
    (root / "other_dir").mkdir()
    return root


def _make_panel(qtbot, path) -> FilePanel:
    panel = FilePanel(str(path))
    qtbot.addWidget(panel)
    panel.show()
    model = panel.current_model()
    qtbot.waitUntil(lambda: any(e.name == "notes.md" for e in model._all_entries), timeout=5000)
    return panel


def _visible_names(panel: FilePanel) -> set[str]:
    return {e.name for e in panel.current_model()._entries if e.name != ".."}


def test_filter_only_defaults_to_false() -> None:
    assert Config().get("quick_search", "filter_only", default=None) is False


def test_page_saves_and_loads_filter_only(qtbot) -> None:
    cfg = Config()
    page = QuickSearchPage()
    qtbot.addWidget(page)
    assert page._filter_only_check.isChecked() is False
    assert page._filter_only_check.toolTip()

    page._filter_only_check.setChecked(True)
    assert page.is_dirty()
    page.save_settings()
    assert cfg.get("quick_search", "filter_only") is True

    page2 = QuickSearchPage()
    qtbot.addWidget(page2)
    assert page2._filter_only_check.isChecked() is True
    assert not page2.is_dirty()


def test_typing_starts_filter_mode_when_enabled(qtbot, populated_dir) -> None:
    Config().set("quick_search", "filter_only", True)
    panel = _make_panel(qtbot, populated_dir)
    model = panel.current_model()

    panel._on_quick_search_triggered("report")

    assert panel.quick_search_overlay.mode == "filter"
    assert panel.quick_search_overlay.filter_button.isChecked()
    assert _visible_names(panel) == {"report_alpha.txt", "report_beta.txt", "report_dir"}

    model.select_all()
    assert {e.name for e in model.selected_entries()} == {
        "report_alpha.txt", "report_beta.txt", "report_dir",
    }

    panel._cancel_quick_search()
    assert {"notes.md", "image.png", "other_dir"} <= _visible_names(panel)


def test_cm_quick_search_starts_filter_mode_when_enabled(qtbot, populated_dir) -> None:
    Config().set("quick_search", "filter_only", True)
    panel = _make_panel(qtbot, populated_dir)

    panel.show_quick_search()
    assert panel.quick_search_overlay.mode == "filter"
    panel.quick_search_overlay.edit.setText("notes")
    assert _visible_names(panel) == {"notes.md"}

    panel._cancel_quick_search()
    assert "image.png" in _visible_names(panel)


def test_disabled_keeps_cursor_jump_search(qtbot, populated_dir) -> None:
    Config().set("quick_search", "filter_only", False)
    panel = _make_panel(qtbot, populated_dir)

    panel._on_quick_search_triggered("report")

    assert panel.quick_search_overlay.mode == "search"
    assert {"notes.md", "image.png", "other_dir"} <= _visible_names(panel)
    panel._cancel_quick_search()

    panel.show_quick_search()
    assert panel.quick_search_overlay.mode == "search"
