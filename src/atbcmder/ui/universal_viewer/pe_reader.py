"""Headers, symbols and version information of PE files (Windows, UEFI). Qt-free."""
from __future__ import annotations

import datetime as dt
from struct import unpack_from
from typing import Any

from .executable_info import (
    MAX_SYMBOLS,
    DamagedFileError,
    ExecutableInfo,
    Section,
    Symbol,
    Window,
    permissions,
    signer_facts,
    text_at,
)

_MACHINES = {0x14C: "x86", 0x8664: "x86-64", 0x1C0: "ARM", 0x1C4: "ARM", 0xAA64: "ARM64", 0x200: "Itanium",
             0x5064: "RISC-V", 0xEBC: "EFI Byte Code", 0xA641: "ARM64EC"}
_SUBSYSTEMS = {1: "Native", 2: "Windows GUI", 3: "Windows Console", 7: "POSIX Console", 9: "Windows CE",
               10: "EFI Application", 11: "EFI Boot Service Driver", 12: "EFI Runtime Driver", 13: "EFI ROM",
               14: "Xbox", 16: "Windows Boot Application"}
_PROTECTIONS = (("ASLR", 0x40), ("High Entropy ASLR", 0x20), ("DEP", 0x100), ("Control Flow Guard", 0x4000))
_EXPORTS, _IMPORTS, _RESOURCES, _CERTIFICATES, _DELAYED, _CLR = 0, 1, 2, 4, 13, 14
_MAX_LIBRARIES = 10_000
_MAX_VERSION_BYTES = 1024 * 1024
#: Structures read at once where their number is only known by a mark at the end.
_CHUNK = 64 * 1024


