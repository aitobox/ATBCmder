# Plan: Issue #118 — Remote name path traversal

Spec: `docs/superpowers/specs/issue-118-remote-name-path-traversal-spec.md`
Tests: `tests/codereview/20261106_180000/test_remote_name_traversal.py`

1. RED: helper tests (safe/unsafe names, commonpath containment, Drive sanitizer) → implement `vfs/remote_names.py` → GREEN.
2. RED: worker test with fake VFS listing `../../evil`, `a/../../x`, `ok.txt` → only `ok.txt` lands inside dest, nothing outside, error recorded; VFS→VFS fake dest never receives escaping paths; remove recursion never removes them → patch `network_transfer.py` → GREEN.
3. RED: GDrive listdir with mocked `files().list()` returning `../../x` and `a/b` → names sanitized → patch → GREEN.
4. RED: zip with symlink members `/etc/passwd`, `../../outside`, and in-root `sub/target` → only in-root link created → patch `archive_drivers.py` → GREEN.
5. Add translations for `Skipped unsafe remote name: %s` via existing locale tooling; run focused + full suite.
