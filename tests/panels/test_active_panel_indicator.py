"""
Unit tests for the active panel visual indicator across FilePanel,
ATBTabBar, and ThemeManager.
"""
from PySide6.QtCore import Qt

from atbcmder.ui.file_panel import FilePanel
from atbcmder.ui.breadcrumb_bar import MacBreadcrumbBar
from atbcmder.core.theme_manager import ThemeManager


def test_file_panel_clean_top_layout(qtbot, tmp_path):
    panel = FilePanel(str(tmp_path))
    qtbot.addWidget(panel)

    # Top indicator bar is removed to keep drive bar / shortcuts clean
    assert not hasattr(panel, "active_indicator_bar")
    assert panel.is_active is False
    assert panel.property("activePanel") in (None, False)


def test_file_panel_set_active_appearance(qtbot, tmp_path):
    panel = FilePanel(str(tmp_path))
    qtbot.addWidget(panel)

    # Activate
    panel.set_active_appearance(True)
    assert panel.is_active is True
    assert panel.property("activePanel") is True
    assert panel.tab_widget.property("activePanel") is True
    assert panel.tab_bar.property("activePanel") is True
    assert panel.status_container.property("activePanel") is True

    # Deactivate
    panel.set_active_appearance(False)
    assert panel.is_active is False
    assert panel.property("activePanel") is False
    assert panel.tab_widget.property("activePanel") is False
    assert panel.tab_bar.property("activePanel") is False
    assert panel.status_container.property("activePanel") is False


def test_breadcrumb_bar_clean_styling(qtbot, tmp_path):
    bbar = MacBreadcrumbBar(str(tmp_path))
    qtbot.addWidget(bbar)

    assert bbar.testAttribute(Qt.WidgetAttribute.WA_StyledBackground) is True
    # Breadcrumb bar does not apply intrusive active border
    style = bbar.styleSheet()
    assert "activePanel" not in style


def test_tab_bar_paint_with_active_indicator(qtbot, tmp_path):
    ThemeManager.instance().apply("stylish")
    panel = FilePanel(str(tmp_path))
    qtbot.addWidget(panel)
    panel.resize(600, 360)
    panel.show()

    # Activate panel and ensure unified card + tab bar paints without exceptions
    panel.set_active_appearance(True)
    geom_active = panel._resolve_card_geometry()
    assert geom_active is not None and geom_active.active is True
    panel.tab_bar.repaint()
    assert not panel.grab().isNull()

    # Deactivate panel and ensure unified card + tab bar paints without exceptions
    panel.set_active_appearance(False)
    geom_inactive = panel._resolve_card_geometry()
    assert geom_inactive is not None and geom_inactive.active is False
    panel.tab_bar.repaint()
    assert not panel.grab().isNull()
