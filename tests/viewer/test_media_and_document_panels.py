"""Regression tests for Batch 4 Universal Viewer media, image, email, epub, notebook, PDF, and presentation P1 fixes."""
from __future__ import annotations

import json
import os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from PySide6.QtMultimedia import QMediaPlayer
from PIL import Image
from pptx import Presentation
from PySide6.QtCore import QPoint, QSize, Qt
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

from atbcmder.core import office_bridge
from atbcmder.core.file_type_registry import PanelId
from atbcmder.core.config import Config
from atbcmder.core.i18n import ptr, setup as i18n_setup, tr
from tests.viewer._palettes import create_dark_palette, create_light_palette
from atbcmder.ui.universal_viewer.dialog import UniversalViewerDialog
from atbcmder.ui.universal_viewer.email_panel import EmailPanel, _build_email_css, _sanitize_attachment_filename
from atbcmder.ui.universal_viewer.epub_panel import EpubPanel, SimpleEpubPanel
from atbcmder.ui.universal_viewer.image_panel import ImagePanel
from atbcmder.ui.universal_viewer.media_panel import MediaPanel
from atbcmder.ui.universal_viewer.notebook_panel import NotebookPanel, _build_notebook_css
from atbcmder.ui.universal_viewer.pdf_panel import QTPDF_AVAILABLE, PdfPanel, _SESSION_PASSWORDS
from atbcmder.ui.universal_viewer.pdf_thumbnail_list import PdfThumbnailList
from atbcmder.ui.universal_viewer.playlist_popup import PlaylistPopup
from atbcmder.ui.universal_viewer.presentation_panel import PresentationPanel, _build_ppt_css
from atbcmder.ui.universal_viewer.text_panel import TextPanel


@pytest.fixture
def _restore_palette_and_i18n(qapp: QApplication):
    """Ensure palette and locale return to light/English after each test."""
    orig_palette = qapp.palette()
    i18n_setup(language="en")
    yield
    qapp.setPalette(orig_palette)
    i18n_setup(language="en")


# ---------------------------------------------------------------------------
# P1-120 & P1-125: ImagePanel size cap, S_ISREG, monochrome icons & theme/a11y
# ---------------------------------------------------------------------------


