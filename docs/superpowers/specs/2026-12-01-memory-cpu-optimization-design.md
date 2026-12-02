# ATBCmder Memory & CPU Optimization Design (Approach B)

**Date:** 2026-12-01  
**Status:** Reviewed (builder-check complete; pending human partner approval)  
**Target Platform:** macOS (Python 3.12+, PySide6 / Qt6, Nuitka bundle)  
**Verified Base Commit:** `0a491050`

---

## 1. Intent & Why

ATBCmder already landed several targeted memory fixes in October 2026 (lazy dialog proxies, `UniversalViewerDialog` PEP 562 lazy panels, `WA_DeleteOnClose` on managed viewer/editor entrypoints, `DataPanel`/`SpreadsheetPanel`/`TextPanel` cleanup fixes, and the `MemoryReclaimCoordinator`). However, a full-codebase audit plus offscreen baseline profiling (`MainWindow()` cold init ~231–261 MB RSS) shows that significant **memory leaks/unbounded caches**, **transient multi-hundred-MB peaks**, **startup duplication**, and **hot-path / background CPU waste** remain across `core/`, `ui/`, `vfs/`, and `utils/`.

The user requested a comprehensive, safe reduction of both **memory footprint** (top priority) and **CPU usage**, with a strict requirement to **introduce zero new bugs**.

---

## 2. Goals, Non-Goals & Anti-Goals

### Goals
1. **Cap long-session steady-state memory growth**: bound every unbounded in-memory cache (archives, GDrive metadata, tree icons, pinyin suffixes, color tag empty entries) and ensure every transient dialog/image editor releases its Qt/Cocoa backing store and image buffers on close.
2. **Eliminate avoidable multi-hundred-MB memory spikes**: stop full-resolution decoding during thumbnail generation, eliminate triple-buffering in `TextDiffer`, stream `mdfind` output instead of buffering all stdout, and use existing chunked session uploads in `DropboxVFS` above 8 MB.
3. **Eliminate hot-path and idle CPU waste**: fix the missing block-equality fast path in `BinaryDiffer`, cache hot-path lookups/objects in `FileSystemModel.data()`, eliminate duplicate sorting and premature `stat()` calls in directory/tree/search scanners, stop per-line directory `glob()` in `operation_log`, deduplicate `SemanticTemplateCatalog` regexes, and pause 30-second attribute polling on hidden tabs.
4. **Remove deterministic duplicate work on startup**: build the main toolbar once instead of twice, share one local volume/cloud snapshot across both file panels, avoid activating intermediate tabs during session restore, cache the decoded app icon, and drop unused 3× SVG/symbol icon rasters on macOS.

### Non-Goals (Explicitly Out of Scope)
- Full async pipeline rewrite of `ThumbnailManager` (`MEM-QW-03`).
- `TextPanel` bounded tail pagination or visible-only search highlighting (`MEM-PERF-01`).
- Replacing `SearchDialog`'s `QListWidget` with a virtualized `QAbstractListModel`.
- Restructuring `SyncCompareWorker` non-recursive subtree snapshot semantics (TOCTOU validation contract remains untouched).
- Lazy directory scanning for inactive tabs at startup (`START-EXP-01`).
- Virtualizing `PdfThumbnailList` or introducing `QPdfPageRenderer`.
- Changes to the Go `atbsys-bridge` subprocess (~10 MB footprint, already bounded).

### Anti-Goals (Failure Modes Even If Metrics Improve)
- Breaking any user-visible feature, sorting/filtering behavior, preview quality, VFS protocol behavior, or i18n translations.
- Introducing Qt C++ lifetime crashes (`RuntimeError`, `SIGSEGV`/`SIGBUS`), dangling signal callbacks, or off-GUI-thread `QPixmap` usage.
- Violating any previously confirmed protected startup/VFS constraint.

---

## 3. Hard Constraints & Protected Invariants

