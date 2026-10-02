from atbcmder.core.fs_model import FileSystemModel, FileEntry
from atbcmder.core.quick_search import QuickSearchOptions
from atbcmder.ui.file_panel import FilePanel
from PySide6.QtCore import Qt


def test_fs_model_filtering(tmp_path):
    d = tmp_path / "testdir"
    d.mkdir()
    (d / "apple.txt").write_text("")
    (d / "banana.txt").write_text("")
    (d / "cherry.jpg").write_text("")
    
    model = FileSystemModel()
    model._path = str(d)
    
    entries = []
    for p in sorted(d.iterdir()):
        fe = FileEntry(filepath=str(p))
        entries.append(fe)
        
    model.beginResetModel()
    model._entries = list(entries)
    model._all_entries = list(entries)
    model.endResetModel()
    
    model.set_filter("txt", QuickSearchOptions(match_beginning=False))
    entries = model.entries
    names = [e.name for e in entries]
    assert "apple.txt" in names
    assert "banana.txt" in names
    assert "cherry.jpg" not in names


def test_filter_focus_first_match_with_parent_dir(tmp_path):
    """When '..' is at index 0, filter should switch active_row to 1 (first real match)."""
    d = tmp_path / "subfolder"
    d.mkdir()
    (d / "apple.txt").write_text("")
    (d / "banana.txt").write_text("")
    (d / "cherry.txt").write_text("")

    model = FileSystemModel()
    model._path = str(d)

    parent_entry = FileEntry.virtual("..", is_dir=True, size=-1, mtime=0.0)
    apple = FileEntry.virtual("apple.txt", is_dir=False, size=10, mtime=100.0)
    banana = FileEntry.virtual("banana.txt", is_dir=False, size=10, mtime=100.0)
    cherry = FileEntry.virtual("cherry.txt", is_dir=False, size=10, mtime=100.0)
    all_entries = [parent_entry, apple, banana, cherry]

    model.beginResetModel()
    model._all_entries = list(all_entries)
    model._entries = list(all_entries)
    model._active_row = 3  # cherry.txt
    model.endResetModel()

    cursor_events = []
    model.cursor_restored.connect(cursor_events.append)

    # Filter for 'ban' -> entries will be ['..', 'banana.txt']
    model.set_filter("ban", QuickSearchOptions(match_beginning=False))
    assert len(model.entries) == 2
    assert model.entries[0].name == ".."
    assert model.entries[1].name == "banana.txt"
    # Should focus on banana.txt (index 1), not '..' (index 0)
    assert model._active_row == 1
    assert cursor_events[-1] == 1


def test_filter_focus_first_match_without_parent_dir():
    """When '..' is NOT at index 0 (e.g. root), filter should switch active_row to 0."""
    apple = FileEntry.virtual("apple.txt", is_dir=False, size=10, mtime=100.0)
    banana = FileEntry.virtual("banana.txt", is_dir=False, size=10, mtime=100.0)
    all_entries = [apple, banana]

    model = FileSystemModel()
    model.beginResetModel()
    model._all_entries = list(all_entries)
    model._entries = list(all_entries)
    model._active_row = 1  # banana.txt
    model.endResetModel()

    cursor_events = []
    model.cursor_restored.connect(cursor_events.append)

    model.set_filter("app", QuickSearchOptions(match_beginning=True))
    assert len(model.entries) == 1
    assert model.entries[0].name == "apple.txt"
    assert model._active_row == 0
    assert cursor_events[-1] == 0


def test_filter_focus_no_matches():
    """When no entries match, focus falls back to '..' at index 0 or -1 if empty."""
    parent_entry = FileEntry.virtual("..", is_dir=True, size=-1, mtime=0.0)
    apple = FileEntry.virtual("apple.txt", is_dir=False, size=10, mtime=100.0)
    all_entries = [parent_entry, apple]

    model = FileSystemModel()
    model.beginResetModel()
    model._all_entries = list(all_entries)
    model._entries = list(all_entries)
    model._active_row = 1
    model.endResetModel()

    # Filter with no matches -> only '..' remains
    model.set_filter("zzz", QuickSearchOptions())
    assert len(model.entries) == 1
    assert model.entries[0].name == ".."
    assert model._active_row == 0

    # Completely empty model
    empty_model = FileSystemModel()
    empty_model.beginResetModel()
    empty_model._all_entries = []
    empty_model._entries = []
    empty_model._active_row = -1
    empty_model.endResetModel()

    empty_model.set_filter("zzz", QuickSearchOptions())
    assert empty_model._active_row == -1


