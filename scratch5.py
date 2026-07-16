import sys
from PySide6.QtWidgets import QApplication, QTableView, QStyledItemDelegate, QMainWindow, QLineEdit
from PySide6.QtGui import QStandardItemModel, QStandardItem, QKeyEvent
from PySide6.QtCore import Qt, QEvent

class MyDelegate(QStyledItemDelegate):
    def updateEditorGeometry(self, editor, option, index):
        super().updateEditorGeometry(editor, option, index)
        # Re-install event filter so it sits above the view's event filter
        editor.installEventFilter(self)
        print("Installed event filter in updateEditorGeometry")

    def eventFilter(self, editor, event):
        if event.type() == QEvent.Type.KeyPress:
            if event.key() in (Qt.Key.Key_Home, Qt.Key.Key_End):
                print(f"MyDelegate caught KeyPress: {event.key()}")
                # Manually pass it to editor
                # editor.keyPressEvent(event)
                return True
        return super().eventFilter(editor, event)

class MyView(QTableView):
    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.KeyPress:
            if event.key() in (Qt.Key.Key_Home, Qt.Key.Key_End):
                print(f"View caught KeyPress: {event.key()}! This means delegate failed to block it.")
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
    editor = tv.indexWidget(m.index(0, 0))
    if editor is None:
        # In newer Qt, indexWidget is not used for editor, let's find it via focusWidget
        editor = QApplication.focusWidget()
    print("Editor focus?", editor is not None)
    if isinstance(editor, QLineEdit):
        ev = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_End, Qt.KeyboardModifier.NoModifier)
        QApplication.sendEvent(editor, ev)
        print("Editor text after End:", editor.cursorPosition())

from PySide6.QtCore import QTimer
QTimer.singleShot(100, test)
QTimer.singleShot(200, app.quit)

app.exec()
