import pytest
from PySide6.QtWidgets import QApplication
from atbcmder.ui.storage_meter import MacStorageMeter
from atbcmder.core.theme_manager import ThemeManager


def test_mac_storage_meter(qtbot):
    meter = MacStorageMeter()
    qtbot.addWidget(meter)
    
    meter.set_usage(used_bytes=100 * 1024**3, total_bytes=500 * 1024**3)
    assert "GB" in meter.text()
    assert meter.percentage() == 20

    # Verify theme switching
    for theme in ["classic", "stylish", "dark", "light"]:
        ThemeManager.instance().apply(theme)
        assert meter.text() != ""
    
    ThemeManager.instance().apply("classic")
