import sys
from PySide6.QtWidgets import QApplication, QLineEdit
from PySide6.QtCore import QEvent, Qt, QObject

class MyFilter(QObject):
    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.KeyPress:
            print("Event type:", type(event))
            if hasattr(event, "key"):
                print("Has key:", event.key())
            else:
                print("No key method!")
            sys.exit(0)
        return super().eventFilter(obj, event)

app = QApplication([])
w = QLineEdit()
flt = MyFilter()
w.installEventFilter(flt)
w.show()
from PySide6.QtGui import QKeyEvent
ev = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Home, Qt.KeyboardModifier.NoModifier)
QApplication.sendEvent(w, ev)
