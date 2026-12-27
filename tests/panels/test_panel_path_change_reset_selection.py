import os
from pathlib import Path
import pytest
from atbcmder.core.fs_model import FileSystemModel


def _wait_loaded(qtbot, model: FileSystemModel, expected_path: str | None = None) -> None:
    qtbot.waitUntil(
        lambda: (
            (expected_path is None or model.current_path == expected_path)
            and not model.is_loading
        ),
        timeout=5000,
    )


def test_path_navigation_clears_selection(qtbot, tmp_path):
    dir_a = tmp_path / "dir_a"
    dir_b = tmp_path / "dir_b"
    dir_a.mkdir()
    dir_b.mkdir()

    (dir_a / "file1.txt").write_text("a1")
    (dir_a / "file2.txt").write_text("a2")
    (dir_b / "file1.txt").write_text("b1")
    (dir_b / "file3.txt").write_text("b3")

    model = FileSystemModel()
    model.navigate_to(str(dir_a))
    _wait_loaded(qtbot, model, str(dir_a))

    # Select all files in dir_a
    model.select_all()
    assert len(model.selected_entries()) >= 2

    # Navigate to dir_b
    model.navigate_to(str(dir_b))
    _wait_loaded(qtbot, model, str(dir_b))

    # In dir_b, selection must be completely empty, even though file1.txt exists in both dirs
    assert len(model._selected) == 0
    assert len(model.selected_entries()) == 0
    model.shutdown()


def test_history_back_does_not_restore_selection(qtbot, tmp_path):
    dir_a = tmp_path / "dir_a"
    dir_b = tmp_path / "dir_b"
    dir_a.mkdir()
    dir_b.mkdir()

    (dir_a / "file1.txt").write_text("a1")
    (dir_a / "file2.txt").write_text("a2")
    (dir_b / "fileX.txt").write_text("bx")

    model = FileSystemModel()
    model.navigate_to(str(dir_a), push_history=True)
    _wait_loaded(qtbot, model, str(dir_a))

    # Select file1.txt in dir_a
    file1_idx = [i for i, e in enumerate(model.entries) if e.name == "file1.txt"][0]
    model.toggle_selection(file1_idx)
    assert len(model._selected) == 1

    # Navigate to dir_b
    model.navigate_to(str(dir_b), push_history=True)
    _wait_loaded(qtbot, model, str(dir_b))
    assert len(model._selected) == 0

    # Go back to dir_a via history_back
    assert model.history_back()
    _wait_loaded(qtbot, model, str(dir_a))

    # Returning to dir_a must have zero selected items (no restored history selection)
    assert len(model._selected) == 0
    assert len(model.selected_entries()) == 0

    # Forward to dir_b should also have zero selected items
    assert model.history_forward()
    _wait_loaded(qtbot, model, str(dir_b))
    assert len(model._selected) == 0
    model.shutdown()


def test_history_back_preserves_cursor_focus(qtbot, tmp_path):
    root_dir = tmp_path / "root"
    root_dir.mkdir()
    sub_1 = root_dir / "sub1"
    sub_2 = root_dir / "sub2"
    sub_1.mkdir()
    sub_2.mkdir()
    (root_dir / "note.txt").write_text("note")

    model = FileSystemModel()
    model.navigate_to(str(root_dir), push_history=True)
    _wait_loaded(qtbot, model, str(root_dir))

    # Focus on sub2
    sub2_idx = [i for i, e in enumerate(model.entries) if e.name == "sub2"][0]
    model.set_active_row(sub2_idx)
    assert model.active_entry_name() == "sub2"

    # Select sub2
    model.toggle_selection(sub2_idx)
    assert len(model._selected) == 1

    # Enter sub1
    model.navigate_to(str(sub_1), push_history=True)
    _wait_loaded(qtbot, model, str(sub_1))
    assert len(model._selected) == 0

    # Go back to root_dir
    assert model.history_back()
    _wait_loaded(qtbot, model, str(root_dir))

    # Cursor must be preserved on sub2, but selection must be empty
    assert model.active_entry_name() == "sub2"
    assert len(model._selected) == 0
    model.shutdown()


def test_same_directory_refresh_preserves_selection(qtbot, tmp_path):
    test_dir = tmp_path / "test_dir"
    test_dir.mkdir()
    (test_dir / "item1.txt").write_text("1")
    (test_dir / "item2.txt").write_text("2")

    model = FileSystemModel()
    model.navigate_to(str(test_dir))
    _wait_loaded(qtbot, model, str(test_dir))

    # Select item1.txt
    item1_idx = [i for i, e in enumerate(model.entries) if e.name == "item1.txt"][0]
    model.toggle_selection(item1_idx)
    assert len(model._selected) == 1

    # Trigger manual refresh on the same directory
    model.refresh()
    _wait_loaded(qtbot, model)

    # Selection must be preserved across in-directory refresh
    selected_names = [e.name for e in model.selected_entries()]
    assert "item1.txt" in selected_names
    assert len(model._selected) == 1
    model.shutdown()


def test_manual_save_and_restore_selection_independent(qtbot, tmp_path):
    dir_a = tmp_path / "dir_a"
    dir_b = tmp_path / "dir_b"
    dir_a.mkdir()
    dir_b.mkdir()

    (dir_a / "doc1.txt").write_text("1")
    (dir_a / "doc2.txt").write_text("2")
    (dir_b / "other.txt").write_text("3")

    model = FileSystemModel()
    model.navigate_to(str(dir_a), push_history=True)
    _wait_loaded(qtbot, model, str(dir_a))

    # Select doc1.txt and manually save selection
    doc1_idx = [i for i, e in enumerate(model.entries) if e.name == "doc1.txt"][0]
    model.toggle_selection(doc1_idx)
    assert len(model._selected) == 1
    model.save_selection()

    # Navigate to dir_b
    model.navigate_to(str(dir_b), push_history=True)
    _wait_loaded(qtbot, model, str(dir_b))
    assert len(model._selected) == 0

    # History back to dir_a
    assert model.history_back()
    _wait_loaded(qtbot, model, str(dir_a))
    # Default is no selection
    assert len(model._selected) == 0

    # User manually calls restore_selection()
    model.restore_selection()
    selected_names = [e.name for e in model.selected_entries()]
    assert "doc1.txt" in selected_names
    model.shutdown()
