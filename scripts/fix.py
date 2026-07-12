import sys

with open("src/atbcmder/ui/main_window.py", "r") as f:
    content = f.read()

# 1. Replace focused connections
content = content.replace(
    "self.left_panel.focused.connect(self._set_active_panel)\n        self.right_panel.focused.connect(self._set_active_panel)",
    """# Track focus globally to always know which panel is active
        from PySide6.QtWidgets import QApplication
        QApplication.instance().focusChanged.connect(self._on_focus_changed)"""
)

# 2. Add cm_Open registration
content = content.replace(
    'self.command_registry.register("cm_SelectOrDeselectFile", lambda *args, **kwargs: self.cmd_SelectOrDeselectFile(*args, **kwargs))',
    """self.command_registry.register("cm_SelectOrDeselectFile", lambda *args, **kwargs: self.cmd_SelectOrDeselectFile(*args, **kwargs))
        self.command_registry.register("cm_Open", lambda *args, **kwargs: self.cmd_Open(*args, **kwargs))"""
)

# 3. Add methods below _set_active_panel
old_method = """    def _set_active_panel(self, panel: FilePanel) -> None:
        if self.active_panel != panel:
            if self.active_panel:
                self.active_panel.path_edit.setStyleSheet(
                    "QLineEdit { background: #EAEAEA; border: 1px solid #CCC; padding: 2px; }"
                )
            self.active_panel = panel
            if self.active_panel:
                self.active_panel.path_edit.setStyleSheet(
                    "QLineEdit { background: #D5F5E3; border: 1px solid #2ECC71; padding: 2px; }"
                )"""

new_method = old_method + """

    def _on_focus_changed(self, old_widget, new_widget) -> None:
        if not new_widget: return
        if self.left_panel.isAncestorOf(new_widget) or new_widget == self.left_panel:
            self._set_active_panel(self.left_panel)
        elif self.right_panel.isAncestorOf(new_widget) or new_widget == self.right_panel:
            self._set_active_panel(self.right_panel)

    def cmd_Open(self, event=None) -> None:
        if self.active_panel:
            view = self.active_panel.current_view()
            if view:
                row = view.currentIndex().row()
                if row >= 0:
                    entry = view.model().entry_at(row)
                    if entry:
                        view.activated_entry.emit(entry)

    def show_context_menu(self, pos, index=None) -> None:
        from PySide6.QtWidgets import QMenu
        menu = QMenu(self)
        menu.addAction("View (F3)", self.cmd_View)
        menu.addAction("Edit (F4)", self.cmd_Edit)
        menu.addAction("Copy (F5)", self.cmd_Copy)
        menu.addAction("Move (F6)", self.cmd_Move)
        menu.addAction("Delete (F8)", self.cmd_Delete)
        menu.addSeparator()
        menu.addAction("Properties", self.cmd_Properties)
        menu.exec(pos)"""

content = content.replace(old_method, new_method)

with open("src/atbcmder/ui/main_window.py", "w") as f:
    f.write(content)
print("Done main_window")
