# Plan: Harden TransferQueue engine (#258)

Spec: `docs/superpowers/specs/issue-258-harden-transfer-queue-engine-spec.md`

1. Write `tests/vfs/test_transfer_queue_engine.py` with a fake in-process worker (monkeypatched
   `TransferDispatcher.create_worker`) covering FIFO order, history + `remove_completed()`,
   cancel queued/running/conflict-blocked, progress, pause/resume, reorder, manager shutdown APIs.
   Run -> expect failures.
2. Implement Tasks 1-3 and 5-6 in `src/atbcmder/core/transfer_queue.py`. Run tests.
3. Implement Task 4 in `src/atbcmder/core/transfer_dispatcher.py` plus a real-subprocess test
   (child that ignores stdin) proving cancel terminates it. Drop `_paused` resets in
   `file_ops.py` / `network_transfer.py`; add a pause-before-start test for `CopyMoveWorker`.
4. Verify: `QT_QPA_PLATFORM=offscreen PYTHONPATH=src:. conda run -n ATBCmder python -m pytest tests -q`,
   `conda run -n ATBCmder ruff check src`. No new UI strings (engine only), so no catalog sync.
