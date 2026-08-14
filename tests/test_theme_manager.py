import sys
import pytest
from unittest.mock import patch, MagicMock
from PySide6.QtWidgets import QApplication
from atbcmder.core.theme_manager import ThemeManager

def test_theme_manager_classic(qapp: QApplication) -> None:
    # Set a dummy style first
    qapp.setStyle("Windows")
    qapp.setStyleSheet("QWidget { background: red; }")
    
    manager = ThemeManager.instance()
    manager.apply("classic")
    
    # Classic should set Fusion style and left tab alignment stylesheet
    assert qapp.styleSheet() == "QTabWidget::tab-bar { alignment: left; }"


def test_theme_manager_qdarktheme_success(qapp: QApplication) -> None:
    manager = ThemeManager.instance()
    
    # Mock qdarktheme
    mock_qdarktheme = MagicMock()
    with patch.dict("sys.modules", {"qdarktheme": mock_qdarktheme}):
        manager.apply("dark")
        mock_qdarktheme.setup_theme.assert_called_once_with("dark", additional_qss="QTabWidget::tab-bar { alignment: left; }")
        
        manager.apply("light")
        mock_qdarktheme.setup_theme.assert_called_with("light", additional_qss="QTabWidget::tab-bar { alignment: left; }")


def test_theme_manager_qdarktheme_import_error(qapp: QApplication) -> None:
    qapp.setStyle("Windows")
    qapp.setStyleSheet("QWidget { background: red; }")
    manager = ThemeManager.instance()
    
    # Force ImportError by setting module to None in sys.modules
    with patch.dict("sys.modules", {"qdarktheme": None}):
        manager.apply("dark")
        
    # Should fallback to classic
    assert qapp.styleSheet() == "QTabWidget::tab-bar { alignment: left; }"


def test_theme_manager_unknown_theme(qapp: QApplication) -> None:
    qapp.setStyle("Windows")
    qapp.setStyleSheet("QWidget { background: red; }")
    manager = ThemeManager.instance()
    
    manager.apply("unknown_theme")
    
    # Should fallback to classic
    assert qapp.styleSheet() == "QTabWidget::tab-bar { alignment: left; }"


def test_theme_manager_stylish(qapp: QApplication) -> None:
    manager = ThemeManager.instance()
    signal_received = []
    manager.theme_changed.connect(lambda t: signal_received.append(t))
    
    manager.apply("stylish")
    
    assert manager.get_theme() == "stylish"
    assert "QMenu {" in qapp.styleSheet()
    assert "QLineEdit {" in qapp.styleSheet()
    assert signal_received == ["stylish"]
