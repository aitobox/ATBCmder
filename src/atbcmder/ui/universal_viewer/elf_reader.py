"""Headers and dynamic symbols of ELF files (Linux, BSD, Android, firmware). Qt-free."""
from __future__ import annotations

from struct import unpack_from

from .executable_info import DamagedFileError, ExecutableInfo, Section, Symbol, Window, permissions, text_at

_MACHINES = {
    2: "SPARC", 3: "x86", 4: "m68k", 8: "MIPS", 20: "PowerPC", 21: "PowerPC 64", 22: "S/390", 40: "ARM",
    42: "SuperH", 43: "SPARC V9", 50: "Itanium", 62: "x86-64", 83: "AVR", 94: "Xtensa", 183: "ARM64",
    243: "RISC-V", 247: "eBPF", 258: "LoongArch",
}
_SYSTEMS = {0: "System V", 2: "NetBSD", 3: "Linux", 6: "Solaris", 9: "FreeBSD", 12: "OpenBSD", 97: "ARM", 255: "Standalone"}
_LOAD, _DYNAMIC, _INTERP, _NOTE = 1, 2, 3, 4
_GNU_STACK, _GNU_RELRO = 0x6474E551, 0x6474E552
_SYMTAB, _STRTAB, _NOBITS, _DYNSYM = 2, 3, 8, 11
_VERNEED, _VERSYM = 0x6FFFFFFE, 0x6FFFFFFF
_DT_NEEDED, _DT_STRTAB, _DT_SYMTAB, _DT_STRSZ, _DT_SONAME, _DT_RPATH = 1, 5, 6, 10, 14, 15
_DT_BIND_NOW, _DT_RUNPATH, _DT_FLAGS, _DT_FLAGS_1 = 24, 29, 30, 0x6FFFFFFB


