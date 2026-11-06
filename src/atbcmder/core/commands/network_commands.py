"""
Network connection commands.
"""

from __future__ import annotations

from atbcmder.core.cmd_registry import CommandRegistry

_COMMANDS = [
    ("cm_FTPConnect", "Connect to FTP", [], "Main", "network-server"),
    ("cm_FTPDisconnect", "Disconnect FTP", [], "Main", "network-server-disconnect"),
    ("cm_FTPQuickConnect", "Quick FTP connect", [], "Main", ""),
    ("cm_SFTPConnect", "Connect via SFTP", [], "Main", ""),
    ("cm_SFTPDisconnect", "Disconnect SFTP", [], "Main", ""),
    ("cm_SambaConnect", "Connect to Samba share", [], "Main", "network-server"),
    ("cm_SambaDisconnect", "Disconnect Samba", [], "Main", ""),
    ("cm_WebDAVConnect", "Connect to WebDAV", [], "Main", ""),
    ("cm_WebDAVDisconnect", "Disconnect WebDAV", [], "Main", ""),
    ("cm_GDriveConnect", "Connect to Google Drive", [], "Main", ""),
    ("cm_GDriveDisconnect", "Disconnect Google Drive", [], "Main", ""),
    ("cm_NetworkConnect", "Network connect (general)", [], "Main", ""),
    ("cm_NetworkDisconnect", "Network disconnect (general)", [], "Main", ""),
    ("cm_NetworkBrowser", "Browse network shares", [], "Main", ""),
    ("cm_RefreshNetwork", "Refresh network connections", [], "Main", ""),
    ("cm_ManageConnections", "Manage Connections...", [], "Main", ""),
]


def register(reg: CommandRegistry) -> None:
    for cmd_id, desc, shortcuts, ctx, icon in _COMMANDS:
        reg.register_stub(cmd_id, description=desc, category="Network", default_shortcuts=shortcuts, hotkey_context=ctx, icon_name=icon)