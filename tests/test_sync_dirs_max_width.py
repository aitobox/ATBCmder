"""Tests for SyncDirsDialog maximum width constraints and status label sizing."""
from __future__ import annotations

import pytest
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QSizePolicy

from atbcmder.core.config import Config
from atbcmder.ui.sync_dirs_dlg import SyncDirsDialog


def test_sync_dirs_dialog_maximum_width_constraint(qapp, tmp_path):
    """SyncDirsDialog must set maximumWidth between 1200 and 1600 based on screen geometry."""
    dlg = SyncDirsDialog(str(tmp_path / "left"), str(tmp_path / "right"))
    max_w = dlg.maximumWidth()
    screen = dlg.screen() or QGuiApplication.primaryScreen()
    screen_w = screen.availableGeometry().width() if screen else 1920
    base_min_w = max(1200, dlg.minimumSizeHint().width())
    expected_max = min(1600, max(base_min_w, int(screen_w * 0.9)))
    assert max_w == expected_max
    assert 1200 <= max_w <= 1600


def test_sync_dirs_status_label_wrap_and_size_policy(qapp, tmp_path):
    """status_lbl must enable wordWrap and use Ignored horizontal size policy."""
    dlg = SyncDirsDialog(str(tmp_path / "left"), str(tmp_path / "right"))
    assert dlg.status_lbl.wordWrap() is True
    assert dlg.status_lbl.sizePolicy().horizontalPolicy() == QSizePolicy.Policy.Ignored


def test_sync_dirs_long_status_text_does_not_expand_dialog(qapp, tmp_path):
    """An ultra-long unbroken status string must not expand minimumSizeHint beyond max width."""
    dlg = SyncDirsDialog(str(tmp_path / "left"), str(tmp_path / "right"))
    initial_hint_w = dlg.minimumSizeHint().width()

    # Long text with multiple directory segments and long unbroken token
    long_status = (
        "Comparing: /var/folders/very_long_path_segment_without_spaces_1234567890/"
        * 10
        + "extreme_file_name_without_spaces_abcdefghijklmnopqrstuvwxyz1234567890.dat"
    )
    dlg.status_lbl.setText(long_status)

    hint_w = dlg.minimumSizeHint().width()
    assert hint_w <= dlg.maximumWidth()
    # Ensure minimum size hint did not balloon
    assert hint_w <= initial_hint_w + 50


def test_sync_dirs_load_settings_clamps_excessive_width(qapp, tmp_path):
    """_load_settings must clamp saved window_width to maximumWidth."""
    cfg = Config()
    cfg.set("sync_dirs", "window_width", 5000)
    cfg.set("sync_dirs", "window_height", 800)

    dlg = SyncDirsDialog(str(tmp_path / "left"), str(tmp_path / "right"))
    dlg._load_settings()

    assert dlg.width() <= dlg.maximumWidth()


def test_sync_dirs_save_settings_clamps_excessive_width(qapp, tmp_path):
    """_save_settings must clamp saved window_width to maximumWidth."""
    dlg = SyncDirsDialog(str(tmp_path / "left"), str(tmp_path / "right"))
    dlg.resize(4500, 700)
    dlg._save_settings()

    saved_w = Config().get("sync_dirs", "window_width")
    assert saved_w <= dlg.maximumWidth()
