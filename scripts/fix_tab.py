import sys

with open("src/atbcmder/ui/file_panel.py", "r") as f:
    content = f.read()

old = """        self.view.activated_entry.connect(self._on_activated_entry)
        self.view.space_pressed.connect(self.model.toggle_selection)
        self.view.files_dropped.connect(self.files_dropped.emit)
        self.model.path_changed.connect(self.path_changed.emit)"""

new = """        self.setFocusProxy(self.view)
        
        self.view.activated_entry.connect(self._on_activated_entry)
        self.view.space_pressed.connect(self.model.toggle_selection)
        self.view.files_dropped.connect(self.files_dropped.emit)
        self.model.path_changed.connect(self.path_changed.emit)"""

content = content.replace(old, new)

with open("src/atbcmder/ui/file_panel.py", "w") as f:
    f.write(content)
print("Done file_panel")
