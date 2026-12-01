"""Image editor: chronological undo, transforms vs annotations, save formats, input handling."""
from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import QRect, QThreadPool, Qt
from PySide6.QtGui import QColor, QImage, QKeyEvent
from PySide6.QtWidgets import QApplication, QGraphicsRectItem, QGraphicsTextItem, QMessageBox

from atbcmder.ui.image_editor import ImageEditorDialog, _undo_limit_for


def _png(path: Path, w: int = 40, h: int = 30, color: str = "blue") -> Path:
    img = QImage(w, h, QImage.Format.Format_ARGB32)
    img.fill(QColor(color))
    img.save(str(path))
    return path


@pytest.fixture
def editor(qtbot, tmp_path, monkeypatch):
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: QMessageBox.StandardButton.Discard)
    dlg = ImageEditorDialog(str(_png(tmp_path / "pic.png")))
    qtbot.addWidget(dlg)
    QThreadPool.globalInstance().waitForDone(3000)
    QApplication.processEvents()
    assert not dlg.current_image.isNull()
    return dlg


def _add_rect(dlg: ImageEditorDialog) -> QGraphicsRectItem:
    item = QGraphicsRectItem(2, 2, 10, 10)
    dlg.canvas.scene.addItem(item)
    dlg.canvas.annotation_added.emit(item, "Rect", "Rectangle")
    return item


def test_undo_is_chronological_across_annotations_and_pixels(editor) -> None:
    first = _add_rect(editor)
    editor._apply_mosaic(QRect(0, 0, 20, 20))
    mosaic_image = editor.current_image
    second = _add_rect(editor)

    editor._undo()  # second annotation goes first
    assert second.scene() is None and first.scene() is not None
    assert editor.current_image is mosaic_image
    editor._undo()  # then the mosaic
    assert editor.current_image.pixelColor(1, 1) == QColor("blue")
    assert first.scene() is not None
    editor._undo()  # then the first annotation
    assert first.scene() is None and not editor._is_modified()

    editor._redo()
    editor._redo()
    assert first.scene() is not None
    editor._redo()
    assert second.scene() is not None and len(editor._annotations) == 2


def test_rotate_bakes_annotations_and_undo_restores_them(editor) -> None:
    item = _add_rect(editor)
    editor._rotate_image(90)
    assert editor._annotations == [] and item.scene() is None
    assert (editor.current_image.width(), editor.current_image.height()) == (30, 40)
    editor._undo()
    assert item.scene() is not None and len(editor._annotations) == 1
    assert (editor.current_image.width(), editor.current_image.height()) == (40, 30)


def test_delete_annotation_is_undoable(editor) -> None:
    item = _add_rect(editor)
    editor._anno_list.setCurrentRow(0)
    editor._delete_selected_annotation()
    assert item.scene() is None
    editor._undo()
    assert item.scene() is not None and editor._anno_list.count() == 1


def test_style_change_is_undoable(editor) -> None:
    item = _add_rect(editor)
    item.setFlag(item.GraphicsItemFlag.ItemIsSelectable, True)
    item.setSelected(True)
    original = item.pen().color()
    editor._set_color(QColor("#ff00ff"))
    assert item.pen().color() == QColor("#ff00ff")
    editor._undo()
    assert item.pen().color() == original


def test_straighten_reset_leaves_document_clean(editor) -> None:
    editor._slider_fine_rot.setValue(10)
    assert editor._is_modified()
    editor._btn_reset_rot.click()
    assert not editor._is_modified()
    assert (editor.current_image.width(), editor.current_image.height()) == (40, 30)


def test_undo_limit_follows_image_size() -> None:
    assert _undo_limit_for(QImage(100, 100, QImage.Format.Format_ARGB32)) == 25
    huge = QImage(8000, 6000, QImage.Format.Format_ARGB32)
    assert 5 <= _undo_limit_for(huge) < 25


def test_resize_inputs_match_loaded_image(editor) -> None:
    assert (editor._spin_resize_w.value(), editor._spin_resize_h.value()) == (40, 30)


def test_backspace_reaches_text_annotation_being_edited(editor) -> None:
    text = QGraphicsTextItem("abc")
    text.setTextInteractionFlags(Qt.TextInteractionFlag.TextEditorInteraction)
    editor.canvas.scene.addItem(text)
    editor.canvas.annotation_added.emit(text, "Text", "Text")
    editor.canvas.scene.setFocusItem(text)
    cursor = text.textCursor()
    cursor.movePosition(cursor.MoveOperation.End)
    text.setTextCursor(cursor)
    editor.canvas.keyPressEvent(QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_Backspace, Qt.KeyboardModifier.NoModifier))
    assert text.toPlainText() == "ab"
    assert text.scene() is not None  # the annotation itself was not deleted


def test_cv_filter_runs_in_background_and_is_undoable(editor, monkeypatch) -> None:
    from atbcmder.utils import cv_tools
    monkeypatch.setattr(cv_tools, "soft_enhance", lambda mat, intensity=0.6: 255 - mat, raising=False)
    editor._apply_cv_filter("soft_enhance", 0.5)
    assert editor.current_image.pixelColor(0, 0) != QColor("blue")
    editor._undo()
    assert editor.current_image.pixelColor(0, 0) == QColor("blue")


def test_jpeg_save_flattens_transparency_onto_white(editor, tmp_path) -> None:
    rgba = QImage(10, 10, QImage.Format.Format_ARGB32)
    rgba.fill(Qt.GlobalColor.transparent)
    target = tmp_path / "out.jpg"
    assert editor._write_image(rgba, str(target)) is True
    saved = QImage(str(target))
    assert saved.pixelColor(5, 5).lightness() > 240


def test_overwriting_animated_gif_asks_first(qtbot, tmp_path, monkeypatch) -> None:
    frame = QImage(8, 8, QImage.Format.Format_RGB32)
    gif = tmp_path / "anim.gif"
    frame.save(str(gif))  # Qt writes one frame; pretend the reader saw more
    dlg = ImageEditorDialog(str(gif))
    qtbot.addWidget(dlg)
    monkeypatch.setattr("atbcmder.ui.image_editor.QImageReader.imageCount", lambda self: 3)
    asked: list[str] = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: asked.append("x") or QMessageBox.StandardButton.Cancel)
    assert dlg._confirm_flatten_animation(str(gif)) is False
    assert asked
    assert dlg._confirm_flatten_animation(str(tmp_path / "copy.gif")) is True


def test_svg_opens_in_text_editor() -> None:
    from atbcmder.core.file_type_registry import EditorKind, resolve_editor_kind
    assert resolve_editor_kind("/x/logo.svg") is EditorKind.TEXT
