"""Unit tests for F3 Viewer and F4 Editor internationalization (i18n) and dynamic language switching."""
from __future__ import annotations

import os
import sys
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from atbcmder.core.i18n import change_language, tr
from atbcmder.ui.universal_viewer.search_bar import ViewerSearchBar
from atbcmder.ui.universal_viewer.status_bar import ViewerStatusBar
from atbcmder.ui.universal_viewer.dialog import UniversalViewerDialog
from atbcmder.ui.universal_viewer.spreadsheet_panel import SpreadsheetPanel
from atbcmder.ui.editor.code_editor import CodeEditorWidget
from atbcmder.ui.editor.replace_bar import EditorReplaceBar
from atbcmder.ui.editor.status_bar import EditorStatusBar
from atbcmder.ui.editor.window import EditorWindow


def test_viewer_search_bar_i18n(qtbot):
    try:
        change_language("en")
        search_bar = ViewerSearchBar()
        qtbot.addWidget(search_bar)

        assert search_bar.search_input.placeholderText() == "Search..."
        assert search_bar.case_checkbox.text() == "Match Case"
        assert search_bar.whole_word_checkbox.text() == "Whole Word"
        assert search_bar.regex_checkbox.text() == "Regex"

        # Switch to Chinese (zh_CN)
        change_language("zh_CN")
        search_bar.retranslate_ui()

        assert search_bar.search_input.placeholderText() == "搜索..."
        assert search_bar.case_checkbox.text() == "区分大小写"
        assert search_bar.whole_word_checkbox.text() == "全字匹配"
        assert search_bar.regex_checkbox.text() == "正则表达式"
        # Icon-only navigation buttons carry translated tooltips / accessible names.
        assert search_bar.prev_button.toolTip() == tr("Previous match (Shift+F3)")
        assert search_bar.next_button.accessibleName() == tr("Next match (F3)")
        assert search_bar.prev_button.toolTip() != "Previous match (Shift+F3)"
    finally:
        change_language("en")


def test_viewer_status_bar_i18n(qtbot):
    try:
        change_language("en")
        bar = ViewerStatusBar()
        qtbot.addWidget(bar)

        bar.update_position(10, 5, 100)
        assert "Ln 10/100, Col 5" in bar.pos_label.text()

        # Switch to Chinese (zh_CN)
        change_language("zh_CN")
        bar.retranslate_ui()

        assert "第 10/100 行, 第 5 列" in bar.pos_label.text()
        assert bar.pos_label.toolTip() == "光标所在行与列位置"
        assert bar.sel_label.toolTip() == "已选字符数与字节大小"
        assert bar.encoding_btn.toolTip() == "文件字符编码 (点击更改)"

        # Check menu action translation
        auto_detect_act = next(
            (a for a in bar.encoding_menu.actions() if a.data() == "Auto-detect"), None
        )
        assert auto_detect_act is not None
        assert auto_detect_act.text() == "自动检测"
    finally:
        change_language("en")


def test_editor_replace_bar_i18n(qtbot):
    try:
        change_language("en")
        replace_bar = EditorReplaceBar()
        qtbot.addWidget(replace_bar)

        assert replace_bar.search_input.placeholderText() == "Find..."
        assert replace_bar.replace_input.placeholderText() == "Replace with..."
        assert replace_bar.replace_btn.text() == "Replace"
        assert replace_bar.replace_all_btn.text() == "Replace All"

        # Switch to Chinese (zh_CN)
        change_language("zh_CN")
        replace_bar.retranslate_ui()

        assert replace_bar.search_input.placeholderText() == "查找..."
        assert replace_bar.replace_input.placeholderText() == "替换为..."
        assert replace_bar.replace_btn.text() == "替换"
        assert replace_bar.replace_all_btn.text() == "全部替换"
        assert replace_bar.case_checkbox.text() == "区分大小写"
        assert replace_bar.whole_word_checkbox.text() == "全字匹配"
        assert replace_bar.regex_checkbox.text() == "正则表达式"
        assert replace_bar.in_selection_checkbox.text() == "仅选区内"
    finally:
        change_language("en")


