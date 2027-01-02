"""Archive tree aggregation, Zip-Slip path validation, and safe extraction helpers."""
from __future__ import annotations

import bz2
import gzip
import logging
import lzma
import os
import re
import shutil
import stat
import tarfile
import zipfile
import zlib
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from typing import AbstractSet, BinaryIO, Callable, Optional, Sequence

from atbcmder.core.archive_drivers import (
    ArchivePasswordRequired,
    ArchiveWrongPassword,
    RarDriver,
    _link_target_inside,
    decode_tar_filename,
    decode_zip_filename,
)
from atbcmder.core.vfs_temp import make_archive_temp_dir
from .archive_listing import (
    SINGLE_STREAM_EXTENSIONS,
    TAR_COMPOUND_SUFFIXES,
    TAR_EXTENSIONS,
    ZIP_EXTENSIONS,
    Entry,
)
from .deb_reader import open_deb_tar

_log = logging.getLogger(__name__)

#: Maximum uncompressed member size allowed for in-archive preview (50 MiB).
MAX_PREVIEW_MEMBER_BYTES: int = 50 * 1024 * 1024
_COPY_CHUNK = 256 * 1024
_DRIVE_RE = re.compile(r"^[A-Za-z]:")


class UnsafeArchivePathError(ValueError):
    """Raised when an archive member path attempts path traversal or symlink escape."""


class ArchivePreviewTooLargeError(ValueError):
    """Raised when an archive member exceeds the safe in-archive preview size cap."""


class ExtractionCancelled(Exception):
    """Raised when an archive extraction is cancelled by the user."""


def validate_archive_member_path(member_name: str, dest_dir: str) -> str:
    """Validate *member_name* against Zip-Slip / path traversal and return target path inside *dest_dir*.

    Rejects empty names, NUL bytes, absolute paths, Windows drive letters,
    ``..`` segments (with either ``/`` or ``\\`` separators), and symlink escapes.
    """
    if not member_name or "\x00" in member_name:
        raise UnsafeArchivePathError(f"Unsafe archive member path: {member_name!r}")

    normalized = member_name.replace("\\", "/")
    if normalized.startswith("/") or _DRIVE_RE.match(normalized) or os.path.splitdrive(member_name)[0]:
        raise UnsafeArchivePathError(f"Absolute or drive-prefixed archive path rejected: {member_name!r}")

    raw_parts = normalized.split("/")
    clean_parts: list[str] = []
    for part in raw_parts:
        if part == "":
            continue
        if part == "..":
            raise UnsafeArchivePathError(f"Path traversal ('..') rejected: {member_name!r}")
        if part == ".":
            continue
        if _DRIVE_RE.match(part):
            raise UnsafeArchivePathError(f"Drive-prefixed segment rejected: {member_name!r}")
        clean_parts.append(part)

    if not clean_parts:
        raise UnsafeArchivePathError(f"Empty archive member path: {member_name!r}")

    dest_root = os.path.realpath(dest_dir)
    # Check existing intermediate directories inside dest_root for symlinks
    probe = dest_root
    for part in clean_parts:
        probe = os.path.join(probe, part)
        if os.path.islink(probe):
            raise UnsafeArchivePathError(f"Symlink escape detected at {part!r} for {member_name!r}")

    candidate = os.path.realpath(os.path.join(dest_root, *clean_parts))
    try:
        inside = os.path.commonpath((dest_root, candidate)) == dest_root
    except ValueError:
        inside = False
    if not inside or candidate == dest_root:
        raise UnsafeArchivePathError(f"Resolved path escapes target directory: {member_name!r}")
    return candidate


# ---------------------------------------------------------------------------
# Hierarchical tree builder with recursive folder aggregate sizes
# ---------------------------------------------------------------------------

@dataclass
class ArchiveTreeNode:
    """Node in the hierarchical archive tree."""

    name: str
    full_path: str
    is_dir: bool
    size: int = 0
    packed: int = 0
    modified: str = "-"
    crc_mode: str = "-"
    encrypted: bool = False
    children: dict[str, ArchiveTreeNode] = field(default_factory=dict)
    # Aggregated stats for directories (computed bottom-up)
    total_size: int = 0
    total_packed: int = 0
    file_count: int = 0
    dir_count: int = 0

    def sorted_children(self) -> list[ArchiveTreeNode]:
        return sorted(self.children.values(), key=lambda n: (not n.is_dir, n.name.casefold()))


