"""FictionBook and Kindle files in the book reader."""
from __future__ import annotations

import gc
import os
import sys
import types

import pytest

from atbcmder.core.file_type_registry import EditorKind, PanelId, resolve_editor_kind, resolve_viewer_panel
from atbcmder.ui.universal_viewer import mobi_reader
from atbcmder.ui.universal_viewer.epub_book import EpubError
from atbcmder.ui.universal_viewer.epub_panel import SimpleEpubPanel
from atbcmder.ui.universal_viewer.fb2_reader import read_fb2
from tests.viewer._loading import wait_loaded

PIXEL = ("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQ"
         "DwAEhQGAhKmMIQAAAABJRU5ErkJggg==")
BOOK = f"""<?xml version="1.0" encoding="windows-1251"?>
<FictionBook xmlns="http://www.gribuser.ru/xml/fictionbook/2.0" xmlns:l="http://www.w3.org/1999/xlink">
<description><title-info><author><first-name>Анна</first-name><last-name>Петрова</last-name></author>
<book-title>Книга</book-title><annotation><p>About</p></annotation><lang>ru</lang>
<coverpage><image l:href="#cover.png"/></coverpage></title-info>
<publish-info><publisher>House</publisher><year>2001</year></publish-info></description>
<body><title><p>Книга</p></title>
<section id="part"><title><p>Part I</p></title>
  <section id="c1"><title><p>One</p></title><p>First &lt;b&gt; <emphasis>text</emphasis><a l:href="#n1" type="note">[1]</a></p>
  <poem><stanza><v>line</v></stanza></poem><image l:href="#cover.png"/><empty-line/></section>
  <section id="c2"><title><p>Two</p></title><p>Back to <a l:href="#c1">one</a></p></section>
</section></body>
<body name="notes"><section id="n1"><p>The note</p></section></body>
<binary id="cover.png" content-type="image/png">{PIXEL[:40]}
{PIXEL[40:]}</binary></FictionBook>"""


@pytest.fixture
def book(tmp_path):
    path = tmp_path / "book.fb2"
    path.write_bytes(BOOK.encode("windows-1251"))
    return path


def test_fictionbook_chapters_links_and_pictures(book):
    found = read_fb2(str(book))
    texts = [item.get_content().decode() for item in found.items if item.media_type.endswith("xml")]
    assert [name for name, _linear in found.spine] == [f"chapter-{number}.xhtml" for number in range(1, 5)]
    assert "images/cover.png" in texts[0]
    assert "<h2>Part I" in texts[1] and "First &lt;b&gt; <em>text</em>" in texts[1]  # text is never taken as HTML
    assert 'href="chapter-4.xhtml#n1"' in texts[1] and 'href="chapter-2.xhtml#c1"' in texts[2]
    (part, chapters), notes = found.toc
    assert part.title == "Part I" and [link.title for link in chapters] == ["One", "Two"] and notes.title == "notes"
    assert found.get_item_with_href("images/cover.png").get_content().startswith(b"\x89PNG")
    assert found.get_metadata("DC", "creator") == [("Анна Петрова", {})]
    assert found.get_metadata("DC", "date") == [("2001", {})]


@pytest.mark.parametrize("data", [
    b"<FictionBook><body>", b"<html/>", b"<FictionBook/>",
    b'<!DOCTYPE x [<!ENTITY a "b">]><FictionBook><body><section><p>&a;</p></section></body></FictionBook>'])
def test_unusable_files(tmp_path, data):
    path = tmp_path / "bad.fb2"
    path.write_bytes(data)
    with pytest.raises(EpubError):
        read_fb2(str(path))


def test_reader_opens_fictionbook(qapp, book):
    assert resolve_viewer_panel(str(book)).panel is PanelId.EPUB
    assert resolve_editor_kind(str(book)) is EditorKind.TEXT
    panel = SimpleEpubPanel()
    panel.show()
    panel.load(str(book))
    assert panel.is_loading  # converted in the background
    wait_loaded(panel)
    assert panel.model.metadata.title == "Книга" and panel.toc_model.rowCount() == 2
    assert panel.model.cover_bytes.startswith(b"\x89PNG")
    assert panel.error_banner.isHidden()
    panel.cleanup()


def _fake_package(monkeypatch, unpack) -> None:
    module = types.ModuleType("mobi.kindleunpack")
    module.unpackBook = unpack
    monkeypatch.setitem(sys.modules, "mobi", types.ModuleType("mobi"))
    monkeypatch.setitem(sys.modules, "mobi.kindleunpack", module)
    log = types.ModuleType("loguru")
    log.logger = types.SimpleNamespace(disable=lambda _name: None)
    monkeypatch.setitem(sys.modules, "loguru", log)


def test_old_kindle_books_are_split_at_page_breaks(monkeypatch, tmp_path):
    folders = []

    def unpack(_path, folder, epubver):
        folders.append(folder)
        os.makedirs(os.path.join(folder, "mobi7", "Images"))
        with open(os.path.join(folder, "mobi7", "book.html"), "wb") as page:
            page.write(b'<html><body><p>One <a href="#filepos9">on</a></p><mbp:pagebreak/><p id="filepos9">Two</p></body></html>')
        with open(os.path.join(folder, "mobi7", "Images", "1.png"), "wb") as picture:
            picture.write(b"\x89PNG")
        with open(os.path.join(folder, "mobi7", "toc.ncx"), "w") as contents:
            contents.write('<ncx><navMap><navPoint><navLabel><text>Second</text></navLabel>'
                           '<content src="book.html#filepos9"/></navPoint></navMap></ncx>')

    _fake_package(monkeypatch, unpack)
    found = mobi_reader.read_mobi(str(tmp_path / "a.mobi"))
    assert b'href="chapter-2.xhtml#filepos9"' in found.items[0].get_content()
    assert found.toc[0].title == "Second" and found.toc[0].href == "chapter-2.xhtml#filepos9"
    assert found.get_item_with_href("Images/1.png") is not None
    assert os.path.isdir(folders[0])
    del found
    gc.collect()
    assert not os.path.exists(folders[0])  # the text does not stay on the disk


def test_protected_kindle_books(monkeypatch, tmp_path):
    folders = []

    def unpack(_path, folder, epubver):
        folders.append(folder)
        raise RuntimeError("Book is encrypted")

    _fake_package(monkeypatch, unpack)
    with pytest.raises(EpubError, match="copy-protected"):
        mobi_reader.read_mobi(str(tmp_path / "a.azw3"))
    assert not os.path.exists(folders[0])


def test_kindle_books_without_the_package(qapp, monkeypatch, tmp_path):
    monkeypatch.setitem(sys.modules, "mobi", None)
    monkeypatch.setitem(sys.modules, "mobi.kindleunpack", None)
    path = tmp_path / "a.mobi"
    path.write_bytes(b"x")
    panel = SimpleEpubPanel()
    panel.show()
    panel.load(str(path))
    wait_loaded(panel)
    assert panel.error_banner.isVisible() and "'mobi'" in panel.error_label.text()
    assert "EPUB" not in panel.error_label.text()
    panel.cleanup()
