import pytest
from atbcmder.core.toolbar_manager import ToolbarManager, ToolbarDef

def test_toolbar_manager_middle_defaults(tmp_path, monkeypatch):
    from atbcmder.core.config import Config
    cfg = Config()
    cfg._config = {}
    
    mgr = ToolbarManager()
    middle = mgr.get_toolbar("middle")
    assert middle is not None
    assert middle.name == "middle"
    assert len(middle.items) > 5
    assert middle.items[0].command_id == "cm_Copy"

def test_middle_toolbar_widget(qtbot):
    from PySide6.QtWidgets import QWidget
    from atbcmder.ui.middle_toolbar import MiddleToolBarWidget
    
    left = QWidget()
    right = QWidget()
    widget = MiddleToolBarWidget(left, right)
    qtbot.addWidget(widget)
    
    assert widget.get_ratio() == 0.5
    widget.set_ratio(0.3)
    assert widget.get_ratio() == 0.3

def test_main_window_classic_splitter_toggle(qtbot):
    from atbcmder.ui.main_window import MainWindow
    from atbcmder.core.config import Config
    
    cfg = Config()
    cfg.set("middle_toolbar", "show_toolbar", None)
    cfg.set("middle_toolbar", "use_classic_splitter", False)
    w = MainWindow()
    assert hasattr(w, "middle_toolbar_bar")
    
    cfg.set("middle_toolbar", "show_toolbar", None)
    cfg.set("middle_toolbar", "use_classic_splitter", True)
    w2 = MainWindow()
    assert hasattr(w2, "splitter")
    assert not hasattr(w2, "middle_toolbar_bar")


def test_main_window_show_toolbar_preference(qtbot):
    from atbcmder.ui.main_window import MainWindow
    from atbcmder.core.config import Config
    
    cfg = Config()
    # Positive key takes precedence
    cfg.set("middle_toolbar", "show_toolbar", True)
    cfg.set("middle_toolbar", "use_classic_splitter", True)
    w = MainWindow()
    assert hasattr(w, "middle_toolbar_bar")
    
    cfg.set("middle_toolbar", "show_toolbar", False)
    cfg.set("middle_toolbar", "use_classic_splitter", False)
    w2 = MainWindow()
    assert hasattr(w2, "splitter")
    assert not hasattr(w2, "middle_toolbar_bar")


def test_middle_toolbar_options_page_positive_switch(qtbot):
    from atbcmder.core.config import Config
    from atbcmder.ui.options.page_toolbar import MiddleToolbarOptionsPage
    
    cfg = Config()
    
    # 1. Test positive key True
    cfg.set("middle_toolbar", "show_toolbar", True)
    cfg.set("middle_toolbar", "use_classic_splitter", False)
    page = MiddleToolbarOptionsPage()
    qtbot.addWidget(page)
    assert page.show_toolbar_check.isChecked() is True
    
    # 2. Test positive key False
    cfg.set("middle_toolbar", "show_toolbar", False)
    cfg.set("middle_toolbar", "use_classic_splitter", True)
    page2 = MiddleToolbarOptionsPage()
    qtbot.addWidget(page2)
    assert page2.show_toolbar_check.isChecked() is False
    
    # 3. Test fallback to legacy use_classic_splitter when show_toolbar is None
    cfg.set("middle_toolbar", "show_toolbar", None)
    cfg.set("middle_toolbar", "use_classic_splitter", False)
    page3 = MiddleToolbarOptionsPage()
    qtbot.addWidget(page3)
    assert page3.show_toolbar_check.isChecked() is True  # not use_classic_splitter
    
    cfg.set("middle_toolbar", "show_toolbar", None)
    cfg.set("middle_toolbar", "use_classic_splitter", True)
    page4 = MiddleToolbarOptionsPage()
    qtbot.addWidget(page4)
    assert page4.show_toolbar_check.isChecked() is False


def test_middle_toolbar_options_page_save(qtbot, monkeypatch):
    from atbcmder.core.config import Config
    from atbcmder.ui.options.page_toolbar import MiddleToolbarOptionsPage
    
    cfg = Config()
    monkeypatch.setattr(cfg, "save", lambda: None)
    
    page = MiddleToolbarOptionsPage()
    qtbot.addWidget(page)
    
    # Check it and save
    page.show_toolbar_check.setChecked(True)
    page.save_settings()
    assert cfg.get("middle_toolbar", "show_toolbar") is True
    assert cfg.get("middle_toolbar", "use_classic_splitter") is False
    
    # Uncheck it and save
    page.show_toolbar_check.setChecked(False)
    page.save_settings()
    assert cfg.get("middle_toolbar", "show_toolbar") is False
    assert cfg.get("middle_toolbar", "use_classic_splitter") is True


