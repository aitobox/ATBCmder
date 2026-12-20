"""Copy and Move dialogs name the items and the action; common dialogs are sheets on macOS (issue #454)."""

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QInputDialog, QMessageBox, QWidget

from atbcmder.core.i18n import set_language
from atbcmder.ui.copy_dialog import CopyDialog
from atbcmder.utils import qmessagebox_patch
from atbcmder.utils.qmessagebox_patch import get_text_sheet, present_as_sheet


@pytest.fixture(autouse=True)
def _english():
    set_language("en")
    yield
    set_language("en")


def _dialog(qtbot, sources, dest="/Volumes/Backup/Projects/Clients/2026/Archive", move=False):
    dlg = CopyDialog(sources, dest, move=move)
    dlg.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)
    qtbot.addWidget(dlg)
    return dlg


@pytest.mark.parametrize(("move", "title", "button"), [(False, "Copy “beta.md”", "Copy"), (True, "Move “beta.md”", "Move")])
def test_single_item_title_and_button(qtbot, move, title, button):
    dlg = _dialog(qtbot, ["/tmp/beta.md"], move=move)
    assert dlg.windowTitle() == title
    assert dlg.prompt_label.text() == title
    assert dlg.start_btn.text() == button
    assert dlg.start_btn.isDefault()


def test_many_items_title(qtbot):
    dlg = _dialog(qtbot, [f"/tmp/f{i}" for i in range(12)])
    assert dlg.windowTitle() == "Copy 12 Items"
    assert _dialog(qtbot, [f"/tmp/f{i}" for i in range(3)], move=True).windowTitle() == "Move 3 Items"


def test_queue_button_names_the_queue(qtbot):
    dlg = _dialog(qtbot, ["/tmp/beta.md"])
    assert dlg.queue_tool.text() == "Add to Queue #1"


def test_destination_is_exposed_in_full_and_shows_its_start(qtbot):
    dest = "/Volumes/Backup/Projects/Clients/2026/Archive/" + "very-long-folder/" * 6
    dlg = _dialog(qtbot, ["/tmp/beta.md"], dest=dest)
    assert dlg.dest_edit.toolTip() == dest
    assert dlg.dest_edit.accessibleDescription() == dest
    assert not dlg.dest_edit.isReadOnly()
    assert dlg.dest_edit.selectedText() == dest
    assert dlg.dest_edit.cursorPosition() == 0
    dlg.dest_edit.setText("/tmp/other")
    assert dlg.dest_edit.toolTip() == "/tmp/other"


def test_return_starts_and_escape_cancels(qtbot):
    dlg = _dialog(qtbot, ["/tmp/beta.md"])
    dlg.show()
    qtbot.keyClick(dlg.dest_edit, Qt.Key.Key_Return)
    assert dlg.result.accepted and dlg.result.queue_index is None
    dlg2 = _dialog(qtbot, ["/tmp/beta.md"])
    dlg2.show()
    qtbot.keyClick(dlg2.dest_edit, Qt.Key.Key_Escape)
    assert not dlg2.result.accepted


def test_f2_adds_to_queue(qtbot):
    dlg = _dialog(qtbot, ["/tmp/beta.md"])
    dlg.show()
    qtbot.waitExposed(dlg)
    dlg._queue_shortcut.activated.emit()
    assert dlg.result.accepted and dlg.result.queue_index == 0


def test_translated_title(qtbot):
    set_language("zh_CN")
    dlg = _dialog(qtbot, ["/tmp/beta.md"])
    assert dlg.windowTitle() == "复制“beta.md”"
    assert dlg.start_btn.text() == "复制"


@pytest.mark.parametrize(("platform", "sheet"), [("darwin", True), ("linux", False)])
def test_sheets_only_on_macos(qtbot, monkeypatch, platform, sheet):
    monkeypatch.setattr(qmessagebox_patch.sys, "platform", platform)
    parent = QWidget()
    qtbot.addWidget(parent)
    for dlg in (QDialog(parent), QMessageBox(parent), QInputDialog(parent)):
        assert present_as_sheet(dlg) is sheet
        assert (dlg.windowType() == Qt.WindowType.Sheet) is sheet
        assert (dlg.windowModality() == Qt.WindowModality.WindowModal) is sheet
        dlg.deleteLater()


def test_copy_dialog_is_a_sheet_on_macos(qtbot, monkeypatch):
    monkeypatch.setattr(qmessagebox_patch.sys, "platform", "darwin")
    parent = QWidget()
    qtbot.addWidget(parent)
    dlg = CopyDialog(["/tmp/beta.md"], "/tmp", parent=parent)
    assert dlg.windowModality() == Qt.WindowModality.WindowModal
    dlg.close()


def test_dialog_without_parent_is_never_a_sheet(monkeypatch):
    monkeypatch.setattr(qmessagebox_patch.sys, "platform", "darwin")
    assert present_as_sheet(QDialog()) is False


def test_get_text_sheet_returns_entered_text(qtbot, monkeypatch):
    parent = QWidget()
    qtbot.addWidget(parent)
    monkeypatch.setattr(QInputDialog, "exec", lambda self: (self.setTextValue("New Folder"), QDialog.DialogCode.Accepted)[1])
    assert get_text_sheet(parent, "Create Directory", "Enter folder name:") == ("New Folder", True)
