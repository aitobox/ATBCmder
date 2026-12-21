"""
Tests that MainWindow registers a live-reload subscriber for i18n.
"""
from __future__ import annotations

from atbcmder.core import i18n


def test_main_window_registers_retranslate_subscriber(qapp):
    from atbcmder.ui.main_window import MainWindow

    # Snapshot the active subscriber count *before* construction.
    before = len(i18n._subscribers)
    window = MainWindow()
    try:
        after = len(i18n._subscribers)
        # Construction must have added exactly one new subscriber.
        assert after - before == 1
        # The MainWindow keeps an unsubscribe handle on `_i18n_unsub`.
        assert callable(getattr(window, "_i18n_unsub", None))
        # Switching language must not crash; subscriber is invoked.
        i18n.setup(language="en")
        i18n.change_language("fr")
        # Switch back to en so other tests are not affected.
        i18n.change_language("en")
    finally:
        # Drop the subscriber to keep the global list clean for later tests.
        window._i18n_unsub()
        window.setParent(None)
        import shiboken6

        if shiboken6.isValid(window):
            shiboken6.delete(window)
        qapp.processEvents()


def test_main_window_toolbar_exists_and_toggles(qapp):
    from atbcmder.ui.main_window import MainWindow
    window = MainWindow()
    window.show()
    try:
        assert window.main_toolbar is not None
        assert window.main_toolbar.objectName() == "MainToolBar"
        assert window.main_toolbar.isVisible() is True
        
        # Verify it has loaded actions (default items)
        actions = window.main_toolbar.actions()
        assert len(actions) > 0

        # Test toggling
        window.cmd_VisButtonbar(False)
        assert window.main_toolbar.isVisible() is False
        assert window._cfg.get("ui", "toolbar_visible") is False
        
        window.cmd_VisButtonbar(True)
        assert window.main_toolbar.isVisible() is True
        assert window._cfg.get("ui", "toolbar_visible") is True
    finally:
        window.hide()
        window.setParent(None)
        import shiboken6
        if shiboken6.isValid(window):
            shiboken6.delete(window)
        qapp.processEvents()


def test_main_window_toolbar_features(qapp):
    from atbcmder.ui.main_window import MainWindow
    from atbcmder.core.toolbar_manager import ToolbarItem
    from PySide6.QtWidgets import QSizePolicy

    window = MainWindow()
    try:
        tb = window.toolbar_mgr.get_toolbar("main")
        assert tb is not None
        
        tb.items = [
            ToolbarItem(item_type="button", command_id="cm_Copy", icon_name="edit-copy"),
            ToolbarItem(item_type="spacer"),
            ToolbarItem(item_type="separator"),
            # item with None command_id (should be skipped)
            ToolbarItem(item_type="button", command_id=None, icon_name="no-cmd"),
            # item with empty command_id (should fallback description to "")
            ToolbarItem(item_type="button", command_id="", icon_name="empty-cmd"),
        ]
        
        window.populate_toolbar()
        
        actions = [
            a for a in window.main_toolbar.actions()
            if not a.property("toolbar_aux")
        ]
        # 1. button cm_Copy
        # 2. spacer widget
        # 3. separator
        # 4. button None (skipped)
        # 5. button "" (empty description)
        assert len(actions) == 4
        
        # Test spacer properties
        spacer_widget = window.main_toolbar.widgetForAction(actions[1])
        assert spacer_widget is not None
        assert spacer_widget.sizePolicy().horizontalPolicy() == QSizePolicy.Policy.Expanding
        
        # Test cm_Copy action tooltip & status tip
        act_copy = actions[0]
        assert act_copy.toolTip() != ""
        assert act_copy.statusTip() != ""
        
        # Test empty command_id fallback description & tips
        act_empty = actions[3]
        assert act_empty.toolTip() == ""
        assert act_empty.statusTip() == ""

        # Test command aliases for cm_MkDir and cm_FileSearch
        mock_called = {}
        window.cmd_MakeDir = lambda: mock_called.update({"MakeDir": True})
        window.cmd_Search = lambda: mock_called.update({"Search": True})
        
        window.command_registry.execute("cm_MkDir")
        window.command_registry.execute("cm_FileSearch")
        assert mock_called.get("MakeDir") is True
        assert mock_called.get("Search") is True

        # Test translation reloading clears and rebuilds
        window.retranslate_ui()
        actions_after = [
            a for a in window.main_toolbar.actions()
            if not a.property("toolbar_aux")
        ]
        assert len(actions_after) == 4
        
    finally:
        window.setParent(None)
        import shiboken6
        if shiboken6.isValid(window):
            shiboken6.delete(window)
        qapp.processEvents()


