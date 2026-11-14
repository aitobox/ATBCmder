"""
Connection manager — CRUD for saved network connections via config.

Connections are stored in the app config XML under <network_connections>.
"""

from __future__ import annotations

import importlib.util
import json
import logging
import threading
from dataclasses import dataclass, field, asdict
from typing import Any, Optional

logger = logging.getLogger(__name__)

# ``keyring`` is imported on first use: importing it eagerly pulls its whole
# backend stack into every launch even when no network connection is used.
HAS_KEYRING = importlib.util.find_spec("keyring") is not None


def _keyring() -> Any:
    """Return the lazily imported ``keyring`` module."""
    import keyring
    return keyring

from atbcmder.core.i18n import safe_tr, tr
from atbcmder.vfs.vfs_config import VFSConfig


KEYRING_SERVICE = "ATBCmder_VFS"
_keyring_lock = threading.RLock()


def _is_password_missing(exc: BaseException) -> bool:
    """True if *exc* is keyring's "nothing to delete" error."""
    try:
        from keyring.errors import PasswordDeleteError
    except ImportError:
        return False
    return isinstance(exc, PasswordDeleteError)


class CredentialStoreError(RuntimeError):
    """Saved credentials could not be read from or written to the OS keychain.

    The message is translated and suitable for showing to the user.
    """


