"""Tests for options pages and config defaults."""
import pytest
from typing import Any
from atbcmder.core.config import Config
from atbcmder.core.hotlist_config import HotlistConfig



class TestConfigDefaults:
    def test_language_defaults(self):
        cfg = Config()
        assert cfg.get("language", "po_file", default=None) == "auto"

    def test_packer_defaults(self):
        cfg = Config()
        assert cfg.get("packer", "default_format", default=None) == "zip"
        assert cfg.get("packer", "seven_zip_path", default=None) == "7z"

    def test_viewer_defaults(self):
        cfg = Config()
        assert cfg.get("viewer", "wrap_text", default=None) is False
        assert cfg.get("viewer", "tab_size", default=None) == 8
        assert cfg.get("viewer", "max_text_width", default=None) == 1024
        assert cfg.get("viewer", "font_name", default=None) == "Menlo"
        assert cfg.get("viewer", "font_size", default=None) == 14

    def test_editor_defaults(self):
        cfg = Config()
        assert cfg.get("editor", "tab_width", default=None) == 8
        assert cfg.get("editor", "right_edge", default=None) == 80
        assert cfg.get("editor", "block_indent", default=None) == 2
        assert cfg.get("editor", "find_word_at_cursor", default=None) is True
        assert cfg.get("editor", "word_wrap", default=None) is False
        assert cfg.get("editor", "font_name", default=None) == "Menlo"
        assert cfg.get("editor", "font_size", default=None) == 14
        assert cfg.get("editor", "auto_indent", default=None) is True

    def test_hotlist_defaults(self):
        cfg = HotlistConfig()
        assert cfg.get("hotlist", "add_target", default=None) is False
        assert cfg.get("hotlist", "full_expand", default=None) is False
        assert cfg.get("hotlist", "show_path_in_popup", default=None) is False
        assert cfg.get("hotlist", "show_only_valid_env", default=None) is True
        assert cfg.get("hotlist", "insert_position", default=None) == "smart"
        assert cfg.get("hotlist", "filename_style", default=None) == "absolute"
        assert cfg.get("hotlist", "path_relative_to", default=None) == "%COMMANDER_PATH%"

    def test_quick_search_defaults(self):
        cfg = Config()
        assert cfg.get("quick_search", "match_beginning", default=None) is True
        assert cfg.get("quick_search", "match_ending", default=None) is True
        assert cfg.get("quick_search", "case_sensitive", default=None) is False
        assert cfg.get("quick_search", "items", default=None) == "files_and_directories"
        assert cfg.get("quick_search", "diacritics", default=None) is True
        assert cfg.get("quick_filter", "auto_hide", default=None) is True
        assert cfg.get("quick_filter", "save_session", default=None) is False

    def test_plugins_defaults(self):
        cfg = Config()
        assert cfg.get("plugins", "filename_style", default=None) == "absolute"
        assert cfg.get("plugins", "path_relative_to", default=None) == "%COMMANDER_PATH%"
        assert cfg.get("plugins", "auto_tweak", default=None) is False
        assert cfg.get("plugins", "wcx_config_view_mode", default=None) == "by_plugin"
        assert cfg.get("plugins", "dsx_list", default=None) == []
        assert cfg.get("plugins", "wcx_list", default=None) == []
        assert cfg.get("plugins", "wdx_list", default=None) == []
        assert cfg.get("plugins", "wfx_list", default=None) == []
        assert cfg.get("plugins", "wlx_list", default=None) == []

    def test_tabs_defaults(self):
        cfg = Config()
        assert cfg.get("tabs", "always_visible", default=None) is True
        assert cfg.get("tabs", "confirm_close_all", default=None) is True
        assert cfg.get("tabs", "confirm_close_locked", default=None) is True
        assert cfg.get("tabs", "activate_panel_on_click", default=None) is True
        assert cfg.get("tabs", "close_on_doubleclick", default=None) is True
        assert cfg.get("tabs", "reuse_tab_when_possible", default=None) is True
        assert cfg.get("tabs", "show_asterisk_for_locked", default=None) is True
        assert cfg.get("tabs", "limit", default=None) == 32
        assert cfg.get("tabs", "position", default=None) == "top"
        assert cfg.get("tabs", "action_on_double_click", default=None) == "favorite_tabs"

    def test_view_sort_defaults(self):
        cfg = Config()
        assert cfg.get("view", "sort_case_sensitive", default=None) is False
        assert cfg.get("view", "sort_natural", default=None) is False
        assert cfg.get("view", "sort_special", default=None) is False
        assert cfg.get("view", "sort_folder_mode", default=None) == "folders_first"
        assert cfg.get("view", "new_files_position", default=None) == "sorted"
        assert cfg.get("view", "updated_files_position", default=None) == "no_change"
        assert cfg.get("view", "datetime_format_long", default=None) == "%Y-%m-%d %H:%M:%S"
        assert cfg.get("view", "datetime_format_sync", default=None) == "%Y.%m.%d %H:%M:%S"

    def test_external_tools_extended(self):
        cfg = Config()
        assert cfg.get("tools", "viewer_enabled", default=None) is False
        assert cfg.get("tools", "viewer_params", default=None) == ""
        assert cfg.get("tools", "viewer_run_in_terminal", default=None) is False
        assert cfg.get("tools", "editor_enabled", default=None) is False
        assert cfg.get("tools", "editor_params", default=None) == ""
        assert cfg.get("tools", "editor_run_in_terminal", default=None) is False
        assert cfg.get("tools", "differ_enabled", default=None) is False
        assert cfg.get("tools", "differ_params", default=None) == ""
        assert cfg.get("tools", "differ_run_in_terminal", default=None) is False
        assert cfg.get("tools", "terminal", default=None) == ""


