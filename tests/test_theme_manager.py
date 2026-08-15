import sys
import pytest
from unittest.mock import patch, MagicMock
from PySide6.QtWidgets import QApplication
from atbcmder.core.theme_manager import ThemeManager, CLASSIC_QSS, STYLISH_QSS, DARK_EXTRA_QSS, LIGHT_EXTRA_QSS


def test_theme_manager_classic(qapp: QApplication) -> None:
    # Set a dummy style first
    qapp.setStyle("Windows")
    qapp.setStyleSheet("QWidget { background: red; }")
    
    manager = ThemeManager.instance()
    manager.apply("classic")
    
    # Classic should set Fusion style and left tab alignment stylesheet with dividers
    assert qapp.styleSheet() == CLASSIC_QSS


def test_theme_manager_qdarktheme_success(qapp: QApplication) -> None:
    manager = ThemeManager.instance()
    
    # Mock qdarktheme
    mock_qdarktheme = MagicMock()
    with patch.dict("sys.modules", {"qdarktheme": mock_qdarktheme}):
        manager.apply("dark")
        mock_qdarktheme.setup_theme.assert_called_with("dark", additional_qss=DARK_EXTRA_QSS)
        
        manager.apply("light")
        mock_qdarktheme.setup_theme.assert_called_with("light", additional_qss=LIGHT_EXTRA_QSS)


def test_theme_manager_qdarktheme_import_error(qapp: QApplication) -> None:
    qapp.setStyle("Windows")
    qapp.setStyleSheet("QWidget { background: red; }")
    manager = ThemeManager.instance()
    
    # Force ImportError by setting module to None in sys.modules
    with patch.dict("sys.modules", {"qdarktheme": None}):
        manager.apply("dark")
        
    # Should fallback to stylish
    assert qapp.styleSheet() == STYLISH_QSS


def test_theme_manager_unknown_theme(qapp: QApplication) -> None:
    qapp.setStyle("Windows")
    qapp.setStyleSheet("QWidget { background: red; }")
    manager = ThemeManager.instance()
    
    manager.apply("unknown_theme")
    
    # Should fallback to stylish
    assert qapp.styleSheet() == STYLISH_QSS


def test_theme_manager_stylish(qapp: QApplication) -> None:
    manager = ThemeManager.instance()
    signal_received = []
    manager.theme_changed.connect(lambda t: signal_received.append(t))
    
    manager.apply("stylish")
    
    assert manager.get_theme() == "stylish"
    assert "QMenu {" in qapp.styleSheet()
    assert "QLineEdit" in qapp.styleSheet()
    assert "QToolTip {" in qapp.styleSheet()
    assert "QSlider::sub-page:horizontal" in qapp.styleSheet()
    assert "QPushButton:default" in qapp.styleSheet()
    assert "#007AFF" in qapp.styleSheet()
    assert "combobox-popup: 0;" in qapp.styleSheet()
    assert len(signal_received) == 1
    assert signal_received[0] == "stylish"


def test_theme_manager_combobox_popup_style(qtbot, qapp: QApplication) -> None:
    from PySide6.QtWidgets import QComboBox
    from PySide6.QtGui import QColor
    
    manager = ThemeManager.instance()
    manager.apply("stylish")
    
    cb = QComboBox()
    cb.addItems(["Item 1", "Item 2", "Item 3"])
    cb.setCurrentIndex(2)
    qtbot.addWidget(cb)
    cb.show()
    cb.showPopup()
    
    view = cb.view()
    container = view.parentWidget()
    img = container.grab().toImage()
    
    # Verify no black pixels in popup background or selection
    black_pixels = 0
    for y in range(5, img.height() - 5, 5):
        c = QColor(img.pixel(img.width() // 2, y))
        if c.name() in ("#000000", "#060b10"):
            black_pixels += 1
            
    assert black_pixels == 0
    cb.hidePopup()

