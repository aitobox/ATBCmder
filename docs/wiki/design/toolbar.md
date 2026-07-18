<!-- Source: docs/superpowers/specs/2026-07-11-toolbar-implementation-design.md -->

# Design: Toolbar Integration & Icon Asset Extraction

## Overview

This document outlines the design to integrate a main toolbar (`QToolBar`) in the Python/PySide6 port of ATBCmder, matching the original Pascal application's visual style. The icons will be extracted from the original Lazarus codebase's action theme, ensuring pixel-perfect fidelity.

## Requirements

1. **Asset Copying**: Extract all PNG icon files from the original project's `pixmaps/dctheme/24x24/actions/` directory and place them into a new self-contained directory `src/atbcmder/resources/icons/`.
2. **QToolBar Integration**: Integrate a non-movable, non-floatable `QToolBar` at the top of the `MainWindow` (below the menu bar).
3. **Dynamic Icon Resolution**: Robustly load icons by looking up the configured `icon_name` (e.g. `edit-copy`) first, then falling back to `command_id` in lowercase (e.g. `cm_copy`), and finally checking a manual command-to-icon fallback mapping for known mismatches.
4. **Visibility Control**: Allow showing/hiding the main toolbar through a new checkable menu item "Show Toolbar" in the "Show" menu. Persist this setting inside the global ATBCmder XML configuration file.
5. **Action Dispatching**: Bind clicking toolbar buttons to the `CommandRegistry` to execute corresponding `cm_*` commands dynamically.

## Architecture & File Layout

```
src/atbcmder/
├── resources/
│   └── icons/                       # Extracted 24x24 PNG actions icons
├── ui/
│   ├── main_window.py               # Add QToolBar setup, menu toggle, item populate
│   └── utils.py [NEW]               # Shared UI helper functions (icon loader)
```

### Component Details

#### 1. Icon Loading Utility
A new module `src/atbcmder/ui/utils.py` will contain helper functions, specifically `get_action_icon`:

```python
from pathlib import Path
from PySide6.QtGui import QIcon

def get_action_icon(command_id: str, icon_name: str | None = None) -> QIcon:
    """
    Resolves and loads a QIcon from `src/atbcmder/resources/icons/`.
    Checks:
    1. icon_name + '.png' if icon_name is specified.
    2. command_id.lower() + '.png' if command_id is specified.
    3. Custom fallback map for common commands where naming differs (e.g. folder-new -> cm_makedir.png).
    4. Return empty QIcon or simple default fallback.
    """
```

#### 2. Main Window Toolbar Loading
In `MainWindow.__init__`, we will:
* Instantiate a `QToolBar` and add it to the top tool bar area.
* Load default configuration settings for toolbar visibility.
* Use `ToolbarManager` to retrieve the definitions for the `main` toolbar.
* Loop over items in the definition:
  * Separators: add separator.
  * Buttons: Retrieve command metadata from `CommandRegistry` to fetch the default tooltip and name, resolve the icon via `get_action_icon`, create a `QAction`, and connect its `triggered` signal to `self.command_registry.execute(cmd_id)`.

#### 3. Menu Bar Visibility Action
In `MainWindow._init_menu()` within the "Show" menu section:
* Add a checkable menu action "Show Toolbar" tied to `self.main_toolbar.setVisible`.
* Connect it to toggle option `ui -> toolbar_visible` in `self._cfg`.

## Verification & Testing Plan

### Automated Tests
* Validate `get_action_icon` works with both existing icons, nonexistent icons, and fallback mappings.
* Verify that the toolbar is successfully populated with actions based on `ToolbarManager` configurations in a mock window environment.

### Manual Verification
* Run the application and visually verify the toolbar under the menu bar.
* Check that clicking buttons correctly triggers their respective actions (e.g. Refresh, Copy, Edit, Search).
* Verify that hiding the toolbar via the "Show" menu makes it disappear, and showing it makes it reappear. Check that restarting the application respects the last saved visibility state.


---

