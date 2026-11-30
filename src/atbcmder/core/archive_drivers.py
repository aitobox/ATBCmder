"""Archive drivers with shared filename decoding and safe member extraction."""

import datetime
import errno
import logging
import os
import shutil
import stat
import struct
import sys
import tarfile
import zipfile
import zlib
from copy import copy
from dataclasses import dataclass
from typing import Any, Callable

from .i18n import tr

logger = logging.getLogger(__name__)


def parse_unicode_path_extra(extra_bytes: bytes, standard_filename_bytes: bytes) -> str | None:
    """Parse Info-ZIP Unicode Path Extra Field (0x7075, tag 'up') to get UTF-8 filename.

    Format:
      Header ID: 0x7075 (2 bytes, little endian)
      Data Size: 2 bytes (little endian)
      Version:   1 byte (currently 1)
      NameCRC32: 4 bytes (CRC-32 of standard filename field)
      UnicodeName: Variable length UTF-8 encoded filename
    """
    if not extra_bytes:
        return None
    pos = 0
    total_len = len(extra_bytes)
    while pos + 4 <= total_len:
        header_id, data_size = struct.unpack_from("<HH", extra_bytes, pos)
        pos += 4
        if pos + data_size > total_len:
            break
        data = extra_bytes[pos:pos + data_size]
        pos += data_size
        if header_id == 0x7075 and len(data) >= 5:
            version = data[0]
            if version == 1:
                name_crc = struct.unpack_from("<I", data, 1)[0]
                unicode_name_bytes = data[5:]
                expected_crc = zlib.crc32(standard_filename_bytes) & 0xffffffff
                if name_crc == expected_crc:
                    try:
                        return unicode_name_bytes.decode("utf-8").split("\x00", 1)[0]
                    except UnicodeDecodeError:
                        pass
    return None

def decode_zip_filename(info: zipfile.ZipInfo) -> str:
    """Accurately decode a ZipInfo filename handling UTF-8, 0x7075 extra field, and fallback heuristics.

    Priority:
    1. If flag_bits Bit 11 (0x800) is set, filename was already UTF-8 decoded.
    2. Check Info-ZIP Unicode Path Extra Field (0x7075).
    3. Recover raw bytes from cp437 and decode in order:
       utf-8 -> gb18030 -> big5 -> shift_jis -> cp437.
    """
    if info.flag_bits & 0x800:
        return info.filename

    raw_bytes: bytes | None = None
    try:
        raw_bytes = info.orig_filename.encode("cp437")
    except (UnicodeEncodeError, AttributeError):
        raw_bytes = None

    if raw_bytes is not None:
        extra = getattr(info, "extra", None)
        if extra:
            extra_name = parse_unicode_path_extra(extra, raw_bytes)
            if extra_name:
                return extra_name

        encodings = ("utf-8", "gb18030", "big5", "shift_jis", "cp437")
        for enc in encodings:
            try:
                return raw_bytes.decode(enc).split("\x00", 1)[0]
            except UnicodeDecodeError:
                continue

    return info.filename

def decode_tar_filename(name: str) -> str:
    """Decode a tar member filename supporting UTF-8 and surrogate-escaped legacy encodings."""
    try:
        raw_bytes = name.encode("utf-8", "surrogateescape")
    except (UnicodeEncodeError, AttributeError):
        return name

    encodings = ("utf-8", "gb18030", "big5", "shift_jis")
    for enc in encodings:
        try:
            return raw_bytes.decode(enc)
        except UnicodeDecodeError:
            continue
    return name

@dataclass
class ArchiveMember:
    name: str
    size: int
    is_dir: bool
    original_obj: Any
    mtime: float = 0.0

class ArchiveDriver:
    def __init__(self, path: str, mode: str, compression_level: int = -1, password: str = None):
        self.path = path
        self.mode = mode
        self.compression_level = compression_level
        self.password = password
    def add_file(self, src: str, arcname: str, progress_callback: Callable[[int], None] | None = None) -> None: raise NotImplementedError
    def get_members(self) -> list[ArchiveMember]: raise NotImplementedError
    def extract_member(self, member: ArchiveMember, dest: str) -> None: raise NotImplementedError
    def extract_members(self, members: list[ArchiveMember], dest: str) -> None:
        for member in members:
            self.extract_member(member, dest)
    def close(self) -> None: raise NotImplementedError
    def test_integrity(self) -> bool:
        """Test archive for integrity errors. Returns True if OK."""
        raise NotImplementedError

def _link_target_inside(dest_root: str, link_dir: str, target: str) -> bool:
    """Return True if a symlink in ``link_dir`` pointing at ``target`` stays inside ``dest_root``."""
    if not target or "\x00" in target or os.path.isabs(target) or os.path.splitdrive(target)[0]:
        return False
    resolved = os.path.realpath(os.path.join(link_dir, target))
    try:
        return os.path.commonpath((dest_root, resolved)) == dest_root
    except ValueError:
        return False


