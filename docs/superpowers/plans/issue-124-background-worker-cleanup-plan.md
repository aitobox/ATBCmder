# Issue #124 — Implementation plan

Test file: `tests/codereview/20261107_000000/test_background_workers.py`

1. Write tests (RED):
   - `calc_dir_stats` honours `cancel_check`.
   - Cancelled calculator emits no `dir_completed`; running worker sees interruption.
   - Deleting the calculator while workers run keeps them in `_LIVE_WORKERS` (no abort).
   - `dir_completed` carries the path; stale-generation results dropped.
   - `_start_tag_loader` with a running loader never calls `wait()` on it; old loader's
     late `tags_ready` is ignored; interrupted `ColorTagLoader` emits nothing.
   - `_scan_flat` cancel closes every scandir iterator (patched `os.scandir`).
   - Elevated helper: copy/move conflict → exit 3 / `conflict`; `--overwrite` works;
     frozen launcher uses `--atb-elevated-helper`; source launcher uses `-I helper.py`.
   - Windows elevator with stubbed `_shell_execute_and_wait`: non-zero exit → failure,
     1223 → cancelled, batch file removed.
   - macOS elevator: TimeoutExpired → "outcome unknown"; `(-128)` → cancelled; no timeout by default.
2. Implement per spec sections 1–4 (GREEN), file by file.
3. Run focused tests + `tests/test_elevation*.py`, `tests/test_color_label_column.py`, flat-view tests.
4. Full suite: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/ -q`.
