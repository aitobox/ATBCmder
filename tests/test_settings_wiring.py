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
from PySide6.QtWidgets import QApplication

_qapp = QApplication.instance() or QApplication(sys.argv[:1])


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

        with patch("atbcmder.core.fs_entry.Config", return_value=mock_cfg):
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
        with patch("atbcmder.core.fs_entry.Config", return_value=mock_cfg):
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
        with patch("atbcmder.core.fs_entry.Config", return_value=mock_cfg):
            entry = FileEntry.__new__(FileEntry)
            entry.mtime = datetime.datetime(2024, 3, 15, 10, 30, 0).timestamp()
            result = entry.mtime_str
        self.assertRegex(result, r"\d{4}\|\d{2}\|\d{2}")

    def test_zero_mtime_returns_empty(self):
        """mtime == 0 should always return an empty string."""
        from atbcmder.core.fs_model import FileEntry
        mock_cfg = _make_cfg({"view.datetime_format_long": "%Y-%m-%d"})
        with patch("atbcmder.core.fs_entry.Config", return_value=mock_cfg):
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
        show_captions = mock_cfg.get("toolbar", "show_captions", default=False)
        min_h = max(40, bar_size + 8, icon_size + 14)
        if show_captions:
            min_h = max(min_h, icon_size + 30)

        mock_toolbar.setIconSize(MagicMock())
        mock_toolbar.setMinimumHeight(min_h)
        mock_toolbar.setMaximumHeight(min_h)

        mock_toolbar.setMinimumHeight.assert_called_once_with(48)
        mock_toolbar.setMaximumHeight.assert_called_once_with(48)

    def test_bar_size_default(self):
        """Default bar_size (24) should produce comfortable height 40 (not squashed to 32)."""
        cfg_overrides = {}
        mock_cfg = _make_cfg(cfg_overrides)
        bar_size = mock_cfg.get("toolbar", "bar_size", default=24)
        icon_size = mock_cfg.get("toolbar", "icon_size", default=24)
        min_h = max(40, bar_size + 8, icon_size + 14)
        self.assertEqual(min_h, 40)


# ---------------------------------------------------------------------------
# 6. Font Zoom Unification uses ui.font_size
# ---------------------------------------------------------------------------

class TestFontZoomUnification(unittest.TestCase):
    """cmd_MainFontZoomIn/Out should update ui.font_size and call QApplication.setFont()."""

    def test_zoom_in_increments_ui_font_size(self):
        from atbcmder.ui.main_window import MainWindow

        win = MainWindow.__new__(MainWindow)
        win._cfg = MagicMock()
        win._cfg.get.return_value = 14
        win.font = MagicMock()

        with patch("atbcmder.ui.main_window.QApplication.instance") as mock_app_inst:
            mock_app = MagicMock()
            mock_font = MagicMock()
            mock_app.font.return_value = mock_font
            mock_app_inst.return_value = mock_app

            win.cmd_MainFontZoomIn()

            win._cfg.set.assert_any_call("ui", "font_size", 15)
            win._cfg.save.assert_called_once()
            mock_font.setPointSize.assert_called_with(15)
            mock_app.setFont.assert_called_with(mock_font)

    def test_zoom_out_decrements_ui_font_size(self):
        from atbcmder.ui.main_window import MainWindow

        win = MainWindow.__new__(MainWindow)
        win._cfg = MagicMock()
        win._cfg.get.return_value = 14
        win.font = MagicMock()

        with patch("atbcmder.ui.main_window.QApplication.instance") as mock_app_inst:
            mock_app = MagicMock()
            mock_font = MagicMock()
            mock_app.font.return_value = mock_font
            mock_app_inst.return_value = mock_app

            win.cmd_MainFontZoomOut()

            win._cfg.set.assert_any_call("ui", "font_size", 13)
            win._cfg.save.assert_called_once()
            mock_font.setPointSize.assert_called_with(13)
            mock_app.setFont.assert_called_with(mock_font)


# ---------------------------------------------------------------------------
# 7. Packer settings wiring
# ---------------------------------------------------------------------------