def test_editor_status_bar_i18n(qtbot):
    try:
        change_language("en")
        bar = EditorStatusBar()
        qtbot.addWidget(bar)

        bar.update_position(8, 12, 50)
        assert "Ln 8/50, Col 12" in bar.pos_label.text()
        bar.set_dirty(True)
        assert bar.dirty_label.text() == "● Modified"

        # Switch to Chinese (zh_CN)
        change_language("zh_CN")
        bar.retranslate_ui()

        assert "第 8/50 行, 第 12 列" in bar.pos_label.text()
        assert bar.dirty_label.text() == "● 已修改"
        assert bar.dirty_label.toolTip() == "文件有未保存的更改"
        assert bar.encoding_btn.toolTip() == "字符编码 (点击重新打开或以此编码保存)"
        assert bar.eol_btn.toolTip() == "换行符格式 (点击更改)"

        # Check submenus
        assert bar._reload_menu.title() == "以指定编码重新打开"
        assert bar._save_menu.title() == "以指定编码保存"
        bar.set_read_only(True)
        bar.retranslate_ui()
        assert bar.readonly_label.text() == "只读"
        assert "空格" in bar.indent_btn.text()
        assert "纯文本" in bar.language_btn.text()
    finally:
        change_language("en")


def test_editor_window_dynamic_i18n(tmp_path, qtbot):
    try:
        change_language("en")
        f = tmp_path / "sample.py"
        f.write_text("print('hello')", encoding="utf-8")

        win = EditorWindow(str(f))
        qtbot.addWidget(win)
        win.show()

        assert "Edit - sample.py" in win.windowTitle()
        assert win._menu_file.title() == "File"
        assert win._menu_edit.title() == "Edit"
        assert win._menu_search.title() == "Search"
        assert win._menu_view.title() == "View"
        assert win._menu_help.title() == "Help"
        assert win._action_save.text() == "&Save"

        # Switch language dynamically
        change_language("zh_CN")

        assert "编辑 - sample.py" in win.windowTitle()
        assert win._menu_file.title() == "文件"
        assert win._menu_edit.title() == "编辑"
        assert win._menu_search.title() == "搜索"
        assert win._menu_view.title() == "视图"
        assert win._menu_help.title() == "帮助"
        assert win._action_save.text() == "保存(&S)"
        assert win._action_find.text() == "查找(&F)..."
        assert win._action_replace.text() == "替换(&R)..."
        assert win._action_wrap.text() == "自动换行(&W)"
        assert win._action_line_nums.text() == "行号(&L)"
        assert win._action_show_whitespace.text() == "显示空白符与换行符(&W)"
        assert win._action_diff_unsaved.text() == "对比未保存更改(&D)..."
        assert win._action_read_only.text() == "只读模式(&O)"
        assert win._action_duplicate_line.text() == "复制当前行(&D)"
        assert win._action_toggle_comment.text() == "切换注释(&C)"

        win.external_change_banner.show_modified()
        assert win.external_change_banner.reload_btn.text() == "重新加载"
        assert win.external_change_banner.diff_btn.text() == "对比差异"

        win.close()
    finally:
        change_language("en")


def test_universal_viewer_dialog_dynamic_i18n(tmp_path, qtbot):
    try:
        change_language("en")
        f = tmp_path / "view.txt"
        f.write_text("viewer text content", encoding="utf-8")

        dlg = UniversalViewerDialog(str(f))
        qtbot.addWidget(dlg)
        dlg.show()

        assert "View - view.txt" in dlg.windowTitle()
        assert dlg._action_text_mode.text() == "Text (1)"
        assert dlg._action_hex_mode.text() == "Hex (2)"
        if sys.platform == "darwin":
            assert dlg._action_wrap.text() == "Wrap (⌥W)"
            assert dlg._action_line_nums.text() == "Line Numbers (⌥L)"
            assert dlg._action_search.text() == "Search (⌘F)"
            assert dlg._action_goto_line.text() == "Go to Line (⌘G)"
            assert dlg._action_open_system.text() == "Open in System (⌘O)"
        else:
            assert dlg._action_wrap.text() == "Wrap (Alt+W)"
            assert dlg._action_line_nums.text() == "Line Numbers (Alt+L)"
            assert dlg._action_search.text() == "Search (Ctrl+F)"
            assert dlg._action_goto_line.text() == "Go to Line (Ctrl+G)"
            assert dlg._action_open_system.text() == "Open in System (Ctrl+O)"

        # Switch language dynamically
        change_language("zh_CN")

        assert "查看 - view.txt" in dlg.windowTitle()
        assert dlg._action_text_mode.text() == "文本 (1)"
        assert dlg._action_hex_mode.text() == "十六进制 (2)"
        if sys.platform == "darwin":
            assert dlg._action_wrap.text() == "换行 (⌥W)"
            assert dlg._action_line_nums.text() == "行号 (⌥L)"
            assert dlg._action_search.text() == "搜索 (⌘F)"
            assert dlg._action_goto_line.text() == "跳转到行 (⌘G)"
            assert dlg._action_open_system.text() == "在系统中打开 (⌘O)"
        else:
            assert dlg._action_wrap.text() == "换行 (Alt+W)"
            assert dlg._action_line_nums.text() == "行号 (Alt+L)"
            assert dlg._action_search.text() == "搜索 (Ctrl+F)"
            assert dlg._action_goto_line.text() == "跳转到行 (Ctrl+G)"
            assert "在系统中打开" in dlg._action_open_system.text()
        assert dlg._action_tail.text() == "实时监听 (F5)"

        dlg.close()
    finally:
        change_language("en")


