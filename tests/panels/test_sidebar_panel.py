"""Tests for the cross-platform Finder-style sidebar (Scheme A)."""
from __future__ import annotations

import types

import pytest
from PySide6.QtCore import QMimeData, QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import QDragEnterEvent, QDropEvent, QMouseEvent
from PySide6.QtWidgets import QAbstractItemView

from atbcmder.core import config as config_mod
from atbcmder.core import hotlist_config
from atbcmder.core.i18n import current_language, set_language
from atbcmder.core.theme_manager import ThemeManager
from atbcmder.ui.file_panel import FilePanel
from atbcmder.ui.sidebar_data import (
    SidebarItem,
    SidebarSection,
    collect_bookmarks,
    collect_cloud_items,
    collect_favorites,
    collect_locations_and_network,
    collect_sidebar_sections,
    parse_xdg_user_dirs,
    remove_bookmark_path,
)
from atbcmder.ui.sidebar_widget import FinderSidebarWidget, SidebarItemRow
from atbcmder.ui.tree_view import DirTreeView


@pytest.fixture
def isolated_config(tmp_path, monkeypatch):
    cfg_dir = tmp_path / "cfg"
    cfg_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(config_mod, "_CONFIG_DIR", cfg_dir)
    monkeypatch.setattr(config_mod, "_CONFIG_FILE", cfg_dir / "atbcmder.xml")
    config_mod.Config._instance = None
    yield config_mod.Config()
    config_mod.Config._instance = None


@pytest.fixture
def isolated_hotlist(tmp_path, monkeypatch):
    monkeypatch.setattr(hotlist_config, "config_directory", lambda: tmp_path)
    hotlist_config.HotlistConfig._reset_instance()
    cfg = hotlist_config.HotlistConfig()
    cfg.set("items", [{"name": "Projects", "path": str(tmp_path)}])
    cfg.save()
    yield cfg
    hotlist_config.HotlistConfig._reset_instance()


def test_parse_xdg_user_dirs_handles_localized_and_home_entries(tmp_path):
    cfg = tmp_path / "user-dirs.dirs"
    cfg.write_text(
        '# comment\n'
        'XDG_DESKTOP_DIR="$HOME/桌面"\n'
        'XDG_DOWNLOAD_DIR="$HOME/下载"\n'
        'XDG_DOCUMENTS_DIR="$HOME"\n'
        'XDG_PICTURES_DIR="${HOME}/Pictures"\n'
        'INVALID_LINE\n',
        encoding="utf-8",
    )
    parsed = parse_xdg_user_dirs(str(tmp_path), config_path=str(cfg))
    assert parsed["DESKTOP"] == str(tmp_path / "桌面")
    assert parsed["DOWNLOAD"] == str(tmp_path / "下载")
    assert parsed["PICTURES"] == str(tmp_path / "Pictures")
    assert "DOCUMENTS" not in parsed


def test_collect_favorites_macos_and_linux(tmp_path):
    for name in ("Desktop", "Documents", "Downloads", "Pictures", "Music", "Movies", "下载"):
        (tmp_path / name).mkdir()
    xdg = tmp_path / "user-dirs.dirs"
    xdg.write_text('XDG_DOWNLOAD_DIR="$HOME/下载"\n', encoding="utf-8")

    mac_items = collect_favorites(platform_name="darwin", home=str(tmp_path))
    mac_icons = [it.icon_name for it in mac_items]
    assert "home" in mac_icons
    assert "desktop" in mac_icons
    assert "downloads" in mac_icons
    assert "movies" in mac_icons

    linux_items = collect_favorites(
        platform_name="linux", home=str(tmp_path), xdg_config_path=str(xdg)
    )
    dl_item = next(it for it in linux_items if it.icon_name == "downloads")
    assert dl_item.path == str(tmp_path / "下载")
    assert dl_item.label == "下载"


