from PySide6.QtWidgets import QApplication
from atbcmder.ui.main_window import MainWindow
import sys

app = QApplication(sys.argv)
mw = MainWindow()
mw.show()
app.processEvents()

# Verify focus
w = app.focusWidget()
print("Focus widget:", w.__class__.__name__ if w else "None")
print("Active panel:", mw.active_panel == mw.left_panel)

view = mw.left_panel.current_view()
print("Current row:", view.currentIndex().row())

