"""Tests for Approach B modal dialog polish, chrome widgets, and theme parity."""
from __future__ import annotations

import os
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QMessageBox, QPushButton

from atbcmder.core.theme_manager import ThemeManager
from atbcmder.core.theme_styles import build_stylish_qss
from atbcmder.core.theme_tokens import AppearanceState, resolve_tokens
from atbcmder.ui.connection_manager_dialog import (
    ConnectionManagerDialog,
    _ConnectionItemDelegate,
)
from atbcmder.ui.dialog_chrome import (
    DialogHeaderBar,
    FileCompareCardRow,
    FilterPillCheckBox,
    make_hairline_divider,
)
from atbcmder.ui.dialogs import DirConflictDialog, OverwriteDialog
from atbcmder.ui.diff_viewer import DiffViewerDialog
from atbcmder.ui.icons import get_alert_badge_icon, get_protocol_icon
from atbcmder.ui.sync_dirs_dlg import SyncDirsDialog
from atbcmder.utils.qmessagebox_patch import _polish_message_box


def test_stylish_qss_contains_modal_dialog_polish_selectors() -> None:
    qss = build_stylish_qss(resolve_tokens(AppearanceState()))
    for selector in (
        'QPushButton:default:hover',
        'QPushButton:default:pressed',
        'QPushButton:default:disabled',
        'QPushButton[role="destructive"]',
        'QPushButton[role="destructive"][prominent="true"]',
        'QPushButton[variant="inline"]',
        'QFrame#DialogHairline',
        'QLabel#SheetHeadingLabel',
        'QMessageBox QLabel#qt_msgbox_informativelabel',
        '#ConnectionSidebarPane',
        'QListWidget#ConnectionSidebarList',
        'QToolBar#DiffToolbar',
        'QToolBar#DiffToolbar QPushButton',
        'QLabel#DiffPaneHeader',
        'QStatusBar#DiffStatusBar',
        'QTableWidget#SyncDiffTable',
    ):
        assert selector in qss, selector


@pytest.mark.parametrize("dark", [False, True])
def test_alert_badge_and_protocol_icons_render_in_light_and_dark(
    qapp, fake_appearance_provider, monkeypatch, dark: bool
) -> None:
    fake_appearance_provider.current = AppearanceState(dark=dark)
    manager = ThemeManager(appearance_provider=fake_appearance_provider)
    monkeypatch.setattr(ThemeManager, "_instance", manager)
    manager.apply("stylish")

    for kind in ("info", "question", "warning", "critical", "conflict"):
        icon = get_alert_badge_icon(kind, 40)
        assert not icon.isNull()
        pm = icon.pixmap(40, 40)
        assert not pm.isNull()
        assert pm.width() >= 40

    for scheme in ("sftp", "ftp", "ftps", "smb", "webdav", "webdavs", "gdrive", "dropbox", "other"):
        icon = get_protocol_icon(scheme, 18)
        assert not icon.isNull()
        assert not icon.pixmap(18, 18).isNull()


def test_polish_message_box_preserves_text_and_adds_sheet_heading(
    qapp, qtbot, monkeypatch
) -> None:
    ThemeManager.instance().apply("stylish")
    parent = QLabel("host")
    qtbot.addWidget(parent)
    parent.show()
    qapp.processEvents()

    box = QMessageBox(parent)
    qtbot.addWidget(box)
    box.setWindowTitle("Confirm Action")
    box.setText("Proceed with operation?")
    box.setIcon(QMessageBox.Icon.Warning)
    box.setStandardButtons(QMessageBox.StandardButton.Ok | QMessageBox.StandardButton.Cancel)

    monkeypatch.setattr(sys, "platform", "darwin")
    _polish_message_box(box)

    # Box text must never be mutated so callers and tests remain intact.
    assert box.text() == "Proceed with operation?"
    assert not box.iconPixmap().isNull()
    assert (box.windowFlags() & Qt.WindowType.WindowType_Mask) == Qt.WindowType.Sheet
    heading = box.findChild(QLabel, "SheetHeadingLabel")
    assert heading is not None
    assert heading.text() == "Confirm Action"


