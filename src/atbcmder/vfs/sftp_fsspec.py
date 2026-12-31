"""
Hardened fsspec SFTP filesystem.

fsspec's ``SFTPFileSystem`` connects inside its constructor using
``paramiko.AutoAddPolicy`` and never reads ``known_hosts``, so any host key is
accepted and credentials can be captured by a man-in-the-middle.  This
subclass verifies the server key against ``~/.ssh/known_hosts`` and applies the
TOFU policy from :mod:`atbcmder.vfs.sftp_vfs` *before* authenticating.
"""

from __future__ import annotations

import logging
import os
import weakref
from typing import Optional

import paramiko
from fsspec.implementations.sftp import SFTPFileSystem

from atbcmder.core.i18n import tr
from atbcmder.vfs.sftp_vfs import _ATBHostKeyPolicy, _known_hosts_path, get_ui_host_key_callback

logger = logging.getLogger(__name__)

HOST_KEY_MISMATCH_MSG = (
    "WARNING: the SSH host key for '{host}' does not match the key saved in "
    "~/.ssh/known_hosts (server offered {key_type} key {fp}). Someone may be "
    "intercepting the connection, so it was aborted. If the server key was "
    "changed on purpose, remove the old entry from known_hosts and reconnect."
)


def host_key_error_message(exc: BaseException) -> Optional[str]:
    """Return a translated user-facing message for a host key mismatch, else ``None``."""
    if not isinstance(exc, paramiko.BadHostKeyException):
        return None
    from atbcmder.vfs.sftp_vfs import fingerprint_sha256

    return tr(HOST_KEY_MISMATCH_MSG).format(  # i18n: dynamic
        host=exc.hostname, key_type=exc.key.get_name(), fp=fingerprint_sha256(exc.key)
    )


def make_verifying_client() -> paramiko.SSHClient:
    """Create an SSHClient that verifies host keys (known_hosts + TOFU prompt)."""
    client = paramiko.SSHClient()
    kh = _known_hosts_path()
    if os.path.isfile(kh):
        try:
            client.load_host_keys(kh)
        except (OSError, paramiko.SSHException) as exc:
            # An unreadable file must not degrade to "trust anything": unknown
            # keys still go through the TOFU prompt below.
            logger.warning("Could not load %s: %s", kh, exc)
    client.set_missing_host_key_policy(_ATBHostKeyPolicy(get_ui_host_key_callback()))
    return client


class ATBSFTPFileSystem(SFTPFileSystem):
    """``SFTPFileSystem`` that verifies the server host key before authentication."""

    # VFSManager decides which connections are reused; fsspec would also return dead ones.
    cachable = False

    def _connect(self) -> None:
        logger.debug("Connecting to SFTP server %s", self.host)
        client = make_verifying_client()
        ssh_kwargs = dict(self.ssh_kwargs)
        key_file = ssh_kwargs.get("key_filename")
        if key_file and ssh_kwargs.get("password") and not os.path.isfile(key_file):
            # paramiko would stop at the missing file and never try the password.
            logger.warning("Private key %s not found, using the password", key_file)
            del ssh_kwargs["key_filename"]
        try:
            client.connect(self.host, **ssh_kwargs)
            ftp = client.open_sftp()
        except paramiko.BadHostKeyException as exc:
            client.close()
            raise ConnectionError(host_key_error_message(exc)) from exc
        except BaseException:
            client.close()
            raise
        self.client = client
        self.ftp = ftp
        # paramiko leaves the connection open when nobody uses it any more. Files opened from
        # this filesystem hold ``ftp`` too, so they stay readable for as long as they are open.
        weakref.finalize(ftp, client.close).atexit = False
