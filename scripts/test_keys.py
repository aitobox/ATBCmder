from PySide6.QtWidgets import QApplication
from atbcmder.core.hotkeys import HotkeyManager
import sys

app = QApplication(sys.argv)
hm = HotkeyManager()
print(hm.resolve_key("FilePanel", "Down"))
print(hm.resolve_key("FilePanel", "Up"))