def test_collect_locations_and_network_macos_and_linux():
    mac_parts = [
        types.SimpleNamespace(mountpoint="/", fstype="apfs", device="/dev/disk3s1", opts="rw"),
        types.SimpleNamespace(mountpoint="/System/Volumes/Data", fstype="apfs", device="/dev/disk3s5", opts="rw"),
        types.SimpleNamespace(mountpoint="/Volumes/BackupSSD", fstype="apfs", device="/dev/disk4s1", opts="rw"),
        types.SimpleNamespace(mountpoint="/Volumes/NAS", fstype="smbfs", device="//nas/share", opts="rw"),
    ]
    conns = [types.SimpleNamespace(label="Prod", host="prod.example.com", scheme="sftp", uri="vfs://sftp://prod.example.com/")]
    locs, nets = collect_locations_and_network(platform_name="darwin", partitions=mac_parts, connections=conns)
    assert [x.path for x in locs] == ["/", "/Volumes/BackupSSD"]
    assert not locs[0].ejectable and locs[0].icon_name == "computer"
    assert locs[1].ejectable and locs[1].icon_name == "drive"
    assert [x.path for x in nets] == ["/Volumes/NAS", "vfs://sftp://prod.example.com/"]
    assert nets[0].ejectable and not nets[1].ejectable

    linux_parts = [
        types.SimpleNamespace(mountpoint="/", fstype="ext4", device="/dev/nvme0n1p2", opts="rw"),
        types.SimpleNamespace(mountpoint="/proc", fstype="proc", device="proc", opts="rw"),
        types.SimpleNamespace(mountpoint="/media/user/USB", fstype="vfat", device="/dev/sdb1", opts="rw"),
        types.SimpleNamespace(mountpoint="/mnt/nas", fstype="cifs", device="//nas/share", opts="rw"),
    ]
    l_locs, l_nets = collect_locations_and_network(platform_name="linux", partitions=linux_parts, connections=[])
    assert [x.path for x in l_locs] == ["/", "/media/user/USB"]
    assert not l_locs[0].ejectable and l_locs[1].ejectable
    assert [x.path for x in l_nets] == ["/mnt/nas"]
    assert l_nets[0].ejectable


def test_bookmarks_cloud_and_empty_sections_omitted(tmp_path, isolated_hotlist):
    bms = collect_bookmarks()
    assert len(bms) == 1 and bms[0].label == "Projects"
    assert remove_bookmark_path(str(tmp_path)) is True
    assert collect_bookmarks() == []

    fake_cloud = types.SimpleNamespace(
        short_name="iCloud Drive",
        mountpoint=str(tmp_path),
        detail_name="iCloud Drive",
        accessible=True,
    )
    clouds = collect_cloud_items(cloud_drives=[fake_cloud])
    assert len(clouds) == 1 and clouds[0].is_cloud

    sections = collect_sidebar_sections(
        platform_name="linux",
        home=str(tmp_path),
        hotlist_items=[],
        cloud_drives=[],
        partitions=[],
        connections=[],
    )
    keys = [s.key for s in sections]
    assert "favorites" in keys
    assert "bookmarks" not in keys
    assert "cloud" not in keys
    assert "network" not in keys


