"""Comprehensive unit tests for AtbSysBridge QProcess controller and AtbSysInstaller."""

from pathlib import Path
import json
import os
import subprocess
import sys
from unittest.mock import MagicMock, patch

import pytest
from PySide6.QtCore import QByteArray, QProcess

from atbcmder.core.atbsys.bridge import AtbSysBridge
from atbcmder.core.atbsys.bridge_installer import AtbSysInstaller
from atbcmder.core.atbsys.schemas import (
    AnalyzeNode,
    AnalyzeTree,
    AppInfo,
    CleanCategory,
    CleanProgress,
    CleanResult,
    StatusSnapshot,
    UninstallPreview,
)


def test_atbsys_bridge_process_line_emits_signal(qapp):
    """Verify single status line parsing emits status_updated signal."""
    bridge = AtbSysBridge()
    received = []
    bridge.status_updated.connect(lambda s: received.append(s))

    line = (
        '{"type":"status","ts":100,"cpu":{"usage":20.0,"cores":8,"model":"M1"},'
        '"memory":{"used_gb":8.0,"total_gb":16.0,"pressure":"normal"},"disk":[],'
        '"network":{"rx_bps":0,"tx_bps":0,"interface":"en0"},"gpu":null,"battery":null,"top_processes":[]}'
    )
    bridge._handle_status_line(line)

    assert len(received) == 1
    assert isinstance(received[0], StatusSnapshot)
    assert received[0].cpu.usage == 20.0
    assert received[0].memory.total_gb == 16.0


def test_clean_result_human_size_alias():
    """Verify deferred minor: CleanResult.human_size alias to human_freed."""
    res = CleanResult(freed_bytes=1048576)
    assert res.human_size == "1.0 MB"
    assert res.human_freed == "1.0 MB"
    assert res.human_size == res.human_freed


def test_status_stdout_chunking_and_buffering(qapp):
    """Verify line buffering correctly reconstructs JSON lines across chunks."""
    bridge = AtbSysBridge()
    received: list[StatusSnapshot] = []
    bridge.status_updated.connect(lambda s: received.append(s))

    # Mock _status_process
    mock_proc = MagicMock()
    bridge._status_process = mock_proc

    line1 = '{"type":"status","ts":101,"cpu":{"usage":10.0}}\n'
    line2_part1 = '{"type":"status","ts":102,"cpu":'
    line2_part2 = '{"usage":30.0}}\n'

    # Chunk 1: line1 + line2_part1
    mock_proc.readAllStandardOutput.return_value = QByteArray((line1 + line2_part1).encode("utf-8"))
    bridge._on_status_stdout()

    assert len(received) == 1
    assert received[0].cpu.usage == 10.0
    assert bridge._status_buffer == line2_part1

    # Chunk 2: line2_part2
    mock_proc.readAllStandardOutput.return_value = QByteArray(line2_part2.encode("utf-8"))
    bridge._on_status_stdout()

    assert len(received) == 2
    assert received[1].cpu.usage == 30.0
    assert bridge._status_buffer == ""


def test_status_invalid_json_line_resilience(qapp):
    """Verify non-JSON or corrupted status lines are ignored without crashing."""
    bridge = AtbSysBridge()
    received = []
    bridge.status_updated.connect(lambda s: received.append(s))

    bridge._handle_status_line("this is not json at all")
    bridge._handle_status_line('{"incomplete": true')
    assert len(received) == 0


