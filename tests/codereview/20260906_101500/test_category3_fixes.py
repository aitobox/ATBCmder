import os
import shutil
import pytest
from unittest.mock import patch
from collections import namedtuple

from atbcmder.core.file_ops import CopyMoveWorker, CopyOptions
from atbcmder.core.i18n import tr

Usage = namedtuple("Usage", ["total", "used", "free"])


def test_same_fs_move_disk_space_bypass(qtbot, tmp_path):
    """Ensure same-filesystem move bypasses the free space check since inode rename consumes 0 bytes."""
    src = tmp_path / "large_file.txt"
    src.write_text("A" * 1024)  # 1 KB

    dest_dir = tmp_path / "dest"
    dest_dir.mkdir()

    options = CopyOptions()
    options.check_free_space = True

    # Mock disk_usage to report only 1 byte free
    with patch("shutil.disk_usage", return_value=Usage(total=10000, used=9999, free=1)):
        worker = CopyMoveWorker([str(src)], str(dest_dir), move=True, options=options)
        with qtbot.waitSignal(worker.finished, timeout=5000) as blocker:
            worker.start()

        success, message = blocker.args
        assert success
        assert not src.exists()
        assert (dest_dir / "large_file.txt").exists()


def test_copy_fails_when_disk_space_insufficient(qtbot, tmp_path):
    """Ensure copy fails when free space is less than total bytes and check_free_space=True."""
    src = tmp_path / "source_file.txt"
    src.write_text("A" * 1024)  # 1 KB

    dest_dir = tmp_path / "dest_copy"
    dest_dir.mkdir()

    options = CopyOptions()
    options.check_free_space = True

    with patch("shutil.disk_usage", return_value=Usage(total=10000, used=9999, free=1)):
        worker = CopyMoveWorker([str(src)], str(dest_dir), move=False, options=options)
        with qtbot.waitSignal(worker.finished, timeout=5000) as blocker:
            worker.start()

        success, message = blocker.args
        assert not success
        assert "Insufficient space" in message or "need" in message
        assert not (dest_dir / "source_file.txt").exists()


def test_i18n_strings_and_formatting():
    """Ensure all i18n format strings work without syntax or runtime formatting errors."""
    msg1 = tr("Cannot copy file '%s' onto itself") % "/path/file.txt"
    assert "/path/file.txt" in msg1

    msg2 = tr("Cannot copy directory '%s' into itself or a subdirectory of itself") % "/dir"
    assert "/dir" in msg2

    msg3 = tr("Insufficient space: need %d bytes, have %d bytes") % (1000, 500)
    assert "1000" in msg3 and "500" in msg3

    msg4 = tr("Wiped %d item(s)") % 5
    assert "5" in msg4
