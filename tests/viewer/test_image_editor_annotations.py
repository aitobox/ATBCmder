"""Tests for interactive vector annotations: selection, move, resize handles, list sync, and undo."""
from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import QPointF, QRectF, QThreadPool, Qt
from PySide6.QtGui import QColor, QFont, QImage, QKeyEvent, QPainterPath, QPen
from PySide6.QtWidgets import QApplication, QGraphicsItem, QMessageBox

from atbcmder.ui.image_editor import ImageEditorDialog, ToolType
from atbcmder.ui.image_editor_annotations import (
    ResizableArrowAnnotation,
    ResizableFreehandAnnotation,
    ResizableRectAnnotation,
    ResizableTextAnnotation,
)


@pytest.fixture
def editor(qtbot, tmp_path: Path, monkeypatch) -> ImageEditorDialog:
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: QMessageBox.StandardButton.Discard)
    path = tmp_path / "canvas.png"
    img = QImage(200, 160, QImage.Format.Format_ARGB32)
    img.fill(QColor("white"))
    img.save(str(path))

    dlg = ImageEditorDialog(str(path))
    qtbot.addWidget(dlg)
    QThreadPool.globalInstance().waitForDone(3000)
    QApplication.processEvents()
    assert not dlg.current_image.isNull()
    return dlg


def _register(dlg: ImageEditorDialog, item: QGraphicsItem, tool: ToolType, label: str) -> None:
    dlg.canvas.scene.addItem(item)
    dlg.canvas.annotation_added.emit(item, tool, label)


def test_all_annotation_types_are_selectable_movable_and_resizable(editor: ImageEditorDialog) -> None:
    cb = editor.canvas._on_item_geometry_changed

    rect_item = ResizableRectAnnotation(QRectF(10, 10, 40, 30), on_geometry_changed=cb)
    rect_item.setPen(QPen(QColor("#ff0000"), 3))
    _register(editor, rect_item, ToolType.RECTANGLE, "Rectangle 1")

    arrow_item = ResizableArrowAnnotation(QPointF(20, 20), QPointF(80, 60), pen=QPen(QColor("#0078d7"), 4), on_geometry_changed=cb)
    _register(editor, arrow_item, ToolType.ARROW, "Arrow 1")

    fp = QPainterPath(QPointF(10, 80))
    fp.lineTo(50, 90)
    fp.lineTo(70, 120)
    free_item = ResizableFreehandAnnotation(fp, pen=QPen(QColor("#00aa00"), 2), on_geometry_changed=cb)
    _register(editor, free_item, ToolType.FREEHAND, "Freehand 1")

    text_item = ResizableTextAnnotation("Hello", on_geometry_changed=cb)
    text_item.setFont(QFont("Arial", 20))
    text_item.setDefaultTextColor(QColor("#112233"))
    text_item.setPos(QPointF(30, 100))
    _register(editor, text_item, ToolType.TEXT, "Text 1")

    for item in (rect_item, arrow_item, free_item, text_item):
        flags = item.flags()
        assert flags & QGraphicsItem.GraphicsItemFlag.ItemIsSelectable
        assert flags & QGraphicsItem.GraphicsItemFlag.ItemIsMovable

    # Selecting shows handles; deselecting hides them
    rect_item.setSelected(True)
    assert all(h.isVisible() for h in rect_item._handles.values())
    rect_item.setSelected(False)
    assert all(not h.isVisible() for h in rect_item._handles.values())

    # Resize Rectangle via bottom-right handle + undo/redo
    before_rect = rect_item.geometry_state()
    rect_item.resize_from_handle("br", QPointF(90, 70))
    rect_item._notify_geometry_changed(before_rect, rect_item.geometry_state())
    assert rect_item.rect().width() == pytest.approx(80.0)
    assert rect_item.rect().height() == pytest.approx(60.0)
    editor._undo()
    assert rect_item.rect().width() == pytest.approx(40.0)
    editor._redo()
    assert rect_item.rect().width() == pytest.approx(80.0)

    # Resize Arrow via end handle + undo/redo
    before_arrow = arrow_item.geometry_state()
    arrow_item.resize_from_handle("end", QPointF(140, 110))
    arrow_item._notify_geometry_changed(before_arrow, arrow_item.geometry_state())
    assert arrow_item.end_point == QPointF(140, 110)
    editor._undo()
    assert arrow_item.end_point == QPointF(80, 60)

    # Resize Freehand via corner handle + undo/redo
    before_free = free_item.geometry_state()
    old_w = free_item.path().boundingRect().width()
    free_item.resize_from_handle("br", QPointF(130, 150))
    free_item._notify_geometry_changed(before_free, free_item.geometry_state())
    assert free_item.path().boundingRect().width() > old_w
    editor._undo()
    assert free_item.path().boundingRect().width() == pytest.approx(old_w, abs=0.5)

    # Resize Text via corner handle (scales font size) + undo/redo
    before_text = text_item.geometry_state()
    orig_pt = text_item.font().pointSize()
    br = text_item.boundingRect()
    text_item.resize_from_handle("br", QPointF(br.right() * 1.5, br.bottom() * 1.5))
    text_item._notify_geometry_changed(before_text, text_item.geometry_state())
    assert text_item.font().pointSize() > orig_pt
    editor._undo()
    assert text_item.font().pointSize() == orig_pt