def test_status_crash_recovery_up_to_3_retries(qapp):
    """Verify status process restarts up to 3 times on abnormal exit, then reports unavailable."""
    bridge = AtbSysBridge()
    bridge._status_watch_requested = True
    bridge._status_crash_retries = 0

    spawn_mock = MagicMock(return_value=True)
    bridge._spawn_status_process = spawn_mock

    errors = []
    unavailable = []
    bridge.error_occurred.connect(lambda msg: errors.append(msg))
    bridge.bridge_unavailable.connect(lambda msg: unavailable.append(msg))

    # Crash 1
    bridge._on_status_finished(1, QProcess.ExitStatus.CrashExit)
    assert bridge._status_crash_retries == 1
    assert spawn_mock.call_count == 1
    assert len(unavailable) == 0

    # Crash 2
    bridge._on_status_finished(1, QProcess.ExitStatus.CrashExit)
    assert bridge._status_crash_retries == 2
    assert spawn_mock.call_count == 2
    assert len(unavailable) == 0

    # Crash 3
    bridge._on_status_finished(1, QProcess.ExitStatus.CrashExit)
    assert bridge._status_crash_retries == 3
    assert spawn_mock.call_count == 3
    assert len(unavailable) == 0

    # Crash 4: Exceeds 3 retries, should shut down and emit error
    bridge._on_status_finished(1, QProcess.ExitStatus.CrashExit)
    assert bridge._status_crash_retries == 4
    assert bridge._status_watch_requested is False
    assert spawn_mock.call_count == 3  # No further spawn
    assert len(errors) == 1
    assert len(unavailable) == 1
    assert "stopped after 3 crashes" in errors[0]


def test_status_successful_line_resets_crash_counter(qapp):
    """Verify receiving a valid status line resets crash retries counter."""
    bridge = AtbSysBridge()
    bridge._status_crash_retries = 2

    line = '{"type":"status","ts":100,"cpu":{"usage":25.0}}'
    bridge._handle_status_line(line)

    assert bridge._status_crash_retries == 0


def test_status_intentional_stop_prevents_retry(qapp):
    """Verify calling stop_status_watch prevents auto-retry on process exit."""
    bridge = AtbSysBridge()
    bridge._status_watch_requested = True

    mock_proc = MagicMock()
    bridge._status_process = mock_proc

    spawn_mock = MagicMock()
    bridge._spawn_status_process = spawn_mock

    bridge.stop_status_watch()
    assert bridge._status_watch_requested is False
    assert bridge._status_process is None

    # Process exit after intentional stop
    bridge._on_status_finished(0, QProcess.ExitStatus.NormalExit)
    assert spawn_mock.call_count == 0


def test_status_failed_to_start_emits_error(qapp):
    """Verify ProcessError.FailedToStart emits bridge_unavailable."""
    bridge = AtbSysBridge()
    bridge._status_watch_requested = True

    errors = []
    unavailable = []
    bridge.error_occurred.connect(lambda msg: errors.append(msg))
    bridge.bridge_unavailable.connect(lambda msg: unavailable.append(msg))

    bridge._on_status_error(QProcess.ProcessError.FailedToStart)
    assert bridge._status_watch_requested is False
    assert len(errors) == 1
    assert len(unavailable) == 1
    assert "failed to start" in errors[0]


def test_run_analyze_cancels_previous(qapp, tmp_path):
    """Verify run_analyze cancels active analyze process before starting new one."""
    fake_bin = tmp_path / "atbsys"
    fake_bin.touch(mode=0o755)

    bridge = AtbSysBridge(binary_path=fake_bin)
    old_proc = MagicMock()
    old_proc.state.return_value = QProcess.ProcessState.Running
    bridge._analyze_process = old_proc

    with patch.object(bridge, "_stop_process") as mock_stop, \
         patch.object(QProcess, "start") as mock_start:
        ok = bridge.run_analyze("/test/path")
        assert ok is True
        mock_stop.assert_called_once_with(old_proc)
        mock_start.assert_called_once()


def test_analyze_output_parsing_and_emission(qapp):
    """Verify _handle_analyze_output emits analyze_ready with AnalyzeTree."""
    bridge = AtbSysBridge()
    received = []
    bridge.analyze_ready.connect(lambda tree: received.append(tree))

    data = {
        "type": "analyze",
        "root": "/tmp/test",
        "total_bytes": 1048576,
        "nodes": [
            {"path": "file1.txt", "bytes": 500000, "is_file": True},
            {"path": "file2.txt", "bytes": 548576, "is_file": True},
        ],
        "insights": ["Largest file file2.txt"],
    }
    bridge._handle_analyze_output(json.dumps(data))

    assert len(received) == 1
    assert isinstance(received[0], AnalyzeTree)
    assert received[0].root == "/tmp/test"
    assert received[0].total_bytes == 1048576
    assert len(received[0].nodes) == 2
    assert received[0].insights == ["Largest file file2.txt"]


