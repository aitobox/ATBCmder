# Auto Refresh Design

## Overview
Implement the "Auto Refresh" feature in ATBCmder to match the behavior of the original Double Commander. This feature allows users to configure under what conditions the file list should automatically refresh, providing finer control over performance and responsiveness.

## Requirements
1. **Configurable triggers:**
   - Option to refresh when files are created, deleted, or renamed (default: enabled).
   - Option to refresh when file size, date, or attributes change (default: enabled).
2. **Configurable conditions:**
   - Option to disable auto-refresh when the application is in the background (default: disabled).
   - Option to exclude specific paths and their subdirectories from auto-refresh (default: disabled).
3. **Settings UI:**
   - A new settings page in the Options dialog to configure the above.
4. **Attribute polling:**
   - Since Qt's `QFileSystemWatcher` cannot efficiently monitor attributes of all files in a directory, attribute changes will be detected via periodic polling (default interval: 5 seconds). The polling interval should be configurable in the UI.

## Architecture & Data Flow

### 1. Configuration (Config)
Add a new `auto_refresh` section to `_DEFAULTS` in `config.py`:
```python
"auto_refresh": {
    "watch_file_name_change": True,
    "watch_attributes_change": True,
    "watch_only_foreground": False,
    "watch_exclude_dirs": False,
    "exclude_dirs_list": "",
    "attr_poll_interval": 5,
}
```

### 2. FileSystemModel (fs_model.py)
Update `FileSystemModel` to respect the configuration:
- **`_on_dir_changed` modifications:**
  - Return early if `watch_file_name_change` is False.
  - Return early if `watch_only_foreground` is True and the application is inactive.
  - Return early if `watch_exclude_dirs` is True and the current path matches an excluded directory.
- **Attribute Polling:**
  - Add a `QTimer` (`_attr_poll_timer`) that triggers every `attr_poll_interval` seconds when `watch_attributes_change` is enabled.
  - The timer's callback will snapshot the `mtime` and `size` of files in the current directory and trigger `_do_refresh()` if changes are detected.
  - The timer should be paused when the application is in the background (if `watch_only_foreground` is true) or when the current path is excluded.
- **Dynamic Updates:**
  - Add `apply_auto_refresh_config()` to update timers and watcher state when settings change.

### 3. Application State Handling (main_window.py)
- Connect to `QApplication.instance().applicationStateChanged`.
- When the state becomes `Qt.ApplicationState.ApplicationInactive`, notify the active models to pause background refresh activities if `watch_only_foreground` is enabled.
- When the state becomes `Qt.ApplicationState.ApplicationActive`, notify the models to resume and perform an immediate refresh.

### 4. Settings UI (ui/options/page_auto_refresh.py)
Create a new settings page `PageAutoRefresh` mirroring the original UI:
- Group 1: Refresh triggers (Filename changes, Attribute changes + Polling interval spinbox).
- Group 2: Disable conditions (Background app, Excluded paths text input).
- Add the page to `options_dialog.py`.

## Testing
- **Unit Tests:** Add `tests/test_auto_refresh.py` to verify config loading, `_on_dir_changed` gating logic, and excluded path matching.
- **Manual Verification:** Verify that the UI reflects the settings, changing settings takes effect immediately, and attribute polling detects file modifications.
