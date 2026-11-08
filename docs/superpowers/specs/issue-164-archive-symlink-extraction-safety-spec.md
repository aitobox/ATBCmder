# Spec: Issue #164 — Archive symlink extraction safety (7z / ZIP)

## Problem
1. `SevenZipDriver.extract_members` validated destinations with `realpath` before py7zr
   created archive symlinks, so `sub -> ..` + `sub/escape.txt` passed validation and
   could write outside the destination (py7zr >= 1.x aborts with a generic `Bad7zFile`;
   older supported versions, `py7zr>=0.20`, do not protect at all).
2. `ZipDriver.extract_member` called `os.remove()` on an existing real directory when a
   symlink entry collided with it, crashing with `IsADirectoryError`/`PermissionError`.

## Design
- **7z pre-scan**: `_read_symlink_targets()` reads every symlink entry's target into memory
  (py7zr `BytesIOFactory`, falling back to `read()` on py7zr < 1.0) before any disk write.
  - Any requested member whose path has an archive symlink as an ancestor raises
    `PermissionError` (whether or not the link itself is selected).
  - Requested symlinks whose target escapes the destination (absolute, `..`, unreadable)
    are skipped with a warning — same policy as `ZipDriver`.
- **ZIP symlink over directory**: the extract worker merges directories and never prompts
  for them, so a link must not delete user data. An empty directory is replaced; a
  non-empty directory is preserved and the link skipped with a warning. A member that
  normalizes to the destination root is refused.

## Task List
- [x] Task 1: Regression tests for 7z traversal/escaping links and ZIP directory collision
- [x] Task 2: 7z symlink pre-scan and validation in `extract_members`
- [x] Task 3: ZIP symlink-over-directory handling without data loss
- [x] Task 4: Full test suite pass
- [x] Task 5: Self-audit (grill) of edge cases
