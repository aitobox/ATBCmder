# Issue #199 — macOS trash fallback: symlink safety and AppleScript injection

## Problem
`platform/macos.py` `send_to_trash` rejects dangling symlinks (`Path.exists()`
follows links), its `osascript` fallback calls `Path.resolve()` (trashes the
symlink *target*) and interpolates the path into AppleScript source (a `"` in a
file name breaks out of the literal), and its last-resort `~/.Trash` rename runs
on any platform and across volumes.

## Design (decided autonomously, confidence >= 90%)
- Existence check: `os.path.lexists()` — true for live and dangling symlinks.
- Fallback path: resolve only the parent directory (`realpath(dirname)`) and
  re-append the leaf name, so the link itself is targeted, never its target.
- `osascript` receives the path as an `on run argv` argument
  (`set f to POSIX file (item 1 of argv)` then `tell application "Finder" to delete f`),
  the same pattern used in `platform/terminal.py`. No path text in the script.
- `~/.Trash` rename: only on macOS and only when `lstat(path).st_dev` equals the
  Trash directory's `st_dev`. Otherwise raise `OSError(EXDEV)` (cross-volume) or
  `OSError(ENOTSUP)` (non-macOS). Both errnos are already classified as
  "no trash on this volume" by `core/file_ops.py` (#198), so callers get the
  existing permanent-delete prompt instead of a raw failure.
- Messages use `os.strerror()`; no new UI strings, so no new translations.

## Out of scope
Other #197 subtasks (FIFO handling, Disk Analyze threading, etc.).

## Task list
- [x] Task 1: Spec and plan
- [x] Task 2: Failing tests: dangling symlink, symlink to file, `"`/`\` names, cross-volume, non-macOS
- [x] Task 3: Implement lexists / no-resolve / argv / same-volume guard
- [x] Task 4: Update legacy test that expected the rename fallback on Linux
- [x] Task 5: Full test suite, no new failures
- [x] Task 6: grill-me audit
