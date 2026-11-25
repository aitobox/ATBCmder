import os
import shutil
import pytest
from PySide6.QtCore import QThread
from atbcmder.core.file_ops import CopyMoveWorker

def test_copy_move_worker_conflict_overwrite(tmp_path, qtbot):
    # Setup source file
    src_dir = tmp_path / "src"
    src_dir.mkdir()
    dest_dir = tmp_path / "dest"
    dest_dir.mkdir()
    
    src_file = src_dir / "test.txt"
    src_file.write_text("source content")
    
    # Setup conflicting destination file
    dest_file = dest_dir / "test.txt"
    dest_file.write_text("existing content")
    
    worker = CopyMoveWorker(
        sources=[str(src_file)],
        dest_dir=str(dest_dir),
        move=False,
        overwrite=False
    )
    
    conflict_args = []
    def on_conflict(src, dest):
        conflict_args.append((src, dest))
        worker.resolve_conflict("overwrite")
        
    worker.conflict_detected.connect(on_conflict)
    
    with qtbot.wait_signal(worker.finished, timeout=5000):
        worker.start()
        
    assert len(conflict_args) == 1
    assert conflict_args[0] == (str(src_file), str(dest_file))
    assert dest_file.read_text() == "source content"
    
    worker.wait()

def test_copy_move_worker_conflict_skip(tmp_path, qtbot):
    src_dir = tmp_path / "src"
    src_dir.mkdir()
    dest_dir = tmp_path / "dest"
    dest_dir.mkdir()
    
    src_file = src_dir / "test.txt"
    src_file.write_text("source content")
    
    dest_file = dest_dir / "test.txt"
    dest_file.write_text("existing content")
    
    worker = CopyMoveWorker(
        sources=[str(src_file)],
        dest_dir=str(dest_dir),
        move=False,
        overwrite=False
    )
    
    conflict_args = []
    def on_conflict(src, dest):
        conflict_args.append((src, dest))
        worker.resolve_conflict("skip")
        
    worker.conflict_detected.connect(on_conflict)
    
    with qtbot.wait_signal(worker.finished, timeout=5000):
        worker.start()
        
    assert len(conflict_args) == 1
    assert dest_file.read_text() == "existing content"
    
    worker.wait()

def test_copy_move_worker_conflict_cancel(tmp_path, qtbot):
    src_dir = tmp_path / "src"
    src_dir.mkdir()
    dest_dir = tmp_path / "dest"
    dest_dir.mkdir()
    
    src_file = src_dir / "test.txt"
    src_file.write_text("source content")
    
    dest_file = dest_dir / "test.txt"
    dest_file.write_text("existing content")
    
    worker = CopyMoveWorker(
        sources=[str(src_file)],
        dest_dir=str(dest_dir),
        move=False,
        overwrite=False
    )
    
    conflict_args = []
    def on_conflict(src, dest):
        conflict_args.append((src, dest))
        worker.resolve_conflict("cancel")
        
    worker.conflict_detected.connect(on_conflict)
    
    with qtbot.wait_signal(worker.finished, timeout=5000):
        worker.start()
        
    assert len(conflict_args) == 1
    assert dest_file.read_text() == "existing content"
    
    worker.wait()

def test_copy_move_worker_conflict_overwrite_all(tmp_path, qtbot):
    src_dir = tmp_path / "src"
    src_dir.mkdir()
    dest_dir = tmp_path / "dest"
    dest_dir.mkdir()
    
    src_file1 = src_dir / "test1.txt"
    src_file1.write_text("source 1")
    src_file2 = src_dir / "test2.txt"
    src_file2.write_text("source 2")
    
    dest_file1 = dest_dir / "test1.txt"
    dest_file1.write_text("existing 1")
    dest_file2 = dest_dir / "test2.txt"
    dest_file2.write_text("existing 2")
    
    worker = CopyMoveWorker(
        sources=[str(src_file1), str(src_file2)],
        dest_dir=str(dest_dir),
        move=False,
        overwrite=False
    )
    
    conflict_args = []
    def on_conflict(src, dest):
        conflict_args.append((src, dest))
        worker.resolve_conflict("overwrite_all")
        
    worker.conflict_detected.connect(on_conflict)
    
    with qtbot.wait_signal(worker.finished, timeout=5000):
        worker.start()
        
    # Since overwrite_all was chosen, conflict_detected should only be emitted once (for the first conflict)
    assert len(conflict_args) == 1
    assert dest_file1.read_text() == "source 1"
    assert dest_file2.read_text() == "source 2"
    
    worker.wait()

def test_copy_move_worker_conflict_skip_all(tmp_path, qtbot):
    src_dir = tmp_path / "src"
    src_dir.mkdir()
    dest_dir = tmp_path / "dest"
    dest_dir.mkdir()
    
    src_file1 = src_dir / "test1.txt"
    src_file1.write_text("source 1")
    src_file2 = src_dir / "test2.txt"
    src_file2.write_text("source 2")
    
    dest_file1 = dest_dir / "test1.txt"
    dest_file1.write_text("existing 1")
    dest_file2 = dest_dir / "test2.txt"
    dest_file2.write_text("existing 2")
    
    worker = CopyMoveWorker(
        sources=[str(src_file1), str(src_file2)],
        dest_dir=str(dest_dir),
        move=False,
        overwrite=False
    )
    
    conflict_args = []
    def on_conflict(src, dest):
        conflict_args.append((src, dest))
        worker.resolve_conflict("skip_all")
        
    worker.conflict_detected.connect(on_conflict)
    
    with qtbot.wait_signal(worker.finished, timeout=5000):
        worker.start()
        
    # Since skip_all was chosen, conflict_detected should only be emitted once (for the first conflict)
    assert len(conflict_args) == 1
    assert dest_file1.read_text() == "existing 1"
    assert dest_file2.read_text() == "existing 2"
    
    worker.wait()
