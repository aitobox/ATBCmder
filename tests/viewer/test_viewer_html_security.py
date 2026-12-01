"""HTML sanitizing and link policy for the Markdown, Email and Notebook viewers."""
from __future__ import annotations

import json
import os

import pytest
from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QMessageBox

from atbcmder.ui.universal_viewer.html_sanitizer import (
    safe_data_image_uri,
    sanitize_html,
    sanitize_url,
)
from atbcmder.ui.universal_viewer.link_policy import LinkAction, classify_link

PNG_1PX = (
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


# ---------------------------------------------------------------------------
# sanitize_html
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("payload, forbidden", [
    ("<script>alert(1)</script><p>ok</p>", "alert"),
    ("<iframe src='https://evil'></iframe><p>ok</p>", "iframe"),
    ("<object data='x.swf'><embed src='x'></object><p>ok</p>", "object"),
    ("<form action='https://evil'><input name=pw></form><p>ok</p>", "form"),
    ("<style>body{background:red}</style><p>ok</p>", "background"),
    ("<img src=x onerror=alert(1)><p>ok</p>", "onerror"),
    ("<a href='javascript:alert(1)'>x</a><p>ok</p>", "javascript"),
    ("<a href='  JaVa\tScRiPt:alert(1)'>x</a><p>ok</p>", "alert"),
    ("<a href='vbscript:msgbox'>x</a><p>ok</p>", "vbscript"),
    ("<a href='data:text/html,<script>'>x</a><p>ok</p>", "data:"),
    ("<p style='background:url(https://track/p.gif)'>ok</p>", "url("),
    ("<svg onload=alert(1)><circle/></svg><p>ok</p>", "onload"),
    ("<!--[if IE]><script>x</script><![endif]--><p>ok</p>", "script"),
])
def test_sanitize_html_strips_active_content(payload, forbidden):
    clean = sanitize_html(payload)
    assert forbidden.lower() not in clean.lower()
    assert "ok" in clean


def test_sanitize_html_keeps_document_structure():
    markup = ('<h1 id="top">Title</h1><p><a href="https://example.com">site</a> '
              '<a href="#top">up</a> <a href="docs/next.md">next</a></p>'
              '<table><tr><td colspan="2">c</td></tr></table><pre><code>&lt;b&gt;</code></pre>')
    clean = sanitize_html(markup)
    for kept in ('id="top"', 'href="https://example.com"', 'href="#top"',
                 'href="docs/next.md"', 'colspan="2"', "&lt;b&gt;"):
        assert kept in clean


def test_sanitize_html_escapes_attribute_values():
    clean = sanitize_html('<a title="a&quot; onclick=&quot;x" href="#a">t</a>')
    assert 'onclick="' not in clean
    assert "&quot;" in clean


def test_data_image_uri_is_validated():
    assert safe_data_image_uri("png", PNG_1PX) == f"data:image/png;base64,{PNG_1PX}"
    # Attribute breakout attempts and non-base64 payloads are rejected.
    assert safe_data_image_uri("png", PNG_1PX + '" onerror="alert(1)') is None
    assert safe_data_image_uri("png", "not base64!!") is None
    assert safe_data_image_uri("svg+xml", PNG_1PX) is None
    assert sanitize_url(f"data:image/png;base64,{PNG_1PX}", "src")
    assert sanitize_url(f"data:image/png;base64,{PNG_1PX}", "href") is None
    clean = sanitize_html(f'<img src="data:image/png;base64,{PNG_1PX}&quot; onerror=&quot;x">')
    assert "onerror" not in clean and "src=" not in clean


# ---------------------------------------------------------------------------
# classify_link
# ---------------------------------------------------------------------------

def test_classify_link_routes_by_scheme_and_location(tmp_path):
    doc = tmp_path / "docs" / "readme.md"
    doc.parent.mkdir()
    doc.write_text("# x")
    (doc.parent / "next.md").write_text("# next")
    tool = doc.parent / "run.command"
    tool.write_text("#!/bin/sh\n")
    script = doc.parent / "plain"
    script.write_text("#!/bin/sh\n")
    os.chmod(script, 0o755)
    path = str(doc)

    def action(url: str, **kw) -> LinkAction:
        return classify_link(QUrl(url), path, **kw).action

    assert action("https://example.com") is LinkAction.OPEN_EXTERNAL
    assert action("mailto:a@b.c") is LinkAction.OPEN_EXTERNAL
    assert action("#section") is LinkAction.ANCHOR
    assert action("javascript:alert(1)") is LinkAction.BLOCKED
    assert action("ftp://host/file") is LinkAction.BLOCKED
    assert action("next.md", allow_viewer_navigation=True) is LinkAction.OPEN_IN_VIEWER
    assert action("next.md") is LinkAction.CONFIRM_LOCAL
    assert action("../../../etc/passwd.md", allow_viewer_navigation=True) is LinkAction.BLOCKED
    assert action("run.command") is LinkAction.BLOCKED
    assert action("plain") is LinkAction.BLOCKED
    assert action("file:///Applications/Calculator.app") is LinkAction.BLOCKED
    assert action(QUrl.fromLocalFile(str(tmp_path / "other.txt")).toString()) is LinkAction.CONFIRM_LOCAL


# ---------------------------------------------------------------------------
# Panels
# ---------------------------------------------------------------------------

def _assert_links_intercepted(browser) -> None:
    assert not browser.openExternalLinks()
    assert not browser.openLinks()


def test_markdown_panel_sanitizes_and_navigates_inside_viewer(tmp_path, qtbot, monkeypatch):
    from atbcmder.ui.universal_viewer.dialog import UniversalViewerDialog
    first = tmp_path / "a.md"
    second = tmp_path / "b.md"
    first.write_text("# A\n\n<script>alert('x')</script>\n\n[next](b.md) [web](https://example.com)\n")
    second.write_text("# B\n")
    dlg = UniversalViewerDialog(str(first))
    qtbot.addWidget(dlg)
    dlg.show()
    panel = dlg.stack.currentWidget()
    _assert_links_intercepted(panel.browser)
    assert "alert" not in panel._raw_html_body

    opened: list[QUrl] = []
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda u: opened.append(u) or True)
    panel._on_browser_anchor_clicked(QUrl("https://example.com"))
    assert opened and opened[0].toString() == "https://example.com"

    panel._on_browser_anchor_clicked(QUrl("b.md"))
    assert dlg.filepath == str(second)
    assert dlg.navigator.current_file == str(second)
    dlg.close()


