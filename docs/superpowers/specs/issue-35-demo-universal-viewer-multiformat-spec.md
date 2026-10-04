# Design Specification: Universal File Viewer Multi-Format Showcase (F3)

- **Issue**: [#35](https://github.com/aitobox/ATBCmder/issues/35)
- **Status**: Drafted
- **Date**: 2026-10-04

---

## 1. Overview & Objectives

Enhance `scripts/record_demo.py` Act 6 to showcase ATBCmder's Universal Viewer (`UniversalViewerDialog` / F3) across 8 distinct file formats available in the demo suite (`ATBCmderShow`):
1. **Image**: `images/Surface Pro X.jpg` (High-res photo rendering, EXIF metadata)
2. **Text / Code**: `document/route.sh` (Shell script with syntax highlighting and line numbers)
3. **PDF Document**: `document/The-DALL·E-2-prompt-book-v1.02.pdf` (Multi-page PDF document navigation)
4. **EPUB E-Book**: `document/Animal Farm (George Orwell) (Z-Library).epub` (Rich text reflow and chapter sidebar)
5. **Spreadsheet / Table**: `document/report_templates_Student Behavior Report Sheet.xlsx` (Tabular grid viewer)
6. **Audio / Music**: `musics/Canon_violin／piano version.mp3` (Playback controls and track info)
7. **Video**: `videos/tiktokio.com_Q9jgHB70JOAiFHb3xrhF.mp4` (HD video player with OSD overlay)
8. **XML / Structured Data**: `testconfig/atbvfs.xml` (Structured XML syntax tree preview)

Followed by the existing F4 Internal Editor demonstration on `document/route.sh` and clean state restoration.

---

## 2. Architecture & Design

### 2.1 File Resolution & Graceful Fallback
Provide a robust helper `_resolve_preview_target(left_path, subpath, fallback_ext=None)`:
- Checks if `os.path.join(left_path, subpath)` exists.
- If not present (e.g. running offscreen in CI without the NAS mounted), falls back gracefully to local test fixtures (e.g. `src/atbcmder/resources/test_config.xml` for XML, or scratch sample files) or skips with a log entry without raising exceptions.

### 2.2 Viewer Lifecycle Management
- Open each format non-modally via `open_preview_dialog(window, filepath)`:
  - If file is an image and standard viewer preferred: can instantiate `UniversalViewerDialog(filepath, parent=window)` or `ImageViewerDialog`.
  - For PDF, EPUB, XLSX, XML, MD, Video, Code: instantiates `UniversalViewerDialog(filepath, parent=window)`.
  - Tracks the instance in `window._open_viewers` so it is not garbage collected.
  - Ensures HUD overlay raises above the viewer (`hud.raise_()`).
- Close programmatically via `close_dialogs(window)`:
  - Closes all tracked `_open_viewers`, `_open_editors`, and top-level viewer widgets.
  - Ensures clean state before opening the next format.

### 2.3 Timeline Action Sequence in Act 6
- **Act 6.1**: Tutorial Step `inspect_viewer` (Universal Viewer Overview)
- **Act 6.2**: Format 1 - Image Preview (`Surface Pro X.jpg`)
- **Act 6.3**: Close Viewer Window
- **Act 6.4**: Format 2 - Code & Syntax Highlighting (`route.sh`)
- **Act 6.5**: Close Viewer Window
- **Act 6.6**: Format 3 - Multi-Page PDF Document (`The-DALL·E-2-prompt-book-v1.02.pdf`)
- **Act 6.7**: Close Viewer Window
- **Act 6.8**: Format 4 - EPUB E-Book Reader (`Animal Farm ...epub`)
- **Act 6.9**: Close Viewer Window
- **Act 6.10**: Format 5 - Excel / Spreadsheet Grid (`*.xlsx`)
- **Act 6.11**: Close Viewer Window
- **Act 6.12**: Format 6 - Audio Player (`*.mp3`)
- **Act 6.13**: Close Audio Player Window
- **Act 6.14**: Format 7 - HD Video Player (`*.mp4`)
- **Act 6.15**: Close Video Player Window
- **Act 6.16**: Format 8 - XML Configuration Tree (`atbvfs.xml`)
- **Act 6.17**: Close Viewer Window
- **Act 6.18**: Tutorial Step `inspect_editor` (Internal Editor Overview)
- **Act 6.19**: Open F4 Internal Editor (`route.sh`)
- **Act 6.20**: Close F4 Editor & Clean Root Restoration

---

## 3. Implementation Task List

- [ ] Task 1: Create unit test suite `tests/test_demo_viewer_formats.py`
  - Assert curriculum includes multi-format actions (Image, Code, PDF, EPUB, Spreadsheet, Audio, Video, XML).
  - Assert clean execution and dialogue cleanup (zero open viewers remaining).
- [ ] Task 2: Implement viewer preview helpers and fallback resolution in `scripts/record_demo.py`
  - Implement `open_preview_dialog(window, filepath)` with `UniversalViewerDialog`.
  - Update `close_dialogs(window)` to cleanly terminate Audio, Video, and Universal viewers.
- [ ] Task 3: Rewrite `run_act_6` in `scripts/record_demo.py` with the 20-step multi-format curriculum
  - Configure bilingual banner titles and `F3` shortcut hints for all viewer formats.
  - Ensure dwell times are calibrated (1500ms - 2600ms) for high-quality screencast captures.
- [ ] Task 4: Execute TDD verification and regression tests
  - Verify `test_demo_viewer_formats.py` passes.
  - Verify headless execution of `record_demo.py --act 6 --speed 10.0 --auto-exit`.
- [ ] Task 5: Conduct autonomous review and commit changes
  - Advance state to `reviewing` and trigger `atb-github-code-reviewer`.
