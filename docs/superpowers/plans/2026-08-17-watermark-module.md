# Watermark Module Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement the Watermark module in ATBCmder Image Editor, supporting customizable text/image watermarks with 4 visual presets, alongside OpenCV-based manual brush and smart box inpainting for watermark removal.

**Architecture:** 
1. Real-time vector preview on `ImageCanvas` via custom `WatermarkGraphicsItem` with dynamic parameter updates and antialiased baking.
2. Inpainting algorithms in `cv_tools.py` using `cv2.inpaint` with BGR/BGRA alpha channel preservation.
3. Interactive UI panel in `image_editor.py` matching the standard layout style of `Crop & Rotate` and `Heal` panels.

**Tech Stack:** Python 3.12, PySide6 (Qt6), OpenCV (`opencv-python-headless`), NumPy, pytest

## Global Constraints
- Language & GUI: Python 3.12+, PySide6
- No extra heavy dependencies: rely strictly on PySide6 and `opencv-python-headless`
- Full i18n support: all user-facing strings must use `tr()` with English msgids and `zh_CN` translations
- RGBA / Alpha Channel support: all operations must preserve transparent backgrounds

---

### Task 1: Inpainting Algorithms in `cv_tools.py`

**Files:**
- Modify: `src/atbcmder/utils/cv_tools.py`
- Test: `tests/test_image_editor.py`

**Interfaces:**
- Produces:
  - `inpaint_mask(mat: np.ndarray, mask: np.ndarray, radius: int = 3) -> np.ndarray`
  - `inpaint_smart_rect(mat: np.ndarray, rect: tuple[int, int, int, int]) -> np.ndarray`

- [ ] **Step 1: Write unit tests for inpainting functions**

Add tests to `tests/test_image_editor.py`:
```python
def test_cv_tools_inpainting():
    from atbcmder.utils import cv_tools
    import numpy as np
    
    # 3-channel test
    mat = np.full((100, 100, 3), 200, dtype=np.uint8)
    mat[40:60, 40:60] = [0, 0, 255] # Red square watermark
    mask = np.zeros((100, 100), dtype=np.uint8)
    mask[40:60, 40:60] = 255
    
    res = cv_tools.inpaint_mask(mat, mask)
    assert res.shape == (100, 100, 3)
    # The red square should be inpainted to near 200
    assert np.all(res[45:55, 45:55, 2] < 240)
    
    # 4-channel RGBA test
    mat_rgba = np.full((100, 100, 4), 200, dtype=np.uint8)
    mat_rgba[40:60, 40:60, :3] = [0, 0, 255]
    res_rgba = cv_tools.inpaint_mask(mat_rgba, mask)
    assert res_rgba.shape == (100, 100, 4)
    assert res_rgba[50, 50, 3] == 200 # Alpha preserved

    # Smart rect inpaint test
    res_smart = cv_tools.inpaint_smart_rect(mat, (35, 35, 30, 30))
    assert res_smart.shape == (100, 100, 3)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_image_editor.py::test_cv_tools_inpainting -v`
Expected: FAIL with `AttributeError: module 'atbcmder.utils.cv_tools' has no attribute 'inpaint_mask'`

- [ ] **Step 3: Implement inpainting algorithms in `cv_tools.py`**

Add `inpaint_mask` and `inpaint_smart_rect` to `src/atbcmder/utils/cv_tools.py`:
```python
def inpaint_mask(mat: np.ndarray, mask: np.ndarray, radius: int = 3) -> np.ndarray:
    """Inpaints regions marked in the binary mask (255=inpaint, 0=keep)."""
    has_alpha = (len(mat.shape) == 3 and mat.shape[2] == 4)
    bgr = mat[:, :, :3] if has_alpha else mat
    
    # Ensure mask is single channel uint8
    if len(mask.shape) == 3:
        mask = cv2.cvtColor(mask, cv2.COLOR_BGR2GRAY)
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
    
    # Adaptive threshold / morphological gradient to isolate strokes
    blurred = cv2.GaussianBlur(gray_roi, (5, 5), 0)
    # Highlight local deviations from background
    diff = cv2.absdiff(gray_roi, blurred)
    _, mask = cv2.threshold(diff, 15, 255, cv2.THRESH_BINARY)
    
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
```

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_image_editor.py::test_cv_tools_inpainting -v`
Expected: PASS

---

### Task 2: Vector Watermark Graphics Item (`WatermarkGraphicsItem`)

**Files:**
- Modify: `src/atbcmder/ui/image_editor.py`
- Test: `tests/test_image_editor.py`

**Interfaces:**
- Produces:
  - `WatermarkPreset(Enum)`
  - `WatermarkPlacement(Enum)`
  - `WatermarkGraphicsItem(QGraphicsItem)`

- [ ] **Step 1: Write test for `WatermarkGraphicsItem`**

Add test to `tests/test_image_editor.py`:
```python
def test_watermark_graphics_item(qtbot):
    from atbcmder.ui.image_editor import WatermarkGraphicsItem, WatermarkPreset, WatermarkPlacement
    from PySide6.QtGui import QColor, QFont
    from PySide6.QtCore import QRectF
    
    item = WatermarkGraphicsItem(QRectF(0, 0, 500, 400))
    item.set_text("CONFIDENTIAL")
    item.set_color(QColor("#ff0000"))
    item.set_opacity(0.5)
    item.set_preset(WatermarkPreset.STAMP)
    assert item.preset == WatermarkPreset.STAMP
    assert item.text == "CONFIDENTIAL"
    assert item.opacity == 0.5
