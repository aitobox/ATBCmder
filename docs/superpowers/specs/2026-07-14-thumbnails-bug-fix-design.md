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
