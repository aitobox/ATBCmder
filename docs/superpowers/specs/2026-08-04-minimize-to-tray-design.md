# Design Spec: Minimize to System Tray & Show/Hide Support

## Overview
This specification details the addition of a "Minimize to System Tray" feature for ATBCmder. When enabled in the preferences ("配置" -> "常规"), minimizing the application hides the main window from the OS taskbar/dock and places a system tray icon. Users can left-click/double-click the tray icon or use the right-click context menu ("打开主界面", "隐藏主界面", "退出") to control the main window. Full i18n support is provided across all tray UI components.

## Requirements

1. **Preference Option**: Add a "Minimize to system tray" checkbox under "配置" -> "常规" (General options page).
2. **Minimize Interception**: When enabled, minimizing the application automatically hides the main window into the system tray.
3. **Tray Context Menu**: Right-clicking the tray icon presents options:
   - "打开主界面" (Show Main Window)
   - "隐藏主界面" (Hide Main Window)
   - Separator
   - "退出" (Exit)
4. **Click Interaction**: Single click or double click on the tray icon toggles main window visibility (restores and focuses if hidden/minimized, hides if active).
5. **i18n**: All tray menu text and tooltips dynamically retranslate when the language changes.

## Data Model & Configuration

### `src/atbcmder/core/config.py`
- Add default key `minimize_to_tray: False` to `_DEFAULTS["ui"]`.

```python
_DEFAULTS["ui"] = {
    ...
    "minimize_to_tray": False,
}
```

## Component Changes

### 1. General Preferences Page (`src/atbcmder/ui/options/page_general.py`)
- Add `minimize_to_tray_cb = QCheckBox` to the UI group box.
- Implement `load_settings()`, `save_settings()`, and `retranslate_ui()` for the new checkbox.

### 2. Main Window (`src/atbcmder/ui/main_window.py`)
- **Tray Initialization (`_init_system_tray`)**:
  - Instantiates `QSystemTrayIcon`.
  - Builds context menu (`QMenu`) with `action_tray_restore`, `action_tray_hide`, and `action_tray_exit`.
  - Connects `activated` signal to handle click toggling.
- **Window State Listener (`changeEvent`)**:
  - Intercepts `QEvent.Type.WindowStateChange`.
  - When `isMinimized()` and `minimize_to_tray` is enabled, triggers `QTimer.singleShot(0, self.hide)`.
- **Visibility Updates (`_update_tray_visibility`)**:
  - Shows or hides `QSystemTrayIcon` based on `minimize_to_tray` config.
- **Retranslation (`retranslate_ui`)**:
  - Updates tray action text and tooltip dynamically.

### 3. Localization (`src/atbcmder/locale/*`)
- Update `atbcmder.po` and `.mo` files for `zh_CN`, `de`, `es`, etc.
- Added translation keys:
  - `"Minimize to system tray"` -> `"最小化自动隐藏到托盘"`
  - `"Show Main Window"` -> `"打开主界面"`
  - `"Hide Main Window"` -> `"隐藏主界面"`
  - `"Exit"` -> `"退出"`

## Verification Plan

1. **Automated Unit Tests**:
   - Test config getter/setter for `minimize_to_tray`.
   - Test `GeneralPage` load and save logic.
   - Test `MainWindow` tray menu creation and action handlers using PySide6 test fixtures.
2. **Manual Verification**:
   - Toggle checkbox in Options -> General and confirm tray icon visibility updates.
   - Minimize window and verify it hides to tray when enabled.
   - Click tray icon and test Show/Hide/Exit context menu actions.
   - Change application language and verify tray menu items retranslate immediately.
