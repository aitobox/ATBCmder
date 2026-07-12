import sys

with open("src/atbcmder/ui/main_window.py", "r") as f:
    content = f.read()

content = content.replace(
    'def cmd_SelectOrDeselectFile(self, event=None) -> None:\n        if self.active_panel:',
    'def cmd_SelectOrDeselectFile(self, event=None) -> None:\n        print("cmd_SelectOrDeselectFile CALLED! active_panel:", self.active_panel)\n        if self.active_panel:'
)

with open("src/atbcmder/ui/main_window.py", "w") as f:
    f.write(content)