class TestBaseOptionsPage:
    def test_creation(self, qtbot):
        from atbcmder.ui.options.base_page import BaseOptionsPage
        page = BaseOptionsPage()
        qtbot.addWidget(page)
        assert page.is_dirty() is False
        assert page.page_title == "Unknown"

    def test_mark_dirty(self, qtbot):
        from atbcmder.ui.options.base_page import BaseOptionsPage
        page = BaseOptionsPage()
        page.mark_dirty()
        assert page.is_dirty() is True
        page.mark_clean()
        assert page.is_dirty() is False


class TestLanguagePage:
    def test_creation(self, qtbot):
        from atbcmder.ui.options.page_language import LanguagePage
        page = LanguagePage()
        qtbot.addWidget(page)
        assert page.page_title == "Language"

    def test_load_settings(self, qtbot):
        from atbcmder.ui.options.page_language import LanguagePage
        page = LanguagePage()
        qtbot.addWidget(page)
        page.load_settings()
        assert page._lang_combo.count() > 0

    def test_save_settings(self, qtbot):
        from atbcmder.ui.options.page_language import LanguagePage
        from atbcmder.core.config import Config
        page = LanguagePage()
        qtbot.addWidget(page)
        page._lang_combo.setCurrentText("zh_CN")
        page.save_settings()
        assert Config().get("language", "po_file") == "zh_CN"
        Config().set("language", "po_file", "en")


class TestPackerPage:
    def test_creation(self, qtbot):
        from atbcmder.ui.options.page_packer import PackerPage
        page = PackerPage()
        qtbot.addWidget(page)
        assert page.page_title == "Packer"

    def test_load_settings(self, qtbot):
        from atbcmder.ui.options.page_packer import PackerPage
        page = PackerPage()
        qtbot.addWidget(page)
        page.load_settings()
        assert page._format_combo.count() > 0

    def test_save_settings(self, qtbot):
        from atbcmder.ui.options.page_packer import PackerPage
        from atbcmder.core.config import Config
        page = PackerPage()
        qtbot.addWidget(page)
        page._sevenzip_edit.setText("/custom/7z")
        page.save_settings()
        assert Config().get("packer", "seven_zip_path") == "/custom/7z"
        Config().set("packer", "seven_zip_path", "7z")


