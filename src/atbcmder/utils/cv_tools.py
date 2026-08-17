import cv2
import numpy as np
from PySide6.QtGui import QImage

def qimage_to_cv(qimage: QImage) -> np.ndarray:
    """Converts a QImage into an OpenCV BGR or BGRA numpy array, preserving alpha channel if present."""
    if qimage.hasAlphaChannel():
        qimg = qimage.convertToFormat(QImage.Format.Format_RGBA8888)
        width = qimg.width()
        height = qimg.height()
        ptr = qimg.bits()
        arr = np.frombuffer(ptr, np.uint8).reshape((height, width, 4)).copy()
        # QImage Format_RGBA8888 is RGBA; OpenCV expects BGRA
        return cv2.cvtColor(arr, cv2.COLOR_RGBA2BGRA)
    else:
        qimg = qimage.convertToFormat(QImage.Format.Format_RGB888)
        width = qimg.width()
        height = qimg.height()
        ptr = qimg.bits()
        arr = np.frombuffer(ptr, np.uint8).reshape((height, width, 3)).copy()
        # QImage Format_RGB888 is RGB; OpenCV expects BGR
        return cv2.cvtColor(arr, cv2.COLOR_RGB2BGR)

def cv_to_qimage(mat: np.ndarray) -> QImage:
    """Converts an OpenCV numpy array (Grayscale, BGR, or BGRA) into a QImage."""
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
            # BGRA to RGBA
            mat_rgba = cv2.cvtColor(mat_cont, cv2.COLOR_BGRA2RGBA)
            bytes_per_line = 4 * width
            return QImage(mat_rgba.data, width, height, bytes_per_line, QImage.Format.Format_RGBA8888).copy()
        elif channel == 3:
            # BGR to RGB
            mat_rgb = cv2.cvtColor(mat_cont, cv2.COLOR_BGR2RGB)
            bytes_per_line = 3 * width
            return QImage(mat_rgb.data, width, height, bytes_per_line, QImage.Format.Format_RGB888).copy()
    raise ValueError(f"Unsupported image shape for conversion: {mat.shape}")

def text_contrast_enhance(mat: np.ndarray, intensity: float = 0.6) -> np.ndarray:
    """Enhances document contrast using CLAHE on luminance channel with adjustable intensity (0.0 to 1.0)."""
    has_alpha = (len(mat.shape) == 3 and mat.shape[2] == 4)
    bgr = mat[:, :, :3] if has_alpha else mat
    
    clip_limit = max(1.0, 1.0 + intensity * 3.0)
    lab = cv2.cvtColor(bgr, cv2.COLOR_BGR2LAB)
    l, a, b = cv2.split(lab)
    clahe = cv2.createCLAHE(clipLimit=clip_limit, tileGridSize=(8, 8))
    cl = clahe.apply(l)
    limg = cv2.merge((cl, a, b))
    enhanced = cv2.cvtColor(limg, cv2.COLOR_LAB2BGR)
    
    result = cv2.addWeighted(enhanced, intensity, bgr, 1.0 - intensity, 0)
    
    if has_alpha:
        return cv2.merge((result, mat[:, :, 3]))
    return result

def text_bw_document(mat: np.ndarray) -> np.ndarray:
    """Converts a photo of a document into a clean black and white scan."""
    has_alpha = (len(mat.shape) == 3 and mat.shape[2] == 4)
    bgr = mat[:, :, :3] if has_alpha else mat
    
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    # Adaptive thresholding to eliminate shadows and background gradients
    bw = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                               cv2.THRESH_BINARY, 21, 10)
    bw_bgr = cv2.cvtColor(bw, cv2.COLOR_GRAY2BGR)
    
    if has_alpha:
        return cv2.merge((bw_bgr, mat[:, :, 3]))
    return bw_bgr

def soft_enhance(mat: np.ndarray, intensity: float = 0.6) -> np.ndarray:
    """Smooths out noise while retaining edges with gentle brightness and contrast tuning."""
    has_alpha = (len(mat.shape) == 3 and mat.shape[2] == 4)
    bgr = mat[:, :, :3] if has_alpha else mat
    
    # Bilateral filter for edge-preserving noise reduction
    smoothed = cv2.bilateralFilter(bgr, d=7, sigmaColor=int(30 + intensity * 40), sigmaSpace=int(30 + intensity * 40))
    enhanced = cv2.convertScaleAbs(smoothed, alpha=1.0 + 0.08 * intensity, beta=int(8 * intensity))
    
    result = cv2.addWeighted(enhanced, intensity, bgr, 1.0 - intensity, 0)
    
    if has_alpha:
        return cv2.merge((result, mat[:, :, 3]))
    return result

