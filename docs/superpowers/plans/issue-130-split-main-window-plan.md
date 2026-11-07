# Plan: Issue #130 PR 4/4 — split `ui/main_window.py`

Spec: `docs/superpowers/specs/issue-130-split-main-window-spec.md`

## Chunk 1 — Baseline
- Run `PYTHONPATH=src QT_QPA_PLATFORM=offscreen conda run -n ATBCmder python -m pytest tests/ -q` on the untouched branch and record the counts.
- Dump the "resolved source" fingerprint of every `MainWindow` attribute (`inspect.getsource` of the resolved function/property and `repr` of the other class attributes) to `/tmp/mwsplit/before.json`.

## Chunk 2 — Generate the split
- A one-off script (kept outside the repo) parses `main_window.py` with `ast`:
  - It moves the module-level line ranges into `main_window_vfs_workers.py`, `main_window_hotkeys.py` and `main_window_support.py`.
  - It splits the class body into chunks (each member plus its leading comments). Movable chunks go to the mixin for their source line range.
  - A chunk is movable unless it uses a patch-target name, a lazy dialog proxy, `super()`, a dunder name, a duplicate method name, or the `active_panel` property.
  - It writes each new module's imports from the original import statements, keeping only the names that module uses.
  - It rewrites `main_window.py`: the moved code is removed, re-export imports are added, and the mixin bases go on `MainWindow`.
- Verify: `python -c "import atbcmder.ui.main_window"`.

## Chunk 3 — Equivalence and cleanup
- Re-dump the fingerprint and diff it against `before.json` (it must be identical).
- `ruff check --select F401,F811,F821` before and after. Remove only the newly orphaned imports, never a patch-target name.
- Point `test_command_registry_misc.py::_menu_command_ids` at `main_window_menus.py`.
- Add `tests/test_main_window_split.py`.

## Chunk 4 — Full suite
- Run the full suite. The counts must match the baseline (plus the new tests).
