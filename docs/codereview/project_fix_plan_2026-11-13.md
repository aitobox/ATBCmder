# Project Fix Plan — Second-Round Codebase Audit (2026-11-13)

Scope: `src/atbcmder` at `5907cbec` (310 Python files, ~109k lines). Phase 1 was
strictly read-only; no source file was changed. This plan follows on from the
first audit in [implementation_plan.md](implementation_plan.md) (2026-11-06),
whose items were largely fixed in the `[codereview-audit]` PRs #131–#175.

## How this audit was done (and its limits)

| Pass | Coverage |
|------|----------|
| Static analysis (`ruff` 0.17, rule sets F, E9, B, PLE, S, BLE, RUF, SIM, PERF) | All 310 files |
| Full test suite, offscreen | See [Baseline tests](#baseline-tests) |
| Re-verification of first-audit items | Spot checks: #7, #13, #18, #21, #43, license mock, archive extraction guards — all confirmed fixed |
| Diff review of the five features merged since the first audit (#192–#196) | Complete; no defects found |
| Manual reading | Delete/wipe workers, trash helper, transfer dispatcher, elevation, association launcher, archive drivers (guards only), Lua scripting, uninstall and disk-analyze panels, sqlite/markdown viewers, multi-rename preview, thumbnail cache, command registry |

> [!IMPORTANT]
> This was **not** a line-by-line read of all 109k lines. The four parallel
> domain audits the audit workflow calls for could not run: the configured
> sub-agent model (`gemini-3.1-flash-lite-free`) returns HTTP 404. Areas that
> got static analysis and tests only — no manual reading — are listed in
> [Not reviewed in depth](#not-reviewed-in-depth). Batch 0 below fixes that.
>
> **Update (Batch 0, #208):** the four domain audits ran on 2026-11-13 at
> `c8e5d178`. Their findings are in [Category 5](#category-5--batch-0-domain-audits-208).

Confidence labels: **Verified** = reproduced by running the code;
**Confirmed** = traced end-to-end by reading; **Plausible** = follows from the
code read but the trigger path was not fully traced.

---

## Category 1 — Critical bugs, security, data integrity, i18n

| # | Location | Problem | Confidence | Proposed fix |
|---|----------|---------|------------|--------------|
| 1 | `core/file_ops.py:1051-1064`, used at `:1118` | `_is_trash_unavailable_error` matches the keywords `trash`, `volume`, `support` against `str(exc)`, which includes the **file path**. Any trash failure (e.g. permission denied) on a file under `/Volumes/...` or `~/Library/Application Support/...` is reported as "no trash on this volume" and the user is offered **permanent deletion** instead of seeing the real error. | Verified | Classify by exception type/errno (`send2trash.TrashPermissionError`, `errno.ENOTSUP`/`EXDEV`, NSError code), never by substring of a message that embeds the path. |
| 2 | `platform/macos.py:158-181` (fallback when `send2trash` cannot be imported) | (a) `path.resolve()` follows symlinks, so trashing a **symlink trashes its target**. (b) The path is pasted unescaped into AppleScript: a file name containing `"` breaks out of the string literal (script injection). (c) Last resort `path.rename()` into `~/.Trash` fails across volumes and is also used on non-macOS callers. | Confirmed | Use `os.path.abspath` (no symlink resolution); pass the path as an `on run argv` argument as `platform/terminal.py` already does; restrict the `~/.Trash` fallback to same-volume macOS paths, otherwise raise. |
| 3 | `platform/macos.py:147-148` | `Path.exists()` is false for dangling symlinks, so a **broken symlink cannot be moved to trash** (`FileNotFoundError`). | Verified | Test `path.exists() or path.is_symlink()`. |
| 4 | `core/file_ops.py:1233-1260` (`wipe_path`) | No file-type check. Wiping a directory containing a FIFO blocks forever in `open(path, "wb")`; the cancel flag is never reached. Sockets/devices are opened for writing as well. | Verified (FIFO hang reproduced) | `lstat` first; for non-regular, non-directory entries just `os.unlink`. |
| 5 | `core/file_ops.py:471` (`_copy_file_chunked`), `:376-405` (`_scan_sources`) | Copy/move opens every non-directory source with `open(src, "rb")`; a FIFO blocks the worker and cannot be cancelled. No `S_ISREG`/`S_ISFIFO` handling exists in `file_ops.py` or `worker/io_engine.py`. | Plausible | Skip special files with a reported error (or recreate FIFOs with `os.mkfifo`), matching `sync_dirs_workers.py:1544`, which already checks `S_ISREG`. |
| 6 | `core/file_ops.py:1124-1129` + `:1147` | Items skipped because the user declined permanent deletion are not counted; the operation still ends with success and "Deleted N item(s)" using the **total**. | Confirmed | Track deleted/skipped counts; report "Deleted X, skipped Y" (via `safe_tr`, with translations). |
| 7 | `plugins/dsx/source_ast.py:46,50` | Error handlers reference undefined `path` (should be `filepath`) → `NameError` when content search meets a Python file with a syntax error; the exception escapes the generator. | Verified | Use `filepath`. |
| 8 | `ui/system_tools/uninstall_panel.py:707-727` | Sandboxed uninstall: after the app bundle is already in the Trash, a failure to *start* remnant cleanup reports the whole uninstall as failed. | Confirmed | Report partial success ("app moved to Trash, remnants not cleaned") and leave the remnants button enabled. |
| 9 | `scripting/lua_engine.py:54,85-101`, `scripting/sandbox.py` | Latent (engine not yet wired to the UI, `lupa` not installed): (a) the timeout only sets an `Event` nobody reads, so an infinite loop never stops; (b) the "sandbox" removes `os`/`io` but leaves lupa's `python` global (`python.eval`, builtins), `load`, `debug`, and `DC.RunCommand` (`shell=True`, `dc_api.py:124`). | Confirmed | Before wiring: `LuaRuntime(register_eval=False, register_builtins=False, attribute_filter=...)`, remove `load`/`loadstring`/`debug`, enforce the timeout with a `debug.sethook` instruction counter, run off the GUI thread, and gate `RunCommand` behind a user confirmation. |
| 10 | `ui/multi_rename.py:234` | `parse_slice` decides between `[N..]` and `[E..]` by `text == orig_name`. When the extension equals the name (`txt.txt`) or both are empty, extension range tags are parsed as name tags and left unexpanded. | Confirmed | Pass the tag prefix (`"N"`/`"E"`) explicitly instead of inferring it. |

i18n: the five catalogs sampled (zh_CN, zh_TW, ja, de, fr) have no empty
`msgstr`; the other 28 were not checked. `atbcmder.pot` (3565 entries) is behind the `.po`
files (3617–3715) and should be regenerated; `de` has 116 entries identical to
the English source that deserve a translator pass.

## Category 2 — Concurrency, threading, resource leaks

| # | Location | Problem | Confidence | Proposed fix |
|---|----------|---------|------------|--------------|
| 11 | `core/file_ops.py:1136-1137` | Permanent delete of a directory is one `shutil.rmtree` call: no cancellation and no progress inside a large tree. | Confirmed | Walk bottom-up with a cancel check per entry (as `wipe_path` does). |
| 12 | `ui/system_tools/disk_analyze_panel.py:810-815` | `send_to_trash` runs on the GUI thread; trashing a large folder on a network volume freezes the window. | Confirmed | Reuse `DeleteWorker` with the progress dialog. |
| 13 | `core/transfer_dispatcher.py:115` | `PYTHONPATH` is joined with a literal `:`; on Windows this corrupts the path and the transfer worker process fails to import `atbcmder`. | Confirmed (Windows only) | `os.pathsep`. |
| 14 | `ui/main_window.py:1732` | New-VFS-file editor creates its temp file in the system temp dir instead of the private `vfs_temp_dir()` used elsewhere (`:1862`), so it misses the stale-temp purge. | Confirmed | Pass `dir=vfs_temp_dir()`. |

## Category 3 — Performance

| # | Location | Problem | Confidence | Proposed fix |
|---|----------|---------|------------|--------------|
| 15 | `core/thumbnail_manager.py:31,47-52,277-280` | Disk thumbnail cache is never pruned: every `(path, mtime, size)` produces a new PNG and only the manual `clear_cache` deletes any. Grows without bound. | Confirmed | Size/age cap with LRU pruning at startup (off the GUI thread). |
| 16 | `ui/universal_viewer/sqlite_panel.py:373` | `SELECT count(*)` for every table runs synchronously when a database is opened; multi-GB databases freeze the viewer. | Confirmed | Count lazily on table selection or in a worker; show "…" until known. |
| 17 | `ui/universal_viewer/markdown_panel.py:441-470` | Whole file read, converted and laid out on the GUI thread with no size cap (the text panel has a 50 MB guard, this panel has none). | Confirmed | Size threshold → fall back to the text panel; convert in a worker. |

## Category 4 — Architecture, smells, hygiene

- **Duplicate definitions (later one silently wins):** `ui/main_window.py:1156` / `:2462` `cmd_ToggleBetweenPanels`; `:2495` / `:2816` `cmd_SetFileProperties`; `ui/editor/replace_bar.py:279` / `:299` `retranslate_ui`; repeated dict keys in `ui/options/page_hotkeys.py:64` / `:274`, `ui/utils.py:110` / `:120`, `platform/macos_color_tags.py:61,67`. Delete the dead copies.
- **Annotation-only undefined names (24 × F821):** `Any`, `QEvent`, `QShowEvent`, `QMediaPlayer`, `QWebEngine*` in `ui/main_window_{open,support,tool_panels,audio}.py`, `ui/thumbnail_view.py`, `ui/tutorial/tutorial_overlay.py`, `ui/universal_viewer/{code_viewer,media_panel,epub_panel}.py`. Harmless at runtime because of `from __future__ import annotations`, but `typing.get_type_hints()` and type checkers fail. Add the imports (under `TYPE_CHECKING` where the dependency is optional).
- **No lint gate:** CI (`.github/workflows/test.yml`) runs pytest only; `pyproject.toml` has no ruff config. Current debt: 285 unused imports, 16 unused variables, 546 blind `except Exception`, 229 `try/except/pass`. Add ruff with `F`, `E9`, `B` to CI first (would have caught #7 and the duplicates), then ratchet.
- **Silent exception swallowing:** the 229 `except …: pass` blocks hide failures. Triage by module, starting with `core/` and `vfs/`: log at `debug` at minimum.
- **Late-binding closures (B023):** `core/stream_copy_worker.py:588`, `ui/archive_dlg.py:304`, `ui/multi_rename.py:234` — currently called within the same iteration, so not a live bug; bind via default args to keep them safe.
- **Speculative generality:** `scripting/` is exported and smoke-tested but has no UI entry point (`cm_ScriptManager` is a stub); `ScriptManager.scripts_dir` creates an unused `Config()` and bypasses `config_directory()`. Either wire it (after #9) or mark it experimental.
- **Stale agent docs:** `AGENTS.md` still lists network VFS, elevation, file diff, hotkey/toolbar editors, i18n, thumbnails, etc. as "not implemented" and says "33 test files"; all exist and there are 365 test entries. Update the Port Status section so agents stop re-planning finished work.
- **Command backlog:** 294 of 465 registered `cm_*` names have no `cmd_*` handler (stubs; the UI already flags stubs at `ui/main_window.py:1107`). Track under existing task 04, not as a defect.

---

## Category 5 — Batch 0 domain audits (#208)

Run on 2026-11-13 at `c8e5d178`. The four read-only domain audits ran as Claude Code
sub-agents. The default sub-agent model still comes from `CLAUDE_CODE_SUBAGENT_MODEL=gemini-3.1-flash-lite-free`
in the user-level `~/.claude/settings.json`, which is outside this repository. That model
still returns HTTP 404 (the first launch of all four audits failed with `model_not_found`),
so each audit was relaunched with an explicit per-call `model: opus` override. To make the
fix permanent, remove that key or point it at an available model.
"Confirmed (lead)" marks items whose code the lead re-read after the audits. The other
Confirmed and Plausible labels come from the sub-agents' own reading. Among the high-severity
items, 19, 23, 35 and 49 were not re-read by the lead, so re-check them before fixing.
"Verified" items were reproduced by running code. Confidence uses the labels defined above.
The **Issue** column lists the follow-up issue that owns each item.

### 5a — File operations and concurrency

| # | Location | Problem | Confidence | Issue |
|---|----------|---------|------------|-------|
| 18 | `vfs/network_transfer.py:196-226` (callers 370, 444, 517, 703, 766, 824); `worker/io_engine.py:225-240`; `core/stream_copy_worker.py:478-486` | `OverwriteDialog` can answer `rename:<name>`, `rename_copied` or `auto_rename`. The network worker only checks `cancel`/`skip`; io_engine and stream_copy fall through to `return True, dest` on `rename:<name>`. **The user picks Rename and the existing file is overwritten.** | Confirmed (lead) | #226 |
| 19 | `vfs/network_transfer.py:196-235` | The network worker ignores `options.conflict_file`. With `confirm_overwrite=False` and SKIP/RENAME/OVERWRITE_OLDER chosen, uploads and downloads silently overwrite. | Confirmed | #226 |
| 20 | `worker/io_engine.py:230-236` | `auto_rename`: if `os.rename` of the existing target fails, the error is swallowed and the target is overwritten. | Confirmed (lead) | #226 |
| 21 | `core/stream_copy_worker.py:392-398` | `_safe_exists` caches an empty listing when `fs.ls` raises, so an existing target is overwritten without a prompt. | Plausible | #226 |
| 22 | `core/stream_copy_worker.py:216-234`, `352-353` | Overwriting a non-local target writes in place with `"wb"`. A failed copy leaves the original truncated, and it is deliberately kept as the target. | Confirmed | #226 |
| 23 | `vfs/network_transfer.py:674-743` | Local→VFS recursion uses `os.path.isdir` (follows symlinks). Moving a folder containing `L -> ~/Documents` uploads Documents and **unlinks the files there**. A link to an ancestor recurses until `RecursionError`. | Confirmed | #227 |
| 24 | `vfs/network_transfer.py:523-525`, `712-714`, `771-776`, `830-832` | A file-overwrite answer on a directory target `rmtree`s / recursively deletes it. Same-backend move deletes the target *before* `rename`; a failed rename loses it. | Confirmed | #227 |
| 25 | `core/elevated_helper.py:112-115` | `copy --overwrite FILE DIR` reaches `_remove(target)` → `shutil.rmtree` as root. | Plausible | #227 |
| 26 | `core/stream_copy_worker.py:635`, `697-699` | fsspec `walk()` defaults to `on_error="omit"`: unreadable subtrees are dropped, the copy reports success, and a move then `rm -r`s the source. | Confirmed | #228 |
| 27 | `core/stream_copy_worker.py:649-680`, `218` | fsspec types FIFOs and sockets as `"other"` and returns them in `files`, so packing a folder with a FIFO blocks forever in `open()`. File symlinks are copied as content. | Confirmed | #228 |
| 28 | `ui/sync_dirs_workers.py:437` | Compare-by-content `open()`s FIFOs on both sides; the compare thread hangs and Stop has no effect. | Confirmed | #228 |
| 29 | `worker/process_main.py:37-52` | If the GUI dies while a prompt is pending, stdin EOF never sets `cancelled`; the child process spins forever. | Confirmed | #228 |

### 5b — VFS and security

| # | Location | Problem | Confidence | Issue |
|---|----------|---------|------------|-------|
| 30 | `vfs/sftp_vfs.py:365`, `vfs/network_transfer.py:654-668`, `712-714`, `830-832` | `SFTPVFS.stat` uses `sftp.stat` (follows links). Overwriting a remote symlink-to-directory runs `_remove_vfs_recursive` on **the link target's contents**. | Confirmed (lead) | #227 |
| 31 | `vfs/dropbox_vfs.py:468`, `vfs/gdrive_vfs.py:601`; called from `network_transfer.py:509`, `816` | Cloud `rmdir` is `remove()` (recursive). A move with any skipped/failed child deletes the whole source folder, including uncopied files. | Confirmed (lead) | #227 |
| 32 | `vfs/webdav_vfs.py:362-366` | `rmdir`'s emptiness check uses `listdir`, which returns `[]` on any error, so a transient failure leads to a recursive DELETE. | Plausible | #227 |
| 33 | `vfs/network_transfer.py:482-506`, `790-814` | SFTP symlink loops (`loop -> .`, link to `/`) recurse unbounded. | Confirmed | #227 |
| 34 | `vfs/ftp_vfs.py:93-97` | `ftps://` with `verify_ssl=True` calls `FTP_TLS()` with no context; Python then uses an unverified context. **Any MITM certificate is accepted and the password is sent.** | Verified (`verify_mode=0`, `check_hostname=False`) | #229 |
| 35 | `vfs/vfs_manager.py:654-672`, `802` | Panel browsing of `ftps://` via fsspec `FTPFileSystem(tls=True)` never calls `prot_p()` (data in cleartext), does not verify certificates, and drops `verify_ssl`. | Confirmed | #229 |
| 36 | `vfs/vfs_manager.py:1003-1025` | Saved-password lookup ignores the port, and user-less URLs match any user, so a password is sent to a different service or account. | Confirmed | #229 |
| 37 | `vfs/sftp_vfs.py:95-104` | Concurrent unknown-host-key prompts share one `self.decision`; a rejected key can be accepted. | Plausible | #229 |
| 38 | `vfs/sftp_vfs.py:179-180` | `known_hosts` append does not add a missing trailing newline, which corrupts two entries. | Plausible | #229 |
| 39 | `vfs/samba_mounter.py:141`, `165-170` | If the server is unreachable, `ismount()` is False and `rmtree` runs on a still-mounted share. | Plausible | #234 |
| 40 | `core/llm_config.py:173-190`; `core/config.py:686-688` | When the keyring is unavailable, API keys fall back silently to plaintext `atbllm.xml`, which ships in the config ZIP export without the credentials prompt. | Confirmed | #234 |
| 41 | `core/license_service.py:115-120`, `205-208` | A missing or failing license dylib falls back to `TRIAL_ACTIVE` with 90 days on every launch. | Confirmed | #234 |

### 5c — File model and panels

| # | Location | Problem | Confidence | Issue |
|---|----------|---------|------------|-------|
| 42 | `core/fs_model.py:757-761`; `ui/main_window_file_commands.py:68-72` | Rename builds the target from the panel path, not `dirname(entry.path)`. In flat view, renaming `sub/dir/a.txt` **moves it to the flat-view root**; in search tabs it fails with `search://…`. | Confirmed (lead) | #230 |
| 43 | `core/fs_model.py:842`, `1121-1133`, `1751-1754` | A refresh during a pending navigation cancels the loader and applies the old directory's cursor to the new one. | Confirmed | #230 |
| 44 | `ui/main_window_file_ops.py:376-396` | Post-move selection clearing uses a string prefix: `/` matches everything, and `/foo` matches `/foobar`. | Confirmed | #230 |
| 45 | `core/vfs_table_model.py:216-221` | VFS table sort emits `layoutChanged` without remapping persistent indexes, so F5/F8 act on the wrong entry. | Confirmed | #230 |
| 46 | `ui/main_window_config_commands.py:355-356` | A stale `_pending_focus_name` is left behind when a locked tab vetoes the navigation. | Plausible | #230 |
| 47 | `ui/main_window.py:2464-2476` | `cmd_CopyNoAsk` has no `search://` destination guard. | Plausible | #230 |
| 48 | `core/search_backends.py:170-186`; `ui/search_dlg.py:332`, `356-379` | The Deep Scan content loop never checks `_cancelled`. Stop times out, Start replaces the running parentless QThread, and the app aborts ("Destroyed while thread is still running"). | Confirmed (lead) | #231 |
| 49 | `ui/file_table_view.py:772`, `850` → `core/fs_model.py:2346-2355`; `ui/main_window_file_commands.py:241-245` | Space on a folder runs `calc_dir_size` on the GUI thread (freezes on `~` or a network mount); `cmd_CalculateSpace` walks the tree twice. | Confirmed | #231 |
| 50 | `ui/archive_dlg.py:819-887`, `960-972` | Stop re-enables Start while the worker still runs; restarting replaces the running QThread and crashes the app. | Confirmed | #231 |
| 51 | `ui/archive_dlg.py:616`, `761`, `775-781` | The preview worker is unparented and never stopped on browse or close. | Plausible | #231 |
| 52 | `ui/main_window.py:2606-2614`, `3022-3172` | `closeEvent` never stops running search dialogs; dialogs lack `WA_DeleteOnClose`, so the list grows. | Plausible | #231 |
| 53 | `core/fs_model.py:1126-1130` via `ui/main_window_file_ops.py:357-386` | After every file operation, search tabs run `os.path.exists` per result on the GUI thread. | Plausible | #231 |

### 5d — Secondary UI and i18n

| # | Location | Problem | Confidence | Issue |
|---|----------|---------|------------|-------|
| 54 | `ui/editor/window.py:505-511` | The editor decodes with `errors="replace"` (detection samples only 64 KB). Bad bytes become U+FFFD, and Ctrl+S **writes the corruption over the original**. | Confirmed (lead) | #232 |
| 55 | `ui/editor/status_bar.py:267-270` → `window.py:127-131`, `564`, `688-697` | "Reopen with" updates the encoding before the discard prompt. Answering No leaves the new codec active, so the next save re-encodes the file; "Auto-detect" breaks saving. | Confirmed (lead) | #232 |
| 56 | `core/differ.py:194-199`; `ui/diff_viewer.py:217`, `1015-1019` | Saving in the diff viewer drops the final newline and converts CR or mixed EOLs to LF. | Confirmed | #232 |
| 57 | `ui/editor/window.py:58-72`, `565` | Read uses `cp932`/`cp949`, save uses `shift_jis`/`euc_kr`, so files containing ～ or ① cannot be saved. | Confirmed | #232 |
| 58 | `ui/editor/window.py:486-518` | No size cap: F4 on a multi-GB file loads it on the GUI thread. | Confirmed | #232 |
| 59 | `ui/editor/window.py:1196-1202` | Changing EOL or "Save with Encoding" on a clean buffer does not set dirty, so the conversion is lost on close. | Confirmed | #232 |
| 60 | `ui/main_window_config_commands.py:28-82`; `ui/main_window_navigation.py:81-89` | Options opened through `cm_ConfigHotKeys`, `ConfigFolderTabs` and similar save on OK but never call `_apply_options_changes()`, so changes take effect only after a restart. | Confirmed | #233 |
| 61 | `ui/options/page_packer.py:146-154`; `ui/options/page_hotlist.py:236-246` | Packer executable paths, "Encrypt header", and six hotlist options are saved but never read: the controls do nothing. | Confirmed | #233 |
| 62 | `ui/options/page_favorite_tabs.py:30`, `127-154` | "Add..." is a no-op (wrong `window()`), drag reorder never marks dirty, and Rename/Delete write immediately, so Cancel cannot undo them. | Confirmed | #233 |
| 63 | `ui/universal_viewer/spreadsheet_panel.py:341-349` | A UTF-8 CSV whose 16 KB sample cuts a multibyte char falls back to gb18030/latin1 and displays as mojibake. | Confirmed | #234 |
| 64 | `ui/image_editor.py:1983` | Overwriting a JPEG re-encodes at Qt's default quality (75) and drops EXIF/GPS/ICC metadata. | Confirmed | #234 |
| 65 | `ui/universal_viewer/document_panel.py:607` | `textutil` runs on the GUI thread with no timeout. | Plausible | #234 |

i18n: no untranslated user-visible strings were reported in the audited UI modules. This
was a grep-level check only; it was not a string-by-string review.

### Batch 5 sequencing

| Batch | Issue | Items | Priority |
|-------|-------|-------|----------|
| 5-A (#226) | Transfer conflict answers honoured in all engines | 18–22 | high |
| 5-B (#227) | Recursive delete must not follow symlinks or delete uncopied data | 23–25, 30–33 | high |
| 5-C (#228) | Special files and silently omitted subtrees in stream copy / sync | 26–29 | medium |
| 5-D (#229) | FTPS certificate verification and credential matching | 34–38 | high |
| 5-E (#230) | Panel rename target and model/selection correctness | 42–47 | high |
| 5-F (#231) | Cancellable search/size workers and QThread lifetime | 48–53 | medium |
| 5-G (#232) | Editor and diff viewer must not corrupt files on save | 54–59 | high |
| 5-H (#233) | Options pages that do not apply or persist | 60–62 | medium |
| 5-I (#234) | Smaller robustness items (SMB unmount, plaintext API keys, licence fallback, CSV sniff, JPEG quality, textutil timeout) | 39–41, 63–65 | low |

---

## Proposed batch sequencing

| Batch | Items | Tests (`tests/codereview/<timestamp>/`) |
|-------|-------|------|
| **0** | Fix the sub-agent model setting, then run the four domain audits over [Not reviewed in depth](#not-reviewed-in-depth); append findings here. | — |
| **1a — delete/trash safety** | #1, #2, #3, #6, #11 | Fake trash backends raising typed errors on `/Volumes`-style paths; dangling symlink; symlink-to-file target survives; skip counts. |
| **1b — special files** | #4, #5 | FIFO inside a tree: wipe and copy finish (or skip with error) within a timeout. |
| **1c — small correctness** | #7, #8, #10, duplicate definitions | Syntax-error `.py` through `extract_content`; `txt.txt` with `[E1-2]`. |
| **2** | #12, #13, #14 | Dispatcher env built with `os.pathsep`; temp file lands in `vfs_temp_dir()`. |
| **3** | #15, #16, #17 | Cache pruning honours cap; viewers stay responsive on large inputs. |
| **4** | Lint gate + F821 imports, exception-swallowing triage, AGENTS.md refresh, `.pot` regeneration | CI green with ruff step. |
| **Deferred** | #9 (only when Lua scripting is wired) | Timeout and sandbox escape tests. |

Gate: 100% of a batch's tests pass, plus no new failures against the baseline
below, before the next batch starts.

> [!WARNING]
> #2 and #5 change user-visible behaviour: trashing a symlink will remove the
> link rather than its target, and special files will be skipped with an error
> instead of hanging. #1 needs a decision on which errors genuinely mean "no
> trash here" on SMB/exFAT volumes — test on a real network share before merge.

---

## Not reviewed in depth

Static analysis and the test suite covered these; nobody read them closely in
this round. They are the scope of Batch 0.

- `core/fs_model.py`, `fs_loaders.py`, `fs_icons.py`, `tree_model.py`, `vfs_table_model.py` (beyond the #192–#196 diffs)
- `core/stream_copy_worker.py`, `worker/io_engine.py`, `vfs/network_transfer.py`, `core/transfer_queue.py`, `core/elevated_helper.py`
- `vfs/**` (FTP, SFTP, SMB, WebDAV, Google Drive, Dropbox, `cloud_auth.py`, `vfs_manager.py`, `connection_manager.py`)
- `core/config.py`, `hotkeys.py`, `session_manager.py`, `upgrade_manager.py`, `license_service.py`, `semantic_*.py`, `llm_config.py`
- `core/atbsys/**`, `core/mole/**`, `ui/system_tools/clean_panel.py`, `recent_changes_panel.py`, `system_status_panel.py`
- `ui/main_window*.py`, `file_panel.py`, `file_table_view.py`, `breadcrumb_bar.py`, `sync_dirs_*.py`, `search_dlg.py`, `archive_dlg.py`
- `ui/editor/**`, `image_editor.py`, `diff_viewer.py`, `ui/universal_viewer/{pdf,epub,media,document,presentation,spreadsheet,text}_panel.py`, `ui/options/**`, `ui/tutorial/**`

**After Batch 0 (#208):** the four domain audits read most of these modules in full or in
their load/save/transfer paths (see Category 5). Still read only partly or by grep:
`core/fs_icons.py`, the `ui/main_window_*` mixins other than file ops, file commands, open,
and config commands, `core/config.py`/`hotkeys.py`/`session_manager.py` (beyond the
export and credential paths), `vfs/connection_manager.py`, `ui/tutorial/**`, and the
pdf/epub/media/presentation viewer panels.

---

## Baseline tests

2026-11-13, `5907cbec`, `QT_QPA_PLATFORM=offscreen`, full `tests/` tree:
**4008 passed, 4 skipped, 0 failed** in 12 m 40 s.

## GitHub issues

Filed under epic #197 (`epic:codereview-audit`):

| Issue | Plan items | Type | Priority |
|-------|-----------|------|----------|
| #198 | 1, 6 | bug | high |
| #199 | 2, 3 | bug | high |
| #200 | 4, 5 | bug | high |
| #201 | 7, 8, 10, duplicate definitions | bug | medium |
| #202 | 11, 12 (depends on #198) | enhancement | medium |
| #203 | 13, 14 | bug | low |
| #204 | 15, 16, 17 | enhancement | medium |
| #205 | Lint gate, F821, B023, exception triage (depends on #201) | enhancement | medium |
| #206 | AGENTS.md, `.pot`, `de` translations | enhancement | low |
| #207 | 9 (deferred until scripting is wired) | enhancement | low |
| #208 | Batch 0 — deep audit of unreviewed modules | enhancement | medium |
| #226 | 18–22 | bug | high |
| #227 | 23–25, 30–33 | bug | high |
| #228 | 26–29 | bug | medium |
| #229 | 34–38 | bug | high |
| #230 | 42–47 | bug | high |
| #231 | 48–53 | bug | medium |
| #232 | 54–59 | bug | high |
| #233 | 60–62 | bug | medium |
| #234 | 39–41, 63–65 | bug | low |
