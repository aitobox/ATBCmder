"""Write small OLE compound files and Outlook messages for tests."""
from __future__ import annotations

import struct
from typing import Union

Tree = dict[str, Union[bytes, "Tree"]]
_FREE, _END, _FAT = 0xFFFFFFFF, 0xFFFFFFFE, 0xFFFFFFFD


def write_ole(tree: Tree) -> bytes:
    """Serialise nested storages (dicts) and streams (bytes)."""
    sectors: list[bytes] = []
    fat: list[int] = []
    mini, mini_fat = bytearray(), []
    entries: list[list[object]] = []  # name, type, right sibling, child, start, size

    def store(data: bytes) -> int:
        if not data:
            return _END
        first = len(sectors)
        for at in range(0, len(data), 512):
            sectors.append(data[at:at + 512].ljust(512, b"\0"))
            fat.append(len(sectors))
        fat[-1] = _END
        return first

    def store_mini(data: bytes) -> int:
        if not data:
            return _END
        first = len(mini_fat)
        for at in range(0, len(data), 64):
            mini.extend(data[at:at + 64].ljust(64, b"\0"))
            mini_fat.append(len(mini_fat) + 1)
        mini_fat[-1] = _END
        return first

    def add(children: Tree) -> int:
        following = _FREE
        for name, value in reversed(list(children.items())):
            number = len(entries)
            entry: list[object] = [name, 2, following, _FREE, _END, 0]
            entries.append(entry)
            if isinstance(value, dict):
                entry[1], entry[4] = 1, 0
                entry[3] = add(value)
            else:
                entry[4] = store(value) if len(value) >= 4096 else store_mini(value)
                entry[5] = len(value)
            following = number
        return following

    entries.append(["Root Entry", 5, _FREE, _FREE, _END, 0])
    entries[0][3] = add(tree)
    entries[0][4], entries[0][5] = store(bytes(mini)), len(mini)
    mini_fat_data = struct.pack(f"<{len(mini_fat)}I", *mini_fat)
    mini_fat_data += b"\xff" * (-len(mini_fat_data) % 512)
    mini_fat_start = store(mini_fat_data)
    directory = b""
    for name, kind, right, child, start, size in entries:
        encoded = str(name).encode("utf-16-le") + b"\0\0"
        directory += struct.pack("<64sHBBIII36sIQ", encoded, len(encoded), kind, 1, _FREE, right, child, b"", start, size)
    directory_start = store(directory)
    fat_count = 1
    while fat_count * 128 < len(fat) + fat_count:
        fat_count += 1
    fat_sectors = list(range(len(sectors), len(sectors) + fat_count))
    table = fat + [_FAT] * fat_count
    table += [_FREE] * (fat_count * 128 - len(table))
    sectors.append(struct.pack(f"<{len(table)}I", *table))
    header = struct.pack(
        "<8s16sHHHHH6sIIIIIIIII", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1", b"", 0x3E, 3, 0xFFFE, 9, 6, b"", 0, fat_count,
        directory_start, 0, 4096, mini_fat_start, len(mini_fat_data) // 512, _END, 0)
    difat = fat_sectors + [_FREE] * (109 - fat_count)
    return header + struct.pack("<109I", *difat) + b"".join(sectors)


def text(tag: int, value: str) -> Tree:
    return {f"__substg1.0_{tag:04X}001F": value.encode("utf-16-le")}


def binary(tag: int, value: bytes) -> Tree:
    return {f"__substg1.0_{tag:04X}0102": value}


def properties(header_bytes: int, values: dict[int, bytes]) -> Tree:
    body = b"".join(struct.pack("<II8s", tag << 16 | 3, 6, value) for tag, value in values.items())
    return {"__properties_version1.0": bytes(header_bytes) + body}
