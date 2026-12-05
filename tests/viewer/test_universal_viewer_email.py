"""Unit tests for EmailPanel and email_helpers in Universal Viewer."""
from __future__ import annotations

import base64
import email.message
import email.policy
import os
import pytest
from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QTextDocument
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

from atbcmder.core.i18n import change_language
from atbcmder.ui.universal_viewer.dialog import UniversalViewerDialog
from atbcmder.ui.universal_viewer.email_helpers import (
    extract_all_attachments,
    extract_attachment_bytes,
    parse_email_bytes,
    sanitize_attachment_filename,
)
from atbcmder.ui.universal_viewer.email_panel import EmailPanel, _build_email_css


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

    # Attachments (chips + legacy list)
    assert not panel.attach_frame.isHidden()
    assert panel.attach_list.count() == 1
    assert "report.txt" in panel.attach_list.item(0).text()
    assert len(panel._attach_chips) == 1
    assert panel.attach_flow_layout.count() == 1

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


def test_email_panel_inline_cid_and_zoom(tmp_path, qapp: QApplication):
    png_bytes = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII="
    )

    eml_file = tmp_path / "inline_cid.eml"
    eml_content = f"""From: test@example.com
Subject: Inline CID Test
MIME-Version: 1.0
Content-Type: multipart/related; boundary="BOUND_CID"

--BOUND_CID
Content-Type: text/html; charset="utf-8"

<p>Hello <img src="cid:logo123@domain.com" /> world</p>

--BOUND_CID
Content-Type: image/png
Content-ID: <logo123@domain.com>
Content-Disposition: inline
Content-Transfer-Encoding: base64

{base64.b64encode(png_bytes).decode('ascii')}
--BOUND_CID--
"""
    eml_file.write_text(eml_content, encoding="utf-8")

    panel = EmailPanel()
    panel.load(str(eml_file))
    assert panel.is_loaded is True

    res = panel.browser.document().resource(
        QTextDocument.ResourceType.ImageResource,
        QUrl("cid:logo123@domain.com"),
    )
    assert res is not None

    panel.zoom_in()
    panel.zoom_out()
    panel.reset_zoom()

    panel.retranslate_ui()
    assert panel.af_title.text() != ""

    panel.cleanup()
    panel.deleteLater()


def test_email_panel_size_cap_non_blocking(tmp_path, qtbot, monkeypatch):
    eml_file = tmp_path / "huge.eml"
    eml_file.write_text("From: a@b.com\nSubject: Big\n\n" + "X" * 200, encoding="utf-8")
    monkeypatch.setattr(EmailPanel, "MAX_RENDER_SIZE", 50)

    panel = EmailPanel()
    qtbot.addWidget(panel)
    panel.load(str(eml_file))
    assert not panel.error_banner.isHidden()
    assert "too large" in panel.error_label.text().lower()
    panel.cleanup()


def test_email_lazy_attachment_decoding_and_sanitization(tmp_path, monkeypatch):
    payload_bytes = b"SECRET_ATTACHMENT_BYTES_1234567890"
    b64_payload = base64.b64encode(payload_bytes).decode("ascii")
    raw_eml = (
        "From: sender@example.com\r\n"
        "To: recv@example.com\r\n"
        "Cc: cc1@example.com, cc2@example.com\r\n"
        "Reply-To: reply@example.com\r\n"
        "Subject: Lazy Test\r\n"
        "MIME-Version: 1.0\r\n"
        'Content-Type: multipart/mixed; boundary="B1"\r\n\r\n'
        "--B1\r\n"
        'Content-Type: text/plain; charset="utf-8"\r\n\r\n'
        "Hello body.\r\n"
        "--B1\r\n"
        'Content-Type: application/octet-stream; name="../../evil.bin"\r\n'
        'Content-Disposition: attachment; filename="../../evil.bin"\r\n'
        "Content-Transfer-Encoding: base64\r\n\r\n"
        f"{b64_payload}\r\n"
        "--B1--\r\n"
    ).encode("utf-8")

    decoded_attachment_parts: list[str] = []
    orig_get_payload = email.message.Message.get_payload

    def _spy_get_payload(self, i=None, decode=False):
        if decode and "attachment" in str(self.get("Content-Disposition", "")).lower():
            decoded_attachment_parts.append(str(self.get_filename()))
        return orig_get_payload(self, i=i, decode=decode)

    monkeypatch.setattr(email.message.Message, "get_payload", _spy_get_payload)

    parsed = parse_email_bytes(raw_eml)
    assert parsed.cc == "cc1@example.com, cc2@example.com"
    assert parsed.reply_to == "reply@example.com"
    assert len(parsed.attachments) == 1
    assert parsed.attachments[0].filename == "evil.bin"
    assert parsed.attachments[0].estimated_size == len(payload_bytes)
    # Attachment payload must NOT be decoded during initial parse.
    assert decoded_attachment_parts == []

    eml_file = tmp_path / "lazy.eml"
    eml_file.write_bytes(raw_eml)
    extracted = extract_attachment_bytes(str(eml_file), parsed.attachments[0].part_index)
    assert extracted == payload_bytes
    assert len(decoded_attachment_parts) == 1

    assert sanitize_attachment_filename("..\\..\\dir/secret.txt") == "secret.txt"
    assert sanitize_attachment_filename("..") == "attachment.bin"


