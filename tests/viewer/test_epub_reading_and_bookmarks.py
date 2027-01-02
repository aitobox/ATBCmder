"""Reading EPUB files without third-party libraries, and the reader's bookmarks."""
from __future__ import annotations

import struct
import zipfile
from pathlib import Path

import pytest

from atbcmder.core.config import Config
from atbcmder.ui.universal_viewer import epub_book
from atbcmder.ui.universal_viewer.epub_bookmarks import EpubBookmark, load_bookmarks, toggle_bookmark
from atbcmder.ui.universal_viewer.epub_panel import SimpleEpubPanel, _EpubModel
from tests.viewer._epub import chapter_xhtml, write_epub

CHAPTERS = [
    ("One", "text/one.xhtml", "<h1>One</h1>" + "<p>alpha</p>" * 200),
    ("Two", "text/two.xhtml", '<h1 id="t">Two</h1><p>beta</p>'),
    ("Three", "text/three.xhtml", "<p>gamma</p>"),
]


@pytest.fixture
def store(monkeypatch: pytest.MonkeyPatch) -> dict[str, object]:
    values: dict[str, object] = {}
    monkeypatch.setattr(Config, "get", lambda self, s, k, default=None: values.get(f"{s}.{k}", default))
    monkeypatch.setattr(Config, "set", lambda self, s, k, v: values.update({f"{s}.{k}": v}))
    return values


def _model(path: Path) -> _EpubModel:
    model = _EpubModel()
    model.load(str(path))
    return model


def test_metadata_reading_order_and_cover(tmp_path: Path) -> None:
    path = tmp_path / "b.epub"
    write_epub(
        path, title="Tom & Jerry", chapters=CHAPTERS, toc=[("Start", "text/one.xhtml")],
        metadata='<dc:creator>Ada</dc:creator><dc:creator>Alan</dc:creator><dc:language>en</dc:language>'
                 '<dc:publisher>Orbit</dc:publisher><meta name="cover" content="x0"/>',
        extra={"img/front.jpg": ("image/jpeg", b"JPEG")},
    )
    model = _model(path)
    assert model.metadata.title == "Tom & Jerry"
    assert model.metadata.authors == ["Ada", "Alan"]
    assert model.metadata.publisher == "Orbit"
    assert [c.href for c in model.spine] == [f"OEBPS/{name}" for _t, name, _b in CHAPTERS]
    assert model.spine[0].title == "Start"
    assert not any(chapter.is_loaded for chapter in model.spine)
    assert model.cover_bytes == b"JPEG"
    assert b"gamma" in model.get_chapter_bytes(2)


def test_nested_contents_of_epub2(tmp_path: Path) -> None:
    path = tmp_path / "b.epub"
    point = "<navPoint><navLabel><text>{}</text></navLabel><content src='{}'/>{}</navPoint>"
    write_epub(path, chapters=CHAPTERS, ncx=point.format(
        "Part", "text/one.xhtml", point.format("Inner", "text/two.xhtml#t", "")))
    toc = _model(path).toc
    assert [(e.title, e.chapter_index) for e in toc] == [("Part", 0)]
    assert [(e.title, e.chapter_index) for e in toc[0].children] == [("Inner", 1)]


def test_contents_of_epub3_with_entities_and_headings(tmp_path: Path) -> None:
    path = tmp_path / "b.epub"
    write_epub(path, chapters=CHAPTERS, nav=(
        '<html xmlns:epub="http://www.idpf.org/2007/ops"><body>'
        '<nav epub:type="landmarks"><ol><li><a href="../text/three.xhtml">Cover</a></li></ol></nav>'
        '<nav epub:type="toc"><h1>Contents</h1><ol><li><span>Part&nbsp;I</span><ol>'
        '<li><a href="../text/one.xhtml">One <b>!</b></a></li></ol></li>'
        '<li><a href="../text/two.xhtml#t">Two</a></li></ol></nav></body></html>'))
    toc = _model(path).toc
    assert [(e.title, e.chapter_index) for e in toc] == [("Part I", -1), ("Two", 1)]
    assert [(e.title, e.chapter_index) for e in toc[0].children] == [("One !", 0)]


def test_book_without_contents_or_container_lists_its_chapters(tmp_path: Path) -> None:
    path = tmp_path / "b.epub"
    write_epub(path, chapters=CHAPTERS, raw={"META-INF/container.xml": b"<broken"})
    assert [(e.title, e.chapter_index) for e in _model(path).toc] == [("one", 0), ("two", 1), ("three", 2)]


def test_paths_outside_the_archive_are_never_read(tmp_path: Path) -> None:
    (tmp_path / "secret.txt").write_text("secret")
    path = tmp_path / "b.epub"
    write_epub(path, chapters=CHAPTERS, raw={"../secret.txt": b"planted"})
    model = _model(path)
    assert model.item_for_href("../../../secret.txt", "OEBPS/text/one.xhtml") is None
    assert model.item_for_href(f"file://{tmp_path}/secret.txt") is None
    assert model.item_for_href(str(tmp_path / "secret.txt")) is None


def test_entity_bomb_and_external_entities_are_refused(tmp_path: Path) -> None:
    path = tmp_path / "b.epub"
    write_epub(path, chapters=CHAPTERS, raw={"OEBPS/content.opf": (
        b'<!DOCTYPE p [<!ENTITY a "aaaa"><!ENTITY x SYSTEM "file:///etc/passwd">]>'
        b"<package><metadata>&a;&x;</metadata></package>")})
    with pytest.raises(epub_book.EpubError):
        epub_book.read_epub(str(path))


