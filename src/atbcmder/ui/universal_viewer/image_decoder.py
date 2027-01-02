"""Async image decoding helpers: Qt, then macOS CoreGraphics (CGImageSource), then Python libraries.

Provides:
- Pure ctypes wrapper around macOS CoreFoundation / ImageIO / CoreGraphics so
  HEIC, HEIF, Camera RAW (CR2/NEF/ARW/DNG/RAF/ORF/RW2), PSD, ICNS and multi-page
  TIFF images decode natively with guaranteed ``CFRelease``/``CG*Release`` cleanup.
- HEIC/HEIF, large Photoshop documents and RAW data through optional libraries where the
  system has no decoder.
- Multi-frame animation vs. multi-page static image inspection.
- ``QRunnable`` async decode worker guarded by generation + ``threading.Event``
  cancellation tokens.
"""
from __future__ import annotations

import ctypes
import ctypes.util
from dataclasses import dataclass, field
import functools
import importlib.util
import logging
import math
import os
import struct
import sys
import threading
from typing import Any, Callable, Optional

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QObject, QRect, QRunnable, QSize, Signal
from PySide6.QtGui import QColorSpace, QImage, QImageIOHandler, QImageReader, QTransform

from atbcmder.core.image_metadata import extract_image_metadata, has_exif_metadata

from .psd_layers import PSD_EXTENSIONS, PsdLayer, read_psd_layers
from .raw_preview import RAW_EXTENSIONS, EmbeddedJpeg, RawPreviews, find_raw_previews, open_jpeg, read_jpeg

try:
    from PIL import Image as PILImage
    HAS_PILLOW = True
except ImportError:  # pragma: no cover
    PILImage = None  # type: ignore[assignment]
    HAS_PILLOW = False

logger = logging.getLogger(__name__)

# Formats that Qt's built-in QImageReader frequently cannot decode on macOS
# without CoreGraphics ImageIO assistance.
CG_PREFERRED_EXTENSIONS: frozenset[str] = frozenset({
    ".heic", ".heif", ".avif",
    ".cr2", ".nef", ".arw", ".dng", ".raf", ".orf", ".rw2",
    ".psd", ".psb", ".icns",
})
#: Need the optional package ``pillow-heif`` where the system cannot decode them.
HEIF_EXTENSIONS: frozenset[str] = frozenset({".heic", ".heif"})

SVG_EXTENSIONS: frozenset[str] = frozenset({".svg", ".svgz"})
MULTI_PAGE_EXTENSIONS: frozenset[str] = frozenset({".tif", ".tiff", ".ico", ".icns"})

# Files larger than this threshold (or CG_PREFERRED_EXTENSIONS) decode off the GUI thread.
ASYNC_DECODE_THRESHOLD: int = 64 * 1024  # 64 KiB
MAX_DECODE_PIXELS: int = 178_956_970  # Pillow decompression-bomb safety cap
#: Embedded pictures up to this size are shown before anything else of a RAW file.
QUICK_RAW_PIXELS: int = 1_500_000
PREVIEW_MIN_PIXELS: int = 8_000_000  # Smaller images (< 32 MB decoded) always decode in full

# CoreGraphics bitmap info flags:
# kCGImageAlphaPremultipliedLast (1) | kCGBitmapByteOrder32Big (4 << 12)
# produces [R, G, B, A] bytes matching QImage.Format.Format_RGBA8888_Premultiplied.
_CG_BITMAP_INFO_RGBA_PREMUL: int = 1 | (4 << 12)


# ---------------------------------------------------------------------------
# macOS CoreGraphics / ImageIO ctypes bridge
# ---------------------------------------------------------------------------


class _CGPoint(ctypes.Structure):
    _fields_ = [("x", ctypes.c_double), ("y", ctypes.c_double)]


class _CGSize(ctypes.Structure):
    _fields_ = [("width", ctypes.c_double), ("height", ctypes.c_double)]


class _CGRect(ctypes.Structure):
    _fields_ = [("origin", _CGPoint), ("size", _CGSize)]


