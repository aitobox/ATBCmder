from PySide6.QtWidgets import QApplication
from atbcmder.ui.main_window import MainWindow
import sys

app = QApplication(sys.argv)
mw = MainWindow()
mw.show()
app.processEvents()

view = mw.left_panel.current_view()
view.setFocus()
app.processEvents()

print("Before:", mw.left_panel.current_model()._selected)
mw.execute_command("cm_SelectOrDeselectFile", None)
print("After:", mw.left_panel.current_model()._selected)
