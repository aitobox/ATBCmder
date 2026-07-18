<!-- Source: docs/superpowers/plans/2026-07-16-massive-tooltips-plan.md -->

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


---

<!-- Source: docs/superpowers/specs/2026-07-16-massive-tooltips-design.md -->

# Design: Massive Tooltips & Self-Documenting UI

## Goal
To eliminate the need for external documentation by adding comprehensive, detailed Tooltips to every interactive element (menus, buttons, input fields, shortcut bars) in the ATBCmder Python Port.

## Architecture

We will use a "Pure Tooltip" mode combined with centralized text management.

1. **Centralized Text Module**:
   All tooltip texts will be maintained in a new file: `src/atbcmder/locale/tooltips_text.py`.
   - Organizes strings into Python classes serving as namespaces (e.g., `MainWindowTooltips`, `FilePanelTooltips`).
   - Wraps all strings in `tr()` for standard `gettext` internationalization compatibility.
   - UI files will import these namespaces, keeping the core logic clean from massive string blocks.

2. **Tooltip Content Guidelines**:
   Each tooltip must follow a three-part structure (where applicable):
   - **Feature Description**: Direct explanation of what the element does.
   - **Trigger / Shortcut**: Associated keyboard shortcuts or alternative ways to trigger the action.
   - **Advanced Help**: Deep explanation of behavior, placeholders, filters, or edge cases. Paragraphs should be separated by `\n\n` for readability.

## Components to Update

The following areas will be systematically updated to inject `setToolTip()` or `setStatusTip()`:
- **Main Window (`main_window.py`)**: Menus, Main Toolbar, Bottom Function Keys (F1-F10), Drive Selection Buttons.
- **File Panels (`file_panel.py`)**: Column Headers, Path Input, Navigation Buttons (Up, Root, Home, Bookmarks).
- **Dialogs**:
  - `Search Dialog`: Regex rules, date filters, advanced attributes.
  - `Sync Dirs Dialog`: Left-to-right logic, asymmetric syncing comparison details.
  - `Multi-Rename Dialog`: Naming masks (`[N]`, `[E]`, `[C]`, `[YMD]`).
  - `Options Dialog`: Explanations for all behavior-modifying checkboxes and dropdowns.

## Testing & Validation
- Standard `pytest` suite (`tests/`) will be run to ensure no UI regressions.
- No logical behavior changes are introduced, only `setToolTip()` calls and module imports.

## i18n Considerations
By using `tooltips_text.py` and standard `tr()`, the extraction process for `.po`/`.mo` generation remains identical to existing UI strings. Translators can use Poedit as normal.


---