def test_clean_scan_output_parsing(qapp):
    """Verify clean dry-run output correctly emits clean_scan_completed."""
    bridge = AtbSysBridge()
    received = []
    bridge.clean_scan_completed.connect(lambda cats: received.append(cats))

    data = {
        "type": "clean_scan",
        "categories": [
            {
                "id": "user_caches",
                "name": "User App Caches",
                "risk": "safe",
                "items": 5,
                "size_bytes": 2048,
                "paths": ["/Users/test/Caches"],
            }
        ],
        "total_bytes": 2048,
    }
    bridge._handle_clean_scan_output(json.dumps(data))

    assert len(received) == 1
    cats = received[0]
    assert len(cats) == 1
    assert isinstance(cats[0], CleanCategory)
    assert cats[0].id == "user_caches"
    assert cats[0].size_bytes == 2048


def test_clean_progress_and_completed_emission(qapp):
    """Verify streaming clean execution lines emit clean_progress and clean_completed."""
    bridge = AtbSysBridge()
    progresses = []
    completed = []
    bridge.clean_progress.connect(lambda done, tot, freed: progresses.append((done, tot, freed)))
    bridge.clean_completed.connect(lambda freed: completed.append(freed))

    prog_line = '{"type":"clean_progress","current_item":"Safari Caches","done":2,"total":10,"freed_bytes":50000}'
    done_line = '{"type":"clean_done","freed_bytes":150000,"errors":[]}'

    bridge._handle_clean_progress_line(prog_line)
    bridge._handle_clean_progress_line(done_line)

    assert len(progresses) == 1
    assert progresses[0] == (2, 10, 50000)

    assert len(completed) == 1
    assert completed[0] == 150000


def test_large_64bit_freed_bytes_no_overflow(qapp):
    """Verify >2GB (64-bit) freed_bytes values emit without Shiboken 32-bit int overflow."""
    bridge = AtbSysBridge()
    progresses = []
    completed = []
    uninstalled = []
    bridge.clean_progress.connect(lambda done, tot, freed: progresses.append((done, tot, freed)))
    bridge.clean_completed.connect(lambda freed: completed.append(freed))
    bridge.uninstall_completed.connect(lambda app, freed, ok: uninstalled.append((app, freed, ok)))

    large_bytes = 7_278_094_810  # ~7.28 GB, exceeds 32-bit signed int max (2,147,483,647)
    prog_line = f'{{"type":"clean_progress","current_item":"Xcode Caches","done":5,"total":10,"freed_bytes":{large_bytes}}}'
    done_line = f'{{"type":"clean_done","freed_bytes":{large_bytes},"errors":[]}}'
    uninst_line = f'{{"type":"uninstall_done","app_name":"Xcode","freed_bytes":{large_bytes},"success":true}}'

    bridge._handle_clean_progress_line(prog_line)
    bridge._handle_clean_progress_line(done_line)
    bridge._handle_uninstall_progress_line(uninst_line)

    assert progresses == [(5, 10, large_bytes)]
    assert completed == [large_bytes]
    assert uninstalled == [("Xcode", large_bytes, True)]

    # Verify _safe_int preserves exact precision above IEEE 754 float 53-bit limit (2^53 + 1)
    from atbcmder.core.atbsys.schemas import _safe_int
    exact_64bit = (1 << 53) + 1
    assert _safe_int(exact_64bit) == exact_64bit
    assert _safe_int(str(exact_64bit)) == exact_64bit


