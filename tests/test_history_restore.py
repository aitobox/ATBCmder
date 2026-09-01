"""
Test navigation history cursor restoration.
"""
import os
from pathlib import Path

from PySide6.QtCore import Qt

from atbcmder.core.navigation_history import NavigationHistory
from atbcmder.ui.main_window import MainWindow


import pytest
from unittest.mock import patch

@pytest.fixture(autouse=True)
def _mock_session_and_release(monkeypatch):
    monkeypatch.setattr("atbcmder.core.session_manager.SessionManager.load", lambda: None)
    monkeypatch.setattr("atbcmder.ui.main_window.MainWindow._show_release_notes", lambda *a, **kw: None)


def test_navigation_history_recent_paths_are_deduped_and_limited():
    history = NavigationHistory(max_size=20)

    for i in range(25):
        history.push(f"/tmp/path-{i}")
    history.push("/tmp/path-10")

    recent = history.get_recent_list(limit=25)
    assert recent[0] == "/tmp/path-10"
    assert len(recent) == 20
    assert recent.count("/tmp/path-10") == 1
    assert "/tmp/path-0" not in recent


def test_backspace_restores_cursor_to_child_folder(qtbot, tmp_path):
    """After Backspace from child to parent, cursor should be on the child folder."""
    d = os.path.realpath(str(tmp_path))
    sub = os.path.join(d, 'subdir')
    os.makedirs(sub, exist_ok=True)
    Path(os.path.join(d, 'file.txt')).write_text('hello')
    Path(os.path.join(sub, 'child_file.txt')).write_text('world')

    window = MainWindow()
    qtbot.addWidget(window)

    model = window.active_panel.current_model()
    model.navigate_to(d, push_history=True)
    qtbot.waitUntil(
        lambda: model.current_path == d and any(e.name == 'subdir' for e in model.entries) and
        (model._loader is None or not model._loader.isRunning()),
        timeout=10000,
    )

    # Focus on subdir
    subdir_row = next(i for i, e in enumerate(model.entries) if e.name == 'subdir')
    model.set_active_row(subdir_row)

    # Navigate into subdir
    model.navigate_to(sub, push_history=True)
    qtbot.waitUntil(
        lambda: model.current_path == sub and
        (model._loader is None or not model._loader.isRunning()),
        timeout=10000,
    )

    # Backspace → parent
    model.navigate_parent()
    qtbot.waitUntil(
        lambda: model.current_path == d and any(e.name == 'subdir' for e in model.entries) and
        (model._loader is None or not model._loader.isRunning()),
        timeout=10000,
    )

    idx = next(i for i, e in enumerate(model.entries) if e.name == 'subdir')
    view = window.active_panel.current_view()
    assert model._active_row == idx, (
        f"Expected cursor at row {idx} (subdir), got {model._active_row}"
    )
    assert view.currentIndex().row() == idx
    assert idx not in model.selected_indices

    _cleanup(window)


def test_arrow_keys_move_after_backspace_cursor_restore(qtbot, tmp_path):
    d = os.path.realpath(str(tmp_path))
    for name in ("aaa", "subdir", "zzz"):
        os.makedirs(os.path.join(d, name), exist_ok=True)

    window = MainWindow()
    qtbot.addWidget(window)
    window.show()

    model = window.active_panel.current_model()
    model.navigate_to(d, push_history=True)
    qtbot.waitUntil(
        lambda: model.current_path == d and any(e.name == 'subdir' for e in model.entries) and
        (model._loader is None or not model._loader.isRunning()),
        timeout=10000,
    )

    view = window.active_panel.current_view()
    subdir_row = next(i for i, e in enumerate(model.entries) if e.name == 'subdir')
    view.setCurrentIndex(model.index(subdir_row, 0))

    model.navigate_to(os.path.join(d, 'subdir'), push_history=True)
    qtbot.waitUntil(
        lambda: model.current_path == os.path.join(d, 'subdir') and
        (model._loader is None or not model._loader.isRunning()),
        timeout=10000,
    )

    view.setFocus()
    from PySide6.QtWidgets import QApplication
    QApplication.processEvents()
    # Use navigate_parent() directly to avoid flaky keyClick focus issues
    model.navigate_parent()
    qtbot.waitUntil(
        lambda: model.current_path == d and any(e.name == 'subdir' for e in model.entries) and
        (model._loader is None or not model._loader.isRunning()),
        timeout=10000,
    )

    restored_row = next(i for i, e in enumerate(model.entries) if e.name == 'subdir')
    assert view.currentIndex().row() == restored_row

    qtbot.keyClick(view, Qt.Key.Key_Down)
    assert view.currentIndex().row() == restored_row + 1
    assert model._active_row == restored_row + 1

    qtbot.keyClick(view, Qt.Key.Key_Up)
    assert view.currentIndex().row() == restored_row
    assert model._active_row == restored_row

    _cleanup(window)


def test_history_back_restores_cursor(qtbot, tmp_path):
    """Alt+Left history back should restore cursor to previously-focused entry."""
    d = os.path.realpath(str(tmp_path))
    sub = os.path.join(d, 'subdir')
    sub2 = os.path.join(d, 'subdir2')
    os.makedirs(sub, exist_ok=True)
    os.makedirs(sub2, exist_ok=True)
    Path(os.path.join(d, 'file.txt')).write_text('hello')

    window = MainWindow()
    qtbot.addWidget(window)

    model = window.active_panel.current_model()
    model.navigate_to(d, push_history=True)
    qtbot.waitUntil(
        lambda: model.current_path == d and any(e.name == 'subdir2' for e in model.entries) and
        (model._loader is None or not model._loader.isRunning()),
        timeout=10000,
    )

    # Focus on subdir2
    names = [e.name for e in model.entries]
    assert 'subdir2' in names, f"subdir2 not found in {names}"
    sub2_row = names.index('subdir2')
    model.set_active_row(sub2_row)

    # Go into subdir
    model.navigate_to(sub, push_history=True)
    qtbot.waitUntil(
        lambda: model.current_path == sub and
        (model._loader is None or not model._loader.isRunning()),
        timeout=10000,
    )

    # History back to parent
    assert model.history_back()
    qtbot.waitUntil(
        lambda: model.current_path == d and any(e.name == 'subdir2' for e in model.entries) and
        (model._loader is None or not model._loader.isRunning()),
        timeout=10000,
    )

    names = [e.name for e in model.entries]
    assert 'subdir2' in names, f"subdir2 not found in {names} after history back"
    idx = names.index('subdir2')
    view = window.active_panel.current_view()
    assert model._active_row == idx, (
        f"Expected cursor at row {idx} (subdir2), got {model._active_row}"
    )
    assert view.currentIndex().row() == idx
    assert idx not in model.selected_indices

    _cleanup(window)


def _cleanup(window):
    for p in [window.left_panel, window.right_panel]:
        for tab in p.tabs:
            if tab.model._loader and tab.model._loader.isRunning():
                tab.model._loader.wait(3000)
