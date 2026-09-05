"""Unit tests for EmailPanel in Universal Viewer."""
from __future__ import annotations

import os
import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from atbcmder.ui.universal_viewer.email_panel import EmailPanel
from atbcmder.ui.universal_viewer.dialog import UniversalViewerDialog


def test_email_panel_html_and_attachment(tmp_path, qapp: QApplication):
    eml_file = tmp_path / "test.eml"
    eml_content = """From: "Alice Wonderland" <alice@example.com>
To: "Bob Builder" <bob@example.com>
Subject: Project Update Notice
Date: Mon, 1 Sep 2026 10:00:00 +0000
MIME-Version: 1.0
Content-Type: multipart/mixed; boundary="BOUNDARY123"

--BOUNDARY123
Content-Type: text/html; charset="utf-8"

<h1>Release Status</h1>
<p>Everything is progressing smoothly.</p>

--BOUNDARY123
Content-Type: text/plain; name="report.txt"
Content-Disposition: attachment; filename="report.txt"

Attachment Content Line 1
--BOUNDARY123--
"""
    eml_file.write_text(eml_content, encoding="utf-8")

    panel = EmailPanel()
    panel.load(str(eml_file))
    assert panel.is_loaded is True
    assert panel.error_banner.isHidden()

    # Headers
    assert panel.subject_label.text() == "Project Update Notice"
    assert "Alice Wonderland" in panel.from_label.text()
    assert "Bob Builder" in panel.to_label.text()
    assert "2026" in panel.date_label.text()

    # Body
    plain_body = panel.browser.toPlainText()
    assert "Release Status" in plain_body
    assert "Everything is progressing smoothly" in plain_body

    # Attachments
    assert not panel.attach_frame.isHidden()
    assert panel.attach_list.count() == 1
    assert "report.txt" in panel.attach_list.item(0).text()

    # Search
    panel._find_text("progressing", forward=True)
    assert panel.browser.textCursor().hasSelection()
    assert panel.browser.textCursor().selectedText() == "progressing"

    panel.cleanup()
    panel.deleteLater()


def test_email_panel_plain_text(tmp_path, qapp: QApplication):
    eml_file = tmp_path / "plain.eml"
    eml_content = """From: simple@example.com
To: user@example.com
Subject: Plain Text Only
Date: Tue, 2 Sep 2026 12:00:00 +0000
Content-Type: text/plain; charset="utf-8"

This is a simple plain text message.
"""
    eml_file.write_text(eml_content, encoding="utf-8")

    panel = EmailPanel()
    panel.load(str(eml_file))
    assert panel.is_loaded is True
    assert panel.subject_label.text() == "Plain Text Only"
    assert "simple plain text" in panel.browser.toPlainText()
    assert panel.attach_frame.isHidden()

    panel.cleanup()
    panel.deleteLater()


def test_email_panel_empty(tmp_path, qapp: QApplication):
    empty_eml = tmp_path / "empty.eml"
    empty_eml.write_bytes(b"")

    panel = EmailPanel()
    panel.load(str(empty_eml))
    assert not panel.error_banner.isHidden()
    panel.cleanup()
    panel.deleteLater()


def test_dialog_routes_email(tmp_path, qapp: QApplication):
    eml_file = tmp_path / "message.eml"
    eml_file.write_text("From: a@b.com\nSubject: Hi\n\nBody", encoding="utf-8")

    dlg = UniversalViewerDialog(str(eml_file))
    assert isinstance(dlg.stack.currentWidget(), EmailPanel)
    dlg.close()
    dlg.deleteLater()
