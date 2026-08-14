import pytest
from PySide6.QtWidgets import QApplication
from atbcmder.ui.breadcrumb_bar import MacBreadcrumbBar
from atbcmder.ui.file_panel import FilePanel
from atbcmder.core.theme_manager import ThemeManager


def test_mac_breadcrumb_bar(qtbot):
    bar = MacBreadcrumbBar("/Users/test/Documents")
    qtbot.addWidget(bar)
    
    assert bar.current_path == "/Users/test/Documents"
    assert bar.segment_count() >= 3
    
    events = []
    bar.path_selected.connect(lambda p: events.append(p))
    
    bar.set_path("/Users/test/Downloads")
    assert bar.current_path == "/Users/test/Downloads"


def test_file_panel_breadcrumb_integration(qtbot):
    panel = FilePanel("/")
    qtbot.addWidget(panel)
    panel.show()

    ThemeManager.instance().apply("classic")
    assert panel.breadcrumb_bar.isHidden()
    assert not panel.path_edit.isHidden()

    ThemeManager.instance().apply("stylish")
    assert not panel.breadcrumb_bar.isHidden()
    assert panel.path_edit.isHidden()
    assert panel.breadcrumb_bar.current_path == "/"

    # Clean up theme
    ThemeManager.instance().apply("classic")
