"""
SFTP VFS driver using paramiko.

Security: SSH host key verification follows TOFU (Trust On First Use) model.
- Known hosts are loaded from ~/.ssh/known_hosts (shared with OpenSSH).
- Unknown hosts trigger a caller-supplied callback (e.g. a Qt confirmation dialog).
- Accepted keys are persisted back to ~/.ssh/known_hosts.
- Mismatched keys (possible MITM attack) always raise an exception; they are
  never silently accepted regardless of callback outcome.
"""

from __future__ import annotations

import errno
import functools
import hashlib
import logging
import os
import stat
import posixpath
import threading
from typing import Optional, Callable, Any, TypeVar, cast

from atbcmder.vfs.base_network import BaseNetworkVFS, VFSURL, RemoteEntry
from atbcmder.vfs.exceptions import VFSTransferCancelledError
from atbcmder.core.i18n import safe_tr, tr

logger = logging.getLogger(__name__)

F = TypeVar('F', bound=Callable[..., Any])

_KNOWN_HOSTS_LOCK = threading.Lock()
_BRIDGE_LOCK = threading.Lock()

_TRANSPORT_ERRNOS = frozenset({
    errno.EBADF,
    errno.ECONNABORTED,
    errno.ECONNREFUSED,
    errno.ECONNRESET,
    errno.EHOSTDOWN,
    errno.EHOSTUNREACH,
    errno.ENETDOWN,
    errno.ENETRESET,
    errno.ENETUNREACH,
    errno.EPIPE,
    errno.ESHUTDOWN,
    errno.ETIMEDOUT,
})

# Callback type: (hostname: str, fingerprint_sha256: str, key_type: str) -> bool
# Return True to accept and persist the key, False to reject.
HostKeyCallback = Callable[[str, str, str], bool]


def _default_host_key_callback(hostname: str, fingerprint: str, key_type: str) -> bool:
    """Reject unknown host keys by default (safe headless/non-UI mode)."""
    logger.warning(
        "Rejecting unknown SSH host key for %s (%s) fingerprint=%s. "
        "Provide a host_key_callback to allow interactive confirmation.",
        hostname, key_type, fingerprint,
    )
    return False


_ui_host_key_bridge = None


def get_ui_host_key_callback() -> HostKeyCallback:
    """Return a thread-safe Qt confirmation callback when QApplication is active with a UI,
    falling back to _default_host_key_callback in headless/test environments.
    """
    global _ui_host_key_bridge
    try:
        from PySide6.QtCore import QObject, Qt, QThread, Signal
        from PySide6.QtWidgets import QApplication, QMessageBox

        app = QApplication.instance()
        if app is None or os.environ.get("PYTEST_CURRENT_TEST"):
            return _default_host_key_callback

        with _BRIDGE_LOCK:
            if _ui_host_key_bridge is None:
                class _HostKeyBridge(QObject):
                    # Carries a per-call request dict so concurrent prompts from
                    # several worker threads never read each other's answer.
                    confirm_signal = Signal(object)

                    def __init__(self) -> None:
                        super().__init__()
                        self.moveToThread(app.thread())
                        self.confirm_signal.connect(
                            self._on_confirm_main,
                            Qt.ConnectionType.BlockingQueuedConnection,
                        )

                    def _PromptDialog(self, hostname: str, fingerprint: str, key_type: str) -> bool:
                        msg = tr(
                            "The authenticity of host '{host}' cannot be established.\n\n"
                            "Key type: {key_type}\n"
                            "Fingerprint: {fp}\n\n"
                            "Do you want to connect and trust this host?\n"
                            "The key will be saved to ~/.ssh/known_hosts."
                        ).format(host=hostname, key_type=key_type, fp=fingerprint)
                        parent = QApplication.activeModalWidget() or QApplication.activeWindow()
                        ret = QMessageBox.question(
                            parent,
                            tr("Unknown SSH Host Key"),
                            msg,
                            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                            QMessageBox.StandardButton.No,
                        )
                        return ret == QMessageBox.StandardButton.Yes

                    def _on_confirm_main(self, request: dict[str, Any]) -> None:
                        try:
                            request["decision"] = self._PromptDialog(
                                request["hostname"], request["fingerprint"], request["key_type"]
                            )
                        finally:
                            request["event"].set()

                    def ask(self, hostname: str, fingerprint: str, key_type: str) -> bool:
                        if QThread.currentThread() == app.thread():
                            return self._PromptDialog(hostname, fingerprint, key_type)
                        request: dict[str, Any] = {
                            "hostname": hostname,
                            "fingerprint": fingerprint,
                            "key_type": key_type,
                            "decision": False,
                            "event": threading.Event(),
                        }
                        self.confirm_signal.emit(request)
                        request["event"].wait(timeout=300)
                        return bool(request["decision"])

                _ui_host_key_bridge = _HostKeyBridge()

        return _ui_host_key_bridge.ask
    except Exception:  # no Qt bridge available (headless): use the non-interactive policy
        return _default_host_key_callback