def build_archive_tree(
    entries: Sequence[Entry],
    encrypted_names: AbstractSet[str] = frozenset(),
) -> ArchiveTreeNode:
    """Convert flat archive entries into a hierarchical tree with folder aggregate sizes."""
    root = ArchiveTreeNode(name="", full_path="", is_dir=True)

    for raw_name, size, packed, modified, crc_mode, is_dir in entries:
        clean = raw_name.replace("\\", "/").strip("/")
        if not clean:
            continue
        parts = [p for p in clean.split("/") if p and p != "."]
        if not parts:
            continue

        is_encrypted = (raw_name in encrypted_names) or (clean in encrypted_names) or ("🔒" in crc_mode)

        parent = root
        prefix_parts: list[str] = []
        for idx, part in enumerate(parts):
            prefix_parts.append(part)
            is_last = idx == len(parts) - 1
            path_so_far = "/".join(prefix_parts)

            if not is_last:
                node = parent.children.get(part)
                if node is None:
                    node = ArchiveTreeNode(
                        name=part,
                        full_path=path_so_far,
                        is_dir=True,
                    )
                    parent.children[part] = node
                elif not node.is_dir:
                    # Handle archives where a directory name appeared earlier as a file stub
                    node.is_dir = True
                parent = node
            else:
                existing = parent.children.get(part)
                if is_dir:
                    if existing is None:
                        parent.children[part] = ArchiveTreeNode(
                            name=part,
                            full_path=raw_name,
                            is_dir=True,
                            modified=modified,
                            crc_mode=crc_mode,
                        )
                    else:
                        existing.is_dir = True
                        if modified != "-":
                            existing.modified = modified
                        if crc_mode != "-":
                            existing.crc_mode = crc_mode
                else:
                    parent.children[part] = ArchiveTreeNode(
                        name=part,
                        full_path=raw_name,
                        is_dir=False,
                        size=max(0, int(size)),
                        packed=max(0, int(packed)),
                        modified=modified,
                        crc_mode=crc_mode,
                        encrypted=is_encrypted,
                    )

    def _aggregate(node: ArchiveTreeNode) -> tuple[int, int, int, int]:
        if not node.is_dir:
            node.total_size = node.size
            node.total_packed = node.packed
            node.file_count = 1
            node.dir_count = 0
            return node.size, node.packed, 1, 0
        t_size = 0
        t_packed = 0
        f_cnt = 0
        d_cnt = 0
        for child in node.children.values():
            cs, cp, cf, cd = _aggregate(child)
            t_size += cs
            t_packed += cp
            f_cnt += cf
            d_cnt += cd + (1 if child.is_dir else 0)
        node.total_size = t_size
        node.total_packed = t_packed
        node.file_count = f_cnt
        node.dir_count = d_cnt
        return t_size, t_packed, f_cnt, d_cnt

    _aggregate(root)
    return root


# ---------------------------------------------------------------------------
# Safe streaming & extraction helpers
# ---------------------------------------------------------------------------

def _open_zip_reader(path: str, password: Optional[str] = None) -> zipfile.ZipFile:
    try:
        import pyzipper
        zf: zipfile.ZipFile = pyzipper.AESZipFile(path, "r")
    except ImportError:
        zf = zipfile.ZipFile(path, "r")
    if password:
        zf.setpassword(password.encode("utf-8"))
    return zf


def _copy_stream_capped(
    src: BinaryIO,
    dest_path: str,
    *,
    max_bytes: Optional[int] = None,
    cancelled: Callable[[], bool] = lambda: False,
) -> int:
    os.makedirs(os.path.dirname(dest_path), exist_ok=True)
    written = 0
    tmp_path = dest_path + ".atbpart"
    try:
        with open(tmp_path, "wb") as out:
            while True:
                if cancelled():
                    raise ExtractionCancelled()
                chunk = src.read(_COPY_CHUNK)
                if not chunk:
                    break
                written += len(chunk)
                if max_bytes is not None and written > max_bytes:
                    raise ArchivePreviewTooLargeError(
                        f"Archive member exceeds preview size limit ({max_bytes:,} bytes)"
                    )
                out.write(chunk)
        os.replace(tmp_path, dest_path)
    except BaseException:
        try:
            os.remove(tmp_path)
        except OSError:  # best-effort cleanup of partial temp file before re-raising
            pass
        raise
    return written


