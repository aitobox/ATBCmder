from unittest.mock import MagicMock
from PySide6.QtWidgets import QApplication
from atbcmder.core.config import Config
from atbcmder.core.i18n import change_language, tr
from atbcmder.ui.options.page_general import GeneralPage
from atbcmder.ui.main_window import MainWindow


def test_general_page_layout_visibility_checkboxes(qtbot):
    cfg = Config()
    cfg.set("ui", "cmdline_visible", True)
    cfg.set("ui", "function_keys_visible", True)

    page = GeneralPage()
    qtbot.addWidget(page)

    assert hasattr(page, "show_cmd_line_cb")
    assert hasattr(page, "show_fkeys_cb")
    assert page.show_cmd_line_cb.isChecked() is True
    assert page.show_fkeys_cb.isChecked() is True

    # Test unchecking and saving
    page.show_cmd_line_cb.setChecked(False)
    page.show_fkeys_cb.setChecked(False)
    page.save_settings()

    assert cfg.get("ui", "cmdline_visible") is False
    assert cfg.get("ui", "function_keys_visible") is False

    # Test checking and saving
    page.show_cmd_line_cb.setChecked(True)
    page.show_fkeys_cb.setChecked(True)
    page.save_settings()

    assert cfg.get("ui", "cmdline_visible") is True
    assert cfg.get("ui", "function_keys_visible") is True


def test_general_page_layout_live_update_to_main_window(qtbot, monkeypatch):
    monkeypatch.setenv("ATB_LICENSE_MOCK", "LICENSED")
    cfg = Config()
    cfg.set("ui", "cmdline_visible", True)
    cfg.set("ui", "function_keys_visible", True)

    qapp = QApplication.instance()
    window = MainWindow()
    qtbot.addWidget(window)
    window.show()
    qapp.processEvents()

    assert not window.cmd_line_widget.isHidden()
    assert not window.fkeys_widget.isHidden()

    page = GeneralPage()
    qtbot.addWidget(page)

    # Turn off both in settings
    page.show_cmd_line_cb.setChecked(False)
    page.show_fkeys_cb.setChecked(False)
    page.save_settings()
    qapp.processEvents()

    assert window.cmd_line_widget.isHidden()
    assert window.fkeys_widget.isHidden()

    # Turn on both in settings
    page.show_cmd_line_cb.setChecked(True)
    page.show_fkeys_cb.setChecked(True)
    page.save_settings()
    qapp.processEvents()

    assert not window.cmd_line_widget.isHidden()
    assert not window.fkeys_widget.isHidden()


def test_main_window_cmd_vis_key_buttons(qtbot, monkeypatch):
    monkeypatch.setenv("ATB_LICENSE_MOCK", "LICENSED")
    qapp = QApplication.instance()
    window = MainWindow()
    qtbot.addWidget(window)
    window.show()
    qapp.processEvents()

    assert not window.fkeys_widget.isHidden()

    # Toggle off
    window.cmd_VisKeyButtons(False)
    qapp.processEvents()
    assert window.fkeys_widget.isHidden()
    assert Config().get("ui", "function_keys_visible") is False

    # Toggle on
    window.cmd_VisKeyButtons(True)
    qapp.processEvents()
    assert not window.fkeys_widget.isHidden()
    assert Config().get("ui", "function_keys_visible") is True


def test_general_layout_i18n_translation(qtbot):
    old_lang = change_language("zh_CN")
    try:
        page = GeneralPage()
        qtbot.addWidget(page)

        assert page.show_cmd_line_cb.text() == "显示命令行"
        assert page.show_fkeys_cb.text() == "显示功能键按钮"
        assert "显示或隐藏底部命令行输入栏" in page.show_cmd_line_cb.toolTip()
        assert "显示或隐藏底部的功能键按钮" in page.show_fkeys_cb.toolTip()
    finally:
        change_language(old_lang)
