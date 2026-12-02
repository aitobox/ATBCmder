import pytest

def test_image_canvas_tools_and_image_loading(qtbot):
    from PySide6.QtGui import QColor, QImage
    from PySide6.QtWidgets import QGraphicsView

    from atbcmder.ui.image_editor import ImageCanvas, ImageEditorDialog, ToolType

    assert issubclass(ImageCanvas, QGraphicsView)
    assert hasattr(ImageEditorDialog, "_rotate_image")

    canvas = ImageCanvas()
    qtbot.addWidget(canvas)
    assert canvas.current_tool == ToolType.NONE
    assert canvas.pixmap_item is None

    canvas.set_tool(ToolType.CROP)
    assert canvas.current_tool == ToolType.CROP
    assert canvas.dragMode() == QGraphicsView.DragMode.NoDrag

    canvas.set_crop_mode(False)
    assert canvas.current_tool == ToolType.NONE
    assert canvas.dragMode() == QGraphicsView.DragMode.ScrollHandDrag

    img = QImage(40, 30, QImage.Format.Format_RGB32)
    img.fill(QColor("green"))
    canvas.set_image(img)
    assert canvas.pixmap_item is not None
    assert canvas.scene.sceneRect().width() == 40
    assert canvas.scene.sceneRect().height() == 30

def test_image_editor_instantiation(qtbot, tmp_path):
    from atbcmder.ui.image_editor import ImageEditorDialog
    from PySide6.QtGui import QImage, QColor
    from PySide6.QtCore import QThreadPool
    
    # Create a real image to prevent background error QMessageBox racing
    img_path = tmp_path / "test.png"
    img = QImage(50, 50, QImage.Format.Format_RGB32)
    img.fill(QColor("blue"))
    img.save(str(img_path))
    
    # Instantiate the dialog
    dialog = ImageEditorDialog(str(img_path))
    qtbot.addWidget(dialog)
    QThreadPool.globalInstance().waitForDone(1000)
    
    assert dialog.filepath == str(img_path)
    from atbcmder.core.i18n import tr
    assert dialog.windowTitle() == f"{tr('Image Editor')} - test.png"
    # Check that basic layout components exist
    assert dialog.canvas is not None
    assert dialog.tools_stack is not None

def test_image_editor_transformations(qtbot, tmp_path):
    from atbcmder.ui.image_editor import ImageEditorDialog
    from PySide6.QtGui import QImage, QColor
    
    # Create a real 100x50 image to test transformations
    img_path = tmp_path / "test.png"
    img = QImage(100, 50, QImage.Format.Format_RGB32)
    img.fill(QColor("red"))
    img.save(str(img_path))
    
    dialog = ImageEditorDialog(str(img_path))
    qtbot.addWidget(dialog)
    
    # Manually load image synchronously for the test
    # (Since async loader might not finish instantly in test context)
    dialog.current_image = img
    dialog.canvas.set_image(img)
    
    # Test Rotate 90
    dialog._rotate_image(90)
    assert dialog.current_image.width() == 50
    assert dialog.current_image.height() == 100
    
    # Test Flip
    dialog._flip_image(True, False)
    assert not dialog.current_image.isNull()

def test_image_editor_cv_filters(qtbot, tmp_path):
    from atbcmder.ui.image_editor import ImageEditorDialog
    from PySide6.QtGui import QImage, QColor

    img_path = tmp_path / "filter_test.png"
    img = QImage(120, 80, QImage.Format.Format_RGB32)
    img.fill(QColor("blue"))
    img.save(str(img_path))

    dialog = ImageEditorDialog(str(img_path))
    qtbot.addWidget(dialog)
    dialog.current_image = img
    dialog.canvas.set_image(img)

    filters = [
        "text_contrast_enhance",
        "text_bw_document",
        "soft_enhance",
        "portrait_beautify",
        "hd_upscale_lanczos",
    ]

    for f in filters:
        prev_w = dialog.current_image.width()
        prev_h = dialog.current_image.height()
        dialog._apply_cv_filter(f)
        assert not dialog.current_image.isNull()
        if f == "hd_upscale_lanczos":
            assert dialog.current_image.width() == prev_w * 2
            assert dialog.current_image.height() == prev_h * 2
        dialog._undo()

