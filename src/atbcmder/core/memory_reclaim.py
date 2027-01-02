"""Batch GUI-safe reclamation hints without owning or discarding user resources."""
from __future__ import annotations

import gc
import logging
import math
from collections import deque
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from enum import Enum
from time import monotonic

from PySide6.QtCore import QEvent, QObject, QThread, QTimer, Qt, Signal, Slot
from PySide6.QtWidgets import QApplication

from atbcmder.platform.macos_memory import (
    MemoryCompactionReport,
    compact_memory_detailed,
    get_current_rss_bytes,
    release_allocator_memory,
)

logger = logging.getLogger(__name__)


class ReclaimReason(Enum):
    """Finite, content-free hints from existing accepted-close paths."""

    VIEWER_CLOSED = "viewer_closed"
    EDITOR_CLOSED = "editor_closed"


@dataclass(frozen=True, slots=True)
class ReclaimRecord:
    """Bounded scalar telemetry; RSS changes are not footprint savings."""

    reasons: tuple[ReclaimReason, ...]
    request_count: int
    started_at: float
    report: MemoryCompactionReport | None
    rss_before: int | None
    rss_after: int | None
    status: str


_INPUT_EVENTS = frozenset({
    QEvent.Type.KeyPress, QEvent.Type.KeyRelease, QEvent.Type.InputMethod,
    QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease,
    QEvent.Type.MouseButtonDblClick, QEvent.Type.MouseMove, QEvent.Type.Wheel,
    QEvent.Type.TouchBegin, QEvent.Type.TouchUpdate, QEvent.Type.TouchEnd,
    QEvent.Type.TabletPress, QEvent.Type.TabletMove, QEvent.Type.TabletRelease,
    QEvent.Type.NativeGesture, QEvent.Type.DragEnter, QEvent.Type.DragMove,
    QEvent.Type.Drop,
})


