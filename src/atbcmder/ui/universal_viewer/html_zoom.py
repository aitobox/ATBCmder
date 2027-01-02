"""Zoom for panels that build their own HTML pages.

``QTextEdit.zoomIn`` only changes the default font, which has no effect on text whose
size the style sheet gives in pixels.  The sizes in the page are scaled instead.
"""
from __future__ import annotations

import re

from PySide6.QtWidgets import QTextEdit

ZOOM_STEPS = (50, 67, 80, 90, 100, 110, 125, 150, 175, 200, 250, 300)

_TAG_RE = re.compile(r"<[a-zA-Z][^<>]*>")
_STYLE_RE = re.compile(r"<style\b[^>]*>.*?</style>", re.DOTALL | re.IGNORECASE)
_SIZE_RE = re.compile(r"(font-size\s*:\s*)(\d+(?:\.\d+)?)(px|pt)", re.IGNORECASE)


def scaled_html(markup: str, percent: int) -> str:
    """*markup* with every absolute font size in style sheets and tags scaled; text stays as it is."""
    if percent == 100:
        return markup

    def sizes(part: re.Match[str]) -> str:
        return _SIZE_RE.sub(
            lambda found: f"{found[1]}{max(1, round(float(found[2]) * percent / 100))}{found[3]}", part[0])

    return _TAG_RE.sub(sizes, _STYLE_RE.sub(sizes, markup))


class HtmlZoomMixin:
    """zoom_in / zoom_out / reset_zoom in steps; the panel shows its page again in ``render_zoomed``."""

    _zoom_percent: int = 100

    def zoomed(self, markup: str) -> str:
        return scaled_html(markup, self._zoom_percent)

    def render_zoomed(self) -> None:
        """Show the current page again with :meth:`zoomed` text."""
        raise NotImplementedError

    def zoom_in(self) -> None:
        self._set_zoom(next((step for step in ZOOM_STEPS if step > self._zoom_percent), ZOOM_STEPS[-1]))

    def zoom_out(self) -> None:
        self._set_zoom(next((step for step in reversed(ZOOM_STEPS) if step < self._zoom_percent), ZOOM_STEPS[0]))

    def reset_zoom(self) -> None:
        self._set_zoom(100)

    def _set_zoom(self, percent: int) -> None:
        if percent != self._zoom_percent:
            self._zoom_percent = percent
            self.render_zoomed()


def set_html_in_place(browser: QTextEdit, markup: str) -> None:
    """Replace the page and stay at about the same place, also when its height changes."""
    bar = browser.verticalScrollBar()
    place = bar.value() / bar.maximum() if bar.maximum() else 0.0
    browser.setHtml(markup)
    bar.setValue(round(place * bar.maximum()))
