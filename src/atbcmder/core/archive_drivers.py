"""Archive drivers with shared filename decoding and safe member extraction."""

import datetime
import errno
import logging
import os
import stat
import struct
import sys
import tarfile
import zipfile
import zlib
from copy import copy
from dataclasses import dataclass
from typing import Any, Callable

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
    raise ValueError("Unsupported archive format")
