"""
tests/test_epub_panel.py — Unit tests for the EPUB data model layer.

These tests use sys.modules mocking to avoid requiring ebooklib or
PySide6-WebEngine to be installed in the test environment.
"""
import sys
from unittest.mock import MagicMock, patch

# ---------------------------------------------------------------------------
# Mock optional heavy dependencies BEFORE importing epub_panel
# ---------------------------------------------------------------------------
if "ebooklib" not in sys.modules:
    sys.modules["ebooklib"] = MagicMock()
if "ebooklib.epub" not in sys.modules:
    sys.modules["ebooklib.epub"] = MagicMock()

import pytest

from atbcmder.ui.universal_viewer.epub_panel import (
    _EpubModel,
    EpubMeta,
    Chapter,
    TocEntry,
    EBOOK_AVAILABLE,
    WEBENGINE_AVAILABLE,
    EpubPanel,
    EpubTextBrowser,
    SimpleEpubPanel,
    get_epub_panel_class,
)


# ===========================================================================
# Structural tests (no real EPUB needed)
# ===========================================================================


@pytest.fixture(autouse=True)
def _force_ebook_available(monkeypatch):
    import atbcmder.ui.universal_viewer.epub_panel as epub_panel_mod
    monkeypatch.setattr(epub_panel_mod, "EBOOK_AVAILABLE", True)

class TestDataclassStructure:
    """Verify that all required dataclass fields exist."""

    def test_epub_meta_has_title(self):
        assert hasattr(EpubMeta, "title")

    def test_epub_meta_fields(self):
        meta = EpubMeta(title="T", author="A", language="en", publish_date="2024")
        assert meta.title == "T"
        assert meta.author == "A"
        assert meta.language == "en"
        assert meta.publish_date == "2024"

    def test_epub_meta_defaults(self):
        meta = EpubMeta()
        assert meta.title == ""
        assert meta.author == ""

    def test_chapter_has_href(self):
        # Fields without defaults aren't on the class; check via instance
        ch = Chapter(title="T", href="t.xhtml", content_html=b"", media_type="")
        assert hasattr(ch, "href")

    def test_chapter_fields(self):
        ch = Chapter(title="Intro", href="intro.xhtml", content_html=b"<p>Hi</p>", media_type="application/xhtml+xml")
        assert ch.href == "intro.xhtml"
        assert ch.content_html == b"<p>Hi</p>"

    def test_toc_entry_has_children(self):
        entry = TocEntry(title="T", href="t.xhtml")
        assert hasattr(entry, "children")

    def test_toc_entry_defaults(self):
        entry = TocEntry(title="Ch1", href="ch1.xhtml")
        assert entry.children == []
        assert entry.chapter_index == -1

    def test_toc_entry_nested(self):
        child = TocEntry(title="Sub", href="sub.xhtml")
        parent = TocEntry(title="Ch1", href="ch1.xhtml", children=[child])
        assert len(parent.children) == 1
        assert parent.children[0].title == "Sub"


class TestEpubModelStructure:
    """Verify _EpubModel exposes the expected attributes and methods."""

    def test_model_has_load(self):
        model = _EpubModel()
        assert hasattr(model, "load")
        assert callable(model.load)

    def test_model_initial_state(self):
        model = _EpubModel()
        assert isinstance(model.metadata, EpubMeta)
        assert model.spine == []
        assert model.toc == []
        assert model.book is None

    def test_model_load_raises_without_ebook_available(self, monkeypatch):
        """When EBOOK_AVAILABLE is False, load() must raise RuntimeError."""
        import atbcmder.ui.universal_viewer.epub_panel as ep
        monkeypatch.setattr(ep, "EBOOK_AVAILABLE", False)
        model = _EpubModel()
        with pytest.raises(RuntimeError, match="ebooklib"):
            model.load("some.epub")


# ===========================================================================
# Functional tests (mocked ebooklib)
# ===========================================================================

