import sys

with open("src/atbcmder/ui/file_panel.py", "r") as f:
    content = f.read()

content = content.replace(
    '    def _select_first_row(self):\n        if self.model.rowCount() > 0 and self.view.currentIndex().row() < 0:',
    '    def _select_first_row(self):\n        print("_select_first_row called! rowCount:", self.model.rowCount())\n        if self.model.rowCount() > 0 and self.view.currentIndex().row() < 0:'
)

with open("src/atbcmder/ui/file_panel.py", "w") as f:
    f.write(content)