def test_finder_sidebar_widget_interactions_and_themes(qtbot, tmp_path):
    target_dir = tmp_path / "target"
    target_dir.mkdir()
    usb_dir = tmp_path / "usb"
    usb_dir.mkdir()

    tm = ThemeManager.instance()
    prev_theme = tm.get_theme()
    prev_lang = current_language() or "en"
    try:
        tm.apply("stylish", "light")
        sidebar = FinderSidebarWidget(str(tmp_path))
        qtbot.addWidget(sidebar)
        sections = (
            SidebarSection(
                key="favorites",
                title="Favorites",
                items=(SidebarItem(section="favorites", label="Target", path=str(target_dir), icon_name="folder"),),
            ),
            SidebarSection(
                key="locations",
                title="Locations",
                items=(SidebarItem(section="locations", label="USB", path=str(usb_dir), icon_name="drive", ejectable=True),),
            ),
        )
        sidebar.set_sections(sections)
        sidebar.resize(240, 500)
        sidebar.show()

        assert sidebar.places_scroll.isVisible()
        assert sidebar._folders_header.isVisible()
        assert sidebar.tree_view.isHeaderHidden()

        # Collapsing a section hides its body; collapsing Folders hides tree_view.
        sidebar._on_section_toggled("favorites", False)
        assert not sidebar._section_bodies["favorites"].isVisible()
        sidebar._on_section_toggled("favorites", True)
        assert sidebar._section_bodies["favorites"].isVisible()
        sidebar._folders_header.toggled.emit(False)
        assert not sidebar.tree_view.isVisible()
        sidebar._folders_header.toggled.emit(True)
        assert sidebar.tree_view.isVisible()

        # Active path sync highlights matching row.
        sidebar.sync_to_path(str(target_dir))
        target_row = next(r for r in sidebar._item_rows if r.item.path == str(target_dir))
        usb_row = next(r for r in sidebar._item_rows if r.item.path == str(usb_dir))
        assert target_row._active and not usb_row._active

        # Middle-click opens in new tab.
        with qtbot.waitSignal(sidebar.open_in_new_tab_requested, timeout=1000) as tab_sig:
            pos = QPointF(target_row.rect().center())
            ev = QMouseEvent(
                QMouseEvent.Type.MouseButtonRelease,
                pos,
                pos,
                Qt.MouseButton.MiddleButton,
                Qt.MouseButton.NoButton,
                Qt.KeyboardModifier.NoModifier,
            )
            target_row.mouseReleaseEvent(ev)
        assert tab_sig.args == [str(target_dir)]

        # Clicking eject button emits eject_requested.
        with qtbot.waitSignal(sidebar.eject_requested, timeout=1000) as eject_sig:
            pos = QPointF(usb_row._eject_rect().center())
            ev = QMouseEvent(
                QMouseEvent.Type.MouseButtonRelease,
                pos,
                pos,
                Qt.MouseButton.LeftButton,
                Qt.MouseButton.NoButton,
                Qt.KeyboardModifier.NoModifier,
            )
            usb_row.mouseReleaseEvent(ev)
        assert eject_sig.args == [str(usb_dir)]

        # Drag & drop local file onto local sidebar row emits drop_requested.
        src_file = tmp_path / "note.txt"
        src_file.write_text("hi", encoding="utf-8")
        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile(str(src_file))])
        drag_enter = QDragEnterEvent(
            QPoint(20, 12), Qt.DropAction.CopyAction, mime, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier
        )
        target_row.dragEnterEvent(drag_enter)
        assert target_row._drop_target
        with qtbot.waitSignal(sidebar.drop_requested, timeout=1000) as drop_sig:
            drop_ev = QDropEvent(
                QPoint(20, 12), Qt.DropAction.CopyAction, mime, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier
            )
            target_row.dropEvent(drop_ev)
        assert drop_sig.args[0] == [str(src_file)]
        assert drop_sig.args[1] == str(target_dir)

        # Light and dark paints succeed cleanly.
        for appearance in ("light", "dark"):
            tm.apply("stylish", appearance)
            assert not sidebar.grab().toImage().isNull()

        # Classic theme hides top Places and Folders header.
        tm.apply("classic")
        assert not sidebar.places_scroll.isVisible()
        assert not sidebar._folders_header.isVisible()
        assert not sidebar.tree_view.isHeaderHidden()

        # Retranslate updates Folders heading in zh_CN.
        tm.apply("stylish", "light")
        set_language("zh_CN")
        sidebar.retranslate_ui()
        assert sidebar._folders_header._title != "Folders"
    finally:
        set_language(prev_lang)
        tm.apply(prev_theme)


def test_file_panel_tab_tree_modes_preserve_dir_tree_view(qtbot, tmp_path):
    ThemeManager.instance().apply("stylish")
    panel = FilePanel(str(tmp_path))
    qtbot.addWidget(panel)
    panel.resize(900, 600)
    panel.show()
    tab = panel.current_tab()
    assert tab is not None

    tab.set_tree_mode("split")
    assert isinstance(tab.tree_view, DirTreeView)
    assert tab._sidebar_panel is not None and tab._sidebar_panel.isVisible()
    assert tab.stacked.isVisible()
    assert tab.tree_view.selectionBehavior() == QAbstractItemView.SelectionBehavior.SelectRows

    tab.set_tree_mode("tree_only")
    assert tab._sidebar_panel.isVisible()
    assert not tab.stacked.isVisible()

    tab.set_tree_mode("none")
    assert not tab._sidebar_panel.isVisible()
    assert tab.stacked.isVisible()

    # Check SidebarItemRow is accessible as a widget
    assert isinstance(tab._sidebar_panel._item_rows[0], SidebarItemRow) if tab._sidebar_panel._item_rows else True


