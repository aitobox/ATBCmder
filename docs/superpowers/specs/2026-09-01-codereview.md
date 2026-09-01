Phase 1 inspection is complete. Here is the full **Phase 2 categorized implementation plan** for your review and approval:

---

# 🔍 Phase 1 Audit Results — Full Bug Inventory

Below is a consolidated, categorized plan. **130+ issues found** across 20+ files. I've grouped them by severity to make phased execution tractable.

---

## Category 1: Critical Bugs, Security Risks & Data Integrity

These must be fixed first — they can cause crashes, data loss, security vulnerabilities, or silent correctness failures.

| ID | File | Line(s) | Title |
|----|------|---------|-------|
| **E-01** | `elevation.py` | 62–104 | **Shell injection via filenames in AppleScript/batch** — `f"import shutil; shutil.copy2({src!r}, {dst!r})"` embedded in AppleScript with only `\"` escaping. Filenames with backticks/`$()` can execute arbitrary root commands. |
| **BUG-01** | `main_window.py` | 859 | `inspect` used before it's imported — NameError crash |
| **BUG-02** | `main_window.py` | 885 | Debug `print()` left in production |
| **DEBUG-15** | `base_transfer_worker.py` | 114–115 | `open("/tmp/debug_emit.log")` called on **every chunk** — 100× throughput regression + path leak |
| **BUG-06** | `main_window.py` | 3554–3562 | Rename-after-copy races background QThread — rename executes before copy finishes, silently does nothing |
| **WD-4** | `webdav_vfs.py` | 212–226 | `rmdir()` performs recursive delete, not empty-only — silent tree deletion |
| **WD-1** | `webdav_vfs.py` | 60, 99 | `verify_ssl=False` silently disables TLS cert verification with no user warning |
| **SFTP-2** | `sftp_vfs.py` | 59 | `WarningPolicy` allows MITM — unknown host key never shown to user |
| **file_ops-11** | `file_ops.py` | 547–556 | Irreversible `rmtree(dest)` before `os.rename()`; data loss if rename fails |
| **file_ops-09** | `file_ops.py` | 421 | `_verify_pairs` silently ignores `None` hash — corrupt copy passes verification |
| **SC-1** | `session_cache.py` | 55–86 | Fragile `'existing_driver' in locals()` race condition guard |
| **SC-2** | `session_cache.py` | 42–53 | `ConnectionManager()` instantiated on every VFS cache miss — O(n) disk I/O under no lock, potential keyring storms |
| **D-01** | `differ.py` | 359–363 | Dead ternary debugging artifact: `name=status if False else name if False else name` |
| **stream-26** | `stream_copy_worker.py` | 355, 361 | `tr(f"...")` — f-string inside `tr()` means translations will never match |
| **I18N-07** | `main_window.py` | 4733–4748 | Entire Help dialog hardcoded English HTML, not translatable |
| **S-02** | `session_manager.py` | 49 | Session file always writes hardcoded `"1.0.0"` version — migration logic will never trigger |

---

## Category 2: Concurrency, Threading & Memory Leaks

These cause subtle runtime failures — UI freezes, double-free, accumulating memory, or incorrect state under concurrent ops.

