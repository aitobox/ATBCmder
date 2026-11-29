"""Recent-change scanning, streaming, and dialog behavior contracts."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest
from PySide6.QtCore import QProcess, Qt

from atbcmder.core.atbsys.bridge import AtbSysBridge
from tests._paths import REPO_ROOT


def test_recent_bridge_has_independent_channel(qapp):
    bridge = AtbSysBridge()
    assert hasattr(bridge, "run_recent"), "recent scans need an independent process channel"


def test_recent_stream_handles_split_utf8_and_large_sizes(qapp):
    from atbcmder.core.atbsys.recent import RecentEntry

    bridge = AtbSysBridge()
    received = []
    bridge.recent_items.connect(received.extend)
    record = {"type": "recent_items", "items": [{"path": "/tmp/文件", "is_dir": False,
              "disk_bytes": 5_000_000_000, "matched_time": "2026-10-20T12:00:00Z", "scan_status": "complete"}]}
    raw = (json.dumps(record, ensure_ascii=False) + "\n").encode()
    split = raw.index("文".encode()) + 1
    bridge._consume_recent_data(raw[:split])
    assert received == []
    bridge._consume_recent_data(raw[split:])
    assert isinstance(received[0], RecentEntry)
    assert received[0].path == "/tmp/文件"
    assert received[0].disk_bytes == 5_000_000_000


def test_recent_model_numeric_sort_and_path_filter(qapp):
    from atbcmder.core.atbsys.recent import RecentEntry
    from atbcmder.ui.system_tools.recent_changes_panel import RecentChangesPanel

    panel = RecentChangesPanel()
    try:
        stamp = datetime(2026, 10, 20, tzinfo=timezone.utc)
        panel.model.append_entries([
            RecentEntry("/tmp/small", False, 999, stamp),
            RecentEntry("/tmp/large", True, 5_000_000_000, stamp, "partial"),
        ])
        panel.proxy.sort(2, Qt.SortOrder.DescendingOrder)
        assert panel.proxy.index(0, 0).data() == "large"
        assert "≥" in panel.proxy.index(0, 2).data()
        panel.search.setText("/tmp/small")
        assert panel.proxy.rowCount() == 1
        assert panel.proxy.index(0, 0).data() == "small"
    finally:
        panel.close()


def test_recent_query_presets_validation_and_file_navigation(qapp, tmp_path):
    from atbcmder.ui.system_tools.recent_changes_panel import RecentChangesPanel
    from atbcmder.core.atbsys.recent import RecentEntry

    panel = RecentChangesPanel()
    try:
        panel.path_edit.setText(str(tmp_path))
        query = panel.build_query()
        assert (query.until - query.since).total_seconds() == 86400
        assert query.include_files and query.include_folders
        panel.files_check.setChecked(False)
        panel.folders_check.setChecked(False)
        assert not panel.scan_button.isEnabled()
        panel.folders_check.setChecked(True)
        f = tmp_path / "file"
        f.touch()
        panel.model.append_entries([RecentEntry(str(f), False, 0, query.until)])
        panel.tree.setCurrentIndex(panel.proxy.index(0, 0))
        received = []
        panel.open_in_panel_requested.connect(received.append)
        panel.btn_open_in_panel.click()
        assert received == [str(f)]
    finally:
        panel.close()


@pytest.fixture(scope="module")
def recent_binary(tmp_path_factory):
    if not shutil.which("go"):
        pytest.skip("Go compiler required for real bridge integration")
    root = REPO_ROOT
    binary = tmp_path_factory.mktemp("recent-bin") / ("atbsys.exe" if sys.platform == "win32" else "atbsys")
    subprocess.run(["go", "build", "-o", str(binary), "."], cwd=root / "src/atbsys-bridge", check=True, capture_output=True)
    return binary


def test_recent_real_scan_and_parallel_analyzer(qapp, qtbot, tmp_path, recent_binary):
    from atbcmder.core.atbsys.recent import RecentQuery

    b = tmp_path / "B"
    a = b / "A"
    a.mkdir(parents=True)
    f = a / "file"
    f.write_text("recent")
    for directory in (tmp_path, b, a):
        os.utime(directory, (1, 1))
    bridge = AtbSysBridge(binary_path=recent_binary)
    received, completed, errors = [], [], []
    bridge.recent_items.connect(received.extend)
    bridge.recent_finished.connect(completed.append)
    bridge.recent_error.connect(errors.append)
    analyzer = QProcess(bridge)
    analyzer.start(sys.executable, ["-c", "import time; time.sleep(30)"])
    assert analyzer.waitForStarted(3000)
    bridge._analyze_process = analyzer
    try:
        query = RecentQuery(str(tmp_path), datetime(2020, 1, 1, tzinfo=timezone.utc), datetime.now(timezone.utc))
        assert bridge.run_recent(query)
        qtbot.waitUntil(lambda: bool(completed or errors), timeout=10000)
        assert errors == []
        assert {entry.path for entry in received} == {str(f), str(a)}
        assert completed[0].files == 1 and completed[0].folders == 1
        assert bridge._analyze_process is analyzer
        assert analyzer.state() == QProcess.ProcessState.Running
    finally:
        bridge.stop_all()
        analyzer.waitForFinished(3000)


def test_recent_real_cancel_retains_results(qapp, qtbot, tmp_path, recent_binary):
    from atbcmder.core.atbsys.recent import RecentQuery

    for index in range(700):
        (tmp_path / str(index)).touch()
    bridge = AtbSysBridge(binary_path=recent_binary)
    received, completed = [], []
    bridge.recent_items.connect(received.extend)
    bridge.recent_items.connect(lambda _batch: bridge.cancel_recent())
    bridge.recent_finished.connect(completed.append)
    query = RecentQuery(str(tmp_path), datetime(2020, 1, 1, tzinfo=timezone.utc), datetime.now(timezone.utc))
    try:
        assert bridge.run_recent(query)
        qtbot.waitUntil(lambda: bool(completed), timeout=10000)
        assert received
        assert completed[0].cancelled
        assert completed[0].scan_status == "partial"
    finally:
        bridge.stop_all()


def test_recent_unsupported_backend_restores_dialog(qapp, qtbot, monkeypatch, tmp_path):
    from atbcmder.ui.system_tools.recent_changes_panel import RecentChangesPanel

    bridge = AtbSysBridge(binary_path=sys.executable)
    monkeypatch.setattr(AtbSysBridge, "_instance", bridge)
    panel = RecentChangesPanel()
    try:
        panel.path_edit.setText(str(tmp_path))
        panel.start_scan()
        qtbot.waitUntil(lambda: not panel._scanning, timeout=10000)
        assert panel.scan_button.isEnabled()
        assert panel._state == "error"
    finally:
        panel.close()


def test_recent_cancel_truncated_tail_preserves_completed_rows(qapp):
    bridge = AtbSysBridge()
    summaries, errors = [], []
    bridge.recent_finished.connect(summaries.append)
    bridge.recent_error.connect(errors.append)
    bridge._recent_cancel_requested = True
    bridge._recent_files = 1
    bridge._recent_buffer = b'{"type":"recent_items","items":['
    bridge._recent_exit = (1, QProcess.ExitStatus.CrashExit)
    bridge._finish_recent()
    assert errors == []
    assert summaries[0].cancelled and summaries[0].files == 1


def test_recent_flush_has_bounded_work_per_event_loop_turn(qapp):
    from atbcmder.core.atbsys.recent import RecentEntry
    from atbcmder.ui.system_tools.recent_changes_panel import RecentChangesPanel

    panel = RecentChangesPanel()
    try:
        stamp = datetime.now(timezone.utc)
        panel._pending.extend(RecentEntry(f"/tmp/{i}", False, i, stamp) for i in range(10000))
        panel._flush_rows()
        assert 0 < panel.model.rowCount() <= 512
        assert panel._pending
    finally:
        panel.close()


@pytest.mark.parametrize("exit_status", [QProcess.ExitStatus.NormalExit, QProcess.ExitStatus.CrashExit])
def test_recent_abnormal_exit_cannot_report_complete(qapp, exit_status):
    from atbcmder.core.atbsys.recent import RecentSummary

    bridge = AtbSysBridge()
    received = []
    bridge.recent_finished.connect(received.append)
    bridge._recent_summary = RecentSummary(scan_status="complete")
    bridge._recent_exit = (1, exit_status)
    bridge._finish_recent()
    assert received[0].scan_status == "partial"


def test_recent_custom_range_validation_and_preset_durations(qapp, tmp_path):
    from atbcmder.ui.system_tools.recent_changes_panel import RecentChangesPanel

    panel = RecentChangesPanel()
    try:
        panel.path_edit.setText(str(tmp_path))
        for index, seconds in ((0, 3600), (1, 86400), (2, 604800)):
            panel.preset.setCurrentIndex(index)
            query = panel.build_query()
            assert (query.until - query.since).total_seconds() == seconds
        panel.preset.setCurrentIndex(3)
        panel.start_time.setDateTime(panel.end_time.dateTime().addSecs(1))
        assert not panel.scan_button.isEnabled()
        panel.start_time.setDateTime(panel.end_time.dateTime())
        assert panel.scan_button.isEnabled()
        panel.path_edit.setText("vfs:///tmp/archive.zip")
        assert not panel.scan_button.isEnabled()
    finally:
        panel.close()


def test_recent_menu_reuses_window_and_can_reopen(qapp):
    from atbcmder.core.i18n import tr
    from atbcmder.ui.main_window import MainWindow

    window = MainWindow()
    try:
        action = next(action for action in window.tools_menu.actions() if action.text() == tr("View Recently Modified Files/Folders..."))
        action.trigger()
        first = window._recent_changes_panel
        action.trigger()
        assert window._recent_changes_panel is first
        first.close()
        qapp.processEvents()
        action.trigger()
        assert window._recent_changes_panel is not first
    finally:
        window.close()


def test_recent_catalogs_cover_all_messages():
    import gettext
    from scripts.translations_recent_changes import MESSAGES

    from scripts.mine_translations import parse_po

    root = REPO_ROOT / "src/atbcmder/locale"
    # Catalogs compile only template msgids; skip curated messages the UI no longer uses.
    current = [m for m in MESSAGES if m in parse_po(root / "atbcmder.pot")]
    catalogs = list(root.glob("*/LC_MESSAGES/atbcmder.mo"))
    assert len(catalogs) == 31
    for catalog in catalogs:
        with catalog.open("rb") as stream:
            translator = gettext.GNUTranslations(stream)
        for message in current:
            translated = translator.gettext(message)
            assert translated != message, (catalog.parent.parent.name, message)
            assert translated.count("%d") == message.count("%d")
            assert translated.count("%s") == message.count("%s")


def test_recent_live_language_switch_keeps_rows_and_time_range(qapp):
    from atbcmder.core import i18n
    from atbcmder.core.atbsys.recent import RecentEntry
    from atbcmder.ui.main_window import MainWindow

    original = i18n.current_language()
    i18n.set_language("en")
    window = MainWindow()
    try:
        panel = window._open_recent_changes_panel()
        panel.preset.setCurrentIndex(3)
        panel.ignore_small_check.setChecked(True)
        panel.size_preset.setCurrentIndex(3)
        panel.custom_size.setValue(3.5)
        panel.size_unit.setCurrentIndex(3)
        before = panel.start_time.dateTime().toMSecsSinceEpoch()
        panel.model.append_entries([RecentEntry("/tmp/example", True, 123, datetime.now(timezone.utc))])
        panel.model.append_entries([RecentEntry("/tmp/pending", True, None, datetime.now(timezone.utc), "partial")])
        panel.tree.setCurrentIndex(panel.proxy.index(1, 0))
        panel._phase, panel._state = "spotlight", "scanning"
        i18n.change_language("zh_CN")
        assert panel.windowTitle() == "最近修改的项目"
        assert panel.model.index(0, 1).data() == "文件夹"
        assert panel.model.index(1, 2).data() == "正在统计..."
        assert panel.tree.currentIndex().data(Qt.ItemDataRole.UserRole) == "/tmp/pending"
        assert panel.status_label.text() == "正在使用 Spotlight 查找..."
        assert panel.start_label.text() == "开始时间："
        assert panel.ignore_small_check.text() == "忽略小于以下大小的文件："
        assert panel.btn_move_trash.text() == "移至废纸篓"
        assert panel.build_query().min_file_bytes == 3758096384
        assert panel.preset.currentData() == "custom"
        assert panel.start_time.dateTime().toMSecsSinceEpoch() == before
        assert any(action.text() == "查看最近修改的文件/文件夹..." for action in window.tools_menu.actions())
    finally:
        window.close()
        i18n.change_language(original)


def test_recent_reveal_and_missing_target(qapp, monkeypatch, tmp_path):
    from types import SimpleNamespace
    from atbcmder.core.atbsys.recent import RecentEntry
    from atbcmder.ui.system_tools import recent_changes_panel as ui

    monkeypatch.setattr(ui, "sys", SimpleNamespace(platform="darwin"))
    launches, warnings, navigated = [], [], []

    def launch(program: str, args: list[str]) -> tuple[bool, int]:
        launches.append((program, args))
        return True, 123

    monkeypatch.setattr(ui.QProcess, "startDetached", staticmethod(launch))
    monkeypatch.setattr(ui.QMessageBox, "warning", lambda *args: warnings.append(args))
    file = tmp_path / "example"
    file.touch()
    panel = ui.RecentChangesPanel()
    try:
        assert not panel.btn_reveal_finder.isEnabled()
        assert not panel.btn_open_in_panel.isEnabled()
        panel.model.append_entries([RecentEntry(str(file), False, 0, datetime.now(timezone.utc))])
        index = panel.proxy.index(0, 0)
        panel.tree.setCurrentIndex(index)
        panel.tree.doubleClicked.emit(index)
        assert launches == [("/usr/bin/open", ["-R", str(file)])]
        panel.open_in_panel_requested.connect(navigated.append)
        file.unlink()
        panel.btn_open_in_panel.click()
        assert navigated == []
        assert warnings
    finally:
        panel.close()


def test_recent_old_callbacks_cannot_reset_new_scan(qapp):
    bridge = AtbSysBridge()
    old, new = QProcess(bridge), QProcess(bridge)
    bridge._recent_process = new
    bridge._recent_generation = 5
    bridge._recent_buffer = b'{"type":'
    bridge._recent_process_finished(old, 1, QProcess.ExitStatus.CrashExit)
    bridge._drain_recent_data(4)
    assert bridge._recent_process is new
    assert bridge._recent_exit is None
    assert bridge._recent_buffer == b'{"type":'
    bridge.stop_all()


def test_recent_close_releases_result_rows(qapp):
    from atbcmder.core.atbsys.recent import RecentEntry
    from atbcmder.ui.system_tools.recent_changes_panel import RecentChangesPanel

    panel = RecentChangesPanel()
    panel.model.append_entries([RecentEntry("/tmp/example", False, 100, datetime.now(timezone.utc))])
    retained_rows = panel.model.entries
    panel.close()
    assert not retained_rows, "closed dialogs must release rows even while MainWindow caches the dead wrapper"


def test_recent_incoming_rows_preserve_selected_path(qapp):
    from atbcmder.core.atbsys.recent import RecentEntry
    from atbcmder.ui.system_tools.recent_changes_panel import RecentChangesPanel

    panel = RecentChangesPanel()
    try:
        stamp = datetime.now(timezone.utc)
        panel.model.append_entries([RecentEntry("/tmp/chosen", False, 100, stamp)])
        panel.tree.setCurrentIndex(panel.proxy.index(0, 0))
        panel.model.append_entries([RecentEntry("/tmp/larger", False, 200, stamp)])
        assert panel.proxy.index(0, 0).data() == "larger"
        assert panel.tree.currentIndex().data(Qt.ItemDataRole.UserRole) == "/tmp/chosen"
        panel.proxy.sort(0, Qt.SortOrder.AscendingOrder)
        assert panel.proxy.index(0, 0).data() == "chosen"
        assert panel.tree.currentIndex().data(Qt.ItemDataRole.UserRole) == "/tmp/chosen"
    finally:
        panel.close()


def test_recent_pending_sizes_sort_last_and_updates_keep_selection(qapp):
    from atbcmder.core.atbsys.recent import RecentEntry
    from atbcmder.core.i18n import tr
    from atbcmder.ui.system_tools.recent_changes_panel import RecentChangesPanel

    panel = RecentChangesPanel()
    try:
        stamp = datetime.now(timezone.utc)
        panel.model.append_entries([
            RecentEntry("/tmp/pending", True, None, stamp, "partial"),
            RecentEntry("/tmp/zero", True, 0, stamp),
            RecentEntry("/tmp/known", False, 900, stamp),
        ])
        for order in (Qt.SortOrder.AscendingOrder, Qt.SortOrder.DescendingOrder):
            panel.proxy.sort(2, order)
            assert panel.proxy.index(2, 0).data() == "pending"
            assert panel.proxy.index(2, 2).data() == tr("Calculating...")
        panel.tree.setCurrentIndex(panel.proxy.index(2, 0))
        panel.model.append_entries([RecentEntry("/tmp/pending", True, 5000, stamp)])
        assert panel.model.rowCount() == 3
        assert panel.proxy.index(0, 0).data() == "pending"
        assert panel.tree.currentIndex().data(Qt.ItemDataRole.UserRole) == "/tmp/pending"
        panel.search.setText("pending")
        panel.model.append_entries([RecentEntry("/tmp/pending", True, 6000, stamp)])
        assert panel.proxy.rowCount() == 1
        assert panel.model.entries[0].disk_bytes == 6000
    finally:
        panel.close()


def test_recent_stream_upserts_removals_and_unique_cancel_counts(qapp):
    bridge = AtbSysBridge()
    received, removed, summaries = [], [], []
    bridge.recent_items.connect(received.extend)
    bridge.recent_removed.connect(removed.extend)
    bridge.recent_finished.connect(summaries.append)
    row = {"path": "/tmp/pending", "is_dir": True, "disk_bytes": 0,
           "size_pending": True, "matched_time": "2026-10-20T12:00:00Z", "scan_status": "partial"}
    bridge._consume_recent_data((json.dumps({"type": "recent_items", "items": [row, row]}) + "\n").encode())
    assert received[0].disk_bytes is None
    row.update(size_pending=False, disk_bytes=123)
    bridge._consume_recent_data((json.dumps({"type": "recent_items", "items": [row]}) + "\n").encode())
    assert received[-1].disk_bytes == 123
    bridge._consume_recent_data(b'{"type":"recent_removed","paths":["/tmp/pending"]}\n')
    assert removed == ["/tmp/pending"]
    bridge._recent_cancel_requested = True
    bridge._finish_recent()
    assert summaries[0].files == 0 and summaries[0].folders == 0


def test_recent_cancelled_pending_rows_never_show_zero_and_removals_stay_ordered(qapp):
    from atbcmder.core.atbsys.recent import RecentEntry, RecentSummary
    from atbcmder.core.i18n import tr
    from atbcmder.ui.system_tools.recent_changes_panel import RecentChangesPanel

    panel = RecentChangesPanel()
    try:
        panel._scanning = True
        stamp = datetime.now(timezone.utc)
        panel._on_items([RecentEntry("/tmp/stale", True, None, stamp, "partial")])
        panel._on_removed(["/tmp/stale"])
        panel._on_items([RecentEntry("/tmp/keep", True, None, stamp, "partial")])
        panel._on_finished(RecentSummary(cancelled=True, scan_status="partial", folders=1))
        assert panel.model.rowCount() == 1
        assert panel.proxy.index(0, 0).data() == "keep"
        assert panel.proxy.index(0, 2).data() == tr("Not calculated")
        assert panel.btn_open_in_panel.isEnabled() is False
        panel.tree.setCurrentIndex(panel.proxy.index(0, 0))
        assert panel.btn_open_in_panel.isEnabled()
    finally:
        panel.close()


def test_recent_minimum_size_presets_custom_and_disabled(qapp, tmp_path):
    from atbcmder.ui.system_tools.recent_changes_panel import RecentChangesPanel

    panel = RecentChangesPanel()
    try:
        panel.path_edit.setText(str(tmp_path))
        assert panel.build_query().min_file_bytes == 0
        panel.ignore_small_check.setChecked(True)
        for index, expected in enumerate((1024, 1048576, 10485760)):
            panel.size_preset.setCurrentIndex(index)
            query = panel.build_query()
            assert query.min_file_bytes == expected
            assert f"--min-file-bytes={expected}" in query.arguments()
        panel.size_preset.setCurrentIndex(3)
        panel.custom_size.setValue(3.5)
        panel.size_unit.setCurrentIndex(3)  # GB
        assert panel.build_query().min_file_bytes == 3758096384
        panel.custom_size.setValue(1.001)
        panel.size_unit.setCurrentIndex(1)  # KB; fractional bytes round upward.
        assert panel.build_query().min_file_bytes == 1026
        panel.retranslate_ui()
        assert panel.build_query().min_file_bytes == 1026
        panel.custom_size.lineEdit().clear()
        assert not panel.scan_button.isEnabled()
        panel.ignore_small_check.setChecked(False)
        assert panel.scan_button.isEnabled()
        assert panel.build_query().min_file_bytes == 0
    finally:
        panel.close()


@pytest.mark.parametrize("value", [-1, True, 1.5, 2**63])
def test_recent_query_rejects_invalid_minimum_size(value):
    from atbcmder.core.atbsys.recent import RecentQuery

    stamp = datetime.now(timezone.utc)
    with pytest.raises(ValueError):
        RecentQuery("/tmp", stamp, stamp, min_file_bytes=value).arguments()


def test_recent_minimum_size_real_bridge(qapp, qtbot, tmp_path, recent_binary):
    from atbcmder.core.atbsys.recent import RecentQuery

    a = tmp_path / "A"
    a.mkdir()
    (a / "boundary").write_bytes(b"x" * 1024)
    (a / "small").write_bytes(b"x" * 1023)
    os.utime(a, (1, 1))
    bridge = AtbSysBridge(binary_path=recent_binary)
    received, completed, errors = [], [], []
    bridge.recent_items.connect(received.extend)
    bridge.recent_finished.connect(completed.append)
    bridge.recent_error.connect(errors.append)
    query = RecentQuery(str(tmp_path), datetime(2020, 1, 1, tzinfo=timezone.utc),
                        datetime.now(timezone.utc), min_file_bytes=1024)
    try:
        assert bridge.run_recent(query)
        qtbot.waitUntil(lambda: bool(completed or errors), timeout=10000)
        assert not errors
        assert {entry.path for entry in received} == {str(a), str(a / "boundary")}
        assert next(entry for entry in reversed(received) if entry.path == str(a)).disk_bytes == 2047
        assert completed[0].files == 1 and completed[0].folders == 1
    finally:
        bridge.stop_all()


def test_recent_deferred_delete_after_bridge_scope_exit(qapp):
    import gc
    import weakref
    from unittest.mock import patch
    from PySide6.QtCore import QEventLoop, QTimer
    from atbcmder.core.atbsys.recent import RecentQuery, RecentSummary

    completed = []

    def run_in_local_scope() -> tuple[weakref.ref[AtbSysBridge], weakref.ref[QProcess]]:
        bridge = AtbSysBridge(binary_path=Path(sys.executable))
        bridge.recent_finished.connect(completed.append)
        query = RecentQuery(
            os.path.abspath(os.sep),
            datetime(2020, 1, 1, tzinfo=timezone.utc),
            datetime.now(timezone.utc),
        )
        with patch.object(QProcess, "start", return_value=None):
            assert bridge.run_recent(query)
        proc = bridge._recent_process
        assert proc is not None
        loop = QEventLoop()

        def finish_on_quit() -> None:
            loop.quit()
            bridge._recent_summary = RecentSummary()
            bridge._recent_process_finished(proc, 0, QProcess.ExitStatus.NormalExit)

        QTimer.singleShot(0, finish_on_quit)
        loop.exec()
        return weakref.ref(bridge), weakref.ref(proc)

    bridge_ref, proc_ref = run_in_local_scope()
    gc.collect()
    qapp.processEvents()
    assert len(completed) == 1
    assert bridge_ref() is None
    assert proc_ref() is None
