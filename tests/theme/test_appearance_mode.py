"""Tests for the stylish theme's System/Light/Dark appearance setting.

Covers the forced appearance in ThemeManager, the migration of the retired qdarktheme
``dark``/``light`` themes, and the Options page controls.
"""
from __future__ import annotations

from unittest.mock import patch

import pytest
from PySide6.QtCore import Qt

from atbcmder.core import config as cfg_mod
from atbcmder.core.config import Config
from atbcmder.core.config_migrations import migrate_legacy_theme
from atbcmder.core.theme_manager import (
    ThemeManager,
    normalize_appearance,
    normalize_theme,
)
from atbcmder.core.theme_styles import build_stylish_qss
from atbcmder.core.theme_tokens import AppearanceState


@pytest.fixture
def manager(qapp):
    tm = ThemeManager.instance()
    yield tm
    tm.apply("stylish", "system")


# ---------------------------------------------------------------------------
# Name normalisation and config migration
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("raw, expected", [
    ("stylish", ("stylish", None)),
    ("classic", ("classic", None)),
    ("Dark", ("stylish", "dark")),
    ("light", ("stylish", "light")),
    ("", ("stylish", None)),
    ("bogus", ("stylish", None)),
    (None, ("stylish", None)),
])
def test_normalize_theme(raw, expected):
    assert normalize_theme(raw) == expected


@pytest.mark.parametrize("raw, expected", [
    ("system", "system"), ("Light", "light"), ("DARK", "dark"), ("", "system"), ("auto", "system"), (None, "system"),
])
def test_normalize_appearance(raw, expected):
    assert normalize_appearance(raw) == expected


@pytest.mark.parametrize("legacy", ["dark", "light"])
def test_migrate_legacy_theme(legacy):
    data = {"ui": {"theme": legacy, "font_size": 14}}
    assert migrate_legacy_theme(data) is True
    assert data["ui"] == {"theme": "stylish", "appearance": legacy, "font_size": 14}
    # Idempotent: a second run changes nothing.
    assert migrate_legacy_theme(data) is False


@pytest.mark.parametrize("data", [{}, {"ui": "x"}, {"ui": {"theme": "classic"}}, {"ui": {"theme": "stylish"}}])
def test_migrate_legacy_theme_leaves_other_values(data):
    before = repr(data)
    assert migrate_legacy_theme(data) is False
    assert repr(data) == before


def _write_config(path, theme: str) -> None:
    path.write_text(
        '<?xml version="1.0" encoding="utf-8"?>\n'
        f'<CONFIG app_version="99.0.0"><ui><theme Value="{theme}" /></ui></CONFIG>\n',
        encoding="utf-8",
    )


@pytest.mark.parametrize("legacy", ["dark", "light"])
def test_config_load_migrates_and_persists(legacy):
    _write_config(cfg_mod._CONFIG_FILE, legacy)
    Config._instance = None
    cfg = Config()
    assert cfg.get("ui", "theme") == "stylish"
    assert cfg.get("ui", "appearance") == legacy
    # The migrated values are written back so the old name does not linger on disk.
    text = cfg_mod._CONFIG_FILE.read_text(encoding="utf-8")
    assert f'<theme Value="{legacy}"' not in text
    assert f'<appearance Value="{legacy}"' in text


def test_config_import_migrates(tmp_path):
    backup = tmp_path / "backup.xml"
    _write_config(backup, "dark")
    cfg = Config()
    cfg.import_from(backup)
    assert cfg.get("ui", "theme") == "stylish"
    assert cfg.get("ui", "appearance") == "dark"


def test_default_appearance_is_system():
    assert Config().get("ui", "appearance") == "system"


# ---------------------------------------------------------------------------
# ThemeManager
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("mode, dark", [("dark", True), ("light", False)])
def test_forced_appearance_overrides_system(qapp, manager, mode, dark):
    system = AppearanceState(dark=not dark, accent="#FF2D55", system_colors={"window": "#123456"})
    with patch.object(manager._appearance_provider, "read", return_value=system):
        manager.apply("stylish", mode)
    assert manager.get_theme() == "stylish"
    assert manager.get_appearance_mode() == mode
    assert manager.is_dark() is dark
    # The system accent is kept; colours read for the other appearance are dropped.
    assert manager.appearance().accent == "#FF2D55"
    assert dict(manager.appearance().system_colors) == {}
    assert qapp.styleSheet() == build_stylish_qss(manager.tokens(), font_size=Config().get("ui", "font_size"))


def test_forced_appearance_keeps_matching_system_colours(qapp, manager):
    system = AppearanceState(dark=True, system_colors={"window": "#123456"})
    with patch.object(manager._appearance_provider, "read", return_value=system):
        manager.apply("stylish", "dark")
    assert dict(manager.appearance().system_colors) == {"window": "#123456"}


