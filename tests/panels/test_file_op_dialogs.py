"""Regression tests for Batch 5 dialogs and cross-dialog P1 fixes."""
from __future__ import annotations

import os
import stat
from pathlib import Path
from unittest.mock import patch

import pytest
import shiboken6
from PySide6.QtCore import QCoreApplication, QEvent, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QDialogButtonBox,
    QGroupBox,
    QInputDialog,
    QLabel,
    QMessageBox,
    QPushButton,
    QStyle,
    QStyleOptionToolButton,
    QWidget,
)

from atbcmder.core.config import Config
from atbcmder.core.file_ops import FileOpResult
from atbcmder.core.i18n import safe_tr, set_language, tr
from atbcmder.core.theme_manager import ThemeManager
from atbcmder.core.theme_tokens import contrast_ratio
from atbcmder.ui.copy_dialog import CopyDialog
from atbcmder.ui.dialogs import DirConflictDialog, FileOpProgressDialog, OverwriteDialog
from atbcmder.ui.diff_viewer import DiffViewerDialog
from atbcmder.ui.multi_rename import MultiRenameDialog
from atbcmder.ui.properties_dlg import PropertiesDialog
from atbcmder.ui.search_dlg import SearchDialog
from atbcmder.core.sync_dirs_common import (
    OP_CONFLICT,
    OP_COPY_LEFT,
    OP_COPY_RIGHT,
    OP_DELETE_RIGHT,
    OP_DO_NOTHING,
    OP_EQUAL,
    SyncDiffItem,
)
from atbcmder.ui.sync_dirs_dlg import SyncDirsDialog
from atbcmder.core.sync_dirs_workers import SyncCompareWorker, SyncExecuteWorker
from atbcmder.ui.system_tools.clean_panel import CleanPanel
from atbcmder.ui.system_tools.recent_changes_panel import RecentChangesPanel
from atbcmder.ui.system_tools.system_status_panel import SystemStatusPanel
from atbcmder.ui.system_tools.translation import remember_translation, retranslate_widgets
from atbcmder.ui.system_tools.uninstall_panel import UninstallPanel


@pytest.fixture(autouse=True)
def _restore_i18n_and_theme():
    tm = ThemeManager.instance()
    orig_theme = tm.get_theme()
    set_language("en")
    yield
    set_language("en")
    tm.apply(orig_theme)


def _flush_deleted_widgets() -> None:
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    QCoreApplication.processEvents()


# ---------------------------------------------------------------------------
# P1-39: CopyDialog browse button visibility & Queue dropdown padding
# ---------------------------------------------------------------------------


def test_p1_39_copy_dialog_browse_and_queue_tool_geometry(qapp, qtbot) -> None:
    ThemeManager.instance().apply("stylish")
    dlg = CopyDialog(["/tmp/source.txt"], "/tmp/dest")
    qtbot.addWidget(dlg)
    dlg.show()
    qapp.processEvents()

    assert dlg.browse_btn.maximumWidth() > 30
    assert dlg.browse_btn.minimumWidth() >= 34
    assert dlg.browse_btn.width() >= 34
    assert dlg.browse_btn.autoDefault() is False
    cr = dlg.browse_btn.contentsRect()
    assert cr.width() >= dlg.browse_btn.fontMetrics().horizontalAdvance("...")

    opt = QStyleOptionToolButton()
    dlg.queue_tool.initStyleOption(opt)
    menu_rect = dlg.queue_tool.style().subControlRect(
        QStyle.ComplexControl.CC_ToolButton,
        opt,
        QStyle.SubControl.SC_ToolButtonMenu,
        dlg.queue_tool,
    )
    text_width = dlg.queue_tool.fontMetrics().horizontalAdvance(dlg.queue_tool.text())
    assert menu_rect.left() > text_width + 8

    set_language("zh_CN")
    dlg.retranslate_ui()
    assert dlg.queue_tool.text() == safe_tr("Add to Queue #%d", 1)
    actions = dlg.queue_tool.menu().actions()
    assert [a.text() for a in actions[:3]] == [safe_tr("Queue #%d", n) for n in (1, 2, 3)]
    dlg.close()


# ---------------------------------------------------------------------------
# P1-41: FileOpProgressDialog range restoration, active label & bg_btn i18n
# ---------------------------------------------------------------------------


