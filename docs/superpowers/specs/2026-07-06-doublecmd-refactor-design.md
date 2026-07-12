# Design Spec: Python + PySide6 Double Commander macOS Refactor

## 1. Project Overview & Scope
We are refactoring a dual-panel file manager written in Pascal, adapting it for macOS using Python and PySide6. The project consists of porting and aligning the functionality while keeping the existing UI structure, ensuring native macOS compatibility, high-fidelity shortcuts, and configuration persistence.

The source files of the Pascal version are in `src/` and the new Python codebase resides in `src/atbcmder/`.

### Architecture Directory Structure
```
src/atbcmder/
├── main.py                    # App entrypoint (macOS NSApplication configuration)
├── core/
│   ├── config.py              # XML configuration manager compatible with doublecmd.xml
│   ├── hotkeys.py             # Context-aware hotkey management system
│   ├── commands.py            # Global command registry for cm_* actions
│   ├── file_ops.py            # Complete file operations (Copy, Move, Delete, Wipe, Link, Permissions)
│   └── fs_model.py            # Data model supporting flat view, sorting, and filtering
├── ui/
│   ├── main_window.py         # Main container, coordinates command execution and panel layout
│   ├── file_panel.py          # Panel controller with drive bar, tabs, QuickSearch, QuickFilter
│   ├── viewer.py              # Integrated multi-mode file viewer (Text, Hex, Image)
│   ├── editor.py              # Integrated text editor
│   ├── options/               # Preferences pages (General, Colors, Fonts, Hotkeys, etc.)
│   │   ├── options_dialog.py
│   │   ├── page_general.py
│   │   └── page_hotkeys.py
│   └── dialogs.py             # Common action progress and prompt dialogs
└── platform/
    └── macos.py               # macOS specific system API helper methods
```

---

## 2. XML Configuration System
The Python application will read and write a `doublecmd.xml` configuration file compatible with the Pascal version.
- **Location:** `~/Library/Application Support/doublecmd/doublecmd.xml` (macOS default path)
- **Engine:** Python's standard `xml.etree.ElementTree`.
- **Properties Mapping:**
  - `<MainWindow>`: Geometry, maximize state, splitter position.
  - `<LeftPanel>` / `<RightPanel>`: Path history, column structures, sorting status, open tabs.
  - `<Colors>`: UI colors mapping.
  - `<Fonts>`: Typography settings for main view, editor, viewer, logs, and console.
  - `<Operations>`: Boolean flags for confirmation dialogs.
  - `<HotKeys>`: Saved custom keybindings grouped by contexts.
  - `<Tools>`: Executable paths for external helper applications.

---

## 3. Context-Aware Hotkeys & Commands
A flexible shortcuts framework is needed to route user interactions depending on active focus.

### Command Registry
All actions will be encapsulated in commands starting with `cm_` (e.g., `cm_Copy`, `cm_Delete`, `cm_Open`).
```python
class CommandRegistry:
    def register(self, name: str, handler: Callable[..., None]):
        ...
    def execute(self, name: str, *args, **kwargs):
        ...
```

### Context Isolation
Hotkeys are resolved per UI context to ensure focus-dependent behaviors:
- **`Main`**: Applies globally when main window is active (e.g., `F3` for view, `Cmd+,` for options).
- **`FilePanel`**: Evaluated when file lists are focused (e.g., `Space` to select, `Enter` to navigate).
- **`Viewer`/`Editor`**: Specific text navigation and editing shortcut layouts.

---

## 4. File Panel & File Operations Completion
We will fully implement the following core features:
- **QuickSearch:** Direct typing in the file view focuses/highlights matches dynamically.
- **QuickFilter:** Triggered by `/`, matches are dynamically filtered from the model.
- **Wipe (Secure Delete):** Multi-pass random data rewrite before deletion.
- **Drive/Volume Bar:** Volume selection dropdowns showing mount names and remaining space.
- **Space Calculation (`cm_CalculateSpace`):** Background recursive calculation with a cancellation model.
- **Attributes Editor (`cm_SetFileProperties`):** UI dialog updating timestamp, permissions (chmod/chown).

---

## 5. macOS Deep Integration
To make the application feel premium and native on macOS:
- **Top Menu Bar Integration:** Bind standard settings and about screens to the OS status bar menu.
- **QuickLook (`Space`):** Call `qlmanage -p` asynchronously.
- **Spotlight Search:** Interface within the Search Dialog using `mdfind`.
- **Trash Integration:** Move files to trash via `send2trash` package or `osascript`.
- **Key Mappings:** Standardize Command (`Cmd`) key mappings for standard shortcuts (`Cmd+C` / `Cmd+V` etc).

---

## 6. Implementation Stages
We will implement this refactoring sequentially across the following phases:
1. **Phase 1: XML Config Integration & Commands Registry.** Migrate configuration backend to XML format and build command dispatcher.
2. **Phase 2: Context Hotkeys System.** Implement key event dispatcher and tie commands to actions.
3. **Phase 3: File Ops Completion & Dialog UI.** Complete wipe, links, search, filtering, and calculate-space.
4. **Phase 4: macOS Integrations & Final Polish.** Integrate Apple QuickLook, Spotlight, Dock, Trash, and top menu configurations.
