from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QKeyEvent
from atbcmder.ui.main_window import MainWindow
import sys, time

app = QApplication(sys.argv)
mw = MainWindow()
mw.show()

def run_test():
    # Wait for model to load
    for _ in range(300):
        app.processEvents()
        if mw.left_panel.current_model().rowCount() > 0:
            break
        time.sleep(0.01)

    view = mw.left_panel.current_view()
    print("Initial row:", view.currentIndex().row())
    
    # Simulate pressing Down
    event = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_Down, Qt.KeyboardModifier.NoModifier)
    print("Simulating Down key...")
    app.sendEvent(view, event)
    
    print("Row after Down:", view.currentIndex().row())
    
    app.quit()

QTimer.singleShot(100, run_test)
app.exec()
