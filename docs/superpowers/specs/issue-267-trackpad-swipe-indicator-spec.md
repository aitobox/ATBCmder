# Issue #267 Spec: Floating Arrow Gesture Feedback Overlay for Trackpad Swipe Navigation

## Summary
Provide a sleek, translucent, non-blocking floating circular arrow overlay (`SwipeGestureIndicatorOverlay`) on the active file view (`FileTableView` or `ThumbnailView`) whenever a two-finger horizontal trackpad swipe triggers directory history navigation (`back` / `forward`).

## Design
1. **Overlay Widget (`src/atbcmder/ui/swipe_gesture_indicator.py`)**:
   - `SwipeGestureIndicatorOverlay(QWidget)`:
     - Attached as a child of the target view's `viewport()`, hidden initially.
     - Sets `Qt.WidgetAttribute.WA_TransparentForMouseEvents` and `Qt.FocusPolicy.NoFocus`.
     - Fixed `68x68` container (`56x56` circular badge + `6px` shadow margin), `20px` horizontal edge margin (`BACK` on left, `FORWARD` on right, vertically centered, clamped for narrow panels).
     - `show_direction(direction: str)` validates `BACK` / `FORWARD`, updates geometry, shows & raises, runs `QGraphicsOpacityEffect` + `QPropertyAnimation` fade-in (120ms) -> hold `QTimer` (450ms) -> fade-out (220ms) -> `hide()`.
     - Rapid re-triggers stop active animations/timers and increment a generation guard so stale fade-outs never hide a new gesture and no timers/widgets leak.
     - Installs a `Resize` event filter on the host widget to reposition automatically.
     - `paintEvent` renders theme-aware Light/Dark styling from `ThemeManager.instance().tokens()` (fallback `QPalette`), painted soft shadow halo, translucent circular background, 1px border, and crisp vector directional arrow (`←` / `→`).
   - Helper `show_swipe_indicator(host: QWidget, direction: str) -> SwipeGestureIndicatorOverlay` creates/reuses a single overlay stored on `host._swipe_indicator`.
2. **View Integration**:
   - `FileTableView._on_trackpad_navigate(direction)`: call `show_swipe_indicator(self.viewport(), direction)`.
   - `ThumbnailView._on_trackpad_navigate(direction)`: call `show_swipe_indicator(self.viewport(), direction)`.

## Implementation Task List
- [x] Task 1: Write unit & integration tests in `tests/panels/test_swipe_gesture_indicator.py`
- [x] Task 2: Implement `SwipeGestureIndicatorOverlay` and `show_swipe_indicator` in `src/atbcmder/ui/swipe_gesture_indicator.py`
- [x] Task 3: Integrate overlay trigger in `FileTableView._on_trackpad_navigate` and `ThumbnailView._on_trackpad_navigate`
- [x] Task 4: Verify `ruff` and domain tests pass and complete `grill-me` audit
