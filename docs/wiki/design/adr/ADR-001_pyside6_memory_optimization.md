<!-- Source: docs/wiki/design/adr/ADR-001_pyside6_memory_optimization.md -->

# ADR-001: PySide6 macOS Memory Architecture & Footprint Optimization

## Status

**Historical decisions retained; implementation and verification claims corrected on 2026-10-18.** This is not a certificate that the current build meets the historical memory targets. Current evidence, protected startup behavior and remaining tasks are maintained in the [runtime memory and startup optimization plan](../2026-10-17-runtime-memory-optimization-plan.md).

## Context & Problem Statement
ATBCmder is a dual-panel file manager ported from Pascal/Lazarus to Python 3.12+ and PySide6 (Qt6), packaged into a standalone macOS Application bundle using Nuitka. 

The original ADR reported **1.0–1.5 GB RSS**, but did not retain a build identity, workload or raw measurement trace. The following describes historical hypotheses and motivating paths, not newly verified root causes:
1. **Startup bloat**: Launching the application eagerly imported heavyweight modules (such as `QtMultimedia`, `PyPDF`, `Pygments`, `openpyxl`, `python-docx`, and `QtWebEngine`), incurring a static heap penalty of several hundred megabytes before the user interacted with a single file.
2. **Native PyObjC temporaries**: Long Finder-tag scan loops and worker threads may accumulate autoreleased temporaries until their pool drains. AppKit normally drains main-thread pools each event-loop iteration; absence of a local pool does not establish retention until shutdown.
3. **Decoded graphic resource leakage & thread-safety hazards**:
   - Historical thumbnail code mixed worker decoding with `QPixmap` creation. The project now requires worker-side `QImage` and GUI-side `QPixmap`; a claimed texture leak still requires allocation/thread evidence, not an inference from class names.
   - Viewers (`UniversalViewerDialog`, `ImageViewerDialog`, `TextEditorDialog`) did not explicitly deallocate animated `QMovie` resources, syntax-highlighter caches, or document undo stacks upon window closure, resulting in shadowed `closeEvent` handlers and zombie widgets retained in memory.
4. **Allocator retention/fragmentation**: Freed Python/native allocations may remain in allocator arenas. RSS alone cannot distinguish retained free pages from live resources; verify object lifetimes and native allocations before attributing growth to fragmentation.

### Constraints & Goals
- **Strict functional parity**: No existing feature or format viewer can be removed or disabled.
- **Zero UI stutter / regression**: Keep panel switching and dialog loading times sub-perceptible (< 25ms).
- **Thread safety**: Strictly adhere to Qt's GUI-thread invariants (`QPixmap` exclusively on GUI thread; background operations limited to `QImage`).
- **Historical memory aspiration, not current acceptance criteria**: RSS below 150 MB at baseline and below 300 MB under load was proposed without a reproducible workload. Establish current footprint/peak/post-close targets using the linked plan rather than promising these values for all files and builds.

---

## Architecture Decisions

```
+---------------------------------------------------------------------------------------+
|                                    ATBCmder Runtime                                   |
+---------------------------------------------------------------------------------------+
        |                                       |                                   |
        v                                       v                                   v
[1. Dynamic Lazy Loading]          [2. Cocoa Bridge Isolation]         [3. Thread-Safe Decoding]
- PEP 562 in universal_viewer       - with objc.autorelease_pool():     - Workers produce QImage
- _EXT_TO_PANEL_MAP dispatch         in measured scan/worker loops      - Explicit GUI receiver
- _make_lazy_dialog proxy           - Bound temporary object lifetime  - GUI converts to QPixmap
- Chromium gated by config          - Verify retained owners too       - Bound jobs/results/cache
        |                                       |                                   |
        +---------------------------------------+-----------------------------------+
                                                |
                                                v
                                [4. Memory Compaction & OS Relief]
                                - platform/macos_memory.py
                                - compact_memory_detailed():
                                    1. gc.collect()
                                    2. malloc_zone_pressure_relief(None, 0)
                                - Shared idle/coalesced close hints (2026-10-19)
                                - Already-free memory only; not a leak fix
```

