"""
Tests for the transfer queue system (TransferQueue, TransferQueueManager).
Tests only data structures and configuration — not thread execution
(which is tested via integration through the copy/move flow).
"""
from __future__ import annotations

import pytest

from atbcmder.core.transfer_queue import (
    TransferQueue, TransferQueueManager, TransferTask,
    get_queue_manager, STATUS_QUEUED, STATUS_RUNNING,
    STATUS_COMPLETED, STATUS_FAILED,
)
from atbcmder.core.copy_options import CopyOptions


@pytest.fixture(autouse=True)
def _reset_queue_singleton():
    """Reset the TransferQueueManager singleton after each test to prevent
    lingering QThreads from blocking test session exit."""
    yield
    import atbcmder.core.transfer_queue as tq
    mgr = tq._queue_manager
    if mgr is not None:
        for q in mgr.queues:
            if q.isRunning():
                q.wait(2000)
        tq._queue_manager = None


class TestTransferTask:
    def test_default_description(self) -> None:
        task = TransferTask(sources=["/tmp/a.txt"], dest="/tmp/dest", title="Copy")
        assert "Copy" in task.description
        assert "/tmp/dest" in task.description
        assert "1" in task.description

    def test_custom_description(self) -> None:
        task = TransferTask(
            sources=["/tmp/a.txt"], dest="/tmp/dest",
            title="Copy", description="Custom desc",
        )
        assert task.description == "Custom desc"

    def test_default_status_queued(self) -> None:
        task = TransferTask(sources=["/tmp/a"], dest="/tmp/b")
        assert task.status == STATUS_QUEUED

    def test_move_flag(self) -> None:
        task = TransferTask(sources=["/tmp/a"], dest="/tmp/b", move=True)
        assert task.move is True

    def test_options_passed_through(self) -> None:
        opts = CopyOptions(verify=True, verify_algorithm="md5")
        task = TransferTask(sources=["/tmp/a"], dest="/tmp/b", options=opts)
        assert task.options.verify is True
        assert task.options.verify_algorithm == "md5"


class TestTransferQueueStructure:
    """Test queue structure without starting the processing thread."""

    def test_queue_creation(self) -> None:
        q = TransferQueue(0)
        assert q.queue_id == 0
        assert q.is_busy is False
        assert len(q.tasks) == 0

    def test_queue_id_property(self) -> None:
        q = TransferQueue(2)
        assert q.queue_id == 2


class TestTransferQueueManager:
    def test_three_queues(self) -> None:
        mgr = TransferQueueManager()
        assert len(mgr.queues) == 3
        assert mgr.queues[0].queue_id == 0
        assert mgr.queues[1].queue_id == 1
        assert mgr.queues[2].queue_id == 2

    def test_get_queue(self) -> None:
        mgr = TransferQueueManager()
        q = mgr.get_queue(2)
        assert q.queue_id == 2

    def test_total_pending_empty(self) -> None:
        mgr = TransferQueueManager()
        assert mgr.total_pending() == 0

    def test_singleton(self) -> None:
        mgr1 = get_queue_manager()
        mgr2 = get_queue_manager()
        assert mgr1 is mgr2
