"""Pictures in RAW files, colour profiles, comparison of two pictures, pixel grid, printing."""
from __future__ import annotations

import io
import time
from pathlib import Path

import pytest
from PIL import Image
from PySide6.QtCore import QPointF, QSize, QSizeF, Qt
from PySide6.QtGui import QColor, QColorSpace, QImage, QPixmap, QTransform

from atbcmder.ui.universal_viewer import image_decoder, image_panel
from atbcmder.ui.universal_viewer.image_compare import CompareCanvas, reduced_copies
from atbcmder.ui.universal_viewer.image_decoder import decode_image_page, quick_raw_preview, to_srgb
from atbcmder.ui.universal_viewer.image_panel import ImagePanel
from atbcmder.ui.universal_viewer.raw_preview import find_raw_previews
from tests.viewer import _raw_files as raw

RED, BLUE = (220, 30, 30), (40, 90, 200)


def _near(color: QColor, expected: tuple[int, int, int], tolerance: int = 12) -> bool:
    return all(abs(a - b) <= tolerance for a, b in zip(color.getRgb()[:3], expected, strict=True))


def _exif(orientation: int) -> bytes:
    exif = Image.Exif()
    exif[0x112] = orientation
    exif[0x110] = "Test Camera"
    return exif.tobytes()


# -- pictures in RAW files -------------------------------------------------

def test_every_camera_format_is_understood(tmp_path: Path) -> None:
    small, large = raw.jpeg(160, 120), raw.jpeg(1200, 800)
    files = {
        raw.nikon(tmp_path / "a.nef", small, large): [(160, 120), (1200, 800)],
        raw.canon(tmp_path / "a.cr2", small, large): [(160, 120), (1200, 800)],
        raw.nikon(tmp_path / "a.arw", small, large): [(160, 120), (1200, 800)],
        raw.nikon(tmp_path / "a.dng", small, large): [(160, 120), (1200, 800)],
        raw.panasonic(tmp_path / "a.rw2", large): [(1200, 800)],
        raw.olympus(tmp_path / "a.orf", large): [(1200, 800)],
        raw.fujifilm(tmp_path / "a.raf", large): [(1200, 800)],
    }
    for path, sizes in files.items():
        assert [(item.width, item.height) for item in find_raw_previews(path).pictures] == sizes, path
        result = decode_image_page(path)
        assert result.is_embedded and result.image.size() == QSize(1200, 800), path
        assert _near(result.image.pixelColor(100, 100), RED) and _near(result.image.pixelColor(1100, 700), BLUE)
        assert result.metadata["Format"] == Path(path).suffix[1:].upper()


def test_first_picture_appears_within_milliseconds(tmp_path: Path) -> None:
    path = raw.nikon(tmp_path / "a.nef", raw.jpeg(1440, 960), raw.jpeg(6000, 4000))
    quick_raw_preview(path)
    times = []
    for _ in range(5):
        start = time.perf_counter()
        result = quick_raw_preview(path)
        times.append(time.perf_counter() - start)
    assert result.image.size() == QSize(1440, 960) and result.full_size == QSize(6000, 4000)
    assert min(times) < 0.02


def test_black_bars_of_thumbnails_are_cut_off(tmp_path: Path) -> None:
    path = raw.canon(tmp_path / "a.cr2", raw.jpeg(160, 120), raw.jpeg(2400, 1600))
    assert quick_raw_preview(path).image.size() == QSize(160, 107)


@pytest.mark.parametrize("orientation", [1, 3, 6, 8])
def test_orientation_of_the_raw_file_and_of_the_picture(tmp_path: Path, orientation: int) -> None:
    upright = QSize(1200, 1800) if orientation in (6, 8) else QSize(1800, 1200)
    corner = {1: (100, 100), 3: (1700, 1100), 6: (1100, 100), 8: (100, 1700)}[orientation]
    small = raw.jpeg(160, 120)
    for path in (
        raw.nikon(tmp_path / "a.nef", small, raw.jpeg(1800, 1200), orientation),
        raw.fujifilm(tmp_path / "a.raf", raw.jpeg(1800, 1200, exif=_exif(orientation))),
    ):
        result = decode_image_page(path)
        assert result.image.size() == upright
        assert _near(result.image.pixelColor(*corner), RED), path
        assert decode_image_page(path, exif_rotate=False).image.size() == QSize(1800, 1200)
    quick = quick_raw_preview(str(tmp_path / "a.nef"))
    assert quick.full_size == upright
    assert (quick.image.height() > quick.image.width()) == (orientation in (6, 8))