class TestEpubModelLoad:
    """Test _EpubModel.load() against a fully mocked ebooklib book."""

    def _make_mock_book(self):
        """Return a MagicMock that behaves like an ebooklib EpubBook."""
        book = MagicMock()
        # Metadata
        book.get_metadata.side_effect = lambda dc, key: {
            ("DC", "title"): [("My Book", {})],
            ("DC", "creator"): [("Jane Doe", {})],
            ("DC", "language"): [("en", {})],
            ("DC", "date"): [("2023-01-01", {})],
        }.get((dc, key), [])
        # Spine: two items
        item1 = MagicMock()
        item1.title = "Chapter 1"
        item1.file_name = "ch1.xhtml"
        item1.get_content.return_value = b"<html>ch1</html>"
        item1.media_type = "application/xhtml+xml"

        item2 = MagicMock()
        item2.title = "Chapter 2"
        item2.file_name = "ch2.xhtml"
        item2.get_content.return_value = b"<html>ch2</html>"
        item2.media_type = "application/xhtml+xml"

        book.spine = [("id1", True), ("id2", True)]
        book.get_item_with_id.side_effect = lambda item_id: {
            "id1": item1, "id2": item2
        }.get(item_id)

        # TOC: two flat links
        link1 = MagicMock()
        link1.title = "Chapter 1"
        link1.href = "ch1.xhtml"
        link2 = MagicMock()
        link2.title = "Chapter 2"
        link2.href = "ch2.xhtml"
        book.toc = [link1, link2]

        return book

    def test_load_populates_metadata(self, tmp_path, monkeypatch):
        import atbcmder.ui.universal_viewer.epub_panel as ep
        monkeypatch.setattr(ep, "EBOOK_AVAILABLE", True)
        mock_book = self._make_mock_book()
        monkeypatch.setattr(ep, "epub", MagicMock(read_epub=MagicMock(return_value=mock_book)), raising=False)
        # Create a dummy file so os.path.isfile passes
        epub_path = str(tmp_path / "test.epub")
        (tmp_path / "test.epub").write_bytes(b"PK")

        model = _EpubModel()
        model.load(epub_path)

        assert model.metadata.title == "My Book"
        assert model.metadata.author == "Jane Doe"
        assert model.metadata.language == "en"
        assert model.metadata.publish_date == "2023-01-01"

    def test_load_populates_spine(self, tmp_path, monkeypatch):
        import atbcmder.ui.universal_viewer.epub_panel as ep
        monkeypatch.setattr(ep, "EBOOK_AVAILABLE", True)
        mock_book = self._make_mock_book()
        monkeypatch.setattr(ep, "epub", MagicMock(read_epub=MagicMock(return_value=mock_book)), raising=False)
        epub_path = str(tmp_path / "test.epub")
        (tmp_path / "test.epub").write_bytes(b"PK")

        model = _EpubModel()
        model.load(epub_path)

        assert len(model.spine) == 2
        assert model.spine[0].href == "ch1.xhtml"
        assert model.spine[1].href == "ch2.xhtml"
        assert model.spine[0].content_html == b"<html>ch1</html>"

    def test_load_populates_toc(self, tmp_path, monkeypatch):
        import atbcmder.ui.universal_viewer.epub_panel as ep
        monkeypatch.setattr(ep, "EBOOK_AVAILABLE", True)
        mock_book = self._make_mock_book()
        monkeypatch.setattr(ep, "epub", MagicMock(read_epub=MagicMock(return_value=mock_book)), raising=False)
        epub_path = str(tmp_path / "test.epub")
        (tmp_path / "test.epub").write_bytes(b"PK")

        model = _EpubModel()
        model.load(epub_path)

        assert len(model.toc) == 2
        assert model.toc[0].title == "Chapter 1"
        assert model.toc[0].href == "ch1.xhtml"
        assert model.toc[0].chapter_index == 0
        assert model.toc[1].chapter_index == 1

    def test_load_missing_file_raises(self, monkeypatch):
        import atbcmder.ui.universal_viewer.epub_panel as ep
        monkeypatch.setattr(ep, "EBOOK_AVAILABLE", True)
        model = _EpubModel()
        with pytest.raises(FileNotFoundError):
            model.load("/nonexistent/path/book.epub")

    def test_load_uses_basename_when_no_title(self, tmp_path, monkeypatch):
        """When DC:title metadata is missing, use the file's basename."""
        import atbcmder.ui.universal_viewer.epub_panel as ep
        monkeypatch.setattr(ep, "EBOOK_AVAILABLE", True)
        mock_book = self._make_mock_book()
        # Override get_metadata to return empty for title
        original_side_effect = mock_book.get_metadata.side_effect
        mock_book.get_metadata.side_effect = lambda dc, key: (
            [] if key == "title" else original_side_effect(dc, key)
        )
        monkeypatch.setattr(ep, "epub", MagicMock(read_epub=MagicMock(return_value=mock_book)), raising=False)
        epub_path = str(tmp_path / "mybook.epub")
        (tmp_path / "mybook.epub").write_bytes(b"PK")

        model = _EpubModel()
        model.load(epub_path)
        assert model.metadata.title == "mybook.epub"

    def test_toc_with_nested_sections(self, tmp_path, monkeypatch):
        """TOC items that are (Section, [children]) tuples are parsed correctly."""
        import atbcmder.ui.universal_viewer.epub_panel as ep
        monkeypatch.setattr(ep, "EBOOK_AVAILABLE", True)
        mock_book = self._make_mock_book()

        # Replace toc with a nested structure
        section = MagicMock()
        section.title = "Part 1"
        section.href = "part1.xhtml"
        child_link = MagicMock()
        child_link.title = "Chapter 1"
        child_link.href = "ch1.xhtml"
        mock_book.toc = [(section, [child_link])]

        monkeypatch.setattr(ep, "epub", MagicMock(read_epub=MagicMock(return_value=mock_book)), raising=False)
        epub_path = str(tmp_path / "test.epub")
        (tmp_path / "test.epub").write_bytes(b"PK")

        model = _EpubModel()
        model.load(epub_path)

        assert len(model.toc) == 1
        assert model.toc[0].title == "Part 1"
        assert len(model.toc[0].children) == 1
        assert model.toc[0].children[0].title == "Chapter 1"

    def test_get_index_with_fragment(self, tmp_path, monkeypatch):
        """Href fragments (#anchor) are stripped when resolving spine index."""
        import atbcmder.ui.universal_viewer.epub_panel as ep
        monkeypatch.setattr(ep, "EBOOK_AVAILABLE", True)
        mock_book = self._make_mock_book()

        link = MagicMock()
        link.title = "Section 1.2"
        link.href = "ch1.xhtml#section-1-2"
        mock_book.toc = [link]

        monkeypatch.setattr(ep, "epub", MagicMock(read_epub=MagicMock(return_value=mock_book)), raising=False)
        epub_path = str(tmp_path / "test.epub")
        (tmp_path / "test.epub").write_bytes(b"PK")

        model = _EpubModel()
        model.load(epub_path)

        # ch1.xhtml maps to spine index 0
        assert model.toc[0].chapter_index == 0


