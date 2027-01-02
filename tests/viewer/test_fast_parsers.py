"""Fast parsers of the viewer and the readers that replace them when they are missing."""
from __future__ import annotations

import datetime as dt
import json
import sys
import zipfile
from pathlib import Path

import openpyxl
import pytest
from pytestqt.qtbot import QtBot

from atbcmder.ui.universal_viewer import markdown_engine
from atbcmder.ui.universal_viewer.data_parser import format_raw_source, parse_data_bytes
from atbcmder.ui.universal_viewer.markdown_renderer import render_markdown
from atbcmder.ui.universal_viewer.spreadsheet_panel import SpreadsheetPanel
from atbcmder.ui.universal_viewer.workbook_reader import (
    CalamineReader,
    MissingReaderError,
    OpenpyxlReader,
    open_workbook,
    read_formulas,
)
from atbcmder.utils import fast_json
from tests.viewer._loading import wait_loaded
from tests.viewer._xlsb import write_xlsb


@pytest.fixture
def no_accelerators(monkeypatch: pytest.MonkeyPatch):
    """Make every optional parser fail to import."""
    for name in ("python_calamine", "msgspec", "msgspec.json", "markdown_it", "mdit_py_plugins"):
        monkeypatch.setitem(sys.modules, name, None)
    caches = (fast_json._msgspec_json, markdown_engine._parser)
    for cached in caches:
        cached.cache_clear()
    yield
    for cached in caches:
        cached.cache_clear()


# --- spreadsheets ---------------------------------------------------------


def _write_workbook(path: Path) -> None:
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = "Data"
    sheet["B2"] = 1
    sheet["C2"] = 2.5
    sheet["D2"] = dt.datetime(2024, 1, 2)
    sheet["E2"] = dt.datetime(2024, 1, 2, 3, 4, 5)
    sheet["F2"] = True
    sheet["G2"] = "text"
    sheet["B3"] = "=B2*2"
    book.create_sheet("Empty")
    book.save(path)


EXPECTED_ROW = ["", "1", "2.5", "2024-01-02", "2024-01-02 03:04:05", "TRUE", "text"]


@pytest.mark.parametrize("reader_class", [CalamineReader, OpenpyxlReader])
def test_readers_agree_on_cell_text_and_position(tmp_path: Path, reader_class: type) -> None:
    path = tmp_path / "book.xlsx"
    _write_workbook(path)
    reader = reader_class(str(path))
    try:
        assert reader.sheet_names == ["Data", "Empty"]
        rows = list(reader.rows("Data"))
        assert not any(rows[0])
        assert rows[1] == EXPECTED_ROW
        assert list(reader.rows("Empty")) in ([], [[]])
    finally:
        reader.close()


def test_xlsx_opens_without_calamine(tmp_path: Path, no_accelerators: None) -> None:
    path = tmp_path / "book.xlsx"
    _write_workbook(path)
    reader = open_workbook(str(path), ".xlsx")
    assert isinstance(reader, OpenpyxlReader)
    assert list(reader.rows("Data"))[1] == EXPECTED_ROW
    reader.close()
    with pytest.raises(MissingReaderError):
        open_workbook(str(path), ".xlsb")


def test_xlsb_sheets_open_in_the_panel(qtbot: QtBot, tmp_path: Path) -> None:
    path = tmp_path / "book.xlsb"
    write_xlsb(path, {"One": [["name", 1.5], ["x", 2.0]], "Two": [["other"]]})
    panel = SpreadsheetPanel()
    qtbot.addWidget(panel)
    panel.load(str(path))
    wait_loaded(panel)
    model = panel.table_view.model()
    assert [model.index(r, c).data() for r in range(2) for c in range(2)] == ["name", "1.5", "x", "2"]
    panel.tab_bar.setCurrentIndex(1)
    assert panel.table_view.model().index(0, 0).data() == "other"
    panel.cleanup()


