# Chapter 9: Master Keyboard Shortcut Reference

ATBCmder is designed from the ground up as a keyboard-first file manager. Every file operation, directory jump, view transformation, and batch utility can be executed with zero mouse interaction.

To bridge orthodox Commander traditions with native Apple ergonomics, ATBCmder employs a **Dual-Matrix Keyboard Architecture**: every command can be invoked using either classic Commander function keys (`F1`–`F12`, `Insert`, numeric keypad) or native macOS modifier chords (`⌘` Command, `⌥` Option, `⇧` Shift, `⌃` Control).

---

## 1. The Dual-Matrix Philosophy & Key Notation

Whether you have twenty years of muscle memory from Total Commander and Norton Commander or you live entirely within native macOS Finder shortcuts, ATBCmder accommodates your reflexes out of the box without requiring manual remapping.

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                      DUAL-MATRIX KEYBOARD ENGINE                            │
├──────────────────────────────────────┬──────────────────────────────────────┤
│  CLASSIC COMMANDER PARADIGM          │  NATIVE macOS PARADIGM               │
│  • Function Key Centric (F1–F12)     │  • Modifier Chords (⌘, ⌥, ⇧, ⌃)      │
│  • Dedicated Keypad Marking (+, -, *)│  • Finder Parity (⌘C, ⌘V, ⌘⌫, ⏎)     │
│  • Zero-Modal Terminal Velocity      │  • Native Menu Bar Integration       │
│  Examples:                           │  Examples:                           │
│    F5        ➔ Copy Files            │    ⌘C ➔ ⌘V   ➔ Copy Files            │
│    F6        ➔ Move Files            │    ⌘C ➔ ⌥⌘V  ➔ Move Files            │
│    Shift+F4  ➔ Create Text File      │    ⇧F4       ➔ Create Text File      │
│    Ctrl+F    ➔ Find Files            │    ⌘F        ➔ Find Files            │
│    Alt+F7    ➔ Semantic Smart Filter │    ⌥F7       ➔ Semantic Smart Filter │
└──────────────────────────────────────┴──────────────────────────────────────┘
```

### Apple Keyboard Modifier Symbols

Throughout this guide and within ATBCmder's preferences dialogs, key combinations are represented using standard macOS typographical glyphs:

| Glyph | Modifier Name | Windows / PC Equivalent | Description |
| :---: | :--- | :--- | :--- |
| **`⌘`** | **Command** (`Cmd`) | `Win` / `Ctrl` | Primary macOS action modifier key. |
| **`⌥`** | **Option** (`Alt`) | `Alt` | Secondary modifier for alternate actions and special characters. |
| **`⇧`** | **Shift** | `Shift` | Extends selections, inverts actions, or activates capital modes. |
| **`⌃`** | **Control** (`Ctrl`) | `Ctrl` | Terminal control and classic commander chord modifier. |
| **`⎋`** | **Escape** (`Esc`) | `Esc` | Cancels operations, clears filters, or closes dialogs. |
| **`⏎`** | **Return** (`Enter`) | `Enter` | Executes actions, opens items, or commits dialog prompts. |
| **`⌫`** | **Delete / Backspace** | `Backspace` | Backward character delete or parent directory navigation. |
| **`⌦`** | **Forward Delete** | `Del` | Forward delete character or delete selected file. |
| **`⇥`** | **Tab** | `Tab` | Alternates focus between source and target panels. |
| **`⇞`** | **Page Up** | `PgUp` | Scrolls panel listing up by one window viewport. |
| **`⇟`** | **Page Down** | `PgDn` | Scrolls panel listing down by one window viewport. |

---

## 2. macOS Function (`Fn`) Key Guidance

> [!IMPORTANT]
> ### How to Use Function Keys on Mac Keyboards
>
> By default, Apple keyboards (including built-in MacBook keyboards, Magic Keyboards, and Touch Bar Macs) assign the top physical row (`F1` through `F12`) to hardware controls such as display brightness, Mission Control, Spotlight, Dictation, media playback, and speaker volume.
>
> Because classic Commander workflows rely heavily on `F1`–`F12`, you have two options:
>
> #### Method A: Hold the `Fn` Key Chord (Default Out-of-the-Box)
> Hold the physical **`Fn`** key (or Globe 🌐 key) located in the lower-left corner of your Mac keyboard while pressing any function key:
>
> * **`Fn + F3`**: View file in Lister
> * **`Fn + F4`**: Edit file
> * **`Fn + F5`**: Copy files to target panel
> * **`Fn + F6`**: Move files to target panel
> * **`Fn + F7`**: Create new directory
> * **`Fn + F8`**: Delete files
> * **`Fn + Shift + F4`**: Create and edit new text file
> * **`Fn + Alt + F7`**: Focus Semantic Smart Filter (`cm_SemanticFilter`)
> * **`⌘F` / `⌃F`**: Open File Search (`cm_Search`)
>
> #### Method B: Enable "Standard Function Keys" in macOS Settings (Recommended)
> If you use ATBCmder regularly, switch your function row so that pressing `F1`–`F12` triggers function commands directly, while holding `Fn` triggers brightness and volume adjustments:
>
> 1. **macOS 13 Ventura, macOS 14 Sonoma, macOS 15 Sequoia**:
>    - Open ** Apple Menu ➔ System Settings...**
>    - In the left sidebar, select **Keyboard**.
>    - Click the **Keyboard Shortcuts...** button.
>    - In the dialog sidebar, select **Function Keys**.
>    - Toggle **"Use F1, F2, etc. keys as standard function keys"** to **ON**.
>    - Click **Done**.
>
> 2. **macOS 12 Monterey & macOS 11 Big Sur**:
>    - Open ** Apple Menu ➔ System Preferences... ➔ Keyboard**.
>    - In the **Keyboard** tab, check the box labeled **"Use F1, F2, etc. keys as standard function keys"**.
>
> #### MacBook Pro Models with Touch Bar
>
> * Hold the physical **`Fn`** key at the bottom left to instantly display the virtual `F1`–`F12` row on the Touch Bar.
> * Alternatively, configure **System Settings ➔ Keyboard ➔ Touch Bar Settings...** and set **"Touch Bar shows"** to **"F1, F2, etc. Keys"** when ATBCmder is the active frontmost application.
>
> #### Compact Keyboards Without a Dedicated Function Row
>
> * If you are using a 60% or 65% mechanical keyboard without dedicated `F` keys, you do not need to contort your fingers. Use ATBCmder's native macOS modifier chords (`⌘C`, `⌥⌘V`, `⇧⌘N`, `⌘⌫`, `⌥⏎`) which provide 100% operational parity.

---

## 3. Context-Scoped Shortcut Architecture

To prevent hotkey collisions between different application areas (for example, searching inside the main file list versus searching inside a text file viewer), ATBCmder segments all shortcuts into distinct hierarchical contexts:

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                          APPLICATION SCOPE: Main                            │
│  Global commands, panel navigation, window management, toolbar, power tools │
├───────────────────────────────┬─────────────────────────────────────────────┤
│  PANEL SCOPE: FilePanel       │  MODAL TOOLS SCOPES                         │
│  Active during directory      │  • Viewer      (Lister preview window)      │
│  table and thumbnail browsing │  • Editor      (Built-in code editor)       │
│  (marking, range selection,   │  • Differ      (Side-by-side diff viewer)   │
│  inline editing, space count) │  • FindFiles   (Multi-threaded file search) │
│                               │  • MultiRename (Batch rename engine)        │
└───────────────────────────────┴─────────────────────────────────────────────┘
```

