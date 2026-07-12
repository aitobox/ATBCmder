import sys

with open("src/atbcmder/ui/file_panel.py", "r") as f:
    content = f.read()

content = content.replace(
    'def select_or_deselect_current(self, calculate_size: bool = True) -> None:\n        row = self.currentIndex().row()',
    'def select_or_deselect_current(self, calculate_size: bool = True) -> None:\n        row = self.currentIndex().row()\n        print("select_or_deselect_current row:", row)'
)

with open("src/atbcmder/ui/file_panel.py", "w") as f:
    f.write(content)
