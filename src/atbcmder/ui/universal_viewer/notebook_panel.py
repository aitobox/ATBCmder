"""NotebookPanel — Native Jupyter Notebook (.ipynb) offline viewer with syntax highlighting and output cards."""
from __future__ import annotations

import html
import json
import logging
import os
import re
import stat
from typing import Any, Optional

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeySequence, QShortcut, QTextDocument
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from atbcmder.core.i18n import safe_tr, tr
from atbcmder.ui.utils import _is_dark_mode
from .base_panel import BaseViewerPanel
from .search_bar import ViewerSearchBar
from atbcmder.core.theme_metrics import font_px, insets, space

_log = logging.getLogger(__name__)

_ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-9;]*[a-zA-Z]")


def _notebook_is_dark() -> bool:
    """Return True if either the Qt palette or ThemeManager indicates dark mode."""
    if _is_dark_mode():
        return True
    try:
        from atbcmder.core.theme_manager import ThemeManager
        return ThemeManager.instance().is_dark()
    except Exception:  # Theme lookup is cosmetic; fall back to the light palette.
        return False


def _build_notebook_css(dark: bool) -> str:
    """Build light- or dark-mode HTML stylesheet for notebook cells."""
    if dark:
        body_text = "#e6edf3"
        body_bg = "#18181b"
        card_bg = "#1e1e20"
        border = "#3a3a3c"
        inner_border = "#30323a"
        prompt_in = "#62a8ff"
        prompt_out = "#ff8a80"
        code_bg = "#252529"
        stream_bg = "#222226"
        err_bg = "#3d1b1e"
        err_text = "#ff8a80"
        img_bg = "#ffffff"
        th_bg = "#2c2c2e"
        even_bg = "#242428"
        quote_text = "#a7a7ad"
        kw = "#ff7b72"
        fn = "#d2a8ff"
        str_col = "#a5d6ff"
        num_col = "#79c0ff"
        cmt_col = "#8b949e"
        op_col = "#ff7b72"
        nb_col = "#ffa657"
    else:
        body_text = "#24292e"
        body_bg = "#f6f8fa"
        card_bg = "#ffffff"
        border = "#d0d7de"
        inner_border = "#e1e4e8"
        prompt_in = "#0969da"
        prompt_out = "#cf222e"
        code_bg = "#f6f8fa"
        stream_bg = "#ffffff"
        err_bg = "#fff8f7"
        err_text = "#cf222e"
        img_bg = "transparent"
        th_bg = "#f6f8fa"
        even_bg = "#fcfcfc"
        quote_text = "#57606a"
        kw = "#cf222e"
        fn = "#8250df"
        str_col = "#0a3069"
        num_col = "#0550ae"
        cmt_col = "#6e7781"
        op_col = "#cf222e"
        nb_col = "#953800"

    return f"""
<style>
body {{
    font-size: {font_px('callout')}px;
    line-height: 1.6;
    color: {body_text};
    background-color: {body_bg};
    padding: 20px;
    margin: 0;
}}
.cell-container {{
    background: {card_bg};
    color: {body_text};
    border: 1px solid {border};
    border-radius: 8px;
    padding: 16px 20px;
    margin-bottom: 16px;
    max-width: 920px;
    margin-left: auto;
    margin-right: auto;
    box-shadow: 0 1px 2px rgba(0,0,0,0.04);
}}
.prompt-in {{
    color: {prompt_in};
    font-family: "Menlo", "Monaco", "Consolas", "Courier";
    font-size: {font_px('footnote')}px;
    font-weight: 600;
    margin-bottom: 4px;
}}
.prompt-out {{
    color: {prompt_out};
    font-family: "Menlo", "Monaco", "Consolas", "Courier";
    font-size: {font_px('footnote')}px;
    font-weight: 600;
    margin-top: 8px;
    margin-bottom: 4px;
}}
.code-block {{
    background-color: {code_bg};
    color: {body_text};
    border: 1px solid {inner_border};
    border-radius: 6px;
    padding: 12px 14px;
    font-family: "Menlo", "Monaco", "Consolas", "Courier";
    font-size: {font_px('body')}px;
    line-height: 1.45;
    overflow: auto;
    margin: 4px 0 8px 0;
}}
.output-stream {{
    background-color: {stream_bg};
    border-left: 3px solid {prompt_in};
    padding: 6px 12px;
    font-family: "Menlo", "Monaco", "Consolas", "Courier";
    font-size: {font_px('footnote')}px;
    color: {body_text};
    margin: 4px 0;
}}
.output-error {{
    background-color: {err_bg};
    border-left: 3px solid {err_text};
    padding: 8px 12px;
    font-family: "Menlo", "Monaco", "Consolas", "Courier";
    font-size: {font_px('footnote')}px;
    color: {err_text};
    margin: 4px 0;
}}
.output-img {{
    max-width: 100%;
    height: auto;
    margin: 8px 0;
    background-color: {img_bg};
    border: 1px solid {inner_border};
    border-radius: 4px;
}}
table {{
    border-collapse: collapse;
    margin: 8px 0;
    font-size: {font_px('body')}px;
}}
th, td {{
    border: 1px solid {border};
    padding: 6px 10px;
    text-align: left;
}}
th {{
    background-color: {th_bg};
    font-weight: 600;
}}
table.dataframe {{
    border-collapse: collapse;
    margin: 10px 0;
    font-size: {font_px('body')}px;
    border: 1px solid {border};
}}
table.dataframe th, table.dataframe td {{
    padding: 6px 12px;
    border: 1px solid {inner_border};
}}
table.dataframe th {{
    background-color: {th_bg};
    font-weight: 600;
}}
table.dataframe tbody tr:nth-child(even) {{
    background-color: {even_bg};
}}
.output-raw {{
    background-color: {code_bg};
    color: {body_text};
    border: 1px solid {inner_border};
    border-radius: 6px;
    padding: 12px 14px;
    font-family: "Menlo", "Monaco", "Consolas", "Courier";
    font-size: {font_px('body')}px;
    line-height: 1.45;
}}
blockquote {{
    border-left: 3px solid {border};
    color: {quote_text};
    padding-left: 12px;
    margin: 8px 0;
}}
/* Pygments syntax token styles */
.k {{ color: {kw}; font-weight: 600; }}
.nf {{ color: {fn}; font-weight: 600; }}
.s, .s2, .s1 {{ color: {str_col}; }}
.mi, .mf {{ color: {num_col}; }}
.c, .c1 {{ color: {cmt_col}; font-style: italic; }}
.o {{ color: {op_col}; }}
.nb {{ color: {nb_col}; }}
</style>
"""


