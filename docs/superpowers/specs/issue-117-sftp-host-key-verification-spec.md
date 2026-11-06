# Spec — Issue #117: SFTP host key verification (fsspec path)

## Problem
`VFSManager.get_fs("sftp://…")` built `fsspec.filesystem("sftp")`, which connects inside its
constructor with fsspec's default `AutoAddPolicy`. The follow-up TOFU code looked for `fs.ssh`
(fsspec's attribute is `client`) and swallowed all errors, so it never ran — any host key was
accepted and the password was sent to whoever answered. Chained URLs (`zip://::sftp://…`)
had the same hole because fsspec instantiates the target filesystem itself.

## Design
- New module `vfs/sftp_fsspec.py`: `ATBSFTPFileSystem(SFTPFileSystem)` overrides `_connect()`:
  1. `SSHClient()`; `load_system_host_keys()` + load `~/.ssh/known_hosts`.
  2. `set_missing_host_key_policy(_ATBHostKeyPolicy(get_ui_host_key_callback()))` **before** `connect()`,
     so verification happens before any credential is sent.
  3. `BadHostKeyException` → `ConnectionError` with a translated MITM warning; any failure closes the client
     and propagates (nothing swallowed).
- Registration: at `vfs_manager` import, register the lazy class path for `sftp` and `ssh` with fsspec
  (`clobber=True`) — no paramiko import cost at startup — so chained/`fsspec.open` paths use it too.
  `get_fs` instantiates `ATBSFTPFileSystem` directly for `sftp`.
- Remove the dead `getattr(fs, "ssh")` block.
- `SFTPVFS.connect` records `last_error` (translated mismatch message) instead of only logging.
- Decision (≥90%): override `_connect` rather than pass fsspec's `host_key_policy` kwarg, because that kwarg
  only exists in recent fsspec (`pyproject` allows ≥2024.2.0) and does not load known_hosts.

## Out of scope
`tr() %` formatting cleanup in the policy (#125), other credential issues (#119/#120).

## Task list
- [x] Task 1: Failing tests (stub server: unknown host rejected before auth, known key accepted, mismatch hard-fails, TOFU accept persists, registry/chained target uses ATB class)
- [x] Task 2: `ATBSFTPFileSystem` + registration, wire into `get_fs`, drop dead block
- [x] Task 3: Surface errors in `SFTPVFS.connect` (`last_error`)
- [x] Task 4: Update obsolete legacy test; translations for new string in 31 locales + .mo
- [x] Task 5: Focused + full test suite; grill audit
