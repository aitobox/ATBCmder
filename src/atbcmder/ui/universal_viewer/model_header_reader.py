"""Read only the headers of AI model weight files: ``.safetensors`` and ``.gguf``.

Tensor data is never touched, so a 100 GB model opens as fast as a small one.
"""
from __future__ import annotations

import math
import mmap
import os
import struct
from dataclasses import dataclass, field
from typing import Any, Optional

from atbcmder.core.i18n import tr
from atbcmder.utils import fast_json

from .panel_job import JobContext
from .structured_panel import ViewerFileError

MAX_JSON_HEADER = 100 * 1024 * 1024
MAX_TENSORS = 1_000_000
MAX_METADATA = 100_000
#: Array items kept for display; model vocabularies have hundreds of thousands.
ARRAY_PREVIEW = 8

_SAFETENSORS_BITS = {
    "BOOL": 8, "U8": 8, "I8": 8, "F8_E5M2": 8, "F8_E4M3": 8, "I16": 16, "U16": 16, "F16": 16, "BF16": 16,
    "I32": 32, "U32": 32, "F32": 32, "F64": 64, "I64": 64, "U64": 64, "C64": 64, "F4": 4, "F6_E2M3": 6, "F6_E3M2": 6,
}
# GGML type number -> name, elements per block, bytes per block.
_GGML_TYPES: dict[int, tuple[str, int, int]] = {
    0: ("F32", 1, 4), 1: ("F16", 1, 2), 2: ("Q4_0", 32, 18), 3: ("Q4_1", 32, 20), 6: ("Q5_0", 32, 22),
    7: ("Q5_1", 32, 24), 8: ("Q8_0", 32, 34), 9: ("Q8_1", 32, 36), 10: ("Q2_K", 256, 84), 11: ("Q3_K", 256, 110),
    12: ("Q4_K", 256, 144), 13: ("Q5_K", 256, 176), 14: ("Q6_K", 256, 210), 15: ("Q8_K", 256, 292),
    16: ("IQ2_XXS", 256, 66), 17: ("IQ2_XS", 256, 74), 18: ("IQ3_XXS", 256, 104), 19: ("IQ1_S", 256, 50),
    20: ("IQ4_NL", 32, 18), 21: ("IQ3_S", 256, 110), 22: ("IQ2_S", 256, 82), 23: ("IQ4_XS", 256, 136),
    24: ("I8", 1, 1), 25: ("I16", 1, 2), 26: ("I32", 1, 4), 27: ("I64", 1, 8), 28: ("F64", 1, 8),
    29: ("IQ1_M", 256, 56), 30: ("BF16", 1, 2), 34: ("TQ1_0", 256, 54), 35: ("TQ2_0", 256, 66),
}
# GGUF value type -> struct code; 8 is a string and 9 an array.
_GGUF_SCALARS = {0: "B", 1: "b", 2: "H", 3: "h", 4: "I", 5: "i", 6: "f", 7: "?", 10: "Q", 11: "q", 12: "d"}


@dataclass(frozen=True)
class TensorInfo:
    name: str
    shape: tuple[int, ...]
    dtype: str
    nbytes: int
    offset: int

    @property
    def elements(self) -> int:
        return math.prod(self.shape)


@dataclass
class ModelHeader:
    format: str
    metadata: dict[str, str]
    tensors: list[TensorInfo]
    notes: list[str] = field(default_factory=list)

    @property
    def parameters(self) -> int:
        return sum(tensor.elements for tensor in self.tensors)

    def by_dtype(self) -> list[tuple[str, int, int, int]]:
        """Type, tensor count, parameters and bytes, largest first."""
        totals: dict[str, list[int]] = {}
        for tensor in self.tensors:
            entry = totals.setdefault(tensor.dtype, [0, 0, 0])
            entry[0] += 1
            entry[1] += tensor.elements
            entry[2] += tensor.nbytes
        return sorted(((name, *values) for name, values in totals.items()),  # type: ignore[misc]
                      key=lambda row: -row[3])


def read_model_header(filepath: str, ctx: Optional[JobContext] = None) -> ModelHeader:
    """Parse the header of *filepath*; raises :class:`ViewerFileError`."""
    try:
        with open(filepath, "rb") as stream:
            if stream.read(4) == b"GGUF":
                return _read_gguf(stream.fileno(), ctx)
            stream.seek(0)
            return _read_safetensors(stream, os.fstat(stream.fileno()).st_size)
    except (ValueError, struct.error, OverflowError, RecursionError) as exc:
        raise ViewerFileError(tr("The header of this model file is damaged.") + f" ({exc})") from exc