class _CappedWriter:
    """Writable file wrapper that aborts if total bytes written exceed *max_bytes*."""

    def __init__(self, fh: BinaryIO, max_bytes: int) -> None:
        self._fh = fh
        self._max_bytes = max_bytes
        self.written = 0

    def write(self, data: bytes) -> int:
        self.written += len(data)
        if self.written > self._max_bytes:
            raise ArchivePreviewTooLargeError(
                f"Archive member exceeds preview size limit ({self._max_bytes:,} bytes)"
            )
        return self._fh.write(data)


def _archive_kind(path: str) -> str:
    ext = os.path.splitext(path)[1].lower()
    lower = os.path.basename(path).lower()
    if ext in ZIP_EXTENSIONS:
        return "zip"
    if ext == ".7z":
        return "7z"
    if ext == ".rar":
        return "rar"
    if ext == ".deb":
        return "deb"
    if ext in TAR_EXTENSIONS or lower.endswith(TAR_COMPOUND_SUFFIXES):
        return "tar"
    if ext in SINGLE_STREAM_EXTENSIONS:
        if ext != ".lzma":
            try:
                with tarfile.open(path, "r:*") as tf:
                    tf.next()
                return "tar"
            except (tarfile.ReadError, tarfile.CompressionError):
                pass
        return f"single:{ext}"
    return "unknown"


def _open_tar(path: str, kind: str) -> AbstractContextManager[tarfile.TarFile]:
    """Open a tar file or the files of a package; members must be read in order."""
    if kind == "deb":
        return open_deb_tar(path)
    return tarfile.open(path, "r:*", encoding="utf-8", errors="surrogateescape")


def _match_member_name(candidate: str, wanted: str) -> bool:
    return candidate == wanted or candidate.rstrip("/") == wanted.rstrip("/")


def _member_selected(candidate: str, selected_set: set[str], folder_prefixes: tuple[str, ...]) -> bool:
    norm = candidate.replace("\\", "/").strip("/")
    if candidate in selected_set or norm in selected_set:
        return True
    return any(norm.startswith(prefix) for prefix in folder_prefixes)


