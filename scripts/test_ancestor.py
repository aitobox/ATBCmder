import sys
from PySide6.QtWidgets import QApplication, QWidget, QTableView, QTabWidget, QVBoxLayout
app = QApplication(sys.argv)
class FilePanel(QWidget): pass
class FilePanelTab(QWidget): pass

p = FilePanel()
t = QTabWidget(p)
tab = FilePanelTab(t)
tv = QTableView(tab)

print("Is ancestor:", p.isAncestorOf(tv))