def test_p1_41_file_op_progress_dialog_restores_range_and_retranslate(qapp, qtbot) -> None:
    dlg = FileOpProgressDialog("Copy")
    qtbot.addWidget(dlg)

    set_language("en")
    assert dlg.file_label.text() == "Initializing..."
    assert dlg.bg_btn.text() == "Background"

    # Retranslate before progress starts should translate initial labels and bg_btn
    set_language("zh_CN")
    dlg.retranslate_ui()
    assert dlg.file_label.text() == tr("Initializing...")
    assert dlg.bg_btn.text() == tr("Background")

    # Indeterminate -> determinate recovery via update_progress
    dlg.update_progress("scan.txt", 0, 0)
    assert dlg.progress_bar.maximum() == 0
    dlg.update_progress("file_a.txt", 3, 4)
    assert dlg.progress_bar.maximum() == 100
    assert dlg.progress_bar.value() == 75

    # Indeterminate -> determinate recovery via update_progress_detailed
    dlg.update_progress("scan2.txt", 0, 0)
    assert dlg.progress_bar.maximum() == 0
    dlg.update_progress_detailed("active_copy.bin", 25.0, 100.0, 1, 2, 512.0, 3.0)
    assert dlg.progress_bar.maximum() == 100
    assert dlg.progress_bar.value() == 25

    # Zero-byte detailed progress also leaves indeterminate mode cleanly
    dlg.update_progress("scan3.txt", 0, 0)
    assert dlg.progress_bar.maximum() == 0
    dlg.update_progress_detailed("empty.txt", 0.0, 0.0, 1, 1, 0.0, 0.0)
    assert dlg.progress_bar.maximum() == 100
    assert dlg.progress_bar.value() == 0

    # Retranslation during active work must NOT clobber active file_label
    active_before = dlg.file_label.text()
    assert "empty.txt" in active_before
    set_language("en")
    dlg.retranslate_ui()
    assert dlg.file_label.text() == active_before
    assert dlg.bg_btn.text() == "Background"
    dlg.close()


def test_file_op_progress_dialog_long_path_does_not_clip_buttons(qapp, qtbot) -> None:
    dlg = FileOpProgressDialog("Copy")
    qtbot.addWidget(dlg)
    dlg.show()
    qtbot.waitExposed(dlg)
    width_before = dlg.width()

    long_path = "/Volumes/NASPool/work/" + "very_long_directory_name/" * 12 + "archive.zip"
    dlg.enable_detailed_metrics(True)
    dlg.update_progress_detailed(long_path, 67.0, 136.0, 0, 1, 17.58e6, 3.0)
    qapp.processEvents()

    # Long path stays on one line (elided) and never widens the dialog.
    assert dlg.width() == width_before
    assert dlg.file_label.text().endswith(long_path)
    assert long_path in dlg.file_label.toolTip()
    assert dlg.file_label.height() <= dlg.file_label.fontMetrics().height() * 2

    # Dialog grew to fit the newly visible metrics row and buttons.
    assert dlg.height() >= dlg.layout().minimumSize().height()
    for btn in (dlg.pause_btn, dlg.bg_btn, dlg.cancel_btn):
        bottom = btn.mapTo(dlg, btn.rect().bottomLeft()).y()
        assert bottom <= dlg.height()
    dlg.close()


def test_file_op_progress_dialog_bar_fits_percentage_text(qapp, qtbot) -> None:
    tm = ThemeManager.instance()
    prev_theme = tm.get_theme()
    try:
        for theme in ("stylish", "classic"):
            tm.apply(theme)
            dlg = FileOpProgressDialog("Copy")
            qtbot.addWidget(dlg)
            dlg.show()
            qapp.processEvents()
            bar = dlg.progress_bar
            assert bar.isTextVisible() is True
            assert bar.minimumHeight() >= 22
            assert bar.maximumHeight() > 100
            assert bar.height() >= bar.fontMetrics().height() + 4
            dlg.close()
    finally:
        tm.apply(prev_theme)


# ---------------------------------------------------------------------------
# P1-42: DirConflictDialog / OverwriteDialog HTML escaping & lstat
# ---------------------------------------------------------------------------


def test_p1_42_conflict_dialogs_escape_html_and_use_lstat(qapp, qtbot, tmp_path: Path) -> None:
    evil_src = str(tmp_path / "<b>bad&src</b>.txt")
    evil_dest = str(tmp_path / '<img src="x">dest')

    dir_dlg = DirConflictDialog(evil_src, evil_dest)
    qtbot.addWidget(dir_dlg)
    dir_txt = dir_dlg.msg_label.text()
    assert "&lt;b&gt;bad&amp;src&lt;/b&gt;.txt" in dir_txt
    assert "&lt;img src=&quot;x&quot;&gt;dest" in dir_txt
    assert "<b>bad&src</b>" not in dir_txt
    dir_dlg.close()

    # Broken symlink: os.stat would fail with FileNotFoundError, os.lstat succeeds
    broken_link = tmp_path / "broken_<b&link>"
    broken_link.symlink_to(tmp_path / "missing_target")
    real_dest = tmp_path / "existing&file.txt"
    real_dest.write_text("payload", encoding="utf-8")

    set_language("zh_CN")
    ow_dlg = OverwriteDialog(str(broken_link), str(real_dest))
    qtbot.addWidget(ow_dlg)
    ow_txt = ow_dlg.msg_label.text()
    assert "broken_&lt;b&amp;link&gt;" in ow_txt
    assert "existing&amp;file.txt" in ow_txt
    assert tr("bytes") in ow_txt
    # Broken symlink lstat provides size/timestamp rather than "(unknown)"
    assert ow_txt.count(tr("(unknown)")) == 0
    ow_dlg.close()


