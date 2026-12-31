"""
Base class for network VFS drivers and URI parsing.

VFS URLs follow the pattern:
    vfs://{scheme}://{user}@{host}:{port}/{path}

Examples:
    vfs://sftp://user@example.com:22/home/user/
    vfs://ftp://anonymous@ftp.example.com:21/pub/
    vfs://smb://user@server/share/
    vfs://webdav://user@server:443/
    vfs://gdrive://user@/

The ``scheme`` after ``vfs://`` identifies which driver handles the URL.
"""

from __future__ import annotations

import re
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Callable, Optional
from urllib.parse import quote, unquote, urlparse

from atbcmder.core.i18n import safe_tr


# ---------------------------------------------------------------------------
# URL parsing & construction
# ---------------------------------------------------------------------------

def _encode_vfs_path(path: str) -> str:
    """Normalize a VFS path and escape URI delimiter characters (%, #, ?).

    Leaves spaces and non-ASCII characters unescaped so panel paths stay
    readable and compatible with callers that do not unquote path strings,
    while preventing '?' and '#' from truncating paths in URL parsers.
    """
    raw = str(path) if path is not None and not isinstance(path, str) else path
    clean_path = re.sub(r"/+", "/", raw) if raw else "/"
    if not clean_path.startswith("/"):
        clean_path = "/" + clean_path
    return clean_path.replace("%", "%25").replace("#", "%23").replace("?", "%3F")


def _encode_vfs_user(scheme: str, user: str) -> str:
    """Percent-encode a VFS username for safe URI embedding."""
    if not user:
        return ""
    user_str = user if isinstance(user, str) else str(user)
    if scheme in ("gdrive", "dropbox"):
        # Preserve single '@' for email account identifiers while escaping URI delimiters.
        if user_str.count("@") <= 1 and ":" not in user_str:
            return quote(user_str, safe="@")
    return quote(user_str, safe="")


def format_vfs_uri(
    scheme: str,
    user: str = "",
    host: str = "",
    port: int = 0,
    path: str = "/",
    *,
    cloud_default_user: str = "",
) -> str:
    """Build a canonical ``vfs://`` URI with properly encoded userinfo and path."""
    encoded_path = _encode_vfs_path(path)
    if scheme in ("gdrive", "dropbox"):
        effective_user = user or cloud_default_user
        userinfo = _encode_vfs_user(scheme, effective_user)
        return f"vfs://{scheme}://{userinfo}{encoded_path}"

    userinfo = f"{_encode_vfs_user(scheme, user)}@" if user else ""
    formatted_host = f"[{host}]" if host and ":" in host and not host.startswith("[") else host
    port_part = f":{port}" if port else ""
    return f"vfs://{scheme}://{userinfo}{formatted_host}{port_part}{encoded_path}"


@dataclass
class VFSURL:
    """Parsed VFS network URL."""

    scheme: str          # sftp, ftp, smb, webdav, gdrive
    user: str            # username ("" if anonymous)
    password: str        # password ("" if none)
    host: str            # hostname
    port: int            # port (0 = protocol default)
    path: str            # remote path (always starts with /)
    label: str = ""      # optional display label
    private_key: str = ""  # SSH private key path (SFTP)

    @property
    def uri(self) -> str:
        """Reconstruct the full vfs:// URI."""
        return format_vfs_uri(self.scheme, self.user, self.host, self.port, self.path)


# ``{archive scheme}://{folder in the archive}::{address of the archive}``
_CHAIN_RE = re.compile(r"(?P<scheme>zip|tar|7zip|sevenzip|rar)(?:://(?P<rest>.*)|(?P<bare>::.*))",
                       re.IGNORECASE | re.DOTALL)
_CHAIN_TARGET_RE = re.compile(r"(?P<inner>.*)::(?P<target>[a-z0-9]+://.*)", re.IGNORECASE | re.DOTALL)


def split_chained_vfs(uri: str) -> Optional[tuple[str, str, str]]:
    """Split ``vfs://zip://inner::sftp://host/a.zip`` into ``("zip", "inner", "sftp://host/a.zip")``.

    Returns ``None`` for every other address. ``::`` joins the two parts only after an archive
    scheme; elsewhere it belongs to a name (``sftp://host/a::b``) or to an IPv6 host. Within a
    chained address it is the one in front of the archive's own scheme, as both parts may hold
    more. If the archive has no scheme (a local path), the last one counts.
    """
    chain = _CHAIN_RE.fullmatch(uri.removeprefix("vfs://"))
    if not chain:
        return None
    rest = chain["bare"] or chain["rest"]
    if match := _CHAIN_TARGET_RE.fullmatch(rest):
        return chain["scheme"], match["inner"], match["target"]
    inner, separator, target = rest.rpartition("::")
    return (chain["scheme"], inner, target) if separator else None


