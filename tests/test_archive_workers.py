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


def test_pack_worker_separate_archives(tmp_path):
    app = QApplication.instance() or QApplication([])

    folder1 = tmp_path / "folder1"
    folder1.mkdir()
    (folder1 / "f1.txt").write_text("content 1")

    folder2 = tmp_path / "folder2"
    folder2.mkdir()
    (folder2 / "f2.txt").write_text("content 2")

    out_dir = tmp_path / "archives"
    out_dir.mkdir()

    worker = PackWorker(
        sources=[str(folder1), str(folder2)],
        dest_archive="",
        compression_level=-1,
        separate_archives=True,
        dest_dir=str(out_dir),
        archive_ext=".zip",
    )

    results = []
    progress_calls = []
    worker.progress.connect(lambda f, i, t: progress_calls.append((f, i, t)))
    worker.finished_pack.connect(lambda s, m: results.append((s, m)))
    worker.run()

    assert len(results) == 1
    assert results[0][0] is True
    assert (out_dir / "folder1.zip").exists()
    assert (out_dir / "folder2.zip").exists()
    assert len(progress_calls) >= 2

    # Verify contents of folder1.zip
    from atbcmder.core.archive_drivers import ZipDriver
    driver1 = ZipDriver(str(out_dir / "folder1.zip"), "r")
    members1 = [m.name for m in driver1.get_members()]
    driver1.close()
    assert any("f1.txt" in m for m in members1)

    # Verify contents of folder2.zip
    driver2 = ZipDriver(str(out_dir / "folder2.zip"), "r")
    members2 = [m.name for m in driver2.get_members()]
    driver2.close()
    assert any("f2.txt" in m for m in members2)


def test_pack_worker_separate_archives_cancel(tmp_path):
    app = QApplication.instance() or QApplication([])

    folder1 = tmp_path / "cancel_dir1"
    folder1.mkdir()
    (folder1 / "big1.txt").write_text("large file content " * 1000)

    folder2 = tmp_path / "cancel_dir2"
    folder2.mkdir()
    (folder2 / "big2.txt").write_text("large file content " * 1000)

    out_dir = tmp_path / "archives_cancel"
    out_dir.mkdir()

    worker = PackWorker(
        sources=[str(folder1), str(folder2)],
        dest_archive="",
        compression_level=-1,
        separate_archives=True,
        dest_dir=str(out_dir),
        archive_ext=".zip",
    )

    results = []
    worker.finished_pack.connect(lambda s, m: results.append((s, m)))
    worker.cancel()
    worker.run()

    assert len(results) == 1
    assert results[0][0] is False
    assert "Cancelled" in results[0][1] or "取消" in results[0][1]


def test_pack_worker_single_folder_emits_file_progress(tmp_path):
    app = QApplication.instance() or QApplication([])

    folder = tmp_path / "my_project"
    folder.mkdir()
    for i in range(4):
        (folder / f"code_{i}.py").write_text(f"# code file {i}")

    out_zip = str(tmp_path / "my_project.zip")
    worker = PackWorker([str(folder)], out_zip)

    emitted = []
    worker.progress.connect(lambda f, i, t: emitted.append((f, i, t)))
    worker.run()

    # Should emit progress per file, not just 1 emit for the whole folder!
    assert len(emitted) >= 4
    filenames = [e[0] for e in emitted]
    assert any("code_0.py" in f for f in filenames)
    assert any("code_3.py" in f for f in filenames)


