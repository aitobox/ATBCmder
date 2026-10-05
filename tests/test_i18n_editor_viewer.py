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
        assert search_bar.prev_button.text() == "◀ 上一个"
        assert search_bar.next_button.text() == "下一个 ▶"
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
        assert win._menu_file.title() == "&File"
        assert win._menu_edit.title() == "&Edit"
        assert win._menu_search.title() == "&Search"
        assert win._menu_view.title() == "&View"
        assert win._menu_help.title() == "&Help"
        assert win._action_save.text() == "&Save"

        # Switch language dynamically
        change_language("zh_CN")

        assert "编辑 - sample.py" in win.windowTitle()
        assert win._menu_file.title() == "文件(&F)"
        assert win._menu_edit.title() == "编辑(&E)"
        assert win._menu_search.title() == "搜索(&S)"
        assert win._menu_view.title() == "视图(&V)"
        assert win._menu_help.title() == "帮助(&H)"
        assert win._action_save.text() == "保存(&S)"
        assert win._action_find.text() == "查找(&F)..."
        assert win._action_replace.text() == "替换(&R)..."
        assert win._action_wrap.text() == "自动换行(&W)"
        assert win._action_line_nums.text() == "行号(&L)"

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
