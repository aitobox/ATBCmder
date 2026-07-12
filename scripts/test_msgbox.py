import sys
from PySide6.QtWidgets import QApplication, QMessageBox
from PySide6.QtCore import Qt

app = QApplication(sys.argv)

msg_box = QMessageBox()
msg_box.setWindowTitle("Test")
msg_box.setText("Can you tab?")
msg_box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
msg_box.setDefaultButton(QMessageBox.StandardButton.No)

for btn in msg_box.buttons():
    btn.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

res = msg_box.exec()
print("Result:", res)
