"""F4 Office editor window and how the main window opens it."""
from __future__ import annotations

import os
import stat
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from PySide6.QtGui import QContextMenuEvent
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

from atbcmder.core import office_bridge
from atbcmder.core.file_type_registry import PanelId
from atbcmder.ui.main_window import MainWindow
from atbcmder.ui.universal_viewer.dialog import UniversalViewerDialog

pytest.importorskip("atboffice.embed")

from atbcmder.ui.office_editor import OfficeEditorDialog  # noqa: E402

BOX = "atbcmder.ui.office_editor.QMessageBox"
Button = QMessageBox.StandardButton


@pytest.fixture
def docx_file(tmp_path: Path) -> str:
    import docx
    document = docx.Document()
    document.add_paragraph("hello")
    document.save(str(tmp_path / "a.docx"))
    return str(tmp_path / "a.docx")


@pytest.fixture
def xlsx_file(tmp_path: Path) -> str:
    import openpyxl
    workbook = openpyxl.Workbook()
    workbook.active["A1"] = "hello"
    workbook.save(tmp_path / "a.xlsx")
    return str(tmp_path / "a.xlsx")


@pytest.fixture
def open_editor(qtbot):
    editors: list[OfficeEditorDialog] = []

    def create(path: str) -> OfficeEditorDialog:
        editor = OfficeEditorDialog(path)
        qtbot.addWidget(editor)
        editors.append(editor)
        return editor

    yield create
    for editor in editors:
        try:
            editor._release()
        except RuntimeError:  # already deleted by its own close
            pass


def _type(editor: OfficeEditorDialog, text: str = "x") -> None:
    """Change the document through the engine's own undoable path."""
    editor.embed._view.canvas_view.controller.insert_text(text)
    QApplication.processEvents()


def _save_as(path: str, chosen: str = ""):
    return patch.object(QFileDialog, "getSaveFileName", return_value=(path, chosen))


# --- toolbar ------------------------------------------------------------------------

@pytest.mark.parametrize("action,method,args", [
    ("action_undo", "undo", ()), ("action_redo", "redo", ()),
    ("action_cut", "cut", ()), ("action_copy", "copy_selection", ()), ("action_paste", "paste", ()),
    ("action_zoom_in", "zoom_in", ()), ("action_zoom_out", "zoom_out", ()), ("action_zoom_reset", "reset_zoom", ()),
    ("action_bold", "set_bold", (True,)), ("action_italic", "set_italic", (True,)),
    ("action_underline", "set_underline", (True,)),
])
def test_actions_reach_the_document(open_editor, docx_file, action: str, method: str, args: tuple) -> None:
    editor = open_editor(docx_file)
    getattr(editor, action).setEnabled(True)
    with patch.object(editor.embed, method) as call:
        getattr(editor, action).trigger()
    call.assert_called_once_with(*args)


def test_font_and_alignment_controls(open_editor, docx_file) -> None:
    editor = open_editor(docx_file)
    with patch.multiple(editor.embed, set_font_family=MagicMock(), set_font_size=MagicMock(), set_alignment=MagicMock()):
        editor.font_combo.textActivated.emit("Carlito")
        editor.size_combo.textActivated.emit("10,5")
        editor.size_combo.textActivated.emit("huge")
        editor.alignment_actions["center"].trigger()
        editor.embed.set_font_family.assert_called_once_with("Carlito")
        editor.embed.set_font_size.assert_called_once_with(10.5)
        editor.embed.set_alignment.assert_called_once_with("center")


def test_selection_updates_the_toolbar(open_editor, docx_file) -> None:
    editor = open_editor(docx_file)
    editor.embed.selection_format_changed.emit({
        "bold": True, "italic": False, "underline": True, "font_family": "Carlito", "font_size": 10.5,
        "alignment": "right", "can_undo": True, "can_redo": False,
    })
    assert editor.action_bold.isChecked() and editor.action_underline.isChecked()
    assert not editor.action_italic.isChecked()
    assert editor.alignment_actions["right"].isChecked() and not editor.alignment_actions["left"].isChecked()
    assert editor.font_combo.currentText() == "Carlito" and editor.size_combo.currentText() == "10.5"
    assert editor.action_undo.isEnabled() and not editor.action_redo.isEnabled()


def test_workbooks_have_no_font_boxes(open_editor, docx_file, xlsx_file) -> None:
    assert not any(a.isVisible() for a in open_editor(xlsx_file)._font_widgets)
    assert all(a.isVisible() for a in open_editor(docx_file)._font_widgets)


def test_paste_goes_to_the_formula_bar_while_typing_there(open_editor, xlsx_file) -> None:
    editor = open_editor(xlsx_file)
    field = MagicMock()
    with patch("atbcmder.ui.office_editor.focused_text_field", return_value=field), \
            patch.object(editor.embed, "paste") as paste:
        editor.action_paste.trigger()
    field.paste.assert_called_once()
    paste.assert_not_called()


