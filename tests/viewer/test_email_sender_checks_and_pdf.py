"""Sender-check badges, link destinations and PDF export of the e-mail viewer."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, QUrl

from atbcmder.ui.universal_viewer.email_auth import read_sender_checks
from atbcmder.ui.universal_viewer.email_panel import EmailPanel
from atbcmder.ui.universal_viewer.link_policy import _link_text, describe_destination

GMAIL = """mx.example.net;
       dkim=pass header.i=@shop.test header.s=s1 header.b="ab;cd";
       spf=softfail (example.net: domain; of (x) y) smtp.mailfrom=a@shop.test;
       dmarc=fail (p=NONE sp=NONE) header.from=shop.test"""


def _results(*headers: str, received: tuple[str, ...] = ()) -> dict[str, str]:
    return {c.method: c.result for c in read_sender_checks(headers, received).checks}


def test_all_methods_are_read() -> None:
    checks = read_sender_checks([GMAIL])
    assert checks.server == "mx.example.net"
    assert [(c.method, c.result, c.passed, c.failed) for c in checks.checks] == [
        ("spf", "softfail", False, True), ("dkim", "pass", True, False), ("dmarc", "fail", False, True)]
    assert checks.checks[0].detail == "spf=softfail smtp.mailfrom=a@shop.test"


def test_headers_below_the_topmost_are_ignored() -> None:
    assert _results("mx.test; spf=fail", "mx.test; spf=pass; dkim=pass; dmarc=pass") == {"spf": "fail"}


def test_one_valid_signature_is_enough() -> None:
    assert _results("mx; dkim=fail header.d=a; dkim=pass header.d=b; dkim=fail header.d=c") == {"dkim": "pass"}


def test_a_comment_or_quoted_text_cannot_pose_as_a_result() -> None:
    assert _results('mx; spf=fail (x; dmarc=pass) reason="; dkim=pass"') == {"spf": "fail"}


def test_received_spf_is_the_fallback() -> None:
    assert _results(received=("Pass (mx: domain of a) client-ip=1.2.3.4;", "Fail")) == {"spf": "pass"}
    assert _results("mx; spf=fail", received=("pass",)) == {"spf": "fail"}


@pytest.mark.parametrize("value", ["", ";", "mx", "mx; none", "mx; spf", "mx; spf=", "((((", 'mx; "', "mx; \\", ";" * 100_000])
def test_malformed_headers_give_no_checks(value: str) -> None:
    assert _results(value) == {}


def _message(path: Path, headers: str = "", body: str = "Hello", kind: str = "plain") -> str:
    path.write_bytes((
        f"{headers}From: Ann <ann@shop.test>\r\nTo: bob@home.test\r\nSubject: Offer <1>\r\n"
        f"Content-Type: text/{kind}; charset=utf-8\r\n\r\n{body}\r\n").encode())
    return str(path)


@pytest.fixture
def panel(qtbot) -> EmailPanel:
    widget = EmailPanel()
    qtbot.addWidget(widget)
    widget.resize(700, 500)
    widget.show()
    return widget


def test_badges_follow_the_message(panel, tmp_path) -> None:
    header = "Authentication-Results: " + GMAIL.replace("\n", "\r\n") + "\r\n"
    panel.load(_message(tmp_path / "a.eml", header))
    assert [b.text() for b in panel._check_badges] == ["✕ SPF: softfail", "✓ DKIM: pass", "✕ DMARC: fail"]
    assert panel._checks_row.isVisible()
    assert panel._check_badges[0].toolTip() == (
        "<p>spf=softfail smtp.mailfrom=a@shop.test<br/>Reported by mx.example.net</p>")
    panel.retranslate_ui()
    panel.load(_message(tmp_path / "b.eml"))
    assert panel._check_badges == [] and not panel._checks_row.isVisible()


# -- links ------------------------------------------------------------------

def test_destination_names_the_host_first() -> None:
    text = describe_destination(QUrl("https://bank.test.evil.test/login?u=<b>x"), "click here")
    assert text.startswith("<p><b>bank.test.evil.test</b><br/>") and "<b>x" not in text and "⚠" not in text


@pytest.mark.parametrize("shown, warns", [
    ("https://bank.test/login", True), ("www.bank.test", True), ("bank.test", True),
    ("evil.test", False), ("https://www.evil.test/a", False), ("Evil.TEST", False),
    ("Read more", False), ("3.5 percent", False), ("", False),
])
def test_deceptive_link_text_is_flagged(shown: str, warns: bool) -> None:
    text = describe_destination(QUrl("https://evil.test/a"), shown)
    assert ("⚠" in text) is warns


def test_look_alike_letters_are_shown_as_ascii() -> None:
    assert "<b>xn--" in describe_destination(QUrl("https://аpple.test/"))  # Cyrillic а


def test_mail_address_and_endless_urls() -> None:
    assert "ann@shop.test" in describe_destination(QUrl("mailto:ann@shop.test"))
    assert len(describe_destination(QUrl("https://a.test/" + "x" * 50_000))) < 1000


def test_link_text_under_the_pointer(panel, tmp_path) -> None:
    body = '<p><a href="https://evil.test/">www.<b>bank</b>.test</a> tail</p>'
    panel.load(_message(tmp_path / "a.eml", body=body, kind="html"))
    browser = panel.browser
    cursor = browser.textCursor()
    cursor.setPosition(browser.toPlainText().index("bank") + 1)
    rect = browser.cursorRect(cursor)
    assert _link_text(browser, rect.center() + QPoint(2, 0)) == "www.bank.test"
    assert _link_text(browser, QPoint(5, 400)) == ""


# -- PDF --------------------------------------------------------------------

def _pdf_text(path: Path) -> str:
    from PySide6.QtPdf import QPdfDocument

    document = QPdfDocument()
    assert document.load(str(path)) == QPdfDocument.Error.None_
    return "".join(document.getAllText(page).text() for page in range(document.pageCount()))


@pytest.mark.skipif(sys.platform not in ("darwin", "linux"), reason="needs the PDF printer of Qt")
def test_pdf_holds_header_and_body(panel, tmp_path) -> None:
    panel.load(_message(tmp_path / "a.eml", body="Body line\n" * 100))
    target = tmp_path / "out.pdf"
    assert panel.btn_export_pdf.isEnabled() and panel.export_pdf(str(target))
    text = _pdf_text(target)
    assert "Offer <1>" in text and "ann@shop.test" in text and text.count("Body line") == 100


def test_pdf_needs_a_message_and_a_writable_place(panel, tmp_path) -> None:
    assert not panel.export_pdf(str(tmp_path / "none.pdf"))
    assert not panel.btn_export_pdf.isEnabled()
    panel.load(_message(tmp_path / "a.eml"))
    assert not panel.export_pdf(str(tmp_path / "missing" / "out.pdf"))