1. **Protected startup import**: Keep `pynput` / macOS keyboard backend loading behavior untouched.
2. **Protected network VFS loading**: Do NOT alter network VFS driver registration, on-demand loading timing, or connection/auth semantics.
3. **No premature `QThread` deletion in `TextPanel`**: October 2026 experiments confirmed native destruct crashes (`SIGSEGV`/`SIGBUS`); do not modify `TextPanel` worker teardown.
4. **macOS-only target**: Optimizations assume macOS (`sys.platform == "darwin"`) behavior where platform-specific (e.g., 1×/2× Retina scales, `malloc_zone_pressure_relief`), while keeping tests passing under `QT_QPA_PLATFORM=offscreen`.
5. **Backward-compatible APIs & test hooks**: Preserve public module re-exports and test-patchable symbols (e.g., `atbcmder.ui.main_window.<DialogClass>`).
6. **Zero new untranslated UI strings**: This optimization pass adds no new user-facing text.
7. **Verification gates**: Every phase must pass targeted new regression tests, full `QT_QPA_PLATFORM=offscreen PYTHONPATH=src:. conda run -n ATBCmder python -m pytest tests/ -q`, `conda run -n ATBCmder ruff check src`, and `conda run -n ATBCmder python -m scripts.ci.pyright_gate`.

---

## 4. Approaches Considered

| Approach | Summary | Trade-offs | Decision |
|---|---|---|---|
| **A. Pure Low-Risk Quick Wins** | Local zero-behavior-change fixes only (dialog cleanup, cache bounds on tree/pinyin, thumbnail downscaled decode, `BinaryDiffer`/`TextDiffer`/`MDFind`/hot-path `fs_model`/`operation_log`/`DeepScan`). | Minimal regression surface, fast to ship, but leaves long-running archive/GDrive cache growth, 30s background-tab polling CPU, and startup duplicate work unresolved. | Rejected as standalone (folded into Phase 1 of B) |
| **B. Two-Phase Safe Hardening** | **Phase 1**: All Approach A quick wins. **Phase 2** (independent, individually revertible): archive LRU eviction in `VFSManager`, `GDriveVFS` cache bounds, `DropboxVFS` lower chunked-upload threshold, `SemanticTemplateCatalog` regex dedup, `ImageEditorDialog` tighter undo cap, pause 30s polling on hidden tabs with async catch-up, and startup dedup (toolbar single-build, shared dual-panel drive snapshot, non-activating tab restore). | Addresses both immediate peaks/CPU hot spots **and** multi-hour steady-state drift while staying strictly away from high-risk threading/virtualization rewrites. Requires disciplined per-item boundary tests in Phase 2. | **Selected by human partner** |
| **C. Deep Architectural Refactor** | Adds full async thumbnail pipeline, bounded text tail + visible search highlights, virtualized search list, and lazy background tab loading. | Highest theoretical ceiling on extreme datasets, but introduces cross-thread lifetime and Qt model replacement risk that conflicts with the zero-regression priority. | Deferred for future dedicated work |

---

## 5. Detailed Design

Work is split into **Phase 1** and **Phase 2**. Each item is self-contained, independently testable, and revertible.

### Phase 1: Zero-Behavior-Change Quick Wins

#### P1-1. Modal Dialog Lifecycle & `ImageEditorDialog` Resource Release
- **Files**: 18 `QDialog` modules missing deletion (`archive_dlg.py`, `connection_manager_dialog.py`, `export_config_dialog.py`, `main_window_app_commands.py`, `main_window_network.py`, `network_connection_dialog.py`, `network_password_dialog.py`, `options/page_file_associations.py`, `options/page_hotkeys.py`, `options/page_toolbar.py`, `paste_rename_dialog.py`, `queue_viewer.py`, `semantic_help_dialog.py`, `split_link_dlg.py`, `sync_dirs_subdialogs.py`, `universal_viewer/pdf_password_dialog.py`, `universal_viewer/pdf_properties_dialog.py`, `upgrade_dialog.py`), `src/atbcmder/ui/image_editor.py`, `src/atbcmder/core/memory_reclaim.py`.
- **Design**:
  - **Crucial modal-dialog safety rule**: Do **NOT** blindly set `WA_DeleteOnClose` on modal dialogs whose callers read attributes/methods on `dlg` **after** `dlg.exec()` returns (for example `dlg.selected_path()`, `dlg.get_result()`, `dlg.password`, etc.) — `WA_DeleteOnClose` destroys the C++ `QDialog` as soon as `accept()`/`reject()` closes it, causing `RuntimeError` when reading child widgets after `exec()`.
    - For **modal dialogs** executed via `exec()` whose callers inspect state after `exec()`: wrap the call site in `try: ... finally: dlg.deleteLater()` (or a small shared helper `exec_and_delete(dlg)` / explicit `deleteLater()` after reading results).
    - For **self-contained / non-modal dialogs** (e.g., `QueueViewerDialog`, `SemanticHelpDialog`, `UpgradeDialog`, `PdfPropertiesDialog` where no caller reads widget state after close): set `WA_DeleteOnClose` on managed creation or in `__init__` only after auditing every caller.
  - **`ImageEditorDialog.closeEvent()`** (`src/atbcmder/ui/image_editor.py:2671-2697`): After close is accepted (`event.accept()`), explicitly release large pixel buffers: `self._undo_stack.clear()`, `self.current_image = QImage()`, `self._fine_rot_base_image = None`, and `self.canvas.set_pixmap(None)` (or equivalent canvas clear). Never clear anything if `event.ignore()` is taken (unsaved-changes Cancel).
  - **Reclaim hint ownership (no double-counting, designer call)**: `MainWindow._show_editor()` already connects `editor.closed` to submit `ReclaimReason.EDITOR_CLOSED` for every normal `MainWindow`-owned `ImageEditorDialog`. Therefore, do **not** emit a second reclaim hint inside `ImageEditorDialog.closeEvent()` and do **not** add a new enum value. Only add `ReclaimReason.EDITOR_CLOSED` on the standalone fallback launch path in `UniversalViewerDialog.edit_current_file()` when no `MainWindow` owner routes it through `_show_editor()`.

