import sys
from PySide6.QtWidgets import QApplication, QComboBox, QMainWindow, QPushButton, QVBoxLayout, QWidget
from PySide6.QtCore import Qt

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.combo = QComboBox()
        self.combo.addItems(["A", "B", "C", "D"])
        
        self.btn = QPushButton("Show Popup")
        self.btn.clicked.connect(self.show_popup)
        
        layout = QVBoxLayout()
        layout.addWidget(self.combo)
        layout.addWidget(self.btn)
        
        w = QWidget()
        w.setLayout(layout)
        self.setCentralWidget(w)
        
    def show_popup(self):
        print("Before showPopup")
        self.combo.showPopup()
        print("After showPopup")

if __name__ == "__main__":
    app = QApplication(sys.argv)
    w = MainWindow()
    w.show()
    # We can't easily click it via script in a loop, but we can use QTimer to trigger it once
    from PySide6.QtCore import QTimer
    def do_test():
        w.btn.click()
        QTimer.singleShot(1000, app.quit)
    QTimer.singleShot(500, do_test)
    sys.exit(app.exec())
