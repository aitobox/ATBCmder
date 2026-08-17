# Image Editor Comprehensive Polish & Enhancement Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement comprehensive UX, functional, and keyboard shortcut enhancements across the ATBCmder Image Editor, including a bottom canvas status bar, crop aspect ratios and fine rotation, annotation delete and undo sync, watermark free drag, and healing filter intensity adjustments.

**Architecture:**
1. **Canvas Status Bar & Viewport Controls**: Add `ImageStatusBar` right under `ImageCanvas` with resolution display, zoom buttons (`[-]`, `[+]`, `[1:1]`, `[Fit]`), and real-time zoom percentage tracking.
2. **Keyboard Shortcut System**: Wire `Ctrl+S`, `Ctrl+Shift+S`, `Ctrl+C`, `Ctrl+Z`, `Ctrl+Y`, `Ctrl+0`, `Ctrl+1`, and `Delete`/`Backspace`.
3. **Aspect Ratio Crop & Fine Rotation**: Support ratio locking (1:1, 4:3, 16:9, 3:2, 9:16) during crop dragging, and add a `-45° ~ +45°` straightening slider with 90° flip buttons.
4. **Annotation Selection & Deletion Sync**: Bind `Delete`/`Backspace` key on canvas to delete selected items and keep `QListWidget` annotations list updated.
5. **Watermark Free Drag**: Add `WatermarkPlacement.FREE` allowing direct mouse drag positioning of watermark items on canvas.
6. **Healing Intensity Slider**: Add adjustable filter strength (0%~100%) in `_create_heal_panel` passed to CV enhancement functions in `cv_tools.py`.

**Tech Stack:** Python 3.12, PySide6 (Qt6), OpenCV, NumPy, pytest

---

### Task 1: Bottom Status Bar & Global Shortcuts

**Files:**
- Modify: `src/atbcmder/ui/image_editor.py`
- Test: `tests/test_image_editor.py`

**Steps:**
- Add `_create_status_bar()` containing image dimensions label (`1920 × 1080 px | PNG`), Zoom Out `[-]`, Zoom label (`100%`), Zoom In `[+]`, Actual Size `[1:1]`, and Fit Window `[⊡]`.
- Connect zoom signals and sync zoom display on wheel / button events.
- Implement `_copy_to_clipboard()` mapping to `QApplication.clipboard().setImage(self.current_image)` with shortcut `QKeySequence.StandardKey.Copy` (`Ctrl+C`).
- Wire `Ctrl+S` -> `_save_overwrite()`, `Ctrl+Shift+S` -> `_save_as()`, `Ctrl+0` -> `fit_to_window()`, `Ctrl+1` -> `zoom_actual_size()`.

---

### Task 2: Crop Aspect Ratios & Fine Rotation

**Files:**
- Modify: `src/atbcmder/ui/image_editor.py`
- Modify: `src/atbcmder/utils/cv_tools.py`
- Test: `tests/test_image_editor.py`

**Steps:**
- In `_create_crop_panel`:
  - Add Aspect Ratio `QComboBox` (`Free`, `1:1`, `4:3`, `16:9`, `3:2`, `9:16`).
  - Add Angle Fine-Tune `QSlider` (`-45° ~ +45°`) with reset button `[0°]`.
- In `ImageCanvas`:
  - Enforce aspect ratio constraints during `mouseMoveEvent` when in `ToolType.CROP` with an active ratio preset.

---

### Task 3: Annotation Canvas Deletion & List Synchronization

**Files:**
- Modify: `src/atbcmder/ui/image_editor.py`
- Test: `tests/test_image_editor.py`

**Steps:**
- In `ImageCanvas.keyPressEvent`:
  - If `event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace)`:
    - Remove selected `QGraphicsItem`s from scene.
    - Notify parent dialog to remove corresponding entries from `_annotations` list and `QListWidget`.
- Sync selection between `QListWidget` and `QGraphicsScene.selectedItems()`.

---

### Task 4: Watermark Free Drag Mode

**Files:**
- Modify: `src/atbcmder/ui/image_editor.py`
- Test: `tests/test_image_editor.py`

**Steps:**
- Add `WatermarkPlacement.FREE` to enum and placement `QComboBox`.
- In `WatermarkGraphicsItem`:
  - When `placement == WatermarkPlacement.FREE`: enable `ItemIsMovable` and `ItemIsSelectable` flags; track custom position `self.custom_pos`.
  - When switching presets, reset to default placement.

---

### Task 5: Healing Filter Intensity Slider

**Files:**
- Modify: `src/atbcmder/utils/cv_tools.py`
- Modify: `src/atbcmder/ui/image_editor.py`
- Test: `tests/test_image_editor.py`

**Steps:**
- In `cv_tools.py`: Add `intensity: float = 0.6` parameter (0.0 - 1.0) to `portrait_beautify`, `soft_enhance`, and `text_contrast_enhance` for strength blending.
- In `_create_heal_panel`: Add `Intensity Slider` (`0% ~ 100%`, default `60%`) and pass to `_apply_cv_filter(name, intensity)`.

---

### Task 6: Translations (i18n) & Full Verification

**Files:**
- Modify: `src/atbcmder/locale/zh_CN/LC_MESSAGES/atbcmder.po`
- Run: `scripts/compile_mo.py`
- Test: `tests/test_image_editor.py`

**Steps:**
- Update `atbcmder.po` with all new strings (Aspect ratios, Fit to Window, Actual Size, Intensity, Free Drag, etc.) and compile `.mo`.
- Run pytest suite to verify all features pass cleanly.
