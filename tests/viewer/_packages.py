"""Writes small RPM packages for tests."""
from __future__ import annotations

import gzip
import struct
from pathlib import Path
from typing import Callable

_STRING, _STRINGS, _INT16, _INT32, _TRANSLATED = 6, 8, 3, 4, 9

#: (path, content, mode)
RpmEntry = tuple[str, bytes, int]
REGULAR, FOLDER, LINK = 0o100644, 0o040755, 0o120777
MODIFIED = 1_700_000_000


def _header(tags: list[tuple[int, int, object]]) -> bytes:
    index, store = b"", b""
    for tag, kind, value in tags:
        values = value if isinstance(value, list) else [value]
        if kind in (_INT16, _INT32):
            size = 2 if kind == _INT16 else 4
            store += b"\0" * (-len(store) % size)
            data = struct.pack(f">{len(values)}{'H' if kind == _INT16 else 'I'}", *values)
        else:
            data = b"".join(str(text).encode() + b"\0" for text in values)
        index += struct.pack(">IIII", tag, kind, len(store), len(values))
        store += data
    return b"\x8e\xad\xe8\x01\0\0\0\0" + struct.pack(">II", len(tags), len(store)) + index + store


def _cpio(files: list[RpmEntry]) -> bytes:
    out = b""
    for name, data, mode in [*files, ("TRAILER!!!", b"", 0)]:
        encoded = (name if name == "TRAILER!!!" else f".{name}").encode() + b"\0"
        fields = (1, mode, 0, 0, 1, MODIFIED, len(data), 0, 0, 0, 0, len(encoded), 0)
        out += b"070701" + b"".join(b"%08x" % value for value in fields) + encoded
        out += b"\0" * (-len(out) % 4) + data
        out += b"\0" * (-len(out) % 4)
    return out


def write_rpm(
    path: Path, files: list[RpmEntry], *, compressor: str = "gzip",
    compress: Callable[[bytes], bytes] = gzip.compress,
) -> Path:
    folders = sorted({name.rpartition("/")[0] + "/" for name, _data, _mode in files})
    main = _header([
        (1000, _STRING, "demo"), (1001, _STRING, "1.2"), (1002, _STRING, "3.fc40"),
        (1004, _TRANSLATED, "A demo"), (1005, _TRANSLATED, "Shows things.\nMany."),
        (1009, _INT32, 4096), (1014, _STRING, "MIT"), (1015, _STRING, "Jo <jo@example.org>"),
        (1020, _STRING, "https://example.org"), (1022, _STRING, "x86_64"),
        (1028, _INT32, [len(data) for _name, data, _mode in files]),
        (1030, _INT16, [mode for _name, _data, mode in files]),
        (1034, _INT32, [MODIFIED] * len(files)),
        (1049, _STRINGS, ["libc", "rpmlib(PayloadIsZstd)", "/bin/sh", "libc", "python3"]),
        (1116, _INT32, [folders.index(name.rpartition("/")[0] + "/") for name, _data, _mode in files]),
        (1117, _STRINGS, [name.rpartition("/")[2] for name, _data, _mode in files]),
        (1118, _STRINGS, folders),
        (1125, _STRING, compressor),
    ])
    lead = b"\xed\xab\xee\xdb\x03\0" + b"\0" * 90
    signature = _header([(1000, _INT32, 1), (1004, _STRING, "x")])
    start = lead + signature
    start += b"\0" * (-len(start) % 8)
    path.write_bytes(start + main + compress(_cpio(files)))
    return path
