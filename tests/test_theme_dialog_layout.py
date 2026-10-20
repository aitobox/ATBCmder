"""Preferences and footer layout grow with the user's content font."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialogButtonBox, QApplication
from atbcmder.core.config import Config
from atbcmder.core.theme_manager import ThemeManager
from atbcmder.ui.main_window import MainWindow
from atbcmder.ui.options.options_dialog import OptionsDialog
from atbcmder.ui.typography import font_for


def test_preferences_form_width_and_data_pages(qtbot):
    dialog = OptionsDialog()
    qtbot.addWidget(dialog)
    assert dialog.general_page.maximumWidth() == 720
    assert dialog.hotkeys_page.maximumWidth() > 720
    assert dialog.general_page.font_spin.maximum() == 32
    assert dialog._button_box.button(QDialogButtonBox.StandardButton.Cancel)


def test_28pt_dialog_and_footer_do_not_clip(qapp, qtbot):
    original = qapp.font()
    Config().set("ui", "font_size", 28)
    qapp.setFont(font_for("body", 28))
    ThemeManager.instance().apply("stylish")
    window = MainWindow()
    qtbot.addWidget(window)
    window.resize(1000, 700)
    window.show()
    qtbot.wait(30)
    try:
        assert window.cmd_edit.height() >= window.cmd_edit.fontMetrics().height() + 6
        assert all(button.height() >= max(28, button.fontMetrics().height() + 6) for _, button in window._fkey_buttons)
        assert window.left_panel.current_view().verticalHeader().defaultSectionSize() >= window.left_panel.current_view().fontMetrics().height() + 6
    finally:
        qapp.setFont(original)
        Config().set("ui", "font_size", 14)


def test_command_line_tab_completion_and_keyboard_exit(qtbot):
    window = MainWindow()
    qtbot.addWidget(window)
    window.show()
    window.activateWindow()
    window.cmd_edit.setFocus()
    requests = []
    window.cmd_edit.shell_tab_requested.connect(lambda: requests.append("tab"))
    qtbot.keyClick(window.cmd_edit, Qt.Key.Key_Tab)
    assert requests == ["tab"]
    qtbot.keyClick(window.cmd_edit, Qt.Key.Key_Backtab)
    assert QApplication.focusWidget() is not window.cmd_edit
