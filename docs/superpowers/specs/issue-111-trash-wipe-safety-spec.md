# Issue #111 — Trash/wipe safety

## Design
- DeleteWorker: ImportError of send2trash (no backend) sets a "Trash backend unavailable" error, routed through the existing trash-unavailable confirmation (skip/delete) instead of falling through to permanent delete.
- wipe_path: no silent fallbacks; errors propagate; `cancelled` callback checked per chunk and per entry (InterruptedError). WipeWorker reports errors/cancel, removed `_wipe_recursive`.

## Tasks
- [x] Tests (tests/codereview/20261106_120000/test_trash_wipe_safety.py)
- [x] DeleteWorker missing-backend handling
- [x] wipe_path/WipeWorker error + cancel handling
- [x] Full suite
