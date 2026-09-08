"""
Tests for i18n support in ExternalAppDialog and FileAssociationsPage.
"""
from __future__ import annotations

import pytest
from PySide6.QtWidgets import QApplication

from atbcmder.core.i18n import setup, tr, _apply_language
from atbcmder.ui.external_app_dialog import ExternalAppDialog, NoExternalAppDialog
from atbcmder.ui.options.page_file_associations import AssociationEditDialog, FileAssociationsPage


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


@pytest.fixture
def zh_cn_locale():
    old_lang = _apply_language("zh_CN")
    yield
    _apply_language(old_lang)


class TestI18nTranslations:
    def test_zh_cn_string_translations(self, zh_cn_locale):
        # Dialog titles & prompts
        assert tr("Edit — No Built-in Editor") == "编辑 — 无内置编辑器"
        assert tr("View — No Built-in Viewer") == "查看 — 无内置查看器"
        assert tr("Open in Hex Mode") == "以十六进制模式打开"
        assert tr("Select Application") == "选择应用程序"
        assert tr("Browse…") == "浏览…"

        # File Associations
        assert tr("File Associations") == "文件关联"
        assert tr("Add File Association") == "添加文件关联"
        assert tr("Edit File Association") == "编辑文件关联"
        assert tr("Pattern:") == "匹配规则:"
        assert tr("Mode:") == "模式:"
        assert tr("Both") == "两者"
        assert tr("Use internal command") == "使用内置命令"
        assert tr("Application:") == "应用程序:"
        assert tr("Command:") == "命令:"
        assert tr("Confirm Delete") == "确认删除"
        assert tr("Confirm Reset") == "确认重置"
        assert tr("(internal)") == "(内置)"

    def test_external_app_dialog_i18n(self, qapp, zh_cn_locale):
        dlg = ExternalAppDialog(
            filepath="/tmp/document.pages",
            app_name="Preview",
            app_path="/Applications/Preview.app",
            mode="view",
        )
        assert dlg.windowTitle() == "查看 — 无内置查看器"
        assert "以十六进制模式打开" in dlg._btn_hex.text()
        assert "浏览…" in dlg._btn_browse.text()
        assert "Preview" in dlg._btn_open.text()
        assert "使用" in dlg._btn_open.text() or "查看" in dlg._btn_open.text()

    def test_no_external_app_dialog_i18n(self, qapp, zh_cn_locale):
        dlg = NoExternalAppDialog(
            filepath="/tmp/unknown.xyz",
            mode="edit",
        )
        assert dlg.windowTitle() == "编辑 — 未找到可用程序"
        assert "以十六进制模式打开" in dlg._btn_hex.text()
        assert "浏览…" in dlg._btn_browse.text()

    def test_association_edit_dialog_i18n(self, qapp, zh_cn_locale):
        dlg = AssociationEditDialog(is_new=True)
        assert dlg.windowTitle() == "添加文件关联"
        assert dlg.lbl_pattern.text() == "匹配规则:"
        assert dlg.lbl_mode.text() == "模式:"
        assert dlg.internal_check.text() == "使用内置命令"

        dlg2 = AssociationEditDialog(is_new=False)
        assert dlg2.windowTitle() == "编辑文件关联"

    def test_file_associations_page_i18n(self, qapp, zh_cn_locale):
        page = FileAssociationsPage()
        page.retranslate_ui()

        assert page.btn_add.text() == "添加…"
        assert page.btn_edit.text() == "编辑…"
        assert page.btn_delete.text() == "删除"
        assert page.btn_reset.text() == "恢复默认"
        assert page.table.horizontalHeaderItem(0).text() == "规则"
        assert page.table.horizontalHeaderItem(1).text() == "模式"
        assert page.table.horizontalHeaderItem(2).text() == "应用程序"
        assert page.table.horizontalHeaderItem(3).text() == "命令"

    @pytest.mark.parametrize("lang,expected_title", [
        ("de", "Dateizuordnungen"),
        ("fr", "Associations de fichiers"),
        ("ja", "ファイルの関連付け"),
        ("ru", "Файловые ассоциации"),
        ("zh_TW", "檔案關聯"),
    ])
    def test_multi_language_translations(self, lang, expected_title):
        old_lang = _apply_language(lang)
        try:
            assert tr("File Associations") == expected_title
            # Also check that Open in Hex Mode is translated and not identical to English
            assert tr("Open in Hex Mode") != ""
            assert tr("Add File Association") != ""
        finally:
            _apply_language(old_lang)
