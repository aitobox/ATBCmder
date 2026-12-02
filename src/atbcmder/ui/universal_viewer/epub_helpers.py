"""Modular helpers for EpubPanel: themes, typography CSS, lazy chapter loading, cross-chapter search, and metadata dialog."""
from __future__ import annotations

import html
import re
from dataclasses import dataclass
from typing import Any, Callable, Optional

from PySide6.QtCore import QObject, QRunnable, Qt, Signal
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from atbcmder.core.i18n import tr

# ---------------------------------------------------------------------------
# Reader theme presets
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class EpubThemePalette:
    """Color tokens for an EPUB reading theme."""

    key: str
    bg: str
    fg: str
    link: str
    muted: str
    border: str


EPUB_THEME_PALETTES: dict[str, EpubThemePalette] = {
    "light": EpubThemePalette(
        key="light",
        bg="#ffffff",
        fg="#1f2328",
        link="#0969da",
        muted="#57606a",
        border="#d0d7de",
    ),
    "sepia": EpubThemePalette(
        key="sepia",
        bg="#f4ecd8",
        fg="#5b4636",
        link="#8b5a2b",
        muted="#7d6754",
        border="#d9cbb1",
    ),
    "dark": EpubThemePalette(
        key="dark",
        bg="#1e1e1e",
        fg="#d4d4d4",
        link="#9cdcfe",
        muted="#9da5b0",
        border="#3e3e42",
    ),
}

EPUB_FONT_FAMILIES: tuple[tuple[str, str], ...] = (
    ("system", ""),
    ("serif", "Georgia, 'Times New Roman', 'Songti SC', serif"),
    ("sans", "-apple-system, 'Helvetica Neue', 'PingFang SC', sans-serif"),
    ("mono", "'SF Mono', Menlo, Monaco, Consolas, monospace"),
    ("georgia", "Georgia, serif"),
    ("palatino", "Palatino, 'Palatino Linotype', serif"),
)

EPUB_LINE_HEIGHTS: tuple[float, ...] = (1.2, 1.4, 1.6, 1.8, 2.0)

# (key, max_width_px or 0 for full width)
EPUB_COLUMN_WIDTHS: tuple[tuple[str, int], ...] = (
    ("narrow", 580),
    ("medium", 720),
    ("wide", 900),
    ("full", 0),
)


def resolve_epub_palette(theme_mode: str, app_is_dark: bool) -> EpubThemePalette:
    """Resolve ``light`` / ``sepia`` / ``dark`` / ``system`` into a concrete palette."""
    if theme_mode == "system":
        return EPUB_THEME_PALETTES["dark" if app_is_dark else "light"]
    return EPUB_THEME_PALETTES.get(theme_mode, EPUB_THEME_PALETTES["light"])


def build_epub_reader_css(
    palette: EpubThemePalette,
    *,
    font_size_pt: int = 16,
    font_css: str = "",
    line_height: float = 1.6,
    max_width_px: int = 720,
) -> str:
    """Generate clean reader CSS for both WebEngine and QTextBrowser EPUB views."""
    family_rule = f"font-family: {font_css} !important;" if font_css else ""
    width_rule = (
        f"max-width: {max_width_px}px; margin-left: auto; margin-right: auto;"
        if max_width_px > 0
        else "max-width: none;"
    )
    return (
        f"body {{ background-color: {palette.bg} !important; color: {palette.fg} !important; "
        f"font-size: {font_size_pt}pt !important; line-height: {line_height:.2f} !important; "
        f"{family_rule} {width_rule} padding: 16px 24px; }} "
        f"p, li, div, blockquote {{ line-height: {line_height:.2f}; }} "
        f"a {{ color: {palette.link} !important; }} "
        f"blockquote {{ border-left: 3px solid {palette.border}; padding-left: 12px; color: {palette.muted}; }} "
        f"img {{ max-width: 100%; height: auto; }}"
    )


def strip_inline_html_colors(html_content: str) -> str:
    """Strip hard-coded foreground/background colors from EPUB chapter HTML so reader themes work."""
    cleaned = re.sub(r'\bcolor\s*=\s*["\'][^"\']*["\']', "", html_content, flags=re.IGNORECASE)
    cleaned = re.sub(r'\bbgcolor\s*=\s*["\'][^"\']*["\']', "", cleaned, flags=re.IGNORECASE)

    def _strip_style(match: re.Match[str]) -> str:
        style_content = match.group(3)
        style_content = re.sub(r"\bbackground-color\s*:[^;]+;?", "", style_content, flags=re.IGNORECASE)
        style_content = re.sub(r"\bcolor\s*:[^;]+;?", "", style_content, flags=re.IGNORECASE)
        return f"{match.group(1)}{style_content}{match.group(2)}"

    return re.sub(
        r"(style\s*=\s*([\"']))(.*?)\2",
        _strip_style,
        cleaned,
        flags=re.IGNORECASE | re.DOTALL,
    )


