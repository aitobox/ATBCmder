import os
from PySide6.QtCore import Qt
from PySide6.QtGui import QKeyEvent
from atbcmder.ui.file_panel import FilePanel

def test_tab_navigation_shortcuts(qtbot):
    panel = FilePanel(os.path.expanduser("~"))
    qtbot.addWidget(panel)
    
    panel.add_tab(os.path.expanduser("~"))
    panel.add_tab(os.path.expanduser("~"))
    
    panel.tab_widget.setCurrentIndex(0)
    assert panel.tab_widget.currentIndex() == 0
    
    # Send Ctrl+Tab key press to cycle to index 1
    key_event = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_Tab, Qt.KeyboardModifier.ControlModifier)
    panel.keyPressEvent(key_event)
    assert panel.tab_widget.currentIndex() == 1
    
    # Send Ctrl+Shift+Tab to cycle back to index 0
    key_event = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_Tab, Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
    panel.keyPressEvent(key_event)
    assert panel.tab_widget.currentIndex() == 0

    # Explicitly wait for active loader threads to finish
    for tab in panel.tabs:
        if tab.model._loader:
            tab.model._loader.wait()