class TestViewerPage:
    def test_creation(self, qtbot):
        from atbcmder.ui.options.page_viewer import ViewerPage
        page = ViewerPage()
        qtbot.addWidget(page)
        assert page.page_title == "Viewer"

    def test_load_save(self, qtbot):
        from atbcmder.ui.options.page_viewer import ViewerPage
        from atbcmder.core.config import Config
        page = ViewerPage()
        qtbot.addWidget(page)
        page.load_settings()
        assert page._wrap_check.isChecked() is False
        page._wrap_check.setChecked(True)
        page.save_settings()
        assert Config().get("viewer", "wrap_text") is True
        Config().set("viewer", "wrap_text", False)

class TestEditorPage:
    def test_creation(self, qtbot):
        from atbcmder.ui.options.page_editor import EditorPage
        page = EditorPage()
        qtbot.addWidget(page)
        assert page.page_title == "Editor"

    def test_load_save(self, qtbot):
        from atbcmder.ui.options.page_editor import EditorPage
        from atbcmder.core.config import Config
        page = EditorPage()
        qtbot.addWidget(page)
        page.load_settings()
        assert page._tab_spin.value() == 8
        page._tab_spin.setValue(4)
        page.save_settings()
        assert Config().get("editor", "tab_width") == 4
        Config().set("editor", "tab_width", 8)


class TestFileAssociationsOptionsPage:
    def test_creation(self, qtbot):
        from atbcmder.ui.options.page_file_associations import FileAssociationsPage
        page = FileAssociationsPage()
        qtbot.addWidget(page)
        assert page.page_title == "File Associations"
        assert page.page_category == "Tools"


class TestHotlistPage:
    def test_creation(self, qtbot):
        from atbcmder.ui.options.page_hotlist import DirectoryHotlistPage
        page = DirectoryHotlistPage()
        qtbot.addWidget(page)
        assert page.page_title == "Directory Hotlist"

    def test_load_save(self, qtbot):
        from atbcmder.ui.options.page_hotlist import DirectoryHotlistPage
        from atbcmder.core.hotlist_config import HotlistConfig
        page = DirectoryHotlistPage()
        qtbot.addWidget(page)
        page.load_settings()

        # Checkboxes
        assert page._add_target_check.isChecked() is False
        page._add_target_check.setChecked(True)

        # Comboboxes - must have non-empty readable text and correct data values
        assert page._insert_combo.count() == 3
        assert [page._insert_combo.itemData(i) for i in range(3)] == ["smart", "top", "bottom"]
        assert all(len(page._insert_combo.itemText(i)) > 0 for i in range(3))
        assert page._insert_combo.currentData() == "smart"

        assert page._filename_combo.count() == 2
        assert [page._filename_combo.itemData(i) for i in range(2)] == ["absolute", "relative"]
        assert all(len(page._filename_combo.itemText(i)) > 0 for i in range(2))
        assert page._filename_combo.currentData() == "absolute"

        # Change combobox values and save
        page._insert_combo.setCurrentIndex(page._insert_combo.findData("bottom"))
        page._filename_combo.setCurrentIndex(page._filename_combo.findData("relative"))

        page.save_settings()
        assert HotlistConfig().get("hotlist", "add_target") is True
        assert HotlistConfig().get("hotlist", "insert_position") == "bottom"
        assert HotlistConfig().get("hotlist", "filename_style") == "relative"

        # Cleanup
        HotlistConfig().set("hotlist", "add_target", False)
        HotlistConfig().set("hotlist", "insert_position", "smart")
        HotlistConfig().set("hotlist", "filename_style", "absolute")

    def test_retranslate_ui(self, qtbot):
        from atbcmder.ui.options.page_hotlist import DirectoryHotlistPage
        from atbcmder.core.i18n import setup
        page = DirectoryHotlistPage()
        qtbot.addWidget(page)

        # In English
        setup(language="en")
        page.retranslate_ui()
        assert page._insert_combo.itemText(0) == "Smart"
        assert page._insert_combo.itemText(1) == "Top"
        assert page._insert_combo.itemText(2) == "Bottom"
        assert page._filename_combo.itemText(0) == "Absolute"
        assert page._filename_combo.itemText(1) == "Relative"

        # In Chinese (zh_CN)
        try:
            setup(language="zh_CN")
            page.retranslate_ui()
            assert page._insert_combo.itemText(0) == "智能判定"
            assert page._insert_combo.itemText(1) == "顶部"
            assert page._insert_combo.itemText(2) == "底部"
            assert page._filename_combo.itemText(0) == "绝对路径"
            assert page._filename_combo.itemText(1) == "相对路径"
        finally:
            setup(language="en")