class _CoreGraphicsLibs:
    """Lazy loader for macOS CoreFoundation, ImageIO, and CoreGraphics symbols."""

    def __init__(self) -> None:
        self._loaded: bool = False
        self.available: bool = False
        self.cf: Any = None
        self.imageio: Any = None
        self.cg: Any = None

    def ensure_loaded(self) -> bool:
        if self._loaded:
            return self.available
        self._loaded = True
        if sys.platform != "darwin":
            return False
        try:
            cf_path = ctypes.util.find_library("CoreFoundation")
            io_path = ctypes.util.find_library("ImageIO")
            cg_path = ctypes.util.find_library("CoreGraphics")
            if not (cf_path and io_path and cg_path):
                return False

            cf = ctypes.CDLL(cf_path)
            imageio = ctypes.CDLL(io_path)
            cg = ctypes.CDLL(cg_path)

            # CoreFoundation
            cf.CFURLCreateFromFileSystemRepresentation.argtypes = [
                ctypes.c_void_p, ctypes.c_char_p, ctypes.c_long, ctypes.c_bool,
            ]
            cf.CFURLCreateFromFileSystemRepresentation.restype = ctypes.c_void_p
            cf.CFRelease.argtypes = [ctypes.c_void_p]
            cf.CFRelease.restype = None

            # ImageIO
            imageio.CGImageSourceCreateWithURL.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
            imageio.CGImageSourceCreateWithURL.restype = ctypes.c_void_p
            imageio.CGImageSourceGetCount.argtypes = [ctypes.c_void_p]
            imageio.CGImageSourceGetCount.restype = ctypes.c_size_t
            imageio.CGImageSourceCreateImageAtIndex.argtypes = [
                ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p,
            ]
            imageio.CGImageSourceCreateImageAtIndex.restype = ctypes.c_void_p

            # CoreGraphics
            cg.CGImageGetWidth.argtypes = [ctypes.c_void_p]
            cg.CGImageGetWidth.restype = ctypes.c_size_t
            cg.CGImageGetHeight.argtypes = [ctypes.c_void_p]
            cg.CGImageGetHeight.restype = ctypes.c_size_t
            cg.CGImageRelease.argtypes = [ctypes.c_void_p]
            cg.CGImageRelease.restype = None

            cg.CGColorSpaceCreateDeviceRGB.argtypes = []
            cg.CGColorSpaceCreateDeviceRGB.restype = ctypes.c_void_p
            cg.CGColorSpaceCreateWithName.argtypes = [ctypes.c_void_p]
            cg.CGColorSpaceCreateWithName.restype = ctypes.c_void_p
            cg.CGColorSpaceRelease.argtypes = [ctypes.c_void_p]
            cg.CGColorSpaceRelease.restype = None

            cg.CGBitmapContextCreate.argtypes = [
                ctypes.c_void_p, ctypes.c_size_t, ctypes.c_size_t,
                ctypes.c_size_t, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_uint32,
            ]
            cg.CGBitmapContextCreate.restype = ctypes.c_void_p
            cg.CGContextDrawImage.argtypes = [ctypes.c_void_p, _CGRect, ctypes.c_void_p]
            cg.CGContextDrawImage.restype = None
            cg.CGContextRelease.argtypes = [ctypes.c_void_p]
            cg.CGContextRelease.restype = None

            self.cf = cf
            self.imageio = imageio
            self.cg = cg
            self.available = True
        except Exception as exc:  # pragma: no cover - platform/framework guard
            logger.debug("CoreGraphics/ImageIO unavailable: %s", exc)
            self.available = False
        return self.available


    def target_color_space(self) -> Any:
        """The sRGB colour space, into which CoreGraphics converts an image's own colours."""
        try:
            return self.cg.CGColorSpaceCreateWithName(ctypes.c_void_p.in_dll(self.cg, "kCGColorSpaceSRGB"))
        except (AttributeError, ValueError):
            return None


_CG_LIBS = _CoreGraphicsLibs()