_NOTEBOOK_CSS = _build_notebook_css(False)


def _clean_source(source: Any) -> str:
    """Normalize notebook cell source (list of lines or single string)."""
    if isinstance(source, list):
        return "".join(str(item) for item in source if item is not None)
    return str(source) if source is not None else ""


def _highlight_code(code_str: str, lang: str = "python") -> str:
    """Highlight code string using Pygments if available."""
    try:
        import pygments
        from pygments.lexers import get_lexer_by_name
        from pygments.formatters import HtmlFormatter

        lexer = get_lexer_by_name(lang, stripall=True)
        formatter = HtmlFormatter(nowrap=True)
        return pygments.highlight(code_str, lexer, formatter)
    except Exception:  # Unknown language: show the code unhighlighted.
        return html.escape(code_str)


class NotebookPanel(BaseViewerPanel):
    """Panel providing rich offline preview for Jupyter Notebooks (.ipynb) with cell cards and outputs."""

    MAX_RENDER_SIZE: int = 20 * 1024 * 1024
    SUPPORTED_EXTENSIONS = frozenset({".ipynb"})

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("NotebookPanel")

        self.filepath: str = ""
        self._last_stats: Optional[tuple[int, int, int]] = None
        self._last_cards_html: Optional[str] = None
        self._error_state: Optional[tuple[str, str]] = None

        self._setup_ui()
        self._connect_signals()
        self._apply_theme()
        try:
            from atbcmder.core.theme_manager import ThemeManager
            ThemeManager.instance().theme_changed.connect(self._on_theme_changed)
        except Exception as exc:  # Theme signal optional; the panel keeps its current colours.
            _log.debug("Failed to connect ThemeManager.theme_changed: %s", exc)

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # 1. Error Banner
        self.error_banner = QFrame(self)
        self.error_banner.setObjectName("NotebookErrorBanner")
        eb_layout = QHBoxLayout(self.error_banner)
        eb_layout.setContentsMargins(*insets("lg", "sm"))
        self.error_label = QLabel(self.error_banner)
        eb_layout.addWidget(self.error_label)
        self.error_banner.hide()
        layout.addWidget(self.error_banner)

        # 2. Top Header Status Card
        self.header_card = QFrame(self)
        self.header_card.setObjectName("NotebookHeaderCard")
        hc_layout = QHBoxLayout(self.header_card)
        hc_layout.setContentsMargins(*insets("xl", "md"))
        hc_layout.setSpacing(space("lg"))

        self.kernel_badge = QLabel(self.header_card)
        hc_layout.addWidget(self.kernel_badge)

        self.stats_label = QLabel("", self.header_card)
        hc_layout.addWidget(self.stats_label)

        hc_layout.addStretch(1)
        layout.addWidget(self.header_card)

        # 3. Main Browser
        self.browser = QTextBrowser(self)
        self.browser.setOpenExternalLinks(True)
        layout.addWidget(self.browser, 1)

        # 4. Search Bar
        self.search_bar = ViewerSearchBar(self)
        self.search_bar.hide()
        layout.addWidget(self.search_bar)

    def _on_theme_changed(self, _theme: str = "") -> None:
        self._apply_theme()

    def _apply_theme(self) -> None:
        """Apply light/dark contrast stylesheets with paired background and foreground colors."""
        if getattr(self, "_updating_theme", False):
            return
        self._updating_theme = True
        try:
            dark = _notebook_is_dark()
            if dark:
                styles = [
                    (self.error_banner, "background-color: #3d1b1e; border-bottom: 1px solid #a33b41;"),
                    (self.error_label, "color: #ff8a80; font-weight: 500; background: transparent;"),
                    (
                        self.header_card,
                        "QFrame#NotebookHeaderCard { background-color: #252528; color: #f5f5f7; "
                        "border-bottom: 1px solid #3a3a3c; padding: 4px; }",
                    ),
                    (
                        self.kernel_badge,
                        "background-color: #da3633; color: #ffffff; font-weight: 600; "
                        f"border-radius: 4px; padding: 3px 8px; font-size: {font_px('caption')}px;",
                    ),
                    (self.stats_label, f"color: #a7a7ad; font-size: {font_px('footnote')}px; font-weight: 500; background: transparent;"),
                    (self.browser, "QTextBrowser { border: none; background-color: #18181b; color: #e6edf3; }"),
                ]
            else:
                styles = [
                    (self.error_banner, "background-color: #ffebe9; border-bottom: 1px solid #ff8182;"),
                    (self.error_label, "color: #cf222e; font-weight: 500; background: transparent;"),
                    (
                        self.header_card,
                        "QFrame#NotebookHeaderCard { background-color: #f6f8fa; color: #24292e; "
                        "border-bottom: 1px solid #d0d7de; padding: 4px; }",
                    ),
                    (
                        self.kernel_badge,
                        "background-color: #da3633; color: #ffffff; font-weight: 600; "
                        f"border-radius: 4px; padding: 3px 8px; font-size: {font_px('caption')}px;",
                    ),
                    (self.stats_label, f"color: #57606a; font-size: {font_px('footnote')}px; font-weight: 500; background: transparent;"),
                    (self.browser, "QTextBrowser { border: none; background-color: #f6f8fa; color: #24292e; }"),
                ]

            for widget, style in styles:
                if widget.styleSheet() != style:
                    widget.setStyleSheet(style)

            if self._last_cards_html is not None and getattr(self, "_rendered_dark", None) != dark:
                self._rendered_dark = dark
                css = _build_notebook_css(dark)
                self.browser.setHtml(f"<html><head>{css}</head><body>{self._last_cards_html}</body></html>")
        finally:
            self._updating_theme = False

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.ThemeChange):
            self._apply_theme()

    def _connect_signals(self) -> None:
        self.search_bar.search_text_changed.connect(lambda t: self._find_text(t, forward=True))
        self.search_bar.find_next_requested.connect(
            lambda: self._find_text(self.search_bar.search_input.text(), forward=True)
        )
        self.search_bar.find_prev_requested.connect(
            lambda: self._find_text(self.search_bar.search_input.text(), forward=False)
        )
        self.search_bar.closed.connect(self._on_search_closed)

        find_sc = QShortcut(QKeySequence.StandardKey.Find, self, self.show_search_bar)
        find_sc.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)

    def show_search_bar(self) -> None:
        self.search_bar.show_and_focus()

    def _on_search_closed(self) -> None:
        self.search_bar.hide()
        self.browser.setFocus()

    def _find_text(self, text: str, forward: bool = True) -> None:
        if not text:
            self.search_bar.set_match_info(0, 0)
            return

        flags = QTextDocument.FindFlag(0)
        if not forward:
            flags |= QTextDocument.FindFlag.FindBackward

        found = self.browser.find(text, flags)
        if not found:
            cursor = self.browser.textCursor()
            if forward:
                cursor.movePosition(cursor.MoveOperation.Start)
            else:
                cursor.movePosition(cursor.MoveOperation.End)
            self.browser.setTextCursor(cursor)
            found = self.browser.find(text, flags)

        if found:
            self.search_bar.set_match_info(1, 1)
        else:
            self.search_bar.set_match_info(0, 0)

    def _show_error(self, message: str) -> None:
        self.error_label.setText(message)
        self.error_banner.show()

    def load(self, filepath: str) -> None:
        self.filepath = filepath
        self._is_loaded = True
        self._last_stats = None
        self._last_cards_html = None
        self._error_state = None
        self.error_banner.hide()
        self.kernel_badge.setText("")
        self.stats_label.setText("")
        self.browser.clear()

        try:
            st = os.stat(filepath)
        except OSError:
            self._error_state = ("empty", "")
            self._show_error(tr("Notebook file is empty or missing."))
            return

        if not stat.S_ISREG(st.st_mode):
            self._error_state = ("special", filepath)
            self._show_error(safe_tr("Skipped special file '%s': not a regular file", filepath))
            return

        if st.st_size == 0:
            self._error_state = ("empty", "")
            self._show_error(tr("Notebook file is empty or missing."))
            return

        if st.st_size > self.MAX_RENDER_SIZE:
            size_detail = (
                f"{tr('Large File')} ({st.st_size / (1024 * 1024):.1f} {tr('MB')} "
                f"> {self.MAX_RENDER_SIZE / (1024 * 1024):.1f} {tr('MB')})"
            )
            self._error_state = ("parse_error", size_detail)
            self._show_error(safe_tr("Could not parse notebook file: %s", size_detail))
            return

        try:
            with open(filepath, "r", encoding="utf-8", errors="replace") as f:
                nb = json.load(f)

            if not isinstance(nb, dict):
                raise ValueError("Invalid notebook structure: root must be a JSON object")

            meta = nb.get("metadata")
            if not isinstance(meta, dict):
                meta = {}

            lang_info = meta.get("language_info")
            if not isinstance(lang_info, dict):
                lang_info = {}

            lang_name_raw = lang_info.get("name", "python")
            lang_name = lang_name_raw if isinstance(lang_name_raw, str) and lang_name_raw else "python"

            kernelspec = meta.get("kernelspec")
            if not isinstance(kernelspec, dict):
                kernelspec = {}
            kernel_display = kernelspec.get("display_name")
            kernel_name = (
                kernel_display
                if isinstance(kernel_display, str) and kernel_display
                else lang_name.upper()
            )

            self.kernel_badge.setText(kernel_name)

            cells_raw = nb.get("cells", [])
            if not isinstance(cells_raw, list):
                raise ValueError("Invalid notebook structure: 'cells' must be a list")
            cells = [c for c in cells_raw if isinstance(c, dict)]

            code_count = sum(1 for c in cells if c.get("cell_type") == "code")
            md_count = sum(1 for c in cells if c.get("cell_type") == "markdown")
            self._last_stats = (len(cells), code_count, md_count)
            self.stats_label.setText(
                safe_tr("%d cells (%d code, %d markdown)", len(cells), code_count, md_count)
            )

            cards_html = []
            for cell in cells:
                cell_type = cell.get("cell_type", "code")
                src = _clean_source(cell.get("source", ""))

                if cell_type == "markdown":
                    md_html = self._render_markdown_cell(src)
                    cards_html.append(f'<div class="cell-container">{md_html}</div>')
                elif cell_type == "code":
                    code_card = self._render_code_cell(cell, lang_name)
                    cards_html.append(f'<div class="cell-container">{code_card}</div>')
                elif cell_type == "raw":
                    cards_html.append(
                        f'<div class="cell-container"><div class="output-raw"><pre><code>{html.escape(src)}</code></pre></div></div>'
                    )

            self._last_cards_html = "".join(cards_html)
            dark = _notebook_is_dark()
            self._rendered_dark = dark
            css = _build_notebook_css(dark)
            full_html = f"<html><head>{css}</head><body>{self._last_cards_html}</body></html>"
            self.browser.setHtml(full_html)

        except Exception as e:
            _log.warning("Failed to render notebook %s: %s", filepath, e)
            self._error_state = ("parse_error", str(e))
            self._show_error(safe_tr("Could not parse notebook file: %s", str(e)))

    def _render_markdown_cell(self, src: str) -> str:
        try:
            import markdown

            return markdown.markdown(
                src,
                extensions=["extra", "tables", "fenced_code"],
            )
        except Exception:  # No markdown module or bad input: show plain text.
            return f"<p>{html.escape(src).replace(chr(10), '<br/>')}</p>"

    def _render_code_cell(self, cell: dict[str, Any], lang: str) -> str:
        src = _clean_source(cell.get("source", ""))
        exec_count = cell.get("execution_count")
        count_tag = f"[{exec_count}]" if exec_count is not None else "[ ]"

        highlighted = _highlight_code(src, lang)

        parts = [
            f'<div class="prompt-in">In {count_tag}:</div>',
            f'<div class="code-block"><pre><code>{highlighted}</code></pre></div>',
        ]

        outputs = cell.get("outputs", [])
        if isinstance(outputs, list) and outputs:
            parts.append(f'<div class="prompt-out">Out {count_tag}:</div>')
            for out in outputs:
                if isinstance(out, dict):
                    parts.append(self._render_output_item(out))

        return "".join(parts)

    def _render_output_item(self, out: dict[str, Any]) -> str:
        out_type = out.get("output_type", "")

        if out_type == "stream":
            text = _clean_source(out.get("text", ""))
            clean_text = _ANSI_ESCAPE_RE.sub("", text)
            return f'<div class="output-stream"><pre>{html.escape(clean_text)}</pre></div>'

        if out_type in ("execute_result", "display_data"):
            data = out.get("data", {})
            if not isinstance(data, dict):
                return ""
            if "image/svg+xml" in data:
                import urllib.parse
                svg_code = _clean_source(data["image/svg+xml"])
                encoded_svg = urllib.parse.quote(svg_code)
                return f'<p><img class="output-img" src="data:image/svg+xml;utf8,{encoded_svg}"/></p>'
            if "image/png" in data:
                b64 = _clean_source(data["image/png"]).strip().replace("\n", "").replace("\r", "")
                return f'<p><img class="output-img" src="data:image/png;base64,{b64}"/></p>'
            if "image/jpeg" in data:
                b64 = _clean_source(data["image/jpeg"]).strip().replace("\n", "").replace("\r", "")
                return f'<p><img class="output-img" src="data:image/jpeg;base64,{b64}"/></p>'
            if "text/html" in data:
                html_snippet = _clean_source(data["text/html"])
                return f'<div class="output-html">{html_snippet}</div>'
            if "text/plain" in data:
                plain_text = _clean_source(data["text/plain"])
                clean_text = _ANSI_ESCAPE_RE.sub("", plain_text)
                return f'<div class="output-stream"><pre>{html.escape(clean_text)}</pre></div>'

        if out_type == "error":
            traceback = out.get("traceback", [])
            if not isinstance(traceback, list):
                traceback = [traceback] if traceback else []
            clean_tb = "\n".join(_ANSI_ESCAPE_RE.sub("", str(line)) for line in traceback)
            return f'<div class="output-error"><pre>{html.escape(clean_tb)}</pre></div>'

        return ""

    def zoom_in(self) -> None:
        self.browser.zoomIn(1)

    def zoom_out(self) -> None:
        self.browser.zoomOut(1)

    def reset_zoom(self) -> None:
        doc = self.browser.document()
        font = doc.defaultFont()
        font.setPointSize(14)
        doc.setDefaultFont(font)

    def cleanup(self) -> None:
        self.search_bar.clear_search()
        self.search_bar.hide()
        self.browser.clear()
        self.kernel_badge.setText("")
        self.stats_label.setText("")
        self._last_stats = None
        self._last_cards_html = None
        self._error_state = None

    def retranslate_ui(self) -> None:
        self.search_bar.retranslate_ui()
        if getattr(self, "_last_stats", None):
            self.stats_label.setText(
                safe_tr("%d cells (%d code, %d markdown)", *self._last_stats)
            )
        if self._error_state is not None:
            kind, detail = self._error_state
            if kind == "empty":
                self._show_error(tr("Notebook file is empty or missing."))
            elif kind == "special":
                self._show_error(safe_tr("Skipped special file '%s': not a regular file", detail))
            elif kind == "parse_error":
                self._show_error(safe_tr("Could not parse notebook file: %s", detail))
