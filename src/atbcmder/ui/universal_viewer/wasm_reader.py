"""Sections, imports and exports of WebAssembly modules. Qt-free."""
from __future__ import annotations

from .executable_info import DamagedFileError, ExecutableInfo, Section, Symbol, Window

_SECTIONS = {
    0: "custom", 1: "type", 2: "import", 3: "function", 4: "table", 5: "memory", 6: "global", 7: "export",
    8: "start", 9: "element", 10: "code", 11: "data", 12: "data count", 13: "tag",
}
_KINDS = {0: "function", 1: "table", 2: "memory", 3: "global", 4: "tag"}
_MAX_TABLE = 64 * 1024 * 1024


class _Cursor:
    def __init__(self, data: bytes) -> None:
        self.data = data
        self.at = 0

    def byte(self) -> int:
        if self.at >= len(self.data):
            raise DamagedFileError("truncated section")
        self.at += 1
        return self.data[self.at - 1]

    def number(self) -> int:
        """An unsigned LEB128 number."""
        result = 0
        for shift in range(0, 70, 7):
            byte = self.byte()
            result |= (byte & 0x7F) << shift
            if not byte & 0x80:
                return result
        raise DamagedFileError("damaged number")

    def text(self) -> str:
        size = self.number()
        end = self.at + size
        if end > len(self.data):
            raise DamagedFileError("truncated section")
        self.at, start = end, self.at
        return self.data[start:end].decode("utf-8", "backslashreplace")


class WasmReader:
    """Fills an :class:`ExecutableInfo`, the symbols separately because there may be many."""

    def __init__(self, window: Window, info: ExecutableInfo) -> None:
        self.window = window
        self.info = info
        self._tables: dict[int, tuple[int, int]] = {}
        version, layer = window.unpack("HH", 4)
        info.format = f"WebAssembly {version}"
        info.architecture = "WebAssembly"
        info.kind = "module"
        info.byte_order = "Little Endian"
        self._is_module = layer == 0
        if not self._is_module:
            info.format = "WebAssembly Component"

    def read_headers(self) -> None:
        window, info = self.window, self.info
        position = 8
        while position < window.size and self._is_module:
            head = _Cursor(window.read(position, min(11, window.size - position)))
            kind, size = head.byte(), head.number()
            start = position + head.at
            if start + size > window.size:
                raise DamagedFileError(f"no data at 0x{start:x}")
            name = _SECTIONS.get(kind, str(kind))
            if kind == 0:
                name = f"custom: {_Cursor(window.read(start, min(size, 1024))).text()}"
            elif kind in (2, 7):
                self._tables[kind] = (start, size)
            elif kind in (3, 11):
                count = _Cursor(window.read(start, min(size, 10))).number()
                info.facts.append(("Functions" if kind == 3 else "Data Segments", f"{count:,}"))
            elif kind == 5:
                memory = _Cursor(window.read(start, min(size, 32)))
                if memory.number():
                    memory.number()
                    info.facts.append(("Memory", f"{memory.number() * 64:,} KiB"))
            elif kind == 8:
                info.facts.append(("Start Function", str(_Cursor(window.read(start, min(size, 10))).number())))
            info.sections.append(Section(name, 0, start, size, ""))
            position = start + size

    def _cursor(self, kind: int) -> _Cursor:
        start, size = self._tables.get(kind, (0, 0))
        if size > _MAX_TABLE:
            raise DamagedFileError("section too large")
        return _Cursor(self.window.read(start, size) or b"\0")

    def read_symbols(self) -> None:
        cursor = self._cursor(2)
        for number in range(cursor.number()):
            if number % 20_000 == 0:
                self.window.check()
            module, name, kind = cursor.text(), cursor.text(), cursor.byte()
            self._skip_description(cursor, kind)
            self.info.imports.append(Symbol(name, module))
            if module not in self.info.libraries:
                self.info.libraries.append(module)
        cursor = self._cursor(7)
        for number in range(cursor.number()):
            if number % 20_000 == 0:
                self.window.check()
            name, kind, index = cursor.text(), cursor.byte(), cursor.number()
            self.info.exports.append(Symbol(name, f"{_KINDS.get(kind, kind)} {index}"))

    @staticmethod
    def _skip_description(cursor: _Cursor, kind: int) -> None:
        if kind == 0:
            cursor.number()
        elif kind == 4:
            cursor.byte(), cursor.number()
        elif kind in (1, 2):
            if kind == 1:
                WasmReader._skip_type(cursor)
            flags = cursor.number()
            cursor.number()
            if flags & 1:
                cursor.number()
        elif kind == 3:
            WasmReader._skip_type(cursor)
            cursor.byte()
        else:
            raise DamagedFileError(f"unknown import type {kind}")

    @staticmethod
    def _skip_type(cursor: _Cursor) -> None:
        if cursor.byte() in (0x63, 0x64):  # a reference with its own type number
            cursor.number()
