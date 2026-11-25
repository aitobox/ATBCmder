"""Image enhancement and inpainting tools using Pillow and native macOS CoreImage.

Replaces heavy OpenCV (cv2) dependency with lightweight, high-performance
Pillow operations and platform-native CoreImage filters.
"""
from __future__ import annotations

import numpy as np
from PIL import Image, ImageEnhance, ImageFilter, ImageOps
from PySide6.QtGui import QImage

def qimage_to_cv(qimage: QImage) -> np.ndarray:
    """Converts a QImage into an RGB or RGBA numpy array, preserving alpha channel if present.

    Safely accounts for Qt scanline padding (bytesPerLine) when image width
    is not aligned to 4-byte boundaries.
    """
    if qimage.isNull():
        raise ValueError("Cannot convert null QImage")
    if qimage.hasAlphaChannel():
        qimg = qimage.convertToFormat(QImage.Format.Format_RGBA8888)
        width = qimg.width()
        height = qimg.height()
        bpl = qimg.bytesPerLine()
        raw = np.frombuffer(qimg.bits(), np.uint8)
        return raw.reshape((height, bpl))[:, :width * 4].reshape((height, width, 4)).copy()
    else:
        qimg = qimage.convertToFormat(QImage.Format.Format_RGB888)
        width = qimg.width()
        height = qimg.height()
        bpl = qimg.bytesPerLine()
        raw = np.frombuffer(qimg.bits(), np.uint8)
        return raw.reshape((height, bpl))[:, :width * 3].reshape((height, width, 3)).copy()


def cv_to_qimage(mat: np.ndarray) -> QImage:
    """Converts a numpy array (Grayscale, RGB, or RGBA) into a QImage."""
    if len(mat.shape) == 2:
        # Grayscale
        height, width = mat.shape
        bytes_per_line = width
        mat_cont = np.ascontiguousarray(mat)
        return QImage(mat_cont.data, width, height, bytes_per_line, QImage.Format.Format_Grayscale8).copy()
    elif len(mat.shape) == 3:
        height, width, channel = mat.shape
        mat_cont = np.ascontiguousarray(mat)
        if channel == 4:
            bytes_per_line = 4 * width
            return QImage(mat_cont.data, width, height, bytes_per_line, QImage.Format.Format_RGBA8888).copy()
        elif channel == 3:
            bytes_per_line = 3 * width
            return QImage(mat_cont.data, width, height, bytes_per_line, QImage.Format.Format_RGB888).copy()
    raise ValueError(f"Unsupported image shape for conversion: {mat.shape}")


def text_contrast_enhance(mat: np.ndarray, intensity: float = 0.6) -> np.ndarray:
    """Enhances document contrast and sharpness with adjustable intensity (0.0 to 1.0)."""
    has_alpha = (len(mat.shape) == 3 and mat.shape[2] == 4)
    rgb = mat[:, :, :3] if has_alpha else mat
    img = Image.fromarray(rgb)

    cutoff = max(1, int(1 + intensity * 4))
    contrast_img = ImageOps.autocontrast(img, cutoff=cutoff)
    contrast_img = ImageEnhance.Contrast(contrast_img).enhance(1.0 + intensity * 1.2)
    contrast_img = ImageEnhance.Sharpness(contrast_img).enhance(1.0 + intensity * 0.6)

    blended = Image.blend(img, contrast_img, min(1.0, max(0.0, intensity)))
    result = np.array(blended)

    if has_alpha:
        return np.dstack([result, mat[:, :, 3]])
    return result


def text_bw_document(mat: np.ndarray) -> np.ndarray:
    """Converts a photo of a document into a clean black and white scan eliminating shadows."""
    has_alpha = (len(mat.shape) == 3 and mat.shape[2] == 4)
    rgb = mat[:, :, :3] if has_alpha else mat
    img = Image.fromarray(rgb).convert("L")

    # Adaptive background illumination estimation
    bg = img.filter(ImageFilter.GaussianBlur(radius=10))
    gray_arr = np.array(img, dtype=np.int16)
    bg_arr = np.array(bg, dtype=np.int16)

    # Local threshold difference
    bw = np.where((gray_arr - bg_arr) > -8, 255, 0).astype(np.uint8)
    bw_rgb = np.stack([bw, bw, bw], axis=-1)

    if has_alpha:
        return np.dstack([bw_rgb, mat[:, :, 3]])
    return bw_rgb