class MemoryReclaimCoordinator(QObject):
    """One application's GUI-thread-only, best-effort reclamation scheduler.

    Interaction-idle does not mean all background operations have stopped.
    This module never closes resources, cancels workers or clears caches itself;
    owners of warm caches drop them when :attr:`reclaiming` is emitted. No
    system-pressure input is available in this first batch. Full collection is
    synchronous and cannot promise a maximum GUI pause.
    """

    #: Emitted on the GUI thread right before a collection.
    reclaiming = Signal()

    def __init__(
        self,
        app: QApplication,
        *,
        clock: Callable[[], float] = monotonic,
        collector: Callable[[], MemoryCompactionReport] = compact_memory_detailed,
        sampler: Callable[[], int | None] = get_current_rss_bytes,
        allocator_reliever: Callable[[], int | None] = release_allocator_memory,
        allocator_delay_ms: int = 250,
    ) -> None:
        super().__init__(app)
        self._app = app
        self._clock = clock
        self._collector = collector
        self._sampler = sampler
        self._allocator_reliever = allocator_reliever
        self._allocator_delay_ms = max(1, int(allocator_delay_ms))
        self._allocator_pending = False
        self._last_input = clock()
        self._pending_since = 0.0
        self._pending: set[ReclaimReason] = set()
        self._pending_count = 0
        self._running = False
        self._stopped = False
        self._suspend_depth = 0
        self._next_allowed_at = 0.0
        self._cooldown_seconds = 30.0
        self._history: deque[ReclaimRecord] = deque(maxlen=64)

        self._allocator_timer = QTimer(self)
        self._allocator_timer.setSingleShot(True)
        self._allocator_timer.timeout.connect(self._flush_allocator_relief)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._check_pending)
        self._maintenance_timer = QTimer(self)
        self._maintenance_timer.setInterval(60000)
        self._maintenance_timer.timeout.connect(self._check_pending)

        # GC may run on another Python thread. Share only a GIL-protected flag;
        # neither this global callback nor its removal closure retains a QObject.
        gc_active = [False]
        self._gc_active = gc_active

        def track_gc(phase: str, info: dict[str, int]) -> None:
            gc_active[0] = phase == "start"

        def unregister_gc() -> None:
            try:
                gc.callbacks.remove(track_gc)
            except ValueError:
                pass

        self._unregister_gc = unregister_gc
        gc.callbacks.append(track_gc)
        self.destroyed.connect(unregister_gc)
        app.aboutToQuit.connect(self.stop)
        app.installEventFilter(self)
        self._maintenance_timer.start()

    @property
    def pending_count(self) -> int:
        """Return the saturated count of pending accepted-close hints."""
        return self._pending_count

    @property
    def history(self) -> tuple[ReclaimRecord, ...]:
        """Return immutable summaries of at most the latest 64 executions."""
        return tuple(self._history)

    def request_reclaim(self, reason: ReclaimReason) -> None:
        """Submit a scalar hint on the GUI thread, never collect inline."""
        if self._stopped:
            return
        if QThread.currentThread() != self.thread():
            raise RuntimeError("Reclamation hints must be submitted on the GUI thread")
        if not isinstance(reason, ReclaimReason):
            raise TypeError("A finite ReclaimReason is required")
        if not self._pending:
            self._pending_since = self._clock()
        self._pending.add(reason)
        self._pending_count = min(65535, self._pending_count + 1)
        self._allocator_pending = True
        if not self._suspend_depth and not self._allocator_timer.isActive():
            self._allocator_timer.start(self._allocator_delay_ms)
        if not self._running and not self._suspend_depth and not self._timer.isActive():
            self._arm()

    @contextmanager
    def suspend(self) -> Iterator[None]:
        """Prevent new collection during GUI teardown, including nested event loops."""
        if self._stopped:
            yield
            return
        if QThread.currentThread() != self.thread():
            raise RuntimeError("Reclamation suspension must run on the GUI thread")
        self._suspend_depth += 1
        try:
            yield
        finally:
            self._suspend_depth -= 1
            if not self._suspend_depth and not self._stopped:
                if self._allocator_pending and not self._allocator_timer.isActive():
                    self._allocator_timer.start(self._allocator_delay_ms)
                if self._pending and not self._running:
                    self._arm()

    def _arm(self, retry_seconds: float = 0.0) -> None:
        now = self._clock()
        due = max(
            self._pending_since + 0.5, self._last_input + 2.0,
            self._next_allowed_at, now + retry_seconds,
        )
        # Bound the Qt millisecond interval even after a long suspend/resume.
        delay_ms = min(2147483647, max(1, math.ceil((due - now) * 1000)))
        self._timer.start(delay_ms)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if not self._stopped and event.type() in _INPUT_EVENTS:
            self._last_input = self._clock()
        return False

    def _sample_rss(self) -> int | None:
        try:
            return self._sampler()
        except Exception:
            logger.debug("Reclamation RSS sample unavailable")
            return None

    @Slot()
    def _check_pending(self) -> None:
        if self._stopped or self._running or self._suspend_depth or not self._pending:
            return
        now = self._clock()
        if now < max(
            self._pending_since + 0.5, self._last_input + 2.0,
            self._next_allowed_at,
        ):
            self._arm()
            return
        if (
            self._gc_active[0]
            or self._app.activeModalWidget() is not None
            or self._app.mouseButtons() != Qt.MouseButton.NoButton
        ):
            self._arm(retry_seconds=1.0)
            return

        self._timer.stop()
        self._running = True
        reasons = tuple(sorted(self._pending, key=lambda reason: reason.value))
        count = self._pending_count
        claimed_since = self._pending_since
        self._pending.clear()
        self._pending_count = 0
        try:
            self.reclaiming.emit()
            before = self._sample_rss()
            if self._stopped:
                return
            # Sampling may release the GIL. Preserve this batch if another
            # collection started meanwhile; hints arriving in the sampler belong
            # to the pending batch too, not to an execution that never happened.
            if self._gc_active[0] or self._suspend_depth:
                self._pending_since = (
                    min(claimed_since, self._pending_since) if self._pending else claimed_since
                )
                self._pending.update(reasons)
                self._pending_count = min(65535, self._pending_count + count)
                return
            result = None
            try:
                result = self._collector()
            except Exception:
                logger.debug("Explicit memory reclamation failed")
            if self._stopped:
                return
            after = self._sample_rss()
            if self._stopped:
                return
            failed = result is None or result.gc_failed or result.allocator_failed
            effective = result is not None and (
                (result.gc_collected or 0) > 0 or (result.allocator_freed_bytes or 0) > 0
            )
            if failed:
                status = "failed"
            elif effective:
                status = "reclaimed"
            elif not result.allocator_available:
                status = "unsupported"
            else:
                status = "no_effect"
            self._history.append(ReclaimRecord(
                reasons, count, now, result, before, after, status,
            ))
            self._cooldown_seconds = (
                30.0 if effective and not failed
                else min(300.0, self._cooldown_seconds * 2)
            )
            self._next_allowed_at = self._clock() + self._cooldown_seconds
            logger.debug("Memory reclamation: %s, merged hints=%d", status, count)
        finally:
            self._running = False
            if self._pending and not self._stopped and not self._suspend_depth:
                self._arm(retry_seconds=1.0 if self._gc_active[0] else 0.0)

    @Slot()
    def _flush_allocator_relief(self) -> None:
        if self._stopped or self._suspend_depth or not self._allocator_pending:
            return
        self._allocator_pending = False
        try:
            self._allocator_reliever()
        except Exception:
            logger.debug("Fast allocator memory relief failed")

    @Slot()
    def stop(self) -> None:
        """Cancel scheduling and global observation before event-loop shutdown."""
        if self._stopped:
            return
        self._stopped = True
        self._allocator_timer.stop()
        self._allocator_pending = False
        self._timer.stop()
        self._maintenance_timer.stop()
        self._app.removeEventFilter(self)
        self._unregister_gc()
        self._pending.clear()
        self._pending_count = 0


def get_memory_reclaim_coordinator(app: QApplication) -> MemoryReclaimCoordinator:
    """Get the app-owned coordinator without retaining a window or loading viewers."""
    coordinator = getattr(app, "_atbcmder_memory_reclaim", None)
    if coordinator is None:
        coordinator = MemoryReclaimCoordinator(app)
        app._atbcmder_memory_reclaim = coordinator
    return coordinator