# ---------------------------------------------------------------------------
# P1-43: Cancelling Rename prompt in OverwriteDialog preserves state
# ---------------------------------------------------------------------------


def test_p1_43_overwrite_dialog_cancel_rename_keeps_dialog_open(
    qapp, qtbot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    s = tmp_path / "a.txt"
    d = tmp_path / "b.txt"
    s.write_text("1", encoding="utf-8")
    d.write_text("2", encoding="utf-8")

    dlg = OverwriteDialog(str(s), str(d))
    qtbot.addWidget(dlg)

    accepted = []
    monkeypatch.setattr(dlg, "accept", lambda: accepted.append(True))
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **kw: ("ignored.txt", False))

    dlg._resolve("rename_copied")
    assert dlg.resolution == "cancel"
    assert accepted == []

    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **kw: ("custom.txt", True))
    dlg._resolve("rename_copied")
    assert dlg.resolution == "rename:custom.txt"
    assert accepted == [True]
    dlg.close()


# ---------------------------------------------------------------------------
# P1-81: Escaping literal '&' as '&&' across dialogs and system tools
# ---------------------------------------------------------------------------


def test_p1_81_unescaped_ampersands_escaped_and_retranslated_idempotently(
    qapp, qtbot, tmp_path: Path
) -> None:
    f = tmp_path / "a.txt"
    f.write_text("1", encoding="utf-8")

    mr = MultiRenameDialog([str(f)])
    qtbot.addWidget(mr)
    assert mr.fr_group.title() == "Find && Replace"
    set_language("zh_CN")
    mr.retranslate_ui()
    assert mr.fr_group.title() == "查找和替换"
    set_language("en")
    mr.retranslate_ui()
    assert mr.fr_group.title() == "Find && Replace"
    mr.close()

    uninstall = UninstallPanel()
    qtbot.addWidget(uninstall)
    assert uninstall.delete_button.text() == "Delete App && Remnants"
    uninstall.retranslate_ui()
    assert uninstall.delete_button.text() == "Delete App && Remnants"
    set_language("zh_CN")
    uninstall.retranslate_ui()
    assert uninstall.delete_button.text() == "删除应用程序及残留"
    set_language("en")
    uninstall.retranslate_ui()
    assert uninstall.delete_button.text() == "Delete App && Remnants"
    uninstall.close()

    status = SystemStatusPanel()
    qtbot.addWidget(status)
    assert status.net_section.title() == "Network && Hardware"
    set_language("zh_CN")
    status.retranslate_ui()
    assert status.net_section.title() == "网络与硬件"
    set_language("en")
    status.retranslate_ui()
    assert status.net_section.title() == "Network && Hardware"
    status.close()

    # Helper idempotency on QPushButton and QGroupBox
    host = QWidget()
    qtbot.addWidget(host)
    btn = remember_translation(QPushButton(tr("Find & Replace").replace("&", "&&"), host), "Find & Replace")
    grp = remember_translation(QGroupBox(tr("Network & Hardware").replace("&", "&&"), host), "Network & Hardware")
    lbl = remember_translation(QLabel(tr("Application Details & Leftovers"), host), "Application Details & Leftovers")
    retranslate_widgets(host)
    retranslate_widgets(host)
    assert btn.text() == "Find && Replace"
    assert grp.title() == "Network && Hardware"
    assert lbl.text() == "Application Details & Leftovers"


# ---------------------------------------------------------------------------
# P1-82: MultiRenameDialog case-insensitive backslash replacement
# ---------------------------------------------------------------------------


def test_p1_82_multi_rename_case_insensitive_backslash_literal(qapp, qtbot, tmp_path: Path) -> None:
    f = tmp_path / "Alpha.txt"
    f.write_text("1", encoding="utf-8")
    dlg = MultiRenameDialog([str(f)])
    qtbot.addWidget(dlg)

    dlg.find_edit.setText("alpha")
    dlg.replace_edit.setText(r"\1\g<0>\n\\")
    dlg.chk_regex.setChecked(False)
    dlg.chk_case.setChecked(False)
    dlg.update_preview()
    assert dlg.table.item(0, 1).text() == r"\1\g<0>\n\\.txt"
    dlg.close()


# ---------------------------------------------------------------------------
# P1-83: MultiRenameDialog invalid names & filepath sync after partial/full rename
# ---------------------------------------------------------------------------