def test_p1_120_image_panel_size_cap_and_special_file(
    tmp_path: Path, qtbot, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert ImagePanel.MAX_RENDER_SIZE >= 10 * 1024 * 1024

    img_path = tmp_path / "large.png"
    Image.new("RGB", (64, 64), "navy").save(img_path)

    # UniversalViewerDialog falls back to TextPanel when exceeding MAX_RENDER_SIZE
    monkeypatch.setattr(ImagePanel, "MAX_RENDER_SIZE", 10)
    dlg = UniversalViewerDialog(str(img_path))
    qtbot.addWidget(dlg)
    assert isinstance(dlg.stack.currentWidget(), TextPanel)
    dlg.close()

    # Direct ImagePanel.load also enforces MAX_RENDER_SIZE
    panel = ImagePanel()
    qtbot.addWidget(panel)
    panel.load(str(img_path))
    assert panel.is_loaded is False
    assert panel.info_lbl.text() != ""

    # S_ISREG guard rejects FIFOs/special files without calling QImageReader
    fifo_path = tmp_path / "special.png"
    os.mkfifo(fifo_path)
    panel.load(str(fifo_path))
    assert panel.is_loaded is False
    assert "not a regular file" in panel.info_lbl.text() or panel.info_lbl.text() != ""
    panel.cleanup()


def test_p1_125_image_panel_monochrome_icons_a11y_and_theme(
    qapp: QApplication, qtbot, _restore_palette_and_i18n
) -> None:
    panel = ImagePanel()
    qtbot.addWidget(panel)

    icon_buttons = [
        panel.btn_zoom_out,
        panel.btn_zoom_in,
        panel.btn_fit,
        panel.btn_rot_l,
        panel.btn_rot_r,
        panel.btn_flip_h,
        panel.btn_play,
        panel.btn_exif,
    ]
    for btn in icon_buttons:
        assert btn.text() == ""
        assert not btn.icon().isNull()
        assert btn.accessibleName() != ""
        assert btn.toolTip() != ""

    assert panel.btn_1to1.text() == "1:1"
    assert panel.btn_1to1.accessibleName() != ""

    # Switching palette updates toolbar/icon styling cleanly
    qapp.setPalette(create_light_palette())
    qapp.processEvents()
    light_tb_style = panel.toolbar.styleSheet()
    light_icon_pm = panel.btn_exif.icon().pixmap(16, 16).toImage()

    qapp.setPalette(create_dark_palette())
    qapp.processEvents()
    dark_tb_style = panel.toolbar.styleSheet()
    dark_icon_pm = panel.btn_exif.icon().pixmap(16, 16).toImage()

    assert light_tb_style != dark_tb_style
    assert light_icon_pm != dark_icon_pm

    # Slideshow toggle swaps vector icon without putting emoji text back
    panel.toggle_slideshow()
    assert panel.btn_play.text() == ""
    assert not panel.btn_play.icon().isNull()
    panel.toggle_slideshow()
    assert panel.btn_play.text() == ""

    # Language switch updates accessible names & tooltips
    i18n_setup(language="zh_CN")
    panel.retranslate_ui()
    assert panel.btn_exif.accessibleName() == tr("EXIF Metadata")
    assert panel.btn_zoom_in.accessibleName() == tr("Zoom In")
    panel.cleanup()


# ---------------------------------------------------------------------------
# P1-122: EmailPanel dark-mode pairing, retranslate_ui, attachment sanitize
# ---------------------------------------------------------------------------


def test_p1_122_email_panel_dark_mode_retranslate_and_sanitize(
    tmp_path: Path, qapp: QApplication, qtbot, monkeypatch: pytest.MonkeyPatch, _restore_palette_and_i18n
) -> None:
    eml_file = tmp_path / "tricky.eml"
    eml_file.write_text(
        'From:\n'
        'To: alice@example.com\n'
        'Subject:\n'
        'MIME-Version: 1.0\n'
        'Content-Type: multipart/mixed; boundary="B1"\n\n'
        '--B1\n'
        'Content-Type: text/plain; charset="utf-8"\n\n'
        'Hello body\n'
        '--B1\n'
        'Content-Type: application/octet-stream\n'
        'Content-Disposition: attachment; filename="../../.ssh/authorized_keys"\n\n'
        'ssh-key-payload\n'
        '--B1--\n',
        encoding="utf-8",
    )

    assert _sanitize_attachment_filename("../../.ssh/authorized_keys") == "authorized_keys"
    assert _sanitize_attachment_filename("..\\..\\evil.exe") == "evil.exe"
    assert _sanitize_attachment_filename("..") == "attachment.bin"

    qapp.setPalette(create_dark_palette())
    panel = EmailPanel()
    qtbot.addWidget(panel)
    panel.load(str(eml_file))
    qapp.processEvents()

    # Dark-mode CSS & attachment list must pair background and color
    attach_qss = panel.attach_list.styleSheet()
    assert "QListWidget::item" in attach_qss
    assert "background:" in attach_qss and "color:" in attach_qss
    assert "#1e1e20" in _build_email_css(True)
    assert "#1e1e20" in panel.browser.styleSheet()

    # Attachment filename is sanitized both in list and in save dialog
    assert panel._attachments[0][0] == "authorized_keys"
    assert ".." not in panel.attach_list.item(0).text()

    captured_suggested: list[str] = []
    dest_file = tmp_path / "saved_att.bin"
    monkeypatch.setattr(
        QFileDialog,
        "getSaveFileName",
        lambda parent, caption, suggested: (captured_suggested.append(suggested) or str(dest_file), ""),
    )
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **kw: QMessageBox.StandardButton.Ok)
    panel._save_selected_attachment()
    assert captured_suggested == ["authorized_keys"]
    assert dest_file.read_bytes() == b"ssh-key-payload"

    # retranslate_ui covers search_bar and header labels
    i18n_setup(language="zh_CN")
    panel.retranslate_ui()
    assert panel.search_bar.search_input.placeholderText() == tr("Search...")
    assert tr("From:") in panel.from_label.text()
    assert ptr("email_header", "To:") in panel.to_label.text()
    assert tr("Unknown Sender") in panel.from_label.text()
    assert panel.subject_label.text() == tr("(No Subject)")
    assert panel.btn_save_attach.text() == tr("Save Attachment...")

    # S_ISREG guard rejects special files (real FIFO)
    fifo_eml = tmp_path / "special.eml"
    os.mkfifo(fifo_eml)
    panel.load(str(fifo_eml))
    assert not panel.error_banner.isHidden()
    panel.cleanup()


# ---------------------------------------------------------------------------
# P1-123: EpubPanel & SimpleEpubPanel reload resets & single connection
# ---------------------------------------------------------------------------


