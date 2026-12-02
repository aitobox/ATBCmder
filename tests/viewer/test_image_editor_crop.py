"""Tests for the interactive dimmed CropOverlayItem (handles, aspect ratio, readout, Enter/Esc)."""
from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import QPointF, QRectF, QThreadPool, Qt
from PySide6.QtGui import QColor, QImage, QKeyEvent, QPainter
from PySide6.QtWidgets import QApplication, QMessageBox

from atbcmder.ui.image_editor import ImageEditorDialog, ToolType
from atbcmder.ui.image_editor_crop import CropOverlayItem


@pytest.fixture
def editor(qtbot, tmp_path: Path, monkeypatch) -> ImageEditorDialog:
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: QMessageBox.StandardButton.Discard)
    path = tmp_path / "crop.png"
    img = QImage(400, 300, QImage.Format.Format_RGB32)
    img.fill(QColor("teal"))
    img.save(str(path))

    dlg = ImageEditorDialog(str(path))
    qtbot.addWidget(dlg)
    QThreadPool.globalInstance().waitForDone(3000)
    QApplication.processEvents()
    assert not dlg.current_image.isNull()
    return dlg


def test_crop_overlay_handles_move_clamping_aspect_ratio_and_paint() -> None:
    bounds = QRectF(0, 0, 400, 300)
    overlay = CropOverlayItem(bounds, QRectF(50, 50, 200, 150))

    assert overlay.dimension_text() == "200 × 150 px"
    assert set(overlay.handle_positions().keys()) == {"tl", "t", "tr", "r", "br", "b", "bl", "l"}

    # Hit testing detects corners, edges, interior, and outside
    assert overlay.hit_test(QPointF(50, 50)) == "tl"
    assert overlay.hit_test(QPointF(250, 200)) == "br"
    assert overlay.hit_test(QPointF(150, 50)) == "t"
    assert overlay.hit_test(QPointF(150, 125)) == "move"
    assert overlay.hit_test(QPointF(5, 5)) is None

    # Dragging bottom-right handle beyond bounds clamps to image right/bottom
    overlay.begin_drag("br", QPointF(250, 200))
    overlay.update_drag(QPointF(520, 410))
    overlay.end_drag()
    assert overlay.rect().right() == pytest.approx(400.0)
    assert overlay.rect().bottom() == pytest.approx(300.0)
    assert overlay.dimension_text() == "350 × 250 px"

    # Moving interior beyond bounds clamps cleanly without shrinking
    overlay.setRect(QRectF(100, 100, 100, 80))
    overlay.begin_drag("move", QPointF(150, 140))
    overlay.update_drag(QPointF(-200, -200))
    overlay.end_drag()
    assert overlay.rect() == QRectF(0, 0, 100, 80)

    # Aspect ratio clamping (16:9) during corner drag
    overlay.set_aspect_ratio(16.0 / 9.0)
    r = overlay.rect()
    assert (r.width() / r.height()) == pytest.approx(16.0 / 9.0, rel=1e-2)
    assert bounds.contains(r)

    overlay.begin_drag("br", r.bottomRight())
    overlay.update_drag(QPointF(320, 290))
    overlay.end_drag()
    r2 = overlay.rect()
    assert (r2.width() / r2.height()) == pytest.approx(16.0 / 9.0, rel=1e-2)
    assert bounds.contains(r2)

    # Paint smoke test (dimmed mask, rule-of-thirds grid, 8 handles, dimension badge)
    surf = QImage(420, 320, QImage.Format.Format_ARGB32)
    surf.fill(Qt.GlobalColor.transparent)
    painter = QPainter(surf)
    overlay.paint(painter, None)
    painter.end()


def test_crop_overlay_enter_commits_and_esc_cancels(editor: ImageEditorDialog) -> None:
    # Activating Select Area creates an interactive CropOverlayItem
    editor._btn_start_crop.setChecked(True)
    QApplication.processEvents()
    assert editor.canvas.current_tool == ToolType.CROP
    assert isinstance(editor.canvas.current_item, CropOverlayItem)

    # Esc cancels and clears the crop overlay
    editor.canvas.keyPressEvent(
        QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier)
    )
    assert editor.canvas.current_item is None
    assert editor.canvas.current_tool == ToolType.NONE
    assert not editor._btn_start_crop.isChecked()
    assert (editor.current_image.width(), editor.current_image.height()) == (400, 300)

    # Re-enable, adjust crop rect, and press Return/Enter to commit (undoable)
    editor._btn_start_crop.setChecked(True)
    overlay = editor.canvas.current_item
    assert isinstance(overlay, CropOverlayItem)
    overlay.setRect(QRectF(40, 30, 160, 120))
    assert overlay.dimension_text() == "160 × 120 px"

    editor.canvas.keyPressEvent(
        QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_Return, Qt.KeyboardModifier.NoModifier)
    )
    assert (editor.current_image.width(), editor.current_image.height()) == (160, 120)
    assert editor.canvas.current_item is None
    assert editor._is_modified()

    editor._undo()
    assert (editor.current_image.width(), editor.current_image.height()) == (400, 300)