class TestQuickSearchPage:
    def test_creation(self, qtbot):
        from atbcmder.ui.options.page_quicksearch import QuickSearchPage
        page = QuickSearchPage()
        qtbot.addWidget(page)
        assert page.page_title == "Quick Search/Filter"

    def test_load_save(self, qtbot):
        from atbcmder.ui.options.page_quicksearch import QuickSearchPage
        from atbcmder.core.config import Config
        page = QuickSearchPage()
        qtbot.addWidget(page)
        page.load_settings()
        assert page._case_check.isChecked() is False
        page._case_check.setChecked(True)
        page.save_settings()
        assert Config().get("quick_search", "case_sensitive") is True
        Config().set("quick_search", "case_sensitive", False)

    def test_quicksearch_page_item_and_case_groups(self, qtbot):
        from atbcmder.ui.options.page_quicksearch import QuickSearchPage
        from atbcmder.core.config import Config
        old_items = Config().get("quick_search", "items", default="files_and_directories")
        try:
            page = QuickSearchPage()
            qtbot.addWidget(page)
            assert page._both_radio.isChecked()
            assert page._case_insensitive_radio.isChecked()

            page._files_radio.setChecked(True)
            page.save_settings()
            assert Config().get("quick_search", "items") == "files"
        finally:
            Config().set("quick_search", "items", old_items)


class TestPluginsPage:
    def test_creation(self, qtbot):
        from atbcmder.ui.options.page_plugins import PluginsPage
        page = PluginsPage()
        qtbot.addWidget(page)
        assert page.page_title == "Plugins"

    def test_load_save(self, qtbot):
        from atbcmder.ui.options.page_plugins import PluginsPage
        from atbcmder.core.config import Config
        page = PluginsPage()
        qtbot.addWidget(page)
        page.load_settings()
        assert page._auto_tweak_check.isChecked() is False
        page._auto_tweak_check.setChecked(True)
        page.save_settings()
        assert Config().get("plugins", "auto_tweak") is True
        Config().set("plugins", "auto_tweak", False)


class TestTabsPage:
    def test_creation(self, qtbot):
        from atbcmder.ui.options.page_tabs import TabsPage
        page = TabsPage()
        qtbot.addWidget(page)
        assert page.page_title == "Folder Tabs"

    def test_load_save(self, qtbot):
        from atbcmder.ui.options.page_tabs import TabsPage
        from atbcmder.core.config import Config
        page = TabsPage()
        qtbot.addWidget(page)
        page.load_settings()
        assert page._visible_check.isChecked() is True
        page._visible_check.setChecked(False)
        page.save_settings()
        assert Config().get("tabs", "always_visible") is False
        Config().set("tabs", "always_visible", True)

    def test_open_near_current_check(self, qtbot):
        from atbcmder.ui.options.page_tabs import TabsPage
        from atbcmder.core.config import Config
        Config().set("tabs", "open_new_near_current", True)
        page = TabsPage()
        qtbot.addWidget(page)
        assert page._open_near_current_check.isChecked() is True
        assert page._open_near_current_check.text() != ""
        page._open_near_current_check.setChecked(False)
        page.save_settings()
        assert Config().get("tabs", "open_new_near_current") is False
        Config().set("tabs", "open_new_near_current", True)

    def test_limit_spin(self, qtbot):
        from atbcmder.ui.options.page_tabs import TabsPage
        from atbcmder.core.config import Config
        page = TabsPage()
        qtbot.addWidget(page)
        page._limit_spin.setValue(10)
        page.save_settings()
        assert Config().get("tabs", "limit") == 10
        Config().set("tabs", "limit", 32)

    def test_combos(self, qtbot):
        from atbcmder.ui.options.page_tabs import TabsPage
        from atbcmder.core.config import Config
        page = TabsPage()
        qtbot.addWidget(page)

        # Verify items are populated with non-empty text and correct data
        assert page._position_combo.count() == 2
        assert page._position_combo.itemText(0) != ""
        assert page._position_combo.itemData(0) == "top"
        assert page._position_combo.itemData(1) == "bottom"

        assert page._dblclick_combo.count() == 3
        assert page._dblclick_combo.itemText(0) != ""
        assert page._dblclick_combo.itemData(0) == "favorite_tabs"
        assert page._dblclick_combo.itemData(1) == "close_tab"
        assert page._dblclick_combo.itemData(2) == "do_nothing"

        # Test changing and saving
        page._position_combo.setCurrentIndex(1)  # bottom
        page._dblclick_combo.setCurrentIndex(1)  # close_tab
        page.save_settings()

        assert Config().get("tabs", "position") == "bottom"
        assert Config().get("tabs", "action_on_double_click") == "close_tab"

        # Test reload restores correctly
        page.load_settings()
        assert page._position_combo.currentData() == "bottom"
        assert page._dblclick_combo.currentData() == "close_tab"

        # Restore default
        Config().set("tabs", "position", "top")
        Config().set("tabs", "action_on_double_click", "favorite_tabs")


