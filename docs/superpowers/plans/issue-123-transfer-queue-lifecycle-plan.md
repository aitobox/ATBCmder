# Plan — Issue #123
1. RED: `tests/codereview/20261106_220000/test_transfer_queue_lifecycle.py` (queue dir conflict without/with listener, inside manager, early cancel, deferred deletion incl. GC, single completion connection, stderr flood).
2. GREEN: `core/transfer_queue.py`, `utils/qt_utils.py`, `ui/main_window.py`, `core/transfer_dispatcher.py`.
3. Verify: targeted tests, then `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/ -q`.