def test_filter_clear_restores_cursor():
    """Clearing filter restores active cursor to previous active entry."""
    parent_entry = FileEntry.virtual("..", is_dir=True, size=-1, mtime=0.0)
    apple = FileEntry.virtual("apple.txt", is_dir=False, size=10, mtime=100.0)
    banana = FileEntry.virtual("banana.txt", is_dir=False, size=10, mtime=100.0)
    cherry = FileEntry.virtual("cherry.txt", is_dir=False, size=10, mtime=100.0)
    all_entries = [parent_entry, apple, banana, cherry]

    model = FileSystemModel()
    model.beginResetModel()
    model._all_entries = list(all_entries)
    model._entries = list(all_entries)
    model.endResetModel()

    # Filter for 'ban' -> active_row is 1 ('banana.txt')
    model.set_filter("ban", QuickSearchOptions(match_beginning=False))
    assert model._active_row == 1
    assert model.get_active_entry().name == "banana.txt"

    # Clear filter -> all entries restored, banana.txt is index 2 in all_entries
    model.set_filter("", QuickSearchOptions())
    assert len(model.entries) == 4
    assert model._active_row == 2
    assert model.get_active_entry().name == "banana.txt"


def test_quick_search_overlay_filter_cursor_and_focus(qtbot, tmp_path):
    """FilePanel quick filter automatically switches cursor to first match without stealing edit focus."""
    d = tmp_path / "panel_filter_dir"
    d.mkdir()
    (d / "alpha.txt").write_text("a")
    (d / "beta.txt").write_text("b")
    (d / "gamma.txt").write_text("c")

    panel = FilePanel(str(d), side="left")
    qtbot.addWidget(panel)
    panel.show()
    panel.raise_()
    panel.activateWindow()

    model = panel.current_model()
    qtbot.waitUntil(lambda: model.rowCount() >= 3, timeout=2000)

    # Show quick filter — this must give focus to the overlay edit
    panel.show_quick_filter()
    assert not panel.quick_search_overlay.isHidden()
    assert panel.quick_search_overlay.mode == "filter"

    # Type "bet" to filter
    panel.quick_search_overlay.edit.setText("bet")
    qtbot.wait(50)

    # Active entry should automatically be beta.txt
    active = model.get_active_entry()
    assert active is not None
    assert active.name == "beta.txt"

    # Typing focus should still be in the search edit.
    # Use waitUntil so we tolerate asynchronous focus-settle across the suite.
    qtbot.waitUntil(lambda: panel.quick_search_overlay.edit.hasFocus(), timeout=500)


def test_quick_search_overlay_search_mode_cursor_and_focus(qtbot, tmp_path):
    """In search mode, typing in overlay immediately switches active cursor to first match."""
    d = tmp_path / "panel_search_dir"
    d.mkdir()
    (d / "alpha.txt").write_text("a")
    (d / "beta.txt").write_text("b")
    (d / "gamma.txt").write_text("c")

    panel = FilePanel(str(d), side="left")
    qtbot.addWidget(panel)
    panel.show()
    panel.raise_()
    panel.activateWindow()

    model = panel.current_model()
    qtbot.waitUntil(lambda: model.rowCount() >= 3, timeout=2000)

    # Show quick search — this must give focus to the overlay edit
    panel.show_quick_search()
    assert not panel.quick_search_overlay.isHidden()
    assert panel.quick_search_overlay.mode == "search"

    # Type "gam" in search mode
    panel.quick_search_overlay.edit.setText("gam")
    qtbot.wait(50)

    # Active entry should immediately be gamma.txt
    active = model.get_active_entry()
    assert active is not None
    assert active.name == "gamma.txt"

    # Search edit still has focus.
    # Use waitUntil so we tolerate asynchronous focus-settle across the suite.
    qtbot.waitUntil(lambda: panel.quick_search_overlay.edit.hasFocus(), timeout=500)
