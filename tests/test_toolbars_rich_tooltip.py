import pytest
from atbcmder.core.i18n import change_language
from atbcmder.ui.middle_toolbar import MiddleToolBar
from atbcmder.ui.breadcrumb_bar import MacBreadcrumbBar, SegmentButton, DriveButton
from atbcmder.ui.main_window import MainWindow


@pytest.fixture(autouse=True)
def reset_locale():
    change_language("en")
    yield
    change_language("en")


def test_middle_toolbar_rich_tooltips(qapp):
    bar = MiddleToolBar()
    for btn in [bar.btn_equal_left, bar.btn_equal_right, bar.btn_swap]:
        data = getattr(btn, "_rich_tooltip_data", None)
        assert data is not None
        assert len(data.title) > 0
    assert bar.btn_equal_left._rich_tooltip_data.title == "Sync Paths"
    assert bar.btn_swap._rich_tooltip_data.title == "Swap Panels"


def test_middle_toolbar_retranslate(qapp):
    bar = MiddleToolBar()
    bar.retranslate_ui()
    assert getattr(bar.btn_equal_left, "_rich_tooltip_data", None) is not None


def test_breadcrumb_bar_rich_tooltips(qapp):
    bar = MacBreadcrumbBar("/Users/test/Documents")
    segment_buttons = bar.findChildren(SegmentButton)
    assert len(segment_buttons) > 0
    for seg in segment_buttons:
        data = getattr(seg, "_rich_tooltip_data", None)
        assert data is not None
        assert data.title == "Directory Segment"

    assert hasattr(bar, "drive_btn")
    drive_data = getattr(bar.drive_btn, "_rich_tooltip_data", None)
    assert drive_data is not None
    assert drive_data.title == "Mounted Volume"

    d_btn = DriveButton("Macintosh HD", "/")
    assert getattr(d_btn, "_rich_tooltip_data", None) is not None
    assert d_btn._rich_tooltip_data.title == "Mounted Volume"


def test_main_toolbar_rich_tooltips(qapp, monkeypatch):
    monkeypatch.setattr(MainWindow, "check_first_run_tutorial", lambda self: None)
    win = MainWindow()
    found_search = False
    found_rename = False
    from atbcmder.ui.rich_tooltip import RichToolTipManager
    from PySide6.QtCore import QEvent

    for act in win.main_toolbar.actions():
        w = win.main_toolbar.widgetForAction(act)
        if w and hasattr(w, "_rich_tooltip_data"):
            tip_ev = QEvent(QEvent.Type.ToolTip)
            assert RichToolTipManager.instance().eventFilter(w, tip_ev) is True
            data = w._rich_tooltip_data
            if data.title == "Search Files":
                found_search = True
            elif data.title == "Multi-Rename Tool":
                found_rename = True
    assert found_search, "Search button should have rich tooltip data"
    assert found_rename, "Multi-Rename button should have rich tooltip data"
    win.close()