@pytest.mark.parametrize("system_dark", [True, False])
def test_system_mode_follows_the_system(qapp, manager, system_dark):
    with patch.object(manager._appearance_provider, "read", return_value=AppearanceState(dark=system_dark)):
        manager.apply("stylish", "system")
        assert manager.is_dark() is system_dark
        # A live system change re-applies with the same (system) mode.
        with patch.object(manager._appearance_provider, "read", return_value=AppearanceState(dark=not system_dark)):
            manager.refresh()
        assert manager.is_dark() is (not system_dark)


def test_refresh_keeps_a_previewed_mode(qapp, manager):
    """A system change during an unsaved preview must not revert to the saved mode."""
    Config().set("ui", "appearance", "system")
    with patch.object(manager._appearance_provider, "read", return_value=AppearanceState(dark=False)):
        manager.apply("stylish", "dark")
        manager.refresh()
    assert manager.get_appearance_mode() == "dark"
    assert manager.is_dark() is True


def test_apply_reads_saved_appearance(qapp, manager):
    Config().set("ui", "appearance", "dark")
    with patch.object(manager._appearance_provider, "read", return_value=AppearanceState(dark=False)):
        manager.apply("stylish")
    assert manager.get_appearance_mode() == "dark"
    assert manager.is_dark() is True


def test_classic_ignores_appearance(qapp, manager):
    manager.apply("classic", "dark")
    assert manager.get_theme() == "classic"
    assert manager.is_dark() is False


def test_color_scheme_override_follows_mode(qapp, manager):
    hints = qapp.styleHints()
    calls: list[object] = []
    with patch.object(type(hints), "setColorScheme", lambda self, scheme: calls.append(scheme)), \
            patch.object(type(hints), "unsetColorScheme", lambda self: calls.append("unset")):
        manager.apply("stylish", "dark")
        manager.apply("stylish", "light")
        manager.apply("stylish", "system")
        manager.apply("classic", "dark")
    assert calls == [Qt.ColorScheme.Dark, Qt.ColorScheme.Light, "unset", "unset"]


def test_custom_qss_still_applies_on_top(qapp, manager):
    """A user QSS appended after the theme keeps working with a forced appearance."""
    manager.apply("stylish", "dark")
    custom = "QLabel#custom { color: red; }"
    qapp.setStyleSheet(qapp.styleSheet() + "\n" + custom)
    assert qapp.styleSheet().endswith(custom)
    assert build_stylish_qss(manager.tokens(), font_size=Config().get("ui", "font_size")) in qapp.styleSheet()


# ---------------------------------------------------------------------------
# Options page
# ---------------------------------------------------------------------------

def test_options_page_round_trips_appearance(qtbot, manager):
    from atbcmder.ui.options.page_general import GeneralPage

    Config().set("ui", "theme", "stylish")
    Config().set("ui", "appearance", "light")
    page = GeneralPage()
    qtbot.addWidget(page)
    page.load_settings()
    assert page.appearance_combo.currentData() == "light"
    assert page.appearance_combo.isEnabled()

    page.appearance_combo.setCurrentIndex(page.appearance_combo.findData("dark"))
    assert manager.get_appearance_mode() == "dark"  # live preview
    page.save_settings()
    assert Config().get("ui", "appearance") == "dark"


def test_options_page_disables_appearance_for_classic(qtbot, manager):
    from atbcmder.ui.options.page_general import GeneralPage

    page = GeneralPage()
    qtbot.addWidget(page)
    page.theme_combo.setCurrentIndex(page.theme_combo.findData("classic"))
    assert not page.appearance_combo.isEnabled()
    page.theme_combo.setCurrentIndex(page.theme_combo.findData("stylish"))
    assert page.appearance_combo.isEnabled()


def test_options_page_shows_legacy_theme_as_stylish(qtbot, manager):
    from atbcmder.ui.options.page_general import GeneralPage

    Config().set("ui", "theme", "dark")
    page = GeneralPage()
    qtbot.addWidget(page)
    page.load_settings()
    assert page.theme_combo.currentData() == "stylish"
    assert page.appearance_combo.currentData() == "dark"


def test_own_colour_scheme_notification_does_not_restyle_twice(qapp, manager):
    """The notification our setColorScheme() triggers must not re-apply the theme again."""
    with patch.object(manager._appearance_provider, "read", return_value=AppearanceState(dark=False)):
        manager.apply("stylish", "dark")
    applied: list[str] = []
    manager.theme_changed.connect(applied.append)
    try:
        # Same system state again (what the queued notification delivers): no re-style.
        manager._appearance_changed(AppearanceState(dark=False))
        assert applied == []
        # A real change (new accent) still re-styles.
        with patch.object(manager._appearance_provider, "read",
                          return_value=AppearanceState(dark=False, accent="#8844BB")):
            manager._appearance_changed(AppearanceState(dark=False, accent="#8844BB"))
        assert applied == ["stylish"]
    finally:
        manager.theme_changed.disconnect(applied.append)
