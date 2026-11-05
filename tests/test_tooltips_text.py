import pytest
from atbcmder.locale.tooltips_text import TooltipsMainWindow, TooltipsFilePanel, TooltipsDialogs

def test_tooltips_main_window():
    assert hasattr(TooltipsMainWindow, 'CMD_PROMPT')
    assert hasattr(TooltipsMainWindow, 'CMD_PROMPT_HINT')
    assert hasattr(TooltipsMainWindow, 'NET_CONNECT')
    assert hasattr(TooltipsMainWindow, 'MANAGE_CONN')
    assert isinstance(TooltipsMainWindow.CMD_PROMPT, str)
    assert len(TooltipsMainWindow.CMD_PROMPT) > 0
    assert isinstance(TooltipsMainWindow.CMD_PROMPT_HINT, str)
    assert "/" in TooltipsMainWindow.CMD_PROMPT_HINT
    assert isinstance(TooltipsMainWindow.NET_CONNECT, str)
    assert len(TooltipsMainWindow.NET_CONNECT) > 0
    assert isinstance(TooltipsMainWindow.MANAGE_CONN, str)
    assert len(TooltipsMainWindow.MANAGE_CONN) > 0

def test_tooltips_file_panel():
    assert hasattr(TooltipsFilePanel, 'BTN_UP')
    assert hasattr(TooltipsFilePanel, 'BTN_HOME')
    assert hasattr(TooltipsFilePanel, 'BTN_ROOT')
    assert hasattr(TooltipsFilePanel, 'BTN_HOTLIST')
    assert hasattr(TooltipsFilePanel, 'BTN_HISTORY')
    assert hasattr(TooltipsFilePanel, 'BTN_EQUAL')
    assert isinstance(TooltipsFilePanel.BTN_UP, str)
    assert len(TooltipsFilePanel.BTN_UP) > 0
    assert isinstance(TooltipsFilePanel.BTN_HOME, str)
    assert len(TooltipsFilePanel.BTN_HOME) > 0
    assert isinstance(TooltipsFilePanel.BTN_ROOT, str)
    assert len(TooltipsFilePanel.BTN_ROOT) > 0
    assert isinstance(TooltipsFilePanel.BTN_HOTLIST, str)
    assert len(TooltipsFilePanel.BTN_HOTLIST) > 0
    assert isinstance(TooltipsFilePanel.BTN_HISTORY, str)
    assert len(TooltipsFilePanel.BTN_HISTORY) > 0
    assert "Alt+Down" in TooltipsFilePanel.BTN_HISTORY
    assert "Alt+Left" in TooltipsFilePanel.BTN_HISTORY
    assert "Alt+Right" in TooltipsFilePanel.BTN_HISTORY
    assert isinstance(TooltipsFilePanel.BTN_EQUAL, str)
    assert len(TooltipsFilePanel.BTN_EQUAL) > 0

def test_tooltips_dialogs():
    assert hasattr(TooltipsDialogs, 'QUICK_SEARCH_EDIT')
    assert isinstance(TooltipsDialogs.QUICK_SEARCH_EDIT, str)
    assert len(TooltipsDialogs.QUICK_SEARCH_EDIT) > 0
