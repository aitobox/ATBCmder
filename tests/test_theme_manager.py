import pytest
from PySide6.QtWidgets import QApplication
from atbcmder.core.theme_manager import ThemeManager

def test_theme_manager_classic(qapp: QApplication) -> None:
    # Set a dummy style first
    qapp.setStyle("Windows")
    qapp.setStyleSheet("QWidget { background: red; }")
    
    manager = ThemeManager.instance()
    manager.apply("classic")
    
    # Classic should restore Fusion and clear stylesheet
    assert qapp.style().objectName() == "fusion"
    assert qapp.styleSheet() == ""
