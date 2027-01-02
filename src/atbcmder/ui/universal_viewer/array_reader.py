"""Open NumPy ``.npy`` and ``.npz`` files without unpickling and without reading them whole."""
from __future__ import annotations

import os
import zipfile
from dataclasses import dataclass
from typing import IO, TYPE_CHECKING, Any, Optional

from atbcmder.core.i18n import tr

from .panel_job import JobContext
from .structured_panel import ViewerFileError

if TYPE_CHECKING:
    import numpy as np

#: Largest compressed archive member that is unpacked into memory.
MAX_UNPACKED_BYTES = 512 * 1024 * 1024
#: Elements read for the statistics of a large array, in evenly spaced blocks.
SAMPLE_ELEMENTS = 1_000_000
SAMPLE_BLOCKS = 64
MAX_MEMBERS = 10_000


@dataclass(frozen=True)
class ArrayInfo:
    """What the header of an array says."""

    name: str
    shape: tuple[int, ...]
    dtype: str
    fortran: bool
    nbytes: int
    #: Object arrays hold pickled Python objects, which are never loaded.
    has_objects: bool
    #: Why the member cannot be read, if it cannot.
    problem: str = ""


@dataclass(frozen=True)
class ArrayStats:
    """Statistics of the finite values; ``None`` where the type has no such value."""

    minimum: Any
    maximum: Any
    mean: Optional[float]
    std: Optional[float]
    nan: int
    infinite: int
    sampled: bool


def _read_header(stream: IO[bytes], name: str) -> ArrayInfo:
    import numpy as np

    version = np.lib.format.read_magic(stream)
    if version == (1, 0):
        shape, fortran, dtype = np.lib.format.read_array_header_1_0(stream)
    elif version == (2, 0):
        shape, fortran, dtype = np.lib.format.read_array_header_2_0(stream)
    else:
        # Version 3 only adds UTF-8 field names; NumPy offers no public reader for it.
        reader = getattr(np.lib.format, "_read_array_header", None)
        if reader is None or version != (3, 0):
            raise ValueError(f"unsupported .npy version {version}")
        shape, fortran, dtype = reader(stream, version=version)
    count = 1
    for length in shape:
        count *= length
    return ArrayInfo(name, tuple(shape), str(dtype), fortran, count * dtype.itemsize, dtype.hasobject)


def list_arrays(filepath: str, ctx: Optional[JobContext] = None) -> list[ArrayInfo]:
    """Headers of the array in an ``.npy`` file or of every member of an ``.npz`` file."""
    if not zipfile.is_zipfile(filepath):
        try:
            with open(filepath, "rb") as stream:
                return [_read_header(stream, "")]
        except (ValueError, SyntaxError, TypeError, EOFError) as exc:
            raise ViewerFileError(tr("This is not a valid NumPy file.") + f" ({exc})") from exc
    arrays: list[ArrayInfo] = []
    try:
        with zipfile.ZipFile(filepath) as archive:
            for member in archive.infolist()[:MAX_MEMBERS]:
                if ctx is not None:
                    ctx.check()
                name = member.filename.removesuffix(".npy")
                try:
                    with archive.open(member) as stream:
                        arrays.append(_read_header(stream, name))
                except (ValueError, SyntaxError, TypeError, EOFError, RuntimeError, zipfile.BadZipFile) as exc:
                    arrays.append(ArrayInfo(name, (), "", False, member.file_size, False, str(exc)))
    except (zipfile.BadZipFile, OSError) as exc:
        raise ViewerFileError(tr("This is not a valid NumPy file.") + f" ({exc})") from exc
    return arrays


def open_array(filepath: str, info: ArrayInfo) -> "np.ndarray":
    """Map the array into memory where possible; raises :class:`ViewerFileError`."""
    import numpy as np

    if info.problem:
        raise ViewerFileError(info.problem)
    if info.has_objects:
        raise ViewerFileError(tr(
            "This array contains pickled Python objects. Loading them could run code, so they are not shown."))
    try:
        if not info.name and not zipfile.is_zipfile(filepath):
            if not info.nbytes:  # an empty array cannot be mapped
                return np.load(filepath, allow_pickle=False)
            return np.load(filepath, mmap_mode="r", allow_pickle=False)
        return _open_member(filepath, info)
    except (ValueError, OSError, EOFError, RuntimeError, zipfile.BadZipFile) as exc:
        raise ViewerFileError(tr("This is not a valid NumPy file.") + f" ({exc})") from exc


