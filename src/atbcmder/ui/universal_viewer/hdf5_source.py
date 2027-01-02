"""HDF5 files through the optional package ``h5py``. Qt-free."""
from __future__ import annotations

import math
from contextlib import contextmanager
from typing import Any, Iterator

from atbcmder.core.i18n import tr

from .dataset_source import (
    MAX_COLUMNS,
    MAX_TABLES,
    PAGE_ROWS,
    Check,
    DatasetColumn,
    DatasetError,
    DatasetSource,
    DatasetTable,
    Row,
    rows_as_text,
    value_text,
)
from .optional_package import require

MAX_ATTRIBUTES = 50


#: Decompressed bytes that a page may need.
MAX_PAGE_BYTES = 64 * 1024 * 1024
#: Blocks of a file are unpacked whole; larger ones are not shown.
MAX_LAYER_BYTES = 1024 * 1024 * 1024


class _Enough(Exception):
    """Stops the walk through a file with very many objects."""


def _reads_other_files(dataset: Any) -> bool:
    """Whether the values live in other files, which a preview must not open."""
    if dataset.external:
        return True
    return bool(dataset.is_virtual) and any(source.file_name != "." for source in dataset.virtual_sources())


def _names(shape: tuple[int, ...]) -> list[str]:
    """Column names: indexes along all axes but the first."""
    names = [""]
    for length in shape[1:]:
        names = [f"{name},{index}" if name else str(index) for name in names
                 for index in range(min(length, MAX_COLUMNS))][:MAX_COLUMNS]
    return names


def _visible(shape: tuple[int, ...]) -> list[int]:
    """How much of each axis but the first is read for the visible columns."""
    room, counts = MAX_COLUMNS, []
    for length in reversed(shape[1:]):
        counts.insert(0, min(length, room))
        room = max(1, -(-room // max(1, length)))
    return counts


def _page_rows(dataset: Any) -> int:
    """Rows per page: fewer where each row needs large compressed blocks; 0 if even one needs too much."""
    if not dataset.shape:
        return PAGE_ROWS if dataset.dtype.itemsize <= MAX_LAYER_BYTES else 0
    if not dataset.chunks:
        row = math.prod(_visible(dataset.shape)) * dataset.dtype.itemsize
        return min(PAGE_ROWS, MAX_PAGE_BYTES // max(1, row)) or (1 if row <= MAX_LAYER_BYTES else 0)
    layer = math.prod(dataset.chunks) * dataset.dtype.itemsize
    for count, chunk in zip(_visible(dataset.shape), dataset.chunks[1:], strict=True):
        layer *= max(1, -(-count // chunk))
    if layer > MAX_LAYER_BYTES:
        return 0
    return max(1, min(PAGE_ROWS, MAX_PAGE_BYTES // max(1, layer) * dataset.chunks[0]))


class Hdf5Source(DatasetSource):
    """Every array is a table: the first axis gives the rows, the others the columns."""

    @contextmanager
    def _open(self) -> Iterator[Any]:
        h5py = require("h5py")
        try:
            with h5py.File(self.path, "r", locking=False) as file:
                yield file
        except (OSError, RuntimeError, ValueError, KeyError, TypeError, OverflowError) as exc:
            if isinstance(exc, DatasetError):
                raise
            raise DatasetError(str(exc)) from exc

    def read_tables(self, check: Check) -> None:
        with self._open() as file:
            groups = 0

            def visit(name: str, item: Any) -> None:  # linked files are not visited
                nonlocal groups
                check()
                if len(self.tables) + groups >= MAX_TABLES:
                    raise _Enough
                if hasattr(item, "shape"):
                    self.tables.append(self._describe(name, item))
                else:
                    groups += 1

            try:
                file.visititems(visit)
            except _Enough:
                pass
            self.facts = [("Groups", f"{groups:,}"), *self._attributes(file)]

    def _describe(self, name: str, dataset: Any) -> DatasetTable:
        shape = dataset.shape
        facts = [("Shape", " × ".join(f"{n:,}" for n in shape or ()) or "1"), ("Type", str(dataset.dtype))]
        if dataset.chunks:
            facts.append(("Chunks", " × ".join(f"{n:,}" for n in dataset.chunks)))
        if shape is None:
            return DatasetTable(name, [], 0, facts)
        packed, size = dataset.id.get_storage_size(), dataset.nbytes
        compression = dataset.compression or ""
        fields = dataset.dtype.names
        total = None
        if fields and len(shape) <= 1:
            columns = [DatasetColumn(str(field), str(dataset.dtype[field])) for field in fields]
        else:
            columns = [DatasetColumn(column, str(dataset.dtype)) for column in _names(shape)]
            total = math.prod(shape[1:])
        for column in columns[:1]:
            column.compression, column.packed, column.size = compression, packed, size
        page_rows = _page_rows(dataset)
        problem = tr("The values are stored in other files.") if _reads_other_files(dataset) else (
            "" if page_rows else tr("This file is too large to preview."))
        return DatasetTable(
            name, columns, shape[0] if shape else 1, [*facts, *self._attributes(dataset)], problem, page_rows or 1,
            total)

    @staticmethod
    def _attributes(item: Any) -> list[tuple[str, str]]:
        found = []
        for number, name in enumerate(item.attrs):
            if number >= MAX_ATTRIBUTES:
                break
            try:
                value = item.attrs[name]
            except (OSError, TypeError, ValueError, RuntimeError, KeyError):  # a type that h5py does not know
                continue
            found.append(("@" + str(name), value_text(_plain(value))))
        return found

    def read_rows(self, number: int, start: int, check: Check) -> list[Row]:
        table = self.tables[number]
        if table.problem:
            raise DatasetError(table.problem)
        with self._open() as file:
            dataset = file[table.name]
            if dataset.shape is None:
                return []
            if not dataset.shape:
                return rows_as_text([[_plain(dataset[()])]])
            values = dataset[(slice(start, start + table.page_rows), *map(slice, _visible(dataset.shape)))]
            check()
            if values.dtype.names and values.ndim == 1:
                return rows_as_text([_plain(value) for value in list(row)[:MAX_COLUMNS]] for row in values)
            flat = values.reshape(values.shape[0], -1)[:, :MAX_COLUMNS]
            return rows_as_text([_plain(value) for value in row] for row in flat)


def _plain(value: Any) -> Any:
    """Texts come as bytes; everything else as NumPy values."""
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    if getattr(value, "ndim", 1) == 0 and hasattr(value, "item"):
        return _plain(value.item())
    return value
