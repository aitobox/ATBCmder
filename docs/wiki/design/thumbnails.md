<!-- Source: docs/superpowers/plans/2026-07-14-thumbnails-bug-fix.md -->

# Thumbnails Bug Fix Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fix the thumbnail generator to use PIL's `ImageQt` module so that RGB and RGBA formats map safely to `QImage` structures without byte-alignment corruption.

**Architecture:** We are updating the `_generate_image` method in `ThumbnailManager` to completely remove the manual `tobytes()` processing and replace it with `PIL.ImageQt.ImageQt()`, which handles PySide6 mapping natively.

**Tech Stack:** PySide6, Pillow

## Global Constraints

- Must work identically for RGB and RGBA formats.
- Fallback natively to PySide6 `QPixmap` scaled if `ImageQt` fails.

---

### Task 1: Refactor Thumbnail Generation

**Files:**
- Modify: `src/atbcmder/core/thumbnail_manager.py:152-169`

**Interfaces:**
- Consumes: `filepath` (str), `size` (int)
- Produces: `QPixmap` or `None`

- [ ] **Step 1: Write the minimal implementation**

```python
    @staticmethod
    def _generate_image(filepath: str, size: int) -> Optional[QPixmap]:
        """Generate an image thumbnail using PIL or QImage."""
        # Try PIL first
        try:
            from PIL import Image  # type: ignore[import-untyped]
            from PIL.ImageQt import ImageQt  # type: ignore[import-untyped]
            img = Image.open(filepath)
            img.thumbnail((size, size), Image.LANCZOS)  # type: ignore[attr-defined]
            # Convert to QPixmap natively using ImageQt
            qimage = ImageQt(img)
            return QPixmap.fromImage(qimage)
        except ImportError:
            pass
        except Exception:
            pass

        # Fall back to QPixmap directly
        pixmap = QPixmap(filepath)
        if not pixmap.isNull():
            return pixmap.scaled(
                size, size,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        return None
```

- [ ] **Step 2: Run tests to verify it doesn't break existing tests**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_thumbnail_manager.py -v`
Expected: PASS

- [ ] **Step 3: Commit**

```bash
git add src/atbcmder/core/thumbnail_manager.py
git commit -m "fix(thumbnails): use PIL.ImageQt for robust QImage conversion"
```


---

<!-- Source: docs/superpowers/specs/2026-07-14-thumbnails-bug-fix-design.md -->

# Thumbnail Generation Bug Fix Design

## Context
In `ThumbnailManager`, RGB images from Pillow were incorrectly passed to `QImage` using the `Format_RGBA8888` pixel format, causing a byte-alignment mismatch between the 3-byte RGB data and the expected 4-byte RGBA structure. This resulted in typical JPEGs displaying as "static noise" with misaligned pixels. Grayscale images worked only because they were conditionally converted to RGBA earlier in the pipeline.

## Architecture & Approach
We will utilize Pillow's native `ImageQt` module to handle the image-to-Qt conversion. This is the most robust and idiomatic approach to integrating Pillow with PySide6, as it correctly delegates byte and format management to Pillow's integrated Qt bridge.

## Components to Modify

### `src/atbcmder/core/thumbnail_manager.py`
- Modify the `_generate_image` method.
- Remove the manual and error-prone byte conversion logic (`img.tobytes()`, manual `QImage` instantiation).
- Import `ImageQt` from `PIL.ImageQt` (which safely handles PySide6 format alignments internally).
- Use `ImageQt.ImageQt(img)` to create an internally-managed QImage.
- Convert that image safely to a `QPixmap`.

## Error Handling & Testing
- If `ImageQt` cannot be imported or throws an unexpected exception, the code will continue to fall back gracefully to Qt's native `QPixmap` file scaling (as the existing code structure allows).
- Manual testing will involve opening a directory containing standard RGB JPEGs to verify that thumbnails display correctly without noise artifacts.


---