def test_overwrite_and_dir_conflict_cards_and_classic_fallback(
    qapp, qtbot, tmp_path: Path
) -> None:
    src = tmp_path / "source.txt"
    dst = tmp_path / "dest.txt"
    src.write_bytes(b"x" * 2048)
    dst.write_bytes(b"y" * 128)
    os.utime(dst, (1_700_000_000, 1_700_000_000))
    os.utime(src, (1_700_010_000, 1_700_010_000))

    tm = ThemeManager.instance()
    tm.apply("stylish")

    ow = OverwriteDialog(str(src), str(dst))
    qtbot.addWidget(ow)
    assert isinstance(ow._header_bar, DialogHeaderBar)
    assert isinstance(ow._compare_cards, FileCompareCardRow)
    assert not ow._header_bar.isHidden()
    assert not ow._compare_cards.isHidden()
    assert ow.msg_label.isHidden()
    assert any(label == "Newer" for label, _ in ow._compare_cards.src_card._badges)
    assert any(label == "Larger" for label, _ in ow._compare_cards.src_card._badges)
    assert ow._compare_cards.dest_card._badges == []

    # Switching to classic restores plain msg_label cleanly.
    tm.apply("classic")
    qapp.processEvents()
    assert ow._header_bar.isHidden()
    assert ow._compare_cards.isHidden()
    assert not ow.msg_label.isHidden()

    tm.apply("stylish")
    d_src = tmp_path / "dir_a"
    d_dst = tmp_path / "dir_b"
    d_src.mkdir()
    d_dst.mkdir()
    dc = DirConflictDialog(str(d_src), str(d_dst))
    qtbot.addWidget(dc)
    assert not dc._compare_cards.isHidden()
    assert dc.msg_label.isHidden()


def test_filter_pill_checkbox_api_and_painting(qapp, qtbot) -> None:
    tm = ThemeManager.instance()
    pill = FilterPillCheckBox("Copy Right", "success")
    qtbot.addWidget(pill)
    assert pill.sizeHint().height() >= FilterPillCheckBox.PILL_HEIGHT

    toggled: list[bool] = []
    pill.toggled.connect(toggled.append)
    pill.setChecked(True)
    assert pill.isChecked() is True
    assert toggled == [True]

    for mode in ("light", "dark"):
        tm.apply("stylish", mode)
        pill.show()
        qapp.processEvents()
        assert not pill.grab().isNull()

    tm.apply("classic")
    pill.show()
    qapp.processEvents()
    assert not pill.grab().isNull()
    tm.apply("stylish")


def test_hairline_divider_properties(qapp, qtbot) -> None:
    div = make_hairline_divider()
    qtbot.addWidget(div)
    assert div.objectName() == "DialogHairline"
    assert div.height() == 1


def test_connection_manager_sidebar_delegate_and_plain_buttons(qapp, qtbot) -> None:
    ThemeManager.instance().apply("stylish")
    with patch("atbcmder.vfs.connection_manager.VFSConfig") as cfg_cls:
        cfg = MagicMock()
        cfg.get_connections.return_value = []
        cfg_cls.return_value = cfg
        dlg = ConnectionManagerDialog()
        qtbot.addWidget(dlg)

    assert isinstance(dlg._list.itemDelegate(), _ConnectionItemDelegate)
    assert dlg._list.objectName() == "ConnectionSidebarList"
    assert dlg._list.alternatingRowColors() is False
    assert dlg._btn_delete.property("role") == "destructive"
    for btn in (dlg._btn_new, dlg._btn_dup, dlg._btn_delete):
        assert isinstance(btn, QPushButton)
        assert btn.icon().isNull()
    dlg.done(0)


def test_sync_dirs_and_diff_viewer_chrome_hooks(qapp, qtbot, tmp_path: Path) -> None:
    ThemeManager.instance().apply("stylish")
    left_dir = tmp_path / "l"
    right_dir = tmp_path / "r"
    left_dir.mkdir()
    right_dir.mkdir()

    sync_dlg = SyncDirsDialog(str(left_dir), str(right_dir))
    qtbot.addWidget(sync_dlg)
    assert isinstance(sync_dlg.show_copy_right_cb, FilterPillCheckBox)
    assert sync_dlg.table.objectName() == "SyncDiffTable"
    assert sync_dlg.table.showGrid() is False
    assert sync_dlg.table.verticalHeader().isVisible() is False
    assert sync_dlg.swap_btn.property("variant") == "inline"
    sync_dlg.show()
    qapp.processEvents()
    for btn in (sync_dlg.left_browse_btn, sync_dlg.swap_btn, sync_dlg.right_browse_btn):
        assert btn.width() >= btn.sizeHint().width()
    sync_dlg.close()

    fl = tmp_path / "a.txt"
    fr = tmp_path / "b.txt"
    fl.write_text("hello\n", encoding="utf-8")
    fr.write_text("world\n", encoding="utf-8")
    diff_dlg = DiffViewerDialog(str(fl), str(fr))
    qtbot.addWidget(diff_dlg)
    assert diff_dlg._toolbar.objectName() == "DiffToolbar"
    assert diff_dlg._lbl_left.objectName() == "DiffPaneHeader"
    assert diff_dlg._lbl_right.objectName() == "DiffPaneHeader"
    assert diff_dlg._status.objectName() == "DiffStatusBar"
    diff_dlg.close()
