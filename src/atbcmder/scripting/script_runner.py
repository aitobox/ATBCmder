"""
Run Lua scripts off the GUI thread.

:class:`ScriptRunner` executes a script in a ``QThread`` so a long or runaway
script never freezes the UI. Commands requested by the script
(``DC.RunCommand`` / ``DC.ExecuteOnTerminal``) are confirmed by the user on the
GUI thread while the worker waits; cancelling the runner also releases that wait.
"""

from __future__ import annotations

import threading
from typing import Any, Callable, Optional

from PySide6.QtCore import QObject, QThread, Qt, Signal, Slot

from atbcmder.core.i18n import safe_tr, tr
from atbcmder.scripting.dc_api import DCApi
from atbcmder.scripting.lua_engine import LuaEngine, ScriptCancelledError, ScriptTimeoutError


def ask_user_to_run_command(command: str, parent: Optional[Any] = None) -> bool:
    """Default GUI confirmation: show a Yes/No dialog, defaulting to No."""
    from PySide6.QtWidgets import QApplication, QMessageBox

    if parent is None:
        parent = QApplication.activeModalWidget() or QApplication.activeWindow()
    answer = QMessageBox.warning(
        parent,
        tr("Allow Script Command?"),
        safe_tr("A script wants to run this command:\n\n%s\n\nAllow it to run?", command),
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        QMessageBox.StandardButton.No,
    )
    return answer == QMessageBox.StandardButton.Yes


class _GuiConfirmer(QObject):
    """Lives on the GUI thread and answers confirmation requests from the worker."""

    requested = Signal(str)

    def __init__(self, ask: Callable[[str], bool]) -> None:
        super().__init__()
        self._ask = ask
        self._answer = False
        self._done = threading.Event()
        self._cancelled = threading.Event()
        self.requested.connect(self._on_requested, Qt.ConnectionType.QueuedConnection)

    @Slot(str)
    def _on_requested(self, command: str) -> None:
        try:
            self._answer = (not self._cancelled.is_set()) and bool(self._ask(command))
        except Exception:
            self._answer = False
        finally:
            self._done.set()

    def confirm(self, command: str) -> bool:
        """Called on the worker thread; blocks until the user answers or the run is cancelled."""
        if self._cancelled.is_set():
            return False
        self._answer = False
        self._done.clear()
        self.requested.emit(command)
        while not self._done.wait(0.05):
            if self._cancelled.is_set():
                return False
        return self._answer and not self._cancelled.is_set()

    def cancel(self) -> None:
        self._cancelled.set()


class ScriptRunner(QThread):
    """Execute one Lua script source on a worker thread.

    Emits ``finished_ok(result)`` on success or ``failed(message)`` with a
    translated, user-facing message on error, timeout or cancellation.
    Create it on the GUI thread.
    """

    finished_ok = Signal(object)
    failed = Signal(str)

    def __init__(
        self,
        source: str,
        timeout: float = LuaEngine.DEFAULT_TIMEOUT,
        confirm: Optional[Callable[[str], bool]] = None,
        dc_api: Optional[DCApi] = None,
        parent: Optional[QObject] = None,
        args: Optional[list[str]] = None,
    ) -> None:
        super().__init__(parent)
        self._source = source
        self._args = list(args or [])
        self._timeout = timeout
        self._confirmer = _GuiConfirmer(confirm or ask_user_to_run_command)
        api = dc_api or DCApi()
        api.set_command_confirmer(self._confirmer.confirm)
        self._engine = LuaEngine(api)

    def cancel(self) -> None:
        """Stop the running script (thread-safe)."""
        self._confirmer.cancel()
        self._engine.cancel()

    def run(self) -> None:
        try:
            if self._args:
                self._engine.set_args(self._args)
            result = self._engine.execute(self._source, timeout=self._timeout)
        except ScriptTimeoutError:
            self.failed.emit(safe_tr("The script was stopped after running for %s seconds.",
                                     f"{self._timeout:g}"))
        except ScriptCancelledError:
            self.failed.emit(tr("The script was cancelled."))
        except ImportError:
            self.failed.emit(tr("Lua scripting is unavailable: the 'lupa' package is not installed."))
        except Exception as exc:
            self.failed.emit(safe_tr("The script failed: %s", exc))
        else:
            self.finished_ok.emit(result)
        finally:
            self._engine.close()
