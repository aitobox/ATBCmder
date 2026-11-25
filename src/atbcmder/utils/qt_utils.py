"""
Qt / PySide6 utility functions.
"""

from __future__ import annotations

import contextlib
import sys
from collections.abc import Callable
import warnings

from PySide6.QtCore import SIGNAL, SLOT, QObject, QThread
from PySide6.QtWidgets import QLayout

try:
    import shiboken6
except ImportError:
    shiboken6 = None  # type: ignore[assignment]

_ORPHANED_RUNNING_QTHREADS: set[QThread] = set()
# Threads awaiting deferred deletion; see delete_thread_when_finished().
_PENDING_DELETE_QTHREADS: set[QThread] = set()


def safe_disconnect(signal: object, slot: object = None) -> None:
    """Disconnect *slot* from *signal* (or all slots when *slot* is None) without RuntimeWarning."""
    if signal is None:
        return
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        with contextlib.suppress(RuntimeError, TypeError):
            if slot is None:
                signal.disconnect()  # type: ignore[attr-defined]
            else:
                signal.disconnect(slot)  # type: ignore[attr-defined]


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
    if thread is None or sys.is_finalizing():
        return False
    if shiboken6 is None:
        return False
    try:
        if not shiboken6.isValid(thread):
            return False
        return thread.isRunning()
    except (RuntimeError, TypeError, Exception):
        return False


def delete_thread_when_finished(thread: QThread | None) -> None:
    """Schedule ``deleteLater`` for a QThread only once its native thread has stopped.

    Many workers shadow ``QThread.finished`` with a custom ``finished(bool, str)``
    signal emitted from *inside* ``run()``. Deleting the worker from that slot can
    destroy the QThread while ``run()`` is still unwinding, aborting with
    ``QThread: Destroyed while thread is still running``. This ties the deletion to
    the native ``finished()`` signal (reached by its C++ signature, since the
    Python attribute is shadowed) and keeps a Python reference until then so the
    garbage collector cannot destroy the thread early either.
    """
    if thread is None or sys.is_finalizing() or shiboken6 is None:
        return
    if not isinstance(thread, QObject):
        return
    try:
        if not shiboken6.isValid(thread):
            return
        if thread.isRunning():
            _PENDING_DELETE_QTHREADS.add(thread)
            thread.destroyed.connect(lambda *_, t=thread: _PENDING_DELETE_QTHREADS.discard(t))
            QObject.connect(thread, SIGNAL("finished()"), thread, SLOT("deleteLater()"))
            if thread.isRunning():
                return
            # Finished between the check and the connect: fall through.
        thread.wait(1000)
        thread.deleteLater()
    except RuntimeError:
        pass


def retire_cancelled_thread(
    thread: QThread | None,
    wait_ms: int,
    on_finished: Callable[[], None] | None = None,
) -> bool:
    """Let go of an already-cancelled worker without destroying it while it runs.

    Waits up to ``wait_ms`` for the worker to stop. If it is still running, it is
    anchored by :func:`delete_thread_when_finished` and ``on_finished`` (a bound
    method of a GUI-thread QObject, so it is delivered queued) is connected to the
    worker's native ``finished()``. Returns ``True`` when the worker is still
    running, so the caller can keep "Start" disabled until ``on_finished`` fires.
    Objects that are not QThreads (``None``, test doubles) are ignored.
    """
    if not isinstance(thread, QThread) or sys.is_finalizing() or shiboken6 is None:
        return False
    try:
        if not shiboken6.isValid(thread):
            return False
        if thread.isRunning() and not thread.wait(wait_ms):
            if on_finished is not None:
                QObject.connect(thread, SIGNAL("finished()"), on_finished)
            delete_thread_when_finished(thread)
            return thread.isRunning()
        delete_thread_when_finished(thread)
    except RuntimeError:
        pass
    return False


def safe_qthread_cleanup(thread: QThread | None, wait_ms: int = 500) -> None:
    """Safely interrupt, quit, and wait for a QThread.

    If the thread does not terminate within ``wait_ms``, it is retained in
    ``_ORPHANED_RUNNING_QTHREADS`` to prevent Python GC and Shiboken from deleting
    the underlying C++ QThread object while the native OS thread is still executing,
    which would otherwise trigger a fatal abort:
    ``QThread: Destroyed while thread '' is still running``.

    Never performs teardown, waiting, or resurrection when the Python interpreter is
    finalizing (e.g. during application exit), avoiding fatal crashes caused by module
    unloading or dynamic imports during Py_FinalizeEx.
    """
    if thread is None or sys.is_finalizing():
        return
    if shiboken6 is None:
        return
    try:
        if not shiboken6.isValid(thread):
            return
    except Exception:
        return

    with contextlib.suppress(RuntimeError, TypeError, Exception):
        if not thread.isRunning():
            return
        if hasattr(thread, "cancel") and callable(thread.cancel):
            with contextlib.suppress(Exception):
                thread.cancel()
        thread.requestInterruption()
        thread.quit()
        if not thread.wait(wait_ms):
            # Still running: anchor in global retention set to prevent C++ destruction on GC
            if not sys.is_finalizing():
                _ORPHANED_RUNNING_QTHREADS.add(thread)
                with contextlib.suppress(Exception):
                    QObject.connect(
                        thread,
                        SIGNAL("finished()"),
                        lambda *args, t=thread: _ORPHANED_RUNNING_QTHREADS.discard(t),
                    )
                if not thread.isRunning():
                    _ORPHANED_RUNNING_QTHREADS.discard(thread)


def reap_orphaned_qthreads() -> None:
    """Sweep and remove any stopped threads from the orphan retention set."""
    if sys.is_finalizing():
        return
    for thread in list(_ORPHANED_RUNNING_QTHREADS):
        if not is_thread_running(thread):
            _ORPHANED_RUNNING_QTHREADS.discard(thread)


def _safe_qthread_del(self: QThread) -> None:
    """Universal __del__ handler for QThread to prevent crash on garbage collection.

    Aborts immediately if Python is finalizing to prevent SIGABRT on app exit.
    """
    if sys.is_finalizing():
        return
    with contextlib.suppress(Exception):
        safe_qthread_cleanup(self, wait_ms=100)


def install_qthread_lifecycle_safety() -> None:
    """Install safe deletion handler on PySide6.QtCore.QThread."""
    with contextlib.suppress(Exception):
        if getattr(QThread, "_lifecycle_safety_installed", False):
            return
        QThread.__del__ = _safe_qthread_del
        QThread._lifecycle_safety_installed = True


# Automatically install lifecycle safety upon importing qt_utils
install_qthread_lifecycle_safety()

