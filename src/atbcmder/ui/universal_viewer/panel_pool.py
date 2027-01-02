"""Warm pool of viewer panels, so switching file types does not rebuild widget trees.

A host (the F3 window or Quick View) parks the panel it is leaving and takes it back
the next time a file needs that panel class. Only panels that declare
``BaseViewerPanel.REUSABLE`` are kept; web, media and office panels hold engines or
file handles and are released as soon as they are left.
"""
from __future__ import annotations

import logging
from collections import OrderedDict
from typing import Callable, Optional

from PySide6.QtCore import QObject
from PySide6.QtWidgets import QApplication, QWidget

from .base_panel import BaseViewerPanel

_log = logging.getLogger(__name__)

#: Parked panels kept by one host.
POOL_CAPACITY = 4


def release_panel(panel: QWidget) -> None:
    """Free everything *panel* holds and delete it."""
    if isinstance(panel, BaseViewerPanel):
        try:
            panel.cleanup()
        except Exception:
            _log.exception("Error cleaning up panel %s", type(panel).__name__)
    panel.deleteLater()


def on_memory_reclaim(release: Callable[[], None]) -> None:
    """Call *release* whenever the application reclaims memory."""
    app = QApplication.instance()
    if isinstance(app, QApplication):
        from atbcmder.core.memory_reclaim import get_memory_reclaim_coordinator
        get_memory_reclaim_coordinator(app).reclaiming.connect(release)


class PanelPool(QObject):
    """Keeps the most recently left reusable panels, one per class."""

    def __init__(self, parent: Optional[QObject] = None, *, capacity: int = POOL_CAPACITY) -> None:
        super().__init__(parent)
        self._capacity = capacity
        self._panels: OrderedDict[type[BaseViewerPanel], BaseViewerPanel] = OrderedDict()

    def panels(self) -> list[BaseViewerPanel]:
        """Parked panels, least recently used first."""
        return list(self._panels.values())

    def take(self, panel_cls: type) -> Optional[BaseViewerPanel]:
        """Hand out the parked panel of exactly *panel_cls*, if there is one."""
        return self._panels.pop(panel_cls, None)

    def retire(self, panel: QWidget) -> bool:
        """Park *panel* for reuse, or release it; return True when it was parked.

        The caller has already removed it from its layout.
        """
        if not isinstance(panel, BaseViewerPanel) or not panel.REUSABLE or self._capacity <= 0:
            release_panel(panel)
            return False
        try:
            panel.prepare_reuse()
        except Exception:
            _log.exception("Panel %s cannot be reused", type(panel).__name__)
            release_panel(panel)
            return False
        panel.hide()
        previous = self._panels.pop(type(panel), None)
        if previous is not None and previous is not panel:
            release_panel(previous)
        self._panels[type(panel)] = panel
        while len(self._panels) > self._capacity:
            release_panel(self._panels.popitem(last=False)[1])
        return True

    def clear(self) -> None:
        """Release every parked panel."""
        while self._panels:
            release_panel(self._panels.popitem()[1])
