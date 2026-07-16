import sys
from PySide6.QtCore import Qt, QEvent, QObject
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication

class Filter(QObject):
    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.Type.KeyPress:
            print("Is KeyPress")
            method = getattr(ev, "key", None)
            print("method:", method)
            if method:
                print("key:", method())
        return False

app = QApplication([])
obj = QObject()
obj.installEventFilter(Filter())

ev = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Home, Qt.KeyboardModifier.NoModifier)
QApplication.sendEvent(obj, ev)