def parse_vfs_url(url: str) -> Optional[VFSURL]:
    """Parse a ``vfs://`` URL into a :class:`VFSURL`.

    Returns ``None`` if the URL doesn't start with ``vfs://`` or is malformed.
    """
    if not url.startswith("vfs://"):
        return None
    # Strip "vfs://" prefix, leaving the embedded scheme URL
    rest = url[6:]  # len("vfs://") == 6
    # The embedded scheme is the first segment before "://"
    if "://" not in rest:
        return None
    embedded_scheme, after_scheme = rest.split("://", 1)
    if not embedded_scheme:
        return None

    # Split authority and path before urlparse so '?' and '#' in filenames are
    # never interpreted as HTTP query/fragment delimiters and truncated.
    if "/" in after_scheme:
        authority, path_tail = after_scheme.split("/", 1)
        raw_path = "/" + path_tail
    else:
        authority = after_scheme
        raw_path = "/"

    try:
        parsed = urlparse(f"{embedded_scheme}://{authority}/")
        port = parsed.port or 0
    except ValueError:
        return None

    user = parsed.username or ""
    password = parsed.password or ""
    host = parsed.hostname or ""
    path = re.sub(r"/+", "/", unquote(raw_path))
    if not path.startswith("/"):
        path = "/" + path

    # For cloud storage (gdrive, dropbox), authority represents account identifier (e.g. email)
    if embedded_scheme in ("gdrive", "dropbox"):
        if host and user:
            user = f"{user}@{host}"
            host = ""
        elif host and not user:
            user = host
            host = ""

    return VFSURL(
        scheme=embedded_scheme,
        user=unquote(user),
        password=unquote(password),
        host=host,
        port=port,
        path=path,
    )


# ---------------------------------------------------------------------------
# Remote file entry
# ---------------------------------------------------------------------------

@dataclass
class RemoteEntry:
    """Lightweight representation of a remote filesystem entry."""

    name: str
    path: str
    is_dir: bool
    is_link: bool = False
    size: int = -1
    mtime: float = 0.0
    mode: int = 0
    owner: str = ""

    @property
    def is_hidden(self) -> bool:
        return self.name.startswith(".")


# ---------------------------------------------------------------------------
# Abstract base class
# ---------------------------------------------------------------------------

