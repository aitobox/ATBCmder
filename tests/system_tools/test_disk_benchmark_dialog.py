"""Disk Benchmark dialog, target checks and cm_DiskBenchmark (#325)."""
from __future__ import annotations

import os
from collections import namedtuple
from pathlib import Path
from unittest.mock import patch

import pytest

from atbcmder.tool.benchmark_tool import TEST_TYPES, BenchmarkWorker, check_target
from atbcmder.ui.disk_benchmark_dialog import DiskBenchmarkDialog

_Usage = namedtuple("_Usage", "total used free")


def _small_run(dlg: DiskBenchmarkDialog) -> None:
    """Shrink the run so the test takes milliseconds: 1 MB file, 64 KiB blocks."""
    dlg.size_combo.addItem("1 MB", 1)
    dlg.size_combo.setCurrentIndex(dlg.size_combo.count() - 1)
    dlg.block_combo.setCurrentIndex(0)


def test_check_target_accepts_a_writable_folder(tmp_path: Path) -> None:
    assert check_target(str(tmp_path), 1) is None


def test_check_target_rejects_missing_network_and_full_targets(tmp_path: Path) -> None:
    assert check_target(str(tmp_path / "nope"), 1) == "missing"
    assert check_target("vfs://sftp://host/dir", 1) == "missing"
    assert check_target("", 1) == "missing"
    with patch("atbcmder.tool.benchmark_tool.shutil.disk_usage", return_value=_Usage(100, 90, 10)):
        assert check_target(str(tmp_path), 1) == "no_space"


def test_check_target_rejects_a_read_only_folder(tmp_path: Path) -> None:
    with patch("atbcmder.tool.benchmark_tool.os.access", return_value=False):
        assert check_target(str(tmp_path), 1) == "read_only"


def test_run_emits_every_stage_and_removes_the_test_file(tmp_path: Path) -> None:
    worker = BenchmarkWorker()
    stages: list[str] = []
    worker.stage.connect(stages.append)
    results = worker.run_all(str(tmp_path), size_mb=1, buffer_kb=64)
    assert stages == list(TEST_TYPES)
    assert [r.test_type for r in results] == list(TEST_TYPES)
    assert list(tmp_path.iterdir()) == []


def test_cancelled_run_stops_early_and_cleans_up(tmp_path: Path) -> None:
    worker = BenchmarkWorker()
    worker.stage.connect(lambda _stage: worker.cancel())
    results = worker.run_all(str(tmp_path), size_mb=1, buffer_kb=64)
    assert len(results) == 1
    assert list(tmp_path.iterdir()) == []


def test_dialog_refuses_a_missing_folder(qtbot, tmp_path: Path) -> None:
    dlg = DiskBenchmarkDialog(folder=str(tmp_path / "missing"))
    qtbot.addWidget(dlg)
    assert dlg.start() is False
    assert not dlg.is_running
    assert dlg.status_label.text()


def test_dialog_refuses_when_space_is_short(qtbot, tmp_path: Path) -> None:
    dlg = DiskBenchmarkDialog(folder=str(tmp_path))
    qtbot.addWidget(dlg)
    with patch("atbcmder.tool.benchmark_tool.shutil.disk_usage", return_value=_Usage(100, 90, 10)):
        assert dlg.start() is False
    assert "256 MB" in dlg.status_label.text()


def _assert_every_row_is_visible(dlg: DiskBenchmarkDialog) -> None:
    table = dlg.table
    assert table.rowCount() == len(TEST_TYPES)
    last = len(TEST_TYPES) - 1
    assert table.rowViewportPosition(last) + table.rowHeight(last) <= table.viewport().height()
    assert table.verticalScrollBar().maximum() == 0
    assert table.horizontalHeader().height() >= table.horizontalHeader().sizeHint().height()


def test_every_result_row_is_visible_at_the_default_and_smallest_size(qtbot) -> None:
    dlg = DiskBenchmarkDialog()
    qtbot.addWidget(dlg)
    dlg.show()
    qtbot.waitExposed(dlg)
    _assert_every_row_is_visible(dlg)
    dlg.resize(dlg.width(), 1)
    qtbot.wait(10)
    _assert_every_row_is_visible(dlg)