def test_context_menu_is_the_hosts(open_editor, xlsx_file) -> None:
    editor = open_editor(xlsx_file)
    editor.show()
    target = editor.embed.focusProxy().viewport()
    pos = target.rect().center()
    QApplication.sendEvent(target, QContextMenuEvent(QContextMenuEvent.Reason.Mouse, pos, target.mapToGlobal(pos)))
    menu = QApplication.activePopupWidget()
    assert menu is not None and editor.action_paste in menu.actions()
    menu.close()


# --- saving -----------------------------------------------------------------------------

def test_edit_and_save(open_editor, docx_file) -> None:
    import docx
    editor = open_editor(docx_file)
    saved: list[str] = []
    editor.file_saved.connect(saved.append)
    assert not editor.is_dirty() and editor.windowTitle().startswith("a.docx")
    _type(editor, "new ")
    assert editor.is_dirty() and editor.windowTitle().startswith("* a.docx")
    editor.action_save.trigger()
    assert saved == [docx_file] and not editor.is_dirty()
    assert editor.windowTitle().startswith("a.docx")
    assert "new " in docx.Document(docx_file).paragraphs[0].text


def test_save_as_appends_the_extension_and_follows_the_new_file(open_editor, docx_file, tmp_path) -> None:
    editor = open_editor(docx_file)
    with _save_as(str(tmp_path / "report.v2"), "RTF (*.rtf)"):
        assert editor.save_as()
    assert editor.filepath == str(tmp_path / "report.v2.rtf") and os.path.exists(editor.filepath)
    assert editor.windowTitle().startswith("report.v2.rtf")


def test_appended_extension_does_not_overwrite_silently(open_editor, docx_file, tmp_path) -> None:
    other = tmp_path / "other.docx"
    other.write_bytes(b"keep")
    editor = open_editor(docx_file)
    with _save_as(str(tmp_path / "other")), patch(f"{BOX}.question", return_value=Button.No) as ask:
        assert not editor.save_as()
    ask.assert_called_once()
    assert other.read_bytes() == b"keep"


def test_legacy_workbook_is_saved_as_xlsx(open_editor, xlsx_file, tmp_path) -> None:
    xls = tmp_path / "old.xls"
    xls.write_bytes(Path(xlsx_file).read_bytes())
    editor = open_editor(str(xls))
    assert not editor.action_save.isEnabled() and not editor.format_banner.isHidden()
    assert ".xlsx" in editor.format_button.text()
    with _save_as(str(tmp_path / "new.xlsx")):
        editor.format_button.click()
    assert editor.filepath == str(tmp_path / "new.xlsx")
    assert editor.action_save.isEnabled() and editor.format_banner.isHidden()


@pytest.mark.parametrize("error", [PermissionError("no"), OSError(28, "No space left"), ValueError("bad value")])
def test_save_errors_keep_the_changes(open_editor, docx_file, error: Exception) -> None:
    editor = open_editor(docx_file)
    _type(editor)
    with patch.object(editor.embed, "save", side_effect=error), patch(f"{BOX}.critical") as box:
        assert not editor.save()
    box.assert_called_once()
    assert editor.is_dirty()


def test_read_only_file_is_not_replaced(open_editor, docx_file) -> None:
    before = Path(docx_file).read_bytes()
    editor = open_editor(docx_file)
    _type(editor)
    os.chmod(docx_file, stat.S_IREAD)
    with patch(f"{BOX}.critical") as box:
        assert not editor.save()
    box.assert_called_once()
    assert Path(docx_file).read_bytes() == before


def test_changes_made_by_another_program_are_not_overwritten_silently(open_editor, docx_file) -> None:
    editor = open_editor(docx_file)
    _type(editor)
    Path(docx_file).write_bytes(b"saved by ATBOffice")
    with patch(f"{BOX}.question", return_value=Button.No) as ask:
        assert not editor.save()
    ask.assert_called_once()
    assert Path(docx_file).read_bytes() == b"saved by ATBOffice" and editor.is_dirty()
    with patch(f"{BOX}.question", return_value=Button.Yes):
        assert editor.save()
    with patch(f"{BOX}.question") as ask:
        _type(editor)
        assert editor.save()
    ask.assert_not_called()


def test_saving_a_protected_document_unprotected_is_confirmed(open_editor, docx_file, tmp_path) -> None:
    editor = open_editor(docx_file)
    editor._prompt.asked = True
    with _save_as(str(tmp_path / "plain.rtf")), patch(f"{BOX}.question", return_value=Button.No) as ask:
        assert not editor.save_as()
    ask.assert_called_once()
    assert not (tmp_path / "plain.rtf").exists()


# --- closing ------------------------------------------------------------------------------

@pytest.mark.parametrize("answer,closes,writes", [
    (Button.Save, True, True), (Button.Discard, True, False), (Button.Cancel, False, False),
])
def test_close_asks_about_changes(open_editor, docx_file, answer, closes: bool, writes: bool) -> None:
    before = Path(docx_file).read_bytes()
    editor = open_editor(docx_file)
    _type(editor)
    closed: list[bool] = []
    editor.closed.connect(lambda: closed.append(True))
    with patch(f"{BOX}.warning", return_value=answer), \
            patch.object(editor.embed, "cleanup", wraps=editor.embed.cleanup) as cleanup:
        assert editor.close() is closes
        assert cleanup.called is closes
    assert bool(closed) is closes
    assert (Path(docx_file).read_bytes() != before) is writes