#### P1-2. Bounded Caches (`DirTreeModel`, `quick_search`, `ColorTagLoader`)
- **Files**: `src/atbcmder/core/tree_model.py`, `src/atbcmder/core/quick_search.py`, `src/atbcmder/core/fs_loaders.py`, `src/atbcmder/core/fs_model.py`.
- **Design**:
  - `DirTreeModel._icon_cache` (`tree_model.py:72, 221-236`): Replace unbounded `dict[str, QIcon]` with an `OrderedDict[str, QIcon]` LRU capped at **512 entries** (designer call; matches `fs_icons._type_icon_cache`). Also filter `if not show_files and not de.is_dir(follow_symlinks=True): continue` in `_scan_entries()` **before** constructing `FileEntry(entry=de)` so non-directories are never `lstat()`ed and discarded.
  - `quick_search.pinyin_candidates(name: str)` (`quick_search.py:82-120`): Short-circuit `if not name or name.isascii(): return ()` **before** hitting the LRU cache, and lower the inner `@lru_cache` size from `16384` to **4096** (designer call). Preserve `.cache_clear()` / `.cache_info()` compatibility if any caller or test inspects them (expose via wrapper or document).
  - `ColorTagLoader` & `FileSystemModel` (`fs_loaders.py:630-648`, `fs_model.py:390-418, 657-665`):
    - Omit empty tag lists (`[]`) from `_color_tag_cache` (treat missing key identically to `[]` at all readers). Verify whether any caller distinguishes "scanned and untagged" vs "not yet scanned" — if polling/skip logic needs to know a path was scanned, keep only non-empty tags in `_color_tag_cache` and verify `_on_poll_tags_ready()` removes cleared tags via `pop(path, None)`.
    - In `_on_poll_tags_ready()`, only resolve rows for the polled paths (instead of rebuilding `path_to_row` across all `self._entries` when only viewport rows were polled).
    - Clear `self._color_tag_cache` (and break any retained rollback references) in `FileSystemModel.shutdown()`.

