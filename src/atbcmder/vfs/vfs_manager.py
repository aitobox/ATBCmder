"""
VFSManager: Singleton management and caching of fsspec filesystems.
"""

from __future__ import annotations

import logging
import io
import os
import posixpath
import sys
import tempfile
import threading
import urllib.parse
import weakref
from collections import OrderedDict
from typing import Any, Dict, Optional, Tuple, TYPE_CHECKING

import fsspec
from fsspec.core import OpenFile
from fsspec.implementations.local import LocalFileSystem
from fsspec.implementations.zip import ZipFileSystem

# Imported for its side effect: registers the custom 7z fsspec backend.
import atbcmder.vfs.sevenzip_fs  # noqa: F401
from atbcmder.vfs.base_network import split_chained_vfs
from atbcmder.vfs.sevenzip_fs import SevenZipFileSystem
from atbcmder.vfs.rar_fs import RarFileSystem, parse_panel_rar_path
from atbcmder.vfs.zip_fs import parse_panel_zip_path, prepare_zip_filesystem

logger = logging.getLogger(__name__)


_ATB_SFTP_CLASS_PATH = "atbcmder.vfs.sftp_fsspec.ATBSFTPFileSystem"


def register_hardened_sftp() -> None:
    """Make fsspec resolve ``sftp``/``ssh`` to the host-key-verifying class.

    Chained URLs (``zip://::sftp://…``) and ``fsspec.open`` instantiate the
    target filesystem themselves, so the registry must point at the hardened
    class. The class path is registered lazily to avoid importing paramiko at
    startup, unless fsspec has already materialised its own class.
    """
    from fsspec.registry import register_implementation, registry

    for proto in ("sftp", "ssh"):
        if proto in registry:
            from atbcmder.vfs.sftp_fsspec import ATBSFTPFileSystem
            if registry[proto] is not ATBSFTPFileSystem:
                register_implementation(proto, ATBSFTPFileSystem, clobber=True)
        else:
            register_implementation(proto, _ATB_SFTP_CLASS_PATH, clobber=True)


register_hardened_sftp()

# ---------------------------------------------------------------------------
# Shared encoding utilities for VFS protocols
# ---------------------------------------------------------------------------
# Many legacy network servers (FTP, SFTP) send filenames in non-UTF-8
# encodings (e.g. GBK on Chinese NAS devices).  These utilities provide a
# consistent way to handle encoding issues across all VFS protocols.

# Encoding cascade ordered by likelihood for CJK-heavy environments.
# latin-1 is always last as a lossless byte-transparent fallback.
_ENCODING_CASCADE = (
    'utf-8', 'gbk', 'gb18030', 'gb2312', 'big5',
    'shift_jis', 'euc-kr', 'euc-jp', 'latin-1',
)


def fix_vfs_filename(name: str, *, source_encoding: str = 'latin-1') -> str:
    """Re-decode a filename that was decoded with a byte-transparent encoding.

    When we force ftplib / paramiko to use latin-1 decoding to avoid
    UnicodeDecodeError, the resulting Python str is *not* the real text —
    each char maps 1:1 to the original byte.  This function encodes back
    to bytes and then tries a cascade of real encodings to produce the
    correct human-readable string.

    If the string is already valid ASCII / UTF-8 (the common case), the
    function returns it unchanged with negligible overhead.
    """
    # Fast path: pure ASCII is always correct
    if name.isascii():
        return name
    try:
        raw = name.encode(source_encoding)
    except (UnicodeEncodeError, UnicodeDecodeError):
        return name
    for enc in _ENCODING_CASCADE:
        try:
            return raw.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
    return name  # keep as-is if nothing works


def fix_vfs_details(details: list, *, source_encoding: str = 'latin-1') -> list:
    """Apply fix_vfs_filename to a list of fsspec detail dicts or path strings."""
    fixed = []
    for item in details:
        if isinstance(item, dict) and 'name' in item:
            item = dict(item)
            item['name'] = fix_vfs_filename(item['name'], source_encoding=source_encoding)
        elif isinstance(item, str):
            item = fix_vfs_filename(item, source_encoding=source_encoding)
        fixed.append(item)
    return fixed


# ---------------------------------------------------------------------------
# Monkey-patch: fsspec FTPFileSystem
# ---------------------------------------------------------------------------
# 1. Python 3.9+ changed ftplib.FTP.encoding from 'latin-1' to 'utf-8',
#    causing UnicodeDecodeError on servers with non-UTF-8 filenames.
#    We patch _connect to reset encoding to 'latin-1'.
# 2. FTPFileSystem.info uses lstrip("/") on the parent path, breaking
#    absolute-path dircache hits.
try:
    from fsspec.implementations.ftp import FTPFileSystem

    _orig_ftp_connect = FTPFileSystem._connect

    def _patched_ftp_connect(self):
        _orig_ftp_connect(self)
        if hasattr(self, 'ftp') and self.ftp is not None:
            enc = getattr(self, "_custom_encoding", None) or 'latin-1'
            self.ftp.encoding = enc
            if hasattr(self.ftp, "sock") and self.ftp.sock:
                try:
                    self.ftp.file = self.ftp.sock.makefile("r", encoding=enc)
                except Exception as exc:
                    logger.debug("FTP control socket makefile skipped: %s", exc)  # control socket may not be open yet; next connect re-creates it
            if hasattr(self, "_custom_passive"):
                try:
                    self.ftp.set_pasv(bool(self._custom_passive))
                except Exception:
                    logger.warning("Could not set FTP passive mode", exc_info=True)

    FTPFileSystem._connect = _patched_ftp_connect

    def _patched_ftp_info(self, path, **kwargs):
        path = self._strip_protocol(path)
        if path == "/":
            return {"name": "/", "size": 0, "type": "directory"}
        parent = self._parent(path)
        if not parent:
            parent = "/"
        files = self.ls(parent, True)
        try:
            out = next(f for f in files if f["name"].lstrip("/") == path.lstrip("/"))
        except StopIteration as exc:
            raise FileNotFoundError(path) from exc
        return out

    FTPFileSystem.info = _patched_ftp_info

    # Servers without REST (#411): resolve ftp:// (chained URLs too) to the class that copes.
    from fsspec.registry import register_implementation
    from atbcmder.vfs.ftp_fsspec import ATBFTPFileSystem
    register_implementation("ftp", ATBFTPFileSystem, clobber=True)
    # fsspec has no "ftps"; archives on an FTPS server name it as their target (see parse_url).
    register_implementation("ftps", "atbcmder.vfs.ftps_fsspec.ATBFTPSFileSystem", clobber=True)
except ImportError:
    pass