def test_trash_unavailable_dialog(qtbot):
    from atbcmder.ui.main_window import TrashUnavailableDialog
    dlg = TrashUnavailableDialog("/path/to/test.txt", "No trash on volume")
    qtbot.add_widget(dlg)
    assert dlg.checkbox_apply_all is not None
    assert dlg.checkbox_apply_all.text() != ""
    assert dlg.btn_delete is not None
    
    dlg.checkbox_apply_all.setChecked(True)
    dlg._on_accept()
    assert dlg.resolution == "delete"
    assert dlg.apply_to_all is True


def test_main_window_fkeys_dynamic_retranslation(qapp, qtbot, monkeypatch, tmp_path):
    """Test that bottom function key labels (F3-F10) dynamically switch when changing language."""
    from atbcmder.ui.main_window import MainWindow
    from atbcmder.ui.options.options_dialog import OptionsDialog
    from atbcmder.core.session_manager import SessionManager

    monkeypatch.setattr(SessionManager, "SESSION_FILE", tmp_path / "session.xml")

    # Start with Chinese locale
    i18n.setup(language="zh_CN")
    window = MainWindow()
    # Translation assertions require enough room for the full Russian labels.
    # Compact labels in narrow windows have separate layout coverage.
    window.resize(2000, 800)
    window.show()
    qtbot.waitUntil(window.isVisible)
    try:
        # 1. Initial zh_CN labels
        texts_zh = [btn.text() for _, btn in window._fkey_buttons]
        assert "F3 查看" in texts_zh
        assert "F4 编辑" in texts_zh
        assert "F5 复制" in texts_zh
        assert "F6 移动" in texts_zh
        assert "F7 新建文件夹" in texts_zh
        assert "F8 删除" in texts_zh
        assert "F9 刷新" in texts_zh
        assert "F10 退出" in texts_zh

        # 2. Dynamic live reload to English
        i18n.change_language("en")
        texts_en = [btn.text() for _, btn in window._fkey_buttons]
        assert "F3 View" in texts_en
        assert "F4 Edit" in texts_en
        assert "F5 Copy" in texts_en
        assert "F6 Move" in texts_en
        assert "F7 New Folder" in texts_en
        assert "F8 Delete" in texts_en
        assert "F9 Refresh" in texts_en
        assert "F10 Exit" in texts_en

        # 3. Dynamic live reload to Russian
        i18n.change_language("ru")
        texts_ru = [btn.text() for _, btn in window._fkey_buttons]
        assert "F3 Посмотреть" in texts_ru
        assert "F5 Копировать" in texts_ru
        assert "F10 Выход" in texts_ru

        # 4. Language switch through OptionsDialog
        dlg = OptionsDialog(window)
        try:
            lang_pages = [p for p in dlg._pages if getattr(p, "page_title", "") == "Language"]
            assert len(lang_pages) == 1
            lang_page = lang_pages[0]
            idx_zh = lang_page._lang_combo.findData("zh_CN")
            assert idx_zh >= 0
            lang_page._lang_combo.setCurrentIndex(idx_zh)
            dlg._on_apply()

            texts_zh_applied = [btn.text() for _, btn in window._fkey_buttons]
            assert "F3 查看" in texts_zh_applied
            assert "F5 复制" in texts_zh_applied
        finally:
            dlg.setParent(None)
            import shiboken6
            if shiboken6.isValid(dlg):
                shiboken6.delete(dlg)

    finally:
        i18n.change_language("en")
        window._i18n_unsub()
        window.setParent(None)
        import shiboken6
        if shiboken6.isValid(window):
            shiboken6.delete(window)
        qapp.processEvents()


