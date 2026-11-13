# Spec: Issue #198 — Delete worker trash-error classification and skipped counts

## Problem
`DeleteWorker._is_trash_unavailable_error` matched `trash`, `volume`, `support` in `str(exc)`, which embeds the path. A permission error under `/Volumes/...` or `~/Library/Application Support/...` was offered permanent deletion. Skipped items were counted as deleted.

## Design
Classification order (`_is_trash_unavailable_error(exc, path="")`):
1. `TrashUnavailableError` (new, raised when no trash backend exists) -> True.
2. `send2trash.exceptions.TrashPermissionError` (trash dir cannot be created on that volume) -> True.
3. Any other `PermissionError` -> False (real error).
4. `OSError` with errno in {ENOTSUP, EOPNOTSUPP, EXDEV, ENOSYS} -> True; any other errno -> False.
5. Errno-less errors (macOS NSFileManager via send2trash raises `OSError(localizedFailureReason)`): remove the path, its basename and every quoted segment (“…”, "…", '…') from the message, normalise curly apostrophes, then match only narrow phrases ("no trash", "doesn't have a trash", "does not support", "not supported", "没有废纸篓", "不支持", ...). Bare words like "trash", "volume", "support" never match.

Completion: `deleted` and `skipped` counters. No errors -> `finished(True, "Deleted %d item(s)")` or, with skips, `"Deleted %d item(s), skipped %d"`. Skipped items are not counted as deleted.

## Decisions
- Kept a message-based fallback because the macOS send2trash backend provides no errno; stripping path-derived text satisfies the "never match the path" requirement.
- Original Double Commander asks "delete directly?" on any trash failure; issue scope requires narrower classification, so we follow the issue.
- Real SMB/exFAT verification cannot be done in this automated run; noted in the PR.

## Task list
- [x] Task 1: Failing tests for trash-error classification (permission errors on /Volumes, Application Support, trash-named paths; genuine ENOTSUP/EXDEV/TrashPermissionError/macOS "no trash" messages)
- [x] Task 2: Failing tests for deleted/skipped completion counts
- [x] Task 3: Rewrite `_is_trash_unavailable_error` to use exception type / errno, with a path-stripped narrow-phrase fallback for errno-less macOS NSFileManager errors
- [x] Task 4: Count deleted and skipped items separately; translated completion message
- [x] Task 5: Add translations (zh_CN, zh_TW, ja, de, fr, es, ...) and recompile .mo
- [x] Task 6: Full test suite, grill audit
