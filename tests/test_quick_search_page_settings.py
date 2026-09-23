"""End-to-end tests for Quick Search/Filter settings page (Issue #11)."""
from __future__ import annotations

import pytest
from PySide6.QtCore import Qt, QEvent
from PySide6.QtGui import QFocusEvent
from PySide6.QtWidgets import QApplication

from atbcmder.core.config import Config
from atbcmder.ui.options.page_quicksearch import QuickSearchPage
from atbcmder.ui.quick_search_overlay import QuickSearchOverlay
from atbcmder.core.quick_search import QuickSearchOptions, matches_name, item_type_matches
from atbcmder.ui.file_panel import FilePanel


@pytest.fixture(autouse=True)
def _isolate_config(tmp_path, monkeypatch):
    import atbcmder.core.config as config_module
    from atbcmder.core.config import Config

    monkeypatch.setattr(config_module, "_CONFIG_DIR", tmp_path)
    monkeypatch.setattr(config_module, "_CONFIG_FILE", tmp_path / "atbcmder.xml")
    Config._instance = None
    yield
    Config._instance = None


def test_quick_search_page_save_and_load(qtbot):
    """Test QuickSearchPage saves and loads all 6 settings."""
    cfg = Config()
    page = QuickSearchPage()
    qtbot.addWidget(page)

    # Change settings
    page._beginning_check.setChecked(False)
    page._ending_check.setChecked(False)
    page._directories_radio.setChecked(True)
    page._case_sensitive_radio.setChecked(True)
    page._autohide_check.setChecked(False)
    page._save_session_check.setChecked(True)

    page.save_settings()

    assert cfg.get("quick_search", "match_beginning") is False
    assert cfg.get("quick_search", "match_ending") is False
    assert cfg.get("quick_search", "items") == "directories"
    assert cfg.get("quick_search", "case_sensitive") is True
    assert cfg.get("quick_filter", "auto_hide") is False
    assert cfg.get("quick_filter", "save_session") is True

    # Reload into fresh page
    page2 = QuickSearchPage()
    qtbot.addWidget(page2)
    assert page2._beginning_check.isChecked() is False
    assert page2._ending_check.isChecked() is False
    assert page2._directories_radio.isChecked() is True
    assert page2._case_sensitive_radio.isChecked() is True
    assert page2._autohide_check.isChecked() is False
    assert page2._save_session_check.isChecked() is True


def test_overlay_reflects_config_options(qtbot):
    """Test QuickSearchOverlay.load_options applies config settings."""
    cfg = Config()
    cfg.set("quick_search", "match_beginning", False)
    cfg.set("quick_search", "match_ending", False)
    cfg.set("quick_search", "case_sensitive", True)
    cfg.set("quick_search", "items", "files")

    overlay = QuickSearchOverlay()
    qtbot.addWidget(overlay)

    assert overlay.match_beginning_button.isChecked() is False
    assert overlay.match_ending_button.isChecked() is False
    assert overlay.case_sensitive_button.isChecked() is True
    assert overlay.files_button.isChecked() is True
    assert overlay.directories_button.isChecked() is False

    options = overlay.current_options()
    assert options.match_beginning is False
    assert options.match_ending is False
    assert options.case_sensitive is True
    assert options.items == "files"


def test_quick_filter_auto_hide_setting(qtbot, tmp_path, monkeypatch):
    """Test quick_filter/auto_hide controls overlay hiding on focus lost."""
    cfg = Config()
    panel = FilePanel(str(tmp_path))
    qtbot.addWidget(panel)
    panel.show()

    overlay = panel.quick_search_overlay

    # 1. When auto_hide=True, losing focus hides filter overlay
    cfg.set("quick_filter", "auto_hide", True)
    overlay.show_for_mode("filter", "test")
    assert overlay.isVisible() is True

    monkeypatch.setattr(QApplication, "focusWidget", lambda: panel.current_view())
    panel._on_quick_search_focus_lost()
    assert overlay.isVisible() is False

    # 2. When auto_hide=False, losing focus keeps filter overlay visible
    cfg.set("quick_filter", "auto_hide", False)
    overlay.show_for_mode("filter", "test")
    assert overlay.isVisible() is True

    panel._on_quick_search_focus_lost()
    assert overlay.isVisible() is True


def test_quick_filter_save_session_setting(qtbot):
    """Test quick_filter/save_session persists button toggles to config."""
    cfg = Config()
    overlay = QuickSearchOverlay()
    qtbot.addWidget(overlay)

    # When save_session=False, toggling buttons does not overwrite config
    cfg.set("quick_filter", "save_session", False)
    cfg.set("quick_search", "case_sensitive", False)
    overlay.case_sensitive_button.setChecked(True)
    assert cfg.get("quick_search", "case_sensitive") is False

    # When save_session=True, toggling buttons overwrites config
    cfg.set("quick_filter", "save_session", True)
    overlay.case_sensitive_button.setChecked(False)
    assert cfg.get("quick_search", "case_sensitive") is False
    overlay.case_sensitive_button.setChecked(True)
    assert cfg.get("quick_search", "case_sensitive") is True
