"""ThemeSubscription — leak-free ``ThemeManager.theme_changed`` subscriptions.

Viewer widgets used to connect bound methods to the application-wide
``ThemeManager.theme_changed`` signal and never disconnect them, so every
retired panel stayed reachable from the singleton.  A :class:`ThemeSubscription`
owns those connections: :meth:`release` drops them explicitly, and the owner's
``destroyed`` signal drops them as a safety net when ``cleanup()`` was skipped.
Bound-method slots are held weakly, so the subscription never keeps its owner
alive and never calls into a deleted widget.
"""
from __future__ import annotations

import logging
import weakref
from typing import Callable

from PySide6.QtCore import QObject
from shiboken6 import isValid

from atbcmder.utils.qt_utils import safe_disconnect

_log = logging.getLogger(__name__)

ThemeSlot = Callable[..., object]


def _theme_signal():  # PySide SignalInstance has no stable public type
    from atbcmder.core.theme_manager import ThemeManager
    return ThemeManager.instance().theme_changed


def _release_all(wrappers: list[Callable[..., None]]) -> None:
    """Disconnect every wrapper in *wrappers* and empty the list."""
    if not wrappers:
        return
    try:
        signal = _theme_signal()
    except Exception as exc:  # ThemeManager already gone at interpreter shutdown.
        _log.debug("ThemeManager unavailable during release: %s", exc)
        wrappers.clear()
        return
    for wrapper in wrappers:
        safe_disconnect(signal, wrapper)
    wrappers.clear()


class ThemeSubscription:
    """Tracks ``theme_changed`` connections made on behalf of *owner*."""

    def __init__(self, owner: QObject) -> None:
        self._owner_ref = weakref.ref(owner)
        self._wrappers: list[Callable[..., None]] = []
        self._slots: list[ThemeSlot] = []
        wrappers = self._wrappers
        # The closure holds only the wrapper list, never the owner.
        owner.destroyed.connect(lambda *_: _release_all(wrappers))

    @property
    def is_bound(self) -> bool:
        return bool(self._wrappers)

    def bind(self, slot: ThemeSlot) -> bool:
        """Connect *slot* once; return False when the theme signal is unavailable."""
        if slot in self._slots:
            return True
        if getattr(slot, "__self__", None) is not None:
            method_ref = weakref.WeakMethod(slot)  # type: ignore[arg-type]

            def resolve() -> ThemeSlot | None:
                return method_ref()
        else:
            def resolve() -> ThemeSlot | None:
                return slot

        owner_ref = self._owner_ref

        def wrapper(*args: object) -> None:
            owner = owner_ref()
            target = resolve()
            if owner is None or target is None or not isValid(owner):
                return
            target(*args)

        try:
            _theme_signal().connect(wrapper)
        except Exception as exc:  # Theme signal optional; widgets keep current colours.
            _log.debug("Failed to connect ThemeManager.theme_changed: %s", exc)
            return False
        self._wrappers.append(wrapper)
        self._slots.append(slot)
        return True

    def release(self) -> None:
        """Disconnect every slot bound through this object."""
        _release_all(self._wrappers)
        self._slots.clear()
