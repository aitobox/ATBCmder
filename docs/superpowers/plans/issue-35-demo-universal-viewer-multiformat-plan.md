# Implementation Plan: Universal File Viewer Multi-Format Showcase (F3)

- **Issue**: [#35](https://github.com/aitobox/ATBCmder/issues/35)
- **Status**: Planning
- **Date**: 2026-10-04

---

## Task 1: Create Unit / Regression Tests (`tests/test_demo_viewer_formats.py`)
- [x] Create `tests/test_demo_viewer_formats.py`.
- [x] Test 1: `test_act_6_curriculum_contains_multiformat_viewer_actions`:
  - Build demo curriculum for Act 6 with `record_demo.build_curriculum`.
  - Verify that actions for Image, Code/Text, PDF, EPUB, Spreadsheet/Excel, Audio, Video, and XML formats are in the queue.
  - Verify that each format has a corresponding Close action.
- [x] Test 2: `test_act_6_execution_and_dialog_cleanup`:
  - Execute Act 6 actions offscreen.
  - Verify that at the conclusion of Act 6, all open viewer and editor dialogs are closed (`len(win._open_viewers) == 0`).
- [x] Run pytest to verify initial failure (Red state).

---

## Task 2: Implement Viewer Preview Helpers in `scripts/record_demo.py`
- [x] Add `open_preview_dialog(window, filepath)`:
  - If `UniversalViewerDialog` can open the file, instantiate and show it via `window._show_viewer(dlg)`.
  - For image files where `ImageViewerDialog` is supported, instantiate `ImageViewerDialog` or `UniversalViewerDialog`.
  - Raise `_demo_hud` overlay above the dialog.
- [x] Enhance `close_dialogs(window)`:
  - Ensure all tracked `_open_viewers`, `_open_editors`, `_active_audio_player`, and top-level viewer widgets are safely closed.
- [x] Add file resolver `_resolve_demo_file(base_dir, relative_path, fallback_path=None)` to gracefully find demo fixtures or fallbacks.

---

## Task 3: Rewrite `run_act_6` in `scripts/record_demo.py`
- [x] Structure Act 6 into sequential multi-format showcases:
  - 6.1: Tutorial step `inspect_viewer`
  - 6.2 - 6.3: Image (`Surface Pro X.jpg`) open and close
  - 6.4 - 6.5: Code / Script (`document/route.sh`) open and close
  - 6.6 - 6.7: PDF (`document/The-DALL·E-2-prompt-book-v1.02.pdf`) open and close
  - 6.8 - 6.9: EPUB (`document/Animal Farm ...epub`) open and close
  - 6.10 - 6.11: Spreadsheet / Excel (`document/report_templates_*.xlsx`) open and close
  - 6.12 - 6.13: Audio (`musics/Canon_violin／piano version.mp3`) open and close
  - 6.14 - 6.15: Video (`videos/tiktokio.com_*.mp4`) open and close
  - 6.16 - 6.17: XML (`testconfig/atbvfs.xml`) open and close
  - 6.18: Tutorial step `inspect_editor`
  - 6.19: Open F4 Internal Editor (`document/route.sh`)
  - 6.20: Close F4 Editor & Clean Root Navigation
- [x] Add bilingual HUD banners and `F3` shortcut hints.

---

## Task 4: Verification & Suite Pass
- [x] Run `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_demo_viewer_formats.py -v`.
- [x] Run demo script headless with `--act 6`:
  `QT_QPA_PLATFORM=offscreen PYTHONPATH=src conda run -n ATBCmder python scripts/record_demo.py --act 6 --no-countdown --speed 10.0 --auto-exit`
- [x] Run full regression suite (`tests/test_demo_view_modes.py`, `tests/test_command_execution.py`, etc.).
- [x] Advance state to `reviewing` and invoke `atb-github-code-reviewer`.
