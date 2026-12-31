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

Servers also drop idle control connections, often silently: Android FTP apps when the phone's
screen turns off, others with a ``421`` timeout (issue #415).  Like Double Commander's
``FtpConnect``, every operation first checks the control connection and logs in again if the
server closed it; an operation that still finds it dead is retried once on a new connection,
but never once file data has moved, so a partial transfer is not repeated.

One instance, and its single ftplib control connection, is shared by every thread that
browses the server (VFSManager caches one per server), and ftplib is not thread-safe. Each
operation holds the instance's lock for as long as it uses the connection, so commands from
two threads never interleave. A long copy instead runs on a connection of its own
(:meth:`ATBFTPFileSystem.open_background_connection`), like Double Commander's background
``ThreadCon``, so listings never wait behind it.
"""

from __future__ import annotations

import ftplib
import logging
import select
import ssl
import tempfile
import threading
import uuid
from typing import IO, Any, Callable, Optional, cast

from fsspec.implementations.ftp import FTPFile, FTPFileSystem, TransferDone

logger = logging.getLogger(__name__)

ProgressCallback = Optional[Callable[[int], None]]

# The server closed the control connection, with or without a 421 goodbye.
_DROPPED = (EOFError, ConnectionError, ssl.SSLEOFError)


def _closed_by_server(ftp: ftplib.FTP, exc: Optional[BaseException] = None) -> bool:
    """Whether ``exc`` (or the last reply ftplib read) means the control connection is gone."""
    if isinstance(exc, _DROPPED):
        return True
    # A 421 reply means "service closing control connection"; fsspec may have wrapped it.
    return getattr(ftp, "lastresp", None) == "421"


class ATBFTPFileSystem(FTPFileSystem):
    """``FTPFileSystem`` that never sends ``REST`` to a server that does not support it."""

    # None until probed; per instance, since VFSManager keeps one instance per server.
    _rest_supported: Optional[bool] = None
    # Nesting depth of _with_reconnect: only the outermost operation reconnects and retries.
    # Changed only while holding _lock, so it counts the lock holder's operations alone.
    _op_depth = 0

    def __init__(
        self,
        *args: Any,
        passive_mode: Optional[bool] = None,
        control_encoding: str = "",
        **kwargs: Any,
    ) -> None:
        """``passive_mode`` and ``control_encoding`` are the saved connection's options.

        They are for archives stored on the server, whose filesystem fsspec creates itself.
        fsspec.open() keeps an argument named ``encoding``, so that name would not get here.
        """
        # Held for every use of the control connection; reentrant, as operations nest.
        self._lock = threading.RLock()
        # Read by _connect(), which super().__init__ calls.
        if passive_mode is not None:
            self._custom_passive = passive_mode
        if control_encoding:
            self._custom_encoding = control_encoding
        super().__init__(*args, **kwargs)

    def supports_rest(self) -> bool:
        """Whether the server restarts transfers at an offset (probed once, as DC does)."""
        with self._lock:
            if self._rest_supported is None:
                self._rest_supported = self._probe_rest()
            return self._rest_supported

    def open_background_connection(self) -> ATBFTPFileSystem:
        """Log in once more, with this instance's settings, for one long operation such as a copy.

        Double Commander does the same for background transfers (``ThreadCon``): panel
        listings on this connection then never wait behind a multi-minute download. The new
        instance shares this one's listing cache, so what the copy changes shows up in the
        panel. Login errors propagate; the caller falls back to this connection, as DC does.
        """
        fs = object.__new__(type(self))  # bypass fsspec's instance cache, which would return self
        # Settings VFSManager sets after construction; _connect() reads them while logging in.
        for name in ("_custom_encoding", "_custom_passive"):
            if name in self.__dict__:
                setattr(fs, name, self.__dict__[name])
        fs.__init__(*self.storage_args, **self.storage_options)
        # What fsspec's metaclass sets on a new instance; a token of its own, as it is another connection.
        fs.storage_args, fs.storage_options = self.storage_args, self.storage_options
        fs._fs_token_ = uuid.uuid4().hex
        fs.dircache = self.dircache
        fs._rest_supported = self._rest_supported
        return fs

    def logout(self) -> None:
        """Say goodbye and close the control connection (Double Commander's ``Logout``)."""
        with self._lock:
            try:
                self.ftp.quit()
            except (ftplib.Error, OSError, EOFError) as exc:
                logger.debug("FTP QUIT to %s failed: %s", self.host, exc)  # already gone
                self.ftp.close()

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

    def run_transfer(self, transfer: Callable[[], Any], moved: Optional[Callable[[], bool]] = None) -> Any:
        """Run one data transfer and keep the control connection usable afterwards.

        An FTP error reply was read by ftplib, so the connection is still in step. Anything
        else (cancellation from a callback, a socket error) can leave the final reply
        unread, so the connection is replaced before the exception propagates.

        A transfer that finds the control connection dropped is retried once (see
        :meth:`_with_reconnect`) unless ``moved()`` says file data was already transferred.
        """
        def _attempt() -> Any:
            try:
                return transfer()
            except ftplib.Error:
                raise
            except BaseException:
                self._reset_connection()
                raise

        return self._with_reconnect(_attempt, moved)

    def _with_reconnect(self, op: Callable[[], Any], moved: Optional[Callable[[], bool]] = None) -> Any:
        """Run ``op`` on a live control connection, reconnecting and retrying once after a drop.

        The connection is checked first, as Double Commander does before every operation.
        If ``op`` still fails because the server closed it, ``op`` runs once more on a new
        connection, unless ``moved()`` reports that file data was already transferred.
        FTP error replies propagate unchanged, and so does a failed reconnect.

        Other threads wait until ``op`` is done: ftplib cannot run two commands at once.
        """
        with self._lock:
            if self._op_depth:
                return op()  # nested in another operation, which handles the drop
            self._op_depth += 1
            try:
                if not self._control_alive():
                    logger.info("FTP control connection to %s was closed by the server; reconnecting", self.host)
                    self._reconnect()
                ftp = self.ftp
                try:
                    result = op()
                    if not _closed_by_server(ftp):
                        return result
                    # fsspec's ls() turns every ftplib error, 421 included, into a fallback listing.
                except BaseException as exc:
                    if not _closed_by_server(ftp, exc) or (moved is not None and moved()):
                        raise
                logger.info("FTP control connection to %s dropped; reconnecting to retry once", self.host)
                if self.ftp is ftp or not self._control_alive():  # run_transfer may have reconnected
                    self._reconnect()
                return op()
            finally:
                self._op_depth -= 1

    def _control_alive(self) -> bool:
        """Whether the idle control connection is still usable (Double Commander's ``NetworkError``).

        An idle connection has nothing to read; if it does, the server closed it or sent an
        unsolicited reply (a ``421`` goodbye), and the session is out of step either way.
        """
        ftp = self.ftp
        sock = getattr(ftp, "sock", None)
        if sock is None or _closed_by_server(ftp):
            return False
        try:
            readable, _, _ = select.select([sock], [], [], 0)
        except (OSError, ValueError):  # closed socket
            return False
        return not readable

    def _reconnect(self) -> None:
        """Replace the control connection with a new, logged-in one; errors propagate."""
        try:
            self.ftp.close()
        except Exception as exc:
            logger.debug("FTP close before reconnect failed: %s", exc)  # socket may already be gone
        self._connect()

    def _reset_connection(self) -> None:
        try:
            self._reconnect()
        except Exception as exc:
            logger.warning("FTP reconnect to %s after an interrupted transfer failed: %s", self.host, exc)

    # fsspec operations that use the control connection, made to survive a dropped one.

    def ls(self, path: str, detail: bool = True, **kwargs: Any) -> list:
        parent_ls = super().ls
        return cast(list, self._with_reconnect(lambda: parent_ls(path, detail=detail, **kwargs)))

    def _rm(self, path: str) -> None:
        parent_rm = super()._rm
        self._with_reconnect(lambda: parent_rm(path))

    def mkdir(self, path: str, create_parents: bool = True, **kwargs: Any) -> None:
        parent_mkdir = super().mkdir
        self._with_reconnect(lambda: parent_mkdir(path, create_parents=create_parents, **kwargs))

    def rmdir(self, path: str) -> None:
        parent_rmdir = super().rmdir
        self._with_reconnect(lambda: parent_rmdir(path))

    def mv(self, path1: str, path2: str, **kwargs: Any) -> None:
        parent_mv = super().mv
        self._with_reconnect(lambda: parent_mv(path1, path2, **kwargs))

    def download_file(self, rpath: str, lpath: str, progress: ProgressCallback = None) -> None:
        """Download ``rpath`` into the local file ``lpath`` with one plain ``RETR``.

        ``progress`` gets the byte count of each received block; raising from it cancels.
        """
        rpath = self._strip_protocol(rpath)
        received = 0
        with open(lpath, "wb") as out:
            def _write(data: bytes) -> None:
                nonlocal received
                received += len(data)
                out.write(data)
                if progress:
                    progress(len(data))

            self.run_transfer(
                lambda: self.ftp.retrbinary(f"RETR {rpath}", _write, blocksize=int(self.blocksize)),
                moved=lambda: received > 0,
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
                lambda: self.ftp.storbinary(f"STOR {rpath}", src, blocksize=int(self.blocksize), callback=_sent),
                moved=lambda: src.tell() > 0,  # storbinary reads a block only once STOR was accepted
            )
        self.invalidate_cache(self._parent(rpath))

    def cat_file(self, path: str, start: Optional[int] = None, end: Optional[int] = None, **kwargs: Any) -> bytes:
        # Retried even after data moved: it was read into memory and is discarded.
        return cast(bytes, self._with_reconnect(lambda: self._cat_file(path, start, end, **kwargs)))

    def _cat_file(self, path: str, start: Optional[int], end: Optional[int], **kwargs: Any) -> bytes:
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
        # Retried even after data moved: the block is read into memory (or a fresh spool).
        return cast(bytes, self.fs._with_reconnect(lambda: self._fetch(start, end)))

    def _fetch(self, start: int, end: int) -> bytes:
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
            except (ftplib.Error, OSError, EOFError):  # EOFError: the server hung up on ABOR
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
            lambda: self.fs.ftp.storbinary(cmd, self.buffer, blocksize=int(self.blocksize), rest=rest),
            moved=lambda: self.buffer.tell() > 0,
        )
        return True

    def close(self) -> None:
        try:
            super().close()
        finally:
            if self._spool is not None:
                self._spool.close()
                self._spool = None
