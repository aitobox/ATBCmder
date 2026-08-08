# MacOS UI Beautification Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Unify the macOS title bar, replace legacy colorful icons with modern native ones via standard QIcon themes, and adjust spacing/translucency via QSS.

**Architecture:** Use `setUnifiedTitleAndToolBarOnMac(True)` for the main window. Update `get_action_icon` to prefer standard Qt theme icons over local PNGs to get the native monochrome look. Apply QSS rules for borderless status bars and increased tree padding.

**Tech Stack:** PySide6, Python 3.

## Global Constraints

- Code must be typed completely using Python 3 type hints.
- No heavy frameworks or external packages added.
- Only modify styling/icons, keep core logic intact.

---

### Task 1: Unify ToolBar and Apply Spacing / Vibrancy QSS

**Files:**
- Modify: `src/atbcmder/ui/main_window.py:250-300`

**Interfaces:**
- Consumes: MainWindow init
- Produces: Visual styling changes

- [ ] **Step 1: Write the failing test** (N/A for pure styling, skip to step 3)
- [ ] **Step 2: Run test to verify it fails** (N/A)
- [ ] **Step 3: Write minimal implementation**

Modify `src/atbcmder/ui/main_window.py` in the `MainWindow.__init__` method (around line 258, after `super().__init__()`):

```python
        super().__init__()
        
        # MacOS native UI adjustments
        self.setUnifiedTitleAndToolBarOnMac(True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        
        self.setStyleSheet("""
            QToolBar {
                border: none;
                padding: 4px;
                background: transparent;
            }
            QStatusBar {
                border: none;
                background: transparent;
                font-size: 11px;
            }
            QTreeView::item {
                padding: 4px;
            }
        """)
```

- [ ] **Step 4: Run application to verify syntax**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m atbcmder.main`
Expected: Launches successfully, no syntax errors.

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/ui/main_window.py
git commit -m "style(ui): unify titlebar and apply spacing qss"
```

---

### Task 2: Refine Icons to Use Native Theme

**Files:**
- Modify: `src/atbcmder/ui/utils.py:10-46`

**Interfaces:**
- Consumes: `get_action_icon` calls
- Produces: Returns `QIcon.fromTheme()` for modern icons when available.

- [ ] **Step 1: Write the failing test** (N/A for UI visual change)
- [ ] **Step 2: Run test to verify it fails** (N/A)
- [ ] **Step 3: Write minimal implementation**

Modify `src/atbcmder/ui/utils.py` to intercept calls in `get_action_icon` and map them to native theme icons first:

```python
def get_action_icon(command_id: str | None, icon_name: str | None = None) -> QIcon:
    """
    Load an icon from atbcmder/resources/icons/.
    Fallback order:
    0. Native QIcon theme for common macOS operations (monochromatic)
    1. icon_name + '.png' if icon_name is specified.
    2. command_id.lower() + '.png' if command_id is specified.
    3. Manual fallback mapping for known mismatches in default definitions.
    4. Return empty QIcon() if not found.
    """
    theme_fallbacks = {
        "cm_makedir": "folder-new",
        "folder-new": "folder-new",
        "cm_rename": "edit-rename",
        "edit-rename": "edit-rename",
        "cm_view": "document-preview",
        "document-preview": "document-preview",
        "cm_syncdirs": "folder-sync",
        "folder-sync": "folder-sync",
        "cm_copy": "edit-copy",
        "cm_packfiles": "archive-insert",
        "cm_unpackfiles": "archive-extract",
        "cm_delete": "edit-delete",
        "cm_search": "system-search",
        "cm_refresh": "view-refresh",
    }
    
    theme_name = None
    if command_id and command_id.lower() in theme_fallbacks:
        theme_name = theme_fallbacks[command_id.lower()]
    elif icon_name and icon_name in theme_fallbacks:
        theme_name = theme_fallbacks[icon_name]
        
    if theme_name and QIcon.hasThemeIcon(theme_name):
        return QIcon.fromTheme(theme_name)

    icons_dir = Path(__file__).parent.parent / "resources" / "icons"

    # Custom fallback mapping for common mismatch names in default toolbar definitions
    fallbacks = {
        "folder-new": "cm_makedir.png",
        "edit-rename": "cm_rename.png",
        "document-preview": "cm_view.png",
        "folder-sync": "cm_syncdirs.png",
    }
    # ... rest of function remains identical
```

- [ ] **Step 4: Run application to verify**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m atbcmder.main`
Expected: Launches successfully, no syntax errors.

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/ui/utils.py
git commit -m "style(ui): prefer modern native theme icons"
```
