# tests/test_stream_copy.py

import os
import pytest
import fsspec
from fsspec.implementations.memory import MemoryFileSystem
from atbcmder.vfs.vfs_manager import VFSManager
from atbcmder.core.stream_copy_worker import stream_copy_file, StreamCopyWorker


def test_stream_copy_file():
    src_fs = MemoryFileSystem()
    dst_fs = MemoryFileSystem()

    content = b"Hello fsspec stream copy!"
    src_fs.pipe("/source.txt", content)

    copied_chunks = []

    def progress_cb(chunk_len: int) -> None:
        copied_chunks.append(chunk_len)

    stream_copy_file(
        src_fs,
        "/source.txt",
        dst_fs,
        "/dest.txt",
        chunk_size=4,
        progress_callback=progress_cb,
    )

    assert dst_fs.exists("/dest.txt")
    with dst_fs.open("/dest.txt", "rb") as f:
        assert f.read() == content

    assert sum(copied_chunks) == len(content)
    # Check that chunks were 4 bytes each (except remainder)
    assert all(c <= 4 for c in copied_chunks)


def test_stream_copy_worker_file():
    VFSManager.reset_instance()
    vm = VFSManager.get_instance()

    src_fs, clean_src = vm.get_fs("memory:///test_src/hello.txt")
    src_fs.pipe(clean_src, b"Worker file content")

    dest_url = "memory:///test_dst"

    worker = StreamCopyWorker(
        sources=["memory:///test_src/hello.txt"],
        dest_dir=dest_url,
        chunk_size=4,
    )

    completed_signals = []
    progress_signals = []

    worker.operation_completed.connect(lambda ok, msg: completed_signals.append((ok, msg)))
    worker.progress_updated.connect(lambda c, t, f: progress_signals.append((c, t, f)))

    worker.run()

    assert len(completed_signals) == 1
    ok, msg = completed_signals[0]
    assert ok is True

    # Target path should be /test_dst/hello.txt
    dst_fs, clean_dst = vm.get_fs("memory:///test_dst/hello.txt")
    assert dst_fs.exists(clean_dst)
    with dst_fs.open(clean_dst, "rb") as f:
        assert f.read() == b"Worker file content"

    assert len(progress_signals) > 0


def test_stream_copy_worker_directory():
    VFSManager.reset_instance()
    vm = VFSManager.get_instance()

    src_fs, clean_src = vm.get_fs("memory:///src_dir/sub/item.txt")
    src_fs.pipe(clean_src, b"Deep nested file content")

    dest_url = "memory:///dst_dir"

    worker = StreamCopyWorker(
        sources=["memory:///src_dir"],
        dest_dir=dest_url,
        chunk_size=8,
    )

    completed_signals = []
    worker.operation_completed.connect(lambda ok, msg: completed_signals.append((ok, msg)))

    worker.run()

    assert len(completed_signals) == 1
    assert completed_signals[0][0] is True

    dst_fs, clean_dst_item = vm.get_fs("memory:///dst_dir/src_dir/sub/item.txt")
    assert dst_fs.exists(clean_dst_item)
    with dst_fs.open(clean_dst_item, "rb") as f:
        assert f.read() == b"Deep nested file content"


def test_stream_copy_worker_move():
    VFSManager.reset_instance()
    vm = VFSManager.get_instance()

    src_fs, clean_src = vm.get_fs("memory:///move_src/file.txt")
    src_fs.pipe(clean_src, b"Content to move")

    dest_url = "memory:///move_dst"

    worker = StreamCopyWorker(
        sources=["memory:///move_src/file.txt"],
        dest_dir=dest_url,
        is_move=True,
    )

    completed = []
    worker.operation_completed.connect(lambda ok, msg: completed.append((ok, msg)))

    worker.run()

    assert len(completed) == 1
    assert completed[0][0] is True

    dst_fs, clean_dst = vm.get_fs("memory:///move_dst/file.txt")
    assert dst_fs.exists(clean_dst)
    assert not src_fs.exists(clean_src)


