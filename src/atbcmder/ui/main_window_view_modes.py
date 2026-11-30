"""
Mark-by-extension and panel view-mode commands.

Split out of ``main_window.py`` (issue #130).
"""
from __future__ import annotations

from PySide6.QtWidgets import QInputDialog

from ..core.i18n import tr
from ..core.quick_search import parse_file_masks


class ViewModesMixin:
    """Mark-by-extension and panel view-mode commands. Mixed into ``MainWindow``."""

    # ------------------------------------------------------------------
    # Advanced Selection / Mark Wildcard Commands
    # ------------------------------------------------------------------

    def cmd_MarkPlus(self) -> None:
        pattern, ok = QInputDialog.getText(self, tr("Select Group"), tr("Enter wildcard pattern (e.g. *.txt):"))
        if ok and pattern:
            self.active_panel.current_model().select_by_pattern(pattern, select=True)

    def cmd_MarkMinus(self) -> None:
        pattern, ok = QInputDialog.getText(self, tr("Deselect Group"), tr("Enter wildcard pattern (e.g. *.txt):"))
        if ok and pattern:
            self.active_panel.current_model().select_by_pattern(pattern, select=False)

    def cmd_MarkCurrentExtension(self) -> None:
        model = self.active_panel.current_model()
        view = self.active_panel.current_view()
        if not model or not view:
            return
        row = view.currentIndex().row()
        if row < 0 and model.rowCount() > 0:
            row = 0
            view.setCurrentIndex(model.index(0, 0))
        if row >= 0:
            entry = model.entry_at(row)
            if entry and entry.ext:
                model.select_by_pattern(f"*.{entry.ext}", select=True)

    def cmd_UnmarkCurrentExtension(self) -> None:
        model = self.active_panel.current_model()
        view = self.active_panel.current_view()
        if not model or not view:
            return
        row = view.currentIndex().row()
        if row < 0 and model.rowCount() > 0:
            row = 0
            view.setCurrentIndex(model.index(0, 0))
        if row >= 0:
            entry = model.entry_at(row)
            if entry and entry.ext:
                model.select_by_pattern(f"*.{entry.ext}", select=False)

    # ------------------------------------------------------------------
    # View Layout Option triggers
    # ------------------------------------------------------------------


    def cmd_BriefView(self, checked: bool = True) -> None:
        tab = self.active_panel.current_tab() if self.active_panel else None
        if tab:
            tab.set_view_mode("brief" if checked else "columns")
        self._update_view_actions_state()

    def cmd_ColumnsView(self, checked: bool = True) -> None:
        """Full column view — show all columns (opposite of BriefView)."""
        tab = self.active_panel.current_tab() if self.active_panel else None
        if tab:
            tab.set_view_mode("columns")
        self._update_view_actions_state()

    def cmd_ThumbnailsView(self, checked: bool = True) -> None:
        """Toggle thumbnail (icon grid) view for the active tab only."""
        tab = self.active_panel.current_tab() if self.active_panel else None
        if tab:
            if tab.is_thumbnail_view():
                tab.set_view_mode("columns")
            else:
                tab.set_view_mode("thumbnail")
        self._update_view_actions_state()

    def cmd_FlatView(self, checked: bool = True) -> None:
        """Toggle flat view mode for the active tab only."""
        tab = self.active_panel.current_tab() if self.active_panel else None
        if tab:
            tab.set_flat_view(not tab.is_flat_view())
        self._update_view_actions_state()

    def cmd_TreeView(self, checked: bool = True) -> None:
        tab = self.active_panel.current_tab() if self.active_panel else None
        if tab:
            tab.set_tree_mode("tree_only" if checked else "none")
        self._update_view_actions_state()

    def cmd_TreeViewSplit(self, checked: bool = True) -> None:
        tab = self.active_panel.current_tab() if self.active_panel else None
        if tab:
            tab.set_tree_mode("split" if checked else "none")
        self._update_view_actions_state()

    def cmd_TreeViewBoth(self, checked: bool = True) -> None:
        left_tab = self.left_panel.current_tab() if hasattr(self, 'left_panel') else None
        right_tab = self.right_panel.current_tab() if hasattr(self, 'right_panel') else None
        target_mode = "split" if checked else "none"
        if left_tab:
            left_tab.set_tree_mode(target_mode)
        if right_tab:
            right_tab.set_tree_mode(target_mode)
        self._update_view_actions_state()


    def cmd_QuickSearch(self) -> None:
        self.command_executed.emit("cm_QuickSearch")
        if self.active_panel:
            self.active_panel.show_quick_search()

    def cmd_SemanticFilter(self) -> None:
        self.show_semantic_filter()

    def cmd_ShowDriveButtons(self) -> None:
        """Show or hide the drive bar above both panels (classic header layout)."""
        visible = not self._cfg.get("ui", "drive_bar_visible", default=True)
        self._cfg.set("ui", "drive_bar_visible", visible)
        self._cfg.save()
        for panel in (self.left_panel, self.right_panel):
            if panel is not None and getattr(panel, "_header_theme", None) != "stylish":
                panel.drive_container.setVisible(visible)

    def cmd_QuickFilter(self) -> None:
        self.command_executed.emit("cm_QuickFilter")
        if self.active_panel:
            self.active_panel.show_quick_filter()

    def cmd_SrcAllFiles(self) -> None:
        """Show > Show All Files: drop the custom mask and quick filter."""
        if self.active_panel:
            self.active_panel.show_all_files()

    def cmd_SrcUserDef(self) -> None:
        """Show > Show Custom Files...: show only files matching a user mask."""
        panel = self.active_panel
        model = panel.current_model() if panel else None
        if model is None:
            return
        if not hasattr(model, "set_file_mask"):
            panel.show_status_message(tr("Custom file masks are not available in this location"))
            return
        current = model.file_mask or self._cfg.get("view", "custom_file_mask", default="") or "*.*"
        text, ok = QInputDialog.getText(
            self,
            tr("Show Custom Files"),
            tr("Show only files matching these masks, separated by ; or , (e.g. *.exe, *.xls, *.doc):"),
            text=current,
        )
        if not ok:
            return
        mask = text.strip()
        if parse_file_masks(mask):
            self._cfg.set("view", "custom_file_mask", mask)
        panel.set_file_mask(mask)

    def cmd_ShowQuickFilter(self) -> None:
        if self.active_panel:
            self.active_panel.toggle_quick_filter()

    def cmd_LeftBriefView(self, checked: bool = True) -> None:
        tab = self.left_panel.current_tab() if hasattr(self, 'left_panel') else None
        if tab:
            tab.set_view_mode("brief" if checked else "columns")
        self._update_view_actions_state()

    def cmd_LeftColumnsView(self) -> None:
        tab = self.left_panel.current_tab() if hasattr(self, 'left_panel') else None
        if tab:
            tab.set_view_mode("columns")
        self._update_view_actions_state()

    def cmd_LeftFlatView(self, checked: bool = True) -> None:
        tab = self.left_panel.current_tab() if hasattr(self, 'left_panel') else None
        if tab:
            tab.set_flat_view(not tab.is_flat_view())
        self._update_view_actions_state()

    def cmd_LeftThumbView(self, checked: bool = True) -> None:
        """Toggle thumbnail view for the left panel only."""
        tab = self.left_panel.current_tab() if hasattr(self, 'left_panel') else None
        if tab:
            if tab.is_thumbnail_view():
                tab.set_view_mode("columns")
            else:
                tab.set_view_mode("thumbnail")
        self._update_view_actions_state()

    def cmd_RightBriefView(self, checked: bool = True) -> None:
        tab = self.right_panel.current_tab() if hasattr(self, 'right_panel') else None
        if tab:
            tab.set_view_mode("brief" if checked else "columns")
        self._update_view_actions_state()

    def cmd_RightColumnsView(self) -> None:
        tab = self.right_panel.current_tab() if hasattr(self, 'right_panel') else None
        if tab:
            tab.set_view_mode("columns")
        self._update_view_actions_state()

    def cmd_RightFlatView(self, checked: bool = True) -> None:
        tab = self.right_panel.current_tab() if hasattr(self, 'right_panel') else None
        if tab:
            tab.set_flat_view(not tab.is_flat_view())
        self._update_view_actions_state()

    def cmd_RightThumbView(self, checked: bool = True) -> None:
        """Toggle thumbnail view for the right panel only."""
        tab = self.right_panel.current_tab() if hasattr(self, 'right_panel') else None
        if tab:
            if tab.is_thumbnail_view():
                tab.set_view_mode("columns")
            else:
                tab.set_view_mode("thumbnail")
        self._update_view_actions_state()

    def cmd_FlatViewSel(self) -> None:
        """Toggle flat view for the selected entries (or active cursor entry)."""
        panel = getattr(self, "active_panel", None)
        tab = panel.current_tab() if panel else None
        model = getattr(tab, "model", None) if tab else None
        if tab is None or model is None:
            return
        if tab.is_flat_view():
            tab.set_flat_view(False)
            if hasattr(self, "_update_view_actions_state"):
                self._update_view_actions_state()
            return
        cur_path = getattr(model, "current_path", "") or ""
        if cur_path.startswith(("vfs://", "search://")) or "://" in cur_path or getattr(model, "is_semantic_results", False):
            return
        targets = [e for e in model.selected_entries() if e.name != ".."]
        if not targets:
            cur = model.entry_at(model.active_row)
            if cur is not None and cur.name != "..":
                targets = [cur]
        if targets:
            tab.set_flat_view(True, roots=[e.path for e in targets])
            if hasattr(self, "_update_view_actions_state"):
                self._update_view_actions_state()