def test_middle_toolbar_default_enabled(qtbot):
    from atbcmder.core.config import Config
    from atbcmder.ui.options.page_toolbar import MiddleToolbarOptionsPage

    cfg = Config()
    cfg.set("middle_toolbar", "show_toolbar", None)
    cfg.set("middle_toolbar", "use_classic_splitter", None)

    page = MiddleToolbarOptionsPage()
    qtbot.addWidget(page)
    assert page.show_toolbar_check.isChecked() is True


def test_middle_toolbar_clean_config_default_enabled(qtbot):
    from atbcmder.core.config import Config
    from atbcmder.ui.options.page_toolbar import MiddleToolbarOptionsPage

    cfg = Config()
    cfg._config = {}

    page = MiddleToolbarOptionsPage()
    qtbot.addWidget(page)
    assert page.show_toolbar_check.isChecked() is True


def test_main_window_default_shows_middle_toolbar(qtbot):
    from atbcmder.ui.main_window import MainWindow
    from atbcmder.core.config import Config

    cfg = Config()
    cfg.set("middle_toolbar", "show_toolbar", None)
    cfg.set("middle_toolbar", "use_classic_splitter", None)
    w = MainWindow()
    assert hasattr(w, "middle_toolbar_bar")
    assert not hasattr(w, "splitter")