def test_stream_copy_worker_cancel():
    VFSManager.reset_instance()
    vm = VFSManager.get_instance()

    src_fs, clean_src = vm.get_fs("memory:///cancel_src/file.txt")
    src_fs.pipe(clean_src, b"Content before cancel")

    worker = StreamCopyWorker(
        sources=["memory:///cancel_src/file.txt"],
        dest_dir="memory:///cancel_dst",
    )
    worker.cancel()

    completed = []
    failed = []
    worker.operation_completed.connect(lambda ok, msg: completed.append((ok, msg)))
    worker.operation_failed.connect(lambda msg: failed.append(msg))

    worker.run()

    assert len(completed) == 1
    assert completed[0][0] is False  # success=False indicates cancellation
    # Note: failed message is localized (e.g. "操作已取消" in Chinese), so
    # we only assert that a message exists, not its exact content.
    assert len(failed) == 1
    assert len(failed[0]) > 0


def test_stream_copy_worker_conflict_resolution():
    VFSManager.reset_instance()
    vm = VFSManager.get_instance()

    src_fs, clean_src = vm.get_fs("memory:///conflict_src/file.txt")
    src_fs.pipe(clean_src, b"New Content")

    dst_fs, clean_dst = vm.get_fs("memory:///conflict_dst/file.txt")
    dst_fs.pipe(clean_dst, b"Old Content")

    # Test Conflict Skip
    worker1 = StreamCopyWorker(
        sources=["memory:///conflict_src/file.txt"],
        dest_dir="memory:///conflict_dst",
    )
    conflicts1 = []
    def on_conflict1(src, dst):
        conflicts1.append((src, dst))
        worker1.wake_for_conflict("skip")

    worker1.conflict_detected.connect(on_conflict1)
    worker1.run()

    assert len(conflicts1) == 1
    with dst_fs.open(clean_dst, "rb") as f:
        assert f.read() == b"Old Content"

    # Test Conflict Overwrite
    worker2 = StreamCopyWorker(
        sources=["memory:///conflict_src/file.txt"],
        dest_dir="memory:///conflict_dst",
    )
    conflicts2 = []
    def on_conflict2(src, dst):
        conflicts2.append((src, dst))
        worker2.wake_for_conflict("overwrite")

    worker2.conflict_detected.connect(on_conflict2)
    worker2.run()

    assert len(conflicts2) == 1
    with dst_fs.open(clean_dst, "rb") as f:
        assert f.read() == b"New Content"


def test_cloud_vfs_adapter_write_and_upload():
    import os
    from unittest.mock import MagicMock
    from atbcmder.vfs.vfs_manager import CloudVFSAdapter

    mock_driver = MagicMock()
    mock_driver.stat.return_value = None
    mock_driver.exists.return_value = False

    uploaded_data = {}

    def fake_upload(local_path: str, remote_path: str, progress_callback=None) -> bool:
        with open(local_path, "rb") as f:
            uploaded_data[remote_path] = f.read()
        return True

    mock_driver.upload.side_effect = fake_upload

    adapter = CloudVFSAdapter(mock_driver)
    with adapter.open("/test/file.txt", "wb") as f:
        f.write(b"Hello Cloud VFS Write!")

    assert mock_driver.upload.called
    assert uploaded_data.get("/test/file.txt") == b"Hello Cloud VFS Write!"


def test_cloud_vfs_adapter_write_aborted_on_exception():
    from unittest.mock import MagicMock
    from atbcmder.vfs.vfs_manager import CloudVFSAdapter

    mock_driver = MagicMock()
    adapter = CloudVFSAdapter(mock_driver)

    with pytest.raises(ValueError):
        with adapter.open("/aborted.txt", "wb") as f:
            f.write(b"Partial data")
            raise ValueError("Something went wrong mid-stream")

    # Upload should not have been called because transaction was aborted
    assert not mock_driver.upload.called