def test_spreadsheet_viewer_cell_i18n(tmp_path, qtbot):
    try:
        change_language("en")
        csv_file = tmp_path / "test.csv"
        csv_file.write_text("ID,Name,Score\n1,Alice,95\n2,Bob,88\n", encoding="utf-8")

        panel = SpreadsheetPanel()
        qtbot.addWidget(panel)
        panel.load(str(csv_file))

        # Select first cell (0, 0)
        idx = panel.table_view.model().index(0, 0)
        panel.table_view.setCurrentIndex(idx)
        status_text = panel.status_label.text()
        assert "Cell A1" in status_text
        assert "rows" in status_text

        # Switch to Chinese (zh_CN)
        change_language("zh_CN")
        panel.retranslate_ui()
        status_cn = panel.status_label.text()
        assert "单元格 A1" in status_cn
        assert "细胞" not in status_cn

        # Switch to Traditional Chinese (zh_TW)
        change_language("zh_TW")
        panel.retranslate_ui()
        status_tw = panel.status_label.text()
        assert "儲存格 A1" in status_tw
        assert "細胞" not in status_tw
        assert "细胞" not in status_tw

        panel.cleanup()
    finally:
        change_language("en")


def test_technical_terminology_translations():
    try:
        # 1. Simplified Chinese (zh_CN)
        change_language("zh_CN")
        assert tr("Cell %s%s") == "单元格 %s%s"
        assert "细胞" not in tr("Cell %s%s")
        assert tr("Copy Key") == "复制键名"
        assert "钥匙" not in tr("Copy Key")
        assert tr("No Table Selected") == "未选择数据表"
        assert "桌子" not in tr("No Table Selected")
        assert tr("Property") == "属性"
        assert "财产" not in tr("Property")
        assert tr("Cannot modify right file: read-only protection active") == "无法修改右侧文件：只读保护已激活"
        assert "正确的文件" not in tr("Cannot modify right file: read-only protection active")
        assert tr("%d cells (%d code, %d markdown)") == "%d 个单元格（%d 个代码，%d 个 Markdown）"
        assert "降价" not in tr("%d cells (%d code, %d markdown)")
        assert tr("Font does not contain any valid family names.") == "字体不包含任何有效的字体名称。"
        assert "姓氏" not in tr("Font does not contain any valid family names.")
        assert tr("iCloud Drive") == "iCloud 云盘"

        # 2. Traditional Chinese (zh_TW)
        change_language("zh_TW")
        assert tr("Cell %s%s") == "儲存格 %s%s"
        assert "細胞" not in tr("Cell %s%s")
        assert tr("Copy Cell Value") == "複製儲存格值"
        assert tr("Copy Key") == "複製鍵名"
        assert "鑰匙" not in tr("Copy Key")
        assert tr("No Table Selected") == "未選擇資料表"
        assert "桌子" not in tr("No Table Selected")
        assert tr("Property") == "屬性"
        assert "財產" not in tr("Property")
        assert tr("Cannot modify right file: read-only protection active") == "無法修改右側檔案：唯讀保護已啟用"
        assert "正確" not in tr("Cannot modify right file: read-only protection active")
        assert tr("%d cells (%d code, %d markdown)") == "%d 個儲存格（%d 個程式碼，%d 個 Markdown）"
        assert "降價" not in tr("%d cells (%d code, %d markdown)")
        assert tr("Font does not contain any valid family names.") == "字型不包含任何有效的字型名稱。"
        assert "姓氏" not in tr("Font does not contain any valid family names.")
        assert tr("iCloud Drive") == "iCloud 雲端硬碟"
        assert tr("Drive and Volume Selector") == "磁碟與磁碟區選擇器"
        assert "音量" not in tr("Drive and Volume Selector")
    finally:
        change_language("en")

