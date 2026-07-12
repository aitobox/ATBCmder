import sys
from PySide6.QtWidgets import QApplication, QTableView
from PySide6.QtCore import Qt, QAbstractTableModel
from PySide6.QtWidgets import QAbstractItemView

class Model(QAbstractTableModel):
    def rowCount(self, p): return 5
    def columnCount(self, p): return 2
    def data(self, index, role): 
        if role == Qt.ItemDataRole.DisplayRole:
            return f"R{index.row()} C{index.column()}"
        return None

app = QApplication(sys.argv)
tv = QTableView()
tv.setModel(Model())
tv.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
tv.show()
tv.setFocus()
tv.setCurrentIndex(tv.model().index(2, 0))

import time
time.sleep(1) # just to see it if it's visual, but we can't see it
print("Current row:", tv.currentIndex().row())