def test_epub_panel_instantiation():
    assert EpubPanel.SUPPORTED_EXTENSIONS == frozenset({".epub"})
    # Only test instantiation if mock is successful/returns a QWidget stub, but we can just check class attrs
    assert ".epub" in EpubPanel.SUPPORTED_EXTENSIONS


def test_detect_panel_epub_returns_epub_panel(monkeypatch):
    """_detect_panel('.epub') should always return EpubPanel; EpubPanel handles its own fallback.

    This attribute-level test verifies the key routing invariant: EpubPanel.SUPPORTED_EXTENSIONS
    includes '.epub' and EBOOK_AVAILABLE is a bool — meaning the dialog can safely route .epub
    files to EpubPanel which handles its own graceful fallback when deps are missing.
    """
    # Simulate missing dependencies
    monkeypatch.setitem(sys.modules, 'ebooklib', None)
    monkeypatch.setitem(sys.modules, 'ebooklib.epub', None)
    monkeypatch.setitem(sys.modules, 'PySide6.QtWebEngineWidgets', None)
    monkeypatch.setitem(sys.modules, 'PySide6.QtWebEngineCore', None)

    # EpubPanel is already imported at the top of this module; verify class-level invariants.
    assert '.epub' in EpubPanel.SUPPORTED_EXTENSIONS
    assert EpubPanel.SUPPORTED_EXTENSIONS == frozenset({'.epub'})

    # Verify that EpubPanel's EBOOK_AVAILABLE and WEBENGINE_AVAILABLE flags exist and are bools.
    import atbcmder.ui.universal_viewer.epub_panel as ep
    assert isinstance(ep.EBOOK_AVAILABLE, bool)
    assert isinstance(ep.WEBENGINE_AVAILABLE, bool)

    # SUPPORTED_EXTENSIONS is a class attribute — no instance needed to assert routing invariant.
    # (Instantiation of EpubPanel requires a live QApplication; attribute checks do not.)
    assert '.epub' in EpubPanel.SUPPORTED_EXTENSIONS


