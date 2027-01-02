"""Headers, symbols and the code signature of Mach-O files (macOS, iOS). Qt-free."""
from __future__ import annotations

import plistlib
import uuid
from struct import unpack_from
from typing import BinaryIO, Callable

from .executable_info import (
    DamagedFileError,
    ExecutableInfo,
    Section,
    Symbol,
    Window,
    permissions,
    signer_facts,
    text_at,
)

MACHO_MAGICS = {
    b"\xfe\xed\xfa\xce": (">", False), b"\xfe\xed\xfa\xcf": (">", True),
    b"\xce\xfa\xed\xfe": ("<", False), b"\xcf\xfa\xed\xfe": ("<", True),
}
FAT_MAGICS = {b"\xca\xfe\xba\xbe": False, b"\xca\xfe\xba\xbf": True}
#: Java classes start like universal files; theirs goes on with a version above this number.
MAX_ARCHITECTURES = 42
_MAX_COMMANDS = 64 * 1024 * 1024

_CPUS = {7: "x86", 0x01000007: "x86-64", 12: "ARM", 0x0100000C: "ARM64", 0x0200000C: "ARM64_32", 18: "PowerPC",
         0x01000012: "PowerPC 64"}
_KINDS = {1: "object", 2: "executable", 5: "executable", 6: "library", 7: "executable", 8: "module", 9: "library",
          10: "module", 11: "module"}
_PLATFORMS = {1: "macOS", 2: "iOS", 3: "tvOS", 4: "watchOS", 5: "bridgeOS", 6: "Mac Catalyst", 7: "iOS Simulator",
              8: "tvOS Simulator", 9: "watchOS Simulator", 10: "DriverKit", 11: "visionOS", 12: "visionOS Simulator"}
_VERSION_COMMANDS = {0x24: "macOS", 0x25: "iOS", 0x2F: "tvOS", 0x30: "watchOS"}
_SEGMENT, _SYMBOLS, _THREAD, _SEGMENT_64, _UUID, _SIGNATURE = 0x1, 0x2, 0x5, 0x19, 0x1B, 0x1D
_ID_DYLIB, _LOAD_DYLINKER, _BUILD_VERSION, _RPATH, _MAIN = 0xD, 0xE, 0x32, 0x8000001C, 0x80000028
_LOAD_DYLIBS = frozenset({0xC, 0x80000018, 0x8000001F, 0x20, 0x80000023})
_ENCRYPTION = frozenset({0x21, 0x2C})


def _version(value: int) -> str:
    patch = value & 0xFF
    return f"{value >> 16}.{value >> 8 & 0xFF}" + (f".{patch}" if patch else "")