### Decision 1: Lazy-Loading and Dynamic Proxying of Dialogs and Panels
- **Mechanism**:
  - In `atbcmder.ui.main_window`, heavyweight secondary dialogs (`UniversalViewerDialog`, `SearchDialog`, `SyncDirsDialog`, `MultiRenameDialog`, `PackDialog`, `UnpackDialog`, `FileDiffDialog`, `OptionsDialog`) are wrapped with a generic `_make_lazy_dialog(module_path, class_name)` proxy. The proxy defers module importing and class resolution until the instant the dialog is first triggered.
  - In `atbcmder.ui.universal_viewer`, module-level exports are implemented with **PEP 562** (`__getattr__`), preventing `import atbcmder.ui.universal_viewer` from pre-importing all 14 panel subclasses.
  - In `UniversalViewerDialog`, file extension routing uses a static dispatch dictionary `_EXT_TO_PANEL_MAP`. When a user views a file (e.g. `.png`), only `image_panel.py` is imported; `media_panel`, `pdf_panel`, and `spreadsheet_panel` remain unloaded.
  - `QtWebEngine` is optional and excluded by the default Nuitka build; retain the configured EPUB fallback and optional behavior. Its actual resident cost depends on the build and workflow.
- **Rationale**: Avoid loading optional functionality before it is needed; no fixed MiB saving is established here. The user's protected `pynput`/macOS keyboard startup import and network VFS driver on-demand loading are not optimization targets.

### Decision 2: Autorelease Pool Scoping for PyObjC Bridges
- **Mechanism**:
  - Current pool use includes `src/atbcmder/platform/macos_color_tags.py` and per-entry `ColorTagLoader` work in `src/atbcmder/core/fs_model.py`; the previously cited `core/color_tags.py` does not exist in this tree. The intended pattern for appropriate long-loop/worker sites is:
    ```python
    import objc
    with objc.autorelease_pool():
        # PyObjC calls to NSURL.getResourceValue_forKey_error_
    ```
- **Rationale**: Bound temporary allocations in appropriate loops/threads. A pool does not release objects retained elsewhere, and lack of a local pool on the main event loop is not automatically a leak. See the corrected [memory glossary](../memory_architecture_glossary.md).

### Decision 3: Background Worker Thread Safety (QImage vs QPixmap Decoupling)
- **Mechanism**:
  - Decoupled `ThumbnailManager` background rendering into two distinct phases:
    1. **Worker contract**: `_ThumbnailRunnable.run()` produces `QImage`. Qt defines QImage as reentrant: independent instances can be processed in workers; shared mutable instances are not unconditionally thread-safe.
    2. **GUI contract**: Convert to `QPixmap` and update the view only with an explicit GUI-thread receiver. The current nested `_on_done` connection needs thread-affinity verification; it also still compresses/writes PNG on the completion path.
  - Replaced ad-hoc `QThread` workers with a dedicated bounded `QThreadPool(maxThreadCount=4)`.
  - Added request deduplication via `_in_flight` dictionary and cancellation support via `cancel_pending(prefix)`.
- **Current limitation**: Production `FileSystemModel` still calls synchronous `get_thumbnail()`; `request_async()` itself first calls that same synchronous miss path. A four-thread pool is therefore not proof of asynchronous production decoding, and neither its pending queue nor GUI-pending results are bounded by that number. MEM-QW-03 specifies the remaining work; prefix cancellation is not sufficient for shared multi-tab ownership.