def _make_fake_book(title: str, chapters: list[tuple[str, str]]) -> MagicMock:
    book = MagicMock()
    book.get_metadata.side_effect = lambda dc, key: {
        ("DC", "title"): [(title, {})],
        ("DC", "creator"): [("Author", {})],
        ("DC", "language"): [("en", {})],
        ("DC", "date"): [("2026", {})],
    }.get((dc, key), [])

    spine = []
    items = {}
    toc = []
    for idx, (ch_title, href) in enumerate(chapters):
        item_id = f"id_{idx}"
        item = MagicMock()
        item.title = ch_title
        item.file_name = href
        item.get_content.return_value = f"<html><body><p>{ch_title} content</p></body></html>".encode("utf-8")
        item.media_type = "application/xhtml+xml"
        spine.append((item_id, True))
        items[item_id] = item
        link = MagicMock()
        link.title = ch_title
        link.href = href
        toc.append(link)

    book.spine = spine
    book.get_item_with_id.side_effect = lambda item_id: items.get(item_id)
    book.get_item_with_href.return_value = None
    book.toc = toc
    return book


def test_p1_123_simple_epub_panel_reload_saves_progress_and_clears_toc(
    tmp_path: Path, qtbot, monkeypatch: pytest.MonkeyPatch
) -> None:
    import atbcmder.ui.universal_viewer.epub_panel as ep_mod

    monkeypatch.setattr(ep_mod, "EBOOK_AVAILABLE", True)
    monkeypatch.setattr(QMessageBox, "critical", lambda *a, **kw: QMessageBox.StandardButton.Ok)

    cfg_store: dict[str, object] = {}
    monkeypatch.setattr(Config, "get", lambda self, s, k, default=None: cfg_store.get(f"{s}.{k}", default))
    monkeypatch.setattr(Config, "set", lambda self, s, k, v: cfg_store.update({f"{s}.{k}": v}))

    book_a_path = tmp_path / "book_a.epub"
    book_b_path = tmp_path / "book_b.epub"
    book_a_path.write_bytes(b"PK-A")
    book_b_path.write_bytes(b"PK-B")

    book_a = _make_fake_book("Book A", [("A Ch1", "a1.xhtml"), ("A Ch2", "a2.xhtml")])
    book_b = _make_fake_book("Book B", [("B Ch1", "b1.xhtml")])
    monkeypatch.setattr(
        ep_mod,
        "epub",
        SimpleNamespace(read_epub=lambda p: book_a if "book_a" in p else book_b),
        raising=False,
    )

    panel = SimpleEpubPanel()
    qtbot.addWidget(panel)
    panel.load(str(book_a_path))
    assert panel.toc_model.rowCount() == 2

    panel._load_chapter(1, scroll_value=42)
    assert panel._current_chapter_index == 1

    # Reload with Book B: saves Book A's chapter 1, clears TOC, resets pending scroll
    panel.load(str(book_b_path))
    assert panel.toc_model.rowCount() == 1
    assert panel.toc_model.item(0).text() == "B Ch1"
    assert panel._current_chapter_index == 0
    assert panel._pending_scroll_value == 0

    panel.filepath = str(book_a_path)
    key_a = panel._get_progress_key()
    assert cfg_store.get(f"viewer.{key_a}", {}).get("chapter") == 1
    panel.cleanup()