def test_metadata_comes_from_the_picture_if_the_file_has_none(tmp_path: Path) -> None:
    path = raw.fujifilm(tmp_path / "a.raf", raw.jpeg(300, 200, exif=_exif(1)))
    assert decode_image_page(path).metadata["Model"] == "Test Camera"


def test_damaged_files(tmp_path: Path) -> None:
    good = Path(raw.nikon(tmp_path / "a.nef", raw.jpeg(160, 120), raw.jpeg(600, 400))).read_bytes()
    path = tmp_path / "b.nef"
    for length in range(0, 600, 7):
        path.write_bytes(good[:length])
        find_raw_previews(str(path))
    loop = raw.Tiff()
    first = loop.ifd({0x14A: [len(loop.data)] * 3, 0x201: 2**32 - 1, 0x202: 2**32 - 1}, following=8)
    assert find_raw_previews(loop.save(tmp_path / "loop.dng", first)).pictures == []
    only_data = raw.Tiff()
    first = only_data.ifd({0x103: 7, 0x111: only_data.block(raw.LOSSLESS), 0x117: len(raw.LOSSLESS)})
    assert find_raw_previews(only_data.save(tmp_path / "c.dng", first)).pictures == []


def test_panel_shows_raw_files_at_once_and_develops_on_request(
    tmp_path: Path, qtbot, monkeypatch: pytest.MonkeyPatch,
) -> None:
    developed = QImage(3000, 2000, QImage.Format.Format_RGB32)
    developed.fill(QColor(0, 255, 0))
    monkeypatch.setattr(image_panel, "can_develop_raw", lambda: True)
    monkeypatch.setattr(image_decoder, "decode_with_coregraphics", lambda *_: (developed, 1))
    panel = ImagePanel()
    qtbot.addWidget(panel)
    panel.load(raw.nikon(tmp_path / "a.nef", raw.jpeg(600, 400), raw.jpeg(3000, 2000)))
    assert panel.is_loaded and panel.is_loading  # the small picture is on show already
    assert panel.view.image_size() == QSize(3000, 2000) and panel.view.is_preview()
    panel.view.rotate_image(90)
    qtbot.waitUntil(lambda: not panel.is_loading, timeout=5000)
    assert panel.view.view_rotation() != QTransform()  # kept when the better picture arrived
    assert not panel.btn_raw.isHidden() and not panel.btn_raw.isChecked()
    panel.btn_raw.click()
    qtbot.waitUntil(lambda: not panel.is_loading, timeout=5000)
    assert panel.view.source_image().pixelColor(5, 5) == QColor(0, 255, 0) and panel.btn_raw.isChecked()
    panel.btn_raw.click()
    qtbot.waitUntil(lambda: not panel.is_loading, timeout=5000)
    assert panel._decoder_used == "embedded" and not panel.btn_raw.isChecked()
    panel.cleanup()


# -- colour profiles -------------------------------------------------------

def _with_profile(path: Path, profile: bytes | None, kind: str = "PNG", mode: str = "RGB") -> str:
    image = Image.new(mode, (20, 20), (250, 50, 50) if mode == "RGB" else (0, 200, 200, 10))
    image.save(path, kind, **({"icc_profile": profile} if profile else {}))
    return str(path)


def test_wide_gamut_colours_are_converted(tmp_path: Path) -> None:
    p3 = bytes(QColorSpace(QColorSpace.NamedColorSpace.DisplayP3).iccProfile().data())
    result = decode_image_page(_with_profile(tmp_path / "a.png", p3))
    color = result.image.pixelColor(5, 5)
    assert color.red() == 255 and color.green() < 45  # the same red needs more in sRGB
    assert result.metadata["ICC Profile"] == "Display P3"
    plain = decode_image_page(_with_profile(tmp_path / "b.png", None))
    assert plain.image.pixelColor(5, 5) == QColor(250, 50, 50) and "ICC Profile" not in plain.metadata


