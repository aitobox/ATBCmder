"""Large images open as a screen-sized preview and load in full only when that is visible."""
from __future__ import annotations

from pathlib import Path

import pytest
from PIL import Image
from PySide6.QtCore import QEvent, QPointF, QSize, Qt, QThreadPool
from PySide6.QtGui import QImageReader, QMouseEvent
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot

from atbcmder.ui.universal_viewer import image_decoder
from atbcmder.ui.universal_viewer.image_decoder import decode_image_page, preview_size
from atbcmder.ui.universal_viewer.image_panel import ImagePanel

SIZE = (1200, 900)


@pytest.fixture(autouse=True)
def low_preview_threshold(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(image_decoder, "PREVIEW_MIN_PIXELS", 100_000)


@pytest.fixture
def photo(tmp_path: Path) -> str:
    path = tmp_path / "photo.jpg"
    Image.effect_noise(SIZE, 80).convert("RGB").save(path, quality=90)
    return str(path)


@pytest.fixture
def panel(qtbot: QtBot, monkeypatch: pytest.MonkeyPatch) -> ImagePanel:
    p = ImagePanel()
    qtbot.addWidget(p)
    p.resize(300, 260)
    p.show()
    QApplication.processEvents()
    monkeypatch.setattr(p.view, "devicePixelRatioF", lambda: 1.0)
    real_bounds = p._preview_bounds
    monkeypatch.setattr(p, "_preview_bounds", lambda: QSize(400, 300) if real_bounds() else None)
    yield p
    p.cleanup()
    QThreadPool.globalInstance().waitForDone(2000)


def _load(qtbot: QtBot, panel: ImagePanel, path: str) -> None:
    panel.load(path)
    qtbot.waitUntil(lambda: panel.is_loaded, timeout=5000)


def _wait_full(qtbot: QtBot, panel: ImagePanel) -> None:
    qtbot.waitUntil(lambda: not panel.view.is_preview(), timeout=5000)


def _full(path: str) -> object:
    reader = QImageReader(path)
    reader.setAutoTransform(True)
    return reader.read()


def test_preview_size_fills_bounds_in_both_orientations() -> None:
    assert preview_size(QSize(8000, 6000), QSize(2336, 1460)) == QSize(1947, 1460)
    assert preview_size(QSize(6000, 8000), QSize(2336, 1460)) == QSize(1460, 1947)
    assert preview_size(QSize(8000, 6000), QSize(7000, 5000)) is None  # saves too little
    assert preview_size(QSize(200, 100), QSize(20, 10)) is None  # below the threshold
    assert preview_size(QSize(), QSize(20, 10)) is None


def test_fitted_photo_uses_a_preview_but_reports_the_real_size(
    qtbot: QtBot, panel: ImagePanel, photo: str,
) -> None:
    _load(qtbot, panel, photo)
    assert panel.view.is_preview()
    assert panel.view.source_image().width() <= 400
    assert panel.view.image_size() == QSize(*SIZE)
    assert panel.metadata["Size"] == "1200 x 900"
    assert "1200 × 900 px" in panel.info_lbl.text()
    fitted = min(panel.view.viewport().width() / 1200, panel.view.viewport().height() / 900)
    assert panel.view.current_zoom() == pytest.approx(fitted)
    panel.view.rotate_image(90)
    panel.view.flip_image(True, False)
    assert not panel._full_requested


def test_zoom_to_original_size_shows_the_exact_pixels_in_place(
    qtbot: QtBot, panel: ImagePanel, photo: str,
) -> None:
    _load(qtbot, panel, photo)
    panel.view.rotate_image(90)
    panel.view.user_zoom_1_to_1()
    before = panel.view.mapToScene(panel.view.viewport().rect().center())
    assert panel.view.is_preview()  # still visible while the full image decodes
    _wait_full(qtbot, panel)
    assert panel.view.source_image() == _full(photo)
    assert panel.view._pixmap_item.sceneBoundingRect().size().toSize() == QSize(*SIZE)
    assert panel.view.mapToScene(panel.view.viewport().rect().center()) == before
    assert panel.view.current_zoom() == pytest.approx(1.0)
    assert panel.view._rotation_angle == 90


def test_colours_are_never_sampled_from_the_preview(qtbot: QtBot, panel: ImagePanel, photo: str) -> None:
    _load(qtbot, panel, photo)
    pos = QPointF(panel.view.viewport().rect().center())
    assert panel.view._sample_pixel_at(pos) is None
    panel.set_eyedropper_mode(True)
    _wait_full(qtbot, panel)
    pos = QPointF(panel.view.viewport().rect().center())  # the inspector narrowed the view
    info = panel.view._sample_pixel_at(pos)
    color = _full(photo).pixelColor(info.x, info.y)
    assert (info.r, info.g, info.b) == (color.red(), color.green(), color.blue())
    picked: list[object] = []
    panel.view.pixel_picked.connect(picked.append)
    panel.view.mousePressEvent(QMouseEvent(
        QEvent.Type.MouseButtonPress, pos, pos, Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
    ))
    assert len(picked) == 1


def test_choices_that_need_full_pixels_skip_the_preview(qtbot: QtBot, panel: ImagePanel, photo: str) -> None:
    _load(qtbot, panel, photo)
    panel.view.user_zoom_1_to_1()
    _load(qtbot, panel, photo)  # the 1:1 choice carries over
    assert not panel.view.is_preview()
    panel.reset_zoom()
    panel.set_inspector_visible(True)
    _load(qtbot, panel, photo)
    assert not panel.view.is_preview()


def test_opening_the_inspector_loads_the_full_image(qtbot: QtBot, panel: ImagePanel, photo: str) -> None:
    _load(qtbot, panel, photo)
    panel.set_inspector_visible(True)
    _wait_full(qtbot, panel)
    assert panel.view.source_image() == _full(photo)


def test_inspector_opened_during_the_first_decode_gets_full_pixels(
    qtbot: QtBot, panel: ImagePanel, photo: str,
) -> None:
    panel.load(photo)
    assert not panel.is_loaded  # decoding in the background, for a preview
    panel.set_inspector_visible(True)
    qtbot.waitUntil(lambda: panel.is_loaded, timeout=5000)
    _wait_full(qtbot, panel)
    assert panel.view.source_image() == _full(photo)


def test_switching_file_discards_a_pending_full_decode(
    qtbot: QtBot, panel: ImagePanel, photo: str, tmp_path: Path,
) -> None:
    small = tmp_path / "small.png"
    Image.new("RGB", (80, 60), "red").save(small)
    _load(qtbot, panel, photo)
    panel.view.set_zoom(2.0)
    assert panel._full_requested
    _load(qtbot, panel, str(small))
    QThreadPool.globalInstance().waitForDone(3000)
    QApplication.processEvents()
    assert panel.view.image_size() == QSize(80, 60)


def test_failed_full_decode_keeps_the_preview(
    qtbot: QtBot, panel: ImagePanel, photo: str,
) -> None:
    _load(qtbot, panel, photo)
    Path(photo).unlink()
    panel.view.set_zoom(2.0)
    QThreadPool.globalInstance().waitForDone(3000)
    QApplication.processEvents()
    assert panel.view.is_preview() and panel.is_loaded
    assert panel.view.image_size() == QSize(*SIZE)


def test_full_decode_is_retried_after_the_file_comes_back(
    qtbot: QtBot, panel: ImagePanel, photo: str,
) -> None:
    _load(qtbot, panel, photo)
    away = Path(photo).rename(photo + ".away")  # e.g. a network share that drops out
    panel.view.set_zoom(2.0)
    qtbot.waitUntil(lambda: panel._decode_cancel is None, timeout=5000)
    assert panel.view.is_preview()
    away.rename(photo)
    panel.view.zoom_in()
    _wait_full(qtbot, panel)
    assert panel.view.source_image() == _full(photo)


def test_moving_to_a_denser_screen_loads_the_full_image(
    qtbot: QtBot, panel: ImagePanel, photo: str, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The window keeps its size, so only the pixel ratio event says more pixels are needed."""
    _load(qtbot, panel, photo)
    zoom = panel.view.current_zoom()
    ratio_changed = QEvent(QEvent.Type.DevicePixelRatioChange)
    QApplication.sendEvent(panel.view.viewport(), ratio_changed)
    assert panel.view.is_preview() and not panel._full_requested  # same density: still enough
    monkeypatch.setattr(panel.view, "devicePixelRatioF", lambda: 2.0)
    QApplication.sendEvent(panel.view.viewport(), ratio_changed)
    _wait_full(qtbot, panel)
    assert panel.view.source_image() == _full(photo)
    assert panel.view.current_zoom() == zoom


@pytest.mark.parametrize("orientation", [1, 3, 6, 8])
def test_exif_orientation_matches_the_full_decode(tmp_path: Path, orientation: int) -> None:
    path = tmp_path / "turned.jpg"
    img = Image.new("RGB", SIZE, (0, 0, 200))
    img.paste((220, 0, 0), (0, 0, 600, 450))
    exif = img.getexif()
    exif[0x0112] = orientation
    img.save(path, exif=exif.tobytes(), quality=95)
    full = decode_image_page(str(path))
    preview = decode_image_page(str(path), preview_bounds=QSize(400, 300))
    assert full.full_size is None and preview.full_size == full.image.size()
    assert preview.image.width() < full.image.width() / 2
    assert preview.metadata == full.metadata
    for fx, fy in ((0.25, 0.25), (0.75, 0.25), (0.25, 0.75), (0.75, 0.75)):
        a, b = (i.pixelColor(int(i.width() * fx), int(i.height() * fy)) for i in (full.image, preview.image))
        assert abs(a.red() - b.red()) < 8 and abs(a.blue() - b.blue()) < 8
