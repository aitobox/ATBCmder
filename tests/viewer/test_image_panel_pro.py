"""Unit & UI tests for ImagePanel native decoding, vector SVG, multi-page, Retina 1:1, and Inspector."""
from __future__ import annotations

import gzip
import sys
import threading
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from PIL import Image
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt, QThreadPool
from PySide6.QtGui import QColor, QGuiApplication, QImage, QMouseEvent, QResizeEvent
from PySide6.QtSvgWidgets import QGraphicsSvgItem
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot

from atbcmder.core.i18n import change_language, current_language, set_language, tr
from atbcmder.ui.universal_viewer.image_decoder import (
    ImageDecodeResult,
    decode_with_coregraphics,
    inspect_image_frames,
)
from atbcmder.ui.universal_viewer.image_inspector_sidebar import PixelColorInfo, compute_rgb_histogram
from atbcmder.ui.universal_viewer.image_panel import MAX_ZOOM, MIN_ZOOM, ImagePanel


def _make_png(path: Path, size: tuple[int, int] = (80, 60), color: tuple[int, int, int] = (200, 40, 20)) -> str:
    Image.new("RGB", size, color).save(path, format="PNG")
    return str(path)


def _make_multipage_tiff(path: Path) -> str:
    p1 = Image.new("RGB", (40, 30), (220, 20, 20))
    p2 = Image.new("RGB", (50, 30), (20, 200, 20))
    p3 = Image.new("RGB", (60, 30), (20, 20, 220))
    p1.save(path, format="TIFF", save_all=True, append_images=[p2, p3])
    return str(path)


def _make_svg(path: Path, *, compressed: bool = False) -> str:
    svg_text = (
        '<svg xmlns="http://www.w3.org/2000/svg" width="120" height="80" viewBox="0 0 120 80">'
        '<rect x="0" y="0" width="120" height="80" fill="#1080F0"/>'
        '<circle cx="60" cy="40" r="24" fill="#FFFFFF"/>'
        "</svg>"
    )
    if compressed:
        with gzip.open(path, "wb") as fh:
            fh.write(svg_text.encode("utf-8"))
    else:
        path.write_text(svg_text, encoding="utf-8")
    return str(path)


def _make_exif_jpeg(path: Path) -> str:
    img = Image.new("RGB", (64, 48), (100, 150, 200))
    exif = img.getexif()
    exif[0x010F] = "Canon"
    exif[0x0110] = "EOS R5"
    exif_ifd = exif.get_ifd(0x8769)
    exif_ifd[0x8827] = 400  # ISOSpeedRatings
    exif_ifd[0x829D] = 2.8  # FNumber f/2.8
    gps_ifd = exif.get_ifd(0x8825)
    gps_ifd[1] = "N"
    gps_ifd[2] = (37.0, 46.0, 30.0)
    gps_ifd[3] = "W"
    gps_ifd[4] = (122.0, 25.0, 10.0)
    img.save(path, format="JPEG", exif=exif.tobytes())
    return str(path)


# ---------------------------------------------------------------------------
# 1. Async QRunnable decoding & stale-generation cancellation
# ---------------------------------------------------------------------------