```

- [ ] **Step 2: Implement `WatermarkGraphicsItem` in `image_editor.py`**

Define `WatermarkPreset`, `WatermarkPlacement`, and `WatermarkGraphicsItem` in `src/atbcmder/ui/image_editor.py`:
- Handles rendering:
  - **Tiled (平铺)**: Multi-row, multi-column grid angled at `angle` degrees with custom step offsets.
  - **Stamp (机密印章)**: Oval/Rounded rect path with star, inner border, text, and current date (`datetime.date.today().isoformat()`).
  - **Banner (审核条幅)**: Top/Bottom header or footer ribbon with centered text.
  - **Single Mark (单点水印)**: Single text or image at placement location (Center, Bottom Right, Top Left).
- Supports external `QPixmap` image watermarks.

- [ ] **Step 3: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_image_editor.py::test_watermark_graphics_item -v`
Expected: PASS

---

### Task 3: Watermark UI Panel & Interactive Tools

**Files:**
- Modify: `src/atbcmder/ui/image_editor.py`
- Test: `tests/test_image_editor.py`

- [ ] **Step 1: Implement `_create_watermark_panel` in `ImageEditorDialog`**
- Connect `Add Watermark` mode:
  - Text input line edit, Image file picker button
  - 4 Preset buttons: `Tiled Anti-Copy`, `Confidential Stamp`, `Audit Banner`, `Single Mark`
  - Sliders for Opacity (0-100%), Angle (-180° to 180°), Font size (10-100pt)
  - Color palette (Black, Red, Blue, Gray, Custom)
  - Placement dropdown (`Tiled`, `Center`, `Bottom Right`, `Top Left`)
  - `Clear` button at top-right to remove watermark
- Connect `Remove Watermark` mode:
  - `Manual Brush` toggle button with Brush Size slider (5px - 50px)
  - `Smart Box` toggle button
- Add `Overwrite` and `Save As` buttons at bottom.

- [ ] **Step 2: Integrate inpainting mouse events on `ImageCanvas`**
- When tool is `ToolType.WATERMARK_BRUSH`:
  - `mousePressEvent`, `mouseMoveEvent`: draw translucent red stroke and update inpaint mask.
  - `mouseReleaseEvent`: call `cv_tools.inpaint_mask(self.current_image, mask)`, push undo snapshot, update canvas.
- When tool is `ToolType.WATERMARK_BOX`:
  - `mousePressEvent`, `mouseMoveEvent`: draw bounding selection box.
  - `mouseReleaseEvent`: call `cv_tools.inpaint_smart_rect(self.current_image, rect)`, push undo snapshot, update canvas.
- Update `_bake_annotations()` to render active `WatermarkGraphicsItem` into `current_image`.

- [ ] **Step 3: Run tests on complete watermark module**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_image_editor.py -v`
Expected: ALL PASS

---

### Task 4: Internationalization (i18n)

**Files:**
- Modify: `src/atbcmder/locale/zh_CN/LC_MESSAGES/atbcmder.po`
- Run: `scripts/compile_mo.py`

- [ ] **Step 1: Add new translation entries to `atbcmder.po`**
- [ ] **Step 2: Run `compile_mo.py` to compile `.mo` files**
- [ ] **Step 3: Verify all translations compile with exit code 0**

---

### Task 5: End-to-End Verification

- [ ] **Step 1: Run full test suite**
- [ ] **Step 2: Verify `pyproject.toml`, `requirements.txt`, and build scripts**