class TestFileViewPage:
    def test_creation(self, qtbot):
        from atbcmder.ui.options.page_fileview import FileViewPage
        page = FileViewPage()
        qtbot.addWidget(page)
        assert page.page_title == "File Views"

    def test_load_save(self, qtbot):
        from atbcmder.ui.options.page_fileview import FileViewPage
        from atbcmder.core.config import Config
        page = FileViewPage()
        qtbot.addWidget(page)
        page.load_settings()
        assert page._case_check.isChecked() is False
        page._case_check.setChecked(True)
        page.save_settings()
        assert Config().get("view", "sort_case_sensitive") is True
        Config().set("view", "sort_case_sensitive", False)

    def test_date_format(self, qtbot):
        from atbcmder.ui.options.page_fileview import FileViewPage
        from atbcmder.core.config import Config
        page = FileViewPage()
        qtbot.addWidget(page)
        page._datetime_edit.setText("%d/%m/%Y")
        page.save_settings()
        assert Config().get("view", "datetime_format_long") == "%d/%m/%Y"
        Config().set("view", "datetime_format_long", "%Y-%m-%d %H:%M:%S")

    def test_auto_fit_load_save(self, qtbot):
        from atbcmder.ui.options.page_fileview import FileViewPage
        from atbcmder.core.config import Config
        page = FileViewPage()
        qtbot.addWidget(page)
        page.load_settings()
        assert page._autofit_mode_combo.currentData() == "average"
        assert page._padding_spin.value() == 1.0
        page._autofit_mode_combo.setCurrentIndex(2) # max
        page._padding_spin.setValue(1.75)
        page.save_settings()
        assert Config().get("view", "auto_fit_mode") == "max"
        assert Config().get("view", "auto_fit_padding") == 1.75
        page2 = FileViewPage()
        qtbot.addWidget(page2)
        page2.load_settings()
        assert page2._autofit_mode_combo.currentData() == "max"
        assert page2._padding_spin.value() == 1.75
        Config().set("view", "auto_fit_mode", "average")
        Config().set("view", "auto_fit_padding", 1.0)
        Config().save()


