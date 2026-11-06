# Issue #124 — Background worker cleanup (spec)

Parent epic: #108 (audit items 44–47). Scope is strictly limited to this issue.

## Design decisions (autonomous, ≥90% confidence)

### 1. Directory-size calculator (`deep/dir_size_calc.py`, item 44)
- `calc_dir_stats(path, cancel_check=None)` checks the callback per directory and
  every 256 entries; returns early when cancelled.
- `_Worker` passes `isInterruptionRequested` as the cancel check and emits nothing
  once interrupted. `DirSizeCalculator.cancel()` calls `requestInterruption()` on
  every running worker.
- Each `start()`/`cancel()` bumps a generation id; worker results carry the
  generation they were spawned in, and stale-generation results are dropped.
- `dir_completed` now carries the path: `(row, path, files, dirs, size)`, so the
  caller re-locates rows by path (main window updated).
- Workers are parentless and anchored in a module-level `_LIVE_WORKERS` set until
  their native `finished()` fires, then `deleteLater()`. Destroying the calculator
  while workers run no longer destroys running QThreads. Calculator slots are
  bound methods (no lambdas capturing `self`).

### 2. Colour-tag loader (`core/fs_model.py`, item 45)
- New `_retire_tag_loader()` replaces all three `wait(500)` GUI-thread waits:
  block signals, request interruption, detach from the model, and hand the
  thread to `delete_thread_when_finished()` (keeps a Python ref until finished).
- `_tag_generation` token: each loader's `tags_ready` is bound to the generation it
  was started for; results for an old generation are ignored.
- `ColorTagLoader.run()` emits nothing when interrupted (no partial tag dict).

### 3. Flat-view scan (`core/fs_model.py::_scan_flat`, item 46)
- Every `os.scandir` iterator is closed when popped, and all still-open iterators
  are closed in a `finally` block on cancel / exception.

### 4. Elevation (`core/elevation.py`, item 47)
- New stdlib-only helper `core/elevated_helper.py` (`copy|move|delete|mkdir`,
  `--overwrite`), exit codes 0 ok / 1 error / 2 usage / 3 destination exists.
- Launcher is frozen-aware, mirroring Double Commander which re-launches its own
  executable elevated: frozen → `[exe, "--atb-elevated-helper", op, ...]`
  (dispatched early in `main.py`, before Qt); source → `[python, "-I", helper.py, ...]`
  (`-I` ignores PYTHONPATH and the script dir, so it works under sudo/pkexec).
- `copy()`/`move()` take `overwrite=False`; an existing destination fails with
  `ElevatedResult.conflict == True` so callers can prompt and retry.
- Windows: `ShellExecuteExW` (`SEE_MASK_NOCLOSEPROCESS | SEE_MASK_NOASYNC`), wait on
  the process handle, read `GetExitCodeProcess`; ERROR_CANCELLED (1223) reported as
  UAC cancellation; stderr redirected to a unique temp file and read back; the batch
  file is deleted by Python after the wait.
- macOS/Linux: no hard 120 s timeout (killing osascript/sudo does not stop the
  privileged child, so "timed out = failed" was a lie). Optional `timeout` attribute;
  on expiry the result says the outcome is unknown. osascript `(-128)` → user cancelled.
- No UI strings are added (core results are English, as before); existing UI text
  is untouched.

## Task list
- [x] Task 1: Spec, plan, failing tests (`tests/codereview/20261107_000000/test_background_workers.py`)
- [x] Task 2: dir_size_calc cooperative cancel, generation id, path-keyed results, worker anchoring; main window adaptation
- [x] Task 3: tag loader retire without GUI waits + generation token + no partial emit
- [x] Task 4: `_scan_flat` closes scandir iterators
- [x] Task 5: elevation helper, frozen-aware launcher, conflict handling, ShellExecuteExW wait, timeout reporting; main.py dispatch
- [x] Task 6: Full test suite (baseline: 2 pre-existing visibility failures)
- [x] Task 7: grill-me audit

## Audit notes (grill-me)
- osascript always exits 1, so the helper's exit status is recovered from the
  trailing `(N)` of the AppleScript error; otherwise `conflict` could never be
  detected on macOS. Fixed and covered by a test.
- No downstream-task scope creep: no new UI, no callers of elevation added.
- Full suite: 3562 passed, 4 skipped, 0 failed.