class ZipDriver(ArchiveDriver):
    def __init__(self, path: str, mode: str, compression_level: int = -1, password: str = None):
        super().__init__(path, mode, compression_level, password)
        try:
            import pyzipper
            comp = pyzipper.ZIP_DEFLATED
            if compression_level == 0: comp = pyzipper.ZIP_STORED
            elif compression_level > 5: comp = getattr(pyzipper, 'ZIP_LZMA', pyzipper.ZIP_DEFLATED)
            if password:
                self.arc = pyzipper.AESZipFile(path, mode, compression=comp, encryption=pyzipper.WZ_AES)
                self.arc.setpassword(password.encode('utf-8'))
            else:
                self.arc = pyzipper.AESZipFile(path, mode, compression=comp)
        except ImportError:
            import zipfile
            comp = zipfile.ZIP_DEFLATED
            if compression_level == 0: comp = zipfile.ZIP_STORED
            elif compression_level > 5: comp = getattr(zipfile, 'ZIP_LZMA', zipfile.ZIP_DEFLATED)
            self.arc = zipfile.ZipFile(path, mode, comp)
            if password:
                self.arc.setpassword(password.encode('utf-8'))
        
    def add_file(self, src: str, arcname: str, progress_callback: Callable[[int], None] | None = None) -> None:
        if os.path.islink(src):
            try:
                target = os.readlink(src)
                cls = getattr(self.arc, 'zipinfo_cls', zipfile.ZipInfo)
                zinfo = cls(arcname)
                zinfo.create_system = 3  # Unix
                lstat = os.lstat(src)
                zinfo.external_attr = (stat.S_IFLNK | (lstat.st_mode & 0o777)) << 16
                mtime = datetime.datetime.fromtimestamp(lstat.st_mtime)
                zinfo.date_time = (mtime.year, mtime.month, mtime.day, mtime.hour, mtime.minute, mtime.second)
                try:
                    arcname.encode("ascii")
                except UnicodeEncodeError:
                    zinfo.flag_bits |= 0x800
                self.arc.writestr(zinfo, target.encode("utf-8"))
                return
            except OSError:
                pass
        if os.path.isfile(src) and not os.path.islink(src) and progress_callback is not None:
            file_size = os.path.getsize(src)
            if file_size >= 1024 * 1024:
                cls = getattr(self.arc, 'zipinfo_cls', zipfile.ZipInfo)
                zinfo = cls.from_file(src, arcname)
                try:
                    arcname.encode("ascii")
                except UnicodeEncodeError:
                    zinfo.flag_bits |= 0x800
                zinfo.compress_type = getattr(self.arc, 'compression', zipfile.ZIP_DEFLATED)
                if hasattr(self.arc, 'compresslevel') and self.arc.compresslevel is not None:
                    zinfo._compresslevel = self.arc.compresslevel
                with open(src, "rb") as f_in, self.arc.open(zinfo, "w") as f_out:
                    while chunk := f_in.read(1024 * 1024):
                        f_out.write(chunk)
                        progress_callback(len(chunk))
                return
            else:
                self.arc.write(src, arcname)
                if file_size > 0:
                    progress_callback(file_size)
                return
        self.arc.write(src, arcname)
        
    def get_members(self) -> list[ArchiveMember]:
        members = []
        for info in self.arc.infolist():
            decoded_name = decode_zip_filename(info)
            # Keep the archive's lookup table and original header name intact.
            # Conflict resolution may rename this member without changing them.
            decoded_info = copy(info)
            decoded_info.filename = decoded_name
            mtime = 0.0
            if info.date_time:
                try:
                    # zipfile date_time is (Y, M, D, H, M, S)
                    dt = datetime.datetime(*info.date_time)
                    mtime = dt.timestamp()
                except ValueError:
                    pass
            mode = info.external_attr >> 16
            is_lnk = stat.S_ISLNK(mode) if mode else False
            members.append(ArchiveMember(
                name=decoded_name,
                size=info.file_size,
                is_dir=decoded_info.is_dir() and not is_lnk,
                original_obj=decoded_info,
                mtime=mtime
            ))
        return members
        
    def extract_member(self, member: ArchiveMember, dest: str) -> None:
        info = member.original_obj
        info.filename = member.name
        is_link = stat.S_ISLNK(getattr(info, "external_attr", 0) >> 16)
        # Match zipfile/pyzipper's output path before checking parent symlinks.
        arcname = member.name.replace("/", os.path.sep)
        if os.path.altsep:
            arcname = arcname.replace(os.path.altsep, os.path.sep)
        arcname = os.path.splitdrive(arcname)[1]
        invalid_parts = ("", os.path.curdir, os.path.pardir)
        arcname = os.path.sep.join(part for part in arcname.split(os.path.sep) if part not in invalid_parts)
        if os.path.sep == "\\":
            arcname = self.arc._sanitize_windows_name(arcname, os.path.sep)
        dest_path = os.path.normpath(os.path.join(dest, arcname))
        dest_root = os.path.realpath(dest)
        # Replacing a link does not follow its final target; writing a file does.
        checked_path = os.path.dirname(dest_path) if is_link else dest_path
        try:
            inside_destination = os.path.commonpath((dest_root, os.path.realpath(checked_path))) == dest_root
        except ValueError:
            inside_destination = False
        if not inside_destination:
            raise PermissionError(errno.EACCES, os.strerror(errno.EACCES), member.name)

        if member.is_dir:
            self.arc.extract(info, dest)
            return

        if is_link:
            target = self.arc.read(info).decode("utf-8", errors="replace")
            if not _link_target_inside(dest_root, os.path.dirname(dest_path), target):
                logger.warning(
                    "Skipped symlink %r -> %r: target is outside the extraction folder",
                    member.name, target,
                )
                return
            if os.path.normpath(dest_path) == os.path.normpath(dest):
                raise PermissionError(errno.EACCES, os.strerror(errno.EACCES), member.name)
            os.makedirs(os.path.dirname(dest_path), exist_ok=True)
            if os.path.isdir(dest_path) and not os.path.islink(dest_path):
                # Directories are merged, never prompted for, so a link must not
                # destroy user data: replace only an empty directory.
                try:
                    os.rmdir(dest_path)
                except OSError:
                    logger.warning(
                        "Skipped symlink %r: a non-empty folder already exists at %r",
                        member.name, dest_path,
                    )
                    return
            elif os.path.lexists(dest_path):
                os.remove(dest_path)
            os.symlink(target, dest_path)
            return

        # Retain ZIP path sanitization as well as decoding and password support.
        dest_path = self.arc.extract(info, dest)

        if member.mtime > 0:
            try:
                os.utime(dest_path, (member.mtime, member.mtime))
            except OSError:
                pass

        if hasattr(info, 'create_system') and info.create_system == 3:
            mode = (info.external_attr >> 16) & 0o777
            if mode:
                try:
                    os.chmod(dest_path, mode)
                except OSError:
                    pass
        
    def close(self) -> None:
        self.arc.close()

    def test_integrity(self) -> bool:
        result = self.arc.testzip()
        return result is None