def wrap_simple_chapter_html(
    chapter_html: str,
    palette: EpubThemePalette,
    *,
    font_size_pt: int = 16,
    font_css: str = "",
    line_height: float = 1.6,
    max_width_px: int = 720,
) -> str:
    """Inject reader theme and typography rules into chapter HTML for QTextBrowser."""
    cleaned = strip_inline_html_colors(chapter_html)
    # Remove any <style> blocks that override background/color harshly, keep structure
    css = build_epub_reader_css(
        palette,
        font_size_pt=font_size_pt,
        font_css=font_css,
        line_height=line_height,
        max_width_px=max_width_px,
    )
    style_tag = f"<style>{css}</style>"
    if re.search(r"<head[^>]*>", cleaned, re.IGNORECASE):
        return re.sub(r"(<head[^>]*>)", r"\1" + style_tag, cleaned, count=1, flags=re.IGNORECASE)
    return f"<html><head>{style_tag}</head><body>{cleaned}</body></html>"


# ---------------------------------------------------------------------------
# Async lazy chapter loader
# ---------------------------------------------------------------------------

class ChapterLoadSignals(QObject):
    """Signals emitted by :class:`ChapterLoadRunnable`."""

    #: (generation, chapter_index, html_text_or_None, error_or_None)
    loaded = Signal(int, int, object, object)


class ChapterLoadRunnable(QRunnable):
    """Background worker decoding one EPUB chapter's HTML bytes lazily."""

    def __init__(
        self,
        generation: int,
        chapter_index: int,
        loader: Callable[[], bytes],
    ) -> None:
        super().__init__()
        self.setAutoDelete(True)
        self.signals = ChapterLoadSignals()
        self._generation = generation
        self._chapter_index = chapter_index
        self._loader = loader

    def run(self) -> None:
        try:
            raw = self._loader()
            text = raw.decode("utf-8", errors="replace") if isinstance(raw, (bytes, bytearray)) else str(raw)
            self.signals.loaded.emit(self._generation, self._chapter_index, text, None)
        except Exception as exc:
            self.signals.loaded.emit(self._generation, self._chapter_index, None, str(exc))


# ---------------------------------------------------------------------------
# Full-book cross-chapter search
# ---------------------------------------------------------------------------

_TAG_RE = re.compile(r"<[^>]+>")
_SCRIPT_STYLE_RE = re.compile(r"<(script|style)\b[^>]*>.*?</\1>", re.IGNORECASE | re.DOTALL)
_WS_RE = re.compile(r"\s+")


def html_to_plain_text(html_bytes: bytes) -> str:
    """Convert raw XHTML chapter bytes to searchable plain text."""
    text = html_bytes.decode("utf-8", errors="replace")
    text = _SCRIPT_STYLE_RE.sub(" ", text)
    text = _TAG_RE.sub(" ", text)
    text = html.unescape(text)
    return _WS_RE.sub(" ", text).strip()


@dataclass(frozen=True)
class EpubSearchMatch:
    """One search hit located inside a specific EPUB spine chapter."""

    chapter_index: int
    occurrence_in_chapter: int
    start: int
    end: int
    snippet: str