def _unreadable_store_error() -> CredentialStoreError:
    return CredentialStoreError(tr(
        "Saved passwords could not be read from the system keychain, "
        "so they were not changed to avoid erasing them. "
        "Unlock the keychain or allow access, then try again."
    ))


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
    _passwords_cache: Optional[dict] = field(default=None, init=False, repr=False)
    _passwords_read_failed: bool = field(default=False, init=False, repr=False)

    def __init__(self) -> None:
        self._connections = []
        self._passwords_cache = None
        self._passwords_read_failed = False
        self.load()

    # --- persistence ---------------------------------------------------------

    def load(self) -> None:
        """Load connections from VFSConfig without eagerly accessing the system keychain."""
        cfg = VFSConfig()
        cfg.load()
        items = cfg.get_connections()

        self._connections = []
        items_to_migrate: list[tuple[str, str, str]] = []

        for item in items:
            if isinstance(item, dict):
                # Ensure password and client credentials are not loaded from plain text
                item.pop("password", None)
                raw_cid = (item.pop("custom_client_id", "") or "").strip()
                raw_sec = (item.pop("custom_client_secret", "") or "").strip()

                conn = ConnectionConfig(**{
                    k: v for k, v in item.items()
                    if k in ConnectionConfig.__dataclass_fields__
                })
                self._connections.append(conn)

                if raw_cid or raw_sec:
                    items_to_migrate.append((conn.label, raw_cid, raw_sec))

        # Only touch keyring if legacy plaintext credentials need migration!
        if items_to_migrate:
            pwds = self._load_all_passwords()
            migrated = False
            for lbl, raw_cid, raw_sec in items_to_migrate:
                entry = pwds.get(lbl)
                if isinstance(entry, str):
                    entry = {"password": entry, "client_id": "", "client_secret": ""}
                elif not isinstance(entry, dict):
                    entry = {"password": "", "client_id": "", "client_secret": ""}

                updated = False
                if raw_cid and not entry.get("client_id"):
                    entry["client_id"] = raw_cid
                    updated = True
                if raw_sec and not entry.get("client_secret"):
                    entry["client_secret"] = raw_sec
                    updated = True

                if updated:
                    pwds[lbl] = entry
                    migrated = True

            if migrated:
                try:
                    self._save_all_passwords(pwds)
                except CredentialStoreError as e:
                    # Keep the plaintext copy in the XML until it is safely in
                    # the keychain; migration is retried on the next load.
                    logger.error("Deferred client credential migration: %s", e)
                else:
                    self.save()

    def save(self) -> None:
        """Persist connections to VFSConfig, ensuring secrets are never saved in plaintext."""
        cfg = VFSConfig()
        data = []
        for c in self._connections:
            d = asdict(c)
            d["password"] = ""  # Never save to xml
            d["custom_client_id"] = ""  # Never save to xml
            d["custom_client_secret"] = ""  # Never save to xml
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
        self._save_credentials(conn)
        return True

    def update_connection(self, label: str, conn: ConnectionConfig) -> bool:
        """Update an existing connection by label."""
        for i, existing in enumerate(self._connections):
            if existing.label == label:
                # Persist the metadata first so a keychain failure below
                # (raised as CredentialStoreError) cannot leave it half-updated.
                self._connections[i] = conn
                self.save()
                if label != conn.label:
                    self._delete_password(label)
                self._save_credentials(conn)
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

    def _load_all_passwords(self, force_reload: bool = False) -> dict:
        """Return the aggregate password blob from the keychain (cached).

        A failed read (locked keychain, access denied, corrupt JSON) returns a
        throw-away empty dict and leaves the cache *unloaded*, so a later
        :meth:`_save_all_passwords` cannot overwrite the real blob with it.
        """
        if not HAS_KEYRING:
            return {}
        if not force_reload and self._passwords_cache is not None:
            return self._passwords_cache
        with _keyring_lock:
            try:
                pwd_json = _keyring().get_password(KEYRING_SERVICE, "VFS_Passwords_JSON")
                loaded = json.loads(pwd_json) if pwd_json else {}
                if not isinstance(loaded, dict):
                    raise ValueError("password blob is not a JSON object")
            except Exception as e:
                logger.error("Failed to load VFS passwords from keyring: %s", e)
                self._passwords_cache = None
                self._passwords_read_failed = True
                return {}
            self._passwords_cache = loaded
            self._passwords_read_failed = False
            return self._passwords_cache

    def _save_all_passwords(self, pwds: dict) -> None:
        """Persist the aggregate password blob.

        Raises :class:`CredentialStoreError` when the blob was never read
        successfully (writing would erase every other saved secret) or when the
        keychain write itself fails.
        """
        if not HAS_KEYRING:
            self._passwords_cache = pwds
            return
        with _keyring_lock:
            if self._passwords_cache is None:
                raise _unreadable_store_error()
            self._passwords_cache = pwds
            try:
                if not pwds:
                    _keyring().delete_password(KEYRING_SERVICE, "VFS_Passwords_JSON")
                else:
                    _keyring().set_password(KEYRING_SERVICE, "VFS_Passwords_JSON", json.dumps(pwds))
            except Exception as e:
                if not pwds and _is_password_missing(e):
                    return
                logger.error("Failed to save VFS passwords to keyring: %s", e)
                raise CredentialStoreError(
                    safe_tr("Failed to save the password to the system keychain: %s", e)
                ) from e

    def get_password(self, label: str) -> str:
        """Fetch password for a given connection label lazily."""
        conn = self.get_connection(label)
        if not conn or not conn.save_password:
            return ""
        
        pwds = self._load_all_passwords()
        # Fallback to old individual keyring item if missing in JSON
        if label not in pwds and HAS_KEYRING:
            with _keyring_lock:
                try:
                    old_pwd = _keyring().get_password(KEYRING_SERVICE, label)
                    if old_pwd:
                        pwds[label] = old_pwd
                        self._save_all_passwords(pwds)
                        # Optionally delete old keyring item, but maybe it's fine to leave it.
                        _keyring().delete_password(KEYRING_SERVICE, label)
                    else:
                        # Cache empty in memory so we do not repeatedly probe keychain for missing legacy items
                        if self._passwords_cache is not None:
                            self._passwords_cache[label] = ""
                except Exception:
                    logger.debug("Could not read legacy keyring password for %s", label, exc_info=True)
                
        entry = pwds.get(label, "")
        if isinstance(entry, dict):
            return entry.get("password", "") or ""
        return str(entry) if entry else ""

    def get_client_credentials(self, label: str) -> tuple[str, str]:
        """Fetch custom client_id and client_secret for a given connection label lazily."""
        conn = self.get_connection(label)
        pwds = self._load_all_passwords()
        entry = pwds.get(label)

        cid = ""
        sec = ""
        if isinstance(entry, dict):
            cid = entry.get("client_id", "") or ""
            sec = entry.get("client_secret", "") or ""

        # Fallback to in-memory conn fields (useful in mock tests or before first save)
        if not cid and conn:
            cid = getattr(conn, "custom_client_id", "") or ""
        if not sec and conn:
            sec = getattr(conn, "custom_client_secret", "") or ""

        return cid, sec

    def _save_credentials(self, conn: ConnectionConfig) -> None:
        """Save password and/or custom client credentials to keyring."""
        if not HAS_KEYRING:
            return
        pwds = self._load_all_passwords()
        pwd = conn.password if (conn.save_password and conn.password) else ""
        cid = (getattr(conn, "custom_client_id", "") or "").strip()
        sec = (getattr(conn, "custom_client_secret", "") or "").strip()

        # If custom credentials or existing entry has credentials, preserve and store dict
        existing = pwds.get(conn.label)
        if isinstance(existing, dict):
            if not pwd and conn.save_password and existing.get("password"):
                pwd = existing.get("password", "")
            if not cid and existing.get("client_id"):
                cid = existing.get("client_id", "")
            if not sec and existing.get("client_secret"):
                sec = existing.get("client_secret", "")
        elif isinstance(existing, str):
            if not pwd and conn.save_password:
                pwd = existing

        if cid or sec:
            pwds[conn.label] = {
                "password": pwd,
                "client_id": cid,
                "client_secret": sec,
            }
        elif pwd:
            pwds[conn.label] = pwd
        else:
            pwds.pop(conn.label, None)

        self._save_all_passwords(pwds)

    def _save_password(self, conn: ConnectionConfig) -> None:
        """Backward-compatible alias for _save_credentials."""
        self._save_credentials(conn)

    def _delete_password(self, label: str) -> None:
        if not HAS_KEYRING:
            return
        pwds = self._load_all_passwords()
        if self._passwords_cache is None:
            raise _unreadable_store_error()
        if label in pwds:
            del pwds[label]
            self._save_all_passwords(pwds)
        # Also clean up legacy individual keychain item
        with _keyring_lock:
            try:
                if _keyring().get_password(KEYRING_SERVICE, label):
                    _keyring().delete_password(KEYRING_SERVICE, label)
            except Exception:
                pass  # no stored password to delete

    # --- query ---------------------------------------------------------------

    def list_by_scheme(self, scheme: str) -> list[ConnectionConfig]:
        """Return connections matching a protocol scheme."""
        return [c for c in self._connections if c.scheme == scheme]

    def __len__(self) -> int:
        return len(self._connections)

    def __iter__(self):
        return iter(self._connections)