"""Tests for non-destructive Color & Tone adjustments, Before/After toggle, and panel layout."""
from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import QThreadPool
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication, QMessageBox

from atbcmder.ui.image_editor import ImageEditorDialog
from atbcmder.ui.image_editor_color import ColorAdjustments, apply_color_adjustments


def _make_sample_image(w: int = 80, h: int = 60, *, with_alpha: bool = False) -> QImage:
    fmt = QImage.Format.Format_ARGB32 if with_alpha else QImage.Format.Format_RGB32
    img = QImage(w, h, fmt)
    for y in range(h):
        for x in range(w):
            r = 140 if x < w // 2 else 80
            g = 110
            b = 90 if y < h // 2 else 150
            a = 180 if with_alpha else 255
            img.setPixelColor(x, y, QColor(r, g, b, a))
    return img


@pytest.fixture
def editor(qtbot, tmp_path: Path, monkeypatch) -> ImageEditorDialog:
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: QMessageBox.StandardButton.Discard)
    path = tmp_path / "tone.png"
    _make_sample_image(80, 60).save(str(path))

    dlg = ImageEditorDialog(str(path))
    qtbot.addWidget(dlg)
    QThreadPool.globalInstance().waitForDone(3000)
    QApplication.processEvents()
    assert not dlg.current_image.isNull()
    return dlg


def test_color_adjustment_engine_all_five_controls_and_alpha_stride() -> None:
    # Unaligned width (51px) + alpha channel verifies stride padding and alpha preservation
    img = _make_sample_image(51, 40, with_alpha=True)
    orig_px = img.pixelColor(10, 10)

    # Identity returns identical pixels
    same = apply_color_adjustments(img, ColorAdjustments())
    assert same.pixelColor(10, 10) == orig_px

    # Brightness increases luminance while preserving alpha
    bright = apply_color_adjustments(img, ColorAdjustments(brightness=40))
    assert bright.pixelColor(10, 10).red() > orig_px.red()
    assert bright.pixelColor(10, 10).alpha() == orig_px.alpha()

    # Contrast stretches values away from mid-gray (128)
    contrast = apply_color_adjustments(img, ColorAdjustments(contrast=60))
    assert contrast.pixelColor(10, 10).red() > orig_px.red()
    assert contrast.pixelColor(45, 10).red() < img.pixelColor(45, 10).red()

    # Saturation -100 produces grayscale (R == G == B)
    desat = apply_color_adjustments(img, ColorAdjustments(saturation=-100))
    c = desat.pixelColor(10, 10)
    assert abs(c.red() - c.green()) <= 1 and abs(c.green() - c.blue()) <= 1

    # Temperature warm boosts red and lowers blue; cool boosts blue and lowers red
    warm = apply_color_adjustments(img, ColorAdjustments(temperature=60))
    cool = apply_color_adjustments(img, ColorAdjustments(temperature=-60))
    assert warm.pixelColor(10, 10).red() > orig_px.red()
    assert warm.pixelColor(10, 10).blue() < orig_px.blue()
    assert cool.pixelColor(10, 10).blue() > orig_px.blue()
    assert cool.pixelColor(10, 10).red() < orig_px.red()

    # Sharpen accentuates edge contrast across vertical boundary (x=25)
    sharp = apply_color_adjustments(img, ColorAdjustments(sharpen=80))
    assert sharp.size() == img.size()
    assert sharp.pixelColor(24, 10).red() >= img.pixelColor(24, 10).red()
    assert sharp.pixelColor(24, 10).alpha() == orig_px.alpha()


def test_color_panel_non_destructive_preview_reset_apply_and_before_after(editor: ImageEditorDialog) -> None:
    editor.tools_stack.setCurrentWidget(editor.panel_color)
    orig_pixel = editor.current_image.pixelColor(10, 10)

    # Moving sliders previews live on canvas WITHOUT mutating current_image or marking dirty
    editor.panel_color.slider_brightness.setValue(50)
    QApplication.processEvents()
    assert not editor._is_modified()
    assert editor.current_image.pixelColor(10, 10) == orig_pixel
    preview_px = editor.canvas.pixmap_item.pixmap().toImage().pixelColor(10, 10)
    assert preview_px.red() > orig_pixel.red()

    # Before / After toggle shows unadjusted image when ON, live adjusted preview when OFF
    editor.panel_color.btn_before_after.setChecked(True)
    QApplication.processEvents()
    before_px = editor.canvas.pixmap_item.pixmap().toImage().pixelColor(10, 10)
    assert before_px == orig_pixel

    editor.panel_color.btn_before_after.setChecked(False)
    QApplication.processEvents()
    after_px = editor.canvas.pixmap_item.pixmap().toImage().pixelColor(10, 10)
    assert after_px.red() > orig_pixel.red()

    # Reset restores sliders and preview cleanly with zero dirty state
    editor.panel_color.btn_reset.click()
    QApplication.processEvents()
    assert editor.panel_color.current_adjustments().is_identity()
    assert not editor._is_modified()
    assert editor.canvas.pixmap_item.pixmap().toImage().pixelColor(10, 10) == orig_pixel

    # Apply commits a single undoable command to QUndoStack
    editor.panel_color.slider_brightness.setValue(45)
    editor.panel_color.slider_temperature.setValue(30)
    editor.panel_color.btn_apply.click()
    QApplication.processEvents()

    assert editor._is_modified()
    assert editor._undo_stack.count() == 1
    assert editor.panel_color.current_adjustments().is_identity()
    committed_px = editor.current_image.pixelColor(10, 10)
    assert committed_px.red() > orig_pixel.red()

    # Before/After with neutral sliders compares against originally opened image
    editor.panel_color.btn_before_after.setChecked(True)
    QApplication.processEvents()
    assert editor.canvas.pixmap_item.pixmap().toImage().pixelColor(10, 10) == orig_pixel
    editor.panel_color.btn_before_after.setChecked(False)
    QApplication.processEvents()
    assert editor.canvas.pixmap_item.pixmap().toImage().pixelColor(10, 10) == committed_px

    # Single Undo reverts cleanly
    editor._undo()
    assert editor.current_image.pixelColor(10, 10) == orig_pixel
    assert not editor._is_modified()


def test_color_panel_fits_within_right_panel_width(editor: ImageEditorDialog) -> None:
    editor.tools_stack.setCurrentWidget(editor.panel_color)
    editor.show()
    QApplication.processEvents()
    # Right panel is 340px with 64px icon strip => 276px inner width
    assert editor.panel_color.minimumSizeHint().width() <= 276