def _open_member(filepath: str, info: ArrayInfo) -> "np.ndarray":
    import numpy as np

    with zipfile.ZipFile(filepath) as archive:
        names = archive.namelist()
        member = archive.getinfo(info.name + ".npy" if info.name + ".npy" in names else info.name)
        if member.compress_type == zipfile.ZIP_STORED and not member.flag_bits & 1 and info.nbytes:
            mapped = _map_stored(filepath, member, info)
            if mapped is not None:
                return mapped
        if member.file_size > MAX_UNPACKED_BYTES:
            raise ViewerFileError(tr("This array is too large to unpack for a preview."))
        with archive.open(member) as stream:
            return np.lib.format.read_array(stream, allow_pickle=False)


def _map_stored(filepath: str, member: zipfile.ZipInfo, info: ArrayInfo) -> Optional["np.ndarray"]:
    """``np.savez`` stores members uncompressed, so they can be mapped like an ``.npy`` file."""
    import numpy as np

    with open(filepath, "rb") as stream:
        stream.seek(member.header_offset)
        header = stream.read(30)
        if header[:4] != b"PK\x03\x04":
            return None
        stream.seek(int.from_bytes(header[26:28], "little") + int.from_bytes(header[28:30], "little"), os.SEEK_CUR)
        version = np.lib.format.read_magic(stream)
        if version != (1, 0):
            return None
        shape, fortran, dtype = np.lib.format.read_array_header_1_0(stream)
        offset = stream.tell()
    if offset + info.nbytes > os.path.getsize(filepath) or dtype.hasobject:
        return None
    return np.memmap(filepath, dtype=dtype, mode="r", offset=offset, shape=shape, order="F" if fortran else "C")


def table_slice(array: "np.ndarray", leading: tuple[int, ...]) -> "np.ndarray":
    """The last two dimensions of *array* at index *leading*, always as a 2-D view."""
    if array.ndim == 0:
        return array.reshape(1, 1)
    if array.ndim == 1:
        return array.reshape(-1, 1)
    return array[leading] if array.ndim > 2 else array


def _sample(array: "np.ndarray") -> tuple["np.ndarray", bool]:
    """Evenly spaced blocks: single elements spread over the file would read all of it."""
    import numpy as np

    flat = array.ravel(order="K") if array.flags.c_contiguous or array.flags.f_contiguous else array.reshape(-1)
    if flat.size <= SAMPLE_ELEMENTS:
        return np.asarray(flat), False
    block = SAMPLE_ELEMENTS // SAMPLE_BLOCKS
    starts = np.linspace(0, flat.size - block, SAMPLE_BLOCKS, dtype=np.int64)
    return np.concatenate([np.asarray(flat[start:start + block]) for start in starts]), True


def array_stats(array: "np.ndarray") -> Optional[ArrayStats]:
    """Statistics of a numeric, boolean or date array; ``None`` for other types."""
    import numpy as np

    kind = array.dtype.kind
    if kind not in "biufcmM" or not array.size:
        return None
    values, sampled = _sample(array)
    if kind in "mM":
        missing = np.isnat(values)
        known = values[~missing]
        low, high = (known.min(), known.max()) if known.size else (None, None)
        return ArrayStats(low, high, None, None, int(missing.sum()), 0, sampled)
    nan = infinite = 0
    if kind in "fc":
        finite = np.isfinite(values)
        nan = int(np.isnan(values).sum())
        infinite = int(values.size - finite.sum()) - nan
        values = values[finite]
    if not values.size:
        return ArrayStats(None, None, None, None, nan, infinite, sampled)
    with np.errstate(all="ignore"):
        if kind == "c":
            return ArrayStats(None, None, complex(values.mean()), float(values.std()),  # type: ignore[arg-type]
                              nan, infinite, sampled)
        wide = values.astype(np.float64, copy=False)
        return ArrayStats(
            values.min().item(), values.max().item(), float(wide.mean()), float(wide.std()), nan, infinite, sampled)
