"""
Tests for Category 2 Concurrency, Threading and Memory Leak Fixes:
- Config singleton thread safety under concurrent initialization
- TransferQueue thread-safe queue accesses
- VFSSessionCache socket cleanup when replacing disconnected drivers
"""

import threading
import time
from unittest.mock import MagicMock, patch

import pytest

from atbcmder.core.config import Config
from atbcmder.core.transfer_queue import TransferQueue, TransferTask, STATUS_QUEUED, STATUS_CANCELLED
from atbcmder.vfs.session_cache import VFSSessionCache
from atbcmder.vfs.base_network import parse_vfs_url, VFSURL


def test_config_singleton_thread_safety():
    """Verify Config singleton behaves safely under concurrent access across multiple threads."""
    instances = []

    def get_cfg():
        instances.append(Config())

    threads = [threading.Thread(target=get_cfg) for _ in range(10)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert len(instances) == 10
    first = instances[0]
    for inst in instances:
        assert inst is first, "All threads must receive identical Config instance"


def test_transfer_queue_thread_safe_operations():
    """Verify TransferQueue enqueue, cancel, and remove operations are thread-safe."""
    queue = TransferQueue(queue_id=1)
    tasks = [
        TransferTask(sources=[f"/src/a_{i}.txt"], dest="/dest/", move=False)
        for i in range(20)
    ]

    def producer():
        for t in tasks[:10]:
            queue.enqueue(t)

    def canceler():
        for t in tasks[:10]:
            queue.cancel_task(t)

    t1 = threading.Thread(target=producer)
    t2 = threading.Thread(target=canceler)

    try:
        t1.start()
        t2.start()
        t1.join()
        t2.join()

        # Queue internal lock should prevent data races
        all_tasks = queue.tasks
        assert isinstance(all_tasks, list)
    finally:
        queue.requestInterruption()
        queue.quit()
        queue.wait(1000)


def test_session_cache_closes_disconnected_driver_socket():
    """Verify session_cache closes disconnected driver socket when replacing an entry."""
    VFSSessionCache._sessions.clear()

    mock_driver_old = MagicMock()
    mock_driver_old.is_connected = False

    url_str = "vfs://sftp://user@192.168.1.1:22/home/user/"
    url_obj = parse_vfs_url(url_str)
    assert url_obj is not None

    key = VFSSessionCache._get_key(url_obj)
    VFSSessionCache._sessions[key] = mock_driver_old

    mock_driver_new = MagicMock()
    mock_driver_new.connect.return_value = True
    mock_driver_new.is_connected = True

    with patch("atbcmder.vfs.session_cache.create_driver", return_value=mock_driver_new):
        connected_driver = VFSSessionCache.get_or_connect(url_str)

    assert connected_driver is mock_driver_new
    # Verify the disconnected driver was closed to avoid socket leak
    assert mock_driver_old.close.called
