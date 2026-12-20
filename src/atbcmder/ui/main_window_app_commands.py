"""
Application commands: help, updates, tutorial, log file and list/tab files.

Split out of ``main_window.py`` (issue #130).
"""
from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtWidgets import QMessageBox, QFileDialog

from ..core.i18n import tr, safe_tr
from ..core.operation_log import actual_log_path
from .main_window_support import _safe_delete_later
from .in_window_feedback import notify_in_window

logger = logging.getLogger(__name__)


class AppCommandsMixin:
    """Application commands: help, updates, tutorial, log file and list/tab files. Mixed into ``MainWindow``."""

    def cmd_Keyboard(self) -> None:
        """Show keyboard shortcuts configuration."""
        self.cmd_Options("Hotkeys")

    def cmd_ReleaseNotes(self) -> None:
        """Show release notes dialog."""
        self._show_release_notes()

    def cmd_CheckForNewVersion(self) -> None:
        self._show_release_notes()

    def cmd_CheckForUpdates(self) -> None:
        """Show the online update checker dialog."""
        try:
            from atbcmder.ui.upgrade_dialog import CheckUpdateDialog
            dlg = CheckUpdateDialog(self)
            try:
                dlg.exec()
            finally:
                _safe_delete_later(dlg)
        except ImportError:
            pass  # App Store build: upgrade module excluded by Nuitka

    def cmd_CheckForUpdate(self) -> None:
        """Show the online update checker dialog (alias)."""
        self.cmd_CheckForUpdates()

    def cmd_HelpIndex(self) -> None:
        """Show help index dialog."""
        from PySide6.QtWidgets import QDialog, QDialogButtonBox, QVBoxLayout, QTextBrowser
        dlg = QDialog(self)
        dlg.setWindowTitle(tr("Help — ATBCmder"))
        dlg.resize(700, 500)
        layout = QVBoxLayout(dlg)
        browser = QTextBrowser(dlg)
        browser.setOpenExternalLinks(True)

        if sys.platform == "darwin":
            nav_shortcuts = tr("Tab (switch panel), F9 / ⌘R (refresh), ⌘D (hotlist)")
            tab_shortcuts = tr("⌘T (new tab), ⌘W (close tab), ⌃Tab (next tab)")
            sel_shortcuts = tr("⌘A (all), ⌘⇧A (invert), Space (toggle)")
            arc_shortcuts = tr("⌥F5 (pack), ⌥F9 (extract)")
            tool_shortcuts = tr("⌘M (multi-rename), ⌘X (checksum), ⌥↩ (properties)")
            cfg_shortcuts = tr("⌘, (Preferences), Save Settings, Save Position")
        else:
            nav_shortcuts = tr("Tab (switch panel), F9 / Ctrl+R (refresh), Ctrl+D (hotlist)")
            tab_shortcuts = tr("Ctrl+T (new tab), Ctrl+W (close tab), Ctrl+Tab (next tab)")
            sel_shortcuts = tr("Ctrl+A (all), Ctrl+Shift+A (invert), Insert (toggle)")
            arc_shortcuts = tr("Alt+F5 (pack), Alt+F9 (extract)")
            tool_shortcuts = tr("Ctrl+M (multi-rename), Ctrl+X (checksum), Alt+Enter (properties)")
            cfg_shortcuts = tr("Preferences dialog, Save Settings, Save Position")

        browser.setHtml(f"""
<h1>ATBCmder</h1>
<h2>{tr("Help Index")}</h2>
<ul>
<li><b>{tr("File Operations")}</b> — {tr("F5 Copy, F6 Move, F8 Delete, F7 MkDir")}</li>
<li><b>{tr("File Viewing/Editing")}</b> — {tr("F3 View, F4 Edit")}</li>
<li><b>{tr("Navigation")}</b> — {nav_shortcuts}</li>
<li><b>{tr("Tab Management")}</b> — {tab_shortcuts}</li>
<li><b>{tr("Selection")}</b> — {sel_shortcuts}</li>
<li><b>{tr("Archive")}</b> — {arc_shortcuts}</li>
<li><b>{tr("Tools")}</b> — {tool_shortcuts}</li>
<li><b>{tr("Configuration")}</b> — {cfg_shortcuts}</li>
</ul>
<hr>
<p>{tr("For full documentation, visit:")} <a href="https://cmder.aitobox.com">https://cmder.aitobox.com</a></p>
""")
        layout.addWidget(browser)
        btn_box = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, dlg)
        btn_box.rejected.connect(dlg.reject)
        layout.addWidget(btn_box)
        # Keep only the most recent help dialog alive (tests inspect it after exec()).
        _safe_delete_later(getattr(self, "_last_help_dialog", None))
        self._last_help_dialog = dlg
        dlg.exec()

    def cmd_Tutorial(self) -> None:
        """Start or restart the interactive onboarding tutorial."""
        from .tutorial import TutorialEngine
        if not hasattr(self, "_tutorial_engine") or self._tutorial_engine is None:
            self._tutorial_engine = TutorialEngine(self)
            self.command_executed.connect(self._tutorial_engine.handle_command_executed)
        self._tutorial_engine.start()

    def check_first_run_tutorial(self) -> None:
        """
        Show the tutorial welcome dialog on first run.

        Called via QTimer.singleShot(400) from main() after the main window
        is visible and the event loop has started, so the dialog appears over
        a fully rendered window.

        Skipped if:
        - welcome_shown is already True (shown before)
        - tutorial.completed is True (already finished)
        """
        cfg = self._cfg
        already_shown = cfg.get("tutorial", "welcome_shown", default=False)
        already_completed = cfg.get("tutorial", "completed", default=False)
        if already_shown or already_completed:
            return

        from PySide6.QtWidgets import QDialog
        from PySide6.QtCore import QTimer
        from .tutorial.tutorial_welcome_dialog import TutorialWelcomeDialog

        dlg = TutorialWelcomeDialog(self)
        # Only persist welcome_shown after the dialog is displayed successfully
        cfg.set("tutorial", "welcome_shown", True)
        try:
            cfg.save()
        except Exception as exc:
            logger.warning("Failed to persist tutorial welcome_shown config: %s", exc)

        try:
            if dlg.exec() == QDialog.DialogCode.Accepted:
                QTimer.singleShot(200, self.cmd_Tutorial)
        finally:
            _safe_delete_later(dlg)

    def cmd_VisitHomePage(self) -> None:
        """Open ATBCmder home page in browser."""
        from PySide6.QtGui import QDesktopServices
        QDesktopServices.openUrl(QUrl("https://cmder.aitobox.com"))

    def cmd_GetMacOSVersion(self) -> None:
        """Open the ATBCmder for macOS page (the Linux edition's promotion entry)."""
        from PySide6.QtGui import QDesktopServices

        from atbcmder.platform.capabilities import MACOS_PROMO_URL
        QDesktopServices.openUrl(QUrl(MACOS_PROMO_URL))

    def cmd_DebugShowCommandParameters(self) -> None:
        """Debug: show current command parameters and methods."""
        from PySide6.QtWidgets import QDialog, QDialogButtonBox, QVBoxLayout, QTextBrowser
        dlg = QDialog(self)
        dlg.setWindowTitle(tr("Command Parameters (Debug)"))
        dlg.resize(700, 500)
        layout = QVBoxLayout(dlg)
        browser = QTextBrowser(dlg)
        methods = [m for m in dir(self) if m.startswith("cmd_") and callable(getattr(self, m))]
        methods.sort()
        html = f"<h2>Defined Commands ({len(methods)})</h2><ul>"
        for m in methods:
            html += f"<li>{m}</li>"
        html += "</ul>"
        browser.setHtml(html)
        layout.addWidget(browser)
        btn_box = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, dlg)
        btn_box.rejected.connect(dlg.reject)
        layout.addWidget(btn_box)
        try:
            dlg.exec()
        finally:
            _safe_delete_later(dlg)

    def _log_file_path(self) -> Path:
        """Get path for the application log file."""
        return actual_log_path(config=self._cfg)

    def cmd_ClearLogFile(self) -> None:
        """Clear the application log file."""
        log_path = self._log_file_path()
        if log_path.exists():
            answer = QMessageBox.question(
                self,
                tr("Log File"),
                safe_tr("Do you really want to delete log file (%s)?", str(log_path)),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer == QMessageBox.StandardButton.Yes:
                try:
                    log_path.unlink()
                    self._show_panel_message(tr("Log file cleared"), 3000)
                except OSError as error:
                    QMessageBox.critical(self, tr("Log File"), str(error))
        else:
            notify_in_window(self, tr("Log file does not exist."))

    def cmd_ClearLogWindow(self) -> None:
        """Clear the log window (if visible)."""
        self._show_panel_message(tr("Log window cleared"), 3000)
    def cmd_LoadList(self) -> None:
        """Load a file list (one path per line) into the active panel as a flat list."""
        filename, _ = QFileDialog.getOpenFileName(self, tr("Load List File"), "", tr("Text Files (*.txt);;All Files (*)"))
        if not filename:
            return
        try:
            lines = Path(filename).read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeDecodeError) as exc:
            QMessageBox.critical(
                self,
                tr("Load List File"),
                safe_tr("Could not read file:\n%s", str(exc)),
            )
            return

        list_dir = Path(filename).parent
        paths: list[str] = []
        for raw_line in lines:
            item = raw_line.strip()
            if not item:
                continue
            if "://" not in item and not os.path.isabs(item):
                candidate = list_dir / item
                if candidate.exists() or candidate.is_symlink():
                    item = str(candidate)
            paths.append(item)

        if not paths:
            return

        panel = getattr(self, "active_panel", None)
        if panel is None:
            return
        if hasattr(panel, "add_search_results_tab"):
            panel.add_search_results_tab(paths, title=Path(filename).name)
        else:
            model = panel.current_model()
            if model and hasattr(model, "set_search_results"):
                model.set_search_results(paths, search_name=Path(filename).name)

    def cmd_LoadTabs(self) -> None:
        filename, _ = QFileDialog.getOpenFileName(self, tr("Load Tabs"), "", tr("Tab Files (*.json)"))
        if not filename:
            return
        import json
        from ..core.tab_lock import LOCK_MODES, LOCK_NORMAL

        try:
            data = json.loads(Path(filename).read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError) as exc:
            QMessageBox.critical(
                self,
                tr("Load Tabs"),
                safe_tr("Could not read file:\n%s", str(exc)),
            )
            return

        if not isinstance(data, dict) or not isinstance(data.get("tabs"), list):
            QMessageBox.critical(
                self,
                tr("Load Tabs"),
                safe_tr("Could not read file:\n%s", filename),
            )
            return

        panel = getattr(self, "active_panel", None)
        if panel is None:
            return

        for tab_data in data["tabs"]:
            if not isinstance(tab_data, dict):
                continue
            raw_path = tab_data.get("path")
            tab_path = raw_path if isinstance(raw_path, str) and raw_path.strip() else os.getcwd()
            panel.add_tab(tab_path)
            tab = panel.current_tab()
            raw_lock = tab_data.get("lock_mode")
            if tab is not None and isinstance(raw_lock, str) and raw_lock:
                lock_mode = raw_lock if raw_lock in LOCK_MODES else LOCK_NORMAL
                if hasattr(panel, "set_tab_lock_mode"):
                    idx = panel.tab_widget.indexOf(tab) if hasattr(panel, "tab_widget") else panel.tabs.index(tab)
                    if idx >= 0:
                        panel.set_tab_lock_mode(idx, lock_mode, emit_command=False)
                else:
                    tab.lock_mode = lock_mode

    def cmd_SaveTabs(self) -> None:
        filename, _ = QFileDialog.getSaveFileName(self, tr("Save Tabs"), "tabs.json", tr("Tab Files (*.json)"))
        if not filename:
            return
        import json
        panel = getattr(self, "active_panel", None)
        if panel is None:
            return
        tabs_data = [
            {"path": tab.model.current_path, "lock_mode": getattr(tab, "lock_mode", "normal")}
            for tab in panel.tabs
        ]
        try:
            Path(filename).write_text(json.dumps({"tabs": tabs_data}, indent=2), encoding="utf-8")
        except (OSError, ValueError, TypeError) as exc:
            QMessageBox.critical(
                self,
                tr("Save Tabs"),
                safe_tr("Failed to save file '%s':\n%s", filename, str(exc)),
            )
    def cmd_SaveFileDetailsToFile(self, *params: str) -> None:
        """Save the details of the selected files (or the file under the cursor) to a text file.

        The lines match cm_CopyFileDetailsToClip. The first parameter, if given, is the file name.
        """
        lines = self._file_details_lines()
        if not lines:
            return
        filename = params[0] if params and params[0] else ""
        if not filename:
            model = self.active_panel.current_model()
            start = os.path.join(model.current_path, "file_details.txt") if model and "://" not in model.current_path else "file_details.txt"
            filename, _ = QFileDialog.getSaveFileName(
                self, tr("Save File Details"), start, tr("Text files (*.txt);;All files (*)")
            )
            if not filename:
                return
        try:
            Path(filename).write_text("\n".join(lines) + "\n", encoding="utf-8")
        except OSError as exc:
            QMessageBox.critical(
                self, tr("Save File Details"), safe_tr("Failed to save file '%s':\n%s", filename, str(exc))
            )

    def cmd_SwitchIgnoreList(self, *params: str) -> None:
        """Turn the ignore list on or off (DC parameter ``ignorelist=on|off``) and reload both panels."""
        from ..core import ignore_list
        from ..core.command_params import bool_value, param_value

        current = ignore_list.is_enabled(self._cfg)
        wanted = bool_value(param_value(params, "ignorelist")) if params else None
        wanted = (not current) if wanted is None else wanted
        if wanted == current:
            return
        self._cfg.set(ignore_list.SECTION, "enabled", wanted)
        self._cfg.save()
        self._sync_cmd_actions_checked("cm_SwitchIgnoreList", wanted)
        for panel in (self.left_panel, self.right_panel):
            model = panel.current_model() if panel else None
            if model is not None:
                model.refresh()
        if wanted and not ignore_list.list_file(self._cfg).exists():
            self._show_panel_message(tr("The ignore list is empty. Add masks in Preferences > Ignore List."), 5000)
        else:
            self._show_panel_message(
                tr("Ignore list is on: matching files are hidden.") if wanted else tr("Ignore list is off."), 3000
            )

    def cmd_OpenArchive(self) -> None:
        """Open the archive under the cursor as a folder; on a folder, enter it (DC cm_OpenArchive)."""
        from ..core.fs_loaders import archive_vfs_uri

        panel = self.active_panel
        model = panel.current_model() if panel else None
        view = panel.current_view() if panel else None
        if model is None or view is None:
            return
        entry = model.entry_at(view.currentIndex().row())
        if entry is None or entry.name == "..":
            return
        if entry.is_dir:
            model.navigate_to(entry.path)
            return
        uri = archive_vfs_uri(entry.path)
        if uri is None:
            self._show_panel_message(safe_tr("%s is not an archive ATBCmder can open.", entry.name), 4000)
            return
        model.navigate_to(uri)
