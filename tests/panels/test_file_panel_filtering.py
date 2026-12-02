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


def _isolate_config(tmp_path, monkeypatch):
    import atbcmder.core.config as config_module
    from atbcmder.core.config import Config

    cfg_dir = tmp_path / "cfg"
    cfg_dir.mkdir(exist_ok=True)
    monkeypatch.setattr(config_module, "_CONFIG_DIR", cfg_dir)
    monkeypatch.setattr(config_module, "_CONFIG_FILE", cfg_dir / "atbcmder.xml")
    old_instance = Config._instance
    Config._instance = None
    return old_instance


def _activate(qtbot, widget) -> None:
    widget.show()
    widget.raise_()
    widget.activateWindow()
    qtbot.waitUntil(lambda: widget.isActiveWindow(), timeout=2000)


def test_quick_filter_auto_hide_restores_view_focus_after_viewer_close(qtbot, tmp_path, monkeypatch):
    """Closing a viewer opened during quick filter must return focus to the file view, not DriveComboBox."""
    from PySide6.QtGui import QPixmap
    from PySide6.QtWidgets import QApplication
    from atbcmder.core.config import Config
    from atbcmder.ui.universal_viewer.dialog import UniversalViewerDialog

    old_cfg = _isolate_config(tmp_path, monkeypatch)
    try:
        Config().set("quick_filter", "auto_hide", True)
        Config().set("quick_search", "filter_only", True)

        d = tmp_path / "photos"
        d.mkdir()
        for name in ("pic_a.png", "pic_b.png"):
            pm = QPixmap(8, 8)
            pm.fill(Qt.GlobalColor.red)
            pm.save(str(d / name))
        (d / "notes.txt").write_text("hello")

        panel = FilePanel(str(d), side="left")
        qtbot.addWidget(panel)
        _activate(qtbot, panel)

        model = panel.current_model()
        view = panel.current_view()
        qtbot.waitUntil(lambda: model.rowCount() >= 4, timeout=2000)

        view.setFocus()
        panel.show_quick_filter()
        qtbot.keyClicks(panel.quick_search_overlay.edit, "pic")
        qtbot.waitUntil(lambda: model.rowCount() == 3, timeout=2000)  # .., pic_a.png, pic_b.png
        qtbot.keyClick(panel.quick_search_overlay.edit, Qt.Key.Key_Down)
        assert model.get_active_entry().name == "pic_b.png"
        assert panel.quick_search_overlay.edit.hasFocus()

        # Open a non-modal image viewer on top of the panel (as F3 does).
        viewer = UniversalViewerDialog(str(d / "pic_b.png"), panel)
        qtbot.addWidget(viewer)
        _activate(qtbot, viewer)

        qtbot.waitUntil(lambda: not panel.quick_search_overlay.isVisible(), timeout=2000)
        # Opening the viewer must not lose its own focus while the parent updates its stored focus slot.
        assert QApplication.activeWindow() is viewer

        # Press Escape to close the viewer and return activation to the panel window.
        viewer._handle_escape()
        qtbot.waitUntil(lambda: not viewer.isVisible(), timeout=2000)
        _activate(qtbot, panel)
        qtbot.wait(30)

        assert panel.focusWidget() is view
        assert QApplication.focusWidget() is view

        # Pressing Up must move the cursor up in the filtered list, not trigger DriveComboBox / parent navigation.
        qtbot.keyClick(QApplication.focusWidget(), Qt.Key.Key_Up)
        qtbot.wait(30)
        assert model.current_path == str(d)
        assert model.get_active_entry().name == "pic_a.png"
    finally:
        Config._instance = old_cfg


def test_quick_filter_focus_lost_does_not_steal_focus_from_sibling_widget(qtbot, tmp_path, monkeypatch):
    """Moving focus to another widget in the same window hides the filter bar without stealing focus back."""
    from PySide6.QtWidgets import QApplication, QLineEdit, QVBoxLayout, QWidget
    from atbcmder.core.config import Config

    old_cfg = _isolate_config(tmp_path, monkeypatch)
    try:
        Config().set("quick_filter", "auto_hide", True)

        d = tmp_path / "dir_sibling"
        d.mkdir()
        (d / "alpha.txt").write_text("a")

        host = QWidget()
        layout = QVBoxLayout(host)
        panel = FilePanel(str(d), side="left", parent=host)
        sibling = QLineEdit(host)
        layout.addWidget(panel)
        layout.addWidget(sibling)
        qtbot.addWidget(host)
        _activate(qtbot, host)

        qtbot.waitUntil(lambda: panel.current_model().rowCount() >= 2, timeout=2000)

        panel.show_quick_filter()
        qtbot.keyClicks(panel.quick_search_overlay.edit, "alp")
        qtbot.waitUntil(lambda: panel.quick_search_overlay.edit.hasFocus(), timeout=1000)

        sibling.setFocus()
        qtbot.waitUntil(lambda: not panel.quick_search_overlay.isVisible(), timeout=2000)
        assert QApplication.focusWidget() is sibling
    finally:
        Config._instance = old_cfg


