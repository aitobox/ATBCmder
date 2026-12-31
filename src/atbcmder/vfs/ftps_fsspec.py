"""
Hardened FTPS support shared by the ftplib driver and the fsspec panel path.

``ftplib.FTP_TLS()`` built without a context uses an *unverified* one
(``CERT_NONE``, no hostname check), so a man-in-the-middle certificate is
accepted and the login password goes to the attacker.  fsspec's
``FTPFileSystem(tls=True)`` has the same default and also drops the
``verify_ssl`` option.  This module builds a verifying context unless the user
explicitly opted out, and protects the data channel (``PROT P``) on every
(re)connect.
"""

from __future__ import annotations

import ftplib
import ssl
from typing import Any

from atbcmder.vfs.ftp_fsspec import ATBFTPFileSystem


def ftps_ssl_context(verify_ssl: bool = True) -> ssl.SSLContext:
    """Return the TLS context for an FTPS connection.

    Certificates and host names are verified unless ``verify_ssl`` is False
    (the per-connection "Verify SSL certificate" option).
    """
    if verify_ssl:
        return ssl.create_default_context()
    return ssl._create_unverified_context()


class ATBFTPSFileSystem(ATBFTPFileSystem):
    """Explicit-TLS fsspec FTP filesystem that verifies the server certificate."""

    def __init__(
        self,
        *args: Any,
        verify_ssl: bool = True,
        passive_mode: bool = True,
        control_encoding: str = "",
        **kwargs: Any,
    ) -> None:
        # Same as ``encoding``, for callers that go through fsspec.open(): it keeps an
        # ``encoding`` argument for itself instead of passing it to the filesystem.
        if control_encoding:
            kwargs["encoding"] = control_encoding
        # Set before super().__init__, which calls _connect().
        self._verify_ssl = bool(verify_ssl)
        self._passive_mode = bool(passive_mode)
        kwargs["tls"] = True
        super().__init__(*args, **kwargs)

    def _connect(self) -> None:
        encoding = getattr(self, "_custom_encoding", None) or self.encoding
        passive = getattr(self, "_custom_passive", self._passive_mode)
        self.ftp = ftplib.FTP_TLS(
            context=ftps_ssl_context(self._verify_ssl),
            timeout=self.timeout,
            encoding=encoding,
        )
        self.ftp.connect(self.host, self.port)
        self.ftp.login(*self.cred)
        # Encrypt the data channel too, also after a reconnect.
        self.ftp.prot_p()
        self.ftp.set_pasv(bool(passive))
