"""Callouts, formulas, diagram captions, local pictures and the following outline of Markdown previews."""
from __future__ import annotations

import os
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage

from atbcmder.ui.universal_viewer import markdown_renderer, preview_images
from atbcmder.ui.universal_viewer.latex_text import MAX_FORMULA_CHARS, latex_to_html
from atbcmder.ui.universal_viewer.markdown_blocks import render_callouts
from atbcmder.ui.universal_viewer.markdown_panel import MODE_SOURCE, MarkdownPanel
from tests.viewer._loading import wait_loaded


def _picture(path: Path, width: int = 40, height: int = 20) -> None:
    image = QImage(width, height, QImage.Format.Format_RGB32)
    image.fill(Qt.GlobalColor.red)
    path.parent.mkdir(parents=True, exist_ok=True)
    assert image.save(str(path))


def _html(source: str) -> str:
    return markdown_renderer.render_markdown(source).body_html


# -- callouts ---------------------------------------------------------------

@pytest.mark.parametrize("kind, title", [
    ("NOTE", "Note"), ("TIP", "Tip"), ("IMPORTANT", "Important"), ("WARNING", "Warning"), ("caution", "Caution")])
def test_alert_quotes_become_callouts(kind: str, title: str) -> None:
    body = _html(f"> [!{kind}]\n> Body *text*.\n")
    assert title in body and "[!" not in body
    assert "<blockquote" not in body and "<em>text</em>" in body


def test_other_quotes_stay_quotes() -> None:
    for source in ("> plain\n", "> [!UNKNOWN]\n> x\n", "> text [!NOTE]\n"):
        assert "<blockquote" in _html(source)
    assert "[!UNKNOWN]" in _html("> [!UNKNOWN]\n> x\n")


def test_quote_inside_a_callout_is_kept() -> None:
    body = _html("> [!NOTE]\n> outer\n>\n> > inner\n\nafter\n")
    assert body.count("<blockquote") == body.count("</blockquote>") == 1
    assert body.index("outer") < body.index("inner") < body.index("after")


def test_unbalanced_quotes_do_not_break_callouts() -> None:
    for broken in ("<blockquote><p>[!NOTE]", "</blockquote>", "<blockquote>" * 50):
        assert isinstance(render_callouts(broken), str)


# -- formulas ---------------------------------------------------------------

@pytest.mark.parametrize("source, expected", [
    (r"\alpha^2", "α<sup>2</sup>"),
    (r"x_{i+1}", "<sub>"),
    (r"\frac{a}{b}", "/"),
    (r"\sqrt{x}", "√"),
    (r"a \leq b", "≤"),
    (r"\mathbb{R}", "ℝ"),
])
def test_formula_text(source: str, expected: str) -> None:
    assert expected in latex_to_html(source)


@pytest.mark.parametrize("source", [
    "{" * 5000, "^" * 500, r"\frac", r"\frac{", r"\left(", r"\begin{pmatrix}1", "\\", "}", "x" * (MAX_FORMULA_CHARS + 1)])
def test_malformed_formula_is_still_shown(source: str) -> None:
    assert isinstance(latex_to_html(source), str)


def test_formula_cannot_add_markup() -> None:
    assert "<script" not in latex_to_html("<script>alert(1)</script>")
    assert "<script" not in _html("$<script>alert(1)</script>$\n")


def test_prices_are_not_formulas() -> None:
    body = _html("It costs $5 and $6 in total. But $x^2$ is one.\n")
    assert "$5 and $6" in body
    assert "<sup>2</sup>" in body


def test_diagrams_show_their_source_with_a_caption() -> None:
    body = _html("```mermaid\ngraph TD; A-->B\n```\n\n```python\nx = 1\n```\n")
    assert body.count("Mermaid") == 1 and "A--&gt;B" in body


# -- pictures ---------------------------------------------------------------

