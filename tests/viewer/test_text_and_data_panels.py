"""Batch 4 regression tests for Universal Viewer text, data, document, markdown,
spreadsheet, sqlite, archive, font, tail watcher, and dialog P1 fixes.
"""
from __future__ import annotations

import gzip
import json
import os
import sqlite3
import sys
from pathlib import Path
from unittest.mock import patch

import pytest
from PySide6.QtCore import QEvent, QThread, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QApplication

from atbcmder.core import office_bridge
from atbcmder.core.file_type_registry import PanelId
from atbcmder.core.i18n import change_language, safe_tr, tr
from atbcmder.core.theme_manager import ThemeManager
from tests.viewer._palettes import create_dark_palette, create_light_palette
from atbcmder.ui.universal_viewer.archive_panel import ArchiveInspectorPanel
from atbcmder.ui.universal_viewer.base_panel import BaseViewerPanel
from atbcmder.ui.universal_viewer.data_panel import DataPanel
from atbcmder.ui.universal_viewer.dialog import UniversalViewerDialog
from atbcmder.ui.universal_viewer.document_panel import DocumentPanel
from atbcmder.ui.universal_viewer.font_panel import FontPanel
from atbcmder.ui.universal_viewer.markdown_panel import MarkdownPanel
from atbcmder.ui.universal_viewer.spreadsheet_panel import (
    SpreadsheetPanel,
    VirtualSpreadsheetModel,
)
from atbcmder.ui.universal_viewer.sqlite_panel import SqlitePanel
from atbcmder.ui.universal_viewer.tail_watcher import FileTailWatcher
from atbcmder.ui.universal_viewer.text_panel import FileLoaderWorker, TextPanel
from atbcmder.ui.universal_viewer.viewer_palette import viewer_palette
from tests.viewer._loading import wait_loaded


# ---------------------------------------------------------------------------
# P1-119: ArchiveInspectorPanel format validation, single-stream, retranslate
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("ext", [".rar", ".iso", ".zst", ".cab", ".cpio", ".lzma", ".lz4"])
def test_p1_119_archive_rejects_unsupported_formats_without_fake_entry(
    tmp_path: Path, qapp: QApplication, ext: str
) -> None:
    archive_file = tmp_path / f"sample{ext}"
    archive_file.write_bytes(b"FAKE-BINARY-HEADER-DATA-1234567890")

    panel = ArchiveInspectorPanel()
    try:
        panel.load(str(archive_file))
        wait_loaded(panel)
        assert panel.is_loaded is True
        assert not panel.error_banner.isHidden()
        assert panel.tree.topLevelItemCount() == 0
        assert panel.summary_stats_label.text() == ""
    finally:
        panel.cleanup()
        panel.deleteLater()


def test_p1_119_archive_corrupt_tar_and_fake_gz_not_fabricated(tmp_path: Path, qapp: QApplication) -> None:
    corrupt_tgz = tmp_path / "broken.tgz"
    corrupt_tgz.write_bytes(b"not a valid tar gzip stream")

    corrupt_tar_gz = tmp_path / "broken.tar.gz"
    corrupt_tar_gz.write_bytes(gzip.compress(b"not a tar archive inside"))

    fake_gz = tmp_path / "not_really.gz"
    fake_gz.write_bytes(b"plain text disguised as gz")

    panel = ArchiveInspectorPanel()
    try:
        for bad_path in (corrupt_tgz, corrupt_tar_gz, fake_gz):
            panel.load(str(bad_path))
            wait_loaded(panel)
            assert not panel.error_banner.isHidden()
            assert panel.tree.topLevelItemCount() == 0
    finally:
        panel.cleanup()
        panel.deleteLater()


def test_p1_119_archive_single_stream_bz2_xz_and_retranslate(tmp_path: Path, qapp: QApplication) -> None:
    import bz2
    import lzma

    bz2_path = tmp_path / "notes.txt.bz2"
    bz2_path.write_bytes(bz2.compress(b"hello bz2 " * 20))

    xz_path = tmp_path / "notes.txt.xz"
    xz_path.write_bytes(lzma.compress(b"hello xz " * 20))

    panel = ArchiveInspectorPanel()
    try:
        change_language("en")
        panel.load(str(bz2_path))
        wait_loaded(panel)
        assert panel.error_banner.isHidden()
        assert panel.tree.topLevelItemCount() == 1
        assert "1 files" in panel.summary_stats_label.text()

        change_language("zh_CN")
        panel.retranslate_ui()
        assert "个文件" in panel.summary_stats_label.text()
        assert panel.tree.headerItem().text(0) != "Name"

        panel.load(str(xz_path))
        wait_loaded(panel)
        assert panel.error_banner.isHidden()
        assert panel.tree.topLevelItemCount() == 1
    finally:
        change_language("en")
        panel.cleanup()
        panel.deleteLater()


