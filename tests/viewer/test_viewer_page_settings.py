"""Tests for ViewerPage options saving and their runtime application in UniversalViewer / ImageViewer."""
from __future__ import annotations

import os
from PySide6.QtCore import Qt, QPointF
from PySide6.QtGui import QFont, QPixmap, QColor, QMouseEvent
from PySide6.QtWidgets import QApplication, QPlainTextEdit

from atbcmder.core.config import Config
from atbcmder.ui.options.page_viewer import ViewerPage
from atbcmder.ui.universal_viewer.code_viewer import CodeViewerWidget
from atbcmder.ui.universal_viewer.image_panel import InteractiveImageView, ImagePanel
from atbcmder.ui.universal_viewer.dialog import UniversalViewerDialog
from atbcmder.ui.image_viewer import ImageViewerDialog


def test_viewer_page_save_and_load(qtbot):
    """Test that ViewerPage saves all 13 viewer settings to Config and loads them back."""
    cfg = Config()
    page = ViewerPage()
    qtbot.addWidget(page)

    # Modify settings in the page
    page._font_combo.setCurrentFont(QFont("Courier"))
    page._font_size_spin.setValue(18)
    page._wrap_check.setChecked(True)
    page._tab_spin.setValue(4)
    page._maxwidth_spin.setValue(800)
    page._margin_spin.setValue(12)
    page._caret_check.setChecked(True)
    page._autocopy_check.setChecked(False)

    page._stretch_check.setChecked(True)
    page._stretch_large_check.setChecked(False)
    page._exif_check.setChecked(False)
    page._transparency_check.setChecked(True)
    page._center_check.setChecked(False)

    page.save_settings()

    assert cfg.get("viewer", "font_name") == page._font_combo.currentFont().family()
    assert cfg.get("viewer", "font_size") == 18
    assert cfg.get("viewer", "wrap_text") is True
    assert cfg.get("viewer", "tab_size") == 4
    assert cfg.get("viewer", "max_text_width") == 800
    assert cfg.get("viewer", "left_margin") == 12
    assert cfg.get("viewer", "show_caret") is True
    assert cfg.get("viewer", "auto_copy") is False

    assert cfg.get("viewer", "image_stretch") is True
    assert cfg.get("viewer", "image_stretch_only_large") is False
    assert cfg.get("viewer", "image_exif_rotate") is False
    assert cfg.get("viewer", "image_show_transparency") is True
    assert cfg.get("viewer", "image_center") is False

    # Test load_settings
    page._font_size_spin.setValue(10)
    page.load_settings()
    assert page._font_size_spin.value() == 18
    assert page._wrap_check.isChecked() is True
    assert page._tab_spin.value() == 4
    assert page._maxwidth_spin.value() == 800
    assert page._margin_spin.value() == 12
    assert page._caret_check.isChecked() is True
    assert page._autocopy_check.isChecked() is False
    assert page._stretch_check.isChecked() is True
    assert page._stretch_large_check.isChecked() is False
    assert page._exif_check.isChecked() is False
    assert page._transparency_check.isChecked() is True
    assert page._center_check.isChecked() is False


def test_code_viewer_applies_settings(qtbot):
    """Test that CodeViewerWidget applies font, wrap, tab size, left margin, caret and max text width."""
    cfg = Config()
    cfg.set("viewer", "font_name", "Courier")
    cfg.set("viewer", "font_size", 20)
    cfg.set("viewer", "wrap_text", True)
    cfg.set("viewer", "tab_size", 6)
    cfg.set("viewer", "left_margin", 16)
    cfg.set("viewer", "show_caret", True)
    cfg.set("viewer", "auto_copy", True)
    cfg.set("viewer", "max_text_width", 500)

    widget = CodeViewerWidget()
    widget.apply_viewer_settings(cfg)
    qtbot.addWidget(widget)

    assert widget.font().pointSize() == 20
    assert widget.lineWrapMode() == QPlainTextEdit.LineWrapMode.WidgetWidth
    assert widget.is_word_wrap_enabled is True
    assert widget.document().documentMargin() == 16
    assert widget.cursorWidth() == 1
    assert widget._max_text_width == 500
    assert widget._auto_copy is True

    # Test wrap_text=False and show_caret=False
    cfg.set("viewer", "wrap_text", False)
    cfg.set("viewer", "show_caret", False)
    widget.apply_viewer_settings(cfg)

    assert widget.lineWrapMode() == QPlainTextEdit.LineWrapMode.NoWrap
    assert widget.is_word_wrap_enabled is False
    assert widget.cursorWidth() == 0