@pytest.mark.parametrize("profile", [b"garbage", b"\0" * 200])
def test_damaged_profiles_are_ignored(tmp_path: Path, profile: bytes) -> None:
    for kind in ("PNG", "JPEG", "TIFF"):
        result = decode_image_page(_with_profile(tmp_path / f"a.{kind.lower()}", profile, kind))
        assert result.image is not None and _near(result.image.pixelColor(5, 5), (250, 50, 50))


def test_cmyk_pictures(tmp_path: Path) -> None:
    result = decode_image_page(_with_profile(tmp_path / "a.jpg", None, "JPEG", "CMYK"))
    assert result.image is not None and not QPixmap.fromImage(result.image).isNull()


def test_srgb_pictures_are_not_copied() -> None:
    image = QImage(4, 4, QImage.Format.Format_RGB32)
    image.setColorSpace(QColorSpace(QColorSpace.NamedColorSpace.SRgb))
    assert to_srgb(image) == (image, "")


# -- comparison ------------------------------------------------------------

def _picture(width: int, height: int, color: str) -> list[QImage]:
    image = QImage(width, height, QImage.Format.Format_RGB32)
    image.fill(QColor(color))
    return reduced_copies(image)


@pytest.fixture
def canvas(qtbot) -> CompareCanvas:
    result = CompareCanvas()
    qtbot.addWidget(result)
    result.resize(400, 300)
    result.set_picture(0, _picture(1600, 1200, "red"))
    result.set_picture(1, _picture(800, 600, "blue"))
    return result


def test_curtain_and_side_by_side(canvas: CompareCanvas) -> None:
    def colors() -> tuple[str, str]:
        shot = canvas.grab().toImage()
        ratio = shot.width() // 400
        return shot.pixelColor(20 * ratio, 120 * ratio).name(), shot.pixelColor(380 * ratio, 120 * ratio).name()

    red, blue = QColor("red").name(), QColor("blue").name()
    assert colors() == (red, blue)
    canvas.curtain = 1.0
    assert colors() == (red, red)
    canvas.set_split(False)
    assert colors() == (red, blue)
    canvas.swap()
    assert colors() == (blue, red)


def test_both_pictures_share_zoom_and_position(canvas: CompareCanvas) -> None:
    assert canvas.picture_rect(0) == canvas.picture_rect(1)  # half the pixels, same size on screen
    canvas.set_split(False)
    canvas.set_zoom(4, QPointF(50, 100))
    left, right = canvas.picture_rect(0), canvas.picture_rect(1)
    assert left.size() == right.size()
    assert right.x() - left.x() == pytest.approx(200.5)
    spot = QPointF(50, 100)
    before = (spot - canvas.picture_rect(0).topLeft()) / canvas.picture_rect(0).height()
    canvas.set_zoom(6, spot)
    after = (spot - canvas.picture_rect(0).topLeft()) / canvas.picture_rect(0).height()
    assert (before - after).manhattanLength() < 0.001
    canvas.fit()
    assert canvas.zoom == 1


def test_dragging_moves_the_curtain_or_the_pictures(canvas: CompareCanvas, qtbot) -> None:
    from PySide6.QtCore import QPoint

    def drag(start: QPoint, end: QPoint) -> None:
        qtbot.mousePress(canvas, Qt.MouseButton.LeftButton, pos=start)
        qtbot.mouseMove(canvas, end)
        qtbot.mouseRelease(canvas, Qt.MouseButton.LeftButton, pos=end)

    drag(QPoint(200, 150), QPoint(100, 150))
    assert canvas.curtain == pytest.approx(0.25)
    center = QPointF(canvas.center)
    drag(QPoint(300, 100), QPoint(330, 100))
    assert canvas.center.x() == pytest.approx(center.x() - 0.1) and canvas.curtain == pytest.approx(0.25)


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    for name, color in (("a.png", "red"), ("b.txt", ""), ("c.png", "blue")):
        if color:
            Image.new("RGB", (64, 48), color).save(tmp_path / name)
        else:
            (tmp_path / name).write_text("x")
    return tmp_path