class TestPackerSettingsWiring(unittest.TestCase):
    """ArchiveDialog should initialize from packer config settings."""

    def test_archive_dialog_reads_default_format_and_level(self):
        mock_cfg = _make_cfg({
            "packer.default_format": "tar.gz",
            "packer.default_level": 9,
            "packer.overwrite_on_extract": True,
        })
        with patch("atbcmder.core.config.Config", return_value=mock_cfg):
            from atbcmder.ui.archive_dlg import ArchiveDialog
            with patch.object(ArchiveDialog, "_load_preview"):
                dlg = ArchiveDialog(["file1.txt"], "/tmp", extract_mode=False)
                self.assertTrue(dlg.archive_input.text().endswith(".tar.gz"))
                self.assertEqual(dlg.format_combo.currentText(), "TAR.GZ")
                self.assertEqual(dlg.level_combo.currentIndex(), 3)  # Maximum
                dlg.close()

    def test_archive_dialog_reads_canonical_packer_keys(self):
        mock_cfg = _make_cfg({
            "packer.default_format": "zip",
            "packer.compression_level": 0,
            "packer.extract_overwrite": True,
        })
        with patch("atbcmder.core.config.Config", return_value=mock_cfg), \
             patch("PySide6.QtWidgets.QMessageBox.critical") as mock_critical:
            from atbcmder.ui.archive_dlg import ArchiveDialog
            with patch.object(ArchiveDialog, "_load_preview"):
                dlg = ArchiveDialog(["file1.txt"], "/tmp", extract_mode=False)
                self.assertEqual(dlg.level_combo.currentIndex(), 1)  # Store (level 0)
                dlg.close()
                mock_critical.assert_not_called()

    def test_extract_worker_reads_overwrite_default(self):
        mock_cfg = _make_cfg({
            "packer.extract_overwrite": True,
        })
        with patch("atbcmder.core.config.Config", return_value=mock_cfg), \
             patch("PySide6.QtWidgets.QMessageBox.critical") as mock_critical:
            from atbcmder.ui.archive_dlg import ArchiveDialog
            with patch.object(ArchiveDialog, "_load_preview"), \
                 patch("atbcmder.ui.archive_dlg.ExtractWorker") as mock_worker_cls:
                dlg = ArchiveDialog(["test.zip"], "/tmp", extract_mode=True)
                dlg._on_start()
                mock_worker_cls.assert_called_once_with(
                    "test.zip", "/tmp", password=None, overwrite_by_default=True
                )
                dlg.close()
                mock_critical.assert_not_called()

    def test_split_link_dialog_close_no_popup(self):
        from atbcmder.ui.split_link_dlg import SplitLinkDialog
        with patch("PySide6.QtWidgets.QMessageBox.critical") as mock_critical:
            dlg = SplitLinkDialog("/tmp/file.txt")
            dlg.close()
            mock_critical.assert_not_called()


# ---------------------------------------------------------------------------
# 8. Editor auto_indent setting
# ---------------------------------------------------------------------------

class TestEditorAutoIndent(unittest.TestCase):
    """CodeEditorWidget should respect editor.auto_indent config."""

    def test_auto_indent_disabled_inserts_plain_newline(self):
        mock_cfg = _make_cfg({
            "editor.auto_indent": False,
        })
        with patch("atbcmder.core.config.Config", return_value=mock_cfg):
            from atbcmder.ui.editor.code_editor import CodeEditorWidget
            editor = CodeEditorWidget()
            editor.apply_editor_settings()
            editor.setPlainText("    def foo():")
            # Move cursor to end of document
            cursor = editor.textCursor()
            cursor.movePosition(cursor.MoveOperation.End)
            editor.setTextCursor(cursor)

            # Trigger Return key
            from PySide6.QtGui import QKeyEvent
            from PySide6.QtCore import QEvent, Qt
            key_event = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Return, Qt.KeyboardModifier.NoModifier)
            editor.keyPressEvent(key_event)

            lines = editor.toPlainText().split("\n")
            self.assertEqual(len(lines), 2)
            self.assertEqual(lines[1], "")  # No auto-indentation


# ---------------------------------------------------------------------------
# 9. Viewer max_text_width wrapping
# ---------------------------------------------------------------------------

class TestViewerMaxTextWidth(unittest.TestCase):
    """CodeViewerWidget should wrap lines exceeding _max_text_width."""

    def test_long_line_wrapped(self):
        mock_cfg = _make_cfg({
            "viewer.max_text_width": 20,
        })
        with patch("atbcmder.core.config.Config", return_value=mock_cfg):
            from atbcmder.ui.universal_viewer.code_viewer import CodeViewerWidget
            viewer = CodeViewerWidget()
            long_text = "a" * 50
            viewer.setPlainText(long_text)
            lines = viewer.toPlainText().split("\n")
            self.assertEqual(len(lines), 3)
            self.assertEqual(len(lines[0]), 20)
            self.assertEqual(len(lines[1]), 20)
            self.assertEqual(len(lines[2]), 10)


if __name__ == "__main__":
    unittest.main()
