import sys
from PySide6.QtWidgets import QApplication, QWidget, QLineEdit, QVBoxLayout
from PySide6.QtCore import QEvent, Qt

class MyWidget(QWidget):
    def focusInEvent(self, event):
        print("MyWidget received focusInEvent!")
        super().focusInEvent(event)

app = QApplication(sys.argv)
w = MyWidget()
l = QVBoxLayout(w)
edit = QLineEdit(w)
l.addWidget(edit)
w.setFocusProxy(edit)

w.show()
w.setFocus()
app.processEvents()

if edit.hasFocus():
    print("LineEdit has focus!")
