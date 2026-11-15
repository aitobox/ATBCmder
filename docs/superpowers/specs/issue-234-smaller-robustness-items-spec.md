# Spec: Issue #234 — Smaller robustness items

Parent epic: #197 (codebase audit round 2). Scope is limited to the six items below.

## Design decisions

1. **SMB temp cleanup** (`vfs/samba_mounter.py`): `_cleanup_temp_dir` removes the mount
   point with `os.rmdir` only. `rmdir` refuses a non-empty directory and a live mount
   point (EBUSY), so a share that `ismount()` misreports (unreachable server) can never
   be deleted recursively. If `rmdir` fails, the empty temp dir is left behind and logged.
2. **Plaintext API keys** (`core/llm_config.py`, `core/config.py`):
   - `LlmConfig.save()` records whether API keys had to be written to `atbllm.xml` in
     plaintext (`keys_stored_in_plaintext`). The Semantic Filter options page warns the
     user once per save when that happens.
   - `export_all_to_zip()` writes a redacted copy of `atbllm.xml` (API key elements
     emptied) unless `include_credentials` is set.
3. **Licence fallback** (`core/license_service.py`): when no licence library is loaded,
   frozen (packaged) builds report `UNKNOWN` with 0 days; only development runs keep the
   90-day trial fallback. `main.py` only gates on `TRIAL_EXPIRED`, so UNKNOWN does not lock
   the user out, and the toolbar badge is hidden for UNKNOWN.
4. **CSV encoding sniff** (`ui/universal_viewer/spreadsheet_panel.py`): new
   `sniff_encoding(raw, truncated)` uses an incremental decoder with `final=False` when the
   16 KB sample is a prefix of a larger file, so a split trailing UTF-8 sequence is fine.
5. **JPEG overwrite** (`ui/image_editor.py`): JPEG writes use quality 95. When the source
   file is a JPEG, its EXIF (APP1) and ICC (APP2) segments are copied into the new file;
   the EXIF orientation is reset to 1, because the editor loads with auto-transform and the
   saved pixels are already upright.
6. **textutil** (`ui/universal_viewer/document_panel.py`): the conversion runs on
   `QThreadPool` with a 30 s timeout. A generation counter drops stale results (another
   file loaded or panel cleaned up). Timeout or failure falls back to the extracted-text
   preview.

## Task list
- [x] Task 1: SMB cleanup via `os.rmdir` + tests
- [x] Task 2: Plaintext API-key warning and export redaction + tests
- [x] Task 3: Frozen-build licence fallback + tests
- [x] Task 4: Truncation-tolerant CSV encoding sniff + tests
- [x] Task 5: JPEG quality and metadata preservation + tests
- [x] Task 6: Off-thread textutil with timeout + tests
- [x] Task 7: i18n catalogs sync, full test suite, ruff
