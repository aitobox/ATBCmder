"""Trackpad two-finger horizontal swipe → directory history navigation (issue #185).

``TrackpadNavigationFilter`` is installed on a file view's viewport. It watches
phased ``QWheelEvent``s (trackpad gestures) and fires ``on_navigate("back")`` or
``on_navigate("forward")`` once per gesture when an intentional horizontal swipe
crosses a distance or velocity threshold. Mouse-wheel events (no phase) and
vertical scrolling pass through untouched.
"""
from __future__ import annotations

import logging
from collections.abc import Callable

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtGui import QNativeGestureEvent, QWheelEvent

logger = logging.getLogger(__name__)

# Accumulated horizontal travel (px) that triggers navigation on its own.
# Tuned for responsive swipe navigation without accidental triggers.
DISTANCE_THRESHOLD_PX = 80.0
# Fast flicks trigger earlier: average speed (px/ms) over the gesture so far ...
VELOCITY_THRESHOLD_PX_PER_MS = 0.8
# ... provided at least this much horizontal travel has happened (filters jitter).
VELOCITY_MIN_DISTANCE_PX = 30.0
# Horizontal must dominate vertical by this factor over the whole gesture (accommodates natural wrist arcs).
DOMINANCE_RATIO = 1.2

BACK = "back"
FORWARD = "forward"


class TrackpadNavigationFilter(QObject):
    """Detects horizontal two-finger swipes and reports a navigation direction."""

    def __init__(
        self,
        on_navigate: Callable[[str], None],
        is_enabled: Callable[[], bool],
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._on_navigate = on_navigate
        self._is_enabled = is_enabled
        self._last_native_ms: int = 0
        self._reset()

    def _reset(self) -> None:
        self._active = False
        self._triggered = False
        self._dx = 0.0
        self._dy = 0.0
        self._start_ms: int | None = None

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        etype = event.type()
        if etype == QEvent.Type.Wheel:
            return self.handle_wheel(event)  # type: ignore[arg-type]
        if etype == QEvent.Type.NativeGesture:
            return self.handle_native_gesture(event)  # type: ignore[arg-type]
        return False

    def handle_native_gesture(self, event: QNativeGestureEvent) -> bool:
        """Process one native gesture event (e.g. macOS SwipeNativeGesture)."""
        if not self._is_enabled():
            return False

        if event.gestureType() != Qt.NativeGestureType.SwipeNativeGesture:
            return False

        now_ms = event.timestamp()
        if self._last_native_ms and now_ms and (now_ms - self._last_native_ms) < 300:
            return True
        self._last_native_ms = now_ms

        dx = 0.0
        if hasattr(event, "delta"):
            try:
                pt = event.delta()
                if hasattr(pt, "x"):
                    dx = float(pt.x())
            except Exception as exc:  # Event lacks a delta; try value() next.
                logger.debug("Failed to read native gesture delta: %s", exc)
        if dx == 0.0 and hasattr(event, "value"):
            try:
                dx = float(event.value())
            except Exception as exc:  # No usable delta; the gesture is ignored.
                logger.debug("Failed to read native gesture value: %s", exc)

        if dx == 0.0:
            return False

        # In macOS AppKit NSEventTypeSwipe: deltaX > 0 is Swipe Left (Back), deltaX < 0 is Swipe Right (Forward).
        direction = BACK if dx > 0 else FORWARD
        self._on_navigate(direction)
        return True

    def handle_wheel(self, event: QWheelEvent) -> bool:
        """Process one wheel event. Returns True when the event is consumed."""
        if not self._is_enabled():
            self._reset()
            return False

        phase = event.phase()
        if phase == Qt.ScrollPhase.NoScrollPhase:
            return False  # classic mouse wheel: never a swipe gesture

        if phase == Qt.ScrollPhase.ScrollBegin:
            self._reset()
            self._active = True
            self._start_ms = event.timestamp()
            self._accumulate(event)
            return False

        if phase == Qt.ScrollPhase.ScrollMomentum:
            # Inertia never navigates; swallow it only after this gesture navigated
            # so the list does not keep drifting sideways.
            return self._triggered

        if phase == Qt.ScrollPhase.ScrollEnd:
            consumed = self._triggered
            self._active = False
            self._dx = self._dy = 0.0
            self._start_ms = None
            # Keep _triggered so trailing momentum events stay swallowed;
            # the next ScrollBegin resets it.
            return consumed

        # ScrollUpdate
        if self._triggered:
            return True
        if not self._active:
            # Update without a Begin (e.g. filter enabled mid-gesture): start here.
            self._active = True
            self._start_ms = event.timestamp()
        self._accumulate(event)
        direction = self._detect(event.timestamp())
        if direction is None:
            return False
        self._triggered = True
        self._on_navigate(direction)
        return True

    def _accumulate(self, event: QWheelEvent) -> None:
        delta = event.pixelDelta()
        if delta.isNull():
            angle = event.angleDelta()
            dx, dy = angle.x() / 8.0, angle.y() / 8.0  # degrees ≈ px for coarse devices
        else:
            dx, dy = float(delta.x()), float(delta.y())
        # Normalise to physical finger direction: with "natural" scrolling the
        # deltas are reported inverted.
        if not event.inverted():
            dx, dy = -dx, -dy
        self._dx += dx
        self._dy += dy

    def _detect(self, now_ms: int) -> str | None:
        adx, ady = abs(self._dx), abs(self._dy)
        if adx <= DOMINANCE_RATIO * ady:
            return None
        hit = adx >= DISTANCE_THRESHOLD_PX
        if not hit and adx >= VELOCITY_MIN_DISTANCE_PX and self._start_ms is not None:
            elapsed = max(1, now_ms - self._start_ms)
            hit = adx / elapsed >= VELOCITY_THRESHOLD_PX_PER_MS
        if not hit:
            return None
        return BACK if self._dx < 0 else FORWARD