def test_menu_actions_tooltips_and_visibility(qapp):
    """Verify that menu actions have tooltips and statusTips populated and menus have tooltips enabled."""
    from atbcmder.ui.main_window import MainWindow

    i18n.change_language("zh_CN")
    window = MainWindow()
    try:
        # Check that top-level menus have toolTipsVisible set
        assert window.tools_menu.toolTipsVisible() is True

        # Check that registered commands in _cmd_actions have toolTip and statusTip
        search_actions = window._cmd_actions.get("cm_Search", [])
        assert len(search_actions) > 0
        search_act = search_actions[0]
        assert "搜索" in search_act.toolTip()
        assert len(search_act.statusTip()) > 0
    finally:
        i18n.change_language("en")
        window._i18n_unsub()
        window.setParent(None)
        import shiboken6
        if shiboken6.isValid(window):
            shiboken6.delete(window)
        qapp.processEvents()


def test_cmd_help_index_shortcuts(qapp, monkeypatch):
    """Verify that cmd_HelpIndex displays macOS native shortcuts on darwin and standard shortcuts on other platforms."""
    import sys
    from PySide6.QtWidgets import QDialog, QTextBrowser
    from atbcmder.ui.main_window import MainWindow

    monkeypatch.setattr(QDialog, "exec", lambda self: None)

    window = MainWindow()
    try:
        # 1. On macOS in zh_CN
        i18n.change_language("zh_CN")
        monkeypatch.setattr(sys, "platform", "darwin")
        window.cmd_HelpIndex()
        dlg = getattr(window, "_last_help_dialog", None)
        assert dlg is not None
        browser = dlg.findChild(QTextBrowser)
        assert browser is not None
        html_mac = browser.toHtml()
        assert "⌘R (刷新)" in html_mac
        assert "⌘T (新建标签页)" in html_mac
        assert "⌘W (关闭标签页)" in html_mac
        assert "⌃Tab (下一标签页)" in html_mac
        assert "⌘A" in html_mac
        assert "⌥F5" in html_mac
        assert "⌥F9" in html_mac
        assert "⌘M" in html_mac
        assert "⌥↩" in html_mac
        assert "⌘," in html_mac

        # 2. On non-macOS (win32) in zh_CN
        monkeypatch.setattr(sys, "platform", "win32")
        window.cmd_HelpIndex()
        dlg_win = getattr(window, "_last_help_dialog", None)
        browser_win = dlg_win.findChild(QTextBrowser)
        html_win = browser_win.toHtml()
        assert "Ctrl+R (刷新)" in html_win
        assert "Ctrl+T (新建标签页)" in html_win
        assert "Ctrl+W (关闭标签页)" in html_win
        assert "Ctrl+Tab (下一标签页)" in html_win
        assert "Ctrl+A" in html_win
        assert "Alt+F5" in html_win
        assert "Alt+F9" in html_win
        assert "Ctrl+M" in html_win

        # 3. On macOS in English
        i18n.change_language("en")
        monkeypatch.setattr(sys, "platform", "darwin")
        window.cmd_HelpIndex()
        dlg_en = getattr(window, "_last_help_dialog", None)
        browser_en = dlg_en.findChild(QTextBrowser)
        html_en = browser_en.toHtml()
        assert "⌘R (refresh)" in html_en
        assert "⌘T (new tab)" in html_en
        assert "⌘W (close tab)" in html_en
        assert "⌃Tab (next tab)" in html_en
        assert "⌘A (all)" in html_en
        assert "⌥F5 (pack)" in html_en
        assert "⌥F9 (extract)" in html_en
        assert "⌘M (multi-rename)" in html_en
        assert "⌥↩ (properties)" in html_en
        assert "⌘, (Preferences)" in html_en
    finally:
        i18n.change_language("en")
        window._i18n_unsub()
        window.setParent(None)
        import shiboken6
        if shiboken6.isValid(window):
            shiboken6.delete(window)
        qapp.processEvents()


