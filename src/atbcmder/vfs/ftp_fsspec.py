"""
fsspec FTP filesystem that works with servers lacking ``REST`` (issue #411).

fsspec's ``FTPFile`` hands ``rest=<offset>`` to ftplib for every transfer, and ftplib sends
``REST <offset>`` whenever ``rest`` is not None, so even the first block of a download or
upload sends ``REST 0``.  Minimal servers (many Android FTP apps) do not implement ``REST``
and answer ``502 Command not recognized``: the listing works, every copy fails.

Like Double Commander's synapse client, this class sends ``REST`` only to start a transfer
mid-file, and only once the server has proved it honours it (``REST 1`` answered with 350).
Without it, mid-file reads come from one whole-file download spooled to a temporary file,
and later upload blocks use ``APPE``.  Copies between the server and the local disk use one
plain ``RETR``/``STOR`` per file (:meth:`download_file`, :meth:`upload_file`).
"""

from __future__ import annotations

import ftplib
import logging
import tempfile
from typing import IO, Any, Callable, Optional, cast

from fsspec.implementations.ftp import FTPFile, FTPFileSystem, TransferDone

logger = logging.getLogger(__name__)

ProgressCallback = Optional[Callable[[int], None]]


class ATBFTPFileSystem(FTPFileSystem):
    """``FTPFileSystem`` that never sends ``REST`` to a server that does not support it."""

    # None until probed; per instance, since fsspec caches one instance per server.
    _rest_supported: Optional[bool] = None

    def supports_rest(self) -> bool:
        """Whether the server restarts transfers at an offset (probed once, as DC does)."""
        if self._rest_supported is None:
            self._rest_supported = self._probe_rest()
        return self._rest_supported

    def _probe_rest(self) -> bool:
        try:
            # 202 "superfluous" means the marker is ignored; resuming there would corrupt data.
            if not self.ftp.sendcmd("REST 1").startswith("350"):
                return False
            self.ftp.sendcmd("REST 0")  # clear the marker so the next transfer starts at 0
            return True
        except (ftplib.error_perm, ftplib.error_reply) as exc:
            logger.info("FTP server %s does not support REST: %s", self.host, exc)
            return False

    def run_transfer(self, transfer: Callable[[], Any]) -> Any:
        """Run one data transfer and keep the control connection usable afterwards.

        An FTP error reply was read by ftplib, so the connection is still in step. Anything
        else (cancellation from a callback, a socket error) can leave the final reply
        unread, so the connection is replaced before the exception propagates.
        """
        try:
            return transfer()
        except ftplib.Error:
            raise
        except BaseException:
            self._reset_connection()
            raise

    def _reset_connection(self) -> None:
        try:
            self.ftp.close()
        except Exception as exc:
            logger.debug("FTP close before reconnect failed: %s", exc)  # socket may already be gone
        try:
            self._connect()
        except Exception as exc:
            logger.warning("FTP reconnect to %s after an interrupted transfer failed: %s", self.host, exc)

    def download_file(self, rpath: str, lpath: str, progress: ProgressCallback = None) -> None:
        """Download ``rpath`` into the local file ``lpath`` with one plain ``RETR``.

        ``progress`` gets the byte count of each received block; raising from it cancels.
        """
        rpath = self._strip_protocol(rpath)
        with open(lpath, "wb") as out:
            def _write(data: bytes) -> None:
                out.write(data)
                if progress:
                    progress(len(data))

            self.run_transfer(
                lambda: self.ftp.retrbinary(f"RETR {rpath}", _write, blocksize=int(self.blocksize))
            )

    def upload_file(self, lpath: str, rpath: str, progress: ProgressCallback = None) -> None:
        """Upload the local file ``lpath`` to ``rpath`` with one plain ``STOR``.

        ``progress`` gets the byte count of each sent block; raising from it cancels.
        """
        rpath = self._strip_protocol(rpath)

        def _sent(block: bytes) -> None:
            if progress:
                progress(len(block))

        with open(lpath, "rb") as src:
            self.run_transfer(
                lambda: self.ftp.storbinary(f"STOR {rpath}", src, blocksize=int(self.blocksize), callback=_sent)
            )
        self.invalidate_cache(self._parent(rpath))

    def cat_file(self, path: str, start: Optional[int] = None, end: Optional[int] = None, **kwargs: Any) -> bytes:
        if end is not None:
            return cast(bytes, super().cat_file(path, start, end, **kwargs))  # ranged: via ATBFTPFile
        if start and start > 0 and self.supports_rest():
            return cast(bytes, super().cat_file(path, start, None, **kwargs))
        data = cast(bytes, super().cat_file(path, None, None, **kwargs))  # start=None: no REST at all
        return data[start:] if start else data

    def _open(
        self,
        path: str,
        mode: str = "rb",
        block_size: Optional[int] = None,
        cache_options: Optional[dict] = None,
        autocommit: bool = True,
        **kwargs: Any,
    ) -> ATBFTPFile:
        path = self._strip_protocol(path)
        return ATBFTPFile(
            self,
            path,
            mode=mode,
            block_size=cast(Any, block_size or self.blocksize),
            tempdir=self.tempdir,
            autocommit=autocommit,
            cache_options=cache_options,
        )


