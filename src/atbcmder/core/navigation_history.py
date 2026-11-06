"""
Navigation history — per-tab back/forward directory history with selection memory.
"""

from __future__ import annotations

from collections import deque
from typing import Optional, Set

from PySide6.QtCore import QObject, Signal

from atbcmder.core.config import Config


class NavigationHistory(QObject):
    """Manages back/forward navigation history for a single panel tab."""

    history_changed = Signal()

    def __init__(self, max_size: int = 100) -> None:
        super().__init__()
        self._max_size = max_size
        self._back_stack: list[str] = []
        self._forward_stack: list[str] = []
        self._recent_paths: list[str] = []
        self._selection_cache: dict[str, set[str]] = {}  # dirpath → selected filenames
        self._cursor_cache: dict[str, str] = {}
        self._current: Optional[str] = None

    # --- navigation ---

    def set_current(self, path: str) -> None:
        if path == self._current:
            self._touch_recent(path)
            return
        self._current = path
        self._touch_recent(path)
        self.history_changed.emit()

    def push(self, path: str, selection: Optional[set[str]] = None,
             cursor: Optional[str] = None) -> None:
        """Add *path* to history, clearing forward stack."""
        if self._current is not None and path == self._current:
            if selection is not None:
                self.save_selection(self._current, selection)
            if cursor:
                self.save_cursor(self._current, cursor)
            self._touch_recent(path)
            return

        if self._current and selection is not None:
            self.save_selection(self._current, selection)
        if self._current and cursor:
            self.save_cursor(self._current, cursor)

        if self._current:
            self._back_stack.append(self._current)

        # Trim
        if len(self._back_stack) > self._max_size:
            self._back_stack.pop(0)

        self._forward_stack.clear()
        self._current = path
        self._touch_recent(path)
        self.history_changed.emit()

    def back(self) -> Optional[str]:
        """Go back. Returns the previous path or None."""
        if not self._back_stack:
            return None
        if self._current:
            self._forward_stack.append(self._current)
        self._current = self._back_stack.pop()
        self._touch_recent(self._current)
        self.history_changed.emit()
        return self._current

    def forward(self) -> Optional[str]:
        """Go forward. Returns the next path or None."""
        if not self._forward_stack:
            return None
        if self._current:
            self._back_stack.append(self._current)
        self._current = self._forward_stack.pop()
        self._touch_recent(self._current)
        self.history_changed.emit()
        return self._current

    # --- transactional support (used to roll back failed navigations) ---

    def snapshot(self) -> tuple[list[str], list[str], Optional[str]]:
        """Return the back stack, forward stack and current path."""
        return list(self._back_stack), list(self._forward_stack), self._current

    def restore(self, snap: tuple[list[str], list[str], Optional[str]]) -> None:
        """Restore a state previously returned by :meth:`snapshot`."""
        back, forward, current = snap
        self._back_stack = list(back)
        self._forward_stack = list(forward)
        self._current = current
        self.history_changed.emit()

    def discard(self, path: str) -> None:
        """Drop *path* (e.g. a directory that no longer opens) from back/forward stacks."""
        back = [p for p in self._back_stack if p != path]
        forward = [p for p in self._forward_stack if p != path]
        if back == self._back_stack and forward == self._forward_stack:
            return
        self._back_stack = back
        self._forward_stack = forward
        self.history_changed.emit()

    # --- query ---

    def can_go_back(self) -> bool:
        return len(self._back_stack) > 0

    def can_go_forward(self) -> bool:
        return len(self._forward_stack) > 0

    @property
    def current(self) -> Optional[str]:
        return self._current

    def get_back_list(self, limit: int = 10) -> list[str]:
        """Return last *limit* back entries (most recent first)."""
        return list(reversed(self._back_stack[-limit:]))

    def get_forward_list(self, limit: int = 10) -> list[str]:
        """Return next *limit* forward entries (most recent first)."""
        return list(reversed(self._forward_stack[-limit:]))

    def get_recent_list(self, limit: int = 20) -> list[str]:
        return self._recent_paths[:limit]

    MAX_CACHE_ENTRIES = 200

    def _bound_cache(self, cache: dict) -> None:
        while len(cache) > self.MAX_CACHE_ENTRIES:
            oldest = next(iter(cache))
            del cache[oldest]

    # --- selection memory ---

    def get_selection(self, path: str) -> Set[str]:
        """Return the saved selection for *path*."""
        return self._selection_cache.get(path, set())

    def save_selection(self, path: str, selection: set[str]) -> None:
        """Save the current selection for *path*."""
        self._selection_cache[path] = selection
        self._bound_cache(self._selection_cache)

    def get_cursor(self, path: str) -> Optional[str]:
        return self._cursor_cache.get(path)

    def save_cursor(self, path: str, cursor: str) -> None:
        self._cursor_cache[path] = cursor
        self._bound_cache(self._cursor_cache)

    # --- manage ---

    def clear(self) -> None:
        """Clear all history."""
        self._back_stack.clear()
        self._forward_stack.clear()
        self._recent_paths.clear()
        self._selection_cache.clear()
        self._cursor_cache.clear()
        self._current = None
        self.history_changed.emit()

    def _touch_recent(self, path: str) -> None:
        if not path:
            return
        if path in self._recent_paths:
            self._recent_paths.remove(path)
        self._recent_paths.insert(0, path)
        if len(self._recent_paths) > self._max_size:
            del self._recent_paths[self._max_size:]
