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
