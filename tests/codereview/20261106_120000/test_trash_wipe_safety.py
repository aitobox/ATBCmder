"""Issue #111: missing trash backend must not permanently delete; wipe failures are errors."""
import builtins
import os
import sys

import pytest

from atbcmder.core import file_ops
from atbcmder.core.file_ops import DeleteWorker, WipeWorker, wipe_path


def _run_delete(tmp_path, monkeypatch, resolution):
    f = tmp_path / "a.txt"
    f.write_text("x")
    monkeypatch.setitem(sys.modules, "atbcmder.platform.macos", None)  # ImportError
    real_import = builtins.__import__

    def fake_import(name, *a, **k):
        if name == "send2trash":
            raise ImportError("no send2trash")
        return real_import(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    w = DeleteWorker([str(f)], use_trash=True)
    prompts: list[str] = []
    w.trash_unavailable.connect(lambda p, m: (prompts.append(p), w.resolve_no_trash(resolution)),
                                type=__import__("PySide6.QtCore", fromlist=["Qt"]).Qt.DirectConnection)
    results: list[tuple[bool, str]] = []
    w.finished.connect(lambda ok, msg: results.append((ok, msg)))
    w.run()
    return f, prompts, results


def test_missing_trash_backend_prompts_and_skip_keeps_file(tmp_path, monkeypatch):
    f, prompts, _ = _run_delete(tmp_path, monkeypatch, "skip")
    assert prompts == [str(f)]
    assert f.exists()


def test_missing_trash_backend_delete_after_confirmation(tmp_path, monkeypatch):
    f, prompts, _ = _run_delete(tmp_path, monkeypatch, "delete")
    assert prompts and not f.exists()


def test_wipe_path_raises_on_permission_error(tmp_path, monkeypatch):
    f = tmp_path / "w.bin"
    f.write_bytes(b"secret")
    real_open = builtins.open

    def bad_open(p, mode="r", *a, **k):
        if str(p) == str(f) and "+" in mode:
            raise PermissionError("denied")
        return real_open(p, mode, *a, **k)

    monkeypatch.setattr(builtins, "open", bad_open)
    with pytest.raises(PermissionError):
        wipe_path(str(f), 1)
    assert f.exists()


def test_wipe_worker_reports_failure(tmp_path, monkeypatch):
    f = tmp_path / "w.bin"
    f.write_bytes(b"secret")

    def boom(path, passes=3, cancelled=None):
        raise PermissionError("denied")

    monkeypatch.setattr(file_ops, "wipe_path", boom)
    w = WipeWorker([str(f)], passes=1)
    res: list[tuple[bool, str]] = []
    w.finished.connect(lambda ok, m: res.append((ok, m)))
    w.run()
    assert res and res[0][0] is False and "denied" in res[0][1]


def test_wipe_path_honors_cancel_per_chunk(tmp_path):
    f = tmp_path / "big.bin"
    f.write_bytes(b"a" * 200000)
    calls = {"n": 0}

    def cancelled() -> bool:
        calls["n"] += 1
        return True

    with pytest.raises(InterruptedError):
        wipe_path(str(f), 3, cancelled)
    assert f.exists()
    assert calls["n"] == 1


def test_wipe_worker_directory_failure_not_swallowed(tmp_path, monkeypatch):
    d = tmp_path / "d"
    d.mkdir()
    (d / "x").write_text("1")
    monkeypatch.setattr(os, "rmdir", lambda p: (_ for _ in ()).throw(OSError("busy")))
    w = WipeWorker([str(d)], passes=1)
    res: list[tuple[bool, str]] = []
    w.finished.connect(lambda ok, m: res.append((ok, m)))
    w.run()
    assert res[0][0] is False