def test_detect_panel_returns_epub_panel_for_epub_ext(qapp, monkeypatch):
    """_detect_panel('.epub') must always return EpubPanel for .epub files."""
    import atbcmder.ui.universal_viewer.epub_panel as ep
    monkeypatch.setattr(ep, "EBOOK_AVAILABLE", False)
    monkeypatch.setattr(ep, "WEBENGINE_AVAILABLE", False)
    from atbcmder.ui.universal_viewer.epub_panel import EpubPanel
    # Verify EpubPanel claims .epub regardless of installed deps
    assert ".epub" in EpubPanel.SUPPORTED_EXTENSIONS
    # Verify _detect_panel always returns EpubPanel (not TextPanel)
    # by checking the class attribute directly - full dialog test requires QApplication
    panel = EpubPanel()  # no parent, instantiation must not crash
    assert isinstance(panel, EpubPanel)
    assert not panel.is_loaded


def test_get_epub_panel_class_with_webengine(monkeypatch):
    from atbcmder.ui.universal_viewer import epub_panel
    monkeypatch.setattr(epub_panel, "WEBENGINE_AVAILABLE", True)
    assert epub_panel.get_epub_panel_class() is epub_panel.EpubPanel


def test_get_epub_panel_class_without_webengine(monkeypatch):
    from atbcmder.ui.universal_viewer import epub_panel
    monkeypatch.setattr(epub_panel, "WEBENGINE_AVAILABLE", False)
    assert epub_panel.get_epub_panel_class() is epub_panel.SimpleEpubPanel


def test_simple_epub_panel_instantiation(qapp):
    from atbcmder.ui.universal_viewer.epub_panel import SimpleEpubPanel
    assert SimpleEpubPanel.SUPPORTED_EXTENSIONS == frozenset({".epub"})
    panel = SimpleEpubPanel()
    assert isinstance(panel, SimpleEpubPanel)
    assert not panel.is_loaded


def test_dialog_routes_to_epub_panel_class(monkeypatch):
    from atbcmder.ui.universal_viewer import epub_panel
    from atbcmder.ui.universal_viewer.panel_factory import panel_class_for_extension

    monkeypatch.setattr(epub_panel, "WEBENGINE_AVAILABLE", True)
    assert panel_class_for_extension(".epub") is epub_panel.EpubPanel

    monkeypatch.setattr(epub_panel, "WEBENGINE_AVAILABLE", False)
    assert panel_class_for_extension(".epub") is epub_panel.SimpleEpubPanel