# ---------------------------------------------------------------------------
# Monkey-patch: fsspec SFTPFileSystem (via paramiko)
# ---------------------------------------------------------------------------
# paramiko's msg.get_text() → util.u() calls bytes.decode("utf-8") in
# strict mode. Non-UTF-8 filenames (GBK etc.) crash the entire ls().
# We patch paramiko.util.u to use surrogateescape so bad bytes become
# surrogate characters instead of raising UnicodeDecodeError. The
# fix_vfs_filename cascade later recovers them to the correct encoding.
# Applied on first SFTP use rather than at import: importing paramiko costs
# ~17 MB RSS and ~0.1 s of startup for users who never open SFTP.
_paramiko_patched = False
_paramiko_patch_lock = threading.Lock()


def ensure_paramiko_patched() -> None:
    """Patch ``paramiko.util.u`` once; safe to call repeatedly."""
    global _paramiko_patched
    if _paramiko_patched:
        return
    with _paramiko_patch_lock:
        if _paramiko_patched:
            return
        try:
            import paramiko.util as _paramiko_util
        except ImportError:
            _paramiko_patched = True
            return

        def _patched_paramiko_u(s, encoding='utf-8'):
            """Decode bytes with surrogateescape to avoid UnicodeDecodeError."""
            if isinstance(s, bytes):
                try:
                    return s.decode(encoding)
                except UnicodeDecodeError:
                    return s.decode('latin-1')
            return s

        _paramiko_util.u = _patched_paramiko_u
        _paramiko_patched = True
# ---------------------------------------------------------------------------
if TYPE_CHECKING:
    from fsspec.spec import AbstractFileSystem

# Default ports for network protocols
DEFAULT_PORTS: Dict[str, int] = {
    "sftp": 22,
    "ftp": 21,
    "ftps": 990,
    "smb": 445,
    "webdav": 80,
    "webdavs": 443,
    "http": 80,
    "https": 443,
    "gdrive": 443,
    "dropbox": 443,
}


class _CloudVFSWriteFile(io.RawIOBase):
    """File-like writable buffer that uploads to remote VFS upon closing."""

    def __init__(self, adapter: "CloudVFSAdapter", path: str, mode: str = "wb") -> None:
        super().__init__()
        self.adapter = adapter
        self.path = path
        self.mode = mode
        self._temp_file = tempfile.NamedTemporaryFile(mode="wb", delete=False)  # noqa: SIM115  # closed by _CloudVFSWriteFile.close()
        self._tmp_path = self._temp_file.name
        self._closed = False
        self._aborted = False

    def write(self, b: bytes | bytearray | memoryview) -> int:
        if self._closed:
            raise ValueError("I/O operation on closed file")
        return self._temp_file.write(b)

    def flush(self) -> None:
        if not self._closed:
            self._temp_file.flush()

    def seek(self, offset: int, whence: int = 0) -> int:
        return self._temp_file.seek(offset, whence)

    def tell(self) -> int:
        return self._temp_file.tell()

    def abort(self) -> None:
        """Mark as aborted so nothing is uploaded on close."""
        self._aborted = True

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            self._temp_file.close()
            if not self._aborted:
                ok = self.adapter.driver.upload(self._tmp_path, self.path)
                if not ok:
                    err = getattr(self.adapter.driver, "last_error", "") or "upload failed"
                    raise OSError(f"Failed to upload to {self.path}: {err}")
                if hasattr(self.adapter, "invalidate_cache"):
                    self.adapter.invalidate_cache(posixpath.dirname(self.path))
        finally:
            try:
                os.unlink(self._tmp_path)
            except OSError:  # best-effort cleanup; the operation's own result is already reported
                pass

    @property
    def closed(self) -> bool:
        return self._closed

    def readable(self) -> bool:
        return False

    def writable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return True

    def __enter__(self) -> "_CloudVFSWriteFile":
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        if exc_type is not None:
            self.abort()
        self.close()


class _CloudVFSReadFile(io.RawIOBase):
    """File-like readable stream backed by a temporary file that unlinks on close."""

    def __init__(self, tmp_path: str, mode: str = "rb") -> None:
        super().__init__()
        self._tmp_path = tmp_path
        self._file = open(tmp_path, "rb")  # noqa: SIM115  # closed by _CloudVFSReadFile.close()
        self._closed = False

    def read(self, size: int = -1) -> bytes:
        if self._closed:
            raise ValueError("I/O operation on closed file")
        return self._file.read(size)

    def readinto(self, b: Any) -> int:
        if self._closed:
            raise ValueError("I/O operation on closed file")
        return self._file.readinto(b)

    def seek(self, offset: int, whence: int = 0) -> int:
        if self._closed:
            raise ValueError("I/O operation on closed file")
        return self._file.seek(offset, whence)

    def tell(self) -> int:
        if self._closed:
            raise ValueError("I/O operation on closed file")
        return self._file.tell()

    def readable(self) -> bool:
        return True

    def writable(self) -> bool:
        return False

    def seekable(self) -> bool:
        return True

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            self._file.close()
        finally:
            try:
                os.unlink(self._tmp_path)
            except OSError:  # best-effort cleanup; the operation's own result is already reported
                pass

    @property
    def closed(self) -> bool:
        return self._closed

    def __enter__(self) -> "_CloudVFSReadFile":
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self.close()


