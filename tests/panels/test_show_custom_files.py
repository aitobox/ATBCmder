"""Tests for Show > Show All Files / Show Custom Files... (Issue #181)."""
from __future__ import annotations

from unittest.mock import patch

import pytest

from atbcmder.core.fs_model import FileEntry, FileSystemModel
from atbcmder.core.quick_search import QuickSearchOptions, matches_file_masks, parse_file_masks


@pytest.fixture(autouse=True)
def _isolate_config(tmp_path, monkeypatch):
    import atbcmder.core.config as config_module
    from atbcmder.core.config import Config

    monkeypatch.setattr(config_module, "_CONFIG_DIR", tmp_path)
    monkeypatch.setattr(config_module, "_CONFIG_FILE", tmp_path / "atbcmder.xml")
    Config._instance = None
    yield
    Config._instance = None


def _populate(model: FileSystemModel, names: list[tuple[str, bool]], active_row: int = 0) -> None:
    entries = [FileEntry.virtual(name, is_dir=is_dir, size=1, mtime=1.0) for name, is_dir in names]
    model.beginResetModel()
    model._all_entries = list(entries)
    model._entries = list(entries)
    model._active_row = active_row
    model.endResetModel()


SAMPLE = [
    ("..", True),
    ("docs", True),
    ("app.EXE", False),
    ("Budget.xls", False),
    ("notes.doc", False),
    ("script.py", False),
    ("script.pyc", False),
    ("README", False),
]


# --- mask helpers ---------------------------------------------------------


def test_parse_file_masks_separators_and_whitespace():
    assert parse_file_masks("*.exe, *.xls, *.doc") == ["*.exe", "*.xls", "*.doc"]
    assert parse_file_masks("*.py;*.md ;; ,") == ["*.py", "*.md"]


@pytest.mark.parametrize("text", ["", "   ", "*", "*.*", " *.* ; * "])
def test_parse_file_masks_match_everything_clears(text):
    assert parse_file_masks(text) == []


def test_matches_file_masks_exact_glob_case_insensitive():
    masks = parse_file_masks("*.py")
    assert matches_file_masks("script.py", masks)
    assert matches_file_masks("SCRIPT.PY", masks)
    assert not matches_file_masks("script.pyc", masks)
    assert matches_file_masks("anything", [])


# --- model ---------------------------------------------------------------


def test_model_file_mask_keeps_dirs_and_parent():
    model = FileSystemModel()
    _populate(model, SAMPLE)
    model.set_file_mask("*.exe, *.xls, *.doc")
    assert model.file_mask == "*.exe, *.xls, *.doc"
    assert [e.name for e in model.entries] == ["..", "docs", "app.EXE", "Budget.xls", "notes.doc"]


def test_model_file_mask_clear_restores_all():
    model = FileSystemModel()
    _populate(model, SAMPLE)
    model.set_file_mask("*.py")
    assert "README" not in [e.name for e in model.entries]
    model.set_file_mask("")
    assert model.file_mask == ""
    assert len(model.entries) == len(SAMPLE)


def test_model_file_mask_all_files_mask_is_no_mask():
    model = FileSystemModel()
    _populate(model, SAMPLE)
    model.set_file_mask("*.*")
    assert model.file_mask == ""
    assert len(model.entries) == len(SAMPLE)


def test_model_file_mask_combines_with_quick_filter():
    model = FileSystemModel()
    _populate(model, SAMPLE)
    model.set_file_mask("*.py;*.pyc;*.doc")
    model.set_filter("script", QuickSearchOptions())
    names = [e.name for e in model.entries]
    assert "script.py" in names and "script.pyc" in names
    assert "notes.doc" not in names
    # Clearing the quick filter keeps the mask active.
    model.set_filter("", QuickSearchOptions())
    names = [e.name for e in model.entries]
    assert "notes.doc" in names and "README" not in names


def test_model_file_mask_preserves_selection_and_cursor():
    model = FileSystemModel()
    _populate(model, SAMPLE, active_row=5)  # script.py
    model._selected = {3, 6}  # Budget.xls, script.pyc
    model.set_file_mask("*.py")
    names = [e.name for e in model.entries]
    assert names[model._active_row] == "script.py"
    assert model._selected == set()
    model.set_file_mask("")
    selected = sorted(model.entries[r].name for r in model._selected)
    assert selected == ["Budget.xls", "script.pyc"]
    assert model.entries[model._active_row].name == "script.py"


