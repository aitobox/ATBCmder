import sys
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QKeyEvent
from PySide6.QtCore import Qt, QEvent
from atbcmder.ui.main_window import MainWindow

app = QApplication(sys.argv)
win = MainWindow()

event = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Space, Qt.KeyboardModifier.NoModifier)
try:
    win.execute_command("cm_SelectOrDeselectFile", event)
    print("cm_SelectOrDeselectFile executed successfully")
except Exception as e:
    import traceback
    traceback.print_exc()

try:
    event_tab = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Tab, Qt.KeyboardModifier.NoModifier)
    win.execute_command("cm_SwitchPanel", event_tab)
    print("cm_SwitchPanel executed successfully")
except Exception as e:
    import traceback
    traceback.print_exc()
