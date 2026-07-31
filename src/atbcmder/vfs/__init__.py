"""
Virtual Filesystem package — network protocol drivers (SFTP, FTP, Samba, WebDAV, GDrive).
Archive VFS is handled separately by core/archive_drivers.py + core/fs_model.py.
"""
from atbcmder.vfs.base_network import BaseNetworkVFS, VFSURL, parse_vfs_url
from atbcmder.vfs.connection_manager import ConnectionManager, ConnectionConfig
from atbcmder.vfs.exceptions import (
    VFSError,
    VFSConnectionError,
    VFSFileNotFoundError,
    VFSPermissionError,
    VFSOperationError,
)

__all__ = [
    "BaseNetworkVFS",
    "VFSURL",
    "parse_vfs_url",
    "ConnectionManager",
    "ConnectionConfig",
    "VFSError",
    "VFSConnectionError",
    "VFSFileNotFoundError",
    "VFSPermissionError",
    "VFSOperationError",
]