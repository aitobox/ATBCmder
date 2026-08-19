# Design Specification: First-Run & Upgrade Release Notes Dialog

**Date:** 2026-08-19  
**Status:** Approved by User  
**Topic:** Show "Release Notes" Dialog on Clean Install or First Run After App Upgrade  

---

## 1. Overview & Goals

When a user opens ATBCmder for the first time after a clean installation, or for the first time after upgrading to a new version, the application should automatically display a dedicated **Release Notes** dialog informing them of the latest changes, features, and fixes. 

### Key Requirements
1. **Trigger Condition**: Displayed **only** on the very first launch after clean installation, or the very first launch after a version upgrade. Routine subsequent app launches must never pop up this dialog.
2. **Displayed Content**:
   - Clean Install: Displays the release notes for the current release version.
   - Upgrade (e.g. from 1.4.0 to 1.5.0): Intelligently parses and displays all accumulated release notes from the previous version up to the current version.
   - Full Changelog Toggle: Provides a button to view the full historical changelog at any time.
3. **Manual Access**: Kept accessible via the menu bar (`Help -> Release Notes`).
4. **Internationalization (i18n)**: Fully localized in both English and Simplified Chinese according to system language.

---

## 2. Architecture & Components

```mermaid
flowchart TD
    A[App Startup: MainWindow._check_for_updates_on_startup] --> B{Read System/LastVersion}
    B -->|Empty: Fresh Install| C[Save System/LastVersion = __version__]
    B -->|Older: Upgrade Detected| D[Save System/LastVersion = __version__]
    B -->|Equal to __version__| E[Do Nothing / Normal Startup]
    
    C --> F[QTimer 500ms -> Open ReleaseNotesDialog from_version=None]
    D --> G[QTimer 500ms -> Open ReleaseNotesDialog from_version=last_version]
    
    F --> H[ReleaseNotesDialog: Render Latest Notes + Full Log Toggle]
    G --> I[ReleaseNotesDialog: Render Incremental Notes + Full Log Toggle]
```

### Component Details

### 2.1 Configuration & Factory Defaults (`default_config.xml` & `manage_version.py`)
- In `src/atbcmder/resources/default_config.xml`, `System/LastVersion` is initialized to an empty value:
  ```xml
  <Item Value="" Key="System/LastVersion"/>
  ```
- `scripts/manage_version.py` is updated to NOT overwrite `default_config.xml`'s `System/LastVersion` with the release version, ensuring clean installations always start with an empty string.

### 2.2 Version Manager (`src/atbcmder/core/version_manager.py`)
- Add `get_incremental_release_notes(from_version: str | None = None, target_version: str | None = None) -> str`:
  - If `from_version` is None/empty: extracts and returns the single release section for `target_version` (or `get_current_version()`).
  - If `from_version` is set (e.g., `"1.4.0"`): uses semver parsing (`(\d+)\.(\d+)\.(\d+)`) to identify and combine all sections where `section_version > from_version` and `section_version <= target_version`.
  - Fallback: If no incremental versions match, returns the latest single version section.
  - Strips metadata headers (`CurrentVersion: ...`, `Release Note: ...`) and returns clean Markdown.

### 2.3 UI Dialog (`src/atbcmder/ui/dialogs.py`)
- Enhance/Rebuild `ReleaseNotesDialog` (aliasing / replacing `WhatsNewDialog` for backward compatibility):
  - **Header**: App Icon (48x48) + Title ("ATBCmder v{version} Release Notes") + Subtitle ("Welcome to the new version! Here is what's new:").
  - **Body (`QTextBrowser`)**: Markdown rendering with smooth scrolling and theme-adaptive text styles.
  - **Footer**:
    - Left: `[ 📜 View Full Changelog / 查看完整历史记录 ]` (Toggles between incremental/latest notes and `get_all_release_notes()`, changing button label to `[ 📌 Show Latest Only / 仅显示本次更新 ]`).
    - Right: `[ OK / 开始使用 ]` (Default button, accepts on Enter).
  - **i18n & Theme**: Wrapped with `tr()` and full `retranslate_ui()` support.

### 2.4 Main Window Integration (`src/atbcmder/ui/main_window.py`)
- Update `_check_for_updates_on_startup()`:
  ```python
  last_version = self._cfg.get("System/LastVersion", "")
  if not last_version:
      # Fresh install
      self._cfg.set("System/LastVersion", __version__)
      self._cfg.save()
      QTimer.singleShot(500, lambda: self._show_release_notes(from_version=None))
  elif last_version != __version__:
      # Version upgrade
      self._cfg.set("System/LastVersion", __version__)
      self._cfg.save()
      QTimer.singleShot(500, lambda: self._show_release_notes(from_version=last_version))
  ```
- Connect menu action `Help -> Release Notes` to open `ReleaseNotesDialog(parent=self)`.

---

## 3. Edge Cases & Error Handling

1. **Missing or Corrupted Notes File**: If `ReleaseNote_*.md` cannot be read or is empty, gracefully display a localized message `"No release notes available."`.
2. **Invalid SemVer Strings**: If `last_version` contains non-semver characters, fall back to showing the latest version note without raising exceptions.
3. **Application Crash / Force Quit**: `System/LastVersion` is saved immediately to disk before dialog presentation, preventing repeated popups on restart if interrupted.
4. **Modal Window Timing**: 500ms delay via `QTimer` prevents modal dialogs from blocking the initial window layout, geometry restoration, or panel loading.

---

## 4. Testing & Verification

1. **Unit Tests (`tests/test_version_manager.py`)**:
   - Test `get_incremental_release_notes` with `from_version=None` (returns latest).
   - Test `get_incremental_release_notes` across versions (e.g. 1.4.0 -> 1.5.0 returns 1.4.1 to 1.5.0).
   - Test invalid/unknown `from_version` fallback.
   - Test language switching (zh_CN vs en).
2. **Dialog & Startup Tests (`tests/test_release_notes_startup.py`)**:
   - Test clean install flow (`last_version=""` triggers dialog and updates config).
   - Test upgrade flow (`last_version="1.4.0"` triggers incremental dialog and updates config).
   - Test second launch (`last_version=__version__` does not trigger dialog).
   - Test toggle between incremental and full history.
3. **Version Management Script Tests (`tests/test_manage_version.py`)**:
   - Verify `manage_version.py` keeps `default_config.xml`'s `System/LastVersion` as empty string `""`.