class TarDriver(ArchiveDriver):
    def __init__(self, path: str, mode: str, compression_level: int = -1, password: str = None):
        super().__init__(path, mode, compression_level, password)
        m = mode
        if mode == "w":
            if path.endswith(".gz") or path.endswith(".tgz"): m = "w:gz"
            elif path.endswith(".bz2"): m = "w:bz2"
            elif path.endswith(".xz"): m = "w:xz"
            self.arc = tarfile.open(path, m, encoding="utf-8")  # noqa: SIM115  # closed by TarDriver.close()
        else:
            self.arc = tarfile.open(path, m, encoding="utf-8", errors="surrogateescape")  # noqa: SIM115  # closed by TarDriver.close()
        
    def add_file(self, src: str, arcname: str, progress_callback: Callable[[int], None] | None = None) -> None:
        if os.path.isfile(src) and not os.path.islink(src) and progress_callback is not None:
            file_size = os.path.getsize(src)
            if file_size >= 1024 * 1024:
                tinfo = self.arc.gettarinfo(src, arcname=arcname)
                class _ProgressFile:
                    def __init__(self, f, cb):
                        self._f = f
                        self._cb = cb
                    def read(self, size=-1):
                        b = self._f.read(size)
                        if b:
                            self._cb(len(b))
                        return b
                with open(src, "rb") as f_in:
                    pf = _ProgressFile(f_in, progress_callback)
                    self.arc.addfile(tinfo, pf)
                return
            else:
                self.arc.add(src, arcname=arcname, recursive=False)
                if file_size > 0:
                    progress_callback(file_size)
                return
        self.arc.add(src, arcname=arcname, recursive=False)
        
    def get_members(self) -> list[ArchiveMember]:
        members = []
        for info in self.arc.getmembers():
            decoded_name = decode_tar_filename(info.name)
            info.name = decoded_name
            info.linkname = decode_tar_filename(info.linkname)
            members.append(ArchiveMember(
                name=decoded_name,
                size=info.size,
                is_dir=info.isdir(),
                original_obj=info,
                mtime=float(info.mtime) if hasattr(info, 'mtime') and info.mtime is not None else 0.0
            ))
        return members
        
    def extract_member(self, member: ArchiveMember, dest: str) -> None:
        info = member.original_obj
        if hasattr(info, "name") and info.name != member.name:
            info.name = member.name
        if sys.version_info >= (3, 12):
            self.arc.extract(member.original_obj, dest, filter='data')
        else:
            self.arc.extract(member.original_obj, dest)
        
    def close(self) -> None:
        self.arc.close()

    def test_integrity(self) -> bool:
        try:
            self.arc.getmembers()
            return True
        except Exception:
            return False