class TestSemanticFilterPage:
    def test_creation(self, qtbot):
        from atbcmder.ui.options.page_semantic_filter import SemanticFilterPage
        page = SemanticFilterPage()
        qtbot.addWidget(page)
        assert page.page_title == "Semantic Filter"

    def test_load_save_llm_and_config_split(self, qtbot, tmp_path, monkeypatch):
        from atbcmder.ui.options.page_semantic_filter import SemanticFilterPage
        from atbcmder.core.llm_config import LlmConfig
        from atbcmder.core.config import Config

        monkeypatch.setattr("atbcmder.core.config.config_directory", lambda: tmp_path)
        monkeypatch.setattr("atbcmder.core.llm_config.config_directory", lambda: tmp_path)

        Config._instance = None
        LlmConfig._reset_instance()

        llm_cfg = LlmConfig()
        llm_cfg.set("provider", "openai")
        llm_cfg.set("openai_api_key", "sk-test-key-123")
        llm_cfg.set("ai_timeout_seconds", 25)
        llm_cfg.save()

        cfg = Config()
        cfg.set("semantic_filter", "max_results", 8500)
        cfg.save()

        page = SemanticFilterPage()
        qtbot.addWidget(page)
        page.load_settings()

        assert page._provider_key() == "openai"
        assert page._api_key_edit.text() == "sk-test-key-123"
        assert page._max_results_spin.value() == 8500
        assert page._ai_timeout_spin.value() == 25

        page._api_key_edit.setText("sk-test-key-456")
        page._max_results_spin.setValue(9200)
        page.save_settings()

        assert LlmConfig().get("openai_api_key") == "sk-test-key-456"
        assert Config().get("semantic_filter", "max_results") == 9200

        Config._instance = None
        LlmConfig._reset_instance()


class TestOptionsDialogIntegration:
    def test_all_pages_registered(self, qtbot):
        from atbcmder.ui.options.options_dialog import OptionsDialog
        dlg = OptionsDialog()
        qtbot.addWidget(dlg)
        page_titles = dlg._get_page_titles()
        assert "Language" in page_titles
        assert "Packer" in page_titles
        assert "Viewer" in page_titles
        assert "Editor" in page_titles
        assert "Directory Hotlist" in page_titles
        assert "Quick Search/Filter" in page_titles
        assert "Semantic Filter" in page_titles
        assert "Folder Tabs" in page_titles
        assert "File Views" in page_titles
        assert "Auto Refresh" in page_titles
        assert "File Associations" in page_titles

    def test_page_switching(self, qtbot):
        from atbcmder.ui.options.options_dialog import OptionsDialog
        dlg = OptionsDialog()
        qtbot.addWidget(dlg)
        dlg._switch_to_page("Language")
        assert dlg._stacked.currentWidget().page_title == "Language"

    def test_total_page_count(self, qtbot):
        from atbcmder.ui.options.options_dialog import OptionsDialog
        dlg = OptionsDialog()
        qtbot.addWidget(dlg)
        assert len(dlg._pages) == 19

    def test_log_page_layout_no_squish(self, qtbot):
        from atbcmder.ui.options.options_dialog import OptionsDialog
        from PySide6.QtWidgets import QApplication
        dlg = OptionsDialog()
        qtbot.addWidget(dlg)
        dlg.resize(950, 560)
        dlg._switch_to_page("Log")
        dlg.show()
        QApplication.processEvents()
        
        lp = dlg.log_page
        h_copy = max(lp._copy_move_check.height(), lp._copy_move_check.sizeHint().height())
        h_del = max(lp._delete_check.height(), lp._delete_check.sizeHint().height())
        assert h_copy >= 14
        assert h_del >= 14


def test_page_auto_refresh(qtbot: Any) -> None:
    from atbcmder.ui.options.page_auto_refresh import AutoRefreshPage
    from atbcmder.core.config import Config
    
    cfg = Config()
    cfg.set("auto_refresh", "watch_file_name_change", False)
    
    page = AutoRefreshPage()
    qtbot.addWidget(page)
    
    page.load_settings()
    assert not page.cb_file_name.isChecked()
    
    page.cb_file_name.setChecked(True)
    page.save_settings()
    
    assert cfg.get("auto_refresh", "watch_file_name_change") is True


def test_external_tool_group_browse_uses_usr_bin_on_linux(qapp, monkeypatch) -> None:
    from PySide6.QtWidgets import QFileDialog
    from atbcmder.ui.options.external_tool_group import ExternalToolGroup

    captured: list[str] = []

    def fake_open(_parent, _caption, start_dir, *_args, **_kwargs):
        captured.append(start_dir)
        return "/usr/bin/vim", ""

    monkeypatch.setattr("sys.platform", "linux")
    monkeypatch.setattr(QFileDialog, "getOpenFileName", staticmethod(fake_open))

    group = ExternalToolGroup("editor", lambda: None)
    group._browse()
    assert captured == ["/usr/bin"]
    assert group.path_edit.text() == "/usr/bin/vim"

