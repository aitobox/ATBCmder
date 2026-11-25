"""Issue #231: Space-key folder sizing runs off the GUI thread and can be cancelled."""

import threading

from atbcmder.core import file_ops
from atbcmder.core.fs_model import FileSystemModel


def _loaded_model(qtbot, path) -> FileSystemModel:
    model = FileSystemModel()
    model.navigate_to(str(path))
    qtbot.waitUntil(lambda: not model.is_loading, timeout=5000)
    return model


def _row_of(model: FileSystemModel, name: str) -> int:
    return next(i for i, e in enumerate(model.entries) if e.name == name)


def test_space_sizes_folder_in_background(qtbot, tmp_path, monkeypatch) -> None:
    sub = tmp_path / "sub"
    sub.mkdir()
    (sub / "a.bin").write_bytes(b"x" * 1000)
    (sub / "b.bin").write_bytes(b"y" * 234)
    model = _loaded_model(qtbot, tmp_path)

    gui_thread = threading.current_thread()
    real_stats = file_ops.calc_dir_stats
    threads: list[threading.Thread] = []

    def _tracking_stats(*args, **kwargs):
        threads.append(threading.current_thread())
        return real_stats(*args, **kwargs)

    def _forbidden(*_a, **_kw):
        raise AssertionError("calc_dir_size ran synchronously")

    monkeypatch.setattr(file_ops, "calc_dir_size", _forbidden)
    monkeypatch.setattr("atbcmder.deep.dir_size_calc.calc_dir_stats", _tracking_stats)

    row = _row_of(model, "sub")
    model.calculate_dir_size(row)
    assert model.entries[row].size == -2  # placeholder shown at once

    qtbot.waitUntil(lambda: model.entries[_row_of(model, "sub")].size == 1234, timeout=5000)
    assert threads and all(t is not gui_thread for t in threads)


def test_navigating_away_cancels_pending_sizing(qtbot, tmp_path, monkeypatch) -> None:
    sub = tmp_path / "sub"
    sub.mkdir()
    other = tmp_path / "other"
    other.mkdir()
    release = threading.Event()

    def _slow_stats(path, cancel_check=None):
        while not release.wait(0.01):
            if cancel_check and cancel_check():
                return 0, 0, 0
        return 1, 0, 99

    monkeypatch.setattr("atbcmder.deep.dir_size_calc.calc_dir_stats", _slow_stats)
    model = _loaded_model(qtbot, tmp_path)
    row = _row_of(model, "sub")
    entry = model.entries[row]
    model.calculate_dir_size(row)
    assert entry.size == -2

    model.navigate_to(str(other))
    assert entry.size == -1  # placeholder reverted, job cancelled
    qtbot.waitUntil(lambda: not model.is_loading, timeout=5000)
    release.set()
    qtbot.wait(100)
    assert all(e.size != 99 for e in model.entries)
    model.shutdown()
