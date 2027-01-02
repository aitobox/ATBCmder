"""Long Markdown files appear early, in parts, with search, outline and export over all of them."""
from __future__ import annotations

import re
import threading
import time
from pathlib import Path

import pytest
from PySide6.QtCore import QCoreApplication, QPoint
from PySide6.QtGui import QTextCursor, QTextDocument

from atbcmder.ui.universal_viewer import markdown_document, markdown_engine
from atbcmder.ui.universal_viewer.html_filler import HtmlFiller
from atbcmder.ui.universal_viewer.html_sanitizer import HtmlSanitizer, sanitize_html
from atbcmder.ui.universal_viewer.html_slices import CONTINUED, HtmlSlicer, slices_to_text
from atbcmder.ui.universal_viewer.markdown_blocks import CalloutRenderer, render_callouts
from atbcmder.ui.universal_viewer.markdown_panel import MODE_SOURCE, MODE_SPLIT, MarkdownPanel
from atbcmder.ui.universal_viewer.markdown_renderer import (
    build_full_markdown_html,
    preprocess_gfm,
    render_markdown,
)
from tests.viewer._loading import wait_loaded

SECTIONS = 120


def _section(i: int) -> str:
    return (
        f"## Head {i}\n\nSome *text* **bold** and word{i} here, needle.\n\n- a\n- b\n\n"
        f"| A | B |\n|---|---|\n| 1 | {i} |\n\n```python\nx = {i}\n```\n\n"
    )


def _document() -> str:
    middle = "".join(_section(i) for i in range(SECTIONS))
    return f"# Start\n\n[to the end](#the-end)\n\n{middle}## The End\n\nrare word\n"


def _set_piece_size(monkeypatch: pytest.MonkeyPatch, size: int) -> None:
    for convert in (markdown_engine.convert_in_pieces, markdown_engine.convert_in_pieces_with_fallback):
        monkeypatch.setitem(convert.__kwdefaults__, "size", size)


@pytest.fixture
def long_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A small file that is treated like one of several megabytes."""
    monkeypatch.setattr(markdown_document, "PART_CHARS", 12_000)
    monkeypatch.setattr(markdown_document, "STREAMED_CHARS", 4_000)
    _set_piece_size(monkeypatch, 3_000)
    path = tmp_path / "long.md"
    path.write_text(_document(), encoding="utf-8")
    return path


def _open(qtbot, path: Path) -> MarkdownPanel:
    panel = MarkdownPanel()
    qtbot.addWidget(panel)
    panel.resize(900, 600)
    panel.show()
    panel.load(str(path))
    return wait_loaded(panel)


# -- conversion in pieces -----------------------------------------------------------

TRICKY = """\
# Title {#top}

See [later][target], [^note] and [^note] again.

- item

  ```
  code

  # not a heading
  ```

Term

: first definition

Term two

: second definition

```python
a = 1


# neither is this
```

> [!NOTE]
> body

<blockquote>

[!TIP]

raw quote

</blockquote>

<form>

hidden

</form>

1. one

   two

2. three

## Title

$$
x^2

y
$$

[^note]: the note with a [link][target]

    and more