def test_unfinished_cell_entry_counts_as_a_change(open_editor, xlsx_file) -> None:
    editor = open_editor(xlsx_file)
    with patch.object(editor.embed, "_has_pending_input", return_value=True), \
            patch(f"{BOX}.warning", return_value=Button.Cancel) as ask:
        assert not editor.close()
    ask.assert_called_once()


def test_failed_upload_keeps_the_window_open(open_editor, docx_file) -> None:
    editor = open_editor(docx_file)
    _type(editor)
    editor.file_saved.connect(lambda _path: editor.mark_unsaved())
    with patch(f"{BOX}.warning", return_value=Button.Save):
        assert not editor.close()
    assert editor.is_dirty()


def test_unreadable_and_oversized_files_are_explained(open_editor, docx_file, tmp_path, monkeypatch) -> None:
    bad = tmp_path / "bad.docx"
    bad.write_bytes(b"PK\x03\x04 not a zip")
    editor = open_editor(str(bad))
    assert editor.stack.currentWidget() is editor.placeholder and not editor.action_save.isEnabled()
    assert editor.close()
    monkeypatch.setitem(office_bridge.MAX_OFFICE_RENDER_SIZE, PanelId.DOCUMENT, 10)
    big = open_editor(docx_file)
    assert big.embed is None and big.placeholder.retry_button.isHidden()


def test_retranslate(open_editor, docx_file) -> None:
    editor = open_editor(docx_file)
    with patch("atbcmder.ui.office_editor.tr", side_effect=lambda s: f"<{s}>"):
        editor.retranslate_ui()
    assert editor.action_bold.text() == "<Bold>" and "<Office Editor>" in editor.windowTitle()


# --- main window ------------------------------------------------------------------------------

@pytest.fixture
def window(qtbot):
    main = MainWindow()
    qtbot.addWidget(main)
    with patch.object(main, "_show_editor"):
        yield main


def test_local_file_opens_in_the_office_editor(window, docx_file) -> None:
    editor = window._open_editor(docx_file)
    assert isinstance(editor, OfficeEditorDialog)
    with patch.object(window.left_panel.current_model(), "refresh") as refresh:
        editor.save()
    refresh.assert_called()
    editor.close()


def test_external_association_comes_first(window, docx_file) -> None:
    with patch("atbcmder.core.file_associations.AssociationManager.get_action_for_mode",
               return_value=MagicMock(is_internal=False)), \
            patch.object(window, "_launch_associated_action", return_value=True) as launch:
        assert window._open_editor(docx_file) is None
    launch.assert_called_once()


def test_files_the_engine_cannot_edit_go_to_an_external_app(window, docx_file) -> None:
    with patch.object(office_bridge, "_load_embed", return_value=None), \
            patch.object(window, "_try_external_app_fallback", return_value=True) as fallback:
        assert window._open_editor(docx_file) is None
    fallback.assert_called_once_with(docx_file, mode="edit")


def test_remote_file_is_uploaded_on_save_only(window, docx_file, tmp_path) -> None:
    url = "vfs://sftp://host/report.docx"
    with patch.object(window, "_download_vfs_temp", return_value=docx_file):
        editor = window._open_vfs_editor(url)
    assert isinstance(editor, OfficeEditorDialog) and editor.windowTitle().startswith("report.docx — ")
    with patch.object(window, "_upload_vfs_temp", return_value=True) as upload:
        editor.save()
        upload.assert_called_once_with(url, docx_file)
        with _save_as(str(tmp_path / "local.docx")):
            assert editor.save_as()
        upload.assert_called_once()  # a local copy is not the remote file
    assert editor.windowTitle().startswith("local.docx")
    editor.close()
    assert not os.path.exists(docx_file) and (tmp_path / "local.docx").exists()


def test_archive_member_opens_in_the_viewer(window, docx_file) -> None:
    with patch.object(window, "_extract_archive_vfs_temp", return_value=docx_file), \
            patch.object(window, "_show_panel_message") as message, \
            patch.object(window, "_show_vfs_temp_in_viewer") as viewer:
        assert window._open_archive_vfs_editor("vfs:///x.zip/a.docx") is None
    message.assert_called_once()
    viewer.assert_called_once()


def test_viewer_without_owner_opens_the_office_editor(qtbot, docx_file) -> None:
    viewer = UniversalViewerDialog(docx_file)
    qtbot.addWidget(viewer)
    viewer.edit_current_file()
    [editor] = [w for w in QApplication.topLevelWidgets() if isinstance(w, OfficeEditorDialog) and w.isVisible()]
    assert editor.filepath == docx_file
    editor.close()
    viewer.close()
