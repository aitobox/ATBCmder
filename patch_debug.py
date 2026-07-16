import sys
import logging

def patch_file_panel():
    with open('src/atbcmder/ui/file_panel.py', 'r') as f:
        content = f.read()
    
    if 'print(f"DEBUG: _on_drive_combo_changed({index})' not in content:
        content = content.replace(
            '    def _on_drive_combo_changed(self, index: int) -> None:\n        if index < 0:\n            return\n        path = self.drive_combo.itemData(index)\n',
            '    def _on_drive_combo_changed(self, index: int) -> None:\n        print(f"DEBUG: _on_drive_combo_changed({index})", flush=True)\n        if index < 0:\n            return\n        path = self.drive_combo.itemData(index)\n        print(f"DEBUG: path resolved to {path}", flush=True)\n'
        )
        with open('src/atbcmder/ui/file_panel.py', 'w') as f:
            f.write(content)

patch_file_panel()