def test_code_viewer_auto_copy(qtbot):
    """Test that selecting text in CodeViewerWidget copies to clipboard when auto_copy is True."""
    cfg = Config()
    cfg.set("viewer", "auto_copy", True)

    widget = CodeViewerWidget()
    widget.apply_viewer_settings(cfg)
    qtbot.addWidget(widget)
    widget.setPlainText("Hello World Selection")

    cursor = widget.textCursor()
    cursor.select(cursor.SelectionType.WordUnderCursor)
    widget.setTextCursor(cursor)

    # Simulate mouse release
    event = QMouseEvent(
        QMouseEvent.Type.MouseButtonRelease,
        QPointF(10, 10),
        QPointF(10, 10),
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    widget.mouseReleaseEvent(event)

    cb = QApplication.clipboard()
    if cb is not None:
        assert "Hello" in cb.text()


def test_image_view_applies_settings(qtbot):
    """Test InteractiveImageView applying stretch, center, and transparency options."""
    cfg = Config()
    cfg.set("viewer", "image_stretch", True)
    cfg.set("viewer", "image_center", True)
    cfg.set("viewer", "image_show_transparency", True)

    view = InteractiveImageView()
    qtbot.addWidget(view)

    assert view._image_stretch is True
    assert view.alignment() == Qt.AlignmentFlag.AlignCenter

    # Verify background brush is set for transparency (checkerboard)
    assert view.backgroundBrush() != Qt.GlobalColor.black

    # Switch transparency off and center off
    cfg.set("viewer", "image_show_transparency", False)
    cfg.set("viewer", "image_center", False)
    view.apply_viewer_settings(cfg)

    assert view.alignment() == (Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
    assert view.backgroundBrush() == Qt.GlobalColor.black


def test_image_viewer_dialog_applies_settings(qtbot, tmp_path):
    """Test ImageViewerDialog loads config options for stretch, center, transparency."""
    cfg = Config()
    cfg.set("viewer", "image_stretch", False)
    cfg.set("viewer", "image_stretch_only_large", True)
    cfg.set("viewer", "image_center", True)
    cfg.set("viewer", "image_show_transparency", True)

    img_file = tmp_path / "test.png"
    pixmap = QPixmap(100, 100)
    pixmap.fill(QColor(255, 0, 0))
    pixmap.save(str(img_file), "PNG")

    dlg = ImageViewerDialog(str(img_file))
    qtbot.addWidget(dlg)

    assert dlg._image_stretch is False
    assert dlg._image_stretch_only_large is True
    assert dlg._image_center is True
    assert dlg._image_show_transparency is True
    assert dlg.image_label.alignment() == Qt.AlignmentFlag.AlignCenter


def test_universal_viewer_dialog_wrap_action_sync(qtbot, tmp_path):
    """Test UniversalViewerDialog wrap action reflects config and syncs with panel."""
    cfg = Config()
    cfg.set("viewer", "wrap_text", True)

    test_file = tmp_path / "sample.txt"
    test_file.write_text("Long sample text line for testing word wrap synchronization in universal viewer")

    dlg = UniversalViewerDialog(str(test_file))
    qtbot.addWidget(dlg)

    # Initial state should be checked because wrap_text was True
    assert dlg._action_wrap.isChecked() is True

    # Toggling action toggles wrap on text panel
    dlg._action_wrap.trigger()
    assert dlg._action_wrap.isChecked() is False

    dlg.close()