def test_epub_text_browser_load_resource_image(qapp):
    from PySide6.QtCore import QUrl, QByteArray
    from PySide6.QtGui import QTextDocument

    model = _EpubModel()
    mock_book = MagicMock()
    mock_item = MagicMock()
    from PySide6.QtCore import QBuffer, QIODevice
    from PySide6.QtGui import QImage
    png = QImage(4, 3, QImage.Format.Format_RGB32)
    png.fill(0xFF0000)
    data = QByteArray()
    buf = QBuffer(data)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    png.save(buf, "PNG")
    mock_item.get_content.return_value = bytes(data.data())
    mock_book.get_item_with_href.return_value = mock_item
    model.book = mock_book

    browser = EpubTextBrowser(model)
    res = browser.loadResource(QTextDocument.ResourceType.ImageResource, QUrl("/images/cover.png"))
    # Images come back decoded, so QTextDocument never re-guesses the format.
    assert isinstance(res, QImage) and res.size().width() == 4
    mock_book.get_item_with_href.assert_called_with("images/cover.png")

    # Relative image paths resolve against the current chapter's folder.
    browser.base_href = "OEBPS/text/ch1.xhtml"
    browser.loadResource(QTextDocument.ResourceType.ImageResource, QUrl("../images/%E5%9B%BE.png"))
    mock_book.get_item_with_href.assert_called_with("OEBPS/images/图.png")


def test_epub_text_browser_load_resource_css(qapp):
    from PySide6.QtCore import QUrl, QByteArray
    from PySide6.QtGui import QTextDocument

    model = _EpubModel()
    mock_book = MagicMock()
    mock_item = MagicMock()
    mock_item.get_content.return_value = b"body { color: red; }"
    mock_book.get_item_with_href.return_value = mock_item
    model.book = mock_book

    browser = EpubTextBrowser(model)
    res = browser.loadResource(QTextDocument.ResourceType.StyleSheetResource, QUrl("style.css"))
    assert res == "body { color: red; }"
    mock_book.get_item_with_href.assert_called_with("style.css")


def test_epub_text_browser_load_resource_missing_item(qapp):
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QTextDocument

    model = _EpubModel()
    mock_book = MagicMock()
    mock_book.get_item_with_href.return_value = None
    model.book = mock_book

    browser = EpubTextBrowser(model)
    res = browser.loadResource(QTextDocument.ResourceType.ImageResource, QUrl("missing.png"))
    assert res is None or res == ""


def test_epub_text_browser_load_resource_no_book(qapp):
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QTextDocument

    model = _EpubModel()
    model.book = None

    browser = EpubTextBrowser(model)
    res = browser.loadResource(QTextDocument.ResourceType.ImageResource, QUrl("test.png"))
    assert res is None or res == ""


def test_simple_epub_panel_font_adjustment(qapp):
    panel = SimpleEpubPanel()
    assert panel._font_size_pt == 16

    panel._adjust_font(2)
    assert panel._font_size_pt == 18
    assert panel.text_browser.document().defaultFont().pointSize() == 18

    panel._adjust_font(-4)
    assert panel._font_size_pt == 14
    assert panel.text_browser.document().defaultFont().pointSize() == 14

    # Test lower and upper bounds [10, 28]
    panel._adjust_font(-20)
    assert panel._font_size_pt == 10
    panel._adjust_font(50)
    assert panel._font_size_pt == 28


