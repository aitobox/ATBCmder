# Plan: Issue #229 — FTPS certificate checks and exact credential matching

## Problem
- `ftplib.FTP_TLS()` without a context uses an unverified one, so any certificate is accepted.
- The fsspec FTPS panel path has the same default, drops `verify_ssl`, and does not re-issue `PROT P` on reconnect.
- Saved-password, private-key and option lookups ignored the port, and a URL without a user matched any saved user.
- Concurrent unknown-host-key prompts shared one `decision` attribute.
- A `known_hosts` file with no trailing newline got the new entry glued onto its last line.

## Design
- New `vfs/ftps_fsspec.py`: `ftps_ssl_context(verify_ssl)` (`ssl.create_default_context()` unless the user opted out) and
  `ATBFTPSFileSystem` (overrides `_connect` to pass the context and call `prot_p()` after every login).
- `FTPVFS.connect` and `VFSManager.get_fs` (ftps) use them; `verify_ssl` is passed through.
- `_credentials_match` / `_session_key_matches` in `vfs_manager.py`: exact scheme, host (case-insensitive), user and
  port (with scheme defaults). Used by `_resolve_password`, `_resolve_private_key` and `_resolve_connection_options`.
- `_HostKeyBridge` sends a per-call request dict (own event + decision) through `Signal(object)`.
- `missing_host_key` prefixes a newline when the existing file does not end with one.

No new user-visible strings, so no catalog changes.

## Task list
- [x] Task 1: Verifying FTPS context in the ftplib driver
- [x] Task 2: Hardened fsspec FTPS filesystem with `prot_p()` and `verify_ssl`
- [x] Task 3: Exact scheme/host/port/user credential matching
- [x] Task 4: Per-call host-key decisions
- [x] Task 5: known_hosts append starts on a new line
- [x] Task 6: Regression tests in `tests/codereview/20261114_issue229/`
- [x] Task 7: Full test suite and ruff
