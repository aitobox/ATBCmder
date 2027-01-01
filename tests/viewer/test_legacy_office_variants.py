"""The older Office panels (Quick View, fallback) also show macro, template and slide-show files."""
from __future__ import annotations

import zipfile
from pathlib import Path

import pytest

from atbcmder.ui.universal_viewer.ooxml_open import open_presentation, open_word_document
from atbcmder.ui.universal_viewer.spreadsheet_panel import SpreadsheetPanel

_WORD = "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"
_SLIDES = "application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"


def _with_content_type(source: Path, target: Path, old: str, new: str) -> str:
    with zipfile.ZipFile(source) as src, zipfile.ZipFile(target, "w") as dst:
        for name in src.namelist():
            data = src.read(name)
            if name == "[Content_Types].xml":
                assert old.encode() in data
                data = data.replace(old.encode(), new.encode())
            dst.writestr(name, data)
    return str(target)


@pytest.mark.parametrize("content_type", [
    _WORD,
    "application/vnd.ms-word.document.macroEnabled.main+xml",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.template.main+xml",
    "application/vnd.ms-word.template.macroEnabledTemplate.main+xml",
])
def test_word_variants(tmp_path: Path, content_type: str) -> None:
    import docx
    document = docx.Document()
    document.add_paragraph("hello")
    document.save(str(tmp_path / "a.docx"))
    path = _with_content_type(tmp_path / "a.docx", tmp_path / "b.docm", _WORD, content_type)
    with open(path, "rb") as fh:
        assert open_word_document(fh).paragraphs[0].text == "hello"


@pytest.mark.parametrize("content_type", [
    _SLIDES,
    "application/vnd.ms-powerpoint.presentation.macroEnabled.main+xml",
    "application/vnd.openxmlformats-officedocument.presentationml.slideshow.main+xml",
    "application/vnd.openxmlformats-officedocument.presentationml.template.main+xml",
    "application/vnd.ms-powerpoint.slideshow.macroEnabled.main+xml",
    "application/vnd.ms-powerpoint.template.macroEnabled.main+xml",
])
def test_presentation_variants(tmp_path: Path, content_type: str) -> None:
    import pptx
    deck = pptx.Presentation()
    deck.slides.add_slide(deck.slide_layouts[0])
    deck.save(str(tmp_path / "a.pptx"))
    path = _with_content_type(tmp_path / "a.pptx", tmp_path / "b.ppsx", _SLIDES, content_type)
    assert len(open_presentation(path).slides) == 1


def test_other_packages_are_refused(tmp_path: Path) -> None:
    import openpyxl
    path = str(tmp_path / "a.xlsx")
    openpyxl.Workbook().save(path)
    with pytest.raises(ValueError):
        open_word_document(path)
    with pytest.raises(ValueError):
        open_presentation(path)


@pytest.mark.parametrize("ext", [".xltx", ".xltm"])
def test_workbook_templates_are_read_as_workbooks(qtbot, tmp_path: Path, ext: str) -> None:
    import openpyxl
    workbook = openpyxl.Workbook()
    workbook.active["A1"] = "hello"
    workbook.template = True
    path = str(tmp_path / f"t{ext}")
    workbook.save(path)
    panel = SpreadsheetPanel()
    qtbot.addWidget(panel)
    panel.load(path)
    assert panel.tab_bar.count() == 1 and panel.tab_bar.tabText(0) == "Sheet"
    panel.cleanup()