def test_uninstall_list_parsing(qapp):
    """Verify uninstall list output emits uninstall_apps_loaded."""
    bridge = AtbSysBridge()
    received = []
    bridge.uninstall_apps_loaded.connect(lambda apps: received.append(apps))

    data = {
        "apps": [
            {
                "name": "TestApp",
                "bundle_id": "com.test.app",
                "version": "2.1",
                "size_bytes": 1000000,
                "path": "/Applications/TestApp.app",
            }
        ]
    }
    bridge._handle_uninstall_list_output(json.dumps(data))

    assert len(received) == 1
    apps = received[0]
    assert len(apps) == 1
    assert isinstance(apps[0], AppInfo)
    assert apps[0].name == "TestApp"
    assert apps[0].bundle_id == "com.test.app"


def test_uninstall_preview_and_progress(qapp):
    """Verify uninstall preview and execution progress parsing."""
    bridge = AtbSysBridge()
    preview_received = []
    progress_received = []
    completed_received = []

    bridge.uninstall_preview_ready.connect(lambda prev: preview_received.append(prev))
    bridge.uninstall_progress.connect(lambda app, done, tot: progress_received.append((app, done, tot)))
    bridge.uninstall_completed.connect(lambda app, freed, ok: completed_received.append((app, freed, ok)))

    # Preview
    preview_data = {
        "app": {"name": "TestApp", "size_bytes": 5000},
        "remnants": [{"path": "/Users/test/Library/Caches/com.test.app", "size_bytes": 1200, "category": "caches"}],
        "total_bytes": 6200,
    }
    bridge._handle_uninstall_preview_output(json.dumps(preview_data))
    assert len(preview_received) == 1
    assert isinstance(preview_received[0], UninstallPreview)
    assert preview_received[0].total_bytes == 6200

    # Progress & completed
    bridge._uninstall_target = "TestApp"
    bridge._handle_uninstall_progress_line('{"type":"uninstall_progress","done":1,"total":3}')
    bridge._handle_uninstall_progress_line('{"type":"uninstall_done","freed_bytes":6200,"success":true}')

    assert len(progress_received) == 1
    assert progress_received[0] == ("TestApp", 1, 3)

    assert len(completed_received) == 1
    assert completed_received[0] == ("TestApp", 6200, True)


def test_bridge_unavailable_when_binary_missing(qapp, monkeypatch):
    """Verify operations emit bridge_unavailable if binary cannot be resolved."""
    bridge = AtbSysBridge()
    monkeypatch.setattr(bridge, "get_binary_path", lambda: None)

    unavailable = []
    bridge.bridge_unavailable.connect(lambda msg: unavailable.append(msg))

    assert bridge.start_status_watch() is False
    assert bridge.run_analyze("/tmp") is False
    assert bridge.run_clean_scan() is False
    assert bridge.run_uninstall_list() is False
    assert len(unavailable) == 4


def test_installer_find_binary_env_override(tmp_path, monkeypatch):
    """Verify ATBSYS_BIN environment variable takes highest priority."""
    fake_bin = tmp_path / "custom-atbsys"
    fake_bin.touch(mode=0o755)

    monkeypatch.setenv("ATBSYS_BIN", str(fake_bin))
    resolved = AtbSysInstaller.find_binary()
    assert resolved == fake_bin.resolve()


def test_installer_find_binary_frozen_app_bundle(tmp_path, monkeypatch):
    """Verify frozen app bundle binaries take precedence over local user share."""
    monkeypatch.delenv("ATBSYS_BIN", raising=False)

    # Setup simulated app bundle structure:
    # ATBCmder.app/Contents/MacOS/ATBCmder (executable)
    # ATBCmder.app/Contents/Resources/bin/atbsys (bundled tool)
    app_dir = tmp_path / "ATBCmder.app" / "Contents"
    macos_dir = app_dir / "MacOS"
    res_bin_dir = app_dir / "Resources" / "bin"
    macos_dir.mkdir(parents=True)
    res_bin_dir.mkdir(parents=True)

    fake_exe = macos_dir / "ATBCmder"
    fake_exe.touch(mode=0o755)

    bundled_bin = res_bin_dir / "atbsys"
    bundled_bin.touch(mode=0o755)

    # Also simulate local user share binary
    fake_home = tmp_path / "home"
    local_bin = fake_home / ".local" / "share" / "atbcmder" / "bin" / "atbsys"
    local_bin.parent.mkdir(parents=True)
    local_bin.touch(mode=0o755)

    monkeypatch.setattr(Path, "home", lambda: fake_home)
    monkeypatch.setattr(sys, "executable", str(fake_exe))
    monkeypatch.setattr(sys, "frozen", True, raising=False)

    resolved = AtbSysInstaller.find_binary()
    assert resolved == bundled_bin.resolve()


