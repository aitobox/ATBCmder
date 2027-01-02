"""
BaseViewerPanel — abstract base class for all universal viewer panels.

All concrete viewer panels (TextPanel, ImagePanel, etc.) inherit from this.
The class defines the explicit capability contract the Universal Viewer host
relies on (:class:`ViewerCapabilities` plus standard hooks) instead of probing
panels with ``hasattr``.
"""
from __future__ import annotations

from enum import Flag, auto
from typing import ClassVar, Iterator

from PySide6.QtCore import Signal
from PySide6.QtGui import QAction, QKeyEvent
from PySide6.QtWidgets import QLineEdit, QWidget

from .theme_subscription import ThemeSubscription, ThemeSlot


class ViewerCapabilities(Flag):
    """Features a panel offers to the Universal Viewer chrome."""

    NONE = 0
    #: The panel has a search bar and honours find_next / find_prev.
    SEARCH = auto()
    #: The search honours the case / whole-word / regex options.
    SEARCH_OPTIONS = auto()
    #: zoom_in / zoom_out / reset_zoom do something useful.
    ZOOM = auto()
    #: The viewed content can be handed to the F4 editor.
    EDIT_HANDOFF = auto()
    #: get_toolbar_actions() returns actions for the shared top bar.
    NATIVE_TOOLBAR = auto()
    #: In fullscreen the top bar hides together with the panel's own OSD.
    FULLSCREEN_AUTO_HIDE = auto()