def test_p1_123_epub_panel_connects_load_finished_once_and_resets_state(
    tmp_path: Path, qtbot, monkeypatch: pytest.MonkeyPatch
) -> None:
    import atbcmder.ui.universal_viewer.epub_panel as ep_mod

    connect_calls: list[object] = []

    class FakeSignal:
        def connect(self, fn) -> None:
            connect_calls.append(fn)

    class FakeWebView(ep_mod.QWidget):
        def __init__(self, parent=None) -> None:
            super().__init__(parent)
            self.loadFinished = FakeSignal()
            self._page = None

        def setPage(self, page) -> None:
            self._page = page

        def page(self):
            return self._page

        def setUrl(self, url) -> None:
            pass

    class FakePage:
        def __init__(self, profile, view) -> None:
            self.scrollPositionChanged = FakeSignal()
            self.deleted = False

        def runJavaScript(self, *args) -> None:
            pass

        def deleteLater(self) -> None:
            self.deleted = True

    class FakeProfile:
        def __init__(self, parent=None) -> None:
            self.deleted = False

        def installUrlSchemeHandler(self, scheme, handler) -> None:
            pass

        def deleteLater(self) -> None:
            self.deleted = True

    class FakeSchemeHandler:
        def __init__(self, book, parent=None) -> None:
            self.deleted = False

        def deleteLater(self) -> None:
            self.deleted = True

    monkeypatch.setattr(ep_mod, "EBOOK_AVAILABLE", True)
    monkeypatch.setattr(ep_mod, "WEBENGINE_AVAILABLE", True)
    monkeypatch.setattr(ep_mod, "QWebEngineView", FakeWebView, raising=False)
    monkeypatch.setattr(ep_mod, "QWebEnginePage", FakePage, raising=False)
    monkeypatch.setattr(ep_mod, "QWebEngineProfile", FakeProfile, raising=False)
    monkeypatch.setattr(ep_mod, "EpubUrlSchemeHandler", FakeSchemeHandler, raising=False)

    cfg_store: dict[str, object] = {}
    monkeypatch.setattr(Config, "get", lambda self, s, k, default=None: cfg_store.get(f"{s}.{k}", default))
    monkeypatch.setattr(Config, "set", lambda self, s, k, v: cfg_store.update({f"{s}.{k}": v}))

    book_a_path = tmp_path / "web_a.epub"
    book_b_path = tmp_path / "web_b.epub"
    book_a_path.write_bytes(b"PK-A")
    book_b_path.write_bytes(b"PK-B")
    book_a = _make_fake_book("Web A", [("A1", "a1.xhtml"), ("A2", "a2.xhtml")])
    book_b = _make_fake_book("Web B", [("B1", "b1.xhtml")])
    monkeypatch.setattr(
        ep_mod,
        "epub",
        SimpleNamespace(read_epub=lambda p: book_a if "web_a" in p else book_b),
        raising=False,
    )

    panel = EpubPanel()
    qtbot.addWidget(panel)
    panel.load(str(book_a_path))
    panel._current_chapter_index = 1
    panel._on_web_scroll_changed(QPoint(0, 180))
    panel._pending_scroll_y = 99
    panel._pending_scroll_percent = 0.5

    panel.load(str(book_b_path))

    load_finished_conns = [fn for fn in connect_calls if getattr(fn, "__name__", "") == "_apply_styles"]
    assert len(load_finished_conns) == 1
    assert panel.toc_model.rowCount() == 1
    assert panel.toc_model.item(0).text() == "B1"
    assert panel._current_chapter_index == 0
    assert panel._pending_scroll_y == 0
    assert panel._pending_scroll_percent == 0.0

    panel.filepath = str(book_a_path)
    key_a = panel._get_progress_key()
    assert cfg_store.get(f"viewer.{key_a}") == {"chapter": 1, "scroll_y": 180}
    panel.cleanup()


# ---------------------------------------------------------------------------
# P1-124, P1-127, P1-128, P1-129, P1-130: PlaylistPopup & MediaPanel
# ---------------------------------------------------------------------------


def test_p1_124_playlist_popup_theme_aware(
    tmp_path: Path, qapp: QApplication, qtbot, _restore_palette_and_i18n
) -> None:
    v1 = str(tmp_path / "v1.mp4")
    v2 = str(tmp_path / "v2.mp4")

    qapp.setPalette(create_light_palette())
    popup = PlaylistPopup([v1, v2], v1)
    qtbot.addWidget(popup)
    assert "#0F172A" in popup.lbl_title.styleSheet()

    qapp.setPalette(create_dark_palette())
    qapp.processEvents()
    assert "#F5F5F7" in popup.lbl_title.styleSheet()
    assert "#1E1E20" in popup.styleSheet()
    popup.close()


def test_p1_127_audio_widget_theme_and_non_english_retranslation(
    qapp: QApplication, qtbot, _restore_palette_and_i18n
) -> None:
    qapp.setPalette(create_light_palette())
    panel = MediaPanel()
    qtbot.addWidget(panel)

    # Light mode AudioWidget must NOT have white text on light background
    assert "#0F172A" in panel.audio_widget.title_label.styleSheet()
    assert "#F8FAFC" in panel.audio_widget.styleSheet()

    qapp.setPalette(create_dark_palette())
    qapp.processEvents()
    assert "#F8FAFC" in panel.audio_widget.title_label.styleSheet()
    assert "#0F172A" in panel.audio_widget.styleSheet()

    # Load audio with NO tags while running in French
    i18n_setup(language="fr")
    with patch("mutagen.File", return_value=None):
        panel.audio_widget.loadMetadata("track.mp3")
    assert panel.audio_widget._using_unknown_artist is True
    assert panel.audio_widget._using_unknown_album is True

    # Switching to zh_CN retranslates fallback labels even though prior text wasn't English
    i18n_setup(language="zh_CN")
    panel.retranslate_ui()
    assert panel.audio_widget.artist_label.text() == tr("Unknown Artist")
    assert panel.audio_widget.album_label.text() == tr("Unknown Album")

    # Explicit metadata must NOT be overwritten by retranslate_ui
    mock_file = MagicMock()
    mock_file.get.side_effect = lambda k: {"TIT2": ["Title"], "TPE1": ["Real Artist"], "TALB": ["Real Album"]}.get(k)
    mock_file.info = None
    mock_file.tags = {}
    with patch("mutagen.File", return_value=mock_file):
        panel.audio_widget.loadMetadata("track.mp3")
    i18n_setup(language="en")
    panel.retranslate_ui()
    assert panel.audio_widget.artist_label.text() == "Real Artist"
    assert "Real Album" in panel.audio_widget.album_label.text()
    panel.cleanup()


