"""
Connection manager — CRUD for saved network connections via config.

Connections are stored in the app config XML under <network_connections>.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger(__name__)

try:
    import keyring
    HAS_KEYRING = True
except ImportError:
    HAS_KEYRING = False

from atbcmder.vfs.vfs_config import VFSConfig


KEYRING_SERVICE = "ATBCmder_VFS"


@dataclass
class ConnectionConfig:
    """A saved network connection."""

    label: str                    # user-friendly name
    scheme: str                   # sftp, ftp, smb, webdav, gdrive
    host: str = ""
    port: int = 0                 # 0 = protocol default
    user: str = ""
    password: str = ""            # empty → prompt at connect time
    remote_path: str = "/"
    save_password: bool = False   # if False, password is session-only
    timeout: int = 30
    encoding: str = "utf-8"
    passive_mode: bool = True     # FTP passive mode
    verify_ssl: bool = True       # WebDAV/FTPS SSL verification
    private_key: str = ""         # SSH private key path (SFTP)
    custom_client_id: str = ""    # Custom OAuth Client ID / App Key
    custom_client_secret: str = "" # Custom OAuth Client Secret / App Secret

    @property
    def uri(self) -> str:
        """The vfs:// URI for this connection."""
        path = self.remote_path if self.remote_path.startswith("/") else f"/{self.remote_path}"
        if self.scheme in ("gdrive", "dropbox"):
            user = self.user or "account"
            return f"vfs://{self.scheme}://{user}{path}"
        user = self.user or "anonymous"
        port_part = f":{self.port}" if self.port else ""
        return f"vfs://{self.scheme}://{user}@{self.host}{port_part}{path}"


@dataclass
class ConnectionManager:
    """Manage saved network connections."""

    _connections: list[ConnectionConfig] = field(default_factory=list)

    def __init__(self) -> None:
        self._connections: list[ConnectionConfig] = []
        self.load()

    # --- persistence ---------------------------------------------------------

    def load(self) -> None:
        """Load connections from VFSConfig."""
        cfg = VFSConfig()
        cfg.load()
        items = cfg.get_connections()

        self._connections = []
        for item in items:
            if isinstance(item, dict):
                # Ensure password is not loaded from plain text
                item.pop("password", None)
                conn = ConnectionConfig(**{
                    k: v for k, v in item.items()
                    if k in ConnectionConfig.__dataclass_fields__
                })
                self._connections.append(conn)

    def save(self) -> None:
        """Persist connections to VFSConfig."""
        cfg = VFSConfig()
        data = []
        for c in self._connections:
            d = asdict(c)
            d["password"] = ""  # Never save to xml
            data.append(d)
        cfg.set_connections(data)
        cfg.save()

    # --- CRUD ----------------------------------------------------------------

    def list_connections(self) -> list[ConnectionConfig]:
        """Return all saved connections."""
        return list(self._connections)

    def get_connection(self, label: str) -> Optional[ConnectionConfig]:
        """Find a connection by label."""
        for c in self._connections:
            if c.label == label:
                return c
        return None

    def add_connection(self, conn: ConnectionConfig) -> bool:
        """Add a new connection. Returns False if label already exists."""
        if self.get_connection(conn.label) is not None:
            return False
        self._connections.append(conn)
        self.save()
        self._save_password(conn)
        return True

    def update_connection(self, label: str, conn: ConnectionConfig) -> bool:
        """Update an existing connection by label."""
        for i, existing in enumerate(self._connections):
            if existing.label == label:
                if label != conn.label:
                    self._delete_password(label)
                self._connections[i] = conn
                self.save()
                self._save_password(conn)
                return True
        return False

    def delete_connection(self, label: str) -> bool:
        """Delete a connection by label."""
        for i, c in enumerate(self._connections):
            if c.label == label:
                del self._connections[i]
                self.save()
                self._delete_password(label)
                return True
        return False

    def _load_all_passwords(self) -> dict:
        if not HAS_KEYRING:
            return {}
        try:
            pwd_json = keyring.get_password(KEYRING_SERVICE, "VFS_Passwords_JSON")
            if pwd_json:
                return json.loads(pwd_json)
        except Exception as e:
            logger.error(f"Failed to load VFS passwords from keyring: {e}")
        return {}

    def _save_all_passwords(self, pwds: dict) -> None:
        if not HAS_KEYRING:
            return
        try:
            if not pwds:
                keyring.delete_password(KEYRING_SERVICE, "VFS_Passwords_JSON")
            else:
                keyring.set_password(KEYRING_SERVICE, "VFS_Passwords_JSON", json.dumps(pwds))
        except Exception as e:
            logger.error(f"Failed to save VFS passwords to keyring: {e}")

    def get_password(self, label: str) -> str:
        """Fetch password for a given connection label lazily."""
        conn = self.get_connection(label)
        if not conn or not conn.save_password:
            return ""
        
        pwds = self._load_all_passwords()
        # Fallback to old individual keyring item if missing in JSON
        if label not in pwds and HAS_KEYRING:
            try:
                old_pwd = keyring.get_password(KEYRING_SERVICE, label)
                if old_pwd:
                    pwds[label] = old_pwd
                    self._save_all_passwords(pwds)
                    # Optionally delete old keyring item, but maybe it's fine to leave it.
                    keyring.delete_password(KEYRING_SERVICE, label)
            except Exception:
                pass
                
        return pwds.get(label, "")

    def _save_password(self, conn: ConnectionConfig) -> None:
        if not HAS_KEYRING:
            return
        pwds = self._load_all_passwords()
        if conn.save_password and conn.password:
            pwds[conn.label] = conn.password
        else:
            pwds.pop(conn.label, None)
        self._save_all_passwords(pwds)

    def _delete_password(self, label: str) -> None:
        if not HAS_KEYRING:
            return
        pwds = self._load_all_passwords()
        if label in pwds:
            del pwds[label]
            self._save_all_passwords(pwds)
        # Also clean up legacy individual keychain item
        try:
            if keyring.get_password(KEYRING_SERVICE, label):
                keyring.delete_password(KEYRING_SERVICE, label)
        except Exception:
            pass

    # --- query ---------------------------------------------------------------

    def list_by_scheme(self, scheme: str) -> list[ConnectionConfig]:
        """Return connections matching a protocol scheme."""
        return [c for c in self._connections if c.scheme == scheme]

    def __len__(self) -> int:
        return len(self._connections)

    def __iter__(self):
        return iter(self._connections)