"""Recognises program files and reads them with the reader for their format. Qt-free."""
from __future__ import annotations

import os
import struct
from typing import BinaryIO, Callable, Protocol

from .executable_info import ExecutableInfo, Window


class _Reader(Protocol):
    def read_headers(self) -> None: ...

    def read_symbols(self) -> None: ...


def _reader(window: Window, info: ExecutableInfo) -> _Reader:
    magic = window.read(0, 4)
    if magic == b"\x7fELF":
        from .elf_reader import ElfReader
        return ElfReader(window, info)
    if magic == b"\0asm":
        from .wasm_reader import WasmReader
        return WasmReader(window, info)
    if magic[:2] == b"MZ":
        from .pe_reader import PeReader
        return PeReader(window, info)
    from .macho_reader import MACHO_MAGICS, MachOReader
    if magic in MACHO_MAGICS:
        return MachOReader(window, info)
    raise ValueError("unknown program format")


def _programs(stream: BinaryIO, size: int, check: Callable[[], None]) -> list[Window]:
    from .macho_reader import FAT_MAGICS, architectures
    whole = Window(stream, size, check=check)
    return architectures(stream, size, check) if whole.read(0, 4) in FAT_MAGICS else [whole]


def read_executable(
    path: str, *, check: Callable[[], None] = lambda: None,
    on_headers: Callable[[list[ExecutableInfo]], None] = lambda _found: None,
) -> list[ExecutableInfo]:
    """The programs in the file *path*: one, or several for different processors.

    *on_headers* gets them before their symbols are read. Damage ends the reading of the
    part concerned and is noted in ``problem``. Raises ``ValueError`` for other files.
    """
    found: list[ExecutableInfo] = []
    with open(path, "rb") as stream:
        readers: list[tuple[ExecutableInfo, _Reader]] = []
        for window in _programs(stream, os.fstat(stream.fileno()).st_size, check):
            info = ExecutableInfo()
            reader = _reader(window, info)
            found.append(info)
            if _run(reader.read_headers, info):
                readers.append((info, reader))
        check()
        on_headers(found)
        for info, reader in readers:
            _run(reader.read_symbols, info)
    return found


def _run(step: Callable[[], None], info: ExecutableInfo) -> bool:
    try:
        step()
    except (ValueError, IndexError, OverflowError, struct.error) as exc:  # includes DamagedFileError
        info.problem = str(exc)
        return False
    return True
