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

