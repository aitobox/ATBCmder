# Task: CLI Arguments / Command-Line Options

## Overview

Ensure the application accepts and handles all standard command-line arguments used by Pascal Double Commander. This enables launching DC from the terminal with specific paths, in specific modes, or with alternative config files.

## Status

🟢 LOW Priority | Not Started

## Requirements

### Functional

| Flag | Pascal Equivalent | Purpose |
|------|-------------------|---------|
| `-c <path>` | `-c` | Open in specified directory in active panel |
| `-l <path>` | `-l` | Open in left panel |
| `-r <path>` | `-r` | Open in right panel |
| `-t` | `-t` | Start with terminal open |
| `--config=<dir>` | `--config` | Use alternative config directory |
| `--no-plugins` | `--no-plugins` | Start without loading plugins |
| `--log` | `--log` | Enable debug logging to stdout |
| `--version` | `--version` | Print version and exit |
| `--help` | `--help` / `-h` | Print usage and exit |
| `<path>` | — | Open in active panel (positional arg) |
| `<path1> <path2>` | — | Open path1 in left, path2 in right |

### Behavior
1. **Argument Parsing** — use `argparse` (stdlib)
2. **Config Directory** — `--config` overrides default config path (`~/.config/doublecmd/`)
3. **No Plugins Mode** — skip plugin discovery at startup
4. **Debug Logging** — set log level to DEBUG, output to stdout
5. **Path Arguments** — if paths don't exist, show error dialog
6. **Version Info** — print version from `__version__` and exit

## Architecture

```
src/atbcmder/
├── __init__.py           # __version__ string
├── __main__.py           # Entry point: parse args, launch app
└── core/
    └── cli.py           # CLI argument parser
```

## Implementation Plan

1. Create `cli.py` — define `argparse.ArgumentParser` with all flags
2. Create `__main__.py` — entry point: parse args, pass options to app constructor
3. Wire options: config path, no-plugins, log level → `AppConfig` initialization
4. Wire directory args → initial panel navigation in `main_window.py`
5. Test with various flag combinations

## Dependencies

- `argparse` (stdlib)

## Files Affected

- `src/atbcmder/__main__.py` — create or update entry point
- `src/atbcmder/core/cli.py` — new file
- `src/atbcmder/main.py` or equivalent — accept parsed options
- `src/atbcmder/core/config.py` — use config path from CLI arg
