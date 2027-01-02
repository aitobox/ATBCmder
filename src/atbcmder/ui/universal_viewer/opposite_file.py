"""Finds the file that the viewed one can be compared with: the one under the other panel's cursor."""
from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any, Optional

from atbcmder.core.i18n import tr


@dataclass(frozen=True)
class OppositeFile:
    """*path* is empty when there is nothing to compare with, and *reason* then says why."""

    path: str = ""
    reason: str = ""
    #: The viewed file belongs to the left panel, so it is shown on the left.
    viewed_is_left: bool = True


def _shows_folder(panel: Any, folder: str) -> bool:
    model = panel.current_model() if panel is not None else None
    shown = str(getattr(model, "current_path", "") or "")
    return bool(shown) and os.path.normpath(shown) == os.path.normpath(folder)


def find_opposite_file(host: Optional[object], viewed: str, local_copy: str) -> OppositeFile:
    """*host* is the main window, *viewed* the path or URI of the file and *local_copy* its content."""
    left, right = getattr(host, "left_panel", None), getattr(host, "right_panel", None)
    cursor_file = getattr(host, "_get_panel_cursor_file", None)
    nothing = tr("Put the cursor on a file in the opposite panel to compare with it.")
    if left is None or right is None or not callable(cursor_file) or not os.path.isfile(local_copy):
        return OppositeFile(reason=nothing)
    folder = os.path.dirname(viewed)
    in_left, in_right = _shows_folder(left, folder), _shows_folder(right, folder)
    # The active panel decides when both or none of them show the folder of the file.
    viewed_is_left = in_left if in_left != in_right else getattr(host, "active_panel", left) is left
    path = str(cursor_file(right if viewed_is_left else left) or "")
    if "://" in path:
        return OppositeFile(reason=tr("Compare by contents currently only supports local files."))
    if not path or not os.path.isfile(path) or os.path.samefile(path, local_copy):
        return OppositeFile(reason=nothing)
    return OppositeFile(path, "", viewed_is_left)
