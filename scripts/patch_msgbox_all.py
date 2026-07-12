import sys

def replace_question(filepath):
    with open(filepath, "r") as f:
        content = f.read()

    # We will just write a regex or string replace if needed, but for now they are fine, I'll just use simple replace for the remaining ones.
    
    # In main_window.py:
    old_quit = """        res = QMessageBox.question(
            self, "Confirm Exit",
            "Are you sure you want to exit?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )"""

    new_quit = """        msg = QMessageBox(self)
        msg.setWindowTitle("Confirm Exit")
        msg.setText("Are you sure you want to exit?")
        msg.setIcon(QMessageBox.Icon.Question)
        msg.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        msg.setDefaultButton(QMessageBox.StandardButton.No)
        for btn in msg.buttons():
            btn.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        res = msg.exec()"""

    if "Confirm Exit" in content:
        content = content.replace(old_quit, new_quit)

    with open(filepath, "w") as f:
        f.write(content)

replace_question("src/atbcmder/ui/main_window.py")

def replace_sync(filepath):
    with open(filepath, "r") as f:
        content = f.read()

    old_sync = """        res = QMessageBox.question(
            self, "Confirm Sync",
            "This will delete files on the right that do not exist on the left.\\nAre you sure?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )"""

    new_sync = """        msg = QMessageBox(self)
        msg.setWindowTitle("Confirm Sync")
        msg.setText("This will delete files on the right that do not exist on the left.\\nAre you sure?")
        msg.setIcon(QMessageBox.Icon.Question)
        msg.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        msg.setDefaultButton(QMessageBox.StandardButton.No)
        for btn in msg.buttons():
            btn.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        res = msg.exec()"""

    if "Confirm Sync" in content:
        content = content.replace(old_sync, new_sync)

    with open(filepath, "w") as f:
        f.write(content)

replace_sync("src/atbcmder/ui/sync_dirs_dlg.py")

