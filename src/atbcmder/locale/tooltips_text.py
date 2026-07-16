# src/atbcmder/locale/tooltips_text.py
from atbcmder.core.i18n import tr

class TooltipsMainWindow:
    CMD_PROMPT = tr("Execute system commands directly.\n\nUse 'cd' to quickly change the panel's directory.\nUse UP/DOWN arrows for command history.")
    NET_CONNECT = tr("Connect without saving.\n\nEnter host details directly to establish a temporary connection.")
    MANAGE_CONN = tr("Connection Manager.\n\nAdd, edit, delete and connect to saved FTP/SFTP/Samba connections.")

class TooltipsFilePanel:
    BTN_UP = tr("Go to Parent Directory.\n\nShortcut: Backspace\nOr double-click '..' at the top of the file list.")
    BTN_HOME = tr("Go to Home Directory.")
    BTN_ROOT = tr("Go to Root Directory.\n\nShortcut: Ctrl+\\")
    BTN_HOTLIST = tr("Directory Bookmarks / Hotlist.\n\nShortcut: Ctrl+D")
    BTN_HISTORY = tr("Directory History.\n\nShortcut: Alt+Down")
    BTN_EQUAL = tr("Equal to Opposite Panel Path.\n\nShortcut: Ctrl+=")

class TooltipsDialogs:
    QUICK_SEARCH_EDIT = tr("Enter text to filter the current panel.\n\nType letters to quickly jump to matching files.")
