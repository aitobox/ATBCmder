from unittest.mock import MagicMock
from PySide6.QtCore import Qt, QPoint
from PySide6.QtWidgets import QApplication
from atbcmder.core.config import Config
from atbcmder.ui.options.page_general import GeneralPage
from atbcmder.ui.options.page_toolbar import ToolbarOptionsPage
from atbcmder.ui.options.options_dialog import OptionsDialog
from atbcmder.ui.main_window import MainWindow
from atbcmder.core.atbsys.bridge import AtbSysBridge


def test_general_page_status_capsule_checkbox(qtbot):
    cfg = Config()
    cfg.set("ui", "status_widget_visible", True)

    page = GeneralPage()
    qtbot.addWidget(page)

    assert hasattr(page, "show_status_capsule_cb")
    assert page.show_status_capsule_cb.isChecked() is True
    assert page.show_status_capsule_cb.text() != ""

    page.show_status_capsule_cb.setChecked(False)
    page.save_settings()
    assert cfg.get("ui", "status_widget_visible") is False

    page.show_status_capsule_cb.setChecked(True)
    page.save_settings()
    assert cfg.get("ui", "status_widget_visible") is True


def test_toolbar_page_status_capsule_checkbox(qtbot):
    cfg = Config()
    cfg.set("ui", "status_widget_visible", True)

    page = ToolbarOptionsPage()
    qtbot.addWidget(page)

    assert hasattr(page, "show_status_capsule_check")
    assert page.show_status_capsule_check.isChecked() is True
    assert page.show_status_capsule_check.text() != ""

    page.show_status_capsule_check.setChecked(False)
    page.save_settings()
    assert cfg.get("ui", "status_widget_visible") is False

    page.show_status_capsule_check.setChecked(True)
    page.save_settings()
    assert cfg.get("ui", "status_widget_visible") is True


def test_options_dialog_status_capsule_sync(qtbot):
    cfg = Config()
    cfg.set("ui", "status_widget_visible", True)

    dlg = OptionsDialog()
    qtbot.addWidget(dlg)

    assert hasattr(dlg, "general_page")
    assert hasattr(dlg, "toolbar_page")

    # Toggle from General Page -> Toolbar Page updates
    dlg.general_page.show_status_capsule_cb.setChecked(False)
    assert dlg.toolbar_page.show_status_capsule_check.isChecked() is False

    # Toggle from Toolbar Page -> General Page updates
    dlg.toolbar_page.show_status_capsule_check.setChecked(True)
    assert dlg.general_page.show_status_capsule_cb.isChecked() is True


def test_main_window_set_status_widget_visible(qapp, monkeypatch):
    monkeypatch.setattr(AtbSysBridge.instance(), "start_status_watch", MagicMock(return_value=True))

    cfg = Config()
    prev_vis = cfg.get("ui", "status_widget_visible")
    prev_max = cfg.get("window", "maximized")
    cfg.set("ui", "status_widget_visible", True)
    cfg.set("window", "maximized", False)

    win = MainWindow()
    try:
        win.showNormal()
        win.resize(1920, 800)
        win.show()
        qapp.processEvents()

        # Verify default is visible
        assert win.status_bar_widget.isVisible() is True
        assert win._act_show_status_widget.property("toggleShown") is True

        # Hide via set_status_widget_visible
        win.set_status_widget_visible(False)
        qapp.processEvents()
        assert win.status_bar_widget.isVisible() is False
        assert win._act_show_status_widget.property("toggleShown") is False
        assert cfg.get("ui", "status_widget_visible") is False

        # Show via set_status_widget_visible
        win.set_status_widget_visible(True)
        qapp.processEvents()
        assert win.status_bar_widget.isVisible() is True
    finally:
        win.close()
        cfg.set("ui", "status_widget_visible", prev_vis)
        cfg.set("window", "maximized", prev_max)
    assert win._act_show_status_widget.property("toggleShown") is True
    assert Config().get("ui", "status_widget_visible") is True

    win.close()


def test_status_capsule_default_setting():
    from atbcmder.core.config import _DEFAULTS
    assert _DEFAULTS["ui"]["status_widget_visible"] is True
    assert Config().get("ui", "status_widget_visible", default=True) is True


def test_toolbar_custom_context_menu(qapp, monkeypatch):
    from unittest.mock import patch, MagicMock
    monkeypatch.setattr(AtbSysBridge.instance(), "start_status_watch", MagicMock(return_value=True))

    win = MainWindow()
    win.resize(1920, 800)
    win.show()
    qapp.processEvents()

    assert win.main_toolbar.contextMenuPolicy() == Qt.ContextMenuPolicy.CustomContextMenu

    with patch("atbcmder.ui.main_window.QMenu") as mock_menu_cls:
        mock_menu = MagicMock()
        mock_menu_cls.return_value = mock_menu
        win._on_toolbar_context_menu(QPoint(10, 10))
        assert mock_menu.addAction.called
        assert mock_menu.exec.called

    win.close()


def test_status_capsule_options_i18n():
    from atbcmder.core.i18n import change_language, tr

    old_lang = change_language("zh_CN")
    try:
        assert tr("Show system status capsule on toolbar") == "在工具栏显示系统状态胶囊"
        assert tr("Show system status capsule") == "显示系统状态胶囊"
        assert tr("Display compact system resource monitor (CPU, RAM, Network) on the main toolbar") == "在主工具栏显示紧凑的系统资源监视器 (CPU、内存、网络)"

        change_language("zh_TW")
        assert tr("Show system status capsule on toolbar") == "在工具列顯示系統狀態膠囊"
        assert tr("Show system status capsule") == "顯示系統狀態膠囊"
        assert tr("Display compact system resource monitor (CPU, RAM, Network) on the main toolbar") == "在主工具列顯示緊湊的系統資源監視器 (CPU、記憶體、網路)"

        change_language("de")
        assert tr("Show system status capsule on toolbar") == "Systemstatus-Kapsel in der Symbolleiste anzeigen"
        assert tr("Show system status capsule") == "Systemstatus-Kapsel anzeigen"

        change_language("fr")
        assert tr("Show system status capsule on toolbar") == "Afficher la capsule d'état du système dans la barre d'outils"
        assert tr("Show system status capsule") == "Afficher la capsule d'état du système"

        change_language("ja")
        assert tr("Show system status capsule on toolbar") == "ツールバーにシステム状態カプセルを表示"
        assert tr("Show system status capsule") == "システム状態カプセルを表示"

        change_language("ru")
        assert tr("Show system status capsule on toolbar") == "Показывать капсулу состояния системы на панели инструментов"
        assert tr("Show system status capsule") == "Показывать капсулу состояния системы"
    finally:
        change_language(old_lang)
