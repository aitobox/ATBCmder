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
