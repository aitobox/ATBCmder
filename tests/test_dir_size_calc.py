"""Regression tests for issue #158 — DirSizeCalculator completion tracking.

``_on_finished`` used to prune ``self._workers`` by polling
``is_thread_running``.  When several workers finished before the GUI thread
processed the first queued ``finished`` signal, the set emptied at once and
``all_completed`` fired prematurely (and repeatedly) before the remaining
queued ``dir_completed`` results arrived.
"""
from __future__ import annotations

import threading
import time

from atbcmder.deep import dir_size_calc
from atbcmder.deep.dir_size_calc import DirSizeCalculator, DirSizeJob


def _wait_native_threads_done(timeout: float = 3.0) -> None:
    """Block (without spinning the Qt event loop) until all workers exit."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if all(w.isFinished() for w in list(dir_size_calc._LIVE_WORKERS)):
            return
        time.sleep(0.01)
    raise AssertionError("workers did not finish in time")


def test_all_completed_fires_once_after_every_result(qtbot, monkeypatch) -> None:
    """All workers finish natively before the GUI thread processes any signal."""
    monkeypatch.setattr(dir_size_calc, "calc_dir_stats", lambda p, cancel_check=None: (1, 0, 7))
    calc = DirSizeCalculator(max_workers=4)
    events: list[tuple] = []
    calc.dir_completed.connect(lambda row, path, *a: events.append(("dir", row)))
    calc.all_completed.connect(lambda: events.append(("all",)))
    calc.add_jobs([DirSizeJob(row=i, path=f"/d{i}") for i in range(4)])
    calc.start()
    # Let every native thread run to completion while queued signals pile up.
    _wait_native_threads_done()
    qtbot.waitUntil(lambda: ("all",) in events, timeout=3000)
    qtbot.wait(100)  # flush any stray duplicate emissions
    assert events.count(("all",)) == 1
    assert events[-1] == ("all",)
    assert sorted(e[1] for e in events if e[0] == "dir") == [0, 1, 2, 3]


def test_queue_larger_than_pool_delivers_every_result(qtbot, monkeypatch) -> None:
    monkeypatch.setattr(dir_size_calc, "calc_dir_stats", lambda p, cancel_check=None: (1, 1, 3))
    calc = DirSizeCalculator(max_workers=2)
    rows: list[int] = []
    done: list[int] = []
    calc.dir_completed.connect(lambda row, *a: rows.append(row))
    calc.all_completed.connect(lambda: done.append(len(rows)))
    calc.add_jobs([DirSizeJob(row=i, path=f"/d{i}") for i in range(9)])
    calc.start()
    qtbot.waitUntil(lambda: bool(done), timeout=5000)
    qtbot.wait(100)
    assert done == [9]
    assert sorted(rows) == list(range(9))


def test_cancel_never_emits_all_completed(qtbot, monkeypatch) -> None:
    release = threading.Event()

    def slow(path, cancel_check=None):
        while not release.is_set():
            if cancel_check is not None and cancel_check():
                return 0, 0, 0
            time.sleep(0.01)
        return 1, 0, 1

    monkeypatch.setattr(dir_size_calc, "calc_dir_stats", slow)
    calc = DirSizeCalculator(max_workers=2)
    done: list[int] = []
    calc.all_completed.connect(lambda: done.append(1))
    calc.add_jobs([DirSizeJob(row=i, path=f"/d{i}") for i in range(4)])
    calc.start()
    qtbot.wait(30)
    calc.cancel()
    qtbot.waitUntil(lambda: not dir_size_calc._LIVE_WORKERS, timeout=3000)
    qtbot.wait(50)
    assert done == []


def test_stale_worker_finish_after_restart_does_not_complete_new_run(qtbot, monkeypatch) -> None:
    """A cancelled worker's late ``finished`` must not end the next run early."""
    release_old = threading.Event()
    release_new = threading.Event()

    def stats(path, cancel_check=None):
        gate = release_old if path == "/old" else release_new
        gate.wait(5)
        return 1, 0, 1

    monkeypatch.setattr(dir_size_calc, "calc_dir_stats", stats)
    calc = DirSizeCalculator(max_workers=2)
    done: list[int] = []
    rows: list[str] = []
    calc.dir_completed.connect(lambda row, path, *a: rows.append(path))
    calc.all_completed.connect(lambda: done.append(1))
    calc.add_jobs([DirSizeJob(row=0, path="/old")])
    calc.start()
    qtbot.wait(20)
    calc.cancel()  # old worker ignores the request (blocked on gate)
    calc.add_jobs([DirSizeJob(row=0, path="/new")])
    calc.start()
    release_old.set()
    qtbot.wait(150)  # old worker's finished is processed while /new still runs
    assert done == []
    release_new.set()
    qtbot.waitUntil(lambda: bool(done), timeout=3000)
    qtbot.wait(50)
    assert done == [1]
    assert rows == ["/new"]


def test_count_dir_content_leaves_no_directory_on_spinner(qtbot, monkeypatch, tmp_path) -> None:
    """End-to-end: every selected directory gets its size (none stays ``-2``)."""
    from unittest.mock import patch

    from atbcmder.ui.main_window import MainWindow

    root = tmp_path.resolve()
    for i in range(6):
        d = root / f"d{i}"
        d.mkdir()
        (d / "f.txt").write_text("x" * (i + 1))

    monkeypatch.setattr("atbcmder.core.session_manager.SessionManager.load", lambda: None)
    monkeypatch.setattr(
        "atbcmder.ui.main_window.MainWindow._show_release_notes", lambda *a, **kw: None
    )

    def mock_get(*keys, default=None):
        key = "/".join(keys)
        if "left_path" in key or "right_path" in key:
            return str(root)
        return default

    with patch("atbcmder.core.config.Config.get", side_effect=mock_get):
        window = MainWindow()
        qtbot.addWidget(window)
        window.show()
        model = window.active_panel.current_model()
        qtbot.waitUntil(
            lambda: model.current_path == str(root)
            and (model._loader is None or not model._loader.isRunning())
            and any(e.name == "d5" for e in model.entries),
            timeout=5000,
        )
        window.cmd_CountDirContent()
        qtbot.waitUntil(lambda: window._active_dir_calc is None, timeout=5000)
        dirs = {e.name: e.size for e in model.entries if e.is_dir and e.name != ".."}
        assert dirs == {f"d{i}": i + 1 for i in range(6)}
        assert window._dcs_size == sum(range(1, 7))


def test_destroyed_calculator_ignores_late_worker_completion(qtbot, monkeypatch) -> None:
    """Deleting the calculator mid-run must not invoke slots on the dead object."""
    from shiboken6 import delete

    release = threading.Event()
    monkeypatch.setattr(
        dir_size_calc, "calc_dir_stats",
        lambda p, cancel_check=None: (release.wait(5), (1, 0, 1))[1],
    )
    calc = DirSizeCalculator(max_workers=1)
    calc.add_jobs([DirSizeJob(row=0, path="/a"), DirSizeJob(row=1, path="/b")])
    calc.start()
    qtbot.wait(20)
    delete(calc)
    release.set()
    qtbot.waitUntil(lambda: not dir_size_calc._LIVE_WORKERS, timeout=3000)
    qtbot.wait(50)