class ATBFTPFile(FTPFile):
    """``FTPFile`` that sends ``REST`` only for mid-file transfers on servers that honour it."""

    fs: ATBFTPFileSystem
    _spool: Optional[IO[bytes]] = None

    def _fetch_range(self, start: int, end: int) -> bytes:
        if self._spool is None and start > 0 and not self.fs.supports_rest():
            self._spool = self._download_spool()
        if self._spool is not None:
            self._spool.seek(start)
            return self._spool.read(end - start)
        return self._retr_range(start, end)

    def _download_spool(self) -> IO[bytes]:
        """Fetch the whole file once, so a server without REST costs one download, not one per block."""
        spool = tempfile.TemporaryFile(prefix="atbcmder-ftp-")  # noqa: SIM115  # closed by ATBFTPFile.close()
        try:
            self.fs.run_transfer(
                lambda: self.fs.ftp.retrbinary(f"RETR {self.path}", spool.write, blocksize=int(self.blocksize))
            )
        except BaseException:
            spool.close()
            raise
        return spool

    def _retr_range(self, start: int, end: int) -> bytes:
        """fsspec's ranged read, minus the ``REST 0`` it sends for the first block."""
        out: list[bytes] = []
        total = 0

        def callback(data: bytes) -> None:
            nonlocal total
            total += len(data)
            if total > end - start:
                out.append(data[: (end - start) - total])
                if end < self.size:
                    raise TransferDone
            else:
                out.append(data)
            if total == end - start and end < self.size:
                raise TransferDone

        try:
            self.fs.ftp.retrbinary(
                f"RETR {self.path}", blocksize=int(self.blocksize), rest=start or None, callback=callback,
            )
        except TransferDone:
            try:
                # Stop the transfer; we have this block.
                self.fs.ftp.abort()
                self.fs.ftp.getmultiline()
            except (ftplib.Error, OSError):
                self.fs._reset_connection()
        except ftplib.Error:
            raise
        except BaseException:
            self.fs._reset_connection()
            raise
        return b"".join(out)

    def _upload_chunk(self, final: bool = False) -> bool:
        self.buffer.seek(0)
        if not self.offset:
            cmd, rest = f"STOR {self.path}", None
        elif self.fs.supports_rest():
            cmd, rest = f"STOR {self.path}", self.offset
        else:
            cmd, rest = f"APPE {self.path}", None
        self.fs.run_transfer(
            lambda: self.fs.ftp.storbinary(cmd, self.buffer, blocksize=int(self.blocksize), rest=rest)
        )
        return True

    def close(self) -> None:
        try:
            super().close()
        finally:
            if self._spool is not None:
                self._spool.close()
                self._spool = None