def test_email_panel_cc_reply_to_modes_light_paper_and_attachments(tmp_path, qtbot, monkeypatch):
    att1 = base64.b64encode(b"alpha-content").decode("ascii")
    att2 = base64.b64encode(b"beta-content").decode("ascii")
    eml_file = tmp_path / "rich.eml"
    eml_file.write_text(
        "From: alice@example.com\n"
        "To: bob@example.com\n"
        "Cc: carol@example.com\n"
        "Reply-To: support@example.com\n"
        "Subject: Rich Modes Test\n"
        "MIME-Version: 1.0\n"
        'Content-Type: multipart/mixed; boundary="M1"\n\n'
        "--M1\n"
        'Content-Type: text/html; charset="utf-8"\n\n'
        "<h2>Heading</h2><p>HTML Body Text</p>\n"
        "--M1\n"
        'Content-Type: text/plain; charset="utf-8"\n\n'
        "Plain Body Version\n"
        "--M1\n"
        'Content-Type: text/plain; name="note.txt"\n'
        'Content-Disposition: attachment; filename="note.txt"\n'
        "Content-Transfer-Encoding: base64\n\n"
        f"{att1}\n"
        "--M1\n"
        'Content-Type: text/plain; name="note.txt"\n'
        'Content-Disposition: attachment; filename="note.txt"\n'
        "Content-Transfer-Encoding: base64\n\n"
        f"{att2}\n"
        "--M1--\n",
        encoding="utf-8",
    )

    panel = EmailPanel()
    qtbot.addWidget(panel)
    panel.load(str(eml_file))

    # Selectable Cc and Reply-To headers
    assert not panel.cc_label.isHidden()
    assert "carol@example.com" in panel.cc_label.text()
    assert panel.cc_label.textInteractionFlags() & Qt.TextInteractionFlag.TextSelectableByMouse
    assert not panel.reply_to_label.isHidden()
    assert "support@example.com" in panel.reply_to_label.text()
    assert panel.reply_to_label.textInteractionFlags() & Qt.TextInteractionFlag.TextSelectableByMouse

    # HTML / Plain Text / Raw Source mode switcher
    assert panel.content_stack.currentWidget() is panel.browser
    assert "HTML Body Text" in panel.browser.toPlainText()

    panel.set_view_mode("plain")
    assert panel.content_stack.currentWidget() is panel.browser
    assert "Plain Body Version" in panel.browser.toPlainText()

    panel.set_view_mode("raw")
    assert panel.content_stack.currentWidget() is panel.raw_viewer
    assert "Reply-To: support@example.com" in panel.raw_viewer.toPlainText()

    panel.set_view_mode("html")
    assert panel.content_stack.currentWidget() is panel.browser

    # Light Paper Background toggle in dark mode
    assert "background-color: #ffffff" in _build_email_css(True, light_paper=True)
    assert "background-color: #1e1e20" in _build_email_css(True, light_paper=False)
    panel.set_light_paper_background(True)
    assert panel.btn_light_paper.isChecked()

    # Attachment preview extracts safely to temp dir and cleans up on panel.cleanup()
    opened_paths: list[str] = []
    panel.preview_opened.connect(opened_paths.append)
    extracted_path = panel.preview_attachment(0, open_dialog=False)
    assert extracted_path is not None
    assert os.path.isfile(extracted_path)
    assert open(extracted_path, "rb").read() == b"alpha-content"
    assert opened_paths == [extracted_path]
    temp_dir = os.path.dirname(extracted_path)

    # Save All extracts both colliding filenames cleanly
    out_dir = tmp_path / "saved_all"
    out_dir.mkdir()
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *a, **k: str(out_dir))
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: QMessageBox.StandardButton.Ok)
    written = panel._save_all_attachments()
    assert len(written) == 2
    assert sorted(os.path.basename(p) for p in written) == ["note (1).txt", "note.txt"]
    assert {open(p, "rb").read() for p in written} == {b"alpha-content", b"beta-content"}

    # Cleanup removes preview temp directories
    panel.cleanup()
    assert not os.path.exists(temp_dir)


def test_email_panel_async_load_and_i18n(tmp_path, qtbot):
    eml_file = tmp_path / "async.eml"
    eml_file.write_text(
        "From: async@example.com\nTo: u@example.com\nCc: c@example.com\n"
        "Subject: Async Loaded Subject\n\nAsync body content.",
        encoding="utf-8",
    )

    panel = EmailPanel()
    qtbot.addWidget(panel)
    panel.load(str(eml_file), async_load=True)
    qtbot.waitUntil(lambda: panel.subject_label.text() == "Async Loaded Subject", timeout=5000)
    assert "Async body content." in panel.browser.toPlainText()

    try:
        change_language("zh_CN")
        panel.retranslate_ui()
        assert panel.btn_mode_text.text() == "纯文本"
        assert panel.btn_mode_raw.text() == "原始源码"
        assert panel.btn_light_paper.text() == "白纸背景"
        assert panel.btn_save_all_attach.text() == "全部保存..."
        assert "抄送:" in panel.cc_label.text()
    finally:
        change_language("en")
        panel.cleanup()


# --- Properties -------------------------------------------------------------

from hypothesis import example, given  # noqa: E402

from tests._strategies import digitish_text  # noqa: E402

from atbcmder.ui.universal_viewer.email_helpers import estimate_part_size  # noqa: E402


@given(digitish_text(exclude=";\"\\", max_size=12).filter(lambda s: s.isprintable() and s.strip() == s))
@example("²")
def test_estimate_part_size_survives_any_size_parameter(size_text):
    """The size comes from the message file, so ``size=²`` must not raise.

    Parsed the way the viewer parses an .eml (``policy.default``), where a raw
    8-bit parameter comes back as ``str``.
    """
    raw = f"Content-Disposition: attachment; size={size_text}\nContent-Transfer-Encoding: base64\n\naGVsbG8=\n"
    part = email.message_from_bytes(raw.encode("utf-8"), policy=email.policy.default)
    size = estimate_part_size(part)
    assert size >= 0
    if size_text.isascii() and size_text.isdecimal():
        assert size == int(size_text)