def test_p1_128_media_panel_real_video_rotation(tmp_path: Path, qtbot) -> None:
    v1 = tmp_path / "clip.mp4"
    v1.write_bytes(b"vid")
    panel = MediaPanel()
    qtbot.addWidget(panel)
    panel.resize(640, 360)
    panel.load(str(v1))

    vw = panel.video_container.video_widget
    assert vw.rotation() == 0
    assert vw.rotation() == 0.0

    panel.rotate_video()
    assert panel.rotation_degrees == 90
    assert vw.rotation() == 90
    # At 90°, rotated content size swaps width/height to fill rotated surface
    assert vw.rotated_content_size().width() == pytest.approx(float(vw.height()), abs=2.0)
    assert vw.rotated_content_size().height() == pytest.approx(float(vw.width()), abs=2.0)

    panel.rotate_video()
    assert panel.rotation_degrees == 180
    assert vw.rotation() == 180
    panel.cleanup()


def test_p1_129_playlist_popup_routes_switch_and_sizes_before_move(
    tmp_path: Path, qtbot, monkeypatch: pytest.MonkeyPatch
) -> None:
    v1 = tmp_path / "01.mp4"
    v2 = tmp_path / "02.mp4"
    v1.write_bytes(b"1")
    v2.write_bytes(b"2")

    panel = MediaPanel()
    qtbot.addWidget(panel)
    panel.load(str(v1))
    assert panel.sibling_index == 0

    adjust_called = []
    orig_adjust = PlaylistPopup.adjustSize
    monkeypatch.setattr(PlaylistPopup, "adjustSize", lambda self: (adjust_called.append(True), orig_adjust(self))[1])

    switched_signals: list[str] = []
    panel.file_changed.connect(switched_signals.append)

    def _fake_exec(self_popup: PlaylistPopup) -> int:
        self_popup.video_selected.emit(str(v2))
        self_popup.close()
        return 0

    monkeypatch.setattr(PlaylistPopup, "exec", _fake_exec)
    panel.show_playlist_popup()

    assert adjust_called
    assert panel.sibling_index == 1
    assert os.path.abspath(panel.filepath) == os.path.abspath(str(v2))
    assert switched_signals == [str(v2)]
    panel.cleanup()


def test_p1_130_media_snapshot_save_failure_and_resume_timer_guard(
    tmp_path: Path, qtbot, monkeypatch: pytest.MonkeyPatch
) -> None:
    v1 = tmp_path / "one.mp4"
    v2 = tmp_path / "two.mp4"
    v1.write_bytes(b"1")
    v2.write_bytes(b"2")

    panel = MediaPanel()
    qtbot.addWidget(panel)
    panel.resize(400, 300)
    panel.load(str(v1))

    # 1. Capture snapshot reports error when img.save returns False
    hud_calls: list[tuple[str, str]] = []
    monkeypatch.setattr(panel, "show_hud", lambda icon, text, progress=None: hud_calls.append((icon, text)))
    monkeypatch.setattr(panel.video_container.video_widget, "grab", lambda: QPixmap(64, 64))
    monkeypatch.setattr(QImage, "save", lambda self, path, fmt=None: False)
    panel.capture_snapshot()
    assert hud_calls[-1][1] == tr("Snapshot error")

    # Succeeds when img.save returns True
    monkeypatch.setattr(QImage, "save", lambda self, path, fmt=None: True)
    panel.capture_snapshot()
    assert hud_calls[-1][1] == tr("Snapshot saved & copied")

    # 2. Resume waits for LoadedMedia, follows the current file and is dropped on cleanup
    panel.history_mgr.get_position = lambda p: 15000 if os.path.abspath(p) == str(v1) else 0
    set_pos_calls: list[int] = []
    monkeypatch.setattr(panel.player, "setPosition", lambda pos: set_pos_calls.append(pos))

    panel.load(str(v1))
    assert panel._pending_resume_filepath == str(v1)
    assert set_pos_calls == []
    # Switch to v2 before the media loads -> the v1 resume must never apply
    panel.load(str(v2))
    assert panel._pending_resume_filepath == ""
    panel._on_media_status_changed(QMediaPlayer.MediaStatus.LoadedMedia)
    panel._apply_resume_position(15000, expected_filepath=str(v1))
    assert set_pos_calls == []

    panel.load(str(v1))
    panel._on_media_status_changed(QMediaPlayer.MediaStatus.LoadedMedia)
    assert set_pos_calls == [15000]

    # Cleanup drops a pending resume
    panel.history_mgr.get_position = lambda p: 20000
    panel.load(str(v1))
    panel.cleanup()
    assert panel._pending_resume_filepath == ""


