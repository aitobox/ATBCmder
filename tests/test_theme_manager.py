import sys
import pytest
from unittest.mock import patch, MagicMock
from PySide6.QtWidgets import QApplication
from atbcmder.core.theme_manager import (
    ThemeManager, CLASSIC_QSS, STYLISH_QSS, STYLISH_LIGHT_QSS, STYLISH_DARK_QSS,
    DARK_EXTRA_QSS, LIGHT_EXTRA_QSS, create_dark_palette,
)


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
        
    # Should fallback to stylish (adapting to system mode)
    expected = STYLISH_DARK_QSS if manager.is_system_dark() else STYLISH_LIGHT_QSS
    assert qapp.styleSheet() == expected


def test_theme_manager_unknown_theme(qapp: QApplication) -> None:
    qapp.setStyle("Windows")
    qapp.setStyleSheet("QWidget { background: red; }")
    manager = ThemeManager.instance()
    
    manager.apply("unknown_theme")
    
    # Should fallback to stylish (adapting to system mode)
    expected = STYLISH_DARK_QSS if manager.is_system_dark() else STYLISH_LIGHT_QSS
    assert qapp.styleSheet() == expected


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
    accent_color = "#0A84FF" if manager.is_system_dark() else "#007AFF"
    assert accent_color in qapp.styleSheet()
    assert "combobox-popup: 0;" in qapp.styleSheet()
    assert len(signal_received) >= 1
    assert signal_received[-1] == "stylish"


def test_theme_manager_stylish_explicit_light_and_dark(qapp: QApplication) -> None:
    manager = ThemeManager.instance()

    with patch.object(ThemeManager, "is_system_dark", return_value=False):
        manager.apply("stylish")
        assert manager.is_dark() is False
        assert qapp.styleSheet() == STYLISH_LIGHT_QSS
        assert "#007AFF" in qapp.styleSheet()

    with patch.object(ThemeManager, "is_system_dark", return_value=True):
        manager.apply("stylish")
        assert manager.is_dark() is True
        assert qapp.styleSheet() == STYLISH_DARK_QSS
        assert "#0A84FF" in qapp.styleSheet()
        assert "#1C1C1E" in qapp.styleSheet()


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
    
    # In dark mode background is #252528, in light mode #FFFFFF; neither should be pitch black #000000
    pitch_black_pixels = 0
    for y in range(5, img.height() - 5, 5):
        c = QColor(img.pixel(img.width() // 2, y))
        if c.name() in ("#000000", "#060b10"):
            pitch_black_pixels += 1
            
    assert pitch_black_pixels == 0
    cb.hidePopup()


def test_theme_manager_no_missing_font_families(qapp: QApplication) -> None:
    """Ensure themes and QSS templates do not reference pseudo-font families that cause Qt warnings."""
    forbidden = ["-apple-system", "BlinkMacSystemFont", "ui-monospace"]
    for qss_name, qss in [
        ("STYLISH_LIGHT_QSS", STYLISH_LIGHT_QSS),
        ("STYLISH_DARK_QSS", STYLISH_DARK_QSS),
        ("CLASSIC_QSS", CLASSIC_QSS),
        ("DARK_EXTRA_QSS", DARK_EXTRA_QSS),
        ("LIGHT_EXTRA_QSS", LIGHT_EXTRA_QSS),
    ]:
        for font in forbidden:
            assert font not in qss, f"{qss_name} contains invalid font family '{font}'"


def test_no_pseudo_font_families_in_src() -> None:
    """Scan all Python files under src/ to ensure no pseudo web-fonts like -apple-system are used."""
    from pathlib import Path
    src_dir = Path(__file__).parent.parent / "src"
    forbidden = ["-apple-system", "BlinkMacSystemFont", "ui-monospace"]
    
    for py_file in src_dir.rglob("*.py"):
        content = py_file.read_text(encoding="utf-8", errors="ignore")
        for font in forbidden:
            assert font not in content, (
                f"File {py_file} contains invalid pseudo font family '{font}' "
                f"which causes Qt QPA font aliasing performance penalty."
            )



