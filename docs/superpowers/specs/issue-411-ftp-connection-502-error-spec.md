# Issue #411: FTP copy fails with "502 Command not recognized"

## Problem
Connecting to an Android FTP server works and the listing shows, but every copy fails with
`502 Command not recognized`.

## Root cause
Panels use fsspec's `FTPFileSystem`. Its `FTPFile` passes `rest=<offset>` to ftplib for every
transfer, and ftplib sends `REST <offset>` whenever `rest is not None`, so even the first block
sends `REST 0`. Minimal servers (Android apps built on SwiFTP among them) do not implement `REST`
and reply 502, which ftplib raises as `error_perm`. Both directions fail:
- download: `FTPFile._fetch_range(0, n)` -> `RETR` with `REST 0`
- upload: `FTPFile._upload_chunk()` -> `STOR` with `REST 0` (then `REST <offset>` per chunk)

## Reference (Double Commander, synapse `ftpsend.pas`)
At login it probes `REST 1` and accepts resume only on a 350 reply (`FCanResume`). It sends `REST`
only when resuming and the server supports it, and appends with `APPE`. It never sends `REST` for a
plain whole-file transfer.

## Design
New `vfs/ftp_fsspec.py` with `ATBFTPFileSystem(FTPFileSystem)`, registered for `ftp://`.
`ATBFTPSFileSystem` now derives from it.
- `supports_rest()`: lazy, cached per instance probe `REST 1` -> 350 (then `REST 0`), as in DC.
- `ATBFTPFile._fetch_range`: never sends `REST 0`; for `start > 0` without REST support it spools
  the whole file once (one plain `RETR`) into a temp file and serves ranges from it (linear, not
  one re-download per block).
- `ATBFTPFile._upload_chunk`: first block is a plain `STOR`; later blocks use `REST`+`STOR` when
  supported, else `APPE`.
- `cat_file`: no `REST 0`; slices locally when REST is unsupported.
- `download_file` / `upload_file`: one plain `RETR`/`STOR` per file with per-block progress, used
  by `stream_copy_file` for FTP <-> local copies (the reported case). An interrupted transfer
  (cancel, socket error) leaves a reply pending, so the control connection is reset; FTP reply
  errors leave it in sync and are re-raised unchanged.

## Edge cases
- Cancel mid-transfer: progress callback raises; connection reset; existing staging cleanup in
  `stream_copy_file` removes the partial target.
- Server replies `202` (superfluous) to `REST`: probe needs 350, so it counts as unsupported.
- Reconnect after interruption fails (network down): logged; the original error is raised.
- FTPS keeps its verified TLS context and `PROT P` (its `_connect` override is untouched).

## Tasks
- [ ] Task 1: Minimal REST-less FTP test server helper + failing regression tests
- [ ] Task 2: `ATBFTPFileSystem` / `ATBFTPFile` (REST probe, no REST 0, spool, APPE, cat_file)
- [ ] Task 3: Register for `ftp://`, base `ATBFTPSFileSystem` on it
- [ ] Task 4: `stream_copy_file` single-transfer fast paths for FTP <-> local with progress/cancel
- [ ] Task 5: Full test suite, ruff, pyright gate
