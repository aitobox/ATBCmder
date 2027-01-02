"""Reading files compressed as one stream (gzip, bzip2, xz, Zstandard, LZ4), and tarballs in them. Qt-free."""
from __future__ import annotations

import bz2
import gzip
import lzma
import os
import tarfile
from contextlib import contextmanager
from typing import BinaryIO, Iterator, cast

from .optional_package import require

#: Python's ``tarfile`` does not unpack these itself.
LIBRARY_EXTENSIONS = frozenset({".zst", ".lz4"})
SINGLE_STREAM_EXTENSIONS = frozenset({".gz", ".bz2", ".xz", ".lzma"}) | LIBRARY_EXTENSIONS
#: Short forms of ``.tar.zst`` and ``.tar.lz4``.
SHORT_TAR_EXTENSIONS = {".tzst": ".zst", ".tlz4": ".lz4"}
#: Streams that ask for a larger window would need that much memory.
MAX_ZSTD_WINDOW = 256 * 1024 * 1024


def unzstd(source: BinaryIO) -> BinaryIO:
    """The plain content of the Zstandard stream *source*."""
    zstandard = require("zstandard")
    decompressor = zstandard.ZstdDecompressor(max_window_size=MAX_ZSTD_WINDOW)
    return cast(BinaryIO, decompressor.stream_reader(source, read_across_frames=True, closefd=True))


def open_compressed(path: str, extension: str) -> BinaryIO:
    """Open the compressed file *path* for reading its plain content."""
    if extension == ".zst":
        return unzstd(open(path, "rb"))
    if extension == ".lz4":
        return cast(BinaryIO, require("lz4.frame").open(path, "rb"))
    opener = {".gz": gzip.open, ".bz2": bz2.open, ".xz": lzma.open, ".lzma": lzma.open}[extension]
    return cast(BinaryIO, opener(path, "rb"))


def library_format(path: str) -> str:
    """``.zst`` or ``.lz4`` when *path* is compressed that way, else an empty text."""
    extension = os.path.splitext(path)[1].lower()
    extension = SHORT_TAR_EXTENSIONS.get(extension, extension)
    return extension if extension in LIBRARY_EXTENSIONS else ""


@contextmanager
def open_tar(path: str) -> Iterator[tarfile.TarFile]:
    """Open a tarball with any compression; its members must be read in order.

    Raises ``tarfile.ReadError`` when the content is not a tarball.
    """
    compression = library_format(path)
    if not compression:
        with tarfile.open(path, "r:*", encoding="utf-8", errors="surrogateescape") as archive:
            yield archive
        return
    with open_compressed(path, compression) as plain, tarfile.open(
            fileobj=plain, mode="r|", encoding="utf-8", errors="surrogateescape") as archive:
        yield archive
