"""
Samba/CIFS VFS driver using native mount_smbfs / SambaMounter.
"""

from __future__ import annotations

from atbcmder.vfs.samba_mounter import SambaMounter


class SambaVFS(SambaMounter):
    """Samba/CIFS VFS driver backed by native mount_smbfs / SambaMounter."""
    pass