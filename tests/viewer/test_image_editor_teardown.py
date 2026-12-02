"""ImageEditorDialog releases pixel buffers on accepted close only (#388)."""

from __future__ import annotations

from unittest.mock import MagicMock

from PySide6.QtCore import QThreadPool
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QMessageBox


def _make_editor(qtbot, tmp_path):
    from atbcmder.ui.image_editor import ImageEditorDialog

    path = tmp_path / "pic.png"
    img = QImage(64, 48, QImage.Format.Format_RGB32)
    img.fill(QColor("red"))
    img.save(str(path))
    dlg = ImageEditorDialog(str(path))
    qtbot.addWidget(dlg)
    QThreadPool.globalInstance().waitForDone(2000)
    qtbot.waitUntil(lambda: not dlg.current_image.isNull(), timeout=3000)
    return dlg


def test_accepted_close_releases_buffers(qtbot, tmp_path):
    dlg = _make_editor(qtbot, tmp_path)
    dlg._fine_rot_base_image = dlg.current_image.copy()
    dlg._rotate_image(90)
    assert dlg._undo_stack.count() >= 1
    dlg._undo_stack.setClean()

    closed = MagicMock()
    dlg.closed.connect(closed)
    assert dlg.close()

    closed.assert_called_once()
    assert dlg._undo_stack.count() == 0
    assert dlg.current_image.isNull()
    assert dlg._fine_rot_base_image is None
    assert dlg.canvas.pixmap_item is None


def test_cancelled_close_keeps_buffers(qtbot, tmp_path, monkeypatch):
    dlg = _make_editor(qtbot, tmp_path)
    dlg._rotate_image(90)
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: QMessageBox.StandardButton.Cancel)
    assert dlg._is_modified()

    assert not dlg.close()
    assert dlg._undo_stack.count() >= 1
    assert not dlg.current_image.isNull()
    assert dlg.canvas.pixmap_item is not None


def test_standalone_viewer_edit_submits_single_reclaim(qtbot, tmp_path, monkeypatch):
    from atbcmder.core import memory_reclaim
    from atbcmder.ui import image_editor
    from atbcmder.ui.universal_viewer import dialog as viewer_dialog

    requests: list = []
    coordinator = MagicMock()
    coordinator.request_reclaim.side_effect = requests.append
    monkeypatch.setattr(memory_reclaim, "get_memory_reclaim_coordinator", lambda app: coordinator)

    created: list = []
    real_init = image_editor.ImageEditorDialog.__init__

    def spy_init(self, *args, **kwargs):
        real_init(self, *args, **kwargs)
        created.append(self)

    monkeypatch.setattr(image_editor.ImageEditorDialog, "__init__", spy_init)
    monkeypatch.setattr(image_editor.ImageEditorDialog, "show", lambda self: None)

    path = tmp_path / "pic.png"
    img = QImage(8, 8, QImage.Format.Format_RGB32)
    img.fill(QColor("blue"))
    img.save(str(path))

    fake_viewer = MagicMock()
    fake_viewer.filepath = str(path)
    fake_viewer._can_edit_current_file.return_value = True
    fake_viewer.parent.return_value = None
    viewer_dialog.UniversalViewerDialog.edit_current_file(fake_viewer)

    assert len(created) == 1
    editor = created[0]
    qtbot.addWidget(editor)
    QThreadPool.globalInstance().waitForDone(2000)
    editor.closed.emit()
    editor.closed.emit()  # single-shot connection: no double counting
    assert requests == [memory_reclaim.ReclaimReason.EDITOR_CLOSED]
