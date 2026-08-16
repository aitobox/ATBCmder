# Image Editor (Phase 1: Core Framework) Design

## Context
ATBCmder currently handles image files via F3 (View) with `ImageViewerDialog`. When pressing F4 (Edit) on an image file, it opens a generic text editor (`EditorDialog`), which is not helpful.
The goal is to implement a modern, rich image editor suite inside ATBCmder. Due to the complexity of the full requested feature set (AI Matting, Advanced Touch-up, Annotations, Watermarks), the project is decomposed. 

This document outlines **Phase 1: Core Framework**, establishing the base UI architecture, the F4 integration, and the foundational canvas.

## Architectural Approach

### 1. F4 (cm_Edit) Integration
- **Modification**: `ui/main_window.py` -> `_open_editor(filepath)`
- **Behavior**: Check if `filepath` is an image (using `thumbnail_manager.SUPPORTED_EXTENSIONS` or `is_image_file()`).
- **Routing**: 
  - If it is an image, instantiate and show `ImageEditorDialog`.
  - If it is not an image, fall back to the standard `EditorDialog`.

### 2. Window Level
- **Class**: `ImageEditorDialog(QMainWindow)`
- **Modality**: Non-modal (allows multiple image editor instances open simultaneously).
- **Initialization**: Receives the initial `filepath`. Loads the image into memory via `QImageReader` or `QPixmap`.

### 3. Layout Structure (Approach B)
The layout will mimic modern editing tools (e.g., WPS Picture) with a custom `QHBoxLayout`.

#### Canvas Area (Left Side)
- **Component**: `QGraphicsView` wrapping a `QGraphicsScene`.
- **Background**: Override `drawBackground()` to draw a gray-and-white checkerboard pattern. This ensures images with alpha channels (transparency) render correctly.
- **Interactions**: 
  - Zooming via Ctrl+Scroll or +/- keys.
  - Panning via middle mouse drag or scrollbars.
  - Initial load should `fitInView` while maintaining aspect ratio.

#### Right-Side Navigation & Settings (Right Side)
- **Container**: A fixed-width composite `QWidget` containing a `QHBoxLayout` with zero spacing.
- **Settings Panel**: `QStackedWidget` taking up most of the right area. Each page corresponds to a specific tool's UI (Crop settings, Annotation settings, etc.).
- **Icon Strip**: A narrow vertical widget on the far right. Contains checkable buttons (or a custom tab bar) representing the primary tools: Crop, Healing, Matting, Annotation, Watermark. Clicking an icon switches the active index of the `QStackedWidget`.

#### Bottom Action Bar
- Placed below the right-side panel (or across the bottom, depending on aesthetic flow).
- **Buttons**:
  - "覆盖原图" (Overwrite Original) - triggers save over the current file path.
  - "另存为" (Save As) - triggers a standard save dialog.

## Data Flow
1. User presses F4 on `photo.png`.
2. `main_window` intercepts, identifies it as an image, and passes the path to `ImageEditorDialog`.
3. `ImageEditorDialog` creates a `QGraphicsPixmapItem` and adds it to the scene.
4. User switches tools using the right-side icon strip. The `QStackedWidget` changes views.
5. User clicks "Save As", a customized image save operation runs, extracting the current state of the scene into an image file.

## Testing Strategy
- Verify F4 correctly routes text files to text editor and image files to image editor.
- Verify F4 on remote/VFS files either downloads to a temp file and opens, or is gracefully disabled.
- Verify the checkerboard background renders properly.
- Verify zooming and panning bounds.
- Verify the `QStackedWidget` responds to icon clicks correctly.

## Future Phases
- Phase 2: Basic Operations (Crop, Rotate, Flip).
- Phase 3: Annotations & Watermarks.
- Phase 4: AI Matting & Touch-up (External models/libs required).