@pytest.mark.parametrize("change_after_show", [False, True])
def test_every_result_row_stays_visible_with_a_larger_table_font(qtbot, change_after_show: bool) -> None:
    dlg = DiskBenchmarkDialog()
    qtbot.addWidget(dlg)
    if change_after_show:
        dlg.show()
    dlg.setStyleSheet("QTableWidget, QHeaderView::section { font-size: 30pt; }")
    dlg.show()
    qtbot.waitUntil(lambda: dlg.table.fontInfo().pointSize() >= 25, timeout=2000)
    qtbot.wait(10)
    _assert_every_row_is_visible(dlg)
    assert dlg.table.rowHeight(0) >= dlg.table.fontMetrics().height()


def test_a_long_status_message_does_not_squeeze_the_table(qtbot) -> None:
    dlg = DiskBenchmarkDialog()
    qtbot.addWidget(dlg)
    dlg.show()
    dlg._on_failed("a long error message " * 20)
    dlg._on_finished()
    qtbot.wait(10)
    _assert_every_row_is_visible(dlg)
    label = dlg.status_label
    assert label.height() >= label.heightForWidth(label.width())


def test_dialog_runs_all_tests_and_fills_the_table(qtbot, tmp_path: Path) -> None:
    dlg = DiskBenchmarkDialog(folder=str(tmp_path))
    qtbot.addWidget(dlg)
    _small_run(dlg)
    assert dlg.start() is True
    assert not dlg.size_combo.isEnabled()
    qtbot.waitUntil(lambda: not dlg.is_running and dlg._thread is None, timeout=30000)
    assert dlg.progress.value() == 100
    for row in range(len(TEST_TYPES)):
        assert dlg.table.item(row, 3).text().endswith(" ms"), row
    assert dlg.table.item(0, 1).text().endswith("MB/s")
    assert dlg.table.item(2, 2).text() != "—"
    assert dlg.size_combo.isEnabled()
    assert list(tmp_path.iterdir()) == []


def test_stop_cancels_the_run_and_removes_the_file(qtbot, tmp_path: Path) -> None:
    dlg = DiskBenchmarkDialog(folder=str(tmp_path))
    qtbot.addWidget(dlg)
    _small_run(dlg)
    dlg.start()
    dlg._on_start_stop()  # Stop
    qtbot.waitUntil(lambda: dlg._thread is None, timeout=30000)
    assert dlg.start_btn.isEnabled()
    assert list(tmp_path.iterdir()) == []


def test_closing_while_running_stops_the_worker(qtbot, tmp_path: Path) -> None:
    dlg = DiskBenchmarkDialog(folder=str(tmp_path))
    qtbot.addWidget(dlg)
    _small_run(dlg)
    dlg.start()
    thread = dlg._thread
    dlg.reject()
    assert dlg._thread is None
    assert thread.worker.cancelled
    thread.wait(5000)
    assert not any(p.name.startswith(".atb_bench_") for p in tmp_path.iterdir())


def test_disk_benchmark_command_opens_on_the_active_folder(qtbot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from atbcmder.core.cmd_registry import reset_registry
    from atbcmder.core.session_manager import SessionManager
    from atbcmder.ui.main_window import MainWindow

    monkeypatch.setattr(SessionManager, "load", lambda *a, **kw: None)
    monkeypatch.setattr(MainWindow, "_show_release_notes", lambda *a, **kw: None)
    monkeypatch.setattr(MainWindow, "_check_for_updates_on_startup", lambda *a, **kw: None)
    reset_registry()
    win = MainWindow()
    qtbot.addWidget(win)
    win._skip_app_quit = True
    win.left_panel.current_model().navigate_to(str(tmp_path))
    qtbot.waitUntil(lambda: not win.left_panel.current_model().is_loading, timeout=5000)
    win._set_active_panel(win.left_panel)
    seen: list[str] = []
    with patch.object(DiskBenchmarkDialog, "exec", lambda self: seen.append(self.folder_edit.text()) or 0):
        win.command_registry.execute("cm_DiskBenchmark")
    assert seen == [str(tmp_path)]
    assert win.command_registry.get_info("cm_DiskBenchmark").status == "implemented"
    win.close()
    reset_registry()
    assert os.path.isdir(tmp_path)
