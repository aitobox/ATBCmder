import sys
from PySide6.QtWidgets import QApplication, QComboBox, QMainWindow, QVBoxLayout, QWidget, QLabel
from PySide6.QtCore import Qt

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.combo = QComboBox()
        self.combo.addItems(["A", "B", "C", "D"])
        
        self.combo.currentIndexChanged.connect(lambda i: print(f"currentIndexChanged: {i}"))
        self.combo.activated.connect(lambda i: print(f"activated: {i}"))
        self.combo.highlighted.connect(lambda i: print(f"highlighted: {i}"))
        
        layout = QVBoxLayout()
        layout.addWidget(self.combo)
        
        w = QWidget()
        w.setLayout(layout)
        self.setCentralWidget(w)

if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    w = MainWindow()
    w.show()
    
    # Simulate keyboard: Down arrow
    from PySide6.QtTest import QTest
    def sim():
        print("--- Open popup ---")
        w.combo.showPopup()
        print("--- Press Down ---")
        QTest.keyClick(w.combo.view(), Qt.Key_Down)
        print("--- Press Enter ---")
        QTest.keyClick(w.combo.view(), Qt.Key_Enter)
        app.quit()
        
    from PySide6.QtCore import QTimer
    QTimer.singleShot(500, sim)
    sys.exit(app.exec())
