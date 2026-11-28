"""
Embedded command line history (up/down navigation), persisted in the app config.

Typed commands are dispatched by ``MainWindow``; the former standalone parser here
was never wired to the UI and has been removed.
"""

from __future__ import annotations

from typing import Optional


# ---------------------------------------------------------------------------
# Command line history
# ---------------------------------------------------------------------------

class CommandHistory:
    """Manages command line history (up/down arrows)."""

    def __init__(self, max_size: int = 200) -> None:
        from collections import deque
        self._items: deque[str] = deque(maxlen=max_size)
        self._max_size = max_size
        self._cursor: int = -1       # current position for up/down navigation

    def add(self, command: str) -> None:
        """Add a command to history."""
        command = command.strip()
        if not command:
            return
        if self._items and self._items[-1] == command:
            return  # don't duplicate consecutive entries
        # deque(maxlen) automatically drops the oldest entry when full — O(1).
        self._items.append(command)
        self._cursor = len(self._items)

    def up(self) -> Optional[str]:
        """Get previous command (up arrow)."""
        if self._cursor > 0:
            self._cursor -= 1
            return self._items[self._cursor]
        return None

    def down(self) -> Optional[str]:
        """Get next command (down arrow)."""
        if self._cursor + 1 < len(self._items):
            self._cursor += 1
            return self._items[self._cursor]
        return None

    def reset_cursor(self) -> None:
        """Reset cursor to end of history."""
        self._cursor = len(self._items)

    def get_all(self) -> list[str]:
        """Return all history items."""
        return list(self._items)

    def clear(self) -> None:
        """Clear all history."""
        self._items.clear()
        self._cursor = -1

    def save(self) -> None:
        """Save to config (persistence)."""
        from atbcmder.core.config import Config
        Config().set("command_line", "history", list(self._items))

    def load(self) -> None:
        """Load from config."""
        from atbcmder.core.config import Config
        raw = Config().get("command_line", "history", default=[])
        if isinstance(raw, list):
            from collections import deque
            self._items = deque(
                (str(x) for x in raw[-self._max_size:]),
                maxlen=self._max_size,
            )
        self._cursor = len(self._items)