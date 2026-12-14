"""
Embedded terminal widget — provides a basic PTY-based shell embedded in
the main window (bottom dock area).

Uses the ``pty`` module on Unix to spawn the user's shell and parse ANSI
escape codes for display.  Cross-platform: on Windows uses ``winpty`` if
available; otherwise falls back to ``QProcess`` with ``cmd.exe``.

The widget supports:
- Current directory sync with the active panel
- Show/hide toggle via ``Ctrl+T``
- Copy/paste support
- Configurable font and colors
"""

from __future__ import annotations

import os
import re
import sys
from typing import Optional

from PySide6.QtCore import QByteArray, QEvent, QProcess, Qt, Signal
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import (QPlainTextEdit, QWidget, QVBoxLayout,
                                QHBoxLayout, QPushButton, QLabel)

from ..core.i18n import safe_tr, tr
from ..utils.qt_utils import safe_disconnect


# ANSI escape code regex (basic)
_ANSI_COLOR_RE = re.compile(r"\x1b\[([0-9;]*)m")
_ANSI_RESET = "\033[0m"


def _is_linux() -> bool:
    return sys.platform.startswith("linux")


def _ctrl_letter(event) -> bool:
    """Return whether *event* is Ctrl plus a letter, with no other modifier."""
    mods = event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier
    return mods == Qt.KeyboardModifier.ControlModifier and Qt.Key.Key_A <= event.key() <= Qt.Key.Key_Z


def terminal_owns_shortcut(event) -> bool:
    """Return whether the focused terminal keeps this key from window shortcuts.

    Only Linux needs this: on macOS Qt maps window shortcuts to Cmd, so the
    physical Ctrl key already reaches the shell. ``Ctrl+T`` stays the terminal
    toggle.
    """
    return _is_linux() and _ctrl_letter(event) and event.key() != Qt.Key.Key_T


def build_cd_command(path: str) -> str:
    """Return a shell line that changes into *path* with the path safely quoted.

    Quoting keeps paths containing spaces, quotes, ``;``, ``$()`` or newlines from
    being interpreted as shell syntax.
    """
    if sys.platform == "win32":
        # cmd.exe: /d also switches drive; double quotes are illegal in Windows
        # paths so wrapping in them is safe.
        return f'cd /d "{path}"\r\n'
    import shlex
    return f"cd -- {shlex.quote(path)}\n"


class TerminalDisplay(QPlainTextEdit):
    """Text widget that renders ANSI escape codes for terminal output."""

    input_submitted = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self.setReadOnly(True)
        self.setMaximumBlockCount(5000)
        from .typography import monospace_font
        self.setFont(monospace_font(12))
        self.setObjectName("TerminalDisplay")

    def event(self, ev: QEvent) -> bool:
        # On Linux, Ctrl+C/D/L/U/W/R are physical Ctrl keys that window-level
        # QAction shortcuts would otherwise steal; keep them for the shell.
        if ev.type() == QEvent.Type.ShortcutOverride and terminal_owns_shortcut(ev):
            ev.accept()
            return True
        return super().event(ev)

    def keyPressEvent(self, event) -> None:
        if event.matches(QKeySequence.StandardKey.Copy) and self.textCursor().hasSelection():
            super().keyPressEvent(event)
            return
        if (event.modifiers() & Qt.KeyboardModifier.ControlModifier) and event.key() == Qt.Key.Key_C:
            self.input_submitted.emit("\x03")
            event.accept()
            return
        key = event.key()
        if _is_linux() and _ctrl_letter(event) and key != Qt.Key.Key_T:
            self.input_submitted.emit(chr(key - Qt.Key.Key_A + 1))
            event.accept()
            return
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.input_submitted.emit("\r\n" if sys.platform == "win32" else "\n")
            event.accept()
            return
        if key == Qt.Key.Key_Backspace:
            self.input_submitted.emit("\x7f")
            event.accept()
            return
        text = event.text()
        if text:
            self.input_submitted.emit(text)
            event.accept()
            return
        super().keyPressEvent(event)

    def append_output(self, data: bytes) -> None:
        """Append raw terminal output (with ANSI codes) to the display."""
        text = data.decode("utf-8", errors="replace")
        # Strip ANSI codes for now (simplified — full parser would be better)
        clean = _ANSI_COLOR_RE.sub("", text)
        self.appendPlainText(clean)