class CloudVFSAdapter(fsspec.AbstractFileSystem):
    """fsspec adapter bridging BaseNetworkVFS drivers (GDriveVFS, DropboxVFS, WebDAVVFS) to AbstractFileSystem."""

    # fsspec would keep every instance and return it again for "equal" arguments: a closed
    # connection after a disconnect, or another account's, as drivers print without the user.
    # VFSManager and VFSSessionCache decide which connections are reused.
    cachable = False

    def __init__(self, driver: Any, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.driver = driver

    def invalidate_cache(self, path: Optional[str] = None) -> None:
        super().invalidate_cache(path)
        if hasattr(self.driver, "invalidate_cache"):
            try:
                self.driver.invalidate_cache(path)
            except Exception as exc:
                logger.debug("Cloud VFS invalidate_cache failed: %s", exc)  # cache invalidation is best-effort

    def close(self) -> None:
        if hasattr(self.driver, "close"):
            try:
                self.driver.close()
            except Exception as exc:
                logger.debug("Cloud VFS driver close failed: %s", exc)  # driver may already be closed

    def ls(self, path: str, detail: bool = True, **kwargs: Any) -> list[Any]:
        entries = self.driver.listdir(path)
        if not entries and getattr(self.driver, "last_error", ""):
            err = self.driver.last_error
            raise OSError(f"Failed to list directory '{path}': {err}")
        if not detail:
            return [e.path for e in entries]
        res = []
        for e in entries:
            res.append({
                "name": e.path,
                "size": e.size if not e.is_dir else 0,
                "type": "directory" if e.is_dir else "file",
                "mtime": e.mtime,
            })
        return res

    def info(self, path: str, **kwargs: Any) -> dict[str, Any]:
        st = self.driver.stat(path)
        if not st:
            raise FileNotFoundError(path)
        return {
            "name": st.path,
            "size": st.size if not st.is_dir else 0,
            "type": "directory" if st.is_dir else "file",
            "mtime": st.mtime,
        }

    def rm_file(self, path: str) -> None:
        if not self.driver.remove(path):
            err = getattr(self.driver, "last_error", "") or "delete failed"
            raise OSError(f"Failed to delete {path}: {err}")
        self.invalidate_cache(posixpath.dirname(path))

    def rm(self, path: str, recursive: bool = False, maxdepth: Any = None) -> None:
        if recursive and hasattr(self.driver, "rmtree"):
            ok = self.driver.rmtree(path)
        else:
            ok = self.driver.remove(path)
        if not ok:
            err = getattr(self.driver, "last_error", "") or "delete failed"
            raise OSError(f"Failed to delete {path}: {err}")
        self.invalidate_cache(posixpath.dirname(path))

    def mkdir(self, path: str, create_parents: bool = True, **kwargs: Any) -> None:
        if not path or path in ("/", ""):
            return
        if create_parents:
            self.makedirs(path, exist_ok=True)
            return
        if not self.driver.mkdir(path):
            err = getattr(self.driver, "last_error", "") or "mkdir failed"
            raise OSError(f"Failed to create directory {path}: {err}")
        self.invalidate_cache(posixpath.dirname(path))

    def makedirs(self, path: str, exist_ok: bool = True) -> None:
        if not path or path in ("/", ""):
            return
        if exist_ok and self.exists(path):
            return
        if hasattr(self.driver, "makedirs"):
            if not self.driver.makedirs(path):
                err = getattr(self.driver, "last_error", "") or "makedirs failed"
                raise OSError(f"Failed to create directories {path}: {err}")
        else:
            if not self.driver.mkdir(path):
                err = getattr(self.driver, "last_error", "") or "mkdir failed"
                raise OSError(f"Failed to create directory {path}: {err}")
        self.invalidate_cache(posixpath.dirname(path))

    def mv(self, path1: str, path2: str, **kwargs: Any) -> None:
        if not self.driver.rename(path1, path2):
            err = getattr(self.driver, "last_error", "") or f"Failed to move {path1} to {path2}"
            raise OSError(err)
        self.invalidate_cache(posixpath.dirname(path1))
        self.invalidate_cache(posixpath.dirname(path2))

    def _open(
        self,
        path: str,
        mode: str = "rb",
        block_size: Any = None,
        autocommit: bool = True,
        cache_options: Any = None,
        **kwargs: Any,
    ) -> Any:
        """Open a remote file for reading or writing."""
        if "a" in mode:
            # Uploading only the appended bytes would replace the remote file.
            raise OSError(f"Append mode is not supported on this remote backend: {path}")
        if "w" in mode or "x" in mode:
            writer = _CloudVFSWriteFile(self, path, mode=mode)
            if "b" not in mode:
                return io.TextIOWrapper(writer, encoding=kwargs.get("encoding", "utf-8"))
            return writer

        with tempfile.NamedTemporaryFile(delete=False) as tmp:
            tmp_path = tmp.name

        ok = self.driver.download(path, tmp_path)
        if not ok:
            err = getattr(self.driver, "last_error", "") or "download failed"
            try:
                os.unlink(tmp_path)
            except OSError:  # best-effort cleanup; the operation's own result is already reported
                pass
            raise OSError(f"Cannot open {path}: {err}")

        reader = _CloudVFSReadFile(tmp_path, mode=mode)
        if "b" not in mode:
            return io.TextIOWrapper(reader, encoding=kwargs.get("encoding", "utf-8"))
        return reader


class WebDAVFileSystem(CloudVFSAdapter):
    """fsspec ``webdav`` backend over the panel's webdavclient3 driver.

    fsspec maps ``webdav`` to webdav4, which the app bundle does not ship.
    get_fs() and archives stored on a WebDAV server both instantiate whatever
    class is registered for ``webdav``, so registering this one keeps every
    WebDAV operation on the client the panel already uses.
    """

    protocol = "webdav"

    def __init__(
        self,
        host: str,
        port: int = 0,
        username: str = "",
        password: str = "",
        secure: bool = False,
        verify_ssl: bool = True,
        timeout: int = 0,
        root: str = "/",
        **kwargs: Any,
    ) -> None:
        from atbcmder.vfs.base_network import VFSURL
        from atbcmder.vfs.webdav_vfs import WebDAVVFS

        remote_root = root or "/"
        url = VFSURL("webdavs" if secure else "webdav", username, password, host, port, remote_root)
        driver = WebDAVVFS(url, password, verify_ssl=verify_ssl, timeout=timeout)
        if not driver.connect():
            raise ConnectionError(f"Failed to connect to WebDAV server {host}: {driver.last_error}")
        super().__init__(driver, **kwargs)


fsspec.register_implementation("webdav", WebDAVFileSystem, clobber=True)


# Archive filesystems kept open in VFSManager._fs_cache (least recently used
# beyond this are evicted). Network connections are never evicted.
MAX_CACHED_ARCHIVES = 16
_ARCHIVE_FS_TYPES = (ZipFileSystem, SevenZipFileSystem, RarFileSystem)


def _close_zip_handles(zf: Any, opened: Any) -> None:
    """weakref.finalize callback: release a ZipFileSystem's handles without the fs."""
    try:
        zf.close()
    except Exception as exc:
        logger.debug("Evicted ZIP close failed: %s", exc)  # already closed
    if opened is not None and hasattr(opened, "__exit__"):
        try:
            opened.__exit__(None, None, None)
        except Exception as exc:
            logger.debug("Evicted ZIP backing file close failed: %s", exc)  # already closed


class VFSManager:
    """
    Singleton manager for creating, caching, and retrieving fsspec AbstractFileSystem instances.
    """

    _instance: Optional["VFSManager"] = None
    _instance_lock: threading.Lock = threading.Lock()

    def __init__(self) -> None:
        self._fs_cache: OrderedDict[str, AbstractFileSystem] = OrderedDict()
        self._cache_lock: threading.Lock = threading.Lock()
        # Counts dropped connections: get_fs() must not cache one it began opening before a drop.
        self._drops = 0
        self._local_fs: LocalFileSystem = LocalFileSystem()

    @classmethod
    def get_instance(cls) -> "VFSManager":
        """
        Get or create the singleton instance of VFSManager.
        """
        if cls._instance is None:
            with cls._instance_lock:
                if cls._instance is None:
                    cls._instance = cls()
        return cls._instance

    @classmethod
    def reset_instance(cls) -> None:
        """
        Reset the singleton instance (mainly for test teardown).
        """
        with cls._instance_lock:
            if cls._instance is not None:
                cls._instance.clear_cache()
                cls._instance = None

    def parse_url(self, path_or_url: str) -> Dict[str, Any]:
        """
        Parse a local path, file:// URL, vfs:// network URI, or zip:// URI.
        Returns a dict containing scheme, user, password, host, port, clean_path, cache_key, and fs_kwargs.
        """
        if path_or_url.startswith("vfs://"):
            panel_path = path_or_url[6:]
            if os.path.isabs(panel_path):
                archive = parse_panel_zip_path(panel_path)
                if archive is not None:
                    archive_path, inner_path = archive
                    return {
                        "scheme": "zip", "user": "", "password": "",
                        "host": "", "port": None, "clean_path": inner_path,
                        "archive_path": archive_path,
                        "cache_key": f"zip://{archive_path}",
                        "fs_kwargs": {"fo": archive_path},
                    }
                archive = parse_panel_rar_path(panel_path)
                if archive is not None:
                    archive_path, inner_path = archive
                    return {
                        "scheme": "rar", "user": "", "password": "",
                        "host": "", "port": None, "clean_path": inner_path,
                        "archive_path": archive_path,
                        "cache_key": f"rar://{archive_path}",
                        "fs_kwargs": {"fo": archive_path},
                    }

        url = path_or_url.strip()

        # Handle vfs:// prefix
        if url.startswith("vfs://"):
            url = url[6:]

        # Handle file:// or local path
        if url.startswith("file://"):
            rest = url[7:]
            if rest.startswith("localhost/"):
                rest = rest[len("localhost"):]
            clean_path = urllib.parse.unquote(rest)
            return {
                "scheme": "file",
                "user": "",
                "password": "",
                "host": "",
                "port": None,
                "clean_path": clean_path,
                "cache_key": "file://",
                "fs_kwargs": {},
            }

        # Handle fsspec protocol chaining (e.g. zip://subdir::sftp://host/file.zip)
        if chain := split_chained_vfs(url):
            scheme, inner_path, target_url = chain

            if inner_path.startswith("/"):
                inner_path = inner_path.lstrip("/")

            parsed_target = self.parse_url(target_url)
            target_protocol = parsed_target["scheme"]
            target_options = dict(parsed_target["fs_kwargs"])
            if target_options.pop("tls", False):
                # ftps:// parses to "ftp" plus "tls", which fsspec would open without
                # checking the certificate. "ftps" is the class that checks it.
                target_protocol = "ftps"
            if parsed_target["scheme"] == "ftp" and "encoding" in target_options:
                target_options["control_encoding"] = target_options.pop("encoding")

            fs_kwargs = {
                "target_protocol": target_protocol,
                "target_options": target_options,
                "fo": parsed_target["clean_path"]
            }

            return {
                "scheme": scheme.lower(),
                "user": "",
                "password": "",
                "host": "",
                "port": None,
                "clean_path": inner_path,
                "target_url": target_url,
                "cache_key": f"{scheme}://::{parsed_target['cache_key']}_{parsed_target['clean_path']}",
                "fs_kwargs": fs_kwargs,
                "options": parsed_target.get("options"),
            }

        # Check if URL contains network scheme (e.g. sftp://, ftp://, smb://, webdav://)
        if "://" in url:
            scheme_part, rest = url.split("://", 1)
            scheme = scheme_part.lower()

            if scheme in ("zip", "tar", "sevenzip", "rar") and "!" in rest:
                archive_path, inner_path = rest.split("!", 1)
                return {
                    "scheme": scheme,
                    "user": "",
                    "password": "",
                    "host": "",
                    "port": None,
                    "clean_path": urllib.parse.unquote(inner_path),
                    "archive_path": urllib.parse.unquote(archive_path),
                    "cache_key": f"{scheme}://{archive_path}",
                    "fs_kwargs": {"fo": urllib.parse.unquote(archive_path)},
                }

            # Split authority from path before calling urlparse() so raw '#' and '?' in
            # remote paths are never truncated as fragments or query strings, and decode
            # percent-encoded credentials/paths from format_vfs_uri().
            authority, sep, path_part = rest.partition("/")
            parsed = urllib.parse.urlparse(f"{scheme}://{authority}")

            user = urllib.parse.unquote(parsed.username) if parsed.username is not None else ""
            password = urllib.parse.unquote(parsed.password) if parsed.password is not None else ""
            host = parsed.hostname or ""
            port = parsed.port or DEFAULT_PORTS.get(scheme)
            raw_path = urllib.parse.unquote("/" + path_part) if sep else "/"
            import re
            clean_path = re.sub(r"/+", "/", raw_path)
            if not clean_path.startswith("/"):
                clean_path = "/" + clean_path

            if not password:
                password = _resolve_password(scheme, host, user, port)

            conn_opts = _resolve_connection_options(scheme, host, user, port)

            # Construct cache key: {scheme}://{user}@{host}:{port} or {scheme}://{host}:{port}.
            # The scheme is the one in the URL, so HTTP and HTTPS (webdav/webdavs) never share
            # a connection, and neither do two schemes with their own saved options.
            if user:
                cache_key = f"{scheme}://{user}@{host}:{port}"
            else:
                cache_key = f"{scheme}://{host}:{port}"

            if scheme in ("webdav", "webdavs", "dav", "davs"):
                http_scheme = "https" if scheme in ("webdavs", "davs") or port == 443 else "http"

                # Constructor arguments of WebDAVFileSystem.
                fs_kwargs: Dict[str, Any] = {
                    "host": host,
                    "port": port or 0,
                    "username": user,
                    "password": password,
                    "secure": http_scheme == "https",
                }
                remote_root = _resolve_webdav_root(scheme, host, user, port, clean_path, conn_opts)
                if remote_root != "/":
                    fs_kwargs["root"] = remote_root
                if "verify_ssl" in conn_opts:
                    fs_kwargs["verify_ssl"] = conn_opts["verify_ssl"]
                if conn_opts.get("timeout"):
                    fs_kwargs["timeout"] = conn_opts["timeout"]

                return {
                    "scheme": "webdav",
                    "user": user,
                    "password": password,
                    "host": host,
                    "port": port,
                    "clean_path": clean_path,
                    "cache_key": cache_key,
                    "fs_kwargs": fs_kwargs,
                    "options": conn_opts,
                }

            if scheme == "ftps":
                fs_kwargs: Dict[str, Any] = {
                    "tls": True,
                }
                if host:
                    fs_kwargs["host"] = host
                if port is not None:
                    fs_kwargs["port"] = port
                if user:
                    fs_kwargs["username"] = user
                if password:
                    fs_kwargs["password"] = password
                if conn_opts.get("timeout"):
                    fs_kwargs["timeout"] = conn_opts["timeout"]
                if conn_opts.get("encoding"):
                    fs_kwargs["encoding"] = conn_opts["encoding"]
                if "passive_mode" in conn_opts:
                    fs_kwargs["passive_mode"] = conn_opts["passive_mode"]
                if "verify_ssl" in conn_opts:
                    fs_kwargs["verify_ssl"] = conn_opts["verify_ssl"]

                return {
                    "scheme": "ftp",
                    "user": user,
                    "password": password,
                    "host": host,
                    "port": port,
                    "clean_path": clean_path,
                    "cache_key": cache_key,
                    "fs_kwargs": fs_kwargs,
                    "options": conn_opts,
                }

            if scheme in ("gdrive", "dropbox"):
                if host and user:
                    user = f"{user}@{host}"
                    host = ""
                elif host and not user:
                    user = host
                    host = ""
                cache_key = f"{scheme}://{user}"
                return {
                    "scheme": scheme,
                    "user": user,
                    "password": "",
                    "host": "",
                    "port": 443,
                    "clean_path": clean_path,
                    "cache_key": cache_key,
                    "fs_kwargs": {},
                }

            fs_kwargs: Dict[str, Any] = {}
            if host:
                fs_kwargs["host"] = host
            if port is not None:
                fs_kwargs["port"] = port
            if user:
                fs_kwargs["username"] = user
            if password:
                fs_kwargs["password"] = password
            if conn_opts.get("timeout"):
                fs_kwargs["timeout"] = conn_opts["timeout"]

            if scheme == "ftp":
                if conn_opts.get("encoding"):
                    fs_kwargs["encoding"] = conn_opts["encoding"]
                if "passive_mode" in conn_opts:
                    fs_kwargs["passive_mode"] = conn_opts["passive_mode"]

            if scheme == "sftp":
                private_key = _resolve_private_key(scheme, host, user, port)
                if private_key:
                    fs_kwargs["key_filename"] = private_key

            return {
                "scheme": scheme,
                "user": user,
                "password": password,
                "host": host,
                "port": port,
                "clean_path": clean_path,
                "cache_key": cache_key,
                "fs_kwargs": fs_kwargs,
                "options": conn_opts,
            }

        # Default fallback: Local filesystem path
        clean_path = os.path.abspath(url)
        return {
            "scheme": "file",
            "user": "",
            "password": "",
            "host": "",
            "port": None,
            "clean_path": clean_path,
            "cache_key": "file://",
            "fs_kwargs": {},
        }

    def _resolve_smb_local_path(
        self,
        path_or_url: str,
        clean_path: str,
        *,
        preserve_trailing_slash: bool = True,
    ) -> str:
        """Resolve an SMB URI and remote path to its mounted local POSIX path."""
        from atbcmder.vfs.session_cache import VFSSessionCache
        from atbcmder.vfs.samba_mounter import SambaMounter

        vfs_uri = path_or_url if path_or_url.startswith("vfs://") else f"vfs://{path_or_url}"
        driver = VFSSessionCache.get_or_connect(vfs_uri)
        if driver and isinstance(driver, SambaMounter) and driver.is_connected and driver.local_mount_path:
            try:
                local_target = driver._get_local_path(clean_path)
                if preserve_trailing_slash and clean_path.endswith("/") and not local_target.endswith("/"):
                    local_target += "/"
                return local_target
            except ValueError:
                raise
            except Exception as ex:
                logger.warning("Failed to resolve Samba local path: %s", ex)
                raise ConnectionError(f"Failed to connect to smb ({vfs_uri}): {ex}") from ex
        err = getattr(VFSSessionCache, "last_error", "") or (getattr(driver, "last_error", "") if driver else "")
        raise ConnectionError(f"Failed to connect to smb ({vfs_uri}): {err}")

    def get_fs(self, path_or_url: str, **kwargs: Any) -> Tuple[AbstractFileSystem, str]:
        """
        Get the appropriate fsspec AbstractFileSystem instance and clean path for the given path or URL.
        Caches network and archive filesystem instances.
        """
        drops = self._drops
        parsed = self.parse_url(path_or_url)
        scheme = parsed["scheme"]
        clean_path = parsed["clean_path"]

        if scheme == "file":
            return self._local_fs, clean_path

        if scheme == "smb":
            local_target = self._resolve_smb_local_path(
                path_or_url, clean_path, preserve_trailing_slash=True
            )
            return self._local_fs, local_target

        if scheme in ("gdrive", "dropbox"):
            from atbcmder.vfs.session_cache import VFSSessionCache
            vfs_uri = path_or_url if path_or_url.startswith("vfs://") else f"vfs://{path_or_url}"
            driver = VFSSessionCache.get_or_connect(vfs_uri)
            if driver and driver.is_connected:
                adapter = CloudVFSAdapter(driver)
                return adapter, clean_path
            err = getattr(VFSSessionCache, "last_error", "") or (getattr(driver, "last_error", "") if driver else "")
            raise ConnectionError(f"Failed to connect to {scheme} ({vfs_uri}): {err}")

        cache_key = parsed["cache_key"]
        with self._cache_lock:
            cached = self._fs_cache.get(cache_key)
            if cached is not None:
                if isinstance(cached, _ARCHIVE_FS_TYPES):
                    self._fs_cache.move_to_end(cache_key)
                return cached, clean_path

        fs_kwargs = dict(parsed["fs_kwargs"])
        fs_kwargs.update(kwargs)
        if fs_kwargs.get("target_protocol") == "smb":
            target_url = str(parsed.get("target_url") or "")
            fo_path = str(fs_kwargs.get("fo") or "")
            local_archive = self._resolve_smb_local_path(
                target_url,
                fo_path.rstrip("/") or "/",
                preserve_trailing_slash=False,
            )
            fs_kwargs["fo"] = local_archive
            fs_kwargs.pop("target_protocol", None)
            fs_kwargs.pop("target_options", None)
        if scheme == "zip":
            # VFSManager owns the cache; do not reuse a closed global instance.
            fs_kwargs["skip_instance_cache"] = True
        if scheme in ("zip", "tar") and "::" in str(fs_kwargs.get("fo", "")):
            # Given a path, they call fsspec.open(), which would cut it at the "::".
            source = OpenFile(
                fsspec.filesystem(fs_kwargs.pop("target_protocol", None) or "file",
                                  **(fs_kwargs.pop("target_options", None) or {})),
                fs_kwargs["fo"],
            )
            fs_kwargs["fo"] = source if scheme == "zip" else source.open()
            fs_kwargs["skip_instance_cache"] = True

        custom_encoding = fs_kwargs.pop("encoding", None) if scheme == "ftp" else None
        custom_passive = fs_kwargs.pop("passive_mode", None) if scheme == "ftp" else None
        verify_ssl = fs_kwargs.pop("verify_ssl", True) if scheme == "ftp" else True

        if scheme == "sftp":
            ensure_paramiko_patched()
            # Host key is verified (known_hosts + TOFU) before authentication;
            # failures propagate to the caller.
            from atbcmder.vfs import sftp_fsspec
            host = fs_kwargs.pop("host")
            fs = sftp_fsspec.ATBSFTPFileSystem(host, **fs_kwargs)
        elif scheme == "ftp" and fs_kwargs.get("tls"):
            # fsspec's own FTPS skips certificate checks; use the hardened one.
            from atbcmder.vfs.ftps_fsspec import ATBFTPSFileSystem
            fs_kwargs.pop("tls", None)
            if custom_encoding:
                fs_kwargs["encoding"] = custom_encoding
            if custom_passive is not None:
                fs_kwargs["passive_mode"] = bool(custom_passive)
            fs = ATBFTPSFileSystem(verify_ssl=bool(verify_ssl), **fs_kwargs)
        else:
            # Create fsspec filesystem instance
            fs = fsspec.filesystem(scheme, **fs_kwargs)
        if scheme == "ftp":
            if custom_encoding:
                fs._custom_encoding = custom_encoding
                if hasattr(fs, "ftp") and fs.ftp is not None:
                    fs.ftp.encoding = custom_encoding
                    if hasattr(fs.ftp, "sock") and fs.ftp.sock:
                        try:
                            fs.ftp.file = fs.ftp.sock.makefile("r", encoding=custom_encoding)
                        except Exception as exc:
                            logger.debug("FTP control socket makefile skipped: %s", exc)  # control socket may not be open; next connect re-creates it
            if custom_passive is not None:
                fs._custom_passive = custom_passive
                if hasattr(fs, "ftp") and fs.ftp is not None:
                    try:
                        fs.ftp.set_pasv(bool(custom_passive))
                    except Exception:
                        logger.warning("Could not set FTP passive mode", exc_info=True)
        if isinstance(fs, ZipFileSystem):
            try:
                prepare_zip_filesystem(fs)
            except Exception:
                fs.close()
                raise

        with self._cache_lock:
            if cache_key in self._fs_cache:
                # Discard newly created fs if another thread created one
                if isinstance(fs, ZipFileSystem) and fs is not self._fs_cache[cache_key]:
                    fs.close()
                return self._fs_cache[cache_key], clean_path
            if drops != self._drops:
                # Its options may be out of date, so only this caller may use it.
                return fs, clean_path
            self._fs_cache[cache_key] = fs
            if parsed.get("options") is not None:
                from atbcmder.vfs.session_cache import VFSSessionCache
                server_uri = str(parsed.get("target_url") or path_or_url)
                VFSSessionCache.note_connection(
                    server_uri if server_uri.startswith("vfs://") else f"vfs://{server_uri}", parsed["options"])
            evicted = self._pop_lru_archives_locked() if isinstance(fs, _ARCHIVE_FS_TYPES) else []
        if evicted:
            self._release_evicted(evicted)
        return fs, clean_path

    def _pop_lru_archives_locked(self) -> list[Any]:
        """Remove the least recently used archives beyond MAX_CACHED_ARCHIVES (lock held)."""
        archive_keys = [k for k, v in self._fs_cache.items() if isinstance(v, _ARCHIVE_FS_TYPES)]
        excess = len(archive_keys) - MAX_CACHED_ARCHIVES
        return [self._fs_cache.pop(k) for k in archive_keys[:excess]] if excess > 0 else []

    @staticmethod
    def _release_evicted(evicted: list[Any]) -> None:
        """Close evicted archives nobody is using; leave in-flight ones to finalizers.

        A worker may still be reading an evicted archive through the reference
        get_fs() handed it, so closing it here would break that read. Only the
        local below and getrefcount's own argument reference an idle archive.
        """
        while evicted:
            fs = evicted.pop()
            if sys.getrefcount(fs) <= 2:
                try:
                    fs.close()
                except Exception as exc:
                    logger.debug("Evicted archive close failed: %s", exc)  # already closed
            elif isinstance(fs, ZipFileSystem):
                # Release the handles once the last holder drops the fs, without
                # the callback itself keeping the fs alive.
                weakref.finalize(fs, _close_zip_handles, fs.zip, getattr(fs, "of", None))
            # SevenZip/Rar filesystems close themselves (and RAR temp copies) in __del__.
            del fs

    def clear_cache(self) -> None:
        """
        Close and clear all cached filesystem connections.
        """
        with self._cache_lock:
            for fs in self._fs_cache.values():
                if hasattr(fs, "close"):
                    try:
                        fs.close()
                    except Exception as exc:
                        logger.debug("VFS cache clear close failed: %s", exc)  # filesystem may already be closed
            self._fs_cache.clear()

    def remove_from_cache(self, path_or_url: str, _from_session: bool = False) -> None:
        """
        Remove a specific connection from the cache (e.g., if it has become stale/broken).

        ``_from_session`` is set by ``VFSSessionCache.disconnect`` to avoid
        mutual recursion between the two caches.
        """
        parsed = self.parse_url(path_or_url)
        cache_key = parsed["cache_key"]
        if cache_key == "file://":
            return
            
        with self._cache_lock:
            self._drops += 1
            fs = self._fs_cache.pop(cache_key, None)
            if fs and hasattr(fs, "close"):
                try:
                    fs.close()
                except Exception as exc:
                    logger.debug("VFS cache removal close failed: %s", exc)  # filesystem may already be closed

        if _from_session:
            return

        # Disconnect from VFSSessionCache if network/cloud session
        from atbcmder.vfs.session_cache import VFSSessionCache
        vfs_uri = path_or_url if path_or_url.startswith("vfs://") else f"vfs://{path_or_url}"
        try:
            VFSSessionCache.disconnect(vfs_uri, _from_manager=True)
        except Exception as exc:
            logger.debug("VFSSessionCache disconnect skipped: %s", exc)  # session may already be disconnected

    def stop_reusing(self, path_or_url: str) -> None:
        """Make the next get_fs() reconnect to this server, also for archives stored on it.

        Unlike remove_from_cache(), this leaves the connection open for whoever still uses
        it, so a running copy finishes. It closes once nothing refers to it any more.
        """
        cache_key = self.parse_url(path_or_url)["cache_key"]
        with self._cache_lock:
            self._drops += 1
            retired = self._fs_cache.pop(cache_key, None)
            archive_keys = [k for k in self._fs_cache if k.partition("://::")[2].startswith(f"{cache_key}_")]
            archives = [self._fs_cache.pop(k) for k in archive_keys]
        del retired  # outside the lock: dropping the last reference may close a socket
        self._release_evicted(archives)

    def close_archives_backed_by(self, path_or_url: str) -> None:
        """
        Close and remove from cache any archive filesystems that are backed by the given file URL.
        This is necessary to release file locks on the underlying file (e.g. SMB locking) before operating on it.
        """
        parsed = self.parse_url(path_or_url)
        target_cache_key = parsed["cache_key"]
        clean_path_no_slash = parsed["clean_path"].rstrip("/")
        
        with self._cache_lock:
            keys_to_remove = []
            for key, cached_fs in self._fs_cache.items():
                if target_cache_key == "file://" and isinstance(cached_fs, ZipFileSystem):
                    opened = cached_fs.of
                    if isinstance(getattr(opened, "fs", None), LocalFileSystem):
                        backing = os.path.normcase(os.path.realpath(opened.path))
                        source = os.path.normcase(os.path.realpath(parsed["clean_path"]))
                        if backing == source or backing.startswith(source.rstrip(os.path.sep) + os.path.sep):
                            keys_to_remove.append(key)
                elif (target_cache_key == "file://" and isinstance(cached_fs, RarFileSystem)
                        and cached_fs.target_protocol in (None, "", "file")):
                    backing = os.path.normcase(os.path.realpath(cached_fs.fo))
                    source = os.path.normcase(os.path.realpath(parsed["clean_path"]))
                    if backing == source or backing.startswith(source.rstrip(os.path.sep) + os.path.sep):
                        keys_to_remove.append(key)
                elif "://::" in key:
                    _, suffix = key.split("://::", 1)
                    if suffix.startswith(f"{target_cache_key}_"):
                        archive_clean_path = suffix[len(f"{target_cache_key}_"):]
                        archive_clean_path_no_slash = archive_clean_path.rstrip("/")
                        
                        if archive_clean_path_no_slash == clean_path_no_slash or archive_clean_path_no_slash.startswith(clean_path_no_slash + "/"):
                            keys_to_remove.append(key)
            
            for key in keys_to_remove:
                fs = self._fs_cache.pop(key)
                if hasattr(fs, "close"):
                    try:
                        fs.close()
                    except Exception as exc:
                        logger.debug("Archive VFS close failed: %s", exc)  # filesystem may already be closed


def make_vfs_uri(base_vfs_uri: str, item_path: str) -> str:
    """
    Combine a base vfs:// URI and an fsspec absolute item_path into a full vfs:// URI.
    Preserves scheme, username, password, host, and port from base_vfs_uri.
    This replaces the entire path component of base_vfs_uri with item_path.
    """
    if item_path.startswith("vfs://"):
        return item_path
    if not base_vfs_uri.startswith("vfs://"):
        return item_path if os.path.isabs(item_path) else f"vfs://{item_path.lstrip('/')}"

    rest = base_vfs_uri[6:]  # strip "vfs://"
    
    if chain := split_chained_vfs(rest):
        scheme, _inner, target = chain
        clean_item = item_path.lstrip("/")
        return f"vfs://{scheme}://{clean_item}::{target}"

    if "://" in rest:
        scheme, target = rest.split("://", 1)
        authority = target.split("/", 1)[0]
        prefix = f"vfs://{scheme}://{authority}"
        clean_item = item_path.lstrip("/")
        return f"{prefix}/{clean_item}"

    return f"vfs://{item_path.lstrip('/')}"


def join_vfs_uri(base_vfs_uri: str, name: str) -> str:
    """
    Appends a relative name/path to the path portion of a vfs URI.
    Unlike make_vfs_uri, this preserves the path part of base_vfs_uri.
    """
    if not base_vfs_uri.startswith("vfs://"):
        return os.path.join(base_vfs_uri, name)
        
    rest = base_vfs_uri[6:]
    
    if chain := split_chained_vfs(rest):
        scheme, inner_path, target = chain
        if inner_path.startswith("//"):
            inner_path = inner_path[2:]
        # Issue 4 fix: preserve the leading "/" so fsspec resolves the path correctly.
        # e.g. join_vfs_uri("vfs://zip://::sftp://host/a.zip", "sub") -> "vfs://zip:///sub::sftp://host/a.zip"
        new_path = posixpath.join("/" + inner_path, name.lstrip("/"))
        return f"vfs://{scheme}://{new_path}::{target}"
        
    if "://" not in rest:
        return f"vfs://{posixpath.join(rest, name.lstrip('/'))}"
        
    scheme, target = rest.split("://", 1)
    if "/" in target:
        authority, path = target.split("/", 1)
        new_path = posixpath.join("/" + path, name.lstrip("/")).lstrip("/")
        return f"vfs://{scheme}://{authority}/{new_path}"
    else:
        return f"vfs://{scheme}://{target}/{name.lstrip('/')}"


def sibling_path(path: str, new_name: str) -> str:
    """Return *path* with its last component replaced by *new_name*.

    Works for local paths and every ``vfs://`` form (plain, network and
    chained ``inner::target`` URIs), so a rename never moves the entry out of
    its own directory (issue #230).
    """
    if not path.startswith("vfs://"):
        return os.path.join(os.path.dirname(path.rstrip("/\\") or path), new_name)
    suffix = ""
    head = path
    if chain := split_chained_vfs(path):
        suffix = f"::{chain[2]}"
        head = path.removesuffix(suffix)
    parent, _sep, _old = head.rstrip("/").rpartition("/")
    return f"{parent}/{new_name.lstrip('/')}{suffix}"


def _credentials_match(
    saved_scheme: str,
    saved_host: str | None,
    saved_user: str | None,
    saved_port: int | None,
    scheme: str,
    host: str,
    user: str,
    port: int | None,
) -> bool:
    """True only on an exact scheme, host, port and user match.

    Ports fall back to the scheme default, so ``ftp://h`` and ``ftp://h:21``
    are the same server.  An empty user matches only an empty saved user, so a
    URL without a user never receives another account's password.
    """
    if (saved_scheme or "").lower() != (scheme or "").lower():
        return False
    if (saved_host or "").lower() != (host or "").lower():
        return False
    if (saved_user or "") != (user or ""):
        return False
    saved = saved_port or DEFAULT_PORTS.get((saved_scheme or "").lower())
    wanted = port or DEFAULT_PORTS.get((scheme or "").lower())
    return saved == wanted


def _session_key_matches(key: str, scheme: str, host: str, user: str, port: int | None) -> bool:
    """Match a session-cache key (``scheme://user@host:port/...``) exactly.

    The key holds the user name percent-encoded, while *user* is the plain name.
    """
    parsed = urllib.parse.urlparse(key)
    try:
        key_port = parsed.port
    except ValueError:
        return False
    return _credentials_match(
        parsed.scheme, parsed.hostname, urllib.parse.unquote(parsed.username or ""),
        key_port, scheme, host, user, port,
    )


def _resolve_password(scheme: str, host: str, user: str, port: int | None) -> str:
    """Look up session password or saved connection password for network VFS."""
    def matches(key: str) -> bool:
        return _session_key_matches(key, scheme, host, user, port)

    try:
        from atbcmder.vfs.session_cache import VFSSessionCache
        from atbcmder.vfs.connection_manager import ConnectionManager

        # 1. Look in VFSSessionCache temp passwords (via public accessor)
        for key, pwd in VFSSessionCache.iter_temp_password_items():
            if pwd and matches(key):
                return pwd

        # 2. Look in VFSSessionCache active connected drivers (via public accessor)
        for key, driver in VFSSessionCache.iter_session_items():
            if matches(key):
                pwd = getattr(driver, "_password", "") or ""
                if pwd:
                    return pwd
                url = getattr(driver, "_url", None)
                if url and getattr(url, "password", ""):
                    return url.password

        # 3. Look in ConnectionManager saved connections
        cm = ConnectionManager()
        for conn in cm.list_connections():
            if _credentials_match(conn.scheme, conn.host, conn.user, conn.port, scheme, host, user, port):
                pwd = cm.get_password(conn.label)
                if pwd:
                    return pwd
    except Exception:
        logger.warning("Could not look up saved connection for %s://%s", scheme, host, exc_info=True)
    return ""


def _resolve_private_key(scheme: str, host: str, user: str, port: int | None) -> str:
    """Look up session private key or saved connection private key for SFTP."""
    if scheme.lower() != "sftp":
        return ""

    def matches(key: str) -> bool:
        return _session_key_matches(key, scheme, host, user, port)

    try:
        from atbcmder.vfs.session_cache import VFSSessionCache
        from atbcmder.vfs.connection_manager import ConnectionManager

        # 1. Look in VFSSessionCache temp private keys (via public accessor)
        temp_keys = [pkey for key, pkey in VFSSessionCache.iter_temp_private_key_items() if matches(key)]
        for pkey in temp_keys:
            if pkey:
                return pkey

        # 2. Look in VFSSessionCache active connected drivers (via public accessor),
        # unless an empty temp key says that theirs was removed
        for key, driver in VFSSessionCache.iter_session_items():
            if not temp_keys and matches(key):
                pkey = getattr(driver, "_private_key", "") or ""
                if pkey:
                    return pkey
                url = getattr(driver, "_url", None)
                if url and getattr(url, "private_key", ""):
                    return url.private_key

        # 3. Look in ConnectionManager saved connections
        cm = ConnectionManager()
        for conn in cm.list_connections():
            if _credentials_match(conn.scheme, conn.host, conn.user, conn.port, scheme, host, user, port):
                pkey = getattr(conn, "private_key", "")
                if pkey:
                    return pkey
    except Exception:
        logger.warning("Could not look up saved connection for %s://%s", scheme, host, exc_info=True)
    return ""


def _resolve_connection_options(scheme: str, host: str, user: str, port: int | None) -> dict[str, Any]:
    """Look up advanced options (verify_ssl, passive_mode, timeout, encoding, remote_path).

    Session-only options from Quick Connect replace those of a saved connection.
    """
    from atbcmder.vfs.base_network import VFSURL
    from atbcmder.vfs.session_cache import VFSSessionCache
    server = VFSURL(scheme, user, "", host, port or 0, "/")
    opts: dict[str, Any] = {}
    try:
        from atbcmder.vfs.connection_manager import ConnectionManager
        connections = ConnectionManager().list_connections()
        opts = VFSSessionCache.saved_options(server, connections)
        for conn in connections:
            if _credentials_match(conn.scheme, conn.host, conn.user, conn.port, scheme, host, user, port):
                opts["remote_path"] = getattr(conn, "remote_path", "/") or "/"
                break
    except Exception:
        logger.warning("Could not look up saved connection for %s://%s", scheme, host, exc_info=True)

    temp_options = VFSSessionCache.get_temp_options(VFSSessionCache.session_key(server.uri))
    if temp_options is not None:
        return {**temp_options, "remote_path": opts.get("remote_path", "/")}
    return opts


def _normalize_webdav_root(path: str) -> str:
    stripped = (path or "").strip().strip("/")
    return f"/{stripped}" if stripped else "/"


def _path_within_root(clean_path: str, root: str) -> bool:
    if root == "/":
        return True
    norm_path = (clean_path or "/").rstrip("/") or "/"
    return norm_path == "/" or norm_path == root or norm_path.startswith(root + "/")


def _resolve_webdav_root(
    scheme: str,
    host: str,
    user: str,
    port: int | None,
    clean_path: str,
    conn_opts: dict[str, Any],
) -> str:
    """Resolve the WebDAV mount root (e.g. ``/dav``) from an active session or saved connection."""
    lookup_scheme = "webdavs" if scheme == "davs" else ("webdav" if scheme == "dav" else scheme)
    try:
        from atbcmder.vfs.session_cache import VFSSessionCache

        for key, driver in VFSSessionCache.iter_session_items():
            if _session_key_matches(key, lookup_scheme, host, user, port):
                raw_root = getattr(driver, "_remote_root", "") or ""
                root = _normalize_webdav_root(raw_root)
                if root != "/" and _path_within_root(clean_path, root):
                    return root
    except Exception:
        logger.debug("Could not inspect VFSSessionCache for WebDAV root", exc_info=True)

    saved_root = _normalize_webdav_root(str(conn_opts.get("remote_path") or "/"))
    if saved_root != "/" and _path_within_root(clean_path, saved_root):
        return saved_root
    return "/"



