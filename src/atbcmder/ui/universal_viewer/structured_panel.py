"""StructuredPanel — shared base of panels that parse a file and show its structure.

A subclass parses in :meth:`StructuredPanel.read_file`, which runs on a worker thread and
must not touch widgets, and fills its widgets in :meth:`StructuredPanel.show_result`. The
base handles missing, empty and special files, errors, cancellation, theme and language.
"""
from __future__ import annotations

import datetime as dt
import logging
import os
import stat
from typing import Any, ClassVar, Optional

from PySide6.QtCore import QDateTime, QEvent, QLocale
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QStackedWidget, QVBoxLayout, QWidget

from atbcmder.core.i18n import safe_tr, tr
from atbcmder.core.theme_metrics import insets

from .base_panel import BaseViewerPanel, ViewerCapabilities
from .optional_package import MissingPackageError
from .panel_job import JobContext, PanelJobSlot
from .viewer_palette import ViewerPalette, viewer_palette

_log = logging.getLogger(__name__)


class ViewerFileError(Exception):
    """A file that cannot be shown; the message is already translated."""


def format_size(size: float) -> str:
    """``1536`` -> ``1.5 KB``."""
    if size < 1024:
        return f"{int(size)} B"
    for unit in ("KB", "MB", "GB", "TB"):
        size /= 1024
        if size < 1024 or unit == "TB":
            break
    return f"{size:.1f} {unit}"


def local_date(value: Optional[dt.datetime]) -> str:
    """*value* in the user's time zone and date format."""
    if value is None:
        return ""
    moment = QDateTime.fromSecsSinceEpoch(int(value.timestamp()))
    return QLocale().toString(moment, QLocale.FormatType.ShortFormat)


def read_text_file(ctx: JobContext, filepath: str, limit: int) -> str:
    """The decoded content of a text file of at most *limit* bytes; called on a worker thread."""
    from atbcmder.utils.encoding_utils import detect_text_encoding

    if os.path.getsize(filepath) > limit:
        raise ViewerFileError(tr("File too large"))
    with open(filepath, "rb") as handle:
        raw = handle.read(limit)
    ctx.check()
    codec, _name = detect_text_encoding(raw)
    return raw.decode(codec, errors="replace")


