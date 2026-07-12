with open("src/atbcmder/ui/file_panel.py", "r") as f:
    content = f.read()

old_code = """        if event.key() in (Qt.Key.Key_Down, Qt.Key.Key_Up) and not event.modifiers():
            if self.model().rowCount() > 0:
                if row < 0:
                    next_row = 0
                elif event.key() == Qt.Key.Key_Down:
                    next_row = min(row + 1, self.model().rowCount() - 1)
                else:
                    next_row = max(row - 1, 0)
                self.setCurrentIndex(self.model().index(next_row, 0))
            event.accept()
            return"""

new_code = """        if event.key() in (Qt.Key.Key_Down, Qt.Key.Key_Up) and not event.modifiers():
            print(f"DEBUG: Arrow key pressed! row={row}, rowCount={self.model().rowCount()}")
            if self.model().rowCount() > 0:
                if row < 0:
                    next_row = 0
                elif event.key() == Qt.Key.Key_Down:
                    next_row = min(row + 1, self.model().rowCount() - 1)
                else:
                    next_row = max(row - 1, 0)
                print(f"DEBUG: Setting current index to {next_row}")
                self.setCurrentIndex(self.model().index(next_row, 0))
                print(f"DEBUG: New index after set: {self.currentIndex().row()}")
            event.accept()
            return"""

content = content.replace(old_code, new_code)
with open("src/atbcmder/ui/file_panel.py", "w") as f:
    f.write(content)
