import os
import time
import pytest
from atbcmder.core.file_ops import calc_dir_size, wipe_path, WipeWorker, CopyMoveWorker

def test_calc_dir_size(tmp_path):
    d = tmp_path / "subdir"
    d.mkdir()
    f = d / "file.txt"
    f.write_text("12345")
    assert calc_dir_size(str(d)) == 5
    
    # Check nested directories
    sub_d = d / "nested"
    sub_d.mkdir()
    sub_f = sub_d / "another.txt"
    sub_f.write_text("hello")
    assert calc_dir_size(str(d)) == 10

def test_wipe_file(tmp_path):
    f = tmp_path / "wipe_me.txt"
    f.write_text("secret content")
    filepath = str(f)
    assert os.path.exists(filepath)
    
    # Wipe the file
    wipe_path(filepath, passes=2)
    assert not os.path.exists(filepath)

def test_wipe_directory(tmp_path):
    d = tmp_path / "wipe_dir"
    d.mkdir()
    f1 = d / "file1.txt"
    f1.write_text("content1")
    sub_d = d / "nested"
    sub_d.mkdir()
    f2 = sub_d / "file2.txt"
    f2.write_text("content2")
    
    dirpath = str(d)
    assert os.path.exists(dirpath)
    
    # Wipe the directory
    wipe_path(dirpath, passes=2)
    assert not os.path.exists(dirpath)

def test_wipe_worker(tmp_path):
    f1 = tmp_path / "file1.txt"
    f1.write_text("hello wipe")
    worker = WipeWorker([str(f1)], passes=2)
    
    progress_calls = []
    worker.progress.connect(lambda name, done, total: progress_calls.append((name, done, total)))
    
    worker.run()
    
    assert not f1.exists()
    assert len(progress_calls) == 1
    assert progress_calls[0] == ("file1.txt", 0, 1)

def test_copy_move_worker(tmp_path):
    src_dir = tmp_path / "src"
    src_dir.mkdir()
    f1 = src_dir / "file1.txt"
    f1.write_text("hello world copy move")
    
    dest_dir = tmp_path / "dest"
    dest_dir.mkdir()
    
    worker = CopyMoveWorker([str(f1)], str(dest_dir), move=False)
    
    detailed_progress = []
    worker.progress_detailed.connect(
        lambda name, b_done, b_total, f_done, f_total, speed, eta:
        detailed_progress.append((name, b_done, b_total, f_done, f_total))
    )
    
    worker.run()
    
    dest_file = dest_dir / "file1.txt"
    assert dest_file.exists()
    assert dest_file.read_text() == "hello world copy move"
    
    assert len(detailed_progress) > 0
    last_prog = detailed_progress[-1]
    assert last_prog[0] == "file1.txt"
    assert last_prog[1] == len("hello world copy move")
    assert last_prog[2] == len("hello world copy move")
    assert last_prog[3] == 1
    assert last_prog[4] == 1


def test_copy_move_worker_move_rename(tmp_path):
    src_dir = tmp_path / "src"
    src_dir.mkdir()
    f1 = src_dir / "file1.txt"
    f1.write_text("hello world move rename")
    
    dest_dir = tmp_path / "dest"
    dest_dir.mkdir()
    
    worker = CopyMoveWorker([str(f1)], str(dest_dir), move=True)
    
    detailed_progress = []
    worker.progress_detailed.connect(
        lambda name, b_done, b_total, f_done, f_total, speed, eta:
        detailed_progress.append((name, b_done, b_total, f_done, f_total))
    )
    
    worker.run()
    
    # Check that file was moved (source deleted, dest exists)
    assert not f1.exists()
    dest_file = dest_dir / "file1.txt"
    assert dest_file.exists()
    assert dest_file.read_text() == "hello world move rename"
    
    assert len(detailed_progress) > 0
    last_prog = detailed_progress[-1]
    assert last_prog[0] == "file1.txt"
    assert last_prog[1] == len("hello world move rename")
    assert last_prog[2] == len("hello world move rename")
    assert last_prog[3] == 1
    assert last_prog[4] == 1


def test_copy_move_worker_cancelled(tmp_path):
    src_dir = tmp_path / "src"
    src_dir.mkdir()
    f1 = src_dir / "file1.txt"
    f1.write_text("a" * 100) # 100 bytes
    
    dest_dir = tmp_path / "dest"
    dest_dir.mkdir()
    
    worker = CopyMoveWorker([str(f1)], str(dest_dir), move=False)
    # Set buffer size small and disable throttle so every 10-byte chunk emits progress
    worker._buffer_size = 10
    worker._progress_interval = 0.0
    
    detailed_progress = []
    def on_progress(name, b_done, b_total, f_done, f_total, speed, eta):
        detailed_progress.append((name, b_done, b_total, f_done, f_total))
        if b_done >= 30:
            worker.cancel() # Cancel mid-copy
            
    worker.progress_detailed.connect(on_progress)
    worker.run()
    
    # Since it was cancelled mid-way, files_copied should be 0.
    assert worker._files_copied == 0
    # The dest file shouldn't exist because it was cancelled and unlinked.
    dest_file = dest_dir / "file1.txt"
    assert not dest_file.exists()
    # Check that after cancellation, we stopped emitting progress
    # and final files_copied is not 1.
    for prog in detailed_progress:
        assert prog[3] == 0 # files_done should remain 0