def test_show_sandbox_fda_notice_i18n():
    """Verify that show_sandbox_fda_notice references Configuration and translates to 配置 in zh_CN."""
    from unittest.mock import MagicMock
    from atbcmder.ui.main_window import MainWindow

    try:
        i18n.setup(language="zh_CN")
        window = MagicMock(spec=MainWindow)
        panel = MagicMock()
        window.active_panel = panel

        MainWindow.show_sandbox_fda_notice(window)
        panel.show_status_message.assert_called_once()
        msg_zh = panel.show_status_message.call_args[0][0]
        assert "配置 → 授予完全磁盘访问权限…" in msg_zh
        assert "工具" not in msg_zh

        i18n.setup(language="en")
        panel.reset_mock()
        MainWindow.show_sandbox_fda_notice(window)
        panel.show_status_message.assert_called_once()
        msg_en = panel.show_status_message.call_args[0][0]
        assert "Configuration → Grant Filesystem Access…" in msg_en
        assert "Tools" not in msg_en
    finally:
        i18n.setup(language="en")


def test_file_menu_view_and_homograph_translations(qapp):
    """Verify File -> View is '查看' in zh_CN while Editor's View menu stays '视图', plus key audit fixes."""
    from atbcmder.ui.main_window import MainWindow

    i18n.change_language("zh_CN")
    window = MainWindow()
    try:
        view_actions = window._cmd_actions.get("cm_View", [])
        assert view_actions
        assert view_actions[0].text() == "查看"
        assert i18n.tr("View") == "视图"
        assert i18n.ptr("action", "View") == "查看"
        assert i18n.ptr("action", "Share") == "共享"
        assert i18n.tr("Share") == "占比"
        assert i18n.ptr("media_track", "Active") == "当前启用"
        assert i18n.tr("Active") == "前台活跃"
        assert i18n.ptr("email_header", "To:") == "收件人："
        assert i18n.tr("To:") == "目标："
        assert i18n.tr("Copy Name") == "复制名称"
        assert i18n.tr("Copy Size (%s)") == "复制大小 (%s)"
        assert i18n.tr("Packed") == "压缩后大小"
        assert i18n.tr("Saved %0.1f%%") == "节省空间 %0.1f%%"
        assert i18n.tr("Folders first") == "文件夹优先"
        assert i18n.tr("Start/shutdown") == "启动/退出"
        assert i18n.tr("Path relative to:") == "路径相对于:"
        assert i18n.tr("✕ Delete") == "✕ 删除"
        assert i18n.ntr("error", "errors", 2) == "错误"
        assert i18n.ptr("unknown_ctx", "View") == "视图"

        i18n.change_language("zh_TW")
        assert i18n.ptr("action", "View") == "檢視"
        assert i18n.ptr("action", "Share") == "分享"
        assert i18n.ptr("media_track", "Active") == "目前啟用"
        assert i18n.ptr("email_header", "To:") == "收件人："
        assert i18n.tr("Interactive &Tutorial...") == "互動式教學(&T)..."
        assert i18n.tr("Release &Notes") == "版本說明(&N)"
        assert i18n.ntr("error", "errors", 2) == "錯誤"
    finally:
        i18n.change_language("en")
        window._i18n_unsub()
        window.setParent(None)
        import shiboken6

        if shiboken6.isValid(window):
            shiboken6.delete(window)
        qapp.processEvents()