def _known_hosts_path() -> str:
    """Return the path to the system ~/.ssh/known_hosts file."""
    from ..utils.path_utils import real_home
    return os.path.join(real_home(), ".ssh/known_hosts")


def fingerprint_sha256(key: Any) -> str:
    """Return an OpenSSH-style SHA-256 fingerprint (``SHA256:abc…``) for *key*."""
    import base64
    digest = hashlib.sha256(key.asbytes()).digest()
    return "SHA256:" + base64.b64encode(digest).rstrip(b"=").decode()


class _ATBHostKeyPolicy:
    """
    Custom Paramiko MissingHostKeyPolicy that implements TOFU.

    Behaviour:
    - Keys already in ~/.ssh/known_hosts  →  accepted silently (Paramiko
      verifies them before calling this policy, so we only ever see *missing*
      keys here, never mismatched ones).
    - Unknown key + callback returns True  →  key appended to known_hosts.
    - Unknown key + callback returns False →  SSHException raised (connection
      aborted).

    Note: Paramiko raises ``BadHostKeyException`` *before* calling any
    MissingHostKeyPolicy when a key is *present but wrong*.  That exception
    propagates normally and is therefore handled by the ``connect()`` caller —
    no special logic is needed here to protect against MITM.
    """

    def __init__(self, callback: HostKeyCallback) -> None:
        self._callback = callback

    def missing_host_key(self, client: Any, hostname: str, key: Any) -> None:
        import paramiko

        key_type = key.get_name()
        fingerprint = fingerprint_sha256(key)

        logger.info(
            "Unknown SSH host key for %s: %s %s", hostname, key_type, fingerprint
        )

        accepted = self._callback(hostname, fingerprint, key_type)
        if not accepted:
            raise paramiko.SSHException(
                safe_tr("SSH host key rejected for %s. Connection aborted.", hostname)
            )

        # Persist accepted key to ~/.ssh/known_hosts (OpenSSH-compatible)
        known_hosts = _known_hosts_path()
        try:
            with _KNOWN_HOSTS_LOCK:
                os.makedirs(os.path.dirname(known_hosts), mode=0o700, exist_ok=True)
                # Check if the key is already in the file (race-condition guard)
                existing_keys: set[str] = set()
                needs_newline = False
                if os.path.isfile(known_hosts):
                    with open(known_hosts, "r", encoding="utf-8", errors="replace") as fh:
                        content = fh.read()
                    existing_keys = {line.strip() for line in content.splitlines()}
                    needs_newline = bool(content) and not content.endswith("\n")

                # Build the known_hosts line: "<hostname> <key-type> <base64-key>"
                import base64 as _b64
                key_b64 = _b64.b64encode(key.asbytes()).decode()
                new_line = f"{hostname} {key_type} {key_b64}"
                if new_line not in existing_keys:
                    with open(known_hosts, "a", encoding="utf-8") as fh:
                        # Never glue the new entry onto an unterminated last line.
                        fh.write(("\n" if needs_newline else "") + new_line + "\n")
                logger.info("Saved host key for %s to %s", hostname, known_hosts)
        except OSError as exc:
            # Persistence failure is non-fatal: key accepted for this session only.
            logger.warning("Could not save host key to %s: %s", known_hosts, exc)

        # Let paramiko add the key to its in-memory cache so the session continues.
        client.get_host_keys().add(hostname, key_type, key)


def _is_transport_error(self_obj: Any, exc: BaseException) -> bool:
    """True when *exc* reflects a broken SSH/SFTP transport rather than a file error."""
    import paramiko

    if isinstance(
        exc,
        (paramiko.SSHException, paramiko.SFTPError, EOFError, ConnectionError, TimeoutError),
    ):
        return True
    if isinstance(exc, OSError) and exc.errno in _TRANSPORT_ERRNOS:
        return True
    ssh = getattr(self_obj, "_ssh", None)
    if ssh is not None:
        try:
            transport = ssh.get_transport()
            if transport is not None and not transport.is_active():
                return True
        except Exception:  # an unreadable transport counts as dead so the session reconnects
            return True
    return False


