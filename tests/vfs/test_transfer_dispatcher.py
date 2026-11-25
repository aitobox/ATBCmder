from atbcmder.core.transfer_dispatcher import TransferDispatcher, should_use_process_worker

def test_transfer_dispatcher_selection():
    # Large file should trigger process worker
    assert should_use_process_worker(
        sources=["/tmp/large.iso"],
        dest_dir="/tmp",
        total_size=200 * 1024 * 1024,
        low_impact=False
    ) is True

    # Small local file should use in-process worker
    assert should_use_process_worker(
        sources=["/tmp/small.txt"],
        dest_dir="/tmp",
        total_size=1 * 1024 * 1024,
        low_impact=False
    ) is False

    # Samba path should trigger process worker regardless of size
    assert should_use_process_worker(
        sources=["/Volumes/smb_share/file.txt"],
        dest_dir="/tmp",
        total_size=100,
        low_impact=False
    ) is True


def test_large_file_progress_signal():
    """Verify that file sizes > 2GB (int32 limit: 2,147,483,647) do not cause OverflowError in PySide6."""
    from atbcmder.core.transfer_dispatcher import ProcessTransferWorker

    worker = ProcessTransferWorker(sources=["/fake/large.ipsw"], dest_dir="/Volumes/fake")

    received = []
    def on_progress(f, done, total):
        received.append((f, done, total))

    worker.progress.connect(on_progress)

    # 16.8 GB file size
    large_size = 16814137790
    worker.progress.emit("UniversalMac_15.6.1_24G90_Restore.ipsw", 1048576, large_size)

    assert len(received) == 1
    assert received[0] == ("UniversalMac_15.6.1_24G90_Restore.ipsw", 1048576, large_size)


def test_copy_options_serialization_roundtrip():
    """Verify CopyOptions to_dict and from_dict roundtrip."""
    from atbcmder.core.copy_options import CopyOptions, ConflictMode

    opts = CopyOptions(
        conflict_file=ConflictMode.OVERWRITE,
        check_free_space=True,
        reserve_space=True,
        follow_links=None,
        copy_attributes=True,
    )
    d = opts.to_dict()
    assert d["conflict_file"] == ConflictMode.OVERWRITE
    assert d["follow_links"] == "default"

    restored = CopyOptions.from_dict(d)
    assert restored.conflict_file == ConflictMode.OVERWRITE
    assert restored.follow_links is None
    assert restored.check_free_space is True
    assert restored.reserve_space is True
    assert restored.copy_attributes is True
