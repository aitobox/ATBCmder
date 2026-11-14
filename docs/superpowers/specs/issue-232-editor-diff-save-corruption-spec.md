# Spec: Issue #232 — Editor and diff viewer must not corrupt files on save

## Problem
The F4 editor and the diff viewer can silently damage files when saving:
lossy decoding, encoding switched before the discard prompt, lost final newline / CR
endings, mismatched read/save codec maps, no size cap, and EOL/encoding changes that
do not mark the buffer dirty.

## Design (decided autonomously, >= 90% confidence)
1. **Strict decode (editor)** — `load_file` decodes the whole file strictly. On failure it
   falls back to `errors="replace"` for display only, sets `_lossy_decode`, makes the buffer
   read-only and appends a "read-only" marker to the title. `save_file` refuses to write a
   lossy buffer and explains how to recover (reopen with the right encoding).
2. **Reopen with encoding** — the status bar no longer switches its own label before the
   window decides. `reload_file` applies the new encoding only when the load succeeds; on
   cancel or failure the previous encoding label is restored. "Auto-detect" resolves to the
   detected encoding, so it can never reach the save codec lookup.
3. **One codec map** — the editor's private `ENCODING_CODEC_MAP` is replaced by
   `utils.encoding_utils.resolve_codec_name` for both read and save (Shift-JIS -> cp932,
   EUC-KR -> cp949), so `～` and `①` round-trip.
4. **Size cap** — files above `MAX_EDIT_FILE_SIZE` (32 MiB) prompt before loading on the GUI
   thread; declining aborts the load. (The Pascal editor has no cap; this exceeds it.)
5. **Dirty marking** — choosing a different save encoding or EOL marks the buffer dirty.
6. **Diff viewer** — new `TextDiffer.read_file_info()` returns a `TextFileContent` with
   `final_newline`, a predominant newline over the whole file (`\r\n`, `\n` or `\r`), and a
   `lossy` flag. `read_file_safe` keeps its tuple contract by delegating. Saving restores the
   final newline and the original style; a lossy side is read-only and cannot be saved.
   Mixed line endings are normalised to the predominant style (documented limitation; a
   per-line map cannot survive free editing in a `QPlainTextEdit`).

## Task list
- [x] Task 1: Diff — `read_file_info` with final newline, CR/CRLF/LF detection, lossy flag
- [x] Task 2: Diff viewer — preserve final newline and EOL style on save; lossy side read-only
- [x] Task 3: Editor — strict decode, read-only + save refusal for lossy buffers
- [x] Task 4: Editor — shared codec map for read and save
- [x] Task 5: Editor/status bar — encoding applied only after successful reload
- [x] Task 6: Editor — size-cap prompt; EOL/encoding changes mark dirty
- [x] Task 7: Regression tests (invalid bytes, CRLF/CR, no final newline, Shift-JIS ～)
- [x] Task 8: i18n catalogs synced and translated; full suite + ruff green

## Found during implementation
- `CodeViewerWidget.setPlainText` splits lines longer than `max_text_width` (1024) for
  display. `CodeEditorWidget` inherited it, so saving a minified file inserted line breaks.
  The editor now sets `_max_text_width = 0`; the viewer keeps its display wrap.

## Out of scope / limitations
- Mixed line endings are normalised to the predominant style on save in both tools.
- Declining the large-file prompt leaves the editor window empty (same as a read error).
