# Release Note Version Management

## Purpose
Introduce a version management system for ATBCmder that uses a central `ReleaseNote.md` file as the single source of truth for the application version and update history. When the application upgrades to a new version, it will automatically present the user with the relevant release notes.

## Architecture & Components

### 1. Data Parsing (`src/atbcmder/core/version_manager.py`)
A new lightweight utility module responsible for interacting with the markdown file.
- **`get_current_version() -> str`**: Reads `src/atbcmder/resources/ReleaseNote.md` and extracts the value of the `CurrentVersion` field.
- **`get_release_notes(version: str) -> str`**: Extracts the specific markdown section detailing the description and date for the requested version.
- **Error Handling**: Gracefully returns a fallback version (e.g., `"0.0.0"`) and empty release notes if the file is missing, permission denied, or malformed, preventing application crashes.

### 2. Core Integration
- **`src/atbcmder/__init__.py`**: Replaces the hardcoded `__version__` with a dynamic call to `version_manager.get_current_version()`.
- **Configuration (`src/atbcmder/core/config.py`)**: Adds a `System/LastVersion` key to `atbcmder.xml` to remember the version launched during the user's previous session.
- **Startup Logic (`src/atbcmder/ui/main_window.py`)**: On initialization, compares the configured `LastVersion` with the `CurrentVersion`. If `CurrentVersion` is newer, it triggers the `WhatsNewDialog` and updates the XML configuration.

### 3. UI Components (`src/atbcmder/ui/dialogs.py`)
- **`WhatsNewDialog`**: A new modal dialog containing a `QTextBrowser` to natively render the markdown extracted from `ReleaseNote.md`.
- **`AboutDialog`**: Updates the version label to use the dynamic `__version__` instead of the hardcoded string.
- **Manual Trigger**: The currently stubbed `cm_CheckForNewVersion` command is wired up to display the `WhatsNewDialog` on demand from the Help menu.

## Data Flow
1. **Startup**: `MainWindow` -> `Config.get("System/LastVersion")` -> Compare with `version_manager.get_current_version()`
2. **Upgrade Detected**: `MainWindow` -> Shows `WhatsNewDialog` populated with `version_manager.get_release_notes()` -> `Config.set("System/LastVersion")`
3. **About Dialog**: `AboutDialog` reads `atbcmder.__version__`.

## Testing
- Unit tests for `version_manager.py` verifying it correctly parses `CurrentVersion` and specific version sections from a mock markdown string.
- Unit tests verifying fallback behavior when the file is empty or corrupted.
