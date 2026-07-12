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

from atbcmder.core.config import Config


CONF_SECTION = "network_connections"
KEYRING_SERVICE = "DoubleCMD_VFS"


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

    @property
    def uri(self) -> str:
        """The vfs:// URI for this connection."""
        user = self.user or "anonymous"
        port_part = f":{self.port}" if self.port else ""
        path = self.remote_path if self.remote_path.startswith("/") else f"/{self.remote_path}"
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
        """Load connections from app config."""
        cfg = Config()
        raw = cfg.get("network", "connections", default="[]")
        if isinstance(raw, str):
            try:
                items = json.loads(raw)
            except (json.JSONDecodeError, TypeError):
                items = []
        elif isinstance(raw, list):
            items = raw
        else:
            items = []

        self._connections = []
        for item in items:
            if isinstance(item, dict):
                # Ensure password is not loaded from plain text
                item.pop("password", None)
                conn = ConnectionConfig(**{
                    k: v for k, v in item.items()
                    if k in ConnectionConfig.__dataclass_fields__
                })
                if conn.save_password and HAS_KEYRING:
                    try:
                        pwd = keyring.get_password(KEYRING_SERVICE, conn.label)
                        if pwd:
                            conn.password = pwd
                    except Exception as e:
                        logger.error(f"Failed to load password for {conn.label} from keyring: {e}")
                self._connections.append(conn)

    def save(self) -> None:
        """Persist connections to app config."""
        cfg = Config()
        data = []
        for c in self._connections:
            d = asdict(c)
            d["password"] = ""  # Never save to xml
            data.append(d)
        cfg.set("network", "connections", data)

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

    def _save_password(self, conn: ConnectionConfig) -> None:
        if not HAS_KEYRING:
            return
        try:
            if conn.save_password and conn.password:
                keyring.set_password(KEYRING_SERVICE, conn.label, conn.password)
            else:
                self._delete_password(conn.label)
        except Exception as e:
            logger.error(f"Failed to save password for {conn.label} to keyring: {e}")

    def _delete_password(self, label: str) -> None:
        if not HAS_KEYRING:
            return
        try:
            if keyring.get_password(KEYRING_SERVICE, label):
                keyring.delete_password(KEYRING_SERVICE, label)
        except Exception as e:
            logger.error(f"Failed to delete password for {label} from keyring: {e}")

    # --- query ---------------------------------------------------------------

    def list_by_scheme(self, scheme: str) -> list[ConnectionConfig]:
        """Return connections matching a protocol scheme."""
        return [c for c in self._connections if c.scheme == scheme]

    def __len__(self) -> int:
        return len(self._connections)

    def __iter__(self):
        return iter(self._connections)