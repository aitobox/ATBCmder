"""Directory watcher backed by FSEvents streams.

On macOS ``QFileSystemWatcher.addPath`` stats every child of the directory
before it returns: 0.6 to 1.0 s for 50,000 entries, on the GUI thread, before
the folder can be listed. An FSEvents stream with file-level events reports
the same changes and starts in about 1 ms whatever the folder size.

``DirWatcher`` keeps the part of the ``QFileSystemWatcher`` API that
``FileSystemModel`` uses. Each watched directory gets its own stream, and all
streams live on one shared daemon thread that runs a CFRunLoop. Only that
thread touches a stream: the GUI thread hands it work as a run-loop block and
waits for the result. A stream reports a change to the directory itself or to
a direct child, as ``QFileSystemWatcher`` does, and the report reaches the GUI
thread through a queued signal. ``childrenChanged`` also names the children that
changed, so a listing can update just those entries; it names none (``None``)
when the whole listing has to be read again.

A directory falls back to ``QFileSystemWatcher`` when pyobjc's FSEvents
bindings are missing or its stream does not start.
"""
from __future__ import annotations

import atexit
import fcntl
import importlib
import logging
import os
import sys
import threading
import unicodedata
from typing import Any, Callable, Sequence

from PySide6.QtCore import QCoreApplication, QFileSystemWatcher, QObject, Qt, Signal, Slot

logger = logging.getLogger(__name__)

# pyobjc builds these modules lazily, so type checkers cannot see their names.
try:
    CoreFoundation: Any = importlib.import_module("CoreFoundation")
    FSEvents: Any = importlib.import_module("FSEvents")
except ImportError:
    FSEvents = None
    logger.debug("pyobjc FSEvents bindings missing; directories use QFileSystemWatcher")

_LATENCY_S = 0.05


def _on_disk_path(path: str) -> str:
    """*path* as FSEvents spells it: symlinks resolved, on-disk case, NFC."""
    try:
        fd = os.open(path, os.O_RDONLY)
    except OSError:
        real = os.path.realpath(path)
    else:
        try:
            real = os.fsdecode(fcntl.fcntl(fd, fcntl.F_GETPATH, bytes(1024)).split(b"\0", 1)[0])
        finally:
            os.close(fd)
    return unicodedata.normalize("NFC", real)


# FSEvents could not deliver every event (kernel or client queue overflow) and
# asks the client to rescan the reported directory and everything below it.
_RESCAN_FLAGS = 0x1 | 0x2 | 0x4  # MustScanSubDirs | UserDropped | KernelDropped


def _changed_children(
    root: str, paths: Sequence[bytes | str], flags: Sequence[int] = ()
) -> tuple[bool, frozenset[str] | None]:
    """Whether an event batch changed *root*'s listing, and which direct children it changed.

    Returns ``(False, None)`` when the batch did not touch the listing, and
    ``(True, names)`` with the names of the changed children as FSEvents spells
    them. The names are ``None`` when only a full re-read is safe: *root* itself
    changed (its attributes, or it moved away: RootChanged is reported at
    *root*), or FSEvents dropped events and asks for a rescan of *root* or of a
    directory above it.
    """
    touched = False
    names: set[str] | None = set()
    for i, raw in enumerate(paths):
        spelled = os.fsdecode(raw).rstrip("/") or "/"
        path = unicodedata.normalize("NFC", spelled)
        if path == root:
            touched, names = True, None
        elif os.path.dirname(path) == root:
            touched = True
            if names is not None:
                names.add(os.path.basename(spelled))
        elif i < len(flags) and flags[i] & _RESCAN_FLAGS and (path == "/" or root.startswith(path + "/")):
            touched, names = True, None
    if not touched:
        return False, None
    return True, None if names is None else frozenset(names)


class _Relay(QObject):
    """Carries stream events from the run-loop thread to the GUI thread."""

    changed = Signal(object, object)  # the _Stream whose directory changed, its changed names or None


