"""Information alerts become in-window feedback that needs no click (issue #455)."""
from unittest.mock import patch

from PySide6.QtWidgets import QDialog, QLabel, QMainWindow, QStatusBar, QVBoxLayout, QWidget

from atbcmder.ui import in_window_feedback
from atbcmder.ui.in_window_feedback import FeedbackBanner, notify_in_window


def test_dialog_without_status_area_gets_a_banner(qtbot):
    dlg = QDialog()
    qtbot.addWidget(dlg)
    dlg.resize(400, 300)
    dlg.show()
    with patch.object(in_window_feedback, "announce") as announce:
        assert notify_in_window(dlg, "Export Succeeded") == "banner"
    banner = dlg.findChild(FeedbackBanner)
    assert banner is not None and banner.isVisible()
    assert banner.text() == "Export Succeeded"
    assert banner.geometry().bottom() <= dlg.height()
    announce.assert_called_once_with(dlg, "Export Succeeded")


def test_banner_hides_itself(qtbot):
    dlg = QDialog()
    qtbot.addWidget(dlg)
    dlg.show()
    notify_in_window(dlg, "Saved", timeout_ms=1000)
    banner = dlg.findChild(FeedbackBanner)
    qtbot.waitUntil(lambda: not banner.isVisible(), timeout=3000)


def test_banner_is_reused(qtbot):
    dlg = QDialog()
    qtbot.addWidget(dlg)
    dlg.show()
    notify_in_window(dlg, "one")
    notify_in_window(dlg, "two")
    assert len(dlg.findChildren(FeedbackBanner)) == 1
    assert dlg.findChild(FeedbackBanner).text() == "two"


def test_reused_banner_follows_appearance_change(qtbot):
    from atbcmder.core.theme_manager import ThemeManager

    tm = ThemeManager.instance()
    dlg = QDialog()
    qtbot.addWidget(dlg)
    dlg.show()
    try:
        tm.apply("light")
        notify_in_window(dlg, "one")
        light_surface = tm.tokens().surface
        assert light_surface in dlg.findChild(FeedbackBanner).styleSheet()
        tm.apply("dark")
        notify_in_window(dlg, "two")
        assert tm.tokens().surface in dlg.findChild(FeedbackBanner).styleSheet()
        assert light_surface not in dlg.findChild(FeedbackBanner).styleSheet()
    finally:
        tm.apply("stylish")


def test_main_window_style_status_bar(qtbot):
    win = QMainWindow()
    qtbot.addWidget(win)
    win.setStatusBar(QStatusBar(win))
    assert notify_in_window(win, "No differences") == "statusbar"
    assert win.statusBar().currentMessage() == "No differences"


def test_dialog_status_label(qtbot):
    dlg = QDialog()
    qtbot.addWidget(dlg)
    dlg.status_label = QLabel("Ready.", dlg)
    assert notify_in_window(dlg, "Checksum file saved successfully.") == "label"
    assert dlg.status_label.text() == "Checksum file saved successfully."


def test_main_window_panel_status_line(qtbot):
    class Host(QWidget):
        def __init__(self):
            super().__init__()
            self.active_panel = object()
            self.messages = []

        def _show_panel_message(self, message, timeout_ms=3000):
            self.messages.append(message)

    host = Host()
    qtbot.addWidget(host)
    child = QWidget(host)
    QVBoxLayout(host).addWidget(child)
    assert notify_in_window(child, "Archive test passed for:\nbackup.zip") == "panel"
    assert host.messages == ["Archive test passed for: backup.zip"]


def test_file_panel_status_message_is_announced(qtbot, tmp_path):
    from atbcmder.ui.file_panel import FilePanel
    panel = FilePanel(str(tmp_path))
    qtbot.addWidget(panel)
    with patch.object(in_window_feedback, "announce") as announce:
        panel.show_status_message("Files: 2, Dirs: 0", 1000)
    announce.assert_called_once()
    assert announce.call_args.args[1] == "Files: 2, Dirs: 0"


def test_announce_is_safe_without_accessibility():
    in_window_feedback.announce(None, "x")
    in_window_feedback.announce(QWidget(), "")


def test_no_information_alerts_left_where_results_moved():
    """Results named in #455 no longer stop the user with an information box."""
    from pathlib import Path
    src = Path(in_window_feedback.__file__).resolve().parent
    moved = {
        "main_window_config_commands.py": 0, "main_window_network.py": 0, "main_window_app_commands.py": 0,
        "sync_dirs_dlg.py": 0, "checksum_dlg.py": 0, "multi_rename.py": 0, "archive_dlg.py": 0,
        "split_link_dlg.py": 0, "connection_manager_dialog.py": 0, "network_connection_dialog.py": 0,
        "main_window_file_commands.py": 0, "main_window.py": 0,
    }
    for name, expected in moved.items():
        assert (src / name).read_text(encoding="utf-8").count("QMessageBox.information") == expected, name


def test_banner_sits_above_bottom_button_box(qtbot):
    from PySide6.QtCore import QPoint
    from PySide6.QtWidgets import QDialogButtonBox

    dlg = QDialog()
    qtbot.addWidget(dlg)
    dlg.resize(480, 320)
    layout = QVBoxLayout(dlg)
    layout.addStretch(1)
    button_box = QDialogButtonBox(
        QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel,
        dlg,
    )
    layout.addWidget(button_box)
    dlg.show()
    qtbot.waitExposed(dlg)

    assert notify_in_window(dlg, "Connection successful ✓") == "banner"
    banner = dlg.findChild(FeedbackBanner)
    assert banner is not None and banner.isVisible()
    box_top = button_box.mapTo(dlg, QPoint(0, 0)).y()
    assert banner.geometry().bottom() < box_top
