"""List the instructions of ``.pyc`` and pickle files without running or loading them.

A ``.pyc`` body is read by a parser written in Python instead of :func:`marshal.loads`:
CPython documents marshal as unsafe for untrusted data, and real code objects built from
damaged files can crash the interpreter. :mod:`dis` accepts the plain stand-ins below.
Pickles only go through :mod:`pickletools`, which never creates the pickled objects.
"""
from __future__ import annotations

import datetime as dt
import dis
import importlib.util
import io
import pickletools
import struct
from dataclasses import dataclass, field
from typing import IO, Any, Iterator, Optional

from atbcmder.core.i18n import safe_tr, tr

from .panel_job import JobCancelled, JobContext
from .structured_panel import ViewerFileError

MAX_PYC_BYTES = 32 * 1024 * 1024
#: Characters of a listing; the rest is cut with a note.
MAX_OUTPUT_CHARS = 500_000
#: Longer arguments of a pickle are skipped over and shown shortened.
MAX_ARGUMENT_BYTES = 1024
MAX_SCANNED_OPCODES = 1_000_000
MAX_DEPTH = 200

# First magic number of every release since 3.5; numbers grow with each version.
_MAGIC_VERSIONS = (
    (3350, "3.5"), (3360, "3.6"), (3390, "3.7"), (3400, "3.8"), (3420, "3.9"), (3430, "3.10"), (3450, "3.11"),
    (3500, "3.12"), (3550, "3.13"), (3600, "3.14"), (3650, "3.15"), (3700, "≥ 3.16"),
)


