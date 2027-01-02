"""Comic books, Debian packages, mailboxes and Outlook messages in the viewer."""
from __future__ import annotations

import datetime as dt
import io
import os
import struct
import tarfile
import zipfile
from pathlib import Path

import py7zr
import pytest
import pyzipper
from PySide6.QtCore import QBuffer, QIODevice, Qt
from PySide6.QtGui import QColor, QImage, QKeyEvent
from PySide6.QtCore import QEvent
from pytestqt.qtbot import QtBot

from atbcmder.core.archive_drivers import ArchivePasswordRequired, ArchiveWrongPassword
from atbcmder.ui.universal_viewer import comic_panel, comic_reader
from atbcmder.ui.universal_viewer.archive_listing import list_archive
from atbcmder.ui.universal_viewer.archive_panel import ArchiveInspectorPanel
from atbcmder.ui.universal_viewer.archive_tree_helper import extract_archive_members, extract_member_for_preview
from atbcmder.ui.universal_viewer.comic_panel import ComicPanel, join_pages
from atbcmder.ui.universal_viewer.comic_reader import natural_key, open_comic, read_member, title_of
from atbcmder.ui.universal_viewer.deb_reader import parse_control, read_ar_members
from atbcmder.ui.universal_viewer.email_helpers import extract_attachment_bytes, parse_email_file
from atbcmder.ui.universal_viewer.email_panel import EmailPanel
from atbcmder.ui.universal_viewer.mail_source import index_mailbox, read_message, strip_emlx
from atbcmder.ui.universal_viewer.mailbox_panel import MailboxPanel
from atbcmder.ui.universal_viewer.outlook_msg import decompress_rtf, msg_to_rfc822, rtf_to_text
from atbcmder.ui.universal_viewer.panel_factory import panel_class_for_file
from atbcmder.ui.universal_viewer.structured_panel import ViewerFileError
from tests.viewer._loading import wait_loaded
from tests.viewer._ole_writer import Tree, binary, properties, text, write_ole

# --- comics ---------------------------------------------------------------

INFO = b"""<ComicInfo><Title>Dawn</Title><Series>Harbour</Series><Number>3</Number><Year>2021</Year>
<Writer>A. Writer</Writer><Manga>YesAndRightToLeft</Manga></ComicInfo>"""


def _page(number: int, width: int = 40, height: int = 60) -> bytes:
    image = QImage(width, height, QImage.Format.Format_RGB32)
    image.fill(QColor(number * 20, 0, 0))
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    return bytes(buffer.data().data())


def _members(count: int = 11) -> dict[str, bytes]:
    pages = {f"book/page_{n}.png": _page(n) for n in range(count, 0, -1)}
    return {**pages, "ComicInfo.xml": INFO, "__MACOSX/book/._page_1.png": b"x", "book/notes.txt": b"hi"}


def _write_comic(path: Path, members: dict[str, bytes], password: str = "") -> Path:
    if path.suffix == ".cb7":
        with py7zr.SevenZipFile(path, "w", password=password or None) as archive:
            for name, data in members.items():
                archive.writestr(data, name)
    elif path.suffix == ".cbt":
        with tarfile.open(path, "w") as tar:
            for name, data in members.items():
                entry = tarfile.TarInfo(name)
                entry.size = len(data)
                tar.addfile(entry, io.BytesIO(data))
    elif password:
        with pyzipper.AESZipFile(path, "w", encryption=pyzipper.WZ_AES) as zipped:
            zipped.setpassword(password.encode())
            for name, data in members.items():
                zipped.writestr(name, data)
    else:
        with zipfile.ZipFile(path, "w") as zipped:
            for name, data in members.items():
                zipped.writestr(name, data)
    return path


def test_natural_order() -> None:
    names = ["p10.png", "P2.png", "p1.png", "a/p3.png", "p01b.png", "٣.png"]
    assert sorted(names, key=natural_key) == ["٣.png", "a/p3.png", "p1.png", "p01b.png", "P2.png", "p10.png"]


@pytest.mark.parametrize("name", ["a.cbz", "a.cbr", "a.cbt", "a.cb7"])  # the .cbr is a ZIP, as in practice
def test_comic_pages(tmp_path: Path, name: str) -> None:
    book = open_comic(str(_write_comic(tmp_path / name, _members())))
    assert [page.name for page in book.pages] == [f"book/page_{n}.png" for n in range(1, 12)]
    assert read_member(book, book.pages[9]) == _page(10)
    assert (title_of(book), book.year, book.right_to_left) == ("Harbour #3: Dawn", "2021", True)