#### P1-3. Peak-Memory Fixes (`ThumbnailManager`, `TextDiffer`, `MDFindRunner`)
- **Files**: `src/atbcmder/core/thumbnail_manager.py`, `src/atbcmder/core/differ.py`, `src/atbcmder/core/semantic_filter.py`.
- **Design**:
  - `ThumbnailManager._generate_image()` (`thumbnail_manager.py:448-470`):
    - Skip PIL for `.svg` (route `.svg` directly to Qt SVG/image reader so PIL does not open & throw `UnidentifiedImageError` on every SVG).
    - In the PIL branch: call `img.draft("RGB", (size * 2, size * 2))` before decoding JPEG/MPO images (2× target preserves LANCZOS downscale sharpness while avoiding full 24–50 MP decode), and enforce a safe pixel-count guard (e.g., respect Pillow's decompression bomb limit / reject corrupt multi-hundred-MP headers gracefully).
    - In the Qt fallback branch: replace `QImage(filepath)` + `.scaled()` with `QImageReader(filepath)` + `setScaledSize(...)` preserving aspect ratio when `reader.size()` is valid and larger than `(size, size)`.
    - **Zero-behavior-change orientation contract (designer call)**: Do **not** add `ImageOps.exif_transpose()` or `QImageReader.setAutoTransform(True)` and do **not** bump `CACHE_VERSION` (`1`), preserving the exact existing orientation behavior and on-disk thumbnail cache compatibility.
  - `TextDiffer.read_file_info()` (`differ.py:237-294`) & `_filter_lines()` (`differ.py:376-390`):
    - Explicitly drop `raw` (`del raw`) immediately after decoding, and stop splitting once `MAX_DIFF_LINES + 1` lines are collected (e.g., incremental line iteration / bounded split) so `raw`, `text`, and a full 500k-line list never coexist in memory.
    - Fast-path `_filter_lines()`: when `ignore_whitespace`, `ignore_case`, and `ignore_blank` are all `False`, avoid duplicating every line string and building a redundant identity `index_map` (preserve exact return contract for callers).
  - `MDFindRunner.search()` (`semantic_filter.py:470-499`):
    - Replace `process.communicate()` with incremental line-by-line reading from `process.stdout` with the existing timeout deadline; once `max_results` lines are collected (or cancelled), terminate/close `process` cleanly and reap (`wait()`), eliminating 100–200 MB stdout spikes on broad queries.

#### P1-4. Startup Icon Caching & macOS DPR Hygiene
- **Files**: `src/atbcmder/ui/utils.py`, `src/atbcmder/ui/icons.py`.
- **Note**: The previously noted eager `image_viewer.is_image_file` import was already eliminated in commit `0a491050` (Epic #363 Phase 0) and is dropped from scope.
- **Design**:
  - `ui/utils.py`:
    - Cache `get_app_icon()` result (invalidated safely if `QGuiApplication` instance changes in tests) so repeated calls never re-decode a fresh 1024×1024 / 2048×2048 `QPixmap` from `AppIcon.icns`.
    - In `_render_svg_icon()` and `generate_fallback_icon()`: on macOS (`sys.platform == "darwin"`), render scales `(1, 2)` instead of `(1, 2, 3)` — macOS screens never exceed DPR 2.0, cutting rendered icon pixmap memory and SVG render CPU by ~55%.
  - `ui/icons.py:48`: On macOS (`sys.platform == "darwin"`), allocate `QPixmap(size * 2, size * 2)` with `setDevicePixelRatio(2)` instead of `size * 3` / DPR 3, verifying crispness and tests.

#### P1-5. Zero-Risk CPU Hot-Path Fixes
- **Files**: `src/atbcmder/core/differ.py`, `src/atbcmder/core/sync_dirs_workers.py`, `src/atbcmder/core/fs_model.py`, `src/atbcmder/core/fs_entry.py`, `src/atbcmder/core/fs_icons.py`, `src/atbcmder/core/fs_loaders.py`, `src/atbcmder/core/thumbnail_manager.py`, `src/atbcmder/core/search_backends.py`, `src/atbcmder/core/operation_log.py`.
- **Design**:
  - **`BinaryDiffer._find_first_diff()`** (`differ.py:491-511`): Add `if lc == rc: offset += len(lc); continue` before the byte-by-byte loop (C `memcmp` speed) plus periodic cancellation check if supported by the caller signature.
  - **`SyncCompareWorker`** (`sync_dirs_workers.py:153-174, 290-292, 539, 564-568`):
    - In `_compare_files()`, short-circuit `l_size != r_size` before calling `_files_equal_by_content()`.
    - Pre-parse `self.file_filter` once in `__init__` / start of `run()` instead of re-splitting on every file.
    - Throttle `progress` and `progress_bytes` signal emissions by monotonic interval (e.g., every ~50–100 ms, always emitting final completion) to avoid flooding the Qt event queue with tens of thousands of queued signals.
  - **`FileSystemModel` & `FileEntry` paint/load hot paths**:
    - Cache resolved `show_icons` flag, `datetime_format_long` / `date_format` string, translated column headers (`_col_names()`), and theme `QColor` palette on `FileSystemModel` — invalidate on config apply, theme change, and `retranslate_ui`. Avoid per-cell `Config().get()` (`RLock`) and per-cell `QColor(...)` allocations inside `data()` and `headerData()`.
    - In `ThumbnailManager`: key the in-memory LRU cache (`_mem_cache` and `_failed_cache`) by a lightweight tuple `(filepath, size, mtime_ns)` instead of computing `hashlib.sha256` on every `data()` paint; compute SHA-256 only when resolving the on-disk PNG cache path.
    - In `FileSystemModel._emit_thumbnail_repaint()`: track dirty rows (or min/max dirty row range) that actually received thumbnails since the last 50 ms tick, emitting `dataChanged` only for dirty rows instead of `0..len-1`.
    - In `DirectoryLoader.run()` (`fs_loaders.py:112-138`): skip hidden entries (`de.name.startswith(".")`) **before** constructing `FileEntry(de)` (avoiding wasted `lstat`/`is_dir`), and remove the redundant sort on the worker thread when `_on_loaded()` immediately re-sorts on the GUI thread (verify no caller consumes `DirectoryLoader`'s raw output unsorted — if tests/callers expect sorted output from `DirectoryLoader`, skip the redundant GUI-thread re-sort instead when sort key matches!).
  - **`DeepScanWorker`** (`search_backends.py:138-228`):
    - Pre-lowercase name patterns once before walking.
    - Skip `os.stat(filepath)` when `min_size == 0`, `max_size == -1`, `days_old <= 0`, and `not content_text`.
    - In content search, track bytes read via `f.tell()` (or read raw bytes / byte counter) instead of re-encoding every 64 KB decoded text chunk back to UTF-8 bytes; keep exact binary/text matching behavior.
  - **`operation_log.write_log()`** (`operation_log.py:188-212`): Move `_delete_rotation_backups()` so it runs only when log rotation actually occurs (or when `maximum_files` config shrinks), instead of calling `path.parent.glob(...)` on every log line.

---

### Phase 2: Long-Running Steady-State Caps & Background/Startup CPU Reduction

Each Phase 2 item has a clear invariant boundary and will be implemented and verified independently after Phase 1 is green.

#### P2-1. Bounded Archive Cache in `VFSManager`
- **File**: `src/atbcmder/vfs/vfs_manager.py`.
- **Design**:
  - Maintain LRU ordering for archive filesystems cached in `VFSManager._fs_cache` (`ZipFileSystem`, `SevenZipFileSystem`, `RarFileSystem`, including chained remote archives) with a cap of **16 cached archive filesystems** (designer call).
  - **Strict scope**: Only evict **archive** filesystems. Never evict active network VFS connections (`sftp`, `ftp`, `smb`, `webdav`, `gdrive`, `dropbox`) or `file://`, and never change network VFS driver registration or on-demand loading timing.
  - **Localized, in-flight-safe eviction (designer call)**: Do **not** add a cross-cutting pin/lease API across `StreamCopyWorker` / `file_ops` / `drag_helper` / `main_window` / `fs_loaders`. Because callers receive raw `(fs, clean_path)` tuples and may read across multi-file background loops, evicting an entry from `_fs_cache` must **never** force-close an `fs` that another caller still holds:
    - Pop the LRU archive `evicted_fs` from `_fs_cache` under `self._cache_lock`.
    - Release `self._cache_lock` and check whether `evicted_fs` has no remaining external holders (e.g., `sys.getrefcount(evicted_fs) <= 2` immediately after pop): if unreferenced externally, call `evicted_fs.close()` immediately.
    - If an external caller still holds `evicted_fs` (in-flight read/copy), leave it open so the active operation finishes without `ValueError("I/O operation on closed archive.")`. `SevenZipFileSystem.__del__` and `RarFileSystem.__del__` already close handles and remove temp files once the caller drops its reference; for `ZipFileSystem`, attach a `weakref.finalize` cleanup callback capturing only its backing `zip` / `of` handles (never capturing `evicted_fs` itself) so it closes deterministically when the caller finishes.
    - Subsequent access to an evicted archive transparently re-opens it via `get_fs()`.

#### P2-2. `GDriveVFS` Cache Bounds & `DropboxVFS` Lower Chunked-Upload Threshold
- **Files**: `src/atbcmder/vfs/gdrive_vfs.py`, `src/atbcmder/vfs/dropbox_vfs.py`.
- **Design**:
  - `GDriveVFS`: Convert `_path_cache`, `_meta_cache`, and `_dir_entries_cache` to bounded `OrderedDict` LRU caches — **designer call**: `_path_cache` max 4,096 entries (always preserving `"/"` and `""` root pins), `_meta_cache` max 4,096 entries, `_dir_entries_cache` max 256 directories. Preserve existing `invalidate_cache()` semantics verbatim.
  - `DropboxVFS`: Lower `LARGE_FILE_THRESHOLD` from `150 * 1024 * 1024` to **`8 * 1024 * 1024` (8 MiB, matching existing `CHUNK_SIZE`)** (designer call). Files > 8 MiB automatically use the already-implemented `files_upload_session_start` / `append_v2` / `finish` streaming path, reducing upload peak RAM from 150 MiB to ~8 MiB. Verify `progress_callback` and existing `test_dropbox_vfs.py` expectations (especially any unit test asserting single-shot vs session upload around specific file sizes).

#### P2-3. `SemanticTemplateCatalog` Regex Deduplication & Deferred Canonicalization
- **File**: `src/atbcmder/core/semantic_templates.py`.
- **Design**:
  - Eliminate duplicate regex compilation across the 29 locales: reuse a single compiled `re.Pattern` per alias (instead of compiling both `word_pattern` in `_build_alias_index()` and a second pattern in `_apply_loaded_state()`).
  - In `complete()`, defer `self.canonicalize(completion)` until **after** candidate scoring/sorting and slicing to `[:limit]` (or compute only as needed to fill `limit` unique canonical candidates), cutting per-keystroke CPU dramatically.

#### P2-4. `ImageEditorDialog` Undo Memory Budget Tightening
- **File**: `src/atbcmder/ui/image_editor.py`.
- **Design**:
  - Lower `_UNDO_MEMORY_BUDGET` from `768 * 1024 * 1024` (768 MiB) to **`256 * 1024 * 1024` (256 MiB)** while keeping `_UNDO_MIN_STEPS = 5` and `_UNDO_MAX_STEPS = 25` (designer call). Even for a 12 MP image (~48 MiB RGBA), the user still gets 5 full undo steps, and for typical 2–4 MP screenshots/photos they still get 15–25 steps, while capping worst-case editor RAM by 512 MiB.

#### P2-5. Pause 30-Second Background Polling on Hidden Tabs (`MEM-EXP-01`)
- **Files**: `src/atbcmder/core/fs_model.py`, `src/atbcmder/ui/file_panel.py`.
- **Design (unified tab visibility, designer call)**:
  - Reuse the existing `FileSystemModel.set_results_visible(visible: bool)` hook (already wired in `FilePanel._on_tab_changed()`) as the single tab-visibility state (also ensure initial tab creation sets `visible=True` for the active tab and `visible=False` for non-active restored tabs). Note that **both** the left panel's current tab and the right panel's current tab are visible (`visible=True`), distinct from `_is_active_panel` focus styling.
  - When `visible=False` (a background tab in either panel):
    - Pause **both** `_attr_poll_timer` and `_color_tag_poll_timer` (the latter otherwise runs every 30s and falls back to scanning *all* entries when `_viewport_rows is None`).
    - Guard `apply_auto_refresh_config()`, `apply_color_tag_config()`, and `set_app_active(True)` so they do **not** restart either timer while the tab is hidden.
    - When `watch_only_foreground` triggers `set_app_active(True)` on a hidden tab, record a deferred refresh flag instead of calling `_do_refresh()` immediately.
    - Keep `QFileSystemWatcher` and VFS behavior untouched.
  - When `visible=True` again (user switches back to that tab):
    - If an app-activation refresh was deferred while hidden, trigger `_do_refresh()` once and clear the flag.
    - Otherwise, if `watch_attributes_change` is enabled and polling was paused, restart `_attr_poll_timer` and schedule **one asynchronous** `_poll_attributes()` catch-up check (never synchronous `scandir` inside `_on_tab_changed()`).
    - Similarly, if `show_color_tags` is enabled and color-tag polling was paused, restart `_color_tag_poll_timer` and trigger one async `_poll_color_tags()` catch-up check.
    - Existing `_attr_poll_generation` and `_poll_tag_generation` prevent stale results from applying if the user immediately navigates or switches away.

#### P2-6. Startup Duplicate-Work Elimination (`START-QW-01`, `START-QW-02B`, `START-QW-03`)
- **Files**: `src/atbcmder/ui/main_window.py`, `src/atbcmder/ui/main_window_toolbar.py`, `src/atbcmder/ui/file_panel.py`, `src/atbcmder/utils/drive_utils.py`.
- **Design**:
  - **Single toolbar build (`START-QW-01`)**: Add an explicit bootstrap path (e.g., `apply_toolbar_appearance(reload_definition=True, rebuild=True)` and `apply_middle_toolbar_appearance(reload_definition=True)`) so `_init_toolbar_items()` loads `ToolbarManager` **once**, populates the main toolbar **once**, applies appearance **once**, and populates the middle toolbar **once**. Preserve full reload+rebuild behavior for all runtime callers (Preferences save, language switch, theme switch, toolbar reset).
  - **Shared dual-panel initial drive list (`START-QW-02B`)**: Separate immutable drive-entry snapshot collection (local volumes via `psutil.disk_partitions`, native display names/icons, local cloud folders, saved connection metadata via one `ConnectionManager()` read) from populating a panel's `QComboBox`. During `MainWindow._init_panels()`, collect the snapshot **once** and populate both `left_panel` and `right_panel` from it. Runtime refreshes (mount change, connection manager save) still re-sample fresh data and update both panels. Do NOT instantiate any VFS drivers or touch keychain beyond existing `ConnectionManager.load()` semantics.
  - **Non-activating session tab restore (`START-QW-03`)**: Add `activate: bool = True` to `FilePanel.add_tab()`. In `FilePanel.restore_state()`, pass `activate=False` for intermediate tabs and activate only `PanelState.active_tab` once at the end, avoiding redundant intermediate breadcrumb rebuilds, disk-usage queries, and transient `deleteLater()` widget buildup. Keep every tab's model creation and `navigate_to()` call unchanged.

---

## 6. Calls Made by Designer (For Human Partner Review)

The following concrete thresholds and boundary calls were made (including resolutions from the independent builder check) and can be adjusted before planning:
1. **`DirTreeModel._icon_cache` LRU cap**: **512** entries.
2. **`quick_search.pinyin_candidates` LRU cap**: **4,096** non-ASCII entries (ASCII bypasses cache).
3. **`ImageEditorDialog` reclaim hint**: Reuse existing `ReclaimReason.EDITOR_CLOSED` from `MainWindow._show_editor()` (avoiding double-counting); only add the hint on the standalone `UniversalViewerDialog.edit_current_file()` fallback path.
4. **`ThumbnailManager` EXIF orientation**: Preserve existing non-transposing behavior (no `exif_transpose` / `setAutoTransform(True)` and no `CACHE_VERSION` bump) so Phase 1 remains strictly zero-behavior-change.
5. **`VFSManager` archive LRU cap & eviction**: Cap at **16** cached archive filesystems, localized to `vfs_manager.py` — pop LRU entry and close synchronously only when unreferenced externally, otherwise defer close via `__del__` / `weakref.finalize` so in-flight readers are never disrupted.
6. **`GDriveVFS` LRU caps**: `_path_cache` **4,096**, `_meta_cache` **4,096**, `_dir_entries_cache` **256**.
7. **`DropboxVFS` chunked upload threshold**: Lowered from **150 MiB → 8 MiB**.
8. **`ImageEditorDialog` undo memory budget**: Lowered from **768 MiB → 256 MiB** (min 5 steps, max 25 steps preserved).
9. **Hidden-tab 30s polling**: Reuse existing `FileSystemModel.set_results_visible()` to pause **both** `_attr_poll_timer` and `_color_tag_poll_timer` while hidden (and defer `set_app_active(True)` refresh until visible), with one async catch-up check on tab switch.

---

## 7. What's Left to the Builder

- Breaking Phase 1 and Phase 2 into concrete, ordered implementation tasks and commits/batches.
- Exact internal helper names (e.g., `exec_and_delete`, `DriveListSnapshot`) and where new regression tests live under `tests/<domain>/test_<feature>.py`.
- Auditing each of the 18 `QDialog` call sites individually to decide `WA_DeleteOnClose` vs post-`exec()` `deleteLater()`.
- Checking existing tests (e.g., `test_dropbox_vfs.py`, `test_auto_refresh.py`, `test_color_tag_sync.py`, `test_directory_loader`, `test_toolbar*`, `test_file_panel*`) for any test assertions that depend on old thresholds or double-call counts, and updating or adding regression tests accordingly.
- Capturing before/after offscreen RSS + timing measurements for verification.
