# Plan: Network transfer symlink and recursive-delete safety (#227)

Tests: `tests/codereview/20261114_issue227/test_network_symlink_safety.py` with a tree-aware
fake VFS (`TreeVFS`: directory rename moves children, `rmdir` refuses non-empty, entries can be
links, `listdir` can be told to fail and set `last_error`).

## Chunk 1 - backends (Tasks 1-2)
1. Write tests: SFTP `stat` on a link (mock `_sftp.lstat`/`stat`), `rmtree` on a link calls
   `remove` only, Dropbox/GDrive/WebDAV `rmdir` refuse non-empty and failed listing (patch
   `listdir`/`stat`/`remove`). Run -> fail.
2. Implement `BaseNetworkVFS._require_empty_dir`, link-safe `rmtree`, backend `rmdir`, SFTP `stat`.
3. Run -> pass.

## Chunk 2 - transfer worker (Tasks 3-6)
1. Tests: local dir containing link to outside dir moved to VFS (outside untouched, link
   reported); VFS dir containing a link-to-dir moved to local (not descended, source link kept);
   overwrite onto remote link-to-dir removes link only; move with a skipped child keeps the
   source dir; failing listdir keeps source dir; file onto local/remote dir -> mismatch, dir kept;
   same-backend move overwrite with failing rename keeps target; success replaces target.
2. Implement in `vfs/network_transfer.py`: `_list_vfs_dir`, `_is_remote_dir_link`, bool returns,
   mismatch checks, aside-rename move, link-safe `_remove_vfs_recursive`.
3. elevated_helper `_prepare_target` EISDIR + test.
4. Run new tests + existing network/elevated tests.

## Chunk 3 - finish (Task 7)
`scripts.sync_catalogs`, translate new msgids (zh_CN etc. via existing catalogs workflow),
full suite, ruff.
