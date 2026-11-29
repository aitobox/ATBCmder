"""Regression tests for #233: options opened from direct commands are applied;
unwired option controls are disabled; Favorite Tabs edits are staged until OK."""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtWidgets import QInputDialog, QMessageBox, QWidget

from atbcmder.core.fav_tab_config import FavTabConfig
from atbcmder.core.favorite_tabs import FavoriteTabEntry, FavoriteTabSet, FavoriteTabsManager
from atbcmder.ui.main_window_config_commands import ConfigCommandsMixin
from atbcmder.ui.main_window_navigation import NavigationMixin


# --- Direct commands route through cmd_Options ------------------------------

class _Recorder(ConfigCommandsMixin, NavigationMixin):
    def __init__(self) -> None:
        self.pages: list[str] = []

    def cmd_Options(self, initial_page: str = None) -> None:
        self.pages.append(initial_page)


@pytest.mark.parametrize("command, page", [
    ("cmd_ConfigHotKeys", "Hotkeys"),
    ("cmd_ConfigFolderTabs", "Folder Tabs"),
    ("cmd_ConfigFavoriteTabs", "Favorite Tabs"),
    ("cmd_ConfigArchivers", "Packer"),
    ("cmd_WorkWithDirectoryHotlist", "Directory Hotlist"),
])
def test_direct_commands_open_options_through_cmd_options(command: str, page: str) -> None:
    rec = _Recorder()
    getattr(rec, command)()
    assert rec.pages == [page]


def test_direct_command_applies_options_on_ok(monkeypatch, qtbot) -> None:
    """End to end through the real cmd_Options: OK runs _apply_options_changes."""
    from PySide6.QtWidgets import QDialog
    from atbcmder.ui import main_window_file_commands as fc
    from atbcmder.ui.options import options_dialog

    switched: list[str] = []

    class FakeDialog:
        def __init__(self, parent) -> None:
            pass

        def _switch_to_page(self, title: str) -> None:
            switched.append(title)

        def exec(self):
            return QDialog.DialogCode.Accepted

    monkeypatch.setattr(options_dialog, "OptionsDialog", FakeDialog)

    class Win(ConfigCommandsMixin, NavigationMixin, fc.FileCommandsMixin):
        def __init__(self) -> None:
            self.applied = 0
            self.hotkey_worker = None

        def _apply_options_changes(self) -> None:
            self.applied += 1

        def _update_global_hotkey_status(self) -> None:
            pass

    win = Win()
    win.cmd_ConfigHotKeys()
    win.cmd_WorkWithDirectoryHotlist()
    assert switched == ["Hotkeys", "Directory Hotlist"]
    assert win.applied == 2


# --- Unwired controls are disabled with an explanation -----------------------

def test_packer_unwired_controls_disabled_with_tooltip(qtbot) -> None:
    from atbcmder.ui.options.page_packer import PackerPage
    page = PackerPage()
    qtbot.addWidget(page)
    for w in (page._prog_group, page._repeat_pw_check):
        assert not w.isEnabled()
        assert w.toolTip()
    # Wired settings stay editable (header encryption applies to RAR packing).
    assert page._encrypt_check.isEnabled() and page._encrypt_check.toolTip()
    assert page._format_combo.isEnabled()
    assert page._level_spin.isEnabled()
    assert page._overwrite_check.isEnabled()


def test_hotlist_other_options_disabled_with_tooltip(qtbot, tmp_path: Path) -> None:
    from atbcmder.core.hotlist_config import HotlistConfig
    from atbcmder.ui.options.page_hotlist import DirectoryHotlistPage
    HotlistConfig()._get_file_path = lambda: tmp_path / "atbhotlist.xml"
    page = DirectoryHotlistPage()
    qtbot.addWidget(page)
    assert page._group.isHidden() is True
    assert not page._group.isEnabled()
    assert page._group.toolTip()
    assert not page.editor_group.isHidden()
    assert page.list_widget.isEnabled()


# --- Favorite Tabs staging ---------------------------------------------------

