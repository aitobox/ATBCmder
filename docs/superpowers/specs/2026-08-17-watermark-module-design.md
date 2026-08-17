# Watermark Module Design Document

## Overview
The Watermark module in `ATBCmder`'s Image Editor provides comprehensive capabilities for:
1. **Adding Watermarks**: Customizable text watermarks, image watermarks, and 4 specialized visual presets (Tiled Copy Protection, Confidential Stamp with Date, Audit Banner, Center/Bottom-Right Brand Mark) with real-time vector preview, color selection, opacity, rotation, and placement controls.
2. **Removing Watermarks**: Fast local inpainting powered by `OpenCV` (`cv2.inpaint`), supporting both manual brush-based healing and smart bounding-box watermark detection and removal.

---

## 1. UI & Interaction Design

### 1.1 Watermark Panel (`_create_watermark_panel`)
The right sidebar's 4th tab ("Watermark", `document-properties.png`) is built using a vertical layout consistent with `Crop` and `Heal` panels:

- **Top Mode Switcher (Two Toggle Buttons / Segmented Control)**:
  - `[添加水印 (Add Watermark)]`
  - `[去除水印 (Remove Watermark)]`
  - Top right: `[清空 (Clear)]` button to remove active unbaked watermarks or clear inpainting masks.

### 1.2 "Add Watermark" Section
- **Watermark Source**:
  - Mode toggle: `Text Watermark (文字)` vs `Image Watermark (图片)`
  - Text input box (with live updates) or Image picker button (`Choose Image...`)
- **4 Built-in Presets**:
  1. **Tiled Copy Protection (平铺防伪)**: 45° angled repeating pattern (e.g. "严禁复制 / DO NOT COPY").
  2. **Confidential Stamp (机密印章)**: Double-lined oval/rectangle frame containing stamp text and the current date (e.g. "机密文件 · 2026-08-17").
  3. **Audit Banner (专用条幅)**: Top/Bottom header or footer banner with declaration text (e.g. "仅供业务审核使用 · 他用无效").
  4. **Corner / Center Mark (单点水印)**: Single placed logo or text mark.
- **Visual & Style Controls**:
  - **Color Picker & Quick Palette**: Black/Dark gray/Red/Custom color selection.
  - **Placement**: Dropdown (`平铺 (Tiled)`, `居中 (Center)`, `右下角 (Bottom Right)`, `左上角 (Top Left)`).
  - **Opacity Slider**: 0% to 100% (default 30%).
  - **Rotation Slider**: -180° to 180° (default 45° for tiled, 0° for others).
  - **Size / Scale Slider**: Font size or image scale.

### 1.3 "Remove Watermark" Section
- **Removal Mode**:
  - **Manual Brush (手动涂抹)**:
    - Brush Size Slider (5px - 50px).
    - Mouse click & drag on canvas renders a translucent red mask.
    - On mouse release, runs `cv2.inpaint` on the painted area.
  - **Smart Box (智能框选)**:
    - Drag a rectangle around the watermark.
    - Algorithm isolates watermark stroke pixels and runs localized inpainting.
- **Undo / Redo Integration**:
  - All removals push a snapshot to `_push_undo()`, allowing full Ctrl+Z undo support.

### 1.4 Bottom Controls
- Standard `[Overwrite]` and `[Save As]` buttons pinned to the bottom of the panel.

---

## 2. Architecture & Data Flow

### 2.1 Vector Watermark Preview (`WatermarkGraphicsItem`)
- A `QGraphicsItem` subclass added to `ImageCanvas.scene` with `zValue(100)` (above base image, below active drawing tools).
- Implements `paint(QPainter, QStyleOptionGraphicsItem, QWidget)`:
  - Supports matrix rotation and tiled drawing with step offsets calculated from image bounds.
  - Supports drawing stamp paths (oval borders, text paths, stars/date text).
  - Supports drawing translucent `QPixmap` images.
- When sidebar parameters change, calls `watermark_item.update()`, triggering immediate vector re-rendering without modifying the base pixel buffer.
- When saving, `_bake_annotations()` burns the watermark into `self.current_image` via high-quality `QPainter` with antialiasing.

### 2.2 Inpainting Engine (`cv_tools.py`)
- **`inpaint_mask(mat: np.ndarray, mask: np.ndarray, radius: int = 3) -> np.ndarray`**:
  - Handles 3-channel (BGR) and 4-channel (BGRA) images.
  - Calls `cv2.inpaint(bgr, mask, inpaintRadius=radius, flags=cv2.INPAINT_TELEA)`.
  - Re-attaches alpha channel if present.
- **`inpaint_smart_rect(mat: np.ndarray, rect: tuple[int, int, int, int]) -> np.ndarray`**:
  - Crops ROI from `mat`.
  - Computes gradient / Otsu threshold against local background color to detect high-contrast watermark strokes.
  - Applies morphological dilation (`cv2.dilate` with 3x3 kernel).
  - Runs `cv2.inpaint` on ROI and pastes back into `mat`.

---

## 3. Localization (i18n)
All new user-facing strings are wrapped with `tr()`:
- `"Watermark"`: `"水印模块"`
- `"Add Watermark"`: `"添加水印"`
- `"Remove Watermark"`: `"去除水印"`
- `"Text Watermark"`: `"文字水印"`
- `"Image Watermark"`: `"图片水印"`
- `"Choose Image..."`: `"选择图片..."`
- `"Presets:"`: `"排版预设:"`
- `"Tiled Anti-Copy"`: `"平铺防伪"`
- `"Confidential Stamp"`: `"机密印章"`
- `"Audit Banner"`: `"审核条幅"`
- `"Single Mark"`: `"单点水印"`
- `"Placement:"`: `"排列方式:"`
- `"Tiled"`: `"平铺"`
- `"Center"`: `"居中"`
- `"Bottom Right"`: `"右下角"`
- `"Top Left"`: `"左上角"`
- `"Opacity:"`: `"不透明度:"`
- `"Angle:"`: `"旋转角度:"`
- `"Clear"`: `"清空"`
- `"Manual Brush"`: `"手动涂抹"`
- `"Smart Box"`: `"智能框选"`
- `"Brush Size:"`: `"画笔大小:"`

---

## 4. Verification & Testing
- Unit tests in `tests/test_image_editor.py` and `tests/test_cv_tools.py`:
  - Verify `inpaint_mask` and `inpaint_smart_rect` on BGR and BGRA images.
  - Verify `WatermarkGraphicsItem` instantiation, parameter updates, and rendering.
  - Verify undo/redo support for inpainting operations.
  - Verify i18n `.po` / `.mo` compilation without missing strings.
