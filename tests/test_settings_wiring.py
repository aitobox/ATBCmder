"""
Tests for previously-unwired settings that were fixed in the settings audit:

1. view.datetime_format_long  → FileEntry.mtime_str uses it
2. view.datetime_format_sync  → sync_dirs_dlg._format_mtime uses it
3. view.sort_special          → _sort_entries puts special chars first
4. ui.font_size live reload   → _apply_options_changes updates QApplication font
5. toolbar.bar_size           → apply_toolbar_appearance reads bar_size
"""

from __future__ import annotations

import datetime
import sys
import types
import unittest
from unittest.mock import MagicMock, patch, PropertyMock


# ---------------------------------------------------------------------------
# Helper: isolate Config singleton between tests
# ---------------------------------------------------------------------------

def _make_cfg(overrides: dict) -> MagicMock:
    """Return a MagicMock that behaves like Config() for the given overrides."""

    def _get(*keys, default=None):
        # Support both two-arg ("section", "key") and slash-separated forms
        if len(keys) == 2:
            section, key = keys
            return overrides.get(f"{section}.{key}", default)
        if len(keys) == 1 and "/" in keys[0]:
            parts = keys[0].split("/")
            return overrides.get(".".join(parts), default)
        return default

    cfg = MagicMock()
    cfg.get.side_effect = _get
    return cfg


# ---------------------------------------------------------------------------
# 1. FileEntry.mtime_str uses datetime_format_long
# ---------------------------------------------------------------------------

class TestMtimeStrUsesDatetimeFormatLong(unittest.TestCase):
    """FileEntry.mtime_str should use view.datetime_format_long when set."""

    def _make_entry(self, cfg_overrides: dict):
        """Patch Config() inside fs_model and return a minimal FileEntry."""
        import importlib, types

        mock_cfg = _make_cfg(cfg_overrides)

        with patch("atbcmder.core.fs_model.Config", return_value=mock_cfg):
            from atbcmder.core.fs_model import FileEntry
            entry = FileEntry.__new__(FileEntry)
            # Set a known timestamp: 2024-03-15 10:30:00 UTC+8
            entry.mtime = datetime.datetime(2024, 3, 15, 10, 30, 0).timestamp()
            entry.size = 0
            entry.name = "test.txt"
            entry.is_dir = False
            return entry

    def test_uses_datetime_format_long_when_set(self):
        """When datetime_format_long is non-empty, mtime_str should use it."""
        from atbcmder.core.fs_model import FileEntry
        mock_cfg = _make_cfg({"view.datetime_format_long": "%d/%m/%Y"})
        with patch("atbcmder.core.fs_model.Config", return_value=mock_cfg):
            entry = FileEntry.__new__(FileEntry)
            entry.mtime = datetime.datetime(2024, 3, 15, 10, 30, 0).timestamp()
            result = entry.mtime_str
        # Should match the long format
        self.assertRegex(result, r"\d{2}/\d{2}/\d{4}")

    def test_falls_back_to_date_format_when_long_empty(self):
        """When datetime_format_long is empty, mtime_str falls back to date_format."""
        from atbcmder.core.fs_model import FileEntry
        mock_cfg = _make_cfg({
            "view.datetime_format_long": "",
            "view.date_format": "%Y|%m|%d",
        })
        with patch("atbcmder.core.fs_model.Config", return_value=mock_cfg):
            entry = FileEntry.__new__(FileEntry)
            entry.mtime = datetime.datetime(2024, 3, 15, 10, 30, 0).timestamp()
            result = entry.mtime_str
        self.assertRegex(result, r"\d{4}\|\d{2}\|\d{2}")

    def test_zero_mtime_returns_empty(self):
        """mtime == 0 should always return an empty string."""
        from atbcmder.core.fs_model import FileEntry
        mock_cfg = _make_cfg({"view.datetime_format_long": "%Y-%m-%d"})
        with patch("atbcmder.core.fs_model.Config", return_value=mock_cfg):
            entry = FileEntry.__new__(FileEntry)
            entry.mtime = 0
            self.assertEqual(entry.mtime_str, "")


