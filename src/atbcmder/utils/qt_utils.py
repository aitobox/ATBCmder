"""
Qt / PySide6 utility functions.
"""

from PySide6.QtCore import QThread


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
