import sys

with open("src/atbcmder/core/fs_model.py", "r") as f:
    content = f.read()

# Add _cancelled to DirectoryLoader
old_init = """    def __init__(self, path: str, show_hidden: bool, flat_view: bool = False) -> None:
        super().__init__()
        self._path = path
        self._show_hidden = show_hidden
        self._flat_view = flat_view"""

new_init = """    def __init__(self, path: str, show_hidden: bool, flat_view: bool = False) -> None:
        super().__init__()
        self._path = path
        self._show_hidden = show_hidden
        self._flat_view = flat_view
        self._cancelled = False
        
    def cancel(self):
        self._cancelled = True"""

content = content.replace(old_init, new_init)

# Check self._cancelled in run() - flat_view
old_flat = """                    for filename in files:
                        if not self._show_hidden and filename.startswith("."):"""
new_flat = """                    for filename in files:
                        if self._cancelled: return
                        if not self._show_hidden and filename.startswith("."):"""
content = content.replace(old_flat, new_flat)

# Check self._cancelled in run() - normal view
old_normal = """            else:
                for entry in os.scandir(self._path):
                    fe = FileEntry(entry)"""
new_normal = """            else:
                for entry in os.scandir(self._path):
                    if self._cancelled: return
                    fe = FileEntry(entry)"""
content = content.replace(old_normal, new_normal)

# Update _load_directory
old_load = """    def _load_directory(self) -> None:
        if self._loader and self._loader.isRunning():
            self._loader.terminate()
            self._loader.wait()"""
new_load = """    def _load_directory(self) -> None:
        if self._loader and self._loader.isRunning():
            self._loader.cancel()
            self._loader.wait()"""
content = content.replace(old_load, new_load)

with open("src/atbcmder/core/fs_model.py", "w") as f:
    f.write(content)
