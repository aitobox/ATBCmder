import re

with open("src/atbcmder/ui/file_panel.py", "r") as f:
    content = f.read()

# 1. Update mousePressEvent
old_mouse = """    def mousePressEvent(self, event) -> None:
        index = self.indexAt(event.position().toPoint())
        if index.isValid():
            row = index.row()
            self.setCurrentIndex(index)
            
            # Right click or Ctrl+Left click toggles selection
            if event.button() == Qt.MouseButton.RightButton or (
                event.button() == Qt.MouseButton.LeftButton and event.modifiers() & Qt.KeyboardModifier.ControlModifier
            ):
                self.space_pressed.emit(row)
                event.accept()
                return
        super().mousePressEvent(event)"""

new_mouse = """    def mousePressEvent(self, event) -> None:
        index = self.indexAt(event.position().toPoint())
        if index.isValid():
            row = index.row()
            self.setCurrentIndex(index)
            
            # Ctrl+Left click toggles selection
            if event.button() == Qt.MouseButton.LeftButton and event.modifiers() & Qt.KeyboardModifier.ControlModifier:
                self.space_pressed.emit(row)
                event.accept()
                return
                
            # Right click shows context menu
            if event.button() == Qt.MouseButton.RightButton:
                window = self.window()
                if hasattr(window, "show_context_menu"):
                    window.show_context_menu(event.globalPosition().toPoint(), self.parent().parent().parent()) # FilePanel
                event.accept()
                return
        super().mousePressEvent(event)"""
content = content.replace(old_mouse, new_mouse)

# 2. Add _select_first_row to FilePanelTab
old_init = """        self.view.activated_entry.connect(self._on_activated_entry)
        self.view.space_pressed.connect(self.model.toggle_selection)
        self.model.path_changed.connect(self.path_changed)"""
        
new_init = """        self.view.activated_entry.connect(self._on_activated_entry)
        self.view.space_pressed.connect(self.model.toggle_selection)
        self.model.path_changed.connect(self.path_changed)
        self.model.modelReset.connect(self._select_first_row)
        
    def _select_first_row(self):
        if self.model.rowCount() > 0 and self.view.currentIndex().row() < 0:
            self.view.setCurrentIndex(self.model.index(0, 0))"""
content = content.replace(old_init, new_init)

# Also remove the debug print I added previously
content = content.replace('        print("select_or_deselect_current row:", row)\n', '')
content = content.replace('        print("FileTableView keyPressEvent received!", event.key(), "Resolved cmd:", cmd)\n', '')

with open("src/atbcmder/ui/file_panel.py", "w") as f:
    f.write(content)
