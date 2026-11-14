# Plan: Issue #202

Tests live in `tests/codereview/20261113_issue202/`.

1. Write `test_cancellable_delete.py` (DeleteWorker.run() directly, use_trash=False): cancel flag flipped after N entries -> root still exists, some files remain, finished(False,"Cancelled"); symlinked dir target survives; normal delete removes all. Run -> fail.
2. Implement `remove_tree_cancellable` in `core/file_ops.py`; replace `shutil.rmtree` in `DeleteWorker`; handle `InterruptedError`. Run -> pass.
3. Write `test_disk_analyze_trash_worker.py`: patch `QMessageBox.question` -> Yes, patch `atbcmder.platform.macos.send_to_trash` to record thread; trigger `_on_move_to_trash`; wait for worker; assert thread != main thread and `start_analyze` called. Run -> fail.
4. Rewrite `_on_move_to_trash`. Run -> pass.
5. `QT_QPA_PLATFORM=offscreen PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/ -q`.