def test_stream_copy_file_direct_cloud_upload(tmp_path):
    from unittest.mock import MagicMock
    from fsspec.implementations.local import LocalFileSystem
    from atbcmder.vfs.vfs_manager import CloudVFSAdapter

    local_fs = LocalFileSystem()
    local_file = tmp_path / "upload_sample.dat"
    content = b"Direct upload fast-path data 1234567890"
    local_file.write_bytes(content)

    mock_driver = MagicMock()
    mock_driver.stat.return_value = None

    chunks_reported = []

    def fake_upload(local_path: str, remote_path: str, progress_callback=None) -> bool:
        assert os.path.exists(local_path)
        if progress_callback:
            progress_callback(10, len(content))
            progress_callback(len(content), len(content))
        return True

    mock_driver.upload.side_effect = fake_upload

    cloud_adapter = CloudVFSAdapter(mock_driver)

    stream_copy_file(
        local_fs,
        str(local_file),
        cloud_adapter,
        "/remote_folder/file.dat",
        progress_callback=lambda n: chunks_reported.append(n),
    )

    assert mock_driver.upload.called
    assert sum(chunks_reported) == len(content)


def test_stream_copy_file_direct_cloud_download(tmp_path):
    from unittest.mock import MagicMock
    from fsspec.implementations.local import LocalFileSystem
    from atbcmder.vfs.vfs_manager import CloudVFSAdapter

    local_fs = LocalFileSystem()
    local_dest = tmp_path / "download_dest.dat"

    mock_driver = MagicMock()
    mock_driver.stat.return_value = None

    chunks_reported = []

    def fake_download(remote_path: str, local_path: str, progress_callback=None) -> bool:
        with open(local_path, "wb") as f:
            f.write(b"Downloaded data from cloud")
        if progress_callback:
            progress_callback(10, 26)
            progress_callback(26, 26)
        return True

    mock_driver.download.side_effect = fake_download

    cloud_adapter = CloudVFSAdapter(mock_driver)

    stream_copy_file(
        cloud_adapter,
        "/remote_folder/cloud_file.dat",
        local_fs,
        str(local_dest),
        progress_callback=lambda n: chunks_reported.append(n),
    )

    assert mock_driver.download.called
    assert local_dest.read_bytes() == b"Downloaded data from cloud"
    assert sum(chunks_reported) == 26


def test_stream_copy_file_direct_cloud_upload_cancelled(tmp_path):
    from unittest.mock import MagicMock
    from fsspec.implementations.local import LocalFileSystem
    from atbcmder.vfs.vfs_manager import CloudVFSAdapter
    from atbcmder.core.stream_copy_worker import CancelledError

    local_fs = LocalFileSystem()
    local_file = tmp_path / "cancel_sample.dat"
    local_file.write_bytes(b"Data before cancel")

    mock_driver = MagicMock()

    def fake_upload(local_path: str, remote_path: str, progress_callback=None) -> bool:
        if progress_callback:
            try:
                progress_callback(5, 18)
            except Exception as e:
                mock_driver.last_error = str(e)
                return False
        return True

    mock_driver.upload.side_effect = fake_upload

    cloud_adapter = CloudVFSAdapter(mock_driver)

    def on_progress(chunk_len: int) -> None:
        raise CancelledError("User pressed cancel")

    with pytest.raises(CancelledError):
        stream_copy_file(
            local_fs,
            str(local_file),
            cloud_adapter,
            "/cancel_target.dat",
            progress_callback=on_progress,
        )


def test_stream_copy_file_fallback_memory_to_cloud():
    from unittest.mock import MagicMock
    from fsspec.implementations.memory import MemoryFileSystem
    from atbcmder.vfs.vfs_manager import CloudVFSAdapter

    mem_fs = MemoryFileSystem()
    mem_fs.pipe("/source_in_memory.bin", b"Streamed memory payload")

    mock_driver = MagicMock()
    mock_driver.stat.return_value = None
    uploaded = {}

    def fake_upload(local_path: str, remote_path: str, progress_callback=None) -> bool:
        with open(local_path, "rb") as f:
            uploaded[remote_path] = f.read()
        return True

    mock_driver.upload.side_effect = fake_upload

    cloud_adapter = CloudVFSAdapter(mock_driver)

    stream_copy_file(
        mem_fs,
        "/source_in_memory.bin",
        cloud_adapter,
        "/target_on_cloud.bin",
    )

    assert mock_driver.upload.called
    assert uploaded.get("/target_on_cloud.bin") == b"Streamed memory payload"


