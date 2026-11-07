"""Regression tests for issue #124 — background worker cleanup.

Covers audit items 44-47: directory-size workers (cooperative cancel,
generation id, path-keyed results, lifetime), colour-tag loader (no GUI-thread
waits, stale results discarded), flat-view scandir iterator closing, and the
elevation launcher (frozen builds, conflicts, Windows wait, honest timeouts).
"""
from __future__ import annotations

import gc
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from PySide6.QtCore import QThread, Signal

from atbcmder.core import elevated_helper, elevation, fs_model
from atbcmder.core.elevation import ElevatedResult, ElevatorBase
from atbcmder.core.file_ops import calc_dir_stats
from atbcmder.deep import dir_size_calc
from atbcmder.deep.dir_size_calc import DirSizeCalculator, DirSizeJob


# ---------------------------------------------------------------------------
# Item 44 — directory-size calculator
# ---------------------------------------------------------------------------

def _make_tree(root: Path, n_dirs: int = 6) -> None:
    for i in range(n_dirs):
        d = root / f"d{i}"
        d.mkdir()
        (d / "f.txt").write_text("x" * 10)


def test_calc_dir_stats_honours_cancel_check(tmp_path: Path) -> None:
    _make_tree(tmp_path)
    full = calc_dir_stats(str(tmp_path))
    assert full == (6, 6, 60)
    calls = {"n": 0}

    def cancel() -> bool:
        calls["n"] += 1
        return calls["n"] > 1

    partial = calc_dir_stats(str(tmp_path), cancel_check=cancel)
    assert partial[1] < full[1] or partial[0] < full[0]


class _BlockingStats:
    """Stand-in for calc_dir_stats that blocks until cancelled or released."""

    def __init__(self, honour_cancel: bool = True) -> None:
        self.honour_cancel = honour_cancel
        self.started = threading.Event()
        self.release = threading.Event()
        self.saw_cancel = threading.Event()

    def __call__(self, path, cancel_check=None):
        self.started.set()
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and not self.release.is_set():
            if self.honour_cancel and cancel_check is not None and cancel_check():
                self.saw_cancel.set()
                return 0, 0, 0
            time.sleep(0.01)
        return 1, 0, 5


def test_cancel_interrupts_running_worker(qtbot, monkeypatch) -> None:
    fake = _BlockingStats()
    monkeypatch.setattr(dir_size_calc, "calc_dir_stats", fake)
    calc = DirSizeCalculator(max_workers=1)
    got: list = []
    calc.dir_completed.connect(lambda *a: got.append(a))
    calc.add_jobs([DirSizeJob(row=0, path="/x"), DirSizeJob(row=1, path="/y")])
    calc.start()
    assert fake.started.wait(2)
    calc.cancel()
    assert fake.saw_cancel.wait(2), "running worker never observed the cancel request"
    qtbot.waitUntil(lambda: not dir_size_calc._LIVE_WORKERS, timeout=3000)
    qtbot.wait(50)
    assert got == []


def test_deleting_calculator_keeps_running_workers_alive(qtbot, monkeypatch) -> None:
    fake = _BlockingStats(honour_cancel=False)  # simulates a slow, unresponsive walk
    monkeypatch.setattr(dir_size_calc, "calc_dir_stats", fake)
    calc = DirSizeCalculator(max_workers=2)
    calc.add_jobs([DirSizeJob(row=0, path="/x")])
    calc.start()
    assert fake.started.wait(2)
    calc.cancel()
    calc.deleteLater()
    del calc
    qtbot.wait(20)
    gc.collect()
    # The worker is anchored until its native thread finishes.
    assert dir_size_calc._LIVE_WORKERS
    fake.release.set()
    qtbot.waitUntil(lambda: not dir_size_calc._LIVE_WORKERS, timeout=3000)


def test_results_carry_path(qtbot, tmp_path: Path) -> None:
    _make_tree(tmp_path, 3)
    calc = DirSizeCalculator(max_workers=2)
    got: dict[str, tuple] = {}
    calc.dir_completed.connect(lambda row, path, f, d, s: got.__setitem__(path, (row, f, d, s)))
    jobs = [DirSizeJob(row=i, path=str(tmp_path / f"d{i}")) for i in range(3)]
    calc.add_jobs(jobs)
    with qtbot.waitSignal(calc.all_completed, timeout=3000):
        calc.start()
    assert set(got) == {j.path for j in jobs}
    assert got[jobs[2].path] == (2, 1, 0, 10)


