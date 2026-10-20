import pytest
from PySide6.QtWidgets import QApplication
from atbcmder.ui.storage_meter import MacStorageMeter
from atbcmder.core.theme_manager import ThemeManager
from atbcmder.core.file_ops import get_disk_usage


def test_mac_storage_meter(qtbot):
    meter = MacStorageMeter()
    qtbot.addWidget(meter)
    
    # GB formatting
    meter.set_usage(used_bytes=100 * 1024**3, total_bytes=500 * 1024**3)
    assert "GB" in meter.text()
    assert meter.percentage() == 20

    # TB formatting (e.g. 4.7 TB NAS / SMB share)
    meter.set_usage(used_bytes=int(3.3 * 1024**4), total_bytes=int(4.7 * 1024**4))
    assert "TB" in meter.text()
    assert meter.percentage() == 70

    # Unlimited cloud quota (total = 0, used > 0)
    meter.set_usage(used_bytes=5 * 1000**3, total_bytes=0)
    assert "5.0 GB used" in meter.text()
    assert meter.percentage() == 0

    # Zero quota (total = 0, used = 0)
    meter.set_usage(used_bytes=0, total_bytes=0)
    from atbcmder.core.i18n import tr
    assert meter.text() == tr("Capacity unavailable")
    assert meter.percentage() == 0

    # Verify theme switching
    for theme in ["classic", "stylish", "dark", "light"]:
        ThemeManager.instance().apply(theme)
        assert meter.text() != ""
    
    ThemeManager.instance().apply("classic")


def test_get_disk_usage_64bit():
    total, used, free = get_disk_usage("/")
    assert total > 0
    assert free >= 0
    assert used >= 0
    assert free <= total
