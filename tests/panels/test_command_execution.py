"""
Unit tests verifying that all commands with default shortcuts have executable
handlers and that no 1-to-many shortcut collisions exist within any context.
"""

from collections import defaultdict
import os
import unittest
from unittest.mock import patch, MagicMock

os.environ["QT_QPA_PLATFORM"] = "offscreen"
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QKeyEvent
from PySide6.QtCore import Qt, QEvent

from atbcmder.core.cmd_registry import get_registry, reset_registry
from atbcmder.core.hotkeys import HotkeyManager
from atbcmder.ui.main_window import MainWindow


class TestCommandExecution(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        reset_registry()
        HotkeyManager._reset_instance()

    def tearDown(self):
        reset_registry()
        HotkeyManager._reset_instance()

    def test_no_default_shortcut_collisions(self):
        """Ensure no two commands share the same default shortcut in any context."""
        reg = get_registry()
        collisions = []

        by_context_shortcut = defaultdict(lambda: defaultdict(list))
        for cmd_id in reg.list_all():
            info = reg.get_info(cmd_id)
            ctx = info.hotkey_context or "Main"
            for sc in info.default_shortcuts:
                if sc:
                    norm = HotkeyManager._normalize_key(sc.strip())
                    if norm:
                        by_context_shortcut[ctx][norm].append(cmd_id)

        for ctx, sc_map in by_context_shortcut.items():
            for sc, cmds in sc_map.items():
                unique_cmds = sorted(set(cmds))
                if len(unique_cmds) > 1:
                    collisions.append((ctx, sc, unique_cmds))

        self.assertEqual(
            collisions,
            [],
            f"Found {len(collisions)} shortcut collisions across contexts: {collisions}",
        )

    def test_all_default_shortcut_commands_have_handlers(self):
        """Ensure every command with a default shortcut resolves to a callable handler in MainWindow."""
        win = MainWindow()
        reg = win.command_registry

        missing_handlers = []
        for cmd_id in reg.list_all():
            info = reg.get_info(cmd_id)
            if info and info.default_shortcuts:
                # Check registry handler
                has_implemented_handler = (
                    info.status == "implemented"
                    and info.handler is not None
                    and callable(info.handler)
                )
                # Check MainWindow fallback method
                method_name = "cmd_" + cmd_id[3:] if cmd_id.startswith("cm_") else None
                method = getattr(win, method_name, None) if method_name else None
                has_method = method is not None and callable(method)

                if not has_implemented_handler and not has_method:
                    missing_handlers.append((cmd_id, info.default_shortcuts, info.hotkey_context))

        win.close()
        self.assertEqual(
            missing_handlers,
            [],
            f"Found {len(missing_handlers)} commands with default shortcuts lacking handlers: {missing_handlers}",
        )

    def test_specific_command_wiring(self):
        """Test specific command executions: cm_MkDir, cm_ShowHiddenFiles, cm_FullScreen, cm_Drives, etc."""
        win = MainWindow()

        # 1. cm_MkDir -> cmd_MakeDir
        with patch.object(win, "cmd_MakeDir") as mock_mkdir:
            win.execute_command("cm_MkDir")
            mock_mkdir.assert_called_once()

        # 2. cm_ShowHiddenFiles toggles hidden files
        initial_hidden = win._cfg.get("view", "show_hidden", default=False)
        win.execute_command("cm_ShowHiddenFiles")
        self.assertNotEqual(win._cfg.get("view", "show_hidden", default=False), initial_hidden)
        # Toggle back
        win.execute_command("cm_ShowHiddenFiles")
        self.assertEqual(win._cfg.get("view", "show_hidden", default=False), initial_hidden)

        # 3. cm_FullScreen toggles fullscreen
        with patch.object(win, "showFullScreen") as mock_full, patch.object(win, "showNormal") as mock_normal:
            with patch.object(win, "isFullScreen", return_value=False):
                win.execute_command("cm_FullScreen")
                mock_full.assert_called_once()
                mock_normal.assert_not_called()

            mock_full.reset_mock()
            with patch.object(win, "isFullScreen", return_value=True):
                win.execute_command("cm_FullScreen")
                mock_normal.assert_called_once()
                mock_full.assert_not_called()

        # 4. cm_Drives calls cmd_SrcOpenDrives
        with patch.object(win, "cmd_SrcOpenDrives") as mock_drives:
            win.execute_command("cm_Drives")
            mock_drives.assert_called_once()

        # 5. cm_HelpContents calls cmd_HelpIndex
        with patch.object(win, "cmd_HelpIndex") as mock_help:
            win.execute_command("cm_HelpContents")
            mock_help.assert_called_once()

        # 6. cm_ClearAll calls cmd_MarkUnmarkAll
        with patch.object(win, "cmd_MarkUnmarkAll") as mock_clear:
            win.execute_command("cm_ClearAll")
            mock_clear.assert_called_once()

        # 7. cm_FTPConnect calls cmd_NetworkConnect
        with patch.object(win, "cmd_NetworkConnect") as mock_net:
            win.execute_command("cm_FTPConnect")
            mock_net.assert_called_once()

        # 8. cm_FileDiff calls cmd_CompareContents
        with patch.object(win, "cmd_CompareContents") as mock_diff:
            win.execute_command("cm_FileDiff")
            mock_diff.assert_called_once()

        win.close()
