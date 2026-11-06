"""
VFS driver registry — maps scheme → driver class for network VFS.
"""

from __future__ import annotations

import importlib
import threading
from typing import Optional, Type

from atbcmder.vfs.base_network import BaseNetworkVFS, VFSURL


_DRIVER_REGISTRY: dict[str, Type[BaseNetworkVFS]] = {}
_REGISTRY_LOCK = threading.RLock()


def register_driver(scheme: str, driver_cls: Type[BaseNetworkVFS]) -> None:
    """Register a VFS driver for a scheme (e.g. 'sftp', 'ftp')."""
    with _REGISTRY_LOCK:
        _DRIVER_REGISTRY[scheme.lower()] = driver_cls


# Built-in drivers are imported on first use. Importing them eagerly loads
# paramiko, dropbox and googleapiclient (~70 MB RSS) on every launch, even
# when no network location is ever opened.
_BUILTIN_DRIVERS: dict[str, tuple[str, str]] = {
    "sftp": ("atbcmder.vfs.sftp_vfs", "SFTPVFS"),
    "ftp": ("atbcmder.vfs.ftp_vfs", "FTPVFS"),
    "ftps": ("atbcmder.vfs.ftp_vfs", "FTPVFS"),
    "smb": ("atbcmder.vfs.samba_vfs", "SambaVFS"),
    "webdav": ("atbcmder.vfs.webdav_vfs", "WebDAVVFS"),
    "webdavs": ("atbcmder.vfs.webdav_vfs", "WebDAVVFS"),
    "gdrive": ("atbcmder.vfs.gdrive_vfs", "GDriveVFS"),
    "dropbox": ("atbcmder.vfs.dropbox_vfs", "DropboxVFS"),
}
_FAILED_BUILTINS: set[str] = set()


def get_driver(scheme: str) -> Optional[Type[BaseNetworkVFS]]:
    """Return the driver class for *scheme*, or None."""
    key = scheme.lower()
    with _REGISTRY_LOCK:
        driver_cls = _DRIVER_REGISTRY.get(key)
        if driver_cls is not None or key in _FAILED_BUILTINS:
            return driver_cls
        spec = _BUILTIN_DRIVERS.get(key)
        if spec is None:
            return None
        module_name, class_name = spec
        try:
            driver_cls = getattr(importlib.import_module(module_name), class_name)
        except ImportError:
            _FAILED_BUILTINS.add(key)
            return None
        _DRIVER_REGISTRY[key] = driver_cls
        return driver_cls


def list_schemes() -> list[str]:
    """Return all registered scheme names."""
    with _REGISTRY_LOCK:
        names = set(_DRIVER_REGISTRY) | (set(_BUILTIN_DRIVERS) - _FAILED_BUILTINS)
        return sorted(names)


def create_driver(url: VFSURL, password: str = "", **kwargs) -> Optional[BaseNetworkVFS]:
    """Create a VFS driver instance for *url*'s scheme."""
    driver_cls = get_driver(url.scheme)
    if driver_cls is None:
        return None
    return driver_cls(url, password=password, **kwargs)
