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


def test_spinbox_stylesheet_and_icons() -> None:
    """Verify QSpinBox and QDoubleSpinBox styling rules and icon file presence."""
    from pathlib import Path
    import re
    
    for qss_name, qss in [("STYLISH_LIGHT_QSS", STYLISH_LIGHT_QSS), ("STYLISH_DARK_QSS", STYLISH_DARK_QSS)]:
        assert "QSpinBox::up-button" in qss, f"{qss_name} missing QSpinBox::up-button"
        assert "QSpinBox::down-button" in qss, f"{qss_name} missing QSpinBox::down-button"
        assert "QSpinBox::up-arrow" in qss, f"{qss_name} missing QSpinBox::up-arrow"
        assert "QSpinBox::down-arrow" in qss, f"{qss_name} missing QSpinBox::down-arrow"
        assert "QDoubleSpinBox::up-button" in qss, f"{qss_name} missing QDoubleSpinBox::up-button"
        assert "QDoubleSpinBox::down-button" in qss, f"{qss_name} missing QDoubleSpinBox::down-button"
        assert "padding: 2px 2px 2px 6px;" in qss, f"{qss_name} missing stepper padding"
        
        # Verify no un-replaced placeholder remains
        assert "__CHEVRON_" not in qss, f"{qss_name} contains unreplaced icon placeholders"

        # Check all url("...") SVG icon files referenced in qss actually exist
        urls = re.findall(r'url\("([^"]+)"\)', qss)
        for url in urls:
            if url.endswith(".svg"):
                p = Path(url)
                assert p.exists(), f"Referenced icon {url} does not exist on disk"
                assert p.stat().st_size > 0, f"Icon {url} is empty"


def test_spinbox_widget_render(qtbot, qapp: QApplication) -> None:
    """Verify QSpinBox and QDoubleSpinBox can be created, styled, and stepped without error."""
    from PySide6.QtWidgets import QSpinBox, QDoubleSpinBox
    
    manager = ThemeManager.instance()
    manager.apply("stylish")
    
    spin = QSpinBox()
    spin.setRange(0, 100)
    spin.setValue(50)
    spin.setSuffix("%")
    qtbot.addWidget(spin)
    spin.show()
    
    spin.stepUp()
    assert spin.value() == 51
    spin.stepDown()
    assert spin.value() == 50
    
    dspin = QDoubleSpinBox()
    dspin.setRange(0.0, 10.0)
    dspin.setValue(1.5)
    qtbot.addWidget(dspin)
    dspin.show()
    
    dspin.stepUp()
    assert dspin.value() > 1.5




