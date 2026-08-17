# Image Resize Feature Design Specification

## 1. Overview & Objective
Add an image dimension adjustment feature (Resize / 调整图像尺寸) directly into the Crop & Transform panel of the ATBCmder Image Editor.
Users can resize images either by explicitly typing pixel dimensions (`Width × Height`) with an aspect ratio lock (🔗), or by percentage scaling (`25%`, `50%`, `75%`, `150%`, `200%`, custom `%`).

---

## 2. UI Layout & Component Design

The Resize controls are embedded directly inside `_create_crop_panel()` below the Crop section and above the Rotate section:

```
┌──────────────────────────────────────────────┐
│ Crop & Transform                             │
├──────────────────────────────────────────────┤
│ ▾ Crop                                       │
│   Aspect Ratio: [ Free            ▼ ]        │
│   [ ◰ Select Area ]                          │
│   [ ✂ Apply Crop  ]                          │
├──────────────────────────────────────────────┤
│ ▾ Resize Image                               │
│   Width:  [ 1920 ] px                        │
│   Height: [ 1080 ] px   [ 🔗 Lock Ratio ]    │
│   Scale:  [  100 ] %    [50%] [75%] [200%]   │
│   [ ⤢ Apply Resize ]                         │
├──────────────────────────────────────────────┤
│ ▾ Rotate & Straighten                        │
│   Straighten: 0°             [ Reset ]       │
│   ───●────────────────────────────────       │
│   [ ↺ Rotate Left  ] [ ↻ Rotate Right ]      │
│   [ ⇋ Flip H       ] [ ⥮ Flip V       ]      │
└──────────────────────────────────────────────┘
```

### Component Details
1. **Pixel Inputs (`QSpinBox`)**:
   - `spin_w`: Range 1 ~ 32,768 px. Initialized to current image width.
   - `spin_h`: Range 1 ~ 32,768 px. Initialized to current image height.
2. **Aspect Ratio Lock (`QCheckBox` / `QPushButton` 🔗)**:
   - Default: `Checked` (True).
   - When checked: Editing `Width` automatically recalculates `Height = round(Width / aspect_ratio)`.
   - Editing `Height` automatically recalculates `Width = round(Height * aspect_ratio)`.
   - Signals are blocked during programmatic updates to prevent feedback loops.
3. **Percentage Scaling (`QSpinBox` & Preset Buttons)**:
   - `spin_scale`: Range 1% ~ 1000%, default 100%.
   - Editing percentage recalculates `Width = round(base_w * scale / 100)` and `Height = round(base_h * scale / 100)`.
   - Quick preset buttons: `[50%]`, `[75%]`, `[200%]` for instant 1-click scaling input.
4. **Apply Button (`QPushButton`)**:
   - `[ ⤢ Apply Resize ]` / `应用调整`:
     - Validates target dimensions.
     - Pushes current image to `_push_undo()`.
     - Executes high-quality smooth interpolation (`Qt.TransformationMode.SmoothTransformation`).
     - Updates `current_image`, refreshes canvas with `canvas.set_image()`, updates status bar and resets fine rotation base.

---

## 3. Data Flow & State Management

```mermaid
graph TD
    A["Image Loaded / Cropped / Rotated"] --> B["Sync Spinboxes with current_image.width/height"]
    B --> C["User edits Width / Height or Clicks Preset"]
    C --> D{"Aspect Ratio Locked?"}
    D -- Yes --> E["Recalculate sibling dimension & %"]
    D -- No --> F["Update target dimension independently"]
    E --> G["Click [Apply Resize]"]
    F --> G
    G --> H["_push_undo()"]
    H --> I["QImage.scaled(W, H, SmoothTransformation)"]
    I --> J["set_image() & _update_image_info_label()"]
    J --> K["Update status bar: (e.g. 960 × 540 px)"]
```

---

## 4. Error & Edge Case Handling
1. **Zero or Negative Dimensions**: Spinboxes constrained to `[1, 32768]`.
2. **Signal Feedback Loops**: Use `.blockSignals(True)` during linked dimension recalculations.
3. **No-op Apply**: If target width and height equal current width and height, skip unnecessary scaling.
4. **Extreme Sizes / Memory Protection**: Warn if memory exceeds 500MB during scaling.
5. **Undo/Redo**: Full undo support reverts to original resolution instantly.

---

## 5. Internationalization (i18n)
All user-facing strings are wrapped with `tr()`:
- `Resize Image`: `调整图像尺寸`
- `Width:`: `宽度:`
- `Height:`: `高度:`
- `Lock Ratio`: `锁定比例`
- `Scale:`: `缩放比例:`
- `Apply Resize`: `应用调整`
- `Crop & Transform`: `裁剪与变换`

---

## 6. Testing Plan
- `test_image_resize_pixel`: Test resizing to specific `(w, h)` with smooth transformation.
- `test_image_resize_ratio_lock`: Test aspect ratio locking math and spinbox sync.
- `test_image_resize_undo`: Test that resizing can be undone via `_undo()`.
