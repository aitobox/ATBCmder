<!-- Source: docs/superpowers/specs/2026-07-17-favorite-tabs-design.md -->

# Favorite Tabs — Design Spec

## Overview

Implement the "Favorite Tabs" feature, porting it from the original Double Commander.
A Favorite Tab set captures the **complete dual-panel tab layout** (left + right panel tabs)
as a single named snapshot that can be saved, loaded, renamed, deleted, and reordered.

**Key behaviors:**
- Save current left + right panel tabs as a named "Favorite Tab" set
- Load a Favorite Tab set to restore both panels simultaneously
- Manage saved sets via a dedicated Preferences page (rename, add, delete, sort)
- Access save/load via tab bar right-click context menu
- Store all Favorite Tab data inside the main `atbcmder.xml` config for easy import/export

## Current State

There is a **partial implementation** in `main_window.py` that:
- Saves/loads tabs as loose JSON files in `config_dir/tabs/` (not in the XML config)
- Only saves the **active panel's** tabs (not both panels)
- `cmd_ConfigFavoriteTabs` is a stub that shows a QMessageBox listing file names
- There is **no tab bar right-click context menu**
- There is **no Preferences page** for managing Favorite Tabs

This spec replaces that partial implementation entirely.

---

## 1. Data Model

### `FavoriteTabEntry`

Represents a single tab within a panel:

```python
@dataclass
class FavoriteTabEntry:
    """A single tab's state within a favorite tab set."""
    path: str                    # Absolute filesystem path
    lock_mode: str = "normal"    # "normal" | "locked" | "locked_with_subdirs" | "locked_no_nav"
```

### `FavoriteTabSet`

Represents a complete dual-panel tab layout:

```python
@dataclass
class FavoriteTabSet:
    """A named snapshot of both panels' tab layouts."""
    name: str                              # User-given display name
    left_tabs: list[FavoriteTabEntry]      # Left panel tabs (ordered)
    right_tabs: list[FavoriteTabEntry]     # Right panel tabs (ordered)
```

Both dataclasses live in a new module: `src/atbcmder/core/favorite_tabs.py`.

This module also provides a `FavoriteTabsManager` class that handles CRUD operations
on the config's `favorite_tabs` section:

```python
class FavoriteTabsManager:
    """Manages favorite tab sets in the Config singleton."""

    def list_sets(self) -> list[FavoriteTabSet]: ...
    def get_set(self, name: str) -> FavoriteTabSet | None: ...
    def add_set(self, fav: FavoriteTabSet) -> None: ...
    def remove_set(self, name: str) -> bool: ...
    def rename_set(self, old_name: str, new_name: str) -> bool: ...
    def update_set(self, fav: FavoriteTabSet) -> None: ...
    def reorder_sets(self, names: list[str]) -> None: ...
    def save(self) -> None: ...   # Persist to config
```

---

## 2. Config Storage (XML)

All favorite tab sets are stored inside the main `atbcmder.xml` under a top-level
`<favorite_tabs>` section.

### XML Structure

```xml
<atbcmder>
  <!-- ... other config sections ... -->
  <favorite_tabs>
    <last_loaded></last_loaded>
    <sets>
      <set>
        <name>Work Layout</name>
        <left>
          <tab>
            <path>/Users/me/projects</path>
            <lock_mode>normal</lock_mode>
          </tab>
          <tab>
            <path>/Users/me/docs</path>
            <lock_mode>locked</lock_mode>
          </tab>
        </left>
        <right>
          <tab>
            <path>/tmp</path>
            <lock_mode>normal</lock_mode>
          </tab>
        </right>
      </set>
      <set>
        <name>Home Layout</name>
        <left>
          <tab>
            <path>/Users/me</path>
            <lock_mode>normal</lock_mode>
          </tab>
        </left>
        <right>
          <tab>
            <path>/Users/me/Downloads</path>
            <lock_mode>normal</lock_mode>
          </tab>
        </right>
      </set>
    </sets>
  </favorite_tabs>
</atbcmder>
```

### Config Changes

Add `"favorite_tabs"` to `_DEFAULTS` in `config.py`:

```python
"favorite_tabs": {
    "last_loaded": "",
    "sets": [],
}
```

The `FavoriteTabsManager` reads/writes through `Config().get("favorite_tabs", ...)` and
`Config().set("favorite_tabs", ...)`, then calls `Config().save()`.

### Migration

On first run with the new code, check if `config_dir/tabs/*.json` files exist.
If so, import them into the XML config and log a message. The old JSON files
are left in place (not deleted) as a safety measure.

---

## 3. Preferences Page: "Favorite Tabs"

### File

New file: `src/atbcmder/ui/options/page_favorite_tabs.py`

### UI Layout (matching original DC screenshot)

```
+----------------------------------------------+----------------+
| Favorite Tabs list (reorder by drag & drop)  | [Rename]       |
|                                              | [Add...]       |
| ▸ Work Layout                                | [Delete...]    |
|   └─ Left: /Users/me/projects               | [Sort...]      |
|   └─ Left: /Users/me/docs                   |                |
|   └─ Right: /tmp                            |                |
|                                              |                |
| ▸ Home Layout                                |                |
|   └─ Left: /Users/me                        |                |
|   └─ Right: /Users/me/Downloads             |                |
|                                              |                |
+----------------------------------------------+----------------+
```

### Widget Structure

- `QTreeWidget` (left, ~70% width): Shows favorite tab sets as top-level items,
  with their tab paths as expandable children for preview.
  - Top-level items are **drag-and-drop reorderable** (within the list).
  - Children are read-only (shown for preview only).
  - Children are labeled: `Left: /path/to/dir` or `Right: /path/to/dir`
    with lock indicator if not "normal".

