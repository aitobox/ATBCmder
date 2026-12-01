"""App icon and tray glyph artwork (#359).

Checks that ``resource/AppIcon.icns`` carries every standard macOS representation,
that the 16px slot is rendered from the simplified ``AppIcon-small.svg`` artwork,
that the tray glyphs stay byte-identical between ``resource/images`` and the
package, and that ``scripts/build_icons.sh`` renders from the SVG sources.
"""

import struct

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

from tests._paths import REPO_ROOT

ICNS_PATH = REPO_ROOT / "resource" / "AppIcon.icns"
IMAGES_DIR = REPO_ROOT / "resource" / "images"
PACKAGE_ICONS_DIR = REPO_ROOT / "src" / "atbcmder" / "resources" / "icons"

# OSType -> pixel size for 16 through 512@2x, as written by ``iconutil``.
STANDARD_ICNS_TYPES = {
    b"ic04": 16, b"ic11": 32, b"ic05": 32, b"ic12": 64, b"ic07": 128,
    b"ic13": 256, b"ic08": 256, b"ic14": 512, b"ic09": 512, b"ic10": 1024,
}


def _icns_chunks() -> dict[bytes, bytes]:
    data = ICNS_PATH.read_bytes()
    assert data[:4] == b"icns"
    assert struct.unpack(">I", data[4:8])[0] == len(data)
    chunks: dict[bytes, bytes] = {}
    offset = 8
    while offset < len(data):
        ostype, length = struct.unpack(">4sI", data[offset:offset + 8])
        assert length >= 8
        chunks[ostype] = data[offset + 8:offset + length]
        offset += length
    return chunks


def _decode_argb(payload: bytes, size: int) -> QImage:
    """Decode an ``ARGB`` icns payload (PackBits-compressed planar channels)."""
    assert payload[:4] == b"ARGB"
    out = bytearray()
    i = 4
    while i < len(payload):
        n = payload[i]
        if n < 0x80:
            out += payload[i + 1:i + 2 + n]
            i += n + 2
        else:
            out += payload[i + 1:i + 2] * (n - 125)
            i += 2
    plane = size * size
    assert len(out) == 4 * plane
    image = QImage(size, size, QImage.Format.Format_ARGB32)
    for y in range(size):
        for x in range(size):
            k = y * size + x
            image.setPixelColor(
                x, y, QColor(out[plane + k], out[2 * plane + k], out[3 * plane + k], out[k])
            )
    return image


def _render(svg_name: str, size: int) -> QImage:
    image = QImage(size, size, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    QSvgRenderer(str(IMAGES_DIR / svg_name)).render(painter, QRectF(0, 0, size, size))
    painter.end()
    return image


def _distance(a: QImage, b: QImage) -> int:
    total = 0
    for y in range(a.height()):
        for x in range(a.width()):
            ca, cb = a.pixelColor(x, y), b.pixelColor(x, y)
            total += abs(ca.red() - cb.red()) + abs(ca.green() - cb.green())
            total += abs(ca.blue() - cb.blue()) + abs(ca.alpha() - cb.alpha())
    return total


def _is_blue(c: QColor) -> bool:
    return c.alpha() == 255 and c.blue() > 200 and c.blue() - c.red() > 120


def _is_white(c: QColor) -> bool:
    return c.alpha() == 255 and min(c.red(), c.green(), c.blue()) > 235


def test_icns_contains_all_standard_sizes():
    chunks = _icns_chunks()
    missing = sorted(t.decode() for t in STANDARD_ICNS_TYPES if t not in chunks)
    assert missing == []
    for ostype, size in STANDARD_ICNS_TYPES.items():
        payload = chunks[ostype]
        if payload[:4] == b"ARGB":
            continue  # 16 and 32: decoded below
        image = QImage.fromData(payload, "PNG")
        assert not image.isNull(), ostype
        assert (image.width(), image.height()) == (size, size), ostype


def test_icns_16px_uses_small_artwork(qapp):
    icon16 = _decode_argb(_icns_chunks()[b"ic04"], 16)

    assert _is_blue(icon16.pixelColor(1, 8)), "baseplate edge should be blue"
    assert _is_white(icon16.pixelColor(2, 8)), "thick window frame should be white"
    assert _is_white(icon16.pixelColor(8, 6)), "transfer arrow should cross the centre"
    assert _is_blue(icon16.pixelColor(8, 8)), "gap between the arrows should be blue"

    small = _distance(icon16, _render("AppIcon-small.svg", 16))
    large = _distance(icon16, _render("AppIcon.svg", 16))
    assert small < large


def test_icns_large_sizes_use_full_artwork(qapp):
    icon128 = QImage.fromData(_icns_chunks()[b"ic07"], "PNG")
    assert _is_blue(icon128.pixelColor(64, 64))
    assert _is_white(icon128.pixelColor(64, 40)), "top divider segment should be present"
    assert icon128.pixelColor(2, 2).alpha() == 0, "grid margin should be transparent"


def test_tray_glyphs_identical_in_both_locations():
    for name in (
        "tray_icon.svg", "tray_icon.png", "tray_icon@2x.png",
        "tray_icon_white.svg", "tray_icon_white.png", "tray_icon_white@2x.png",
    ):
        assert (IMAGES_DIR / name).read_bytes() == (PACKAGE_ICONS_DIR / name).read_bytes(), name


def test_tray_png_sizes():
    for stem in ("tray_icon", "tray_icon_white"):
        assert QImage(str(IMAGES_DIR / f"{stem}.png")).size().width() == 22
        assert QImage(str(IMAGES_DIR / f"{stem}@2x.png")).size().width() == 44


def test_build_icons_renders_from_svg_sources():
    script = (REPO_ROOT / "scripts" / "build_icons.sh").read_text(encoding="utf-8")
    assert "render_icons.py" in script
    assert "iconutil -c icns" in script
    assert "sips" not in script
    renderer = (REPO_ROOT / "scripts" / "render_icons.py").read_text(encoding="utf-8")
    assert "QSvgRenderer" in renderer
    for svg in ("AppIcon.svg", "AppIcon-small.svg"):
        assert (IMAGES_DIR / svg).is_file()
        assert QSvgRenderer(str(IMAGES_DIR / svg)).isValid()