def extract_member_for_preview(
    archive_path: str,
    member_name: str,
    *,
    password: Optional[str] = None,
    max_bytes: int = MAX_PREVIEW_MEMBER_BYTES,
    temp_dir: Optional[str] = None,
) -> tuple[str, str]:
    """Safely extract a single member for preview with Zip-Slip protection and size cap.

    Returns ``(temp_dir, extracted_file_path)``. On any failure, newly created
    temporary directories are removed automatically.
    """
    owns_temp = temp_dir is None
    out_dir = temp_dir or make_archive_temp_dir()
    try:
        dest_path = validate_archive_member_path(member_name, out_dir)
        kind = _archive_kind(archive_path)

        if kind == "zip":
            with _open_zip_reader(archive_path, password=password) as zf:
                target_info: Optional[zipfile.ZipInfo] = None
                for info in zf.infolist():
                    decoded = decode_zip_filename(info)
                    if _match_member_name(decoded, member_name):
                        target_info = info
                        break
                if target_info is None:
                    raise FileNotFoundError(f"Archive member not found: {member_name}")
                if target_info.is_dir():
                    raise IsADirectoryError(f"Cannot preview directory entry: {member_name}")
                mode = target_info.external_attr >> 16
                if mode and stat.S_ISLNK(mode):
                    raise UnsafeArchivePathError(f"Refusing to preview symlink member: {member_name!r}")
                if target_info.file_size > max_bytes:
                    raise ArchivePreviewTooLargeError(
                        f"Archive member ({target_info.file_size:,} B) exceeds preview limit ({max_bytes:,} B)"
                    )
                is_enc = bool(target_info.flag_bits & 0x1)
                if is_enc and not password:
                    raise ArchivePasswordRequired(
                        f'"{member_name}" is password-protected. Enter the password to preview.'
                    )
                try:
                    pwd_bytes = password.encode("utf-8") if password else None
                    with zf.open(target_info, "r", pwd=pwd_bytes) as src:
                        _copy_stream_capped(src, dest_path, max_bytes=max_bytes)
                except RuntimeError as exc:
                    msg = str(exc).lower()
                    if "password" in msg or "encrypted" in msg:
                        if password:
                            raise ArchiveWrongPassword("Wrong password for this ZIP archive.") from exc
                        raise ArchivePasswordRequired("Password required for this ZIP archive.") from exc
                    raise
                except (zlib.error, zipfile.BadZipFile) as exc:
                    if is_enc and password:
                        raise ArchiveWrongPassword("Wrong password for this ZIP archive.") from exc
                    raise

        elif kind in ("tar", "deb"):
            with _open_tar(archive_path, kind) as tf:
                found = False
                for member in tf:
                    decoded = decode_tar_filename(member.name)
                    if not _match_member_name(decoded, member_name):
                        continue
                    found = True
                    if member.isdir():
                        raise IsADirectoryError(f"Cannot preview directory entry: {member_name}")
                    if member.issym() or member.islnk() or not member.isfile():
                        raise UnsafeArchivePathError(f"Refusing to preview special/link member: {member_name!r}")
                    if member.size > max_bytes:
                        raise ArchivePreviewTooLargeError(
                            f"Archive member ({member.size:,} B) exceeds preview limit ({max_bytes:,} B)"
                        )
                    src = tf.extractfile(member)
                    if src is None:
                        raise FileNotFoundError(f"Cannot read tar member: {member_name}")
                    with src:
                        _copy_stream_capped(src, dest_path, max_bytes=max_bytes)
                    break
                if not found:
                    raise FileNotFoundError(f"Archive member not found: {member_name}")

        elif kind == "7z":
            import py7zr
            try:
                sz = py7zr.SevenZipFile(archive_path, "r", password=password)
            except py7zr.exceptions.PasswordRequired as exc:
                raise ArchivePasswordRequired("Password required for this 7z archive.") from exc
            except (py7zr.exceptions.Bad7zFile, lzma.LZMAError, TypeError, ValueError) as exc:
                if password:
                    raise ArchiveWrongPassword("Wrong password for this 7z archive.") from exc
                raise
            with sz:
                infos = sz.list()
                match = next((f for f in infos if _match_member_name(f.filename, member_name)), None)
                if match is None:
                    raise FileNotFoundError(f"Archive member not found: {member_name}")
                if match.is_directory:
                    raise IsADirectoryError(f"Cannot preview directory entry: {member_name}")
                if getattr(match, "is_symlink", False):
                    raise UnsafeArchivePathError(f"Refusing to preview symlink member: {member_name!r}")
                if (match.uncompressed or 0) > max_bytes:
                    raise ArchivePreviewTooLargeError(
                        f"Archive member ({match.uncompressed:,} B) exceeds preview limit ({max_bytes:,} B)"
                    )
                if sz.needs_password() and not password:
                    raise ArchivePasswordRequired("Password required for this 7z archive.")
                try:
                    sz.extract(path=out_dir, targets=[match.filename])
                except py7zr.exceptions.PasswordRequired as exc:
                    raise ArchivePasswordRequired("Password required for this 7z archive.") from exc
                except (py7zr.exceptions.Bad7zFile, lzma.LZMAError, TypeError, ValueError, RuntimeError) as exc:
                    if password:
                        raise ArchiveWrongPassword("Wrong password for this 7z archive.") from exc
                    raise
                if not os.path.isfile(dest_path) or os.path.islink(dest_path):
                    raise UnsafeArchivePathError(f"Extracted member is missing or unsafe: {member_name!r}")
                if os.path.getsize(dest_path) > max_bytes:
                    raise ArchivePreviewTooLargeError(
                        f"Archive member exceeds preview limit ({max_bytes:,} B)"
                    )

        elif kind == "rar":
            driver = RarDriver(archive_path, "r", password=password)
            try:
                members = driver.get_members()
                target = next((m for m in members if _match_member_name(m.name, member_name)), None)
                if target is None:
                    raise FileNotFoundError(f"Archive member not found: {member_name}")
                if target.is_dir:
                    raise IsADirectoryError(f"Cannot preview directory entry: {member_name}")
                info = driver._info_for(target)
                if info.is_symlink():
                    raise UnsafeArchivePathError(f"Refusing to preview symlink member: {member_name!r}")
                if target.size > max_bytes:
                    raise ArchivePreviewTooLargeError(
                        f"Archive member ({target.size:,} B) exceeds preview limit ({max_bytes:,} B)"
                    )
                os.makedirs(os.path.dirname(dest_path), exist_ok=True)
                with open(dest_path, "wb") as raw_out:
                    driver.copy_member(target, _CappedWriter(raw_out, max_bytes))
            finally:
                driver.close()

        elif kind.startswith("single:"):
            ext = kind.split(":", 1)[1]
            opener = {
                ".gz": gzip.open,
                ".bz2": bz2.open,
                ".xz": lzma.open,
                ".lzma": lzma.open,
            }[ext]
            with opener(archive_path, "rb") as src:
                _copy_stream_capped(src, dest_path, max_bytes=max_bytes)
        else:
            raise ValueError(f"Unsupported archive format for preview: {archive_path}")

        return out_dir, dest_path
    except BaseException:
        if owns_temp:
            shutil.rmtree(out_dir, ignore_errors=True)
        raise