class SevenZipDriver(ArchiveDriver):
    def __init__(self, path: str, mode: str, compression_level: int = -1, password: str = None):
        super().__init__(path, mode, compression_level, password)
        try:
            import py7zr
        except ImportError as exc:
            raise ImportError("py7zr is required for 7z support") from exc
        self.arc = py7zr.SevenZipFile(path, mode, password=password or None)
        self._needs_reset = False

    def _prepare_read(self) -> None:
        """py7zr advances its stream during extract/testzip; rewind before reuse."""
        if self._needs_reset:
            self.arc.reset()
        self._needs_reset = True

    def add_file(self, src: str, arcname: str, progress_callback: Callable[[int], None] | None = None) -> None:
        if os.path.islink(src):
            try:
                self.arc.write(src, arcname)
                return
            except OSError:
                return
        self.arc.write(src, arcname)
        if progress_callback is not None and os.path.isfile(src) and not os.path.islink(src):
            progress_callback(os.path.getsize(src))
        
    def get_members(self) -> list[ArchiveMember]:
        if hasattr(self.arc, 'list'):
            members = []
            for info in self.arc.list():
                mtime = 0.0
                if getattr(info, 'lastwritetime', None):
                    try:
                        mtime = info.lastwritetime.timestamp()
                    except (AttributeError, ValueError):
                        pass
                elif getattr(info, 'creationtime', None):
                    try:
                        mtime = info.creationtime.timestamp()
                    except (AttributeError, ValueError):
                        pass
                
                members.append(ArchiveMember(
                    name=info.filename,
                    size=info.uncompressed if info.uncompressed is not None else 0,
                    is_dir=info.is_directory,
                    original_obj=info.filename,
                    mtime=mtime
                ))
            return members
        else:
            return [
                ArchiveMember(
                    name=name,
                    size=0,
                    is_dir=name.endswith('/'),
                    original_obj=name
                )
                for name in self.arc.getnames()
            ]
        
    @staticmethod
    def _validate_member_dest(member_name: str, dest: str) -> None:
        dest_root = os.path.realpath(dest)
        arc_rel = member_name.replace("/", os.path.sep)
        if os.path.altsep:
            arc_rel = arc_rel.replace(os.path.altsep, os.path.sep)
        if os.path.isabs(arc_rel) or os.path.splitdrive(arc_rel)[0]:
            raise PermissionError(errno.EACCES, os.strerror(errno.EACCES), member_name)
        candidate = os.path.realpath(os.path.join(dest_root, arc_rel))
        try:
            inside = os.path.commonpath((dest_root, candidate)) == dest_root
        except ValueError:
            inside = False
        if not inside:
            raise PermissionError(errno.EACCES, os.strerror(errno.EACCES), member_name)

    def _read_symlink_targets(self) -> dict[str, str | None]:
        """Map every archive symlink entry to its target (None if unreadable).

        Reads link contents into memory so nothing touches the disk before the
        destination checks in :meth:`extract_members` have run.
        """
        if not hasattr(self.arc, "list"):
            return {}
        names = [i.filename.rstrip("/") for i in self.arc.list() if getattr(i, "is_symlink", False)]
        if not names:
            return {}
        raw: dict[str, bytes] = {}
        self._prepare_read()
        try:
            try:
                from py7zr.io import BytesIOFactory
            except ImportError:  # py7zr < 1.0 exposes read() instead of factories
                for name, bio in (self.arc.read(targets=names) or {}).items():
                    raw[name.rstrip("/")] = bio.read()
            else:
                import pathlib
                import tempfile
                base = pathlib.Path(tempfile.gettempdir()).absolute()
                factory = BytesIOFactory(64 * 1024)
                self.arc.extract(path=base, targets=names, factory=factory)
                for key, product in factory.products.items():
                    product.seek(0)
                    rel = pathlib.PurePosixPath(key).relative_to(base.as_posix()).as_posix()
                    raw[rel] = product.read()
        except Exception as exc:  # treat unreadable links as unsafe below
            logger.warning("Could not read symlink targets from %r: %s", self.path, exc)
        return {
            name: raw[name].decode("utf-8", errors="replace") if name in raw else None
            for name in names
        }

    def extract_member(self, member: ArchiveMember, dest: str) -> None:
        self.extract_members([member], dest)

    def extract_members(self, members: list[ArchiveMember], dest: str) -> None:
        import shutil
        import tempfile
        dest_root = os.path.realpath(dest)
        links = self._read_symlink_targets()
        normal: list[ArchiveMember] = []
        renamed: list[ArchiveMember] = []
        for m in members:
            self._validate_member_dest(m.name, dest)
            self._validate_member_dest(str(m.original_obj), dest)
            for name in (m.name, str(m.original_obj)):
                parts = name.strip("/").split("/")
                if any("/".join(parts[:i]) in links for i in range(1, len(parts))):
                    # The parent folder is an archive symlink: realpath cannot
                    # see it yet, so the write could land anywhere.
                    raise PermissionError(errno.EACCES, os.strerror(errno.EACCES), name)
            link_name = str(m.original_obj).rstrip("/")
            if link_name in links:
                target = links[link_name]
                link_dir = os.path.dirname(os.path.join(dest_root, m.name.replace("/", os.path.sep)))
                if target is None or not _link_target_inside(dest_root, link_dir, target):
                    logger.warning(
                        "Skipped symlink %r -> %r: target is outside the extraction folder",
                        m.name, target,
                    )
                    continue
            (normal if m.name == str(m.original_obj) else renamed).append(m)
        if normal:
            self._prepare_read()
            self.arc.extract(path=dest, targets=[m.original_obj for m in normal])
        for m in renamed:
            self._prepare_read()
            os.makedirs(dest, exist_ok=True)
            with tempfile.TemporaryDirectory(prefix=".atb_7z_", dir=dest) as tmp:
                self.arc.extract(path=tmp, targets=[m.original_obj])
                src = os.path.join(tmp, str(m.original_obj).replace("/", os.path.sep))
                final = os.path.join(dest, m.name.replace("/", os.path.sep))
                os.makedirs(os.path.dirname(final) or dest, exist_ok=True)
                if os.path.isdir(src):
                    os.makedirs(final, exist_ok=True)
                elif os.path.exists(src):
                    shutil.move(src, final)

    def close(self) -> None:
        self.arc.close()

    def test_integrity(self) -> bool:
        try:
            # py7zr.testzip() returns None when every CRC matches, otherwise the
            # name of the first corrupt member. The return value MUST be checked.
            self._prepare_read()
            return self.arc.testzip() is None
        except Exception:
            return False

