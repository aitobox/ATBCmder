# Issue 38 Specification: Demo Script Power Tools Showcase (Quick Filter, Multi-Rename & Transparent Archive VFS)

## Overview
This specification details the enhancement of `scripts/record_demo.py` with Act 10: a power-user demonstration showcasing three flagship ATBCmder capabilities:
1. **Live Quick Filter**: Interactive filter bar with real-time row narrowing and dismissal.
2. **Multi-Rename Tool (`cm_MultiRename`)**: Non-modal dialog invocation, pattern template application (`[C]_[N]`), and live preview table inspection without destructive execution.
3. **Transparent Archive VFS Browsing**: Entering `.zip` archives directly via `vfs://` URI, browsing virtual directory contents seamlessly, and cleanly returning to the parent directory.

---

## Storyboard & Sequence Design (Act 10)

| Step | Action Name | Duration | Shortcut / Banner | Description |
|---|---|---|---|---|
| **10.1** | Overview | 1800ms | `cm_QuickFilter` | Act 10 introduction banner; ensure left panel is active and clean. |
| **10.2** | Open Quick Filter | 1500ms | `⌥⇧S` / `cm_QuickFilter` | Activate Quick Filter bar (`FilePanel.show_quick_filter()`). |
| **10.3** | Live Typing Filter | 2000ms | `Filter: Surface` | Simulate typing into filter input; rows narrow in real-time. |
| **10.4** | Clear & Close Filter | 1200ms | `Esc` | Clear filter text and close overlay (`FilePanel._cancel_quick_search()`). |
| **10.5** | Multi-Select Files | 1400ms | `Insert / ⇧↓` | Select 2-3 files in active panel for batch processing. |
| **10.6** | Open Multi-Rename | 2000ms | `cm_MultiRename` | Launch `MultiRenameDialog` non-modally; display loaded files. |
| **10.7** | Pattern Transformation | 2400ms | `[C]_[N]` | Apply `[C]_[N]` mask; observe real-time preview table update. |
| **10.8** | Close Multi-Rename | 1200ms | `Esc` | Safely close dialog without applying changes. |
| **10.9** | Enter Archive VFS | 2400ms | `Return / Enter` | Navigate into `ATBCmderScreenshot.zip` via `vfs://` transparently. |
| **10.10** | Browse Virtual Archive | 2000ms | `vfs://...` | Dwell and select an entry inside virtual ZIP directory. |
| **10.11** | Exit to Parent Folder | 1600ms | `⌫ / Backspace` | Execute `navigate_parent()`, restoring local directory listing. |

---

## Architectural & Module Changes

### 1. `scripts/record_demo.py`
- Add helper `open_multi_rename_dialog(window, filepaths: list[str]) -> QWidget | None`:
  Non-modal creation and display of `MultiRenameDialog`, tracked in `window._open_viewers`.
- Add helper `ensure_demo_zip_archive(target_dir: str) -> str`:
  Verifies `ATBCmderScreenshot.zip` exists in `target_dir` (or fixture cache); creates a valid sample ZIP with internal demo entries (`screenshot_01.png`, `readme.txt`) if absent.
- Add `run_act_10()` inside `build_curriculum`:
  Implements steps 10.1 through 10.11 with bilingual banners (English & Simplified Chinese).
- Update `acts` registry to map `(10, run_act_10)`.
- Update CLI argument parser choices for `--act` to `[1, 2, 3, 4, 5, 6, 7, 8, 9, 10]`.

### 2. Tests
- Add comprehensive pytest file `tests/test_demo_power_tools.py`:
  - Verify Act 10 curriculum structure and action count.
  - Verify bilingual banner support (en & zh_CN).
  - Test helper `open_multi_rename_dialog` and `close_dialogs`.
  - Test `ensure_demo_zip_archive` creates valid readable ZIP.
  - Test simulation execution of Act 10 at high speed (100.0x / auto-exit).

---

## Implementation Task List

- [ ] Task 1: Add `open_multi_rename_dialog` and `ensure_demo_zip_archive` helpers in `scripts/record_demo.py`
- [ ] Task 2: Implement `run_act_10` in `build_curriculum` with bilingual banners and HUD shortcuts
- [ ] Task 3: Update `--act` choices to include `10` and wire Act 10 into execution pipeline
- [ ] Task 4: Create unit and integration tests in `tests/test_demo_power_tools.py`
- [ ] Task 5: Verify standalone execution: `python scripts/record_demo.py --act 10 --no-countdown --speed 10.0 --auto-exit`
- [ ] Task 6: Run full test suite to guarantee zero regressions
- [ ] Task 7: Conduct `grill-me` audit and stress-testing before review
