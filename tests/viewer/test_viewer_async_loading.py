"""Viewer panels load off the GUI thread and never show a stale result (#506)."""
from __future__ import annotations

import logging
import os
import threading
import zipfile
from pathlib import Path

import pytest
from PySide6.QtGui import QTextDocument

from atbcmder.core.file_type_registry import MAX_RENDER_SIZE
from atbcmder.core.fs_model import FileEntry
from atbcmder.ui.quick_view_panel import QuickViewContainer
from atbcmder.ui.universal_viewer import html_slices, latency, markdown_document, markdown_panel
from atbcmder.ui.universal_viewer.archive_listing import BATCH, FIRST_BATCH, list_archive
from atbcmder.ui.universal_viewer.archive_panel import ArchiveInspectorPanel
from atbcmder.ui.universal_viewer.dialog import UniversalViewerDialog
from atbcmder.ui.universal_viewer.markdown_panel import MarkdownPanel
from atbcmder.ui.universal_viewer.markdown_renderer import build_full_markdown_html, render_markdown
from atbcmder.ui.universal_viewer.panel_factory import panel_class
from atbcmder.ui.universal_viewer.panel_job import PanelJobSlot
from tests.viewer._loading import wait_loaded

SECTION = (
    "## Head {i}\n\nSome *text* **bold** `code` [l](http://x.y).\n\n- a\n- b\n  - c\n\n> quote\n\n"
    "| A | B |\n|---|---|\n| 1 | 2 |\n\n```python\nx = 1\n```\n\n"
)


# -- job slot ---------------------------------------------------------------

def test_replaced_job_never_reports(qtbot) -> None:
    slot, seen, release = PanelJobSlot(), [], threading.Event()

    def slow(ctx):
        release.wait(5)
        return "old"

    slot.start(slow, on_done=seen.append)
    slot.start(lambda ctx: "new", on_done=seen.append)
    release.set()
    qtbot.waitUntil(lambda: not slot.is_running, timeout=5000)
    qtbot.wait(50)
    assert seen == ["new"]


def test_cancelled_job_stops_cooperatively(qtbot) -> None:
    slot, stopped, started = PanelJobSlot(), threading.Event(), threading.Event()

    def loop(ctx):
        started.set()
        while not ctx.cancelled():
            pass
        stopped.set()
        ctx.check()

    slot.start(loop, on_done=lambda _r: pytest.fail("cancelled job reported"))
    assert started.wait(5)
    slot.cancel()
    assert stopped.wait(5)
    assert not slot.is_running


def test_job_error_reaches_the_gui_thread(qtbot) -> None:
    slot, errors = PanelJobSlot(), []

    def boom(ctx):
        raise ValueError("bad")

    slot.start(boom, on_done=lambda _r: None, on_error=errors.append)
    qtbot.waitUntil(lambda: bool(errors), timeout=5000)
    assert str(errors[0]) == "bad" and not slot.is_running


# -- Markdown ---------------------------------------------------------------

def _blocks(document: QTextDocument) -> list[tuple]:
    out, block = [], document.begin()
    while block.isValid():
        fmt, text_list = block.blockFormat(), block.textList()
        out.append((
            block.text(), fmt.headingLevel(), round(fmt.topMargin()), round(fmt.bottomMargin()),
            round(fmt.leftMargin()), text_list.format().style() if text_list else None,
        ))
        block = block.next()
    return out


def test_sliced_document_equals_whole_document(qtbot, tmp_path: Path) -> None:
    source = "".join(SECTION.format(i=i) for i in range(120))
    path = tmp_path / "long.md"
    path.write_text(source, encoding="utf-8")
    panel = MarkdownPanel()
    qtbot.addWidget(panel)
    panel.load(str(path))
    wait_loaded(panel)

    whole = QTextDocument()
    whole.setHtml(build_full_markdown_html(render_markdown(source).body_html))
    assert len(panel._raw_html_body) > 3 * markdown_document.WHOLE_HTML_LIMIT  # really sliced
    assert _blocks(panel.browser.document()) == _blocks(whole)
    assert len(panel._outline_items) == 120


def test_slices_rejoin_and_start_at_top_level_blocks() -> None:
    body = "<blockquote><p>in</p></blockquote><p>a</p><hr><ul><li><p>n</p></li></ul><h2>b</h2><p>c<br>d</p>"
    slices = html_slices.split_html_body(body, slice_chars=1)
    assert "".join(slices) == body
    assert slices == ["<blockquote><p>in</p></blockquote>", "<p>a</p><hr><ul><li><p>n</p></li></ul>",
                      "<h2>b</h2>", "<p>c<br>d</p>"]


