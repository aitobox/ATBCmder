import pytest
from atbcmder.locale.tooltips_text import TooltipsMainWindow, TooltipsFilePanel, TooltipsDialogs

def test_tooltips_main_window():
    assert hasattr(TooltipsMainWindow, 'CMD_PROMPT')
    assert hasattr(TooltipsMainWindow, 'NET_CONNECT')
    assert hasattr(TooltipsMainWindow, 'MANAGE_CONN')
    assert isinstance(TooltipsMainWindow.CMD_PROMPT, str)
    assert "Execute system commands directly" in TooltipsMainWindow.CMD_PROMPT

def test_tooltips_file_panel():
    assert hasattr(TooltipsFilePanel, 'BTN_UP')
    assert hasattr(TooltipsFilePanel, 'BTN_HOME')
    assert hasattr(TooltipsFilePanel, 'BTN_ROOT')
    assert hasattr(TooltipsFilePanel, 'BTN_HOTLIST')
    assert hasattr(TooltipsFilePanel, 'BTN_HISTORY')
    assert hasattr(TooltipsFilePanel, 'BTN_EQUAL')
    assert isinstance(TooltipsFilePanel.BTN_UP, str)
    assert "Go to Parent Directory" in TooltipsFilePanel.BTN_UP

def test_tooltips_dialogs():
    assert hasattr(TooltipsDialogs, 'QUICK_SEARCH_EDIT')
    assert isinstance(TooltipsDialogs.QUICK_SEARCH_EDIT, str)
    assert "Enter text to filter" in TooltipsDialogs.QUICK_SEARCH_EDIT
