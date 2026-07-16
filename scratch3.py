import sys
from PySide6.QtWidgets import QApplication, QTableView, QStyledItemDelegate, QMainWindow
from PySide6.QtGui import QStandardItemModel, QStandardItem, QKeyEvent
from PySide6.QtCore import Qt, QEvent

class MyDelegate(QStyledItemDelegate):
    def eventFilter(self, editor, event):
        if event.type() == QEvent.Type.KeyPress:
            if event.key() in (Qt.Key.Key_Home, Qt.Key.Key_End):
                print(f"MyDelegate caught KeyPress: {event.key()}")
                return True
        return super().eventFilter(editor, event)

class MyView(QTableView):
    def keyPressEvent(self, event):
        print(f"View caught KeyPress: {event.key()}")
        super().keyPressEvent(event)

app = QApplication([])
w = QMainWindow()
tv = MyView()
m = QStandardItemModel(5, 5)
for r in range(5):
    for c in range(5):
        m.setItem(r, c, QStandardItem(f"Item {r}-{c}"))
tv.setModel(m)
tv.setItemDelegate(MyDelegate(tv))
w.setCentralWidget(tv)

w.show()
tv.edit(m.index(0, 0))

def test():
    editor = QApplication.focusWidget()
    print("Editor focus?", editor is not None)
    ev = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_End, Qt.KeyboardModifier.NoModifier)
    QApplication.sendEvent(editor, ev)
    sys.exit(0)

from PySide6.QtCore import QTimer
QTimer.singleShot(500, test)

app.exec()
