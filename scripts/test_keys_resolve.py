import sys
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QKeyEvent
from PySide6.QtCore import Qt, QEvent
from atbcmder.core.config import Config
from atbcmder.core.hotkeys import HotkeyManager

app = QApplication(sys.argv)
hm = HotkeyManager()

keys_to_test = [
    (Qt.Key.Key_Space, "Space"),
    (Qt.Key.Key_Tab, "Tab"),
    (Qt.Key.Key_Return, "Return"),
    (Qt.Key.Key_Enter, "Enter"),
    (Qt.Key.Key_Up, "Up"),
    (Qt.Key.Key_Down, "Down"),
]

print("Bindings in FilePanel context:")
print(hm._bindings.get("FilePanel", {}))

for key, name in keys_to_test:
    event = QKeyEvent(QEvent.Type.KeyPress, key, Qt.KeyboardModifier.NoModifier)
    cmd = hm.resolve_key("FilePanel", event)
    print(f"Key {name} -> resolved to command: {cmd}")
