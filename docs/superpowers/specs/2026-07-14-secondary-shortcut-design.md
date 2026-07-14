# Secondary Shortcut Key Design

## Overview
The goal of this feature is to allow ATBCmder to support up to two shortcut keys (a Primary and a Secondary shortcut) for a single command. The Hotkeys preference page will be updated to display commands as rows instead of shortcuts, enabling users to clearly see and assign two shortcut keys per command.

## Data Layer (`core/hotkeys.py`)
- **Compatibility**: The underlying mapping (`_bindings[context][key] = command`) remains exactly the same to guarantee 100% backward compatibility with Double Commander's original XML format. In the `atbcmder.xml` file, multiple shortcuts will simply appear as multiple keys mapping to the same command string.
- **Retrieval**: `keys_for_command(command, context)` will rely on the insertion order of Python dictionaries to differentiate the Primary and Secondary keys. The first returned key is the primary, the second is the secondary.
- **Constraints**: A maximum of 2 keys per command is officially supported by the UI. Setting a third key will either replace the secondary key or require removing one first.

## UI Layer (`ui/options/page_hotkeys.py`)
- **Table Structure**: The columns will be restructured to: `Command | Description | Primary Shortcut | Secondary Shortcut`.
- **Data Source**: Instead of iterating solely over bound shortcuts, the table will iterate over all available commands (from `CommandRegistry`). This allows users to easily assign shortcuts to commands that do not currently have any bindings.
- **Context Filtering**: The Context combo box (Main, FilePanel, etc.) remains. When switching contexts, the table will refresh the Primary/Secondary columns for that specific context.
- **Search Filtering**: The existing text filter will match against Command ID, Description, Primary Shortcut, and Secondary Shortcut.

## Interaction & Editing (`HotkeyEditDialog`)
- Double-clicking a command row or clicking "Edit" will open a redesigned `HotkeyEditDialog`.
- The dialog will fix the `Command` (read-only for the user since they selected the row) and display two input fields (`QKeySequenceEdit`): one for the **Primary Shortcut** and one for the **Secondary Shortcut**.
- Clearing an input field and saving will unbind the respective shortcut.
- Overwrite conflict detection will still be present to warn the user if a chosen shortcut is already assigned to another command.