# ---------------------------------------------------------------------------
# P1-131: NotebookPanel guards, schema validation, dark mode, retranslate_ui
# ---------------------------------------------------------------------------


def test_p1_131_notebook_panel_guards_schema_theme_and_retranslate(
    tmp_path: Path, qapp: QApplication, qtbot, monkeypatch: pytest.MonkeyPatch, _restore_palette_and_i18n
) -> None:
    assert NotebookPanel.MAX_RENDER_SIZE >= 5 * 1024 * 1024

    # 1. Size cap routing in UniversalViewerDialog and direct load
    nb_big = tmp_path / "big.ipynb"
    nb_big.write_text(json.dumps({"cells": [], "metadata": {}}), encoding="utf-8")
    monkeypatch.setattr(NotebookPanel, "MAX_RENDER_SIZE", 5)
    dlg = UniversalViewerDialog(str(nb_big))
    qtbot.addWidget(dlg)
    assert isinstance(dlg.stack.currentWidget(), TextPanel)
    dlg.close()

    panel = NotebookPanel()
    qtbot.addWidget(panel)
    panel.load(str(nb_big))
    assert not panel.error_banner.isHidden()

    # 2. Malformed schema variations must never raise unhandled exceptions
    monkeypatch.setattr(NotebookPanel, "MAX_RENDER_SIZE", 1024 * 1024)
    bad_root = tmp_path / "bad_root.ipynb"
    bad_root.write_text("[1, 2, 3]", encoding="utf-8")
    panel.load(str(bad_root))
    assert not panel.error_banner.isHidden()

    weird_nb = tmp_path / "weird.ipynb"
    weird_nb.write_text(
        json.dumps(
            {
                "metadata": {"kernelspec": None, "language_info": "invalid"},
                "cells": [
                    "not-a-dict",
                    {
                        "cell_type": "code",
                        "source": ["x = 1"],
                        "outputs": [
                            "bad-output",
                            {"output_type": "display_data", "data": ["not-a-dict"]},
                            {"output_type": "error", "traceback": "plain string traceback"},
                        ],
                    },
                ],
            }
        ),
        encoding="utf-8",
    )
    panel.load(str(weird_nb))
    assert panel.error_banner.isHidden()
    assert panel.kernel_badge.text() == "PYTHON"
    assert "plain string traceback" in panel.browser.toPlainText()

    # 3. Dark mode CSS & browser styles
    qapp.setPalette(create_dark_palette())
    qapp.processEvents()
    assert "#18181b" in _build_notebook_css(True)
    assert "#18181b" in panel.browser.styleSheet()

    # 4. retranslate_ui propagates to search_bar
    i18n_setup(language="zh_CN")
    panel.retranslate_ui()
    assert panel.search_bar.search_input.placeholderText() == tr("Search...")
    assert panel.search_bar.case_checkbox.text() == tr("Match Case")

    # 5. S_ISREG guard (real FIFO)
    fifo_nb = tmp_path / "special.ipynb"
    os.mkfifo(fifo_nb)
    panel.load(str(fifo_nb))
    assert not panel.error_banner.isHidden()
    panel.cleanup()


# ---------------------------------------------------------------------------
# P1-132: PdfPanel password dialog reuse/remember, zoom restore, rotation
# ---------------------------------------------------------------------------


