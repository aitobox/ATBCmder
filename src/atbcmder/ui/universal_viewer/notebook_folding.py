"""Which parts of a notebook are folded, and how folded text is cut."""
from __future__ import annotations

import html
import re
from dataclasses import dataclass, field
from typing import Optional

from atbcmder.core.i18n import safe_tr, tr

#: Longer outputs are cut until the user asks for all of them.
FOLD_LINES = 40
FOLD_CHARS = 8_000
#: Lines that stay visible of a cut output.
KEPT_LINES = 20

_LINK_RE = re.compile(r"^nb-(fold|more)-(\d+)(?:-(\d+))?$")


@dataclass
class NotebookFolding:
    """Collapsed cells by index, and outputs shown in full by cell and position."""

    collapsed: set[int] = field(default_factory=set)
    expanded_outputs: set[tuple[int, int]] = field(default_factory=set)
    #: Set once the whole text is needed, for example for a search.
    expand_all_outputs: bool = False

    def toggle(self, anchor: str) -> Optional[int]:
        """Apply a click on the fold link to *anchor*; the index of the changed cell, or None."""
        match = _LINK_RE.match(anchor)
        if match is None:
            return None
        cell = int(match.group(2))
        if match.group(1) == "fold":
            self.collapsed ^= {cell}
        elif match.group(3) is not None:
            self.expanded_outputs ^= {(cell, int(match.group(3)))}
        return cell

    def heading(self, cell: int, label: str) -> str:
        """Link that folds or unfolds *cell*; *label* is plain text."""
        arrow = "▸" if cell in self.collapsed else "▾"
        return f'<a class="fold" href="#nb-fold-{cell}">{arrow} {html.escape(label)}</a>'

    def cut(self, text: str, cell: int, output: int) -> tuple[str, str]:
        """The visible part of an output, and the HTML of the link to the rest."""
        total = text.count("\n") + 1
        if self.expand_all_outputs or (total <= FOLD_LINES and len(text) <= FOLD_CHARS):
            return text, ""
        if (cell, output) in self.expanded_outputs:
            label = "▾ " + tr("Show less")
        else:
            label = "▸ " + safe_tr("Show all %d lines", total)
            text = "\n".join(text.split("\n", KEPT_LINES)[:KEPT_LINES])[:FOLD_CHARS]
        link = f'<a class="fold" href="#nb-more-{cell}-{output}">{html.escape(label)}</a>'
        return text, f'<p class="fold-more">{link}</p>'
