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
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch
from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication

_qapp = QApplication.instance() or QApplication(sys.argv[:1])


# ---------------------------------------------------------------------------
# Helper: isolate Config singleton between tests
# ---------------------------------------------------------------------------

def _make_cfg(overrides: dict) -> MagicMock:
    """Return a MagicMock that behaves like Config() for the given overrides."""

    def _get(*keys, default=None):
        # Support ("section", "key"), ("section/key",), and ("section",) section-dict forms
        if len(keys) == 2:
            section, key = keys
            return overrides.get(f"{section}.{key}", default)
        if len(keys) == 1:
            if "/" in keys[0]:
                parts = keys[0].split("/")
                return overrides.get(".".join(parts), default)
            prefix = f"{keys[0]}."
            section_dict = {
                k[len(prefix):]: v
                for k, v in overrides.items()
                if k.startswith(prefix)
            }
            return section_dict if section_dict or default is None else default
        return default

    cfg = MagicMock()
    cfg.get.side_effect = _get
    return cfg


class _MainWindowTestCase(unittest.TestCase):
    """Base test case providing an isolated real MainWindow with clean teardown."""

    def setUp(self) -> None:
        import atbcmder.core.config as cfg_mod
        from atbcmder.core.atbsys.bridge import AtbSysBridge
        from atbcmder.core.config import Config
        from atbcmder.core.session_manager import SessionManager
        from atbcmder.ui.main_window import MainWindow

        self._tmpdir = tempfile.TemporaryDirectory()
        tmp_dir = Path(self._tmpdir.name)
        self._orig_font = QFont(_qapp.font())

        self._patches = []
        if not os.environ.get("PYTEST_CURRENT_TEST"):
            self._patches.append(patch.object(cfg_mod, "_CONFIG_DIR", tmp_dir))
            self._patches.append(patch.object(cfg_mod, "_CONFIG_FILE", tmp_dir / "test_config.xml"))
            Config._instance = None
        self._patches.append(patch.object(SessionManager, "SESSION_FILE", tmp_dir / "session.xml"))
        self._patches.append(patch.object(AtbSysBridge.instance(), "start_status_watch", return_value=True))
        self._patches.append(patch.object(MainWindow, "check_first_run_tutorial", lambda _self: None))
        for p in self._patches:
            p.start()

        cfg = Config()
        cfg.set("panels", "left_path", str(tmp_dir))
        cfg.set("panels", "right_path", str(tmp_dir))
        self.cfg = cfg
        self.win = MainWindow()
        _qapp.processEvents()

    def tearDown(self) -> None:
        from atbcmder.core.config import Config

        try:
            if getattr(self, "win", None) is not None:
                self.win.close()
                self.win.deleteLater()
                _qapp.processEvents()
        finally:
            _qapp.setFont(self._orig_font)
            for p in reversed(self._patches):
                p.stop()
            if not os.environ.get("PYTEST_CURRENT_TEST"):
                Config._instance = None
            self._tmpdir.cleanup()


# ---------------------------------------------------------------------------
# 1. FileEntry.mtime_str uses datetime_format_long
# ---------------------------------------------------------------------------

class TestMtimeStrUsesDatetimeFormatLong(unittest.TestCase):
    """FileEntry.mtime_str should use view.datetime_format_long when set."""

    def _make_entry(self, cfg_overrides: dict):
        """Patch Config() inside fs_model and return a minimal FileEntry."""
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
    """FileSystemModel.sort should sort punctuation names first when view.sort_special is True."""

    def _sorted_names(
        self,
        names: list[str],
        sort_special: bool,
        *,
        sort_natural: bool = False,
        include_parent: bool = False,
        order: Qt.SortOrder = Qt.SortOrder.AscendingOrder,
    ) -> list[str]:
        mock_cfg = _make_cfg({
            "view.sort_special": sort_special,
            "view.sort_natural": sort_natural,
            "view.sort_case_sensitive": False,
            "view.sort_folder_mode": "folders_first",
        })
        with patch("atbcmder.core.fs_model.Config", return_value=mock_cfg), \
             patch("atbcmder.core.config.Config", return_value=mock_cfg):
            from atbcmder.core.fs_model import FileEntry, FileSystemModel
            model = FileSystemModel()
            try:
                entries = []
                if include_parent:
                    entries.append(FileEntry.virtual("..", is_dir=True, size=-1))
                entries.extend(FileEntry.virtual(name, is_dir=False) for name in names)
                model._entries = entries
                model.sort(0, order)
                return [entry.name for entry in model._entries]
            finally:
                model.cleanup()
                model.deleteLater()
                _qapp.processEvents()

    def test_special_chars_sort_first_when_enabled(self):
        names = ["banana", "_private", "apple", ".hidden"]
        result = self._sorted_names(names, sort_special=True)
        self.assertEqual(result, [".hidden", "_private", "apple", "banana"])

    def test_normal_alpha_sort_when_disabled(self):
        # '{' (ASCII 123) sorts after lowercase letters (97-122) unless sort_special=True.
        names = ["banana", "{bracket}", "apple"]
        result_normal = self._sorted_names(names, sort_special=False)
        result_special = self._sorted_names(names, sort_special=True)
        self.assertEqual(result_normal, ["apple", "banana", "{bracket}"])
        self.assertEqual(result_special, ["{bracket}", "apple", "banana"])

    def test_sort_special_stable_for_pure_alpha(self):
        names = ["zebra", "apple", "mango"]
        result_special = self._sorted_names(names, sort_special=True)
        result_normal = self._sorted_names(names, sort_special=False)
        self.assertEqual(result_special, ["apple", "mango", "zebra"])
        self.assertEqual(result_special, result_normal)

    def test_parent_entry_pinned_across_sort_orders(self):
        names = ["z.txt", "_a.txt", "b.txt"]
        asc = self._sorted_names(
            names,
            sort_special=True,
            include_parent=True,
            order=Qt.SortOrder.AscendingOrder,
        )
        desc = self._sorted_names(
            names,
            sort_special=True,
            include_parent=True,
            order=Qt.SortOrder.DescendingOrder,
        )
        self.assertEqual(asc, ["..", "_a.txt", "b.txt", "z.txt"])
        self.assertEqual(desc, ["..", "z.txt", "b.txt", "_a.txt"])


