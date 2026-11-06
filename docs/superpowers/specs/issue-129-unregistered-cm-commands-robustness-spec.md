# Issue #129 — Unregistered cm_* menu commands and minor robustness items

Parent epic: #108 (step 21 of 22). Blocks #130 — no module splitting here.

## Findings (verified on main @ f615cca7)
1. 27 `cm_*` ids wired via `add_act()` in `ui/main_window.py` have no core stub in
   `core/commands/*`. They are registered lazily by `MainWindow.__init__` via a bare
   `register(cm, wrapper)` (no description/category), so registry consumers (hotkey
   editor table, toolbar/command pickers, `cm_*` command line before the window exists)
   show them as undocumented "Misc" entries. `cm_CompareContents` /
   `cm_UnmarkCurrentExtension` are the two hotkey-page names that do not resolve.
2. `CommandRegistry.execute()` returns `None` silently for unknown or unbound names.
3. `core/i18n.py` retranslate dispatch: `try: cb(lang) except TypeError: cb()` — a
   TypeError raised *inside* a one-arg callback causes a second, argument-less call
   (and masks the real error).
4. VFS files downloaded for external "open with"/association launches are never
   deleted on success (external app lifetime is unknown: `open -a` returns at once).
5. `LicenseService` honors `ATB_LICENSE_MOCK` in packaged (frozen) builds.
6. `Config.write_xml` leaves `<file>.tmp` behind when the write/fsync/replace fails;
   the editor save only cleans the temp on `OSError`.

## Design decisions (autonomous, >=90% confidence)
- Add proper stubs (description + category) for all 27 menu ids in the matching
  `core/commands/*` module; MainWindow's existing `bind_handler` loop then binds them.
- `execute()` logs `warning` for unknown names and
  registered-but-unbound too (both are programming/config errors), still returns None.
- i18n: decide arity once via `inspect.signature` (`_accepts_language_arg`); fall back
  to passing the language if the signature can't be inspected (builtins).
- VFS temp: new `core/vfs_temp.py` — per-process directory
  `<tmp>/atbcmder-vfs/<pid>`; `_download_vfs_temp` creates files there; on startup
  `purge_stale_vfs_temp_dirs()` deletes directories whose pid is no longer alive
  (`psutil.pid_exists`, already a dependency). Never deletes the live process's dir,
  so external apps keep working while ATBCmder runs. In-app viewer/editor cleanup
  paths are unchanged.
- License mock only when `not getattr(sys, "frozen", False)`; otherwise ignored with a
  single warning.
- `write_xml` and the editor save remove their temp file on any exception, then re-raise
  (editor keeps its OSError dialog).
- No new UI strings are introduced (only log messages), so no translation updates needed.

## Task list
- [x] Task 1: Register core stubs for the 27 menu-only cm_* commands
- [x] Task 2: Log unknown / unbound commands in `CommandRegistry.execute`
- [x] Task 3: Signature-based retranslate callback dispatch in `core/i18n.py`
- [x] Task 4: Per-process VFS temp dir + stale purge at startup
- [x] Task 5: Gate `ATB_LICENSE_MOCK` to unfrozen (dev) builds
- [x] Task 6: Temp-file cleanup on failed writes (config `write_xml`, editor save)
- [x] Task 7: Tests (menu cm_* vs registry, callbacks, purge, mock gate, temp cleanup)
- [x] Task 8: Full test suite + grill audit
