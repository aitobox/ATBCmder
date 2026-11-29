import pytest
from PySide6.QtWidgets import QApplication
from atbcmder.ui.options.page_general import GeneralPage
from atbcmder.core.theme_manager import ThemeManager

def test_general_page_theme_options(qtbot):
    page = GeneralPage()
    qtbot.addWidget(page)
    
    # Check combo box items
    items = [page.theme_combo.itemData(i) for i in range(page.theme_combo.count())]
    assert items == ["classic", "stylish"]
    appearances = [page.appearance_combo.itemData(i) for i in range(page.appearance_combo.count())]
    assert appearances == ["system", "light", "dark"]

    # Test theme change updates config via save_settings
    page.theme_combo.setCurrentIndex(1) # stylish
    page.save_settings()
    
    assert page._cfg.get("ui", "theme") == "stylish"
