# Issue #267 Implementation Plan

## Chunk 1: TDD Tests (`tests/panels/test_swipe_gesture_indicator.py`)
1. Test overlay initialization: hidden, `WA_TransparentForMouseEvents`, `NoFocus`, single reusable instance via `show_swipe_indicator`.
2. Test `BACK` positions near left edge and `FORWARD` positions near right edge, centered vertically, and adapts on parent resize.
3. Test rapid re-trigger cancels prior hold timer/animation without leaking instances and updates direction cleanly.
4. Test fade-out completes and hides the overlay.
5. Test `paintEvent` in both light and dark themes without errors.
6. Test `FileTableView._on_trackpad_navigate` and `ThumbnailView._on_trackpad_navigate` show the indicator and invoke `cm_ViewHistoryPrev` / `cm_ViewHistoryNext`.

## Chunk 2: Implementation
1. Create `src/atbcmder/ui/swipe_gesture_indicator.py`.
2. Update `src/atbcmder/ui/file_table_view.py` and `src/atbcmder/ui/thumbnail_view.py`.

## Chunk 3: Verification
1. Run `conda run -n ATBCmder ruff check src`.
2. Run `QT_QPA_PLATFORM=offscreen PYTHONPATH=src:. conda run -n ATBCmder python -m pytest tests/panels/test_swipe_gesture_indicator.py tests/platform/test_trackpad_navigation.py -v`.
