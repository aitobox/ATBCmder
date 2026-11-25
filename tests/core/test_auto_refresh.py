import pytest
from unittest.mock import patch, MagicMock
from PySide6.QtCore import QTimer

from atbcmder.core.fs_model import FileSystemModel
from atbcmder.core.config import Config

def test_fs_model_auto_refresh_gating(qtbot, tmp_path):
    # Setup mock config
    cfg = Config()
    cfg.set("auto_refresh", "watch_file_name_change", False)
    
    model = FileSystemModel()
    
    model.navigate_to(str(tmp_path))
    
    # Mock refresh timer to see if it gets started
    with patch.object(model._refresh_timer, 'start') as mock_start:
        model._on_dir_changed(str(tmp_path))
        mock_start.assert_not_called()  # Should not start if gated
        
    cfg.set("auto_refresh", "watch_file_name_change", True)
    cfg.set("auto_refresh", "watch_exclude_dirs", True)
    cfg.set("auto_refresh", "exclude_dirs_list", str(tmp_path))
    model.apply_auto_refresh_config()
    
    with patch.object(model._refresh_timer, 'start') as mock_start:
        model._on_dir_changed(str(tmp_path))
        mock_start.assert_not_called()  # Excluded path
        
    model.shutdown()

def test_attr_polling_setup(qtbot, tmp_path):
    cfg = Config()
    cfg.set("auto_refresh", "watch_attributes_change", True)
    cfg.set("auto_refresh", "attr_poll_interval", 1)
    
    model = FileSystemModel()
    model.navigate_to(str(tmp_path))
    qtbot.waitUntil(lambda: model._attr_poll_timer.isActive(), timeout=5000)
    
    assert hasattr(model, '_attr_poll_timer')
    assert model._attr_poll_timer.isActive()
    assert model._attr_poll_timer.interval() == 1000
    
    model.shutdown()


def test_apply_watcher_refresh_unsorted_removal(qtbot, tmp_path):
    from atbcmder.core.fs_model import FileEntry
    model = FileSystemModel()
    model._path = str(tmp_path)
    parent = str(tmp_path.parent)
    e_dot = FileEntry(filepath=parent, display_name="..")
    e_c = FileEntry(filepath=str(tmp_path / "c.txt"))
    e_a = FileEntry(filepath=str(tmp_path / "a.txt"))
    e_b = FileEntry(filepath=str(tmp_path / "b.txt"))

    # Initial unsorted load
    model._all_entries = [e_dot, e_c, e_a, e_b]
    model._apply_filter(emit_reset=False)
    model._sort_entries()

    assert [e.name for e in model._entries] == ["..", "a.txt", "b.txt", "c.txt"]

    # Simulate removing b.txt
    new_entries = [e_dot, e_c, e_a]
    model._apply_watcher_refresh(new_entries)

    # Must contain .. and remaining files a.txt, c.txt; b.txt must be gone
    names = [e.name for e in model._entries]
    all_names = [e.name for e in model._all_entries]
    assert "b.txt" not in names
    assert "b.txt" not in all_names
    assert "a.txt" in names
    assert "c.txt" in names
    assert "a.txt" in all_names
    assert "c.txt" in all_names

    model.shutdown()


def test_poll_attributes_no_false_positive(qtbot, tmp_path):
    f1 = tmp_path / "f1.txt"
    f2 = tmp_path / "f2.txt"
    f1.write_text("1")
    f2.write_text("2")

    model = FileSystemModel()
    model.navigate_to(str(tmp_path))
    qtbot.waitUntil(lambda: not model.is_loading and len(model._entries) > 0, timeout=5000)

    with patch.object(model, "_do_refresh") as mock_refresh:
        model._poll_attributes()
        mock_refresh.assert_not_called()

    model.shutdown()


def test_copy_move_worker_properties():
    from atbcmder.core.file_ops import CopyMoveWorker
    worker = CopyMoveWorker(["/path/to/file.txt"], "/dest/dir", move=True)
    assert worker.sources == ["/path/to/file.txt"]
    assert worker.move is True
    assert worker.is_move is True


def test_end_to_end_move_refresh(qtbot, tmp_path):
    dir_a = tmp_path / "panel_a"
    dir_b = tmp_path / "panel_b"
    dir_a.mkdir()
    dir_b.mkdir()

    f1 = dir_a / "f1.txt"
    f2 = dir_a / "f2.txt"
    f3 = dir_a / "f3.txt"
    f1.write_text("1")
    f2.write_text("2")
    f3.write_text("3")

    model_a = FileSystemModel()
    model_a.navigate_to(str(dir_a))
    qtbot.waitUntil(lambda: not model_a.is_loading and len(model_a._entries) >= 4, timeout=5000)

    # Initial state
    names_a = [e.name for e in model_a._entries]
    assert "f1.txt" in names_a
    assert "f2.txt" in names_a
    assert "f3.txt" in names_a

    # Execute move of f2.txt from dir_a to dir_b
    from atbcmder.core.file_ops import CopyMoveWorker
    worker = CopyMoveWorker([str(f2)], str(dir_b), move=True)
    with qtbot.waitSignal(worker.finished, timeout=5000):
        worker.start()

    assert not f2.exists()
    assert (dir_b / "f2.txt").exists()

    # Model refresh after move
    model_a.refresh()
    qtbot.waitUntil(lambda: not model_a.is_loading, timeout=5000)

    # Verify panel_a list
    updated_names = [e.name for e in model_a._entries]
    updated_all = [e.name for e in model_a._all_entries]
    assert "f2.txt" not in updated_names
    assert "f2.txt" not in updated_all
    assert "f1.txt" in updated_names
    assert "f3.txt" in updated_names

    # Verify poll attributes does not falsely trigger
    with patch.object(model_a, "_do_refresh") as mock_refresh:
        model_a._poll_attributes()
        mock_refresh.assert_not_called()

    model_a.shutdown()