| ID | File | Line(s) | Title |
|----|------|---------|-------|
| **C-02** | `config.py` | 483–665 | `Config._data` dict has no lock for reads/writes after singleton init |
| **base-16** | `base_transfer_worker.py` | 82–87 | `_check_paused` uses `if` not `while` — spurious wakeup resumes transfer early |
| **file_ops-07** | `file_ops.py` | 107–112 | `cancel()` sets `_cancelled` without holding `_pause_mutex` |
| **file_ops-08** | `file_ops.py` | 114–119 | `pause()`/`resume()` modify `_paused` without locking |
| **TQ-18** | `transfer_queue.py` | 98–99 | `isRunning()` checked outside lock — double `start()` possible |
| **TQ-21** | `transfer_queue.py` | 193–195 | `_running` not reset if `run()` exits via exception — deadlocks `enqueue()` |
| **TQ-20** | `transfer_queue.py` | 81–82 | `is_busy` property reads `_current` without mutex |
| **RACE-01** | `main_window.py` | 2466–2476 | `QEventLoop` on main thread during VFS download — re-entrant event handling |
| **RACE-03** | `main_window.py` | throughout | `sender()` unreliable with concurrent ops — wrong worker in `_on_operation_finished` |
| **LEAK-01** | `main_window.py` | 2366, 2415 | Double signal (`destroyed` + `closed`) → double cleanup + double model refresh |
| **LEAK-02** | `main_window.py` | 312 | i18n listener never unsubscribed in `closeEvent` — reference cycle prevents GC |
| **LEAK-04** | `main_window.py` | 3383–3385 | `background_requested` lambda never disconnected — may fire on deleted dialog |
| **LEAK-06** | `main_window.py` | 3069–3127 | `playbackStateChanged` connections accumulate across audio background/restore cycles |
| **N-01** | `navigation_history.py` | 26–27 | `_selection_cache`/`_cursor_cache` unbounded dicts — RAM grows forever with unique dirs |
| **stream-23** | `stream_copy_worker.py` | 41–48 | Partial dest file not deleted on cancel (VFS copy) |
| **stream-24** | `stream_copy_worker.py` | 285–289 | Partial dest file not deleted on copy error (VFS copy) |
| **SMB-3** | `samba_mounter.py` | 127–165 | Failed unmount leaves `_connected=True` |
| **F-01** | `fs_model.py` | 1785–1843 | Loader token race between directory threads and main thread |
| **FTP-6** | `ftp_vfs.py` | 68 | NOOP keepalive has no timeout — can block minutes on half-open TCP |
| **SFTP-4** | `sftp_vfs.py` | 152–179 | `sftp.get()`/`put()` block indefinitely on stalled mid-transfer |
| **WD-3** | `webdav_vfs.py` | 196–210 | `download_sync`/`upload_sync` have no timeout |

---

## Category 3: Logic Bugs, Edge Cases & Crashes

These cause incorrect behavior in specific inputs or states — crashes, wrong results, or UI errors.

| ID | File | Line(s) | Title |
|----|------|---------|-------|
| **BUG-03** | `main_window.py` | 1450–1462 | Mark/Unmark lambdas crash on `None` model |
| **BUG-07** | `main_window.py` | 3661–3664 | Unguarded `current_model()` in `_on_operation_finished` |
| **BUG-11** | `main_window.py` | 2804–2821 | Panel sort commands crash on `None` model |
| **EDGE-01** | `main_window.py` | 3284 | `_opposite_panel()` unguarded in copy/move — crashes if `None` |
| **EDGE-02** | `main_window.py` | 3808 | Same in `_create_link` |
| **EDGE-03** | `main_window.py` | 2773 | `cmd_Exchange` unguarded model access |
| **EDGE-04** | `main_window.py` | 4369 | `os.path.join/isfile` used on `vfs://` paths |
| **EDGE-05** | `file_panel.py` | 1683 | Tab close: `shutdown()` called before widget removal — stale model callbacks |
| **D-02** | `differ.py` | 122 | `identical` flag wrong when line filter (blank/case ignore) active |
| **D-03** | `differ.py` | 130–145 | Bare `except Exception` in `_read_lines` swallows all read errors |
| **D-04** | `differ.py` | 90–92 | `SequenceMatcher` is O(N²) and called synchronously — freezes UI on large files |
| **F-07** | `fs_model.py` | 2121, 2129 | `dataChanged` emitted with `index(-1, 0)` on empty entry list — undefined Qt behavior |
| **file_ops-10** | `file_ops.py` | 276–293 | Symlink move removes source before confirming dest is valid |
| **stream-28** | `stream_copy_worker.py` | 170–176 | `auto_rename` returns original path even when rename failed — may silently overwrite |
| **stream-25** | `stream_copy_worker.py` | 105–122 | VFS dir listing cache uses wrong normalization — wrong existence checks |
| **FTP-4** | `ftp_vfs.py` | 355–371 | No null-check on `self._ftp` before direct calls — `AttributeError` crash in race |
| **FTP-7** | `ftp_vfs.py` | 126–138 | Loop continues after reconnect failure → `AttributeError` on `None._ftp` |
| **BUG-04** | `main_window.py` | 2028 | f-string inside `tr()` in error message |
| **BUG-08** | `main_window.py` | 4151 | Empty comment still writes (creates empty file) |
| **file_ops-01** | `file_ops.py` | 65–99 | Duplicate `__init__` block — first assignment overwritten |
| **file_ops-06** | `file_ops.py` | 534–536 | Skipped files counted as copies in progress |
| **verify-33** | `verify_worker.py` | 100–103 | Missing dest file silently skipped — verify passes incorrectly |
| **SMB-2** | `samba_mounter.py` | 35–52 | Substring hostname match could attach to wrong SMB mount |
| **SMB-6** | `samba_mounter.py` | 192–280 | Methods don't check `is_connected` before operating on stale mount |
| **R-02** | `cmd_registry.py` | 83–85 | Shortcut normalization inconsistent with `HotkeyManager` |
| **H-02** | `hotkeys.py` | 125–126 | Hotkey load error goes to `print`, not logger — silently lost in packaged app |
| **H-03** | `hotkeys.py` | 138–139 | `save_user_hotkeys` not atomic — corrupts on crash mid-write |
| **C-07** | `config.py` | 301 | Default log path uses typo env var `ATMCMDER_CONFIG_PATH` |
| **BN-1** | `base_network.py` | 33–84 | Passwords stored in mutable `VFSURL` dataclass — risk of accidental logging |
| **E-05** | `elevation.py` | 215–218 | Batch file deleted before elevated process reads it (Windows) |

