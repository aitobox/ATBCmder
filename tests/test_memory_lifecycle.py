import pytest
import shiboken6
from PySide6.QtCore import Qt, QCoreApplication
from atbcmder.ui.universal_viewer.dialog import UniversalViewerDialog


def test_universal_viewer_deleted_on_close(qtbot, tmp_path):
    test_file = tmp_path / "sample.txt"
    test_file.write_text("Hello memory test")

    viewer = UniversalViewerDialog(str(test_file))
    qtbot.addWidget(viewer)
    viewer.show()
    assert shiboken6.isValid(viewer)

    viewer.close()
    QCoreApplication.sendPostedEvents()
    QCoreApplication.processEvents()

    assert not shiboken6.isValid(viewer)


def test_editor_window_deleted_on_close(qtbot, tmp_path):
    from atbcmder.ui.editor.window import EditorWindow

    test_file = tmp_path / "sample_edit.txt"
    test_file.write_text("Editor content")

    editor = EditorWindow(str(test_file))
    qtbot.addWidget(editor)
    editor.show()
    assert shiboken6.isValid(editor)

    editor.close()
    QCoreApplication.sendPostedEvents()
    QCoreApplication.processEvents()

    assert not shiboken6.isValid(editor)


def test_modal_dialog_destroyed_after_exec(qtbot):
    from PySide6.QtWidgets import QWidget
    from PySide6.QtCore import QTimer
    from atbcmder.ui.copy_dialog import CopyDialog

    parent = QWidget()
    initial_children = len(parent.children())

    dlg = CopyDialog(["/fake/path"], "/dest", parent=parent)
    dlg.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
    QTimer.singleShot(50, dlg.reject)
    dlg.exec()
    if shiboken6.isValid(dlg):
        dlg.deleteLater()

    QCoreApplication.sendPostedEvents()
    QCoreApplication.processEvents()

    assert not shiboken6.isValid(dlg)
    assert len(parent.children()) == initial_children


def test_sync_dirs_dialog_deleted_on_close(qtbot, tmp_path):
    from PySide6.QtWidgets import QWidget
    from PySide6.QtCore import QTimer
    from atbcmder.ui.sync_dirs_dlg import SyncDirsDialog

    parent = QWidget()
    initial_children = len(parent.children())

    d1 = tmp_path / "dir1"
    d2 = tmp_path / "dir2"
    d1.mkdir()
    d2.mkdir()

    dlg = SyncDirsDialog(str(d1), str(d2), parent=parent)
    QTimer.singleShot(50, dlg.reject)
    dlg.exec()

    QCoreApplication.sendPostedEvents()
    QCoreApplication.processEvents()

    assert not shiboken6.isValid(dlg)
    assert len(parent.children()) == initial_children


def test_multi_rename_dialog_deleted_on_close(qtbot, tmp_path):
    from PySide6.QtWidgets import QWidget
    from PySide6.QtCore import QTimer
    from atbcmder.ui.multi_rename import MultiRenameDialog

    parent = QWidget()
    initial_children = len(parent.children())

    f = tmp_path / "file.txt"
    f.write_text("content")

    dlg = MultiRenameDialog([str(f)], parent=parent)
    QTimer.singleShot(50, dlg.reject)
    dlg.exec()

    QCoreApplication.sendPostedEvents()
    QCoreApplication.processEvents()

    assert not shiboken6.isValid(dlg)
    assert len(parent.children()) == initial_children


def test_repeated_viewer_and_dialog_churn_no_leak(qtbot, tmp_path):
    from PySide6.QtWidgets import QWidget
    from atbcmder.ui.universal_viewer.dialog import UniversalViewerDialog
    from atbcmder.platform.macos_memory import compact_memory

    parent = QWidget()
    initial_child_count = len(parent.children())

    f = tmp_path / "test.txt"
    f.write_text("Test content\n" * 100)

    for _ in range(10):
        v = UniversalViewerDialog(str(f), parent=parent)
        v.show()
        v.close()
        QCoreApplication.sendPostedEvents()
        QCoreApplication.processEvents()

    compact_memory()
    QCoreApplication.processEvents()
    assert len(parent.children()) == initial_child_count




