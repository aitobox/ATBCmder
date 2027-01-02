"""F3 Office viewer: routing, Quick View isolation and the panel around the ATBOffice engine."""
from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest
from PySide6.QtGui import QContextMenuEvent
from PySide6.QtWidgets import QApplication, QDialog

from atbcmder.core import office_bridge
from atbcmder.core.file_type_registry import PanelId
from atbcmder.ui.quick_view_panel import QuickViewContainer
from atbcmder.ui.universal_viewer.dialog import UniversalViewerDialog
from atbcmder.ui.universal_viewer.document_panel import DocumentPanel
from atbcmder.ui.universal_viewer.panel_factory import panel_class_for_file
from atbcmder.ui.universal_viewer.presentation_panel import PresentationPanel
from atbcmder.ui.universal_viewer.spreadsheet_panel import SpreadsheetPanel

pytest.importorskip("atboffice.embed")

from atbcmder.ui.universal_viewer.office_panel import OfficeViewerPanel  # noqa: E402

PROMPT = "atbcmder.ui.universal_viewer.office_support.PdfPasswordDialog"


@pytest.fixture
def files(tmp_path: Path) -> dict[str, str]:
    import docx
    import openpyxl
    import pptx
    document = docx.Document()
    for text in ("alpha one", "beta", "alpha two"):
        document.add_paragraph(text)
    document.save(str(tmp_path / "a.docx"))
    workbook = openpyxl.Workbook()
    workbook.active["A1"] = "alpha"
    workbook.active.title = "Totals"
    workbook.save(tmp_path / "a.xlsx")
    deck = pptx.Presentation()
    for _ in range(2):
        deck.slides.add_slide(deck.slide_layouts[0]).shapes.title.text = "alpha"
    deck.save(str(tmp_path / "a.pptx"))
    return {name: str(tmp_path / f"a.{name}") for name in ("docx", "xlsx", "pptx")}


@pytest.fixture
def protected(files: dict[str, str], tmp_path: Path) -> str:
    import msoffcrypto
    target = tmp_path / "secret.docx"
    with open(files["docx"], "rb") as src, open(target, "wb") as dst:
        msoffcrypto.OfficeFile(src).encrypt("right", dst)
    return str(target)


@pytest.fixture
def panel(qtbot):
    widget = OfficeViewerPanel()
    qtbot.addWidget(widget)
    yield widget
    widget.cleanup()


def _answers(*passwords: str | None):
    """Patch the password dialog to give *passwords* in turn; None cancels."""
    replies = iter(passwords)
    current: list[str] = [""]

    def run(_self) -> int:
        reply = next(replies)
        current[0] = reply or ""
        return QDialog.DialogCode.Rejected if reply is None else QDialog.DialogCode.Accepted

    return patch.multiple(PROMPT, exec=run, get_password=lambda _self: current[0])


# --- routing --------------------------------------------------------------------

@pytest.mark.parametrize("name,legacy", [
    ("docx", DocumentPanel), ("xlsx", SpreadsheetPanel), ("pptx", PresentationPanel),
])
def test_only_the_standalone_viewer_uses_the_engine(files, name: str, legacy: type) -> None:
    assert panel_class_for_file(files[name]) is OfficeViewerPanel
    with patch.object(office_bridge, "_load_embed", side_effect=AssertionError("engine used")):
        assert panel_class_for_file(files[name], context="quickview") is legacy


def test_quick_view_container_never_touches_the_engine(qtbot, files) -> None:
    container = QuickViewContainer()
    qtbot.addWidget(container)
    with patch.object(office_bridge, "_load_embed", side_effect=AssertionError("engine used")):
        container.load_file(files["xlsx"])
    assert isinstance(container._current_viewer_panel, SpreadsheetPanel)
    container.cleanup()


@pytest.mark.parametrize("ext", [".csv", ".tsv", ".pages", ".numbers", ".key"])
def test_excluded_formats_never_reach_the_engine(tmp_path: Path, ext: str) -> None:
    path = tmp_path / f"a{ext}"
    path.write_bytes(b"a,b\n")
    with patch.object(office_bridge, "_load_embed", side_effect=AssertionError("engine used")):
        assert panel_class_for_file(str(path)) is not OfficeViewerPanel


def test_unreadable_formats_and_missing_engine_fall_back(tmp_path: Path, files) -> None:
    binary = tmp_path / "old.doc"
    binary.write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + bytes(600))
    assert panel_class_for_file(str(binary)) is DocumentPanel
    with patch.object(office_bridge, "_load_embed", return_value=None):
        assert panel_class_for_file(files["docx"]) is DocumentPanel


def test_oversized_files_use_the_older_panel(files, panel, monkeypatch) -> None:
    monkeypatch.setitem(office_bridge.MAX_OFFICE_RENDER_SIZE, PanelId.SPREADSHEET, 10)
    assert panel_class_for_file(files["xlsx"]) is SpreadsheetPanel
    panel.load(files["xlsx"])
    assert panel.embed is None and not panel.is_loaded
    assert panel.stack.currentWidget() is panel.placeholder and panel.placeholder.retry_button.isHidden()


# --- the panel --------------------------------------------------------------------

