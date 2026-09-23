"""
Tests for archive operations (Pack, Extract, Pack here, Extract here) in MainWindow.
"""
from unittest.mock import patch, MagicMock
import pytest
from PySide6.QtCore import QPoint
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QDialog, QMenu

from atbcmder.ui.main_window import MainWindow
from atbcmder.core.fs_model import FileEntry


@pytest.fixture
def app(qapp):
    return qapp


@pytest.fixture
def main_win(app):
    with patch("atbcmder.core.config.Config.save"):
        win = MainWindow()
        yield win
        win.close()


def test_cmd_pack_defaults_to_opposite_panel(main_win):
    main_win.left_panel.current_model()._path = "/panel/left"
    main_win.right_panel.current_model()._path = "/panel/right"
    main_win._set_active_panel(main_win.left_panel)

    with patch.object(main_win, "_get_selected_or_current_paths", return_value=["/panel/left/file.txt"]), \
         patch("atbcmder.ui.main_window.ArchiveDialog") as mock_archive_dlg:
        mock_dlg_instance = MagicMock()
        mock_dlg_instance.exec.return_value = QDialog.DialogCode.Accepted
        mock_archive_dlg.return_value = mock_dlg_instance

        main_win.cmd_Pack()

        mock_archive_dlg.assert_called_once_with(
            ["/panel/left/file.txt"],
            "/panel/right",
            extract_mode=False,
            parent=main_win,
        )


def test_cmd_extract_defaults_to_opposite_panel(main_win):
    main_win.left_panel.current_model()._path = "/panel/left"
    main_win.right_panel.current_model()._path = "/panel/right"
    main_win._set_active_panel(main_win.left_panel)

    with patch.object(main_win, "_get_selected_or_current_paths", return_value=["/panel/left/test.zip"]), \
         patch("atbcmder.ui.main_window.ArchiveDialog") as mock_archive_dlg:
        mock_dlg_instance = MagicMock()
        mock_dlg_instance.exec.return_value = QDialog.DialogCode.Accepted
        mock_archive_dlg.return_value = mock_dlg_instance

        main_win.cmd_Extract()

        mock_archive_dlg.assert_called_once_with(
            ["/panel/left/test.zip"],
            "/panel/right",
            extract_mode=True,
            parent=main_win,
        )


def test_cmd_pack_here_defaults_to_peer_directory(main_win):
    main_win.left_panel.current_model()._path = "/panel/left"
    main_win.right_panel.current_model()._path = "/panel/right"
    main_win._set_active_panel(main_win.left_panel)

    with patch("atbcmder.ui.main_window.ArchiveDialog") as mock_archive_dlg, \
         patch.object(main_win.left_panel.current_model(), "refresh") as mock_left_refresh, \
         patch.object(main_win.right_panel.current_model(), "refresh") as mock_right_refresh:
        mock_dlg_instance = MagicMock()
        mock_dlg_instance.exec.return_value = QDialog.DialogCode.Accepted
        mock_archive_dlg.return_value = mock_dlg_instance

        main_win.cmd_PackHere(panel=main_win.left_panel, sources=["/panel/left/file.txt"])

        # Dest dir should be peer directory (/panel/left), NOT opposite panel (/panel/right)
        mock_archive_dlg.assert_called_once_with(
            ["/panel/left/file.txt"],
            "/panel/left",
            extract_mode=False,
            parent=main_win,
        )
        mock_left_refresh.assert_called_once()
        mock_right_refresh.assert_called_once()


def test_cmd_extract_here_defaults_to_peer_directory(main_win):
    main_win.left_panel.current_model()._path = "/panel/left"
    main_win.right_panel.current_model()._path = "/panel/right"
    main_win._set_active_panel(main_win.left_panel)

    with patch("atbcmder.ui.main_window.ArchiveDialog") as mock_archive_dlg, \
         patch.object(main_win.left_panel.current_model(), "refresh") as mock_left_refresh, \
         patch.object(main_win.right_panel.current_model(), "refresh") as mock_right_refresh:
        mock_dlg_instance = MagicMock()
        mock_dlg_instance.exec.return_value = QDialog.DialogCode.Accepted
        mock_archive_dlg.return_value = mock_dlg_instance

        main_win.cmd_ExtractHere(panel=main_win.left_panel, sources=["/panel/left/test.zip"])

        # Dest dir should be peer directory (/panel/left), NOT opposite panel (/panel/right)
        mock_archive_dlg.assert_called_once_with(
            ["/panel/left/test.zip"],
            "/panel/left",
            extract_mode=True,
            parent=main_win,
        )
        mock_left_refresh.assert_called_once()
        mock_right_refresh.assert_called_once()


def test_context_menu_pack_and_extract_here_actions(main_win):
    main_win.left_panel.current_model()._path = "/panel/left"
    main_win.right_panel.current_model()._path = "/panel/right"
    main_win._set_active_panel(main_win.left_panel)

    archive_entry = FileEntry.virtual("bundle.zip", path="/panel/left/bundle.zip")
    with patch.object(main_win.left_panel.current_model(), "selected_entries", return_value=[archive_entry]), \
         patch.object(main_win, "cmd_PackHere") as mock_pack_here, \
         patch.object(main_win, "cmd_ExtractHere") as mock_extract_here, \
         patch.object(QMenu, "exec"):

        captured_menu = None
        orig_init = QMenu.__init__

        def menu_init_spy(self, *args, **kwargs):
            nonlocal captured_menu
            orig_init(self, *args, **kwargs)
            captured_menu = self

        with patch.object(QMenu, "__init__", menu_init_spy):
            main_win.show_context_menu(QPoint(10, 10), panel=main_win.left_panel)

        assert captured_menu is not None
        actions = captured_menu.actions()
        pack_action = None
        extract_action = None
        for act in actions:
            if "Pack here" in act.text():
                pack_action = act
            elif "Extract here" in act.text():
                extract_action = act

        assert pack_action is not None, "Pack here action should be in context menu"
        assert extract_action is not None, "Extract here action should be in context menu for archives"

        # Triggering pack_action should invoke cmd_PackHere with left_panel and the selected paths
        pack_action.trigger()
        mock_pack_here.assert_called_once_with(main_win.left_panel, ["/panel/left/bundle.zip"])

        # Triggering extract_action should invoke cmd_ExtractHere with left_panel and the selected paths
        extract_action.trigger()
        mock_extract_here.assert_called_once_with(main_win.left_panel, ["/panel/left/bundle.zip"])
