"""List one local directory as :class:`FileEntry` rows.

On macOS, ``getattrlistbulk(2)`` returns each entry's name, type, mtime, owner,
permissions and size in a few system calls for the whole directory, where
``os.scandir`` needs one ``lstat`` per entry. Both paths build identical entries;
the scandir path is the fallback when the bulk call is unavailable.
"""
from __future__ import annotations

import ctypes
import ctypes.util
import errno
import os
import stat
import struct
import sys
from collections.abc import Callable
from functools import cache

from .fs_entry import FileEntry, _get_owner

_ATTR_BIT_MAP_COUNT = 5
_ATTR_CMN_NAME = 0x00000001
_ATTR_CMN_OBJTYPE = 0x00000008
_ATTR_CMN_MODTIME = 0x00000400
_ATTR_CMN_OWNERID = 0x00008000
_ATTR_CMN_ACCESSMASK = 0x00020000
_ATTR_CMN_RETURNED_ATTRS = 0x80000000
_ATTR_FILE_DATALENGTH = 0x00000200
_FSOPT_PACK_INVAL_ATTRS = 0x00000008
_COMMON = _ATTR_CMN_NAME | _ATTR_CMN_OBJTYPE | _ATTR_CMN_MODTIME | _ATTR_CMN_OWNERID | _ATTR_CMN_ACCESSMASK

# vnode types (sys/vnode.h) to st_mode file-type bits.
_VREG, _VDIR, _VLNK = 1, 2, 5
_FILE_TYPE = {
    _VREG: stat.S_IFREG, _VDIR: stat.S_IFDIR, 3: stat.S_IFBLK, 4: stat.S_IFCHR,
    _VLNK: stat.S_IFLNK, 6: stat.S_IFSOCK, 7: stat.S_IFIFO,
}

# Per entry, in attribute-bit order (PACK_INVAL_ATTRS keeps the layout fixed):
# length, returned attribute_set_t (5 x u32), name attrreference_t (offset, length),
# objtype, modtime timespec, owner uid, access mask; then data length for files.
_HEAD = struct.Struct("=I5IiIIqqII")
_DATA_LENGTH = struct.Struct("=q")
_NAME_REF_AT = 24  # the name's attrreference_t follows length and returned attrs
_BUFFER_SIZE = 256 * 1024
# The bulk call is missing or the volume refuses it: list with scandir instead.
_UNSUPPORTED = frozenset({errno.ENOTSUP, errno.EINVAL, errno.ENOSYS})


class _Unsupported(Exception):
    """The volume does not support getattrlistbulk."""


class _AttrList(ctypes.Structure):
    _fields_ = [
        ("bitmapcount", ctypes.c_ushort), ("reserved", ctypes.c_uint16),
        ("commonattr", ctypes.c_uint32), ("volattr", ctypes.c_uint32),
        ("dirattr", ctypes.c_uint32), ("fileattr", ctypes.c_uint32), ("forkattr", ctypes.c_uint32),
    ]


@cache
def _getattrlistbulk() -> Callable[..., int] | None:
    if sys.platform != "darwin":
        return None
    try:
        fn = ctypes.CDLL(ctypes.util.find_library("c"), use_errno=True).getattrlistbulk
    except (OSError, AttributeError):
        return None
    fn.argtypes = [ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_uint64]
    fn.restype = ctypes.c_int
    return fn


def list_directory(path: str, show_hidden: bool, cancelled: Callable[[], bool]) -> list[FileEntry] | None:
    """Return the entries of *path* (no ``..``), or None once *cancelled* reports True.

    Raises :class:`OSError` (``PermissionError``, ``FileNotFoundError``, ...) as
    ``os.scandir`` would.
    """
    bulk = _getattrlistbulk()
    if bulk is not None:
        try:
            return _list_bulk(bulk, path, show_hidden, cancelled)
        except _Unsupported:
            pass
    return _list_scandir(path, show_hidden, cancelled)


def _list_scandir(path: str, show_hidden: bool, cancelled: Callable[[], bool]) -> list[FileEntry] | None:
    entries: list[FileEntry] = []
    for entry in os.scandir(path):
        if cancelled():
            return None
        # Hidden check is name-only: decide before FileEntry stats it.
        if not show_hidden and entry.name.startswith("."):
            continue
        entries.append(FileEntry(entry))
    return entries


def _list_bulk(
    bulk: Callable[..., int], path: str, show_hidden: bool, cancelled: Callable[[], bool]
) -> list[FileEntry] | None:
    """List with getattrlistbulk; raises _Unsupported when the volume refuses it."""
    attrs = _AttrList(_ATTR_BIT_MAP_COUNT, 0, _ATTR_CMN_RETURNED_ATTRS | _COMMON, 0, 0, _ATTR_FILE_DATALENGTH, 0)
    buf = ctypes.create_string_buffer(_BUFFER_SIZE)
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
    try:
        entries: list[FileEntry] = []
        prefix = os.path.join(path, "")
        unpack, head_size, data_length = _HEAD.unpack_from, _HEAD.size, _DATA_LENGTH.unpack_from
        make, file_type = FileEntry.from_attributes, _FILE_TYPE
        first = True
        while True:
            count = bulk(fd, ctypes.byref(attrs), buf, _BUFFER_SIZE, _FSOPT_PACK_INVAL_ATTRS)
            if count < 0:
                err = ctypes.get_errno()
                if first and err in _UNSUPPORTED:
                    raise _Unsupported
                raise OSError(err, os.strerror(err), path)
            if count == 0:
                return entries
            first = False
            if cancelled():
                return None
            raw = buf.raw
            offset = 0
            for _ in range(count):
                (length, common, _vol, _dir, file_attrs, _fork, name_offset, name_length,
                 objtype, sec, nsec, uid, access) = unpack(raw, offset)
                name_at = offset + _NAME_REF_AT + name_offset
                name = os.fsdecode(raw[name_at:name_at + name_length - 1])  # drop the NUL
                at = offset
                offset += length
                if not show_hidden and name.startswith("."):
                    continue
                entry_path = prefix + name
                is_dir = objtype == _VDIR
                is_link = objtype == _VLNK
                if (common & _COMMON) != _COMMON or not (is_dir or file_attrs & _ATTR_FILE_DATALENGTH):
                    # The volume could not report every attribute: stat this one.
                    entries.append(FileEntry(filepath=entry_path))
                    continue
                if is_link:
                    # Like DirEntry.is_dir(follow_symlinks=True): a link to a folder opens as one.
                    is_dir = os.path.isdir(entry_path)
                size = -1 if is_dir else data_length(raw, at + head_size)[0]
                if nsec < 0:
                    sec -= 1
                    nsec += 1_000_000_000
                entries.append(make(
                    name, entry_path, is_dir, is_link, size, sec + nsec * 1e-9,
                    file_type.get(objtype, 0) | (access & 0o7777), _get_owner(uid),
                ))
    finally:
        os.close(fd)
