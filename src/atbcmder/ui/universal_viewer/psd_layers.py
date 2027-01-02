"""The layers of Photoshop files (``.psd``, ``.psb``), read without their pixels. Qt-free."""
from __future__ import annotations

import os
import struct
from dataclasses import dataclass, field
from typing import Any, BinaryIO

PSD_EXTENSIONS = frozenset({".psd", ".psb"})
MAX_LAYERS = 10_000
MAX_DEPTH = 100
_BLENDING = {
    "pass": "Pass Through", "norm": "Normal", "diss": "Dissolve", "dark": "Darken", "mul": "Multiply",
    "idiv": "Color Burn", "lbrn": "Linear Burn", "dkCl": "Darker Color", "lite": "Lighten", "scrn": "Screen",
    "div": "Color Dodge", "lddg": "Linear Dodge", "lgCl": "Lighter Color", "over": "Overlay", "sLit": "Soft Light",
    "hLit": "Hard Light", "vLit": "Vivid Light", "lLit": "Linear Light", "pLit": "Pin Light", "hMix": "Hard Mix",
    "diff": "Difference", "smud": "Exclusion", "fsub": "Subtract", "fdiv": "Divide", "hue": "Hue",
    "sat": "Saturation", "colr": "Color", "lum": "Luminosity",
}
#: Blocks whose length takes eight bytes in large documents.
_WIDE_BLOCKS = frozenset({
    b"LMsk", b"Lr16", b"Lr32", b"Layr", b"Mt16", b"Mt32", b"Mtrn", b"Alph", b"FMsk", b"lnk2", b"FEid", b"FXid",
    b"PxSD"})


@dataclass
class PsdLayer:
    """A layer, or a group with the layers in it; the topmost comes first."""

    name: str
    visible: bool
    #: 0 to 100
    opacity: int
    blending: str
    width: int
    height: int
    is_group: bool = False
    children: list[PsdLayer] = field(default_factory=list)


class _Input:
    def __init__(self, stream: BinaryIO, end: int, wide: bool) -> None:
        self.stream = stream
        self.end = end
        self.wide = wide

    def read(self, code: str) -> tuple[Any, ...]:
        code = ">" + code
        return struct.unpack(code, self.stream.read(struct.calcsize(code)))

    def length(self, wide: bool) -> int:
        return int(self.read("Q" if wide else "I")[0])

    def skip_to(self, position: int) -> None:
        if not self.stream.tell() <= position <= self.end:
            raise ValueError("damaged Photoshop file")
        self.stream.seek(position)

    def skip(self, count: int) -> None:
        self.skip_to(self.stream.tell() + count)


def read_psd_layers(path: str) -> list[PsdLayer]:
    """The layer tree; empty for flattened documents. Raises ``ValueError`` for damaged files."""
    with open(path, "rb") as stream:
        source = _Input(stream, os.fstat(stream.fileno()).st_size, False)
        try:
            signature, version = source.read("4sH")
            if signature != b"8BPS" or version not in (1, 2):
                raise ValueError("not a Photoshop file")
            source.wide = version == 2
            source.skip(20)
            source.skip(source.length(False))  # palette
            source.skip(source.length(False))  # image resources
            return _nested(_read_records(source))
        except struct.error as exc:
            raise ValueError("truncated Photoshop file") from exc


def _read_records(source: _Input) -> list[tuple[PsdLayer, int]]:
    size = source.length(source.wide)
    end = source.stream.tell() + size
    if not size:
        return []
    if source.length(source.wide):
        return _read_layer_info(source)
    source.skip(source.length(False))  # the mask of the whole document
    # Documents with 16 or 32 bits keep their layers in a block of their own.
    while source.stream.tell() + 12 <= end:
        _signature, key = source.read("4s4s")
        length = source.length(source.wide and key in _WIDE_BLOCKS)
        if key in (b"Lr16", b"Lr32", b"Layr"):
            return _read_layer_info(source)
        source.skip(length + 3 & ~3)
    return []


def _read_layer_info(source: _Input) -> list[tuple[PsdLayer, int]]:
    count = abs(source.read("h")[0])  # negative: the first channel is the transparency of the whole
    if count > MAX_LAYERS:
        raise ValueError("damaged Photoshop file")
    return [_read_record(source) for _number in range(count)]


def _read_record(source: _Input) -> tuple[PsdLayer, int]:
    """A layer and its role: 1 and 2 begin a group, 3 ends one, 0 is a layer."""
    top, left, bottom, right, channels = source.read("iiiiH")
    source.skip(channels * (10 if source.wide else 6))
    _signature, blending, opacity, _clipping, flags = source.read("4s4sBBBx")
    end = source.length(False)
    end += source.stream.tell()
    source.skip(source.length(False))  # mask
    source.skip(source.length(False))  # blending ranges
    length = source.read("B")[0]
    name = source.stream.read(length).decode("mac-roman", "replace")
    source.skip(-(length + 1) % 4)
    role = 0
    while source.stream.tell() + 12 <= end:
        _signature, key = source.read("4s4s")
        size = source.length(source.wide and key in _WIDE_BLOCKS)
        block_end = source.stream.tell() + (size + 1 & ~1)
        if key == b"luni":
            characters = source.read("I")[0]
            name = source.stream.read(min(characters * 2, size)).decode("utf-16-be", "replace").rstrip("\0")
        elif key == b"lsct":
            role = source.read("I")[0]
        source.skip_to(block_end)
    source.skip_to(end)
    mode = blending.decode("ascii", "replace").strip()
    layer = PsdLayer(name, not flags & 2, round(opacity / 2.55), _BLENDING.get(mode, mode),
                     max(0, right - left), max(0, bottom - top), role in (1, 2))
    return layer, role


def _nested(records: list[tuple[PsdLayer, int]]) -> list[PsdLayer]:
    root: list[PsdLayer] = []
    stack = [root]
    for layer, role in reversed(records):  # the file starts with the lowest layer
        if role == 3:
            if len(stack) > 1:
                stack.pop()
            continue
        stack[-1].append(layer)
        if layer.is_group and len(stack) < MAX_DEPTH:
            stack.append(layer.children)
    return root