def test_markdown_panel_blocks_traversal_and_executables(tmp_path, qtbot, monkeypatch):
    from atbcmder.ui.universal_viewer.markdown_panel import MarkdownPanel
    doc = tmp_path / "sub" / "a.md"
    doc.parent.mkdir()
    doc.write_text("# A\n")
    (tmp_path / "secret.md").write_text("secret")
    panel = MarkdownPanel()
    qtbot.addWidget(panel)
    panel.load(str(doc))

    warnings: list[str] = []
    opened: list[QUrl] = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: warnings.append(a[2]))
    monkeypatch.setattr(QMessageBox, "question",
                        lambda *a, **k: pytest.fail("traversal must not reach the confirmation"))
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda u: opened.append(u) or True)

    panel._on_browser_anchor_clicked(QUrl("../secret.md"))
    panel._on_browser_anchor_clicked(QUrl("javascript:alert(1)"))
    assert len(warnings) == 2
    assert opened == []
    panel.cleanup()


def test_markdown_local_file_requires_confirmation(tmp_path, qtbot, monkeypatch):
    from atbcmder.ui.universal_viewer.markdown_panel import MarkdownPanel
    doc = tmp_path / "a.md"
    doc.write_text("# A\n")
    (tmp_path / "notes.txt").write_text("n")
    panel = MarkdownPanel()
    qtbot.addWidget(panel)
    panel.load(str(doc))
    opened: list[QUrl] = []
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda u: opened.append(u) or True)
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Cancel)
    panel._on_browser_anchor_clicked(QUrl("notes.txt"))
    assert opened == []
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Open)
    panel._on_browser_anchor_clicked(QUrl("notes.txt"))
    assert len(opened) == 1
    panel.cleanup()


def test_email_panel_sanitizes_html_body(tmp_path, qtbot):
    from atbcmder.ui.universal_viewer.email_panel import EmailPanel
    eml = tmp_path / "m.eml"
    eml.write_text(
        "From: a@b.c\nTo: d@e.f\nSubject: hi\nMIME-Version: 1.0\n"
        "Content-Type: text/html; charset=utf-8\n\n"
        "<html><head><style>body{display:none}</style></head><body>"
        "<p onclick=\"x()\">Hello</p><script>steal()</script>"
        "<a href=\"javascript:steal()\">click</a><iframe src=\"https://e\"></iframe>"
        "</body></html>\n"
    )
    panel = EmailPanel()
    qtbot.addWidget(panel)
    panel.load(str(eml))
    _assert_links_intercepted(panel.browser)
    body = panel._body_fragment or ""
    assert "Hello" in body
    for bad in ("steal", "onclick", "iframe", "display:none", "javascript"):
        assert bad not in body
    panel.cleanup()


def test_notebook_panel_rejects_base64_breakout_and_raw_html(tmp_path, qtbot):
    from atbcmder.ui.universal_viewer.notebook_panel import NotebookPanel
    nb = {
        "nbformat": 4, "nbformat_minor": 5, "metadata": {},
        "cells": [
            {"cell_type": "markdown", "metadata": {}, "source": "# T\n<script>evil()</script>"},
            {"cell_type": "code", "metadata": {}, "execution_count": 1, "source": "x",
             "outputs": [
                 {"output_type": "display_data", "metadata": {},
                  "data": {"image/png": PNG_1PX + '"/><img src=x onerror="evil()'}},
                 {"output_type": "display_data", "metadata": {},
                  "data": {"image/png": PNG_1PX}},
                 {"output_type": "display_data", "metadata": {},
                  "data": {"text/html": "<b>bold</b><iframe src='https://e'></iframe>"}},
             ]},
        ],
    }
    path = tmp_path / "n.ipynb"
    path.write_text(json.dumps(nb))
    panel = NotebookPanel()
    qtbot.addWidget(panel)
    panel.load(str(path))
    _assert_links_intercepted(panel.browser)
    html = panel._last_cards_html or ""
    assert "evil" not in html
    assert "iframe" not in html
    assert "<b>bold</b>" in html
    assert f"data:image/png;base64,{PNG_1PX}" in html
    panel.cleanup()