def test_async_decode_and_stale_generation_discarded(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    first = _make_png(tmp_path / "first.png", (64, 48), (255, 0, 0))
    second = _make_png(tmp_path / "second.png", (96, 32), (0, 255, 0))

    gate = threading.Event()
    first_started = threading.Event()
    from atbcmder.ui.universal_viewer import image_decoder as dec_mod

    orig_decode = dec_mod.decode_image_page

    def slow_first(filepath: str, page_index: int = 0, **kwargs) -> ImageDecodeResult:
        if filepath == first:
            first_started.set()
            gate.wait(timeout=2.0)
        return orig_decode(filepath, page_index, **kwargs)

    monkeypatch.setattr(dec_mod, "decode_image_page", slow_first)

    panel = ImagePanel()
    panel.ASYNC_DECODE_THRESHOLD = 0  # Force async QRunnable decode even for tiny test PNGs
    qtbot.addWidget(panel)

    panel.load(first)
    assert panel._is_decoding_async is True
    assert first_started.wait(timeout=2.0)

    # Switch rapidly to second before first completes; first must be discarded
    panel.load(second)
    gate.set()

    qtbot.waitUntil(lambda: panel.is_loaded and panel.filepath == second, timeout=3000)
    QThreadPool.globalInstance().waitForDone(2000)
    QApplication.processEvents()

    assert panel.view.image_size().width() == 96
    assert panel.view.image_size().height() == 32
    panel.cleanup()


def test_cleanup_cancels_inflight_async_decode(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = _make_png(tmp_path / "slow.png", (40, 40))
    gate = threading.Event()
    started = threading.Event()

    from atbcmder.ui.universal_viewer import image_decoder as dec_mod
    orig_decode = dec_mod.decode_image_page

    def blocked_decode(filepath: str, page_index: int = 0, **kwargs) -> ImageDecodeResult:
        started.set()
        gate.wait(timeout=2.0)
        return orig_decode(filepath, page_index, **kwargs)

    monkeypatch.setattr(dec_mod, "decode_image_page", blocked_decode)

    panel = ImagePanel()
    panel.ASYNC_DECODE_THRESHOLD = 0
    qtbot.addWidget(panel)
    panel.load(target)
    assert started.wait(timeout=2.0)
    panel.cleanup()
    gate.set()
    QThreadPool.globalInstance().waitForDone(2000)
    QApplication.processEvents()

    assert not panel.is_loaded
    assert not panel.view.has_image()


# ---------------------------------------------------------------------------
# 2. macOS CoreGraphics (CGImageSource) decoder & native release guarantees
# ---------------------------------------------------------------------------


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS CoreGraphics test")
def test_coregraphics_decodes_real_png_and_multipage_tiff(tmp_path: Path) -> None:
    png_path = _make_png(tmp_path / "cg.png", (20, 14), (180, 90, 30))
    qimg, count = decode_with_coregraphics(png_path, 0)
    assert qimg is not None and not qimg.isNull()
    assert count == 1
    assert (qimg.width(), qimg.height()) == (20, 14)
    c = qimg.pixelColor(5, 5)
    assert (c.red(), c.green(), c.blue()) == (180, 90, 30)

    tiff_path = _make_multipage_tiff(tmp_path / "multi.tiff")
    qimg2, tcount = decode_with_coregraphics(tiff_path, 2)
    assert qimg2 is not None and not qimg2.isNull()
    assert tcount == 3
    assert (qimg2.width(), qimg2.height()) == (60, 30)
    c2 = qimg2.pixelColor(5, 5)
    assert c2.blue() > 200 and c2.red() < 40


def test_coregraphics_releases_all_handles_on_error() -> None:
    released: list[tuple[str, int]] = []

    cf = SimpleNamespace(
        CFURLCreateFromFileSystemRepresentation=lambda a, b, c, d: 101,
        CFRelease=lambda ptr: released.append(("CFRelease", ptr)),
    )
    imageio = SimpleNamespace(
        CGImageSourceCreateWithURL=lambda url, opts: 202,
        CGImageSourceGetCount=lambda src: 1,
        CGImageSourceCreateImageAtIndex=lambda src, idx, opts: 303,
    )

    def _boom_draw(*_args) -> None:
        raise RuntimeError("simulated draw failure")

    cg = SimpleNamespace(
        CGImageGetWidth=lambda img: 16,
        CGImageGetHeight=lambda img: 16,
        CGImageRelease=lambda ptr: released.append(("CGImageRelease", ptr)),
        CGColorSpaceCreateDeviceRGB=lambda: 404,
        CGColorSpaceRelease=lambda ptr: released.append(("CGColorSpaceRelease", ptr)),
        CGBitmapContextCreate=lambda *a: 505,
        CGContextDrawImage=_boom_draw,
        CGContextRelease=lambda ptr: released.append(("CGContextRelease", ptr)),
    )
    fake_libs = SimpleNamespace(ensure_loaded=lambda: True, cf=cf, imageio=imageio, cg=cg)

    img, count = decode_with_coregraphics("/tmp/fake.heic", 0, libs=fake_libs)  # type: ignore[arg-type]
    assert img is None
    assert count == 0
    assert released == [
        ("CGContextRelease", 505),
        ("CGColorSpaceRelease", 404),
        ("CGImageRelease", 303),
        ("CFRelease", 202),
        ("CFRelease", 101),
    ]


# ---------------------------------------------------------------------------
# 3. Crisp vector .svg / .svgz via QGraphicsSvgItem
# ---------------------------------------------------------------------------


def test_vector_svg_and_svgz_use_qgraphics_svg_item(qtbot: QtBot, tmp_path: Path) -> None:
    svg_path = _make_svg(tmp_path / "diagram.svg", compressed=False)
    svgz_path = _make_svg(tmp_path / "diagram.svgz", compressed=True)

    panel = ImagePanel()
    qtbot.addWidget(panel)
    panel.resize(600, 400)

    panel.load(svg_path)
    assert panel.is_loaded
    assert isinstance(panel.view._svg_item, QGraphicsSvgItem)
    assert panel.view._pixmap_item is None
    assert panel.view.image_size().width() == 120
    assert panel.view.image_size().height() == 80

    # Zoom up to 3200% stays clamped at MAX_ZOOM and keeps vector item
    panel.view.set_zoom(50.0)
    assert panel.view.current_zoom() == pytest.approx(MAX_ZOOM)
    assert isinstance(panel.view._svg_item, QGraphicsSvgItem)

    # Compressed .svgz also loads crisply
    panel.load(svgz_path)
    assert panel.is_loaded
    assert isinstance(panel.view._svg_item, QGraphicsSvgItem)
    panel.cleanup()


# ---------------------------------------------------------------------------
# 4. Multi-page TIFF navigation
# ---------------------------------------------------------------------------


def test_multipage_tiff_navigation(qtbot: QtBot, tmp_path: Path) -> None:
    tiff_path = _make_multipage_tiff(tmp_path / "pages.tiff")

    panel = ImagePanel()
    qtbot.addWidget(panel)
    panel.load(tiff_path)

    assert panel.is_loaded
    assert panel._page_count == 3
    assert panel._page_index == 0
    assert not panel.btn_next_page.isHidden()
    assert not panel.btn_prev_page.isEnabled()
    assert panel.btn_next_page.isEnabled()
    assert "1 / 3" in panel.lbl_page.text()
    assert panel.view.image_size().width() == 40

    panel.next_page()
    assert panel._page_index == 1
    assert "2 / 3" in panel.lbl_page.text()
    assert panel.view.image_size().width() == 50
    assert panel.btn_prev_page.isEnabled()
    assert panel.btn_next_page.isEnabled()

    panel.next_page()
    assert panel._page_index == 2
    assert "3 / 3" in panel.lbl_page.text()
    assert panel.view.image_size().width() == 60
    assert not panel.btn_next_page.isEnabled()

    panel.prev_page()
    assert panel._page_index == 1
    panel.cleanup()


# ---------------------------------------------------------------------------
# 5. Retina 1:1, Trackpad Pinch, Zoom clamping [5%..3200%] & Resize preservation
# ---------------------------------------------------------------------------


def test_retina_1to1_zoom_clamping_pinch_and_resize_preservation(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    img_path = _make_png(tmp_path / "photo.png", (200, 100))

    panel = ImagePanel()
    qtbot.addWidget(panel)
    panel.resize(600, 400)
    panel.show()
    QApplication.processEvents()
    panel.load(img_path)

    # Retina DPR = 2.0 -> 1:1 sets scale to 0.5
    monkeypatch.setattr(panel.view, "devicePixelRatioF", lambda: 2.0)
    panel.view.zoom_1_to_1()
    assert panel.view.current_zoom() == pytest.approx(0.5)
    assert panel.view.is_fit_mode() is False

    # Strict clamping [5% .. 3200%]
    panel.view.set_zoom(0.001)
    assert panel.view.current_zoom() == pytest.approx(MIN_ZOOM)
    panel.view.set_zoom(99.0)
    assert panel.view.current_zoom() == pytest.approx(MAX_ZOOM)

    # Manual zoom + rotation preserved across resizeEvent!
    panel.view.set_zoom(2.5)
    panel.view.rotate_image(90)
    assert panel.view.is_fit_mode() is False
    panel.view.resizeEvent(QResizeEvent(panel.view.size(), panel.view.size()))
    assert panel.view.current_zoom() == pytest.approx(2.5)
    assert panel.view._rotation_angle == pytest.approx(90.0)

    # Fit-to-window mode DOES refit on resize while preserving rotation
    panel.view.fit_to_window()
    assert panel.view.is_fit_mode() is True
    zoom_before = panel.view.current_zoom()
    panel.resize(300, 200)
    QApplication.processEvents()
    assert panel.view._rotation_angle == pytest.approx(90.0)
    assert panel.view.current_zoom() != pytest.approx(zoom_before)

    # Trackpad NativeGesture pinch-to-zoom
    class _FakeNativeGesture(QEvent):
        def __init__(self, delta: float) -> None:
            super().__init__(QEvent.Type.NativeGesture)
            self._delta = delta

        def gestureType(self) -> Qt.NativeGestureType:
            return Qt.NativeGestureType.ZoomNativeGesture

        def value(self) -> float:
            return self._delta

        def position(self) -> QPointF:
            return QPointF(100.0, 100.0)

    before_pinch = panel.view.current_zoom()
    handled = panel.view.viewportEvent(_FakeNativeGesture(0.25))
    assert handled is True
    assert panel.view.current_zoom() == pytest.approx(before_pinch * 1.25, rel=0.05)
    assert panel.view.is_fit_mode() is False
    panel.cleanup()


# ---------------------------------------------------------------------------
# 6. Animated GIF controls & static single-frame GIF guard
# ---------------------------------------------------------------------------


def test_animated_gif_controls_and_single_frame_guard(qtbot: QtBot, tmp_path: Path) -> None:
    single_gif = tmp_path / "static.gif"
    Image.new("RGB", (32, 32), "red").save(single_gif, format="GIF")

    anim_gif = tmp_path / "anim.gif"
    f0 = Image.new("RGB", (32, 32), "red")
    f1 = Image.new("RGB", (32, 32), "green")
    f2 = Image.new("RGB", (32, 32), "blue")
    f0.save(anim_gif, format="GIF", save_all=True, append_images=[f1, f2], duration=80, loop=0)

    assert inspect_image_frames(str(single_gif)) == (False, 1)
    assert inspect_image_frames(str(anim_gif))[0] is True

    panel = ImagePanel()
    qtbot.addWidget(panel)

    # Single-frame GIF must NOT spin up QMovie
    panel.load(str(single_gif))
    assert panel.is_loaded
    assert panel._movie is None
    assert panel.btn_anim_play.isHidden()

    # Multi-frame GIF uses QMovie with play/pause and frame step controls
    panel.load(str(anim_gif))
    assert panel.is_loaded
    assert panel._movie is not None
    assert not panel.btn_anim_play.isHidden()
    assert not panel.btn_anim_next.isHidden()

    panel.toggle_animation_play()
    assert panel._movie_paused is True
    cur = panel._movie.currentFrameNumber()
    panel.step_animation_frame(1)
    assert panel._movie.currentFrameNumber() == (cur + 1) % 3
    panel.step_animation_frame(-1)
    assert panel._movie.currentFrameNumber() == cur
    assert "Frame" in panel.lbl_anim_frame.text() or "/" in panel.lbl_anim_frame.text()

    panel.cleanup()


# ---------------------------------------------------------------------------
# 7. Dockable Inspector Sidebar: EXIF/GPS, RGB Histogram, Eyedropper
# ---------------------------------------------------------------------------


def test_inspector_sidebar_exif_histogram_and_eyedropper(qtbot: QtBot, tmp_path: Path) -> None:
    exif_jpg = _make_exif_jpeg(tmp_path / "camera.jpg")

    panel = ImagePanel()
    qtbot.addWidget(panel)
    panel.resize(900, 600)
    panel.load(exif_jpg)

    assert panel.inspector.isHidden()
    panel.toggle_inspector()
    assert not panel.inspector.isHidden()

    # EXIF sub-IFD + GPS rows populated in inspector table
    table = panel.inspector.metadata_table
    keys = [table.item(r, 0).text() for r in range(table.rowCount()) if table.item(r, 0)]
    vals = [table.item(r, 1).text() for r in range(table.rowCount()) if table.item(r, 1)]
    assert "Make" in keys
    assert "ISOSpeedRatings" in keys
    assert "GPS Coordinates" in keys
    assert any("Canon" in v for v in vals)

    # RGB Histogram computed & paints cleanly
    r_h, g_h, b_h = compute_rgb_histogram(panel.view.source_image())
    assert sum(r_h) > 0 and sum(g_h) > 0 and sum(b_h) > 0
    assert panel.inspector.histogram._has_data is True
    panel.inspector.histogram.grab()  # Verify paintEvent runs cleanly offscreen

    # Eyedropper mode readout & click-to-copy HEX
    solid_png = _make_png(tmp_path / "solid.png", (60, 60), (0x12, 0xAB, 0x34))
    panel.load(solid_png)
    panel.set_eyedropper_mode(True)
    assert panel.view._eyedropper_active is True

    center_vp = panel.view.mapFromScene(QPointF(30.0, 30.0))
    ev = QMouseEvent(
        QEvent.Type.MouseButtonPress,
        QPointF(center_vp),
        QPointF(panel.view.viewport().mapToGlobal(center_vp)),
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    panel.view.mousePressEvent(ev)
    assert "#12AB34" in panel.inspector.lbl_hex.text()
    cb = QGuiApplication.clipboard()
    assert cb is not None and cb.text() == "#12AB34"

    # Retranslate updates inspector labels cleanly
    prev = current_language()
    try:
        change_language("zh_CN")
        panel.retranslate_ui()
        assert panel.inspector.lbl_title.text() == tr("Inspector")
        assert panel.inspector.lbl_hist_section.text() == tr("RGB Histogram")
    finally:
        set_language(prev)
        change_language(prev)

    panel.cleanup()
