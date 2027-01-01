"""SQLite viewer foundations (#487): introspection, query building, formatting, export."""
from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from atbcmder.ui.universal_viewer.sqlite_export import (
    export_selected_rows,
    export_to_markdown,
    stream_table_rows,
)
from atbcmder.ui.universal_viewer.sqlite_format import tokenize_sql
from atbcmder.ui.universal_viewer.sqlite_query_builder import (
    FilterCondition,
    FilterOp,
    RowLocator,
    SortSpec,
    build_count_sql,
    build_select_sql,
    check_where_expression,
    coerce_filter_value,
    conditions_to_where_sql,
    format_sql,
    resolve_row_locator,
    validate_where,
)
from atbcmder.ui.universal_viewer.sqlite_readonly import (
    load_column_meta,
    load_database_info,
    open_read_only,
)

ODD = 'we"ird ? name'


@pytest.fixture
def conn():
    connection = sqlite3.connect(":memory:")
    connection.execute('CREATE TABLE t (id INTEGER PRIMARY KEY, "we""ird ? name" TEXT, n REAL, raw)')
    connection.executemany("INSERT INTO t VALUES (?, ?, ?, ?)", [
        (1, "alpha", 1.0, 5),
        (2, "Alphabet", 2.5, "5"),
        (3, "50%_off", None, b"\x01"),
        (4, None, 2.5, None),
        (5, "it's ?", -1.0, 7),
    ])
    yield connection
    connection.close()


def ids(conn: sqlite3.Connection, **kwargs) -> list[int]:
    sql, params = build_select_sql("t", **kwargs)
    return [row[0] for row in conn.execute(sql, params)]


CASES = [
    (FilterCondition("n", FilterOp.EQ, 2.5), [2, 4]),
    (FilterCondition("n", FilterOp.EQ, None), [3]),
    (FilterCondition("n", FilterOp.NE, 2.5), [1, 3, 5]),
    (FilterCondition("n", FilterOp.NE, None), [1, 2, 4, 5]),
    (FilterCondition("n", FilterOp.GT, 1), [2, 4]),
    (FilterCondition("n", FilterOp.GE, 1), [1, 2, 4]),
    (FilterCondition("n", FilterOp.LT, 1), [5]),
    (FilterCondition("n", FilterOp.LE, 1), [1, 5]),
    (FilterCondition(ODD, FilterOp.CONTAINS, "%_"), [3]),
    (FilterCondition(ODD, FilterOp.NOT_CONTAINS, "alpha"), [3, 4, 5]),
    (FilterCondition(ODD, FilterOp.STARTS_WITH, "alpha"), [1, 2]),
    (FilterCondition(ODD, FilterOp.ENDS_WITH, "'s ?"), [5]),
    (FilterCondition(ODD, FilterOp.IS_NULL), [4]),
    (FilterCondition(ODD, FilterOp.IS_NOT_NULL), [1, 2, 3, 5]),
    (FilterCondition("raw", FilterOp.EQ, b"\x01"), [3]),
]


def test_every_operator_is_covered():
    assert {c.op for c, _ in CASES} == set(FilterOp)


@pytest.mark.parametrize("condition, expected", CASES)
def test_operators_and_their_sql_text_select_the_same_rows(conn, condition, expected):
    assert ids(conn, conditions=[condition]) == expected
    assert ids(conn, raw_where=conditions_to_where_sql([condition])) == expected


def test_conditions_combine_with_raw_where_and_search(conn):
    got = ids(
        conn,
        conditions=[FilterCondition("n", FilterOp.GE, 1), FilterCondition(ODD, FilterOp.IS_NOT_NULL)],
        raw_where="id < 2 OR id > 3 -- trailing comment",
        search_text="alpha",
        search_columns=[ODD],
    )
    assert got == [1]
    sql, params = build_count_sql("t", [FilterCondition("n", FilterOp.EQ, 2.5)], "id > 2")
    assert conn.execute(sql, params).fetchone()[0] == 1


def test_multi_column_sort(conn):
    assert ids(conn, sorts=[SortSpec("n", False), SortSpec("id", False)]) == [4, 2, 1, 5, 3]


