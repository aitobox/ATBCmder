# Task: Terminal Emulator

## Overview

Implement an embedded terminal emulator panel within Double Commander, allowing users to run shell commands without switching to an external terminal window.

## Status

🟢 LOW Priority | Not Started

## Requirements

### Functional
1. **Embedded Terminal Widget** — shell prompt at the bottom of the window (toggleable, like quick view panel)
2. **Current Directory Sync** — terminal's cwd follows panel's current directory
3. **Platform Shell** — bash/zsh on Linux/macOS, cmd.exe/powershell on Windows
4. **Toggle Visibility** — Ctrl+T or menu toggle to show/hide terminal
5. **Copy/Paste** — select text to copy, Ctrl+V to paste (with security: don't auto-execute pasted content)
6. **Tab/Window Integration** — terminal follows active panel tab directory
7. **Font & Colors** — use system monospace font, configurable background/text colors
8. **Multiple Terminals** — one per panel tab, or shared across panels

## Architecture

### Options

| Option | Pros | Cons |
|--------|------|------|
| **QProcess + QPlainTextEdit** | Full control, no deps | Need to implement PTY, ANSI parsing |
| **QTermWidget** (QTerminal) | Native Qt, already handles PTY+ANSI | Extra Qt library, build complexity |
| **PyQt5.Qt3DExtras** — not suitable | — | — |
| **External terminal window** | Simplest | Not embedded |

**Recommendation**: Use `QProcess` with pseudo-terminal (`pty` module on Unix) and a `QPlainTextEdit` subclass that parses basic ANSI escape codes. Or wrap `konsole_part` / `gnome-terminal` via D-Bus if available.

### New Module

```
src/atbcmder/ui/terminal_widget.py
```

## Implementation Plan

1. Create `TerminalWidget` — `QWidget` containing a text display + input line
2. On Unix: spawn `$SHELL` via `pty.fork()` and connect stdout/stdin to the widget
3. Implement basic ANSI parser (color, cursor movement, line wrapping)
4. Add directory sync via sending `cd <path>` to shell when panel changes directory
5. Add toggle to main window (dock widget at bottom)
6. Add config options (font, colors, startup shell)

## Dependencies

- `pty` (stdlib, Unix) or `winpty` (Windows)
- `pyte` — optional, for ANSI terminal emulation (recommended)

## Files Affected

- `src/atbcmder/ui/terminal_widget.py` — new file
- `src/atbcmder/ui/main_window.py` — add dock widget for terminal