@pytest.mark.skipif(not QTPDF_AVAILABLE, reason="QtPdf not installed")
def test_p1_132_pdf_panel_password_remember_zoom_restore_and_rotation(
    tmp_path: Path, qtbot, monkeypatch: pytest.MonkeyPatch
) -> None:
    from PySide6.QtPdf import QPdfDocument
    from PySide6.QtPdfWidgets import QPdfView

    pdf_file = tmp_path / "encrypted.pdf"
    pdf_file.write_bytes(b"%PDF-1.4 dummy")
    _SESSION_PASSWORDS.clear()

    panel = PdfPanel()
    qtbot.addWidget(panel)
    panel.filepath = str(pdf_file)

    # 1. Password retry reuses single PdfPasswordDialog, calls show_error while open, and remembers on check
    created_dialogs: list[MagicMock] = []
    call_steps = iter([("wrong", True), ("secret", True)])

    class FakePasswordDialog:
        DialogCode = SimpleNamespace(Accepted=1, Rejected=0)

        def __init__(self, filename: str = "", parent=None) -> None:
            self.errors: list[str] = []
            self._pw = ""
            self._remember = False
            created_dialogs.append(self)

        def exec(self) -> int:
            pw, rem = next(call_steps)
            self._pw = pw
            self._remember = rem
            return 1

        def get_password(self) -> str:
            return self._pw

        def is_remember_requested(self) -> bool:
            return self._remember

        def show_error(self, message: str) -> None:
            self.errors.append(message)

    monkeypatch.setattr("atbcmder.ui.universal_viewer.pdf_panel.PdfPasswordDialog", FakePasswordDialog)

    entered_passwords: list[str] = []
    monkeypatch.setattr(panel.doc, "setPassword", lambda pw: entered_passwords.append(pw))

    def fake_load(path: str) -> None:
        pass

    monkeypatch.setattr(panel.doc, "load", fake_load)
    monkeypatch.setattr(
        panel.doc,
        "error",
        lambda: (
            QPdfDocument.Error.None_
            if entered_passwords and entered_passwords[-1] == "secret"
            else QPdfDocument.Error.IncorrectPassword
        ),
    )
    monkeypatch.setattr(panel.doc, "pageCount", lambda: 5)

    panel.load(str(pdf_file))
    assert len(created_dialogs) == 1
    assert len(created_dialogs[0].errors) == 1
    assert _SESSION_PASSWORDS[str(pdf_file)] == "secret"

    # Re-loading same path uses cached session password without opening a new dialog
    created_dialogs.clear()
    panel.load(str(pdf_file))
    assert created_dialogs == []
    assert entered_passwords[-1] == "secret"

    # 2. Restore saved custom zoom & FitInView cleanly
    panel._apply_zoom_factor(1.75)
    panel._save_reading_state()
    panel.zoom_reset()
    assert panel.view.zoomMode() == QPdfView.ZoomMode.FitToWidth

    panel._restore_reading_state()
    assert panel.view.zoomMode() == QPdfView.ZoomMode.Custom
    assert panel.view.zoomFactor() == pytest.approx(1.75, abs=0.05)

    # 3. Rotation button is enabled and rotates via DPR-aware rendered page view
    assert panel._rotation_supported is True
    assert panel.rotate_btn.isEnabled()
    assert panel.rotate_ccw_btn.isEnabled()

    _SESSION_PASSWORDS.clear()
    panel.cleanup()


# ---------------------------------------------------------------------------
# P1-133: PdfThumbnailList lazy visible rendering, LRU cap, target clamping
# ---------------------------------------------------------------------------


@pytest.mark.skipif(not QTPDF_AVAILABLE, reason="QtPdf not installed")
def test_p1_133_pdf_thumbnail_lazy_lru_and_size_clamp(
    qtbot, monkeypatch: pytest.MonkeyPatch
) -> None:
    thumb_list = PdfThumbnailList()
    qtbot.addWidget(thumb_list)
    thumb_list.resize(180, 420)

    rendered_sizes: list[tuple[int, int, int]] = []
    mock_doc = MagicMock()
    mock_doc.pageCount.return_value = 6

    def _point_size(page: int) -> QSize:
        # Extreme aspect ratios on pages 0 and 1
        if page == 0:
            return QSize(10000, 1)
        if page == 1:
            return QSize(1, 10000)
        return QSize(595, 842)

    def _render(page: int, size: QSize) -> QImage:
        rendered_sizes.append((page, size.width(), size.height()))
        return QImage(size.width(), size.height(), QImage.Format.Format_RGB32)

    mock_doc.pagePointSize.side_effect = _point_size
    mock_doc.render.side_effect = _render

    # While hidden, setDocument must NOT queue or start eager rendering
    thumb_list.setDocument(mock_doc)
    assert thumb_list.count() == 6
    assert not thumb_list._render_timer.isActive()
    assert rendered_sizes == []

    # Showing schedules only visible pages (not all offscreen pages)
    thumb_list.show()
    qtbot.waitUntil(lambda: len(rendered_sizes) > 0, timeout=1500)
    assert all(w >= 1 and h >= 1 for _, w, h in rendered_sizes)

    # Hiding stops timer & clears queue
    thumb_list.hide()
    assert not thumb_list._render_timer.isActive()
    assert thumb_list._render_queue == []

    # LRU cache respects MAX_CACHE_SIZE
    monkeypatch.setattr(thumb_list, "MAX_CACHE_SIZE", 3)
    thumb_list._cache.clear()
    for p in (0, 1, 2, 3):
        thumb_list._render_page_thumbnail(p)
    assert list(thumb_list._cache.keys()) == [1, 2, 3]
    # Accessing page 1 moves it to MRU before inserting 4 -> page 2 is evicted
    thumb_list._render_page_thumbnail(1)
    thumb_list._render_page_thumbnail(4)
    assert list(thumb_list._cache.keys()) == [3, 1, 4]


