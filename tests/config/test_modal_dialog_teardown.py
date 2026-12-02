"""Closed modal option dialogs are deleted after their results are read (#388)."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtWidgets import QDialog


def _flush_deletes() -> None:
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


@pytest.fixture(autouse=True)
def _isolate_hotkeys(tmp_path, monkeypatch):
    import atbcmder.core.hotkeys as hk_mod

    monkeypatch.setattr(hk_mod, "hotkey_config_path", lambda: tmp_path / "atbcmder_hotkeys.xml")
    hk_mod.HotkeyManager._reset_instance()
    yield
    hk_mod.HotkeyManager._reset_instance()


def test_hotkey_edit_dialog_deleted_after_accept(qtbot, monkeypatch):
    from atbcmder.ui.options.page_hotkeys import HotkeyEditDialog, HotkeysPage

    page = HotkeysPage()
    qtbot.addWidget(page)
    page._bindings["Main"] = {"Ctrl+E": "cm_Edit"}
    page.context_combo.setCurrentText("Main")
    page._on_context_changed("Main")
    for row in range(page.table.rowCount()):
        if page.table.item(row, 0).text() == "cm_Edit":
            page.table.selectRow(row)
            break

    monkeypatch.setattr(HotkeyEditDialog, "exec", lambda self: QDialog.DialogCode.Accepted)
    monkeypatch.setattr(HotkeyEditDialog, "get_data", lambda self: ("cm_Edit", "Ctrl+Alt+E", ""))
    page._on_edit()
    _flush_deletes()

    # The accepted result was still applied ...
    assert page._bindings["Main"].get("Ctrl+Alt+E") == "cm_Edit"
    # ... and the dialog no longer lingers under the page.
    assert not page.findChildren(HotkeyEditDialog)


def test_association_edit_dialog_deleted_after_accept(qtbot, monkeypatch):
    from atbcmder.ui.options.page_file_associations import AssociationEditDialog, FileAssociationsPage

    page = FileAssociationsPage()
    qtbot.addWidget(page)
    monkeypatch.setattr(AssociationEditDialog, "exec", lambda self: QDialog.DialogCode.Rejected)
    page._on_add()
    _flush_deletes()
    assert not page.findChildren(AssociationEditDialog)


def test_icon_picker_dialog_deleted_and_result_applied(qtbot, monkeypatch):
    from atbcmder.ui.options import page_toolbar
    from atbcmder.ui.options.page_toolbar import IconPickerDialog

    class _Host(page_toolbar.QWidget):
        """Minimal stand-in exposing the attributes _on_choose_icon_clicked touches."""

        def __init__(self) -> None:
            super().__init__()
            self.icon_name_edit = page_toolbar.QLineEdit(self)
            self.edited = 0

        def _on_field_edited(self) -> None:
            self.edited += 1

    host = _Host()
    qtbot.addWidget(host)

    def fake_exec(self):
        self.selected_icon_name = "folder"
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(IconPickerDialog, "exec", fake_exec)
    page_toolbar.ToolbarEditorBase._on_choose_icon_clicked(host)  # type: ignore[arg-type]
    _flush_deletes()
    assert host.icon_name_edit.text() == "folder"
    assert host.edited == 1
    assert not host.findChildren(IconPickerDialog)
