# Theme Switching via qdarktheme

## Overview

Add a working theme switcher to ATBCmder with three options: **Classic**, **Dark**, and **Light**.

- **Classic**: existing Fusion style, no extra dependencies, unchanged behavior
- **Dark**: qdarktheme dark mode (Dracula-inspired palette)
- **Light**: qdarktheme light mode

Theme changes take effect **immediately** without restarting the application. The chosen theme is persisted in the existing `ui.theme` config key.

## Background

The Preferences → General → Application Theme combo box already exists in `page_general.py`, but it has no effect at runtime — `main.py` only calls `app.setStyle("Fusion")` and never reads the theme config. This spec closes that gap with the smallest possible change to the codebase.

## Requirements

| # | Requirement |
|---|-------------|
| 1 | Three theme options: `Classic`, `Dark`, `Light` |
| 2 | Theme applies immediately when user saves Preferences (no restart) |
| 3 | Theme is restored from config on next launch |
| 4 | `Classic` looks identical to the current default (Fusion, no QSS) |
| 5 | `Dark` and `Light` use `qdarktheme` |
| 6 | Default theme is `Classic` |
| 7 | i18n: all UI strings go through `tr()` |
| 8 | No changes to any other page, dialog, or feature |

## Architecture

### New File: `src/atbcmder/core/theme_manager.py`

Singleton `ThemeManager` with one public method:

```python
class ThemeManager:
    _instance: ThemeManager | None = None

    @classmethod
    def instance(cls) -> ThemeManager: ...

    def apply(self, theme: str) -> None:
        """Apply theme by name: 'classic', 'dark', or 'light'."""
        app = QApplication.instance()
        if theme == "classic":
            app.setStyle("Fusion")
            app.setStyleSheet("")
        elif theme in ("dark", "light"):
            import qdarktheme
            qdarktheme.setup_theme(theme)
```

- `qdarktheme` is imported lazily inside `apply()` so a missing package only errors when a non-Classic theme is chosen — Classic continues to work offline.
- No signals needed: `apply()` is called directly by callers.

### Modified: `src/atbcmder/main.py`

After `_initialize_configuration()`, read `cfg.get("ui", "theme", default="classic")` and call `ThemeManager.instance().apply(theme)` before building `MainWindow`.

### Modified: `src/atbcmder/ui/options/page_general.py`

1. Replace combo items `["Auto", "Light", "Dark"]` with `["Classic", "Dark", "Light"]`.
2. In `load_settings()`, map stored value → display: `{"classic": "Classic", "dark": "Dark", "light": "Light"}`.
3. In `save_settings()`, after writing config, call `ThemeManager.instance().apply(theme)`.
4. Wrap all three display strings with `tr()` for i18n.

### Modified: `requirements.txt` and `environment.yml`

Add `qdarktheme` (latest stable, currently `~2.1.0`).

### Modified: `src/atbcmder/core/config.py`

Change default value of `ui.theme` from `"auto"` to `"classic"`.

## Data Flow

```
App Launch
  └─ main.py: read cfg["ui"]["theme"]
       └─ ThemeManager.apply(theme)  ← sets Fusion or qdarktheme

User changes theme in Preferences
  └─ page_general.save_settings()
       ├─ cfg.set("ui", "theme", value)
       └─ ThemeManager.apply(value)  ← immediate effect
```

## Scope Boundaries

- **In scope**: ThemeManager, apply-on-save, apply-on-launch, combo options update, config default, dependency addition.
- **Out of scope**: per-widget theme overrides, custom QSS files, auto OS-theme detection, theme preview, any other settings page.

## Verification Plan

### Automated Tests
```bash
PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/ -v
```
A smoke test for `ThemeManager.apply("classic")` will be added to verify it does not raise without qdarktheme installed.

### Manual Verification
1. Launch app → confirm Classic theme (Fusion, unchanged)
2. Preferences → General → Application Theme → select `Dark` → Save → confirm dark theme applies immediately
3. Preferences → General → Application Theme → select `Light` → Save → confirm light theme applies immediately
4. Quit and relaunch → confirm selected theme is restored
5. Preferences → General → Application Theme → select `Classic` → Save → confirm Fusion style restored