class BaseNetworkVFS(ABC):
    """Abstract base for network VFS drivers.

    Subclasses implement the protocol-specific I/O methods.
    The base class provides retry, timeout, and credentials injection.
    """

    # Default timeouts (seconds)
    CONNECT_TIMEOUT: int = 30
    READ_TIMEOUT: int = 60
    MAX_RETRIES: int = 3

    DEFAULT_PORTS = {
        "sftp": 22,
        "ftp": 21,
        "ftps": 990,
        "smb": 445,
        "webdav": 80,
        "webdavs": 443,
        "gdrive": 443,
        "dropbox": 443,
    }

    def __init__(self, url: VFSURL, password: str = "") -> None:
        self._url = url
        self._password = password or url.password
        self._connected = False
        self._port = url.port or self.DEFAULT_PORTS.get(url.scheme, 0)
        self.last_error: str = ""

    # --- connection lifecycle -------------------------------------------------

    @abstractmethod
    def connect(self) -> bool:
        """Establish connection. Returns True on success."""
        ...

    @abstractmethod
    def close(self) -> None:
        """Close the connection and free resources."""
        ...

    @property
    def is_connected(self) -> bool:
        return self._connected

    # --- directory listing ----------------------------------------------------

    @abstractmethod
    def listdir(self, path: str = "") -> list[RemoteEntry]:
        """List entries in *path* (relative to root if empty)."""
        ...

    @abstractmethod
    def stat(self, path: str) -> Optional[RemoteEntry]:
        """Get entry info for a single path."""
        ...

    # --- file transfer --------------------------------------------------------

    @abstractmethod
    def download(
        self,
        remote_path: str,
        local_path: str,
        progress_callback: Optional[Callable[[int, int], None]] = None,
    ) -> bool:
        """Download a remote file to a local path."""
        ...

    @abstractmethod
    def upload(
        self,
        local_path: str,
        remote_path: str,
        progress_callback: Optional[Callable[[int, int], None]] = None,
    ) -> bool:
        """Upload a local file to a remote path."""
        ...

    # --- file operations ------------------------------------------------------

    @abstractmethod
    def rmdir(self, path: str) -> bool:
        """Remove a remote empty directory."""
        ...

    @abstractmethod
    def remove(self, path: str) -> bool:
        """Remove a remote file."""
        ...

    def _require_empty_dir(self, path: str) -> bool:
        """True when *path* is a directory whose listing succeeded and is empty.

        Backends whose delete call is recursive use this before ``rmdir`` so a
        failed listing is never mistaken for an empty directory.
        """
        st = self.stat(path)
        if not st or not st.is_dir or st.is_link:
            self.last_error = safe_tr("Not a directory: %s", path)
            return False
        self.last_error = ""
        entries = self.listdir(path)
        if self.last_error:
            return False
        if any(entry.name not in (".", "..") for entry in entries):
            self.last_error = safe_tr("Directory not empty: %s", path)
            return False
        return True

    def rmtree(self, path: str) -> bool:
        """Recursively remove a remote directory or file.

        A symbolic link is removed itself; its target is never listed.
        """
        if self._url.scheme in ("gdrive", "dropbox"):
            return self.remove(path)
        st = self.stat(path)
        if not st:
            return False
        if not st.is_dir or st.is_link:
            return self.remove(path)
        self.last_error = ""
        entries = self.listdir(path)
        if self.last_error:
            return False
        for entry in entries:
            if entry.name in (".", ".."):
                continue
            child_path = entry.path or f"{path.rstrip('/')}/{entry.name}"
            if entry.is_dir and not entry.is_link:
                if not self.rmtree(child_path):
                    return False
            else:
                if not self.remove(child_path):
                    return False
        return self.rmdir(path)

    @abstractmethod
    def mkdir(self, path: str) -> bool:
        """Create a remote directory."""
        ...

    def makedirs(self, path: str) -> bool:
        """Recursively create directories on remote VFS."""
        parts = [p for p in path.split('/') if p]
        curr = ""
        for part in parts:
            curr = f"{curr}/{part}"
            try:
                st = self.stat(curr)
            except Exception:
                st = None
            if st:
                if not st.is_dir:
                    return False
            else:
                if not self.mkdir(curr):
                    return False
        return True

    @abstractmethod
    def rename(self, old_path: str, new_path: str) -> bool:
        """Rename/mmove a remote file or directory."""
        ...

    def get_disk_usage(self, path: str = "") -> tuple[int, int, int]:
        """Return (total, used, free) in bytes, or (0, 0, 0) if unsupported."""
        return (0, 0, 0)

    # --- helpers -------------------------------------------------------------

    def _retry(self, func: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
        """Execute *func* with retry logic.

        Non-retriable errors (e.g. :class:`~atbcmder.vfs.cloud_auth.VFSAuthExpiredError`)
        are re-raised immediately without consuming retry attempts.
        """
        # Lazy import to avoid circular dependency: base_network ← cloud_auth
        try:
            from atbcmder.vfs.cloud_auth import VFSAuthExpiredError as _AuthErr
        except ImportError:
            _AuthErr = None  # type: ignore[assignment,misc]

        last_exc: Exception | None = None
        for attempt in range(self.MAX_RETRIES):
            try:
                return func(*args, **kwargs)
            except Exception as exc:
                if _AuthErr is not None and isinstance(exc, _AuthErr):
                    raise  # auth errors are permanent — no point retrying
                last_exc = exc
                if attempt < self.MAX_RETRIES - 1:
                    time.sleep(2 ** attempt)  # exponential backoff
        if last_exc is not None:
            raise last_exc
        raise RuntimeError("No retries performed")

    def local_path(self, remote_path: str) -> Optional[str]:
        """Return the real local filesystem path for *remote_path*, or ``None``.

        Only drivers that back a locally-mounted filesystem (e.g.
        :class:`~atbcmder.vfs.samba_mounter.SambaMounter` via ``mount_smbfs``)
        should override this.  When a non-``None`` value is returned, callers
        may use the path directly instead of downloading to a temporary file —
        which is what enables transparent streaming playback of remote media.
        """
        return None

    def __repr__(self) -> str:
        return f"<{self.__class__.__name__} {self._url.scheme}://{self._url.host}>"