class MachOReader:
    """Fills an :class:`ExecutableInfo`, the symbols separately because there may be many."""

    def __init__(self, window: Window, info: ExecutableInfo) -> None:
        self.window = window
        self.info = info
        window.order, self.wide = MACHO_MAGICS[window.read(0, 4)]
        info.format = f"Mach-O {64 if self.wide else 32}-bit"
        info.byte_order = "Little Endian" if window.order == "<" else "Big Endian"
        self._symbols: tuple[int, int, int, int] = (0, 0, 0, 0)
        self._signature: tuple[int, int] = (0, 0)
        self._text_address = 0

    def read_headers(self) -> None:
        window, info = self.window, self.info
        cpu, subtype, kind, count, size, flags = window.unpack("IIIIII", 4)
        info.architecture = _CPUS.get(cpu, f"0x{cpu:x}")
        if cpu == 0x0100000C and subtype & 0xFF == 2:
            info.architecture = "ARM64e"
        info.kind = _KINDS.get(kind, "other")
        if size > _MAX_COMMANDS:
            raise DamagedFileError("damaged load commands")
        start = 32 if self.wide else 28
        commands = window.read(start, size)
        position = 0
        entry_offset = None
        for _number in range(count):
            if position + 8 > len(commands):
                raise DamagedFileError("damaged load commands")
            command, length = unpack_from(window.order + "II", commands, position)
            if length < 8 or position + length > len(commands):
                raise DamagedFileError("damaged load commands")
            body = commands[position:position + length]
            position += length
            if command == _MAIN:
                entry_offset = unpack_from(window.order + "Q", body, 8)[0]
            else:
                self._read_command(command, body)
        if entry_offset is not None:
            info.entry = self._text_address + entry_offset
        if info.kind in ("executable", "library", "module"):
            if info.kind == "executable":
                info.protections.append(("PIE", bool(flags & 0x200000)))
            info.protections.append(("NX", not flags & 0x20000))

    def _read_command(self, command: int, body: bytes) -> None:
        info, order = self.info, self.window.order
        if command in (_SEGMENT, _SEGMENT_64):
            self._read_segment(body, command == _SEGMENT_64)
        elif command in _LOAD_DYLIBS:
            info.libraries.append(text_at(body, unpack_from(order + "I", body, 8)[0]))
        elif command in (_ID_DYLIB, _LOAD_DYLINKER, _RPATH):
            label = {_ID_DYLIB: "Install Name", _LOAD_DYLINKER: "Interpreter", _RPATH: "RPATH"}[command]
            info.facts.append((label, text_at(body, unpack_from(order + "I", body, 8)[0])))
        elif command == _UUID:
            info.facts.append(("UUID", str(uuid.UUID(bytes=body[8:24])).upper()))
        elif command == _BUILD_VERSION:
            platform, minimum, sdk = unpack_from(order + "III", body, 8)
            self._add_system(_PLATFORMS.get(platform, str(platform)), minimum, sdk)
        elif command in _VERSION_COMMANDS:
            self._add_system(_VERSION_COMMANDS[command], *unpack_from(order + "II", body, 8))
        elif command == _SYMBOLS:
            self._symbols = unpack_from(order + "IIII", body, 8)
        elif command == _SIGNATURE:
            self._signature = unpack_from(order + "II", body, 8)
        elif command in _ENCRYPTION and unpack_from(order + "I", body, 16)[0]:
            info.facts.append(("FairPlay", "encrypted"))

    def _add_system(self, name: str, minimum: int, sdk: int) -> None:
        self.info.facts.append(("Minimum OS", f"{name} {_version(minimum)}"))
        if sdk:
            self.info.facts.append(("SDK", _version(sdk)))

    def _read_segment(self, body: bytes, wide: bool) -> None:
        order = self.window.order
        segment = text_at(body[8:24], 0)
        code = order + ("QQQQiiII" if wide else "IIIIiiII")
        address, _memory, offset, size, _maximum, protection, count, _flags = unpack_from(code, body, 24)
        if segment == "__TEXT":
            self._text_address = address
        rights = permissions(protection & 1, protection & 2, protection & 4)
        if not count:
            self.info.sections.append(Section(segment, address, offset, size, rights))
        start, step = (72, 80) if wide else (56, 68)
        for number in range(count):
            at = start + number * step
            if at + step > len(body):
                raise DamagedFileError("damaged section table")
            name, owner = text_at(body[at:at + 16], 0), text_at(body[at + 16:at + 32], 0)
            address, size, offset = unpack_from(order + ("QQI" if wide else "III"), body, at + 32)
            self.info.sections.append(Section(f"{owner},{name}", address, offset, size, rights))

    # -- symbols -----------------------------------------------------------

    def read_symbols(self) -> None:
        if self._signature[1]:  # here, because decoding certificates takes longer than the headers
            self._read_signature(self.window.read(*self._signature))
        offset, count, names_at, names_size = self._symbols
        if not count:
            return
        names = self.window.read(names_at, names_size)
        libraries = [path.rpartition("/")[2] for path in self.info.libraries]
        imports, exports = self.info.imports, self.info.exports
        for number, (name, kind, _section, description, value) in enumerate(
                self.window.records("IBBHQ" if self.wide else "IBBHI", offset, count)):
            if number % 20_000 == 0:
                self.window.check()
            if kind & 0xE0 or not kind & 1 or kind & 0x10:  # debugging, local or private
                continue
            text = text_at(names, name)
            if kind & 0x0E == 0 and not value:
                ordinal = description >> 8
                imports.append(Symbol(text, libraries[ordinal - 1] if 0 < ordinal <= len(libraries) else ""))
            else:
                exports.append(Symbol(text, value))
        if self.info.protections:
            guarded = any(symbol.name == "___stack_chk_fail" for symbol in imports)
            self.info.protections.append(("Stack Canary", guarded))

    # -- code signature ----------------------------------------------------

    def _read_signature(self, data: bytes) -> None:
        """What the signature says; whether it is valid is not checked."""
        if len(data) < 12 or unpack_from(">I", data)[0] != 0xFADE0CC0:
            return
        facts = self.info.signature
        count = unpack_from(">I", data, 8)[0]
        signer: list[tuple[str, str]] = []
        for number in range(min(count, 64)):
            if 20 + number * 8 > len(data):
                return
            slot, offset = unpack_from(">II", data, 12 + number * 8)
            if offset + 8 > len(data):
                continue
            magic, size = unpack_from(">II", data, offset)
            blob = data[offset:offset + size]
            if magic == 0xFADE0C02 and slot == 0 and len(blob) >= 44:
                flags, _hashes, identifier = unpack_from(">III", blob, 12)
                facts.append(("Identifier", text_at(blob, identifier)))
                if unpack_from(">I", blob, 8)[0] >= 0x20200 and len(blob) >= 52:
                    team = unpack_from(">I", blob, 48)[0]
                    facts.append(("Team ID", text_at(blob, team) if team else ""))
                if flags & 2:
                    facts.append(("Signer", "ad hoc"))
                self.info.protections.append(("Hardened Runtime", bool(flags & 0x10000)))
            elif magic == 0xFADE0B01 and size > 8:
                signer = signer_facts(blob[8:])
            elif magic == 0xFADE7171:
                facts.append(("Entitlements", _entitlements(blob[8:])))
        facts += signer


def _entitlements(data: bytes) -> str:
    try:
        values = plistlib.loads(data)
    except Exception:  # expat and plistlib raise several unrelated errors for damaged lists
        return ""
    if not isinstance(values, dict):
        return ""
    return "\n".join(name if value is True else f"{name} = {value}" for name, value in values.items())


def architectures(stream: BinaryIO, size: int, check: Callable[[], None]) -> list[Window]:
    """The programs of a universal file."""
    whole = Window(stream, size, order=">", check=check)
    wide = FAT_MAGICS[whole.read(0, 4)]
    count = whole.unpack("I", 4)[0]
    if not 0 < count <= MAX_ARCHITECTURES:
        raise DamagedFileError("damaged universal file")
    windows = []
    for fields in whole.records("IIQQII" if wide else "IIIII", 8, count):
        offset, length = fields[2], fields[3]
        if offset + length > size:
            raise DamagedFileError(f"no data at 0x{offset:x}")
        windows.append(Window(stream, length, offset, check=check))
    return windows