def test_p1_83_multi_rename_invalid_names_and_filepath_sync(
    qapp, qtbot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    f1 = tmp_path / "one.txt"
    f2 = tmp_path / "two.txt"
    f1.write_text("1", encoding="utf-8")
    f2.write_text("2", encoding="utf-8")

    dlg = MultiRenameDialog([str(f1), str(f2)])
    qtbot.addWidget(dlg)

    for bad_name in ("sub/bad", r"sub\bad", ".", "..", "   "):
        dlg.name_mask.setText(bad_name)
        dlg.ext_mask.setText("")
        dlg._preview_rename()
        assert not dlg.start_btn.isEnabled(), f"Expected start_btn disabled for {bad_name!r}"

    # Direct _start_rename refuses invalid names even if forced
    with patch.object(QMessageBox, "warning") as mock_warn:
        dlg._start_rename()
        assert mock_warn.called

    # Partial failure: row 0 succeeds, row 1 fails -> filepaths[0] must stay synced
    dlg.name_mask.setText("renamed_[N]")
    dlg.ext_mask.setText("[E]")
    dlg._preview_rename()
    assert dlg.start_btn.isEnabled()

    from atbcmder.ui import multi_rename as mr_mod

    real_rename = mr_mod.rename_file

    def partial_rename(src: str, dst: str) -> FileOpResult:
        if os.path.basename(src) == "two.txt":
            return FileOpResult(False, "Permission denied")
        return real_rename(src, dst)

    monkeypatch.setattr(mr_mod, "rename_file", partial_rename)
    with patch.object(QMessageBox, "warning") as mock_warn, patch.object(QMessageBox, "information"):
        dlg._start_rename()
        assert mock_warn.called

    expected_new_0 = str(tmp_path / "renamed_one.txt")
    assert os.path.exists(expected_new_0)
    assert not f1.exists()
    assert f2.exists()
    assert dlg.filepaths[0] == expected_new_0
    assert dlg.table.item(0, 0).text() == "renamed_one.txt"
    assert dlg.filepaths[1] == str(f2)

    # Subsequent preview reads updated filepaths[0] rather than stale one.txt
    dlg.name_mask.setText("[N]")
    dlg._preview_rename()
    assert dlg.table.item(0, 1).text() == "renamed_one.txt"
    assert dlg.table.item(1, 1).text() == "two.txt"
    dlg.close()


# ---------------------------------------------------------------------------
# P1-98, P1-99, P1-100: PropertiesDialog layout/i18n, OSError resilience, special bits & symlinks
# ---------------------------------------------------------------------------


def test_p1_98_properties_path_label_height_and_translated_bytes(
    qapp, qtbot, tmp_path: Path
) -> None:
    nested = tmp_path / "Projects" / "deep_package_folder"
    nested.mkdir(parents=True)
    target = nested / "sample_app_with_descenders_g_j_p_y.py"
    target.write_text("print('hi')\n", encoding="utf-8")

    set_language("zh_CN")
    dlg = PropertiesDialog(str(target))
    qtbot.addWidget(dlg)
    dlg.show()
    qapp.processEvents()

    hfw = dlg.path_lbl.heightForWidth(dlg.path_lbl.width())
    assert dlg.path_lbl.height() >= hfw
    assert dlg.path_lbl.height() >= dlg.path_lbl.fontMetrics().height() + 4
    assert "字节" in dlg.size_value_lbl.text()

    set_language("en")
    dlg.retranslate_ui()
    assert "bytes" in dlg.size_value_lbl.text()
    dlg.close()


def test_p1_99_properties_dialog_complete_widgets_on_oserror(
    qapp, qtbot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    missing = tmp_path / "does_not_exist.txt"
    called_crit = []
    monkeypatch.setattr(QMessageBox, "critical", lambda *a, **kw: called_crit.append(a))

    dlg = PropertiesDialog(str(missing))
    qtbot.addWidget(dlg)
    assert called_crit == []
    assert dlg.size_value_lbl.text() == "N/A"
    assert dlg.btime_value_lbl.text() == "N/A"
    assert dlg.mtime_value_lbl.text() == "N/A"
    assert dlg.atime_value_lbl.text() == "N/A"
    assert dlg.perm_group.isEnabled() is False
    assert dlg.btn_box is not None

    set_language("zh_CN")
    dlg.retranslate_ui()
    assert dlg.size_value_lbl.text() == tr("N/A")
    dlg.accept()


def test_p1_100_properties_special_mode_bits_and_symlink_chmod_guard(
    qapp, qtbot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    f = tmp_path / "suid_script.sh"
    f.write_text("#!/bin/sh\n", encoding="utf-8")
    real_stat = os.stat
    chmod_calls: list[tuple[str, int]] = []

    class FakeStat:
        def __init__(self, base: os.stat_result) -> None:
            self.st_size = base.st_size
            self.st_mtime = base.st_mtime
            self.st_atime = base.st_atime
            self.st_birthtime = getattr(base, "st_birthtime", base.st_mtime)
            self.st_mode = stat.S_IFREG | 0o4755

    monkeypatch.setattr(os, "stat", lambda p, *a, **kw: FakeStat(real_stat(p, *a, **kw)))
    monkeypatch.setattr(os, "chmod", lambda p, m: chmod_calls.append((str(p), m)))

    dlg = PropertiesDialog(str(f))
    qtbot.addWidget(dlg)
    assert dlg.octal_input.text() == "4755"
    dlg.chk_other_write.setChecked(True)
    assert dlg.octal_input.text() == "4757"
    dlg.accept()
    assert chmod_calls == [(str(f), 0o4757)]

    # Editing octal input directly also updates special bits
    dlg2 = PropertiesDialog(str(f))
    qtbot.addWidget(dlg2)
    dlg2.octal_input.setText("2750")
    dlg2.accept()
    assert chmod_calls[-1] == (str(f), 0o2750)

    # Symlink: disable perm_group and never follow symlink with os.chmod
    monkeypatch.undo()
    target = tmp_path / "target.txt"
    target.write_text("target", encoding="utf-8")
    os.chmod(target, 0o644)
    link = tmp_path / "link.txt"
    link.symlink_to(target)

    chmod_calls.clear()
    monkeypatch.setattr(os, "chmod", lambda p, m: chmod_calls.append((str(p), m)))
    link_dlg = PropertiesDialog(str(link))
    qtbot.addWidget(link_dlg)
    assert link_dlg.perm_group.isEnabled() is False
    link_dlg.accept()
    assert chmod_calls == []


# ---------------------------------------------------------------------------
# P1-103: Auxiliary buttons never steal default-button styling
# ---------------------------------------------------------------------------


def test_p1_103_auxiliary_buttons_do_not_steal_default(qapp, qtbot, tmp_path: Path) -> None:
    ThemeManager.instance().apply("stylish")

    sd = SearchDialog(str(tmp_path))
    qtbot.addWidget(sd)
    sd.show()
    qapp.processEvents()
    for btn in (sd.browse_btn, sd.deep_scan_btn, sd.view_btn, sd.edit_btn, sd.go_to_btn, sd.feed_to_listbox_btn):
        assert btn.autoDefault() is False
        assert btn.isDefault() is False
    assert sd.search_btn.isDefault() is False
    assert sd.search_btn.autoDefault() is False
    assert sd.search_btn.objectName() == "primaryButton"
    sd.close()

    left = tmp_path / "l"
    right = tmp_path / "r"
    left.mkdir()
    right.mkdir()
    sdd = SyncDirsDialog(str(left), str(right))
    qtbot.addWidget(sdd)
    sdd.show()
    qapp.processEvents()
    close_btn = sdd.btn_box.button(QDialogButtonBox.StandardButton.Close)
    for btn in (sdd.left_browse_btn, sdd.swap_btn, sdd.right_browse_btn, sdd.sync_btn, sdd.stop_btn, close_btn):
        assert btn is not None
        assert btn.autoDefault() is False
        assert btn.isDefault() is False
    assert sdd.compare_btn.isDefault() is True
    sdd.close()

    f_l = tmp_path / "dl.txt"
    f_r = tmp_path / "dr.txt"
    f_l.write_text("a\n", encoding="utf-8")
    f_r.write_text("b\n", encoding="utf-8")
    dv = DiffViewerDialog(str(f_l), str(f_r))
    qtbot.addWidget(dv)
    dv.show()
    qapp.processEvents()
    for btn in (
        dv._btn_save_left, dv._btn_save_right,
        dv._btn_copy_l2r, dv._btn_copy_r2l,
        dv._btn_first, dv._btn_prev, dv._btn_next, dv._btn_last, dv._btn_refresh,
    ):
        assert btn.autoDefault() is False
        assert btn.isDefault() is False
    dv.close()

    cp = CleanPanel(whitelist_file=tmp_path / "whitelist")
    qtbot.addWidget(cp)
    cp.show()
    qapp.processEvents()
    for btn in (
        cp.whitelist_button, cp.btn_open_fda, cp.btn_check_fda,
        cp.btn_reveal_finder, cp.btn_open_in_panel, cp.execute_button, cp.close_button,
    ):
        assert btn.autoDefault() is False
        assert btn.isDefault() is False
    assert cp.scan_button.isDefault() is True
    cp.close()


# ---------------------------------------------------------------------------
# P1-105: SyncDirsDialog & RecentChangesPanel column 3 header widths
# ---------------------------------------------------------------------------


def test_p1_105_sync_dirs_and_recent_changes_column3_header_width(
    qapp, qtbot, tmp_path: Path
) -> None:
    left = tmp_path / "l"
    right = tmp_path / "r"
    left.mkdir()
    right.mkdir()

    # Legacy narrow config width must be lifted to >= 96
    Config().set("sync_dirs", "col_widths", [0, 90, 150, 60, 150, 90, 160])
    sdd = SyncDirsDialog(str(left), str(right))
    qtbot.addWidget(sdd)
    assert sdd.table.columnWidth(3) >= 96
    fm_s = sdd.table.horizontalHeader().fontMetrics()
    assert sdd.table.columnWidth(3) >= fm_s.horizontalAdvance(sdd.table.horizontalHeaderItem(3).text()) + 20
    set_language("zh_CN")
    sdd.retranslate_ui()
    assert sdd.table.columnWidth(3) >= 96
    assert sdd.table.columnWidth(3) >= fm_s.horizontalAdvance(sdd.table.horizontalHeaderItem(3).text()) + 20
    sdd.close()

    set_language("en")
    rcp = RecentChangesPanel()
    qtbot.addWidget(rcp)
    fm_r = rcp.tree.horizontalHeader().fontMetrics()
    en_text = rcp.model.headerData(3, Qt.Orientation.Horizontal)
    assert rcp.tree.columnWidth(3) >= 200
    assert rcp.tree.columnWidth(3) >= fm_r.horizontalAdvance(en_text) + 20
    set_language("zh_CN")
    rcp.retranslate_ui()
    zh_text = rcp.model.headerData(3, Qt.Orientation.Horizontal)
    assert rcp.tree.columnWidth(3) >= fm_r.horizontalAdvance(zh_text) + 20
    rcp.close()


# ---------------------------------------------------------------------------
# P1-106: SyncDirsDialog theme-aware table row colors & live ThemeChange refresh
# ---------------------------------------------------------------------------


def test_p1_106_sync_dirs_dark_mode_colors_and_live_refresh(
    qapp, qtbot, tmp_path: Path
) -> None:
    tm = ThemeManager.instance()
    tm.apply("light")
    left = tmp_path / "l"
    right = tmp_path / "r"
    left.mkdir()
    right.mkdir()

    dlg = SyncDirsDialog(str(left), str(right))
    dlg._set_diffs([
        SyncDiffItem("cr.txt", OP_COPY_RIGHT, "Copy", str(left / "cr.txt"), str(right / "cr.txt"), left_size=10),
        SyncDiffItem("cl.txt", OP_COPY_LEFT, "Copy", str(left / "cl.txt"), str(right / "cl.txt"), right_size=10),
        SyncDiffItem("dr.txt", OP_DELETE_RIGHT, "Del", str(left / "dr.txt"), str(right / "dr.txt"), right_size=10),
        SyncDiffItem("cf.txt", OP_CONFLICT, "Conf", str(left / "cf.txt"), str(right / "cf.txt"), left_size=10, right_size=20),
        SyncDiffItem("dn.txt", OP_DO_NOTHING, "Skip", str(left / "dn.txt"), str(right / "dn.txt"), left_size=10, right_size=20),
        SyncDiffItem("eq.txt", OP_EQUAL, "Eq", str(left / "eq.txt"), str(right / "eq.txt"), left_size=10, right_size=10),
    ])
    dlg.show_equal_cb.setChecked(True)
    dlg._apply_display_filter()
    assert dlg.table.item(0, 0).foreground().color() == QColor(0, 128, 0)

    tm.apply("dark")
    qapp.processEvents()
    dark_surface = tm.tokens().surface
    for row in range(dlg.table.rowCount()):
        for col in range(dlg.table.columnCount()):
            fg = dlg.table.item(row, col).foreground().color()
            assert fg.lightness() > 110, f"Row {row} col {col} too dark: {fg.name()}"
            assert contrast_ratio(fg.name(), dark_surface) >= 4.5

    dlg.close()
    _flush_deleted_widgets()
    assert not shiboken6.isValid(dlg)
    # Emitting theme_changed after close must not hit deleted wrapper
    tm.theme_changed.emit("light")


# ---------------------------------------------------------------------------
# P1-107: SyncDirsDialog._on_asymmetric_changed guards
# ---------------------------------------------------------------------------


def test_p1_107_sync_dirs_asymmetric_preserves_equal_and_respects_ignore_date_and_tolerance(
    qapp, qtbot, tmp_path: Path
) -> None:
    left = tmp_path / "l"
    right = tmp_path / "r"
    left.mkdir()
    right.mkdir()

    dlg = SyncDirsDialog(str(left), str(right))
    qtbot.addWidget(dlg)
    dlg.ignore_date_cb.setChecked(False)

    d_equal_newer_right = SyncDiffItem(
        "eq_by_content.txt", OP_EQUAL, "Equal",
        str(left / "eq_by_content.txt"), str(right / "eq_by_content.txt"),
        left_size=10, left_mtime=50.0, right_size=10, right_mtime=100.0,
        original_operation=OP_EQUAL,
    )
    d_conflict_within_tol = SyncDiffItem(
        "tol_conflict.txt", OP_CONFLICT, "Conflict (same time, different content)",
        str(left / "tol_conflict.txt"), str(right / "tol_conflict.txt"),
        left_size=10, left_mtime=100.0, right_size=12, right_mtime=100.5,
        original_operation=OP_CONFLICT,
    )
    d_right_newer = SyncDiffItem(
        "newer_r.txt", OP_COPY_LEFT, "Right is newer",
        str(left / "newer_r.txt"), str(right / "newer_r.txt"),
        left_size=10, left_mtime=50.0, right_size=10, right_mtime=100.0,
        original_operation=OP_COPY_LEFT,
    )
    dlg._set_diffs([d_equal_newer_right, d_conflict_within_tol, d_right_newer])

    dlg.asymmetric_cb.setChecked(True)
    assert dlg.diffs[0].operation == OP_EQUAL
    assert dlg.diffs[1].operation == OP_CONFLICT
    assert dlg.diffs[2].operation == OP_DO_NOTHING

    dlg.asymmetric_cb.setChecked(False)
    assert dlg.diffs[0].operation == OP_EQUAL
    assert dlg.diffs[1].operation == OP_CONFLICT
    assert dlg.diffs[2].operation == OP_COPY_LEFT

    # When ignore_date is checked, differing two-sided conflict must NOT convert to copy
    d_ignore_date_conflict = SyncDiffItem(
        "ignored_date.txt", OP_CONFLICT, "Different (date ignored)",
        str(left / "ignored_date.txt"), str(right / "ignored_date.txt"),
        left_size=10, left_mtime=50.0, right_size=20, right_mtime=200.0,
        original_operation=OP_CONFLICT,
    )
    dlg._set_diffs([d_ignore_date_conflict])
    dlg.ignore_date_cb.setChecked(True)
    dlg.asymmetric_cb.setChecked(True)
    assert dlg.diffs[0].operation == OP_CONFLICT
    dlg.asymmetric_cb.setChecked(False)
    assert dlg.diffs[0].operation == OP_CONFLICT
    dlg.close()


# ---------------------------------------------------------------------------
# P1-108: SyncExecuteWorker OSError pre-check & per-diff snapshot_captured
# ---------------------------------------------------------------------------


def test_p1_108_sync_execute_precheck_oserror_and_per_diff_snapshot_captured(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    left = tmp_path / "l"
    right = tmp_path / "r"
    left.mkdir()
    right.mkdir()

    bad = left / "aa_bad.txt"
    good = left / "zz_good.txt"
    bad.write_text("bad", encoding="utf-8")
    good.write_text("good", encoding="utf-8")

    # Test per-diff snapshot_captured in SyncCompareWorker
    from atbcmder.core import sync_dirs_workers as sdw

    real_snapshot = sdw._path_snapshot

    def flaky_snapshot(path: str, cancel_check=None):
        if os.path.basename(path) == "aa_bad.txt":
            raise PermissionError("unreadable snapshot")
        return real_snapshot(path, cancel_check)

    monkeypatch.setattr(sdw, "_path_snapshot", flaky_snapshot)
    comp = SyncCompareWorker(str(left), str(right), True, False, False)
    captured: list[list[SyncDiffItem]] = []
    comp.finished_compare.connect(captured.append)
    comp.run()
    monkeypatch.undo()

    assert len(captured) == 1
    by_name = {d.rel_path: d for d in captured[0]}
    assert by_name["aa_bad.txt"].snapshot_captured is False
    assert by_name["zz_good.txt"].snapshot_captured is True

    # Test SyncExecuteWorker type-conflict pre-check handles OSError and emits finished_sync
    (right / "zz_good.txt").write_text("old", encoding="utf-8")
    diff = SyncDiffItem(
        "zz_good.txt", OP_COPY_RIGHT, "Copy",
        str(good), str(right / "zz_good.txt"),
        left_size=4, right_size=3,
    )
    real_lstat = os.lstat

    def failing_lstat(path, *args, **kwargs):
        if os.path.basename(str(path)) == "zz_good.txt":
            raise PermissionError("stat blocked")
        return real_lstat(path, *args, **kwargs)

    monkeypatch.setattr(os, "lstat", failing_lstat)
    worker = SyncExecuteWorker([diff], str(left), str(right), allow_type_replacement=False)
    finished: list[tuple[bool, str, int]] = []
    worker.finished_sync.connect(lambda ok, msg, errs: finished.append((ok, msg, errs)))
    worker.run()

    assert len(finished) == 1
    assert finished[0][0] is False
    assert finished[0][2] == 1
    assert any("stat blocked" in e for e in worker.errors)


# ---------------------------------------------------------------------------
# Conflict dialogs must not attach as a Sheet behind FileOpProgressDialog
# ---------------------------------------------------------------------------


def test_foreground_conflict_dialogs_parent_to_visible_progress_dialog(
    qapp, qtbot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from types import SimpleNamespace
    from PySide6.QtCore import Signal
    from atbcmder.ui.main_window_file_ops import FileOperationsMixin
    from atbcmder.ui.main_window_support import TrashUnavailableDialog
    from atbcmder.utils import qmessagebox_patch

    monkeypatch.setattr(qmessagebox_patch.sys, "platform", "darwin")

    class _Host(FileOperationsMixin, QWidget):
        def __init__(self) -> None:
            super().__init__()
            self._worker_dialogs: dict = {}
            self._op_worker = None
            self._op_dialog = None

    class _Worker(QWidget):
        conflict = Signal(str, str)
        dir_conflict = Signal(str, str)
        trash_err = Signal(str, str)

        def __init__(self) -> None:
            super().__init__()
            self.resolved: list[tuple] = []

        def resolve_conflict(self, choice: str) -> None:
            self.resolved.append(("conflict", choice))

        def resolve_dir_conflict(self, choice: str) -> None:
            self.resolved.append(("dir_conflict", choice))

        def resolve_no_trash(self, choice: str, apply_to_all: bool) -> None:
            self.resolved.append(("no_trash", choice, apply_to_all))

    src = tmp_path / "src.txt"
    dst = tmp_path / "dst.txt"
    src.write_text("a", encoding="utf-8")
    dst.write_text("b", encoding="utf-8")
    sdir = tmp_path / "sdir"
    ddir = tmp_path / "ddir"
    sdir.mkdir()
    ddir.mkdir()

    host = _Host()
    qtbot.addWidget(host)
    worker = _Worker()
    qtbot.addWidget(worker)
    progress = FileOpProgressDialog("Move Progress", host)
    qtbot.addWidget(progress)
    host._worker_dialogs[worker] = progress
    progress.show()

    seen: list[tuple[str, QWidget | None, bool]] = []

    def _capture_overwrite(self):
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)
        seen.append(("overwrite", self.parentWidget(), self.windowType() == Qt.WindowType.Sheet))
        self.resolution = "overwrite"
        return 1

    def _capture_dir(self):
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)
        seen.append(("dir", self.parentWidget(), self.windowType() == Qt.WindowType.Sheet))
        self.resolution = "merge"
        return 1

    def _capture_trash(self):
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)
        seen.append(("trash", self.parentWidget(), self.windowType() == Qt.WindowType.Sheet))
        self.resolution = "delete"
        self.apply_to_all = True
        return 1

    monkeypatch.setattr(OverwriteDialog, "exec", _capture_overwrite)
    monkeypatch.setattr(DirConflictDialog, "exec", _capture_dir)
    monkeypatch.setattr(TrashUnavailableDialog, "exec", _capture_trash)

    worker.conflict.connect(host._on_conflict_detected)
    worker.dir_conflict.connect(host._on_dir_conflict_detected)
    worker.trash_err.connect(host._on_trash_unavailable)
    try:
        worker.conflict.emit(str(src), str(dst))
        worker.dir_conflict.emit(str(sdir), str(ddir))
        worker.trash_err.emit(str(src), "no trash")

        assert seen == [
            ("overwrite", progress, False),
            ("dir", progress, False),
            ("trash", progress, False),
        ]
        assert worker.resolved == [
            ("conflict", "overwrite"),
            ("dir_conflict", "merge"),
            ("no_trash", "delete", True),
        ]

        # When progress dialog is hidden (backgrounded) and no modal dialog is active,
        # fallback to host and present as a sheet on macOS.
        progress.hide()
        seen.clear()
        worker.resolved.clear()
        worker.conflict.emit(str(src), str(dst))
        assert seen == [("overwrite", host, True)]
        assert worker.resolved == [("conflict", "overwrite")]

        # Queue conflict while another modal dialog is active must NOT be a sheet on host.
        from PySide6.QtWidgets import QApplication

        monkeypatch.setattr(QApplication, "activeModalWidget", staticmethod(lambda: progress))
        seen.clear()
        worker.resolved.clear()
        task = SimpleNamespace(worker=worker)
        host._on_queue_conflict_detected(task, str(src), str(dst))
        assert seen == [("overwrite", host, False)]
        assert worker.resolved == [("conflict", "overwrite")]
    finally:
        progress.close()
