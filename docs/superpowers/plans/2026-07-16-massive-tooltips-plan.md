# Massive Tooltips Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add comprehensive tooltips to all interactive UI components, centrally managed in `src/atbcmder/locale/tooltips_text.py`.

**Architecture:** A pure tooltip mode using PySide6's `setToolTip()`, with strings stored in a dedicated locale module containing class namespaces, wrapped in `tr()` for gettext support.

**Tech Stack:** Python 3.12, PySide6, gettext (`tr`)

## Global Constraints
- Target platform: PySide6 (macOS, Windows, Linux)
- Do not remove existing logic; only inject `setToolTip()` or `setStatusTip()`.
- Wrap all string values in `tr()` to ensure i18n extraction via xgettext works.

---

### Task 1: Create Centralized Tooltips Module

**Files:**
- Create: `src/atbcmder/locale/tooltips_text.py`

**Interfaces:**
- Produces: `TooltipsMainWindow`, `TooltipsFilePanel`, `TooltipsDialogs` classes containing static strings.

- [ ] **Step 1: Write the tooltips text file**

```python
# src/atbcmder/locale/tooltips_text.py
from atbcmder.locale import tr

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
```

- [ ] **Step 2: Commit**

```bash
git add src/atbcmder/locale/tooltips_text.py
git commit -m "feat(locale): create centralized tooltips_text module"
```

### Task 2: Apply Tooltips to File Panel

**Files:**
- Modify: `src/atbcmder/ui/file_panel.py`

**Interfaces:**
- Consumes: `TooltipsFilePanel`

- [ ] **Step 1: Import tooltips text module**

```python
# Add to src/atbcmder/ui/file_panel.py imports
from atbcmder.locale.tooltips_text import TooltipsFilePanel
```

- [ ] **Step 2: Replace hardcoded tooltips with centralized variables**

```python
# In setup_ui method
self.btn_up.setToolTip(TooltipsFilePanel.BTN_UP)
self.btn_home.setToolTip(TooltipsFilePanel.BTN_HOME)
self.btn_root.setToolTip(TooltipsFilePanel.BTN_ROOT)
self.btn_hotlist.setToolTip(TooltipsFilePanel.BTN_HOTLIST)
self.btn_history.setToolTip(TooltipsFilePanel.BTN_HISTORY)
self.btn_equal.setToolTip(TooltipsFilePanel.BTN_EQUAL)
```

- [ ] **Step 3: Run UI test to ensure no crashes**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_file_panel.py -v`
Expected: PASS

- [ ] **Step 4: Commit**

```bash
git add src/atbcmder/ui/file_panel.py
git commit -m "feat(ui): apply centralized tooltips to file panel"
```

### Task 3: Apply Tooltips to Main Window (Toolbar and Cmd Prompt)

**Files:**
- Modify: `src/atbcmder/ui/main_window.py`

**Interfaces:**
- Consumes: `TooltipsMainWindow`

- [ ] **Step 1: Import tooltips text module**

```python
# Add to src/atbcmder/ui/main_window.py imports
from atbcmder.locale.tooltips_text import TooltipsMainWindow
```

- [ ] **Step 2: Update cmd_prompt tooltip**

```python
# In setup_ui or wherever cmd_prompt is initialized
self.cmd_prompt.setToolTip(TooltipsMainWindow.CMD_PROMPT)
```

- [ ] **Step 3: Update network actions tooltip**

```python
# In create_actions or similar method
act_net_connect.setToolTip(TooltipsMainWindow.NET_CONNECT)
act_manage_conn.setToolTip(TooltipsMainWindow.MANAGE_CONN)
```

- [ ] **Step 4: Run UI test to ensure no crashes**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_main_window.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/ui/main_window.py
git commit -m "feat(ui): apply centralized tooltips to main window"
```

### Task 4: Apply Tooltips to Dialogs (Quick Search)

**Files:**
- Modify: `src/atbcmder/ui/quick_search_overlay.py`

**Interfaces:**
- Consumes: `TooltipsDialogs`

- [ ] **Step 1: Import and apply in quick search**

```python
# In src/atbcmder/ui/quick_search_overlay.py
from atbcmder.locale.tooltips_text import TooltipsDialogs

# In init
self.edit.setToolTip(TooltipsDialogs.QUICK_SEARCH_EDIT)
```

- [ ] **Step 2: Run UI test to ensure no crashes**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_main_window.py -v`
Expected: PASS

- [ ] **Step 3: Commit**

```bash
git add src/atbcmder/ui/quick_search_overlay.py
git commit -m "feat(ui): apply centralized tooltips to quick search dialog"
```
