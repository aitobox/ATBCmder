# Image Resize Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement an Image Resize section in the Crop & Transform panel allowing pixel input (`Width × Height`) with aspect ratio locking, percentage scaling, presets, and undo/redo support.

**Architecture:** Embed resize spinboxes and preset buttons in `_create_crop_panel()` in `src/atbcmder/ui/image_editor.py`. Maintain linked aspect-ratio updates when typing width/height or percentage. On "Apply Resize", scale `self.current_image` using `Qt.TransformationMode.SmoothTransformation`, push to undo stack, refresh canvas, status bar, and spinboxes.

**Tech Stack:** Python 3.12, PySide6 (Qt6), pytest-qt.

## Global Constraints
- Python 3.12+ type hints on all functions and methods.
- UI strings wrapped with `tr()` and added to `atbcmder.po` / `.mo`.
- SmoothTransformation used for image scaling.
- Undo stack integration with `_push_undo()` and `_reset_fine_rot_ui()`.

---

### Task 1: Add Image Resize UI Controls & Aspect Ratio Sync in Crop Panel

**Files:**
- Modify: `src/atbcmder/ui/image_editor.py`
- Test: `tests/test_image_editor.py`

**Interfaces:**
- Produces: `_apply_resize(target_w: int, target_h: int) -> None`
- Produces: `_sync_resize_inputs(w: int, h: int) -> None`
- Produces: UI widgets `spin_w`, `spin_h`, `chk_lock_ratio`, `spin_scale`, `btn_apply_resize`

- [ ] **Step 1: Write the failing tests in `tests/test_image_editor.py`**

```python
def test_image_resize_pixel_and_ratio_lock(qtbot, tmp_path):
    from atbcmder.ui.image_editor import ImageEditorDialog
    from PySide6.QtGui import QImage, QColor

    img_path = tmp_path / "resize_test.png"
    img = QImage(200, 100, QImage.Format.Format_RGB32)
    img.fill(QColor("blue"))
    img.save(str(img_path))

    dialog = ImageEditorDialog(str(img_path))
    qtbot.addWidget(dialog)
    dialog.current_image = img
    dialog.canvas.set_image(img)

    assert hasattr(dialog, '_spin_resize_w')
    assert hasattr(dialog, '_spin_resize_h')
    assert dialog._spin_resize_w.value() == 200
    assert dialog._spin_resize_h.value() == 100

    # Test aspect ratio locking: change width to 400, height should auto-change to 200
    dialog._spin_resize_w.setValue(400)
    assert dialog._spin_resize_h.value() == 200

    # Test apply resize
    dialog._apply_resize()
    assert dialog.current_image.width() == 400
    assert dialog.current_image.height() == 200
    assert dialog._is_modified()

    # Test undo
    dialog._undo()
    assert dialog.current_image.width() == 200
    assert dialog.current_image.height() == 100
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_image_editor.py -k test_image_resize_pixel_and_ratio_lock -v`
Expected: FAIL with `AttributeError: '_spin_resize_w'`

- [ ] **Step 3: Implement Resize UI and Logic in `src/atbcmder/ui/image_editor.py`**

1. In `_create_crop_panel()`, rename title to `tr("Crop & Transform")`.
2. Add a `Resize Image` group with:
   - `_spin_resize_w`: `QSpinBox(1, 32768)`
   - `_spin_resize_h`: `QSpinBox(1, 32768)`
   - `_chk_lock_ratio`: `QCheckBox(tr("Lock Ratio"))`, default `True`
   - `_spin_scale`: `QSpinBox(1, 1000)`, default `100%`
   - Preset buttons: `[50%]`, `[75%]`, `[200%]`
   - `btn_apply_resize = QPushButton(self._get_icon("image-crop.png"), tr("Apply Resize"))`
3. Implement `_sync_resize_inputs(self)` called on image load, crop, rotate, resize, undo, and redo.
4. Implement `_apply_resize(self)` to scale `self.current_image` using `SmoothTransformation`, call `_push_undo()`, update canvas and status bar.

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_image_editor.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/ui/image_editor.py tests/test_image_editor.py
git commit -m "feat(image_editor): add image resize with pixel inputs, ratio lock, and presets"
```

---

### Task 2: Update Translations (i18n) and Compile Catalogs

**Files:**
- Modify: `src/atbcmder/locale/zh_CN/LC_MESSAGES/atbcmder.po`
- Compile: `src/atbcmder/locale/*/LC_MESSAGES/atbcmder.mo`

- [ ] **Step 1: Add new translation entries to `atbcmder.po`**
  - `Crop & Transform` -> `裁剪与变换`
  - `Resize Image` -> `调整图像尺寸`
  - `Width:` -> `宽度:`
  - `Height:` -> `高度:`
  - `Lock Ratio` -> `锁定比例`
  - `Scale:` -> `缩放比例:`
  - `Apply Resize` -> `应用调整`

- [ ] **Step 2: Compile `.mo` catalogs**

Run: `PYTHONPATH=. conda run -n ATBCmder python scripts/compile_mo.py`
Expected: 30 `.mo` files compiled successfully.

- [ ] **Step 3: Run `scripts/audit_i18n.py` and pytest test suite**

Run: `PYTHONPATH=. conda run -n ATBCmder python scripts/audit_i18n.py`
Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_image_editor.py -v`
Expected: 0 violations, all tests pass.

- [ ] **Step 4: Commit**

```bash
git add src/atbcmder/locale/
git commit -m "i18n(image_editor): add translations for resize feature and recompile mo files"
```
