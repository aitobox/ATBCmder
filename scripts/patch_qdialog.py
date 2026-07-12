import sys

with open("src/atbcmder/ui/main_window.py", "r") as f:
    content = f.read()

# Add QDialog to PySide6.QtWidgets import
if "QDialog," not in content and "QDialog\n" not in content and "QDialog " not in content:
    content = content.replace("QMessageBox,", "QMessageBox, QDialog,")

with open("src/atbcmder/ui/main_window.py", "w") as f:
    f.write(content)
