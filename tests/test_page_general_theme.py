import pytest
from PySide6.QtWidgets import QApplication
from atbcmder.ui.options.page_general import GeneralPage
from atbcmder.core.theme_manager import ThemeManager

def test_general_page_theme_options(qtbot):
    page = GeneralPage()
    qtbot.addWidget(page)
    
    # Check combo box items
    items = [page.theme_combo.itemData(i) for i in range(page.theme_combo.count())]
    assert items == ["classic", "light", "dark", "stylish"]
    
    # Test theme change updates config via save_settings
    page.theme_combo.setCurrentIndex(3) # stylish
    page.save_settings()
    
    assert page._cfg.get("ui", "theme") == "stylish"