def test_stale_generation_results_are_dropped(qtbot) -> None:
    calc = DirSizeCalculator(max_workers=1)
    got: list = []
    calc.dir_completed.connect(lambda *a: got.append(a))
    old_gen = calc._generation
    calc.cancel()
    calc.start()
    calc._on_result(old_gen, 0, "/old", 1, 1, 1)
    assert got == []
    calc._on_result(calc._generation, 0, "/new", 1, 1, 1)
    assert got == [(0, "/new", 1, 1, 1)]


# ---------------------------------------------------------------------------
# Item 45 — colour-tag loader
# ---------------------------------------------------------------------------

class _FakeTagLoader(QThread):
    tags_ready = Signal(dict)
    instances: list["_FakeTagLoader"] = []

    def __init__(self, entries, parent=None) -> None:
        super().__init__(parent)
        self.wait_calls = 0
        self.go = threading.Event()
        self.payload: dict = {}
        _FakeTagLoader.instances.append(self)

    def wait(self, *args):  # type: ignore[override]
        self.wait_calls += 1
        return super().wait(*args)

    def run(self) -> None:
        self.go.wait(5)
        self.tags_ready.emit(self.payload)


def test_tag_loader_restart_never_blocks_and_drops_stale(qtbot, monkeypatch) -> None:
    _FakeTagLoader.instances.clear()
    monkeypatch.setattr(fs_model, "ColorTagLoader", _FakeTagLoader)
    monkeypatch.setattr(fs_model.sys, "platform", "darwin")
    model = fs_model.FileSystemModel()
    model._cfg = MagicMock()
    model._cfg.get.return_value = True

    model._start_tag_loader()
    old = _FakeTagLoader.instances[-1]
    old.payload = {"/old": ["Red"]}
    model._start_tag_loader()
    new = _FakeTagLoader.instances[-1]
    new.payload = {"/new": ["Blue"]}

    assert old is not new
    assert old.wait_calls == 0, "GUI thread waited on the stale loader"
    assert old.isInterruptionRequested()

    # The stale loader delivers late: it must not leak into the fresh cache.
    old.go.set()
    qtbot.waitUntil(lambda: old.isFinished(), timeout=3000)
    qtbot.wait(50)
    assert "/old" not in model._color_tag_cache

    new.go.set()
    qtbot.waitUntil(lambda: "/new" in model._color_tag_cache, timeout=3000)
    model.shutdown()


def test_stale_generation_tags_ignored_even_if_queued(qtbot) -> None:
    model = fs_model.FileSystemModel()
    gen = model._tag_generation
    model._tag_generation += 1
    model._on_tags_ready_for_generation(gen, {"/stale": ["Red"]})
    assert "/stale" not in model._color_tag_cache
    model._on_tags_ready_for_generation(model._tag_generation, {"/ok": ["Red"]})
    assert model._color_tag_cache["/ok"] == ["Red"]


@pytest.mark.skipif(sys.platform != "darwin", reason="tag reading is macOS-only")
def test_interrupted_color_tag_loader_emits_nothing(tmp_path: Path) -> None:
    (tmp_path / "a.txt").write_text("a")

    class _Interrupted(fs_model.ColorTagLoader):
        def isInterruptionRequested(self) -> bool:  # type: ignore[override]
            return True

    loader = _Interrupted([fs_model.FileEntry(filepath=str(tmp_path / "a.txt"))])
    got: list = []
    loader.tags_ready.connect(lambda d: got.append(d))
    loader.run()
    assert got == []


# ---------------------------------------------------------------------------
# Item 46 — flat-view scandir iterators
# ---------------------------------------------------------------------------

class _TrackedScandir:
    def __init__(self, real, registry: list) -> None:
        self._real = real
        self.closed = False
        registry.append(self)

    def __iter__(self):
        return self

    def __next__(self):
        return next(self._real)

    def __enter__(self):
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def close(self) -> None:
        self.closed = True
        self._real.close()


