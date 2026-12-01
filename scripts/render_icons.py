"""Render the ATBCmder icon artwork from its SVG sources with Qt's QSvgRenderer.

Manual-only helper invoked by ``scripts/build_icons.sh`` (never by packaging or CI
scripts, see #184). It writes a macOS ``.iconset`` directory for ``iconutil`` and
regenerates the derived PNG branding assets:

* ``resource/images/IconComposer-iOS-Default-1024x1024@1x.png`` and ``-256.png``
* ``resource/images/logo.png`` (icon plus "ATBCmder" wordmark)
* ``tray_icon*.png`` at 1x/2x, copied with their SVGs into
  ``src/atbcmder/resources/icons/`` so both locations stay byte-identical.

Usage: ``python scripts/render_icons.py <iconset_dir>``
"""

import os
import shutil
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QGuiApplication, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

REPO_ROOT = Path(__file__).resolve().parent.parent
IMAGES_DIR = REPO_ROOT / "resource" / "images"
PACKAGE_ICONS_DIR = REPO_ROOT / "src" / "atbcmder" / "resources" / "icons"

LARGE_SVG = IMAGES_DIR / "AppIcon.svg"
SMALL_SVG = IMAGES_DIR / "AppIcon-small.svg"

# iconset file name -> (pixel size, source artwork). 16px, 16@2x and 32px use the
# simplified artwork, which stays legible where the full design turns to mush.
ICONSET: dict[str, tuple[int, Path]] = {
    "icon_16x16.png": (16, SMALL_SVG),
    "icon_16x16@2x.png": (32, SMALL_SVG),
    "icon_32x32.png": (32, SMALL_SVG),
    "icon_32x32@2x.png": (64, LARGE_SVG),
    "icon_128x128.png": (128, LARGE_SVG),
    "icon_128x128@2x.png": (256, LARGE_SVG),
    "icon_256x256.png": (256, LARGE_SVG),
    "icon_256x256@2x.png": (512, LARGE_SVG),
    "icon_512x512.png": (512, LARGE_SVG),
    "icon_512x512@2x.png": (1024, LARGE_SVG),
}

TRAY_GLYPHS = ("tray_icon", "tray_icon_white")
TRAY_SIZE = 22
WORDMARK = "ATBCmder"
WORDMARK_COLOR = QColor("#1E3A8A")


def render_svg(svg_path: Path, size: int) -> QImage:
    """Rasterise *svg_path* into a transparent, antialiased *size* x *size* image."""
    renderer = QSvgRenderer(str(svg_path))
    if not renderer.isValid():
        raise ValueError(f"Invalid SVG: {svg_path}")
    image = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    renderer.render(painter, QRectF(0, 0, size, size))
    painter.end()
    return image


def save_png(image: QImage, path: Path) -> None:
    """Save *image* as PNG, raising instead of failing silently."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if not image.save(str(path), "PNG"):
        raise OSError(f"Failed to write {path}")


def render_iconset(iconset_dir: Path) -> None:
    """Write every standard macOS iconset representation into *iconset_dir*."""
    for name, (size, source) in ICONSET.items():
        save_png(render_svg(source, size), iconset_dir / name)


def render_logo(path: Path, size: int = 1024) -> None:
    """Compose the icon above the "ATBCmder" wordmark on a transparent canvas."""
    image = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)

    icon_size = round(size * 0.68)
    icon_top = round(size * 0.04)
    QSvgRenderer(str(LARGE_SVG)).render(
        painter, QRectF((size - icon_size) / 2, icon_top, icon_size, icon_size)
    )

    font = QFont()
    font.setFamilies([".AppleSystemUIFont", "Helvetica Neue", "Arial"])
    font.setPixelSize(round(size * 0.13))
    font.setWeight(QFont.Weight.DemiBold)
    painter.setFont(font)
    painter.setPen(WORDMARK_COLOR)
    text_top = icon_top + icon_size + round(size * 0.02)
    painter.drawText(
        QRectF(0, text_top, size, size - text_top - round(size * 0.04)),
        int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter),
        WORDMARK,
    )
    painter.end()
    save_png(image, path)


def render_branding_assets() -> None:
    """Regenerate the derived PNGs and sync the tray glyphs into the package."""
    save_png(render_svg(LARGE_SVG, 1024), IMAGES_DIR / "IconComposer-iOS-Default-1024x1024@1x.png")
    save_png(render_svg(LARGE_SVG, 256), IMAGES_DIR / "IconComposer-iOS-Default-256.png")
    render_logo(IMAGES_DIR / "logo.png")

    for glyph in TRAY_GLYPHS:
        svg = IMAGES_DIR / f"{glyph}.svg"
        save_png(render_svg(svg, TRAY_SIZE), IMAGES_DIR / f"{glyph}.png")
        save_png(render_svg(svg, TRAY_SIZE * 2), IMAGES_DIR / f"{glyph}@2x.png")
        for name in (f"{glyph}.svg", f"{glyph}.png", f"{glyph}@2x.png"):
            shutil.copyfile(IMAGES_DIR / name, PACKAGE_ICONS_DIR / name)


def main(argv: list[str]) -> int:
    """Render the iconset into ``argv[1]`` and refresh the branding assets."""
    if len(argv) != 2:
        print(f"Usage: {argv[0]} <iconset_dir>", file=sys.stderr)
        return 2
    _app = QGuiApplication.instance() or QGuiApplication([])
    render_iconset(Path(argv[1]))
    render_branding_assets()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
