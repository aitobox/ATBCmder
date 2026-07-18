import pytest
from PySide6.QtWidgets import QApplication
from atbcmder.ui.options.page_general import GeneralPage
from atbcmder.core.theme_manager import ThemeManager

def test_general_page_theme_options(qtbot):
    page = GeneralPage()
    qtbot.addWidget(page)
    
    # Check combo box items
    items = [page.theme_combo.itemText(i) for i in range(page.theme_combo.count())]
    # We can't strictly assert translated strings easily without context, but we can check count
    assert page.theme_combo.count() == 3
    
    # Test save_settings triggers theme manager (mock it)
    page.theme_combo.setCurrentIndex(1) # Light
    page.save_settings()
    
    assert page._cfg.get("ui", "theme") == "light"
