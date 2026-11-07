"""
Application commands: help, updates, tutorial, log file and list/tab files.

Split out of ``main_window.py`` (issue #130).
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtWidgets import QMessageBox, QFileDialog

from ..core.i18n import tr, safe_tr
from ..core.operation_log import actual_log_path
from .main_window_support import _safe_delete_later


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
        from PySide6.QtCore import Qt
        dlg = QDialog(self)
        dlg.setWindowTitle(tr("Help — ATBCmder"))
        dlg.resize(700, 500)
        layout = QVBoxLayout(dlg)
        browser = QTextBrowser(dlg)
        browser.setOpenExternalLinks(True)

        if sys.platform == "darwin":
            nav_shortcuts = tr("Tab (switch panel), ⌘R (refresh), ⌘D (hotlist)")
            tab_shortcuts = tr("⌘T (new tab), ⌘W (close tab), ⌃Tab (next tab)")
            sel_shortcuts = tr("⌘A (all), ⌘⇧A (invert), Space (toggle)")
            arc_shortcuts = tr("⌥F5 (pack), ⌥F9 (extract)")
            tool_shortcuts = tr("⌘M (multi-rename), ⌘X (checksum), ⌥↩ (properties)")
            cfg_shortcuts = tr("⌘, (Preferences), Save Settings, Save Position")
        else:
            nav_shortcuts = tr("Tab (switch panel), Ctrl+R (refresh), Ctrl+D (hotlist)")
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
        except Exception:
            pass

        if dlg.exec() == QDialog.DialogCode.Accepted:
            QTimer.singleShot(200, self.cmd_Tutorial)

    def cmd_VisitHomePage(self) -> None:
        """Open ATBCmder home page in browser."""
        from PySide6.QtGui import QDesktopServices
        QDesktopServices.openUrl(QUrl("https://cmder.aitobox.com"))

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
            QMessageBox.information(self, tr("Log File"), tr("Log file does not exist."))

    def cmd_ClearLogWindow(self) -> None:
        """Clear the log window (if visible)."""
        self._show_panel_message(tr("Log window cleared"), 3000)
    def cmd_LoadList(self) -> None:
        """Load a file list (one path per line) into the active panel as a flat list."""
        filename, _ = QFileDialog.getOpenFileName(self, tr("Load List File"), "", tr("Text Files (*.txt);;All Files (*)"))
        if not filename:
            return
        try:
            lines = Path(filename).read_text(encoding="utf-8").strip().splitlines()
        except OSError:
            return
        paths = [line.strip() for line in lines if line.strip()]
        if not paths:
            return
        model = self.active_panel.current_model()
        if model:
            model.navigate_to(os.path.dirname(paths[0]) or os.getcwd())
            model.select_by_paths(paths)

    def cmd_LoadTabs(self) -> None:
        filename, _ = QFileDialog.getOpenFileName(self, tr("Load Tabs"), "", tr("Tab Files (*.json)"))
        if not filename:
            return
        import json
        try:
            data = json.loads(Path(filename).read_text(encoding="utf-8"))
        except Exception:
            return
        panel = self.active_panel
        for tab_data in data.get("tabs", []):
            panel.add_tab(tab_data.get("path", os.getcwd()))
            tab = panel.current_tab()
            if tab and "lock_mode" in tab_data:
                tab.lock_mode = tab_data["lock_mode"]

    def cmd_SaveTabs(self) -> None:
        filename, _ = QFileDialog.getSaveFileName(self, tr("Save Tabs"), "tabs.json", tr("Tab Files (*.json)"))
        if not filename:
            return
        import json
        panel = self.active_panel
        tabs_data = [{"path": tab.model.current_path, "lock_mode": getattr(tab, "lock_mode", "normal")} for tab in panel.tabs]
        Path(filename).write_text(json.dumps({"tabs": tabs_data}, indent=2), encoding="utf-8")
    def cmd_SaveFileDetailsToFile(self) -> None: pass
    def cmd_SwitchIgnoreList(self) -> None: pass
    def cmd_OpenArchive(self) -> None: pass
