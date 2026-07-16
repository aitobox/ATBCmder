import sys
from PySide6.QtWidgets import QApplication, QTableView, QStyledItemDelegate, QMainWindow, QLineEdit
from PySide6.QtGui import QStandardItemModel, QStandardItem, QKeyEvent
from PySide6.QtCore import Qt, QEvent

class MyDelegate(QStyledItemDelegate):
    def updateEditorGeometry(self, editor, option, index):
        super().updateEditorGeometry(editor, option, index)
        # REMOVE THEN ADD!
        editor.removeEventFilter(self)
        editor.installEventFilter(self)

    def eventFilter(self, editor, event):
        if event.type() == QEvent.Type.KeyPress:
            if event.key() in (Qt.Key.Key_Home, Qt.Key.Key_End):
                if isinstance(editor, QLineEdit):
                    mark = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
                    if event.key() == Qt.Key.Key_Home:
                        editor.home(mark)
                    else:
                        editor.end(mark)
                print(f"Cursor after: {editor.cursorPosition()}")
                return True
        return super().eventFilter(editor, event)

class MyView(QTableView):
    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.KeyPress:
            if event.key() in (Qt.Key.Key_Home, Qt.Key.Key_End):
                print(f"View caught KeyPress: {event.key()}! Delegate failed.")
        return super().eventFilter(obj, event)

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
    if isinstance(editor, QLineEdit):
        editor.setCursorPosition(1)
        print(f"Initial text: '{editor.text()}', length: {len(editor.text())}")
        ev = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_End, Qt.KeyboardModifier.NoModifier)
        QApplication.sendEvent(editor, ev)

        ev2 = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Home, Qt.KeyboardModifier.NoModifier)
        QApplication.sendEvent(editor, ev2)

from PySide6.QtCore import QTimer
QTimer.singleShot(100, test)
QTimer.singleShot(200, app.quit)

app.exec()