class ArchivePasswordError(RuntimeError):
    """Base class for archive password problems surfaced to the user."""


class ArchivePasswordRequired(ArchivePasswordError):
    """The archive (or a member) is encrypted and no password was given."""


class ArchiveWrongPassword(ArchivePasswordError):
    """The given password does not open the archive."""


class RarToolMissingError(RuntimeError):
    """A RAR operation needs an external tool that is not available."""


_RAR_TOOL_DIRS = ("/opt/homebrew/bin", "/usr/local/bin")
_RAR_READ_CHUNK = 1024 * 1024
_rar_tools_state: dict[str, bool] = {}


def _sandboxed() -> bool:
    try:
        from atbcmder.platform.macos_sandbox import is_sandboxed
    except ImportError:
        return False
    return is_sandboxed()


def _find_executable(name: str) -> str | None:
    """Resolve ``name`` from PATH, then from the Homebrew folders GUI apps do not see."""
    if os.path.isabs(name):
        return name if os.path.isfile(name) and os.access(name, os.X_OK) else None
    found = shutil.which(name)
    if found:
        return found
    for folder in _RAR_TOOL_DIRS:
        candidate = os.path.join(folder, name)
        if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate
    return None


def is_rar_extract_supported() -> bool:
    """Return True if RAR archives can be listed and extracted."""
    try:
        import rarfile  # noqa: F401 - availability probe
    except ImportError:
        return False
    return True


def find_rar_executable(configured_path: str | None = None) -> str | None:
    """Return the official ``rar`` CLI used for packing, or None if it is not installed.

    Lookup order: ``configured_path`` (or ``packer.rar_path`` from the config), PATH,
    ``/opt/homebrew/bin/rar`` and ``/usr/local/bin/rar``.
    """
    if configured_path is None:
        try:
            from .config import Config
            configured_path = Config().get("packer", "rar_path", default="rar")
        except Exception as exc:  # config not initialised (tests, tools): fall back to PATH
            logger.debug("Could not read packer.rar_path: %s", exc)
            configured_path = "rar"
    configured_path = (configured_path or "").strip()
    if configured_path and configured_path != "rar":
        found = _find_executable(os.path.expanduser(configured_path))
        if found:
            return found
    return _find_executable("rar")


def is_rar_pack_supported(configured_path: str | None = None) -> bool:
    """Return True if ``.rar`` archives can be created (needs ``rar`` outside the sandbox)."""
    if _sandboxed():
        return False
    return find_rar_executable(configured_path) is not None


def _bsdtar_path() -> str | None:
    if os.path.isfile("/usr/bin/bsdtar"):
        return "/usr/bin/bsdtar"
    return shutil.which("bsdtar")


def _setup_rar_tools() -> bool:
    """Point rarfile at a password-capable decompressor; return True if one exists.

    unrar, unar and 7-Zip handle every RAR variant and passwords. They are looked
    up outside the sandbox only, since a sandboxed app may not run them.
    """
    if "tool" in _rar_tools_state:
        return _rar_tools_state["tool"]
    import rarfile
    has_tool = False
    if not _sandboxed():
        for attr, name in (
            ("UNRAR_TOOL", "unrar"), ("UNAR_TOOL", "unar"),
            ("SEVENZIP_TOOL", "7z"), ("SEVENZIP2_TOOL", "7zz"),
        ):
            found = _find_executable(name)
            if found:
                setattr(rarfile, attr, found)
        try:
            rarfile.tool_setup(bsdtar=False, force=True)
            has_tool = True
        except rarfile.RarCannotExec:
            has_tool = False
    # rarfile's own bsdtar mode fails on compressed members; bsdtar is driven directly.
    rarfile.USE_EXTRACT_HACK = 0
    _rar_tools_state["tool"] = has_tool
    return has_tool


def _bsdtar_pattern(name: str) -> str:
    """Escape a member name for bsdtar's pattern matching (macOS libarchive uses NFD)."""
    import unicodedata
    name = unicodedata.normalize("NFD", name)
    return "".join("\\" + ch if ch in "*?[]\\" else ch for ch in name)


