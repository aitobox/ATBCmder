"""Issue #204: Markdown files above MarkdownPanel.MAX_RENDER_SIZE open in TextPanel."""

from __future__ import annotations

from pathlib import Path

from atbcmder.core.file_type_registry import PanelId, max_render_size
from atbcmder.ui.universal_viewer.dialog import UniversalViewerDialog
from atbcmder.ui.universal_viewer.markdown_panel import MarkdownPanel
from atbcmder.ui.universal_viewer.text_panel import TextPanel


def _close(dlg: UniversalViewerDialog) -> None:
    dlg.close()
    dlg.deleteLater()


def test_small_markdown_uses_markdown_panel(tmp_path: Path, qapp) -> None:
    md = tmp_path / "small.md"
    md.write_text("# Title\n\nbody\n", encoding="utf-8")
    dlg = UniversalViewerDialog(str(md))
    assert isinstance(dlg.stack.currentWidget(), MarkdownPanel)
    _close(dlg)


def test_large_markdown_falls_back_to_text_panel(tmp_path: Path, qapp, monkeypatch) -> None:
    monkeypatch.setattr(MarkdownPanel, "MAX_RENDER_SIZE", 1024)
    md = tmp_path / "big.md"
    md.write_text("# Heading\n" + "word " * 1000, encoding="utf-8")
    dlg = UniversalViewerDialog(str(md))
    current = dlg.stack.currentWidget()
    assert isinstance(current, TextPanel)
    assert not isinstance(current, MarkdownPanel)
    _close(dlg)


def test_open_file_switches_between_panels_by_size(tmp_path: Path, qapp, monkeypatch) -> None:
    monkeypatch.setattr(MarkdownPanel, "MAX_RENDER_SIZE", 1024)
    small = tmp_path / "a.md"
    small.write_text("# a\n", encoding="utf-8")
    big = tmp_path / "b.md"
    big.write_text("x" * 4096, encoding="utf-8")
    dlg = UniversalViewerDialog(str(small))
    assert isinstance(dlg.stack.currentWidget(), MarkdownPanel)
    dlg.open_file(str(big))
    assert isinstance(dlg.stack.currentWidget(), TextPanel)
    dlg.open_file(str(small))
    assert isinstance(dlg.stack.currentWidget(), MarkdownPanel)
    _close(dlg)


def test_default_cap_is_reasonable() -> None:
    assert MarkdownPanel.MAX_RENDER_SIZE == max_render_size(PanelId.MARKDOWN)


def test_missing_markdown_still_uses_markdown_panel(tmp_path: Path, qapp) -> None:
    dlg = UniversalViewerDialog(str(tmp_path / "gone.md"))
    assert isinstance(dlg.stack.currentWidget(), MarkdownPanel)
    _close(dlg)
