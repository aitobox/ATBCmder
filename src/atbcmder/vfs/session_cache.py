# atbcmder/vfs/session_cache.py
from __future__ import annotations
import threading
from typing import Optional
from atbcmder.vfs.base_network import BaseNetworkVFS, parse_vfs_url
from atbcmder.vfs.registry import create_driver


class _VFSSessionCache:
    def __init__(self):
        self._sessions: dict[str, BaseNetworkVFS] = {}
        self._temp_passwords: dict[str, str] = {}
        self._temp_private_keys: dict[str, str] = {}
        self._temp_client_credentials: dict[str, tuple[str, str]] = {}
        self.last_error: str = ""
        self._lock = threading.Lock()

    def _get_key(self, url_obj) -> str:
        if url_obj.scheme in ("gdrive", "dropbox"):
            return f"{url_obj.scheme}://{url_obj.user}"
        user_part = f"{url_obj.user}@" if url_obj.user else ""
        if url_obj.scheme == "smb":
            path_parts = [p for p in url_obj.path.split('/') if p]
            share = path_parts[0] if path_parts else ""
            return f"{url_obj.scheme}://{user_part}{url_obj.host}:{url_obj.port}/{share}"
        return f"{url_obj.scheme}://{user_part}{url_obj.host}:{url_obj.port}"

    def register_temp_password(self, uri: str, password: str) -> None:
        url_obj = parse_vfs_url(uri)
        if url_obj:
            key = self._get_key(url_obj)
            with self._lock:
                self._temp_passwords[key] = password

    def register_temp_private_key(self, uri: str, private_key: str) -> None:
        url_obj = parse_vfs_url(uri)
        if url_obj:
            key = self._get_key(url_obj)
            with self._lock:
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
        try:
            from atbcmder.vfs.connection_manager import ConnectionManager
            cm = ConnectionManager()
            for conn in cm.list_connections():
                if url_obj.scheme in ("gdrive", "dropbox"):
                    is_match = (
                        conn.scheme == url_obj.scheme and
                        (conn.user == url_obj.user or not conn.user or not url_obj.user)
                    )
                else:
                    is_match = (
                        conn.scheme == url_obj.scheme and
                        conn.host == url_obj.host and
                        (conn.user == url_obj.user or (not conn.user and not url_obj.user)) and
                        conn.port == url_obj.port
                    )
                if is_match:
                    matched_conn = conn
                    if not url_obj.password:
                        pwd = cm.get_password(conn.label)  # reads from keyring
                        if pwd:
                            url_obj.password = pwd
                    if not url_obj.private_key and getattr(conn, "private_key", ""):
                        url_obj.private_key = conn.private_key
                    break
        except Exception:
            pass

        with self._lock:
            if key in self._sessions:
                driver = self._sessions[key]
                if driver.is_connected:
                    return driver
                else:
                    del self._sessions[key]

        # Connect outside the lock to avoid blocking other threads
        kwargs = {}
        if url_obj.scheme == "sftp" and url_obj.private_key:
            kwargs["private_key"] = url_obj.private_key

        if url_obj.scheme in ("gdrive", "dropbox"):
            custom_cid = ""
            custom_sec = ""
            with self._lock:
                if key in self._temp_client_credentials:
                    custom_cid, custom_sec = self._temp_client_credentials[key]
            if not custom_cid and matched_conn:
                try:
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
                except Exception:
                    pass
            return active_driver

        if driver:
            self.last_error = getattr(driver, "last_error", "") or ""
            try:
                driver.close()
            except Exception:
                pass
        return None

    def disconnect(self, uri: str) -> None:
        url_obj = parse_vfs_url(uri)
        if not url_obj:
            return
        key = self._get_key(url_obj)
        with self._lock:
            driver = self._sessions.pop(key, None)
        if driver:
            driver.close()

        # Step 2: Also evict and release fsspec handles in VFSManager to keep caches in sync
        try:
            from atbcmder.vfs.vfs_manager import VFSManager
            vm = VFSManager.get_instance()
            vm.remove_from_cache(uri)
            vm.close_archives_backed_by(uri)
        except Exception:
            pass

    def close_all(self) -> None:
        with self._lock:
            drivers_to_close = list(self._sessions.values())
            self._sessions.clear()

        for driver in drivers_to_close:
            driver.close()

        # Step 2: Also clear all fsspec handles in VFSManager
        try:
            from atbcmder.vfs.vfs_manager import VFSManager
            VFSManager.get_instance().clear_cache()
        except Exception:
            pass


VFSSessionCache = _VFSSessionCache()
