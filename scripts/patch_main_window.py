import re
with open("src/atbcmder/ui/main_window.py", "r") as f:
    content = f.read()

# Fix focus on startup
content = content.replace("        self.cmd_edit.setFocus()", "        # self.cmd_edit.setFocus() # Do not focus cmd_edit on startup")
# Ensure left panel gets focus and is active at startup
init_end = "        # Refresh initial panels\n        self.left_panel.current_model().refresh()\n        self.right_panel.current_model().refresh()"
init_end_fixed = init_end + "\n        \n        self._set_active_panel(self.left_panel)\n        self.left_panel.current_view().setFocus()"
content = content.replace(init_end, init_end_fixed)

# Add show_context_menu
context_menu_code = """
    def show_context_menu(self, pos, panel=None) -> None:
        from PySide6.QtWidgets import QMenu
        from PySide6.QtGui import QAction, QKeySequence
        
        if not panel:
            panel = self.active_panel
        if not panel:
            return
            
        menu = QMenu(self)
        
        act_view = QAction("View", self)
        act_view.setShortcut(QKeySequence("F3"))
        act_view.triggered.connect(self.cmd_View)
        menu.addAction(act_view)
        
        act_edit = QAction("Edit", self)
        act_edit.setShortcut(QKeySequence("F4"))
        act_edit.triggered.connect(self.cmd_Edit)
        menu.addAction(act_edit)
        
        menu.addSeparator()
        
        act_copy = QAction("Copy", self)
        act_copy.setShortcut(QKeySequence("F5"))
        act_copy.triggered.connect(self.cmd_Copy)
        menu.addAction(act_copy)
        
        act_move = QAction("Move", self)
        act_move.setShortcut(QKeySequence("F6"))
        act_move.triggered.connect(self.cmd_Rename)
        menu.addAction(act_move)
        
        menu.addSeparator()
        
        act_del = QAction("Delete", self)
        act_del.setShortcut(QKeySequence("F8"))
        act_del.triggered.connect(self.cmd_Delete)
        menu.addAction(act_del)
        
        menu.exec(pos)
"""
if "def show_context_menu" not in content:
    content = content.replace("    def _init_fkeys(self) -> None:", context_menu_code + "\n    def _init_fkeys(self) -> None:")

with open("src/atbcmder/ui/main_window.py", "w") as f:
    f.write(content)
