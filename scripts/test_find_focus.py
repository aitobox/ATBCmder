from PySide6.QtWidgets import QApplication
from atbcmder.ui.main_window import MainWindow
import sys

app = QApplication(sys.argv)
mw = MainWindow()
mw.show()
mw.left_panel.setFocus()
app.processEvents()
w = app.focusWidget()
print("Focus widget class:", w.__class__.__name__ if w else "None")
