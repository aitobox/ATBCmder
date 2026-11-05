# src/atbcmder/locale/tooltips_text.py

def _(text: str) -> str:
    return text

class TooltipsMainWindow:
    CMD_PROMPT = _("Execute system commands directly.\n\nUse 'cd' to quickly change the panel's directory.\nUse UP/DOWN arrows for command history.")
    CMD_PROMPT_HINT = _("Press '/' to activate command mode.")
    NET_CONNECT = _("Connect without saving.\n\nEnter host details directly to establish a temporary connection.")
    MANAGE_CONN = _("Connection Manager.\n\nAdd, edit, delete and connect to saved FTP/SFTP/Samba connections.")

class TooltipsFilePanel:
    BTN_UP = _("Go to Parent Directory.\n\nShortcut: Backspace\nOr double-click '..' at the top of the file list.")
    BTN_HOME = _("Go to Home Directory.")
    BTN_ROOT = _("Go to Root Directory.\n\nShortcut: Ctrl+\\")
    BTN_HOTLIST = _("Directory Bookmarks / Hotlist.\n\nShortcut: Ctrl+D")
    BTN_HISTORY = _("Directory History.\n\nShortcut: Alt+Down\nBack: Alt+Left\nForward: Alt+Right")
    BTN_EQUAL = _("Equal to Opposite Panel Path.\n\nShortcut: Ctrl+=")

class TooltipsDialogs:
    QUICK_SEARCH_EDIT = _("Enter text to filter the current panel.\n\nType letters to quickly jump to matching files.")