def _rar_level_switch(level: int) -> str:
    if level == 0:
        return "-m0"
    if 1 <= level <= 3:
        return "-m1"
    if level >= 7:
        return "-m5"
    return "-m3"


class RarDriver(ArchiveDriver):
    """RAR4/RAR5 archives: read via rarfile (+ unrar/bsdtar), write via the ``rar`` CLI."""

    def __init__(self, path: str, mode: str, compression_level: int = -1, password: str | None = None):
        super().__init__(path, mode, compression_level, password)  # type: ignore[arg-type]
        #: Polled while ``rar`` runs; set by the caller to support cancellation.
        self.cancel_check: Callable[[], bool] | None = None
        self.arc: Any = None
        self._infos: dict[str, Any] = {}
        if mode == "w":
            if _sandboxed():
                raise RarToolMissingError(tr("Creating RAR archives is not available in the App Store version."))
            self._rar = find_rar_executable()
            if self._rar is None:
                raise RarToolMissingError(tr(
                    "Creating RAR archives needs the official rar tool. Install it "
                    "(for example with \"brew install rar\") or set its path in "
                    "Preferences > Packer."))
            if os.path.lexists(path) and not os.path.isdir(path):
                os.remove(path)  # "w" replaces the archive, like zipfile
            return
        if mode != "r":
            raise ValueError(f"Unsupported RAR mode: {mode!r}")
        try:
            import rarfile
        except ImportError as exc:
            raise ImportError("rarfile is required for RAR support") from exc
        self._has_tool = _setup_rar_tools()
        try:
            self.arc = rarfile.RarFile(path)
            if password:
                self.arc.setpassword(password)
        except rarfile.NeedFirstVolume as exc:
            raise RuntimeError(tr(
                "This is not the first part of a multi-volume RAR archive. "
                "Open the first part (.part1.rar or .rar) instead.")) from exc
        except rarfile.RarWrongPassword as exc:
            raise ArchiveWrongPassword(tr("Wrong password for this RAR archive.")) from exc
        except rarfile.BadRarFile as exc:
            if password and "password" in str(exc).lower():
                raise ArchiveWrongPassword(tr("Wrong password for this RAR archive.")) from exc
            raise RuntimeError(tr("The RAR archive is damaged or incomplete: {error}").format(
                error=exc)) from exc
        except rarfile.NotRarFile as exc:
            raise RuntimeError(tr("This file is not a RAR archive.")) from exc
        except rarfile.NoCrypto as exc:
            raise RuntimeError(tr(
                "Opening encrypted RAR headers needs the cryptography package.")) from exc
        if not password and self._headers_encrypted():
            raise ArchivePasswordRequired(tr(
                "This RAR archive is password-protected. Enter the password to open it."))

    def _headers_encrypted(self) -> bool:
        parser = getattr(self.arc, "_file_parser", None)
        return bool(parser and parser.has_header_encryption() and not self.arc.infolist())

    # -- reading ----------------------------------------------------------

    def get_members(self) -> list[ArchiveMember]:
        members = []
        for info in self.arc.infolist():
            name = info.filename
            is_dir = info.is_dir()
            key = name.rstrip("/")
            self._infos[key] = info
            mtime = 0.0
            when = getattr(info, "mtime", None)
            if when is not None:
                try:
                    mtime = when.timestamp()
                except (AttributeError, ValueError, OverflowError):
                    mtime = 0.0
            if not mtime and info.date_time:
                try:
                    mtime = datetime.datetime(*info.date_time).timestamp()
                except (ValueError, OverflowError):
                    mtime = 0.0
            members.append(ArchiveMember(
                name=name, size=0 if is_dir else info.file_size, is_dir=is_dir,
                original_obj=key, mtime=mtime,
            ))
        return members

    def _info_for(self, member: ArchiveMember) -> Any:
        key = str(member.original_obj)
        if not self._infos:
            self.get_members()
        info = self._infos.get(key)
        if info is None:
            raise KeyError(member.name)
        return info

    def _resolve_copy(self, info: Any) -> Any:
        import rarfile
        redir = getattr(info, "file_redir", None)
        if redir and redir[0] in (rarfile.RAR5_XREDIR_FILE_COPY, rarfile.RAR5_XREDIR_HARD_LINK):
            target = self._infos.get(redir[2].rstrip("/")) or self.arc.getinfo(redir[2])
            return target
        return info

    def _copy_member(self, info: Any, out: Any) -> int:
        """Stream ``info``'s data into ``out``; return the byte count."""
        import rarfile
        info = self._resolve_copy(info)
        encrypted = info.needs_password()
        if encrypted and not self.password:
            raise ArchivePasswordRequired(tr(
                "\"{name}\" is password-protected. Enter the password and try again.").format(
                name=info.filename))
        stored = info.compress_type == rarfile.RAR_M0 and not encrypted
        try:
            if stored or self._has_tool:
                written = 0
                with self.arc.open(info, pwd=self.password or None) as src:
                    while chunk := src.read(_RAR_READ_CHUNK):
                        out.write(chunk)
                        written += len(chunk)
                return written
        except rarfile.RarWrongPassword as exc:
            raise ArchiveWrongPassword(tr("Wrong password for this RAR archive.")) from exc
        except rarfile.NeedFirstVolume as exc:
            raise RuntimeError(tr("\"{name}\" starts in an earlier volume of this RAR set.").format(
                name=info.filename)) from exc
        except FileNotFoundError as exc:
            raise RuntimeError(tr(
                "A volume of this multi-volume RAR archive is missing: {name}").format(
                name=os.path.basename(exc.filename or ""))) from exc
        if encrypted:
            raise RarToolMissingError(tr("Extracting this RAR file needs unrar, unar or 7-Zip (for example \"brew install unar\")."))
        return self._copy_with_bsdtar(info, out)

    def _copy_with_bsdtar(self, info: Any, out: Any) -> int:
        import subprocess
        import tempfile
        bsdtar = _bsdtar_path()
        if bsdtar is None:
            raise RarToolMissingError(tr("Extracting this RAR file needs unrar, unar or 7-Zip (for example \"brew install unar\")."))
        # Extract to a scratch file instead of `-O` (stdout): Apple's libarchive 3.5.x
        # (macOS 12/13) leaves `target_offset` uninitialized in `archive_read_data_into_fd`
        # when RAR5 decompression yields an initial zero-byte chunk, streaming NULs.
        with tempfile.TemporaryDirectory(prefix="atbcmder_rar_") as tmpdir:
            extracted = os.path.join(tmpdir, "member")
            cmd = [
                bsdtar, "-x", "-q",
                "--no-same-owner", "--no-same-permissions",
                "--no-fflags", "--no-xattrs",
            ]
            if sys.platform == "darwin":
                cmd.append("--no-mac-metadata")
            cmd.extend([
                "-f", self.path,
                "-C", tmpdir,
                "-s", ",^.*$,member,",
                "--", _bsdtar_pattern(info.filename),
            ])
            proc = subprocess.run(
                cmd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                stdin=subprocess.DEVNULL,
            )
            message = proc.stderr.decode("utf-8", "replace").strip()
            if proc.returncode == 0 and os.path.isfile(extracted) and not os.path.islink(extracted):
                if not os.access(extracted, os.R_OK):
                    try:
                        os.chmod(extracted, 0o600)
                    except OSError:
                        pass
                written = 0
                with open(extracted, "rb") as src:
                    while chunk := src.read(_RAR_READ_CHUNK):
                        out.write(chunk)
                        written += len(chunk)
            else:
                written = -1
        if proc.returncode != 0 or written != info.file_size:
            if "solid" in message.lower() or self.arc.is_solid():
                raise RarToolMissingError(tr("Extracting this RAR file needs unrar, unar or 7-Zip (for example \"brew install unar\")."))
            raise RuntimeError(tr("Could not extract \"{name}\" from the RAR archive: {error}").format(
                name=info.filename, error=message or tr("data is damaged")))
        return written

    def _read_member_bytes(self, info: Any) -> bytes:
        import io
        buf = io.BytesIO()
        self._copy_member(info, buf)
        return buf.getvalue()

    def read_member(self, member: ArchiveMember) -> bytes:
        """Return a member's data (used by previews)."""
        return self._read_member_bytes(self._info_for(member))

    def copy_member(self, member: ArchiveMember, out: Any) -> int:
        """Stream a member's data into the writable ``out``; return the byte count."""
        return self._copy_member(self._info_for(member), out)

    def member_details(self, member: ArchiveMember) -> tuple[int, int | None, bool]:
        """Return ``(compressed_size, crc32_or_None, encrypted)`` for the inspector."""
        info = self._info_for(member)
        crc = info.CRC if isinstance(getattr(info, "CRC", None), int) else None
        return int(getattr(info, "compress_size", 0) or 0), crc, bool(info.needs_password())

    def extract_member(self, member: ArchiveMember, dest: str) -> None:
        info = self._info_for(member)
        archive_name = info.filename.rstrip("/")
        for name in (member.name, archive_name):
            SevenZipDriver._validate_member_dest(name, dest)
            parts = name.strip("/").split("/")
            for i in range(1, len(parts)):
                parent = self._infos.get("/".join(parts[:i]))
                if parent is not None and parent.is_symlink():
                    # Writing through an archive symlink could land anywhere.
                    raise PermissionError(errno.EACCES, os.strerror(errno.EACCES), name)
        dest_root = os.path.realpath(dest)
        rel = member.name.strip("/").replace("/", os.path.sep)
        dest_path = os.path.join(dest, rel)
        if member.is_dir:
            os.makedirs(dest_path, exist_ok=True)
            return
        os.makedirs(os.path.dirname(dest_path) or dest, exist_ok=True)

        if info.is_symlink():
            target = self._read_member_bytes(info).decode("utf-8", errors="replace")
            if not _link_target_inside(dest_root, os.path.dirname(os.path.join(dest_root, rel)), target):
                logger.warning(
                    "Skipped symlink %r -> %r: target is outside the extraction folder",
                    member.name, target,
                )
                return
            if os.path.isdir(dest_path) and not os.path.islink(dest_path):
                try:
                    os.rmdir(dest_path)
                except OSError:
                    logger.warning(
                        "Skipped symlink %r: a non-empty folder already exists at %r",
                        member.name, dest_path,
                    )
                    return
            elif os.path.lexists(dest_path):
                os.remove(dest_path)
            os.symlink(target, dest_path)
            return

        if os.path.islink(dest_path):
            os.remove(dest_path)  # replace the link itself, never write through it
        tmp_path = dest_path + ".atbpart"
        try:
            with open(tmp_path, "wb") as out:
                self._copy_member(info, out)
            os.replace(tmp_path, dest_path)
        except BaseException:
            try:
                os.remove(tmp_path)
            except OSError:
                pass
            raise
        if member.mtime > 0:
            try:
                os.utime(dest_path, (member.mtime, member.mtime))
            except OSError:
                pass
        mode = getattr(info, "mode", None)
        if mode and getattr(info, "host_os", None) in (3, 1) and stat.S_ISREG(mode):
            try:
                os.chmod(dest_path, mode & 0o777)
            except OSError:
                pass

    def test_integrity(self) -> bool:
        import rarfile

        class _Sink:
            def write(self, data: bytes) -> None:
                pass

        if not self._infos:
            self.get_members()
        parse_error = self.arc.strerror()
        if parse_error:
            logger.warning("RAR integrity test failed for %r: %s", self.path, parse_error)
            return False
        try:
            for info in self.arc.infolist():
                if info.is_file() and not info.is_symlink():
                    if self._copy_member(info, _Sink()) != self._resolve_copy(info).file_size:
                        return False
        except (ArchivePasswordError, RarToolMissingError):
            raise
        except (rarfile.Error, RuntimeError, OSError) as exc:
            logger.warning("RAR integrity test failed for %r: %s", self.path, exc)
            return False
        return True

    # -- writing ----------------------------------------------------------

    def build_add_command(self, src: str, arcname: str) -> list[str]:
        """Return the ``rar a`` command adding ``src`` as ``arcname``."""
        arcname = arcname.replace("\\", "/")
        is_dir_entry = arcname.endswith("/")
        arcname = arcname.rstrip("/")
        if os.path.basename(arcname) != os.path.basename(os.path.normpath(src)):
            raise ValueError(f"rar cannot store {src!r} under a different name ({arcname!r})")
        cmd = [self._rar, "a", "-idq", "-y", "-ep1", "-ol", _rar_level_switch(self.compression_level)]
        if is_dir_entry:
            cmd.append("-r-")
        parent = os.path.dirname(arcname)
        if parent:
            cmd.append("-ap" + parent)
        if self.password:
            encrypt_header = False
            try:
                from .config import Config
                encrypt_header = bool(Config().get("packer", "encrypt_header", default=False))
            except Exception as exc:  # config not initialised: data-only encryption
                logger.debug("Could not read packer.encrypt_header: %s", exc)
            cmd.append(("-hp" if encrypt_header else "-p") + self.password)
        cmd += ["--", os.path.abspath(self.path), os.path.normpath(src)]
        return cmd

    def add_file(self, src: str, arcname: str, progress_callback: Callable[[int], None] | None = None) -> None:
        import subprocess
        import tempfile
        cmd = self.build_add_command(src, arcname)
        with tempfile.TemporaryFile() as err:
            proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=err)
            while True:
                try:
                    rc = proc.wait(timeout=0.1)
                    break
                except subprocess.TimeoutExpired:
                    if self.cancel_check is not None and self.cancel_check():
                        proc.terminate()
                        try:
                            proc.wait(timeout=3)
                        except subprocess.TimeoutExpired:
                            proc.kill()
                            proc.wait()
                        raise InterruptedError(tr("Cancelled.")) from None
            err.seek(0)
            message = err.read().decode("utf-8", "replace").strip()
        if rc != 0:
            raise RuntimeError(tr("rar failed to add \"{name}\": {error}").format(
                name=arcname, error=message or f"exit code {rc}"))
        if progress_callback is not None and os.path.isfile(src) and not os.path.islink(src):
            size = os.path.getsize(src)
            if size:
                progress_callback(size)

    def close(self) -> None:
        if self.arc is not None:
            self.arc.close()
            self.arc = None


def is_7z_supported() -> bool:
    try:
        import py7zr  # noqa: F401 - availability probe
        return True
    except ImportError:
        return False

def get_driver(filepath: str):
    ext = filepath.lower()
    if ext.endswith(".zip"):
        return ZipDriver
    elif ext.endswith((".tar", ".tar.gz", ".tgz", ".tar.bz2", ".tar.xz")):
        return TarDriver
    elif ext.endswith(".7z"):
        return SevenZipDriver
    elif ext.endswith(".rar"):
        return RarDriver
    raise ValueError("Unsupported archive format")