def test_installer_find_binary_nuitka_standalone_layout(tmp_path, monkeypatch):
    """A Nuitka bundle (install_source marker, no sys.frozen) prefers its own atbsys."""
    monkeypatch.delenv("ATBSYS_BIN", raising=False)
    monkeypatch.delattr(sys, "frozen", raising=False)

    bundle = tmp_path / "opt" / "atbcmder"
    bundle.mkdir(parents=True)
    fake_exe = bundle / "ATBCmder"
    fake_exe.touch(mode=0o755)
    (bundle / "install_source").write_text("deb\n", encoding="utf-8")
    bundled_bin = bundle / "atbsys"
    bundled_bin.touch(mode=0o755)

    fake_home = tmp_path / "home"
    local_bin = fake_home / ".local" / "share" / "atbcmder" / "bin" / "atbsys"
    local_bin.parent.mkdir(parents=True)
    local_bin.touch(mode=0o755)

    monkeypatch.setattr(Path, "home", lambda: fake_home)
    monkeypatch.setattr(sys, "executable", str(fake_exe))
    monkeypatch.setattr(AtbSysInstaller, "find_repo_root", classmethod(lambda cls: None))

    assert AtbSysInstaller.find_binary() == bundled_bin.resolve()

    # Without the marker the user's local copy wins again, as in a dev run.
    (bundle / "install_source").unlink()
    assert AtbSysInstaller.find_binary() == local_bin.resolve()


def test_installer_universal_build_selection(tmp_path, monkeypatch):
    """Verify build_binary and build_binary_async select universal build script when requested."""
    repo_dir = tmp_path / "repo"
    scripts_dir = repo_dir / "scripts"
    scripts_dir.mkdir(parents=True)

    univ_script = scripts_dir / "build_atbsys_universal.sh"
    univ_script.touch(mode=0o755)
    std_script = scripts_dir / "build_atbsys.sh"
    std_script.touch(mode=0o755)

    monkeypatch.setattr(AtbSysInstaller, "find_repo_root", lambda: repo_dir)
    monkeypatch.setattr(AtbSysInstaller, "can_build", lambda: True)

    with patch("subprocess.run") as mock_run, patch.object(AtbSysInstaller, "find_binary", return_value=Path("/mock/bin")):
        mock_run.return_value.returncode = 0
        AtbSysInstaller.build_binary(universal=True)
        assert mock_run.call_args[0][0] == [str(univ_script)]

        AtbSysInstaller.build_binary(universal=False)
        assert mock_run.call_args[0][0] == [str(std_script)]


def test_installer_ensure_available_triggers_build_if_needed(tmp_path, monkeypatch):
    """Verify ensure_available calls build_binary if binary is missing and auto_build is True."""
    monkeypatch.setattr(AtbSysInstaller, "find_binary", lambda: None)
    monkeypatch.setattr(AtbSysInstaller, "can_build", lambda: True)

    built_bin = tmp_path / "built-atbsys"
    monkeypatch.setattr(AtbSysInstaller, "build_binary", lambda: built_bin)

    res = AtbSysInstaller.ensure_available(auto_build=True)
    assert res == built_bin


