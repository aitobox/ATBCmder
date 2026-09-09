# tests/test_open_file_dispatch.py
from unittest.mock import MagicMock, patch
import pytest
from PySide6.QtCore import QUrl
from PySide6.QtWidgets import QApplication
from atbcmder.ui.main_window import MainWindow

@pytest.fixture
def app(qapp):
    return qapp

@pytest.fixture
def main_win(app):
    with patch.object(MainWindow, "_check_for_updates_on_startup"), \
         patch("atbcmder.core.config.Config.save"):
        win = MainWindow()
        yield win
        win.close()

def test_open_file_supported_format_opens_viewer(main_win, tmp_path, qtbot):
    txt_file = tmp_path / "test.txt"
    txt_file.write_text("Hello World", encoding="utf-8")
    
    model = main_win.active_panel.current_model()
    view = main_win.active_panel.current_view()
    model.navigate_to(str(tmp_path))
    
    qtbot.waitUntil(lambda: any(e.name == "test.txt" for e in model.entries), timeout=2000)
    row = next(i for i, e in enumerate(model.entries) if e.name == "test.txt")
    view.setCurrentIndex(model.index(row, 0))

    with patch.object(main_win, "_show_viewer") as mock_show:
        main_win._open_file(str(txt_file))
        assert mock_show.called

def test_open_file_unsupported_dmg_opens_system(main_win, tmp_path):
    dmg_file = tmp_path / "installer.dmg"
    dmg_file.write_bytes(b"\x00\x01\x02\x03")

    with patch("PySide6.QtGui.QDesktopServices.openUrl") as mock_open_url, \
         patch.object(main_win, "_show_viewer") as mock_show:
        mock_open_url.return_value = True
        main_win._open_file(str(dmg_file))
        assert mock_open_url.called
        assert not mock_show.called
        args, _ = mock_open_url.call_args
        assert args[0] == QUrl.fromLocalFile(str(dmg_file))