def _apply_exif_orientation(image: QImage, orientation: int) -> QImage:
    """Apply EXIF Orientation (1..8) transform to *image*."""
    if orientation == 2:
        return image.mirrored(True, False)
    if orientation == 3:
        return image.transformed(QTransform().rotate(180))
    if orientation == 4:
        return image.mirrored(False, True)
    if orientation == 5:
        return image.transformed(QTransform().rotate(90)).mirrored(True, False)
    if orientation == 6:
        return image.transformed(QTransform().rotate(90))
    if orientation == 7:
        return image.transformed(QTransform().rotate(270)).mirrored(True, False)
    if orientation == 8:
        return image.transformed(QTransform().rotate(270))
    return image


def get_coregraphics_page_count(filepath: str, *, libs: _CoreGraphicsLibs | None = None) -> int:
    """Return the image count reported by macOS ``CGImageSourceGetCount`` (0 if unavailable)."""
    bridge = libs or _CG_LIBS
    if not bridge.ensure_loaded():
        return 0
    cf_url = None
    source = None
    try:
        path_bytes = os.fsencode(os.path.abspath(filepath))
        cf_url = bridge.cf.CFURLCreateFromFileSystemRepresentation(
            None, path_bytes, len(path_bytes), False,
        )
        if not cf_url:
            return 0
        source = bridge.imageio.CGImageSourceCreateWithURL(cf_url, None)
        if not source:
            return 0
        return int(bridge.imageio.CGImageSourceGetCount(source))
    except Exception as exc:
        logger.debug("CGImageSourceGetCount failed for %s: %s", filepath, exc)
        return 0
    finally:
        if source:
            bridge.cf.CFRelease(source)
        if cf_url:
            bridge.cf.CFRelease(cf_url)


def decode_with_coregraphics(
    filepath: str,
    page_index: int = 0,
    *,
    libs: _CoreGraphicsLibs | None = None,
) -> tuple[Optional[QImage], int]:
    """Decode *filepath* (page *page_index*) via macOS CoreGraphics ``CGImageSource``.

    Returns ``(QImage | None, total_page_count)``. Every native CoreFoundation
    and CoreGraphics reference is released in ``finally`` so zero handles leak.
    """
    bridge = libs or _CG_LIBS
    if not bridge.ensure_loaded():
        return None, 0

    cf_url = None
    source = None
    cg_image = None
    color_space = None
    context = None

    try:
        path_bytes = os.fsencode(os.path.abspath(filepath))
        cf_url = bridge.cf.CFURLCreateFromFileSystemRepresentation(
            None, path_bytes, len(path_bytes), False,
        )
        if not cf_url:
            return None, 0

        source = bridge.imageio.CGImageSourceCreateWithURL(cf_url, None)
        if not source:
            return None, 0

        count = int(bridge.imageio.CGImageSourceGetCount(source))
        if count <= 0:
            return None, 0

        clamped_idx = max(0, min(page_index, count - 1))
        cg_image = bridge.imageio.CGImageSourceCreateImageAtIndex(source, clamped_idx, None)
        if not cg_image:
            return None, count

        width = int(bridge.cg.CGImageGetWidth(cg_image))
        height = int(bridge.cg.CGImageGetHeight(cg_image))
        if width <= 0 or height <= 0 or (width * height) > MAX_DECODE_PIXELS:
            return None, count

        named = getattr(bridge, "target_color_space", None)
        color_space = (named() if named else None) or bridge.cg.CGColorSpaceCreateDeviceRGB()
        if not color_space:
            return None, count

        bytes_per_row = width * 4
        buf = (ctypes.c_ubyte * (bytes_per_row * height))()
        context = bridge.cg.CGBitmapContextCreate(
            buf,
            width,
            height,
            8,
            bytes_per_row,
            color_space,
            _CG_BITMAP_INFO_RGBA_PREMUL,
        )
        if not context:
            return None, count

        rect = _CGRect(_CGPoint(0.0, 0.0), _CGSize(float(width), float(height)))
        bridge.cg.CGContextDrawImage(context, rect, cg_image)

        # Deep-copy into Qt-managed memory before releasing the ctypes buffer/context.
        raw_bytes = bytes(buf)
        qimg = QImage(
            raw_bytes,
            width,
            height,
            bytes_per_row,
            QImage.Format.Format_RGBA8888_Premultiplied,
        ).copy()
        if qimg.isNull():
            return None, count
        return qimg, count
    except Exception as exc:
        logger.debug("CoreGraphics decode failed for %s: %s", filepath, exc)
        return None, 0
    finally:
        if context:
            bridge.cg.CGContextRelease(context)
        if color_space:
            bridge.cg.CGColorSpaceRelease(color_space)
        if cg_image:
            bridge.cg.CGImageRelease(cg_image)
        if source:
            bridge.cf.CFRelease(source)
        if cf_url:
            bridge.cf.CFRelease(cf_url)


