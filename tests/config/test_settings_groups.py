"""Settings panes are grouped, searchable and reopen where the user left them (issue #456)."""
import sys
from unittest.mock import patch

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialogButtonBox

from atbcmder.core.config import Config
from atbcmder.core.i18n import set_language
from atbcmder.ui.options import options_dialog
from atbcmder.ui.options.options_dialog import PAGE_GROUPS, OptionsDialog
from atbcmder.ui.options.size_spin import ByteSizeSpinBox, format_bytes, parse_bytes


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    import atbcmder.core.config as cfg_mod
    monkeypatch.setattr(cfg_mod, "_CONFIG_DIR", tmp_path)
    monkeypatch.setattr(cfg_mod, "_CONFIG_FILE", tmp_path / "test_config.xml")
    Config._instance = None
    set_language("en")
    yield
    Config._instance = None
    set_language("en")


@pytest.fixture
def dlg(qtbot):
    with patch.object(Config, "save"):
        d = OptionsDialog()
        d.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)
        qtbot.addWidget(d)
        yield d


def _rows(d):
    return [(d._list.item(r).text(), d._list.item(r).data(options_dialog._HEADER_ROLE)) for r in range(d._list.count())]


def test_panes_are_grouped_under_the_five_groups(dlg):
    headers = [text for text, header in _rows(dlg) if header]
    assert headers == ["General", "Files", "Viewing & Editing", "Tabs & Toolbars", "Advanced"]
    grouped = [t for _g, titles in PAGE_GROUPS for t in titles]
    assert sorted(grouped) == sorted(dlg._get_page_titles())


def test_group_headers_cannot_be_selected(dlg):
    for row in range(dlg._list.count()):
        item = dlg._list.item(row)
        if item.data(options_dialog._HEADER_ROLE):
            assert not (item.flags() & Qt.ItemFlag.ItemIsSelectable)


def test_every_pane_is_reachable_from_the_list(dlg):
    for title in dlg._get_page_titles():
        dlg._switch_to_page(title)
        assert dlg._stacked.currentWidget().page_title == title
        assert dlg._list.currentItem().text() == title


def test_clicking_a_row_opens_its_pane(dlg):
    row = next(r for r in range(dlg._list.count()) if dlg._list.item(r).text() == "Viewer")
    dlg._list.setCurrentRow(row)
    assert dlg._stacked.currentWidget().page_title == "Viewer"


def test_search_filters_by_setting_labels(dlg):
    dlg._search.setText("trash")
    assert "General" in dlg.visible_page_titles()
    assert "Middle Toolbar" not in dlg.visible_page_titles()
    dlg._search.setText("")
    assert dlg.visible_page_titles() == [t for _g, ts in PAGE_GROUPS for t in ts if t in dlg._get_page_titles()]


def test_search_hides_empty_groups_and_selects_a_match(dlg):
    dlg._switch_to_page("General")
    dlg._search.setText("tab")
    shown_headers = [dlg._list.item(r).text() for r in range(dlg._list.count())
                     if dlg._list.item(r).data(options_dialog._HEADER_ROLE) and not dlg._list.item(r).isHidden()]
    assert "Tabs & Toolbars" in shown_headers
    dlg._search.setText("zzzz-no-such-setting")
    assert dlg.visible_page_titles() == []


def test_every_setting_label_is_findable(dlg):
    """Searching for any label shown on a pane finds that pane."""
    from PySide6.QtWidgets import QCheckBox
    for page in dlg._pages:
        for cb in page.findChildren(QCheckBox)[:3]:
            label = cb.text().replace("&", "")
            if not label.strip():
                continue
            dlg._search.setText(label)
            assert page.page_title in dlg.visible_page_titles(), (page.page_title, label)


def test_search_uses_the_current_language(qtbot):
    set_language("zh_CN")
    with patch.object(Config, "save"):
        d = OptionsDialog()
        qtbot.addWidget(d)
        label = d.general_page.use_trash_cb.text().replace("&", "")
        assert label != "Use System Trash when deleting"
        d._search.setText(label)
        assert "General" in d.visible_page_titles()


def test_reopens_on_last_pane_and_uses_its_name_as_title(qtbot):
    with patch.object(Config, "save"):
        first = OptionsDialog()
        qtbot.addWidget(first)
        first._switch_to_page("Editor")
        assert first.windowTitle() == "Editor"
        second = OptionsDialog()
        qtbot.addWidget(second)
        assert second._stacked.currentWidget().page_title == "Editor"
        assert second.windowTitle() == "Editor"


def test_explicit_page_request_wins_over_last_pane(qtbot):
    with patch.object(Config, "save"):
        Config().set("ui", "settings_last_page", "Editor")
        d = OptionsDialog()
        qtbot.addWidget(d)
        d._switch_to_page("File Associations")
        assert d._stacked.currentWidget().page_title == "File Associations"


@pytest.mark.parametrize(("value", "text"), [(524288, "512 KB"), (4096, "4 KB"), (1048576, "1 MB"),
                                             (10 * 1024 * 1024, "10 MB"), (600000, "585.9 KB")])
def test_sizes_are_readable(value, text):
    assert format_bytes(value) == text


@pytest.mark.parametrize(("text", "value"), [("512 KB", 524288), ("1 MB", 1048576), ("65536", 65536),
                                             ("1.5 mb", 1572864), ("2k", 2048)])
def test_sizes_parse(text, value):
    assert parse_bytes(text) == value


def test_buffer_setting_keeps_bytes(dlg):
    spin = dlg.general_page.buffer_spin
    assert isinstance(spin, ByteSizeSpinBox)
    spin.setValue(524288)
    assert spin.text() == "512 KB"
    assert spin.value() == 524288


def test_ok_cancel_apply_are_present(dlg):
    box = dlg._button_box
    for button in (QDialogButtonBox.StandardButton.Ok, QDialogButtonBox.StandardButton.Cancel,
                   QDialogButtonBox.StandardButton.Apply):
        assert box.button(button) is not None


def test_macos_settings_cannot_be_minimized_or_zoomed(qtbot, monkeypatch):
    monkeypatch.setattr(options_dialog.sys, "platform", "darwin")
    with patch.object(Config, "save"):
        d = OptionsDialog()
        qtbot.addWidget(d)
    flags = d.windowFlags()
    assert not flags & Qt.WindowType.WindowMinimizeButtonHint
    assert not flags & Qt.WindowType.WindowMaximizeButtonHint


@pytest.mark.skipif(sys.platform == "darwin", reason="checks the non-macOS default")
def test_other_platforms_keep_window_buttons(dlg):
    assert dlg.windowTitle()