# ---------------------------------------------------------------------------
# 4. _apply_options_changes triggers font live-reload path
# ---------------------------------------------------------------------------

class TestApplyOptionsChangesFontReload(_MainWindowTestCase):
    """Verify MainWindow._apply_options_changes updates QApplication font when font_size changes."""

    def test_font_set_when_size_differs(self):
        """If config font_size != current app font pointSize, app.setFont is called with new size."""
        start_font = QFont(_qapp.font())
        start_font.setPointSize(13)
        _qapp.setFont(start_font)

        self.cfg.set("ui", "font_size", 16)
        with patch.object(_qapp, "setFont", wraps=_qapp.setFont) as spy_set_font:
            self.win._apply_options_changes()

        spy_set_font.assert_called_once()
        applied_font = spy_set_font.call_args.args[0]
        self.assertEqual(applied_font.pointSize(), 16)
        self.assertEqual(_qapp.font().pointSize(), 16)

    def test_font_not_set_when_size_same(self):
        """If ui.font_size matches current app font pointSize, app.setFont should not be called."""
        start_font = QFont(_qapp.font())
        start_font.setPointSize(14)
        _qapp.setFont(start_font)

        self.cfg.set("ui", "font_size", 14)
        with patch.object(_qapp, "setFont", wraps=_qapp.setFont) as spy_set_font:
            self.win._apply_options_changes()

        spy_set_font.assert_not_called()
        self.assertEqual(_qapp.font().pointSize(), 14)


# ---------------------------------------------------------------------------
# 5. apply_toolbar_appearance reads bar_size
# ---------------------------------------------------------------------------

class TestApplyToolbarAppearanceBarSize(_MainWindowTestCase):
    """MainWindow.apply_toolbar_appearance should apply toolbar.bar_size and icon_size."""

    def test_bar_size_applied(self):
        """Verify toolbar.bar_size and toolbar.icon_size update the real main_toolbar geometry."""
        self.cfg.set("ui", "status_widget_visible", True)
        self.cfg.set("toolbar", "icon_size", 24)
        self.cfg.set("toolbar", "bar_size", 40)
        self.cfg.set("toolbar", "custom_size_set", True)
        self.cfg.set("toolbar", "show_captions", False)
        self.cfg.set("toolbar", "flat_buttons", True)

        self.win.apply_toolbar_appearance()

        self.assertEqual(self.win.main_toolbar.iconSize(), QSize(24, 24))
        self.assertEqual(self.win.main_toolbar.minimumHeight(), 48)
        self.assertEqual(self.win.main_toolbar.maximumHeight(), 16777215)
        self.assertEqual(self.win.main_toolbar.toolButtonStyle(), Qt.ToolButtonStyle.ToolButtonIconOnly)

    def test_bar_size_default(self):
        """Default v4 toolbar geometry (icon=34, bar=42, custom_size_set=False) produces height 52."""
        self.cfg.set("ui", "default_visual_version", 4)
        self.cfg.set("toolbar", "icon_size", 34)
        self.cfg.set("toolbar", "bar_size", 42)
        self.cfg.set("toolbar", "custom_size_set", False)
        self.cfg.set("toolbar", "show_captions", False)

        self.win.apply_toolbar_appearance()

        self.assertEqual(self.win.main_toolbar.iconSize(), QSize(34, 34))
        self.assertEqual(self.win.main_toolbar.minimumHeight(), 52)
        self.assertEqual(self.win.main_toolbar.maximumHeight(), 16777215)

    def test_bar_size_with_captions(self):
        """Enabling captions computes taller height (60) and sets ToolButtonTextUnderIcon."""
        self.cfg.set("ui", "font_size", 14)
        self.cfg.set("toolbar", "icon_size", 24)
        self.cfg.set("toolbar", "bar_size", 48)
        self.cfg.set("toolbar", "custom_size_set", True)
        self.cfg.set("toolbar", "show_captions", True)
        self.cfg.set("toolbar", "flat_buttons", True)

        # Spy on setMinimumHeight directly because setToolButtonStyle/setStyleSheet runs
        # later in apply_toolbar_appearance and Qt's stylesheet repolish resets minimumHeight.
        with patch.object(
            self.win.main_toolbar,
            "setMinimumHeight",
            wraps=self.win.main_toolbar.setMinimumHeight,
        ) as spy_min_h:
            self.win.apply_toolbar_appearance()

        spy_min_h.assert_called_with(60)
        self.assertEqual(self.win.main_toolbar.maximumHeight(), 16777215)
        self.assertEqual(self.win.main_toolbar.toolButtonStyle(), Qt.ToolButtonStyle.ToolButtonTextUnderIcon)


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
    """CodeViewerWidget should read viewer.max_text_width without destructively mutating plain text."""

    def test_max_text_width_loaded_without_destructive_newlines(self):
        mock_cfg = _make_cfg({
            "viewer.max_text_width": 20,
        })
        with patch("atbcmder.core.config.Config", return_value=mock_cfg):
            from atbcmder.ui.universal_viewer.code_viewer import CodeViewerWidget
            viewer = CodeViewerWidget()
            self.assertEqual(viewer._max_text_width, 20)
            long_text = "a" * 50
            viewer.setPlainText(long_text)
            self.assertEqual(viewer.toPlainText(), long_text)
            self.assertNotIn("\n", viewer.toPlainText())


