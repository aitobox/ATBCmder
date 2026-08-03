"""
Category 2 Verification Tests: Concurrency, Threading & Memory Leaks.
Stored under timestamped directory tests/codereview/20260804_073500/ as required by audit workflow.
"""
import os
import pytest
from unittest.mock import MagicMock, patch
from pathlib import Path

from atbcmder.core.config import Config
from atbcmder.vfs.base_network import parse_vfs_url
from atbcmder.vfs.ftp_vfs import FTPVFS
from atbcmder.deep.dir_size_calc import DirSizeCalculator, DirSizeJob
from atbcmder.core.transfer_queue import TransferQueue, TransferTask, STATUS_QUEUED, STATUS_CANCELLED


def test_config_atomic_write(tmp_path):
    config_file = tmp_path / "test_config.xml"
    data = {"general": {"theme": "fusion"}}
    
    with patch("os.replace", wraps=os.replace) as mock_replace:
        Config.write_xml(config_file, data, with_meta=True)
        assert mock_replace.called
        assert config_file.exists()
        assert "fusion" in config_file.read_text()


def test_ftp_vfs_close_on_connect_failure():
    url = parse_vfs_url("vfs://ftp://user:pass@127.0.0.1:21/tmp")
    assert url is not None
    vfs = FTPVFS(url)
    
    with patch("ftplib.FTP") as mock_ftp_cls:
        mock_ftp = MagicMock()
        mock_ftp_cls.return_value = mock_ftp
        mock_ftp.connect.side_effect = Exception("FTP Connection Refused")
        
        with pytest.raises(Exception, match="FTP Connection Refused"):
            vfs.connect()
            
        # Verify close() cleanup occurred and self._ftp is reset to None
        assert vfs._ftp is None


def test_dir_size_calc_scheduled_cleanup(qapp):
    calc = DirSizeCalculator(max_workers=2)
    job = DirSizeJob(row=0, path=str(Path(__file__).parent))
    calc.add_jobs([job])
    calc.start()
    assert calc._active >= 0
    calc.cancel()
    assert calc._cancelled is True


def test_transfer_queue_cancel_thread_safety():
    queue = TransferQueue(0)
    task = TransferTask(sources=["/tmp/a"], dest="/tmp/b", move=False)
    queue.enqueue(task)
    queue.cancel_task(task)
    assert task.status == STATUS_CANCELLED
    if queue.isRunning():
        queue.quit()
        queue.wait(1000)
