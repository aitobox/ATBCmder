"""Asynchronous, Trash-only operations with application-owned worker lifetimes."""
from __future__ import annotations

import os
import stat
from dataclasses import dataclass

from PySide6.QtCore import QCoreApplication, QThread, Slot

from atbcmder.core.file_ops import FileOpResult


@dataclass(frozen=True, slots=True)
class TrashTarget:
    """Identity approved by the user, rechecked immediately before moving."""

    path: str
    real_path: str
    device: int
    inode: int
    kind: int

    @classmethod
    def capture(cls, path: str) -> TrashTarget:
        info = os.lstat(path)
        return cls(path, os.path.realpath(path), info.st_dev, info.st_ino, stat.S_IFMT(info.st_mode))


class TrashWorker(QThread):
    """Use the native Trash backend without any permanent-delete fallback.

    The application owns the worker, so closing a result window cannot destroy
    a running thread. At application exit an in-flight native move finishes
    before Qt destroys the thread; queued operations can still be interrupted.
    """

    def __init__(self, target: TrashTarget) -> None:
        app = QCoreApplication.instance()
        super().__init__(app)
        self.target = target
        self.result = FileOpResult(False)
        self.changed = False
        if app is not None:
            app.aboutToQuit.connect(self.wait)
        self.finished.connect(self._retire)

    def run(self) -> None:
        try:
            if self.isInterruptionRequested():
                return
            current = TrashTarget.capture(self.target.path)
            if current != self.target or current.kind not in (stat.S_IFREG, stat.S_IFDIR, stat.S_IFLNK):
                self.changed = True
                return
            # This is also the preferred backend of platform.macos.send_to_trash.
            # Import failure or a volume without Trash is an error, never delete.
            from send2trash import send2trash

            if self.isInterruptionRequested():
                return
            send2trash(self.target.path)
            self.result = FileOpResult(True)
        except Exception as exc:
            self.result = FileOpResult(False, str(exc))

    @Slot()
    def _retire(self) -> None:
        app = QCoreApplication.instance()
        if app is not None:
            app.aboutToQuit.disconnect(self.wait)
        self.deleteLater()