def test_search_over_very_wide_tables(tmp_path):
    connection = sqlite3.connect(":memory:")
    names = [f"c{i}" for i in range(1500)]
    connection.execute(f"CREATE TABLE wide ({', '.join(names)})")
    connection.execute("INSERT INTO wide (c1499) VALUES ('needle')")
    sql, params = build_select_sql("wide", search_text="needle", search_columns=names)
    assert len(connection.execute(sql, params).fetchall()) == 1


def test_coerce_filter_value():
    assert coerce_filter_value("5", "VARCHAR(10)") == "5"
    assert coerce_filter_value("5", "") == 5
    assert coerce_filter_value("5.5", "REAL") == 5.5
    assert coerce_filter_value("nan", "REAL") == "nan"
    assert coerce_filter_value(str(2 ** 63), "INTEGER") == float(2 ** 63)


@pytest.mark.parametrize("expression", [
    "1) UNION SELECT 1 --", "(id = 1", "id = 1; DROP TABLE t", "id = 'x", "id = 1 /* open",
])
def test_where_expression_cannot_escape_its_wrapper(conn, expression):
    assert check_where_expression(expression)
    assert validate_where(conn, "t", expression)
    with pytest.raises(ValueError):
        build_select_sql("t", raw_where=expression)


def test_validate_where(conn):
    assert validate_where(conn, "t", "id IN (1, 2) AND \"we\"\"ird ? name\" LIKE '(%'") is None
    assert "no such column" in (validate_where(conn, "t", "nope = 1") or "")
    assert validate_where(conn, "t", "id = ?")


def test_validate_where_works_on_the_sandboxed_connection(tmp_path):
    path = tmp_path / "a.db"
    writer = sqlite3.connect(path)
    writer.execute("CREATE TABLE t (id INTEGER)")
    writer.close()
    opened = open_read_only(str(path)).connection
    try:
        assert validate_where(opened, "t", "id > 1") is None
        assert opened.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    finally:
        opened.close()


# ---------------------------------------------------------------------------
# Row locators
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("ddl, name, expected", [
    ("CREATE TABLE a (id INTEGER PRIMARY KEY, x)", "a", RowLocator(("id",))),
    ("CREATE TABLE a (x, y, z, PRIMARY KEY (z, x))", "a", RowLocator(("z", "x"))),
    ("CREATE TABLE a (k TEXT PRIMARY KEY, v) WITHOUT ROWID", "a", RowLocator(("k",))),
    ("CREATE TABLE a (x)", "a", RowLocator(("_rowid_",), is_rowid=True)),
    ("CREATE TABLE a (_RowID_, x)", "a", RowLocator(("rowid",), is_rowid=True)),
    ("CREATE TABLE a (_rowid_, rowid, x)", "a", RowLocator(("oid",), is_rowid=True)),
    ("CREATE TABLE a (_rowid_, rowid, oid)", "a", None),
    ("CREATE VIEW a AS SELECT 1 AS x", "a", None),
])
def test_resolve_row_locator(ddl, name, expected):
    connection = sqlite3.connect(":memory:")
    connection.execute(ddl)
    assert resolve_row_locator(connection, name) == expected


def test_virtual_and_shadow_tables_have_no_locator():
    connection = sqlite3.connect(":memory:")
    connection.execute("CREATE VIRTUAL TABLE docs USING fts5(body)")
    connection.execute("CREATE TABLE plain_content (x)")
    assert resolve_row_locator(connection, "docs") is None
    assert resolve_row_locator(connection, "docs_content") is None
    assert resolve_row_locator(connection, "plain_content") is not None


def test_locator_columns_come_first():
    connection = sqlite3.connect(":memory:")
    connection.execute("CREATE TABLE a (rowid TEXT, x)")
    connection.execute("INSERT INTO a VALUES ('shadow', 'v')")
    locator = resolve_row_locator(connection, "a")
    sql, params = build_select_sql("a", locator=locator)
    assert connection.execute(sql, params).fetchone() == (1, "shadow", "v")


def test_generated_columns_are_reported():
    connection = sqlite3.connect(":memory:")
    connection.execute("CREATE TABLE g (a INTEGER NOT NULL, v AS (a + 1), s AS (a * 2) STORED)")
    metas = {m.name: m for m in load_column_meta(connection, "g")}
    assert [metas[n].hidden for n in "avs"] == [0, 2, 3]
    assert not metas["a"].is_generated and metas["a"].not_null
    assert metas["v"].is_generated and metas["s"].is_generated


