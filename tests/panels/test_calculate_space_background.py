"""Issue #231: Calculate Space runs once in the background; quitting stops searches."""

import threading


from atbcmder.core import file_ops
from atbcmder.ui.main_window import MainWindow


def _window(qtbot, path) -> MainWindow:
    win = MainWindow()
    qtbot.addWidget(win)
    win._skip_app_quit = True
    model = win.active_panel.current_model()
    model.navigate_to(str(path))
    qtbot.waitUntil(lambda: not model.is_loading and model.current_path == str(path), timeout=5000)
    return win


def test_calculate_space_walks_each_folder_once_off_the_gui_thread(qtbot, tmp_path, monkeypatch) -> None:
    for name, size in (("a", 100), ("b", 50)):
        d = tmp_path / name
        d.mkdir()
        (d / "f.bin").write_bytes(b"x" * size)
    (tmp_path / "loose.bin").write_bytes(b"y" * 7)
    win = _window(qtbot, tmp_path)
    model = win.active_panel.current_model()

    gui = threading.current_thread()
    walks: list[tuple[str, threading.Thread]] = []
    real = file_ops.calc_dir_stats

    def _tracking(path, cancel_check=None):
        walks.append((path, threading.current_thread()))
        return real(path, cancel_check=cancel_check)

    monkeypatch.setattr(file_ops, "calc_dir_stats", _tracking)
    monkeypatch.setattr("atbcmder.deep.dir_size_calc.calc_dir_stats", _tracking)
    shown: list[str] = []
    # The totals go to the status line, not an alert (#455).
    monkeypatch.setattr(win.active_panel, "show_status_message", lambda msg, *a, **k: shown.append(msg))

    for i, e in enumerate(model.entries):
        if e.name in ("a", "b", "loose.bin"):
            model.toggle_selection(i)
    assert len(model.selected_indices) == 3

    win.cmd_CalculateSpace()
    qtbot.waitUntil(lambda: bool(shown), timeout=5000)

    assert sorted(p for p, _ in walks) == sorted([str(tmp_path / "a"), str(tmp_path / "b")])
    assert all(t is not gui for _, t in walks)
    assert "157" in shown[0] and "Files: 3" in shown[0]
    sizes = {e.name: e.size for e in model.entries}
    assert sizes["a"] == 100 and sizes["b"] == 50


def test_quit_closes_search_dialogs(qtbot, tmp_path) -> None:
    win = _window(qtbot, tmp_path)
    dlg = win._new_search_dialog(str(tmp_path))
    stopped: list[bool] = []
    dlg._stop_search = lambda: stopped.append(True)  # type: ignore[method-assign]
    dlg.show()
    win.close()
    assert stopped
    assert win._search_dialogs == []
