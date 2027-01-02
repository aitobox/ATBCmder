"""Builds small program files for tests. None of them can run."""
from __future__ import annotations

import plistlib
import struct
from typing import Sequence


def _pad(data: bytes, size: int) -> bytes:
    return data + b"\0" * (-len(data) % size)


class _Strings:
    def __init__(self) -> None:
        self.data = b"\0"

    def add(self, text: str) -> int:
        self.data += text.encode() + b"\0"
        return len(self.data) - len(text.encode()) - 1


def elf(*, wide: bool = True, order: str = "<", sections: bool = True, imports: Sequence[str] = ("puts",),
        exports: Sequence[str] = ("run", "stop")) -> bytes:
    """A position-independent program that needs ``libc.so.6``."""
    names, labels = _Strings(), _Strings()
    library, soname, version = names.add("libc.so.6"), names.add("demo"), names.add("GLIBC_2.34")
    header_size, program_size = (64, 56) if wide else (52, 32)
    address_code, symbol_size = ("Q", 24) if wide else ("I", 16)

    def symbol(name: str, section: int, value: int, binding: int = 1, kind: int = 2, other: int = 0) -> bytes:
        place = names.add(name) if name else 0
        info = binding << 4 | kind
        return (struct.pack(order + "IBBHQQ", place, info, other, section, value, 8) if wide
                else struct.pack(order + "IIIBBH", place, value, 8, info, other, section))

    symbols = symbol("", 0, 0, 0, 0)
    symbols += b"".join(symbol(name, 0, 0) for name in imports)
    symbols += b"".join(symbol(name, 1, 0x1000 + number * 16) for number, name in enumerate(exports))
    symbols += symbol("local", 1, 1, 0) + symbol("hidden", 1, 1, other=2)
    interpreter, note = b"/lib/ld.so\0", struct.pack(order + "III", 4, 4, 3) + b"GNU\0\xde\xad\xbe\xef"
    need = struct.pack(order + "HHIII", 1, 1, library, 16, 0) + struct.pack(order + "IHHII", 0, 0, 2, version, 0)
    versions = struct.pack(order + "H", 0) + struct.pack(order + "H", 2) * len(imports)
    versions += struct.pack(order + "H", 1) * (len(symbols) // symbol_size - 1 - len(imports))

    start = header_size + 6 * program_size
    parts: dict[str, tuple[int, bytes]] = {}
    body = b""
    for name, data in ((".interp", interpreter), (".note", note), (".dynsym", symbols), (".dynstr", names.data),
                       (".gnu.version_r", need), (".gnu.version", versions)):
        body = _pad(body, 8)
        parts[name] = (start + len(body), data)
        body += data
    body = _pad(body, 8)
    at = {name: place for name, (place, _data) in parts.items()}
    dynamic_tags = [(1, library), (14, soname), (5, at[".dynstr"]), (6, at[".dynsym"]), (10, len(names.data)),
                    (24, 0), (0x6FFFFFFB, 0x08000001), (0, 0)]
    dynamic = b"".join(struct.pack(order + address_code * 2, *pair) for pair in dynamic_tags)
    parts[".dynamic"] = (start + len(body), dynamic)
    body += dynamic
    total = start + len(body)

    def program(kind: int, flags: int, offset: int, size: int) -> bytes:
        if wide:
            return struct.pack(order + "IIQQQQQQ", kind, flags, offset, offset, offset, size, size, 8)
        return struct.pack(order + "IIIIIIII", kind, offset, offset, offset, size, size, flags, 8)

    programs = program(1, 5, 0, total)
    for kind, name in ((2, ".dynamic"), (3, ".interp"), (4, ".note")):
        programs += program(kind, 4, parts[name][0], len(parts[name][1]))
    programs += program(0x6474E551, 6, 0, 0) + program(0x6474E552, 4, 0, 0)

    table, count = b"", 0
    if sections:
        order_of = [".text", ".interp", ".note", ".dynsym", ".dynstr", ".gnu.version_r", ".gnu.version", ".dynamic"]
        kinds = {".text": 1, ".interp": 1, ".note": 7, ".dynsym": 11, ".dynstr": 3, ".gnu.version_r": 0x6FFFFFFE,
                 ".gnu.version": 0x6FFFFFFF, ".dynamic": 6}
        parts[".text"] = (0x1000, b"")
        code = order + ("IIQQQQIIQQ" if wide else "IIIIIIIIII")
        table = struct.pack(code, *[0] * 10)
        for name in order_of:
            place, data = parts[name]
            table += struct.pack(code, labels.add(name), kinds[name], 6 if name == ".text" else 2, place, place,
                                 len(data), 5 if name == ".dynsym" else 0, 0, 8, 0)
        label = labels.add(".shstrtab")
        table += struct.pack(code, label, 3, 0, 0, total, len(labels.data), 0, 0, 1, 0)
        body += _pad(labels.data, 8)
        count = len(order_of) + 2
    identity = b"\x7fELF" + bytes([2 if wide else 1, 2 if order == ">" else 1, 1, 0]) + b"\0" * 8
    header = identity + struct.pack(
        order + ("HHIQQQIHHHHHH" if wide else "HHIIIIIHHHHHH"), 3, 62 if wide else 40, 1, 0x1000, header_size,
        start + len(body) if sections else 0, 0, header_size, program_size, 6, 64 if wide else 40, count,
        max(count - 1, 0))
    return header + programs + body + table


def macho(*, cpu: int = 0x0100000C, imports: Sequence[str] = ("_puts",), exports: Sequence[str] = ("_main",),
          entitlements: dict[str, object] | None = None) -> bytes:
    """A signed 64-bit program."""
    def command(kind: int, data: bytes) -> bytes:
        data = _pad(data, 8)
        return struct.pack("<II", kind, len(data) + 8) + data

    names = _Strings()
    symbols = b"".join(struct.pack("<IBBHQ", names.add(name), 1, 0, 1 << 8, 0) for name in imports)
    symbols += b"".join(
        struct.pack("<IBBHQ", names.add(name), 0xF, 1, 0, 0x100001000 + number) for number, name in enumerate(exports))
    symbols += struct.pack("<IBBHQ", names.add("_static"), 0xE, 1, 0, 1)
    identifier, team = b"org.example.demo\0", b"TEAM123456\0"
    directory = struct.pack(">IIIIII", 0xFADE0C02, 88 + len(identifier + team), 0x20400, 0x10000, 0, 88)
    directory = (directory + b"\0" * 24 + struct.pack(">I", 88 + len(identifier))).ljust(88, b"\0") + identifier + team
    rights = plistlib.dumps(entitlements or {"com.apple.security.app-sandbox": True})
    rights = struct.pack(">II", 0xFADE7171, len(rights) + 8) + rights
    signature = struct.pack(">IIIIIII", 0xFADE0CC0, 28 + len(directory + rights), 2, 0, 28, 5, 28 + len(directory))
    signature += directory + rights

    def commands(data_at: int) -> tuple[bytes, int]:
        section = struct.pack("<16s16sQQIIIIIIII", b"__text", b"__TEXT", 0x100001000, 64, 0x1000, 0, 0, 0, 0, 0, 0, 0)
        found = [
            command(0x19, struct.pack("<16sQQQQiiII", b"__TEXT", 0x100000000, 0x4000, 0, 0x4000, 5, 5, 1, 0) + section),
            command(0xC, struct.pack("<IIII", 24, 0, 0, 0) + b"/usr/lib/libSystem.B.dylib\0"),
            command(0x8000001C, struct.pack("<I", 12) + b"@loader_path/../lib\0"),
            command(0x1B, bytes(range(16))),
            command(0x32, struct.pack("<IIII", 1, 0x000C0000, 0x000E0201, 0)),
            command(0x80000028, struct.pack("<QQ", 0x1000, 0)),
            command(0x2, struct.pack("<IIII", data_at, len(symbols) // 16, data_at + len(symbols), len(names.data))),
            command(0x1D, struct.pack("<II", data_at + len(symbols + names.data), len(signature))),
        ]
        return b"".join(found), len(found)

    size = len(commands(0)[0])
    body, count = commands(32 + size)
    header = b"\xcf\xfa\xed\xfe" + struct.pack("<IIIIIII", cpu, 0, 2, count, size, 0x200000, 0)
    return header + body + symbols + names.data + signature


def universal(*programs: tuple[int, bytes]) -> bytes:
    """A file with several Mach-O programs, each given with its processor number."""
    offset = 4096
    table, body = b"", b""
    for cpu, data in programs:
        table += struct.pack(">IIIII", cpu, 0, offset + len(body), len(data), 12)
        body += _pad(data, 4096)
    return (b"\xca\xfe\xba\xbe" + struct.pack(">I", len(programs)) + table).ljust(offset, b"\0") + body


def _version_block(name: str, value: bytes, children: bytes = b"", *, text: bool = False) -> bytes:
    head = _pad(b"\0" * 6 + name.encode("utf-16-le") + b"\0\0", 4)
    body = _pad(head + value, 4) + children
    return struct.pack("<HHH", len(body), len(value) // (2 if text else 1), int(text)) + body[6:]


def pe(*, wide: bool = True, imports: Sequence[str] = ("ExitProcess",), exports: Sequence[str] = ("Run",)) -> bytes:
    """A library with imports by name and by number, exports and a version resource."""
    base, size = 0x1000, 8 if wide else 4
    code = "<Q" if wide else "<I"
    body = b"\0" * 40

    def add(data: bytes) -> int:
        nonlocal body
        body = _pad(body, 16)
        body += data
        return base + len(body) - len(data)

    entries = [add(b"\0\0" + name.encode() + b"\0") for name in imports] + [(1 << (63 if wide else 31)) | 42]
    thunks = add(b"".join(struct.pack(code, entry) for entry in [*entries, 0]))
    library = add(b"KERNEL32.dll\0")
    descriptors = add(struct.pack("<IIIII", thunks, 0, 0, library, thunks) + b"\0" * 20)

    labels = b"\0".join(name.encode() for name in [*exports, "ntdll.Other"]) + b"\0"
    count = len(exports)
    export_at = add(b"\0" * (40 + count * 10 + 4 + len(labels)))
    functions, places, numbers = export_at + 40, export_at + 44 + count * 4, export_at + 44 + count * 8
    text_at = numbers + count * 2
    offsets, position = [], text_at
    for name in [*exports, "ntdll.Other"]:
        offsets.append(position)
        position += len(name) + 1
    table = struct.pack("<IIHHIIIIIII", 0, 0, 0, 0, 0, 1, count + 1, count, functions, places, numbers)
    table += b"".join(struct.pack("<I", 0x1500 + number) for number in range(count)) + struct.pack("<I", offsets[-1])
    table += b"".join(struct.pack("<I", place) for place in offsets[:-1])
    table += b"".join(struct.pack("<H", number) for number in range(count)) + labels
    body = body[:export_at - base] + table
    export_size = len(table)

    strings = _version_block("ProductName", "Demo\0".encode("utf-16-le"), text=True)
    strings += _version_block("FileVersion", "1.2.3\0".encode("utf-16-le"), text=True)
    version = _version_block("VS_VERSION_INFO", b"\0" * 52, _version_block(
        "StringFileInfo", b"", _version_block("040904B0", b"", strings)))
    version_at = add(version)
    levels = b"".join(struct.pack("<IIHHHHII", 0, 0, 0, 0, 0, 1, name, target) for name, target in (
        (16, 0x80000000 | 24), (1, 0x80000000 | 48), (1033, 72)))
    resources = add(levels + struct.pack("<IIII", version_at, len(version), 0, 0))

    directories = [(0, 0)] * 16
    directories[0], directories[1], directories[2] = (export_at, export_size), (descriptors, 40), (resources, 88)
    optional = struct.pack("<HBBIIIII", 0x20B if wide else 0x10B, 1, 0, 0, 0, 0, 0x1234, base)
    optional += struct.pack("<Q", 0x180000000) if wide else struct.pack("<II", 0, 0x10000000)
    optional = optional.ljust(68, b"\0") + struct.pack("<HH", 3, 0x140)
    optional = optional.ljust((112 if wide else 96) - 4, b"\0") + struct.pack("<I", 16)
    optional += b"".join(struct.pack("<II", *entry) for entry in directories)
    header = b"MZ".ljust(60, b"\0") + struct.pack("<I", 64) + b"PE\0\0"
    header += struct.pack("<HHIIIHH", 0x8664 if wide else 0x14C, 1, 1_700_000_000, 0, 0, len(optional), 0x2022)
    header += optional
    header += struct.pack("<8sIIIIIIHHI", b".rdata", len(body), base, len(body), 512, 0, 0, 0, 0, 0x40000040)
    assert size and len(header) <= 512
    return header.ljust(512, b"\0") + body


def _leb(value: int) -> bytes:
    out = b""
    while True:
        value, low = value >> 7, value & 0x7F
        out += bytes([low | (0x80 if value else 0)])
        if not value:
            return out


def wasm(*, exports: Sequence[str] = ("run",)) -> bytes:
    """A module with one import of every kind."""
    def text(value: str) -> bytes:
        return _leb(len(value.encode())) + value.encode()

    def section(kind: int, data: bytes) -> bytes:
        return bytes([kind]) + _leb(len(data)) + data

    imports = [
        text("env") + text("log") + b"\x00\x00", text("env") + text("table") + b"\x01\x70\x01\x01\x80\x02",
        text("env") + text("memory") + b"\x02\x00\x01", text("wasi") + text("base") + b"\x03\x7f\x00",
    ]
    listed = _leb(len(exports)) + b"".join(text(name) + b"\x00\x01" for name in exports)
    return (b"\0asm\x01\0\0\0" + section(1, b"\x01\x60\x00\x00") + section(2, _leb(len(imports)) + b"".join(imports))
            + section(3, b"\x01\x00") + section(5, b"\x01\x00\x02") + section(7, listed)
            + section(0, text("name") + b"xx"))