class TerminalWidget(QWidget):
    """Embedded terminal widget."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._process: Optional[QProcess] = None
        self._cwd: str = os.getcwd()
        self._shell: str = os.environ.get("SHELL", "/bin/bash")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        # Toolbar
        toolbar = QHBoxLayout()
        self._cwd_label = QLabel(self._cwd)
        self._terminal_lbl = QLabel(tr("Terminal:"))
        toolbar.addWidget(self._terminal_lbl)
        toolbar.addWidget(self._cwd_label)
        toolbar.addStretch()
        self._stop_btn = QPushButton(tr("Stop"))
        self._stop_btn.clicked.connect(self._stop_process)
        toolbar.addWidget(self._stop_btn)
        layout.addLayout(toolbar)

        # Display
        self._display = TerminalDisplay()
        self._display.input_submitted.connect(self.send_input)
        layout.addWidget(self._display)

    # --- process management ---

    def start(self, cwd: Optional[str] = None) -> None:
        """Start a new shell process."""
        if self._process is not None:
            return

        self._cwd = cwd or self._cwd
        self.writeToTerminal = self._display.append_output

        self._process = QProcess(self)
        self._process.setWorkingDirectory(self._cwd)

        # On Unix use shell directly; on Windows use cmd.exe (later: pwsh)
        if sys.platform == "win32":
            cmd = ["cmd.exe"]
        else:
            cmd = [self._shell]

        self._process.readyReadStandardOutput.connect(self._read_stdout)
        self._process.readyReadStandardError.connect(self._read_stderr)
        self._process.finished.connect(self._on_finished)

        self._process.start(cmd[0], cmd[1:])

    def _stop_process(self) -> None:
        proc = self._process
        self._process = None
        if proc is None:
            return
        for sig, slot in (
            (proc.readyReadStandardOutput, self._read_stdout),
            (proc.readyReadStandardError, self._read_stderr),
            (proc.finished, self._on_finished),
        ):
            safe_disconnect(sig, slot)
        if proc.state() != QProcess.ProcessState.NotRunning:
            proc.terminate()
            if not proc.waitForFinished(1000):
                proc.kill()
                proc.waitForFinished(1000)

    def _read_stdout(self) -> None:
        if self._process:
            data = self._process.readAllStandardOutput()
            self._display.append_output(bytes(data))

    def _read_stderr(self) -> None:
        if self._process:
            data = self._process.readAllStandardError()
            self._display.append_output(bytes(data))

    def _on_finished(self, exit_code: int, exit_status: int) -> None:
        self._display.appendPlainText(safe_tr("\n[Process exited with code %d]", exit_code))
        self._process = None

    def send_input(self, text: str) -> None:
        """Send input to the shell process."""
        if self._process:
            self._process.write(QByteArray(text.encode("utf-8")))

    # --- directory sync ---

    @property
    def cwd(self) -> str:
        return self._cwd

    def sync_directory(self, path: str) -> None:
        """Attempt to sync the terminal's CWD to the active panel's directory."""
        self._cwd = path
        self._cwd_label.setText(path)
        if self._process:
            self.send_input(build_cd_command(path))
        elif hasattr(self, "writeToTerminal"):
            pass  # no process yet

    def close(self) -> bool:
        """Cleanly close the terminal."""
        self._stop_process()
        return super().close()

    def closeEvent(self, event) -> None:
        self._stop_process()
        super().closeEvent(event)

    def retranslate_ui(self) -> None:
        self._terminal_lbl.setText(tr("Terminal:"))
        self._stop_btn.setText(tr("Stop"))