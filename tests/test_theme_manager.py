import sys
import pytest
from unittest.mock import patch, MagicMock
from PySide6.QtWidgets import QApplication
from atbcmder.core.theme_tokens import AppearanceState
from atbcmder.core.theme_styles import build_stylish_qss
from atbcmder.core.theme_manager import (
    ThemeManager, CLASSIC_QSS, STYLISH_QSS, STYLISH_LIGHT_QSS, STYLISH_DARK_QSS,
    DARK_EXTRA_QSS, LIGHT_EXTRA_QSS, create_dark_palette, create_light_palette,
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
    expected = build_stylish_qss(manager.tokens())
    assert qapp.styleSheet() == expected


def test_theme_manager_unknown_theme(qapp: QApplication) -> None:
    qapp.setStyle("Windows")
    qapp.setStyleSheet("QWidget { background: red; }")
    manager = ThemeManager.instance()
    
    manager.apply("unknown_theme")
    
    # Should fallback to stylish (adapting to system mode)
    expected = build_stylish_qss(manager.tokens())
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
    accent_color = manager.tokens().accent
    assert accent_color in qapp.styleSheet()
    assert "combobox-popup: 0;" in qapp.styleSheet()
    assert len(signal_received) >= 1
    assert signal_received[-1] == "stylish"


def test_theme_manager_stylish_explicit_light_and_dark(qapp: QApplication) -> None:
    manager = ThemeManager.instance()

    for dark in (False, True):
        with patch.object(manager._appearance_provider, "read", return_value=AppearanceState(dark=dark)):
            manager.apply("stylish")
            assert manager.is_dark() is dark
            assert qapp.styleSheet() == build_stylish_qss(manager.tokens())
            assert manager.tokens().accent in qapp.styleSheet()
            assert manager.tokens().surface in qapp.styleSheet()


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


def test_theme_manager_apple_tooltip_style(qapp: QApplication) -> None:
    """Verify Apple macOS capsule pill tooltip styling and palette across themes."""
    from PySide6.QtGui import QPalette

    # Verify palettes
    dark_pal = create_dark_palette()
    assert dark_pal.color(QPalette.ColorRole.ToolTipBase).name().upper() == "#2C2C2E"
    assert dark_pal.color(QPalette.ColorRole.ToolTipText).name().upper() == "#F5F5F7"

    light_pal = create_light_palette()
    assert light_pal.color(QPalette.ColorRole.ToolTipBase).name().upper() == "#FFFFFF"
    assert light_pal.color(QPalette.ColorRole.ToolTipText).name().upper() == "#1D1D1F"

    # Verify light themes have white capsule pill
    for qss_name, qss in [
        ("CLASSIC_QSS", CLASSIC_QSS),
        ("LIGHT_EXTRA_QSS", LIGHT_EXTRA_QSS),
    ]:
        assert "QToolTip {" in qss, f"{qss_name} missing QToolTip rule"
        assert "background-color: #FFFFFF;" in qss, f"{qss_name} missing white background"
        assert "color: #1D1D1F;" in qss, f"{qss_name} missing dark text color"
        assert "border: 1px solid rgba(0, 0, 0, 0.15);" in qss, f"{qss_name} missing border"
        assert "border-radius: 12px;" in qss, f"{qss_name} missing 12px capsule radius"
        assert "padding: 4px 12px;" in qss, f"{qss_name} missing compact padding"
        assert "qproperty-margin: 0;" in qss, f"{qss_name} missing qproperty-margin: 0"
        assert "qproperty-alignment: AlignCenter;" in qss, f"{qss_name} missing qproperty-alignment"
        assert "font-size: 13px;" in qss, f"{qss_name} missing 13px font size"
        assert "font-weight: 500;" in qss, f"{qss_name} missing 500 font weight"
        assert "SF Pro Text" in qss, f"{qss_name} missing SF Pro Text font"

    # Verify dark themes have dark capsule pill
    for qss_name, qss in [
        ("DARK_EXTRA_QSS", DARK_EXTRA_QSS),
    ]:
        assert "QToolTip {" in qss, f"{qss_name} missing QToolTip rule"
        assert "background-color: #2C2C2E;" in qss, f"{qss_name} missing dark background"
        assert "color: #F5F5F7;" in qss, f"{qss_name} missing light text color"
        assert "border: 1px solid rgba(255, 255, 255, 0.16);" in qss, f"{qss_name} missing border"
        assert "border-radius: 12px;" in qss, f"{qss_name} missing 12px capsule radius"
        assert "padding: 4px 12px;" in qss, f"{qss_name} missing compact padding"
        assert "qproperty-margin: 0;" in qss, f"{qss_name} missing qproperty-margin: 0"
        assert "qproperty-alignment: AlignCenter;" in qss, f"{qss_name} missing qproperty-alignment"
        assert "font-size: 13px;" in qss, f"{qss_name} missing 13px font size"
        assert "font-weight: 500;" in qss, f"{qss_name} missing 500 font weight"
        assert "SF Pro Text" in qss, f"{qss_name} missing SF Pro Text font"

    # Verify ThemeManager eventFilter enables WA_TranslucentBackground on tooltip
    # and positions tooltip cleanly below the target widget
    from PySide6.QtWidgets import QLabel, QPushButton
    from PySide6.QtGui import QHelpEvent
    from PySide6.QtCore import QPoint, QRect, QEvent, Qt

    manager = ThemeManager.instance()
    manager.apply("stylish")

    test_btn = QPushButton("TestToolTip")
    test_btn.setFixedSize(60, 30)
    test_btn.setToolTip("同步目录")
    test_btn.show()
    qapp.processEvents()

    help_ev = QHelpEvent(QEvent.Type.ToolTip, QPoint(5, 5), test_btn.mapToGlobal(QPoint(5, 5)))
    qapp.sendEvent(test_btn, help_ev)
    qapp.processEvents()

    found = False
    btn_g_rect = QRect(test_btn.mapToGlobal(QPoint(0, 0)), test_btn.size())
    for w in qapp.allWidgets():
        if isinstance(w, QLabel) and (w.windowFlags() & Qt.WindowType.ToolTip):
            assert w.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground) is (not manager.appearance().reduce_transparency)
            assert w.margin() == 0
            tip_rect = w.geometry()
            # Tooltip must be located below the button and not intersect the button's bounds
            assert not btn_g_rect.intersects(tip_rect), f"Tooltip {tip_rect} overlaps button {btn_g_rect}"
            assert tip_rect.top() >= btn_g_rect.bottom(), f"Tooltip top {tip_rect.top()} not below button bottom {btn_g_rect.bottom()}"
            found = True
            break
    assert found is True, "ToolTip window was not found"

    # Also verify explicitly both reduced transparency=False and True states
    for reduce_transparency in (False, True):
        with patch.object(manager._appearance_provider, "read", return_value=AppearanceState(reduce_transparency=reduce_transparency)):
            manager.apply("stylish")
            from PySide6.QtWidgets import QToolTip
            QToolTip.hideText()
            qapp.sendEvent(test_btn, help_ev)
            qapp.processEvents()
            for w in qapp.allWidgets():
                if isinstance(w, QLabel) and (w.windowFlags() & Qt.WindowType.ToolTip):
                    assert w.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground) is (not reduce_transparency)
                    break

    test_btn.close()
    from PySide6.QtWidgets import QToolTip
    QToolTip.hideText()