@pytest.fixture
def fav_store(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(FavTabConfig, "_instance", None)
    monkeypatch.setattr(FavTabConfig, "_get_file_path", lambda self: tmp_path / "favtabs.xml")
    mgr = FavoriteTabsManager()
    mgr.save_sets([
        FavoriteTabSet("A", [FavoriteTabEntry("/a")], []),
        FavoriteTabSet("B", [FavoriteTabEntry("/b")], []),
    ])
    cfg = FavTabConfig()
    cfg.set_last_loaded("A")
    cfg.save()
    yield tmp_path / "favtabs.xml"
    monkeypatch.setattr(FavTabConfig, "_instance", None)


def _names() -> list[str]:
    return [s.name for s in FavoriteTabsManager().list_sets()]


def _select(page, name: str) -> None:
    for i in range(page._tree.topLevelItemCount()):
        item = page._tree.topLevelItem(i)
        if item.text(0) == name:
            page._tree.setCurrentItem(item)
            item.setSelected(True)
            return
    raise AssertionError(name)


class _MainWindowStub(QWidget):
    def _capture_favorite_tabs(self, name: str) -> FavoriteTabSet:
        return FavoriteTabSet(name, [FavoriteTabEntry("/left")], [FavoriteTabEntry("/right")])


def _page_in_main_window(qtbot):
    from atbcmder.ui.options.page_favorite_tabs import FavoriteTabsPage
    from PySide6.QtWidgets import QDialog
    main = _MainWindowStub()
    qtbot.addWidget(main)
    dlg = QDialog(main)
    page = FavoriteTabsPage(dlg)
    page._test_keepalive = (main, dlg)  # keep the C++ parents alive for the test
    return page


def test_rename_and_delete_are_staged_until_save(fav_store, qtbot, monkeypatch) -> None:
    page = _page_in_main_window(qtbot)
    monkeypatch.setattr(QInputDialog, "getText", staticmethod(lambda *a, **k: ("A2", True)))
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes))

    _select(page, "A")
    page._on_rename()
    _select(page, "B")
    page._on_delete()
    assert page.is_dirty()
    # Nothing written yet: Cancel would leave the file as it was.
    assert _names() == ["A", "B"]
    assert FavTabConfig().get_last_loaded() == "A"

    page.save_settings()
    assert _names() == ["A2"]
    assert FavTabConfig().get_last_loaded() == "A2"


def test_deleting_last_loaded_set_clears_it_on_save(fav_store, qtbot, monkeypatch) -> None:
    page = _page_in_main_window(qtbot)
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes))
    _select(page, "A")
    page._on_delete()
    page.save_settings()
    assert _names() == ["B"]
    assert FavTabConfig().get_last_loaded() == ""


def test_rename_to_existing_name_is_refused(fav_store, qtbot, monkeypatch) -> None:
    page = _page_in_main_window(qtbot)
    warned: list[bool] = []
    monkeypatch.setattr(QInputDialog, "getText", staticmethod(lambda *a, **k: ("B", True)))
    monkeypatch.setattr(QMessageBox, "warning", staticmethod(lambda *a, **k: warned.append(True)))
    _select(page, "A")
    page._on_rename()
    assert warned == [True]
    assert not page.is_dirty()


def test_add_captures_current_tabs_from_main_window(fav_store, qtbot, monkeypatch) -> None:
    page = _page_in_main_window(qtbot)
    page._update_buttons()
    assert page._btn_add.isEnabled()
    monkeypatch.setattr(QInputDialog, "getText", staticmethod(lambda *a, **k: ("C", True)))
    page._on_add()
    assert page.is_dirty()
    assert _names() == ["A", "B"]

    page.save_settings()
    sets = {s.name: s for s in FavoriteTabsManager().list_sets()}
    assert list(sets) == ["A", "B", "C"]
    assert [t.path for t in sets["C"].left_tabs] == ["/left"]
    assert [t.path for t in sets["C"].right_tabs] == ["/right"]


def test_add_overwrite_keeps_position_and_last_loaded(fav_store, qtbot, monkeypatch) -> None:
    page = _page_in_main_window(qtbot)
    monkeypatch.setattr(QInputDialog, "getText", staticmethod(lambda *a, **k: ("A", True)))
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes))
    page._on_add()
    page.save_settings()
    sets = FavoriteTabsManager().list_sets()
    assert [s.name for s in sets] == ["A", "B"]
    assert [t.path for t in sets[0].left_tabs] == ["/left"]
    assert FavTabConfig().get_last_loaded() == "A"


def test_add_disabled_without_main_window(fav_store, qtbot) -> None:
    from atbcmder.ui.options.page_favorite_tabs import FavoriteTabsPage
    page = FavoriteTabsPage()
    qtbot.addWidget(page)
    assert not page._btn_add.isEnabled()


def test_reorder_marks_dirty_and_persists(fav_store, qtbot) -> None:
    page = _page_in_main_window(qtbot)
    assert not page.is_dirty()
    item = page._tree.takeTopLevelItem(1)
    page._tree.insertTopLevelItem(0, item)
    assert page.is_dirty()
    page.save_settings()
    assert _names() == ["B", "A"]


def test_top_level_sets_are_not_drop_targets(fav_store, qtbot) -> None:
    from PySide6.QtCore import Qt
    page = _page_in_main_window(qtbot)
    top = page._tree.topLevelItem(0)
    assert top.flags() & Qt.ItemFlag.ItemIsDragEnabled
    assert not top.flags() & Qt.ItemFlag.ItemIsDropEnabled
