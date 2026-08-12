# tests/test_stream_copy.py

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