def soft_enhance(mat: np.ndarray, intensity: float = 0.6) -> np.ndarray:
    """Smooths out noise while retaining edges with gentle brightness and contrast tuning."""
    has_alpha = (len(mat.shape) == 3 and mat.shape[2] == 4)
    rgb = mat[:, :, :3] if has_alpha else mat
    img = Image.fromarray(rgb)

    smoothed = img.filter(ImageFilter.SMOOTH_MORE)
    enhanced = ImageEnhance.Brightness(smoothed).enhance(1.0 + 0.05 * intensity)
    enhanced = ImageEnhance.Contrast(enhanced).enhance(1.0 + 0.08 * intensity)

    blended = Image.blend(img, enhanced, min(1.0, max(0.0, intensity)))
    result = np.array(blended)

    if has_alpha:
        return np.dstack([result, mat[:, :, 3]])
    return result


def portrait_beautify(mat: np.ndarray, intensity: float = 0.6) -> np.ndarray:
    """Portrait beautification: smooths skin tones and enhances facial edge details."""
    has_alpha = (len(mat.shape) == 3 and mat.shape[2] == 4)
    rgb = mat[:, :, :3] if has_alpha else mat
    img = Image.fromarray(rgb)

    # Smooth skin
    smooth1 = img.filter(ImageFilter.SMOOTH_MORE)
    smooth2 = smooth1.filter(ImageFilter.GaussianBlur(radius=int(1 + intensity * 2)))

    # Detail recovery via unsharp mask
    detail = img.filter(ImageFilter.UnsharpMask(radius=1.5, percent=int(80 + intensity * 50), threshold=3))

    beauty = Image.blend(smooth2, detail, 0.5)
    beauty = ImageEnhance.Color(beauty).enhance(1.0 + 0.05 * intensity)
    beauty = ImageEnhance.Brightness(beauty).enhance(1.0 + 0.03 * intensity)

    blended = Image.blend(img, beauty, min(1.0, max(0.0, intensity)))
    result = np.array(blended)

    if has_alpha:
        return np.dstack([result, mat[:, :, 3]])
    return result


def hd_upscale_lanczos(mat: np.ndarray) -> np.ndarray:
    """2x Upscale using Lanczos interpolation followed by unsharp masking for edge crispness."""
    img = Image.fromarray(mat)
    w, h = img.size
    upscaled = img.resize((w * 2, h * 2), Image.Resampling.LANCZOS)
    unsharp = ImageFilter.UnsharpMask(radius=1.2, percent=110, threshold=2)
    if upscaled.mode == "RGBA":
        # Sharpen colour only; sharpening alpha creates halos on transparent edges.
        r, g, b, a = upscaled.split()
        rgb = Image.merge("RGB", (r, g, b)).filter(unsharp)
        r, g, b = rgb.split()
        return np.array(Image.merge("RGBA", (r, g, b, a)))
    return np.array(upscaled.filter(unsharp))