def test_panel_compares_with_the_next_picture(folder: Path, qtbot) -> None:
    panel = ImagePanel()
    qtbot.addWidget(panel)
    for start, other in (("a.png", "c.png"), ("c.png", "a.png")):
        panel.load(str(folder / start))
        panel.btn_compare.click()
        assert panel.is_comparing and panel.view.isHidden()
        comparison = panel.comparison
        qtbot.waitUntil(lambda c=comparison: all(c.canvas._levels), timeout=5000)
        assert other in comparison.names[1].toolTip()
        assert panel.handle_escape() and not panel.is_comparing and not panel.view.isHidden()
        assert not comparison.canvas._levels[0]  # pixels are released
    panel.start_comparison(str(folder / "b.txt"))
    qtbot.waitUntil(lambda: bool(comparison.canvas._levels[0]), timeout=5000)
    assert comparison.names[1].accessibleName().startswith("b.txt")
    panel.load(str(folder / "a.png"))
    assert not panel.is_comparing
    panel.cleanup()


# -- pixel grid and printing -----------------------------------------------

def test_pixel_grid_from_800_percent(folder: Path, qtbot) -> None:
    from PySide6.QtGui import QPainter

    panel = ImagePanel()
    qtbot.addWidget(panel)
    panel.load(str(folder / "a.png"))
    view = panel.view
    smooth = QPainter.RenderHint.SmoothPixmapTransform
    view.set_zoom(7.9)
    assert not view.shows_pixel_grid() and view.renderHints() & smooth
    view.set_zoom(16)
    assert view.shows_pixel_grid() and not view.renderHints() & smooth
    view.resize(300, 300)
    shot = view.grab().toImage()
    assert len({shot.pixelColor(x, 150 * shot.width() // 300).name() for x in range(shot.width())}) > 1
    panel.cleanup()


def test_picture_is_printed_as_it_is_shown(tmp_path: Path, qapp) -> None:
    from PySide6.QtPrintSupport import QPrinter

    from atbcmder.ui.universal_viewer.image_print import paint_page, prepare_printer
    from atbcmder.ui.universal_viewer.pdf_panel import QPdfDocument

    image = QImage.fromData(raw.jpeg(300, 200))
    turned = QTransform().rotate(90)
    printer = prepare_printer(QSizeF(200, 300), "a picture")
    printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
    printer.setOutputFileName(str(tmp_path / "out.pdf"))
    assert paint_page(printer, image, None, turned)
    document = QPdfDocument()
    document.load(str(tmp_path / "out.pdf"))
    size = document.pagePointSize(0)
    page = document.render(0, QSize(int(size.width()), int(size.height())))
    top = 29  # 10 mm, and the picture is as high as the rest of the page
    half = (page.height() - 2 * top) / 1.5 / 2
    middle = page.width() // 2
    assert document.pageCount() == 1
    assert _near(page.pixelColor(int(middle + half) - 9, top + 9), RED, 25)
    assert _near(page.pixelColor(int(middle - half) + 9, top + 9), BLUE, 25)
    assert page.pixelColor(middle, top - 9).alpha() == 0


def test_print_uses_all_pixels(folder: Path, qtbot, monkeypatch: pytest.MonkeyPatch) -> None:
    from atbcmder.ui.universal_viewer import image_print

    buffer = io.BytesIO()
    Image.new("RGB", (5000, 4000), "green").save(buffer, "JPEG")
    (folder / "large.jpg").write_bytes(buffer.getvalue())
    seen: list[QSize] = []
    monkeypatch.setattr(image_print, "print_picture", lambda _p, _t, image, *_: seen.append(image.size()))
    panel = ImagePanel()
    qtbot.addWidget(panel)
    panel.load(str(folder / "large.jpg"))
    qtbot.waitUntil(lambda: not panel.is_loading, timeout=5000)
    panel.print_image()
    assert seen == [QSize(5000, 4000)]
    panel.cleanup()