def test_theme_manager_tabbar_no_divider_lines() -> None:
    """Verify QTabBar has no redundant top/bottom divider lines, only tab borders."""
    import re
    manager = ThemeManager.instance()
    tokens = manager.tokens()
    stylish_qss = build_stylish_qss(tokens)

    for qss_name, qss in [
        ("stylish", stylish_qss),
        ("classic", CLASSIC_QSS),
        ("dark", DARK_EXTRA_QSS),
        ("light", LIGHT_EXTRA_QSS),
    ]:
        # Match QTabBar block (not QTabBar::tab)
        match = re.search(r"(?:^|[^\w:])QTabBar\s*\{([^}]+)\}", qss)
        assert match is not None, f"{qss_name} missing QTabBar block"
        block = match.group(1)
        assert "border: none;" in block, f"{qss_name} QTabBar block must have border: none;"
        assert "border-top:" not in block, f"{qss_name} QTabBar must not have redundant border-top divider line"
        assert "border-bottom:" not in block, f"{qss_name} QTabBar must not have redundant border-bottom divider line"

        # Tab buttons must still retain their borders
        assert "QTabBar::tab" in qss, f"{qss_name} missing QTabBar::tab"
        assert "border: 1px solid" in qss, f"{qss_name} QTabBar::tab must retain 1px solid border"