@dataclass
class Listing:
    """Text of a listing with what the header says and what deserves a warning."""

    text: str
    facts: list[tuple[str, str]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


class _OutputFull(Exception):
    pass


class _BoundedOutput(io.StringIO):
    """Collects printed text and stops the producer at the limit."""

    def __init__(self, ctx: Optional[JobContext]) -> None:
        super().__init__()
        self._ctx = ctx
        self._left = MAX_OUTPUT_CHARS
        self._writes = 0

    def write(self, text: str) -> int:
        self._writes += 1
        if self._ctx is not None and self._writes % 2000 == 0:
            self._ctx.check()
        self._left -= len(text)
        if self._left < 0:
            raise _OutputFull
        return super().write(text if len(text) <= 2000 else text[:2000] + "…")


# -- .pyc ------------------------------------------------------------------


class StubCode:
    """Carries the fields of a code object that :mod:`dis` reads."""

    # dis lists the attributes of anything with a ``__dict__`` instead of its code.
    __slots__ = ("co_code", "co_consts", "co_names", "co_name", "co_qualname", "co_filename", "co_firstlineno",
                 "co_exceptiontable", "_linetable", "_variables")

    def __init__(self, fields: dict[str, Any]) -> None:
        self.co_code: bytes = fields["code"]
        self.co_consts: tuple[Any, ...] = fields["consts"]
        self.co_names: tuple[str, ...] = fields["names"]
        self.co_name = str(fields["name"])
        self.co_qualname = str(fields["qualname"])
        self.co_filename = str(fields["filename"])
        self.co_firstlineno: int = fields["firstlineno"]
        self.co_exceptiontable: bytes = fields["exceptiontable"]
        self._linetable: bytes = fields["linetable"]
        self._variables: tuple[str, ...] = fields["localsplusnames"]

    def _varname_from_oparg(self, number: int) -> str:
        return self._variables[number] if number < len(self._variables) else f"<{number}>"

    def co_positions(self) -> Iterator[tuple[()]]:
        return iter(())

    def co_lines(self) -> Iterator[tuple[int, int, Optional[int]]]:
        """Decode the location table (``Objects/locations.md`` in CPython)."""
        table, position, offset, line = self._linetable, 0, 0, self.co_firstlineno
        while position < len(table):
            first = table[position]
            position += 1
            length, kind = ((first & 7) + 1) * 2, (first >> 3) & 15
            shown: Optional[int] = None
            if kind != 15:
                if kind in (13, 14):
                    raw, shift = 0, 0
                    while position < len(table):
                        part = table[position]
                        position += 1
                        raw |= (part & 63) << shift
                        shift += 6
                        if not part & 64:
                            break
                    line += -(raw >> 1) if raw & 1 else raw >> 1
                elif kind >= 10:
                    line += kind - 10
                shown = line
            while position < len(table) and not table[position] & 128:
                position += 1  # the remaining bytes hold columns
            yield offset, offset + length, shown
            offset += length

    def __repr__(self) -> str:
        return f"<code {self.co_qualname}, line {self.co_firstlineno}>"


class _Marshal:
    """Reader for the marshal format of Python 3.11 and later."""

    _CODE_LONGS = ("argcount", "posonlyargcount", "kwonlyargcount", "stacksize", "flags")
    _CODE_OBJECTS = ("code", "consts", "names", "localsplusnames", "localspluskinds", "filename", "name", "qualname")

    def __init__(self, data: bytes) -> None:
        self._data = data
        self._position = 0
        self._references: list[Any] = []

    def _take(self, count: int) -> bytes:
        end = self._position + count
        if count < 0 or end > len(self._data):
            raise ValueError("unexpected end of data")
        chunk = self._data[self._position:end]
        self._position = end
        return chunk

    def _long(self) -> int:
        return int.from_bytes(self._take(4), "little", signed=True)

    def _count(self) -> int:
        count = self._long()
        if not 0 <= count <= len(self._data):
            raise ValueError("implausible length")
        return count

    def read(self, depth: int = 0) -> Any:
        if depth > MAX_DEPTH:
            raise ValueError("nested too deeply")
        token = self._take(1)[0]
        slot = -1
        if token & 0x80:
            slot = len(self._references)
            self._references.append(None)
        value = self._value(chr(token & 0x7F), depth)
        if slot >= 0:
            self._references[slot] = value
        return value

    def _value(self, kind: str, depth: int) -> Any:
        constants = {"N": None, "F": False, "T": True, ".": ..., "S": StopIteration, "0": None}
        if kind in constants:
            return constants[kind]
        if kind == "i":
            return self._long()
        if kind == "l":
            digits = self._long()
            raw = self._take(abs(digits) * 2)
            number = sum(part << (15 * n) for n, (part,) in enumerate(struct.iter_unpack("<H", raw[:2000])))
            return -number if digits < 0 else number
        if kind == "g":
            return struct.unpack("<d", self._take(8))[0]
        if kind == "y":
            return complex(*struct.unpack("<2d", self._take(16)))
        if kind == "s":
            return self._take(self._count())
        if kind in "tu":
            return self._take(self._count()).decode("utf-8", "surrogatepass")
        if kind in "aA":
            return self._take(self._count()).decode("latin-1")
        if kind in "zZ":
            return self._take(self._take(1)[0]).decode("latin-1")
        if kind == "r":
            number = self._long()
            if not 0 <= number < len(self._references):
                raise ValueError("invalid reference")
            return self._references[number]
        if kind in "()[<>":
            count = self._take(1)[0] if kind == ")" else self._count()
            items = [self.read(depth + 1) for _ in range(count)]
            if kind in "<>":  # members may be unhashable in a damaged file
                return _ConstantSet(items)
            return items if kind == "[" else tuple(items)
        if kind == ":":
            return slice(*(self.read(depth + 1) for _ in range(3)))
        if kind == "c":
            return self._code(depth)
        raise ValueError(f"unknown marshal type {kind!r}")

    def _code(self, depth: int) -> StubCode:
        fields: dict[str, Any] = {name: self._long() for name in self._CODE_LONGS}
        for name in self._CODE_OBJECTS:
            fields[name] = self.read(depth + 1)
        fields["firstlineno"] = self._long()
        fields["linetable"] = self.read(depth + 1)
        fields["exceptiontable"] = self.read(depth + 1)
        if not (all(isinstance(fields[name], bytes) for name in ("code", "linetable", "exceptiontable"))
                and all(isinstance(fields[name], tuple) for name in ("consts", "names", "localsplusnames"))):
            raise ValueError("invalid code object")
        return StubCode(fields)


class _ConstantSet(tuple):
    def __repr__(self) -> str:
        return f"frozenset({{{', '.join(map(repr, self))}}})"


def _python_version(magic: int) -> str:
    version = "< 3.5"
    for first, name in _MAGIC_VERSIONS:
        if magic >= first:
            version = name
    return version


def read_pyc(data: bytes, ctx: Optional[JobContext] = None) -> Listing:
    """Header and disassembly of a ``.pyc`` file."""
    if len(data) < 16 or data[2:4] != b"\r\n":
        raise ViewerFileError(tr("This is not a compiled Python file."))
    magic = int.from_bytes(data[:2], "little")
    flags, second, third = struct.unpack("<III", data[4:16])
    listing = Listing("", [(tr("Python version"), f"{_python_version(magic)} ({magic})")])
    if flags & 1:
        listing.facts.append((tr("Source hash"), data[8:16].hex()))
    else:
        moment = dt.datetime.fromtimestamp(second, dt.timezone.utc)
        listing.facts += [(tr("Source modified"), moment.strftime("%Y-%m-%d %H:%M:%S UTC")),
                          (tr("Source size"), f"{third:,} B")]
    if data[:4] != importlib.util.MAGIC_NUMBER:
        running = _python_version(int.from_bytes(importlib.util.MAGIC_NUMBER[:2], "little"))
        listing.notes.append(safe_tr(
            "Compiled for Python %s. Only files for Python %s can be disassembled.", _python_version(magic), running))
        return listing
    output = _BoundedOutput(ctx)
    try:
        code = _Marshal(data[16:]).read()
        if not isinstance(code, StubCode):
            raise ValueError("no code object")
        listing.facts.append((tr("Source file"), code.co_filename))
        dis.dis(code, file=output)
    except _OutputFull:
        listing.notes.append(tr("The listing is too long and was cut."))
    except (ValueError, IndexError, KeyError, TypeError, AttributeError, struct.error, RecursionError) as exc:
        listing.notes.append(safe_tr("This file is damaged: %s", str(exc)))
    listing.text = output.getvalue()
    return listing


# -- pickle ----------------------------------------------------------------


class _Clipped(bytes):
    """The start of a long argument that still reports the full length to pickletools."""

    full_length = 0

    def __len__(self) -> int:
        return self.full_length

    def __repr__(self) -> str:
        return f"{bytes(memoryview(self))[:64]!r}… ({self.full_length:,} bytes)"


class _PickleStream:
    """File access for pickletools that seeks over long arguments instead of reading them."""

    def __init__(self, stream: IO[bytes], size: int) -> None:
        self._stream = stream
        self._size = size

    def tell(self) -> int:
        return self._stream.tell()

    def read(self, count: int) -> bytes:
        if count <= MAX_ARGUMENT_BYTES:
            return self._stream.read(count)
        end = self._stream.tell() + count
        if end > self._size:
            raise ValueError("argument runs past the end of the file")
        head = self._stream.read(256)
        while head and head[-1] & 0xC0 == 0x80:  # keep whole UTF-8 characters
            head = head[:-1]
        if head and head[-1] >= 0xC0:
            head = head[:-1]
        self._stream.seek(end)
        clipped = _Clipped(head + "…".encode())
        clipped.full_length = count
        return clipped

    def readline(self) -> bytes:
        line = self._stream.readline(MAX_ARGUMENT_BYTES)
        if line.endswith(b"\n") or len(line) < MAX_ARGUMENT_BYTES:
            return line
        while True:
            rest = self._stream.readline(65536)
            if not rest or rest.endswith(b"\n"):
                return line + b"\n"


def read_pickle(stream: IO[bytes], size: int, ctx: Optional[JobContext] = None) -> Listing:
    """Opcode listing of every pickle in *stream*, and the names it would import."""
    listing = Listing("")
    source = _PickleStream(stream, size)
    output = _BoundedOutput(ctx)
    count = 0
    try:
        while stream.tell() < size:
            if count:
                output.write("\n")
            pickletools.dis(source, out=output)  # type: ignore[arg-type]
            count += 1
    except _OutputFull:
        listing.notes.append(tr("The listing is too long and was cut."))
    except (JobCancelled, MemoryError, OSError):
        raise
    except Exception as exc:  # pickletools raises many types for damaged data
        listing.notes.append(safe_tr("This file is damaged: %s", str(exc)))
    listing.text = output.getvalue()
    stream.seek(0)
    protocol, imports = _scan_pickle(source, size, ctx)
    listing.facts = [(tr("Pickle protocol"), str(protocol)), (tr("Pickles in this file"), str(count) if count > 1 else ""),
                     (tr("Imports"), "\n".join(imports))]
    return listing


def _scan_pickle(source: _PickleStream, size: int, ctx: Optional[JobContext]) -> tuple[int, list[str]]:
    """Protocol and imported names; names computed at run time cannot be known."""
    protocol, opcodes = 0, 0
    imports: dict[str, None] = {}
    strings: list[str] = []
    memo: dict[int, str] = {}
    try:
        while source.tell() < size and opcodes < MAX_SCANNED_OPCODES:
            for opcode, argument, _position in pickletools.genops(source):  # type: ignore[arg-type]
                opcodes += 1
                if opcodes >= MAX_SCANNED_OPCODES:
                    break
                if ctx is not None and opcodes % 5000 == 0:
                    ctx.check()
                name = opcode.name
                protocol = max(protocol, argument if name == "PROTO" else opcode.proto)
                if name in ("GLOBAL", "INST"):
                    imports[str(argument).replace(" ", ".")] = None
                elif name == "STACK_GLOBAL":
                    imports[".".join(strings[-2:]) or "?"] = None
                elif isinstance(argument, str):
                    strings = [*strings[-3:], argument]
                elif name == "MEMOIZE" and strings:
                    memo[len(memo)] = strings[-1]
                elif name in ("BINPUT", "LONG_BINPUT") and strings:
                    memo[argument] = strings[-1]
                elif name in ("BINGET", "LONG_BINGET") and argument in memo:
                    strings = [*strings[-3:], memo[argument]]
    except (ValueError, UnicodeDecodeError, OverflowError):
        pass  # the listing already reports the damage
    return protocol, list(imports)[:200]
