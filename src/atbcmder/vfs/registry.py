"""
VFS driver registry — maps scheme → driver class for network VFS.
"""

from __future__ import annotations

from typing import Optional, Type

from atbcmder.vfs.base_network import BaseNetworkVFS, VFSURL


_DRIVER_REGISTRY: dict[str, Type[BaseNetworkVFS]] = {}


def register_driver(scheme: str, driver_cls: Type[BaseNetworkVFS]) -> None:
    """Register a VFS driver for a scheme (e.g. 'sftp', 'ftp')."""
    _DRIVER_REGISTRY[scheme] = driver_cls


def get_driver(scheme: str) -> Optional[Type[BaseNetworkVFS]]:
    """Return the driver class for *scheme*, or None."""
    return _DRIVER_REGISTRY.get(scheme)


def list_schemes() -> list[str]:
    """Return all registered scheme names."""
    return sorted(_DRIVER_REGISTRY.keys())


def create_driver(url: VFSURL, password: str = "", **kwargs) -> Optional[BaseNetworkVFS]:
    """Create a VFS driver instance for *url*'s scheme."""
    driver_cls = get_driver(url.scheme)
    if driver_cls is None:
        return None
    return driver_cls(url, password=password, **kwargs)


# Register built-in drivers (deferred to avoid import errors when deps missing)
def _register_builtins() -> None:
    from atbcmder.vfs.sftp_vfs import SFTPVFS
    from atbcmder.vfs.ftp_vfs import FTPVFS
    from atbcmder.vfs.samba_vfs import SambaVFS
    from atbcmder.vfs.webdav_vfs import WebDAVVFS
    from atbcmder.vfs.gdrive_vfs import GDriveVFS

    register_driver("sftp", SFTPVFS)
    register_driver("ftp", FTPVFS)
    register_driver("ftps", FTPVFS)
    register_driver("smb", SambaVFS)
    register_driver("webdav", WebDAVVFS)
    register_driver("webdavs", WebDAVVFS)
    register_driver("gdrive", GDriveVFS)


_register_builtins()