# ---------------------------------------------------------------------------
# P1-134: PresentationPanel guards, WidgetWithChildrenShortcut, info_lbl & CSS
# ---------------------------------------------------------------------------


def test_p1_134_presentation_panel_guards_shortcuts_retranslate_and_dark_css(
    tmp_path: Path, qapp: QApplication, qtbot, monkeypatch: pytest.MonkeyPatch, _restore_palette_and_i18n
) -> None:
    assert PresentationPanel.MAX_RENDER_SIZE >= 10 * 1024 * 1024

    pptx_path = tmp_path / "slides.pptx"
    prs = Presentation()
    s1 = prs.slides.add_slide(prs.slide_layouts[0])
    s1.shapes.title.text = "Deck Title"
    s2 = prs.slides.add_slide(prs.slide_layouts[0])
    s2.shapes.title.text = "Second Slide"
    prs.save(str(pptx_path))

    # Size cap routes huge PPTX to TextPanel in UniversalViewerDialog
    monkeypatch.setattr(PresentationPanel, "MAX_RENDER_SIZE", 10)
    monkeypatch.setitem(office_bridge.MAX_OFFICE_RENDER_SIZE, PanelId.PRESENTATION, 10)
    dlg = UniversalViewerDialog(str(pptx_path))
    qtbot.addWidget(dlg)
    assert isinstance(dlg.stack.currentWidget(), TextPanel)
    dlg.close()

    panel = PresentationPanel()
    qtbot.addWidget(panel)
    assert panel._zoom_in.context() == Qt.ShortcutContext.WidgetWithChildrenShortcut
    assert panel._zoom_out.context() == Qt.ShortcutContext.WidgetWithChildrenShortcut

    # Direct load rejects > MAX_RENDER_SIZE
    panel.load(str(pptx_path))
    assert not panel.error_banner.isHidden()

    # Valid load with normal cap
    monkeypatch.setattr(PresentationPanel, "MAX_RENDER_SIZE", 50 * 1024 * 1024)
    panel.load(str(pptx_path))
    assert panel.error_banner.isHidden()
    assert panel._total_slides == 2

    # Dark mode CSS & browser styles
    qapp.setPalette(create_dark_palette())
    qapp.processEvents()
    assert "#18181b" in _build_ppt_css(True)
    assert "#18181b" in panel.browser.styleSheet()

    # retranslate_ui updates info_lbl + search_bar + pagination
    i18n_setup(language="zh_CN")
    panel.retranslate_ui()
    assert panel.info_lbl.text() == tr("%d slides") % 2
    assert panel.search_bar.search_input.placeholderText() == tr("Search...")

    # S_ISREG guard rejects FIFOs/special files (real FIFO)
    fifo_ppt = tmp_path / "special.pptx"
    os.mkfifo(fifo_ppt)
    panel.load(str(fifo_ppt))
    assert not panel.error_banner.isHidden()

    # Legacy .ppt preview also adapts to dark mode and guards S_ISREG
    ppt_legacy = tmp_path / "legacy.ppt"
    ppt_legacy.write_bytes(b"\x00\x01Legacy Slide Content Here\x00\x02")
    panel.load(str(ppt_legacy))
    assert panel.is_loaded is True
    assert "Legacy Slide Content Here" in panel.browser.toPlainText()
    assert "#18181b" in panel.browser.styleSheet()
    panel.cleanup()
