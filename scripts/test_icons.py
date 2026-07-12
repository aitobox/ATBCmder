import time
import os
from PySide6.QtWidgets import QApplication, QFileIconProvider
from PySide6.QtCore import QFileInfo
import sys

app = QApplication(sys.argv)
provider = QFileIconProvider()
path = os.path.expanduser("~/Downloads")

for entry in os.scandir(path):
    print(f"Testing {entry.path}...")
    start = time.time()
    info = QFileInfo(entry.path)
    icon = provider.icon(info)
    end = time.time()
    print(f"  Done in {end - start:.3f}s")