def test_p1_119_archive_driver_delegation_and_fifo_guard(
    tmp_path: Path, qapp: QApplication, monkeypatch: pytest.MonkeyPatch
) -> None:
    from atbcmder.core.archive_drivers import ArchiveMember

    closed: list[bool] = []

    class _FakeDriver:
        def __init__(self, path: str, mode: str) -> None:
            self.path = path

        def get_members(self) -> list[ArchiveMember]:
            return [ArchiveMember(name="inner.txt", size=42, is_dir=False, original_obj=None, mtime=0.0)]

        def close(self) -> None:
            closed.append(True)

    from atbcmder.ui.universal_viewer import archive_listing
    monkeypatch.setattr(archive_listing, "get_driver", lambda _p: _FakeDriver)

    custom_arc = tmp_path / "sample.cab"
    custom_arc.write_bytes(b"custom")
    panel = ArchiveInspectorPanel()
    try:
        panel.load(str(custom_arc))
        wait_loaded(panel)
        assert panel.error_banner.isHidden()
        assert panel.tree.topLevelItemCount() == 1
        assert closed == [True]

        fifo = tmp_path / "pipe.zip"
        os.mkfifo(fifo)
        panel.load(str(fifo))
        wait_loaded(panel)
        assert not panel.error_banner.isHidden()
        assert safe_tr("Skipped special file '%s': not a regular file", str(fifo)) in panel.error_label.text()
    finally:
        panel.cleanup()
        panel.deleteLater()


# ---------------------------------------------------------------------------
# P1-120: DataPanel & DocumentPanel MAX_RENDER_SIZE, S_ISREG, node cap
# ---------------------------------------------------------------------------


