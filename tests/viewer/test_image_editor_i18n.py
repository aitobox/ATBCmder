"""
Tests for Image Editor internationalization (i18n) and dynamic retranslation.
"""

import pytest
from PySide6.QtCore import QThreadPool
from PySide6.QtGui import QColor, QImage

from atbcmder.core.i18n import change_language, set_language
from atbcmder.ui.image_editor import ImageEditorDialog


@pytest.fixture(autouse=True)
def reset_locale_after_test():
    """Ensure locale is restored after tests run."""
    yield
    set_language("en")


def test_image_editor_zh_cn_translations(qtbot, tmp_path):
    """Verify all Image Editor widgets display correct Chinese translations."""
    set_language("zh_CN")

    img_path = tmp_path / "sample.png"
    img = QImage(120, 80, QImage.Format.Format_RGB32)
    img.fill(QColor("blue"))
    img.save(str(img_path))

    dialog = ImageEditorDialog(str(img_path))
    qtbot.addWidget(dialog)
    QThreadPool.globalInstance().waitForDone(1000)

    # Window title
    assert "图片编辑器" in dialog.windowTitle()

    # Panel Headers
    assert dialog._lbl_crop_title.text() == "裁剪与变换"
    assert dialog._lbl_heal_title.text() == "修图 / 修复"
    assert dialog._lbl_anno_title.text() == "标注与马赛克"
    assert dialog._lbl_wm_title.text() == "水印"

    # Crop & Transform tab
    assert dialog._lbl_aspect_ratio.text() == "宽高比:"
    assert dialog._combo_ratio.itemText(0) == "自由比例"
    assert dialog._combo_ratio.itemText(0) != "空闲"
    assert dialog._btn_start_crop.text() == "选择区域"
    assert dialog._btn_apply_crop.text() == "应用裁剪"

    assert dialog._resize_group.title() == "调整尺寸"
    assert dialog._radio_proportional.text() == "等比例"
    assert dialog._radio_custom_size.text() == "自定义尺寸"
    assert dialog._lbl_w.text() == "宽:"
    assert dialog._lbl_h.text() == "高:"
    assert dialog._lbl_scale.text() == "缩放:"
    assert dialog._btn_apply_resize.text() == "应用调整"

    assert dialog._btn_reset_rot.text() == "重置"
    assert dialog._btn_flip_h.text() == "水平翻转"
    assert dialog._btn_flip_v.text() == "垂直翻转"

    # Touch-up / Healing tab
    assert dialog._btn_contrast.text() == "对比度增强"
    assert dialog._btn_bw.text() == "黑白文档"
    assert dialog._btn_soft.text() == "柔和增强"
    assert dialog._btn_beautify.text() == "人像美化"
    assert dialog._btn_upscale.text() == "2倍超清放大"

    # Annotations & Mosaic tab
    assert dialog._btn_undo.text() == "撤销"
    assert dialog._btn_redo.text() == "重做"
    assert dialog._btn_rect.text() == "矩形"
    assert dialog._btn_arrow.text() == "箭头"
    assert dialog._btn_free.text() == "涂鸦"
    assert dialog._btn_mosaic.text() == "马赛克"
    assert dialog._btn_text.text() == "文字"
    assert dialog._lbl_color.text() == "颜色:"
    assert dialog._lbl_width.text() == "线宽:"
    assert dialog._btn_delete_anno.text() == "删除选中项"

    # Watermark tab
    assert dialog._btn_wm_clear.text() == "清除"
    assert dialog._btn_mode_add.text() == "添加水印"
    assert dialog._btn_mode_remove.text() == "去除水印"
    assert dialog._lbl_wm_presets.text() == "预设:"
    assert dialog._btn_pre_tiled.text() == "平铺防盗"
    assert dialog._btn_pre_stamp.text() == "机密印章"
    assert dialog._btn_pre_banner.text() == "审核横幅"
    assert dialog._btn_pre_single.text() == "单个水印"
    assert dialog._lbl_wm_type.text() == "类型:"
    assert dialog._combo_wm_type.itemText(0) == "文字水印"
    assert dialog._combo_wm_type.itemText(1) == "图片水印"
    assert dialog._lbl_wm_place.text() == "位置:"
    assert dialog._combo_wm_place.itemText(0) == "平铺"
    assert dialog._combo_wm_place.itemText(1) == "居中"
    assert dialog._combo_wm_place.itemText(2) == "右下角"
    assert dialog._combo_wm_place.itemText(3) == "左上角"
    assert dialog._combo_wm_place.itemText(4) == "自由拖拽"
    assert dialog._lbl_wm_removal.text() == "消除工具:"
    assert dialog._btn_brush_remove.text() == "画笔消除"
    assert dialog._btn_box_remove.text() == "智能框选"


