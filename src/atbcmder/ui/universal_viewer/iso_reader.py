"""Files of optical disc images (``.iso``) through the optional package ``pycdlib``. Qt-free.

An image can describe the same files several times; the description with the best names is used.
"""
from __future__ import annotations

import calendar
import struct
import tarfile
from contextlib import contextmanager
from typing import Any, BinaryIO, Iterator

from .optional_package import require

MAX_DEPTH = 64


class IsoImage:
    """The files of an open image, with the interface of ``tarfile.TarFile``."""

    def __init__(self, image: Any) -> None:
        self._image = image
        self._kind = ("udf_path" if image.has_udf() else "rr_path" if image.has_rock_ridge()
                      else "joliet_path" if image.has_joliet() else "iso_path")

    def __iter__(self) -> Iterator[tarfile.TarInfo]:
        folders = [("/", "", 0)]
        seen: set[int] = set()
        while folders:
            folder, shown, depth = folders.pop()
            inner = []
            for record in self._image.list_children(**{self._kind: folder}):
                if record is None or record.is_dot() or record.is_dotdot():
                    continue
                name = self._name(record)
                if not name or "/" in name:
                    continue
                path, is_dir = folder + name, record.is_dir()
                label = shown + name.partition(";")[0]  # FILE.TXT;1
                member = tarfile.TarInfo(label.rstrip(".") if self._kind == "iso_path" else label)
                member.type = (tarfile.DIRTYPE if is_dir else tarfile.SYMTYPE if record.is_symlink()
                               else tarfile.REGTYPE)
                member.size = record.get_data_length() if member.isfile() else 0
                member.mtime = self._modified(record)
                member.mode = 0o755 if is_dir else 0o644
                member.pax_headers = {"path": path}
                if member.issym() and getattr(record, "rock_ridge", None) is not None:
                    member.linkname = record.rock_ridge.symlink_path().decode("utf-8", "replace")
                yield member
                place = record.extent_location()
                if is_dir and depth < MAX_DEPTH and place not in seen:  # a damaged image may contain itself
                    seen.add(place)
                    inner.append((path + "/", member.name + "/", depth + 1))
            folders.extend(reversed(inner))

    def _name(self, record: Any) -> str:
        if self._kind == "rr_path":
            return record.rock_ridge.name().decode("utf-8", "replace") if record.rock_ridge is not None else ""
        encoding = {"udf_path": "latin-1", "joliet_path": "utf-16-be"}.get(self._kind, "latin-1")
        if self._kind == "udf_path" and record.file_ident is not None:
            encoding = record.file_ident.encoding or encoding
        return record.file_identifier().decode(encoding, "replace")

    @staticmethod
    def _modified(record: Any) -> float:
        date = getattr(record, "date", None)
        try:
            if date is not None:
                zone = date.gmtoffset * 15 * 60
                return calendar.timegm((1900 + date.years_since_1900, date.month, date.day_of_month,
                                        date.hour, date.minute, date.second)) - zone
            date = record.mod_time
            return calendar.timegm((date.year, date.month, date.day, date.hour, date.minute, date.second)) - date.tz * 60
        except (AttributeError, ValueError, TypeError, OverflowError):
            return 0

    def extractfile(self, member: tarfile.TarInfo) -> BinaryIO:
        path = member.pax_headers["path"]
        return self._image.open_file_from_iso(**{self._kind: path})


@contextmanager
def open_iso(path: str) -> Iterator[IsoImage]:
    pycdlib = require("pycdlib")
    image = pycdlib.PyCdlib()
    try:
        image.open(path)
    except pycdlib.pycdlibexception.PyCdlibException as exc:
        raise ValueError(str(exc)) from exc
    except (struct.error, IndexError, KeyError, TypeError, AttributeError) as exc:  # how it reports many damaged images
        raise ValueError("damaged disc image") from exc
    try:
        yield IsoImage(image)
    except (pycdlib.pycdlibexception.PyCdlibException, struct.error) as exc:
        raise ValueError(str(exc)) from exc
    finally:
        image.close()