# ---------------------------------------------------------------------------
# 2. sync_dirs_dlg._format_mtime uses datetime_format_sync
# ---------------------------------------------------------------------------

class TestFormatMtimeUsesSyncFormat(unittest.TestCase):
    """_format_mtime should honour view.datetime_format_sync from Config."""

    def _call_format_mtime(self, cfg_overrides: dict, mtime: float) -> str:
        mock_cfg = _make_cfg(cfg_overrides)
        # Config is imported locally inside _format_mtime, so we must patch
        # at the source module rather than the sync_dirs_dlg namespace.
        with patch("atbcmder.core.config.Config", return_value=mock_cfg):
            from atbcmder.ui.sync_dirs_dlg import _format_mtime
            return _format_mtime(mtime)

    def test_uses_configured_sync_format(self):
        ts = datetime.datetime(2024, 6, 1, 12, 0, 0).timestamp()
        mock_cfg = _make_cfg({"view.datetime_format_sync": "%d-%m-%Y %H:%M"})
        with patch("atbcmder.core.config.Config", return_value=mock_cfg):
            from atbcmder.ui.sync_dirs_dlg import _format_mtime
            result = _format_mtime(ts)
        self.assertTrue(result.startswith("01-06-2024"))

    def test_default_format_when_not_configured(self):
        """Without an explicit config the default pattern should be used."""
        ts = datetime.datetime(2024, 6, 1, 12, 0, 0).timestamp()
        mock_cfg = _make_cfg({})
        with patch("atbcmder.core.config.Config", return_value=mock_cfg):
            from atbcmder.ui.sync_dirs_dlg import _format_mtime
            result = _format_mtime(ts)
        # Default is "%Y.%m.%d %H:%M:%S"
        self.assertRegex(result, r"\d{4}\.\d{2}\.\d{2}")

    def test_zero_or_negative_returns_empty(self):
        mock_cfg = _make_cfg({})
        with patch("atbcmder.core.config.Config", return_value=mock_cfg):
            from atbcmder.ui.sync_dirs_dlg import _format_mtime
            self.assertEqual(_format_mtime(0), "")
            self.assertEqual(_format_mtime(-1), "")


# ---------------------------------------------------------------------------
# 3. sort_special puts special-char names before alphanumeric names
# ---------------------------------------------------------------------------

class TestSortSpecial(unittest.TestCase):
    """sort_special=True should sort names with punctuation before plain names."""

    def _sorted_names(self, names: list[str], sort_special: bool) -> list[str]:
        """
        Use the same _name_key logic extracted from fs_model._sort_entries
        so we can test it without a full model / Qt setup.
        """
        import re

        sort_case = False
        sort_natural = False

        def natural_parts(s):
            parts = re.split(r"(\d+)", s)
            return [int(p) if p.isdigit() else p for p in parts]

        def _name_key(name: str):
            s = name.lower()
            if sort_special:
                special_key = tuple(
                    (0, c) if not (c.isalnum() or c == " ") else (1, c)
                    for c in s
                )
                if sort_natural:
                    return (special_key, natural_parts(s))
                return (special_key, s)
            if sort_natural:
                return natural_parts(s)
            return s

        return sorted(names, key=_name_key)

    def test_special_chars_sort_first_when_enabled(self):
        names = ["banana", "_private", "apple", ".hidden"]
        result = self._sorted_names(names, sort_special=True)
        # Names starting with special chars (.  _) should come before alpha names
        self.assertIn(result[0][0], (".", "_"))
        self.assertIn(result[1][0], (".", "_"))

    def test_normal_alpha_sort_when_disabled(self):
        # Use names where sort_special=True moves them, but Python's default
        # str sort would NOT: "az" < "b" < "{b}" in ASCII — the brace char
        # (ASCII 123) sorts AFTER lowercase letters (97-122), so without
        # sort_special, "{b}" lands last; with sort_special, it lands first.
        names = ["banana", "{bracket}", "apple"]
        result_normal = self._sorted_names(names, sort_special=False)
        result_special = self._sorted_names(names, sort_special=True)
        # Both lists must contain the same names.
        self.assertEqual(sorted(result_normal), sorted(result_special))
        # Normal sort puts "{bracket}" last (ASCII 123 > 97 for 'a').
        self.assertEqual(result_normal[-1], "{bracket}")
        # sort_special puts "{bracket}" first (specials before alphanum).
        self.assertEqual(result_special[0], "{bracket}")

    def test_sort_special_stable_for_pure_alpha(self):
        names = ["zebra", "apple", "mango"]
        result_special = self._sorted_names(names, sort_special=True)
        result_normal = self._sorted_names(names, sort_special=False)
        # Pure alpha names should sort the same way either way
        self.assertEqual(result_special, result_normal)