def test_image_editor_close_prompts(qtbot, tmp_path, monkeypatch):
    from atbcmder.ui.image_editor import ImageEditorDialog
    from PySide6.QtGui import QImage, QColor, QCloseEvent
    from PySide6.QtWidgets import QMessageBox

    img_path = tmp_path / "close_test.png"
    img = QImage(50, 50, QImage.Format.Format_RGB32)
    img.fill(QColor("green"))
    img.save(str(img_path))

    dialog = ImageEditorDialog(str(img_path))
    qtbot.addWidget(dialog)
    dialog.current_image = img
    dialog.canvas.set_image(img)

    # 1. Unmodified close -> accepts immediately
    evt = QCloseEvent()
    dialog.closeEvent(evt)
    assert evt.isAccepted()
    # Accepted close releases the pixel buffers; reload them to keep exercising the prompt.
    assert dialog.current_image.isNull()
    dialog.current_image = img
    dialog.canvas.set_image(img)

    # 2. Modified -> prompt shown. Mock user clicking Discard
    dialog._rotate_image(90)
    assert dialog._is_modified()

    monkeypatch.setattr(QMessageBox, "warning", lambda *args, **kwargs: QMessageBox.StandardButton.Discard)
    evt2 = QCloseEvent()
    dialog.closeEvent(evt2)
    assert evt2.isAccepted()
    dialog.current_image = img
    dialog.canvas.set_image(img)
    dialog._rotate_image(90)

    # 3. Modified -> mock user clicking Cancel -> ignored
    evt3 = QCloseEvent()
    monkeypatch.setattr(QMessageBox, "warning", lambda *args, **kwargs: QMessageBox.StandardButton.Cancel)
    dialog.closeEvent(evt3)
    assert not evt3.isAccepted()

def test_cv_tools_inpainting():
    from atbcmder.utils import cv_tools
    import numpy as np
    
    # 3-channel test
    mat = np.full((100, 100, 3), 200, dtype=np.uint8)
    mat[40:60, 40:60] = [0, 0, 255] # Red square
    mask = np.zeros((100, 100), dtype=np.uint8)
    mask[40:60, 40:60] = 255
    
    res = cv_tools.inpaint_mask(mat, mask)
    assert res.shape == (100, 100, 3)
    # The red channel should be reduced by inpainting from surrounding gray (200)
    assert res[50, 50, 2] < 240
    
    # 4-channel RGBA test
    mat_rgba = np.full((100, 100, 4), 200, dtype=np.uint8)
    mat_rgba[40:60, 40:60, :3] = [0, 0, 255]
    res_rgba = cv_tools.inpaint_mask(mat_rgba, mask)
    assert res_rgba.shape == (100, 100, 4)
    assert res_rgba[50, 50, 3] == 200 # Alpha preserved

    # Smart rect inpaint test
    res_smart = cv_tools.inpaint_smart_rect(mat, (35, 35, 30, 30))
    assert res_smart.shape == (100, 100, 3)

