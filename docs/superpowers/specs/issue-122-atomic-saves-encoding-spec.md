# Spec: Issue #122 — Non-atomic saves and encoding misdetection

## Decisions (autonomous, >=90% confidence)
- New shared helper `atbcmder/utils/atomic_write.py`:
  - `atomic_write_bytes(path, data)`: temp file in the target's directory → write → flush → fsync → `os.replace`.
    Follows a symlinked target (writes the real file, keeps the link, same as `ui/editor/window.py`),
    keeps the original permission bits (new files get `0o666 & ~umask`), removes the temp file on any failure.
  - `atomic_write_text(path, text, encoding)`: encodes **before** touching disk, so a
    `UnicodeEncodeError` leaves the original intact.
- `detect_file_attributes`: decode the 8 KiB sample with an *incremental* decoder (`final=False` when the
  sample is shorter than the file), so a multibyte sequence cut at the sample boundary no longer
  causes a fallback to gb18030/latin-1.
- Diff viewer `_save_file` → `atomic_write_text`.
- `FileAssociationManager._save_xml` → serialize with `ET.tostring` then `atomic_write_bytes`.
- Image editor:
  - `_render_annotated_image()` renders a baked copy without mutating state; scene/annotations
    are committed only after a successful write (so a failed save loses nothing; baking pushes an undo snapshot).
  - Encode via `QImageWriter` into a `QBuffer`, then `atomic_write_bytes`; unknown format or I/O error → critical message box.
  - Ctrl+S on an existing file asks for overwrite confirmation; the close dialog's "Save" is itself the confirmation.
  - i18n subscription is released only after the close is accepted.
- `_prune_date_logs`: only delete files matching exactly `<prefix>_YYYY-MM-DD<suffix>` of this log.
- Out of scope: refactoring `ui/editor/window.py` (already atomic) and other epic subtasks.

## Task list
- [x] Task 1: Atomic-write helper + tests
- [x] Task 2: Truncation-tolerant encoding detection + tests
- [x] Task 3: Diff viewer & file associations use the helper + tests
- [x] Task 4: Image editor overwrite confirm / error reporting / atomic save / i18n unsubscribe order + tests
- [x] Task 5: Log pruning restricted to own prefix + tests
- [x] Task 6: i18n strings translated for all locales
- [x] Task 7: Full test suite & audit