class StructuredPanel(BaseViewerPanel):
    """Parse in the background, then show; see the module docstring."""

    CAPABILITIES = ViewerCapabilities.NONE
    REUSABLE: ClassVar[bool] = True
    #: Files without content are shown by the subclass instead of an error.
    ACCEPTS_EMPTY: ClassVar[bool] = False

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.filepath = ""
        self._result: Any = None
        self._error: Optional[Exception] = None
        self._job = PanelJobSlot(self)
        self._applying_theme = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.banner = QFrame(self)
        self.banner.setObjectName("ViewerBanner")
        banner_row = QHBoxLayout(self.banner)
        banner_row.setContentsMargins(*insets("lg", "sm"))
        self.banner_label = QLabel(self.banner)
        self.banner_label.setWordWrap(True)
        banner_row.addWidget(self.banner_label, 1)
        self.banner.hide()
        layout.addWidget(self.banner)

        self.pages = QStackedWidget(self)
        self._blank = QWidget(self.pages)
        self.pages.addWidget(self._blank)
        self.content = QWidget(self.pages)
        self.pages.addWidget(self.content)
        layout.addWidget(self.pages, 1)

        self.build_ui(self.content)
        self._apply_theme()
        self.retranslate_ui()
        self.bind_theme(self._on_theme_changed)

    # -- for subclasses ----------------------------------------------------

    def build_ui(self, content: QWidget) -> None:
        """Create the widgets inside *content*."""
        raise NotImplementedError

    def read_file(self, ctx: JobContext, filepath: str) -> Any:
        """Parse *filepath* on a worker thread; raise :class:`ViewerFileError` if it is unusable.

        ``ctx.publish`` shows an incomplete result of the same type while the rest is read.
        """
        raise NotImplementedError

    def show_result(self, result: Any) -> None:
        """Fill the widgets; also called again after a language change."""
        raise NotImplementedError

    def clear_content(self) -> None:
        """Drop everything shown about the current file."""

    def apply_palette(self, pal: ViewerPalette) -> None:
        """Style the widgets from *pal*."""

    def describe_error(self, error: Exception) -> str:
        if isinstance(error, (ViewerFileError, MissingPackageError)):
            return str(error)
        return safe_tr("Could not preview file: %s", str(error) or type(error).__name__)

    # -- loading -----------------------------------------------------------

    @property
    def is_loading(self) -> bool:
        return self._job.is_running

    @property
    def result(self) -> Any:
        """What :meth:`read_file` returned for the current file, or ``None``."""
        return self._result

    def load(self, filepath: str) -> None:
        self._reset()
        self.filepath = filepath
        self._is_loaded = True
        try:
            info = os.stat(filepath)
        except OSError as exc:
            self._on_error(exc)
            return
        if not stat.S_ISREG(info.st_mode):
            self._on_error(ViewerFileError(safe_tr("Skipped special file '%s': not a regular file", filepath)))
            return
        if info.st_size == 0 and not self.ACCEPTS_EMPTY:
            self._on_error(ViewerFileError(tr("File is empty or missing.")))
            return
        self._job.start(lambda ctx: self.read_file(ctx, filepath), on_done=self._on_done,
                        on_error=self._on_error, on_partial=self._on_partial)

    def _on_partial(self, partial: Any) -> None:
        self._result = partial
        self.show_result(partial)
        self.pages.setCurrentWidget(self.content)

    def _on_done(self, result: Any) -> None:
        self._result = result
        self.show_result(result)
        self.pages.setCurrentWidget(self.content)

    def _on_error(self, error: Exception) -> None:
        _log.debug("Cannot show %s: %s", self.filepath, error)
        self._error = error
        self.show_banner(self.describe_error(error), error=True)
        self.pages.setCurrentWidget(self._blank)

    def show_banner(self, text: str, *, error: bool = False) -> None:
        """Show *text* above the content; an empty text hides the banner."""
        self.banner.setProperty("isError", error)
        self.banner_label.setText(text)
        self._style_banner(viewer_palette())
        self.banner.setVisible(bool(text))

    def _reset(self) -> None:
        self._job.cancel()
        self._result = None
        self._error = None
        self.show_banner("")
        self.clear_content()
        self.pages.setCurrentWidget(self._blank)

    def cleanup(self) -> None:
        super().cleanup()
        self._reset()

    def prepare_reuse(self) -> None:
        super().prepare_reuse()
        self.bind_theme(self._on_theme_changed)
        self._apply_theme()

    # -- appearance --------------------------------------------------------

    def _on_theme_changed(self, _theme: str = "") -> None:
        self._apply_theme()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.ThemeChange):
            self._apply_theme()

    def _apply_theme(self) -> None:
        # Setting a style sheet sends another PaletteChange; ``pages`` is missing while constructing.
        if self._applying_theme or not hasattr(self, "pages"):
            return
        self._applying_theme = True
        try:
            pal = viewer_palette()
            self._style_banner(pal)
            self.content.setObjectName("ViewerContent")
            self.content.setStyleSheet(f"QWidget#ViewerContent {{ background: {pal.canvas_bg}; }}")
            self.apply_palette(pal)
        finally:
            self._applying_theme = False

    def _style_banner(self, pal: ViewerPalette) -> None:
        error = bool(self.banner.property("isError"))
        background, border, foreground = (
            (pal.err_bg, pal.err_border, pal.err_fg) if error else (pal.warn_bg, pal.warn_border, pal.warn_fg))
        self.banner.setStyleSheet(
            f"QFrame#ViewerBanner {{ background: {background}; border-bottom: 1px solid {border}; }}"
            f"QLabel {{ color: {foreground}; background: transparent; }}")

    def retranslate_ui(self) -> None:
        if self._error is not None:
            self.load(self.filepath)  # the message was translated when the error occurred
        elif self._result is not None:
            self.show_result(self._result)
