import sys

with open("src/atbcmder/core/fs_model.py", "r") as f:
    content = f.read()

old_calc = """    def calculate_dir_size(self, row: int) -> None:
        if 0 <= row < len(self._entries):
            entry = self._entries[row]
            if entry.is_dir and entry.name != "..":
                from .file_ops import calc_dir_size
                size = calc_dir_size(entry.path)
                entry.size = size
                self._emit_row_changed(row)"""

new_calc = """    def calculate_dir_size(self, row: int) -> None:
        print(f"calculate_dir_size CALLED for row {row}")
        if 0 <= row < len(self._entries):
            entry = self._entries[row]
            print(f"  entry name: {entry.name}, is_dir: {entry.is_dir}")
            if entry.is_dir and entry.name != "..":
                from .file_ops import calc_dir_size
                size = calc_dir_size(entry.path)
                print(f"  calculated size: {size}")
                entry.size = size
                self._emit_row_changed(row)"""

content = content.replace(old_calc, new_calc)

with open("src/atbcmder/core/fs_model.py", "w") as f:
    f.write(content)