# ---------------------------------------------------------------------------
# Multi-frame / multi-page inspection & unified decode pipeline
# ---------------------------------------------------------------------------


def _pillow_frame_info(filepath: str) -> tuple[bool, int]:
    """Return ``(is_animated, n_frames)`` via Pillow, or ``(False, 1)`` on failure."""
    if not HAS_PILLOW or PILImage is None:
        return False, 1
    try:
        with PILImage.open(filepath) as img:
            n_frames = int(getattr(img, "n_frames", 1) or 1)
            fmt = (img.format or "").upper()
            # TIFF/ICO/ICNS are multi-page static containers, not playback animations.
            if fmt in {"TIFF", "ICO", "ICNS"}:
                return False, max(1, n_frames)
            is_anim = bool(getattr(img, "is_animated", False)) and n_frames > 1
            return is_anim, max(1, n_frames)
    except Exception:  # unreadable or unsupported by Pillow; fall back to single-frame default
        return False, 1


def inspect_image_frames(filepath: str) -> tuple[bool, int]:
    """Determine ``(is_animated, page_count)`` for *filepath*.

    Single-frame GIF/WebP files return ``(False, 1)`` so callers never spin up a
    ``QMovie`` for static images. Multi-page TIFF/ICO/ICNS files return
    ``(False, page_count)`` with ``page_count > 1``.
    """
    ext = os.path.splitext(filepath)[1].lower()
    if ext in SVG_EXTENSIONS:
        return False, 1

    reader = QImageReader(filepath)
    supports_anim = reader.supportsAnimation()
    qt_count = reader.imageCount()

    if ext in MULTI_PAGE_EXTENSIONS:
        count = qt_count if qt_count > 0 else 1
        if count <= 1:
            _, pil_count = _pillow_frame_info(filepath)
            count = max(count, pil_count)
        if count <= 1:
            cg_count = get_coregraphics_page_count(filepath)
            count = max(count, cg_count)
        return False, max(1, count)

    if supports_anim:
        if qt_count > 1:
            return True, qt_count
        if qt_count == 1:
            return False, 1
        # Some Qt plugins report imageCount() <= 0 for WebP/GIF; verify with Pillow.
        return _pillow_frame_info(filepath)

    if qt_count > 1:
        return False, qt_count

    if ext in CG_PREFERRED_EXTENSIONS:
        cg_count = get_coregraphics_page_count(filepath)
        if cg_count > 1:
            return False, cg_count

    return False, 1


def _pillow_to_qimage(picture: Any) -> QImage:
    """A copy of a Pillow image with its colour profile."""
    rgba = picture.convert("RGBA")
    image = QImage(rgba.tobytes("raw", "RGBA"), rgba.width, rgba.height, rgba.width * 4,
                   QImage.Format.Format_RGBA8888).copy()
    if picture.mode in {"RGB", "RGBA"} and (profile := picture.info.get("icc_profile")):
        image.setColorSpace(QColorSpace.fromIccProfile(QByteArray(profile)))
    return image