def test_stop_all_and_shutdown(qapp):
    """Verify stop_all and shutdown invoke all individual cancel methods."""
    bridge = AtbSysBridge()
    with patch.object(bridge, "stop_status_watch") as mock_status, \
         patch.object(bridge, "cancel_analyze") as mock_analyze, \
         patch.object(bridge, "cancel_clean") as mock_clean, \
         patch.object(bridge, "cancel_uninstall") as mock_uninstall:
        bridge.stop_all()
        mock_status.assert_called_once()
        mock_analyze.assert_called_once()
        mock_clean.assert_called_once()
        mock_uninstall.assert_called_once()

    with patch.object(bridge, "stop_all") as mock_all:
        bridge.shutdown()
        mock_all.assert_called_once()


def test_atbsys_bridge_live_binary_resolution():
    """Verify live discovery of atbsys on local development system."""
    bin_path = AtbSysInstaller.ensure_available(auto_build=False)
    if bin_path is not None:
        assert bin_path.exists()
        assert os.access(bin_path, os.X_OK)
        bridge = AtbSysBridge(binary_path=bin_path)
        assert bridge.get_binary_path() == bin_path


def test_stop_process_non_blocking_with_qtimer(qapp):
    """Verify _stop_process terminates asynchronously and schedules kill without blocking."""
    bridge = AtbSysBridge()
    proc = MagicMock(spec=QProcess)
    proc.state.return_value = QProcess.ProcessState.Running

    with patch("atbcmder.core.atbsys.bridge.QTimer.singleShot") as mock_timer:
        bridge._stop_process(proc, timeout_ms=500)

        proc.terminate.assert_called_once()
        mock_timer.assert_called_once()
        assert mock_timer.call_args[0][0] == 500
        # Verify proc.waitForFinished was NOT called (non-blocking)
        assert getattr(proc, "waitForFinished", MagicMock()).call_count == 0


def test_get_binary_path_defaults_auto_build_false():
    """Verify get_binary_path defaults to auto_build=False to avoid freezing the UI thread."""
    bridge = AtbSysBridge()
    with patch.object(AtbSysInstaller, "ensure_available") as mock_ensure:
        bridge.get_binary_path()
        mock_ensure.assert_called_once_with(auto_build=False)


def test_status_restart_spawn_failure_resets_watch(qapp):
    """Verify if _spawn_status_process fails during recovery, watch is stopped and error emitted."""
    bridge = AtbSysBridge()
    bridge._status_watch_requested = True
    bridge._status_crash_retries = 0

    bridge._spawn_status_process = MagicMock(return_value=False)

    errors = []
    unavailable = []
    bridge.error_occurred.connect(lambda msg: errors.append(msg))
    bridge.bridge_unavailable.connect(lambda msg: unavailable.append(msg))

    bridge._on_status_finished(1, QProcess.ExitStatus.CrashExit)

    assert bridge._status_watch_requested is False
    assert len(errors) == 1
    assert len(unavailable) == 1
    assert "restart failed" in errors[0]


def test_build_bridge_async_trigger(qapp):
    """Verify build_bridge_async triggers background compilation via QProcess."""
    bridge = AtbSysBridge()
    mock_proc = MagicMock(spec=QProcess)

    with patch.object(AtbSysInstaller, "build_binary_async", return_value=mock_proc):
        started = bridge.build_bridge_async()
        assert started is True
        assert bridge._build_process == mock_proc

        # Re-entrant call while building returns False
        assert bridge.build_bridge_async() is False


def test_build_bridge_async_missing_compiler(qapp):
    """Verify build_bridge_async handles missing compiler gracefully."""
    bridge = AtbSysBridge()
    errors = []
    bridge.error_occurred.connect(lambda msg: errors.append(msg))

    with patch.object(AtbSysInstaller, "build_binary_async", return_value=None):
        started = bridge.build_bridge_async()
        assert started is False
        assert len(errors) == 1
        assert "Cannot build atbsys" in errors[0]