---

## Category 4: i18n, Performance & Architecture

Lower urgency but important for correctness and maintainability.

| ID | File | Title |
|----|------|-------|
| **Many** | `file_ops.py`, `network_transfer.py`, `verify_worker.py`, `stream_copy_worker.py`, `ftp_vfs.py`, `webdav_vfs.py`, `elevation.py` | 30+ unwrapped user-visible strings (`"Cancelled"`, `"Copied N items"`, `"Wiped N items"`, progress messages, error messages) |
| **I18N-01** | `main_window.py` | Dir calc result message not translated |
| **I18N-04** | `main_window.py` | Emoji embedded in `tr()` string |
| **I18N-06** | `file_panel.py` | Quick-search mode labels `"FILTER"`/`"SEARCH"` not translated |
| **sync_dlg** | `ui/sync_dirs_dlg.py` | 7 progress/log f-strings shown to user, all untranslated |
| **page_fav** | `ui/options/page_favorite_tabs.py` | `tr(f"...")` pattern |
| **F-06** | `fs_model.py` | `"<DIR>"` and `"⏳..."` not in `tr()` |
| **N-02** | `navigation_history.py` | `list.pop(0)` is O(N); `deque` already imported |
| **N-03** | `navigation_history.py` | `_touch_recent` O(N) list ops per navigation |
| **EX-1** | `exceptions.py` | `VFSError` hierarchy completely unused — all drivers use string-based errors |
| **base-17** | `base_transfer_worker.py` | Duplicate state fields `_files_total`/`_total_files` |
| **BN-2** | `base_network.py` | `_retry()` dead code — never used by any driver |
| **C-04** | `config.py` | Corrupt config silently replaced with no UI notification |
| **C-08** | `config.py` | ZIP import overwrites live config without pre-validation |
| **STRUCT-03** | `main_window.py` | `dir(self)` picks up Qt inherited methods in cmd registration |

---

## Proposed Execution Plan

**Phase 1** (Cat 1 — Critical, ~1 session): Fix the 16 critical bugs — debug log, shell injection, data loss, race conditions that can cause crashes or silent data corruption.

**Phase 2** (Cat 2 — Concurrency, ~1 session): Fix mutex/lock issues, QThread races, memory leaks, and VFS timeout hangers.

**Phase 3** (Cat 3 — Logic Bugs, ~2 sessions): Fix all the `None` guards, incorrect logic, edge case crashes, and incorrect file operation behaviors.

**Phase 4** (Cat 4 — i18n + Architecture, ~1 session): Sweep all untranslated strings, fix performance issues, and unify duplicated patterns.

---

**Questions for you before we proceed:**

1. **Scope**: Do you want all 4 categories fixed, or focus on specific ones?
2. **Priority**: Should security issues in `elevation.py` (shell injection risk) be addressed before the debug log removal in `base_transfer_worker.py`, or treat them both as equal Category 1?
3. **VFS exception architecture (EX-1)**: The `VFSError` hierarchy is currently dead code. Converting all drivers from string-based errors to proper exceptions is a large refactor. Should we include this in scope now or defer it?

Once you confirm scope, I'll invoke the `writing-plans` skill to create the full implementation plan.