@functools.lru_cache(maxsize=1)
def _can_open_heif() -> bool:
    """Teach Pillow to open HEIC files, if the optional package for it is installed."""
    try:
        import pillow_heif  # type: ignore[import-not-found]
    except ImportError:
        return False
    pillow_heif.register_heif_opener()
    return True


def _decode_with_psd_tools(filepath: str) -> Optional[QImage]:
    """The flattened picture that Photoshop stores with the layers."""
    try:
        from psd_tools import PSDImage  # type: ignore[import-not-found]
        document = PSDImage.open(filepath)
        if document.width * document.height > MAX_DECODE_PIXELS:
            return None
        picture = document.topil()
        return _pillow_to_qimage(picture) if picture is not None else None
    except Exception as exc:  # not installed, a damaged file, or a colour mode it does not know
        logger.debug("psd-tools decode failed for %s: %s", filepath, exc)
        return None


def _develop_with_rawpy(filepath: str, exif_rotate: bool) -> Optional[QImage]:
    """Develop RAW data with the optional package ``rawpy``."""
    try:
        import rawpy  # type: ignore[import-not-found]
        options: dict[str, Any] = {} if exif_rotate else {"user_flip": 0}
        with rawpy.imread(filepath) as raw:
            if raw.sizes.width * raw.sizes.height > MAX_DECODE_PIXELS:
                return None
            pixels = raw.postprocess(use_camera_wb=True, output_bps=8, **options)
    except Exception as exc:  # not installed, or LibRaw does not know the camera
        logger.debug("rawpy decode failed for %s: %s", filepath, exc)
        return None
    height, width = pixels.shape[:2]
    return QImage(pixels.tobytes(), width, height, width * 3, QImage.Format.Format_RGB888).copy()


def _decode_with_pillow(filepath: str, page_index: int = 0) -> tuple[Optional[QImage], int]:
    """Fallback decoder via Pillow (useful for multi-page TIFF/ICO/PSD when Qt fails)."""
    if not HAS_PILLOW or PILImage is None:
        return None, 0
    if os.path.splitext(filepath)[1].lower() in HEIF_EXTENSIONS and not _can_open_heif():
        return None, 0
    try:
        with PILImage.open(filepath) as img:
            n_frames = max(1, int(getattr(img, "n_frames", 1) or 1))
            if page_index > 0 and page_index < n_frames:
                img.seek(page_index)
            if (img.width * img.height) > MAX_DECODE_PIXELS:
                return None, n_frames
            qimg = _pillow_to_qimage(img)
            if qimg.isNull():
                return None, n_frames
            return qimg, n_frames
    except Exception as exc:
        logger.debug("Pillow decode failed for %s: %s", filepath, exc)
        return None, 0


@dataclass
class ImageDecodeResult:
    """Outcome of decoding a single image or image page."""

    filepath: str
    page_index: int = 0
    page_count: int = 1
    image: Optional[QImage] = None
    metadata: dict[str, Any] = field(default_factory=dict)
    decoder: str = "none"
    error: str = ""
    # Size of the whole image when ``image`` is a reduced preview, else None.
    full_size: Optional[QSize] = None
    #: Layers of a Photoshop file.
    layers: list[PsdLayer] = field(default_factory=list)
    #: The optional package that could decode the file, if nothing else can.
    missing_package: str = ""

    @property
    def is_embedded(self) -> bool:
        """True if this is the picture a camera stored in a RAW file, not the RAW data."""
        return self.decoder == EMBEDDED_DECODER


#: ``decoder`` of pictures taken out of RAW files.
EMBEDDED_DECODER = "embedded"


def to_srgb(image: QImage) -> tuple[QImage, str]:
    """Convert *image* from the colour profile in its file to sRGB; also return the profile's name.

    Images without a profile, and those whose profile Qt cannot use, stay as they are.
    """
    space = image.colorSpace()
    srgb = QColorSpace(QColorSpace.NamedColorSpace.SRgb)
    if not space.isValid() or space == srgb:
        return image, ""
    if image.format() == getattr(QImage.Format, "Format_CMYK8888", None):  # since Qt 6.8
        converted = image.convertedToColorSpace(srgb, QImage.Format.Format_RGB32)
    else:
        converted = image.convertedToColorSpace(srgb)
    if converted.isNull():
        logger.debug("Cannot convert from colour profile %s", space.description())
        return image, ""
    return converted, space.description()