class BaseViewerPanel(QWidget):
    """Abstract base class for viewer panels in the Universal Viewer.

    Subclasses must:
    - Declare ``SUPPORTED_EXTENSIONS`` (frozenset of lowercase dot-prefixed strings).
    - Declare ``CAPABILITIES`` for the features they support.
    - Override :meth:`load` to display file content.
    - Call ``super().cleanup()`` from their own :meth:`cleanup`.
    - Subscribe to theme changes through :meth:`bind_theme` so the
      subscription is dropped automatically.
    """

    #: Emitted when the panel requests the viewer to move to the previous file
    request_prev_file = Signal()

    #: Emitted when the panel requests the viewer to advance to the next file (e.g. slideshow)
    request_next_file = Signal()

    #: Emitted with False when a fullscreen panel hides its OSD and True when it
    #: shows it again; the host mirrors it on the shared top bar.
    chrome_visibility_requested = Signal(bool)

    #: File extensions this panel handles, e.g. frozenset({".txt", ".log"}).
    SUPPORTED_EXTENSIONS: frozenset[str] = frozenset()

    #: Third-party PyPI packages required by this panel (for diagnostics/install hints).
    REQUIRED_PACKAGES: list[str] = []

    #: Features this panel exposes to the viewer chrome.
    CAPABILITIES: ClassVar[ViewerCapabilities] = ViewerCapabilities.NONE

    #: True for light panels a host may park and reuse (see ``panel_pool``).
    REUSABLE: ClassVar[bool] = False

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._is_loaded: bool = False
        self._theme_subscription = ThemeSubscription(self)

    @property
    def is_loaded(self) -> bool:
        """Return True if this panel has loaded its content."""
        return self._is_loaded

    @property
    def is_loading(self) -> bool:
        """True while background work for the latest :meth:`load` is still running."""
        return False

    def supports(self, capability: ViewerCapabilities) -> bool:
        """Return True if this panel declares *capability*."""
        return capability in self.CAPABILITIES

    def load(self, filepath: str) -> None:
        """Load and display the file at *filepath*.

        Must be overridden by every concrete panel.

        Raises:
            NotImplementedError: Always, if not overridden.
        """
        raise NotImplementedError(
            f"{type(self).__name__} must implement load(filepath)"
        )

    def prepare_reuse(self) -> None:
        """Drop everything about the current file so the panel can show another one later.

        Workers are cancelled and search, filters and content are cleared, while the
        widget tree, the theme subscription and the user's view settings stay.
        """
        self.cleanup()
        self.reset_search()
        connect_theme = getattr(self, "_connect_theme_signal", None)
        if callable(connect_theme):
            connect_theme()

    def prefetch_neighbor(self, filepath: str) -> None:
        """Prepare *filepath*, the next or previous file, in the background.

        Called on the GUI thread once the current file is loaded; an override must
        return at once and give way to the next :meth:`load`. Does nothing by default.
        """

    def release_caches(self) -> None:
        """Free memory that only speeds up later actions (no-op by default)."""

    def confirm_close(self) -> bool:
        """Resolve unsaved work before the host closes or replaces this content.

        Return False to keep the panel and its file open.  A panel that saves or
        discards on request must return True when asked again.
        """
        return True

    # ------------------------------------------------------------------
    # Theme subscription
    # ------------------------------------------------------------------

    def bind_theme(self, slot: ThemeSlot) -> bool:
        """Connect *slot* to ``ThemeManager.theme_changed`` until cleanup()."""
        return self._theme_subscription.bind(slot)

    def unbind_theme(self) -> None:
        """Drop every theme subscription made through :meth:`bind_theme`."""
        self._theme_subscription.release()

    # ------------------------------------------------------------------
    # Search hooks
    # ------------------------------------------------------------------

    def get_search_widget(self) -> QWidget | None:
        """Return the panel's search bar widget, or ``None`` when it has none."""
        widget = getattr(self, "search_bar", None)
        return widget if isinstance(widget, QWidget) else None

    def is_search_visible(self) -> bool:
        widget = self.get_search_widget()
        return widget is not None and widget.isVisible()

    def show_search_bar(self) -> None:
        """Show and focus the search bar."""
        widget = self.get_search_widget()
        if widget is None:
            return
        show_and_focus = getattr(widget, "show_and_focus", None)
        if callable(show_and_focus):
            show_and_focus()
        else:
            widget.show()

    def close_search_bar(self) -> None:
        """Hide the search bar through its own close path so highlights clear."""
        widget = self.get_search_widget()
        if widget is None:
            return
        close_search = getattr(widget, "close_search", None)
        if callable(close_search):
            close_search()
        else:
            widget.hide()

    def reset_search(self) -> None:
        """Clear the query, hide the search bar and empty filter fields."""
        widget = self.get_search_widget()
        if widget is not None:
            clear_search = getattr(widget, "clear_search", None)
            if callable(clear_search):
                clear_search()
            widget.hide()
        for name in ("filter_edit", "outline_filter_edit"):
            field = getattr(self, name, None)
            if isinstance(field, QLineEdit):
                field.clear()

    def handle_escape(self) -> bool:
        """Consume Escape for panel-local state; return True when handled.

        Closes a visible search bar (through its own close path so search
        highlights are cleared) or clears an active filter field.
        """
        if self.is_search_visible():
            self.close_search_bar()
            self.focus_content()
            return True
        field = getattr(self, "filter_edit", None)
        if isinstance(field, QLineEdit) and field.text():
            field.clear()
            return True
        return False

    def find_next(self) -> None:
        widget = self.get_search_widget()
        signal = getattr(widget, "find_next_requested", None)
        if signal is not None and widget is not None and widget.isVisible():
            signal.emit()

    def find_prev(self) -> None:
        widget = self.get_search_widget()
        signal = getattr(widget, "find_prev_requested", None)
        if signal is not None and widget is not None and widget.isVisible():
            signal.emit()

    # ------------------------------------------------------------------
    # Zoom hooks
    # ------------------------------------------------------------------

    def zoom_in(self) -> None:
        """Enlarge the content (no-op unless ``ZOOM`` is declared)."""

    def zoom_out(self) -> None:
        """Shrink the content (no-op unless ``ZOOM`` is declared)."""

    def reset_zoom(self) -> None:
        """Restore the default zoom (no-op unless ``ZOOM`` is declared)."""

    def view_state(self) -> object:
        """View settings the user chose (e.g. zoom) to hand to the next panel of this type.

        The viewer dialog asks for it before retiring the panel and passes it to
        :meth:`restore_view_state` of the next panel of the same class, so the
        choice survives switching through other file types until the viewer closes.
        """
        return None

    def restore_view_state(self, state: object) -> None:
        """Adopt *state* returned by :meth:`view_state` of a retired panel of this type."""

    # ------------------------------------------------------------------
    # Chrome hooks
    # ------------------------------------------------------------------

    def get_toolbar_actions(self) -> list[QAction]:
        """Actions to inject into the shared top bar (``NATIVE_TOOLBAR``)."""
        return []

    def text_parts(self) -> Iterator[str]:
        """The text of the whole document, page by page, for copying.

        Without an own text, the host copies the file itself when that is a text file.
        """
        return iter(())

    def summary_lines(self) -> list[str]:
        """What the panel found out about the file, as ``label: value`` lines for copying."""
        from .fact_card import CardArea
        return [area.as_text() for area in self.findChildren(CardArea) if area.isVisibleTo(self)]

    def handle_key_event(self, event: QKeyEvent) -> bool:
        """Handle a key the viewer did not consume; return True when handled."""
        return False

    def focus_content(self) -> None:
        """Give keyboard focus to the main content widget."""
        for name in ("code_viewer", "browser", "table_view", "tree"):
            widget = getattr(self, name, None)
            if isinstance(widget, QWidget):
                widget.setFocus()
                return
        self.setFocus()

    def retranslate_ui(self) -> None:
        """Re-apply translated strings (override in panels with visible text)."""

    def cleanup(self) -> None:
        """Release resources held by this panel.

        Called when the viewer is closed or switches to a different panel.
        Subclasses stop media playback, delete temp files, etc., and call
        ``super().cleanup()`` so the shared teardown always runs.
        """
        self.unbind_theme()
        self._is_loaded = False
