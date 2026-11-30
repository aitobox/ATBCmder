"""
Configuration, import/export, permissions, search and multi-file commands.

Split out of ``main_window.py`` (issue #130).
"""
from __future__ import annotations

import logging
import os

from PySide6.QtWidgets import QLineEdit, QMessageBox, QInputDialog, QApplication, QFileDialog

from ..core.cmd_registry import stub_command
from ..core.i18n import tr, safe_tr
from ..core.fs_model import NUM_COLS
from ..core.session_manager import SessionManager, SessionState

# Keep the logger name these methods had inside ``main_window``.
logger = logging.getLogger("atbcmder.ui.main_window")


class ConfigCommandsMixin:
    """Configuration, import/export, permissions, search and multi-file commands. Mixed into ``MainWindow``."""

    # Plugin installation and the Options "Plugins" page are not ported yet: keep
    # both as stubs so command editors hide them instead of opening a dead end.
    @stub_command
    def cmd_AddPlugin(self) -> None:
        """Add a VFS plugin."""

    def cmd_ConfigHotKeys(self) -> None:
        """Open options dialog on Hot Keys page."""
        self.cmd_Options("Hotkeys")

    @stub_command
    def cmd_ConfigPlugins(self) -> None:
        """Open options dialog on Plugins page."""

    def cmd_ConfigToolbars(self) -> None:
        """Open options dialog on Toolbar page."""
        self.cmd_Options("Toolbar")

    def cmd_ConfigDirHotList(self) -> None:
        self.cmd_DirHotList()

    def cmd_ConfigFavoriteTabs(self) -> None:
        """Manage favorite tabs sets — open Preferences to Favorite Tabs page."""
        self.cmd_Options("Favorite Tabs")

    def cmd_ConfigFolderTabs(self) -> None:
        """Configure folder tab options."""
        self.cmd_Options("Folder Tabs")

    def cmd_ConfigSearches(self) -> None:
        """Configure saved searches."""
        QMessageBox.information(self, tr("Search Configuration"), tr("Search configuration is available via the search dialog options."))

    def cmd_ConfigArchivers(self) -> None:
        """Configure archiver settings."""
        self.cmd_Options("Packer")

    def _collect_session_state(self) -> SessionState:
        if (self.isHidden() or self.isMinimized()) and self._last_normal_geometry and not self._last_normal_geometry.isEmpty():
            geo = self._last_normal_geometry
            is_max = getattr(self, "_was_maximized", False)
        else:
            geo = self.normalGeometry() if self.isMaximized() else self.geometry()
            is_max = self.isMaximized()

        ratio = 0.5
        if hasattr(self, 'splitter'):
            sizes = self.splitter.sizes()
            if sum(sizes) > 0:
                ratio = sizes[0] / sum(sizes)
        elif hasattr(self, 'middle_toolbar_bar'):
            ratio = self.middle_toolbar_bar.get_ratio()

        return SessionState(
            window_x=geo.x(), window_y=geo.y(),
            window_width=geo.width(), window_height=geo.height(),
            maximized=is_max,
            splitter_ratio=ratio,
            left=self.left_panel.collect_state(),
            right=self.right_panel.collect_state()
        )

    def cmd_ConfigSavePos(self) -> None:
        """Save current window position and panel sizes to config."""
        self._cfg.set("MainWindow", "x", self.x())
        self._cfg.set("MainWindow", "y", self.y())
        self._cfg.set("MainWindow", "width", self.width())
        self._cfg.set("MainWindow", "height", self.height())
        if hasattr(self, 'splitter'):
            self._cfg.set("MainWindow", "splitter", self.splitter.sizes())
        self._cfg.save()

        # New session logic
        try:
            state = self._collect_session_state()
            SessionManager.save(state)
            self._show_panel_message(tr("Window position and session saved"), 3000)
        except Exception as e:
            logger.warning("Failed to save session state: %s", e)

    def cmd_ConfigSaveSettings(self) -> None:
        """Save all current settings to config."""
        self._cfg.save()
        self._show_panel_message(tr("Settings saved"), 3000)

    def cmd_ImportConfiguration(self) -> None:
        """Import configuration from a ZIP file, replacing settings and optionally restoring credentials."""
        filename, _ = QFileDialog.getOpenFileName(
            self, tr("Import Configuration"), "",
            tr("ZIP Archives (*.zip);;All Files (*)"))
        if not filename:
            return

        try:
            info = self._cfg.inspect_zip_archive(filename)
        except Exception as exc:
            QMessageBox.critical(
                self,
                tr("Import Configuration"),
                safe_tr("Failed to read archive: %s", str(exc)),
            )
            return

        has_creds = info.get("has_credentials", False)
        is_encrypted = info.get("credentials_encrypted", False)
        import_creds = False
        credential_password = None

        if has_creds:
            if is_encrypted:
                pwd, ok = QInputDialog.getText(
                    self,
                    tr("Encrypted Credentials"),
                    tr("This backup contains password-encrypted Keychain credentials.\n"
                       "Enter password to decrypt and restore credentials\n"
                       "(or click Cancel to skip credentials and restore only XML settings):"),
                    QLineEdit.EchoMode.Password,
                )
                if ok and pwd:
                    credential_password = pwd
                    import_creds = True
                else:
                    import_creds = False
            else:
                import_creds = True

        if import_creds:
            confirm_msg = tr(
                "Importing will replace all current XML settings and merge "
                "saved connection passwords and cloud tokens into your Keychain. Continue?"
            )
        else:
            confirm_msg = tr(
                "Importing will replace all current settings with the "
                "contents of the selected file. Continue?"
            )

        confirm = QMessageBox.warning(
            self, tr("Import Configuration"),
            confirm_msg,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes)
        if confirm != QMessageBox.StandardButton.Yes:
            return

        pre_lang = self._cfg.get("language", "po_file", default="")

        try:
            summary = self._cfg.import_all_from_zip(
                filename,
                import_credentials=import_creds,
                credential_password=credential_password,
            )
        except Exception as exc:
            QMessageBox.critical(self, tr("Import Configuration"),
                                 safe_tr("Failed to import configuration: %s", str(exc)))
            return

        # Reload live UI, hotkeys, language, theme, toolbars, and panels.
        try:
            from ..core.hotkeys import HotkeyManager
            HotkeyManager()._load()
        except (OSError, RuntimeError, ValueError) as exc:
            logger.warning("Failed to reload hotkeys after import: %s", exc)

        try:
            from ..core.i18n import change_language, current_language
            imported_lang = self._cfg.get("language", "po_file", default="")
            if imported_lang and (
                (imported_lang != "auto" and imported_lang != current_language())
                or (imported_lang == "auto" and pre_lang != "auto")
            ):
                change_language(imported_lang)
        except (OSError, RuntimeError, ValueError) as exc:
            logger.warning("Failed to apply imported language: %s", exc)

        try:
            from ..core.theme_manager import ThemeManager, normalize_appearance, normalize_theme
            imported_theme = self._cfg.get("ui", "theme", default="")
            if imported_theme:
                theme, legacy = normalize_theme(imported_theme)
                appearance = normalize_appearance(legacy or self._cfg.get("ui", "appearance", default="system"))
                manager = ThemeManager.instance()
                if (theme, appearance) != (manager.get_theme(), manager.get_appearance_mode()):
                    manager.apply(theme, appearance)
        except (RuntimeError, ValueError) as exc:
            logger.warning("Failed to apply imported theme: %s", exc)

        if hasattr(self, "_apply_options_changes"):
            self._apply_options_changes()
        else:
            for panel in (self.left_panel, self.right_panel):
                model = panel.current_model()
                if model:
                    model.refresh()
                view = panel.current_view()
                if view is not None and hasattr(view, "_apply_column_widths"):
                    view._apply_column_widths()
        if hasattr(self, "retranslate_ui"):
            self.retranslate_ui()
        if hasattr(self, "populate_toolbar"):
            self.populate_toolbar()

        num_pwds = summary.get("passwords_count", 0)
        num_tokens = summary.get("tokens_count", 0)
        if import_creds and (num_pwds > 0 or num_tokens > 0):
            msg = safe_tr("Configuration imported (%d passwords, %d cloud tokens restored)", num_pwds, num_tokens)
        else:
            msg = safe_tr("Configuration imported from %s", filename)
        self._show_panel_message(msg, 5000)

    def cmd_OpenConfigDirectory(self) -> None:
        """Open the configuration directory in the active panel."""
        from atbcmder.core.config import config_directory
        config_dir = config_directory()
        if self.active_panel and config_dir.exists():
            model = self.active_panel.current_model()
            if model:
                model.navigate_to(str(config_dir))

    def cmd_GrantFilesystemAccess(self) -> None:
        """Open the permission onboarding dialog manually."""
        from atbcmder.ui.permission_onboarding import PermissionOnboardingDialog
        dlg = PermissionOnboardingDialog(self)
        dlg.exec()
        # After dialog closes, refresh both panels so any newly-granted access
        # is reflected without requiring the user to navigate away and back.
        self._refresh_panels_after_permission_grant()

    def show_sandbox_fda_notice(self) -> None:
        """Show a non-blocking status-bar notification when FDA is not yet granted.

        Called on every startup in sandbox mode when has_full_disk_access() is
        False.  Uses the active panel's status bar so it is visible but does
        not block the user.
        """
        from atbcmder.core.i18n import tr
        msg = tr(
            "⚠ Full Disk Access not granted. "
            "Some folders may be inaccessible. "
            "Go to Configuration → Grant Filesystem Access… to fix this."
        )
        panel = self.active_panel
        if panel and hasattr(panel, "show_status_message"):
            panel.show_status_message(msg, timeout_ms=12000)

    def _refresh_panels_after_permission_grant(self) -> None:
        """Refresh both panels so newly-granted access is visible immediately."""
        for panel in (self.left_panel, self.right_panel):
            if panel is None:
                continue
            model = panel.current_model()
            if model:
                try:
                    model.refresh()
                except Exception as exc:
                    logger.debug("Failed to refresh panel model after permission grant: %s", exc)

    def cmd_ConfigTooltip(self) -> None:
        """Toggle file tooltips."""
        current = self._cfg.get("view", "show_tooltips", default=False)
        self._cfg.set("view", "show_tooltips", not current)

    def cmd_ConfigTooltips(self) -> None:
        self.cmd_ConfigTooltip()

    def cmd_ConfigTreeViewMenus(self) -> None:
        QMessageBox.information(self, tr("Tree View Menus"), tr("Tree view menu configuration is not yet available."))

    def cmd_ConfigTreeViewMenusColors(self) -> None:
        QMessageBox.information(self, tr("Tree View Menu Colors"), tr("Tree view menu color configuration is not yet available."))

    def cmd_FileAssoc(self) -> None:
        """Configure file associations."""
        self.cmd_Options("File Associations")

    def cmd_FileAssociation(self) -> None:
        """Configure file associations (alias)."""
        self.cmd_FileAssoc()

    def cmd_OptionsFileAssociations(self) -> None:
        """Configure file associations (alias)."""
        self.cmd_FileAssoc()


    def cmd_CopyFullNamesToClip(self) -> None:
        paths = self._get_selected_or_current_paths()
        if paths:
            QApplication.clipboard().setText("\n".join(paths))

    def cmd_CopyFileDetailsToClip(self) -> None:
        lines = self._file_details_lines()
        if lines:
            QApplication.clipboard().setText("\n".join(lines))

    def _file_details_lines(self) -> list[str]:
        """Tab-separated details of the selected entries, or of the one under the cursor."""
        model = self.active_panel.current_model()
        if not model:
            return []
        entries = model.selected_entries()
        if not entries:
            view = self.active_panel.current_view()
            if view:
                row = view.currentIndex().row()
                if row >= 0:
                    entry = model.entry_at(row)
                    if entry:
                        entries = [entry]
        return [
            f"{e.name}\t{e.size_str}\t{e.mtime_str}\t{e.perm_str}\t{e.owner}"
            for e in entries if e.name != ".."
        ]

    def cmd_CompareDirectories(self) -> None:
        model_act = self.active_panel.current_model()
        model_opp = self._opposite_panel().current_model()
        if not model_act or not model_opp:
            return

        opp_files = {e.name: (e.size, e.mtime) for e in model_opp.entries if e.name != ".."}

        model_act._selected.clear()
        for i, entry in enumerate(model_act.entries):
            if entry.name == "..":
                continue
            if entry.name not in opp_files:
                model_act._selected.add(i)
            else:
                opp_size, opp_mtime = opp_files[entry.name]
                if entry.size != opp_size or abs(entry.mtime - opp_mtime) > 2.0:
                    model_act._selected.add(i)

        if model_act.entries:
            model_act.dataChanged.emit(
                model_act.index(0, 0),
                model_act.index(len(model_act.entries) - 1, NUM_COLS - 1),
            )
        model_act._emit_selection_changed()

    def _navigate_to_file(self, filepath: str) -> None:
        if not filepath:
            return
        filepath = os.path.abspath(filepath)
        model = self.active_panel.current_model()
        if not model:
            return

        if os.path.isdir(filepath):
            model.navigate_to(filepath)
        else:
            parent_dir = os.path.dirname(filepath)
            filename = os.path.basename(filepath)
            if model.current_path != parent_dir:
                model.request_focus(filename)
                model.navigate_to(parent_dir)
            else:
                idx = model.index_of_name(filename)
                if idx >= 0:
                    view = self.active_panel.current_view()
                    if view:
                        view.setCurrentIndex(model.index(idx, 0))
                        view.scrollTo(model.index(idx, 0))

    def _on_search_edit_file(self, filepath: str) -> None:
        if not filepath or not os.path.exists(filepath):
            return
        self._open_editor(filepath)

    def _on_search_feed_to_listbox(self, filepaths: list[str]) -> None:
        if not filepaths:
            return
        self.active_panel.add_search_results_tab(filepaths)
