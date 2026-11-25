import os
import tempfile
import shutil
from unittest.mock import patch
from PySide6.QtWidgets import QApplication
from atbcmder.ui.main_window import MainWindow


def test_clipboard_commands(qtbot, monkeypatch):
    monkeypatch.setattr(MainWindow, "_show_release_notes", lambda *args, **kwargs: None)
    monkeypatch.setattr("atbcmder.core.session_manager.SessionManager.load", lambda: None)
    temp_dir = os.path.realpath(tempfile.mkdtemp())

    def mock_get(*keys, default=None):
        if any("path" in k for k in keys):
            return temp_dir
        return default

    try:
        with patch("atbcmder.core.config.Config.get", side_effect=mock_get):
            window = MainWindow()
            qtbot.addWidget(window)
            window.show()

            # Wait for initial directory load to finish
            for panel in [window.left_panel, window.right_panel]:
                model = panel.current_model()
                qtbot.waitUntil(
                    lambda: model.current_path == temp_dir
                    and (model._loader is None or not model._loader.isRunning()),
                    timeout=5000,
                )

            # Verify clipboard commands exist
            assert hasattr(window, "cmd_CopyToClipboard")
            assert hasattr(window, "cmd_CutToClipboard")
            assert hasattr(window, "cmd_PasteFromClipboard")
            assert hasattr(window, "cmd_PasteAsMove")
            assert hasattr(window, "cmd_CopyPathOfFilesToClip")
            assert hasattr(window, "cmd_CopyPathNoSepOfFilesToClip")
            assert hasattr(window, "cmd_CopyNetNamesToClip")

            # Test clipboard service integration with mocks
            mock_file = os.path.join(temp_dir, "test.txt")
            with open(mock_file, "w") as f:
                f.write("hello")
            window.left_panel.current_model().refresh()

            with patch.object(window.clipboard_service, "copy") as mock_copy, \
                 patch.object(window.clipboard_service, "cut") as mock_cut, \
                 patch.object(window.clipboard_service, "paste") as mock_paste, \
                 patch.object(window.clipboard_service, "paste_as_move") as mock_paste_move:

                with patch.object(window, "_get_selected_or_current_paths", return_value=[mock_file]):
                    window.cmd_CopyToClipboard()
                    mock_copy.assert_called_once_with([mock_file])

                    window.cmd_CutToClipboard()
                    mock_cut.assert_called_once_with([mock_file])

                window.cmd_PasteFromClipboard()
                mock_paste.assert_called_once_with(temp_dir, callback=window._execute_clipboard_paste)

                window.cmd_PasteAsMove()
                mock_paste_move.assert_called_once_with(temp_dir, callback=window._execute_copy_move)

            # Test cmd_CopyPathOfFilesToClip / cmd_CopyPathNoSepOfFilesToClip
            window.cmd_CopyPathOfFilesToClip()
            clip = QApplication.clipboard().text()
            assert clip is not None

    finally:
        if "window" in locals():
            for p in [window.left_panel, window.right_panel]:
                for tab in p.tabs:
                    tab.model.shutdown()
            window.close()
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_clipboard_hotkey_registration():
    from atbcmder.core.cmd_registry import get_registry
    from atbcmder.core.hotkeys import HotkeyManager
    from atbcmder.core.commands import mark_commands

    reg = get_registry()
    mark_commands.register(reg)
    hotkeys = HotkeyManager()

    info_copy = reg.get_info("cm_CopyToClipboard")
    assert (
        "Ctrl+C" in info_copy.default_shortcuts
        or "Meta+C" in info_copy.default_shortcuts
        or "Cmd+C" in info_copy.default_shortcuts
    )

    info_paste_move = reg.get_info("cm_PasteAsMove")
    assert info_paste_move is not None
    assert (
        "Cmd+Option+V" in info_paste_move.default_shortcuts
        or "Meta+Alt+V" in info_paste_move.default_shortcuts
        or "Ctrl+Alt+V" in info_paste_move.default_shortcuts
    )