def test_middle_toolbar_cursor_behavior(qtbot):
    from PySide6.QtWidgets import QWidget, QToolButton, QFrame, QApplication
    from PySide6.QtCore import Qt, QPointF
    from PySide6.QtGui import QMouseEvent
    from atbcmder.ui.middle_toolbar import MiddleToolBarWidget
    from atbcmder.core.toolbar_manager import ToolbarManager
    from atbcmder.core.config import Config

    left = QWidget()
    right = QWidget()
    widget = MiddleToolBarWidget(left, right)
    qtbot.addWidget(widget)

    # Empty widget should have SplitHCursor
    assert widget.cursor().shape() == Qt.CursorShape.SplitHCursor
    widget.set_horizontal_panels_mode(True)
    assert widget.cursor().shape() == Qt.CursorShape.SplitVCursor
    widget.set_horizontal_panels_mode(False)
    assert widget.cursor().shape() == Qt.CursorShape.SplitHCursor

    # Populate with toolbar
    mgr = ToolbarManager()
    tb_def = mgr.get_toolbar("middle")
    class DummyWindow:
        pass
    dummy_win = DummyWindow()
    widget.populate(tb_def, lambda cmd: None, dummy_win)

    # All buttons must have PointingHandCursor
    buttons = widget.findChildren(QToolButton)
    assert len(buttons) > 0
    for btn in buttons:
        assert btn.cursor().shape() == Qt.CursorShape.PointingHandCursor

    # Separator frames should retain the split cursor (not PointingHandCursor)
    frames = [w for w in widget.findChildren(QFrame) if not isinstance(w, QToolButton)]
    for frame in frames:
        assert frame.cursor().shape() != Qt.CursorShape.PointingHandCursor

    # Apply appearance
    cfg = Config()
    widget.apply_appearance(cfg)
    for btn in widget.findChildren(QToolButton):
        assert btn.cursor().shape() == Qt.CursorShape.PointingHandCursor

    # Mouse drag sets override cursor and mouse release restores it
    press_event = QMouseEvent(
        QMouseEvent.Type.MouseButtonPress,
        QPointF(10, 10),
        QPointF(10, 10),
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    widget.mousePressEvent(press_event)
    assert widget._dragging is True
    assert QApplication.overrideCursor() is not None
    assert QApplication.overrideCursor().shape() == Qt.CursorShape.SplitHCursor

    release_event = QMouseEvent(
        QMouseEvent.Type.MouseButtonRelease,
        QPointF(10, 10),
        QPointF(10, 10),
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
    )
    widget.mouseReleaseEvent(release_event)
    assert widget._dragging is False
    assert QApplication.overrideCursor() is None

    # Switch to horizontal mode dynamically
    widget.set_horizontal_panels_mode(True)
    assert widget.cursor().shape() == Qt.CursorShape.SplitVCursor
    for btn in widget.findChildren(QToolButton):
        assert btn.cursor().shape() == Qt.CursorShape.PointingHandCursor

    # Mouse drag in horizontal mode sets SplitVCursor override
    press_event_h = QMouseEvent(
        QMouseEvent.Type.MouseButtonPress,
        QPointF(10, 10),
        QPointF(10, 10),
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    widget.mousePressEvent(press_event_h)
    assert widget._dragging is True
    assert QApplication.overrideCursor() is not None
    assert QApplication.overrideCursor().shape() == Qt.CursorShape.SplitVCursor

    release_event_h = QMouseEvent(
        QMouseEvent.Type.MouseButtonRelease,
        QPointF(10, 10),
        QPointF(10, 10),
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
    )
    widget.mouseReleaseEvent(release_event_h)
    assert widget._dragging is False
    assert QApplication.overrideCursor() is None

    # Switch back to vertical mode
    widget.set_horizontal_panels_mode(False)
    assert widget.cursor().shape() == Qt.CursorShape.SplitHCursor
    for btn in widget.findChildren(QToolButton):
        assert btn.cursor().shape() == Qt.CursorShape.PointingHandCursor


def test_main_window_horizontal_panels_cursor(qtbot):
    from atbcmder.ui.main_window import MainWindow
    from atbcmder.core.config import Config
    from PySide6.QtWidgets import QToolButton
    from PySide6.QtCore import Qt

    cfg = Config()
    cfg.set("middle_toolbar", "show_toolbar", True)
    cfg.set("middle_toolbar", "use_classic_splitter", False)
    cfg.set("view", "horizontal_panels", False)

    w = MainWindow()
    qtbot.addWidget(w)
    assert hasattr(w, "middle_toolbar_bar")

    # In vertical mode
    for btn in w.middle_toolbar_bar.findChildren(QToolButton):
        assert btn.cursor().shape() == Qt.CursorShape.PointingHandCursor

    # Switch to horizontal mode
    w.cmd_HorizontalFilePanels(True)
    assert w.middle_toolbar_bar.cursor().shape() == Qt.CursorShape.SplitVCursor
    for btn in w.middle_toolbar_bar.findChildren(QToolButton):
        assert btn.cursor().shape() == Qt.CursorShape.PointingHandCursor

    # Switch back to vertical mode
    w.cmd_HorizontalFilePanels(False)
    assert w.middle_toolbar_bar.cursor().shape() == Qt.CursorShape.SplitHCursor
    for btn in w.middle_toolbar_bar.findChildren(QToolButton):
        assert btn.cursor().shape() == Qt.CursorShape.PointingHandCursor


def test_middle_toolbar_double_click_equalizes_panels(qtbot):
    from PySide6.QtWidgets import QWidget, QBoxLayout, QToolButton, QApplication
    from PySide6.QtCore import Qt, QPointF
    from PySide6.QtGui import QMouseEvent
    from atbcmder.ui.middle_toolbar import MiddleToolBarWidget

    container = QWidget()
    layout = QBoxLayout(QBoxLayout.Direction.LeftToRight, container)
    left = QWidget(container)
    right = QWidget(container)
    widget = MiddleToolBarWidget(left, right, container)
    layout.addWidget(left)
    layout.addWidget(widget)
    layout.addWidget(right)
    qtbot.addWidget(container)

    # Set uneven ratio (7:3) in vertical toolbar mode (left-right panels)
    widget.set_ratio(0.7)
    layout.setStretch(0, 700)
    layout.setStretch(2, 300)

    emitted_ratios = []
    widget.panel_ratio_changed.connect(emitted_ratios.append)

    # Simulate first press of double click (starts drag) followed by double click on empty area
    press_event = QMouseEvent(
        QMouseEvent.Type.MouseButtonPress,
        QPointF(5, 5),
        QPointF(5, 5),
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    widget.mousePressEvent(press_event)
    assert widget._dragging is True

    dbl_event = QMouseEvent(
        QMouseEvent.Type.MouseButtonDblClick,
        QPointF(5, 5),
        QPointF(5, 5),
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    widget.mouseDoubleClickEvent(dbl_event)

    assert widget._dragging is False
    assert QApplication.overrideCursor() is None
    assert widget.get_ratio() == 0.5
    assert layout.stretch(0) == 500
    assert layout.stretch(2) == 500
    assert emitted_ratios == [0.5]

    # Switch to horizontal panels mode (top-bottom panels) and set uneven ratio (3:7)
    layout.setDirection(QBoxLayout.Direction.TopToBottom)
    widget.set_horizontal_panels_mode(True)
    widget.set_ratio(0.3)
    layout.setStretch(0, 300)
    layout.setStretch(2, 700)
    emitted_ratios.clear()

    widget.mouseDoubleClickEvent(dbl_event)
    assert widget.get_ratio() == 0.5
    assert layout.stretch(0) == 500
    assert layout.stretch(2) == 500
    assert emitted_ratios == [0.5]

    # Double-clicking over a QToolButton should NOT reset the ratio
    btn = QToolButton(widget)
    btn.setGeometry(0, 0, 30, 30)
    btn.show()
    widget.set_ratio(0.75)
    layout.setStretch(0, 750)
    layout.setStretch(2, 250)
    emitted_ratios.clear()

    btn_dbl_event = QMouseEvent(
        QMouseEvent.Type.MouseButtonDblClick,
        QPointF(10, 10),
        QPointF(10, 10),
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    widget.mouseDoubleClickEvent(btn_dbl_event)
    assert widget.get_ratio() == 0.75
    assert layout.stretch(0) == 750
    assert layout.stretch(2) == 250
    assert emitted_ratios == []


def test_middle_toolbar_tooltip_and_i18n(qtbot):
    from PySide6.QtWidgets import QWidget
    from atbcmder.ui.middle_toolbar import MiddleToolBarWidget
    from atbcmder.core.i18n import set_language, current_language

    prev_lang = current_language()
    try:
        set_language("en")
        left = QWidget()
        right = QWidget()
        widget = MiddleToolBarWidget(left, right)
        qtbot.addWidget(widget)

        assert widget.toolTip() == "Double-click to equalize panel widths (5:5)"
        widget.set_horizontal_panels_mode(True)
        assert widget.toolTip() == "Double-click to equalize panel heights (5:5)"

        # Switch language to Simplified Chinese dynamically
        set_language("zh_CN")
        assert widget.toolTip() == "双击等分上下面板高度 (5:5)"

        widget.set_horizontal_panels_mode(False)
        assert widget.toolTip() == "双击等分左右面板宽度 (5:5)"
    finally:
        set_language(prev_lang or "en")


def test_middle_toolbar_compact_sizing_and_proportions(qtbot):
    from PySide6.QtWidgets import QWidget, QToolButton
    from PySide6.QtCore import QSize
    from atbcmder.ui.middle_toolbar import MiddleToolBarWidget
    from atbcmder.core.toolbar_manager import ToolbarManager
    from atbcmder.core.config import Config
    from atbcmder.ui.options.page_toolbar import MiddleToolbarOptionsPage, ToolbarOptionsPage

    cfg = Config()
    assert cfg.get("middle_toolbar", "icon_size") == 24
    assert cfg.get("middle_toolbar", "bar_size") == 24
    assert cfg.get("toolbar", "icon_size") == 34
    assert cfg.get("toolbar", "bar_size") == 42

    left = QWidget()
    right = QWidget()
    widget = MiddleToolBarWidget(left, right)
    qtbot.addWidget(widget)

    # Initial vertical width must be compact 32px
    assert widget.width() == 32

    mgr = ToolbarManager()
    tb_def = mgr.get_toolbar("middle")
    class DummyWindow:
        pass
    dummy_win = DummyWindow()
    widget.populate(tb_def, lambda cmd: None, dummy_win)
    widget.apply_appearance(cfg)

    assert widget.width() == 32
    buttons = widget.findChildren(QToolButton)
    assert len(buttons) > 0
    for btn in buttons:
        assert btn.iconSize() == QSize(24, 24)
        assert btn.size() == QSize(28, 28)

    # Switch to horizontal mode
    widget.set_horizontal_panels_mode(True)
    widget.apply_appearance(cfg)
    assert widget.height() == 32

    # Check settings pages default slider values
    mid_page = MiddleToolbarOptionsPage()
    qtbot.addWidget(mid_page)
    assert mid_page.bar_slider.value() == 24
    assert mid_page.icon_slider.value() == 24

    main_page = ToolbarOptionsPage()
    qtbot.addWidget(main_page)
    assert main_page.bar_slider.value() == cfg.get("toolbar", "bar_size")
    assert main_page.icon_slider.value() == cfg.get("toolbar", "icon_size")