def inpaint_mask(mat: np.ndarray, mask: np.ndarray, radius: int = 3) -> np.ndarray:
    """Inpaints regions marked in the binary mask (255=inpaint, 0=keep).

    Uses multi-scale harmonic diffusion from boundary pixels inward.
    """
    is_gray = (mat.ndim == 2)
    has_alpha = (mat.ndim == 3 and mat.shape[2] == 4)
    if is_gray:
        rgb = np.stack([mat, mat, mat], axis=-1)
    elif has_alpha:
        rgb = mat[:, :, :3]
    else:
        rgb = mat
    h, w = rgb.shape[:2]

    if len(mask.shape) == 3:
        mask_2d = mask[:, :, 0]
    else:
        mask_2d = mask

    if mask_2d.shape[:2] != (h, w):
        mask_img = Image.fromarray(mask_2d).resize((w, h), Image.Resampling.NEAREST)
        mask_2d = np.array(mask_img)

    bin_mask = (mask_2d > 10).astype(np.float32)
    if not np.any(bin_mask):
        return mat

    inv_mask = 1.0 - bin_mask
    mask_3d = bin_mask[:, :, np.newaxis]
    inv_mask_3d = inv_mask[:, :, np.newaxis]

    current = rgb.astype(np.float32)
    # Normalized convolution: seed masked pixels from unmasked neighbours only,
    # so watermark pixels contribute zero weight. Widen until every pixel is reached.
    known = current * inv_mask_3d
    known_w = inv_mask.copy()
    filled = inv_mask > 0
    for blur_radius in [radius * 2, radius * 4, radius * 8, radius * 16, radius * 32]:
        if filled.all():
            break
        k_img = Image.fromarray(np.clip(known, 0, 255).astype(np.uint8))
        b_known = np.array(k_img.filter(ImageFilter.BoxBlur(blur_radius))).astype(np.float32)
        w_img = Image.fromarray((known_w * 255).astype(np.uint8))
        b_w = np.array(w_img.filter(ImageFilter.BoxBlur(blur_radius))).astype(np.float32)[:, :, np.newaxis] / 255.0
        # b_known was blurred from premultiplied colour (<=255 scaled by weight)
        fill = b_known / np.maximum(b_w, 0.01)
        newly = (~filled)[:, :, np.newaxis] & (b_w > 0.01)
        current = np.where(newly, fill, current)
        known = np.where(newly, fill, known)
        known_w = np.where(newly[:, :, 0], 1.0, known_w).astype(np.float32)
        filled = filled | newly[:, :, 0]
    inv_mask = 1.0 - bin_mask
    inv_mask_3d = inv_mask[:, :, np.newaxis]
    for blur_radius in [radius * 3, radius * 2, radius, max(1, radius // 2)]:
        pil_img = Image.fromarray(np.clip(current, 0, 255).astype(np.uint8))
        blurred = np.array(pil_img.filter(ImageFilter.BoxBlur(blur_radius))).astype(np.float32)
        current = current * inv_mask_3d + blurred * mask_3d

    inpainted_rgb = np.clip(current, 0, 255).astype(np.uint8)
    if is_gray:
        return inpainted_rgb[:, :, 0]
    if has_alpha:
        return np.dstack([inpainted_rgb, mat[:, :, 3]])
    return inpainted_rgb


def inpaint_smart_rect(mat: np.ndarray, rect: tuple[int, int, int, int], radius: int = 3) -> np.ndarray:
    """Automatically detects high-contrast watermark strokes within a bounding box (x, y, w, h) and inpaints them."""
    x, y, w, h = rect
    img_h, img_w = mat.shape[:2]
    x1, y1 = max(0, x), max(0, y)
    x2, y2 = min(img_w, x + w), min(img_h, y + h)

    if x2 <= x1 or y2 <= y1:
        return mat

    roi = mat[y1:y2, x1:x2]
    has_alpha = (len(roi.shape) == 3 and roi.shape[2] == 4)
    rgb_roi = roi[:, :, :3] if has_alpha else roi

    roi_img = Image.fromarray(rgb_roi).convert("L")
    blurred = roi_img.filter(ImageFilter.GaussianBlur(radius=3))
    diff = np.abs(np.array(roi_img, dtype=np.int16) - np.array(blurred, dtype=np.int16))
    stroke_mask = (diff > 12).astype(np.uint8) * 255
    stroke_mask_img = Image.fromarray(stroke_mask).filter(ImageFilter.MaxFilter(3))

    inpainted_roi = inpaint_mask(roi, np.array(stroke_mask_img), radius=radius)

    result = mat.copy()
    result[y1:y2, x1:x2] = inpainted_roi
    return result