class EpubBookSearcher:
    """Cross-chapter search engine caching plain text lazily per spine chapter."""

    def __init__(self, model: Any) -> None:
        self._model = model
        self._plain_cache: dict[int, str] = {}
        self._last_query: str = ""
        self._matches: list[EpubSearchMatch] = []
        self._current_idx: int = -1

    def reset(self) -> None:
        self._plain_cache.clear()
        self._last_query = ""
        self._matches.clear()
        self._current_idx = -1

    @property
    def matches(self) -> list[EpubSearchMatch]:
        return self._matches

    @property
    def current_index(self) -> int:
        return self._current_idx

    def _chapter_plain(self, chapter_index: int) -> str:
        if chapter_index not in self._plain_cache:
            raw = self._model.get_chapter_bytes(chapter_index)
            self._plain_cache[chapter_index] = html_to_plain_text(raw)
        return self._plain_cache[chapter_index]

    def search(self, query: str) -> list[EpubSearchMatch]:
        """Search across all chapters in the spine (case-insensitive)."""
        q = query.strip()
        if not q:
            self._last_query = ""
            self._matches = []
            self._current_idx = -1
            return []
        if q == self._last_query and self._matches:
            return self._matches

        self._last_query = q
        self._current_idx = -1
        matches: list[EpubSearchMatch] = []
        pattern = re.compile(re.escape(q), re.IGNORECASE)

        for ch_idx in range(len(self._model.spine)):
            plain = self._chapter_plain(ch_idx)
            if not plain:
                continue
            occ = 0
            for m in pattern.finditer(plain):
                s = max(0, m.start() - 30)
                e = min(len(plain), m.end() + 30)
                snippet = plain[s:e].strip()
                matches.append(
                    EpubSearchMatch(
                        chapter_index=ch_idx,
                        occurrence_in_chapter=occ,
                        start=m.start(),
                        end=m.end(),
                        snippet=snippet,
                    )
                )
                occ += 1
        self._matches = matches
        return matches

    def step(self, query: str, *, forward: bool = True) -> Optional[EpubSearchMatch]:
        """Advance to the next or previous cross-chapter match (wrapping around)."""
        matches = self.search(query)
        if not matches:
            return None
        count = len(matches)
        if self._current_idx < 0:
            self._current_idx = 0 if forward else count - 1
        else:
            delta = 1 if forward else -1
            self._current_idx = (self._current_idx + delta) % count
        return matches[self._current_idx]


# ---------------------------------------------------------------------------
# Cover & Metadata dialog
# ---------------------------------------------------------------------------

class EpubMetadataDialog(QDialog):
    """Clean dialog displaying EPUB cover image and bibliographic metadata."""

    def __init__(self, model: Any, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Book Info & Metadata"))
        self.resize(560, 400)

        root = QVBoxLayout(self)
        top_row = QHBoxLayout()
        top_row.setSpacing(16)

        # Cover preview (if available)
        self.cover_label = QLabel(self)
        self.cover_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.cover_label.setFixedSize(150, 210)
        cover_bytes: Optional[bytes] = getattr(model, "cover_bytes", None)
        if cover_bytes:
            img = QImage.fromData(cover_bytes)
            if not img.isNull():
                pix = QPixmap.fromImage(img).scaled(
                    150,
                    210,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
                self.cover_label.setPixmap(pix)
            else:
                self.cover_label.setText(tr("No Cover"))
        else:
            self.cover_label.setText(tr("No Cover"))
        top_row.addWidget(self.cover_label, 0, Qt.AlignmentFlag.AlignTop)

        # Metadata fields
        meta = model.metadata
        form_widget = QWidget(self)
        form = QFormLayout(form_widget)
        form.setContentsMargins(0, 0, 0, 0)

        authors_list = getattr(meta, "authors", None) or ([meta.author] if meta.author else [])
        authors_str = ", ".join(a for a in authors_list if a) or tr("Unknown Author")

        self._fields: dict[str, QLabel] = {}
        rows = [
            ("title", tr("Title:"), meta.title or "—"),
            ("author", tr("Author(s):"), authors_str),
            ("publisher", tr("Publisher:"), getattr(meta, "publisher", "") or "—"),
            ("language", tr("Language:"), meta.language or "—"),
            ("publish_date", tr("Published:"), meta.publish_date or "—"),
            ("identifier", tr("Identifier:"), getattr(meta, "identifier", "") or "—"),
            ("chapters", tr("Chapters:"), str(len(getattr(model, "spine", [])))),
        ]
        for key, label_text, val in rows:
            val_lbl = QLabel(val, form_widget)
            val_lbl.setWordWrap(True)
            val_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            form.addRow(label_text, val_lbl)
            self._fields[key] = val_lbl

        top_row.addWidget(form_widget, 1)
        root.addLayout(top_row)

        # Description area
        desc_title = QLabel(tr("Description:"), self)
        root.addWidget(desc_title)
        self.description_view = QTextBrowser(self)
        self.description_view.setMaximumHeight(110)
        desc = getattr(meta, "description", "") or tr("No description available.")
        self.description_view.setPlainText(desc)
        root.addWidget(self.description_view)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, self)
        buttons.rejected.connect(self.reject)
        buttons.accepted.connect(self.accept)
        root.addWidget(buttons)
