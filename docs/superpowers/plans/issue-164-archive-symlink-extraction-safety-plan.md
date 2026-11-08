# Plan: Issue #164 — Archive symlink extraction safety

1. Write `tests/test_archive_symlink_safety.py` (7z traversal through archive link, link not
   selected, escaping links skipped while safe ones extract; ZIP link over non-empty/empty
   directory, over file, over destination root). Verify failures.
2. `src/atbcmder/core/archive_drivers.py`: add `SevenZipDriver._read_symlink_targets()` and
   ancestor/target checks in `extract_members`.
3. Same file: replace `os.remove()` in `ZipDriver.extract_member` with empty-dir `rmdir`
   or skip-with-warning; refuse the destination root.
4. Run `pytest tests/test_archive_symlink_safety.py tests/test_archive_drivers.py
   tests/test_sevenzip_driver_fixes.py`, then the full suite.
