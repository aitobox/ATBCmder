"""Find the next or previous section of a text document."""
from __future__ import annotations

import re
from typing import Optional

from PySide6.QtGui import QTextBlock

from .log_levels import line_level

_HEADING = re.compile(
    r"#{1,6} |\[[^\]]+\]\s*$"  # Markdown, INI
    r"|\s*(?:(?:export|default|public|private|protected|internal|static|abstract|final|async|pub(?:\([^)]*\))?)\s+)*"
    r"(?:class|def|func|fn|function|interface|struct|enum|impl|trait|module|namespace)\s+\w")


def is_section_start(block: QTextBlock, *, log: bool) -> bool:
    """A heading, a definition or an unindented paragraph; in logs, the first line of a problem."""
    text = block.text()
    previous = block.previous()
    if log:
        return line_level(text) in ("ERROR", "WARN") and not (
            previous.isValid() and line_level(previous.text()) == line_level(text))
    if not text.strip():
        return False
    if _HEADING.match(text[:200]):
        return True
    return not text[0].isspace() and (not previous.isValid() or not previous.text().strip())


def find_section(block: QTextBlock, step: int, *, log: bool = False) -> Optional[QTextBlock]:
    """The closest visible section start after *block*, or before it when *step* is negative."""
    block = block.next() if step > 0 else block.previous()
    while block.isValid():
        if block.isVisible() and is_section_start(block, log=log):
            return block
        block = block.next() if step > 0 else block.previous()
    return None
