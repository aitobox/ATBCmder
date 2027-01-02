"""DuckDB databases through the optional package ``duckdb``, opened read-only. Qt-free."""
from __future__ import annotations

import threading
from contextlib import contextmanager
from typing import Any, Iterator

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
)
from .optional_package import require

#: A view runs its own query, which must neither reach other files nor load extensions.
_SETTINGS = {
    "enable_external_access": "false", "autoinstall_known_extensions": "false",
    "autoload_known_extensions": "false", "memory_limit": "1GB", "threads": "2",
    "temp_directory": "",  # or a large query would write next to the file
}


def _quoted(*names: str) -> str:
    return ".".join('"' + name.replace('"', '""') + '"' for name in names)


class DuckDbSource(DatasetSource):
    """Tables and views of all schemas."""

    @contextmanager
    def _open(self, check: Check) -> Iterator[Any]:
        duckdb = require("duckdb")
        try:
            connection = duckdb.connect(self.path, read_only=True, config=dict(_SETTINGS))
        except duckdb.Error as exc:
            raise DatasetError(str(exc)) from exc
        finished = threading.Event()

        def interrupt_when_cancelled() -> None:
            while not finished.wait(0.1):
                try:
                    check()
                except Exception:  # the page is no longer wanted; stop the query
                    connection.interrupt()
                    return

        watcher = threading.Thread(target=interrupt_when_cancelled, name="duckdb-cancel", daemon=True)
        watcher.start()
        try:
            yield connection
        except duckdb.Error as exc:
            check()
            raise DatasetError(str(exc)) from exc
        finally:
            finished.set()
            watcher.join()
            connection.close()

    def read_tables(self, check: Check) -> None:
        with self._open(check) as connection:
            listed = connection.execute(
                "SELECT schema_name, table_name, estimated_size, false FROM duckdb_tables() WHERE NOT internal "
                "UNION ALL SELECT schema_name, view_name, NULL, true FROM duckdb_views() WHERE NOT internal "
                f"ORDER BY 4, 1, 2 LIMIT {MAX_TABLES}").fetchall()
            columns: dict[tuple[str, str], list[DatasetColumn]] = {}
            for schema, table, name, kind in connection.execute(
                    "SELECT schema_name, table_name, column_name, data_type FROM duckdb_columns() "
                    "WHERE NOT internal ORDER BY schema_name, table_name, column_index").fetchall():
                columns.setdefault((schema, table), []).append(DatasetColumn(name, kind))
            self.facts = [("Version", str(connection.execute("SELECT version()").fetchone()[0]))]
            self._paths = [(schema, name) for schema, name, _rows, _is_view in listed]
            for schema, name, _rows, is_view in listed:
                check()
                path = _quoted(schema, name)
                count = None if is_view else connection.execute(f"SELECT count(*) FROM {path}").fetchone()[0]
                self.tables.append(DatasetTable(
                    name if schema == "main" else f"{schema}.{name}", columns.get((schema, name), []), count))

    def read_rows(self, number: int, start: int, check: Check) -> list[Row]:
        names = ", ".join(_quoted(column.name) for column in self.tables[number].columns[:MAX_COLUMNS])
        with self._open(check) as connection:
            return rows_as_text(connection.execute(
                f"SELECT {names or '*'} FROM {_quoted(*self._paths[number])} LIMIT {PAGE_ROWS} OFFSET {int(start)}"
            ).fetchall())