def _deep_tree(root: Path) -> None:
    cur = root
    for i in range(5):
        (cur / f"f{i}.txt").write_text("x")
        cur = cur / f"sub{i}"
        cur.mkdir()
    (cur / "leaf.txt").write_text("x")


@pytest.mark.parametrize("cancel_after", [None, 3])
def test_scan_flat_closes_every_iterator(tmp_path: Path, monkeypatch, cancel_after) -> None:
    _deep_tree(tmp_path)
    loader = fs_model.DirectoryLoader(str(tmp_path), show_hidden=False, flat_view=True)
    opened: list[_TrackedScandir] = []
    real_scandir = os.scandir

    def fake_scandir(path):
        it = _TrackedScandir(real_scandir(path), opened)
        if cancel_after is not None and len(opened) >= cancel_after:
            loader.cancel()
        return it

    monkeypatch.setattr(fs_model.os, "scandir", fake_scandir)
    sink: list = []
    loader._scan_flat(str(tmp_path), sink)
    assert opened
    assert all(it.closed for it in opened), "scandir iterator leaked"
    if cancel_after is None:
        assert len(sink) == 6


# ---------------------------------------------------------------------------
# Item 47 — elevation
# ---------------------------------------------------------------------------

class _Passthrough(ElevatorBase):
    def __init__(self) -> None:
        self.commands: list[list[str]] = []

    def is_available(self) -> bool:
        return True

    def run_elevated(self, command, description=""):
        self.commands.append(command)
        p = subprocess.run(command, capture_output=True, text=True)
        return ElevatedResult(success=p.returncode == 0, message=p.stderr.strip(),
                              stderr=p.stderr, return_code=p.returncode)


def test_helper_copy_refuses_existing_destination(tmp_path: Path) -> None:
    (tmp_path / "a.txt").write_text("new")
    (tmp_path / "b.txt").write_text("old")
    rc = elevated_helper.main(["copy", str(tmp_path / "a.txt"), str(tmp_path / "b.txt")])
    assert rc == elevated_helper.EXIT_CONFLICT
    assert (tmp_path / "b.txt").read_text() == "old"
    rc = elevated_helper.main(["copy", "--overwrite", str(tmp_path / "a.txt"), str(tmp_path / "b.txt")])
    assert rc == 0
    assert (tmp_path / "b.txt").read_text() == "new"


def test_helper_copy_dir_into_dir_with_existing_target(tmp_path: Path) -> None:
    src = tmp_path / "src"
    src.mkdir()
    (src / "a.txt").write_text("a")
    dest = tmp_path / "dest"
    (dest / "src").mkdir(parents=True)
    rc = elevated_helper.main(["copy", str(src), str(dest / "src")])
    assert rc == elevated_helper.EXIT_CONFLICT
    assert not (dest / "src" / "a.txt").exists()


def test_helper_move_conflict_keeps_source(tmp_path: Path) -> None:
    (tmp_path / "a.txt").write_text("a")
    (tmp_path / "b.txt").write_text("b")
    rc = elevated_helper.main(["move", str(tmp_path / "a.txt"), str(tmp_path / "b.txt")])
    assert rc == elevated_helper.EXIT_CONFLICT
    assert (tmp_path / "a.txt").exists() and (tmp_path / "b.txt").read_text() == "b"


def test_helper_usage_error() -> None:
    assert elevated_helper.main(["bogus"]) == elevated_helper.EXIT_USAGE
    assert elevated_helper.main([]) == elevated_helper.EXIT_USAGE


def test_elevator_copy_reports_conflict(tmp_path: Path) -> None:
    (tmp_path / "a.txt").write_text("new")
    (tmp_path / "b.txt").write_text("old")
    el = _Passthrough()
    res = el.copy(str(tmp_path / "a.txt"), str(tmp_path / "b.txt"))
    assert not res.success and res.conflict
    res = el.copy(str(tmp_path / "a.txt"), str(tmp_path / "b.txt"), overwrite=True)
    assert res.success and not res.conflict
    assert (tmp_path / "b.txt").read_text() == "new"