class PeReader:
    """Fills an :class:`ExecutableInfo`, the symbols separately because there may be many."""

    def __init__(self, window: Window, info: ExecutableInfo) -> None:
        self.window = window
        self.info = info
        info.format, info.byte_order = "DOS MZ", "Little Endian"
        self._start = window.unpack("I", 0x3C)[0]
        self._directories: list[tuple[Any, ...]] = []
        #: address, size in memory, offset, size in the file
        self._ranges: list[tuple[int, int, int, int]] = []
        self._base = 0
        self.wide = False

    def read_headers(self) -> None:
        window, info = self.window, self.info
        magic = window.read(self._start, 4) if 0 < self._start <= window.size - 4 else b""
        if magic != b"PE\0\0":  # a program from before 32-bit Windows
            info.kind, info.architecture = "executable", "x86"
            info.format = {b"NE": "NE 16-bit", b"LE": "LE", b"LX": "LX 32-bit"}.get(magic[:2], "DOS MZ")
            return
        machine, sections, made, _symbols, _count, optional_size, flags = window.unpack("HHIIIHH", self._start + 4)
        info.architecture = _MACHINES.get(machine, f"0x{machine:x}")
        info.kind = "library" if flags & 0x2000 else "executable"
        at = self._start + 24
        self.wide = window.unpack("H", at)[0] == 0x20B
        info.format = "PE32+" if self.wide else "PE32"
        entry = window.unpack("I", at + 16)[0]
        self._base = window.unpack("Q" if self.wide else "I", at + (24 if self.wide else 28))[0]
        info.entry = self._base + entry if entry else None
        subsystem, protections = window.unpack("HH", at + 68)
        info.facts.append(("Subsystem", _SUBSYSTEMS.get(subsystem, str(subsystem))))
        info.protections = [(name, bool(protections & bit)) for name, bit in _PROTECTIONS if self.wide or bit != 0x20]
        table = at + (112 if self.wide else 96)
        count = min(window.unpack("I", table - 4)[0], 16, max(0, (at + optional_size - table) // 8))
        self._directories = window.records("II", table, count)
        for name, memory, address, size, offset, _r, _l, _rn, _ln, rights in window.records(
                "8sIIIIIIHHI", at + optional_size, sections):
            self._ranges.append((address, memory, offset, size))
            info.sections.append(Section(
                name.rstrip(b"\0").decode("utf-8", "backslashreplace"), self._base + address, offset, size,
                permissions(rights & 0x40000000, rights & 0x80000000, rights & 0x20000000)))
        if self._directory(_CLR)[0]:
            info.facts.append((".NET", "IL"))
        elif made and not self._is_hash(made):
            info.facts.append(("Linked", dt.datetime.fromtimestamp(made, dt.timezone.utc).isoformat(" ", "seconds")))
        self._read_version()

    def _directory(self, number: int) -> tuple[int, int]:
        return self._directories[number] if number < len(self._directories) else (0, 0)

    @staticmethod
    def _is_hash(made: int) -> bool:
        """Reproducible builds store a hash in place of the time."""
        return not 600_000_000 < made < dt.datetime.now().timestamp() + 86400

    def _offset(self, address: int) -> tuple[int, int]:
        """Place in the file of *address*, and how many bytes follow there."""
        for start, memory, offset, size in self._ranges:
            if start <= address < start + max(memory, size) and address - start < size:
                return offset + address - start, size - (address - start)
        raise DamagedFileError(f"no data for address 0x{address:x}")

    def _bytes(self, address: int, limit: int) -> bytes:
        offset, left = self._offset(address)
        return self.window.read(offset, max(0, min(limit, left, self.window.size - offset)))

    def _text(self, address: int) -> str:
        return text_at(self._bytes(address, 4096), 0)

    # -- symbols -----------------------------------------------------------

    def read_symbols(self) -> None:
        self._read_imports(_IMPORTS, "IIIII", name_field=3, table_fields=(0, 4))
        self._read_imports(_DELAYED, "IIIIIIII", name_field=1, table_fields=(4,))
        self._read_exports()
        self._read_certificates()

    def _read_imports(self, directory: int, code: str, *, name_field: int, table_fields: tuple[int, ...]) -> None:
        address = self._directory(directory)[0]
        if not address:
            return
        for number in range(_MAX_LIBRARIES):
            self.window.check()
            fields = unpack_from("<" + code, self._bytes(address + number * len(code) * 4, len(code) * 4).ljust(32, b"\0"))
            if not fields[name_field]:
                return
            library = self._text(fields[name_field])
            self.info.libraries.append(library)
            table = next((fields[place] for place in table_fields if fields[place]), 0)
            if table:
                self._read_names(table, library)

    def _read_names(self, table: int, library: str) -> None:
        size, by_number = (8, 1 << 63) if self.wide else (4, 1 << 31)
        code = "<Q" if self.wide else "<I"
        imports = self.info.imports
        while len(imports) < MAX_SYMBOLS:
            data = self._bytes(table, _CHUNK)
            for position in range(0, len(data) - size + 1, size):
                value = unpack_from(code, data, position)[0]
                if not value:
                    return
                name = f"#{value & 0xFFFF}" if value & by_number else self._text((value & 0x7FFFFFFF) + 2)
                imports.append(Symbol(name, library))
            if len(data) < _CHUNK:
                return
            table += _CHUNK

    def _read_exports(self) -> None:
        address, size = self._directory(_EXPORTS)
        if not address:
            return
        fields = unpack_from("<IIHHIIIIIII", self._bytes(address, 40).ljust(40, b"\0"))
        first, functions, names, functions_at, names_at, numbers_at = fields[5:]
        if functions > MAX_SYMBOLS or names > MAX_SYMBOLS:
            raise DamagedFileError("damaged export table")
        addresses = self.window.records("I", self._offset(functions_at)[0], functions) if functions else []
        labels: dict[int, str] = {}
        if names:
            places = self.window.records("I", self._offset(names_at)[0], names)
            numbers = self.window.records("H", self._offset(numbers_at)[0], names)
            # The names nearly always stand inside the directory itself.
            block = self._bytes(address, size)
            for count, ((place,), (number,)) in enumerate(zip(places, numbers, strict=True)):
                if count % 20_000 == 0:
                    self.window.check()
                inside = 0 <= place - address < len(block)
                labels[number] = text_at(block, place - address) if inside else self._text(place)
        for number, (target,) in enumerate(addresses):
            if target:
                # A target inside the directory is a text: the function of another library.
                forwarded = address <= target < address + size
                place = self._text(target) if forwarded else self._base + target
                self.info.exports.append(Symbol(labels.get(number, f"#{first + number}"), place))

    # -- resources and signature -------------------------------------------

    def _read_version(self) -> None:
        """Product name, version and company from the version resource."""
        root = self._directory(_RESOURCES)[0]
        if not root:
            return
        entry = self._resource(root, 0, 16)
        for _level in range(2):  # the first name, then the first language
            if entry is None or not entry & 0x80000000:
                return
            entry = self._resource(root, entry & 0x7FFFFFFF, None)
        if entry is None or entry & 0x80000000:
            return
        address, size = unpack_from("<II", self._bytes(root + entry, 8).ljust(8, b"\0"))
        data = self._bytes(address, min(size, _MAX_VERSION_BYTES))
        self.info.facts += [(name, value) for name, value in version_strings(data) if value]

    def _resource(self, root: int, offset: int, wanted: int | None) -> int | None:
        head = self._bytes(root + offset, 16)
        if len(head) < 16:
            return None
        named, numbered = unpack_from("<HH", head, 12)
        data = self._bytes(root + offset + 16, (named + numbered) * 8)
        for position in range(0, len(data) - 7, 8):
            name, place = unpack_from("<II", data, position)
            if wanted is None or name == wanted:
                return int(place)
        return None

    def _read_certificates(self) -> None:
        offset, size = self._directory(_CERTIFICATES)  # a place in the file, not an address
        if not offset or size < 8 or offset + size > self.window.size:
            return
        length, _revision, kind = self.window.unpack("IHH", offset)
        if kind == 2 and 8 < length <= size:
            self.info.signature = signer_facts(self.window.read(offset + 8, length - 8)) or [("Signer", "?")]


def version_strings(data: bytes) -> list[tuple[str, str]]:
    """The names and texts in a ``VS_VERSIONINFO`` block, in file order."""
    found: list[tuple[str, str]] = []

    def block(start: int, end: int, depth: int) -> int:
        if start + 6 > end:
            return end
        length, value_length, _kind = unpack_from("<HHH", data, start)
        stop = min(end, start + length)
        if length < 6:
            return end
        name_end = start + 6
        while name_end + 1 < stop and data[name_end:name_end + 2] != b"\0\0":
            name_end += 2
        name = data[start + 6:name_end].decode("utf-16-le", "replace")
        at = name_end + 2 + 3 & ~3
        if depth == 3:
            found.append((name, data[at:min(stop, at + value_length * 2)].decode("utf-16-le", "replace").rstrip("\0")))
            return stop
        if depth == 0:
            at = at + value_length + 3 & ~3
        elif depth == 1 and name != "StringFileInfo":
            return stop
        while at < stop:
            at = block(at, stop, depth + 1) + 3 & ~3
        return stop

    block(0, len(data), 0)
    return found
