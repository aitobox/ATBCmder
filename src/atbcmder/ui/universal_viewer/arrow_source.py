"""Parquet, Arrow and Feather files through the optional package ``pyarrow``. Qt-free."""
from __future__ import annotations

from contextlib import contextmanager
from typing import Any, Iterator

from .dataset_source import (
    MAX_COLUMNS,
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

#: Column chunks whose statistics are added up; more would take seconds.
MAX_CHUNKS = 50_000


@contextmanager
def _errors(pa: Any) -> Iterator[None]:
    try:
        yield
    except (pa.ArrowException, OSError, UnicodeDecodeError, OverflowError) as exc:
        raise DatasetError(str(exc)) from exc


def _columns(schema: Any) -> list[DatasetColumn]:
    return [DatasetColumn(field.name, str(field.type)) for field in schema]


def _batch_rows(batch: Any) -> list[Row]:
    """The values of *batch* as text. The file is untrusted, so its offsets are checked first."""
    batch.validate(full=True)
    columns = [_values(column) for column in batch.columns]
    return rows_as_text(zip(*columns, strict=True)) if columns else [()] * batch.num_rows


def _values(column: Any) -> list[Any]:
    try:
        return column.to_pylist()
    except (ValueError, OverflowError, UnicodeDecodeError):  # a date outside Python's range, or damaged text
        return [_value(item) for item in column]


def _value(item: Any) -> Any:
    try:
        return item.as_py()
    except (ValueError, OverflowError, UnicodeDecodeError):
        return "?"


class ParquetSource(DatasetSource):
    """Reads only the row groups and columns that a page needs."""

    def read_tables(self, check: Check) -> None:
        pa, parquet = require("pyarrow"), require("pyarrow.parquet", "pyarrow")
        with _errors(pa), parquet.ParquetFile(self.path) as file:
            metadata = file.metadata
            self._metadata = metadata
            self._starts = [0]
            for number in range(metadata.num_row_groups):
                self._starts.append(self._starts[-1] + metadata.row_group(number).num_rows)
            table = DatasetTable("", _columns(file.schema_arrow), metadata.num_rows)
            self._names = [column.name for column in table.columns[:MAX_COLUMNS]]
            self.facts = [
                ("Row Groups", f"{metadata.num_row_groups:,}"), ("Version", str(metadata.format_version)),
                ("Created by", metadata.created_by or "")]
            self._add_statistics(table, check)
        self.tables = [table]

    def _add_statistics(self, table: DatasetTable, check: Check) -> None:
        metadata = self._metadata
        if metadata.num_row_groups * metadata.num_columns > MAX_CHUNKS or not metadata.num_row_groups:
            return
        by_name = {column.name: column for column in table.columns}
        limits: dict[str, tuple[Any, Any]] = {}
        nested = set()
        for group_number in range(metadata.num_row_groups):
            check()
            group = metadata.row_group(group_number)
            for number in range(metadata.num_columns):
                chunk = group.column(number)
                name, _dot, inner = chunk.path_in_schema.partition(".")
                column = by_name.get(chunk.path_in_schema) or by_name.get(name)
                if column is None:
                    continue
                if inner and column.name == name:
                    nested.add(name)
                column.packed = (column.packed or 0) + chunk.total_compressed_size
                column.size = (column.size or 0) + chunk.total_uncompressed_size
                if chunk.compression not in column.compression.split(", "):
                    column.compression = ", ".join(filter(None, (column.compression, chunk.compression)))
                statistics = chunk.statistics
                if statistics is None or name in nested:
                    continue
                if statistics.has_null_count:
                    column.nulls = (column.nulls or 0) + statistics.null_count
                if statistics.has_min_max:
                    self._widen(limits, column.name, statistics)
        for name, (low, high) in limits.items():
            by_name[name].minimum, by_name[name].maximum = value_text(low), value_text(high)
        for name in nested:
            by_name[name].nulls = None

    @staticmethod
    def _widen(limits: dict[str, tuple[Any, Any]], name: str, statistics: Any) -> None:
        try:
            low, high = statistics.min, statistics.max
            if name in limits:
                low, high = min(low, limits[name][0]), max(high, limits[name][1])
            limits[name] = (low, high)
        except (TypeError, ValueError, OverflowError, NotImplementedError):  # types without an order
            limits.pop(name, None)

    def read_rows(self, number: int, start: int, check: Check) -> list[Row]:
        pa, parquet = require("pyarrow"), require("pyarrow.parquet", "pyarrow")
        wanted = [group for group in range(len(self._starts) - 1)
                  if self._starts[group] < start + PAGE_ROWS and self._starts[group + 1] > start]
        rows: list[Row] = []
        if not wanted:
            return rows
        position = self._starts[wanted[0]]
        with _errors(pa), parquet.ParquetFile(self.path, metadata=self._metadata) as file:
            # Row groups can have millions of rows, so they are unpacked in small steps.
            for batch in file.iter_batches(batch_size=8192, row_groups=wanted, columns=self._names):
                check()
                first = max(0, start - position)
                position += batch.num_rows
                if first < batch.num_rows:
                    rows += _batch_rows(batch.slice(first, PAGE_ROWS - len(rows)))
                if len(rows) >= PAGE_ROWS:
                    break
        return rows


class ArrowSource(DatasetSource):
    """Arrow and Feather files, read batch by batch."""

    @contextmanager
    def _open(self) -> Iterator[Any]:
        pa, ipc = require("pyarrow"), require("pyarrow.ipc", "pyarrow")
        with _errors(pa), pa.OSFile(self.path) as stream:  # a mapped file would crash the program if it vanished
            if stream.read(6) == b"ARROW1":
                stream.seek(0)
                yield ipc.open_file(stream)
            else:
                stream.seek(0)
                yield ipc.open_stream(stream)

    @staticmethod
    def _batches(reader: Any) -> Iterator[Any]:
        if hasattr(reader, "get_batch"):
            return (reader.get_batch(number) for number in range(reader.num_record_batches))
        return iter(reader)

    def read_tables(self, check: Check) -> None:
        with self._open() as reader:
            table = DatasetTable("", _columns(reader.schema), None)
            if hasattr(reader, "get_batch"):
                self.facts = [("Row Groups", f"{reader.num_record_batches:,}")]
                if hasattr(reader, "count_rows"):
                    table.rows = reader.count_rows()
        self.tables = [table]

    def read_rows(self, number: int, start: int, check: Check) -> list[Row]:
        rows: list[Row] = []
        position = 0
        with self._open() as reader:
            for batch in self._batches(reader):
                check()
                first = max(0, start - position)
                position += batch.num_rows
                if first < batch.num_rows:
                    part = batch.slice(first, PAGE_ROWS - len(rows))
                    rows += _batch_rows(part.select(list(range(min(MAX_COLUMNS, part.num_columns)))))
                if len(rows) >= PAGE_ROWS:
                    break
        return rows
