with open("src/atbcmder/ui/main_window.py", "r") as f:
    content = f.read()

# Fix cmd_Open
old_open = """        row = view.currentIndex().row()
        if row >= 0:
            entry = model.entry_at(row)"""
new_open = """        row = view.currentIndex().row()
        if row < 0 and model.rowCount() > 0:
            row = 0
            view.setCurrentIndex(model.index(0, 0))
        if row >= 0:
            entry = model.entry_at(row)"""
content = content.replace(old_open, new_open)

with open("src/atbcmder/ui/main_window.py", "w") as f:
    f.write(content)

with open("src/atbcmder/ui/file_panel.py", "r") as f:
    content = f.read()

# Fix select_or_deselect_current
old_sel = """    def select_or_deselect_current(self, calculate_size: bool = True) -> None:
        row = self.currentIndex().row()
        if row >= 0:"""
new_sel = """    def select_or_deselect_current(self, calculate_size: bool = True) -> None:
        row = self.currentIndex().row()
        if row < 0 and self.model().rowCount() > 0:
            row = 0
            self.setCurrentIndex(self.model().index(0, 0))
        if row >= 0:"""
content = content.replace(old_sel, new_sel)

with open("src/atbcmder/ui/file_panel.py", "w") as f:
    f.write(content)