def test_database_info(tmp_path: Path):
    path = tmp_path / "info.db"
    writer = sqlite3.connect(path)
    writer.execute("PRAGMA user_version = 7")
    writer.execute("PRAGMA application_id = 42")
    writer.execute("CREATE TABLE big (x)")
    writer.execute("INSERT INTO big VALUES (zeroblob(50000))")
    writer.commit()
    writer.execute("DROP TABLE big")
    writer.commit()
    writer.close()
    opened = open_read_only(str(path)).connection
    info = load_database_info(opened, str(path))
    opened.close()
    assert info.file_size == path.stat().st_size
    assert (info.user_version, info.application_id, info.encoding) == (7, 42, "UTF-8")
    assert info.page_count * info.page_size == info.file_size
    assert info.freelist_count > 0 and info.freelist_bytes == info.freelist_count * info.page_size


# ---------------------------------------------------------------------------
# Formatting
# ---------------------------------------------------------------------------

def test_format_sql_layout():
    source = (
        "select a, count(*) from t left join u on t.id=u.id where a>1 and b between 1 and 2 "
        "or c in (1,2) group by a order by a desc limit 5"
    )
    assert format_sql(source) == (
        "SELECT a,\n"
        "  count(*)\n"
        "FROM t\n"
        "LEFT JOIN u ON t.id = u.id\n"
        "WHERE a > 1\n"
        "  AND b BETWEEN 1 AND 2\n"
        "  OR c IN (1, 2)\n"
        "GROUP BY a\n"
        "ORDER BY a DESC\n"
        "LIMIT 5"
    )


@pytest.mark.parametrize("source", [
    "select 'from  where', \"select\", [a b], `x` from t -- select me\nwhere a = -1 and b = x'AB'",
    "with c as (select 1 union all select x+1 from c) select * from c where x in (select 2)",
    "select case when a and b then 1 else 2 end as r /* keep   this */ from t; select 2",
    "select a->>'$.b', t.\"from\", -a - -b, cast(a as text), 1.5e-3, :p, ?2 from t",
    "insert into t (a, b) values (1, 2)",
    "select a is not distinct from b from t",
    "explain query plan select 1",
])
def test_format_sql_keeps_tokens_and_is_idempotent(source):
    formatted = format_sql(source)
    strip = lambda sql: [t.text.lower() for t in tokenize_sql(sql)]  # noqa: E731
    assert strip(formatted) == strip(source)
    assert format_sql(formatted) == formatted


def test_format_sql_leaves_unterminated_text_alone():
    assert format_sql("select 'abc  from t") == "select 'abc  from t"


# ---------------------------------------------------------------------------
# Export
# ---------------------------------------------------------------------------

def test_markdown_export_escapes_cells(tmp_path):
    out = tmp_path / "o.md"
    assert export_to_markdown(str(out), ["a|b", "c"], [(None, b"12"), ("x\ny", "<i>|\\")]) == 2
    assert out.read_text(encoding="utf-8").splitlines() == [
        "| a\\|b | c |",
        "| --- | --- |",
        "| NULL | BLOB (2 B) |",
        "| x<br>y | &lt;i>\\|\\\\ |",
    ]


def test_selected_rows_export(tmp_path):
    out = tmp_path / "o.csv"
    rows = [(1,), (2,), (3,)]
    assert export_selected_rows("csv", str(out), "t", ["a"], rows, [2, 0, 2, 9]) == 2
    assert out.read_text(encoding="utf-8").split() == ["a", "1", "3"]
    with pytest.raises(ValueError):
        export_selected_rows("xml", str(out), "t", ["a"], rows, [0])


def test_stream_rows_with_filters_and_sorts(tmp_path):
    path = tmp_path / "s.db"
    writer = sqlite3.connect(path)
    writer.execute("CREATE TABLE t (a, b)")
    writer.executemany("INSERT INTO t VALUES (?, ?)", [(i % 2, i) for i in range(6)])
    writer.commit()
    writer.close()
    headers, rows = stream_table_rows(
        str(path), "t", sorts=[SortSpec("a", False), SortSpec("b", False)],
        conditions=[FilterCondition("b", FilterOp.GT, 0)], raw_where="b < 5",
    )
    assert headers == ["a", "b"]
    assert [r[1] for r in rows] == [3, 1, 4, 2]