def test_build_bridge_async_error_occurred(qapp):
    """Verify build_bridge_async connects errorOccurred and emits error_occurred."""
    bridge = AtbSysBridge()
    errors = []
    bridge.error_occurred.connect(lambda msg: errors.append(msg))

    mock_proc = MagicMock(spec=QProcess)
    bridge._build_process = mock_proc
    bridge._on_build_error(QProcess.ProcessError.FailedToStart)

    assert bridge._build_process is None
    assert mock_proc.deleteLater.called
    assert len(errors) == 1
    assert "build process error" in errors[0]


def test_stop_all_cleans_up_build_process(qapp):
    """Verify stop_all terminates active _build_process."""
    bridge = AtbSysBridge()
    mock_proc = MagicMock(spec=QProcess)
    mock_proc.state.return_value = QProcess.ProcessState.Running
    bridge._build_process = mock_proc

    stopped_procs = []
    bridge._stop_process = lambda p: stopped_procs.append(p)

    bridge.stop_all()

    assert bridge._build_process is None
    assert mock_proc in stopped_procs


def test_status_watch_consumer_refcounting_and_stop_all(qapp, tmp_path):
    """Verify acquire/release_status_watch ref-counts consumers and stop_all clears them."""
    fake_bin = tmp_path / "atbsys"
    fake_bin.touch(mode=0o755)
    bridge = AtbSysBridge(binary_path=fake_bin)

    spawned_procs = []

    def fake_spawn() -> bool:
        proc = MagicMock(spec=QProcess)
        proc.state.return_value = QProcess.ProcessState.Running
        bridge._status_process = proc
        spawned_procs.append(proc)
        return True

    bridge._spawn_status_process = fake_spawn
    bridge._stop_process = lambda p, **kw: None

    # First consumer starts the process
    assert bridge.acquire_status_watch("toolbar") is True
    assert len(spawned_procs) == 1
    assert bridge.is_status_watching() is True
    assert bridge._status_watch_consumers == {"toolbar"}

    # Second consumer reuses the already-running process without respawning
    assert bridge.acquire_status_watch("panel") is True
    assert len(spawned_procs) == 1
    assert bridge._status_watch_consumers == {"toolbar", "panel"}

    # Releasing first consumer keeps watching active for the second
    bridge.release_status_watch("toolbar")
    assert bridge.is_status_watching() is True
    assert bridge._status_watch_consumers == {"panel"}

    # Releasing last consumer stops the status process
    bridge.release_status_watch("panel")
    assert bridge.is_status_watching() is False
    assert bridge._status_process is None
    assert bridge._status_watch_consumers == set()

    # stop_all clears active consumers and stops running watch
    assert bridge.acquire_status_watch("toolbar") is True
    bridge.stop_all()
    assert bridge._status_watch_consumers == set()
    assert bridge.is_status_watching() is False


def test_status_watch_preserves_interval_and_manual_pause(qapp, tmp_path):
    """Verify stop/acquire preserves interval and respects explicit user pause."""
    fake_bin = tmp_path / "atbsys"
    fake_bin.touch(mode=0o755)
    bridge = AtbSysBridge(binary_path=fake_bin)

    spawn_count = 0

    def fake_spawn() -> bool:
        nonlocal spawn_count
        spawn_count += 1
        proc = MagicMock(spec=QProcess)
        proc.state.return_value = QProcess.ProcessState.Running
        bridge._status_process = proc
        return True

    bridge._spawn_status_process = fake_spawn
    bridge._stop_process = lambda p, **kw: None

    # Custom interval is preserved across stop_status_watch -> acquire_status_watch
    assert bridge.start_status_watch(5.0) is True
    assert bridge.get_status_interval() == 5
    bridge.stop_status_watch()
    assert bridge.acquire_status_watch("toolbar") is True
    assert bridge.get_status_interval() == 5
    assert spawn_count == 2

    # Explicit user pause (stop_status_watch while consumer already registered):
    # re-acquiring the same consumer (e.g. toolbar relayout) must NOT override the pause
    bridge.stop_status_watch()
    assert bridge.acquire_status_watch("toolbar") is False
    assert bridge.is_status_watching() is False
    assert spawn_count == 2

    # A new consumer (e.g. SystemStatusPanel) DOES start watching
    assert bridge.acquire_status_watch("panel") is True
    assert bridge.is_status_watching() is True
    assert spawn_count == 3

    # Releasing and re-acquiring the paused consumer starts watching again
    bridge.release_status_watch("panel")
    bridge.stop_status_watch()
    bridge.release_status_watch("toolbar")
    assert bridge.acquire_status_watch("toolbar") is True
    assert bridge.is_status_watching() is True
    assert spawn_count == 4


