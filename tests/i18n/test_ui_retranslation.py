"""Regression tests for Batch 10 UI, options, dialogs, system tools, and i18n P2 fixes."""
from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import pytest
from PySide6.QtCore import QEvent, QSize, Qt
from PySide6.QtGui import QFocusEvent
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QMessageBox, QWidget

from atbcmder.core.atbsys.schemas import (
    AnalyzeNode,
    AnalyzeTree,
    CpuInfo,
    MemInfo,
    NetworkInfo,
    StatusSnapshot,
)
from atbcmder.core.i18n import change_language, current_language, tr
from atbcmder.core.theme_styles import build_stylish_qss
from atbcmder.core.theme_tokens import AppearanceState, resolve_tokens


def test_p2_51_52_53_56_58_59_dialogs_and_retranslation(qapp, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """P2-51/52/53/56/58/59: ArchiveDialog, ChecksumDialog, CopyDialog, and AboutDialog fixes."""
    from atbcmder.core import archive_drivers
    from atbcmder.ui.archive_dlg import ArchiveDialog, PreviewWorker
    from atbcmder.ui.checksum_dlg import ChecksumDialog
    from atbcmder.ui.copy_dialog import CopyDialog
    from atbcmder.ui.dialogs import AboutDialog

    orig_lang = current_language()
    try:
        change_language("en")

        closed = {"flag": False}

        class _ExplodingDriver:
            def __init__(self, *_a, **_kw) -> None:
                pass

            def get_members(self):
                raise RuntimeError("corrupt")

            def close(self) -> None:
                closed["flag"] = True

        monkeypatch.setattr(archive_drivers, "get_driver", lambda _p: _ExplodingDriver)
        pw = PreviewWorker(str(tmp_path / "broken.zip"))
        pw.run()
        assert closed["flag"] is True

        pack_dlg = ArchiveDialog([str(tmp_path / "a.txt")], str(tmp_path), extract_mode=False)
        assert pack_dlg.height() <= pack_dlg.sizeHint().height() + 4
        pack_dlg._set_status_state("failed")
        ext_dlg = ArchiveDialog([str(tmp_path / "a.zip")], str(tmp_path), extract_mode=True)

        change_language("zh_CN")
        qapp.processEvents()
        assert ext_dlg.label_password.text() != "Password:"
        assert pack_dlg.status_lbl.text() != "Operation failed."
        assert pack_dlg.status_lbl.text() != tr("Ready.")
        close_btn = pack_dlg.btn_box.button(QDialogButtonBox.StandardButton.Close)
        assert close_btn is not None and close_btn.text() != "Close"
        pack_dlg.done(0)
        ext_dlg.done(0)

        chk = ChecksumDialog([str(tmp_path / "f.txt")], verify_mode=False)
        chk._set_status_state("completed")
        chk.retranslate_ui()
        assert chk.status_label.text() != tr("Ready.")
        chk_close = chk.btn_box.button(QDialogButtonBox.StandardButton.Close)
        assert chk_close is not None and chk_close.text() != "Close"
        chk.done(0)

        copy_dlg = CopyDialog([str(tmp_path / "a.txt")], str(tmp_path))
        copy_dlg.retranslate_ui()
        assert copy_dlg.check_free_space_check.text() != "Check free space"
        assert copy_dlg.verify_check.text() != "Verify after copy"
        assert copy_dlg.file_exists_combo.itemText(1) != "Overwrite"
        copy_dlg.close()

        about = AboutDialog()
        assert "Double Commander / Total Commander" in about.author_label.text()
        assert "ATBCmder / Total Commander" not in about.author_label.text()
        about.close()
    finally:
        change_language(orig_lang)


def test_p2_55_63_64_65_68_69_breadcrumb_panel_and_hotlist(qapp, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """P2-55/63/64/65/68/69: Breadcrumb chevron, panel live retranslate, empty state, focus, hotlist."""
    from atbcmder.core.hotlist_config import HotlistConfig
    from atbcmder.ui.breadcrumb_bar import ChevronButton, MacBreadcrumbBar, SegmentButton
    from atbcmder.ui.file_panel_tab import FilePanelTab
    from atbcmder.ui.hotlist_popup import HotlistPopup
    from atbcmder.ui.icons import get_symbol_icon

    sub = tmp_path / "alpha" / "beta"
    sub.mkdir(parents=True)
    bar = MacBreadcrumbBar(str(sub))
    bar.resize(1200, 36)
    bar._rebuild_segments()
    qapp.processEvents()
    chevrons = bar.findChildren(ChevronButton)
    last_widget = bar._segment_layout.itemAt(bar._segment_layout.count() - 2).widget()
    assert isinstance(last_widget, SegmentButton)
    assert not isinstance(last_widget, ChevronButton)
    assert len(chevrons) >= 1

    orig_lang = current_language()
    try:
        change_language("zh_CN")
        bar.changeEvent(QEvent(QEvent.Type.LanguageChange))
        qapp.processEvents()
        bar.close()

        import time
        empty_dir = tmp_path / "empty_dir"
        empty_dir.mkdir()
        tab = FilePanelTab(str(empty_dir))
        tab.resize(500, 400)
        tab.show()
        for _ in range(40):
            qapp.processEvents()
            if not getattr(tab.model, "_loading", False):
                break
            time.sleep(0.02)
        assert tab.stacked.currentIndex() == tab.table_idx
        assert tab.empty_state.isVisible() is True
        assert tab.empty_state.action_btn.isVisible() is False

        (empty_dir / "sample.txt").write_text("hello", encoding="utf-8")
        tab.model.navigate_to(str(empty_dir), push_history=False)
        for _ in range(40):
            qapp.processEvents()
            if not getattr(tab.model, "_loading", False):
                break
            time.sleep(0.02)
        tab.model.set_filter("nomatch_xyz")
        qapp.processEvents()
        assert tab.stacked.currentIndex() == tab.table_idx
        assert tab.empty_state.isVisible() is True
        assert tab.empty_state.action_btn.isVisible() is True
        tab.empty_state.action_btn.click()
        assert getattr(tab.model, "_filter_text", "") == ""

        focus_calls: list[bool] = []
        monkeypatch.setattr(tab.table_view, "setFocus", lambda: focus_calls.append(True))
        tab.set_tree_mode("tree_only")
        tab.set_thumbnail_view(False)
        assert focus_calls == []
        tab.close()

        HotlistConfig._reset_instance()
        cfg = HotlistConfig()
        cfg._get_file_path = lambda: tmp_path / "hotlist.xml"
        popup = HotlistPopup(cfg, str(tmp_path))
        assert popup.minimumWidth() >= 360
        settings_icon = get_symbol_icon("settings", size=14)
        history_icon = get_symbol_icon("history", size=14)
        assert not settings_icon.isNull()
        assert popup.btn_config.icon().pixmap(14, 14).toImage() == settings_icon.pixmap(14, 14).toImage()
        assert popup.btn_config.icon().pixmap(14, 14).toImage() != history_icon.pixmap(14, 14).toImage()
        popup.close()
    finally:
        change_language(orig_lang)


def test_p2_72_75_79_82_mainwindow_actions_vfs_and_toolbar(qapp, monkeypatch: pytest.MonkeyPatch) -> None:
    """P2-72/75/79/82: Active panel QSS, create_action icon_name, VFS status, toolbar polish."""
    from atbcmder.core.license_service import LicenseState
    from atbcmder.ui.main_window import MainWindow
    from atbcmder.ui.main_window_actions import create_action

    w = QWidget()
    act = create_action(w, "About", "cm_About", lambda: None, icon_name="help-about")
    assert not act.icon().isNull()

    qss = build_stylish_qss(resolve_tokens(AppearanceState(dark=True)))
    assert "QToolBar::separator" in qss

    mw = MainWindow()
    try:
        assert "#2ECC71" not in mw.left_panel.path_edit.styleSheet()
        mw.left_panel.focusInEvent(QFocusEvent(QEvent.Type.FocusIn, Qt.FocusReason.MouseFocusReason))
        assert "#2ECC71" not in mw.left_panel.path_edit.styleSheet()

        assert mw.status_bar_widget.compact_button.iconSize() == QSize(20, 20)
        assert mw.status_bar_widget.compact_button.minimumSize() == QSize(32, 32)

        from atbcmder.core.theme_manager import ThemeManager
        orig_theme = ThemeManager.instance().get_theme()
        try:
            ThemeManager.instance().apply("stylish")
            mw._update_license_badge(LicenseState.LICENSED)
            assert "background: transparent" not in mw._license_badge.styleSheet()
        finally:
            ThemeManager.instance().apply(orig_theme)

        captured_rows: list[tuple[str, str, str]] = []

        def _capture_exec(dlg_self: QDialog) -> int:
            from PySide6.QtWidgets import QTableWidget
            tables = dlg_self.findChildren(QTableWidget)
            if tables:
                tbl = tables[0]
                for r in range(tbl.rowCount()):
                    captured_rows.append(
                        tuple(tbl.item(r, c).text() if tbl.item(r, c) else "" for c in range(3))
                    )
            return 0

        monkeypatch.setattr(QDialog, "exec", _capture_exec)
        mw.cmd_OpenVirtualFileSystemList()
        statuses = {name: status for name, _desc, status in captured_rows}
        assert statuses.get("FTP/SFTP") == tr("Available") or tr("FTP/SFTP") in statuses
        assert tr("Not implemented") not in statuses.values()
    finally:
        if hasattr(mw, "_i18n_unsub") and mw._i18n_unsub:
            mw._i18n_unsub()
        mw.close()
        mw.deleteLater()
        qapp.processEvents()


def test_p2_85_86_87_88_89_90_93_98_options_search_and_network(qapp, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """P2-85/86/87/88/89/90/93/98: MultiRename, NetworkDialog, GDrive cache, Options, Search."""
    from atbcmder.ui.multi_rename import MultiRenameDialog
    from atbcmder.ui.network_connection_dialog import NetworkConnectionDialog
    from atbcmder.ui.options.base_page import BaseOptionsPage
    from atbcmder.ui.options.options_dialog import OptionsDialog, PAGE_ICON_MAP
    from atbcmder.ui.options.page_favorite_tabs import FavoriteTabsPage
    from atbcmder.ui.options.page_file_associations import FileAssociationsPage
    from atbcmder.ui.options.page_general import GeneralPage
    from atbcmder.ui.options.page_hotlist import DirectoryHotlistPage
    from atbcmder.ui.options.page_log import LogPage
    from atbcmder.ui.options.page_toolbar import ToolbarOptionsPage
    from atbcmder.ui.search_dlg import SearchDialog
    from atbcmder.vfs.base_network import VFSURL
    from atbcmder.vfs.connection_manager import ConnectionConfig
    from atbcmder.vfs.gdrive_vfs import GDriveVFS

    orig_lang = current_language()
    try:
        change_language("en")
        f = tmp_path / "doc.txt"
        f.write_text("1", encoding="utf-8")
        mr = MultiRenameDialog([str(f)])
        mr._preview_timer.stop()
        change_language("zh_CN")
        qapp.processEvents()
        assert mr.label_name_mask.text() != "File Name Template:"
        assert mr.label_find.text() != "Find:"
        assert mr.case_conversion.itemText(0) != "No change"
        assert mr.close_btn.text() != "Close"
        mr.close()

        change_language("en")
        import atbcmder.ui.network_connection_dialog as ncd_mod
        assert not hasattr(ncd_mod, "_make_sftp_host_key_callback")
        ndlg = NetworkConnectionDialog()
        assert not hasattr(ndlg, "save_connection")
        ndlg.host_edit.setText("example.com")
        ndlg.port_edit.setText("99999")
        warnings_called: list[str] = []
        monkeypatch.setattr(QMessageBox, "warning", lambda *_a: warnings_called.append("warn"))
        assert ndlg._validate_config(ndlg.build_config()) is False
        assert warnings_called

        ndlg.port_edit.setText("22")
        ndlg.label_edit.setText("ExistingConn")
        monkeypatch.setattr(ndlg.conn_manager, "get_connection", lambda _lbl: ConnectionConfig(label="ExistingConn", scheme="sftp", host="example.com"))
        update_calls: list[str] = []
        monkeypatch.setattr(ndlg.conn_manager, "update_connection", lambda lbl, _cfg: update_calls.append(lbl))
        monkeypatch.setattr(QMessageBox, "question", lambda *_a, **_kw: QMessageBox.StandardButton.No)
        ndlg.do_save_connection()
        assert update_calls == []
        ndlg.close()

        g = GDriveVFS(VFSURL(scheme="gdrive", host="gdrive", user="me", password="", port=0, path="/"))
        fake_svc = MagicMock()
        fake_files = fake_svc.files.return_value
        batch = [{"id": f"id_{i}", "name": f"f_{i}.txt", "mimeType": "text/plain", "size": "1"} for i in range(2100)]
        fake_files.list.return_value.execute.return_value = {"files": batch}
        g._connected = True
        g._service = fake_svc
        from atbcmder.vfs import gdrive_vfs
        monkeypatch.setattr(gdrive_vfs, "_META_CACHE_MAX", 2000)
        g.listdir("/")
        assert len(g._meta_cache) <= 2000

        from atbcmder.core.fav_tab_config import FavTabConfig
        opt = OptionsDialog()
        titles = {p.page_title for p in opt._pages}
        for key in ("File Views", "Packer", "Quick Search/Filter", "Semantic Filter", "Folder Tabs", "Operations"):
            assert key in titles
            assert key in PAGE_ICON_MAP
        opt.close()
        FavTabConfig._instance = None

        gp = GeneralPage()
        assert isinstance(gp, BaseOptionsPage)
        assert not hasattr(gp, "_global_hotkey_label")
        assert gp.is_dirty() is False
        gp.show_hidden_cb.toggle()
        assert gp.is_dirty() is True
        gp.close()

        lp = LogPage()
        assert not hasattr(lp, "_title_label")
        assert not lp._browse_button.icon().isNull()
        lp.close()

        hl = DirectoryHotlistPage()
        assert hl.btn_browse.text() == ""
        assert not hl.btn_browse.icon().isNull()
        hl.close()

        ft = FavoriteTabsPage()
        assert hasattr(ft, "_empty_hint_label")
        ft.close()

        fa = FileAssociationsPage()
        for r in range(fa.table.rowCount()):
            assert "📱" not in fa.table.item(r, 2).text()
        fa.close()

        tp = ToolbarOptionsPage()
        assert tp.command_id_ext.isVisible() is False
        assert tp.tree.minimumHeight() >= 200
        tp.close()

        sd = SearchDialog(str(tmp_path))
        captured_dirs: list[str] = []

        class _FakeWorker:
            class _Sig:
                def connect(self, *_a): pass
                def disconnect(self, *_a): pass

            batch_found = _Sig()
            progress = _Sig()
            finished_search = _Sig()

            def __init__(self, start_dir: str, **_kw) -> None:
                captured_dirs.append(start_dir)

            def start(self) -> None:
                pass

            def cancel(self) -> None:
                pass

            def isRunning(self) -> bool:
                return False

        sd.path_input.setText(f"  {tmp_path}  ")
        sd._start_search(_FakeWorker)  # type: ignore[arg-type]
        assert captured_dirs == [str(tmp_path)]
        sd._set_status_state("finished", 3)
        change_language("zh_CN")
        qapp.processEvents()
        assert sd.status_label.text() != tr("Ready.")
        sd.close()
    finally:
        change_language(orig_lang)


def test_p2_102_103_104_system_tools_live_i18n_and_export(qapp, tmp_path: Path) -> None:
    """P2-102/103/104: Four system tools retranslate live & cleanup, export uses translated insights, HUD tooltip."""
    from atbcmder.ui.system_tools.clean_panel import CleanPanel
    from atbcmder.ui.system_tools.disk_analyze_panel import DiskAnalyzePanel
    from atbcmder.ui.system_tools.recent_changes_panel import RecentChangesPanel
    from atbcmder.ui.system_tools.status_bar_widget import StatusBarWidget
    from atbcmder.ui.system_tools.uninstall_panel import UninstallPanel

    orig_lang = current_language()
    try:
        change_language("en")
        cp = CleanPanel(whitelist_file=tmp_path / "wl.txt")
        da = DiskAnalyzePanel(target_path=str(tmp_path), auto_start=False)
        up = UninstallPanel(auto_load=False)
        rc = RecentChangesPanel()

        change_language("zh_CN")
        qapp.processEvents()
        assert up.remnants_table.horizontalHeaderItem(0).text() == tr("Remnant Path")
        assert rc.windowTitle() != "Recent Changes"

        tree = AnalyzeTree(
            root=str(tmp_path),
            total_bytes=1024,
            nodes=[AnalyzeNode(path=str(tmp_path / "a.bin"), bytes=1024, is_file=True)],
            insights=["Fallback text"],
            structured_insights=[{"code": "largest_item", "params": {"name": "a.bin", "percentage": 100.0}}],
        )
        da.set_tree_data(tree)
        out_txt = tmp_path / "disk_report.txt"
        da.export_to_txt(str(out_txt))
        exported_txt = out_txt.read_text(encoding="utf-8")
        assert "Fallback text" not in exported_txt
        assert "a.bin" in exported_txt

        hud = StatusBarWidget()
        snap = StatusSnapshot(
            cpu=CpuInfo(usage=25.0, available=True),
            memory=MemInfo(used_gb=8.0, total_gb=16.0, available=True),
            network=NetworkInfo(rx_bps=1024, tx_bps=512, interface="en0", available=True),
        )
        hud.update_status(snap)
        tip = hud.toolTip()
        assert tr("CPU") in tip
        assert tr("RAM") in tip
        assert "en0" in tip

        for w in (cp, da, up, rc, hud):
            w.close()
        qapp.processEvents()
        change_language("en")
        qapp.processEvents()
    finally:
        change_language(orig_lang)


def test_p2_30_38_66_74_76_cleanup_regressions(qapp, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """P2-30/38/66/74/76: menu QSS padding, tabbar paint under stylish, context action parenting, stub msg, zh_CN."""
    from PySide6.QtGui import QAction, QPainter
    from atbcmder.core.theme_manager import ThemeManager
    from atbcmder.ui.file_panel import FilePanel
    from atbcmder.ui.main_window import MainWindow

    qss = build_stylish_qss(resolve_tokens(AppearanceState()))
    assert "QMenu::item { padding: 5px 20px 5px 10px;" in qss
    assert "5px 28px" not in qss

    tm = ThemeManager.instance()
    orig_theme = tm.get_theme()
    try:
        tm.apply("stylish")
        panel = FilePanel(str(tmp_path))
        panel.show()
        painter_calls: list[str] = []
        orig_begin = QPainter.begin

        def _spy_begin(self, dev):
            if dev is panel.tab_bar:
                painter_calls.append(tm.get_theme())
            return orig_begin(self, dev)

        monkeypatch.setattr(QPainter, "begin", _spy_begin)
        panel.tab_bar.repaint()
        assert "stylish" not in painter_calls

        tm.apply("classic")
        panel.tab_bar.repaint()
        panel.close()
    finally:
        tm.apply(orig_theme)

    mw = MainWindow()
    try:
        import shiboken6

        for bg in (False, True):
            before_direct_ids = {
                id(a) for a in mw.findChildren(QAction, options=Qt.FindChildOption.FindDirectChildrenOnly)
            }
            menu = mw.show_context_menu(mw.left_panel, None, background=bg, exec_menu=False)
            assert menu is not None
            menu_actions = menu.findChildren(QAction)
            assert len(menu_actions) > 0
            for act in menu.actions():
                if not act.isSeparator():
                    assert act.parent() is not mw
                    sub = act.menu()
                    if sub is not None:
                        assert sub.parent() is menu
                        assert act.parent() is sub
                        for sub_act in sub.actions():
                            if not sub_act.isSeparator():
                                assert sub_act.parent() is sub
                    else:
                        assert act.parent() is menu
            after_direct_ids = {
                id(a) for a in mw.findChildren(QAction, options=Qt.FindChildOption.FindDirectChildrenOnly)
            }
            assert after_direct_ids == before_direct_ids
            menu_action_ids = {id(a) for a in menu_actions}
            shiboken6.delete(menu)
            remaining_ids = {id(a) for a in mw.findChildren(QAction)}
            assert remaining_ids.isdisjoint(menu_action_ids)

        orig_lang = current_language()
        try:
            change_language("en")
            from atbcmder.core.cmd_registry import stub_command

            # Every real command is implemented (Epic #318): use a synthetic placeholder.
            mw.command_registry.register_stub("cm_FakeRetranslationStub", description="Fake Retranslation Stub")

            @stub_command
            def cmd_FakeRetranslationStub(self) -> None:
                pass

            cmd_FakeRetranslationStub(mw)
            msg = mw.statusBar().currentMessage()
            assert "Fake Retranslation Stub" in msg and "cm_" not in msg
            mw.command_registry._commands.pop("cm_FakeRetranslationStub", None)

            change_language("zh_CN")
            assert tr("Copy (to clipboard)") == "复制到剪贴板"
            assert tr("Pack here...") == "压缩到此处..."
            assert tr("F7 New Folder") == "F7 新建文件夹"
        finally:
            change_language(orig_lang)
    finally:
        mw._i18n_unsub()
        mw.close()
