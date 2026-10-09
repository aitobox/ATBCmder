# tests/test_archive_workers.py
import os
from PySide6.QtWidgets import QApplication
from atbcmder.ui.archive_dlg import ExtractWorker
from atbcmder.core.archive_drivers import ZipDriver

def test_extract_worker_conflict(tmp_path):
    app = QApplication.instance() or QApplication([])
    
    zip_path = str(tmp_path / "test.zip")
    src_file = tmp_path / "src.txt"
    src_file.write_text("hello zip")
    
    driver = ZipDriver(zip_path, "w")
    driver.add_file(str(src_file), "src.txt")
    driver.close()
    
    dest_dir = tmp_path / "out"
    dest_dir.mkdir()
    conflict_file = dest_dir / "src.txt"
    conflict_file.write_text("existing")
    
    worker = ExtractWorker(zip_path, str(dest_dir))
    
    conflicts = []
    def on_conflict(filename):
        conflicts.append(filename)
        # 1 means Skip
        worker.resolve_conflict(1)
        
    worker.conflict_detected.connect(on_conflict)
    worker.run() # Run synchronously for testing
    
    assert len(conflicts) == 1
    assert "src.txt" in conflicts[0]
    # Content should not be overwritten because we skipped (1)
    assert conflict_file.read_text() == "existing"

from unittest.mock import MagicMock, patch
from atbcmder.ui.archive_dlg import PackWorker

def test_pack_worker_exception_closes_driver(tmp_path):
    app = QApplication.instance() or QApplication([])
    
    mock_driver = MagicMock()
    mock_driver.add_file.side_effect = RuntimeError("Disk full")
    
    mock_driver_cls = MagicMock(return_value=mock_driver)
    
    with patch("atbcmder.ui.archive_dlg.get_driver", return_value=mock_driver_cls):
        worker = PackWorker(["/fake/src"], "/fake/dest.zip")
        worker.run()
        
    mock_driver.close.assert_called_once()

def test_extract_worker_exception_closes_driver(tmp_path):
    app = QApplication.instance() or QApplication([])
    
    mock_driver = MagicMock()
    mock_member = MagicMock()
    mock_driver.get_members.return_value = [mock_member]
    mock_driver.extract_member.side_effect = RuntimeError("Read error")
    
    mock_driver_cls = MagicMock(return_value=mock_driver)
    
    with patch("atbcmder.ui.archive_dlg.get_driver", return_value=mock_driver_cls):
        worker = ExtractWorker("/fake/src.zip", "/fake/dest")
        worker.run()
        
    mock_driver.close.assert_called_once()


def test_pack_worker_with_broken_and_directory_symlinks(tmp_path):
    app = QApplication.instance() or QApplication([])
    src_dir = tmp_path / "pack_src"
    src_dir.mkdir()
    (src_dir / "regular.txt").write_text("regular file")
    
    # Broken symlink
    broken = src_dir / "broken_link"
    broken.symlink_to(tmp_path / "no_such_target")
    
    # Real subfolder
    sub = src_dir / "sub"
    sub.mkdir()
    (sub / "inner.txt").write_text("inner file")
    
    # Directory symlink
    dir_link = src_dir / "dir_link"
    dir_link.symlink_to(sub)
    
    out_zip = str(tmp_path / "result.zip")
    worker = PackWorker([str(src_dir)], out_zip)
    
    results = []
    worker.finished_pack.connect(lambda s, m: results.append((s, m)))
    worker.run()
    
    assert len(results) == 1
    assert results[0][0] is True

