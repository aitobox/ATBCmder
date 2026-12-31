"""
Helper for pre-flight resolution and prompting of network VFS credentials.
"""

from __future__ import annotations

import logging
import os
from typing import Optional

from PySide6.QtWidgets import QMessageBox, QWidget

from ..vfs import ssh_key, vfs_manager
from ..vfs.base_network import parse_vfs_url
from ..vfs.connection_manager import ConnectionConfig, ConnectionManager, CredentialStoreError
from ..vfs.session_cache import VFSSessionCache
from ..vfs.vfs_manager import _resolve_password, DEFAULT_PORTS
from .network_password_dialog import NetworkPasswordDialog
from ..core.i18n import tr
from .main_window_support import _safe_delete_later

logger = logging.getLogger(__name__)

_SUPPORTED_NETWORK_SCHEMES = ("sftp", "ftp", "ftps", "smb", "webdav", "webdavs")


def resolve_or_prompt_network_credentials(
    parent: Optional[QWidget],
    uri: str,
    conn_manager: Optional[ConnectionManager] = None,
) -> tuple[bool, str]:
    """
    Check if `uri` belongs to a network VFS requiring credentials.

    An SFTP connection with a private key needs no password, unless the key file is missing
    or has a passphrase that is not known yet.

    If credentials are missing from both Keychain and VFSSessionCache:
    - Prompts the user with `NetworkPasswordDialog`.
    - If user enters password, registers it in `VFSSessionCache` (and Keychain if requested).
    - If user cancels, returns (False, "").

    Returns:
        (proceed: bool, target_uri: str)
    """
    if not uri.startswith("vfs://"):
        return True, uri

    url_obj = parse_vfs_url(uri)
    if not url_obj:
        return True, uri

    scheme = url_obj.scheme.lower()
    if scheme not in _SUPPORTED_NETWORK_SCHEMES:
        return True, uri

    # Anonymous FTP or key-only SFTP without password prompt
    if scheme == "ftp" and url_obj.user in ("anonymous", ""):
        return True, uri

    host = url_obj.host or ""
    user = url_obj.user or ""
    port = url_obj.port or DEFAULT_PORTS.get(scheme, 0)

    # 1. Check if temporary session password or active driver password exists
    resolved_pwd = _resolve_password(scheme, host, user, port)
    if resolved_pwd:
        return True, uri

    # 2. Match against ConnectionManager
    cm = conn_manager if conn_manager is not None else ConnectionManager()
    matched_conn: Optional[ConnectionConfig] = None
    for conn in cm.list_connections():
        if conn.scheme.lower() != scheme:
            continue
        c_host = (conn.host or "").lower()
        if c_host != host.lower():
            continue
        if (conn.user or "") != (user or ""):
            continue
        c_port = conn.port or DEFAULT_PORTS.get(conn.scheme.lower(), 0)
        req_port = port or DEFAULT_PORTS.get(scheme, 0)
        if c_port and req_port and c_port != req_port:
            continue
        matched_conn = conn
        break

    if matched_conn:
        if matched_conn.save_password:
            saved_pwd = cm.get_password(matched_conn.label)
            if saved_pwd:
                return True, uri

    # The key the connection logs in with: typed in this session, or else the saved one
    private_key = ""
    if scheme == "sftp":
        saved_key = matched_conn.private_key if matched_conn else ""
        private_key = vfs_manager._resolve_private_key(scheme, host, user, port) or saved_key
    key_exists = os.path.isfile(private_key)
    if key_exists and not ssh_key.needs_passphrase(private_key):
        return True, uri

    # 3. Prompt the user for the password, or for the passphrase of the key
    dlg_label = matched_conn.label if matched_conn else ""
    dlg_user = user or (matched_conn.user if matched_conn else "")
    dlg = NetworkPasswordDialog(
        parent=parent,
        label=dlg_label,
        scheme=scheme,
        host=host,
        user=dlg_user,
        port=port,
        encrypted_key=private_key if key_exists else "",
        missing_key="" if key_exists else private_key,
        # A passphrase stored for a connection without this key would be sent as its login password.
        can_remember=not key_exists or (matched_conn is not None and matched_conn.private_key == private_key),
    )
    try:
        if not dlg.exec():
            # User cancelled
            return False, ""

        entered_password = dlg.password()
        entered_user = dlg.username()
        save_to_keychain = dlg.save_password()
    finally:
        _safe_delete_later(dlg)

    target_uri = uri
    if entered_user and entered_user != url_obj.user:
        import dataclasses
        target_uri = dataclasses.replace(url_obj, user=entered_user).uri

    # Register temporary password in VFSSessionCache for this session
    VFSSessionCache.register_temp_password(target_uri, entered_password)
    if target_uri != uri:
        VFSSessionCache.register_temp_password(uri, entered_password)
        if private_key:
            VFSSessionCache.register_temp_private_key(target_uri, private_key)

    # If user checked "Remember password in system keychain", persist to ConnectionManager
    if save_to_keychain:
        import dataclasses
        if matched_conn:
            updated_conn = dataclasses.replace(
                matched_conn,
                user=entered_user or matched_conn.user,
                password=entered_password,
                save_password=True,
            )
            try:
                cm.update_connection(matched_conn.label, updated_conn)
            except CredentialStoreError as e:
                # The password is still cached for this session; tell the user it
                # was not remembered instead of failing silently.
                logger.error("Could not remember network password: %s", e)
                QMessageBox.warning(parent, tr("Keychain Error"), str(e))
        else:
            effective_user = entered_user or user
            base_label = f"{effective_user}@{host}" if effective_user else f"{scheme}://{host}"
            label = base_label
            suffix = 2
            while cm.get_connection(label) is not None:
                label = f"{base_label} ({suffix})"
                suffix += 1
            new_conn = ConnectionConfig(
                label=label,
                scheme=scheme,
                host=host,
                port=url_obj.port or port,
                user=effective_user,
                password=entered_password,
                remote_path=url_obj.path or "/",
                save_password=True,
            )
            try:
                cm.add_connection(new_conn)
            except CredentialStoreError as e:
                logger.error("Could not remember network password: %s", e)
                QMessageBox.warning(parent, tr("Keychain Error"), str(e))

    return True, target_uri
