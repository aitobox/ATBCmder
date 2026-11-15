# Issue #231 — Search and size workers cannot be cancelled

## Problem
- Deep Scan content loop ignores `_cancelled`, so Stop cannot interrupt a large file.
- Search/Archive dialogs wait 1 s on Stop, then Start replaces a still-running,
  parentless QThread; when Python drops the last reference Qt aborts with
  "QThread: Destroyed while thread is still running". The archive preview worker is never stopped.
- Space on a folder and `cm_CalculateSpace` size folders synchronously on the GUI thread;
  Calculate Space walks every folder twice.
- Search dialogs are not stopped when the main window quits.
- Every file operation refreshes hidden search-result tabs, running `os.path.exists`
  for every result on the GUI thread.

## Design (decisions taken autonomously, >= 90% confidence)
1. **Content scan**: check `_cancelled` inside the chunk loop; a cancelled file is never reported.
2. **Worker retirement**: a stopped worker is disconnected from the dialog and handed to the
   existing `utils.qt_utils.delete_thread_when_finished`, which keeps a reference and deletes
   it only on the native `finished()`. Stop no longer blocks the GUI thread.
   - Search dialog: while the stopped worker is still running, Start/Deep Scan are disabled and
     the status reads "Stopping search…"; they re-enable on that worker's native `finished()`.
     `_start_search` refuses to start while a stopped worker is alive (covers Enter).
   - Archive dialog: same gate on Start after Stop; `reject()`/`done()` retire the worker and the
     preview worker; loading a new preview retires the old preview worker.
3. **Folder sizing**: `FileSystemModel.calculate_dir_size(row)` becomes asynchronous using
   `deep.dir_size_calc.DirSizeCalculator` (cancellable). The entry shows the "⏳..." sentinel,
   results are matched back by path, and navigating away cancels pending jobs.
   `cm_CalculateSpace` runs one background pass over the selected folders and shows the
   summary when all finish (no second walk); a new request cancels the previous one.
4. **Quit**: `MainWindow` closes every tracked search dialog (both `cm_Search` and
   `cm_AddNewSearch` register in `_search_dialogs`) before shutdown. Dialogs already use
   `WA_DeleteOnClose`.
5. **Hidden search tabs**: `FileSystemModel.set_results_visible(bool)`; when a results model is
   hidden, `refresh()` only marks it stale. `FilePanel` updates visibility on tab change and
   refreshes a stale tab when it is shown.

## Edge cases
- Stop clicked twice / Escape during stopping: idempotent.
- Dialog closed while worker runs: worker survives until finished, its signals are disconnected.
- Row reordered or model reloaded while sizing: entry relocated by path; stale results dropped.
- Folder unreadable: `calc_dir_stats` is best effort (0), same as before.

## Task checklist
- [x] Content scan checks cancellation inside the chunk loop (+ test cancelling mid-file)
- [x] Search dialog: non-blocking stop, Start gated on old worker's `finished`, worker retained
- [x] Archive dialog: same gate; preview worker stopped/retained
- [x] Space / Calculate Space use `DirSizeCalculator` (single pass, cancellable)
- [x] Quit closes search dialogs; `cm_Search` dialogs tracked
- [x] Hidden search tabs not re-checked after operations
- [x] i18n strings via `tr()` + `sync_catalogs` + translations
- [x] Full test suite + ruff clean