def portrait_beautify(mat: np.ndarray, intensity: float = 0.6) -> np.ndarray:
    """Portrait beautification: smooths skin via bilateral filtering and enhances edge details."""
    has_alpha = (len(mat.shape) == 3 and mat.shape[2] == 4)
    bgr = mat[:, :, :3] if has_alpha else mat
    
    sigma = int(40 + intensity * 60)
    smoothed = cv2.bilateralFilter(bgr, d=11, sigmaColor=sigma, sigmaSpace=sigma)
    
    # High-pass unsharp mask on original to recover facial features (eyes, eyebrows, lips)
    blurred = cv2.GaussianBlur(bgr, (0, 0), sigmaX=1.5)
    detail = cv2.addWeighted(bgr, 1.2, blurred, -0.2, 0)
    
    beautified = cv2.addWeighted(smoothed, 0.5 + 0.3 * intensity, detail, 0.5 - 0.3 * intensity, 0)
    beautified = cv2.convertScaleAbs(beautified, alpha=1.0 + 0.04 * intensity, beta=int(6 * intensity))
    
    result = cv2.addWeighted(beautified, intensity, bgr, 1.0 - intensity, 0)
    
    if has_alpha:
        return cv2.merge((result, mat[:, :, 3]))
    return result

def hd_upscale_lanczos(mat: np.ndarray) -> np.ndarray:
    """2x Upscale using Lanczos4 interpolation followed by unsharp masking for edge crispness."""
    height, width = mat.shape[:2]
    # Resize whole matrix (including alpha if present)
    upscaled = cv2.resize(mat, (width * 2, height * 2), interpolation=cv2.INTER_LANCZOS4)
    
    has_alpha = (len(upscaled.shape) == 3 and upscaled.shape[2] == 4)
    bgr = upscaled[:, :, :3] if has_alpha else upscaled
    
    # Standard unsharp mask: Sharpened = Original + Amount * (Original - Blurred)
    # (weight 1.3 on original, -0.3 on blurred preserves original mean brightness and color tone)
    blurred = cv2.GaussianBlur(bgr, (0, 0), sigmaX=1.0)
    sharpened = cv2.addWeighted(bgr, 1.3, blurred, -0.3, 0)
    
    if has_alpha:
        return cv2.merge((sharpened, upscaled[:, :, 3]))
    return sharpened

def inpaint_mask(mat: np.ndarray, mask: np.ndarray, radius: int = 3) -> np.ndarray:
    """Inpaints regions marked in the binary mask (255=inpaint, 0=keep)."""
    has_alpha = (len(mat.shape) == 3 and mat.shape[2] == 4)
    bgr = mat[:, :, :3] if has_alpha else mat
    
    # Ensure mask is single channel uint8 matching spatial dimensions
    if len(mask.shape) == 3:
        mask = cv2.cvtColor(mask, cv2.COLOR_BGR2GRAY)
    if mask.shape[:2] != bgr.shape[:2]:
        mask = cv2.resize(mask, (bgr.shape[1], bgr.shape[0]), interpolation=cv2.INTER_NEAREST)
        
    _, mask_bin = cv2.threshold(mask, 10, 255, cv2.THRESH_BINARY)
    
    inpainted = cv2.inpaint(bgr, mask_bin, inpaintRadius=radius, flags=cv2.INPAINT_TELEA)
    
    if has_alpha:
        return cv2.merge((inpainted, mat[:, :, 3]))
    return inpainted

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
    bgr_roi = roi[:, :, :3] if has_alpha else roi
    
    # Convert ROI to grayscale
    gray_roi = cv2.cvtColor(bgr_roi, cv2.COLOR_BGR2GRAY)
    
    # Gaussian blur background estimate
    blurred = cv2.GaussianBlur(gray_roi, (7, 7), 0)
    # Highlight local stroke variations
    diff = cv2.absdiff(gray_roi, blurred)
    _, mask = cv2.threshold(diff, 12, 255, cv2.THRESH_BINARY)
    
    # Dilate mask slightly to cover watermark stroke edges
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3))
    mask = cv2.dilate(mask, kernel, iterations=1)
    
    # Inpaint ROI
    inpainted_roi = cv2.inpaint(bgr_roi, mask, inpaintRadius=radius, flags=cv2.INPAINT_TELEA)
    
    result = mat.copy()
    if has_alpha:
        result[y1:y2, x1:x2, :3] = inpainted_roi
    else:
        result[y1:y2, x1:x2] = inpainted_roi
    return result