def test_model_file_mask_applies_to_reloaded_entries():
    model = FileSystemModel()
    _populate(model, SAMPLE)
    model.set_file_mask("*.doc")
    # Simulate a directory (re)load that goes through _apply_filter.
    model._all_entries = [FileEntry.virtual(n, is_dir=d, size=1, mtime=1.0) for n, d in SAMPLE]
    model._apply_filter()
    assert [e.name for e in model.entries] == ["..", "docs", "notes.doc"]


def test_search_results_drop_file_mask(tmp_path):
    model = FileSystemModel()
    _populate(model, SAMPLE)
    model.set_file_mask("*.doc")
    hit = tmp_path / "found.txt"
    hit.write_text("")
    model.set_search_results([str(hit)])
    assert model.file_mask == ""
    model.set_filter("found", QuickSearchOptions())
    assert [e.name for e in model.entries] == ["found.txt"]


# --- panel ---------------------------------------------------------------


def test_panel_mask_indicator_and_show_all(qtbot, tmp_path):
    from atbcmder.ui.file_panel import FilePanel

    panel = FilePanel(str(tmp_path))
    qtbot.addWidget(panel)
    panel.show()
    model = panel.current_model()
    _populate(model, SAMPLE)

    panel.set_file_mask("*.py")
    assert panel.mask_status_label.isVisible()
    assert "*.py" in panel.mask_status_label.text()
    assert "README" not in [e.name for e in model.entries]

    panel.quick_search_overlay.show_for_mode("filter", "script")
    model.set_filter("script", QuickSearchOptions())

    panel.show_all_files()
    assert model.file_mask == ""
    assert model._filter_text == ""
    assert not panel.quick_search_overlay.isVisible()
    assert not panel.mask_status_label.isVisible()
    assert len(model.entries) == len(SAMPLE)


def test_panel_mask_indicator_follows_tab(qtbot, tmp_path):
    from atbcmder.ui.file_panel import FilePanel

    panel = FilePanel(str(tmp_path))
    qtbot.addWidget(panel)
    panel.show()
    panel.set_file_mask("*.md")
    panel.add_tab(str(tmp_path))
    assert not panel.mask_status_label.isVisible()
    panel.tab_widget.setCurrentIndex(0)
    assert panel.mask_status_label.isVisible()


# --- main window ---------------------------------------------------------


@pytest.fixture
def main_win(qapp):
    from atbcmder.ui.main_window import MainWindow

    with patch("atbcmder.core.config.Config.save"):
        win = MainWindow()
        yield win
        win.close()


def test_cmd_src_user_def_applies_and_remembers_mask(main_win):
    model = main_win.active_panel.current_model()
    _populate(model, SAMPLE)
    with patch("atbcmder.ui.main_window_view_modes.QInputDialog.getText",
               return_value=("*.exe, *.xls", True)) as dlg:
        main_win.cmd_SrcUserDef()
    assert dlg.call_args.kwargs["text"] == "*.*"
    assert model.file_mask == "*.exe, *.xls"
    assert main_win._cfg.get("view", "custom_file_mask") == "*.exe, *.xls"

    # Prefill with the active mask; cancelling changes nothing.
    with patch("atbcmder.ui.main_window_view_modes.QInputDialog.getText",
               return_value=("*.doc", False)) as dlg:
        main_win.cmd_SrcUserDef()
    assert dlg.call_args.kwargs["text"] == "*.exe, *.xls"
    assert model.file_mask == "*.exe, *.xls"


def test_cmd_src_all_files_clears_mask(main_win):
    model = main_win.active_panel.current_model()
    _populate(model, SAMPLE)
    model.set_file_mask("*.py")
    main_win.execute_command("cm_SrcAllFiles")
    assert model.file_mask == ""
    assert len(model.entries) == len(SAMPLE)


def test_commands_registered_with_default_shortcuts_and_in_show_menu(main_win):
    from atbcmder.core.cmd_registry import get_registry

    reg = get_registry()
    assert reg.is_registered("cm_SrcAllFiles")
    assert reg.is_registered("cm_SrcUserDef")
    assert "Ctrl+F10" in reg.get_info("cm_SrcAllFiles").default_shortcuts
    assert "Ctrl+F11" in reg.get_info("cm_SrcUserDef").default_shortcuts

    show_actions = main_win.show_menu.actions()
    assert any(a in show_actions for a in main_win._cmd_actions["cm_SrcAllFiles"])
    assert any(a in show_actions for a in main_win._cmd_actions["cm_SrcUserDef"])