@pytest.mark.parametrize("name", ["a.cbz", "a.cb7"])
def test_encrypted_comic(qtbot: QtBot, tmp_path: Path, name: str) -> None:
    path = _write_comic(tmp_path / name, {"1.png": _page(1)}, password="open sesame")
    panel = ComicPanel()
    qtbot.addWidget(panel)
    panel.load(str(path))
    wait_loaded(panel)
    assert not panel.unlock_button.isHidden() and not panel.view.has_image()
    panel.unlock("wrong")
    wait_loaded(panel)
    assert not panel.unlock_button.isHidden()
    panel.unlock("open sesame")
    wait_loaded(panel)
    assert panel.banner.isHidden() and panel.view.has_image()
    with pytest.raises((ArchivePasswordRequired, ArchiveWrongPassword)):
        book = open_comic(str(path))
        read_member(book, book.pages[0])


def test_unusable_comics(qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    empty = _write_comic(tmp_path / "empty.cbz", {"readme.txt": b"x"})
    broken = tmp_path / "broken.cbz"
    broken.write_bytes(b"PK\x03\x04" + b"\0" * 50)
    text_file = tmp_path / "text.cbr"
    text_file.write_text("not an archive")
    for path in (empty, broken, text_file):
        with pytest.raises(ViewerFileError):
            open_comic(str(path))
    book = open_comic(str(_write_comic(tmp_path / "big.cbz", {"1.png": b"x" * 2000})))
    monkeypatch.setattr(comic_reader, "MAX_PAGE_BYTES", 1000)
    with pytest.raises(ViewerFileError):
        read_member(book, book.pages[0])


def _open(qtbot: QtBot, path: Path, panel_type: type) -> object:
    assert panel_class_for_file(str(path)) is panel_type
    assert panel_class_for_file(str(path), context="quickview") is panel_type
    panel = panel_type()
    qtbot.addWidget(panel)
    panel.resize(400, 300)
    panel.show()
    panel.load(str(path))
    wait_loaded(panel)
    return panel


def _press(panel: ComicPanel, key: Qt.Key) -> None:
    panel.handle_key_event(QKeyEvent(QEvent.Type.KeyPress, key, Qt.KeyboardModifier.NoModifier))
    wait_loaded(panel)


def test_comic_panel_pages_and_prefetch(qtbot: QtBot, tmp_path: Path) -> None:
    panel = _open(qtbot, _write_comic(tmp_path / "a.cbz", _members(6)), ComicPanel)
    assert isinstance(panel, ComicPanel)
    qtbot.waitUntil(lambda: panel.cached_pages() == [0, 1])
    _press(panel, Qt.Key.Key_Right)
    assert panel.page == 1 and panel.view.source_image().pixelColor(0, 0) == QColor(40, 0, 0)
    qtbot.waitUntil(lambda: panel.cached_pages() == [0, 1, 2])
    _press(panel, Qt.Key.Key_End)
    assert panel.page == 5 and not panel.next_button.isEnabled()
    _press(panel, Qt.Key.Key_Right)
    assert panel.page == 5
    panel.page_box.setValue(3)
    wait_loaded(panel)
    assert panel.page == 2
    panel.dual_button.setChecked(True)
    wait_loaded(panel)
    # Pages 2 and 3, right to left because of ComicInfo.xml.
    spread = panel.view.source_image()
    assert (spread.width(), spread.pixelColor(0, 0), spread.pixelColor(79, 0)) == (80, QColor(60, 0, 0), QColor(40, 0, 0))
    _press(panel, Qt.Key.Key_Left)
    assert panel.page == 0 and panel.view.source_image().width() == 40


def test_comic_fit_width_scrolls_before_turning(qtbot: QtBot, tmp_path: Path) -> None:
    path = _write_comic(tmp_path / "a.cbz", {"1.png": _page(1, 400, 2000), "2.png": _page(2), "3.png": b"damaged"})
    panel = _open(qtbot, path, ComicPanel)
    assert isinstance(panel, ComicPanel)
    panel.fit_width_button.setChecked(True)
    assert panel.view.current_zoom() == pytest.approx(panel.view.viewport().width() / 400)
    _press(panel, Qt.Key.Key_Space)
    assert panel.page == 0 and panel.view.verticalScrollBar().value() > 0
    for _ in range(12):
        _press(panel, Qt.Key.Key_Space)
    assert panel.page == 2 and not panel.banner.isHidden()
    panel.go_to_page(1)
    wait_loaded(panel)
    assert panel.banner.isHidden()


def test_cache_stays_within_its_budget(qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(comic_panel, "CACHE_BYTES", 2 * 40 * 60 * 4)
    panel = _open(qtbot, _write_comic(tmp_path / "a.cbz", _members(8)), ComicPanel)
    assert isinstance(panel, ComicPanel)
    for _ in range(5):
        _press(panel, Qt.Key.Key_Right)
        qtbot.waitUntil(lambda: not panel._prefetch_job.is_running)
    assert panel.page in panel.cached_pages() and len(panel.cached_pages()) <= 2


def test_join_pages_scales_to_the_taller_one(qapp: object) -> None:
    joined = join_pages(QImage(10, 10, QImage.Format.Format_RGB32), QImage(30, 20, QImage.Format.Format_RGB32))
    assert (joined.width(), joined.height()) == (50, 20)


# --- Debian packages ------------------------------------------------------

CONTROL = b"""Package: demo
Version: 1.2-3
Architecture: amd64
Maintainer: Jo Doe <jo@example.test>
Installed-Size: 2048
Depends: libc6 (>= 2.31), python3
Description: A demo
 First line.
 .
 Second line.
"""


def _tar(members: list[tuple[str, bytes | str]], mode: str) -> bytes:
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode=mode) as archive:
        for name, data in members:
            entry = tarfile.TarInfo(name)
            if isinstance(data, str):
                entry.type, entry.linkname = tarfile.SYMTYPE, data
                archive.addfile(entry)
            else:
                entry.size = len(data)
                archive.addfile(entry, io.BytesIO(data))
    return out.getvalue()


def _deb(path: Path, members: list[tuple[str, bytes | str]]) -> Path:
    parts = [("debian-binary", b"2.0\n"), ("control.tar.gz/", _tar([("./control", CONTROL)], "w:gz")),
             ("data.tar.xz", _tar(members, "w:xz"))]
    data = b"!<arch>\n"
    for name, body in parts:
        data += f"{name:<16}{0:<12}{0:<6}{0:<6}{100644:<8}{len(body):<10}`\n".encode() + body + b"\n" * (len(body) % 2)
    path.write_bytes(data)
    return path


def test_deb(qtbot: QtBot, tmp_path: Path) -> None:
    files: list[tuple[str, bytes | str]] = [
        ("./usr/lib/libdemo.so.1", b"library"), ("./usr/lib/libdemo.so", "libdemo.so.1"),
        ("./etc/escape", "../../../outside"), ("./etc/absolute", "/etc/passwd")]
    path = _deb(tmp_path / "demo.deb", files)
    listing = list_archive(str(path))
    assert [entry[0] for entry in listing.entries] == [name for name, _ in files]
    assert listing.package["Description"] == "A demo\nFirst line.\n\nSecond line."

    _folder, extracted = extract_member_for_preview(str(path), "./usr/lib/libdemo.so.1", temp_dir=str(tmp_path / "p"))
    assert Path(extracted).read_bytes() == b"library"
    out = tmp_path / "out"
    written = extract_archive_members(str(path), str(out))
    assert len(written) == 2
    assert os.readlink(out / "usr/lib/libdemo.so") == "libdemo.so.1"
    assert not (out / "etc").exists()

    panel = _open(qtbot, path, ArchiveInspectorPanel)
    assert isinstance(panel, ArchiveInspectorPanel)
    assert not panel.package_card.isHidden()
    for expected in ("1.2-3", "amd64", "2.0 MB", "libc6"):
        assert expected in panel.package_card.as_text()
    assert panel.btn_browse_vfs.isHidden() and panel.tree.topLevelItemCount() == 4
    with zipfile.ZipFile(tmp_path / "a.zip", "w") as archive:
        archive.writestr("a", "b")
    panel.load(str(tmp_path / "a.zip"))
    wait_loaded(panel)
    assert panel.package_card.isHidden() and not panel.btn_browse_vfs.isHidden()


@pytest.mark.parametrize("damage", [lambda d: d[:-40], lambda d: b"x" + d, lambda d: d[:60] + b"zz" + d[62:],
                                    lambda d: d[:80]])
def test_damaged_deb(qtbot: QtBot, tmp_path: Path, damage: object) -> None:
    path = _deb(tmp_path / "demo.deb", [("./a", b"b" * 500)])
    path.write_bytes(damage(path.read_bytes()))  # type: ignore[operator]
    panel = _open(qtbot, path, ArchiveInspectorPanel)
    assert isinstance(panel, ArchiveInspectorPanel)
    assert not panel.error_banner.isHidden()


def test_ar_and_control_parsing() -> None:
    with pytest.raises(ValueError):
        read_ar_members(io.BytesIO(b"!<arch>\n" + b"a".ljust(48) + b"9999999999`\n"))
    assert parse_control(" orphan\nA: 1\nbroken\nB: x\n\ty\n\nC: 2") == {"A": "1", "B": "x\ny"}


# --- mailboxes ------------------------------------------------------------

MBOX = b"""From a@example.test Mon Jan  1 10:00:00 2024
From: =?utf-8?q?J=C3=B6rg?= <a@example.test>
Subject: First
 folded
Date: Mon, 1 Jan 2024 10:00:00 +0000

Hello
>From here it continues.

From the start this was not an envelope.

From b@example.test Tue Jan  2 10:00:00 2024
From: b@example.test
Subject: With file
Date: nonsense
MIME-Version: 1.0
Content-Type: multipart/mixed; boundary=X

--X
Content-Type: text/plain

Body two
--X
Content-Type: text/plain
Content-Disposition: attachment; filename="note.txt"

attached
--X--
"""


@pytest.mark.parametrize("newline", [b"\n", b"\r\n"])
def test_mailbox_index(tmp_path: Path, newline: bytes) -> None:
    path = tmp_path / "a.mbox"
    path.write_bytes(MBOX.replace(b"\n", newline))
    first, second = index_mailbox(str(path))
    assert (first.sender, first.subject) == ("Jörg <a@example.test>", "First folded")
    assert first.timestamp == dt.datetime(2024, 1, 1, 10, tzinfo=dt.timezone.utc).timestamp()
    assert second.timestamp is None
    body = parse_email_file(str(path), first.span).plain_body or ""
    assert "\nFrom here it continues." in body.replace("\r", "") and "not an envelope" in body


def test_mailbox_panel(qtbot: QtBot, tmp_path: Path) -> None:
    path = tmp_path / "a.mbox"
    path.write_bytes(MBOX)
    panel = _open(qtbot, path, MailboxPanel)
    assert isinstance(panel, MailboxPanel)
    assert "First" in panel.email.subject_label.text()
    panel.messages.select_source_row(1)
    wait_loaded(panel)
    assert "With file" in panel.email.subject_label.text()
    (attachment,) = panel.email._attachments
    extracted = panel.email.preview_attachment(0, open_dialog=False)
    assert attachment.filename == "note.txt" and extracted and Path(extracted).read_bytes() == b"attached"
    panel.retranslate_ui()
    wait_loaded(panel)
    assert "With file" in panel.email.subject_label.text()
    panel.prepare_reuse()
    (tmp_path / "b.mbox").write_text("no messages\n")
    panel.load(str(tmp_path / "b.mbox"))
    wait_loaded(panel)
    assert not panel.banner.isHidden()


def test_long_mailbox_shows_its_first_messages_early(tmp_path: Path) -> None:
    path = tmp_path / "a.mbox"
    path.write_bytes((MBOX + b"\n") * 150)
    parts: list[int] = []
    assert len(index_mailbox(str(path), publish=lambda entries: parts.append(len(entries)))) == 300
    assert parts == [200]


def test_emlx(tmp_path: Path) -> None:
    message = b"Subject: Apple\r\nFrom: a@example.test\r\n\r\nBody\r\n"
    path = tmp_path / "1.emlx"
    path.write_bytes(f"{len(message)}      \n".encode() + message + b"<?xml version='1.0'?><plist/>")
    assert read_message(str(path)) == message
    assert parse_email_file(str(path)).subject == "Apple"
    assert strip_emlx(b"Subject: x\n\ny") == b"Subject: x\n\ny"


# --- Outlook --------------------------------------------------------------


def _filetime(moment: dt.datetime) -> bytes:
    return struct.pack("<Q", int((moment - dt.datetime(1601, 1, 1, tzinfo=dt.timezone.utc)).total_seconds()) * 10**7)


def _message(**extra: object) -> Tree:
    tree: Tree = {
        **properties(32, {0x0039: _filetime(dt.datetime(2024, 3, 4, 5, 6, tzinfo=dt.timezone.utc)),
                          0x3FDE: struct.pack("<Q", 65001)}),
        **text(0x0037, "Quarterly – plan"), **text(0x0C1A, "Zoë Doe"), **text(0x5D01, "zoe@example.test"),
        "__recip_version1.0_#00000000": {
            **properties(8, {0x0C15: struct.pack("<Q", 1)}), **text(0x3001, "Bob"), **text(0x39FE, "bob@example.test")},
        "__recip_version1.0_#00000001": {
            **properties(8, {0x0C15: struct.pack("<Q", 2)}), **text(0x3001, "Cy"), **text(0x39FE, "cy@example.test")},
        "__attach_version1.0_#00000000": {
            **properties(8, {}), **binary(0x3701, b"payload" * 1000), **text(0x3707, "../évil.bin")},
    }
    tree.update(extra)  # type: ignore[arg-type]
    return tree


def test_outlook_message(qtbot: QtBot, tmp_path: Path) -> None:
    path = tmp_path / "a.msg"
    path.write_bytes(write_ole({**_message(), **text(0x1000, "Plain"),
                                **binary(0x1013, "<p>Grüße</p><script>alert(1)</script>".encode())}))
    parsed = parse_email_file(str(path))
    assert parsed.subject == "Quarterly – plan"
    assert "Zoë Doe" in parsed.sender and "zoe@example.test" in parsed.sender
    assert "bob@example.test" in parsed.to and "cy@example.test" in parsed.cc
    assert "2024" in parsed.date and parsed.plain_body and parsed.plain_body.strip() == "Plain"
    assert parsed.html_body and "Grüße" in parsed.html_body and "alert" not in parsed.html_body
    (attachment,) = parsed.attachments
    assert attachment.filename == "évil.bin"
    assert extract_attachment_bytes(str(path), attachment.part_index) == b"payload" * 1000
    panel = _open(qtbot, path, EmailPanel)
    assert isinstance(panel, EmailPanel)
    assert "Quarterly" in panel.subject_label.text()


def test_outlook_message_keeps_the_sender_checks(tmp_path: Path) -> None:
    received = "Received: from a\r\nAuthentication-Results: mx.test;\r\n spf=pass;\r\n dkim=fail\r\nSubject: x\r\n"
    path = tmp_path / "a.msg"
    path.write_bytes(write_ole({**_message(), **text(0x007D, received)}))
    checks = parse_email_file(str(path)).sender_checks
    assert checks.server == "mx.test" and [c.result for c in checks.checks] == ["pass", "fail"]


def test_outlook_message_with_only_rtf(tmp_path: Path) -> None:
    rtf = rb"{\rtf1\ansi\ansicpg1252{\fonttbl{\f0 Arial;}}\uc1 Caf\'e9 \u8364? 5\par{\*\generator X}Next}"
    path = tmp_path / "a.msg"
    path.write_bytes(write_ole({**_message(), **binary(0x1009, struct.pack("<II4sI", len(rtf), len(rtf), b"MELA", 0) + rtf)}))
    assert (parse_email_file(str(path)).plain_body or "").split() == ["Café", "€", "5", "Next"]


def test_rtf_decompression() -> None:
    # The example of MS-OXRTFCP 3.1.
    data = bytes.fromhex("2d0000002b0000004c5a4675f1c5c7a703000a0072637067313235423"
                         "20af32068656c090020627705b06c647d0a800fa0")
    assert decompress_rtf(data) == b"{\\rtf1\\ansi\\ansicpg1252\\pard hello world}\r\n"
    assert decompress_rtf(data[:30]) and decompress_rtf(b"") == b""
    assert rtf_to_text(rb"{\rtf1\fromhtml1{\*\htmltag64 <p>}\htmlrtf {\htmlrtf0 Hi\htmlrtf }\htmlrtf0}") == "Hi"


@pytest.mark.parametrize("data", [b"not ole", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 600, write_ole({"a": b"b"})])
def test_damaged_outlook_message(qtbot: QtBot, tmp_path: Path, data: bytes) -> None:
    path = tmp_path / "a.msg"
    path.write_bytes(data)
    with pytest.raises(ValueError):
        msg_to_rfc822(str(path))
    panel = _open(qtbot, path, EmailPanel)
    assert isinstance(panel, EmailPanel)
    assert not panel.error_banner.isHidden()