@pytest.mark.parametrize("name,place", [("docx", "Page 1 / 1"), ("xlsx", "Totals"), ("pptx", "1 / 2")])
def test_documents_open_read_only(files, panel, name: str, place: str) -> None:
    before = Path(files[name]).read_bytes()
    panel.load(files[name])
    assert panel.is_loaded and panel.embed.is_read_only()
    assert panel.stack.currentWidget() is panel.embed
    assert panel.place_label.text() == place
    assert Path(files[name]).read_bytes() == before


def test_another_file_replaces_the_view(files, panel) -> None:
    panel.load(files["docx"])
    first = panel.embed
    with patch.object(first, "cleanup", wraps=first.cleanup) as cleanup:
        panel.load(files["xlsx"])
    cleanup.assert_called_once()
    assert panel.embed is not first and panel.stack.count() == 2


def test_search_moves_through_the_matches(files, panel, qtbot) -> None:
    panel.load(files["docx"])
    panel.show_search_bar()
    panel.search_bar.search_text = "alpha"
    qtbot.waitUntil(lambda: panel.search_bar.match_label.text() == "1/2", timeout=3000)
    panel.find_next()
    assert panel.search_bar.match_label.text() == "2/2"
    panel.find_prev()
    assert panel.search_bar.match_label.text() == "1/2"
    panel.search_bar.search_text = "nothing"
    panel.find_next()
    assert panel.search_bar.has_no_match
    panel.clear_search()
    assert panel.search_bar.match_label.text() == "0/0"


def test_zoom_is_shown_and_carried_to_the_next_panel(files, panel, qtbot) -> None:
    panel.load(files["docx"])
    assert panel.view_state() is None
    panel.zoom_in()
    shown = panel.zoom_label.text()
    assert shown != "100%" and [a.text() for a in panel.get_toolbar_actions()][1] == shown
    other = OfficeViewerPanel()
    qtbot.addWidget(other)
    other.restore_view_state(panel.view_state())
    other.load(files["docx"])
    assert other.zoom_label.text() == shown
    other.reset_zoom()
    assert other.zoom_label.text() == "100%" and other.view_state() is None
    other.cleanup()


def test_copy_reaches_the_document(files, panel) -> None:
    panel.load(files["xlsx"])
    with patch.object(panel.embed, "copy_selection") as copy:
        panel.copy()
    copy.assert_called_once()


@pytest.mark.parametrize("name", ["docx", "xlsx", "pptx"])
def test_engine_menus_are_replaced(files, panel, qtbot, name: str) -> None:
    panel.load(files[name])
    panel.resize(800, 600)
    panel.show()
    view = panel.embed.focusProxy()
    target = view.viewport()
    pos = target.rect().center()
    QApplication.sendEvent(target, QContextMenuEvent(
        QContextMenuEvent.Reason.Mouse, pos, target.mapToGlobal(pos)))
    menu = QApplication.activePopupWidget()
    assert menu is not None and [a.text() for a in menu.actions()] == ["Copy"]
    menu.close()


def test_damaged_file_is_explained(tmp_path: Path, panel) -> None:
    path = tmp_path / "bad.docx"
    path.write_bytes(b"PK\x03\x04 not a zip")
    panel.load(str(path))
    assert not panel.is_loaded and panel.placeholder.message_label.text()
    assert not panel.placeholder.retry_button.isHidden() and not panel.placeholder.locked


def test_wrong_password_is_asked_again(protected, panel) -> None:
    with _answers("wrong", "right"):
        panel.load(protected)
    assert panel.is_loaded


def test_cancelled_password_leaves_an_unlock_button(protected, panel) -> None:
    with _answers(None):
        panel.load(protected)
    assert not panel.is_loaded and panel.placeholder.locked
    assert panel.stack.currentWidget() is panel.placeholder
    with _answers("right"):
        panel.placeholder.retry_button.click()
    assert panel.is_loaded and panel.stack.currentWidget() is panel.embed


def test_cleanup_releases_the_engine_view(files, panel) -> None:
    panel.load(files["pptx"])
    embed = panel.embed
    with patch.object(embed, "cleanup", wraps=embed.cleanup) as cleanup:
        panel.cleanup()
    cleanup.assert_called_once()
    assert panel.embed is None
    panel.cleanup()


def test_retranslate_and_application_look(files, panel) -> None:
    app = QApplication.instance()
    before = (app.styleSheet(), app.palette())
    panel.load(files["docx"])
    with patch("atbcmder.ui.universal_viewer.office_panel.tr", side_effect=lambda s: f"<{s}>"), \
            patch("atbcmder.ui.universal_viewer.office_support.tr", side_effect=lambda s: f"<{s}>"):
        panel.retranslate_ui()
    assert panel.get_toolbar_actions()[0].text() == "<Zoom Out>"
    assert panel.placeholder.retry_button.text() == "<Retry>"
    assert (app.styleSheet(), app.palette()) == before


# --- the viewer window ----------------------------------------------------------------

def test_viewer_window_offers_edit_and_switches_files(qtbot, files) -> None:
    viewer = UniversalViewerDialog(files["docx"])
    qtbot.addWidget(viewer)
    current = viewer._current_panel()
    assert isinstance(current, OfficeViewerPanel) and viewer._action_edit.isEnabled()
    viewer.open_file(files["pptx"])
    assert viewer._current_panel() is current and current.is_loaded
    viewer.close()