import unittest.mock

def test_copy_move_worker_paused(tmp_path):
    src_dir = tmp_path / "src"
    src_dir.mkdir()
    f1 = src_dir / "file1.txt"
    f1.write_text("hello paused")
    
    dest_dir = tmp_path / "dest"
    dest_dir.mkdir()
    
    worker = CopyMoveWorker([str(f1)], str(dest_dir), move=False)
    
    time_mock = [1000.0]
    def mock_time():
        return time_mock[0]
        
    with unittest.mock.patch('time.time', side_effect=mock_time):
        # Initialize run attributes
        worker._paused = False
        worker._bytes_copied = 0
        worker._files_copied = 0
        worker._total_paused_time = 0.0
        worker._start_time = time.time()
        
        # Pause
        worker.pause()
        assert worker._paused is True
        
        def mock_wait(mutex):
            worker._paused = False
            time_mock[0] += 5.0 # time advanced by 5s during wait
            return True
            
        with unittest.mock.patch.object(worker._pause_cond, 'wait', side_effect=mock_wait):
            cancelled = worker._check_pause_and_cancel()
            assert not cancelled
            assert worker._total_paused_time == 5.0
            
            # If we emit detailed progress now:
            time_mock[0] += 0.2
            worker._bytes_copied = 100
            worker._total_bytes = 100
            worker._total_files = 1
            worker._files_copied = 1
            
            speeds = []
            etas = []
            worker.progress_detailed.connect(
                lambda name, b_done, b_total, f_done, f_total, speed, eta: (speeds.append(speed), etas.append(eta))
            )
            worker._emit_detailed_progress("file1.txt")
            assert len(speeds) == 1
            assert abs(speeds[0] - 500.0) < 1e-5


def test_wipe_large_file_fresh_urandom(tmp_path):
    f = tmp_path / "large_wipe.txt"
    content = "a" * 200000
    f.write_text(content)
    filepath = str(f)
    
    urandom_calls = []
    def mock_urandom(size):
        urandom_calls.append(size)
        return b'R' * size
        
    with unittest.mock.patch('os.urandom', side_effect=mock_urandom):
        wipe_path(filepath, passes=1)
        
    assert len(urandom_calls) == 4
    assert urandom_calls == [65536, 65536, 65536, 3392]
    assert not os.path.exists(filepath)


def test_copy_move_worker_confirm_overwrite_false(tmp_path):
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
    
    from atbcmder.core.config import Config
    # Set confirm_overwrite config to False
    Config().set("operations", "confirm_overwrite", False)
    
    try:
        worker = CopyMoveWorker(
            sources=[str(src_file)],
            dest_dir=str(dest_dir),
            move=False,
            overwrite=False
        )
        
        conflict_emitted = False
        def on_conflict(src, dest):
            nonlocal conflict_emitted
            conflict_emitted = True
            
        worker.conflict_detected.connect(on_conflict)
        
        worker.run()
        
        # Verify that conflict was NOT emitted and destination was overwritten
        assert not conflict_emitted
        assert dest_file.read_text() == "source content"
    finally:
        # Restore default config setting
        Config().set("operations", "confirm_overwrite", True)


def test_hotkeys_page_reset_defaults(qtbot):
    from atbcmder.ui.options.page_hotkeys import HotkeysPage
    from atbcmder.core.hotkeys import HotkeyManager

    HotkeyManager._reset_instance()

    mgr = HotkeyManager()
    mgr.bind("Main", "F3", "custom_command")

    # Initialize the page (it will load settings, including the customized one)
    page = HotkeysPage()
    qtbot.addWidget(page)

    # Verify the customized key is loaded
    assert page._bindings["Main"]["F3"] == "custom_command"

    # Change the context combo to "Main"
    page.context_combo.setCurrentText("Main")

    # Now trigger reset defaults
    page._on_reset()

    # Verify that "F3" has been reset to the default value from CommandRegistry instead of "custom_command"
    assert page._bindings["Main"]["F3"] == "cm_View"


def test_is_trash_unavailable_error_chinese_macos():
    from atbcmder.core.file_ops import DeleteWorker

    exc1 = Exception("ch.protonmail.desktop.plist: 该宗卷没有废纸篓。")
    exc2 = Exception("Directory has no trash bin / 没有废纸篓")

    assert DeleteWorker._is_trash_unavailable_error(exc1) is True
    assert DeleteWorker._is_trash_unavailable_error(exc2) is True


def test_delete_worker_batch_no_trash_resolution():
    from atbcmder.core.file_ops import DeleteWorker

    worker = DeleteWorker(["/dummy/path"])
    assert worker._no_trash_apply_all is False
    assert worker._no_trash_all_resolution is None

    worker.resolve_no_trash("delete", apply_to_all=True)

    assert worker._no_trash_apply_all is True
    assert worker._no_trash_all_resolution == "delete"