def test_member_that_unpacks_to_more_than_its_declared_size_is_bounded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = tmp_path / "b.zip"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("big", b"0" * 200_000)
    data = bytearray(path.read_bytes())
    directory = data.index(b"PK\x01\x02")
    data[directory + 24:directory + 28] = struct.pack("<I", 10)
    path.write_bytes(bytes(data))
    archive = epub_book.EpubArchive(str(path))
    assert archive.size("big") == 10
    with pytest.raises(epub_book.EpubError):
        archive.read("big", 1000)


@pytest.mark.parametrize("algorithm, readable", [
    ("http://www.w3.org/2001/04/xmlenc#aes128-cbc", False),
    ("http://www.idpf.org/2008/embedding", True),
])
def test_copy_protected_books_are_named_as_such(tmp_path: Path, algorithm: str, readable: bool) -> None:
    path = tmp_path / "b.epub"
    write_epub(path, chapters=CHAPTERS, raw={"META-INF/encryption.xml": (
        f"<encryption><EncryptedData><EncryptionMethod Algorithm='{algorithm}'/><CipherData>"
        "<CipherReference URI='OEBPS/text/one.xhtml'/></CipherData></EncryptedData></encryption>").encode()})
    if readable:
        assert epub_book.read_epub(str(path)).spine
    else:
        with pytest.raises(epub_book.EpubError, match="copy-protected"):
            epub_book.read_epub(str(path))


def test_chapters_in_other_encodings() -> None:
    declared = '<?xml version="1.0" encoding="gb2312"?><p>中文</p>'
    assert "中文" in epub_book.chapter_bytes_as_utf8(declared.encode("gb2312")).decode()
    assert "中文" in epub_book.chapter_bytes_as_utf8("<p>中文</p>".encode("utf-16")).decode()
    assert epub_book.chapter_bytes_as_utf8(b"\xef\xbb\xbf<p/>") == b"<p/>"


def test_malformed_chapters_are_served_as_html() -> None:
    good = chapter_xhtml("T", "<p>x</p>").encode()
    assert epub_book.displayable_chapter(good) == ("application/xhtml+xml", good)
    media_type, data = epub_book.displayable_chapter(b"<html><head><title/></head><body><p>a<br>b</body></html>")
    assert media_type.startswith("text/html")
    assert b"<title></title>" in data


def test_next_chapter_is_ready_before_it_is_opened(tmp_path: Path, qtbot, store: dict[str, object]) -> None:
    path = tmp_path / "b.epub"
    write_epub(path, chapters=CHAPTERS, toc=[])
    panel = SimpleEpubPanel()
    qtbot.addWidget(panel)
    panel.load(str(path))
    qtbot.waitUntil(lambda: panel.model.spine[1].is_loaded, timeout=3000)
    assert not panel.model.spine[2].is_loaded
    panel._next_chapter()
    assert "beta" in panel.text_browser.toPlainText()  # no "Loading…" in between
    panel.cleanup()


def test_bookmarks_are_toggled_listed_and_opened(tmp_path: Path, qtbot, store: dict[str, object]) -> None:
    path = tmp_path / "b.epub"
    write_epub(path, chapters=CHAPTERS, toc=[("One", "text/one.xhtml"), ("Two", "text/two.xhtml")])
    panel = SimpleEpubPanel()
    qtbot.addWidget(panel)
    panel.resize(700, 400)
    panel.show()
    panel.load(str(path))
    qtbot.waitUntil(lambda: "alpha" in panel.text_browser.toPlainText(), timeout=3000)
    bar = panel.text_browser.verticalScrollBar()
    bar.setValue(bar.maximum() // 2)
    place = bar.value()

    panel.bookmark_btn.toggle_action.trigger()
    assert [(b.chapter, b.title) for b in load_bookmarks(str(path))] == [(0, "One")]

    panel._next_chapter()
    panel.bookmark_btn.rebuild_menu()
    entries = [a for a in panel.bookmark_btn.menu().actions() if not a.isSeparator()]
    assert len(entries) == 2 and entries[1].text().startswith("One\t")
    entries[1].trigger()
    assert panel._current_chapter_index == 0
    assert abs(bar.value() - place) <= 2

    panel.bookmark_btn.toggle_action.trigger()
    assert load_bookmarks(str(path)) == []
    panel.cleanup()


def test_damaged_bookmarks_are_ignored(store: dict[str, object]) -> None:
    toggle_bookmark("/b.epub", EpubBookmark(2, 0.5, "x"))
    key = next(iter(store))
    store[key] = [*store[key], "junk", {"chapter": "a", "percent": 1}, {"chapter": 1}]  # type: ignore[misc]
    assert load_bookmarks("/b.epub") == [EpubBookmark(2, 0.5, "x")]


def test_damaged_chapter_shows_a_message_and_the_rest_stays_readable(
    tmp_path: Path, qtbot, store: dict[str, object],
) -> None:
    path = tmp_path / "b.epub"
    write_epub(path, chapters=CHAPTERS, toc=[])
    with zipfile.ZipFile(path) as archive:
        offset = archive.getinfo("OEBPS/text/one.xhtml").header_offset
    data = bytearray(path.read_bytes())
    data[offset:offset + 4] = b"XXXX"
    path.write_bytes(bytes(data))
    panel = SimpleEpubPanel()
    qtbot.addWidget(panel)
    panel.load(str(path))
    qtbot.waitUntil(lambda: not panel.error_banner.isHidden(), timeout=3000)
    panel.search_input.setText("beta")
    panel.find_next()
    assert panel._current_chapter_index == 1
    assert "beta" in panel.text_browser.toPlainText()
    panel.cleanup()