def test_bidirectional_canvas_and_list_selection_sync_and_live_style_updates(editor: ImageEditorDialog) -> None:
    cb = editor.canvas._on_item_geometry_changed
    rect_item = ResizableRectAnnotation(QRectF(10, 10, 40, 40), on_geometry_changed=cb)
    rect_item.setPen(QPen(QColor("#0078d7"), 7))
    _register(editor, rect_item, ToolType.RECTANGLE, "Rectangle 1")

    arrow_item = ResizableArrowAnnotation(QPointF(15, 15), QPointF(60, 60), pen=QPen(QColor("#00ff00"), 11), on_geometry_changed=cb)
    _register(editor, arrow_item, ToolType.ARROW, "Arrow 1")

    # 1. Selecting on canvas selects corresponding row in list & populates color/width controls
    editor.canvas.scene.clearSelection()
    arrow_item.setSelected(True)
    QApplication.processEvents()
    assert editor._anno_list.currentRow() == 1
    assert editor._width_slider.value() == 11
    assert editor.canvas.anno_color == QColor("#00ff00")

    # 2. Selecting in list selects corresponding item on canvas & updates controls
    editor._anno_list.setCurrentRow(0)
    QApplication.processEvents()
    assert rect_item.isSelected()
    assert not arrow_item.isSelected()
    assert editor._width_slider.value() == 7
    assert editor.canvas.anno_color == QColor("#0078d7")

    # 3. Live color & stroke-width updates on selected item, undoable via QUndoStack
    editor._set_color(QColor("#ff00aa"))
    assert rect_item.pen().color() == QColor("#ff00aa")
    editor._width_slider.setValue(14)
    assert rect_item.pen().width() == 14

    editor._undo()
    assert rect_item.pen().width() == 7
    editor._undo()
    assert rect_item.pen().color() == QColor("#0078d7")


def test_resizable_text_backspace_edits_text_without_deleting_item(editor: ImageEditorDialog) -> None:
    text_item = ResizableTextAnnotation("Hello", on_geometry_changed=editor.canvas._on_item_geometry_changed)
    text_item.setPos(QPointF(10, 10))
    _register(editor, text_item, ToolType.TEXT, "Text 1")

    text_item.enter_edit_mode()
    editor.canvas.scene.setFocusItem(text_item)
    editor.canvas.keyPressEvent(
        QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_Backspace, Qt.KeyboardModifier.NoModifier)
    )
    assert text_item.toPlainText() == "Hell"
    assert text_item.scene() is editor.canvas.scene
    assert len(editor._annotations) == 1


def test_render_annotated_image_excludes_handles_and_restores_selection(editor: ImageEditorDialog) -> None:
    rect_item = ResizableRectAnnotation(QRectF(20, 20, 40, 40), on_geometry_changed=editor.canvas._on_item_geometry_changed)
    rect_item.setPen(QPen(QColor("#000000"), 2))
    _register(editor, rect_item, ToolType.RECTANGLE, "Rectangle 1")
    rect_item.setSelected(True)
    QApplication.processEvents()
    assert rect_item.isSelected()

    rendered = editor._render_annotated_image()
    assert not rendered.isNull()
    # Selection is preserved for continued editing after non-destructive render
    assert rect_item.isSelected()
    # Corner pixel should not carry blue handle stroke (#0078D7)
    corner_col = rendered.pixelColor(20, 20)
    assert corner_col != QColor("#0078D7")