def test_watermark_graphics_item(qtbot):
    from atbcmder.ui.image_editor import WatermarkGraphicsItem, WatermarkPreset, WatermarkPlacement
    from PySide6.QtGui import QColor, QPixmap, QPainter, QImage
    from PySide6.QtCore import QRectF

    item = WatermarkGraphicsItem(QRectF(0, 0, 400, 300))
    assert item.boundingRect() == QRectF(0, 0, 400, 300)

    # Test presets
    item.set_preset(WatermarkPreset.TILED)
    assert item.preset == WatermarkPreset.TILED
    assert item.placement == WatermarkPlacement.TILED
    assert item.angle == 45.0

    item.set_preset(WatermarkPreset.STAMP)
    assert item.preset == WatermarkPreset.STAMP
    assert item.placement == WatermarkPlacement.CENTER
    assert item.angle == -12.0

    item.set_preset(WatermarkPreset.BANNER)
    assert item.preset == WatermarkPreset.BANNER

    item.set_preset(WatermarkPreset.SINGLE)
    assert item.preset == WatermarkPreset.SINGLE

    # Test properties
    item.set_text("TEST WATERMARK")
    assert item.text == "TEST WATERMARK"
    item.set_color(QColor("#ff0000"))
    assert item.color == QColor("#ff0000")
    item.set_opacity(0.8)
    assert item.opacity == 0.8
    item.set_font_size(30)
    assert item.font_size == 30
    item.set_angle(15.0)
    assert item.angle == 15.0

    # Test paint without crashing for each preset
    img = QImage(400, 300, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(0)
    painter = QPainter(img)
    for preset in (WatermarkPreset.TILED, WatermarkPreset.STAMP, WatermarkPreset.BANNER, WatermarkPreset.SINGLE):
        item.set_preset(preset)
        item.paint(painter, None)

    # Test image watermark
    pm = QPixmap(50, 50)
    pm.fill(QColor("blue"))
    item.set_pixmap(pm)
    item.paint(painter, None)
    painter.end()

def test_watermark_editor_integration(qtbot, tmp_path):
    from atbcmder.ui.image_editor import ImageEditorDialog
    from PySide6.QtGui import QImage, QColor

    img_path = tmp_path / "wm_test.png"
    img = QImage(200, 200, QImage.Format.Format_RGB32)
    img.fill(QColor("white"))
    img.save(str(img_path))

    dialog = ImageEditorDialog(str(img_path))
    qtbot.addWidget(dialog)
    dialog.current_image = img
    dialog.canvas.set_image(img)

    # Switch to watermark panel (tab 3)
    dialog.tools_stack.setCurrentIndex(3)
    assert dialog.panel_watermark is not None

    # Test watermark modification detection
    dialog._set_watermark_visible(True)
    assert dialog._is_modified()

    # Bake annotations
    dialog._bake_annotations()
    assert not dialog.canvas.watermark_item.isVisible()
    assert not dialog.current_image.isNull()

def test_status_bar_and_zoom(qtbot, tmp_path):
    from atbcmder.ui.image_editor import ImageEditorDialog
    from PySide6.QtGui import QImage, QColor
    from PySide6.QtWidgets import QApplication

    img_path = tmp_path / "zoom_test.png"
    img = QImage(300, 200, QImage.Format.Format_ARGB32)
    img.fill(QColor("blue"))
    img.save(str(img_path))

    dialog = ImageEditorDialog(str(img_path))
    qtbot.addWidget(dialog)
    dialog.current_image = img
    dialog.canvas.set_image(img)

    assert hasattr(dialog, 'status_bar')
    assert "300 × 200" in dialog.lbl_image_info.text()
    assert "RGBA" in dialog.lbl_image_info.text()

    # Test zoom helpers
    dialog.canvas.zoom_in()
    assert dialog.lbl_zoom.text() != ""
    dialog.canvas.zoom_out()
    dialog.canvas.zoom_actual_size()
    assert dialog.lbl_zoom.text() == "100%"
    dialog.canvas.zoom_fit_window()

    # Test clipboard copy
    dialog._copy_to_clipboard()
    cb_img = QApplication.clipboard().image()
    assert not cb_img.isNull()

def test_crop_aspect_ratio_and_fine_rotate(qtbot, tmp_path):
    from atbcmder.ui.image_editor import ImageEditorDialog
    from PySide6.QtGui import QImage, QColor

    img_path = tmp_path / "crop_rot_test.png"
    img = QImage(200, 200, QImage.Format.Format_RGB32)
    img.fill(QColor("red"))
    img.save(str(img_path))

    dialog = ImageEditorDialog(str(img_path))
    qtbot.addWidget(dialog)
    dialog.current_image = img
    dialog.canvas.set_image(img)

    # Test aspect ratio setting
    dialog.canvas.aspect_ratio = 16.0 / 9.0
    assert dialog.canvas.aspect_ratio == 16.0 / 9.0

    # Test fine rotate slider and reset
    dialog._slider_fine_rot.setValue(15)
    assert dialog._slider_fine_rot.value() == 15
    assert "15°" in dialog._lbl_fine_rot.text()
    assert dialog._is_modified()

    # Test fine rotate reset
    dialog._slider_fine_rot.setValue(0)
    assert dialog._slider_fine_rot.value() == 0
    assert "0°" in dialog._lbl_fine_rot.text()

def test_watermark_free_drag(qtbot):
    from atbcmder.ui.image_editor import WatermarkGraphicsItem, WatermarkPlacement
    from PySide6.QtCore import QRectF
    from PySide6.QtWidgets import QGraphicsItem

    item = WatermarkGraphicsItem(QRectF(0, 0, 300, 200))
    item.set_placement(WatermarkPlacement.FREE)
    assert item.placement == WatermarkPlacement.FREE
    assert bool(item.flags() & QGraphicsItem.GraphicsItemFlag.ItemIsMovable)

def test_image_resize_pixel_and_ratio_lock(qtbot, tmp_path):
    from atbcmder.ui.image_editor import ImageEditorDialog
    from PySide6.QtGui import QImage, QColor

    img_path = tmp_path / "resize_test.png"
    img = QImage(200, 100, QImage.Format.Format_RGB32)
    img.fill(QColor("blue"))
    img.save(str(img_path))

    dialog = ImageEditorDialog(str(img_path))
    qtbot.addWidget(dialog)
    dialog.current_image = img
    dialog.canvas.set_image(img)

    assert hasattr(dialog, '_spin_resize_w')
    assert hasattr(dialog, '_spin_resize_h')
    assert dialog._spin_resize_w.value() == 200
    assert dialog._spin_resize_h.value() == 100

    # Test aspect ratio locking: change width to 400, height should auto-change to 200
    dialog._spin_resize_w.setValue(400)
    assert dialog._spin_resize_h.value() == 200

    # Test apply resize
    dialog._apply_resize()
    assert dialog.current_image.width() == 400
    assert dialog.current_image.height() == 200
    assert dialog._is_modified()

    # Test undo
    dialog._undo()
    assert dialog.current_image.width() == 200
    assert dialog.current_image.height() == 100


@pytest.mark.parametrize("font_size", [14, 28])
def test_status_bar_buttons_no_overflow(qtbot, tmp_path, font_size):
    from atbcmder.ui.image_editor import ImageEditorDialog
    from PySide6.QtGui import QImage, QColor
    from PySide6.QtWidgets import QApplication
    from atbcmder.core.theme_styles import build_stylish_qss
    from atbcmder.core.theme_tokens import AppearanceState, resolve_tokens

    img_path = tmp_path / "sb_test.png"
    img = QImage(100, 100, QImage.Format.Format_RGB32)
    img.fill(QColor("white"))
    img.save(str(img_path))

    app = QApplication.instance()
    for dark in (False, True):
        qss = build_stylish_qss(resolve_tokens(AppearanceState(dark=dark)), font_size=font_size)
        app.setStyleSheet(qss)
        dialog = ImageEditorDialog(str(img_path))
        qtbot.addWidget(dialog)
        dialog.show()
        qtbot.waitExposed(dialog)

        bar = dialog.status_bar
        assert bar.height() >= 30
        for btn in (dialog._btn_zoom_out, dialog._btn_zoom_in, dialog._btn_zoom_1_1, dialog._btn_zoom_fit):
            g = btn.geometry()
            assert g.top() >= 0, f"Button top {g.top()} < 0"
            assert g.bottom() < bar.height(), f"Button bottom {g.bottom()} >= bar height {bar.height()}"
            assert btn.height() >= 28
        dialog.close()
    from PySide6.QtCore import QThreadPool
    QThreadPool.globalInstance().waitForDone(1000)


def test_cv_tools_unaligned_stride(qtbot, tmp_path):
    """Verify that images with non-4-byte-aligned widths (e.g. 51px, 137px)

    do not raise ValueError due to Qt scanline stride padding in qimage_to_cv,
    cv_to_qimage, and watermark inpainting.
    """
    from atbcmder.utils import cv_tools
    from atbcmder.ui.image_editor import ImageEditorDialog
    from PySide6.QtGui import QImage, QColor, QPainterPath
    from PySide6.QtWidgets import QGraphicsPathItem

    # 1. Direct stride test on unaligned dimensions
    for width in (51, 53, 137):
        img_rgb = QImage(width, 40, QImage.Format.Format_RGB32)
        img_rgb.fill(QColor("purple"))
        arr = cv_tools.qimage_to_cv(img_rgb)
        assert arr.shape == (40, width, 3)

        back = cv_tools.cv_to_qimage(arr)
        assert back.width() == width
        assert back.height() == 40

        # With alpha
        img_rgba = QImage(width, 40, QImage.Format.Format_ARGB32)
        img_rgba.fill(QColor(10, 20, 30, 128))
        arr_a = cv_tools.qimage_to_cv(img_rgba)
        assert arr_a.shape == (40, width, 4)

    # 2. Test inpainting and filters on unaligned ImageEditorDialog
    img_path = tmp_path / "unaligned_test.png"
    img_unaligned = QImage(51, 50, QImage.Format.Format_RGB32)
    img_unaligned.fill(QColor("blue"))
    img_unaligned.save(str(img_path))

    dialog = ImageEditorDialog(str(img_path))
    qtbot.addWidget(dialog)
    dialog.current_image = img_unaligned
    dialog.canvas.set_image(img_unaligned)

    # Test all filters on 51px image
    for f in ["text_contrast_enhance", "text_bw_document", "soft_enhance", "portrait_beautify", "hd_upscale_lanczos"]:
        dialog._apply_cv_filter(f)
        assert not dialog.current_image.isNull()
        dialog._undo()

    # Test brush inpaint on 51px image
    path = QPainterPath()
    path.addRect(10, 10, 20, 20)
    item = QGraphicsPathItem(path)
    dialog._apply_brush_inpaint(item)
    assert not dialog.current_image.isNull()
    dialog.close()


@pytest.mark.parametrize("lang", ["en", "zh_CN", "de", "fr", "ru", "bg"])
def test_image_editor_right_panel_fits_viewport_all_tabs(qtbot, tmp_path, lang):
    """All 5 stacked tool panels and their visible children stay within tools_scroll with zero clipping."""
    from PySide6.QtGui import QColor, QImage
    from PySide6.QtWidgets import QApplication, QWidget
    from atbcmder.core.i18n import current_language, set_language
    from atbcmder.ui.image_editor import ImageEditorDialog

    img_path = tmp_path / f"panel_bounds_{lang}.png"
    img = QImage(100, 80, QImage.Format.Format_RGB32)
    img.fill(QColor("navy"))
    assert img.save(str(img_path))

    prev_lang = current_language()
    try:
        set_language(lang)
        dialog = ImageEditorDialog(str(img_path))
        qtbot.addWidget(dialog)
        # Use a short height so vertical scrollbars appear and narrow the viewport.
        dialog.resize(800, 480)
        dialog.show()
        QApplication.processEvents()

        scroll = dialog._tools_scroll
        for idx in range(dialog.tools_stack.count()):
            dialog.tools_stack.setCurrentIndex(idx)
            QApplication.processEvents()
            page = dialog.tools_stack.widget(idx)
            vp_w = scroll.viewport().width()
            assert page.minimumSizeHint().width() <= vp_w, (
                f"[{lang}] tab {idx} minHintW={page.minimumSizeHint().width()} > vp_w={vp_w}"
            )
            assert page.width() <= vp_w, f"[{lang}] tab {idx} width={page.width()} > vp_w={vp_w}"
            for child in page.findChildren(QWidget):
                if child.isVisible():
                    right_x = child.mapTo(page, child.rect().topRight()).x() + 1
                    assert right_x <= vp_w, (
                        f"[{lang}] tab {idx} child {type(child).__name__} right={right_x} > vp_w={vp_w}"
                    )

        # Annotation Font combo and Size spinbox live on separate rows.
        dialog.tools_stack.setCurrentIndex(2)
        QApplication.processEvents()
        assert dialog._font_size_spin.geometry().top() > dialog._font_combo.geometry().top()
        dialog.close()
    finally:
        set_language(prev_lang)


def test_restore_window_geometry_and_editor_clamped_to_screen(qtbot, tmp_path, monkeypatch):
    """restore_window_geometry() and initial ImageEditorDialog clamp cleanly inside availableGeometry()."""
    from types import SimpleNamespace
    from PySide6.QtCore import QRect
    from PySide6.QtGui import QColor, QImage
    from PySide6.QtWidgets import QApplication, QMainWindow
    from atbcmder.ui import window_geometry as wg
    from atbcmder.ui.image_editor import ImageEditorDialog

    avail = QRect(0, 25, 760, 540)
    fake_screen = SimpleNamespace(availableGeometry=lambda: QRect(avail))
    monkeypatch.setattr(wg, "_target_screen_for_window", lambda _win: fake_screen)

    # 1. Save an oversized & off-screen geometry, then restore onto the smaller screen.
    section = "test_clamp_geom"
    src = QMainWindow()
    qtbot.addWidget(src)
    src.setGeometry(2400, 1800, 1600, 1200)
    wg.save_window_geometry(src, section)

    dst = QMainWindow()
    qtbot.addWidget(dst)
    assert wg.restore_window_geometry(dst, section) is True
    g = dst.geometry()
    assert g.width() <= avail.width()
    assert g.height() <= avail.height()
    assert g.left() >= avail.left()
    assert g.top() >= avail.top()
    assert g.right() <= avail.right()
    assert g.bottom() <= avail.bottom()

    # 2. Negative off-screen coordinates are also brought back inside availableGeometry().
    src.setGeometry(-600, -300, 500, 400)
    wg.save_window_geometry(src, section)
    dst2 = QMainWindow()
    qtbot.addWidget(dst2)
    assert wg.restore_window_geometry(dst2, section) is True
    g2 = dst2.geometry()
    assert g2.left() >= avail.left()
    assert g2.top() >= avail.top()
    assert g2.right() <= avail.right()
    assert g2.bottom() <= avail.bottom()

    # 3. Initial ImageEditorDialog with no saved geometry clamps to small screen so right_panel stays visible.
    from atbcmder.core.config import Config

    Config().set("image_editor", wg.GEOMETRY_KEY, "")
    img_path = tmp_path / "small_screen.png"
    img = QImage(60, 60, QImage.Format.Format_RGB32)
    img.fill(QColor("teal"))
    assert img.save(str(img_path))

    editor = ImageEditorDialog(str(img_path))
    qtbot.addWidget(editor)
    editor.show()
    QApplication.processEvents()
    eg = editor.geometry()
    assert eg.width() <= avail.width()
    assert eg.height() <= avail.height()
    assert eg.left() >= avail.left()
    assert eg.top() >= avail.top()
    assert eg.right() <= avail.right()
    assert eg.bottom() <= avail.bottom()
    assert editor._right_panel.geometry().right() < editor.width()
    assert editor.icon_strip.mapTo(editor, editor.icon_strip.rect().topRight()).x() < editor.width()
    editor.close()