def test_p1_120_size_caps_route_large_data_and_doc_to_text_panel(
    tmp_path: Path, qapp: QApplication, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert DataPanel.MAX_RENDER_SIZE > 0
    assert DocumentPanel.MAX_RENDER_SIZE > 0

    monkeypatch.setattr(DataPanel, "MAX_RENDER_SIZE", 128)
    monkeypatch.setattr(DocumentPanel, "MAX_RENDER_SIZE", 128)
    monkeypatch.setitem(office_bridge.MAX_OFFICE_RENDER_SIZE, PanelId.DOCUMENT, 128)

    big_json = tmp_path / "big.json"
    big_json.write_text(json.dumps({"items": list(range(100))}), encoding="utf-8")

    big_rtf = tmp_path / "big.rtf"
    big_rtf.write_text("{\\rtf1 " + ("word " * 100) + "}", encoding="utf-8")

    dlg_json = UniversalViewerDialog(str(big_json))
    try:
        assert isinstance(dlg_json.stack.currentWidget(), TextPanel)
    finally:
        dlg_json.close()
        dlg_json.deleteLater()

    dlg_doc = UniversalViewerDialog(str(big_rtf))
    try:
        assert isinstance(dlg_doc.stack.currentWidget(), TextPanel)
    finally:
        dlg_doc.close()
        dlg_doc.deleteLater()


def test_p1_120_data_and_document_panels_reject_fifo_and_oversized_direct_load(
    tmp_path: Path, qapp: QApplication, monkeypatch: pytest.MonkeyPatch
) -> None:
    fifo_json = tmp_path / "pipe.json"
    os.mkfifo(fifo_json)
    fifo_doc = tmp_path / "pipe.docx"
    os.mkfifo(fifo_doc)

    data_panel = DataPanel()
    doc_panel = DocumentPanel()
    try:
        data_panel.load(str(fifo_json))
        wait_loaded(data_panel)
        assert not data_panel.error_banner.isHidden()
        assert "not a regular file" in data_panel.error_label.text() or "普通文件" in data_panel.error_label.text()

        doc_panel.load(str(fifo_doc))
        wait_loaded(doc_panel)
        assert not doc_panel.error_banner.isHidden()

        monkeypatch.setattr(DataPanel, "MAX_RENDER_SIZE", 64)
        big_json = tmp_path / "direct_big.json"
        big_json.write_text('{"k": "' + ("x" * 200) + '"}', encoding="utf-8")
        data_panel.load(str(big_json))
        wait_loaded(data_panel)
        assert not data_panel.error_banner.isHidden()
        assert data_panel.tree.topLevelItemCount() == 0

        monkeypatch.setattr(DocumentPanel, "MAX_RENDER_SIZE", 64)
        big_doc = tmp_path / "direct_big.docx"
        big_doc.write_bytes(b"PK\x03\x04" + b"0" * 200)
        doc_panel.load(str(big_doc))
        wait_loaded(doc_panel)
        assert not doc_panel.error_banner.isHidden()
    finally:
        data_panel.cleanup()
        data_panel.deleteLater()
        doc_panel.cleanup()
        doc_panel.deleteLater()


def test_p1_120_data_panel_enforces_node_cap_for_large_dicts_and_trees(
    tmp_path: Path, qapp: QApplication, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(DataPanel, "MAX_PREVIEW_ITEMS", 50)
    monkeypatch.setattr(DataPanel, "MAX_TREE_NODES", 75)

    large_dict_path = tmp_path / "wide.json"
    large_dict_path.write_text(
        json.dumps({f"key_{i}": i for i in range(200)}),
        encoding="utf-8",
    )

    nested_xml_path = tmp_path / "nested.xml"
    children = "".join(f"<item id='{i}'>val{i}</item>" for i in range(120))
    nested_xml_path.write_text(f"<root>{children}</root>", encoding="utf-8")

    panel = DataPanel()
    try:
        panel.load(str(large_dict_path))
        wait_loaded(panel)
        assert panel.error_banner.isHidden()
        assert panel._truncated is True
        root = panel.tree.invisibleRootItem()
        assert root.childCount() == 51  # 50 items + truncation marker
        assert "150" in root.child(50).text(0)

        panel.load(str(nested_xml_path))
        wait_loaded(panel)
        assert panel.error_banner.isHidden()
        assert len(panel._all_items) <= 76
    finally:
        panel.cleanup()
        panel.deleteLater()


# ---------------------------------------------------------------------------
# P1-121: UniversalViewerDialog showEvent fallback & _set_hex_mode cleanup
# ---------------------------------------------------------------------------


def test_p1_121_dialog_show_event_fallback_cleans_up_previous_panel(
    tmp_path: Path, qtbot, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "broken.png"
    target.write_text("fallback text payload", encoding="utf-8")

    cleaned: list[bool] = []
    deleted: list[bool] = []

    class _FailingPanel(BaseViewerPanel):
        SUPPORTED_EXTENSIONS = frozenset({".png"})

        def load(self, filepath: str) -> None:
            raise RuntimeError("boom")

        def cleanup(self) -> None:
            cleaned.append(True)

        def deleteLater(self) -> None:
            deleted.append(True)
            super().deleteLater()

    monkeypatch.setattr(
        UniversalViewerDialog,
        "_panel_class_for_file",
        lambda self, fp: _FailingPanel if fp.endswith(".png") else TextPanel,
    )

    nav_called: list[bool] = []
    monkeypatch.setattr(UniversalViewerDialog, "navigate_next_file", lambda self: nav_called.append(True))

    dlg = UniversalViewerDialog(str(target))
    qtbot.addWidget(dlg)
    dlg.show()

    current = dlg.stack.currentWidget()
    assert isinstance(current, TextPanel)
    assert dlg.stack.count() == 1
    assert cleaned == [True]
    assert deleted == [True]
    assert dlg._action_hex_mode.isVisible()

    # request_next_file must be connected on fallback panel
    current.request_next_file.emit()
    assert nav_called == [True]


def test_p1_121_dialog_set_hex_mode_cleans_up_previous_panel(
    tmp_path: Path, qtbot
) -> None:
    json_path = tmp_path / "sample.json"
    json_path.write_text('{"a": 1, "b": 2}', encoding="utf-8")

    dlg = UniversalViewerDialog(str(json_path))
    qtbot.addWidget(dlg)
    dlg.show()

    prev = dlg.stack.currentWidget()
    assert isinstance(prev, DataPanel)
    cleaned: list[bool] = []
    deleted: list[bool] = []
    orig_cleanup = prev.cleanup
    orig_del = prev.deleteLater

    def _spy_cleanup() -> None:
        cleaned.append(True)
        orig_cleanup()

    def _spy_del() -> None:
        deleted.append(True)
        orig_del()

    prev.cleanup = _spy_cleanup  # type: ignore[method-assign]
    prev.deleteLater = _spy_del  # type: ignore[method-assign]

    dlg._set_hex_mode(True)

    current = dlg.stack.currentWidget()
    assert isinstance(current, TextPanel)
    assert current.is_hex_mode is True
    assert dlg.stack.count() == 1
    assert cleaned == [True]
    assert deleted == []  # parked for the way back
    assert dlg._pool.panels() == [prev] and prev.tree.topLevelItemCount() == 0
    assert dlg._action_hex_mode.isVisible()


# ---------------------------------------------------------------------------
# P1-124: ArchiveInspectorPanel, DataPanel, FontPanel Dark/Light theme support
# ---------------------------------------------------------------------------


def test_p1_124_archive_data_font_panels_adapt_to_dark_and_light_themes(
    qapp: QApplication,
) -> None:
    tm = ThemeManager.instance()
    orig_palette = qapp.palette()
    try:
        tm.apply("light")
        arc = ArchiveInspectorPanel()
        data = DataPanel()
        font = FontPanel()

        assert "#f6f8fa" in arc.summary_card.styleSheet().lower()
        light_bar = viewer_palette().header_bg
        assert light_bar in data.top_bar.styleSheet()
        assert "#ffffff" in font.scroll_content.styleSheet().lower()

        tm.apply("dark")
        assert "#f6f8fa" not in arc.summary_card.styleSheet().lower()
        assert "#24292e" not in arc.summary_stats_label.styleSheet().lower()
        assert light_bar not in data.top_bar.styleSheet()
        assert "#ffffff" not in font.scroll_content.styleSheet().lower()
        assert "#1f2328" not in font.font_title_label.styleSheet().lower()

        # Also react to PaletteChange when ThemeManager isn't in dark mode
        tm.apply("light")
        qapp.setPalette(create_dark_palette())
        for panel in (arc, data, font):
            QApplication.sendEvent(panel, QEvent(QEvent.Type.PaletteChange))
        assert "#f6f8fa" not in arc.summary_card.styleSheet().lower()
        assert light_bar not in data.top_bar.styleSheet()
        assert "#ffffff" not in font.scroll_content.styleSheet().lower()

        qapp.setPalette(create_light_palette())
        for panel in (arc, data, font):
            QApplication.sendEvent(panel, QEvent(QEvent.Type.PaletteChange))
        assert "#f6f8fa" in arc.summary_card.styleSheet().lower()
        assert light_bar in data.top_bar.styleSheet()
        assert "#ffffff" in font.scroll_content.styleSheet().lower()
    finally:
        qapp.setPalette(orig_palette)
        tm.apply("stylish")
        arc.cleanup()
        data.cleanup()
        font.cleanup()
        arc.deleteLater()
        data.deleteLater()
        font.deleteLater()


# ---------------------------------------------------------------------------
# P1-126: MarkdownPanel macOS label, dark mode, relative links, S_ISREG
# ---------------------------------------------------------------------------


def test_p1_126_markdown_panel_macos_label_dark_css_links_and_fifo(
    tmp_path: Path, qapp: QApplication, monkeypatch: pytest.MonkeyPatch
) -> None:
    sub_dir = tmp_path / "docs"
    sub_dir.mkdir()
    linked_file = sub_dir / "guide.txt"
    linked_file.write_text("target", encoding="utf-8")
    md_file = tmp_path / "readme.md"
    md_file.write_text("# Heading\n\n[Guide](docs/guide.txt)\n", encoding="utf-8")

    monkeypatch.setattr(sys, "platform", "darwin")
    tm = ThemeManager.instance()
    try:
        tm.apply("dark")
        panel = MarkdownPanel()
        panel.load(str(md_file))
        wait_loaded(panel)

        # 1. macOS shortcut label preserved on load()
        assert panel.btn_toggle_mode.text() == tr("Source (⌘⇧V)")

        # 2. Dark mode pairs background + foreground in outline_tree and preview HTML
        tree_css = panel.outline_tree.styleSheet()
        assert "color:" in tree_css
        assert "#ffffff;" not in tree_css.lower().split("item:selected")[0]
        assert "#e6edf3" in panel._rendered_html.lower()
        assert "#1c222b" in panel._rendered_html.lower()

        # Switching to light updates HTML and outline tree dynamically
        tm.apply("light")
        wait_loaded(panel)
        assert "#24292e" in panel._rendered_html.lower()
        assert "#ffffff" in panel._rendered_html.lower()

        # 3. Relative link resolved against os.path.dirname(filepath), NOT CWD
        other_cwd = tmp_path / "elsewhere"
        other_cwd.mkdir()
        monkeypatch.chdir(other_cwd)

        opened_urls: list[QUrl] = []
        monkeypatch.setattr(QDesktopServices, "openUrl", lambda u: opened_urls.append(u) or True)
        # Local files are only handed to the OS after an explicit confirmation.
        from PySide6.QtWidgets import QMessageBox
        monkeypatch.setattr(QMessageBox, "question",
                            lambda *a, **k: QMessageBox.StandardButton.Open)

        panel._on_browser_anchor_clicked(QUrl("docs/guide.txt"))
        assert len(opened_urls) == 1
        assert Path(opened_urls[0].toLocalFile()).resolve() == linked_file.resolve()

        # External fragment link (other.md#sec) opens external file instead of scrolling current doc
        other_md = sub_dir / "other.md"
        other_md.write_text("# Other\n", encoding="utf-8")
        opened_urls.clear()
        panel._on_browser_anchor_clicked(QUrl("docs/other.md#sec"))
        assert len(opened_urls) == 1
        assert Path(opened_urls[0].toLocalFile()).resolve() == other_md.resolve()

        # 4. Special file (FIFO) rejected without blocking
        fifo = tmp_path / "pipe.md"
        os.mkfifo(fifo)
        panel.load(str(fifo))
        wait_loaded(panel)
        assert "not a regular file" in panel.info_label.text() or "普通文件" in panel.info_label.text()
    finally:
        tm.apply("stylish")
        panel.cleanup()
        panel.deleteLater()


# ---------------------------------------------------------------------------
# P1-135: SpreadsheetPanel iterator errors, unloaded search, theme
# ---------------------------------------------------------------------------


def test_p1_135_spreadsheet_surfaces_iterator_errors_and_searches_unloaded_rows(
    tmp_path: Path, qapp: QApplication
) -> None:
    # 1. Iterator error during initial batch vs later fetchMore()
    def failing_init_gen():
        yield ["a", "b"]
        raise RuntimeError("corrupt row 2")

    model_init = VirtualSpreadsheetModel(failing_init_gen(), batch_size=50)
    assert model_init.last_error == "corrupt row 2"
    assert model_init._has_more is False

    def failing_later_gen():
        for i in range(60):
            yield [f"row_{i}"]
        raise ValueError("corrupt row 60")

    panel = SpreadsheetPanel()
    try:
        panel._set_model(model_init)
        assert not panel.error_banner.isHidden()
        assert "corrupt row 2" in panel.error_label.text()

        panel.error_banner.hide()
        model_later = VirtualSpreadsheetModel(failing_later_gen(), batch_size=50)
        assert model_later.last_error is None
        panel._set_model(model_later)
        assert panel.error_banner.isHidden()
        model_later.fetchMore()
        assert not panel.error_banner.isHidden()
        assert "corrupt row 60" in panel.error_label.text()

        # 2. _find_cell searches unloaded rows beyond initial 500-row batch
        big_csv = tmp_path / "big.csv"
        lines = ["id,name\n"] + [f"{i},user_{i}\n" for i in range(1200)]
        big_csv.write_text("".join(lines), encoding="utf-8")

        panel.load(str(big_csv))
        wait_loaded(panel)
        model = panel.table_view.model()
        assert model.rowCount() == 500
        assert model.canFetchMore() is True

        panel._find_cell("user_1100", forward=True)
        assert panel.search_bar.match_label.text() == "1/1"
        assert panel.table_view.currentIndex().row() == 1101
        assert model.rowCount() >= 1102

        # 3. Dark/Light theme adaptation
        tm = ThemeManager.instance()
        tm.apply("dark")
        assert "#fff3cd" not in panel.error_banner.styleSheet().lower()
        assert "#666;" not in panel.status_label.styleSheet().lower()
        tm.apply("light")
        assert "#fff3cd" in panel.error_banner.styleSheet().lower()
    finally:
        ThemeManager.instance().apply("stylish")
        panel.cleanup()
        panel.deleteLater()


# ---------------------------------------------------------------------------
# P1-136: SqlitePanel lazy search & complete retranslate_ui
# ---------------------------------------------------------------------------


def test_p1_136_sqlite_lazy_search_and_retranslate_ui(
    tmp_path: Path, qapp: QApplication
) -> None:
    db_path = tmp_path / "sample.db"
    conn = sqlite3.connect(str(db_path))
    conn.execute("CREATE TABLE items (id INT, label TEXT)")
    conn.executemany("INSERT INTO items VALUES (?, ?)", [(i, f"entry_{i}") for i in range(10)])
    conn.commit()
    conn.close()

    panel = SqlitePanel()
    try:
        change_language("en")
        panel.load(str(db_path))
        wait_loaded(panel)
        # Ensure background row count finishes or set explicitly
        panel._on_row_counted(panel._count_generation, "items", 10)

        # Forward and backward search wrap-around
        panel._find_text("entry_7", forward=True)
        assert panel.table_view.currentIndex().row() == 7
        panel._find_text("entry_2", forward=False)
        assert panel.table_view.currentIndex().row() == 2

        # Retranslate to zh_CN and verify search_bar, ddl_edit placeholder, row_count_label
        change_language("zh_CN")
        panel.retranslate_ui()
        assert panel.search_bar.search_input.placeholderText() == "搜索..."
        assert panel.ddl_edit.placeholderText() == tr("Schema definition (DDL) will appear here.")
        assert "10" in panel.row_count_label.text()
        assert "rows" not in panel.row_count_label.text()

        # Also check empty/no-table retranslation
        panel._current_table = None
        panel._no_data_state = True
        panel.retranslate_ui()
        assert panel.table_title_label.text() == tr("No Data")
    finally:
        change_language("en")
        panel.cleanup()
        panel.deleteLater()


# ---------------------------------------------------------------------------
# P1-137: FileTailWatcher bounded poll reads & incremental UTF-8 decoder
# ---------------------------------------------------------------------------


def test_p1_137_tail_watcher_split_utf8_capped_read_and_truncation_reset(
    tmp_path: Path, qapp: QApplication, monkeypatch: pytest.MonkeyPatch
) -> None:
    log_path = tmp_path / "stream.log"
    log_path.write_bytes(b"")

    watcher = FileTailWatcher()
    appended: list[str] = []
    truncated: list[bool] = []
    watcher.tail_appended.connect(appended.append)
    watcher.file_truncated.connect(lambda: truncated.append(True))

    try:
        watcher.start_tail(str(log_path), initial_offset=0, encoding="utf-8")

        # 1. Split 3-byte UTF-8 "中" (\xe4\xb8\xad) and 4-byte emoji "🚀" across polls
        part1 = "前缀".encode("utf-8") + b"\xe4\xb8"
        part2 = b"\xad" + "后缀".encode("utf-8") + b"\xf0\x9f"
        part3 = b"\x9a\x80!"

        with open(log_path, "ab") as f:
            f.write(part1)
        watcher.poll_now()

        with open(log_path, "ab") as f:
            f.write(part2)
        watcher.poll_now()

        with open(log_path, "ab") as f:
            f.write(part3)
        watcher.poll_now()

        combined = "".join(appended)
        assert combined == "前缀中后缀🚀!"
        assert "\ufffd" not in combined

        # 2. Truncation resets dangling incomplete byte buffer cleanly
        appended.clear()
        with open(log_path, "ab") as f:
            f.write(b"\xe4")  # dangling incomplete byte
        watcher.poll_now()
        assert appended == []

        log_path.write_bytes("新日志\n".encode("utf-8"))
        watcher.poll_now()
        assert truncated == [True]
        watcher.poll_now()
        assert "".join(appended) == "新日志\n"
        assert "\ufffd" not in "".join(appended)

        # 3. Capped read size splits large append across polls cleanly
        appended.clear()
        monkeypatch.setattr(FileTailWatcher, "MAX_POLL_READ_BYTES", 8)
        payload = "一二三四五六".encode("utf-8")  # 18 bytes -> 3 polls of <=8 bytes splitting UTF-8
        log_path.write_bytes(b"")
        watcher.set_offset(0)
        log_path.write_bytes(payload)

        watcher.poll_now()
        assert watcher.current_offset == 8
        watcher.poll_now()
        assert watcher.current_offset == 16
        watcher.poll_now()
        assert watcher.current_offset == 18
        assert "".join(appended) == "一二三四五六"
    finally:
        watcher.stop_tail()


# ---------------------------------------------------------------------------
# P1-138: FileLoaderWorker UTF-32 BOM priority & UTF-16/UTF-32 line alignment
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("codec", "bom_label"),
    [
        ("utf-32-le", "UTF-32 LE"),
        ("utf-32-be", "UTF-32 BE"),
    ],
)
def test_p1_138_utf32_bom_detected_before_utf16_and_not_forced_to_hex(
    tmp_path: Path, qapp: QApplication, codec: str, bom_label: str
) -> None:
    bom = b"\xff\xfe\x00\x00" if codec == "utf-32-le" else b"\x00\x00\xfe\xff"
    text = "Hello UTF-32 世界\nSecond line\n"
    path = tmp_path / f"sample_{codec}.txt"
    path.write_bytes(bom + text.encode(codec))

    loaded: list[tuple[str, int, bool]] = []
    encodings: list[str] = []
    hex_modes: list[bool] = []

    worker = FileLoaderWorker(str(path), offset=0, size=65536)
    worker.chunk_loaded.connect(lambda c, n, e: loaded.append((c, n, e)))
    worker.encoding_detected.connect(encodings.append)
    worker.hex_mode_detected.connect(hex_modes.append)
    worker.run()

    assert hex_modes == []
    assert encodings == [bom_label]
    assert len(loaded) == 1
    assert "Hello UTF-32 世界" in loaded[0][0]
    assert "Second line" in loaded[0][0]


@pytest.mark.parametrize("codec", ["utf-16-le", "utf-16-be", "utf-32-le", "utf-32-be"])
def test_p1_138_wide_utf_chunk_snapping_aligns_code_unit_boundaries(
    tmp_path: Path, qapp: QApplication, codec: str
) -> None:
    unit = 2 if "16" in codec else 4
    bom = {
        "utf-16-le": b"\xff\xfe",
        "utf-16-be": b"\xfe\xff",
        "utf-32-le": b"\xff\xfe\x00\x00",
        "utf-32-be": b"\x00\x00\xfe\xff",
    }[codec]

    # Include characters with 0x0A byte (\u0a41, \u0a00, \u4100) to catch unaligned b"\n" matches
    line = "Line \u0a41\u0a00\u4100 🚀 data\n"
    body = (line * 260).encode(codec)
    path = tmp_path / f"chunked_{codec}.txt"
    path.write_bytes(bom + body)

    chunk_size = 5003  # intentionally NOT divisible by 2 or 4, and > 4096 to exercise line snapping
    offset = 0
    chunks: list[str] = []
    enc_label = codec.upper().replace("-", " ")
    while offset < len(bom) + len(body):
        loaded: list[tuple[str, int, bool]] = []
        worker = FileLoaderWorker(
            str(path),
            offset=offset,
            size=chunk_size,
            encoding=None if offset == 0 else enc_label,
            align_lines=True,
        )
        worker.chunk_loaded.connect(lambda c, n, e, buf=loaded: buf.append((c, n, e)))
        worker.run()
        assert len(loaded) == 1
        text_chunk, actual_bytes, is_eof = loaded[0]
        assert "\ufffd" not in text_chunk
        if not is_eof:
            assert actual_bytes % unit == 0
        chunks.append(text_chunk)
        offset += actual_bytes
        if is_eof:
            break

    reconstructed = "".join(chunks).lstrip("\ufeff")
    assert reconstructed == line * 260


# ---------------------------------------------------------------------------
# P1-139, P1-140, P1-141: TextPanel theme sync, search cap, generation fence
# ---------------------------------------------------------------------------


def test_p1_139_text_panel_highlighter_syncs_dark_theme_and_disconnects_on_cleanup(
    tmp_path: Path, qtbot
) -> None:
    tm = ThemeManager.instance()
    py_file = tmp_path / "demo.py"
    py_file.write_text("def hello():\n    return 'world'\n", encoding="utf-8")

    try:
        tm.apply("dark")
        panel = TextPanel()
        qtbot.addWidget(panel)
        assert panel.highlighter.is_dark is True

        panel.load(str(py_file))
        wait_loaded(panel)
        qtbot.waitUntil(lambda: "def hello" in panel.code_viewer.toPlainText(), timeout=5000)

        tm.apply("light")
        assert panel.highlighter.is_dark is False

        tm.apply("dark")
        assert panel.highlighter.is_dark is True

        panel.cleanup()
        assert panel._theme_connected is False
        # After cleanup disconnected signal, cleaned-up panel is no longer notified
        with patch.object(tm, "is_dark", return_value=False):
            tm.theme_changed.emit("stylish")
        assert panel.highlighter.is_dark is True
    finally:
        tm.apply("stylish")


def test_p1_140_text_panel_search_caps_extra_selections_and_handles_astral_utf16(
    qtbot, monkeypatch: pytest.MonkeyPatch
) -> None:
    panel = TextPanel()
    qtbot.addWidget(panel)
    panel.show()

    # Build text with astral emoji (2 UTF-16 code units) before needle
    text = ("🚀 prefix " * 5) + ("needle " * 50)
    panel.code_viewer.setPlainText(text)
    monkeypatch.setattr(panel, "MAX_HIGHLIGHT_MATCHES", 10)

    panel.show_search_bar()
    panel.search_bar.search_text = "needle"

    assert len(panel._search_matches) == 50
    assert panel.search_bar.match_label.text() == "1/50"
    assert panel.code_viewer.textCursor().selectedText() == "needle"
    # 1 current-line highlight + <= MAX_HIGHLIGHT_MATCHES search highlights
    assert len(panel.code_viewer.extraSelections()) == 11

    # Jump past cap and confirm active match remains highlighted
    panel._current_match_index = 40
    panel._highlight_and_scroll_to_current_match()
    panel._update_extra_selections()
    assert len(panel.code_viewer.extraSelections()) == 11
    assert panel.code_viewer.textCursor().selectedText() == "needle"
    panel.cleanup()


def test_p1_141_text_panel_fences_stale_initial_worker_signals_and_disconnects_on_cleanup(
    tmp_path: Path, qtbot
) -> None:
    f1 = tmp_path / "first.txt"
    f1.write_text("first file content", encoding="utf-8")

    panel = TextPanel()
    qtbot.addWidget(panel)
    panel.load(str(f1))
    wait_loaded(panel)
    qtbot.waitUntil(lambda: "first file content" in panel.code_viewer.toPlainText(), timeout=5000)

    # Simulate stale worker signals arriving with an old generation
    stale_gen = panel._load_generation - 1
    stale_worker = FileLoaderWorker(str(f1), 0, 100)
    panel._on_hex_mode_detected(True, gen=stale_gen, worker=stale_worker)
    assert panel.is_hex_mode is False

    panel._on_encoding_detected("GBK", gen=stale_gen, worker=stale_worker)
    assert panel._detected_encoding != "GBK"

    panel._on_initial_chunk_loaded("STALE", 5, True, gen=stale_gen, worker=stale_worker)
    assert "STALE" not in panel.code_viewer.toPlainText()

    panel._on_error("stale error", gen=stale_gen, worker=stale_worker)
    assert "stale error" not in panel.code_viewer.toPlainText()

    # Now start a real load and verify cleanup() disconnects worker signals cleanly
    class _DummyWorker(QThread):
        from PySide6.QtCore import Signal

        chunk_loaded = Signal(str, int, bool)
        chunk_ready = Signal(str)
        error = Signal(str)
        encoding_detected = Signal(str)
        hex_mode_detected = Signal(bool)

        def cancel(self) -> None:
            pass

    w = _DummyWorker()
    panel._active_worker = w  # type: ignore[assignment]
    gen = panel._load_generation
    w.chunk_loaded.connect(lambda c, n, e, g=gen, wk=w: panel._on_initial_chunk_loaded(c, n, e, gen=g, worker=wk))
    w.error.connect(lambda err, g=gen, wk=w: panel._on_error(err, gen=g, worker=wk))
    w.encoding_detected.connect(lambda enc, g=gen, wk=w: panel._on_encoding_detected(enc, gen=g, worker=wk))
    w.hex_mode_detected.connect(lambda d, g=gen, wk=w: panel._on_hex_mode_detected(d, gen=g, worker=wk))

    panel.cleanup()
    # Emitting after cleanup must do nothing (signals disconnected AND generation incremented)
    w.hex_mode_detected.emit(True)
    w.encoding_detected.emit("GB18030")
    w.chunk_loaded.emit("AFTER CLEANUP", 13, True)
    w.error.emit("after cleanup error")
    assert panel.code_viewer.toPlainText() == ""
    assert panel.is_hex_mode is False
