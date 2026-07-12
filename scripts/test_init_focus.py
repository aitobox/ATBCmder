from PySide6.QtWidgets import QApplication
from atbcmder.ui.main_window import MainWindow
import sys

app = QApplication(sys.argv)
mw = MainWindow()
mw.show()
mw.left_panel.setFocus()

app.processEvents()
print("Left panel view has focus:", mw.left_panel.current_view().hasFocus())
print("Active panel is:", mw.active_panel == mw.left_panel)