def test_image_editor_dynamic_retranslation(qtbot, tmp_path):
    """Verify live retranslation when language changes dynamically."""
    set_language("zh_CN")

    img_path = tmp_path / "sample2.png"
    img = QImage(100, 100, QImage.Format.Format_RGB32)
    img.fill(QColor("green"))
    img.save(str(img_path))

    dialog = ImageEditorDialog(str(img_path))
    qtbot.addWidget(dialog)
    QThreadPool.globalInstance().waitForDone(1000)

    # Initially zh_CN
    assert dialog._lbl_crop_title.text() == "裁剪与变换"
    assert dialog._combo_ratio.itemText(0) == "自由比例"
    assert dialog._btn_apply_crop.text() == "应用裁剪"

    # Dynamically switch to English
    change_language("en")
    assert dialog._lbl_crop_title.text() == "Crop & Transform"
    assert dialog._combo_ratio.itemText(0) == "Freeform"
    assert dialog._btn_apply_crop.text() == "Apply Crop"
    assert dialog._btn_flip_h.text() == "Flip Horizontal"
    assert dialog._btn_flip_v.text() == "Flip Vertical"
    assert dialog._btn_undo.text() == "Undo"
    assert dialog._btn_wm_clear.text() == "Clear"

    # Dynamically switch back to zh_CN
    change_language("zh_CN")
    assert dialog._lbl_crop_title.text() == "裁剪与变换"
    assert dialog._combo_ratio.itemText(0) == "自由比例"
    assert dialog._btn_apply_crop.text() == "应用裁剪"
    assert dialog._btn_flip_h.text() == "水平翻转"
    assert dialog._btn_flip_v.text() == "垂直翻转"
    assert dialog._btn_undo.text() == "撤销"
    assert dialog._btn_wm_clear.text() == "清除"

    # Color & Tone panel + tool strip buttons retranslate live
    assert dialog.panel_color.lbl_title.text() == "色彩与影调"
    assert dialog.panel_color.btn_before_after.text() == "对比原图"
    assert dialog.panel_color.btn_export.text() == "导出…"
    assert dialog._btn_tool_color.toolTip() == "色彩与影调"
    assert dialog._btn_exif_info.toolTip() == "EXIF 与图像元数据"
    assert dialog._btn_export_dlg.toolTip() == "导出…"

    change_language("en")
    assert dialog.panel_color.lbl_title.text() == "Color & Tone"
    assert dialog.panel_color.btn_before_after.text() == "Before / After"
    assert dialog.panel_color.btn_export.text() == "Export…"


def test_export_and_exif_dialogs_retranslate_ui(qtbot, tmp_path):
    """Verify ImageExportDialog and ExifInspectorDialog support zh_CN and live retranslate_ui."""
    from atbcmder.ui.image_editor_export import ExifInspectorDialog, ImageExportDialog

    set_language("zh_CN")
    img_path = tmp_path / "i18n_export.png"
    img = QImage(64, 48, QImage.Format.Format_ARGB32)
    img.fill(QColor("purple"))
    img.save(str(img_path))

    export_dlg = ImageExportDialog(img, source_filepath=str(img_path))
    qtbot.addWidget(export_dlg)
    assert export_dlg.windowTitle() == "导出图片"
    assert export_dlg.chk_strip_metadata.text() == "清除 EXIF、GPS 与缩略图元数据"
    assert export_dlg.btn_export.text() == "导出…"

    exif_dlg = ExifInspectorDialog(str(img_path), image=img)
    qtbot.addWidget(exif_dlg)
    assert exif_dlg.windowTitle() == "EXIF 与图像元数据"

    set_language("en")
    export_dlg.retranslate_ui()
    exif_dlg.retranslate_ui()
    assert export_dlg.windowTitle() == "Export Image"
    assert export_dlg.chk_strip_metadata.text() == "Strip EXIF, GPS & thumbnail metadata"
    assert export_dlg.btn_export.text() == "Export…"
    assert exif_dlg.windowTitle() == "EXIF & Image Metadata"