- Button panel (right, ~30% width):
  - **Rename** — Rename selected favorite tab set (inline edit or input dialog)
  - **Add...** — Save current tabs as a new Favorite Tab set (prompts for name)
  - **Delete...** — Delete selected set (with confirmation)
  - **Sort...** — Sort sets alphabetically by name

### Behavior

- `load_settings()`: Reads from `FavoriteTabsManager.list_sets()` and populates the tree.
- `save_settings()`: Reads the tree order and writes back via `FavoriteTabsManager`.
- Drag-and-drop reordering updates the tree widget; final order is persisted on save.
- Extends `BaseOptionsPage` with `page_title = "Favorite Tabs"`.

### Registration

Add to `options_dialog.py` after `TabsPage`:

```python
from .page_favorite_tabs import FavoriteTabsPage
self._add_page(FavoriteTabsPage(self))
```

---

## 4. Tab Bar Right-Click Context Menu

### Location

In `FilePanel.__init__()` (in `file_panel.py`), set:

```python
self.tab_widget.tabBar().setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
self.tab_widget.tabBar().customContextMenuRequested.connect(self._show_tab_bar_context_menu)
```

### Menu Structure (matching original DC screenshot)

```
─────────────────────────────────────────
  New Tab                        ⌘T
  Rename Tab
  Open Folder in a New Tab       ⌘⇧
─────────────────────────────────────────
  Close Tab                      ⌘W
  Close All Tabs
  Close Duplicate Tabs
─────────────────────────────────────────
  Tab options                    ▸
─────────────────────────────────────────
  Switch to Next Tab             ⌘→
  Switch to Previous Tab         ⌘←
─────────────────────────────────────────
  Save Tabs to File
  Load Tabs from File
  Save current tabs to a New Favorite Tabs
  Load tabs from Favorite Tabs  ▸  (submenu with saved set names)
─────────────────────────────────────────
  Configuration of folder tabs
  Configuration of Favorite Tabs
─────────────────────────────────────────
```

### Implementation

- `FilePanel._show_tab_bar_context_menu(pos: QPoint)` builds the QMenu.
- Actions delegate to the parent `MainWindow` command methods (accessed via
  `self.window()` or signal emission).
- "Load tabs from Favorite Tabs" shows a **submenu** listing all saved
  `FavoriteTabSet` names. Clicking one loads that set immediately.
- The tab index under the cursor is tracked so Close/Rename apply to the
  right-clicked tab.

---

## 5. Command Refactoring

### Methods to Refactor in `main_window.py`

All `cmd_*FavoriteTabs` methods switch from JSON file storage to `FavoriteTabsManager`:

| Method | Change |
|--------|--------|
| `cmd_SaveFavoriteTabs` | Save both panels via `FavoriteTabsManager.add_set()` |
| `cmd_LoadFavoriteTabs` | Load via `FavoriteTabsManager.get_set()`, restore both panels |
| `cmd_NextFavoriteTabs` | Cycle through `FavoriteTabsManager.list_sets()` |
| `cmd_PreviousFavoriteTabs` | Cycle backward through list |
| `cmd_ReloadFavoriteTabs` | Reload using `last_loaded` from config |
| `cmd_ResaveFavoriteTabs` | Overwrite current set via `FavoriteTabsManager.update_set()` |
| `cmd_ConfigFavoriteTabs` | Open Options dialog switched to "Favorite Tabs" page |

### Loading Behavior

When loading a Favorite Tab set:
1. Close all tabs in the left panel
2. Create new tabs from `left_tabs` list (restore path + lock_mode)
3. Close all tabs in the right panel
4. Create new tabs from `right_tabs` list (restore path + lock_mode)
5. Update `favorite_tabs.last_loaded` in config

### Helper: `_tabs_state_file`

Remove this method — no longer using filesystem-based storage.

---

## 6. Files Affected

### New Files
- `src/atbcmder/core/favorite_tabs.py` — Data model + `FavoriteTabsManager`
- `src/atbcmder/ui/options/page_favorite_tabs.py` — Preferences page
- `tests/test_favorite_tabs.py` — Unit tests for data model + manager

### Modified Files
- `src/atbcmder/core/config.py` — Add `favorite_tabs` to `_DEFAULTS`
- `src/atbcmder/ui/options/options_dialog.py` — Register `FavoriteTabsPage`
- `src/atbcmder/ui/file_panel.py` — Add tab bar context menu
- `src/atbcmder/ui/main_window.py` — Refactor all `cmd_*FavoriteTabs` methods

---

## 7. Testing Strategy

### Unit Tests (`test_favorite_tabs.py`)
- `FavoriteTabsManager` CRUD operations (add, get, remove, rename, reorder)
- Serialization round-trip: dataclass → config dict → dataclass
- Migration from JSON files to XML config
- Edge cases: duplicate names, empty sets, missing paths

### Integration Tests
- Save tabs from both panels → verify config contains correct data
- Load tabs → verify both panels are restored correctly
- Preferences page: add/rename/delete/sort operations

### Manual Verification
- Right-click tab bar → verify full context menu appears
- Preferences → Favorite Tabs page → verify tree shows saved sets
- Save → quit → relaunch → load → verify persistence
- Export/import config file → verify favorite tabs survive

---

## 8. Out of Scope

- Hierarchical folders/groups for organizing favorites (flat list only)
- Per-panel favorite tabs (always saves both panels)
- Keyboard shortcuts for favorite tab operations (can be added later via hotkey editor)
- Undo/redo for favorite tab management operations


---

