"""
Connection manager — CRUD for saved network connections via config.

Connections are stored in the app config XML under <network_connections>.
"""

from __future__ import annotations

import importlib.util
import json
import logging
import threading
from collections.abc import Iterator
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
from atbcmder.vfs.base_network import format_vfs_uri
from atbcmder.vfs.keyring_support import is_no_backend_error
from atbcmder.vfs.vfs_config import VFSConfig, coerce_connection_dict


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

    label: str = ""               # user-friendly name
    scheme: str = ""              # sftp, ftp, smb, webdav, gdrive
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

    def __init__(
        self,
        label: str = "",
        scheme: str = "",
        host: str = "",
        port: int = 0,
        user: str = "",
        password: str = "",
        remote_path: str = "/",
        save_password: bool = False,
        timeout: int = 30,
        encoding: str = "utf-8",
        passive_mode: bool = True,
        verify_ssl: bool = True,
        private_key: str = "",
        custom_client_id: str = "",
        custom_client_secret: str = "",
        *,
        name: Optional[str] = None,
    ) -> None:
        self.label = label or (name or "")
        self.scheme = scheme
        self.host = host
        self.port = port
        self.user = user
        self.password = password
        self.remote_path = remote_path
        self.save_password = save_password
        self.timeout = timeout
        self.encoding = encoding
        self.passive_mode = passive_mode
        self.verify_ssl = verify_ssl
        self.private_key = private_key
        self.custom_client_id = custom_client_id
        self.custom_client_secret = custom_client_secret

    @property
    def uri(self) -> str:
        """The vfs:// URI for this connection."""
        return format_vfs_uri(
            self.scheme,
            self.user,
            self.host,
            self.port,
            self.remote_path,
            cloud_default_user="account",
        )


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
        # No keyring backend on this system: passwords live in memory for this session.
        self._session_only_passwords = False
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
                coerced = coerce_connection_dict(item, fill_defaults=True)
                # Ensure password and client credentials are not loaded from plain text
                coerced.pop("password", None)
                raw_cid = str(coerced.pop("custom_client_id", "") or "").strip()
                raw_sec = str(coerced.pop("custom_client_secret", "") or "").strip()

                conn = ConnectionConfig(**{
                    k: v for k, v in coerced.items()
                    if k in ConnectionConfig.__dataclass_fields__
                })
                self._connections.append(conn)

                if raw_cid or raw_sec:
                    items_to_migrate.append((conn.label, raw_cid, raw_sec))

        # Only touch keyring if legacy plaintext credentials need migration!
        if items_to_migrate:
            with _keyring_lock:
                pwds = self._load_all_passwords()
                migrated = False
                for lbl, raw_cid, raw_sec in items_to_migrate:
                    entry = pwds.get(lbl)
                    if isinstance(entry, str):
                        entry = {"password": entry, "client_id": "", "client_secret": ""}
                    elif isinstance(entry, dict):
                        entry = dict(entry)
                    else:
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

    def add_connection(self, conn: ConnectionConfig, *, password_is_new: bool = True) -> bool:
        """Add a new connection. Returns False if label already exists.

        A remembered password also replaces the one stored for other connections to exactly
        the same server and user: an account has one password, and a login may use the entry
        of any of them. Connections with another SSH key are left alone, as their password
        can be the passphrase of that key. Pass ``password_is_new=False`` if the user did not
        just enter it.
        """
        if self.get_connection(conn.label) is not None:
            return False
        self._connections.append(conn)
        self.save()
        self._save_credentials(conn, password_is_new=password_is_new)
        return True

    def update_connection(self, label: str, conn: ConnectionConfig, *, password_is_new: bool = True) -> bool:
        """Update an existing connection by label. See add_connection() for *password_is_new*."""
        for i, existing in enumerate(self._connections):
            if existing.label == label:
                # Persist the metadata first so a keychain failure below
                # (raised as CredentialStoreError) cannot leave it half-updated.
                self._connections[i] = conn
                self.save()
                self._save_credentials(conn, old_label=label, password_is_new=password_is_new)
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

    @staticmethod
    def _copy_passwords_dict(pwds: dict) -> dict:
        return {k: dict(v) if isinstance(v, dict) else v for k, v in pwds.items()}

    def _load_all_passwords(self, force_reload: bool = False) -> dict:
        """Return a copy of the aggregate password blob from the keychain (cached).

        A failed read (locked keychain, access denied, corrupt JSON) returns a
        throw-away empty dict and leaves the cache *unloaded*, so a later
        :meth:`_save_all_passwords` cannot overwrite the real blob with it.
        """
        if not HAS_KEYRING:
            return {}
        with _keyring_lock:
            if self._session_only_passwords or (not force_reload and self._passwords_cache is not None):
                return self._copy_passwords_dict(self._passwords_cache or {})
            try:
                pwd_json = _keyring().get_password(KEYRING_SERVICE, "VFS_Passwords_JSON")
                loaded = json.loads(pwd_json) if pwd_json else {}
                if not isinstance(loaded, dict):
                    raise ValueError("password blob is not a JSON object")
            except Exception as e:
                if is_no_backend_error(e):
                    self._use_session_passwords(e)
                    return {}
                logger.error("Failed to load VFS passwords from keyring: %s", e)
                self._passwords_cache = None
                self._passwords_read_failed = True
                return {}
            self._passwords_cache = self._copy_passwords_dict(loaded)
            self._passwords_read_failed = False
            return self._copy_passwords_dict(self._passwords_cache)

    def _save_all_passwords(self, pwds: dict) -> None:
        """Persist the aggregate password blob.

        Raises :class:`CredentialStoreError` when the blob was never read
        successfully (writing would erase every other saved secret) or when the
        keychain write itself fails.
        """
        snapshot = self._copy_passwords_dict(pwds)
        to_persist = {k: v for k, v in snapshot.items() if v}
        if not HAS_KEYRING or self._session_only_passwords:
            self._passwords_cache = snapshot
            return
        with _keyring_lock:
            if self._passwords_cache is None:
                raise _unreadable_store_error()
            try:
                if not to_persist:
                    _keyring().delete_password(KEYRING_SERVICE, "VFS_Passwords_JSON")
                else:
                    _keyring().set_password(KEYRING_SERVICE, "VFS_Passwords_JSON", json.dumps(to_persist))
            except Exception as e:
                if not to_persist and _is_password_missing(e):
                    self._passwords_cache = snapshot
                    return
                if is_no_backend_error(e):
                    self._use_session_passwords(e)
                    self._passwords_cache = snapshot
                    return
                logger.error("Failed to save VFS passwords to keyring: %s", e)
                raise CredentialStoreError(
                    safe_tr("Failed to save the password to the system keychain: %s", e)
                ) from e
            self._passwords_cache = snapshot

    @property
    def passwords_are_session_only(self) -> bool:
        """True when no keyring exists and saved passwords last only until the app quits."""
        return self._session_only_passwords

    def _use_session_passwords(self, exc: BaseException) -> None:
        if not self._session_only_passwords:
            logger.warning(
                "No system keyring is available (%s); connection passwords are kept "
                "in memory for this session only.", exc,
            )
        self._session_only_passwords = True
        self._passwords_read_failed = False
        if self._passwords_cache is None:
            self._passwords_cache = {}

    def get_password(self, label: str) -> str:
        """Fetch password for a given connection label lazily."""
        conn = self.get_connection(label)
        if not conn or not conn.save_password:
            return ""

        with _keyring_lock:
            pwds = self._load_all_passwords()
            # Fallback to old individual keyring item if missing in JSON
            if label not in pwds and HAS_KEYRING and not self._session_only_passwords:
                try:
                    old_pwd = _keyring().get_password(KEYRING_SERVICE, label)
                    if old_pwd:
                        pwds[label] = old_pwd
                        self._save_all_passwords(pwds)
                        try:
                            _keyring().delete_password(KEYRING_SERVICE, label)
                        except Exception as del_ex:
                            if not _is_password_missing(del_ex):
                                logger.debug("Could not delete legacy keyring password for %s: %s", label, del_ex)
                    else:
                        # Cache empty in memory so we do not repeatedly probe keychain for missing legacy items
                        if self._passwords_cache is not None:
                            self._passwords_cache[label] = ""
                except Exception:
                    logger.warning("Could not read legacy keyring password for %s", label, exc_info=True)

        entry = pwds.get(label, "")
        if isinstance(entry, dict):
            return entry.get("password", "") or ""
        return str(entry) if entry else ""

    def get_client_credentials(self, label: str) -> tuple[str, str]:
        """Fetch custom client_id and client_secret for a given connection label lazily."""
        conn = self.get_connection(label)
        pwds = self._load_all_passwords()
        entry = pwds.get(label)

        if isinstance(entry, dict):
            cid = entry.get("client_id", "") or ""
            sec = entry.get("client_secret", "") or ""
            return cid, sec

        # Fallback to in-memory conn fields (useful in mock tests or before first save)
        cid = getattr(conn, "custom_client_id", "") or "" if conn else ""
        sec = getattr(conn, "custom_client_secret", "") or "" if conn else ""
        return cid, sec

    def _cleanup_legacy_keyring_items(self, *labels: str) -> None:
        """Best-effort cleanup of legacy per-connection keychain items."""
        if self._session_only_passwords:
            return
        for lbl in labels:
            if not lbl:
                continue
            try:
                if _keyring().get_password(KEYRING_SERVICE, lbl):
                    _keyring().delete_password(KEYRING_SERVICE, lbl)
            except Exception as ex:
                if not _is_password_missing(ex):
                    logger.debug("Could not clean up legacy keyring item %s: %s", lbl, ex)

    def _others_remembering_password(self, conn: ConnectionConfig) -> list[ConnectionConfig]:
        """Return the other connections that remember the same password (or passphrase) as *conn*."""
        from atbcmder.vfs.vfs_manager import _credentials_match
        return [
            c for c in self._connections
            if c is not conn and c.save_password and _credentials_match(
                c.scheme, c.host, c.user, c.port, conn.scheme, conn.host, conn.user, conn.port,
            )
            and (conn.scheme.lower() != "sftp" or c.private_key == conn.private_key)
        ]

    def _save_credentials(
        self, conn: ConnectionConfig, old_label: str = "", password_is_new: bool = False,
    ) -> None:
        """Save or clear password and custom client credentials in keyring."""
        if not HAS_KEYRING:
            return
        with _keyring_lock:
            pwds = self._load_all_passwords()
            if self._passwords_cache is None:
                raise _unreadable_store_error()

            pwd = conn.password if (conn.save_password and conn.password) else ""
            cid = (getattr(conn, "custom_client_id", "") or "").strip()
            sec = (getattr(conn, "custom_client_secret", "") or "").strip()

            renamed = bool(old_label and old_label != conn.label)
            had_existing = (conn.label in pwds) or (renamed and old_label in pwds)

            if renamed:
                pwds.pop(old_label, None)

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

            others = self._others_remembering_password(conn) if pwd and password_is_new else []
            for other in others:
                entry = pwds.get(other.label)
                pwds[other.label] = {**entry, "password": pwd} if isinstance(entry, dict) else pwd

            if had_existing or pwd or cid or sec:
                self._save_all_passwords(pwds)
            for other in others:
                other.password = pwd

            legacy_to_clean = []
            if not pwd:
                legacy_to_clean.append(conn.label)
            if renamed:
                legacy_to_clean.append(old_label)
            if legacy_to_clean:
                self._cleanup_legacy_keyring_items(*legacy_to_clean)

    def _save_password(self, conn: ConnectionConfig) -> None:
        """Backward-compatible alias for _save_credentials."""
        self._save_credentials(conn)

    def _delete_password(self, label: str) -> None:
        if not HAS_KEYRING:
            return
        with _keyring_lock:
            pwds = self._load_all_passwords()
            if self._passwords_cache is None:
                raise _unreadable_store_error()
            if label in pwds:
                del pwds[label]
                self._save_all_passwords(pwds)
            self._cleanup_legacy_keyring_items(label)

    # --- query ---------------------------------------------------------------

    def list_by_scheme(self, scheme: str) -> list[ConnectionConfig]:
        """Return connections matching a protocol scheme."""
        return [c for c in self._connections if c.scheme == scheme]

    def __len__(self) -> int:
        return len(self._connections)

    def __iter__(self) -> Iterator[ConnectionConfig]:
        return iter(self._connections)