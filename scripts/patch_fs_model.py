import sys

with open("src/atbcmder/core/fs_model.py", "r") as f:
    content = f.read()

# Add signal to FileSystemModel
signal_decl = "    selection_changed = Signal(int, int)  # selected_count, total_count\n    cursor_restored = Signal(int)         # new_row"
content = content.replace("    selection_changed = Signal(int, int)  # selected_count, total_count", signal_decl)

# Update _on_loaded
old_on_loaded = """    def _on_loaded(self, entries: list[FileEntry], path: str) -> None:
        if path != self._path:
            return
        self.beginResetModel()
        self._all_entries = entries
        self._apply_filter(emit_reset=False)
        self._selected.clear()
        self._sort_entries()
        self.endResetModel()"""

new_on_loaded = """    def _on_loaded(self, entries: list[FileEntry], path: str) -> None:
        if path != self._path:
            return
            
        active_name = None
        if 0 <= self._active_row < len(self._entries):
            active_name = self._entries[self._active_row].name
            
        selected_names = {self._entries[r].name for r in self._selected if 0 <= r < len(self._entries)}
        
        self.beginResetModel()
        self._all_entries = entries
        self._apply_filter(emit_reset=False)
        self._sort_entries()
        
        self._selected.clear()
        new_active_row = -1
        for i, entry in enumerate(self._entries):
            if entry.name in selected_names:
                self._selected.add(i)
            if entry.name == active_name:
                new_active_row = i
                
        self.endResetModel()
        
        if new_active_row >= 0:
            self._active_row = new_active_row
            self.cursor_restored.emit(new_active_row)
        else:
            self._active_row = 0 if len(self._entries) > 0 else -1
            if self._active_row >= 0:
                self.cursor_restored.emit(self._active_row)"""

content = content.replace(old_on_loaded, new_on_loaded)

with open("src/atbcmder/core/fs_model.py", "w") as f:
    f.write(content)