def test_pack_worker_collision_resolutions(tmp_path):
    app = QApplication.instance() or QApplication([])
    src_file = tmp_path / "data.txt"
    src_file.write_text("fresh content")
    out_zip = tmp_path / "colliding.zip"
    out_zip.write_text("existing archive content")

    # 1. Test Skip (resolution 1)
    worker_skip = PackWorker([str(src_file)], str(out_zip))
    conflicts = []
    def on_conflict(fn):
        conflicts.append(fn)
        worker_skip.resolve_conflict(1) # Skip
    worker_skip.conflict_detected.connect(on_conflict)
    worker_skip.run()

    assert len(conflicts) == 1
    assert out_zip.read_text() == "existing archive content"

    # 2. Test Auto Rename (resolution 5)
    worker_rename = PackWorker([str(src_file)], str(out_zip))
    renamed_conflicts = []
    def on_conflict_rename(fn):
        renamed_conflicts.append(fn)
        worker_rename.resolve_conflict(5) # Auto Rename
    worker_rename.conflict_detected.connect(on_conflict_rename)
    worker_rename.run()

    assert len(renamed_conflicts) == 1
    renamed_path = tmp_path / "colliding_1.zip"
    assert renamed_path.exists()

    # 3. Test Overwrite (resolution 0)
    worker_overwrite = PackWorker([str(src_file)], str(out_zip))
    def on_conflict_overwrite(fn):
        worker_overwrite.resolve_conflict(0) # Overwrite
    worker_overwrite.conflict_detected.connect(on_conflict_overwrite)
    worker_overwrite.run()

    assert out_zip.read_bytes() != b"existing archive content"


def test_pack_worker_mixed_sources_naming(tmp_path):
    app = QApplication.instance() or QApplication([])

    folder = tmp_path / "folder_alpha"
    folder.mkdir()
    (folder / "item.txt").write_text("folder item")

    file1 = tmp_path / "report.pdf"
    file1.write_text("pdf bytes")

    file2 = tmp_path / "report.txt"
    file2.write_text("txt bytes")

    out_dir = tmp_path / "mixed_out"
    out_dir.mkdir()

    worker = PackWorker(
        sources=[str(folder), str(file1), str(file2)],
        dest_archive="",
        compression_level=-1,
        separate_archives=True,
        dest_dir=str(out_dir),
        archive_ext=".zip",
    )
    worker.run()

    # folder_alpha -> folder_alpha.zip
    assert (out_dir / "folder_alpha.zip").exists()
    # report.pdf -> report.zip (extension stripped)
    assert (out_dir / "report.zip").exists()
    # report.txt -> report_2.zip (unique within batch)
    assert (out_dir / "report_2.zip").exists()


def test_pack_worker_large_file_streaming_progress(tmp_path):
    app = QApplication.instance() or QApplication([])

    folder = tmp_path / "large_dir"
    folder.mkdir()
    # Create 2.5MB file to trigger streaming chunks (>= 1MB)
    large_file = folder / "large.bin"
    large_file.write_bytes(b"0" * (2500 * 1024))

    out_zip = str(tmp_path / "large.zip")
    worker = PackWorker([str(folder)], out_zip)

    progress_reports = []
    worker.progress.connect(lambda f, cur, tot: progress_reports.append((f, cur, tot)))
    worker.run()

    assert len(progress_reports) >= 2
    # Total work should be total bytes
    final_report = progress_reports[-1]
    assert final_report[2] >= 2500 * 1024


def test_pack_worker_separate_batch_error_tolerance(tmp_path):
    app = QApplication.instance() or QApplication([])

    good1 = tmp_path / "good1"
    good1.mkdir()
    (good1 / "f.txt").write_text("good 1")

    bad = tmp_path / "bad"
    bad.mkdir()
    (bad / "f.txt").write_text("bad")

    good2 = tmp_path / "good2"
    good2.mkdir()
    (good2 / "f.txt").write_text("good 2")

    out_dir = tmp_path / "tol_out"
    out_dir.mkdir()

    worker = PackWorker(
        sources=[str(good1), str(bad), str(good2)],
        dest_archive="",
        compression_level=-1,
        separate_archives=True,
        dest_dir=str(out_dir),
        archive_ext=".zip",
    )

    from atbcmder.core.archive_drivers import ZipDriver
    class FlakyDriver(ZipDriver):
        def __init__(self, path, *args, **kwargs):
            if "bad" in path:
                raise PermissionError("Simulated permission denied on bad item")
            super().__init__(path, *args, **kwargs)

    with patch("atbcmder.ui.archive_dlg.get_driver", return_value=FlakyDriver):
        results = []
        worker.finished_pack.connect(lambda s, m: results.append((s, m)))
        worker.run()

    assert len(results) == 1
    success, message = results[0]
    # Overall should report success with partial failure summary
    assert success is True
    assert (out_dir / "good1.zip").exists()
    assert (out_dir / "good2.zip").exists()
    assert not (out_dir / "bad.zip").exists()
    assert "2" in message and "1" in message





