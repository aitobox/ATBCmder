"""
Network connection commands.
"""

from __future__ import annotations

from atbcmder.core.cmd_registry import CommandRegistry

_COMMANDS = [
    ("cm_FTPConnect", "Connect to FTP", "Ctrl+S", "network-server"),
    ("cm_FTPDisconnect", "Disconnect FTP", "", "network-server-disconnect"),
    ("cm_FTPQuickConnect", "Quick FTP connect", "", ""),
    ("cm_SFTPConnect", "Connect via SFTP", "", ""),
    ("cm_SFTPDisconnect", "Disconnect SFTP", "", ""),
    ("cm_SambaConnect", "Connect to Samba share", "", "network-server"),
    ("cm_SambaDisconnect", "Disconnect Samba", "", ""),
    ("cm_WebDAVConnect", "Connect to WebDAV", "", ""),
    ("cm_WebDAVDisconnect", "Disconnect WebDAV", "", ""),
    ("cm_GDriveConnect", "Connect to Google Drive", "", ""),
    ("cm_GDriveDisconnect", "Disconnect Google Drive", "", ""),
    ("cm_NetworkConnect", "Network connect (general)", "", ""),
    ("cm_NetworkDisconnect", "Network disconnect (general)", "", ""),
    ("cm_NetworkBrowser", "Browse network shares", "", ""),
    ("cm_RefreshNetwork", "Refresh network connections", "", ""),
]


def register(reg: CommandRegistry) -> None:
    for cmd_id, desc, shortcut, icon in _COMMANDS:
        reg.register_stub(cmd_id, description=desc, category="Network", default_shortcut=shortcut, icon_name=icon)