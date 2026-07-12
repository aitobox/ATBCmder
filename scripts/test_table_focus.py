from PySide6.QtWidgets import QApplication, QTableView
import sys
app = QApplication(sys.argv)
tv = QTableView()
tv.show()
tv.setFocus()
print(tv.hasFocus())
