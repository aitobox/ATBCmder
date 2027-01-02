import pytest
from atbcmder.core.cmd_registry import get_registry, reset_registry
from atbcmder.core.i18n import change_language
from atbcmder.ui.middle_toolbar import MiddleToolBar
from atbcmder.ui.breadcrumb_bar import MacBreadcrumbBar, SegmentButton, DriveButton
from atbcmder.ui.main_window import MainWindow
from tests._platform import macos_only


@pytest.fixture(autouse=True)
def reset_locale():
    change_language("en")
    yield
    change_language("en")


@pytest.fixture
def registry():
    """The global command registry, reset afterwards so added commands do not reach other tests."""
    yield get_registry()
    reset_registry()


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


@macos_only("shortcut glyphs such as ⌘ and ⇧")
def test_main_toolbar_rich_tooltips(qapp, monkeypatch):
    monkeypatch.setattr(MainWindow, "check_first_run_tutorial", lambda self: None)
    win = MainWindow()
    found_search = False
    found_rename = False
    found_exchange = False
    from atbcmder.ui.rich_tooltip import RichToolTipManager
    from PySide6.QtCore import QEvent

    for act in win.main_toolbar.actions():
        if act.property("toolbar_aux"):
            continue
        w = win.main_toolbar.widgetForAction(act)
        if w:
            # Verify widget tooltip is explicitly cleared so native tooltip does not pop up
            assert w.toolTip().strip() == "", f"Toolbar widget for {act.text()} should have empty toolTip"
            if hasattr(w, "_rich_tooltip_data"):
                tip_ev = QEvent(QEvent.Type.ToolTip)
                assert RichToolTipManager.instance().eventFilter(w, tip_ev) is True
                data = w._rich_tooltip_data
                if data.title == "Search Files":
                    found_search = True
                elif data.title == "Multi-Rename Tool":
                    found_rename = True
                elif data.title == "Exchange Panels":
                    found_exchange = True
                    assert data.shortcut == "⌘U"
        if act.menu() and not found_rename:
            found_rename = any(child.property("command_id") == "cm_MultiRename" for child in act.menu().actions())
    assert found_search, "Search button should have rich tooltip data"
    assert found_rename, "Multi-Rename button should have rich tooltip data"
    assert found_exchange, "Exchange Panels button should have rich tooltip data"
    win.close()


@macos_only("shortcut glyphs such as ⌘ and ⇧")
def test_main_toolbar_dynamic_fallback(qapp, monkeypatch, registry):
    monkeypatch.setattr(MainWindow, "check_first_run_tutorial", lambda self: None)
    from atbcmder.core.toolbar_manager import ToolbarItem

    test_cid = "cm_TestDynamicToolbarButton"
    registry.register_stub(
        test_cid,
        description="Dynamic Toolbar Button",
        category="Test",
        default_shortcuts=["Ctrl+Shift+T"],
        hotkey_context="Main",
    )

    win = MainWindow()
    # Add a custom item to the toolbar
    item = ToolbarItem(item_type="button", command_id=test_cid, icon_name="document-new")
    win.toolbar_mgr.get_toolbar("main").items.append(item)
    win.populate_toolbar()

    found_dynamic = False
    for act in win.main_toolbar.actions():
        if act.property("command_id") == test_cid:
            w = win.main_toolbar.widgetForAction(act)
            assert w is not None
            assert hasattr(w, "_rich_tooltip_data")
            data = w._rich_tooltip_data
            assert data.title == "Dynamic Toolbar Button"
            assert data.description == "Dynamic Toolbar Button"
            assert data.shortcut == "⇧⌘T"
            found_dynamic = True
            break

    assert found_dynamic, "Dynamic fallback item should be present with rich tooltip"
    win.close()

