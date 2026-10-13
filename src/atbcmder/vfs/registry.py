"""
VFS driver registry — maps scheme → driver class for network VFS.
"""

from __future__ import annotations

import threading
from typing import Optional, Type

from atbcmder.vfs.base_network import BaseNetworkVFS, VFSURL


_DRIVER_REGISTRY: dict[str, Type[BaseNetworkVFS]] = {}
_REGISTRY_LOCK = threading.Lock()


def register_driver(scheme: str, driver_cls: Type[BaseNetworkVFS]) -> None:
    """Register a VFS driver for a scheme (e.g. 'sftp', 'ftp')."""
    with _REGISTRY_LOCK:
        _DRIVER_REGISTRY[scheme.lower()] = driver_cls


def get_driver(scheme: str) -> Optional[Type[BaseNetworkVFS]]:
    """Return the driver class for *scheme*, or None."""
    with _REGISTRY_LOCK:
        return _DRIVER_REGISTRY.get(scheme.lower())


def list_schemes() -> list[str]:
    """Return all registered scheme names."""
    with _REGISTRY_LOCK:
        return sorted(_DRIVER_REGISTRY.keys())


def create_driver(url: VFSURL, password: str = "", **kwargs) -> Optional[BaseNetworkVFS]:
    """Create a VFS driver instance for *url*'s scheme."""
    driver_cls = get_driver(url.scheme)
    if driver_cls is None:
        return None
    return driver_cls(url, password=password, **kwargs)


# Register built-in drivers (deferred to avoid import errors when deps missing)
def _register_builtins() -> None:
    try:
        from atbcmder.vfs.sftp_vfs import SFTPVFS
        register_driver("sftp", SFTPVFS)
    except ImportError:
        pass
    try:
        from atbcmder.vfs.ftp_vfs import FTPVFS
        register_driver("ftp", FTPVFS)
        register_driver("ftps", FTPVFS)
    except ImportError:
        pass
    try:
        from atbcmder.vfs.samba_vfs import SambaVFS
        register_driver("smb", SambaVFS)
    except ImportError:
        pass
    try:
        from atbcmder.vfs.webdav_vfs import WebDAVVFS
        register_driver("webdav", WebDAVVFS)
        register_driver("webdavs", WebDAVVFS)
    except ImportError:
        pass
    try:
        from atbcmder.vfs.gdrive_vfs import GDriveVFS
        register_driver("gdrive", GDriveVFS)
    except ImportError:
        pass
    try:
        from atbcmder.vfs.dropbox_vfs import DropboxVFS
        register_driver("dropbox", DropboxVFS)
    except ImportError:
        pass


_register_builtins()