from PySide6.QtWidgets import QWidget, QLineEdit, QHBoxLayout, QLabel
from PySide6.QtCore import Qt, Signal, QTimer, QEvent

class QuickSearchOverlay(QWidget):
    navigate_match = Signal(int) # 1 for forward, -1 for backward
    accept_match = Signal()
    cancel_search = Signal()
    search_text_changed = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowFlags(Qt.WindowType.Widget)
        
        self.layout = QHBoxLayout(self)
        self.layout.setContentsMargins(4, 4, 4, 4)
        self.label = QLabel("Search:")
        self.edit = QLineEdit()
        self.layout.addWidget(self.label)
        self.layout.addWidget(self.edit)
        
        self.edit.textChanged.connect(self._on_text_changed)
        self.edit.installEventFilter(self)
        
        self.timer = QTimer(self)
        self.timer.setInterval(1500)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.cancel_search.emit)
        
        self.implicit_mode = False
        
    def _on_text_changed(self, text: str):
        if self.implicit_mode:
            self.timer.start()
        self.search_text_changed.emit(text)
        
    def show_mode(self, implicit: bool):
        self.implicit_mode = implicit
        if implicit:
            self.hide() # Hidden UI
            self.timer.start()
        else:
            self.show()
            self.edit.setFocus()
            
    def eventFilter(self, obj, event):
        if obj == self.edit:
            if event.type() == QEvent.Type.KeyPress:
                if event.key() == Qt.Key.Key_Up:
                    self.navigate_match.emit(-1)
                    return True
                elif event.key() == Qt.Key.Key_Down:
                    self.navigate_match.emit(1)
                    return True
                elif event.key() in (Qt.Key.Key_Enter, Qt.Key.Key_Return):
                    self.accept_match.emit()
                    return True
                elif event.key() == Qt.Key.Key_Escape:
                    self.cancel_search.emit()
                    return True
            elif event.type() == QEvent.Type.FocusOut:
                self.cancel_search.emit()
        return super().eventFilter(obj, event)