def test_xlsb_without_its_reader_shows_a_message(
    qtbot: QtBot, tmp_path: Path, no_accelerators: None
) -> None:
    path = tmp_path / "book.xlsb"
    write_xlsb(path, {"One": [["name"]]})
    panel = SpreadsheetPanel()
    qtbot.addWidget(panel)
    panel.load(str(path))
    assert not panel.error_banner.isHidden()
    panel.cleanup()


def test_large_workbook_switches_sheets_and_adds_formulas_in_the_background(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "book.xlsx"
    book = openpyxl.Workbook()
    book.active.title = "First"
    book.active.append([1, "=A1+1"])
    book.create_sheet("Second").append(["second", "=LEN(A1)"])
    book.save(path)
    monkeypatch.setattr(SpreadsheetPanel, "ASYNC_LOAD_THRESHOLD", 1)
    monkeypatch.setattr(SpreadsheetPanel, "INLINE_FORMULA_BYTES", 0)
    panel = SpreadsheetPanel()
    qtbot.addWidget(panel)
    panel.load(str(path))
    wait_loaded(panel)
    qtbot.waitUntil(lambda: panel.table_view.model().get_formula(0, 1) == "=A1+1")

    panel.tab_bar.setCurrentIndex(1)
    assert panel.is_loading
    wait_loaded(panel)
    assert panel.table_view.model().index(0, 0).data() == "second"
    qtbot.waitUntil(lambda: panel.table_view.model().get_formula(0, 1) == "=LEN(A1)")
    panel.cleanup()
    assert panel._reader is None


def test_shared_formulas_move_with_their_cells(tmp_path: Path) -> None:
    plain, path = tmp_path / "plain.xlsx", tmp_path / "shared.xlsx"
    book = openpyxl.Workbook()
    for row in range(1, 4):
        book.active.append([row, f"=A{row}*$A$1"])
    book.save(plain)
    # Excel stores a filled-down formula once; openpyxl cannot write that form.
    with zipfile.ZipFile(plain) as source, zipfile.ZipFile(path, "w") as target:
        for name in source.namelist():
            data = source.read(name)
            if name.endswith("sheet1.xml"):
                data = data.replace(b"<f>A1*$A$1</f>", b'<f t="shared" ref="B1:B3" si="0">A1*$A$1</f>')
                for row in (b"2", b"3"):
                    data = data.replace(b"<f>A" + row + b"*$A$1</f>", b'<f t="shared" si="0"/>')
                assert data.count(b'si="0"') == 3
            target.writestr(name, data)
    assert read_formulas(str(path), ".xlsx", "Sheet") == {
        (0, 1): "=A1*$A$1", (1, 1): "=A2*$A$1", (2, 1): "=A3*$A$1"}
    assert read_formulas(str(path), ".xlsx", "Sheet", max_rows=2) == {
        (0, 1): "=A1*$A$1", (1, 1): "=A2*$A$1"}
    assert read_formulas(str(path), ".xlsx", "Missing") == {}


def test_read_formulas_stops_when_cancelled(tmp_path: Path) -> None:
    path = tmp_path / "book.xlsx"
    _write_workbook(path)
    assert read_formulas(str(path), ".xlsx", "Data") == {(2, 1): "=B2*2"}

    def _cancel() -> None:
        raise InterruptedError

    with pytest.raises(InterruptedError):
        read_formulas(str(path), ".xlsx", "Data", check=_cancel)


# --- JSON and YAML --------------------------------------------------------

JSON_CASES = [
    '{"a": [1, 2.5, null, true], "b": "中文"}',
    "[NaN, Infinity, -Infinity]",
    "[123456789012345678901234567890, 18446744073709551615, -9223372036854775808]",
    r'["\ud800"]',
    "[" * 1500 + "]" * 1500,
]


@pytest.mark.parametrize("payload", JSON_CASES)
def test_fast_json_reads_what_the_standard_library_reads(payload: str) -> None:
    try:
        expected = json.loads(payload)
    except RecursionError:
        with pytest.raises(RecursionError):
            fast_json.loads(payload)
        return
    actual = fast_json.loads(payload)
    assert repr(actual) == repr(expected)  # repr: NaN is not equal to itself


def test_invalid_json_reports_line_and_column() -> None:
    with pytest.raises(json.JSONDecodeError, match="line 2 column 1"):
        fast_json.loads('{"a": 1,\n}')


@pytest.mark.parametrize("payload", JSON_CASES[:3])
def test_raw_source_is_the_same_without_msgspec(
    payload: str, request: pytest.FixtureRequest
) -> None:
    fast = format_raw_source(payload.encode(), ".json")
    request.getfixturevalue("no_accelerators")
    assert format_raw_source(payload.encode(), ".json") == fast


def test_yaml_builds_plain_types_only() -> None:
    parsed, _, _ = parse_data_bytes(b"a: 1\nb: 2024-01-02\n---\n- x\n", ".yaml")
    assert parsed == {"Document 1": {"a": 1, "b": dt.date(2024, 1, 2)}, "Document 2": ["x"]}
    with pytest.raises(Exception, match="python/object"):
        parse_data_bytes(b"!!python/object/apply:os.system ['true']", ".yaml")


# --- Markdown -------------------------------------------------------------

DOCUMENT = """---
title: T
---
Setext title
over two lines
===

# ATX `code` & more {#custom}

> # quoted

```
# not a heading
```

## 中文 标题
## Usage
## Usage ##

| a | b |
|---|:-:|
| 1 | 2 | extra |

- [x] ~~done~~
- [ ] todo

Note[^1].

[^1]: Footnote text
"""


def _flatten(tokens: list[dict]) -> list[dict]:
    return [t for token in tokens for t in (token, *_flatten(token["children"]))]


def test_headings_have_exact_lines_and_linkable_anchors() -> None:
    rendered = render_markdown(DOCUMENT)
    tokens = _flatten(rendered.toc_tokens)
    lines = DOCUMENT.splitlines()
    assert [(t["name"], t["id"], lines[t["line"] - 1]) for t in tokens] == [
        ("Setext title over two lines", "setext-title-over-two-lines", "Setext title"),
        ("ATX code & more", "custom", "# ATX `code` & more {#custom}"),
        ("中文 标题", "中文-标题", "## 中文 标题"),
        ("Usage", "usage", "## Usage"),
        ("Usage", "usage-1", "## Usage ##"),
    ]
    for token in tokens:
        assert f'id="{token["id"]}"' in rendered.body_html
    assert "{#custom}" not in rendered.body_html


@pytest.mark.parametrize("fast", [True, False])
def test_github_syntax_renders_with_either_engine(fast: bool, request: pytest.FixtureRequest) -> None:
    if not fast:
        request.getfixturevalue("no_accelerators")
    html = render_markdown(DOCUMENT).body_html
    assert "<table>" in html and "<td>1</td>" in html
    assert "<del>done</del>" in html
    assert html.count('type="checkbox"') == 2 and "☑" in html and "☐" in html
    assert "Footnote text" in html and "[^1]" not in html


def test_python_markdown_syntax_still_works() -> None:
    source = "The HTML spec\n\n*[HTML]: Hyper Text Markup Language\n"
    assert not markdown_engine.can_use_fast_engine(source)
    assert '<abbr title="Hyper Text Markup Language">HTML</abbr>' in render_markdown(source).body_html


@pytest.mark.parametrize("source", [
    "```python\n<script>alert(1)</script>\n```",
    "```\"><img/onerror=alert(1)>\nx\n```",
    '<pre><code class="language-python">&lt;script&gt;x&lt;/script&gt;<img src=x onerror=a></code></pre>',
    "# <img src=x onerror=alert(1)> {#\"onclick=1}",
    "[x](javascript:alert(1)) <a href='javascript:1'>y</a>",
])
def test_code_and_raw_html_stay_harmless(source: str) -> None:
    html = render_markdown(source).body_html.lower()
    assert "<script" not in html
    assert "onerror=a" not in html.replace("&quot;", '"') or "<img" not in html
    assert "href=\"javascript" not in html
