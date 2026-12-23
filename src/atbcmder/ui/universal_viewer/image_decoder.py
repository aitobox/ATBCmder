"""Async image decoding helpers with macOS CoreGraphics (CGImageSource) fallback.

Provides:
- Pure ctypes wrapper around macOS CoreFoundation / ImageIO / CoreGraphics so
  HEIC, HEIF, Camera RAW (CR2/NEF/ARW/DNG/RAF/ORF/RW2), PSD, ICNS and multi-page
  TIFF images decode natively with guaranteed ``CFRelease``/``CG*Release`` cleanup.
- Multi-frame animation vs. multi-page static image inspection.
- ``QRunnable`` async decode worker guarded by generation + ``threading.Event``
  cancellation tokens.
"""
from __future__ import annotations

import ctypes
import ctypes.util
from dataclasses import dataclass, field
import logging
import math
import os
import sys
import threading
from typing import Any, Callable, Optional

from PySide6.QtCore import QObject, QRunnable, QSize, Signal
from PySide6.QtGui import QImage, QImageIOHandler, QImageReader, QTransform

from atbcmder.core.image_metadata import extract_image_metadata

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
    ".heic", ".heif",
    ".cr2", ".nef", ".arw", ".dng", ".raf", ".orf", ".rw2",
    ".psd", ".icns",
})

SVG_EXTENSIONS: frozenset[str] = frozenset({".svg", ".svgz"})
MULTI_PAGE_EXTENSIONS: frozenset[str] = frozenset({".tif", ".tiff", ".ico", ".icns"})

# Files larger than this threshold (or CG_PREFERRED_EXTENSIONS) decode off the GUI thread.
ASYNC_DECODE_THRESHOLD: int = 64 * 1024  # 64 KiB
MAX_DECODE_PIXELS: int = 178_956_970  # Pillow decompression-bomb safety cap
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

        color_space = bridge.cg.CGColorSpaceCreateDeviceRGB()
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


def _decode_with_pillow(filepath: str, page_index: int = 0) -> tuple[Optional[QImage], int]:
    """Fallback decoder via Pillow (useful for multi-page TIFF/ICO/PSD when Qt fails)."""
    if not HAS_PILLOW or PILImage is None:
        return None, 0
    try:
        with PILImage.open(filepath) as img:
            n_frames = max(1, int(getattr(img, "n_frames", 1) or 1))
            if page_index > 0 and page_index < n_frames:
                img.seek(page_index)
            if (img.width * img.height) > MAX_DECODE_PIXELS:
                return None, n_frames
            rgba = img.convert("RGBA")
            raw = rgba.tobytes("raw", "RGBA")
            qimg = QImage(raw, rgba.width, rgba.height, rgba.width * 4, QImage.Format.Format_RGBA8888).copy()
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
) -> ImageDecodeResult:
    """Decode *filepath* at *page_index* using QImageReader → CoreGraphics → Pillow.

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

    # 3. Pillow fallback (e.g. multi-page TIFF/ICO on environments where Qt/CG cannot seek)
    if image is None:
        pil_img, pil_count = _decode_with_pillow(filepath, page_index)
        if pil_count > 0:
            page_count = max(page_count, pil_count)
        if pil_img is not None and not pil_img.isNull():
            image = pil_img
            decoder = "pillow"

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
        )

    shown_size = full_size or image.size()
    metadata = extract_image_metadata(filepath, width=shown_size.width(), height=shown_size.height())

    # Apply EXIF orientation for non-Qt decoders when requested
    if exif_rotate and decoder != "qt":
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
    ) -> None:
        super().__init__()
        self.setAutoDelete(True)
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
        )
        if self._cancel.is_set():
            return
        try:
            self.signals.finished.emit(self._generation, result)
        except RuntimeError:
            pass