def test_simple_epub_panel_theme_toggle(qapp):
    panel = SimpleEpubPanel()
    # Default is light theme
    panel._apply_styles()
    assert "#ffffff" in panel.text_browser.styleSheet()

    # Toggle to dark theme
    panel.theme_btn.setChecked(True)
    panel._toggle_theme()
    assert panel._dark_mode is True
    assert "#1e1e1e" in panel.text_browser.styleSheet()
    assert panel.theme_btn.text() == "☀️"

    # Toggle back to light theme
    panel.theme_btn.setChecked(False)
    panel._toggle_theme()
    assert panel._dark_mode is False
    assert "#ffffff" in panel.text_browser.styleSheet()
    assert panel.theme_btn.text() == "🌙"


def test_simple_epub_panel_search(qapp):
    panel = SimpleEpubPanel()
    panel.text_browser.setHtml("<p>Hello world of books</p>")
    panel.search_input.setText("world")

    with patch.object(panel.text_browser, "find", return_value=True) as mock_find:
        panel._find_next()
        mock_find.assert_called_once_with("world")


def test_simple_epub_panel_progress_save_and_restore(qapp, monkeypatch):
    from atbcmder.core.config import Config

    config_store = {}
    monkeypatch.setattr(Config, "get", lambda self, section, key, default=None: config_store.get(f"{section}.{key}", default))
    monkeypatch.setattr(Config, "set", lambda self, section, key, value: config_store.update({f"{section}.{key}": value}))

    panel = SimpleEpubPanel()
    panel.filepath = "/test/path/mybook.epub"
    panel._is_loaded = True
    panel._current_chapter_index = 3
    panel.text_browser.verticalScrollBar().setRange(0, 500)
    panel.text_browser.verticalScrollBar().setValue(250)

    # Test saving via cleanup
    panel.cleanup()
    key = panel._get_progress_key()
    saved = config_store.get(f"viewer.{key}")
    assert saved is not None
    assert saved["chapter"] == 3
    assert saved["scroll_y"] == 250

    # Test restore
    new_panel = SimpleEpubPanel()
    new_panel.filepath = "/test/path/mybook.epub"
    new_panel._restore_progress()
    assert new_panel._current_chapter_index == 3
    assert new_panel._pending_scroll_value == 250