def can_develop_raw() -> bool:
    """True if something on this system can decode RAW data itself."""
    return _CG_LIBS.ensure_loaded() or importlib.util.find_spec("rawpy") is not None


def _read_layers(filepath: str, ext: str) -> list[PsdLayer]:
    if ext not in PSD_EXTENSIONS:
        return []
    try:
        return read_psd_layers(filepath)
    except (OSError, ValueError) as exc:
        logger.debug("Cannot read the layers of %s: %s", filepath, exc)
        return []


def _raw_previews(filepath: str) -> RawPreviews:
    try:
        return find_raw_previews(filepath)
    except (OSError, struct.error) as exc:
        logger.debug("No embedded picture in %s: %s", filepath, exc)
        return RawPreviews()


def _read_embedded(
    filepath: str, previews: RawPreviews, picture: EmbeddedJpeg, exif_rotate: bool, bounds: Optional[QSize],
) -> tuple[Optional[QImage], QSize]:
    """Decode an embedded picture; also return its upright full size."""
    buffer = QBuffer()
    buffer.setData(QByteArray(read_jpeg(filepath, picture)))
    buffer.open(QIODevice.OpenModeFlag.ReadOnly)
    reader = QImageReader(buffer, b"jpeg")
    own = previews.orientation is None
    reader.setAutoTransform(exif_rotate and own)
    full = QSize(picture.width, picture.height)
    turned = own and bool(reader.transformation() & QImageIOHandler.Transformation.TransformationRotate90)
    if not own:
        turned = (previews.orientation or 1) >= 5
    if bounds is not None and (reduced := preview_size(full, bounds)) is not None:
        reader.setScaledSize(reduced)
    image = reader.read()
    if image.isNull():
        return None, full
    if exif_rotate and not own:
        image = _apply_exif_orientation(image, previews.orientation or 1)
    return image, full.transposed() if exif_rotate and turned else full