def _make_safe_link(target: str, link_path: str, dest_dir: str) -> bool:
    """Create a link whose target stays inside *dest_dir*; skip any other link."""
    parent = os.path.dirname(link_path)
    if os.path.isabs(target) or os.path.lexists(link_path) or not _link_target_inside(
            os.path.realpath(dest_dir), parent, target):
        _log.info("Skipped the link %s -> %s", link_path, target)
        return False
    os.makedirs(parent, exist_ok=True)
    os.symlink(target, link_path)
    return True


def extract_archive_members(
    archive_path: str,
    dest_dir: str,
    member_names: Optional[Sequence[str]] = None,
    *,
    password: Optional[str] = None,
    cancelled: Callable[[], bool] = lambda: False,
    progress_cb: Optional[Callable[[int, int, str], None]] = None,
) -> list[str]:
    """Safely extract selected members (or entire archive when *member_names* is None) to *dest_dir*.

    Validates every extracted path against Zip-Slip traversal and symlink escapes.
    Returns the list of extracted filesystem paths.
    """
    os.makedirs(dest_dir, exist_ok=True)
    selected_set: Optional[set[str]] = None
    folder_prefixes: tuple[str, ...] = ()
    if member_names is not None:
        selected_set = {m.replace("\\", "/").strip("/") for m in member_names if m} | set(member_names)
        folder_prefixes = tuple(m.replace("\\", "/").strip("/") + "/" for m in member_names if m.strip("/"))

    extracted: list[str] = []
    kind = _archive_kind(archive_path)

    if kind == "zip":
        with _open_zip_reader(archive_path, password=password) as zf:
            infos = [
                (info, decode_zip_filename(info))
                for info in zf.infolist()
                if selected_set is None or _member_selected(decode_zip_filename(info), selected_set, folder_prefixes)
            ]
            total = len(infos)
            pwd_bytes = password.encode("utf-8") if password else None
            for idx, (info, decoded) in enumerate(infos, 1):
                if cancelled():
                    raise ExtractionCancelled()
                dest_path = validate_archive_member_path(decoded, dest_dir)
                if info.is_dir():
                    os.makedirs(dest_path, exist_ok=True)
                    extracted.append(dest_path)
                    continue
                mode = info.external_attr >> 16
                if mode and stat.S_ISLNK(mode):
                    raise UnsafeArchivePathError(f"Refusing to extract symlink member: {decoded!r}")
                is_enc = bool(info.flag_bits & 0x1)
                if is_enc and not password:
                    raise ArchivePasswordRequired(f'"{decoded}" is password-protected.')
                try:
                    with zf.open(info, "r", pwd=pwd_bytes) as src:
                        _copy_stream_capped(src, dest_path, cancelled=cancelled)
                except RuntimeError as exc:
                    msg = str(exc).lower()
                    if "password" in msg or "encrypted" in msg:
                        if password:
                            raise ArchiveWrongPassword("Wrong password for this ZIP archive.") from exc
                        raise ArchivePasswordRequired("Password required for this ZIP archive.") from exc
                    raise
                except (zlib.error, zipfile.BadZipFile) as exc:
                    if is_enc and password:
                        raise ArchiveWrongPassword("Wrong password for this ZIP archive.") from exc
                    raise
                extracted.append(dest_path)
                if progress_cb:
                    progress_cb(idx, total, decoded)

    elif kind in ("tar", "deb"):
        total = 0
        with _open_tar(archive_path, kind) as tf:
            for m in tf:
                if cancelled():
                    raise ExtractionCancelled()
                total += selected_set is None or _member_selected(
                    decode_tar_filename(m.name), selected_set, folder_prefixes)
        idx = 0
        # A second pass in file order, since a compressed stream cannot go back cheaply.
        with _open_tar(archive_path, kind) as tf:
            for member in tf:
                decoded = decode_tar_filename(member.name)
                if cancelled():
                    raise ExtractionCancelled()
                if not (selected_set is None or _member_selected(decoded, selected_set, folder_prefixes)):
                    continue
                idx += 1
                if decoded.strip("./") == "":
                    continue  # the root folder itself
                dest_path = validate_archive_member_path(decoded, dest_dir)
                if member.isdir():
                    os.makedirs(dest_path, exist_ok=True)
                    extracted.append(dest_path)
                    continue
                if kind == "deb" and member.issym():
                    # Packages are full of library links; the ones that stay inside are safe.
                    if _make_safe_link(member.linkname, dest_path, dest_dir):
                        extracted.append(dest_path)
                    continue
                if member.issym() or member.islnk() or not member.isfile():
                    raise UnsafeArchivePathError(f"Refusing to extract unsafe tar member: {decoded!r}")
                src = tf.extractfile(member)
                if src is not None:
                    with src:
                        _copy_stream_capped(src, dest_path, cancelled=cancelled)
                    extracted.append(dest_path)
                if progress_cb:
                    progress_cb(idx, total, decoded)

    elif kind == "7z":
        import py7zr
        try:
            sz = py7zr.SevenZipFile(archive_path, "r", password=password)
        except py7zr.exceptions.PasswordRequired as exc:
            raise ArchivePasswordRequired("Password required for this 7z archive.") from exc
        except (py7zr.exceptions.Bad7zFile, lzma.LZMAError, TypeError, ValueError) as exc:
            if password:
                raise ArchiveWrongPassword("Wrong password for this 7z archive.") from exc
            raise
        with sz:
            infos = [
                f for f in sz.list()
                if selected_set is None or _member_selected(f.filename, selected_set, folder_prefixes)
            ]
            if sz.needs_password() and not password and any(not f.is_directory for f in infos):
                raise ArchivePasswordRequired("Password required for this 7z archive.")
            targets: list[str] = []
            dest_paths: list[str] = []
            for f in infos:
                if cancelled():
                    raise ExtractionCancelled()
                dp = validate_archive_member_path(f.filename, dest_dir)
                if getattr(f, "is_symlink", False):
                    raise UnsafeArchivePathError(f"Refusing to extract symlink member: {f.filename!r}")
                targets.append(f.filename)
                dest_paths.append(dp)
            if targets:
                try:
                    sz.extract(path=dest_dir, targets=targets)
                except py7zr.exceptions.PasswordRequired as exc:
                    raise ArchivePasswordRequired("Password required for this 7z archive.") from exc
                except (py7zr.exceptions.Bad7zFile, lzma.LZMAError, TypeError, ValueError, RuntimeError) as exc:
                    if password:
                        raise ArchiveWrongPassword("Wrong password for this 7z archive.") from exc
                    raise
                extracted.extend(dest_paths)
                if progress_cb:
                    progress_cb(len(targets), len(targets), targets[-1])

    elif kind == "rar":
        driver = RarDriver(archive_path, "r", password=password)
        try:
            members = [
                m for m in driver.get_members()
                if selected_set is None or _member_selected(m.name, selected_set, folder_prefixes)
            ]
            total = len(members)
            for idx, m in enumerate(members, 1):
                if cancelled():
                    raise ExtractionCancelled()
                dest_path = validate_archive_member_path(m.name, dest_dir)
                info = driver._info_for(m)
                if info.is_symlink():
                    raise UnsafeArchivePathError(f"Refusing to extract symlink member: {m.name!r}")
                driver.extract_member(m, dest_dir)
                extracted.append(dest_path)
                if progress_cb:
                    progress_cb(idx, total, m.name)
        finally:
            driver.close()

    elif kind.startswith("single:"):
        ext = kind.split(":", 1)[1]
        inner = os.path.basename(archive_path)
        if inner.lower().endswith(ext):
            inner = inner[: -len(ext)]
        dest_path = validate_archive_member_path(inner, dest_dir)
        opener = {
            ".gz": gzip.open,
            ".bz2": bz2.open,
            ".xz": lzma.open,
            ".lzma": lzma.open,
        }[ext]
        with opener(archive_path, "rb") as src:
            _copy_stream_capped(src, dest_path, cancelled=cancelled)
        extracted.append(dest_path)
        if progress_cb:
            progress_cb(1, 1, inner)
    else:
        raise ValueError(f"Unsupported archive format: {archive_path}")

    return extracted