def test_markdown_load_returns_before_rendering(qtbot, tmp_path: Path, monkeypatch) -> None:
    release, threads = threading.Event(), []
    original = markdown_document.render_markdown

    def slow(*args, **kwargs):
        threads.append(threading.current_thread())
        release.wait(5)
        return original(*args, **kwargs)

    monkeypatch.setattr(markdown_document, "render_markdown", slow)
    path = tmp_path / "a.md"
    path.write_text("# Title\n\n" + "word " * 2000, encoding="utf-8")
    panel = MarkdownPanel()
    qtbot.addWidget(panel)
    panel.load(str(path))
    assert panel.is_loading and panel.info_label.text()
    qtbot.waitUntil(lambda: "# Title" in panel.browser.toPlainText(), timeout=5000)  # the excerpt
    release.set()
    wait_loaded(panel)
    assert panel.browser.toPlainText().startswith("Title\n")
    assert threads and threads[0] is not threading.main_thread()


def test_rapid_markdown_loads_show_only_the_last(qtbot, tmp_path: Path) -> None:
    for i in range(6):
        (tmp_path / f"{i}.md").write_text(f"# File {i}\n\n" + SECTION * (60 if i % 2 else 1), encoding="utf-8")
    panel = MarkdownPanel()
    qtbot.addWidget(panel)
    for i in range(6):
        panel.load(str(tmp_path / f"{i}.md"))
        qtbot.wait(5)
    wait_loaded(panel)
    assert panel.browser.toPlainText().startswith("File 5")
    assert panel._raw_content.startswith("# File 5")


def test_markdown_cleanup_mid_load_leaves_panel_empty(qtbot, tmp_path: Path) -> None:
    path = tmp_path / "a.md"
    path.write_text(SECTION * 200, encoding="utf-8")
    panel = MarkdownPanel()
    qtbot.addWidget(panel)
    panel.load(str(path))
    panel.cleanup()
    qtbot.wait(300)
    assert not panel.is_loading and panel.browser.toPlainText() == "" and panel._raw_content == ""


def test_markdown_source_is_filled_on_demand(qtbot, tmp_path: Path) -> None:
    path = tmp_path / "a.md"
    path.write_text("# T\n\nbody\n", encoding="utf-8")
    panel = MarkdownPanel()
    qtbot.addWidget(panel)
    panel.load(str(path))
    panel.set_view_mode(markdown_panel.MODE_SOURCE)  # before the file has arrived
    wait_loaded(panel)
    assert panel.source_edit.toPlainText() == "# T\n\nbody\n"


# -- archives ---------------------------------------------------------------

def _zip(path: Path, count: int) -> str:
    with zipfile.ZipFile(path, "w") as zf:
        for i in range(count):
            zf.writestr(f"f{i:05}.txt", "x")
    return str(path)


def test_listing_streams_batches_that_add_up(tmp_path: Path) -> None:
    path = _zip(tmp_path / "many.zip", FIRST_BATCH + BATCH + 7)
    batches: list[list] = []
    listing = list_archive(path, on_batch=lambda entries, _names: batches.append(entries))
    assert [len(b) for b in batches] == [FIRST_BATCH, BATCH]
    streamed = [entry for batch in batches for entry in batch]
    assert listing.entries[:len(streamed)] == streamed and len(listing.entries) == FIRST_BATCH + BATCH + 7


@pytest.mark.parametrize("count", [3, FIRST_BATCH, FIRST_BATCH + BATCH + 7])
@pytest.mark.parametrize("tree_mode", [False, True])
def test_panel_shows_every_member_once(qtbot, tmp_path: Path, count: int, tree_mode: bool) -> None:
    panel = ArchiveInspectorPanel()
    qtbot.addWidget(panel)
    panel.set_view_mode(tree_mode)
    panel.load(_zip(tmp_path / "a.zip", count))
    wait_loaded(panel)
    names = [panel.tree.topLevelItem(i).text(0).split()[-1] for i in range(panel.tree.topLevelItemCount())]
    assert sorted(names) == [f"f{i:05}.txt" for i in range(count)]
    assert panel._summary_stats is not None and panel._summary_stats[0] == count


# -- Quick View -------------------------------------------------------------

def _member(archive: str, name: str, size: int = 1) -> tuple[str, FileEntry]:
    uri = f"vfs://{archive}/{name}"
    return uri, FileEntry.virtual(name=name, path=uri, size=size)


