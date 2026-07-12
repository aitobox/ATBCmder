import sys

with open("src/atbcmder/ui/main_window.py", "r") as f:
    content = f.read()

old_delete = """        if self._cfg.get("operations", "confirm_delete", default=True):
            res = QMessageBox.question(
                self, "Confirm Delete",
                f"Are you sure you want to delete {len(sources)} item(s)?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No
            )
            if res != QMessageBox.StandardButton.Yes:
                return"""

new_delete = """        if self._cfg.get("operations", "confirm_delete", default=True):
            msg = QMessageBox(self)
            msg.setWindowTitle("Confirm Delete")
            msg.setText(f"Are you sure you want to delete {len(sources)} item(s)?")
            msg.setIcon(QMessageBox.Icon.Question)
            msg.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
            msg.setDefaultButton(QMessageBox.StandardButton.No)
            for btn in msg.buttons():
                btn.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            if msg.exec() != QMessageBox.StandardButton.Yes:
                return"""

content = content.replace(old_delete, new_delete)

old_rename = """        res = QMessageBox.question(
            self, "Clear List",
            "Are you sure you want to clear the multi-rename list?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )"""

new_rename = """        msg = QMessageBox(self)
        msg.setWindowTitle("Clear List")
        msg.setText("Are you sure you want to clear the multi-rename list?")
        msg.setIcon(QMessageBox.Icon.Question)
        msg.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        msg.setDefaultButton(QMessageBox.StandardButton.No)
        for btn in msg.buttons():
            btn.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        res = msg.exec()"""

content = content.replace(old_rename, new_rename)

with open("src/atbcmder/ui/main_window.py", "w") as f:
    f.write(content)
