# Spec: Transfer engines honor Rename answers and conflict policy (#226)

## Problem
`OverwriteDialog` answers `rename_copied`, `rename:<name>` and `auto_rename` are not
handled consistently by the three transfer engines (`worker/io_engine.py`,
`core/stream_copy_worker.py`, `vfs/network_transfer.py`); several fall through to an
overwrite of the existing target.

## Canonical semantics (from Double Commander `ufilesystemutil.pas`)
| Answer / policy | Meaning |
|---|---|
| `overwrite`, `overwrite_all` | Replace the target |
| `skip`, `skip_all`, `ignore` | Leave the target, skip the source |
| `rename_copied` / `RENAME_COPIED` | `fsourAutoRenameSource`: write the copy to the next free `name (N).ext` |
| `rename:<name>` | `fsourRenameSource`: write the copy to `<target dir>/<name>`; if that name is also taken, use its next free name (never overwrite silently) |
| `auto_rename` / `AUTO_RENAME_TARGET` | `fsourAutoRenameTarget`: move the existing target aside to its next free name, then write to the original name. If moving it aside fails, report an error and skip; the target is untouched |
| `cancel` | Abort |
| anything else | Skip |

`core/file_ops.py` deviated from Pascal in two places (it treated the `auto_rename`
answer as rename-copy and used the bare `rename:` name as a cwd-relative path); it is
aligned with the table above through the shared helpers.

## Design
- `core/copy_options.py`: `rename_answer_name(answer)` extracts a safe basename;
  `rename_answer_target(dest, answer)` resolves it locally.
- `worker/io_engine.py`: handle `rename:<name>`, report failed target renames, unknown → skip.
- `core/stream_copy_worker.py`: handle `rename:<name>`, unknown → skip; `_safe_exists`
  falls back to `fs.exists` (and to "exists" if that raises) when `ls` fails and does
  not cache the failure; a non-local existing target is overwritten via a sibling
  staging file and a backup swap, so a failed copy never truncates the original.
- `vfs/network_transfer.py`: `_handle_conflict` returns `(action, path)` with actions
  `cancel|skip|overwrite|new`; it applies `CopyOptions.conflict_file`
  (OVERWRITE, SKIP, OVERWRITE_OLDER, RENAME_COPIED, AUTO_RENAME_TARGET) before prompting.
  `new` means the path is free and no overwrite handling is applied. All six callers use it.

## Out of scope
Directory-conflict handling and recursive deletes (#227), unreadable subtrees (#228).

## Task list
- [x] Task 1: Shared rename-answer helpers in `copy_options.py`
- [x] Task 2: Failing tests for each answer per engine
- [x] Task 3: Fix `io_engine.py` and align `file_ops.py`
- [x] Task 4: Fix `stream_copy_worker.py` (answers, ls fallback, remote staging)
- [x] Task 5: Fix `network_transfer.py` (answers + conflict policy at all six call sites)
- [x] Task 6: Full suite + ruff, no new failures
- [x] Task 7: Grill audit