def test_quick_view_member_extraction_is_cancelled_and_cleaned(qtbot, tmp_path: Path, monkeypatch) -> None:
    from atbcmder.ui.drag_helper import DragPayloadHelper
    archive = tmp_path / "a.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("one.txt", "one")
        zf.writestr("two.txt", "two")
    original, release = DragPayloadHelper.extract_vfs_file, threading.Event()
    dirs: list[str] = []

    def slow(path, target, cancel_check=None):
        dirs.append(target)
        if path.endswith("one.txt"):
            release.wait(5)
        return original(path, target)  # ignores cancellation, like a driver mid-member

    monkeypatch.setattr(DragPayloadHelper, "extract_vfs_file", staticmethod(slow))
    container = QuickViewContainer()
    qtbot.addWidget(container)
    container.load_file(*_member(str(archive), "one.txt"))
    assert container.stack.currentWidget() is container.loading_page and container.is_loading
    qtbot.waitUntil(lambda: bool(dirs), timeout=5000)
    container.load_file(*_member(str(archive), "two.txt"))
    release.set()
    wait_loaded(container)
    qtbot.waitUntil(lambda: not os.path.exists(dirs[0]), timeout=5000)
    assert container._current_viewer_panel.code_viewer.toPlainText() == "two"
    container.cleanup()
    assert not os.path.exists(dirs[1])


# -- loading states of engines that parse on the GUI thread ---------------------

def test_large_pdf_shows_a_loading_state_first(qtbot, tmp_path: Path, monkeypatch) -> None:
    from PySide6.QtGui import QPainter, QPdfWriter

    from atbcmder.ui.universal_viewer.pdf_panel import PdfPanel
    path = tmp_path / "a.pdf"
    writer = QPdfWriter(str(path))
    painter = QPainter(writer)
    painter.drawText(100, 100, "one")
    writer.newPage()
    painter.drawText(100, 100, "two")
    painter.end()
    monkeypatch.setattr(PdfPanel, "DEFER_OPEN_BYTES", 0)
    panel = PdfPanel()
    qtbot.addWidget(panel)
    panel.load(str(path))
    assert panel.view_stack.currentWidget() is panel.loading_page and panel.doc.pageCount() == 0
    wait_loaded(panel)
    assert panel.view_stack.currentWidget() is panel.views_container
    assert panel.doc.pageCount() == 2 and panel.thumbnail_list.count() == 2

    panel.load(str(path))
    panel.cleanup()  # the pending open must not revive a closed panel
    qtbot.wait(50)
    assert not panel.is_loading and panel.doc.pageCount() == 0


def test_font_waterfall_precedes_the_glyph_grid(qtbot, tmp_path: Path, monkeypatch) -> None:
    from PySide6.QtGui import QFontDatabase

    from atbcmder.ui.universal_viewer import font_panel
    path = tmp_path / "f.ttf"
    path.write_bytes(b"font bytes")
    release = threading.Event()

    def slow_parse(_raw, face_index=0):
        release.wait(5)
        return font_panel.FontMetadata(codepoints=[65, 66])

    monkeypatch.setattr(font_panel, "parse_sfnt_metadata", slow_parse)
    monkeypatch.setattr(QFontDatabase, "addApplicationFont", staticmethod(lambda _p: 7))
    monkeypatch.setattr(QFontDatabase, "applicationFontFamilies", staticmethod(lambda _i: ["Fam"]))
    panel = font_panel.FontPanel()
    qtbot.addWidget(panel)
    panel.load(str(path))
    assert panel.is_loading
    qtbot.waitUntil(lambda: panel.font_title_label.text() == "Fam", timeout=5000)
    assert panel.glyph_list.count() == 0
    release.set()
    wait_loaded(panel)
    assert panel.glyph_list.count() == 2


# -- size caps and latency log ------------------------------------------------

def test_registry_is_the_only_source_of_size_caps() -> None:
    for panel_id, limit in MAX_RENDER_SIZE.items():
        assert panel_class(panel_id).MAX_RENDER_SIZE == limit


def test_latency_log_reports_every_stage(qtbot, tmp_path: Path, monkeypatch, caplog) -> None:
    monkeypatch.setenv(latency.ENV_FLAG, "1")
    path = tmp_path / "a.md"
    path.write_text("# T\n", encoding="utf-8")
    with caplog.at_level(logging.INFO, logger=latency.__name__):
        dialog = UniversalViewerDialog(str(path))
        qtbot.addWidget(dialog)
        dialog.show()
        wait_loaded(dialog)
        qtbot.waitUntil(lambda: any("viewer latency" in r.message for r in caplog.records), timeout=5000)
    line = next(r.getMessage() for r in caplog.records if "viewer latency" in r.message)
    assert all(f"{stage}=" in line for stage in latency.STAGES)
    dialog.close()


def test_latency_log_is_off_by_default(monkeypatch) -> None:
    monkeypatch.delenv(latency.ENV_FLAG, raising=False)
    assert latency.begin("x") is None
