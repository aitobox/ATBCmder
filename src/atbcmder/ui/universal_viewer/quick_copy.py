"""QuickCopy — the same copy commands for every viewer panel: path, name, text and summary."""
from __future__ import annotations

import datetime as dt
import logging
import os
import time
from typing import Callable, Iterator, Optional
from weakref import WeakMethod

from PySide6.QtCore import QObject, QTimer
from PySide6.QtGui import QAction, QGuiApplication, QKeyEvent, QKeySequence
from PySide6.QtWidgets import QWidget

from atbcmder.core.differ import detect_file_attributes
from atbcmder.core.i18n import tr

from ..in_window_feedback import notify_in_window
from .base_panel import BaseViewerPanel
from .structured_panel import format_size, local_date

_log = logging.getLogger(__name__)

#: Text files up to this size are copied as a whole.
MAX_TEXT_BYTES = 16 * 1024 * 1024
_MAX_TEXT_CHARS = 32 * 1024 * 1024
_SLICE_SECONDS = 0.02

PATH_KEYS, NAME_KEYS, TEXT_KEYS, SUMMARY_KEYS = "Ctrl+Shift+C", "Ctrl+Alt+C", "Ctrl+Shift+T", "Ctrl+Shift+I"


def read_text_file(filepath: str) -> str:
    """The whole text of *filepath*, or nothing for other kinds of files and very large ones."""
    try:
        if not os.path.isfile(filepath) or not 0 < os.path.getsize(filepath) <= MAX_TEXT_BYTES:
            return ""
        binary, encoding, _newline = detect_file_attributes(filepath)
        if binary:
            return ""
        with open(filepath, encoding=encoding, errors="replace", newline="") as stream:
            return stream.read()
    except (OSError, LookupError) as exc:
        _log.debug("No text from %s: %s", filepath, exc)
        return ""


#: Path or URI the user knows the file by, its local copy, and the panel that shows it.
ViewedFile = tuple[str, str, Optional[QWidget]]


class QuickCopy(QObject):
    """Four actions for the file and panel that *current*, a method of the host, returns.
    """

    def __init__(self, host: QWidget, current: Callable[[], ViewedFile]) -> None:
        super().__init__(host)
        # Weak, as the host owns this object and has to be freed when it closes.
        self._current_ref = WeakMethod(current)
        self._parts: Optional[Iterator[str]] = None
        self._collected: list[str] = []
        self._length = 0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._collect)
        self.copy_path = self._action(PATH_KEYS, self._copy_path)
        self.copy_name = self._action(NAME_KEYS, self._copy_name)
        self.copy_text = self._action(TEXT_KEYS, self._copy_text)
        self.copy_summary = self._action(SUMMARY_KEYS, self._copy_summary)
        self.actions = (self.copy_path, self.copy_name, self.copy_text, self.copy_summary)
        self.retranslate_ui()

    def _action(self, keys: str, slot: Callable[[], None]) -> QAction:
        action = QAction(self)
        action.setShortcut(QKeySequence(keys))
        action.triggered.connect(lambda _checked=False: slot())
        return action

    def retranslate_ui(self) -> None:
        self.copy_path.setText(tr("Copy Full Path"))
        self.copy_name.setText(tr("Copy Name"))
        self.copy_text.setText(tr("Copy All Text"))
        self.copy_summary.setText(tr("Copy File Details"))

    def action_for(self, event: QKeyEvent) -> Optional[QAction]:
        """The action whose shortcut *event* is, for hosts that do not register the shortcuts."""
        pressed = QKeySequence(event.keyCombination())
        return next((action for action in self.actions if action.shortcut() == pressed), None)

    def cancel(self) -> None:
        """Forget a text that is still being collected, e.g. because another file is shown."""
        self._timer.stop()
        self._parts = None
        self._collected = []
        self._length = 0

    def _current(self) -> ViewedFile:
        current = self._current_ref()
        return current() if current is not None else ("", "", None)

    def _notify(self, message: str) -> None:
        host = self.parent()
        notify_in_window(host if isinstance(host, QWidget) else None, message)

    # -- commands ------------------------------------------------------------

    def _put(self, text: str, message: str) -> None:
        QGuiApplication.clipboard().setText(text)
        self._notify(message)

    def _copy_path(self) -> None:
        source, _local, _panel = self._current()
        self._put(source, f"{tr('Copied')}: {source}")

    def _copy_name(self) -> None:
        name = os.path.basename(self._current()[0].rstrip("/"))
        self._put(name, f"{tr('Copied')}: {name}")

    def _copy_text(self) -> None:
        self.cancel()
        _source, local, panel = self._current()
        own = panel.text_parts() if isinstance(panel, BaseViewerPanel) else iter(())
        self._parts = self._with_fallback(own, local)
        self._collect()
        if self._parts is not None:
            self._timer.start(0)

    @staticmethod
    def _with_fallback(own: Iterator[str], local: str) -> Iterator[str]:
        found = False
        for part in own:
            found = found or bool(part.strip())
            yield part
        if not found:
            yield read_text_file(local)

    def _collect(self) -> None:
        """Take parts for a moment; long documents continue after pending events."""
        deadline = time.monotonic() + _SLICE_SECONDS
        while self._parts is not None:
            part = next(self._parts, None)
            if part is None:
                text = "\n".join(part for part in self._collected if part)
                self._finish(text if text.strip() else "")
                return
            self._collected.append(part)
            self._length += len(part)
            if self._length > _MAX_TEXT_CHARS:
                self._finish("")
                return
            if time.monotonic() > deadline:
                return

    def _finish(self, text: str) -> None:
        self.cancel()
        if text:
            self._put(text, tr("Copied"))
        else:
            self._notify(tr("No text could be copied from this file."))

    def _copy_summary(self) -> None:
        source, local, panel = self._current()
        lines = [f"{tr('Name')}: {os.path.basename(source.rstrip('/'))}", f"{tr('Path')}: {source}"]
        try:
            info = os.stat(local)
        except OSError:  # the other lines are still worth copying
            _log.debug("No file facts for %s", local)
        else:
            lines.append(f"{tr('Size')}: {format_size(info.st_size)}")
            if local == source:  # a downloaded copy has the time of the download
                changed = dt.datetime.fromtimestamp(info.st_mtime, dt.timezone.utc)
                lines.append(f"{tr('Modified')}: {local_date(changed)}")
        if isinstance(panel, BaseViewerPanel):
            lines += [line for line in panel.summary_lines() if line.strip()]
        self._put("\n".join(lines), tr("Copied"))