def test_finder_sidebar_defaults_to_equal_top_and_bottom_halves(qtbot, tmp_path, isolated_config):
    tm = ThemeManager.instance()
    prev_theme = tm.get_theme()
    try:
        tm.apply("stylish", "light")
        sidebar = FinderSidebarWidget(str(tmp_path))
        qtbot.addWidget(sidebar)
        sidebar.resize(240, 600)
        sidebar.show()

        sizes = sidebar.splitter.sizes()
        assert abs(sizes[0] - sizes[1]) <= 2
        assert sidebar.tree_view.height() <= sidebar.height() // 2

        sidebar.resize(240, 800)
        sizes_resized = sidebar.splitter.sizes()
        assert abs(sizes_resized[0] - sizes_resized[1]) <= 2

        # Collapsing Folders frees space for Places; expanding restores 50/50 split.
        sidebar._on_folders_toggled(False)
        assert not sidebar.tree_view.isVisible()
        assert sidebar.folders_container.maximumHeight() <= sidebar._folders_header.height() + 4
        sidebar._on_folders_toggled(True)
        assert sidebar.tree_view.isVisible()
        assert sidebar.folders_container.maximumHeight() == 16777215
        sizes_restored = sidebar.splitter.sizes()
        assert abs(sizes_restored[0] - sizes_restored[1]) <= 2

        # After a user drags the splitter, resizing preserves their custom choice.
        sidebar.splitter.setSizes([200, 600])
        sidebar.splitter.splitterMoved.emit(200, 1)
        sidebar.resize(240, 800)
        assert abs(sidebar.splitter.sizes()[0] - 200) <= 2
    finally:
        tm.apply(prev_theme)


def test_finder_sidebar_persists_ratio_collapsed_sections_and_width(qtbot, tmp_path, isolated_config):
    from atbcmder.ui.file_panel_tab import FilePanelTab

    tm = ThemeManager.instance()
    prev_theme = tm.get_theme()
    try:
        tm.apply("stylish", "light")
        sections = (
            SidebarSection(
                key="favorites",
                title="Favorites",
                items=(SidebarItem(section="favorites", label="Home", path=str(tmp_path), icon_name="home"),),
            ),
            SidebarSection(
                key="network",
                title="Network",
                items=(SidebarItem(section="network", label="NAS", path="vfs://smb://nas/share", icon_name="network", is_network=True),),
            ),
        )
        sidebar = FinderSidebarWidget(str(tmp_path))
        qtbot.addWidget(sidebar)
        sidebar.set_sections(sections)
        sidebar.resize(240, 600)
        sidebar.show()

        sidebar._on_section_toggled("favorites", False)
        sidebar._on_section_toggled("network", False)
        sidebar.splitter.setSizes([180, 420])
        sidebar.splitter.splitterMoved.emit(180, 1)
        sidebar._flush_split_ratio_save()
        sidebar._on_folders_toggled(False)

        # Persist horizontal sidebar width in split mode.
        tab = FilePanelTab(str(tmp_path))
        qtbot.addWidget(tab)
        tab.resize(900, 600)
        tab.show()
        tab.set_tree_mode("split")
        tab.splitter.setSizes([310, 590])
        tab.splitter.splitterMoved.emit(310, 1)
        config_mod.Config().save()

        # Simulate app restart: drop singleton so Config reloads from XML.
        config_mod.Config._instance = None

        reloaded_sidebar = FinderSidebarWidget(str(tmp_path))
        qtbot.addWidget(reloaded_sidebar)
        reloaded_sidebar.set_sections(sections)
        reloaded_sidebar.resize(240, 600)
        reloaded_sidebar.show()

        assert not reloaded_sidebar._section_headers["favorites"].is_expanded()
        assert not reloaded_sidebar._section_bodies["favorites"].isVisible()
        assert not reloaded_sidebar._section_headers["network"].is_expanded()
        assert not reloaded_sidebar._section_bodies["network"].isVisible()
        assert not reloaded_sidebar._folders_header.is_expanded()
        assert not reloaded_sidebar.tree_view.isVisible()

        # Expanding Folders restores the persisted ~30/70 split ratio.
        reloaded_sidebar._on_folders_toggled(True)
        assert reloaded_sidebar.tree_view.isVisible()
        assert abs(reloaded_sidebar.splitter.sizes()[0] - 180) <= 3

        reloaded_tab = FilePanelTab(str(tmp_path))
        qtbot.addWidget(reloaded_tab)
        reloaded_tab.resize(900, 600)
        reloaded_tab.show()
        reloaded_tab.set_tree_mode("split")
        assert abs(reloaded_tab.splitter.sizes()[0] - 310) <= 2
    finally:
        tm.apply(prev_theme)