def _read_safetensors(stream: Any, file_size: int) -> ModelHeader:
    prefix = stream.read(8)
    if len(prefix) < 8:
        raise ValueError("file is too short")
    (length,) = struct.unpack("<Q", prefix)
    if length > min(MAX_JSON_HEADER, file_size - 8):
        raise ValueError(f"header length {length:,} is out of range")
    header = fast_json.loads(stream.read(length))
    if not isinstance(header, dict):
        raise ValueError("header is not an object")
    raw_metadata = header.pop("__metadata__", None)
    metadata = {str(k): str(v) for k, v in raw_metadata.items()} if isinstance(raw_metadata, dict) else {}
    data_start, data_size = 8 + length, file_size - 8 - length
    tensors: list[TensorInfo] = []
    truncated = False
    for name, entry in list(header.items())[:MAX_TENSORS]:
        shape = entry.get("shape") if isinstance(entry, dict) else None
        offsets = entry.get("data_offsets") if isinstance(entry, dict) else None
        if not (isinstance(shape, list) and all(isinstance(n, int) and n >= 0 for n in shape)
                and isinstance(offsets, list) and len(offsets) == 2 and all(isinstance(n, int) for n in offsets)
                and 0 <= offsets[0] <= offsets[1]):
            raise ValueError(f"invalid entry for tensor {name[:80]!r}")
        truncated = truncated or offsets[1] > data_size
        tensors.append(TensorInfo(
            name, tuple(shape), str(entry.get("dtype", "?")), offsets[1] - offsets[0], data_start + offsets[0]))
    return ModelHeader("safetensors", metadata, tensors, _notes(truncated))


def _notes(truncated: bool) -> list[str]:
    return [tr("The file is shorter than its header says; the download may be incomplete.")] if truncated else []


class _Cursor:
    """Bounds-checked little-endian reads from mapped memory."""

    def __init__(self, data: mmap.mmap) -> None:
        self.data = data
        self.position = 4
        self.length = len(data)

    def unpack(self, code: str) -> Any:
        layout = "<" + code
        (value,) = struct.unpack_from(layout, self.data, self.position)
        self.position += struct.calcsize(layout)
        return value

    def string(self) -> str:
        length = self.unpack("Q")
        start = self.position
        if length > self.length - start:
            raise ValueError("string runs past the end of the file")
        self.position = start + length
        return self.data[start:start + min(length, 10_000)].decode("utf-8", "replace")

    def skip_strings(self, count: int) -> None:
        unpack, data, position, limit = struct.Struct("<Q").unpack_from, self.data, self.position, self.length
        for _ in range(count):
            position += 8 + unpack(data, position)[0]
            if position > limit:
                raise ValueError("array runs past the end of the file")
        self.position = position


def _read_gguf(descriptor: int, ctx: Optional[JobContext]) -> ModelHeader:
    with mmap.mmap(descriptor, 0, access=mmap.ACCESS_READ) as data:
        cursor = _Cursor(data)
        version = cursor.unpack("I")
        if version not in (2, 3):
            raise ValueError(f"unsupported GGUF version {version}")
        tensor_count, metadata_count = cursor.unpack("Q"), cursor.unpack("Q")
        if tensor_count > MAX_TENSORS or metadata_count > MAX_METADATA:
            raise ValueError("implausible number of entries")
        metadata: dict[str, str] = {}
        alignment = 32
        for _ in range(metadata_count):
            if ctx is not None:
                ctx.check()
            key = cursor.string()
            value = _gguf_value(cursor, cursor.unpack("I"), 0)
            metadata[key] = value
            if key == "general.alignment" and value.isdecimal():
                alignment = max(1, int(value))
        rows = []
        for _ in range(tensor_count):
            name = cursor.string()
            dimensions = cursor.unpack("I")
            if dimensions > 8:
                raise ValueError("implausible number of dimensions")
            # GGUF stores the fastest-changing dimension first.
            shape = tuple(cursor.unpack("Q") for _ in range(dimensions))[::-1]
            rows.append((name, shape, cursor.unpack("I"), cursor.unpack("Q")))
        start = -(-cursor.position // alignment) * alignment
        tensors, truncated = [], False
        for name, shape, kind, offset in rows:
            type_name, block, block_bytes = _GGML_TYPES.get(kind, (f"type {kind}", 1, 0))
            size = -(-math.prod(shape) // block) * block_bytes
            truncated = truncated or start + offset + size > cursor.length
            tensors.append(TensorInfo(name, shape, type_name, size, start + offset))
        return ModelHeader(f"GGUF v{version}", metadata, tensors, _notes(truncated))


def _gguf_value(cursor: _Cursor, kind: int, depth: int) -> str:
    """The value as text; long arrays are shortened while they are read."""
    if kind == 8:
        return cursor.string()
    if kind in _GGUF_SCALARS:
        return _number_text(cursor.unpack(_GGUF_SCALARS[kind]))
    if kind != 9 or depth > 4:
        raise ValueError(f"unknown metadata type {kind}")
    item_kind, count = cursor.unpack("I"), cursor.unpack("Q")
    shown = min(count, ARRAY_PREVIEW)
    if item_kind == 9 and count > MAX_METADATA:
        raise ValueError("implausible array length")
    items = [_gguf_value(cursor, item_kind, depth + 1) for _ in range(shown if item_kind != 9 else count)]
    if item_kind in _GGUF_SCALARS:
        remaining = (count - shown) * struct.calcsize("<" + _GGUF_SCALARS[item_kind])
        if remaining > cursor.length - cursor.position:
            raise ValueError("array runs past the end of the file")
        cursor.position += remaining
    elif item_kind == 8:
        cursor.skip_strings(count - shown)
    text = ", ".join(items[:shown])
    return f"[{text}, …] ({count:,})" if count > shown else f"[{text}]"


def _number_text(value: Any) -> str:
    return f"{value:.6g}" if isinstance(value, float) else str(value)