### Decision 4: Heap Compaction via Darwin `malloc_zone_pressure_relief`
- **Mechanism**:
  - Current `src/atbcmder/platform/macos_memory.py` exposes `compact_memory() -> int`: it runs `gc.collect()`, calls an available cached `malloc_zone_pressure_relief(None, 0)` function with `restype=ctypes.c_size_t`, and returns its byte count (or zero when unavailable/failing). It does **not** call `clear_symbol_icon_cache()`.
  - Through 2026-10-18 the wrapper was connected to per-close 200ms callbacks and an unconditional 60-second MainWindow timer. The 2026-10-19 source batch replaces these with an QApplication-owned coordinator: close hints are coalesced, delayed until interaction-idle, and subject to cooldown/backoff. Its 60-second maintenance check does nothing without pending hints; it is not an unconditional full GC. Separate stage reports distinguish GC object counts, allocator bytes and optional RSS. See [implementation and evidence](../2026-10-19-automatic-memory-reclamation-batch.md).
  - This first scheduler batch does not evict caches or subscribe to native memory pressure. Full GC is still synchronous; interaction-idle is not proof that every background worker stopped, and no hard pause or footprint saving is guaranteed.
- **Rationale**: Request relief for already-free allocator memory. This does not release live resources, prove absence of leaks, or guarantee an immediate/equal reduction in process RSS or footprint.

### Decision 5: Widget Lifecycle, Signal Hygiene & Buffer Cleanup
- **Mechanism**:
  - **Current close path**: `UniversalViewerDialog.closeEvent()` calls child panel cleanup and schedules their deletion, then emits `closed` on accepted close. It does not itself set `WA_DeleteOnClose`; verify caller ownership separately rather than claiming every viewer is automatically destroyed.
  - **Buffer clearing**: `TextEditorDialog` blocks editor signals during cleanup; each viewer panel has its own cleanup. Blocking signals is not disconnecting them and cannot revoke already queued incoming results. The 2026-10-18 text-panel probe reproduced old results repopulating a cleared document; MEM-FIX-01 remains necessary.
  - **Animation stopping**: `QMovie` animated instances in image and viewer panels are explicitly `.stop()`-ped and dereferenced.
  - **Path-based icon caching**: Vector SVG symbols in `icons.py` and extensionless file paths in `fs_model.py` are cached in bounded dictionaries, avoiding repeated disk reads and icon instantiations.

---

## Consequences & Verification

### Historical Claims and Current Evidence Boundary

The prior version claimed startup **70–110 MB**, heavy-load **220–280 MB**, post-close **~120 MB**, 24+ hours without growth and zero functional regressions. No reproducible build/workload/raw trace is attached here, so these are **unverified historical claims**, not current acceptance results or guarantees.

The 2026-10-17 compiled-app sample instead observed RSS about **405–592 MiB** and footprint about **324–517 MiB** during startup with unknown UI workload; it did not reproduce a footprint above 1 GiB. The 2026-10-18 source probes reproduced old spreadsheet model retention and text worker/result lifecycle defects. These findings do not establish the cause of the user's 1 GiB report; see the linked plan for raw observations and required next measurements.

### Testing & Verification
- **Automated Verification**:
  - `tests/codereview/20261007_115000/test_category1_fixes.py`: Verifies `UniversalViewerDialog` lifecycle, `ThumbnailManager` thread pool bounds, and `QImage` background thread safety.
  - `tests/codereview/20261007_115000/test_category2_fixes.py`: Verifies PyObjC autorelease pool scoping, color tag loading, and `QMovie` cleanup.
  - `tests/codereview/20261007_115000/test_category3_fixes.py`: Verifies PEP 562 lazy loading, full `_EXT_TO_PANEL_MAP` extension coverage (`.psd`, `.ts`, `.mp2`, `.flv`, `.opus`, `.ape`, `.aiff`), and icon caching.
  - `tests/codereview/20261007_115000/test_category4_fixes.py`: Verifies `compact_memory()` and Darwin `malloc_zone_pressure_relief` invocation.
  - The historical “2,390 tests passing” count is not a current test result and does not prove absence of memory leaks or all regressions. No full suite was run for this documentation-only review; add the targeted ownership/queued-event/viewport tests from the current plan before implementation acceptance.
