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
        self._lock = threading.Lock()

    def _get_key(self, url_obj) -> str:
        user_part = f"{url_obj.user}@" if url_obj.user else ""
        if url_obj.scheme == "smb":
            path_parts = [p for p in url_obj.path.split('/') if p]
            share = path_parts[0] if path_parts else ""
            return f"{url_obj.scheme}://{user_part}{url_obj.host}:{url_obj.port}/{share}"
        return f"{url_obj.scheme}://{user_part}{url_obj.host}:{url_obj.port}"

    def register_temp_password(self, uri: str, password: str):
        url_obj = parse_vfs_url(uri)
        if url_obj:
            key = self._get_key(url_obj)
            with self._lock:
                self._temp_passwords[key] = password

    def get_or_connect(self, uri: str) -> Optional[BaseNetworkVFS]:
        url_obj = parse_vfs_url(uri)
        if not url_obj:
            return None
            
        key = self._get_key(url_obj)
        if not url_obj.password:
            with self._lock:
                if key in self._temp_passwords:
                    url_obj.password = self._temp_passwords[key]
                    
        if not url_obj.password:
            try:
                from atbcmder.vfs.connection_manager import ConnectionManager
                cm = ConnectionManager()
                for conn in cm.list_connections():
                    if (conn.scheme == url_obj.scheme and 
                        conn.host == url_obj.host and 
                        (conn.user == url_obj.user or (not conn.user and not url_obj.user)) and
                        conn.port == url_obj.port):
                        if conn.password:
                            url_obj.password = conn.password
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
        driver = create_driver(url_obj)
        if driver and driver.connect():
            driver_to_close = None
            with self._lock:
                # Double-check if another thread already connected
                if key in self._sessions:
                    existing_driver = self._sessions[key]
                    if existing_driver.is_connected:
                        driver_to_close = driver
                    else:
                        driver_to_close = existing_driver
                        self._sessions[key] = driver
                else:
                    self._sessions[key] = driver
            
            if driver_to_close:
                try:
                    driver_to_close.close()
                except Exception:
                    pass
                if driver_to_close is driver and 'existing_driver' in locals():
                    return existing_driver
            return driver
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

    def close_all(self):
        with self._lock:
            drivers_to_close = list(self._sessions.values())
            self._sessions.clear()
        
        for driver in drivers_to_close:
            driver.close()

VFSSessionCache = _VFSSessionCache()
