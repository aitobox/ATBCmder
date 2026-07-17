# Configuration Management and Test Mode Design

## Overview
Improve ATBCmder's configuration management by providing a robust default configuration based on Double Commander's shortcuts, and introduce a test mode for development.

## Requirements
1. The application should have a default `atbcmder.xml` file bundled with the source code.
2. The default configuration should map Double Commander's default hotkeys to primary shortcuts.
3. If no configuration exists in `ATBCMDER_CONFIG_PATH` upon startup, the bundled default configuration is copied over and loaded.
4. Provide a "Test Mode" that loads a specific test configuration without modifying the primary application code's logic.

## Architecture & Storage
- **Resource Location**: The default config (`default_config.xml`) and the test config (`test_config.xml`) will be placed in `src/atbcmder/resources/`.
  *Rationale*: Placing them in `src/atbcmder/resources/` (rather than a root `etc/` folder) ensures they are treated as package data. This allows the application to resolve their paths reliably relative to the source code (via `__file__` or `importlib.resources`), ensuring it works both in local development and when packaged.

## Implementation Details

### 1. Default Configuration
- Move the existing `atbcmder-config.xml` to `src/atbcmder/resources/default_config.xml`.
- Update the `<hotkeys>` section to thoroughly reflect Double Commander defaults:
  - `F5` Copy, `F6` Move, `F7` MakeDir, `F8` Delete, `F3` View, `F4` Edit.
  - `Alt+F1` / `Alt+F2` for Drive selection.
  - `Tab` for panel switching, `Space` / `Insert` for selection.
  - Add remaining DC-specific hotkeys (e.g., `Alt+F5` Pack, `Alt+F9` Extract, `Ctrl+M` Multi-rename, etc.).

### 2. Startup Logic modification
- In `src/atbcmder/main.py` (specifically `_initialize_configuration`), the logic currently creates an empty config and relies on hardcoded defaults in `config.py`.
- Change this logic: 
  - If `config_file_path()` does not exist, resolve the path to `src/atbcmder/resources/default_config.xml`.
  - Use `shutil.copy2` to copy it to `config_file_path()`.
  - Then load the config.

### 3. Test Mode Implementation (Script Isolation)
- Create a test configuration file at `src/atbcmder/resources/test_config.xml`.
- Create a launcher script `scripts/ATBCmder_test.sh`.
- The script will:
  - Create a temporary or local `.test_config` directory (e.g. at the project root).
  - Copy `src/atbcmder/resources/test_config.xml` into this directory as `atbcmder.xml`.
  - Export `ATBCMDER_CONFIG_PATH=$(pwd)/.test_config`.
  - Execute the application via `PYTHONPATH=src conda run -n ATBCmder python -m atbcmder.main`.
- This ensures the main Python code is completely unaware of "Test Mode" and just naturally uses the isolated environment.

## Testing
- Ensure standard start creates `atbcmder.xml` in the default system location (if missing).
- Run `scripts/ATBCmder_test.sh` and verify that the application launches using the `test_config.xml` settings.
