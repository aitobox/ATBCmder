"""The F3 image viewer keeps the user's zoom across files until the viewer closes."""
from __future__ import annotations

from pathlib import Path

import pytest
from PIL import Image
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot

from atbcmder.ui.universal_viewer.dialog import UniversalViewerDialog
from atbcmder.ui.universal_viewer.image_panel import ImagePanel
from atbcmder.ui.universal_viewer.text_panel import TextPanel


def _png(path: Path, size: tuple[int, int]) -> str:
    Image.new("RGB", size, (200, 40, 20)).save(path, format="PNG")
    return str(path)


@pytest.fixture
def panel(qtbot: QtBot, monkeypatch: pytest.MonkeyPatch) -> ImagePanel:
    p = ImagePanel()
    qtbot.addWidget(p)
    p.resize(600, 400)
    p.show()
    QApplication.processEvents()
    monkeypatch.setattr(p.view, "devicePixelRatioF", lambda: 1.0)
    yield p
    p.cleanup()


def test_images_open_at_default_zoom_without_user_choice(panel: ImagePanel, tmp_path: Path) -> None:
    panel.load(_png(tmp_path / "small.png", (80, 60)))
    assert panel.view.current_zoom() == pytest.approx(1.0)
    panel.load(_png(tmp_path / "large.png", (2400, 1600)))
    assert panel.view.is_fit_mode() is True
    assert panel.view.current_zoom() < 1.0


def test_manual_zoom_carries_to_next_image(panel: ImagePanel, tmp_path: Path) -> None:
    panel.load(_png(tmp_path / "a.png", (80, 60)))
    panel.zoom_in()
    panel.zoom_in()
    chosen = panel.view.current_zoom()
    assert chosen == pytest.approx(1.15 * 1.15)

    panel.load(_png(tmp_path / "b.png", (2400, 1600)))
    assert panel.view.is_fit_mode() is False
    assert panel.view.current_zoom() == pytest.approx(chosen)

    panel.load(_png(tmp_path / "c.png", (40, 30)))
    assert panel.view.current_zoom() == pytest.approx(chosen)


def test_set_zoom_and_one_to_one_button_carry_over(panel: ImagePanel, tmp_path: Path) -> None:
    panel.load(_png(tmp_path / "a.png", (2400, 1600)))
    panel.view.set_zoom(2.5)
    panel.load(_png(tmp_path / "b.png", (80, 60)))
    assert panel.view.current_zoom() == pytest.approx(2.5)

    panel.btn_1to1.click()
    panel.load(_png(tmp_path / "c.png", (2400, 1600)))
    assert panel.view.is_fit_mode() is False
    assert panel.view.current_zoom() == pytest.approx(1.0)


def test_fit_button_keeps_fitting_small_images(panel: ImagePanel, tmp_path: Path) -> None:
    panel.load(_png(tmp_path / "a.png", (80, 60)))
    panel.btn_fit.click()
    panel.load(_png(tmp_path / "b.png", (60, 40)))
    assert panel.view.is_fit_mode() is True
    assert panel.view.current_zoom() > 1.0


def test_rotation_does_not_carry_over(panel: ImagePanel, tmp_path: Path) -> None:
    panel.load(_png(tmp_path / "a.png", (80, 60)))
    panel.view.set_zoom(2.0)
    panel.view.rotate_image(90)
    panel.load(_png(tmp_path / "b.png", (80, 60)))
    assert panel.view._rotation_angle == pytest.approx(0.0)
    assert panel.view.current_zoom() == pytest.approx(2.0)


def test_reset_zoom_and_cleanup_forget_the_choice(panel: ImagePanel, tmp_path: Path) -> None:
    small = _png(tmp_path / "small.png", (80, 60))
    panel.load(small)
    panel.view.set_zoom(3.0)
    panel.reset_zoom()
    panel.load(small)
    assert panel.view.current_zoom() == pytest.approx(1.0)

    panel.view.set_zoom(3.0)
    panel.cleanup()
    panel.load(small)
    assert panel.view.current_zoom() == pytest.approx(1.0)


def test_zoom_kept_across_multipage_pages_and_svg(panel: ImagePanel, tmp_path: Path) -> None:
    tiff = tmp_path / "pages.tiff"
    Image.new("RGB", (40, 30), "red").save(tiff, format="TIFF", save_all=True,
                                          append_images=[Image.new("RGB", (50, 30), "blue")])
    panel.load(str(tiff))
    panel.view.set_zoom(4.0)
    panel.next_page()
    QApplication.processEvents()
    assert panel._page_index == 1
    assert panel.view.current_zoom() == pytest.approx(4.0)

    svg = tmp_path / "shape.svg"
    svg.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="120" height="80">'
                   '<rect width="120" height="80" fill="#1080F0"/></svg>', encoding="utf-8")
    panel.load(str(svg))
    assert panel.view.current_zoom() == pytest.approx(4.0)


def test_dialog_keeps_zoom_through_other_file_types(qtbot: QtBot, tmp_path: Path) -> None:
    a = _png(tmp_path / "a.png", (80, 60))
    note = tmp_path / "b.txt"
    note.write_text("hello\n", encoding="utf-8")
    c = _png(tmp_path / "c.png", (80, 60))

    dlg = UniversalViewerDialog(a, file_list=[a, str(note), c])
    qtbot.addWidget(dlg)
    dlg.show()  # the first file loads on show
    QApplication.processEvents()
    try:
        image = dlg.stack.currentWidget()
        assert isinstance(image, ImagePanel)
        assert image.view.has_image()
        image.view.set_zoom(2.5)

        dlg.navigate_next_file()
        assert isinstance(dlg.stack.currentWidget(), TextPanel)
        dlg.navigate_next_file()
        image = dlg.stack.currentWidget()
        assert isinstance(image, ImagePanel)
        assert image.view.current_zoom() == pytest.approx(2.5)
    finally:
        dlg.close()
        QApplication.processEvents()


def test_new_viewer_starts_at_default_zoom(qtbot: QtBot, tmp_path: Path) -> None:
    a = _png(tmp_path / "a.png", (80, 60))
    first = UniversalViewerDialog(a)
    qtbot.addWidget(first)
    first.show()
    QApplication.processEvents()
    assert first.stack.currentWidget().view.has_image()
    first.stack.currentWidget().view.set_zoom(2.5)
    first.close()
    QApplication.processEvents()

    second = UniversalViewerDialog(a)
    qtbot.addWidget(second)
    second.show()
    QApplication.processEvents()
    try:
        assert second.stack.currentWidget().view.has_image()
        assert second.stack.currentWidget().view.current_zoom() != pytest.approx(2.5)
    finally:
        second.close()
        QApplication.processEvents()
