from PySide6.QtWidgets import QApplication
from atbcmder.ui.main_window import MainWindow
from PySide6.QtGui import QKeyEvent
from PySide6.QtCore import Qt, QEvent
import sys

app = QApplication(sys.argv)
mw = MainWindow()
mw.show()
app.processEvents()

view = mw.left_panel.current_view()
view.setFocus()
app.processEvents()

# Override CommandRegistry execute to see what is happening
original_execute = mw.command_registry.execute
def my_execute(cmd, event=None):
    print("Calling execute with:", cmd, event)
    res = original_execute(cmd, event)
    print("Result:", res)
    return res
mw.command_registry.execute = my_execute

event = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Space, Qt.KeyboardModifier.NoModifier)
app.sendEvent(view, event)
app.processEvents()
print("Selected:", mw.left_panel.current_model()._selected)