def test_elevator_move_delete_mkdir(tmp_path: Path) -> None:
    el = _Passthrough()
    (tmp_path / "a.txt").write_text("a")
    assert el.move(str(tmp_path / "a.txt"), str(tmp_path / "m.txt")).success
    assert (tmp_path / "m.txt").exists()
    assert el.mkdir(str(tmp_path / "x" / "y")).success
    assert (tmp_path / "x" / "y").is_dir()
    assert el.delete(str(tmp_path / "x")).success
    assert not (tmp_path / "x").exists()


def test_source_launcher_is_isolated_helper_script(monkeypatch) -> None:
    monkeypatch.delattr(sys, "frozen", raising=False)
    cmd = ElevatorBase.helper_command("mkdir", "/tmp/x")
    assert cmd[:2] == [sys.executable, "-I"]
    assert Path(cmd[2]).name == "elevated_helper.py" and Path(cmd[2]).is_file()
    assert cmd[3:] == ["mkdir", "/tmp/x"]


def test_frozen_launcher_reuses_app_executable(monkeypatch) -> None:
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    cmd = ElevatorBase.helper_command("delete", "/tmp/x")
    assert cmd == [sys.executable, elevated_helper.FROZEN_FLAG, "delete", "/tmp/x"]


def test_main_dispatches_elevated_helper(monkeypatch, tmp_path: Path) -> None:
    from atbcmder import main as app_main
    target = tmp_path / "made"
    monkeypatch.setattr(sys, "argv", ["atbcmder", elevated_helper.FROZEN_FLAG, "mkdir", str(target), "493"])
    with pytest.raises(SystemExit) as exc:
        app_main.main()
    assert exc.value.code == 0
    assert target.is_dir()


def test_windows_elevator_waits_and_reports_exit_code(monkeypatch) -> None:
    el = elevation.WindowsElevator()
    monkeypatch.setattr(el, "is_available", lambda: True)
    seen: dict = {}

    def fake_wait(batch_path: str):
        seen["batch"] = batch_path
        seen["existed"] = os.path.exists(batch_path)
        seen["content"] = Path(batch_path).read_text()
        return True, 5, 0

    monkeypatch.setattr(el, "_shell_execute_and_wait", fake_wait)
    res = el.run_elevated(["cmd", "arg"])
    assert seen["existed"]
    assert "exit /b" in seen["content"]
    assert not os.path.exists(seen["batch"]), "batch file not cleaned up"
    assert not res.success and res.return_code == 5

    monkeypatch.setattr(el, "_shell_execute_and_wait", lambda p: (True, 0, 0))
    assert el.run_elevated(["cmd"]).success

    monkeypatch.setattr(el, "_shell_execute_and_wait", lambda p: (False, -1, 1223))
    res = el.run_elevated(["cmd"])
    assert not res.success and "cancel" in res.message.lower()


def test_macos_elevator_has_no_hard_timeout_and_reports_unknown(monkeypatch) -> None:
    el = elevation.MacOSElevator()
    monkeypatch.setattr(el, "is_available", lambda: True)
    calls: list = []

    def fake_run(cmd, **kw):
        calls.append(kw)
        raise subprocess.TimeoutExpired(cmd, kw.get("timeout") or 0)

    monkeypatch.setattr(elevation.subprocess, "run", fake_run)
    res = el.run_elevated(["true"])
    assert calls[0].get("timeout") is None
    assert not res.success and "unknown" in res.message.lower()


def test_macos_elevator_user_cancel(monkeypatch) -> None:
    el = elevation.MacOSElevator()
    monkeypatch.setattr(el, "is_available", lambda: True)
    monkeypatch.setattr(
        elevation.subprocess, "run",
        lambda cmd, **kw: subprocess.CompletedProcess(cmd, 1, "", "execution error: User canceled. (-128)\n"),
    )
    res = el.run_elevated(["true"])
    assert not res.success and "cancel" in res.message.lower()


def test_macos_elevator_recovers_helper_exit_status(monkeypatch) -> None:
    el = elevation.MacOSElevator()
    monkeypatch.setattr(el, "is_available", lambda: True)
    monkeypatch.setattr(
        elevation.subprocess, "run",
        lambda cmd, **kw: subprocess.CompletedProcess(
            cmd, 1, "", "execution error: Destination already exists: /tmp/b (3)\n"),
    )
    res = el.run_elevated(["true"])
    assert res.conflict and res.return_code == elevated_helper.EXIT_CONFLICT
