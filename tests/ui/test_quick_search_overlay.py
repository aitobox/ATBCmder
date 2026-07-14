import pytest
from PySide6.QtCore import Qt, QEvent
from PySide6.QtGui import QKeyEvent
from atbcmder.ui.quick_search_overlay import QuickSearchOverlay

def test_quick_search_overlay_signals(qtbot):
    overlay = QuickSearchOverlay()
    qtbot.addWidget(overlay)
    
    # Test text changed
    with qtbot.waitSignal(overlay.search_text_changed) as blocker:
        overlay.edit.setText("foo")
    assert blocker.args == ["foo"]
    
    # Test implicit mode
    overlay.show_mode(True)
    assert overlay.implicit_mode is True
    assert overlay.isHidden()
    assert overlay.timer.isActive()
    
    # Test explicit mode
    overlay.show_mode(False)
    assert overlay.implicit_mode is False
    assert not overlay.isHidden()
    
    # Test keyboard navigation signals via eventFilter
    with qtbot.waitSignal(overlay.navigate_match) as blocker:
        qtbot.keyPress(overlay.edit, Qt.Key.Key_Down)
    assert blocker.args == [1]
    
    with qtbot.waitSignal(overlay.navigate_match) as blocker:
        qtbot.keyPress(overlay.edit, Qt.Key.Key_Up)
    assert blocker.args == [-1]
    
    with qtbot.waitSignal(overlay.accept_match):
        qtbot.keyPress(overlay.edit, Qt.Key.Key_Enter)
        
    with qtbot.waitSignal(overlay.cancel_search):
        qtbot.keyPress(overlay.edit, Qt.Key.Key_Escape)

def test_quick_search_focus_out(qtbot):
    overlay = QuickSearchOverlay()
    qtbot.addWidget(overlay)
    
    with qtbot.waitSignal(overlay.cancel_search):
        from PySide6.QtGui import QFocusEvent
        from PySide6.QtCore import QCoreApplication
        event = QFocusEvent(QEvent.Type.FocusOut)
        QCoreApplication.sendEvent(overlay.edit, event)