class _Stream:
    """The FSEvents stream for one watched directory."""

    def __init__(self, path: str, loop: _RunLoop, relay: _Relay) -> None:
        self.path = path  # as the caller spelled it; directoryChanged reports this
        self.root = _on_disk_path(path)
        self.loop = loop
        self.ref: Any = None  # the FSEventStreamRef while it runs; loop thread only

        def on_events(_ref: Any, _info: Any, _count: int, paths: Sequence[bytes], flags: Any, _ids: Any) -> None:
            touched, names = _changed_children(self.root, paths, flags)
            if touched:
                relay.changed.emit(self, names)

        self.callback = on_events


class _RunLoop:
    """A daemon thread running the CFRunLoop that every stream is scheduled on."""

    def __init__(self) -> None:
        self.stopped = False
        self._cf_loop: Any = None
        self._running: set[_Stream] = set()  # loop thread only
        started = threading.Event()
        self._thread = threading.Thread(target=self._run, args=(started,), name="DirWatcher", daemon=True)
        self._thread.start()
        started.wait()

    def _run(self, started: threading.Event) -> None:
        self._cf_loop = CoreFoundation.CFRunLoopGetCurrent()
        # CFRunLoopRun returns at once while the loop has no source; this timer never fires.
        keep_alive = CoreFoundation.CFRunLoopTimerCreate(
            None, CoreFoundation.CFAbsoluteTimeGetCurrent() + 1e9, 0, 0, 0, lambda *_: None, None
        )
        CoreFoundation.CFRunLoopAddTimer(self._cf_loop, keep_alive, CoreFoundation.kCFRunLoopDefaultMode)
        started.set()
        CoreFoundation.CFRunLoopRun()

    def _call[T](self, fn: Callable[[], T]) -> T:
        """Run *fn* on the loop thread and wait for its result."""
        done = threading.Event()
        result: list[T] = []
        error: list[Exception] = []

        def block() -> None:
            try:
                result.append(fn())
            except Exception as exc:
                error.append(exc)
            finally:
                done.set()

        CoreFoundation.CFRunLoopPerformBlock(self._cf_loop, CoreFoundation.kCFRunLoopDefaultMode, block)
        CoreFoundation.CFRunLoopWakeUp(self._cf_loop)
        done.wait()
        if error:
            raise error[0]
        return result[0]

    def start(self, stream: _Stream) -> bool:
        """Create and start *stream*'s FSEvents stream; False if FSEvents refused it."""

        def create() -> bool:
            ref = FSEvents.FSEventStreamCreate(
                None,
                stream.callback,
                None,
                [stream.root],
                FSEvents.kFSEventStreamEventIdSinceNow,
                _LATENCY_S,
                FSEvents.kFSEventStreamCreateFlagFileEvents
                | FSEvents.kFSEventStreamCreateFlagNoDefer
                | FSEvents.kFSEventStreamCreateFlagWatchRoot,
            )
            if ref is None:
                return False
            FSEvents.FSEventStreamScheduleWithRunLoop(ref, self._cf_loop, CoreFoundation.kCFRunLoopDefaultMode)
            if not FSEvents.FSEventStreamStart(ref):
                FSEvents.FSEventStreamInvalidate(ref)
                FSEvents.FSEventStreamRelease(ref)
                return False
            stream.ref = ref
            self._running.add(stream)
            return True

        return self._call(create)

    def stop_stream(self, stream: _Stream) -> None:
        """Stop and release *stream*; a no-op once it or this loop has stopped."""
        if not self.stopped:
            self._call(lambda: self._release(stream))

    def _release(self, stream: _Stream) -> None:
        if stream in self._running:
            self._running.remove(stream)
            FSEvents.FSEventStreamStop(stream.ref)
            FSEvents.FSEventStreamInvalidate(stream.ref)
            FSEvents.FSEventStreamRelease(stream.ref)
            stream.ref = None

    def stop(self) -> None:
        """Release every running stream and end the thread."""
        if self.stopped:
            return
        self.stopped = True

        def stop_all() -> None:
            for stream in list(self._running):
                self._release(stream)
            CoreFoundation.CFRunLoopStop(self._cf_loop)

        self._call(stop_all)
        self._thread.join(2)


