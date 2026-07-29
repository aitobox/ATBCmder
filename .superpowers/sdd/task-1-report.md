# Task 1 Report: Delay Panel Loading to `showEvent` and Add `is_loaded`

## Implementation Overview

- **`src/atbcmder/ui/universal_viewer/base_panel.py`**:
  - Added `__init__(self, parent=None)` initializing `self._is_loaded = False`.
  - Added `@property def is_loaded(self) -> bool` returning `self._is_loaded`.
  - Updated `cleanup()` to reset `self._is_loaded = False`.

- **`src/atbcmder/ui/universal_viewer/dialog.py`**:
  - Modified `_load_file()` to only detect and stack the panel widget without triggering file IO.
  - Implemented `showEvent(self, event)` override in `UniversalViewerDialog` to check `if isinstance(panel, BaseViewerPanel) and not panel.is_loaded:` before calling `panel.load(self.filepath)`.
  - Kept exception handling in `showEvent` to fall back to `TextPanel` if custom panel loading fails.

- **Concrete Panels** (`TextPanel`, `MediaPanel`, `DocumentPanel`, `DataPanel`, `PdfPanel`):
  - Updated each panel's `load()` method to set `self._is_loaded = True`.

## TDD Evidence

### RED Phase
- **Command:** `PYTHONPATH=src pytest tests/test_text_panel_large_file.py::test_showEvent_triggers_load -v`
- **Output:**
  ```text
  tests/test_text_panel_large_file.py::test_showEvent_triggers_load FAILED [100%]
  E assert not True
  E  + where True = <tests.test_text_panel_large_file.DummyPanel ...>.load_called
  ```
- **Reason for Expected Failure:** `UniversalViewerDialog.__init__` was calling `_load_file()` which immediately invoked `panel.load()`, making `load_called` True prior to `showEvent`.

### GREEN Phase
- **Command:** `PYTHONPATH=src pytest tests/test_text_panel_large_file.py -v`
- **Output:**
  ```text
  tests/test_text_panel_large_file.py::test_showEvent_triggers_load PASSED [ 25%]
  tests/test_text_panel_large_file.py::test_showEvent_fallback_on_load_exception PASSED [ 50%]
  tests/test_text_panel_large_file.py::test_base_panel_is_loaded_property PASSED [ 75%]
  tests/test_text_panel_large_file.py::test_data_panel_is_loaded PASSED [100%]
  4 passed in 2.76s
  ```

## Files Changed

- `src/atbcmder/ui/universal_viewer/base_panel.py`
- `src/atbcmder/ui/universal_viewer/dialog.py`
- `src/atbcmder/ui/universal_viewer/text_panel.py`
- `src/atbcmder/ui/universal_viewer/media_panel.py`
- `src/atbcmder/ui/universal_viewer/document_panel.py`
- `src/atbcmder/ui/universal_viewer/data_panel.py`
- `src/atbcmder/ui/universal_viewer/pdf_panel.py`
- `tests/test_text_panel_large_file.py`

## Commits Created

- `d0e02a8` refactor(viewer): delay universal viewer panel load to showEvent

## Self-Review Findings

- verified that all concrete panels correctly initialize `_is_loaded` and set it to `True` upon successful load call.
- Verified that subsequent `showEvent` calls do not trigger redundant file loads when `is_loaded` is `True`.
- Pristine test output on focused panel test suite (4/4 passing).

---

## Reviewer Findings & Fixes

### Issues Addressed:
1. **Redundant Import:** Verified no redundant `from .text_panel import TextPanel` inside `showEvent` in `src/atbcmder/ui/universal_viewer/dialog.py`.
2. **Extra Cleanup Logic:** Removed `self._is_loaded = False` reset logic from `cleanup()` in `src/atbcmder/ui/universal_viewer/base_panel.py` as it was not specified in requirements. Updated corresponding test assertion in `tests/test_text_panel_large_file.py`.

### Verification Output:
```text
============================= test session starts ==============================
platform darwin -- Python 3.12.7, pytest-7.4.4, pluggy-1.6.0 -- /opt/homebrew/anaconda3/bin/python
cachedir: .pytest_cache
PySide6 6.11.1 -- Qt runtime 6.11.1 -- Qt compiled 6.11.1
rootdir: /Users/brainzhang/.gemini/antigravity/worktrees/ATBCmder/optimize_large_file_loading
plugins: qt-4.5.0, anyio-4.13.0
collected 4 items

tests/test_text_panel_large_file.py::test_showEvent_triggers_load PASSED [ 25%]
tests/test_text_panel_large_file.py::test_showEvent_fallback_on_load_exception PASSED [ 50%]
tests/test_text_panel_large_file.py::test_base_panel_is_loaded_property PASSED [ 75%]
tests/test_text_panel_large_file.py::test_data_panel_is_loaded PASSED    [100%]

============================== 4 passed in 0.42s ===============================
```

### Commit Created:
- `6bc3c60` fix(viewer): remove extra cleanup logic and redundant imports

