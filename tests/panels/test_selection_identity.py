"""Issue #113: selection/cursor must follow file identity across sort and filter."""
from PySide6.QtCore import Qt

from atbcmder.core.fs_model import FileSystemModel


def _model(qtbot, tmp_path):
    sizes = {"a.txt": 300, "b.txt": 100, "c.log": 200, "d.txt": 50}
    for n, sz in sizes.items():
        (tmp_path / n).write_bytes(b"x" * sz)
    m = FileSystemModel()
    m.navigate_to(str(tmp_path))
    qtbot.waitUntil(lambda: any(e.name == "d.txt" for e in m.entries), timeout=5000)
    qtbot.wait(100)
    return m


def _select(m, names):
    for i, e in enumerate(m.entries):
        if e.name in names:
            m.toggle_selection(i)


def _sel_names(m):
    return {e.name for e in m.selected_entries()}


def test_sort_keeps_selection_and_cursor(qtbot, tmp_path):
    m = _model(qtbot, tmp_path)
    _select(m, {"a.txt", "c.log"})
    m.set_active_row(next(i for i, e in enumerate(m.entries) if e.name == "b.txt"))
    for col in range(m.columnCount()):
        for order in (Qt.SortOrder.DescendingOrder, Qt.SortOrder.AscendingOrder):
            m.sort(col, order)
            assert _sel_names(m) == {"a.txt", "c.log"}
            assert m.active_entry_name() == "b.txt"
    m.shutdown()


def test_filter_and_clear_keep_selection(qtbot, tmp_path):
    m = _model(qtbot, tmp_path)
    _select(m, {"a.txt", "c.log"})
    m.set_filter("*.txt")
    assert _sel_names(m) == {"a.txt"}
    m.set_filter("")
    assert _sel_names(m) == {"a.txt", "c.log"}
    m.shutdown()
