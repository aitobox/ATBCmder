# Plan — Issue #161

Spec: `docs/superpowers/specs/issue-161-transfer-engine-atomic-overwrite-spec.md`

Test command: `PYTHONPATH=src conda run -n ATBCmder python -m pytest <file> -q`

## Chunk 1 — ProcessIOEngine (`src/atbcmder/worker/io_engine.py`)
Tests in `tests/test_io_engine_safety.py` (write first, confirm they fail):
1. Overwrite + cancel mid-copy keeps the original bytes; no `.atbtmp` left behind.
2. Overwrite + read error keeps the original.
3. Successful overwrite replaces content.
4. `conflict_dir=OVERWRITE` with dest inside source → error, source intact.
5. Move of a directory symlink with `follow_links=True` keeps the target dir and its files; link removed.
6. Move of a file symlink with `follow_links=True` keeps the target file; link removed.
7. Followed symlink cycle terminates with an error.
Then implement; run `tests/test_io_engine*.py tests/test_process_main.py`.

## Chunk 2 — ProcessTransferWorker + process_main
Tests in `tests/test_transfer_dispatcher_safety.py`:
1. `cancel()` before `run()` → `finished(False, "Cancelled")`, `Popen` never called.
2. `dir_conflict` event re-emitted as `dir_conflict_detected`; `resolve_dir_conflict` writes the IPC command.
3. process_main stdin reader sets `engine.dir_resolution` (end-to-end subprocess test with ASK mode).

## Chunk 3 — NetworkTransferWorker (`src/atbcmder/vfs/network_transfer.py`)
Tests in `tests/test_network_transfer_safety.py` (reuse `MockVFS` pattern):
1. Local→local overwrite, cancelled mid-copy, keeps original.
2. Local→VFS overwrite with failing upload keeps the remote original; temp removed.
3. Local→VFS overwrite success replaces remote; no temp left.
4. Same-VFS move onto itself → error, source still present.
5. Local file over a local directory → error, directory intact.

## Chunk 4 — Verify
Full suite, self-audit against spec task list, then review/PR/merge.
