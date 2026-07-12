from PySide6.QtWidgets import QApplication
from atbcmder.ui.main_window import MainWindow
from PySide6.QtGui import QKeyEvent
from PySide6.QtCore import Qt, QEvent
from atbcmder.core.hotkeys import HotkeyManager
import sys

app = QApplication(sys.argv)
mw = MainWindow()
mw.show()
app.processEvents()

view = mw.left_panel.current_view()
view.setFocus()
# explicitly set a row so it's not -1
view.setCurrentIndex(view.model().index(0, 0))
app.processEvents()

print("Current row:", view.currentIndex().row())
event = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Space, Qt.KeyboardModifier.NoModifier)
cmd = HotkeyManager().resolve_key("FilePanel", event)
print("Resolved cmd:", cmd)
app.sendEvent(view, event)
app.processEvents()
print("Selected rows:", mw.left_panel.current_model()._selected)