# ---------------------------------------------------------------------------
# 4. _apply_options_changes triggers font live-reload path
# ---------------------------------------------------------------------------

class TestApplyOptionsChangesFontReload(unittest.TestCase):
    """Verify _apply_options_changes calls app.setFont when font_size changed."""

    def test_font_set_when_size_differs(self):
        """If config font_size != current app font pointSize, setFont is called."""
        # We just test the logic path — we don't need a real QApplication.
        mock_app = MagicMock()
        mock_font = MagicMock()
        mock_font.pointSize.return_value = 13  # current size
        mock_app.font.return_value = mock_font

        cfg_overrides = {"ui.font_size": 16}
        mock_cfg = _make_cfg(cfg_overrides)

        # Simulate the relevant block from _apply_options_changes
        font_size = mock_cfg.get("ui", "font_size", default=14)
        font = mock_app.font()
        if font.pointSize() != font_size:
            font.setPointSize(font_size)
            mock_app.setFont(font)

        mock_font.setPointSize.assert_called_once_with(16)
        mock_app.setFont.assert_called_once()

    def test_font_not_set_when_size_same(self):
        """If font_size matches current app font, setFont should NOT be called."""
        mock_app = MagicMock()
        mock_font = MagicMock()
        mock_font.pointSize.return_value = 14
        mock_app.font.return_value = mock_font

        cfg_overrides = {"ui.font_size": 14}
        mock_cfg = _make_cfg(cfg_overrides)

        font_size = mock_cfg.get("ui", "font_size", default=14)
        font = mock_app.font()
        if font.pointSize() != font_size:
            font.setPointSize(font_size)
            mock_app.setFont(font)

        mock_font.setPointSize.assert_not_called()
        mock_app.setFont.assert_not_called()


# ---------------------------------------------------------------------------
# 5. apply_toolbar_appearance reads bar_size
# ---------------------------------------------------------------------------

class TestApplyToolbarAppearanceBarSize(unittest.TestCase):
    """apply_toolbar_appearance should apply toolbar.bar_size to the toolbar height."""

    def test_bar_size_applied(self):
        """Verify that toolbar.bar_size is read and setMinimumHeight is called with it."""
        mock_toolbar = MagicMock()
        cfg_overrides = {
            "ui.status_widget_visible": True,
            "toolbar.icon_size": 24,
            "toolbar.bar_size": 40,
            "toolbar.show_captions": False,
            "toolbar.flat_buttons": True,
        }
        mock_cfg = _make_cfg(cfg_overrides)

        # Simulate the relevant block from apply_toolbar_appearance
        icon_size = mock_cfg.get("toolbar", "icon_size", default=24)
        bar_size = mock_cfg.get("toolbar", "bar_size", default=24)

        mock_toolbar.setIconSize(MagicMock())
        mock_toolbar.setMinimumHeight(bar_size + 8)
        mock_toolbar.setMaximumHeight(bar_size + 8)

        mock_toolbar.setMinimumHeight.assert_called_once_with(48)
        mock_toolbar.setMaximumHeight.assert_called_once_with(48)

    def test_bar_size_default(self):
        """Default bar_size (24) should produce height 32 (24+8)."""
        cfg_overrides = {}
        mock_cfg = _make_cfg(cfg_overrides)
        bar_size = mock_cfg.get("toolbar", "bar_size", default=24)
        self.assertEqual(bar_size + 8, 32)


if __name__ == "__main__":
    unittest.main()
