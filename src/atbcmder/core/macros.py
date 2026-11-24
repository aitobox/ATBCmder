"""Macro expansion utilities for external commands."""
from __future__ import annotations

import os
import re

_MACRO_RE = re.compile(r"%([ptfd])")


def expand_macros(template: str, active_panel_path: str, target_panel_path: str, selected_file_name: str) -> str:
    """Expands macros in an external command string in a single pass."""
    d_path = os.path.join(active_panel_path, selected_file_name) if selected_file_name else active_panel_path
    mapping = {
        "%p": active_panel_path,
        "%t": target_panel_path,
        "%f": selected_file_name,
        "%d": d_path,
    }
    return _MACRO_RE.sub(lambda match: mapping[match.group(0)], template)
