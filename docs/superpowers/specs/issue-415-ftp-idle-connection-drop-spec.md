# Issue #415: FTP panels fail after the server drops an idle control connection

## Problem
Servers close idle control connections. Android FTP apps do it when the phone's screen turns
off, often silently; others first send `421 Timeout`. `ATBFTPFileSystem` keeps one ftplib control
connection per cached instance, and nothing reconnects. So the next listing, copy or delete fails
with `EOFError`, `ConnectionResetError`, `BrokenPipeError` or `421`, and every later one fails too.

## Root cause
- Neither fsspec's `FTPFileSystem` nor `ATBFTPFileSystem` checks the connection before use.
  `run_transfer()` / `_reset_connection()` replace it only after an interrupted transfer.
- fsspec's `ls()` catches every `ftplib.Error`. A `421` reply to the listing command becomes an
  `info()` fallback, which returns an empty listing for `/` (`cat_file` turns it into
  `FileNotFoundError`).

## Reference (Double Commander, `plugins/wfx/ftp/src/ftpfunc.pas`)
`FtpConnect` runs before every file-system operation. If `NetworkError` is true (`FSock.CanRead(0)`:
the idle control socket has something to read, so the server closed it or sent an unsolicited
reply), it logs `Network error detected, attempting to reconnect...` and runs `FtpLogin` again.
If that login fails, it reports `Connection lost, unable to reconnect!`.

## Design (`vfs/ftp_fsspec.py`)
- `_control_alive()`: DC's `NetworkError`. The connection is dead if there is no socket, the last
  reply was `421`, or the idle socket is readable (`select` with a 0 timeout).
- `_with_reconnect(op, moved=None)`: reconnects first if `_control_alive()` is false. If `op` then
  fails because the server closed the connection (`EOFError`, `ConnectionError`, `SSLEOFError`,
  or ftplib's last reply was `421`, including a 421 that fsspec swallowed), it reconnects and runs
  `op` once more. It does not retry if `moved()` reports file data already transferred. FTP error
  replies and a failed reconnect propagate unchanged. Only the outermost operation retries (a
  depth counter), so nested calls such as `mkdir` -> `exists` -> `ls` still retry once in total.
- `run_transfer(transfer, moved)` keeps its reset-after-interruption behaviour and now runs
  through `_with_reconnect`. `_reconnect()` (close + `_connect()`, raising) is shared with
  `_reset_connection()` (which only logs a failure).
- Wrapped: `ls`, `_rm`, `mkdir`, `rmdir`, `mv`, `cat_file`, `download_file`, `upload_file`,
  `ATBFTPFile._fetch_range`, `ATBFTPFile._upload_chunk`.
- When data has "moved": `download_file` once any block has arrived; `upload_file` and
  `_upload_chunk` once storbinary has read from the source (it reads only after the server
  accepted STOR/APPE). Reads into memory or a fresh spool (`cat_file`, `_fetch_range`) are retried
  even after data moved, because the partial data is discarded.
- FTPS: `ATBFTPSFileSystem._connect` already sends `AUTH TLS`, `PROT P` and passive mode. The
  plain-FTP `_connect` patch in `vfs_manager` keeps the custom encoding and passive mode.

## Edge cases
- Drop seen while idle (FIN, with or without a 421): handled before the operation, with no failed
  round trip.
- Drop seen only on the next command (EOF, reset, or a 421 reply): one retry.
- Drop mid-transfer after data moved: the error propagates. `run_transfer` has already replaced
  the connection, so the panel keeps working.
- Server rejects the new login: the `530` propagates.
- A timeout (peer gone without FIN/RST) is not treated as a drop. Reconnecting would only wait for
  another timeout.

## Tasks
- [x] Task 1: `MiniFTPServer` can drop control connections (idle / on next command / mid-transfer),
  reject logins, and speak AUTH TLS + PROT P. Failing tests first
- [x] Task 2: `_control_alive`, `_with_reconnect`, `_reconnect`; wrap fs/file operations
- [x] Task 3: `tests/vfs`, ruff, pyright gate