if __name__ == "__main__":
    unittest.main()


# ---------------------------------------------------------------------------
# Preferences apply with minimize_to_tray: hotkey worker retirement must not
# abort the apply pipeline before the Quick Search overlays are synced.
# ---------------------------------------------------------------------------

class TestPreferencesApplyWithTray(_MainWindowTestCase):
    """Apply/Cancel with ``minimize_to_tray`` enabled restarts the global hotkey worker."""

    def _enable_tray_with_running_worker(self) -> None:
        self.cfg.set("ui", "minimize_to_tray", True)
        self.win._minimize_to_tray_enabled = True
        self.win._update_global_hotkey_status()
        self.assertIsNotNone(self.win.hotkey_worker)
        # A different key forces the old worker to be retired on the next update.
        self.cfg.set("ui", "global_hotkey", "Ctrl+Alt+J")

    def test_hotkey_worker_restart_does_not_raise(self) -> None:
        self._enable_tray_with_running_worker()
        old = self.win.hotkey_worker
        self.win._update_global_hotkey_status()
        self.assertIsNot(self.win.hotkey_worker, old)
        self.assertTrue(self.win.hotkey_worker.isRunning())

    def test_disabling_tray_retires_worker(self) -> None:
        self._enable_tray_with_running_worker()
        self.win._minimize_to_tray_enabled = False
        self.win._update_global_hotkey_status()
        self.assertIsNone(self.win.hotkey_worker)

    def test_apply_syncs_quick_search_overlays(self) -> None:
        from atbcmder.core.quick_search import matches_name

        self._enable_tray_with_running_worker()
        self.cfg.set("quick_search", "match_beginning", False)
        self.cfg.set("quick_search", "match_ending", False)
        self.win._apply_options_changes()
        for panel in (self.win.left_panel, self.win.right_panel):
            overlay = panel.quick_search_overlay
            self.assertFalse(overlay.match_beginning_button.isChecked())
            self.assertFalse(overlay.match_ending_button.isChecked())
            options = overlay.current_options()
            self.assertTrue(matches_name("ATBOffice", "office", options))
            self.assertTrue(matches_name("ATBOffice", "office", options, filter_mode=True))

    def test_cancel_with_tray_enabled_does_not_raise(self) -> None:
        from PySide6.QtWidgets import QDialog
        from atbcmder.ui.options import options_dialog

        class _CancelledDialog:
            def __init__(self, parent) -> None:
                pass

            def _switch_to_page(self, title: str) -> None:
                pass

            def exec(self):
                return QDialog.DialogCode.Rejected

        self._enable_tray_with_running_worker()
        with patch.object(options_dialog, "OptionsDialog", _CancelledDialog):
            self.win.cmd_Options()
        self.assertTrue(self.win.hotkey_worker.isRunning())

    def test_semantic_provider_preferences_use_cmd_options(self) -> None:
        with patch.object(type(self.win), "cmd_Options") as cmd_options:
            self.win._open_semantic_provider_preferences()
        cmd_options.assert_called_once_with("Semantic Filter")
