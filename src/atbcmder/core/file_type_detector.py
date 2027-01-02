"""File type checks for viewer compatibility and system default fallback.

Thin compatibility layer over :mod:`atbcmder.core.file_type_registry`, which
owns the extension tables and content sniffing.
"""
from __future__ import annotations

from atbcmder.core.file_type_registry import (
    KNOWN_BINARY_EXTENSIONS,
    TEXT_EXTENSIONS,
    PanelId,
    resolve_viewer_panel,
)


def is_known_binary_extension(ext: str) -> bool:
    """Return True if *ext* is in the explicit binary/unsupported blacklist."""
    return ext.lower() in KNOWN_BINARY_EXTENSIONS


def is_known_text_extension(ext: str) -> bool:
    """Return True if *ext* is in the recognized text/source code whitelist."""
    return ext.lower() in TEXT_EXTENSIONS


def is_viewer_supported(filepath: str, *, programs: bool = False) -> bool:
    """Whether ATBCmder's built-in viewers render *filepath* meaningfully.

    False for installers, compiled binaries and unknown binary content, which
    the built-in viewer could only show as hex. With *programs*, True for programs
    and libraries too: looking at one (F3) shows its headers, opening it (Enter) does not.
    """
    if not filepath:
        return False
    resolution = resolve_viewer_panel(filepath)
    return resolution.viewable or programs and resolution.panel is PanelId.EXECUTABLE
