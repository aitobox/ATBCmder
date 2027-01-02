"""Folding cells and outputs, ``# %%`` scripts, rich outputs and large notebooks."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import QUrl

from atbcmder.core.file_type_registry import PanelId, resolve_viewer_panel
from atbcmder.ui.universal_viewer.notebook_helpers import parse_notebook_file, render_notebook
from atbcmder.ui.universal_viewer.notebook_panel import NotebookPanel
from atbcmder.ui.universal_viewer.notebook_script import parse_cell_script
from tests.viewer._loading import wait_loaded

LONG = "\n".join(f"row {i}" for i in range(300))

SCRIPT = '''#!/usr/bin/env python
"""Docs."""
import os

# %% [markdown]
# # Heading
# Some *text*
#
#     indented

# %% Load the data
x = 1
# a comment, not a cell

# %% [md] tags=["a"]
"""
String cell
"""

#%%
print(x)
# %%
'''


def _code(source: str, *outputs: dict[str, Any]) -> dict[str, Any]:
    return {"cell_type": "code", "execution_count": 1, "source": source, "outputs": list(outputs)}


def _stream(text: str) -> dict[str, Any]:
    return {"output_type": "stream", "name": "stdout", "text": text}


def _display(**data: Any) -> dict[str, Any]:
    return {"output_type": "display_data", "data": {k.replace("__", "/"): v for k, v in data.items()}}


def _write(path: Path, *cells: dict[str, Any]) -> str:
    path.write_text(json.dumps({"metadata": {}, "cells": list(cells)}), encoding="utf-8")
    return str(path)


@pytest.fixture
def panel(qtbot) -> NotebookPanel:
    widget = NotebookPanel()
    qtbot.addWidget(widget)
    widget.resize(800, 500)
    widget.show()
    return widget


def _click(panel: NotebookPanel, link: str) -> str:
    panel.browser.anchorClicked.emit(QUrl(link))
    return panel.browser.toPlainText()


# -- folding ----------------------------------------------------------------

def test_long_output_is_cut_until_asked_for(panel, tmp_path) -> None:
    panel.load(_write(tmp_path / "a.ipynb", _code("first", _stream("short")), _code("print()", _stream(LONG))))
    text = panel.browser.toPlainText()
    assert "row 19" in text and "row 20" not in text and "300" in text
    assert "row 299" in _click(panel, "#nb-more-1-0")
    assert _click(panel, "#nb-more-1-0") == text


def test_expanded_output_can_be_folded_by_link(panel, tmp_path) -> None:
    panel.load(_write(tmp_path / "a.ipynb", _code("print()", _stream(LONG))))
    _click(panel, "#nb-more-0-0")
    assert "#nb-more-0-0" in panel.browser.toHtml()


def test_single_endless_line_is_cut(panel, tmp_path) -> None:
    panel.load(_write(tmp_path / "a.ipynb", _code("x", _stream("y" * 200_000))))
    assert len(panel.browser.toPlainText()) < 20_000


def test_cells_fold_to_one_line_and_back(panel, tmp_path) -> None:
    panel.load(_write(
        tmp_path / "a.ipynb",
        {"cell_type": "markdown", "source": "# Title\n\nbody one"},
        _code("value = 2\nmore()", _stream("out two")),
        {"cell_type": "markdown", "source": "last\n\nbody three"}))
    whole = panel.browser.toPlainText()
    for cell, gone in ((0, "body one"), (1, "out two"), (2, "body three")):
        folded = _click(panel, f"#nb-fold-{cell}")
        assert gone not in folded
        others = {"body one", "out two", "body three"} - {gone}
        assert all(text in folded for text in others)
        assert _click(panel, f"#nb-fold-{cell}") == whole


def test_fold_keeps_the_scroll_position(panel, tmp_path, qtbot) -> None:
    cells = [_code(f"a = {i}\nb = 1", _stream("x\n" * 10)) for i in range(20)]
    panel.load(_write(tmp_path / "a.ipynb", *cells))
    wait_loaded(panel)
    bar = panel.browser.verticalScrollBar()
    bar.setValue(bar.maximum() // 2)
    before = bar.value()
    _click(panel, "#nb-fold-15")
    assert bar.value() == before


def test_unknown_links_do_nothing(panel, tmp_path) -> None:
    panel.load(_write(tmp_path / "a.ipynb", _code("x\ny")))
    text = panel.browser.toPlainText()
    for link in ("#nb-fold-99", "#nb-fold-", "#nb-more-0", "https://example.com/#nb-fold-0", "#other"):
        assert _click(panel, link) == text


def test_search_reaches_folded_text(panel, tmp_path) -> None:
    panel.load(_write(tmp_path / "a.ipynb", _code("a\nb", _stream(LONG)), _code("hidden_name\nc")))
    _click(panel, "#nb-fold-1")
    panel.show_search_bar()
    text = panel.browser.toPlainText()
    assert "row 299" in text and "hidden_name\n" in text.replace("\u2029", "\n")


def test_export_is_complete_and_has_no_fold_links(panel, tmp_path) -> None:
    panel.load(_write(tmp_path / "a.ipynb", _code("a\nb", _stream(LONG))))
    _click(panel, "#nb-fold-0")
    target = tmp_path / "out.html"
    assert panel.export_to_html(str(target))
    page = target.read_text(encoding="utf-8")
    assert "row 299" in page and "#nb-fold" not in page and "#nb-more" not in page


def test_loading_another_file_forgets_the_folds(panel, tmp_path) -> None:
    first = _write(tmp_path / "a.ipynb", _code("a\nb", _stream("seen")))
    panel.load(first)
    _click(panel, "#nb-fold-0")
    panel.load(first)
    assert "seen" in panel.browser.toPlainText()


# -- outputs ----------------------------------------------------------------

@pytest.mark.parametrize("output, name", [
    (_display(**{"application__vnd.plotly.v1+json": {}, "text__plain": "Figure()"}), "Plotly"),
    (_display(**{"application__vnd.jupyter.widget-view+json": {}, "text__plain": "IntSlider()"}), "ipywidgets"),
    (_display(text__html="<div></div><script>Bokeh.embed()</script>"), "Bokeh"),
    (_display(text__html="<script>go()</script>"), "JavaScript"),
])
def test_interactive_output_is_explained(panel, tmp_path, output, name) -> None:
    panel.load(_write(tmp_path / "a.ipynb", _code("fig", output)))
    text = panel.browser.toPlainText()
    assert name in text and "Jupyter" in text
    assert "<script" not in panel._last_cards_html


def test_plain_html_output_has_no_notice(panel, tmp_path) -> None:
    panel.load(_write(tmp_path / "a.ipynb", _code("df", _display(text__html="<table><tr><td>7</td></tr></table>"))))
    text = panel.browser.toPlainText()
    assert "7" in text and "Jupyter" not in text


def test_latex_and_markdown_outputs(panel, tmp_path) -> None:
    panel.load(_write(
        tmp_path / "a.ipynb",
        _code("expr", _display(text__latex=r"$\displaystyle \alpha \leq 2$", text__plain="plain")),
        _code("md", _display(text__markdown="**bold** <script>x()</script>", text__plain="plain"))))
    text = panel.browser.toPlainText()
    assert "α" in text and "≤" in text and "$" not in text and "plain" not in text
    assert "bold" in text and "**" not in text and "<script" not in panel._last_cards_html


# -- scripts ----------------------------------------------------------------

def test_percent_script_cells() -> None:
    cells = parse_cell_script(SCRIPT).cells
    assert [(c.cell_type, c.title) for c in cells] == [
        ("code", ""), ("markdown", ""), ("code", "Load the data"), ("markdown", ""), ("code", "")]
    assert cells[1].source == "# Heading\nSome *text*\n\n    indented"
    assert cells[2].source == "x = 1\n# a comment, not a cell"
    assert cells[3].source == "String cell"
    assert [c.index for c in cells] == list(range(5))


@pytest.mark.parametrize("content, expected", [
    ("x = 1\n# %%\ny = 2\n", PanelId.NOTEBOOK),
    ("# %% Title\n", PanelId.NOTEBOOK),
    ("#%%\r\nx = 1\r\n", PanelId.NOTEBOOK),
    ("x = 1\n", PanelId.TEXT),
    ("    # %% inside a block\n", PanelId.TEXT),
    ("print('# %%')\n", PanelId.TEXT),
    ("# %%time is a magic\n", PanelId.TEXT),
])
def test_only_scripts_with_cells_open_as_notebook(tmp_path, content, expected) -> None:
    path = tmp_path / "a.py"
    path.write_bytes(content.encode())
    assert resolve_viewer_panel(str(path)).panel is expected


def test_marker_in_another_language_stays_text(tmp_path) -> None:
    path = tmp_path / "a.txt"
    path.write_text("# %%\n", encoding="utf-8")
    assert resolve_viewer_panel(str(path)).panel is PanelId.TEXT


def test_script_in_the_panel(panel, tmp_path) -> None:
    path = tmp_path / "a.py"
    path.write_bytes("# -*- coding: latin-1 -*-\n# %% [markdown]\n# # Größe\n# %% Run\nx = 1\n".encode("latin-1"))
    panel.load(str(path))
    text = panel.browser.toPlainText()
    assert "Größe" in text and "Run" in text and "x = 1" in text
    assert panel._default_export_name(".py") != path.name


def test_empty_script(panel, tmp_path) -> None:
    path = tmp_path / "a.py"
    path.write_text("# %%\n", encoding="utf-8")
    panel.load(str(path))
    assert panel.is_loaded


# -- large notebooks --------------------------------------------------------

def _large(tmp_path: Path) -> str:
    cells = []
    for i in range(60):
        cells.append({"cell_type": "markdown", "source": f"## Part {i}\n\n- one\n- two"})
        cells.append(_code(f"run({i})\n" + "pass\n" * 30, _stream("z" * 600)))
    return _write(tmp_path / "big.ipynb", *cells)


def test_large_notebook_shows_everything_once(panel, tmp_path, qtbot) -> None:
    path = _large(tmp_path)
    panel.load(path, async_load=True)
    assert panel.is_loading
    wait_loaded(panel)
    text = panel.browser.toPlainText()
    assert all(text.count(f"run({i})") == 1 for i in range(60))
    assert panel.outline_tree.topLevelItemCount() > 0
    folded = _click(panel, "#nb-fold-119")
    assert folded.count("run(59)") == 1 and folded.count("z" * 600) == 59


def test_switching_files_drops_the_large_one(panel, tmp_path, qtbot) -> None:
    panel.load(_large(tmp_path), async_load=True)
    panel.load(_write(tmp_path / "b.ipynb", _code("only_this")))
    qtbot.wait(300)
    text = panel.browser.toPlainText()
    assert "only_this" in text and "run(" not in text


def test_render_without_folding_shows_all(tmp_path) -> None:
    parsed = parse_notebook_file(_write(tmp_path / "a.ipynb", _code("a\nb", _stream(LONG))))
    rendered = render_notebook(parsed, dark=False)
    assert "row 299" in rendered.cards_html and "#nb-" not in rendered.cards_html
