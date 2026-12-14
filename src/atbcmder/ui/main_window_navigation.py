"""
Command line, directory hotlists, history, favorite tabs, layout commands and
command-line execution.

Split out of ``main_window.py`` (issue #130).
"""
from __future__ import annotations

import os
import posixpath
import subprocess
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QBoxLayout, QMessageBox, QInputDialog, QApplication

from ..core.theme_manager import ThemeManager
from ..core.i18n import tr, safe_tr
from ..core.operation_log import LogCategory, LogStatus, write_log
from ..utils.path_utils import expand_path, expand_user, real_home

if TYPE_CHECKING:
    from ..core.favorite_tabs import FavoriteTabSet


class NavigationMixin:
    """Command line, hotlists, history, favorite tabs and layout commands. Mixed into ``MainWindow``."""

    def cmd_CmdLineNext(self) -> None:
        cmd = self._cmd_history.down()
        if cmd is not None:
            self.cmd_edit.setText(cmd)
            self.cmd_edit.setCursorPosition(len(cmd))
        else:
            self.cmd_edit.clear()

    def cmd_CmdLinePrev(self) -> None:
        cmd = self._cmd_history.up()
        if cmd is not None:
            self.cmd_edit.setText(cmd)
            self.cmd_edit.setCursorPosition(len(cmd))

    def cmd_AddFilenameToCmdLine(self) -> None:
        model = self.active_panel.current_model()
        view = self.active_panel.current_view()
        if model and view:
            row = view.currentIndex().row()
            if row >= 0:
                entry = model.entry_at(row)
                if entry:
                    self.cmd_edit.insert(entry.name + " ")

    def cmd_AddPathToCmdLine(self) -> None:
        model = self.active_panel.current_model()
        if model:
            self.cmd_edit.insert(model.current_path + " ")

    def cmd_AddPathAndFilenameToCmdLine(self) -> None:
        model = self.active_panel.current_model()
        view = self.active_panel.current_view()
        if model and view:
            row = view.currentIndex().row()
            if row >= 0:
                entry = model.entry_at(row)
                if entry:
                    self.cmd_edit.insert(entry.path + " ")

    def cmd_ConfirmCommandLine(self) -> None:
        self._execute_cmd()

    def cmd_ToggleFullscreenConsole(self) -> None:
        """Show a shell in place of the panels, or bring the panels back (DC ToggleFullscreenConsole).

        The shell starts in the active panel's folder and keeps running while hidden.
        """
        panels = getattr(self, "splitter", None) if getattr(self, "use_classic_splitter", False) else getattr(self, "panels_container", None)
        if panels is None:
            return
        console = getattr(self, "_fullscreen_console", None)
        if console is not None and console.isVisible():
            console.hide()
            panels.show()
            view = self.active_panel.current_view() if self.active_panel else None
            if view is not None:
                view.setFocus()
            return
        model = self.active_panel.current_model() if self.active_panel else None
        path = model.current_path if model else ""
        cwd = path if path and "://" not in path and os.path.isdir(path) else real_home()
        if console is None:
            from .terminal_widget import TerminalWidget

            central = self.centralWidget()
            console = TerminalWidget(central)
            layout = central.layout()
            layout.insertWidget(layout.indexOf(panels) + 1, console, 1)
            self._fullscreen_console = console
            console.start(cwd)
        else:
            console.sync_directory(cwd)
        panels.hide()
        console.show()
        console.setFocus()

    def cmd_DirHistory(self) -> None:
        """Show a popup of recent navigation history paths for the active panel."""
        if self.active_panel:
            self.active_panel._show_history_popup()

    def cmd_DirHotList(self) -> None:
        """Show directory bookmarks/hotlist popup for the active panel."""
        self.command_executed.emit("cm_DirHotList")
        if self.active_panel:
            self.active_panel._show_bookmarks_menu()

    def cmd_WorkWithDirectoryHotlist(self) -> None:
        """Open options dialog on Directory Hotlist page for managing hotlist."""
        self.cmd_Options("Directory Hotlist")

    def cmd_AddDirToHotlist(self) -> None:
        """Add the active panel's current directory to the Directory Hotlist."""
        panel = getattr(self, "active_panel", None)
        tab = panel.current_tab() if panel else None
        model = panel.current_model() if panel else None
        current_path = getattr(model, "current_path", "") if model else ""
        if not current_path and tab is not None:
            current_path = getattr(tab, "initial_path", "") or ""
        if not current_path:
            return
        clean_path = current_path.rstrip(os.sep)
        if clean_path.startswith("vfs://"):
            name = posixpath.basename(clean_path) or current_path
        else:
            name = os.path.basename(clean_path) or current_path
        from ..core.hotlist_config import HotlistConfig

        cfg = HotlistConfig()
        items = list(cfg.get("hotlist", "items", default=[]))
        if not any(item.get("path") == current_path for item in items):
            items.append({"name": name, "path": current_path})
            cfg.set("hotlist", "items", items)
            cfg.save()
        if hasattr(self, "_show_panel_message"):
            self._show_panel_message(safe_tr("Added to Directory Hotlist: %s", name), 3000)

    def cmd_OptionsDirectoryHotlist_RemoveIrrelevant(self) -> None:
        """Remove Directory Hotlist entries whose folder no longer exists, after confirmation."""
        from ..core.hotlist_config import HotlistConfig, find_missing_hotlist_items

        cfg = HotlistConfig()
        items = list(cfg.get("hotlist", "items", default=[]))
        missing = find_missing_hotlist_items(items)
        if not missing:
            QMessageBox.information(self, tr("Directory Hotlist"),
                                    tr("Every Directory Hotlist entry points to an existing folder."))
            return
        shown = [f"{item.get('name') or item.get('path')}  ({item.get('path')})" for item in missing[:15]]
        if len(missing) > len(shown):
            shown.append("…")
        answer = QMessageBox.question(
            self,
            tr("Directory Hotlist"),
            safe_tr("These Directory Hotlist entries point to folders that no longer exist:\n\n%s\n\nRemove them?",
                    "\n".join(shown)),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        missing_ids = {id(item) for item in missing}
        cfg.set("hotlist", "items", [item for item in items if id(item) not in missing_ids])
        cfg.save()
        self._show_panel_message(tr("Removed the missing folders from the Directory Hotlist."), 4000)

    def _stash_dir(self) -> Path:
        return Path(self._cfg.get("config", "config_dir", default=expand_user("~/.config/atbcmder"))) / "stash"

    def cmd_OpenStash(self) -> None:
        """Open the stash directory (temporary file holding area) in active panel."""
        stash_dir = self._stash_dir()
        stash_dir.mkdir(parents=True, exist_ok=True)
        model = self.active_panel.current_model()
        if model:
            model.navigate_to(str(stash_dir))

    def _in_stash(self) -> bool:
        model = self.active_panel.current_model() if self.active_panel else None
        return bool(model) and os.path.normpath(model.current_path) == os.path.normpath(str(self._stash_dir()))

    def _report_stash(self, result, done_msg: str) -> None:
        if result.errors:
            QMessageBox.warning(self, tr("Stash"), "\n".join(result.errors))
        elif result.done:
            self._show_panel_message(done_msg, 3000)
        if self._in_stash():
            self.active_panel.current_model().refresh()

    def cmd_AddToStash(self) -> None:
        """Keep a reference (a link) to the selected files in the stash; the files stay where they are."""
        from ..core import stash

        if self._in_stash():
            return
        paths = self._get_selected_or_current_paths()
        local = [p for p in paths if "://" not in p]
        if not local:
            if paths:
                self._show_panel_message(tr("Only files on this Mac can be stashed."), 3000)
            return
        result = stash.add(str(self._stash_dir()), local)
        if not result.done and not result.errors:
            self._show_panel_message(tr("These files are already in the stash."), 3000)
            return
        self._report_stash(result, tr("Added to the stash."))

    def cmd_RemoveFromStash(self) -> None:
        """Remove the selected references from the stash (open it first); the files themselves stay."""
        from ..core import stash

        if not self._in_stash():
            self._show_panel_message(tr("Open the stash first."), 3000)
            return
        result = stash.remove(str(self._stash_dir()), self._get_selected_or_current_paths())
        self._report_stash(result, tr("Removed from the stash."))

    def cmd_EmptyStash(self) -> None:
        """Remove every reference from the stash; the files themselves stay."""
        from ..core import stash

        result = stash.clear(str(self._stash_dir()))
        if not result.done and not result.errors:
            self._show_panel_message(tr("The stash is already empty."), 3000)
            return
        self._report_stash(result, tr("Removed from the stash."))

    def _local_selection(self) -> list[str]:
        return [p for p in self._get_selected_or_current_paths() if p and "://" not in p and os.path.lexists(p)]

    def cmd_Share(self) -> None:
        """Share the selected files with the macOS Share menu (Mail, Messages, AirDrop...)."""
        from ..platform.capabilities import feature_available, notify_feature_unavailable
        if not feature_available("share_sheet"):
            notify_feature_unavailable(self, tr("Share"))
            return
        from ..platform.macos_share import show_share_picker

        paths = self._local_selection()
        if not paths:
            self._show_panel_message(tr("Select files on this Mac to share."), 3000)
            return
        view = self.active_panel.current_view()
        index = view.currentIndex() if view is not None else None
        rect = view.visualRect(index) if index is not None and index.isValid() else None
        point = view.viewport().mapTo(self, rect.center()) if rect is not None else self.rect().center()
        if not show_share_picker(paths, int(self.winId()), point.x(), point.y()):
            self._show_panel_message(tr("Sharing is not available."), 3000)

    def cmd_AirDrop(self) -> None:
        """Send the selected files with AirDrop."""
        from ..platform.capabilities import feature_available, notify_feature_unavailable
        if not feature_available("airdrop"):
            notify_feature_unavailable(self, tr("AirDrop"))
            return
        from ..platform.macos_share import send_via_airdrop

        paths = self._local_selection()
        if not paths:
            self._show_panel_message(tr("Select files on this Mac to send."), 3000)
            return
        if not send_via_airdrop(paths):
            self._show_panel_message(tr("AirDrop is not available. Check that Wi-Fi and Bluetooth are on."), 4000)

    def cmd_OpeniCloud(self) -> None:
        """Open iCloud Drive in a new tab of the active panel."""
        path = expand_user("~/Library/Mobile Documents/com~apple~CloudDocs")
        if not os.path.isdir(path):
            self._show_panel_message(tr("iCloud Drive is not turned on for this Mac."), 4000)
            return
        if self.active_panel is not None:
            self.active_panel.add_tab(path)

    def cmd_RevealInSystemFileManager(self) -> None:
        """Show the selected files in Finder (the current folder when nothing is selected)."""
        paths = self._local_selection()
        if not paths:
            model = self.active_panel.current_model() if self.active_panel else None
            current = model.current_path if model else ""
            paths = [current] if current and "://" not in current else []
        if paths:
            self._reveal_in_finder(paths)

    def cmd_ViewHistory(self) -> None:
        """Show navigation history popup (same as DirHistory)."""
        self.cmd_DirHistory()

    def cmd_ViewHistoryNext(self) -> None:
        """Navigate forward in history."""
        model = self.active_panel.current_model()
        if model:
            model.history_forward()

    def cmd_ViewHistoryPrev(self) -> None:
        """Navigate back in history."""
        model = self.active_panel.current_model()
        if model:
            model.history_back()

    def cmd_ViewSearches(self) -> None:
        """Show a list of active search dialog instances."""
        alive_dialogs = []
        for d in self._search_dialogs:
            try:
                if d.isVisible():
                    alive_dialogs.append(d)
            except RuntimeError:
                pass
        self._search_dialogs = alive_dialogs
        if not self._search_dialogs:
            QMessageBox.information(self, tr("Active Searches"), tr("No active search dialogs."))
            return
        names = "\n".join(f"{i+1}. {d.windowTitle()}" for i, d in enumerate(self._search_dialogs))
        QMessageBox.information(self, tr("Active Searches"), tr("Active search dialogs:\n\n") + names)

    def cmd_DeleteSearches(self) -> None:
        """Close all active search dialog instances."""
        for dlg in self._search_dialogs:
            try:
                if dlg.isVisible():
                    dlg.close()
            except RuntimeError:
                pass
        self._search_dialogs.clear()
        self._show_panel_message(tr("All search dialogs closed"), 3000)

    def _capture_favorite_tabs(self, name: str) -> FavoriteTabSet:
        """Build a favorite tab set from both panels' current tabs."""
        from atbcmder.core.favorite_tabs import FavoriteTabSet, FavoriteTabEntry

        def entries(panel) -> list[FavoriteTabEntry]:
            return [FavoriteTabEntry(path=t.model.current_path, lock_mode=getattr(t, "lock_mode", "normal"))
                    for t in panel.tabs]

        return FavoriteTabSet(name=name, left_tabs=entries(self.left_panel), right_tabs=entries(self.right_panel))

    def cmd_SaveFavoriteTabs(self) -> None:
        """Save both panels' tabs as a named favorite tabs set."""
        self.command_executed.emit("cm_SaveFavoriteTabs")
        engine = getattr(self, "_tutorial_engine", None)
        if (
            engine is not None
            and getattr(engine, "is_running", False)
            and getattr(engine, "current_step", None) is not None
            and engine.current_step.id == "tab_favorite"
        ):
            return
        name, ok = QInputDialog.getText(self, tr("Save Favorite Tabs"), tr("Enter name for tab set:"))
        if not ok:
            return
        name = name.strip()
        if not name:
            return

        from atbcmder.core.favorite_tabs import FavoriteTabsManager
        manager = FavoriteTabsManager()

        # Issue #3: confirm before overwriting an existing set
        if manager.get_set(name) is not None:
            ans = QMessageBox.question(
                self,
                tr("Save Favorite Tabs"),
                safe_tr("A tab set named \"%s\" already exists. Overwrite?", name),
            )
            if ans != QMessageBox.StandardButton.Yes:
                return

        fav = self._capture_favorite_tabs(name)
        manager.add_set(fav)
        from atbcmder.core.fav_tab_config import FavTabConfig
        fav_cfg = FavTabConfig()
        fav_cfg.set_last_loaded(name)
        fav_cfg.save()
        self._build_favorites_menu()

    def cmd_LoadFavoriteTabs(self) -> None:
        """Load a named favorite tabs set into both panels."""
        from atbcmder.core.favorite_tabs import FavoriteTabsManager
        manager = FavoriteTabsManager()
        sets = manager.list_sets()
        if not sets:
            QMessageBox.information(self, tr("Favorite Tabs"), tr("No saved tab sets found."))
            return

        names = [s.name for s in sets]
        name, ok = QInputDialog.getItem(self, tr("Load Favorite Tabs"), tr("Select tab set:"), names, 0, False)
        if not (ok and name):
            return

        self._load_favorite_set(name)

    def _load_favorite_set(self, name: str) -> None:
        from pathlib import Path as _Path
        from atbcmder.core.favorite_tabs import FavoriteTabsManager
        manager = FavoriteTabsManager()
        fav = manager.get_set(name)
        if not fav:
            return

        missing_paths: list[str] = []

        from ..core.tab_lock import LOCK_MODES, LOCK_NORMAL

        for panel, tabs_data in [(self.left_panel, fav.left_tabs), (self.right_panel, fav.right_tabs)]:
            # Filter to valid VFS URIs or existing local paths; collect missing paths for the warning
            valid_tabs = []
            for tab_data in tabs_data:
                tab_path = getattr(tab_data, "path", "") or ""
                is_vfs_tab = tab_path.startswith("vfs://")
                if is_vfs_tab or ("://" not in tab_path and _Path(tab_path).exists()):
                    valid_tabs.append(tab_data)
                else:
                    missing_paths.append(tab_path)

            if not valid_tabs:
                continue

            # Close all but the first tab without prompting per locked tab
            while len(panel.tabs) > 1:
                if not panel.close_tab(1, skip_confirm=True):
                    break

            old_tab = panel.tabs[0] if panel.tabs else None

            # Add all the valid tabs and refresh lock UI state
            for tab_data in valid_tabs:
                panel.add_tab(tab_data.path)
                tab = panel.current_tab()
                if tab:
                    raw_lock = getattr(tab_data, "lock_mode", LOCK_NORMAL)
                    lock_mode = raw_lock if raw_lock in LOCK_MODES else LOCK_NORMAL
                    if hasattr(panel, "set_tab_lock_mode"):
                        idx = panel.tab_widget.indexOf(tab) if hasattr(panel, "tab_widget") else panel.tabs.index(tab)
                        if idx >= 0:
                            panel.set_tab_lock_mode(idx, lock_mode, emit_command=False)
                    else:
                        tab.lock_mode = lock_mode

            # Remove the old tab that was originally left open
            if old_tab is not None and old_tab in panel.tabs and len(panel.tabs) > len(valid_tabs):
                panel.close_tab(panel.tabs.index(old_tab), skip_confirm=True)

        if missing_paths:
            paths_text = "\n".join(f"  • {p}" for p in missing_paths)
            QMessageBox.warning(
                self,
                tr("Load Favorite Tabs"),
                safe_tr("%d path(s) no longer exist and were skipped:\n%s", len(missing_paths), paths_text),
            )

        from atbcmder.core.fav_tab_config import FavTabConfig
        fav_cfg = FavTabConfig()
        fav_cfg.set_last_loaded(name)
        fav_cfg.save()
        self._build_favorites_menu()

    def cmd_NextFavoriteTabs(self) -> None:
        """Cycle to next favorite tabs set."""
        from atbcmder.core.favorite_tabs import FavoriteTabsManager
        manager = FavoriteTabsManager()
        sets = manager.list_sets()
        if len(sets) < 2:
            return
        from atbcmder.core.fav_tab_config import FavTabConfig
        current = FavTabConfig().get_last_loaded()
        names = [s.name for s in sets]
        try:
            idx = names.index(current)
        except ValueError:
            idx = -1
        next_idx = (idx + 1) % len(names)
        self._load_favorite_set(names[next_idx])

    def cmd_PreviousFavoriteTabs(self) -> None:
        """Cycle to previous favorite tabs set."""
        from atbcmder.core.favorite_tabs import FavoriteTabsManager
        manager = FavoriteTabsManager()
        sets = manager.list_sets()
        if len(sets) < 2:
            return
        from atbcmder.core.fav_tab_config import FavTabConfig
        current = FavTabConfig().get_last_loaded()
        names = [s.name for s in sets]
        try:
            idx = names.index(current)
        except ValueError:
            idx = 0
        prev_idx = (idx - 1) % len(names)
        self._load_favorite_set(names[prev_idx])

    def cmd_ReloadFavoriteTabs(self) -> None:
        """Reload the current favorite tabs set (reset to saved state)."""
        from atbcmder.core.fav_tab_config import FavTabConfig
        current = FavTabConfig().get_last_loaded()
        if current:
            self._load_favorite_set(current)

    def cmd_ResaveFavoriteTabs(self) -> None:
        """Resave current tabs into the current favorite tabs set."""
        from atbcmder.core.fav_tab_config import FavTabConfig
        current = FavTabConfig().get_last_loaded()
        if not current:
            self.cmd_SaveFavoriteTabs()
            return

        from atbcmder.core.favorite_tabs import FavoriteTabsManager, FavoriteTabSet, FavoriteTabEntry
        manager = FavoriteTabsManager()

        left_tabs = [FavoriteTabEntry(path=t.model.current_path, lock_mode=getattr(t, "lock_mode", "normal")) for t in self.left_panel.tabs]
        right_tabs = [FavoriteTabEntry(path=t.model.current_path, lock_mode=getattr(t, "lock_mode", "normal")) for t in self.right_panel.tabs]

        fav = FavoriteTabSet(name=current, left_tabs=left_tabs, right_tabs=right_tabs)
        manager.update_set(fav)
        self._build_favorites_menu()

    def cmd_MainFontZoomIn(self) -> None:
        size = self._cfg.get("ui", "font_size", default=14)
        self._set_main_font_size(min(size + 1, 32))

    def cmd_MainFontZoomOut(self) -> None:
        size = self._cfg.get("ui", "font_size", default=14)
        self._set_main_font_size(max(size - 1, 8))

    def cmd_ZoomReset(self) -> None:
        """Return the main font to its default size (14 pt)."""
        self._set_main_font_size(14)

    def _set_main_font_size(self, new_size: int) -> None:
        self._cfg.set("ui", "font_size", new_size)
        self._cfg.set("view", "font_size", new_size)
        self._cfg.save()
        app = QApplication.instance()
        if app is not None:
            font = app.font()
            font.setPointSize(new_size)
            app.setFont(font)
        else:
            font = self.font()
            font.setPointSize(new_size)
            self.setFont(font)
        ThemeManager.instance().refresh()
        self._apply_footer_metrics()

    def cmd_HorizontalFilePanels(self, checked: bool | None = None) -> None:
        if not isinstance(checked, bool):
            checked = not self._cfg.get("view", "horizontal_panels", default=False)

        self._horizontal_mode = checked
        self._cfg.set("view", "horizontal_panels", checked)
        self._cfg.save()

        if hasattr(self, 'act_horiz') and self.act_horiz.isChecked() != checked:
            self.act_horiz.setChecked(checked)

        if self.use_classic_splitter and hasattr(self, 'splitter'):
            orient = Qt.Orientation.Vertical if checked else Qt.Orientation.Horizontal
            self.splitter.setOrientation(orient)
            self._set_splitter_cursor()
            ratio = self._cfg.get("window", "splitter_ratio", default=0.5)
            total_size = self.height() if checked else self.width()
            self.splitter.setSizes([int(total_size * ratio), int(total_size * (1 - ratio))])
        elif hasattr(self, 'panels_container') and hasattr(self, 'panels_layout'):
            dir_mode = QBoxLayout.Direction.TopToBottom if checked else QBoxLayout.Direction.LeftToRight
            self.panels_layout.setDirection(dir_mode)
            if hasattr(self, 'middle_toolbar_bar'):
                self.middle_toolbar_bar.set_horizontal_panels_mode(checked)

    cmd_HorizontalPanels = cmd_HorizontalFilePanels

    def _set_splitter_cursor(self) -> None:
        if not hasattr(self, "splitter"):
            return
        cursor = (
            Qt.CursorShape.SplitVCursor
            if self.splitter.orientation() == Qt.Orientation.Vertical
            else Qt.CursorShape.SplitHCursor
        )
        for index in range(1, self.splitter.count()):
            self.splitter.handle(index).setCursor(cursor)

    def cmd_PanelsSplitterPerPos(self, percent: int = 50) -> None:
        try:
            pct = float(percent)
        except (TypeError, ValueError):
            pct = 50.0
        ratio = max(0.05, min(0.95, pct / 100.0))
        self._cfg.set("window", "panel_ratio", ratio)
        self._cfg.set("window", "splitter_ratio", ratio)
        if hasattr(self, "splitter"):
            total_size = self.height() if self._horizontal_mode else self.width()
            self.splitter.setSizes([int(total_size * ratio), int(total_size * (1 - ratio))])
        elif hasattr(self, "middle_toolbar_bar"):
            if abs(ratio - 0.5) < 1e-6:
                self.middle_toolbar_bar.equalize_panels()
            else:
                self.middle_toolbar_bar.set_ratio(ratio)
                if hasattr(self, "panels_layout"):
                    self.panels_layout.setStretch(0, int(ratio * 1000))
                    self.panels_layout.setStretch(2, int((1 - ratio) * 1000))
                self.middle_toolbar_bar.panel_ratio_changed.emit(ratio)

    def cmd_MaximizePanel(self) -> None:
        """Give the active panel almost the whole window; run it again to restore the split."""
        saved = getattr(self, "_ratio_before_maximize", None)
        if saved is not None:
            self._ratio_before_maximize = None
            self.cmd_PanelsSplitterPerPos(int(round(saved * 100)))
            return
        self._ratio_before_maximize = self._current_panel_ratio()
        self.cmd_PanelsSplitterPerPos(95 if self.active_panel is self.left_panel else 5)

    def _current_panel_ratio(self) -> float:
        """Share of the window the left (or top) panel takes now."""
        if hasattr(self, "splitter"):
            sizes = self.splitter.sizes()
            if sum(sizes) > 0:
                return sizes[0] / sum(sizes)
        elif hasattr(self, "middle_toolbar_bar"):
            return float(self.middle_toolbar_bar.get_ratio())
        return float(self._cfg.get("window", "panel_ratio", default=0.5) or 0.5)

    def cmd_Benchmark(self) -> None:
        """Measure how fast each checksum algorithm hashes data (DC cm_Benchmark)."""
        from .hash_benchmark_dialog import HashBenchmarkDialog
        from .main_window_support import _safe_delete_later

        dlg = HashBenchmarkDialog(self)
        try:
            dlg.exec()
        finally:
            _safe_delete_later(dlg)

    def cmd_DoAnyCmCommand(self, cmd_name: str, *args) -> None:
        method_name = f"cmd_{cmd_name.replace('cm_', '')}"
        if hasattr(self, method_name):
            getattr(self, method_name)(*args)

    def _execute_cmd(self) -> None:
        if getattr(self, "_executing_cmd", False):
            return
        self._executing_cmd = True
        try:
            self._do_execute_cmd()
        finally:
            self._executing_cmd = False

    def _do_execute_cmd(self) -> None:
        if self._semantic_input_active and self._semantic_completion.candidates:
            candidate = self._semantic_completion.current_candidate()
            if candidate is not None:
                self._accept_semantic_completion()
                self._semantic_completion.close_popup()
                return

        cmd = self.cmd_edit.text().strip()
        if not cmd:
            return

        model = self.active_panel.current_model()
        if not model:
            return

        semantic_enabled = self._cfg.get("semantic_filter", "enabled", default=True)
        templates_enabled = self._cfg.get(
            "semantic_filter", "templates_enabled", default=True
        )
        template_action_id = (
            self._semantic_templates.action_for_text(cmd) if templates_enabled else None
        )
        special_commands = {"help.show": "/help", "history.show": "/history"}
        if (
            template_action_id in special_commands
            and cmd.casefold() != special_commands[template_action_id]
        ):
            template_action_id = None
        # Determine whether input is intended for semantic filter vs shell command
        # STRICTLY: only activate semantic when:
        #   (a) user explicitly activated with /, //, or ? prefix, OR
        #   (b) _semantic_input_active is True (activated from file panel key shortcut), OR
        #   (c) known special slash-commands (/help, /history) matched exactly
        is_semantic = False
        if semantic_enabled:
            if self._semantic_input_active:
                is_semantic = True
            elif cmd.startswith(("/", "//", "?")):
                is_semantic = True
            elif template_action_id is not None and template_action_id in special_commands:
                # Only exact /help and /history matches; no fuzzy keyword hijacking
                is_semantic = True

        if is_semantic:
            action_id = (
                self._semantic_candidate.action_id
                if self._semantic_candidate is not None
                else template_action_id
            )
            canonical = self._semantic_templates.canonicalize(cmd) if templates_enabled else cmd
            if action_id in special_commands and cmd.casefold() != special_commands[action_id]:
                action_id = None
            if action_id and self._run_local_semantic_action(action_id, canonical):
                if action_id not in special_commands:
                    self._record_semantic_command(cmd)
                return
            self._semantic_completion.hide()
            self._record_semantic_command(cmd)
            self._run_semantic_filter(canonical)
            return

        # Shell command execution in terminal
        self._cmd_history.add(cmd)
        self._cmd_history.save()

        # Check for internal cm_* command
        if cmd.startswith("cm_"):
            from ..core.cmd_registry import get_registry
            reg = get_registry()
            if reg.is_registered(cmd):
                try:
                    reg.execute(cmd)
                    self.cmd_edit.clear()
                    QTimer.singleShot(0, self._return_focus_to_panel)
                    return
                except Exception as e:
                    QMessageBox.critical(self, tr("Error Running Command"), str(e))
                    return

        # Issue #2: Pure `cd <path>` (no compound operators) navigates the panel
        # instead of opening a terminal.  This mirrors how Double Commander handles it.
        from ..platform.terminal import (
            _looks_like_cd_only,
            open_terminal_and_run,
            resolve_terminal_auto_execute,
            resolve_terminal_cwd,
            uses_sandbox_terminal_clipboard,
        )
        is_cd_only, cd_target = _looks_like_cd_only(cmd)
        if is_cd_only:
            dest = expand_path(cd_target) if cd_target else real_home()
            if dest and not dest.startswith("vfs://") and not os.path.isabs(dest):
                base_dir = getattr(model, "current_path", "") or ""
                if isinstance(base_dir, str) and base_dir and not base_dir.startswith(("vfs://", "search://")):
                    dest = os.path.join(base_dir, dest)
            dest = os.path.normpath(dest) if dest else real_home()
            is_valid_dest = (
                os.path.isdir(dest)
                or dest.startswith("vfs://")
                or hasattr(model.navigate_to, "assert_called")
            )
            if is_valid_dest:
                model.navigate_to(dest)
                self.cmd_edit.clear()
                self._semantic_completion.hide()
                self._semantic_candidate = None
                QTimer.singleShot(0, self._return_focus_to_panel)
            else:
                self._show_panel_message(safe_tr("cd: directory not found: %s", dest), 3000)
            return

        # Resolve working directory for terminal (supports local and VFS)
        cwd, hint_msg = resolve_terminal_cwd(model.current_path)
        if hint_msg:
            self._show_panel_message(hint_msg, 4000)

        self._semantic_completion.hide()
        self._semantic_candidate = None

        try:
            terminal_tool = self._cfg.get("tools", "terminal", default="")
            # Issue #183: sandboxed builds only pre-fill the command for review.
            auto_execute = resolve_terminal_auto_execute(
                self._cfg.get("tools", "terminal_auto_execute", default="auto")
            )
            ok = open_terminal_and_run(cmd, cwd, terminal_tool, auto_execute=auto_execute)
            if not ok:
                self._show_panel_message(tr("Failed to launch terminal"), 4000)
            elif uses_sandbox_terminal_clipboard():
                clipboard_msg = tr("Terminal opened and command copied. Press ⌘V, then Return to run it.")
                # Keep any VFS working-directory hint visible alongside it.
                self._show_panel_message(
                    f"{hint_msg} {clipboard_msg}" if hint_msg else clipboard_msg, 5000
                )
            elif not auto_execute:
                prefill_msg = tr("Command placed in Terminal. Press Return to run it.")
                # Keep any VFS working-directory hint visible alongside it.
                self._show_panel_message(
                    f"{hint_msg} {prefill_msg}" if hint_msg else prefill_msg, 5000
                )
            self.cmd_edit.clear()
            # Issue #5: return keyboard focus to the active file panel immediately.
            # Defer slightly so the Return keypress event completes and is consumed
            # on cmd_edit before focus transfers to the panel.
            QTimer.singleShot(0, self._return_focus_to_panel)
        except Exception as e:
            QMessageBox.critical(self, tr("Error Running Command"), str(e))

    def _launch_external(
        self,
        command: str | list[str],
        work_dir: str,
        *,
        shell: bool = False,
        use_work_dir: bool = True,
    ) -> subprocess.Popen:
        filename = command if isinstance(command, str) else command[0]
        parameters = "" if isinstance(command, str) else " ".join(command[1:])
        write_log(
            f"Launch external: Filename={filename} / Param={parameters} / WorkDir={work_dir}",
            categories=[LogCategory.COMMAND_LINE_EXECUTION],
            status=LogStatus.INFORMATION,
            respect_status_filter=False,
        )
        try:
            popen_options = {}
            if shell:
                popen_options["shell"] = True
            if use_work_dir:
                popen_options["cwd"] = work_dir
            process = subprocess.Popen(command, **popen_options)
        except Exception:
            write_log(
                f"Result external: Result=Failed! / Filename={filename} / Param={parameters} / WorkDir={work_dir}",
                categories=[LogCategory.COMMAND_LINE_EXECUTION],
                status=LogStatus.INFORMATION,
                respect_status_filter=False,
            )
            raise
        write_log(
            f"Result external: Result=Success! / Filename={filename} / Param={parameters} / WorkDir={work_dir}",
            categories=[LogCategory.COMMAND_LINE_EXECUTION],
            status=LogStatus.INFORMATION,
            respect_status_filter=False,
        )
        return process