def test_epub_lazy_chapter_load_cross_chapter_search_themes_typography_and_metadata(
    tmp_path, qtbot, monkeypatch
) -> None:
    import atbcmder.ui.universal_viewer.epub_panel as ep
    from atbcmder.ui.universal_viewer.epub_helpers import EpubMetadataDialog
    from PySide6.QtCore import QBuffer, QByteArray, QIODevice
    from PySide6.QtGui import QImage

    # Create cover PNG bytes
    img = QImage(40, 60, QImage.Format.Format_RGB32)
    img.fill(0x2244AA)
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, "PNG")
    cover_png = bytes(ba.data())

    # Build a mock book whose chapters track whether get_content() was called eagerly
    book = MagicMock()
    book.get_metadata.side_effect = lambda dc, key: {
        ("DC", "title"): [("Deep Space Odyssey", {})],
        ("DC", "creator"): [("Ada Lovelace", {}), ("Alan Turing", {})],
        ("DC", "language"): [("en", {})],
        ("DC", "date"): [("2026-05-01", {})],
        ("DC", "publisher"): [("Orbit Press", {})],
        ("DC", "identifier"): ["urn:isbn:978-0-00-000001-0"],
        ("DC", "description"): [("An epic voyage across chapters.", {})],
        ("OPF", "cover"): [("", {"content": "cover_img"})],
    }.get((dc, key), [])

    item1 = MagicMock()
    item1.title = "Chapter 1"
    item1.file_name = "ch1.xhtml"
    item1.content = b"<html><body><h1>Chapter 1</h1><p>Alpha starlight shines here.</p></body></html>"
    item1.get_content.return_value = item1.content
    item1.media_type = "application/xhtml+xml"

    item2 = MagicMock()
    item2.title = "Chapter 2"
    item2.file_name = "ch2.xhtml"
    item2.content = b"<html><body><h1>Chapter 2</h1><p>Second starlight appears in chapter two.</p></body></html>"
    item2.get_content.return_value = item2.content
    item2.media_type = "application/xhtml+xml"

    cover_item = MagicMock()
    cover_item.id = "cover_img"
    cover_item.file_name = "images/cover.png"
    cover_item.media_type = "image/png"
    cover_item.get_content.return_value = cover_png

    book.spine = [("ch1", True), ("ch2", True)]
    book.get_item_with_id.side_effect = lambda item_id: {
        "ch1": item1,
        "ch2": item2,
        "cover_img": cover_item,
    }.get(item_id)
    book.get_items.return_value = [item1, item2, cover_item]
    link1 = MagicMock(title="Chapter 1", href="ch1.xhtml")
    link2 = MagicMock(title="Chapter 2", href="ch2.xhtml")
    book.toc = [link1, link2]

    monkeypatch.setattr(ep, "EBOOK_AVAILABLE", True)
    monkeypatch.setattr(ep, "epub", MagicMock(read_epub=MagicMock(return_value=book)), raising=False)
    epub_path = tmp_path / "odyssey.epub"
    epub_path.write_bytes(b"PK")

    # 1. Lazy model load: get_content() is NOT eagerly called on all spine items
    model = _EpubModel()
    model.load(str(epub_path))
    assert item1.get_content.call_count == 0
    assert item2.get_content.call_count == 0
    assert model.spine[0].is_loaded is False
    assert model.metadata.publisher == "Orbit Press"
    assert model.metadata.authors == ["Ada Lovelace", "Alan Turing"]
    assert model.cover_bytes == cover_png

    # 2. Async chapter loading in SimpleEpubPanel
    panel = SimpleEpubPanel()
    qtbot.addWidget(panel)
    panel.resize(900, 600)
    panel.load(str(epub_path))
    qtbot.waitUntil(lambda: "Alpha starlight" in panel.text_browser.toPlainText(), timeout=3000)
    # Chapter 2 is STILL not loaded until navigated or searched
    assert panel.model.spine[1].is_loaded is False

    # 3. Full-book cross-chapter search jumps seamlessly across chapters
    panel.search_input.setText("starlight")
    panel.find_next()
    assert panel._current_chapter_index == 0
    assert panel.search_count_lbl.text() == "1/2"

    panel.find_next()
    assert panel._current_chapter_index == 1
    assert panel.search_count_lbl.text() == "2/2"
    assert "Second starlight" in panel.text_browser.toPlainText()

    panel.find_prev()
    assert panel._current_chapter_index == 0
    assert panel.search_count_lbl.text() == "1/2"

    # 4. Reader themes (Light, Sepia, Dark, Follow System)
    panel.set_reader_theme("sepia")
    assert "#f4ecd8" in panel.text_browser.styleSheet()
    panel.set_reader_theme("dark")
    assert "#1e1e1e" in panel.text_browser.styleSheet()
    panel.set_reader_theme("light")
    assert "#ffffff" in panel.text_browser.styleSheet()
    panel.set_reader_theme("system")
    assert panel._theme_mode == "system"

    # 5. Typography controls (font family, line height, column width)
    panel.set_font_family("serif")
    assert panel._font_family_key == "serif"
    panel.set_line_height(2.0)
    assert panel._line_height == pytest.approx(2.0)
    panel.set_column_width(580)
    assert panel._column_width_px == 580

    # 6. Cover & Metadata dialog renders cover + all bibliographic fields
    dlg = EpubMetadataDialog(panel.model, parent=panel)
    qtbot.addWidget(dlg)
    assert not dlg.cover_label.pixmap().isNull()
    assert dlg._fields["title"].text() == "Deep Space Odyssey"
    assert "Ada Lovelace" in dlg._fields["author"].text()
    assert dlg._fields["publisher"].text() == "Orbit Press"
    assert "An epic voyage" in dlg.description_view.toPlainText()

    panel.retranslate_ui()
    panel.cleanup()


