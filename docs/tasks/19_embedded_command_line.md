# Task: Embedded Command Line

## Overview

Implement a built-in command line at the bottom of the main window. Users can type commands to navigate (`cd`), run programs, execute `cm_*` commands, and get tab-completion for paths and commands.

## Status

🟢 LOW Priority | Not Started

## Requirements

### Functional
1. **Command Input** — single-line text input at bottom of window (like Pascal's CmdLine)
2. **Command Types**:
   - `cd <path>` — change directory in active panel
   - `<program>` — run external program (with `%f` tokens for selected files)
   - `cm_<command>` — execute internal command
   - `<path>` — navigate to path / enter archive
3. **Command History** — up/down arrows to recall previous commands (persistent)
4. **Tab Completion** — complete paths, commands, and `cm_*` names
5. **Auto-Execute on Enter** — parse and execute the typed command
6. **Help Text** — show brief hint in the input when empty ("Type command or path...")
7. **Quick Access** — Shift+Enter or shortcut to focus the command line
8. **Output Display** — show command output (for external commands) in a small overlay or in the log

## Architecture

```
src/atbcmder/ui/
│── command_line_widget.py     # The command input bar
│── command_parser.py          # Parse command strings → actions
```

### Command Parsing Logic

```python
class CommandParser:
    def parse(input: str) -> CommandAction:
        if input.startswith("cd "):
            return NavigateAction(input[3:].strip())
        if input.startswith("cm_"):
            return InternalCommandAction(input)
        if looks_like_path(input):
            return NavigateAction(input)
        return ExternalCommandAction(input)
```

## Implementation Plan

1. Create `CommandLineWidget(QWidget)` — contains `QLineEdit` + execute button
2. Create `CommandParser` — parse input and dispatch
3. Implement history: store in list, up/down navigation, save to config
4. Implement tab completion: combine filesystem paths + registered `cm_*` commands
5. Add widget to main window bottom layout (above status bar)
6. Add shortcut to focus command line (Ctrl+Enter or `/`)
7. Implement `cm_CommandLine` toggle to show/hide
8. Add persistent history to config file (last 200 commands)

## Dependencies

No new dependencies.

## Files Affected

- `src/atbcmder/ui/command_line_widget.py` — new file
- `src/atbcmder/ui/command_parser.py` — new file
- `src/atbcmder/ui/main_window.py` — add command line widget
- `src/atbcmder/core/command_registry.py` — provide autocomplete for cm_ commands
