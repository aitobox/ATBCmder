# Spec: Network transfer symlink and recursive-delete safety (#227)

## Problem
Network transfers (`vfs/network_transfer.py`) and the elevated helper can delete data that
was never copied: recursion follows symlinks, cloud `rmdir` is recursive, a failed WebDAV
listing looks empty, "overwrite" of a file onto a directory removes the directory, and a
same-backend move deletes the target before the rename.

## Design decisions
1. **SFTP `stat` uses `lstat`.** A link reports `is_link=True`; `is_dir` still reflects the
   link target (followed with `stat`) so panel navigation into linked folders keeps working.
   A dangling link is a non-directory link.
2. **Transfer recursion never descends into a link.**
   - Local source (`local -> VFS`): `os.path.islink` is checked first. A link to a file is
     uploaded as its content (remote backends cannot store links); a link to a directory
     or a dangling link is skipped and reported. A move unlinks only the link.
   - Remote source (`VFS -> local`, `VFS -> VFS`): an entry with `is_link` and `is_dir` is
     skipped and reported; a link to a file is downloaded as content, and a move removes the
     link itself (`remove`).
   - The VFS size scan does not descend into links either.
3. **Link-safe recursive removal.** `_remove_vfs_recursive` and `BaseNetworkVFS.rmtree`
   remove a link with `remove()` and never list it. `_remove_vfs_recursive` returns success.
4. **`rmdir` refuses non-empty directories** on Dropbox, Google Drive and WebDAV via a shared
   `BaseNetworkVFS._require_empty_dir()` that also refuses when the listing failed
   (`last_error` set by `listdir`) or the path is not a directory.
   `rmtree` keeps its recursive behaviour (used by explicit delete).
5. **A move removes a source directory only when its whole subtree transferred.** The
   recursive helpers return `True` only when the entry was fully copied/moved; skipped
   children, unsafe names, errors, failed listings or cancellation return `False`, and the
   source directory is then kept (no error spam for an intentional skip).
   Remote listings are checked through `_list_vfs_dir`, which clears `last_error` first and
   treats a set `last_error` as a failed listing.
6. **Type mismatch instead of deletion.** A file (or link) onto an existing real directory is
   reported as "Cannot overwrite directory '%s' with non-directory '%s'" before any conflict
   prompt, in VFS->local, local->VFS, VFS->VFS and the same-backend move. A directory onto an
   existing remote file is reported as "Cannot overwrite non-directory '%s' with directory '%s'".
   `elevated_helper._prepare_target` raises `EISDIR` for a non-directory onto a real directory.
7. **Same-backend move never deletes the target first.** On "overwrite", the target is renamed
   aside to a free hidden name, the source is renamed into place, and only then is the aside
   copy removed (link-safe). If the rename fails, the aside copy is renamed back.

## Out of scope
Local->local transfers (already link-preserving and `os.rmdir` is non-recursive), FTP/Samba
backends beyond the shared base helpers, follow-links option plumbing.

## Task list
- [x] Task 1: SFTP `stat` via `lstat` with link-target `is_dir`
- [x] Task 2: `BaseNetworkVFS._require_empty_dir` + link-safe `rmtree`; Dropbox/GDrive/WebDAV `rmdir` refuse non-empty / failed listing
- [x] Task 3: Transfer recursion skips directory links (local and remote), scan skips links, link-safe `_remove_vfs_recursive`
- [x] Task 4: Move removes a source directory only when its subtree fully transferred
- [x] Task 5: File-over-directory type mismatch in network_transfer and elevated_helper
- [x] Task 6: Same-backend move renames the target aside instead of deleting it first
- [x] Task 7: Regression tests with fake VFS (symlinks, skipped children, failing listdir); i18n catalog sync; full suite + ruff