def _handle_sftp_errors(func: F) -> F:
    @functools.wraps(func)
    def wrapper(self: Any, *args: Any, **kwargs: Any) -> Any:
        import paramiko
        if not self._sftp:
            return False
        self.last_error = ""
        try:
            return func(self, *args, **kwargs)
        except (IOError, OSError, EOFError, paramiko.SSHException, paramiko.SFTPError) as e:
            logger.error("SFTP error in %s: %s", func.__name__, e)
            self.last_error = str(e)
            if _is_transport_error(self, e):
                self._connected = False
            return False
    return cast(F, wrapper)


class SFTPVFS(BaseNetworkVFS):
    """SFTP VFS driver backed by paramiko."""

    def __init__(
        self,
        url: VFSURL,
        password: str = "",
        host_key_callback: Optional[HostKeyCallback] = None,
        private_key: str = "",
        timeout: int = 0,
    ) -> None:
        super().__init__(url, password)
        if timeout > 0:
            self.CONNECT_TIMEOUT = timeout
        self._ssh = None   # type: Any
        self._sftp = None  # type: Any
        self._host_key_callback: HostKeyCallback = (
            host_key_callback or get_ui_host_key_callback()
        )
        # Path to an SSH private key file (overrides password auth when set).
        self._private_key: str = private_key or getattr(url, "private_key", "")

    @property
    def is_connected(self) -> bool:
        """Liveness check for SFTP connection."""
        if not self._connected or not self._ssh:
            return False
        transport = self._ssh.get_transport()
        if not transport or not transport.is_active():
            self._connected = False
            return False
        return True


    def connect(self) -> bool:
        try:
            from atbcmder.vfs.vfs_manager import ensure_paramiko_patched
            ensure_paramiko_patched()
            import paramiko
        except ImportError as exc:
            raise ImportError(
                tr("paramiko is required for SFTP. Install with: conda install -n ATBCmder paramiko")
            ) from exc

        try:
            self._ssh = paramiko.SSHClient()
            # Load system known_hosts first so already-trusted keys are verified
            # by paramiko before our policy is even consulted.
            try:
                self._ssh.load_system_host_keys()
            except Exception:
                logger.warning("Could not load system SSH host keys", exc_info=True)
            # Also load the user known_hosts file (may differ from system-wide one)
            kh = _known_hosts_path()
            with _KNOWN_HOSTS_LOCK:
                if os.path.isfile(kh):
                    try:
                        self._ssh.load_host_keys(kh)
                    except Exception as exc:
                        logger.warning("Could not load %s: %s", kh, exc)

            # SECURITY: Use our TOFU policy instead of WarningPolicy /
            # AutoAddPolicy.  Unknown keys are never silently accepted; the
            # caller must supply a host_key_callback that prompts the user.
            self._ssh.set_missing_host_key_policy(
                _ATBHostKeyPolicy(self._host_key_callback)
            )

            user = self._url.user or ""
            pw = self._password or ""
            port = self._port or 22

            connect_kwargs: dict[str, Any] = {
                "hostname": self._url.host,
                "port": port,
                "username": user,
                "timeout": self.CONNECT_TIMEOUT,
            }
            # Issue 2: prefer private-key auth when a key file is configured.
            if self._private_key and os.path.isfile(self._private_key):
                connect_kwargs["key_filename"] = self._private_key
                # Still supply password for encrypted keys or password fallback.
                if pw:
                    connect_kwargs["password"] = pw
            else:
                connect_kwargs["password"] = pw

            self._ssh.connect(**connect_kwargs)
            self._sftp = self._ssh.open_sftp()
            self._connected = True
            return True
        except Exception as e:
            from atbcmder.vfs.sftp_fsspec import host_key_error_message
            logger.error("SFTP connect error: %s", e)
            self.last_error = host_key_error_message(e) or str(e)
            self.close()
            self._connected = False
            return False

    def close(self) -> None:
        if self._sftp:
            try:
                self._sftp.close()
            except Exception as e:  # best-effort teardown; the process/stream may already be gone
                logger.debug("SFTP close error: %s", e)
            self._sftp = None
        if self._ssh:
            try:
                self._ssh.close()
            except Exception as e:  # best-effort teardown; the process/stream may already be gone
                logger.debug("SFTP close error: %s", e)
            self._ssh = None
        self._connected = False

    def _attr_to_entry(self, attr: Any, base_path: str) -> RemoteEntry:
        # map st_mode to is_dir, size, mtime
        is_dir = stat.S_ISDIR(attr.st_mode) if attr.st_mode is not None else False
        is_link = stat.S_ISLNK(attr.st_mode) if attr.st_mode is not None else False
        size = attr.st_size if attr.st_size is not None else -1
        mtime = float(attr.st_mtime) if attr.st_mtime is not None else 0.0
        mode = attr.st_mode if attr.st_mode is not None else 0

        name = attr.filename or ""
        if name == "/":
            full = "/"
        elif name:
            full = f"{base_path.rstrip('/')}/{name}"
        else:
            full = base_path

        return RemoteEntry(
            name=name,
            path=full,
            is_dir=is_dir,
            is_link=is_link,
            size=size if not is_dir else -1,
            mtime=mtime,
            mode=mode,
        )

    def listdir(self, path: str = "") -> list[RemoteEntry]:
        import paramiko
        self.last_error = ""
        if not self._sftp:
            return []
        remote = path or self._url.path
        if not remote:
            remote = "/"

        entries: list[RemoteEntry] = []
        try:
            for attr in self._sftp.listdir_attr(remote):
                if attr.filename in (".", ".."):
                    continue
                entries.append(self._attr_to_entry(attr, remote))
            return entries
        except (IOError, OSError, paramiko.SSHException) as e:
            logger.error("SFTP listdir error for %s: %s", remote, e)
            self.last_error = str(e)
            return []

    def stat(self, path: str) -> Optional[RemoteEntry]:
        import paramiko
        self.last_error = ""
        if not self._sftp:
            return None
        path = posixpath.normpath(path or "/")
        try:
            # lstat: a symbolic link is reported as a link (never as its target),
            # so recursive transfers and deletes cannot follow it.
            attr = self._sftp.lstat(path)
            # paramiko stat does not set filename, so we set it manually
            attr.filename = posixpath.basename(path) or "/"
            entry = self._attr_to_entry(attr, posixpath.dirname(path))
            if entry.is_link:
                # Keep is_dir/size of the target so navigating into a linked
                # folder still works; a dangling link stays a non-directory.
                try:
                    target = self._sftp.stat(path)
                except (IOError, OSError, paramiko.SSHException):
                    target = None
                if target is not None and target.st_mode is not None:
                    entry.is_dir = stat.S_ISDIR(target.st_mode)
                    if entry.is_dir:
                        entry.size = -1
                    elif target.st_size is not None:
                        entry.size = target.st_size
            return entry
        except (IOError, OSError, paramiko.SSHException) as e:
            logger.error("SFTP stat error for %s: %s", path, e)
            self.last_error = str(e)
            return None

    @_handle_sftp_errors
    def download(
        self,
        remote_path: str,
        local_path: str,
        progress_callback: Optional[Callable[[int, int], None]] = None,
    ) -> bool:
        """Download *remote_path* to *local_path*.

        Issue 3: *progress_callback(bytes_transferred, total_bytes)* is called
        periodically by paramiko during the transfer, allowing the caller
        (e.g. NetworkTransferWorker) to update live progress.
        """
        try:
            self._sftp.get(remote_path, local_path, callback=progress_callback)
            return True
        except VFSTransferCancelledError:
            self.last_error = "Cancelled"
            if os.path.exists(local_path):
                try:
                    os.unlink(local_path)
                except OSError:  # best-effort cleanup; the operation's own result is already reported
                    pass
            return False

    @_handle_sftp_errors
    def upload(
        self,
        local_path: str,
        remote_path: str,
        progress_callback: Optional[Callable[[int, int], None]] = None,
    ) -> bool:
        """Upload *local_path* to *remote_path*.

        Issue 3: *progress_callback(bytes_transferred, total_bytes)* is called
        periodically by paramiko during the transfer.
        """
        try:
            self._sftp.put(local_path, remote_path, callback=progress_callback)
            return True
        except VFSTransferCancelledError:
            self.last_error = "Cancelled"
            try:
                self._sftp.remove(remote_path)
            except Exception:  # best-effort cleanup; the operation's own result is already reported
                logger.debug("Could not remove partial remote file %s", remote_path, exc_info=True)
            return False

    @_handle_sftp_errors
    def rmdir(self, path: str) -> bool:
        self._sftp.rmdir(path)
        return True

    @_handle_sftp_errors
    def remove(self, path: str) -> bool:
        self._sftp.remove(path)
        return True

    @_handle_sftp_errors
    def mkdir(self, path: str) -> bool:
        self._sftp.mkdir(path)
        return True

    @_handle_sftp_errors
    def rename(self, old_path: str, new_path: str) -> bool:
        self._sftp.rename(old_path, new_path)
        return True