When you press a key chord, the **`HotkeyManager`** engine:

1. Evaluates the active focused context (e.g., `Viewer` or `FilePanel`).
2. If an exact binding matches, the associated `cm_*` command executes immediately.
3. If no binding exists in the local context, the keystroke falls back gracefully to the `Main` context.
4. If still unbound, standard text editing or system keystroke handling takes over.

---

## 4. Master Categorized Dual-Matrix Tables

The following reference tables document ATBCmder's commands and default keybindings from `CommandRegistry`, categorized by functional workflow. Commands marked `*(Planned / Stub)*` are registered in `CommandRegistry` (`status="stub"`) and do not yet execute an action; commands without a default shortcut can be bound to any key chord in **Preferences ➔ Hotkeys**.

*(Note: In ATBCmder's cross-platform Qt key notation, `Ctrl+...` maps to `⌘` Command on macOS and `Ctrl+...` on Windows/Linux, while `Meta+...` maps to `⌃` Control on macOS.)*

### 4.1 File Operations

File operations form the backbone of daily work. Every operation defaults to the **Source ➔ Target** paradigm: items selected in the active panel are processed into the directory open in the inactive opposite panel.

| Command ID | Description | Primary macOS Shortcut (with ⌘/⌥/⇧/⌃ glyphs) | Classic Commander Shortcut (with Fn keys) | Context |
| :--- | :--- | :---: | :---: | :---: |
| `cm_View` | View file using Universal Lister (read-only preview) | `F3` / `⇧F3` (`Fn+F3`) | `F3` / `Shift+F3` | Main |
| `cm_Edit` | Open file in built-in text editor | `F4` (`Fn+F4`) | `F4` | Main |
| `cm_EditNew` | Create and immediately edit a new text file | `⇧F4` (`Fn+Shift+F4`) | `Shift+F4` | Main |
| `cm_Copy` | Copy selected files from active to target panel | `F5` *(or `⌘C` ➔ `⌘V` clipboard)* | `F5` | Main |
| `cm_CopySamePanel` | Duplicate/clone selected file within same directory | `⇧F5` (`Fn+Shift+F5`) | `Shift+F5` | Main |
| `cm_Move` | Move selected files from active to target panel | `F6` *(or `⌘C` ➔ `⌥⌘V` clipboard move)* | `F6` | Main |
| `cm_RenameOnly` | Quick inline rename of file under cursor | `F2` / `⇧F6` | `F2` / `Shift+F6` | Main |
| `cm_Rename` | Rename selected file in-place (alias) | *(Toolbar / Command ID)* | *(No default shortcut)* | Main |
| `cm_MkDir` | Create a new directory / folder | `F7` (`Fn+F7`) | `F7` | Main |
| `cm_Delete` | Delete selected items to macOS Trash (`⇧⌦` bypasses Trash) | `F8` / `⌦` *(Forward Delete)* / `⇧⌦` | `F8` / `Delete` / `Shift+Delete` | Main |
| `cm_Wipe` | Securely delete files (bypass Trash permanently) | `⌥⌦` (`⌥Fn+⌫`) | `Alt+Delete` | FilePanel |
| `cm_Open` | Open file with default app, enter directory, or browse archive (`vfs://`) | `⏎` *(Return / Enter)* | `Enter` | Main |
| `cm_SetFileProperties` | Inspect & edit file metadata, dates, and UNIX permissions | `⌥⏎` *(Option+Return)* | `Alt+Enter` | Main |
| `cm_CountDirContent` | Calculate byte size of directory under cursor | `⌥⇧⏎` *(Option+Shift+Return)* | `Alt+Shift+Return` / `Alt+Shift+Enter` | FilePanel |
| `cm_CalculateSpace` | Calculate total size of all selected directories | `⌘L` | `Ctrl+L` | Main |
| `cm_SymLink` | Create symbolic link in target panel | *(Menu: File ➔ Create Symbolic Link...)* | *(No default shortcut)* | Main |
| `cm_HardLink` | Create filesystem hard link in target panel | *(Menu: File ➔ Create Hard Link...)* | *(No default shortcut)* | Main |
| `cm_PackFiles` | Pack / compress selected files into archive (`.zip`, `.tar`, `.7z`) | `⌥F5` | `Alt+F5` | Main |
| `cm_ExtractFiles` | Extract archive contents directly into target panel | `⌥F9` | `Alt+F9` | Main |
| `cm_ArchiveView` | *(Planned / Stub — press `Enter` / `cm_Open` on an archive to browse `vfs://`)* | *(No default shortcut)* | *(No default shortcut)* | Main |
| `cm_CompareContents` | Compare contents of two selected files | *(Menu: File ➔ Compare by Contents)* | *(No default shortcut; see `cm_CompareFiles`)* | Main |

---

### 4.2 Selection & Marking

Orthodox file managers excel at rapid multi-file selection. ATBCmder allows selecting individual items, wildcard patterns, extension groups, or continuous blocks without using a mouse.

| Command ID | Description | Primary macOS Shortcut (with ⌘/⌥/⇧/⌃ glyphs) | Classic Commander Shortcut (with Fn keys) | Context |
| :--- | :--- | :---: | :---: | :---: |
| `cm_MarkMarkAll` | Select all files and folders in active panel | `⌘A` / `⌃A` / `⌘+` | `Ctrl+A` / `Ctrl+Num+` | Main |
| `cm_MarkUnmarkAll` | Deselect all files and folders in active panel | `⇧⌘A` / `⌃⇧A` / `⌘-` | `Ctrl+Shift+A` / `Ctrl+Num-` | Main |
| `cm_MarkInvert` | Invert current selection state in active panel | `*` *(Asterisk / `Num*`)* | `Num*` *(Keypad `*`)* | FilePanel |
| `cm_MarkPlus` | Select group matching wildcard pattern (e.g. `*.ts`) | `+` *(Plus / `Num+`)* | `Num+` *(Keypad `+`)* | FilePanel |
| `cm_MarkMinus` | Deselect group matching wildcard pattern (e.g. `*.log`) | `-` *(Minus / `Num-`)* | `Num-` *(Keypad `-`)* | FilePanel |
| `cm_MarkCurrentExtension` | Select all files sharing cursor's file extension | `⇧+` *(Shift+Plus)* | `Shift+Num+` | Main |
| `cm_UnmarkCurrentExtension` | Deselect all files sharing cursor's file extension *(note `cm_UnmarkCurrentExt` is an unused stub)* | *(Menu: Mark ➔ Deselect Matching Extension)* | *(No default shortcut)* | Main |
| `cm_MarkCurrentName` | Select all files sharing cursor's base filename | *(Menu: Mark ➔ Select All with Same Name)* | *(No default shortcut)* | Main |
| `cm_SelectOrDeselectFile` | Toggle item selection and advance cursor down | `Space` | `Space` / `Insert` | FilePanel |
| `Shift+Up / Shift+Down` | Expand or contract continuous selection range | `⇧↑` / `⇧↓` | `Shift+↑` / `Shift+↓` | FilePanel |
| `Shift+PageUp / Shift+PageDown` | Expand continuous selection by full viewport page | `⇧⇞` / `⇧⇟` | `Shift+PgUp` / `Shift+PgDn` | FilePanel |
| `cm_ClearAll` | Clear all selection marks | *(Command ID)* | *(No default shortcut)* | Main |
| `cm_CopyToClipboard` | Copy selected files to macOS system clipboard | `⌘C` / `⌃C` | `Ctrl+C` | Main |
| `cm_CutToClipboard` | Cut selected files to macOS system clipboard | `⌘X` / `⌃X` | `Ctrl+X` | Main |
| `cm_PasteFromClipboard` | Paste files from clipboard into active directory | `⌘V` / `⌃V` | `Ctrl+V` | Main |
| `cm_PasteAsMove` | Paste files from clipboard as a Move operation | `⌥⌘V` / `⌃⌥V` | `Ctrl+Alt+V` | Main |
| `cm_CopyNamesToClip` | Copy filename(s) only to clipboard | `⇧⌘X` | `Ctrl+Shift+X` | Main |
| `cm_CopyFullNamesToClip` | Copy full absolute path(s) to clipboard | `⇧⌘C` | `Ctrl+Shift+C` | Main |
| `cm_CompareDirectories` | Mark files that exist in one panel but not the other | *(Menu: Mark ➔ Compare Directories)* | *(No default shortcut)* | Main |

---

### 4.3 Panel Navigation & Bookmarks

Effortlessly move across folders, local volumes, network mounts, and browsing history.

| Command ID | Description | Primary macOS Shortcut (with ⌘/⌥/⇧/⌃ glyphs) | Classic Commander Shortcut (with Fn keys) | Context |
| :--- | :--- | :---: | :---: | :---: |
| `cm_FocusSwap` / `cm_SwitchPanel` | Alternate keyboard focus between left & right panels | `⇥` *(Tab)* | `Tab` | Main |
| `cm_Refresh` | Refresh / reread active directory contents | `⌘R` / `F9` *(Footer button)* | `Ctrl+R` | Main |
| `cm_ChangeDirToParent` | Navigate up to parent directory (`..`) | `⌘↑` / `⌘⇞` / `⌫` *(Backspace)* | `Backspace` / `Ctrl+PgUp` / `Ctrl+Up` | Main |
| `cm_ChangeDirToRoot` | Jump directly to filesystem root (`/`) | `⌘\` | `Ctrl+\` | Main |
| `cm_GoToRoot` | Jump directly to filesystem root (`/`) | `\` | `\` | Main |
| `cm_ChangeDirToHome` | Jump directly to user's home folder (`~`) | `⇧⌘Home` (`⇧⌘Fn+←`) | `Ctrl+Shift+Home` | FilePanel |
| `cm_GoToHome` | Jump directly to user's home folder (`~`) | `⌥Home` (`⌥Fn+←`) | `Alt+Home` | Main |
| `cm_EditPath` | Enter full path and go (switch path bar to inline text input) | `⇧⌘G` | `Ctrl+Shift+G` | Main |
| `cm_ViewHistoryPrev` | Navigate back in directory browsing history | `⌘[` / `⌥←` | `Alt+Left` / `Ctrl+[` | Main |
| `cm_ViewHistoryNext` | Navigate forward in directory browsing history | `⌘]` / `⌥→` | `Alt+Right` / `Ctrl+]` | Main |
| `cm_ViewHistoryPrev` / `Next` | Trackpad swipe back/forward in directory history (toggle in File Views) | Two-finger swipe ← / → | — | FilePanel |
| `cm_DirHistory` | Open interactive directory history dropdown menu | `⌥↓` / `⌘↓` *(in table `⌥↓` opens history)* | `Alt+Down` / `Ctrl+Down` | Main |
| `cm_Drives` | Open drive and mounted volume selector popup | `⌥D` | `Alt+D` | Main |
| `cm_LeftOpenDrives` | Open drive selection menu for Left panel | `⌥F1` | `Alt+F1` | Main |
| `cm_RightOpenDrives` | Open drive selection menu for Right panel | `⌥F2` | `Alt+F2` | Main |
| `cm_Exchange` | Swap left and right panels (directories, tabs, states) | `⌘U` | `Ctrl+U` | Main |
| `cm_TargetEqualSource` | Set inactive panel directory to match active directory | `⌥Z` / `⌘←` / `⌘→` | `Alt+Z` / `Ctrl+Left` / `Ctrl+Right` | Main |
| `cm_SyncSlaveDir` | *(Planned / Stub — not yet active)* | *(No default shortcut)* | *(No default shortcut)* | Main |
| `cm_DirHotList` | Open Directory Hotlist / Bookmarks menu | `⌘D` | `Ctrl+D` | Main |
| `cm_ConfigDirHotList` | Open Directory Hotlist configuration dialog | `⌥⌘D` | `Ctrl+Alt+D` | Main |
| `cm_GoToFirst` | Jump cursor to first item in active panel | `Fn+←` *(Home)* | `Home` | Main |
| `cm_GoToLast` | Jump cursor to last item in active panel | `Fn+→` *(End)* / `⌘↓` *(in table)* | `End` | Main |
| `PageUp / PageDown` | Scroll active panel up or down by one full viewport | `⇞` *(Fn+↑)* / `⇟` *(Fn+↓)* | `PageUp` / `PageDown` | FilePanel |

---

### 4.4 View Modes & Sorting

Switch seamlessly between compact lists, detailed metadata columns, visual thumbnail grids, recursive directory flattening, and synchronized tree views.

| Command ID | Description | Primary macOS Shortcut (with ⌘/⌥/⇧/⌃ glyphs) | Classic Commander Shortcut (with Fn keys) | Context |
| :--- | :--- | :---: | :---: | :---: |
| `cm_BriefView` | Switch to Brief View (multi-column compact names) | `⌘F1` | `Ctrl+F1` | Main |
| `cm_ColumnsView` | Switch to Columns / Details View (name, size, date, perms) | `⌘F2` | `Ctrl+F2` | Main |
| `cm_ThumbnailsView` | Switch to Thumbnails Grid View (images, media, PDFs) | `⇧⌘F1` | `Ctrl+Shift+F1` | Main |
| `cm_FlatView` | Toggle Flat / Branch View (recursive directory listing) | `⌘B` | `Ctrl+B` | Main |
| `cm_FlatViewSel` | Flat / Branch View of selected directories only | `⇧⌘B` | `Ctrl+Shift+B` | Main |
| `cm_TreeView` | Tree View (Replace active panel with directory tree) | `⇧⌘F8` | `Ctrl+Shift+F8` | Main |
| `cm_TreeViewSplit` | Tree View (Split panel: tree left, files right) | *(Menu: Show ➔ Tree View (Split))* | *(No default shortcut)* | Main |
| `cm_TreeViewBoth` | Tree View (Both panels show split directory trees) | *(Menu: Show ➔ Tree View (Both Panels))* | *(No default shortcut)* | Main |
| `cm_QuickView` | Toggle Quick View panel (live preview in opposite panel) | `⌃Q` *(Control+Q)* | `Meta+Q` | Main |
| `cm_SortByName` | Sort items by Name (toggle ascending / descending) | `⌘F3` | `Ctrl+F3` | Main |
| `cm_SortByExt` | Sort items by Extension | `⌘F4` | `Ctrl+F4` | Main |
| `cm_SortByDate` | Sort items by Modification Date/Time | `⌘F5` | `Ctrl+F5` | Main |
| `cm_SortBySize` | Sort items by File Size | `⌘F6` | `Ctrl+F6` | Main |
| `cm_SortByAttr` | Sort items by UNIX Attributes / Permissions | *(Menu: Show ➔ Sort by Attributes)* | *(No default shortcut)* | Main |
| `cm_ShowHiddenFiles` | Toggle visibility of hidden files (`.` dotfiles) | `⌘H` | `Ctrl+H` | Main |
| `cm_ShowSysFiles` | Toggle visibility of macOS system & protected files | `⌘.` / `⇧⌘.` | `Ctrl+.` / `Ctrl+Shift+.` | Main |
| `cm_QuickSearch` | Open in-panel Quick Search bar (type letters to filter) | `⌘S` *(or letter typing)* | `Ctrl+S` / *(Letter typing)* | Main |
| `cm_SemanticFilter` | Open Natural Language Semantic Smart Filter bar | `⌥F7` | `Alt+F7` | Main |
| `cm_HorizontalFilePanels` | Toggle horizontal dual-panel layout (stacked vertically) | `⇧⌘H` | `Ctrl+Shift+H` | Main |
| `cm_SrcAllFiles` | Show All Files (clear active extension mask & quick filter) | `⌘F10` | `Ctrl+F10` | Main |
| `cm_SrcUserDef` | Show Custom Files / Filter by Extension Mask (`*.py;*.md`) | `⌘F11` | `Ctrl+F11` | Main |

---

### 4.5 Tabs & Window Management

ATBCmder allows opening unlimited tabs in either panel, locking favorite working locations, and managing dual-panel multi-tab sessions.

| Command ID | Description | Primary macOS Shortcut (with ⌘/⌥/⇧/⌃ glyphs) | Classic Commander Shortcut (with Fn keys) | Context |
| :--- | :--- | :---: | :---: | :---: |
| `cm_NewTab` | Open new folder tab in active panel | `⌘T` | `Ctrl+T` | Main |
| `cm_CloseTab` | Close currently active folder tab | `⌘W` | `Ctrl+W` | Main |
| `cm_NextTab` / `cm_NextTabCtrl` | Switch to next tab on the right | `⌃⇥` *(Ctrl+Tab)* / `⌘⇥` | `Ctrl+Tab` / `Meta+Tab` | Main |
| `cm_PrevTab` / `cm_PrevTabCtrl` | Switch to previous tab on the left | `⌃⇧⇥` *(Ctrl+Shift+Tab)* / `⌘⇧⇥` | `Ctrl+Shift+Tab` / `Meta+Shift+Tab` | Main |
| `cm_ShowTabsList` | Show popup menu of all open tabs in active panel | `⇧⌘L` | `Ctrl+Shift+L` | Main |
| `cm_ToggleLockTab` | Lock / unlock active folder tab (`*` indicator) | `⌘K` | `Ctrl+K` | Main |
| `cm_SetTabOptionLock` | Lock this tab (freeze path, opens child folders in adjacent tabs; shows dynamic `⌘K` hint in macOS context menu) | *(Tabs / Context Menu)* | — | Main |
| `cm_SetTabOptionLockWithSubdirs` | Lock tab with subdirs allowed (resets back to base path on switch; visible shortcuts in macOS context menu) | *(Tabs / Context Menu)* | — | Main |
| `cm_SetTabOptionNormal` | Unlock tab (restore default unlocked navigation behavior; shows dynamic `⌘K` hint in macOS context menu) | *(Tabs / Context Menu)* | — | Main |
| `cm_CloseAllTabs` | Close all tabs in active panel except the last one | *(Menu: Tabs ➔ Close All Tabs)* | *(No default shortcut)* | Main |
| `cm_CloseOtherTabs` | Close all tabs other than the clicked tab *(Tab Context Menu works; `cm_CloseOtherTabs` is a registry stub)* | *(Tab Context Menu: Close Other Tabs)* | *(No default shortcut)* | Main |
| `cm_Duplicatetab` | *(Planned / Stub — double-click empty tab bar space to duplicate)* | *(No default shortcut)* | *(No default shortcut)* | Main |
| `cm_MoveTabLeft` | Move active tab one position to the left | *(Command ID)* | *(No default shortcut)* | Main |
| `cm_MoveTabRight` | Move active tab one position to the right | *(Command ID)* | *(No default shortcut)* | Main |
| `cm_CopyAllTabsToOpposite` | Clone all active panel tabs into opposite panel | *(Menu: Tabs ➔ Copy All Tabs to Opposite Panel)* | *(No default shortcut)* | Main |
| `cm_CopyTabToOtherPanel` | *(Planned / Stub — use `cm_CopyAllTabsToOpposite`)* | *(No default shortcut)* | *(No default shortcut)* | Main |
| `cm_SaveTabs` | Save current tab layout to file *(note `cm_SaveTab` is a stub)* | *(Menu: Tabs ➔ Save Tabs to File)* | *(No default shortcut)* | Main |
| `cm_LoadTabs` | Restore saved tab layout from file *(note `cm_LoadTab` is a stub)* | *(Menu: Tabs ➔ Load Tabs from File)* | *(No default shortcut)* | Main |
| `cm_SaveFavoriteTabs` | Save current tabs to a New Favorite Tabs | `⇧⌘D` / `⌃⇧D` | `Ctrl+Shift+D` | Main |
| `cm_ConfigFavoriteTabs` | Configure Favorite Tab sets and persistent workspaces *(note `cm_OptionsFavorites` is a stub)* | *(Menu: Favorites ➔ Configuration of Favorite Tabs)* | *(No default shortcut)* | Main |
| `cm_FullScreen` | Toggle full screen application window | `F11` | `F11` | Main |

---

### 4.6 Power Tools & Utilities

Launch advanced automation tools, batch utilities, and embedded system tools directly from keyboard chords.

| Command ID | Description | Primary macOS Shortcut (with ⌘/⌥/⇧/⌃ glyphs) | Classic Commander Shortcut (with Fn keys) | Context |
| :--- | :--- | :---: | :---: | :---: |
| `cm_Search` / `cm_FileSearch` | Open Advanced Multi-Filter Search Dialog | `⌘F` / `⌃F` | `Ctrl+F` | Main |
| `cm_CompareFiles` / `cm_FileDiff` | Open Side-by-Side Visual File Difference Viewer | `⌃⇧F12` *(Control+Shift+F12)* | `Meta+Shift+F12` | Main |
| `cm_SyncDirs` | Open Two-Way Directory Synchronization Tool | `⇧F12` | `Shift+F12` | Main |
| `cm_MultiRename` | Open Batch Multi-Rename Tool (RegEx & tokens) | `⌘M` | `Ctrl+M` | Main |
| `cm_Split` | Split large file into uniform chunk segments | `⌥F6` | `Alt+F6` | Main |
| `cm_Combine` / `cm_FileLinker` | Combine split numbered segments back into original file | *(Menu: File ➔ Combine Files...)* | *(No default shortcut)* | Main |
| `cm_CalculateChecksum` | Calculate cryptographic hash (MD5, SHA-1, SHA-256, SHA-512) | *(Menu: File ➔ Calculate Checksum...)* | *(No default shortcut)* | Main |
| `cm_VerifyChecksum` | Verify files against checksum file (`.md5`, `.sha256`) | *(Menu: File ➔ Verify Checksum...)* | *(No default shortcut)* | Main |
| `cm_RunTerm` | Launch system Terminal at active panel directory | `⌘J` | `Ctrl+J` | Main |
| `cm_FocusCmdLine` | Shift keyboard focus directly to bottom command line | `⇧F2` | `Shift+F2` | Main |
| `cm_ShowCmdLineHistory` | Open history dropdown of past shell commands | `⌥F8` | `Alt+F8` | Main |
| `cm_AddPathToCmdLine` | Append active directory path to command line | `⌘P` | `Ctrl+P` | Main |
| `cm_ShowCommandLine` | *(Planned / Stub — use `cm_VisSemanticCommand` via Show ➔ Show/Hide Semantic Command)* | *(No default shortcut)* | *(No default shortcut)* | Main |
| `cm_DiskBenchmark` | *(Planned / Stub — not yet active; storage drive read/write benchmark)* | *(No default shortcut)* | *(No default shortcut)* | Main |
| `cm_VisSemanticCommand` | Open Semantic Search & Natural Language Command Bar | `/` *(in FilePanel)* / *(Menu: Show ➔ Show/Hide Semantic Command)* | `/` *(in FilePanel)* | Main |

---

### 4.7 Integrated System Tools

Monitor operating system performance, analyze directory storage with treemaps, safely purge system caches, and perform deep application uninstallation.

| Command ID | Description | Primary macOS Shortcut (with ⌘/⌥/⇧/⌃ glyphs) | Classic Commander Shortcut (with Fn keys) | Context |
| :--- | :--- | :---: | :---: | :---: |
| `cm_SystemStatus` | Open System Status & Diagnostics Monitor | `⇧⌘M` / `⌃⇧M` | `Ctrl+Shift+M` | Main |
| `cm_DiskUsageAnalyzer` | Open Disk Usage Analyzer (Tree + Treemap) | *(Menu: Tools ➔ Disk Usage Analyzer...)* | *(No default shortcut)* | Main |
| `cm_RecentChanges` | Open Recent File & Folder Changes Tool | *(Menu: Tools ➔ View Recently Modified Files/Folders...)* | *(No default shortcut)* | Main |
| `cm_CleanSystem` | Open Safe Two-Stage System Cleaner | *(Menu: Tools ➔ Clean System...)* | *(No default shortcut)* | Main |
| `cm_UninstallApp` | Open Deep Application Uninstaller | `⇧⌘U` / `⌃⇧U` | `Ctrl+Shift+U` | Main |

---

### 4.8 System, Configuration & Help

Access application preferences, configuration management, software updates, and user documentation.

| Command ID | Description | Primary macOS Shortcut (with ⌘/⌥/⇧/⌃ glyphs) | Classic Commander Shortcut (with Fn keys) | Context |
| :--- | :--- | :---: | :---: | :---: |
| `cm_Options` | Open Application Preferences / Settings Dialog | `⌘,` | `Ctrl+,` | Main |
| `cm_HelpContents` / `cm_HelpIndex` | Open Interactive User Documentation & Guide | `F1` / *(Menu: Help ➔ Contents)* | `F1` | Main |
| `cm_Tutorial` | Launch 32-step Interactive Onboarding Tutorial | *(Menu: Help ➔ Interactive Tutorial...)* | *(No default shortcut)* | Main |
| `cm_Keyboard` | Open Hotkeys Configuration Page *(note `cm_HelpKeyboard` is a stub)* | *(Menu: Help ➔ Keyboard)* | *(No default shortcut)* | Main |
| `cm_GrantFilesystemAccess` | Open macOS App Sandbox & Full Disk Access Onboarding Assistant | *(Menu: Configuration ➔ Grant Filesystem Access)* | *(No default shortcut)* | Main |
| `*(Global System Hotkey)*` | Show / hide ATBCmder window from system tray (`ui.global_hotkey`) | `⌘⌥H` | `Ctrl+Alt+H` | System (Carbon) |
| `cm_Exit` | Quit / Exit ATBCmder | `F10` / `⌥F4` / `⌥X` *(plus macOS `⌘Q`)* | `F10` / `Alt+F4` / `Alt+X` | Main |
| `cm_About` | Display ATBCmder version, license, and credits | *(Menu: Help ➔ About)* | *(No default shortcut)* | Main |
| `cm_OpenConfigDirectory` | Reveal configuration folder (`atbcmder.xml`) in panel | *(Menu: Configuration ➔ Open Configuration Directory)* | *(No default shortcut)* | Main |
| `cm_ExportConfiguration` | Export all preferences to portable ZIP bundle | *(Menu: Configuration ➔ Export Configuration...)* | *(No default shortcut)* | Main |
| `cm_ImportConfiguration` | Import preferences from portable ZIP bundle | *(Menu: Configuration ➔ Import Configuration...)* | *(No default shortcut)* | Main |
| `cm_CheckForUpdates` / `cm_CheckForUpdate` | Check for application software updates *(excluded in App Store builds)* | *(Menu: Help ➔ Check for Updates)* | *(No default shortcut)* | Main |

---

## 5. Modal Tool Context Shortcuts

When opening specialized tools such as Universal Lister, the built-in text editor, the side-by-side differ, or batch dialogs, ATBCmder activates context-specific keymaps. These shortcuts operate directly within each tool window rather than through global application-wide `cm_*` registry commands.

### 5.1 Universal Lister (`Viewer` Context)

Active when previewing documents, text, code, images, audio, video, or raw hex bytes.

| Action / Feature | Description | Primary macOS Shortcut (with ⌘/⌥/⇧/⌃ glyphs) | Classic Commander Shortcut | Context |
| :--- | :--- | :---: | :---: | :---: |
| Plain Text Mode | Switch to Plain Text mode | `1` / `⌘1` | `1` / `Ctrl+1` | Viewer |
| Raw Hex Mode | Switch to Raw Hex byte inspection mode | `2` / `⌘2` | `2` / `Ctrl+2` | Viewer |
| Toggle Wrap | Toggle line wrapping on / off | `⌥W` | `Alt+W` | Viewer |
| Line Numbers | Toggle editor/viewer line numbers | `⌥L` | `Alt+L` | Viewer |
| Toggle Tail Mode | Follow appended output (log tailing) | `F5` | `F5` | Viewer |
| Toggle Caret | Toggle visible text cursor caret | `F6` | `F6` | Viewer |
| Find Text | Find text within document | `⌘F` | `Ctrl+F` | Viewer |
| Find Next | Jump to next search match | `F3` | `F3` | Viewer |
| Find Previous | Jump to previous search match | `⇧F3` | `Shift+F3` | Viewer |
| Go to Line | Jump to a specific line number | `⌘G` | `Ctrl+G` | Viewer |
| Open with System App | Open current file in default system app | `⌘O` | `Ctrl+O` | Viewer |
| Zoom In | Zoom in text, image, or PDF | `⌘+` | `Ctrl++` | Viewer |
| Zoom Out | Zoom out text, image, or PDF | `⌘-` | `Ctrl+-` | Viewer |
| Reset Zoom | Reset zoom level to 100% | `⌘0` | `Ctrl+0` | Viewer |
| Full Screen | Toggle full screen viewing mode | `F11` / `⌥⏎` | `F11` / `Alt+Enter` | Viewer |
| Next / Previous File | Switch to next or previous file in folder | `N` / `P` | `N` / `P` | Viewer |
| Close Viewer | Close Lister viewer window | `⎋` *(Esc)* | `Escape` | Viewer |

> [!NOTE]
> When previewing audio or video inside Universal Lister's embedded media panel, `Space` / `K` also toggles playback, `Left`/`Right` seeks, and `F` / `⌥⏎` toggles fullscreen.

---

### 5.2 Built-in Text Editor (`Editor` Context)

Active when creating or modifying text and source code files. Uses platform `StandardKey` bindings plus editor toggles.

| Action / Feature | Description | Primary macOS Shortcut (with ⌘/⌥/⇧/⌃ glyphs) | Classic Commander Shortcut | Context |
| :--- | :--- | :---: | :---: | :---: |
| Save File | Save modified file to disk | `⌘S` | `Ctrl+S` | Editor |
| Save File As | Prompt for target directory and new file name | `⇧⌘S` | `Ctrl+Shift+S` | Editor |
| Reload File | Discard unsaved changes and reload from disk | `⌘R` / `F5` | `Ctrl+R` / `F5` | Editor |
| Find Text | Find text in editor document | `⌘F` | `Ctrl+F` | Editor |
| Replace Text | Find and replace text in document | `⌥⌘F` | `Ctrl+H` | Editor |
| Find Next | Jump to next search match | `F3` *(macOS `⌘G` via StandardKey)* | `F3` | Editor |
| Find Previous | Jump to previous search match | `⇧F3` *(macOS `⇧⌘G` via StandardKey)* | `Shift+F3` | Editor |
| Go to Line | Jump to line number | `⌘G` | `Ctrl+G` | Editor |
| Indent / Unindent | Indent or unindent selected block | `⇥` / `⇧⇥` | `Tab` / `Shift+Tab` | Editor |
| Cut | Cut selected text to clipboard | `⌘X` | `Ctrl+X` | Editor |
| Copy | Copy selected text to clipboard | `⌘C` | `Ctrl+C` | Editor |
| Paste | Paste text from clipboard | `⌘V` | `Ctrl+V` | Editor |
| Undo | Undo last typing action | `⌘Z` | `Ctrl+Z` | Editor |
| Redo | Redo last undone action | `⇧⌘Z` | `Ctrl+Shift+Z` / `Ctrl+Y` | Editor |
| Word Wrap | Toggle soft text wrapping at window edge | `⌥W` | `Alt+W` | Editor |
| Line Numbers | Toggle left gutter line numbering | `⌥L` | `Alt+L` | Editor |
| Zoom In | Increase font size | `⌘+` | `Ctrl++` | Editor |
| Zoom Out | Decrease font size | `⌘-` | `Ctrl+-` | Editor |
| Reset Zoom | Reset font size to default 100% | `⌘0` | `Ctrl+0` | Editor |
| Select All | Select entire document text | `⌘A` | `Ctrl+A` | Editor |
| Close Editor / Search | Close search bar or text editor window | `⎋` *(Esc)* / `⌘W` | `Esc` / `Ctrl+W` | Editor |

---

### 5.3 Side-by-Side Visual Differ (`Differ` Context)

Active inside the visual difference comparison tool.

| Action / Feature | Description | Primary macOS Shortcut (with ⌘/⌥/⇧/⌃ glyphs) | Classic Commander Shortcut | Context |
| :--- | :--- | :---: | :---: | :---: |
| Next Difference | Jump cursor to next difference block | `⌘↓` / `⌥↓` | `Ctrl+Down` / `Alt+Down` | Differ |
| Previous Difference | Jump cursor to previous difference block | `⌘↑` / `⌥↑` | `Ctrl+Up` / `Alt+Up` | Differ |
| First Difference | Jump directly to first difference in files | `⌘Fn+←` / `⌥Fn+←` | `Ctrl+Home` / `Alt+Home` | Differ |
| Last Difference | Jump directly to last difference in files | `⌘Fn+→` / `⌥Fn+→` | `Ctrl+End` / `Alt+End` | Differ |
| Copy Left to Right | Copy difference block from Left pane to Right pane | `⌥→` / `⌥⌘→` | `Alt+Right` / `Ctrl+Alt+Right` | Differ |
| Copy Right to Left | Copy difference block from Right pane to Left pane | `⌥←` / `⌥⌘←` | `Alt+Left` / `Ctrl+Alt+Left` | Differ |
| Diff Put (Selected) | Put selected difference to target side | `⌥P` | `Alt+P` | Differ |
| Diff Get (Selected) | Get selected difference from other side | `⌥O` | `Alt+O` | Differ |
| Save Changes | Save modified file in differ | `⌘S` | `Ctrl+S` | Differ |
| Refresh / Rescan | Reread files from disk and re-run comparison | `F5` / `⌘R` | `F5` / `Ctrl+R` | Differ |
| Close Differ | Close difference comparison window | `⎋` *(Esc)* | `Esc` | Differ |

---

### 5.4 Advanced File Search Dialog (`FindFiles` Context)

Active inside the background multi-threaded search dialog (`⌘F` / `Ctrl+F` to open from main window).

| Action / Feature | Description | Primary macOS Shortcut (with ⌘/⌥/⇧/⌃ glyphs) | Classic Commander Shortcut | Context |
| :--- | :--- | :---: | :---: | :---: |
| Start Search | Execute search from search input field | `⏎` *(Return)* | `Enter` | FindFiles |
| Cancel / Close | Cancel running search or close dialog | `⎋` *(Esc)* | `Esc` | FindFiles |
| View Selected | View selected search result in Lister | `F3` | `F3` | FindFiles |
| Edit Selected | Open selected search result in Editor | `F4` | `F4` | FindFiles |

---

### 5.5 Batch Multi-Rename Tool (`MultiRename` Context)

Active inside the batch renaming workspace (`⌘M` / `Ctrl+M` to open from main window). The Multi-Rename dialog currently uses standard dialog confirmation/cancel keys (`⏎` *(Return)* and `⎋` *(Esc)*) along with on-screen action buttons; you can also bind custom `MultiRename`-context shortcuts in **Preferences ➔ Keys**.

---

## 6. Pro Tips & System Hotkey Optimization

### 6.1 Resolving macOS Global Shortcut Collisions

Certain default macOS system hotkeys intercept keypresses before they reach desktop applications. To unlock full Commander agility, you can customize or disable conflicting macOS shortcuts:

1. **Spotlight Search (`⌘Space`)**:
   - By default, `⌘Space` activates macOS Spotlight. If you prefer to assign `⌘Space` inside ATBCmder's Keybindings editor, remap Spotlight to `⌥Space` in **System Settings ➔ Keyboard ➔ Keyboard Shortcuts... ➔ Spotlight**.
2. **Mission Control (`⌃↑`) & App Exposé (`⌃↓`)**:
   - macOS uses `⌃↑` and `⌃↓` for Mission Control. ATBCmder defaults **Directory History** (`cm_DirHistory`) to `⌥↓` (`Alt+Down`) specifically to avoid Mission Control interception. If you remap history or status commands to Control combinations, adjust Mission Control in **System Settings ➔ Keyboard ➔ Keyboard Shortcuts... ➔ Mission Control**.
3. **Application Hiding (`⌘H`)**:
   - macOS reserves `⌘H` to hide the frontmost application, whereas ATBCmder assigns `Ctrl+H` (`⌘H` on macOS) to **Show/Hide Hidden Files** (`cm_ShowHiddenFiles`). To toggle system and hidden files without colliding with macOS `⌘H`, use **`cm_ShowSysFiles`** (`⌘.` / `⇧⌘.`, i.e., `Ctrl+.` / `Shift+Ctrl+.`), disable "Hide Application" in macOS, or rebind `cm_ShowHiddenFiles` in **Preferences ➔ Keys**.
4. **Window Minimizing (`⌘M`)**:
   - macOS assigns `⌘M` to minimize the window to the Dock, while ATBCmder assigns `Ctrl+M` (`⌘M` on macOS) to the Batch Multi-Rename Tool (`cm_MultiRename`). If macOS intercepts `⌘M`, invoke Multi-Rename from **File ➔ Multi-Rename Tool** or rebind `cm_MultiRename` in **Preferences ➔ Keys**.

---

### 6.2 Trackpad & Mouse Ergonomics

For laptop users without an external keyboard, ATBCmder pairs keyboard shortcuts with intuitive trackpad gestures:

* **Pinch to Zoom Thumbnails**: In Thumbnails View (`cm_ThumbnailsView`), pinch in or out on your MacBook trackpad (or hold `⌃` and scroll) to resize thumbnail previews continuously from `48 px` up to `512 px`.
* **Two-Finger Swipe Back / Forward**: Swipe left or right with two fingers on the file table to navigate backward (`cm_ViewHistoryPrev`) and forward (`cm_ViewHistoryNext`) through folder history.
* **Double-Click Splitter**: Double-click anywhere on the vertical center divider bar to reset panels to an exact 50/50 horizontal split.
* **Middle-Click on Tabs**: Middle-click (or three-finger tap) any folder tab to close it immediately without pressing `⌘W`.

---

### 6.3 Customizing Keybindings in Preferences

Every shortcut documented above can be customized or rebound:

1. Press **`⌘,`** (or select **Configuration ➔ Options...**) to open the Preferences dialog.
2. Select **Hotkeys** from the sidebar.
3. Use the **Context** dropdown to choose which area you want to configure (`Main`, `FilePanel`, `Viewer`, etc.).
4. Use the search filter box to locate any command by name or `cm_*` ID.
5. Click the shortcut box and press your desired key combination. The built-in collision detector will warn you immediately if that chord is already assigned elsewhere.
6. Click **Apply** to activate changes instantly without restarting the application.

User keybindings are saved to `~/Library/Preferences/atbcmder/atbcmder_hotkeys.xml` on macOS (or `~/.config/atbcmder/atbcmder_hotkeys.xml` on Linux/other platforms). You can export and transfer your configuration across machines using **`cm_ExportConfiguration`**.

---

<div align="center">
  <p>Looking for practical everyday recipes, NAS mounting workflows, or troubleshooting tips?</p>
  <p><strong><a href="faq_howtos.md">Proceed to Chapter 10: Real-World Recipes & Troubleshooting &rarr;</a></strong></p>
</div>
