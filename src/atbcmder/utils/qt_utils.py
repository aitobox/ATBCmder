"""
Qt / PySide6 utility functions.
"""

from __future__ import annotations

import sys
from PySide6.QtCore import QThread
from PySide6.QtWidgets import QLayout

_ORPHANED_RUNNING_QTHREADS: set[QThread] = set()


def clear_layout(layout: QLayout | None) -> None:
    """Recursively delete all widgets, child layouts, and spacer items from a QLayout."""
    if layout is None:
        return
    while layout.count() > 0:
        item = layout.takeAt(0)
        if item is None:
            continue
        w = item.widget()
        if w is not None:
            w.setParent(None)
            w.deleteLater()
        child_layout = item.layout()
        if child_layout is not None:
            clear_layout(child_layout)
            child_layout.deleteLater()


def is_thread_running(thread: QThread | None) -> bool:
    """
    Safely check if a QThread (or worker subclass) is valid and currently running.
    Prevents 'RuntimeError: libshiboken: Internal C++ object already deleted'
    when checking threads whose C++ objects have been deleted via deleteLater().
    """
    if thread is None:
        return False
    try:
        import shiboken6
        if not shiboken6.isValid(thread):
            return False
        return thread.isRunning()
    except (RuntimeError, TypeError):
        return False


def safe_qthread_cleanup(thread: QThread | None, wait_ms: int = 500) -> None:
    """Safely interrupt, quit, and wait for a QThread.

    If the thread does not terminate within ``wait_ms``, it is retained in
    ``_ORPHANED_RUNNING_QTHREADS`` to prevent Python GC and Shiboken from deleting
    the underlying C++ QThread object while the native OS thread is still executing,
    which would otherwise trigger a fatal abort:
    ``QThread: Destroyed while thread '' is still running``.
    """
    if thread is None:
        return
    try:
        import shiboken6
        if not shiboken6.isValid(thread):
            return
    except Exception:
        return

    try:
        if not thread.isRunning():
            return
        if hasattr(thread, "cancel") and callable(thread.cancel):
            try:
                thread.cancel()
            except Exception:
                pass
        thread.requestInterruption()
        thread.quit()
        if not thread.wait(wait_ms):
            # Still running: anchor in global retention set to prevent C++ destruction on GC
            _ORPHANED_RUNNING_QTHREADS.add(thread)
            try:
                thread.finished.connect(
                    lambda *args, t=thread: _ORPHANED_RUNNING_QTHREADS.discard(t)
                )
            except Exception:
                pass
    except (RuntimeError, TypeError, Exception):
        pass


def reap_orphaned_qthreads() -> None:
    """Sweep and remove any stopped threads from the orphan retention set."""
    for thread in list(_ORPHANED_RUNNING_QTHREADS):
        if not is_thread_running(thread):
            _ORPHANED_RUNNING_QTHREADS.discard(thread)


def _safe_qthread_del(self: QThread) -> None:
    """Universal __del__ handler for QThread to prevent crash on garbage collection."""
    safe_qthread_cleanup(self, wait_ms=100)


def install_qthread_lifecycle_safety() -> None:
    """Install safe deletion handler on PySide6.QtCore.QThread."""
    try:
        if getattr(QThread, "_lifecycle_safety_installed", False):
            return
        QThread.__del__ = _safe_qthread_del
        QThread._lifecycle_safety_installed = True
    except Exception:
        pass


# Automatically install lifecycle safety upon importing qt_utils
install_qthread_lifecycle_safety()

