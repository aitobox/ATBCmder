import sys
from PySide6.QtWidgets import QApplication, QComboBox, QMainWindow, QVBoxLayout, QWidget, QLabel
from PySide6.QtCore import Qt

class DriveComboBox(QComboBox):
    def showPopup(self) -> None:
        self.setCurrentIndex(-1)
        super().showPopup()

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.combo = DriveComboBox()
        self.combo.addItems(["A", "B", "C", "D"])
        self.combo.setItemData(0, "Path A")
        self.combo.setItemData(1, "Path B")
        self.combo.setItemData(2, "Path C")
        self.combo.setItemData(3, "Path D")
        
        self.label = QLabel("None")
        
        self.combo.currentIndexChanged.connect(self.on_changed)
        
        layout = QVBoxLayout()
        layout.addWidget(self.combo)
        layout.addWidget(self.label)
        
        w = QWidget()
        w.setLayout(layout)
        self.setCentralWidget(w)
        
    def on_changed(self, index):
        if index < 0: return
        data = self.combo.itemData(index)
        print(f"Changed to {index} -> {data}")
        self.label.setText(data)

if __name__ == "__main__":
    app = QApplication(sys.argv)
    w = MainWindow()
    w.show()
    # Simulate user interaction
    def sim():
        print("--- Simulating showPopup ---")
        w.combo.showPopup()
        print(f"Index after showPopup: {w.combo.currentIndex()}")
        print("--- Simulating user clicking item 1 (B) ---")
        # On macOS, native menu doesn't block python, but we can't click it easily.
        # Let's just set index to 1 to simulate Qt receiving the click
        w.combo.setCurrentIndex(1)
        print("--- Simulating showPopup ---")
        w.combo.showPopup()
        print("--- Simulating user clicking item 2 (C) ---")
        w.combo.setCurrentIndex(2)
        app.quit()
        
    from PySide6.QtCore import QTimer
    QTimer.singleShot(500, sim)
    sys.exit(app.exec())
