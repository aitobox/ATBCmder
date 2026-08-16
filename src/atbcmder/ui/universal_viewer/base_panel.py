"""
BaseViewerPanel — abstract base class for all universal viewer panels.

All concrete viewer panels (TextPanel, ImagePanel, etc.) inherit from this.
"""
from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QWidget


class BaseViewerPanel(QWidget):
    """Abstract base class for viewer panels in the Universal Viewer.

    Subclasses must:
    - Declare ``SUPPORTED_EXTENSIONS`` (frozenset of lowercase dot-prefixed strings).
    - Override :meth:`load` to display file content.
    - Optionally override :meth:`get_search_widget` and :meth:`cleanup`.
    """

    #: Emitted when the panel requests the viewer to advance to the next file (e.g. slideshow)
    request_next_file = Signal()

    #: File extensions this panel handles, e.g. frozenset({".txt", ".log"}).
    SUPPORTED_EXTENSIONS: frozenset[str] = frozenset()

    #: Third-party PyPI packages required by this panel (for diagnostics/install hints).
    REQUIRED_PACKAGES: list[str] = []

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._is_loaded: bool = False

    @property
    def is_loaded(self) -> bool:
        """Return True if this panel has loaded its content."""
        return self._is_loaded

    def load(self, filepath: str) -> None:
        """Load and display the file at *filepath*.

        Must be overridden by every concrete panel.

        Args:
            filepath: Absolute path to the file to display.

        Raises:
            NotImplementedError: Always, if not overridden.
        """
        raise NotImplementedError(
            f"{type(self).__name__} must implement load(filepath)"
        )

    def get_search_widget(self) -> QWidget | None:
        """Return a search/toolbar widget to embed in the viewer, or ``None``.

        The Universal Viewer host may call this to add panel-specific search UI
        below the toolbar.  The default implementation returns ``None`` (no search).
        """
        return None

    def cleanup(self) -> None:
        """Release resources held by this panel.

        Called when the viewer is closed or switches to a different panel.
        Subclasses should stop media playback, delete temp files, etc.
        The default implementation is a no-op.
        """
        pass