def test_quick_search_focus_lost_does_not_steal_focus_from_sibling_widget(qtbot, tmp_path, monkeypatch):
    """Cancelling quick search on focus loss to a sibling widget keeps focus on that sibling."""
    from PySide6.QtWidgets import QApplication, QLineEdit, QVBoxLayout, QWidget
    from atbcmder.core.config import Config

    old_cfg = _isolate_config(tmp_path, monkeypatch)
    try:
        Config().set("quick_search", "filter_only", False)

        d = tmp_path / "dir_search_sibling"
        d.mkdir()
        (d / "alpha.txt").write_text("a")

        host = QWidget()
        layout = QVBoxLayout(host)
        panel = FilePanel(str(d), side="left", parent=host)
        sibling = QLineEdit(host)
        layout.addWidget(panel)
        layout.addWidget(sibling)
        qtbot.addWidget(host)
        _activate(qtbot, host)

        qtbot.waitUntil(lambda: panel.current_model().rowCount() >= 2, timeout=2000)

        panel.show_quick_search()
        qtbot.keyClicks(panel.quick_search_overlay.edit, "alp")
        qtbot.waitUntil(lambda: panel.quick_search_overlay.edit.hasFocus(), timeout=1000)

        sibling.setFocus()
        qtbot.waitUntil(lambda: not panel.quick_search_overlay.isVisible(), timeout=2000)
        assert QApplication.focusWidget() is sibling
    finally:
        Config._instance = old_cfg


def test_quick_filter_auto_hide_disabled_keeps_overlay_focus_after_viewer_close(qtbot, tmp_path, monkeypatch):
    """When quick_filter/auto_hide is False, closing a viewer returns focus to the still-visible filter edit."""
    from PySide6.QtGui import QPixmap
    from PySide6.QtWidgets import QApplication
    from atbcmder.core.config import Config
    from atbcmder.ui.universal_viewer.dialog import UniversalViewerDialog

    old_cfg = _isolate_config(tmp_path, monkeypatch)
    try:
        Config().set("quick_filter", "auto_hide", False)

        d = tmp_path / "photos_no_autohide"
        d.mkdir()
        pm = QPixmap(8, 8)
        pm.fill(Qt.GlobalColor.blue)
        pm.save(str(d / "pic_a.png"))

        panel = FilePanel(str(d), side="left")
        qtbot.addWidget(panel)
        _activate(qtbot, panel)

        qtbot.waitUntil(lambda: panel.current_model().rowCount() >= 2, timeout=2000)

        panel.show_quick_filter()
        qtbot.keyClicks(panel.quick_search_overlay.edit, "pic")
        assert panel.quick_search_overlay.edit.hasFocus()

        viewer = UniversalViewerDialog(str(d / "pic_a.png"), panel)
        qtbot.addWidget(viewer)
        _activate(qtbot, viewer)
        qtbot.wait(50)

        assert panel.quick_search_overlay.isVisible()

        viewer._handle_escape()
        qtbot.waitUntil(lambda: not viewer.isVisible(), timeout=2000)
        _activate(qtbot, panel)
        qtbot.wait(30)

        assert panel.quick_search_overlay.isVisible()
        assert QApplication.focusWidget() is panel.quick_search_overlay.edit
    finally:
        Config._instance = old_cfg


def test_clear_quick_filter_while_window_inactive_transfers_focus_to_view(qtbot, tmp_path, monkeypatch):
    """Clearing quick filter while another window is active must still move stored window focus to the view."""
    from PySide6.QtWidgets import QApplication, QWidget
    from atbcmder.core.config import Config

    old_cfg = _isolate_config(tmp_path, monkeypatch)
    try:
        Config().set("quick_filter", "auto_hide", False)

        d = tmp_path / "dir_clear_inactive"
        d.mkdir()
        (d / "alpha.txt").write_text("a")

        panel = FilePanel(str(d), side="left")
        other = QWidget()
        qtbot.addWidget(panel)
        qtbot.addWidget(other)
        _activate(qtbot, panel)

        qtbot.waitUntil(lambda: panel.current_model().rowCount() >= 2, timeout=2000)

        panel.show_quick_filter()
        qtbot.keyClicks(panel.quick_search_overlay.edit, "alp")
        assert panel.quick_search_overlay.edit.hasFocus()

        _activate(qtbot, other)
        qtbot.wait(30)

        panel.clear_quick_filter()
        assert not panel.quick_search_overlay.isVisible()

        _activate(qtbot, panel)
        qtbot.wait(30)

        assert QApplication.focusWidget() is panel.current_view()
    finally:
        Config._instance = old_cfg