def test_status_watch_failed_acquire_does_not_leak_consumer(qapp):
    """Verify failed start_status_watch removes consumer so later retry succeeds."""
    bridge = AtbSysBridge()
    available = False

    def fake_get_bin(auto_build: bool = False):
        return Path("/tmp/fake-atbsys") if available else None

    bridge.get_binary_path = fake_get_bin
    bridge._spawn_status_process = lambda: (
        setattr(bridge, "_status_process", MagicMock(spec=QProcess)) or True
    )
    bridge._stop_process = lambda p, **kw: None

    assert bridge.acquire_status_watch("toolbar") is False
    assert bridge._status_watch_consumers == set()

    available = True
    assert bridge.acquire_status_watch("toolbar") is True
    assert bridge._status_watch_consumers == {"toolbar"}
    assert bridge.is_status_watching() is True
    bridge.stop_all()


def test_find_binary_discovers_build_linux_atbsys(tmp_path, monkeypatch):
    """Dev discovery should pick up binaries built by scripts/linux/build_atbsys_linux.sh on Linux."""
    linux_bin = tmp_path / "build" / "linux" / "atbsys"
    linux_bin.parent.mkdir(parents=True)
    linux_bin.write_text("#!/bin/sh\n", encoding="utf-8")
    linux_bin.chmod(0o755)
    monkeypatch.delenv("ATBSYS_BIN", raising=False)
    monkeypatch.setattr("sys.platform", "linux")
    monkeypatch.setattr(AtbSysInstaller, "find_repo_root", classmethod(lambda cls: tmp_path))
    monkeypatch.setattr("atbcmder.core.atbsys.bridge_installer._is_packaged_build", lambda _dir: False)
    assert AtbSysInstaller.find_binary() == linux_bin.resolve()


def test_find_binary_ignores_build_linux_atbsys_on_macos(tmp_path, monkeypatch):
    """macOS must never pick up a cross-compiled Linux ELF from build/linux/atbsys."""
    linux_bin = tmp_path / "build" / "linux" / "atbsys"
    linux_bin.parent.mkdir(parents=True)
    linux_bin.write_text("#!/bin/sh\n", encoding="utf-8")
    linux_bin.chmod(0o755)
    monkeypatch.delenv("ATBSYS_BIN", raising=False)
    monkeypatch.setattr("sys.platform", "darwin")
    monkeypatch.setattr(AtbSysInstaller, "find_repo_root", classmethod(lambda cls: tmp_path))
    monkeypatch.setattr("atbcmder.core.atbsys.bridge_installer._is_packaged_build", lambda _dir: False)
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path / "empty-home"))
    monkeypatch.setattr("shutil.which", lambda _name: None)
    assert AtbSysInstaller.find_binary() is None


def test_go_build_env_sets_gotoolchain_and_static_cgo_on_linux(tmp_path, monkeypatch):
    """Direct go build fallbacks must honor .go-version and build statically on Linux."""
    go_ver = tmp_path / "src" / "atbsys-bridge" / ".go-version"
    go_ver.parent.mkdir(parents=True)
    go_ver.write_text("1.26.10\n", encoding="utf-8")
    monkeypatch.delenv("GOTOOLCHAIN", raising=False)
    monkeypatch.delenv("CGO_ENABLED", raising=False)
    monkeypatch.setattr("sys.platform", "linux")
    env = AtbSysInstaller._go_build_env(tmp_path)
    assert env["GOTOOLCHAIN"] == "go1.26.10"
    assert env["GOWORK"] == "off"
    assert env["CGO_ENABLED"] == "0"