def test_only_pictures_of_the_project_are_read(tmp_path: Path) -> None:
    project = tmp_path / "project"
    (project / ".git").mkdir(parents=True)
    _picture(project / "images" / "logo one.png")
    _picture(tmp_path / "secret.png")
    os.symlink(tmp_path / "secret.png", project / "link.png")
    os.mkfifo(project / "pipe.png")
    document = str(project / "docs" / "guide.md")

    def found(src: str) -> bool:
        return bool(preview_images.find_images(f'<img src="{src}">', document))

    assert found("../images/logo%20one.png") and found("/images/logo%20one.png")
    for src in (
        "../../secret.png", "../link.png", "../pipe.png", str(tmp_path / "secret.png"),
        "file://" + str(tmp_path / "secret.png"), "https://example.com/a.png", "//host/a.png", "missing.png", "%00",
    ):
        assert not found(src), src


def test_document_outside_a_project_shows_its_own_folder_only(tmp_path: Path) -> None:
    _picture(tmp_path / "up.png")
    _picture(tmp_path / "docs" / "here.png")
    refs = preview_images.find_images(
        '<img src="../up.png"><img src="here.png">', str(tmp_path / "docs" / "a.md"))
    assert [Path(ref.path).name for ref in refs.values()] == ["here.png"]


def test_too_large_pictures_are_left_out(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _picture(tmp_path / "a.png")
    monkeypatch.setattr(preview_images, "MAX_IMAGE_PIXELS", 100)
    assert preview_images.find_images('<img src="a.png">', str(tmp_path / "a.md")) == {}


def test_sideways_photo_keeps_its_proportions(tmp_path: Path) -> None:
    image_module = pytest.importorskip("PIL.Image")
    exif = image_module.Exif()
    exif[0x0112] = 6  # rotate by 90 degrees
    image_module.new("RGB", (400, 100), "red").save(tmp_path / "p.jpg", exif=exif)
    ref = next(iter(preview_images.find_images('<img src="p.jpg">', str(tmp_path / "a.md")).values()))
    assert (ref.width, ref.height) == (100, 400)
    decoded = preview_images.decode_image(ref, 50)
    assert (decoded.width(), decoded.height()) == (50, 200)


def test_pictures_arrive_without_moving_the_text(qtbot, tmp_path: Path) -> None:
    _picture(tmp_path / "wide.png", 3000, 1500)
    (tmp_path / "a.md").write_text("# Top\n\n![w](wide.png)\n\nbelow\n", encoding="utf-8")
    panel = MarkdownPanel()
    qtbot.addWidget(panel)
    panel.resize(800, 600)
    panel.show()
    panel.load(str(tmp_path / "a.md"))
    wait_loaded(panel)
    height = panel.browser.document().size().height()
    qtbot.waitUntil(lambda: not panel.browser.is_loading_images, timeout=5000)
    assert panel.browser.document().size().height() == height
    assert panel.browser.horizontalScrollBar().maximum() == 0


def test_cleanup_drops_pictures_in_flight(qtbot, tmp_path: Path) -> None:
    _picture(tmp_path / "a.png")
    (tmp_path / "a.md").write_text("![a](a.png)\n", encoding="utf-8")
    panel = MarkdownPanel()
    qtbot.addWidget(panel)
    panel.load(str(tmp_path / "a.md"))
    panel.cleanup()
    qtbot.wait(50)
    assert not panel.browser.is_loading_images


# -- outline ----------------------------------------------------------------

def test_outline_follows_preview_and_source(qtbot, tmp_path: Path) -> None:
    text = "".join(f"## Part {i}\n\n" + "line\n\n" * 30 for i in range(12))
    (tmp_path / "a.md").write_text(text, encoding="utf-8")
    panel = MarkdownPanel()
    qtbot.addWidget(panel)
    panel.resize(800, 500)
    panel.show()
    panel.load(str(tmp_path / "a.md"))
    wait_loaded(panel)

    def current() -> str:
        item = panel.outline_tree.currentItem()
        return item.text(0) if item is not None else ""

    bar = panel.browser.verticalScrollBar()
    bar.setValue(bar.maximum())
    qtbot.waitUntil(lambda: current() in ("Part 10", "Part 11"), timeout=3000)
    bar.setValue(0)
    qtbot.waitUntil(lambda: current() in ("", "Part 0"), timeout=3000)

    panel.set_view_mode(MODE_SOURCE)
    source = panel.source_edit.verticalScrollBar()
    source.setValue(source.maximum())
    qtbot.waitUntil(lambda: current() in ("Part 10", "Part 11"), timeout=3000)
