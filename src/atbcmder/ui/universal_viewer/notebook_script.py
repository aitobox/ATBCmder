"""Read Python scripts divided into cells by ``# %%`` comments as notebooks.

This is the format that VS Code, Spyder, PyCharm and Jupytext share.  A marker may
carry a title and the type of its cell: ``# %% Load the data`` or ``# %% [markdown]``.
"""
from __future__ import annotations

import re

from .notebook_helpers import NotebookCellData, ParsedNotebook

_MARKER_RE = re.compile(r"^#[ \t]*%%+[ \t]*(?P<rest>.*)$")
_TYPE_RE = re.compile(r"\[(?P<type>markdown|md|raw|code)\]", re.IGNORECASE)
_METADATA_RE = re.compile(r"""\s*(?:\{.*\}|\w+\s*=\s*(?:"[^"]*"|\[.*?\]|\S+))\s*$""")
_DOCSTRING_RE = re.compile(r'^[ \t]*[rR]?("""|\'\'\')(.*?)\1[ \t]*$', re.DOTALL)
_COMMENT_RE = re.compile(r"^[ \t]*#[ \t]?")


def parse_cell_script(text: str) -> ParsedNotebook:
    """Split a percent script into cells; text before the first marker is a code cell."""
    cells: list[NotebookCellData] = []
    kind, title, lines = "code", "", []

    def finish() -> None:
        source = "\n".join(lines).strip("\n")
        if not source.strip() and not title:
            return
        if kind != "code":
            source = _uncomment(source)
        if kind == "markdown" and title:
            source = f"## {title}\n\n{source}"
        cells.append(NotebookCellData(index=len(cells), cell_type=kind, source=source, title=title))

    for line in text.splitlines():
        marker = _MARKER_RE.match(line)
        if marker is None:
            lines.append(line)
            continue
        finish()
        rest = marker.group("rest")
        declared = _TYPE_RE.search(rest)
        name = declared.group("type").lower() if declared else "code"
        kind = {"md": "markdown"}.get(name, name)
        rest = _TYPE_RE.sub("", rest, count=1)
        while _METADATA_RE.search(rest):
            rest = _METADATA_RE.sub("", rest, count=1)
        title, lines = rest.strip(), []
    finish()

    return ParsedNotebook(
        kernel_name="Python",
        language="python",
        cells=cells,
        code_count=sum(1 for cell in cells if cell.cell_type == "code"),
        markdown_count=sum(1 for cell in cells if cell.cell_type == "markdown"),
    )


def _uncomment(source: str) -> str:
    """The text of a Markdown or raw cell, written as comments or as one string."""
    docstring = _DOCSTRING_RE.match(source.strip())
    if docstring is not None:
        return docstring.group(2).strip("\n")
    return "\n".join(_COMMENT_RE.sub("", line) for line in source.splitlines())
