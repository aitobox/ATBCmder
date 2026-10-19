"""
Qt / PySide6 utility functions.
"""

from PySide6.QtCore import QThread
from PySide6.QtWidgets import QLayout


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
