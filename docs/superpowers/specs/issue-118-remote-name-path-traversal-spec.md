# Spec: Issue #118 — Remote file names can write outside the destination

## Problem
Remote listings (FTP MLSD, Google Drive, WebDAV, ...) are server/user controlled. `NetworkTransferWorker`
joined `entry.name` onto the destination after filtering only `.`/`..`, so a name such as `../../.zshrc`
or `a/../../x` escaped the local download folder (and the remote destination for VFS→VFS copies; the
move/overwrite delete recursion could also climb out). Google Drive allows `/` in names. ZIP symlink
members were created with arbitrary absolute / `../` targets.

## Design (autonomous decisions, confidence ≥ 90%)
1. New `atbcmder/vfs/remote_names.py`:
   - `is_safe_remote_name(name)`: rejects empty, `.`, `..`, NUL, `/`, `os.sep`/`os.altsep`, drive-qualified names.
   - `safe_local_child(dest_dir, name)`: returns the joined path only if the name is safe **and**
     `os.path.commonpath` of the normalised absolute paths stays inside `dest_dir`; else `None`.
   - `sanitize_display_name(name)`: for backends where separators are legal in names (Drive): replaces
     `/` and `\` with `_`, maps `.`/`..`/empty to `_`-prefixed names, strips NUL.
2. `NetworkTransferWorker`: VFS→local, VFS→VFS, VFS scan and VFS remove recursions skip unsafe entries
   and record a translated error (`tr("Skipped unsafe remote name: %s")`). VFS→local also verifies the
   final path via `safe_local_child`.
3. `GDriveVFS.listdir`: display names pass through `sanitize_display_name` before duplicate
   disambiguation, so Drive files named `a/b` stay reachable as `a_b`.
4. `ZipDriver.extract_member`: symlink targets that are absolute or resolve (relative to the link's
   directory) outside the realpath of the extraction root are skipped and logged via `logging.warning`.
   Tar already uses `filter='data'`; 7z already validates member destinations.

## Out of scope
Other Epic #108 subtasks; the fsspec stream-copy walk (it uses `basename()` of driver paths).

## Task list
- [x] Task 1: `remote_names` helper + unit tests
- [x] Task 2: Guard NetworkTransferWorker recursions (download, vfs→vfs, scan, remove) + tests with malicious FTP-style mock
- [x] Task 3: Sanitize Google Drive display names + test with mocked service
- [x] Task 4: Skip escaping ZIP symlinks with warning + zip fixture tests
- [x] Task 5: i18n for new message (31 locales) + full suite + grill-me audit
