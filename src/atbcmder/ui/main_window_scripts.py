"""
Lua script commands: cm_ScriptManager, cm_RunScript, cm_EditScript and cm_ExecuteScript (#324).
"""
from __future__ import annotations

import os
from typing import TYPE_CHECKING, Optional

from PySide6.QtWidgets import QFileDialog, QMessageBox

from ..core.i18n import safe_tr, tr
from ..utils.path_utils import expand_path
from .main_window_support import _safe_delete_later

if TYPE_CHECKING:
    from .script_manager_dialog import ScriptRun


class ScriptsMixin:
    """Run and manage the user's Lua scripts. Mixed into ``MainWindow``."""

    def cmd_ScriptManager(self) -> None:
        from .script_manager_dialog import ScriptManagerDialog

        dlg = ScriptManagerDialog(self)
        try:
            dlg.exec()
        finally:
            _safe_delete_later(dlg)

    def cmd_RunScript(self) -> None:
        path = self._choose_script_file(tr("Run Script"))
        if path:
            self.run_lua_script(path)

    def cmd_EditScript(self) -> None:
        path = self._choose_script_file(tr("Edit Script"))
        if path:
            self._open_editor(path)

    def cmd_ExecuteScript(self, *params: str) -> None:
        """DC's cm_ExecuteScript: the first parameter is the script file, the rest its arguments.

        Without parameters (a toolbar button with none set) it asks for the file, like cm_RunScript.
        """
        if not params:
            self.cmd_RunScript()
            return
        path = expand_path(str(params[0]))
        if not os.path.isfile(path):
            QMessageBox.warning(self, tr("Error"), safe_tr("File not found: %s", path))
            return
        self.run_lua_script(path, [str(p) for p in params[1:]])

    def run_lua_script(self, path: str, args: Optional[list[str]] = None) -> Optional["ScriptRun"]:
        """Start *path* on a worker thread; returns the run, or None when the file cannot be read."""
        from .script_manager_dialog import ScriptRun

        try:
            with open(path, "r", encoding="utf-8") as f:
                source = f.read()
        except (OSError, UnicodeDecodeError) as exc:
            QMessageBox.warning(self, tr("Error"), safe_tr("Could not read the script: %s", str(exc)))
            return None
        run = ScriptRun(self, source, args)
        runs: list[ScriptRun] = self.__dict__.setdefault("_script_runs", [])
        runs.append(run)
        run.done.connect(lambda: runs.remove(run) if run in runs else None)
        run.start()
        return run

    def _stop_script_runs(self) -> None:
        """Cancel running scripts when the window closes, without destroying a live thread."""
        for run in list(self.__dict__.get("_script_runs", [])):
            run.stop_and_release()
        self.__dict__["_script_runs"] = []

    def _choose_script_file(self, title: str) -> str:
        from ..scripting.script_manager import ScriptManager

        path, _ = QFileDialog.getOpenFileName(
            self, title, str(ScriptManager().scripts_dir), tr("Lua scripts (*.lua)")
        )
        return path
