# atbcmder/vfs/session_cache.py
from __future__ import annotations

import logging
import threading
from typing import Any, Optional
from urllib.parse import quote, unquote

from atbcmder.vfs.base_network import BaseNetworkVFS, VFSURL, parse_vfs_url
from atbcmder.vfs.registry import create_driver

logger = logging.getLogger(__name__)


def _smb_share(path: str) -> str:
    """Return the share name in an SMB *path*, ready to compare (SMB ignores case)."""
    return unquote(path.strip("/").split("/", 1)[0]).lower()


class _VFSSessionCache:
    def __init__(self) -> None:
        self._sessions: dict[str, BaseNetworkVFS] = {}
        self._temp_passwords: dict[str, str] = {}
        self._temp_private_keys: dict[str, str] = {}
        self._temp_client_credentials: dict[str, tuple[str, str]] = {}
        self.last_error: str = ""
        self._lock = threading.Lock()

    def _get_key(self, url_obj: VFSURL) -> str:
        scheme = (url_obj.scheme or "").lower()
        if scheme in ("gdrive", "dropbox"):
            cloud_user = (url_obj.user or "").strip().lower()
            return f"{scheme}://{cloud_user}"
        user_part = f"{quote(url_obj.user, safe='')}@" if url_obj.user else ""
        host = (url_obj.host or "").lower()
        if host and ":" in host and not host.startswith("["):
            host = f"[{host}]"
        port = url_obj.port or BaseNetworkVFS.DEFAULT_PORTS.get(scheme, 0)
        if scheme == "smb":
            path_parts = [p for p in url_obj.path.split('/') if p]
            share = path_parts[0] if path_parts else ""
            return f"{scheme}://{user_part}{host}:{port}/{share}"
        return f"{scheme}://{user_part}{host}:{port}"

    @staticmethod
    def _account_of(key: str) -> str:
        """Return the part of a cache *key* that names the account: an SMB key ends in the share."""
        return key.rpartition("/")[0] if key.startswith("smb://") else key

    def register_temp_password(self, uri: str, password: str, *, only_replace: bool = False) -> None:
        """Use *password* for *uri* until the app quits, instead of any older one for that account.

        With *only_replace*, do nothing if this session knows no password for the account:
        one that was just saved need not be kept in memory as well.
        """
        url_obj = parse_vfs_url(uri)
        if url_obj:
            key = self._get_key(url_obj)
            account = self._account_of(key)
            with self._lock:
                # An open session counts too: its driver holds the password it logged in with.
                known = {k for k in (*self._temp_passwords, *self._sessions) if self._account_of(k) == account}
                if known or not only_replace:
                    self._temp_passwords.update(dict.fromkeys(known | {key}, password))

    def register_temp_private_key(self, uri: str, private_key: str, *, only_replace: bool = False) -> None:
        """Use *private_key* for *uri* until the app quits.

        An empty one drops the key used so far, also that of an open session, so only
        saved connections count. *only_replace* works as in :meth:`register_temp_password`.
        """
        url_obj = parse_vfs_url(uri)
        if url_obj:
            key = self._get_key(url_obj)
            with self._lock:
                if not only_replace or key in self._temp_private_keys or key in self._sessions:
                    self._temp_private_keys[key] = private_key

    def register_temp_client_credentials(self, uri: str, client_id: str, client_secret: str) -> None:
        url_obj = parse_vfs_url(uri)
        if url_obj:
            key = self._get_key(url_obj)
            with self._lock:
                self._temp_client_credentials[key] = (client_id, client_secret)

    def get_temp_client_credentials(self, key: str) -> tuple[str, str]:
        """Return the temporary (session-only) client credentials for *key*, or ('', '')."""
        with self._lock:
            return self._temp_client_credentials.get(key, ("", ""))


    # --- Issue 6: public accessor methods (avoids callers touching private attrs) ---

    def get_temp_password(self, key: str) -> str:
        """Return the temporary (session-only) password for *key*, or empty string."""
        with self._lock:
            return self._temp_passwords.get(key, "")

    def get_driver_password(self, key: str) -> str:
        """Return the password stored on an active driver for *key*, or empty string."""
        with self._lock:
            driver = self._sessions.get(key)
            if driver:
                pwd = getattr(driver, "_password", "") or ""
                if pwd:
                    return pwd
                url = getattr(driver, "_url", None)
                if url and getattr(url, "password", ""):
                    return url.password
        return ""

    def iter_temp_password_items(self) -> list[tuple[str, str]]:
        """Return a snapshot list of (key, password) pairs from _temp_passwords."""
        with self._lock:
            return list(self._temp_passwords.items())

    def iter_session_items(self) -> list[tuple[str, BaseNetworkVFS]]:
        """Return a snapshot list of (key, driver) pairs from _sessions."""
        with self._lock:
            return list(self._sessions.items())

    def get_temp_private_key(self, key: str) -> str:
        """Return the temporary (session-only) private key path for *key*, or empty string."""
        with self._lock:
            return self._temp_private_keys.get(key, "")

    def get_driver_private_key(self, key: str) -> str:
        """Return the private key path stored on an active driver for *key*, or empty string."""
        with self._lock:
            driver = self._sessions.get(key)
            if driver:
                pkey = getattr(driver, "_private_key", "") or ""
                if pkey:
                    return pkey
                url = getattr(driver, "_url", None)
                if url and getattr(url, "private_key", ""):
                    return url.private_key
        return ""

    def iter_temp_private_key_items(self) -> list[tuple[str, str]]:
        """Return a snapshot list of (key, private_key) pairs from _temp_private_keys."""
        with self._lock:
            return list(self._temp_private_keys.items())

    def session_key(self, uri: str) -> str:
        """Return the cache key a session for *uri* is stored under, or "" for a non-network URI."""
        url_obj = parse_vfs_url(uri)
        return self._get_key(url_obj) if url_obj else ""

    def get_session(self, uri: str) -> Optional[BaseNetworkVFS]:
        """Return the active connected driver for *uri*, or None (never blocks/connects)."""
        url_obj = parse_vfs_url(uri)
        if not url_obj:
            return None
        key = self._get_key(url_obj)
        with self._lock:
            driver = self._sessions.get(key)
            if driver and getattr(driver, "is_connected", False):
                return driver
        return None

    def get_or_connect(self, uri: str) -> Optional[BaseNetworkVFS]:
        self.last_error = ""
        url_obj = parse_vfs_url(uri)
        if not url_obj:
            return None

        scheme = (url_obj.scheme or "").lower()
        key = self._get_key(url_obj)
        if not url_obj.password:
            with self._lock:
                if key in self._temp_passwords:
                    url_obj.password = self._temp_passwords[key]

        if not url_obj.private_key:
            with self._lock:
                if key in self._temp_private_keys:
                    url_obj.private_key = self._temp_private_keys[key]

        # Look up password, private_key, and cloud client credentials from ConnectionManager
        # password is read via get_password(label) from keyring
        matched_conn = None
        share_conn = None  # SMB only: the saved connection for this very share
        cm: Any = None
        try:
            from atbcmder.vfs.connection_manager import ConnectionManager
            cm = ConnectionManager()
            for conn in cm.list_connections():
                conn_scheme = (conn.scheme or "").lower()
                if scheme in ("gdrive", "dropbox"):
                    is_match = (
                        conn_scheme == scheme and
                        ((conn.user or "").strip().lower() == (url_obj.user or "").strip().lower()
                         or not conn.user or not url_obj.user)
                    )
                else:
                    c_port = conn.port or BaseNetworkVFS.DEFAULT_PORTS.get(conn_scheme, 0)
                    u_port = url_obj.port or BaseNetworkVFS.DEFAULT_PORTS.get(scheme, 0)
                    is_match = (
                        conn_scheme == scheme and
                        (conn.host or "").lower() == (url_obj.host or "").lower() and
                        (conn.user == url_obj.user or (not conn.user and not url_obj.user)) and
                        c_port == u_port
                    )
                if not is_match:
                    continue
                if (scheme == "smb" and share_conn is None
                        and _smb_share(conn.remote_path) == _smb_share(url_obj.path)):
                    share_conn = conn
                if matched_conn is None:
                    matched_conn = conn
                conn_key = getattr(conn, "private_key", "")
                if not url_obj.private_key and conn_key:
                    url_obj.private_key = conn_key
                # The password saved with another key can be its passphrase: do not send that.
                if not url_obj.password and (conn is matched_conn or conn_key in ("", url_obj.private_key)):
                    pwd = cm.get_password(conn.label)  # reads from keyring
                    if pwd:
                        url_obj.password = pwd
                # An account can have several saved connections: keep looking for this SMB share,
                # and for a password or key that the first one does not store.
                if scheme in ("gdrive", "dropbox"):
                    break
        except Exception:
            logger.warning("Could not look up saved connection credentials", exc_info=True)

        with self._lock:
            if key in self._sessions:
                driver = self._sessions[key]
                if driver.is_connected:
                    return driver
                else:
                    del self._sessions[key]

        # Connect outside the lock to avoid blocking other threads
        kwargs: dict[str, Any] = {}
        if scheme == "sftp":
            try:
                from atbcmder.vfs.sftp_vfs import get_ui_host_key_callback
                kwargs["host_key_callback"] = get_ui_host_key_callback()
            except Exception:
                logger.warning("SFTP host key callback unavailable; using driver default policy", exc_info=True)
            if url_obj.private_key:
                kwargs["private_key"] = url_obj.private_key
            if matched_conn and getattr(matched_conn, "timeout", 0):
                kwargs["timeout"] = matched_conn.timeout
        elif scheme in ("ftp", "ftps"):
            if matched_conn:
                kwargs["passive"] = getattr(matched_conn, "passive_mode", True)
                if getattr(matched_conn, "encoding", ""):
                    kwargs["encoding"] = matched_conn.encoding
                if getattr(matched_conn, "timeout", 0):
                    kwargs["timeout"] = matched_conn.timeout
                if scheme == "ftps":
                    kwargs["verify_ssl"] = getattr(matched_conn, "verify_ssl", True)
        elif scheme == "smb":
            timeout_conn = share_conn or matched_conn
            if timeout_conn and getattr(timeout_conn, "timeout", 0):
                kwargs["timeout"] = timeout_conn.timeout
        elif scheme in ("webdav", "webdavs"):
            if matched_conn:
                kwargs["verify_ssl"] = getattr(matched_conn, "verify_ssl", True)
                if getattr(matched_conn, "timeout", 0):
                    kwargs["timeout"] = matched_conn.timeout
                saved_root = (getattr(matched_conn, "remote_path", "/") or "/").strip().rstrip("/") or "/"
                url_norm = (url_obj.path or "/").rstrip("/") or "/"
                if saved_root == "/" or url_norm == saved_root or url_norm.startswith(saved_root + "/"):
                    url_obj.path = saved_root

        if scheme in ("gdrive", "dropbox"):
            custom_cid = ""
            custom_sec = ""
            with self._lock:
                if key in self._temp_client_credentials:
                    custom_cid, custom_sec = self._temp_client_credentials[key]
            if not custom_cid and matched_conn:
                try:
                    if cm is None:
                        from atbcmder.vfs.connection_manager import ConnectionManager
                        cm = ConnectionManager()
                    custom_cid, custom_sec = cm.get_client_credentials(matched_conn.label)
                except Exception:
                    custom_cid = ""
                    custom_sec = ""
                if not custom_cid:
                    custom_cid = getattr(matched_conn, "custom_client_id", "")
                if not custom_sec:
                    custom_sec = getattr(matched_conn, "custom_client_secret", "")
            if custom_cid:
                kwargs["custom_client_id"] = custom_cid
            if custom_sec:
                kwargs["custom_client_secret"] = custom_sec

        driver = create_driver(url_obj, **kwargs)
        if driver and driver.connect():
            driver_to_close = None
            active_driver = driver
            with self._lock:
                # Double-check if another thread already connected while we were connecting
                if key in self._sessions:
                    existing = self._sessions[key]
                    if existing.is_connected:
                        driver_to_close = driver
                        active_driver = existing
                    else:
                        driver_to_close = existing
                        self._sessions[key] = driver
                        active_driver = driver
                else:
                    self._sessions[key] = driver
                    active_driver = driver

            if driver_to_close is not None:
                try:
                    driver_to_close.close()
                except Exception as exc:
                    logger.debug("Closing replaced VFS driver failed: %s", exc)  # driver may already be closed
            return active_driver

        if driver:
            self.last_error = getattr(driver, "last_error", "") or ""
            try:
                driver.close()
            except Exception as exc:
                logger.debug("Closing failed VFS driver failed: %s", exc)  # driver may already be closed
        return None

    def disconnect(self, uri: str, _from_manager: bool = False) -> None:
        """Close the cached session for *uri*.

        ``_from_manager`` is set by ``VFSManager.remove_from_cache`` to avoid
        mutual recursion between the two caches.
        """
        url_obj = parse_vfs_url(uri)
        if not url_obj:
            return
        key = self._get_key(url_obj)
        with self._lock:
            driver = self._sessions.pop(key, None)
        if driver:
            try:
                driver.close()
            except Exception as exc:
                logger.debug("Closing disconnected VFS driver failed: %s", exc)  # driver may already be closed

        if _from_manager:
            return

        # Step 2: Also evict and release fsspec handles in VFSManager to keep caches in sync
        try:
            from atbcmder.vfs.vfs_manager import VFSManager
            vm = VFSManager.get_instance()
            vm.remove_from_cache(uri, _from_session=True)
            vm.close_archives_backed_by(uri)
        except Exception as exc:
            logger.debug("VFSManager cache eviction failed for %s: %s", uri, exc)  # VFSManager cache eviction is best-effort

    def disconnect_key(self, key: str, uri: str = "") -> None:
        """Close the session stored under cache *key* (from :meth:`iter_session_items`).

        *uri* is any URI on that session; it lets VFSManager release its handles too.
        """
        with self._lock:
            driver = self._sessions.pop(key, None)
        if driver:
            try:
                driver.close()
            except Exception as exc:
                logger.debug("Closing disconnected VFS driver failed: %s", exc)  # driver may already be closed
        try:
            from atbcmder.vfs.vfs_manager import VFSManager
            vm = VFSManager.get_instance()
            target = uri or f"vfs://{key}"
            vm.remove_from_cache(target, _from_session=True)
            vm.close_archives_backed_by(target)
        except Exception as exc:
            logger.debug("VFSManager cache eviction failed for %s: %s", key, exc)  # best-effort

    def close_all(self) -> None:
        with self._lock:
            drivers_to_close = list(self._sessions.values())
            self._sessions.clear()

        for driver in drivers_to_close:
            try:
                driver.close()
            except Exception as ex:  # best-effort teardown; the process/stream may already be gone
                logger.debug("Error closing cached VFS driver %s: %s", driver, ex)

        # Step 2: Also clear all fsspec handles in VFSManager
        try:
            from atbcmder.vfs.vfs_manager import VFSManager
            VFSManager.get_instance().clear_cache()
        except Exception as exc:
            logger.debug("VFSManager cache clear failed: %s", exc)  # VFSManager cache clear is best-effort


VFSSessionCache = _VFSSessionCache()