[target]: https://example.com 'T'
"""


@pytest.mark.parametrize("size", [1, 30, 150])
def test_pieces_join_to_the_whole_conversion(size: int) -> None:
    pytest.importorskip("markdown_it")
    pieces = list(markdown_engine.convert_in_pieces(TRICKY, size=size))
    whole = markdown_engine.convert_markdown(TRICKY)
    assert len(pieces) > 3
    assert "".join(piece.html for piece in pieces) == whole.html
    assert [heading for piece in pieces for heading in piece.headings] == whole.headings
    assert pieces[-1].consumed == len(TRICKY)
    assert 'href="https://example.com"' in pieces[0].html + pieces[1].html  # defined at the very end


def test_fallback_engine_works_in_pieces() -> None:
    source = "".join(f"# Same\n\n[l][t] text {i}\n\n```\n\n# no heading\n```\n\n" for i in range(9))
    source += "[t]: https://example.com\n"
    pieces = list(markdown_engine.convert_in_pieces_with_fallback(source, preprocess_gfm, size=20))
    assert len(pieces) == 9
    assert all('href="https://example.com"' in piece.html for piece in pieces)
    anchors = [heading.anchor for piece in pieces for heading in piece.headings]
    assert len(anchors) == len(set(anchors)) == 9
    footnotes = source + "\n[^1]: numbered across the document\n"
    assert len(list(markdown_engine.convert_in_pieces_with_fallback(footnotes, preprocess_gfm, size=20))) == 1


def test_rendered_pieces_are_the_whole_preview() -> None:
    source = _document() * 4
    seen: list[tuple[str, int, int]] = []
    rendered = render_markdown(source, on_piece=lambda *piece: seen.append(piece))
    assert len(seen) > 1 and "".join(markup for markup, _line, _done in seen) == rendered.body_html
    assert [line for _m, line, _d in seen] == sorted(line for _m, line, _d in seen)
    assert seen[-1][2] == len(source)


def test_dropped_elements_stay_dropped_across_pieces() -> None:
    pieces = ["<p>a</p><form>", "<p>secret</p><script>al", "ert(1)</script>", "</form><p onclick='x'>b</p>"]
    sanitizer = HtmlSanitizer()
    joined = "".join(map(sanitizer.feed, pieces)) + sanitizer.finish()
    assert joined == sanitize_html("".join(pieces)) == "<p>a</p><p>b</p>"


def test_callouts_may_span_pieces() -> None:
    pieces = ["<blockquote>\n", "<p>[!NOTE]</p>\n<p>x</p>", "</blockquote><blockquote>y</blockquote>"]
    callouts = CalloutRenderer()
    joined = "".join(map(callouts.feed, pieces)) + callouts.finish()
    assert joined == render_callouts("".join(pieces))
    assert joined.count("</table>") == 1 and joined.endswith("<blockquote>y</blockquote>")


def test_cancelled_rendering_stops_between_pieces() -> None:
    class Stop(Exception):
        pass

    calls = 0

    def check() -> None:
        nonlocal calls
        calls += 1
        if calls > 20:
            raise Stop

    with pytest.raises(Stop):
        render_markdown(_document() * 20, check=check)


# -- slices ---------------------------------------------------------------------------

def _blocks(document: QTextDocument) -> list[tuple]:
    out, block = [], document.begin()
    while block.isValid():
        layout, text_list = block.blockFormat(), block.textList()
        out.append((block.text(), round(layout.topMargin()), round(layout.bottomMargin()),
                    text_list.itemText(block) if text_list else None))
        block = block.next()
    return out


def _fill(qtbot, slices: list[str]) -> QTextDocument:
    document = QTextDocument()
    filler = HtmlFiller(document)
    filler.fill_slices(slices, build_full_markdown_html, lambda: None)
    qtbot.waitUntil(lambda: not filler.is_running, timeout=5000)
    return document


@pytest.mark.parametrize("body", [
    "<p>i</p><ol start=\"4\">\n" + "".join(f"<li>item {i}</li>\n" for i in range(30)) + "</ol><p>z</p>",
    "<p>i</p><pre><code>" + "".join(f"line {i}\n" for i in range(40)) + "</code></pre><p>z</p>",
])
def test_a_long_list_or_code_block_is_cut_without_a_trace(qtbot, body: str) -> None:
    slicer = HtmlSlicer(60, oversize_chars=120)
    slices = slicer.feed(body) + slicer.finish()
    assert len(slices) > 3 and any(markup.startswith(CONTINUED) for markup in slices)
    assert _blocks(_fill(qtbot, slices)) == _blocks(_fill(qtbot, [body]))


def test_a_long_table_keeps_its_rows_and_column_widths(qtbot) -> None:
    rows = "".join(f"<tr><td>{i}</td><td>some text {i}</td></tr>\n" for i in range(30))
    body = f"<table>\n<thead><tr><th>A</th><th>B</th></tr></thead>\n<tbody>\n{rows}</tbody>\n</table><p>z</p>"
    slicer = HtmlSlicer(100, oversize_chars=300)
    slices = slicer.feed(body) + slicer.finish()
    assert len(slices) > 3
    assert len({markup.split('data-widths="')[1].split('"')[0] for markup in slices[:-1]}) == 1
    texts = [block[0] for block in _blocks(_fill(qtbot, slices)) if block[0]]
    assert texts == ["A", "B", *(t for i in range(30) for t in (str(i), f"some text {i}")), "z"]


def test_rows_that_cells_span_stay_together() -> None:
    body = "<table>" + "".join(f'<tr><td rowspan="2">{i}</td></tr>' for i in range(50)) + "</table>"
    slicer = HtmlSlicer(50, oversize_chars=100)
    assert slicer.feed(body) + slicer.finish() == [body]


def test_text_of_slices_matches_the_browser(qtbot) -> None:
    body = render_markdown("# T\n\nsoft\nbreak &amp; *it*`code`\n\n- a\n- b\n\n```\nx  y\n\nz\n```\n").body_html
    shown = [line for line in _fill(qtbot, [body]).toPlainText().splitlines() if line.strip()]
    assert [line for line in slices_to_text([body]).splitlines() if line.strip()] == shown


# -- the panel ------------------------------------------------------------------------

def test_first_part_is_shown_while_the_rest_is_rendered(qtbot, long_file: Path, monkeypatch) -> None:
    release, original = threading.Event(), markdown_document.render_markdown

    def halting(*args, on_piece, **kwargs):
        pieces = 0

        def forward(*piece) -> None:
            nonlocal pieces
            on_piece(*piece)
            pieces += 1
            if pieces == 3:
                release.wait(10)

        return original(*args, on_piece=forward, **kwargs)

    monkeypatch.setattr(markdown_document, "render_markdown", halting)
    panel = MarkdownPanel()
    qtbot.addWidget(panel)
    panel.show()
    panel.load(str(long_file))
    try:
        qtbot.waitUntil(lambda: panel.browser.toPlainText().startswith("Start\n"), timeout=5000)
        qtbot.waitUntil(panel.part_bar.isVisible, timeout=5000)
        assert panel.is_loading and not panel.btn_export.isEnabled()
        assert panel.part_bar.next_button.isEnabled()
    finally:
        release.set()
    wait_loaded(panel)
    assert panel.btn_export.isEnabled()
    assert panel.info_label.text().startswith(str(_document().count("\n") + 1))


def test_parts_hold_the_whole_document_once(qtbot, long_file: Path) -> None:
    panel = _open(qtbot, long_file)
    count = len(panel._preview.parts)
    assert count > 2
    assert not panel.part_bar.previous_button.isEnabled()
    shown = [panel.browser.toPlainText()]
    for number in range(2, count + 1):
        panel.part_bar.next_button.click()
        wait_loaded(panel)
        assert str(number) in panel.part_bar.label.text() and str(count) in panel.part_bar.label.text()
        shown.append(panel.browser.toPlainText())
    assert not panel.part_bar.next_button.isEnabled()
    whole = QTextDocument()
    whole.setHtml(panel._rendered_html)
    assert "\n".join(shown).split() == whole.toPlainText().split()
    source = _document().split("\n")
    for part in panel._preview.parts[1:]:
        title = re.search(r"Head \d+", part.slices[0])
        assert title is not None and abs(source.index(f"## {title[0]}") - part.line) <= 15  # one section
    assert all(part.line < after.line for part, after in zip(
        panel._preview.parts, panel._preview.parts[1:], strict=False))


def test_part_bar_stays_readable_in_a_narrow_window(qtbot, long_file: Path) -> None:
    label, count = (panel := _open(qtbot, long_file)).part_bar.label, len(panel._preview.parts)
    full = label.text()
    assert full == label.toolTip() and full != f"1/{count}"
    label.resize(20, label.height())
    assert label.text() == f"1/{count}" and label.toolTip() == full
    label.resize(600, label.height())
    assert label.text() == full


def test_a_short_document_has_no_part_bar(qtbot, tmp_path: Path) -> None:
    path = tmp_path / "a.md"
    path.write_text("# T\n\nbody\n", encoding="utf-8")
    panel = _open(qtbot, path)
    assert len(panel._preview.parts) == 1 and not panel.part_bar.isVisible()


def test_outline_and_links_reach_other_parts(qtbot, long_file: Path) -> None:
    panel = _open(qtbot, long_file)
    assert len(panel._outline_items) == SECTIONS + 2
    last = len(panel._preview.parts) - 1
    item = panel._outline_items[-1]
    panel._on_outline_item_clicked(item, 0)
    wait_loaded(panel)
    assert panel._preview.index == last and "The End" in panel.browser.toPlainText()
    assert panel.outline_tree.currentItem() is item
    bar = panel.browser.verticalScrollBar()
    assert bar.value() == bar.maximum()

    panel._preview.show_part(0)
    wait_loaded(panel)
    from PySide6.QtCore import QUrl
    panel._on_browser_anchor_clicked(QUrl("#the-end"))
    wait_loaded(panel)
    assert panel._preview.index == last


def test_search_counts_and_steps_through_all_parts(qtbot, long_file: Path) -> None:
    panel = _open(qtbot, long_file)
    panel.show_search_bar()
    label = panel.search_bar.match_label
    panel._find_text("needle")
    qtbot.waitUntil(lambda: label.text() == f"1/{SECTIONS}", timeout=5000)
    for number in range(2, SECTIONS + 1):
        panel._doc_search.find_next()
        wait_loaded(panel)
        assert label.text() == f"{number}/{SECTIONS}"
        assert panel.browser.textCursor().selectedText() == "needle"
    assert panel._preview.index == len(panel._preview.parts) - 1
    panel._doc_search.find_next()
    wait_loaded(panel)
    assert label.text() == f"1/{SECTIONS}" and panel._preview.index == 0
    panel._doc_search.find_prev()
    wait_loaded(panel)
    assert label.text() == f"{SECTIONS}/{SECTIONS}"


def test_search_goes_to_the_only_part_with_a_match(qtbot, long_file: Path) -> None:
    panel = _open(qtbot, long_file)
    panel.show_search_bar()
    panel._find_text("rare word")
    qtbot.waitUntil(lambda: panel.search_bar.match_label.text() == "1/1", timeout=5000)
    assert panel.browser.textCursor().selectedText() == "rare word"
    assert panel._preview.index == len(panel._preview.parts) - 1
    panel._find_text("nowhere to be found")
    qtbot.waitUntil(lambda: panel.search_bar.has_no_match, timeout=5000)


def test_split_view_follows_the_source_to_another_part(qtbot, long_file: Path) -> None:
    panel = _open(qtbot, long_file)
    panel.set_view_mode(MODE_SPLIT)
    QCoreApplication.processEvents()
    bar = panel.source_edit.verticalScrollBar()
    bar.setValue(bar.maximum())
    qtbot.waitUntil(lambda: panel._preview.index == len(panel._preview.parts) - 1, timeout=5000)
    wait_loaded(panel)
    panel.set_view_mode(MODE_SOURCE)
    assert not panel.part_bar.isVisible()


def test_zoom_and_theme_keep_the_part(qtbot, long_file: Path, monkeypatch) -> None:
    panel = _open(qtbot, long_file)
    panel._preview.show_part(1)
    wait_loaded(panel)
    text = panel.browser.toPlainText()
    panel.zoom_in()
    wait_loaded(panel)
    assert panel._preview.index == 1 and panel.browser.toPlainText() == text


@pytest.mark.parametrize("share", [0.0, 0.5, 1.0])
def test_theme_change_keeps_the_place(qtbot, long_file: Path, monkeypatch, share: float) -> None:
    def heading_in_view() -> int:
        cursor = panel.browser.cursorForPosition(QPoint(5, 5))
        cursor.movePosition(QTextCursor.MoveOperation.EndOfBlock)
        before = panel.browser.toPlainText()[:cursor.position()]
        return int(re.findall(r"^Head (\d+)", before, re.MULTILINE)[-1])

    _set_piece_size(monkeypatch, 200)  # much smaller than a part, as in a real file
    panel = _open(qtbot, long_file)
    panel._preview.show_part(len(panel._preview.parts) - 2)
    wait_loaded(panel)
    bar = panel.browser.verticalScrollBar()
    bar.setValue(round(share * bar.maximum()))
    heading = heading_in_view()
    monkeypatch.setattr(panel, "_is_dark_theme", lambda: True)
    panel._apply_theme()
    wait_loaded(panel)
    assert "#161b22" in panel._rendered_html
    assert abs(heading_in_view() - heading) <= 2


def test_another_file_starts_at_its_first_part(qtbot, long_file: Path, tmp_path: Path) -> None:
    panel = _open(qtbot, long_file)
    panel._preview.show_part(2)
    other = tmp_path / "other.md"
    other.write_text("# Other\n", encoding="utf-8")
    panel.load(str(other))
    wait_loaded(panel)
    assert panel.browser.toPlainText().strip() == "Other" and panel._preview.index == 0
    panel.cleanup()
    assert panel._preview.parts == [] and not panel.part_bar.isVisible()


# -- export ---------------------------------------------------------------------------

def _pdf_text(path: Path) -> list[str]:
    from PySide6.QtPdf import QPdfDocument
    document = QPdfDocument()
    document.load(str(path))
    return [document.getAllText(page).text() for page in range(document.pageCount())]


def test_exports_hold_every_part(qtbot, long_file: Path, tmp_path: Path) -> None:
    panel = _open(qtbot, long_file)
    html_path, pdf_path = tmp_path / "out.html", tmp_path / "out.pdf"
    assert panel.export_html(str(html_path))
    assert html_path.read_text(encoding="utf-8").count("needle") == SECTIONS
    assert panel.export_pdf(str(pdf_path))
    pages = _pdf_text(pdf_path)
    text = "\n".join(pages)
    assert text.count("needle") == SECTIONS and "The End" in pages[-1]
    assert [page.split()[-1] for page in pages] == [str(n + 1) for n in range(len(pages))]


def test_pdf_export_runs_in_steps_and_can_be_cancelled(qtbot, long_file: Path, tmp_path: Path) -> None:
    panel = _open(qtbot, long_file)
    target = tmp_path / "out.pdf"
    target.write_bytes(b"older")
    started = time.perf_counter()
    panel._start_pdf_export(str(target))
    assert panel._pdf_export is not None and time.perf_counter() - started < 1
    qtbot.waitUntil(lambda: panel.job_bar.isVisible(), timeout=5000)
    panel.job_bar.button.click()
    assert panel._pdf_export is None and target.read_bytes() == b"older"
    assert not list(tmp_path.glob("*.part"))

    panel._start_pdf_export(str(target))
    qtbot.waitUntil(lambda: panel._pdf_export is None, timeout=20_000)
    assert len(_pdf_text(target)) > 1 and not panel.job_bar.isVisible()


def test_pdf_text_is_as_large_as_in_the_preview(qtbot, tmp_path: Path) -> None:
    """Style sheet pixels used to become printer dots, so a page held about ten times the text."""
    path = tmp_path / "a.md"
    path.write_text("plain words in a paragraph\n\n" * 200, encoding="utf-8")
    panel = _open(qtbot, path)
    assert panel.export_pdf(str(tmp_path / "a.pdf"))
    assert 4 <= len(_pdf_text(tmp_path / "a.pdf")) <= 20


def test_pdf_export_to_a_missing_folder_fails(qtbot, long_file: Path, tmp_path: Path) -> None:
    panel = _open(qtbot, long_file)
    assert not panel.export_pdf(str(tmp_path / "missing" / "a.pdf"))
