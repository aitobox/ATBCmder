"""
Tests verifying prevention of 32-bit integer overflow across ATBCmder.
Covers:
1. StreamCopyWorker progress_updated signal with byte values > 2GB.
2. TextPanel QSlider navigation and offset syncing with files > 2GB (e.g. 16.8GB).
3. UpgradeDialog QProgressBar with download sizes > 2GB.
"""
from __future__ import annotations

import os
from unittest.mock import patch

import pytest
from PySide6.QtCore import Qt

from atbcmder.core.stream_copy_worker import StreamCopyWorker
from atbcmder.core.upgrade_manager import VersionInfo
from atbcmder.ui.universal_viewer.text_panel import TextPanel, SLIDER_MAX_STEPS
from atbcmder.ui.upgrade_dialog import DownloadProgressDialog


LARGE_FILE_BYTES = 16_814_137_790  # ~15.66 GB, exceeds int32 max (2,147,483,647)


def test_stream_copy_worker_signal_overflow(qtbot):
    """Verify StreamCopyWorker.progress_updated emits values > 2GB without OverflowError."""
    worker = StreamCopyWorker(sources=["/fake/src"], dest_dir="/fake/dest")

    received = []
    def on_progress(done, total, fname):
        received.append((done, total, fname))

    worker.progress_updated.connect(on_progress)

    # 5 GB done of 16.8 GB total
    done_bytes = 5_000_000_000
    total_bytes = LARGE_FILE_BYTES
    filename = "UniversalMac_15.6.1_24G90_Restore.ipsw"

    # In Python with Signal(int, int, str), this would throw OverflowError.
    # With Signal(object, object, str), this succeeds cleanly.
    worker.progress_updated.emit(done_bytes, total_bytes, filename)

    assert len(received) == 1
    assert received[0] == (done_bytes, total_bytes, filename)


def test_text_panel_slider_large_file(tmp_path, qtbot):
    """Verify TextPanel handles files > 2GB without QSlider int32 overflow."""
    test_file = tmp_path / "large_sample.log"
    test_file.write_text("Header line\nSecond line\n", encoding="utf-8")

    panel = TextPanel()
    qtbot.addWidget(panel)

    # Mock os.path.getsize to return 16.8 GB
    with patch("os.path.getsize", return_value=LARGE_FILE_BYTES):
        panel.load(str(test_file))

    # The slider range must be scaled to SLIDER_MAX_STEPS (10000), NOT LARGE_FILE_BYTES!
    assert panel.slider.maximum() == SLIDER_MAX_STEPS
    assert panel.slider.minimum() == 0
    assert panel._file_size == LARGE_FILE_BYTES

    # Test syncing slider at 50% offset
    half_offset = LARGE_FILE_BYTES // 2
    panel._current_offset = half_offset
    panel._loaded_bytes = 0
    panel._sync_slider()

    # Slider value should be ~5000 (50% of 10000)
    assert abs(panel.slider.value() - 5000) <= 1

    # Test moving slider to 75%
    panel._on_slider_changed(7500)
    expected_75_offset = int(0.75 * LARGE_FILE_BYTES)
    assert abs(panel._current_offset - expected_75_offset) <= 16

    # Test syncing slider at 100%
    panel._current_offset = LARGE_FILE_BYTES
    panel._loaded_bytes = 0
    panel._sync_slider()
    assert panel.slider.value() == SLIDER_MAX_STEPS

    panel.cleanup()


def test_upgrade_dialog_progress_large_file(qtbot):
    """Verify DownloadProgressDialog.on_progress handles downloaded/total > 2GB without OverflowError."""
    info = VersionInfo(
        version="2.0.0",
        download_url="https://example.com/huge_update.dmg",
        filename="huge_update.dmg",
    )

    with patch.object(DownloadProgressDialog, "_start_download_worker"):
        dlg = DownloadProgressDialog(info)
        qtbot.addWidget(dlg)

        # 5 GB downloaded of 10 GB total
        downloaded = 5_000_000_000
        total = 10_000_000_000

        # In unpatched version, QProgressBar.setMaximum(10_000_000_000) raises OverflowError.
        dlg.on_progress(downloaded, total)

        # With 0..1000 range, 50% is 500
        assert dlg.progress.maximum() == 1000
        assert dlg.progress.value() == 500
        assert "4768.4 MB" in dlg.stats_label.text()

        # Test indeterminate progress (total <= 0)
        dlg.on_progress(1000, 0)
        assert dlg.progress.maximum() == 0
        assert dlg.progress.minimum() == 0