_relay: _Relay | None = None
_loop: _RunLoop | None = None


def _shared_relay() -> _Relay:
    global _relay
    if _relay is None:
        _relay = _Relay()
    return _relay


def _shared_loop() -> _RunLoop:
    global _loop
    if _loop is None:
        _loop = _RunLoop()
        app = QCoreApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(stop_shared_loop)
    return _loop


def stop_shared_loop() -> None:
    """Release every stream and end the run-loop thread; the next watch starts a new one."""
    global _loop
    loop, _loop = _loop, None
    if loop is not None:
        loop.stop()


# atexit runs the last handler registered first, so this runs before the exit
# cleanup that PySide registers when QtCore is imported.
atexit.register(stop_shared_loop)


def _stop_streams(streams: dict[str, _Stream]) -> None:
    for stream in streams.values():
        stream.loop.stop_stream(stream)
    streams.clear()


_watch_limit_warned = False


def _warn_watch_limit(path: str) -> None:
    """Log once that the OS refused a directory watch (inotify limit on Linux)."""
    global _watch_limit_warned
    if _watch_limit_warned:
        return
    _watch_limit_warned = True
    if sys.platform.startswith("linux"):
        logger.warning(
            "Could not watch %s for changes; the inotify watch limit may be exhausted "
            "(raise fs.inotify.max_user_watches). Panels refresh on demand instead.",
            path,
        )
    else:
        logger.warning("Could not watch %s for changes; panels refresh on demand instead.", path)


class DirWatcher(QObject):
    """Drop-in for the directory half of ``QFileSystemWatcher``, backed by FSEvents."""

    directoryChanged = Signal(str)
    # The directory, and the names of its changed children, or None when the
    # whole listing must be read again (always None from the fallback).
    childrenChanged = Signal(str, object)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._streams: dict[str, _Stream] = {}
        self._fallback: QFileSystemWatcher | None = None
        _shared_relay().changed.connect(self._on_stream_changed, Qt.ConnectionType.QueuedConnection)
        # Captures the dict, not self: this object is half destroyed when the slot runs.
        streams = self._streams
        self.destroyed.connect(lambda *_: _stop_streams(streams))

    def directories(self) -> list[str]:
        fallback = self._fallback.directories() if self._fallback is not None else []
        return [*self._streams, *fallback]

    def addPath(self, path: str) -> bool:
        if path in self.directories():
            return False
        if FSEvents is not None:
            loop = _shared_loop()
            stream = _Stream(path, loop, _shared_relay())
            if loop.start(stream):
                self._streams[path] = stream
                return True
            logger.debug("FSEvents stream did not start for %s; using QFileSystemWatcher", path)
        if self._fallback is None:
            self._fallback = QFileSystemWatcher(self)
            self._fallback.directoryChanged.connect(self._on_fallback_changed)
        added = self._fallback.addPath(path)
        if not added and os.path.isdir(path):
            _warn_watch_limit(path)
        return added

    def removePaths(self, paths: list[str]) -> list[str]:
        """Stop watching *paths*; returns the ones that were not being watched."""
        not_streamed = []
        for path in paths:
            stream = self._streams.pop(path, None)
            if stream is None:
                not_streamed.append(path)
            else:
                stream.loop.stop_stream(stream)
        if self._fallback is None or not not_streamed:
            return not_streamed
        return self._fallback.removePaths(not_streamed)

    @Slot(object, object)
    def _on_stream_changed(self, stream: _Stream, names: frozenset[str] | None) -> None:
        if self._streams.get(stream.path) is stream:
            self.directoryChanged.emit(stream.path)
            self.childrenChanged.emit(stream.path, names)

    @Slot(str)
    def _on_fallback_changed(self, path: str) -> None:
        # QFileSystemWatcher does not say what changed.
        self.directoryChanged.emit(path)
        self.childrenChanged.emit(path, None)