def _crop_to_shape(image: QImage, shape: QSize) -> QImage:
    """Cut off the black bars that cameras add to thumbnails of another shape."""
    width, height = image.width(), image.height()
    wanted = shape.width() / shape.height()
    if abs(width / height / wanted - 1) < 0.02:
        return image
    if width / height > wanted:
        width = max(1, round(height * wanted))
    else:
        height = max(1, round(width / wanted))
    return image.copy(QRect((image.width() - width) // 2, (image.height() - height) // 2, width, height))


def quick_raw_preview(filepath: str, *, exif_rotate: bool = True) -> Optional[ImageDecodeResult]:
    """A small picture from a RAW file within milliseconds, or None if there is none.

    ``full_size`` is that of the picture which :func:`decode_image_page` shows.
    """
    previews = _raw_previews(filepath)
    best, quick = previews.best, previews.quick(QUICK_RAW_PIXELS)
    if best is None or quick is None:
        return None
    image, size = _read_embedded(filepath, previews, quick, exif_rotate, None)
    if image is None:
        return None
    if quick is not best:
        size = QSize(best.width, best.height)
        if (image.width() > image.height()) != (size.width() > size.height()):
            size.transpose()
        image = _crop_to_shape(image, size)
    return ImageDecodeResult(filepath, image=to_srgb(image)[0], decoder=EMBEDDED_DECODER, full_size=size)


def preview_size(full: QSize, bounds: QSize) -> Optional[QSize]:
    """Return the reduced size that still fills *bounds*, or None to decode in full.

    *bounds* is in physical pixels. The result also covers the image turned by 90°,
    so rotating a fitted image never needs more pixels than the preview has.
    """
    w, h, bw, bh = full.width(), full.height(), bounds.width(), bounds.height()
    if min(w, h, bw, bh) <= 0 or w * h < PREVIEW_MIN_PIXELS:
        return None
    ratio = max(min(bw / w, bh / h), min(bw / h, bh / w))
    if ratio * ratio > 0.5:  # Too little saved to be worth a second decode on zoom.
        return None
    return QSize(math.ceil(w * ratio), math.ceil(h * ratio))


def _request_preview(reader: QImageReader, bounds: QSize, exif_rotate: bool) -> Optional[QSize]:
    """Make *reader* decode a preview for *bounds*; return the upright full size if it will."""
    full = reader.size()
    reduced = preview_size(full, bounds)
    if reduced is None:
        return None
    reader.setScaledSize(reduced)
    quarter_turn = QImageIOHandler.Transformation.TransformationRotate90
    if exif_rotate and reader.transformation() & quarter_turn:
        return full.transposed()
    return full


def decode_image_page(
    filepath: str,
    page_index: int = 0,
    *,
    exif_rotate: bool = True,
    cancel_check: Callable[[], bool] | None = None,
    preview_bounds: Optional[QSize] = None,
    develop_raw: bool = False,
) -> ImageDecodeResult:
    """Decode *filepath* at *page_index* using QImageReader → CoreGraphics → Pillow.

    Of a RAW file this is the largest picture the camera stored in it. *develop_raw* asks
    for the RAW data instead, which takes much longer.

    With *preview_bounds* (physical pixels), a large single-page image that Qt can read
    is decoded only as big as needed to fill those bounds; ``full_size`` is then set.
    """
    if cancel_check and cancel_check():
        return ImageDecodeResult(filepath=filepath, page_index=page_index, error="cancelled")

    ext = os.path.splitext(filepath)[1].lower()
    image: Optional[QImage] = None
    page_count = 1
    decoder = "none"
    full_size: Optional[QSize] = None
    picture: Optional[EmbeddedJpeg] = None

    if ext in RAW_EXTENSIONS and not develop_raw:
        previews = _raw_previews(filepath)
        if (picture := previews.best) is not None:
            image, upright = _read_embedded(filepath, previews, picture, exif_rotate, preview_bounds)
            if image is not None:
                decoder = EMBEDDED_DECODER
                full_size = upright if upright != image.size() else None

    # 1. Primary Qt decoder (unless format is known to require CoreGraphics)
    if ext not in CG_PREFERRED_EXTENSIONS:
        reader = QImageReader(filepath)
        reader.setAutoTransform(exif_rotate)
        qt_count = reader.imageCount()
        if qt_count > 1:
            page_count = qt_count
        if page_index > 0:
            if reader.jumpToImage(page_index):
                img = reader.read()
                if not img.isNull():
                    image = img
                    decoder = "qt"
        else:
            requested = None
            if preview_bounds is not None and page_count == 1:
                requested = _request_preview(reader, preview_bounds, exif_rotate)
            img = reader.read()
            if not img.isNull():
                image = img
                decoder = "qt"
                full_size = requested

    if cancel_check and cancel_check():
        return ImageDecodeResult(filepath=filepath, page_index=page_index, error="cancelled")

    # 2. macOS CoreGraphics (CGImageSource) fallback for HEIC/HEIF/RAW/PSD/TIFF/ICO
    if image is None:
        cg_img, cg_count = decode_with_coregraphics(filepath, page_index)
        if cg_count > 0:
            page_count = max(page_count, cg_count)
        if cg_img is not None and not cg_img.isNull():
            image = cg_img
            decoder = "coregraphics"

    if cancel_check and cancel_check():
        return ImageDecodeResult(filepath=filepath, page_index=page_index, error="cancelled")

    if image is None and ext in RAW_EXTENSIONS and (develop_raw or picture is None):
        image = _develop_with_rawpy(filepath, exif_rotate)
        if image is not None:
            decoder = "rawpy"

    # 3. Pillow fallback (e.g. multi-page TIFF/ICO on environments where Qt/CG cannot seek)
    if image is None:
        pil_img, pil_count = _decode_with_pillow(filepath, page_index)
        if pil_count > 0:
            page_count = max(page_count, pil_count)
        if pil_img is not None and not pil_img.isNull():
            image = pil_img
            decoder = "pillow"
    if image is None and ext in PSD_EXTENSIONS:
        image = _decode_with_psd_tools(filepath)
        if image is not None:
            decoder = "psd-tools"

    if cancel_check and cancel_check():
        return ImageDecodeResult(filepath=filepath, page_index=page_index, error="cancelled")

    # Ensure accurate multi-page count for TIFF/ICO/ICNS even when Qt decoded page 0
    if page_count <= 1 and ext in MULTI_PAGE_EXTENSIONS:
        _, detected_pages = inspect_image_frames(filepath)
        page_count = max(page_count, detected_pages)

    if image is None or image.isNull():
        return ImageDecodeResult(
            filepath=filepath,
            page_index=page_index,
            page_count=max(1, page_count),
            image=None,
            decoder="none",
            error="decode_failed",
            missing_package="pillow-heif" if ext in HEIF_EXTENSIONS and not _can_open_heif() else "",
        )

    shown_size = full_size or image.size()
    metadata = extract_image_metadata(filepath, width=shown_size.width(), height=shown_size.height())
    if decoder == EMBEDDED_DECODER and picture is not None:
        if not has_exif_metadata(metadata):  # not a TIFF file; the picture has a copy of the data
            metadata = extract_image_metadata(filepath, source=open_jpeg(filepath, picture))
        metadata["Format"] = ext[1:].upper()
        metadata["Size"] = f"{shown_size.width()} x {shown_size.height()}"
    image, profile = to_srgb(image)
    if profile:
        metadata["ICC Profile"] = profile

    # Apply EXIF orientation for non-Qt decoders when requested
    if exif_rotate and decoder not in ("qt", "rawpy", EMBEDDED_DECODER):
        raw_orient = metadata.get("Orientation")
        try:
            orient_int = int(raw_orient) if raw_orient is not None else 1
        except (TypeError, ValueError):
            orient_int = 1
        if 2 <= orient_int <= 8:
            image = _apply_exif_orientation(image, orient_int)

    return ImageDecodeResult(
        filepath=filepath,
        page_index=max(0, min(page_index, max(1, page_count) - 1)),
        page_count=max(1, page_count),
        image=image,
        metadata=metadata,
        decoder=decoder,
        error="",
        full_size=full_size,
        layers=_read_layers(filepath, ext),
    )


class ImageDecodeSignals(QObject):
    """Qt signal carrier for :class:`ImageDecodeRunnable`."""

    finished = Signal(int, object)  # (generation, ImageDecodeResult)


class ImageDecodeRunnable(QRunnable):
    """Pool task that decodes an image off the GUI thread with cooperative cancellation."""

    def __init__(
        self,
        filepath: str,
        generation: int,
        cancel_event: threading.Event,
        *,
        page_index: int = 0,
        exif_rotate: bool = True,
        preview_bounds: Optional[QSize] = None,
        develop_raw: bool = False,
    ) -> None:
        super().__init__()
        self.setAutoDelete(True)
        self._develop_raw = develop_raw
        self.signals = ImageDecodeSignals()
        self._filepath = filepath
        self._generation = generation
        self._cancel = cancel_event
        self._page_index = page_index
        self._exif_rotate = exif_rotate
        self._preview_bounds = preview_bounds

    def run(self) -> None:
        if self._cancel.is_set():
            return
        result = decode_image_page(
            self._filepath,
            self._page_index,
            exif_rotate=self._exif_rotate,
            cancel_check=self._cancel.is_set,
            preview_bounds=self._preview_bounds,
            develop_raw=self._develop_raw,
        )
        if self._cancel.is_set():
            return
        try:
            self.signals.finished.emit(self._generation, result)
        except RuntimeError:
            pass
