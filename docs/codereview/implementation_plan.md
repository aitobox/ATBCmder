# Codebase Audit — Implementation Plan (2026-11-06)

Mode B (full audit), read-only Phase 1. Four parallel domain audits:
file ops/concurrency, fs model/panel, VFS/security, UI/config/i18n.
Items marked ✅ were re-verified by reading the code; others are reported by the
sub-audit as "confirmed by reading" unless marked *(plausible)*.

Baseline tests: see bottom.

> [!IMPORTANT]
> Category 1 contains several **silent data-loss** paths in copy/move/delete and
> **remote-code-execution** paths (shell injection, unverified updater over
> disabled TLS). These should land before anything else.

---

## Category 1 — Critical bugs, security, data integrity, i18n

### 1A. Data loss in file operations
| # | Location | Problem | Proposed fix |
|---|----------|---------|--------------|
| 1 ✅ | `core/stream_copy_worker.py:507-546` | Directory **move** deletes the whole source tree even when files were skipped (skips don't count as errors). | Track `_skipped` count; only `rm(recursive)` when nothing was skipped, else delete only successfully copied files. |
| 2 | `core/stream_copy_worker.py:299-303,546` | Moving a dir onto itself (same-target) → every file "skipped" → source rm'd. | Reject same-target dir move up front (match local `file_ops` guard). |
| 3 ✅ | `core/file_ops.py:170-177,563` | Dir conflict OVERWRITE does `rmtree(dest)`; guard misses *source inside dest* and case-only renames on APFS → source wiped. | Extend guard: refuse if `src` is inside `dest` or `samefile(src,dest)`; compare via `os.path.samefile`/`normcase`. |
| 4 | `core/file_ops.py:512-516` | Copying a symlink deletes an existing real directory at dest with no prompt. | Route through `_resolve_conflict` before unlink/rmtree. |
| 5 | `core/file_ops.py:530-557` | Follow-symlinks branch bypasses conflict handling; moving a dir-symlink moves the *link target's* contents. | Apply conflict resolution; on move, never delete link target — remove only the link. |
| 6 | `core/file_ops.py:258-263` | AUTO_RENAME_TARGET: failed rename of existing file is ignored, then file is overwritten. | On `OSError`, record error and skip. |
| 7 ✅ | `core/file_ops.py:992-1029` | "Move to trash" **permanently deletes** if no trash backend/send2trash is importable. | Treat missing backend as "trash unavailable" → prompt user. |
| 8 | `core/file_ops.py:429,672`; `stream_copy_worker.py:170` | Overwrite truncates dest before copying; failure loses original (partial file not removed). | Write to temp in dest dir + `os.replace`. |
| 9 | `core/operation_log.py:133-144` | Log pruning deletes any `*_YYYY-MM-DD.<ext>` in the log dir (user files). | Restrict glob to this log's basename prefix. |
| 10 | `core/file_ops.py:1251-1275` | VFS rename doesn't check target exists → silent remote overwrite. | Check existence; return `FileOpResult(False, ...)`. |
| 11 | `vfs/network_transfer.py:~504,713` | VFS overwrite deletes dest before download; failure loses it. | Download to temp name, then replace. |
| 12 | `vfs/vfs_manager.py:424-428` | `open(path,"a")` on Drive/Dropbox replaces remote file with only appended bytes. | Download existing content first or raise `NotImplementedError`. |
| 13 | `core/file_ops.py:1137-1180` | Wipe swallows errors and reports "Wiped" after plain unlink; no cancel in multi-pass. | Propagate failure; check cancel per chunk. |

### 1B. Wrong-file selection (can cause delete/copy of unselected files)
| # | Location | Problem | Fix |
|---|----------|---------|-----|
| 14 ✅ | `core/fs_model.py:1403-1408` | `sort()` doesn't remap `_selected` (row ints) / `_active_row` → after header click, F8 deletes different files. | Capture selected entries by path before sort, rebuild row set after; `changePersistentIndexList`. |
| 15 | `core/fs_model.py:2074` | Quick filter keeps old row numbers in `_selected`. | Same: key selection by path. |
| 16 | `core/fs_model.py:1494-1524` + `ui/file_panel.py:3150` | Failed load leaves old listing under the new path (F7 etc. act in wrong dir). | On load error, clear entries or revert `_path`/history. |
| 17 | `core/fs_model.py:1619-1639` | History back/forward moves cursor before target validated; dead path corrupts history. | Move history only on successful load. |

### 1C. Security
| # | Location | Problem | Fix |
|---|----------|---------|-----|
| 18 ✅ | `ui/main_window.py:3653` + `core/file_associations.py:34-58` | **Shell injection**: filenames substituted into `shell=True` command with naive quoting (`` `id` ``, `$()`, `"`). | `shlex.quote` every substituted value (strip user-supplied surrounding quotes), or tokenize with `shlex.split` and run without shell. |
| 19 ✅ | `core/upgrade_manager.py:89-91,222-224` | Updater disables TLS verification and installs DMG without hash/signature check. | Remove `CERT_NONE`; verify SHA-256 from manifest and `codesign --verify`/`spctl` before install. |
| 20 | `core/upgrade_manager.py:116-124` | Server-controlled filename joined into path (traversal). | `os.path.basename` + anchored regex. |
| 21 ✅ | `vfs/vfs_manager.py:774-797` | SFTP via fsspec uses `AutoAddPolicy`; TOFU fix looks for `fs.ssh` (attr is `client`) and swallows errors → MITM. | Connect via own paramiko client with TOFU policy, or pass `known_hosts` and fix attribute; fail closed. |
| 22 | `vfs/network_transfer.py:485,559,698`; `vfs/gdrive_vfs.py:360` | Remote names (Drive allows `/`) joined into local paths → write outside dest. | Sanitize name (reject separators, `..`), verify `commonpath`. |
| 23 | `core/external_app_finder.py:393` | Windows `cmd /c assoc <ext>` injection via `&`. | Validate ext `^\.[\w-]+$`, or read registry via `winreg`. |
| 24 | `vfs/connection_manager.py:191-218`; `vfs/cloud_auth.py:224-256` | Keyring read failure → cache `{}` → next save **erases all stored passwords/tokens**. | Mark cache "unloaded" on read failure and refuse to write the blob. |
| 25 | `core/credential_backup.py:59-65` | Plaintext credential export when no password; attacker-controlled PBKDF2 iterations on import (DoS). | Require password (or explicit warning); clamp iterations. |
| 26 | `core/llm_config.py:20-38` | LLM API keys stored in plaintext XML. | Move to keyring (as VFS passwords). |
| 27 | `vfs/cloud_auth.py:179-185` | Reflected unescaped `error` param in OAuth callback page; no PKCE. | `html.escape`; add PKCE. |

### 1D. Crashes / config integrity
| # | Location | Problem | Fix |
|---|----------|---------|-----|
| 28 ✅ | `core/config.py:575` | Non-numeric `attr_poll_interval` → `TypeError` in `Config.__new__` → **crash every launch**; half-initialized singleton. | Coerce with try/except; reset singleton on load failure. |
| 29 ✅ | `core/differ.py:81-111` | 8 KB sample cut mid-UTF-8 char → gb18030 detected → diff viewer saves file re-encoded. | Decode with `errors` tolerance at the tail (incremental decoder, `final=False`). |
| 30 | `ui/diff_viewer.py:984` | Non-atomic save; encode error after truncation empties file. | Reuse the editor's temp+fsync+replace helper. |
| 31 | `core/hotkeys.py:157,200` | Corrupt hotkey file → next save wipes all custom bindings. | Back up corrupt file and refuse overwrite (mirror config.py:551). |
| 32 *(plausible)* | `core/config.py:557-560` | Legacy `hotkeys` block deleted without migration. | Migrate into hotkeys XML before deleting. |
| 33 | `core/config.py:690-705` | ZIP import restores creds before validating, copies unparsed XML over live config. | Validate all XML first, then apply. |
| 34 | `core/file_associations.py:212` | Non-atomic XML write. | Use `Config.write_xml`-style atomic write. |
| 35 | `ui/image_editor.py:2161-2190` | Overwrite without confirm/atomic save, no error on fail; i18n unsubscribed before Cancel. | Confirm, atomic save, show error; unsubscribe only after accept. |

### 1E. i18n
| # | Location | Problem | Fix |
|---|----------|---------|-----|
| 36 | `ui/diff_viewer.py`, `external_app_dialog.py`, `permission_onboarding.py`, `pdf_properties_dialog.py`, `upgrade_dialog.py`, parts of `sync_dirs_dlg.py` | No `retranslate_ui`. | Add `retranslate_ui` + i18n subscription. |
| 37 | 247 sites `tr("...%s...") % x` | Translation dropping `%s` → `TypeError` (e.g. editor `closeEvent`). | Convert to `safe_tr`, starting with close/error paths. |
| 38 | `ui/sync_dirs_dlg.py:873-1110`; `core/differ.py:165,177` | User-visible f-string errors not translated. | Wrap in `tr()` + add translations. |

---

## Category 2 — Concurrency, threading, resource leaks
| # | Location | Problem | Fix |
|---|----------|---------|-----|
| 39 ✅ | `core/transfer_queue.py:187-196` | Queue never connects `dir_conflict_detected`; default ASK → **queue hangs forever**. | Connect like `conflict_detected` (fallback "skip"/"merge"). |
| 40 | `core/transfer_queue.py:114-174` | Cancel between `_current=task` and `task.worker=worker` is lost. | Store a cancel flag on task; check after worker creation. |
| 41 *(plausible)* | `core/file_ops.py:42` + `ui/main_window.py:5245` | Custom `finished` signal shadows `QThread.finished`; `deleteLater` may run before `run()` returns → "QThread destroyed while running". | Rename to `op_finished`; delete on native `QThread.finished`. |
| 42 | `core/stream_copy_worker.py:463-563` + `main_window.py:4915` | Failure emits both signals → error dialog shown twice. | Connect one signal only. |
| 43 *(plausible)* | `core/transfer_dispatcher.py:113-152` | `stderr=PIPE` read only after stdout → deadlock on large stderr. | Merge stderr or read in thread. |
| 44 *(plausible)* | `deep/dir_size_calc.py:63-108` | Running workers not stoppable; results keyed by row land on wrong row after reload. | Cancel flag + generation id / key by path. |
| 45 | `core/fs_model.py:892-942` | Tag loader `wait(500)` on GUI thread; stale loader merges tags into fresh cache. | Generation token; no blocking wait. |
| 46 | `core/fs_model.py:349-405` | `_scan_flat` cancel leaves scandir iterators open. | `with os.scandir(...)`. |
| 47 | `core/elevation.py:77-89,225-234` | Windows `ShellExecuteW` reports success before work runs; `sys.executable -c` breaks frozen builds; macOS timeout misreported. | `ShellExecuteExW` + wait on handle; frozen-aware launcher. |
| 48 | `core/file_ops.py:530` *(plausible)* | No cycle detection with follow-links → RecursionError. | Track visited `(st_dev, st_ino)`. |

## Category 3 — Performance
| # | Location | Problem | Fix |
|---|----------|---------|-----|
| 49 | `core/fs_model.py:1095 vs 1116` | Attr poll compares `-1` dir size with `st_size` → full rescan every 30 s, on GUI thread. | Compare consistently (lstat, skip dir size); move scan off GUI thread. |
| 50 | `core/thumbnail_manager.py:126-155` via `fs_model.py:2855` | Thumbnails decoded synchronously in `data()`; failures not cached. | Use `request_async`; negative cache. |
| 51 | `core/fs_model.py:2193-2205` | Flat-view soft cap → stuck in loading forever (also a bug). | Emit last batch + `loaded` on cap. |
| 52 | `ui/breadcrumb_bar.py:620-650` | Per-subfolder scandir + icon lookups on GUI thread. | Lazy/async population. |
| 53 | `core/fs_model.py:2828-2836` | Per-path icon cache thrash. | Separate caches; cache by type. |
| 54 | `ui/file_panel.py:371-385` | Auto-fit samples 2000×8 cells on every reset (each filter keystroke). | Debounce; sample fewer rows; skip on filter. |
| 55 | `ui/main_window.py:4251` | Double sort. | Drop explicit `model.sort()`. |
| 56 | `ui/main_window.py:3862` | VFS connect on UI thread before worker. | Move into worker. |
| 57 | `core/tree_model.py` | Sync `fetchMore`, uncached icons. | Async fetch, icon cache. |

## Category 4 — Architecture / smells / minor correctness
- `core/fs_model.py:2345` `updated_files_position` dead (old mtimes built after replacement).
- `core/fs_model.py:2320-2370` refresh fast path reorders without layoutChanged.
- `core/fs_model.py:1995-2001` flat view `_is_navigation` reset → empty panel until scan ends.
- `core/fs_model.py:1592-1604` `vfs:///a/b.zip` without trailing slash → parent navigates to CWD.
- `core/fs_model.py:2548` case-sensitive sort ineffective (pinyin key lowercased); no locale collation.
- `core/fs_model.py:1232` `rowCount` ignores parent; `set_thumbnail_mode` emits invalid indexes.
- `core/cmd_registry.py:195` 13 menu commands (`cm_RenameTab`, `cm_OpenDirInNewTab`, …) not registered → unusable from toolbar/command line; unknown commands fail silently.
- `core/i18n.py:390` `except TypeError: cb()` masks real errors.
- `ui/upgrade_dialog.py:262` + `upgrade_manager.py:315` install failure reported as success; `rm -rf` app before copy; UI-thread `cp -R`; no Content-Length check (overlaps 19).
- Temp files from VFS "open with" never cleaned on success (`main_window.py:3640`).
- `license_service.py:153` `ATB_LICENSE_MOCK` honored in production builds.
- Monoliths: `ui/main_window.py` (9.3k lines), `ui/sync_dirs_dlg.py` (4.2k), `ui/file_panel.py` (3.5k), `core/fs_model.py` (2.9k) — Divergent Change; split by responsibility once Cat 1-3 land.

---

## Proposed batch sequencing
1. **Batch 1a** — file-op data loss (1–13) + trash fallback. Tests: temp-dir fixtures per scenario.
2. **Batch 1b** — selection-by-path (14–17).
3. **Batch 1c** — security (18–27). 19/21 may need product decisions (signing key, known_hosts UX).
4. **Batch 1d/1e** — config/crash/atomic writes (28–35), then i18n (36–38).
5. **Batch 2** — concurrency (39–48).
6. **Batch 3** — performance (49–57).
7. **Batch 4** — smells; monolith splits as separate PRs.

Tests go in `tests/codereview/<YYYYMMDD_HHMMSS>/test_category<N>_fixes.py`; 100% pass gate per batch.

> [!WARNING]
> #19 (updater verification) requires a published checksum/signature source — needs a
> decision on where the SHA-256 or signing identity comes from. #18 changes how
> user-defined association commands are parsed; commands relying on shell features
> (pipes, `&&`) need a compatibility decision (quote-only vs. no-shell).

---

## Baseline tests (2026-11-06, offscreen)
3051 passed, 3 skipped, 2 failed — both pre-existing and offscreen/visibility related:
- `tests/test_options_system_status_capsule.py::test_main_window_set_status_widget_visible`
- `tests/test_paywall_dialog.py::test_main_window_toolbar_badge_position_and_click`