class ElfReader:
    """Fills an :class:`ExecutableInfo`, the symbols separately because there may be many."""

    def __init__(self, window: Window, info: ExecutableInfo) -> None:
        self.window = window
        self.info = info
        #: type, flags, offset, address, size in the file
        self.segments: list[tuple[int, int, int, int, int]] = []
        #: name, type, flags, address, offset, size, link, entry size
        self.sections: list[tuple[str, int, int, int, int, int, int, int]] = []
        self.dynamic: list[tuple[int, int]] = []
        self.strings = b""
        ident = window.read(0, 16)
        self.wide = ident[4] == 2
        window.order = ">" if ident[5] == 2 else "<"
        info.format = f"ELF {64 if self.wide else 32}-bit"
        info.byte_order = "Big Endian" if ident[5] == 2 else "Little Endian"
        info.facts.append(("ABI", _SYSTEMS.get(ident[7], str(ident[7]))))

    def read_headers(self) -> None:
        window, info = self.window, self.info
        code = "HHIQQQIHHHHHH" if self.wide else "HHIIIIIHHHHHH"
        (kind, machine, _version, entry, program_at, sections_at, _flags, _size, program_size, programs,
         section_size, sections, names) = window.unpack(code, 16)
        info.architecture = _MACHINES.get(machine, f"0x{machine:x}")
        info.kind = {1: "object", 2: "executable", 3: "library"}.get(kind, "other")
        info.entry = entry or None
        if programs:
            code = "IIQQQQQQ" if self.wide else "IIIIIIII"
            for fields in window.records(code, program_at, programs, program_size):
                if self.wide:
                    kind_, flags, offset, address, _physical, in_file, _memory, _align = fields
                else:
                    kind_, offset, address, _physical, in_file, _memory, flags, _align = fields
                self.segments.append((kind_, flags, offset, address, in_file))
        self._read_sections(sections_at, section_size, sections, names)
        self._read_dynamic()
        self._describe()

    def _read_sections(self, offset: int, size: int, count: int, names: int) -> None:
        if not offset:
            return
        code = "IIQQQQIIQQ" if self.wide else "IIIIIIIIII"
        if count == 0 or names == 0xFFFF:  # large numbers stand in the first section
            first = self.window.records(code, offset, 1, size)[0]
            count, names = count or first[5], first[6] if names == 0xFFFF else names
        raw = self.window.records(code, offset, count, size)
        table = self.window.read(raw[names][4], raw[names][5]) if 0 < names < len(raw) else b""
        for name, kind, flags, address, start, length, link, _info, _align, entry_size in raw[1:]:
            label = text_at(table, name)
            self.sections.append((label, kind, flags, address, start, length, link, entry_size))
            self.info.sections.append(Section(
                label, address, start, length, permissions(flags & 2, flags & 1, flags & 4)))

    def _file_offset(self, address: int) -> int:
        for kind, _flags, offset, start, size in self.segments:
            if kind == _LOAD and start <= address < start + size:
                return address - start + offset
        raise DamagedFileError(f"no data for address 0x{address:x}")

    def _read_dynamic(self) -> None:
        place = next(((offset, size) for kind, _flags, offset, _address, size in self.segments if kind == _DYNAMIC), None)
        if place is None:
            return
        code = "QQ" if self.wide else "II"
        for tag, value in self.window.records(code, place[0], place[1] // (16 if self.wide else 8)):
            if tag == 0:
                break
            self.dynamic.append((tag, value))
        values = dict(self.dynamic)
        if _DT_STRTAB in values:
            self.strings = self.window.read(self._file_offset(values[_DT_STRTAB]), values.get(_DT_STRSZ, 0))

    def _describe(self) -> None:
        info, window = self.info, self.window
        values = dict(self.dynamic)
        info.libraries = [text_at(self.strings, value) for tag, value in self.dynamic if tag == _DT_NEEDED]
        interpreter = ""
        for kind, _flags, offset, _address, size in self.segments:
            if kind == _INTERP:
                interpreter = text_at(window.read(offset, min(size, 4096)), 0)
            elif kind == _NOTE:
                self._read_notes(window.read(offset, min(size, 1 << 16)))
        names = {_DT_SONAME: "SONAME", _DT_RPATH: "RPATH", _DT_RUNPATH: "RUNPATH"}
        info.facts += [("Interpreter", interpreter)]
        info.facts += [(names[tag], text_at(self.strings, value)) for tag, value in self.dynamic if tag in names]
        if not any(kind in (_LOAD, _DYNAMIC) for kind, *_rest in self.segments):
            return  # object files have no protections of their own
        pie = bool(values.get(_DT_FLAGS_1, 0) & 0x08000000) or bool(interpreter and info.kind == "library")
        if pie:
            info.kind = "executable"
        stack = next((flags for kind, flags, *_rest in self.segments if kind == _GNU_STACK), None)
        now = _DT_BIND_NOW in values or values.get(_DT_FLAGS, 0) & 8 or values.get(_DT_FLAGS_1, 0) & 1
        relro = any(kind == _GNU_RELRO for kind, *_rest in self.segments)
        if info.kind == "executable":
            info.protections.append(("PIE", pie))
        info.protections += [("NX", stack is not None and not stack & 1), ("RELRO", relro)]
        if relro:
            info.protections.append(("Full RELRO", bool(now)))

    def _read_notes(self, data: bytes) -> None:
        position = 0
        while position + 12 <= len(data):
            name_size, size, kind = unpack_from(self.window.order + "III", data, position)
            start = position + 12 + (name_size + 3 & ~3)
            if kind == 3 and data[position + 12:position + 16] == b"GNU\0":
                self.info.facts.append(("Build ID", data[start:start + min(size, 64)].hex()))
            position = start + (size + 3 & ~3)

    # -- symbols -----------------------------------------------------------

    def read_symbols(self) -> None:
        table = next((entry for entry in self.sections if entry[1] == _DYNSYM), None) or next(
            (entry for entry in self.sections if entry[1] == _SYMTAB), None)
        size = 24 if self.wide else 16
        if table is not None:
            _name, _kind, _flags, _address, offset, length, link, _entry_size = table
            if not 0 < link <= len(self.sections):
                raise DamagedFileError("symbols without names")
            _name, _kind, _flags, _address, names_at, names_size, _link, _entry_size = self.sections[link - 1]
            names = self.window.read(names_at, names_size)
        else:
            # Without sections, the names follow the symbols in every file linkers make.
            values = dict(self.dynamic)
            start, end = values.get(_DT_SYMTAB, 0), values.get(_DT_STRTAB, 0)
            if not 0 < start < end:
                return
            offset, length, names = self._file_offset(start), end - start, self.strings
        versions = self._versions()
        code = "IBBHQQ" if self.wide else "IIIBBH"
        imports, exports = self.info.imports, self.info.exports
        for number, fields in enumerate(self.window.records(code, offset, length // size)):
            if number % 20_000 == 0:
                self.window.check()
            if self.wide:
                name, info, other, section, value, _size = fields
            else:
                name, value, _size, info, other, section = fields
            if not name or info >> 4 not in (1, 2, 10) or info & 15 > 2 and info & 15 not in (6, 10):
                continue  # only global, weak and unique symbols for code, data or threads
            if section == 0:
                imports.append(Symbol(text_at(names, name), versions.get(number, "")))
            elif other & 3 in (0, 3):  # not hidden
                exports.append(Symbol(text_at(names, name), value))
        if self.info.protections:
            guarded = any(symbol.name.startswith("__stack_chk_") for symbol in imports)
            self.info.protections.append(("Stack Canary", guarded))

    def _versions(self) -> dict[int, str]:
        """``GLIBC_2.34 (libc.so.6)`` for the numbers of symbols that name a version."""
        needs = next((entry for entry in self.sections if entry[1] == _VERNEED), None)
        numbers = next((entry for entry in self.sections if entry[1] == _VERSYM), None)
        if needs is None or numbers is None:
            return {}
        labels: dict[int, str] = {}
        offset = needs[4]
        for _file in range(10_000):
            _version, count, library, first, following = self.window.unpack("HHIII", offset)
            at = offset + first
            for _need in range(count):
                _hash, _flags, number, name, step = self.window.unpack("IHHII", at)
                labels[number & 0x7FFF] = f"{text_at(self.strings, library)} ({text_at(self.strings, name)})"
                if not step:
                    break
                at += step
            if not following:
                break
            offset += following
        table = self.window.records("H", numbers[4], numbers[5] // 2)
        return {symbol: labels[number & 0x7FFF] for symbol, (number,) in enumerate(table) if number & 0x7FFF in labels}

