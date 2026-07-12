from PySide6.QtWidgets import QApplication
from atbcmder.ui.main_window import MainWindow
import sys, time

app = QApplication(sys.argv)
mw = MainWindow()
mw.show()

# Wait for model to load
for _ in range(50):
    app.processEvents()
    time.sleep(0.01)

view = mw.left_panel.current_view()
print("Current row:", view.currentIndex().row())
