<!-- Source: docs/superpowers/specs/2026-07-17-config-management-design.md -->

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


---

<!-- Source: docs/plans/2026-07-08-settings-options-migration.md -->

# Settings Options Migration — Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Port 9 missing settings categories from Pascal ATBCmder's options dialog into the Python port — i18n, packer, viewer, editor, directory hotlist, quick search, plugins, tabs, and file view advanced.

**Architecture:** Each category follows the same pattern: (1) add config keys to `_DEFAULTS` in `config.py`, (2) create an options page widget in `ui/options/page_*.py`, (3) register the page in `OptionsDialog`, (4) add tests. All pages descend from a shared `BaseOptionsPage` that provides load/save helpers and dirty tracking.

**Tech Stack:** Python 3.12+, PySide6 (Qt6), pytest, conda env `ATBCmder`

---

## Context for the Implementing Engineer

### How to Run Tests
```bash
PYTHONPATH=. conda run -n ATBCmder python -m pytest src/atbcmder/tests/test_options_pages.py -v
```

### How to Run the App
```bash
conda run -n ATBCmder python -m atbcmder.main
```

### Key Files You'll Touch

| File | Role |
|------|------|
| `src/atbcmder/core/config.py` | `_DEFAULTS` dict — the source of truth for all config keys |
| `src/atbcmder/ui/options/options_dialog.py` | Main options dialog — `QListWidget` + `QStackedWidget` |
| `src/atbcmder/ui/options/page_*.py` | Individual settings pages (one per category) |
| `src/atbcmder/tests/test_options_pages.py` | Tests for all options pages |

### Existing Config Structure (`config.py` `_DEFAULTS`)

```python
_DEFAULTS = {
    "window": {...},
    "panels": {...},
    "view": {
        "show_hidden": False,
        "sort_column": "name",
        "sort_reverse": False,
        "show_icons": True,
        "icon_size": 16,
        "date_format": "%Y-%m-%d %H:%M",
        "panel_column_order": ["ext", "size", "modified", "permissions", "owner"],
        "panel_column_visible": {"ext": True, ...},
        "column_widths_left": {},
        "column_widths_right": {},
    },
    "operations": {...},
    "ui": {
        "theme": "auto",
        "font_size": 13,
        "toolbar_visible": True,
        ...
        "tabs_position": "top",
    },
    "hotkeys": {...},
    "tools": {
        "viewer": "",
        "editor": "",
        "differ": "",
        "terminal": "",
    },
    "bookmarks": [],
    "history_size": 50,
}
```

### Pascal Config Keys Being Ported (from `uglobs.pas`)

| Category | Pascal Key | Python Key (new) | Default |
|----------|-----------|-------------------|---------|
| Language | `gPOFileName` | `language.po_file` | `"en"` |
| Packer | `LastUsedPacker` | `packer.default_format` | `"zip"` |
| Viewer ext | `Tools/Viewer` | `tools.viewer_path` (exists, extend) | `""` |
| Viewer int | `Viewer/...` | `viewer.*` (new section) | see below |
| Editor ext | `Tools/Editor` | `tools.editor_path` (exists, extend) | `""` |
| Editor int | `Editor/...` | `editor.*` (new section) | see below |
| Hotlist | `Miscellaneous/HotDir...` | `hotlist.*` (new section) | see below |
| QuickSearch | `QuickSearch/...` | `quick_search.*` (new section) | see below |
| Plugins | `Plugins/...` | `plugins.*` (new section) | see below |
| Tabs | `Tabs/...` | `tabs.*` (new section) | see below |
| Sort | `FilesViews/Sorting/...` | `view.sort_case_sensitive` etc. | see below |

---

### Task 0: Foundation — Config Keys + Base Options Page

**Files:**
- Modify: `src/atbcmder/core/config.py` (add new sections to `_DEFAULTS`)
- Create: `src/atbcmder/ui/options/base_page.py`
- Test: `src/atbcmder/tests/test_options_pages.py`

**Step 1: Read the current `_DEFAULTS` in `config.py`**

Read lines 20-110 of `src/atbcmder/core/config.py` to see the current default config dict.

**Step 2: Write the failing test for config defaults**

Create `src/atbcmder/tests/test_options_pages.py`:

```python
"""Tests for options pages and config defaults."""
import pytest
from atbcmder.core.config import Config


class TestConfigDefaults:
    def test_language_defaults(self):
        cfg = Config()
        assert cfg.get("language", "po_file", default=None) == "en"

    def test_packer_defaults(self):
        cfg = Config()
        assert cfg.get("packer", "default_format", default=None) == "zip"
        assert cfg.get("packer", "seven_zip_path", default=None) == "7z"

    def test_viewer_defaults(self):
        cfg = Config()
        assert cfg.get("viewer", "wrap_text", default=None) is False
        assert cfg.get("viewer", "tab_size", default=None) == 8
        assert cfg.get("viewer", "max_text_width", default=None) == 1024
        assert cfg.get("viewer", "font_name", default=None) == "Menlo"
        assert cfg.get("viewer", "font_size", default=None) == 14

    def test_editor_defaults(self):
        cfg = Config()
        assert cfg.get("editor", "tab_width", default=None) == 8
        assert cfg.get("editor", "right_edge", default=None) == 80
        assert cfg.get("editor", "block_indent", default=None) == 2
        assert cfg.get("editor", "find_word_at_cursor", default=None) is True
        assert cfg.get("editor", "word_wrap", default=None) is False
        assert cfg.get("editor", "font_name", default=None) == "Menlo"
        assert cfg.get("editor", "font_size", default=None) == 14
        assert cfg.get("editor", "wait_time_ms", default=None) == 2000

    def test_hotlist_defaults(self):
        cfg = Config()
        assert cfg.get("hotlist", "add_target", default=None) is False
        assert cfg.get("hotlist", "full_expand", default=None) is False
        assert cfg.get("hotlist", "show_path_in_popup", default=None) is False
        assert cfg.get("hotlist", "show_only_valid_env", default=None) is True
        assert cfg.get("hotlist", "insert_position", default=None) == "smart"
        assert cfg.get("hotlist", "filename_style", default=None) == "absolute"
        assert cfg.get("hotlist", "path_relative_to", default=None) == "%COMMANDER_PATH%"

    def test_quick_search_defaults(self):
        cfg = Config()
        assert cfg.get("quick_search", "match_beginning", default=None) is True
        assert cfg.get("quick_search", "match_ending", default=None) is True
        assert cfg.get("quick_search", "case_sensitive", default=None) is False
        assert cfg.get("quick_search", "items", default=None) == "files_and_directories"
        assert cfg.get("quick_search", "diacritics", default=None) is True
        assert cfg.get("quick_filter", "auto_hide", default=None) is True
        assert cfg.get("quick_filter", "save_session", default=None) is False

    def test_plugins_defaults(self):
        cfg = Config()
        assert cfg.get("plugins", "filename_style", default=None) == "absolute"
        assert cfg.get("plugins", "path_relative_to", default=None) == "%COMMANDER_PATH%"
        assert cfg.get("plugins", "auto_tweak", default=None) is False
        assert cfg.get("plugins", "wcx_config_view_mode", default=None) == "by_plugin"
        assert cfg.get("plugins", "dsx_list", default=None) == []
        assert cfg.get("plugins", "wcx_list", default=None) == []
        assert cfg.get("plugins", "wdx_list", default=None) == []
        assert cfg.get("plugins", "wfx_list", default=None) == []
        assert cfg.get("plugins", "wlx_list", default=None) == []

    def test_tabs_defaults(self):
        cfg = Config()
        assert cfg.get("tabs", "always_visible", default=None) is True
        assert cfg.get("tabs", "confirm_close_all", default=None) is True
        assert cfg.get("tabs", "confirm_close_locked", default=None) is True
        assert cfg.get("tabs", "activate_panel_on_click", default=None) is True
        assert cfg.get("tabs", "close_on_doubleclick", default=None) is True
        assert cfg.get("tabs", "reuse_tab_when_possible", default=None) is True
        assert cfg.get("tabs", "show_asterisk_for_locked", default=None) is True
        assert cfg.get("tabs", "limit", default=None) == 32
        assert cfg.get("tabs", "position", default=None) == "top"
        assert cfg.get("tabs", "action_on_double_click", default=None) == "favorite_tabs"

    def test_view_sort_defaults(self):
        cfg = Config()
        assert cfg.get("view", "sort_case_sensitive", default=None) is False
        assert cfg.get("view", "sort_natural", default=None) is False
        assert cfg.get("view", "sort_special", default=None) is False
        assert cfg.get("view", "sort_folder_mode", default=None) == "folders_first"
        assert cfg.get("view", "new_files_position", default=None) == "sorted"
        assert cfg.get("view", "updated_files_position", default=None) == "no_change"
        assert cfg.get("view", "datetime_format_long", default=None) == "%Y-%m-%d %H:%M:%S"
        assert cfg.get("view", "datetime_format_sync", default=None) == "%Y.%m.%d %H:%M:%S"

    def test_external_tools_extended(self):
        cfg = Config()
        assert cfg.get("tools", "viewer_enabled", default=None) is False
        assert cfg.get("tools", "viewer_params", default=None) == ""
        assert cfg.get("tools", "viewer_run_in_terminal", default=None) is False
        assert cfg.get("tools", "editor_enabled", default=None) is False
        assert cfg.get("tools", "editor_params", default=None) == ""
        assert cfg.get("tools", "editor_run_in_terminal", default=None) is False
        assert cfg.get("tools", "differ_enabled", default=None) is False
        assert cfg.get("tools", "differ_params", default=None) == ""
        assert cfg.get("tools", "terminal", default=None) == ""
```

**Step 3: Run test to verify it fails**

```bash
PYTHONPATH=. conda run -n ATBCmder python -m pytest src/atbcmder/tests/test_options_pages.py::TestConfigDefaults -v
```
Expected: All tests FAIL with `AssertionError` (config keys don't exist yet).

**Step 4: Add new config sections to `_DEFAULTS`**

Modify `src/atbcmder/core/config.py` — add these new sections to the `_DEFAULTS` dict (after the existing `"tools"` section, before `"bookmarks"`):

```python
    "language": {
        "po_file": "en",
        "help_lang": "en",
    },
    "packer": {
        "default_format": "zip",
        "seven_zip_path": "7z",
        "tar_path": "tar",
        "gzip_path": "gzip",
        "bzip2_path": "bzip2",
        "xz_path": "xz",
        "zip_path": "zip",
        "compression_level": 5,
        "default_archive_dir": "",
        "encrypt_header": False,
        "repeat_password": True,
        "extract_overwrite": False,
    },
    "viewer": {
        "wrap_text": False,
        "tab_size": 8,
        "max_text_width": 1024,
        "max_code_size": 128,
        "left_margin": 4,
        "line_spacing": 0,
        "show_caret": False,
        "auto_copy": True,
        "font_name": "Menlo",
        "font_size": 14,
        "image_stretch": False,
        "image_exif_rotate": True,
        "image_stretch_only_large": True,
        "image_show_transparency": False,
        "image_center": True,
        "preview_visible": False,
        "jpeg_quality": 80,
    },
    "editor": {
        "tab_width": 8,
        "right_edge": 80,
        "block_indent": 2,
        "find_word_at_cursor": True,
        "word_wrap": False,
        "font_name": "Menlo",
        "font_size": 14,
        "wait_time_ms": 2000,
    },
    "hotlist": {
        "add_target": False,
        "full_expand": False,
        "show_path_in_popup": False,
        "show_only_valid_env": True,
        "insert_position": "smart",
        "filename_style": "absolute",
        "path_relative_to": "%COMMANDER_PATH%",
    },
    "quick_search": {
        "match_beginning": True,
        "match_ending": True,
        "case_sensitive": False,
        "items": "files_and_directories",
        "diacritics": True,
    },
    "quick_filter": {
        "auto_hide": True,
        "save_session": False,
    },
    "plugins": {
        "filename_style": "absolute",
        "path_relative_to": "%COMMANDER_PATH%",
        "auto_tweak": False,
        "wcx_config_view_mode": "by_plugin",
        "dsx_list": [],
        "wcx_list": [],
        "wdx_list": [],
        "wfx_list": [],
        "wlx_list": [],
    },
    "tabs": {
        "always_visible": True,
        "confirm_close_all": True,
        "confirm_close_locked": True,
        "activate_panel_on_click": True,
        "close_on_doubleclick": True,
        "reuse_tab_when_possible": True,
        "show_asterisk_for_locked": True,
        "limit": 32,
        "position": "top",
        "action_on_double_click": "favorite_tabs",
    },
```

Also extend the existing `"tools"` section to add `*_enabled`, `*_params`, `*_run_in_terminal` fields:

```python
    "tools": {
        "viewer": "",
        "viewer_enabled": False,
        "viewer_params": "",
        "viewer_run_in_terminal": False,
        "editor": "",
        "editor_enabled": False,
        "editor_params": "",
        "editor_run_in_terminal": False,
        "differ": "",
        "differ_enabled": False,
        "differ_params": "",
        "terminal": "",
    },
```

Also add to the existing `"view"` section:

```python
        "sort_case_sensitive": False,
        "sort_natural": False,
        "sort_special": False,
        "sort_folder_mode": "folders_first",
        "new_files_position": "sorted",
        "updated_files_position": "no_change",
        "datetime_format_long": "%Y-%m-%d %H:%M:%S",
        "datetime_format_sync": "%Y.%m.%d %H:%M:%S",
```

**Step 5: Run test to verify it passes**

```bash
PYTHONPATH=. conda run -n ATBCmder python -m pytest src/atbcmder/tests/test_options_pages.py::TestConfigDefaults -v
```
Expected: All tests PASS.

**Step 6: Create `BaseOptionsPage`**

Create `src/atbcmder/ui/options/base_page.py`:

```python
"""Base class for all options pages — provides load/save helpers."""
from __future__ import annotations

from typing import Any
from PySide6.QtWidgets import QWidget

from atbcmder.core.config import Config


class BaseOptionsPage(QWidget):
    """Base options page with dirty tracking and config load/save."""

    page_title: str = "Unknown"
    page_category: str = "General"

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._dirty: bool = False
        self._cfg = Config()

    def load_settings(self) -> None:
        """Load values from config into the page widgets. Override in subclass."""
        pass

    def save_settings(self) -> None:
        """Save values from page widgets into config. Override in subclass."""
        pass

    def is_dirty(self) -> bool:
        """Return True if the page has unsaved changes."""
        return self._dirty

    def mark_dirty(self) -> None:
        self._dirty = True

    def mark_clean(self) -> None:
        self._dirty = False

    def reset_defaults(self) -> None:
        """Reset page to default values. Override in subclass."""
        pass
```

**Step 7: Write the failing test for BaseOptionsPage**

Add to `src/atbcmder/tests/test_options_pages.py`:

```python
class TestBaseOptionsPage:
    def test_creation(self, qtbot):
        from atbcmder.ui.options.base_page import BaseOptionsPage
        page = BaseOptionsPage()
        qtbot.addWidget(page)
        assert page.is_dirty() is False
        assert page.page_title == "Unknown"

    def test_mark_dirty(self, qtbot):
        from atbcmder.ui.options.base_page import BaseOptionsPage
        page = BaseOptionsPage()
        page.mark_dirty()
        assert page.is_dirty() is True
        page.mark_clean()
        assert page.is_dirty() is False
```

**Step 8: Run all tests**

```bash
PYTHONPATH=. conda run -n ATBCmder python -m pytest src/atbcmder/tests/test_options_pages.py -v
```
Expected: All PASS.

**Step 9: Commit**

```bash
git add src/atbcmder/core/config.py src/atbcmder/ui/options/base_page.py src/atbcmder/tests/test_options_pages.py
git commit -m "feat: add config defaults for 9 setting categories + BaseOptionsPage"
```

---

### Task 1: Language/Language Options Page

**Files:**
- Create: `src/atbcmder/ui/options/page_language.py`
- Modify: `src/atbcmder/ui/options/options_dialog.py`

**Step 1: Write the failing test**

Add to `src/atbcmder/tests/test_options_pages.py`:

```python
class TestLanguagePage:
    def test_creation(self, qtbot):
        from atbcmder.ui.options.page_language import LanguagePage
        page = LanguagePage()
        qtbot.addWidget(page)
        assert page.page_title == "Language"

    def test_load_settings(self, qtbot):
        from atbcmder.ui.options.page_language import LanguagePage
        page = LanguagePage()
        qtbot.addWidget(page)
        page.load_settings()
        assert page._lang_combo.count() > 0

    def test_save_settings(self, qtbot):
        from atbcmder.ui.options.page_language import LanguagePage
        from atbcmder.core.config import Config
        page = LanguagePage()
        qtbot.addWidget(page)
        page._lang_combo.setCurrentText("zh_CN")
        page.save_settings()
        assert Config().get("language", "po_file") == "zh_CN"
        Config().set("language", "po_file", "en")
```

**Step 2: Run test to verify it fails**

```bash
PYTHONPATH=. conda run -n ATBCmder python -m pytest src/atbcmder/tests/test_options_pages.py::TestLanguagePage -v
```
Expected: FAIL — module not found.

**Step 3: Create the page**

Create `src/atbcmder/ui/options/page_language.py`:

```python
"""Language/i18n options page."""
from __future__ import annotations

from PySide6.QtWidgets import (QFormLayout, QComboBox, QLabel,
                                QVBoxLayout, QGroupBox)

from atbcmder.ui.options.base_page import BaseOptionsPage
from atbcmder.core.i18n import list_available_languages


class LanguagePage(BaseOptionsPage):
    """Language selection options page."""

    page_title = "Language"
    page_category = "General"

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._build_ui()
        self.load_settings()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)

        group = QGroupBox("Language")
        form = QFormLayout(group)

        self._lang_combo = QComboBox()
        self._lang_combo.currentTextChanged.connect(self.mark_dirty)
        form.addRow(QLabel("Interface language:"), self._lang_combo)

        self._help_lang_combo = QComboBox()
        self._help_lang_combo.currentTextChanged.connect(self.mark_dirty)
        form.addRow(QLabel("Help language:"), self._help_lang_combo)

        self._note = QLabel("Changes require restart to take effect.")
        self._note.setWordWrap(True)
        form.addRow(self._note)

        layout.addWidget(group)
        layout.addStretch()

    def load_settings(self) -> None:
        from atbcmder.core.config import Config
        cfg = Config()

        # Populate language combo with available languages
        langs = list_available_languages()
        self._lang_combo.clear()
        self._lang_combo.addItems(langs)
        current = cfg.get("language", "po_file", default="en")
        idx = self._lang_combo.findText(current)
        if idx >= 0:
            self._lang_combo.setCurrentIndex(idx)

        # Help language
        self._help_lang_combo.clear()
        self._help_lang_combo.addItems(langs)
        help_lang = cfg.get("language", "help_lang", default="en")
        idx = self._help_lang_combo.findText(help_lang)
        if idx >= 0:
            self._help_lang_combo.setCurrentIndex(idx)

        self.mark_clean()

    def save_settings(self) -> None:
        from atbcmder.core.config import Config
        cfg = Config()
        cfg.set("language", "po_file", self._lang_combo.currentText())
        cfg.set("language", "help_lang", self._help_lang_combo.currentText())
        cfg.save()
        self.mark_clean()

    def reset_defaults(self) -> None:
        from atbcmder.core.config import Config
        Config().set("language", "po_file", "en")
        Config().set("language", "help_lang", "en")
        self.load_settings()
```

**Step 4: Run test to verify it passes**

```bash
PYTHONPATH=. conda run -n ATBCmder python -m pytest src/atbcmder/tests/test_options_pages.py::TestLanguagePage -v
```
Expected: PASS.

**Step 5: Commit**

```bash
git add src/atbcmder/ui/options/page_language.py src/atbcmder/tests/test_options_pages.py
git commit -m "feat: add language/i18n options page"
```

---

### Task 2: Packer/Archive Programs Options Page

**Files:**
- Create: `src/atbcmder/ui/options/page_packer.py`

**Step 1: Write the failing test**

Add to `src/atbcmder/tests/test_options_pages.py`:

```python
class TestPackerPage:
    def test_creation(self, qtbot):
        from atbcmder.ui.options.page_packer import PackerPage
        page = PackerPage()
        qtbot.addWidget(page)
        assert page.page_title == "Packer"

    def test_load_settings(self, qtbot):
        from atbcmder.ui.options.page_packer import PackerPage
        page = PackerPage()
        qtbot.addWidget(page)
        page.load_settings()
        assert page._format_combo.count() > 0

    def test_save_settings(self, qtbot):
        from atbcmder.ui.options.page_packer import PackerPage
        from atbcmder.core.config import Config
        page = PackerPage()
        qtbot.addWidget(page)
        page._sevenzip_edit.setText("/custom/7z")
        page.save_settings()
        assert Config().get("packer", "seven_zip_path") == "/custom/7z"
        Config().set("packer", "seven_zip_path", "7z")
```

**Step 2: Run test to verify it fails**

```bash
PYTHONPATH=. conda run -n ATBCmder python -m pytest src/atbcmder/tests/test_options_pages.py::TestPackerPage -v
```
Expected: FAIL — module not found.

**Step 3: Create the page**

Create `src/atbcmder/ui/options/page_packer.py`:

```python
"""Packer/archive programs configuration page."""
from __future__ import annotations

from PySide6.QtWidgets import (QFormLayout, QComboBox, QLineEdit, QLabel,
                                QVBoxLayout, QGroupBox, QCheckBox, QSpinBox,
                                QHBoxLayout, QPushButton, QFileDialog)
from PySide6.QtCore import QStandardPaths

from atbcmder.ui.options.base_page import BaseOptionsPage


ARCHIVE_FORMATS = ["zip", "7z", "tar.gz", "tar.bz2", "tar.xz", "tar", "gz", "bz2", "xz"]


class PackerPage(BaseOptionsPage):
    """Packer/archive programs options page."""

    page_title = "Packer"
    page_category = "Programs"

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._build_ui()
        self.load_settings()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)

        # Default format group
        fmt_group = QGroupBox("Default Archive Format")
        fmt_form = QFormLayout(fmt_group)
        self._format_combo = QComboBox()
        self._format_combo.addItems(ARCHIVE_FORMATS)
        self._format_combo.currentTextChanged.connect(self.mark_dirty)
        fmt_form.addRow("Default format:", self._format_combo)
        layout.addWidget(fmt_group)

        # External programs group
        prog_group = QGroupBox("External Archive Programs")
        prog_form = QFormLayout(prog_group)

        self._sevenzip_edit = self._make_browse_edit()
        prog_form.addRow("7za/7z path:", self._sevenzip_edit)

        self._tar_edit = self._make_browse_edit()
        prog_form.addRow("tar path:", self._tar_edit)

        self._gzip_edit = self._make_browse_edit()
        prog_form.addRow("gzip path:", self._gzip_edit)

        self._bzip2_edit = self._make_browse_edit()
        prog_form.addRow("bzip2 path:", self._bzip2_edit)

        self._xz_edit = self._make_browse_edit()
        prog_form.addRow("xz path:", self._xz_edit)

        self._zip_edit = self._make_browse_edit()
        prog_form.addRow("zip path:", self._zip_edit)

        layout.addWidget(prog_group)

        # Compression group
        comp_group = QGroupBox("Compression")
        comp_form = QFormLayout(comp_group)

        self._level_spin = QSpinBox()
        self._level_spin.setRange(0, 9)
        self._level_spin.valueChanged.connect(self.mark_dirty)
        comp_form.addRow("Default compression level:", self._level_spin)

        self._encrypt_check = QCheckBox("Encrypt archive header")
        self._encrypt_check.toggled.connect(self.mark_dirty)
        comp_form.addRow(self._encrypt_check)

        self._repeat_pw_check = QCheckBox("Repeat password when packing")
        self._repeat_pw_check.toggled.connect(self.mark_dirty)
        comp_form.addRow(self._repeat_pw_check)

        self._overwrite_check = QCheckBox("Overwrite on extract by default")
        self._overwrite_check.toggled.connect(self.mark_dirty)
        comp_form.addRow(self._overwrite_check)

        layout.addWidget(comp_group)
        layout.addStretch()

    def _make_browse_edit(self) -> QLineEdit:
        """Create a QLineEdit with a browse button."""
        container = QHBoxLayout()
        edit = QLineEdit()
        edit.textChanged.connect(self.mark_dirty)
        btn = QPushButton("...")
        btn.setMaximumWidth(30)
        btn.clicked.connect(lambda: self._browse(edit))
        # Wrap in a container widget
        wrapper = _BrowseWrapper()
        wlayout = QHBoxLayout(wrapper)
        wlayout.setContentsMargins(0, 0, 0, 0)
        wlayout.addWidget(edit)
        wlayout.addWidget(btn)
        # Store the edit as a child attribute
        wrapper.edit = edit
        return edit

    def _browse(self, edit: QLineEdit) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Select executable")
        if path:
            edit.setText(path)

    def load_settings(self) -> None:
        from atbcmder.core.config import Config
        cfg = Config()
        self._format_combo.setCurrentText(cfg.get("packer", "default_format", default="zip"))
        self._sevenzip_edit.setText(cfg.get("packer", "seven_zip_path", default="7z"))
        self._tar_edit.setText(cfg.get("packer", "tar_path", default="tar"))
        self._gzip_edit.setText(cfg.get("packer", "gzip_path", default="gzip"))
        self._bzip2_edit.setText(cfg.get("packer", "bzip2_path", default="bzip2"))
        self._xz_edit.setText(cfg.get("packer", "xz_path", default="xz"))
        self._zip_edit.setText(cfg.get("packer", "zip_path", default="zip"))
        self._level_spin.setValue(cfg.get("packer", "compression_level", default=5))
        self._encrypt_check.setChecked(cfg.get("packer", "encrypt_header", default=False))
        self._repeat_pw_check.setChecked(cfg.get("packer", "repeat_password", default=True))
        self._overwrite_check.setChecked(cfg.get("packer", "extract_overwrite", default=False))
        self.mark_clean()

    def save_settings(self) -> None:
        from atbcmder.core.config import Config
        cfg = Config()
        cfg.set("packer", "default_format", self._format_combo.currentText())
        cfg.set("packer", "seven_zip_path", self._sevenzip_edit.text())
        cfg.set("packer", "tar_path", self._tar_edit.text())
        cfg.set("packer", "gzip_path", self._gzip_edit.text())
        cfg.set("packer", "bzip2_path", self._bzip2_edit.text())
        cfg.set("packer", "xz_path", self._xz_edit.text())
        cfg.set("packer", "zip_path", self._zip_edit.text())
        cfg.set("packer", "compression_level", self._level_spin.value())
        cfg.set("packer", "encrypt_header", self._encrypt_check.isChecked())
        cfg.set("packer", "repeat_password", self._repeat_pw_check.isChecked())
        cfg.set("packer", "extract_overwrite", self._overwrite_check.isChecked())
        cfg.save()
        self.mark_clean()

    def reset_defaults(self) -> None:
        self.load_settings()


class _BrowseWrapper(QWidget):
    """Wrapper widget for QLineEdit + browse button."""
    pass
```

**Step 4: Run test to verify it passes**

```bash
PYTHONPATH=. conda run -n ATBCmder python -m pytest src/atbcmder/tests/test_options_pages.py::TestPackerPage -v
```
Expected: PASS.

**Step 5: Commit**

```bash
git add src/atbcmder/ui/options/page_packer.py src/atbcmder/tests/test_options_pages.py
git commit -m "feat: add packer/archive programs options page"
```

---

### Task 3: Viewer Options Page

**Files:**
- Create: `src/atbcmder/ui/options/page_viewer.py`

**Step 1: Write the failing test**

Add to `src/atbcmder/tests/test_options_pages.py`:

```python
class TestViewerPage:
    def test_creation(self, qtbot):
        from atbcmder.ui.options.page_viewer import ViewerPage
        page = ViewerPage()
        qtbot.addWidget(page)
        assert page.page_title == "Viewer"

    def test_load_save(self, qtbot):
        from atbcmder.ui.options.page_viewer import ViewerPage
        from atbcmder.core.config import Config
        page = ViewerPage()
        qtbot.addWidget(page)
        page.load_settings()
        assert page._wrap_check.isChecked() is False
        page._wrap_check.setChecked(True)
        page.save_settings()
        assert Config().get("viewer", "wrap_text") is True
        Config().set("viewer", "wrap_text", False)

    def test_external_viewer_settings(self, qtbot):
        from atbcmder.ui.options.page_viewer import ViewerPage
        from atbcmder.core.config import Config
        page = ViewerPage()
        qtbot.addWidget(page)
        page._ext_enabled_check.setChecked(True)
        page._ext_path_edit.setText("/usr/bin/less")
        page.save_settings()
        assert Config().get("tools", "viewer_enabled") is True
        assert Config().get("tools", "viewer") == "/usr/bin/less"
        Config().set("tools", "viewer_enabled", False)
        Config().set("tools", "viewer", "")
```

**Step 2: Run test to verify it fails**

```bash
PYTHONPATH=. conda run -n ATBCmder python -m pytest src/atbcmder/tests/test_options_pages.py::TestViewerPage -v
```
Expected: FAIL — module not found.

**Step 3: Create the page**

Create `src/atbcmder/ui/options/page_viewer.py`:

```python
"""Viewer options page — internal viewer settings + external viewer tool."""
from __future__ import annotations

from PySide6.QtWidgets import (QFormLayout, QCheckBox, QSpinBox, QLineEdit,
                                QVBoxLayout, QGroupBox, QLabel, QFontComboBox,
                                QPushButton, QFileDialog, QHBoxLayout, QWidget)

from atbcmder.ui.options.base_page import BaseOptionsPage


class ViewerPage(BaseOptionsPage):
    """Viewer configuration options page."""

    page_title = "Viewer"
    page_category = "Tools"

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._build_ui()
        self.load_settings()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)

        # External viewer group
        ext_group = QGroupBox("External Viewer")
        ext_form = QFormLayout(ext_group)

        self._ext_enabled_check = QCheckBox("Use external viewer")
        self._ext_enabled_check.toggled.connect(self.mark_dirty)
        ext_form.addRow(self._ext_enabled_check)

        self._ext_path_edit = QLineEdit()
        self._ext_path_edit.textChanged.connect(self.mark_dirty)
        path_row = QHBoxLayout()
        path_row.addWidget(self._ext_path_edit)
        browse_btn = QPushButton("...")
        browse_btn.setMaximumWidth(30)
        browse_btn.clicked.connect(lambda: self._browse(self._ext_path_edit))
        path_row.addWidget(browse_btn)
        path_container = QWidget()
        path_container.setLayout(path_row)
        ext_form.addRow("Program path:", path_container)

        self._ext_params_edit = QLineEdit()
        self._ext_params_edit.textChanged.connect(self.mark_dirty)
        ext_form.addRow("Parameters:", self._ext_params_edit)

        self._ext_terminal_check = QCheckBox("Run in terminal")
        self._ext_terminal_check.toggled.connect(self.mark_dirty)
        ext_form.addRow(self._ext_terminal_check)

        self._ext_keep_check = QCheckBox("Keep terminal open")
        self._ext_keep_check.toggled.connect(self.mark_dirty)
        ext_form.addRow(self._ext_keep_check)

        layout.addWidget(ext_group)

        # Internal viewer group
        int_group = QGroupBox("Internal Viewer")
        int_form = QFormLayout(int_group)

        self._font_combo = QFontComboBox()
        self._font_combo.currentFontChanged.connect(self.mark_dirty)
        int_form.addRow("Font:", self._font_combo)

        self._font_size_spin = QSpinBox()
        self._font_size_spin.setRange(6, 72)
        self._font_size_spin.valueChanged.connect(self.mark_dirty)
        int_form.addRow("Font size:", self._font_size_spin)

        self._wrap_check = QCheckBox("Wrap text")
        self._wrap_check.toggled.connect(self.mark_dirty)
        int_form.addRow(self._wrap_check)

        self._tab_spin = QSpinBox()
        self._tab_spin.setRange(1, 32)
        self._tab_spin.valueChanged.connect(self.mark_dirty)
        int_form.addRow("Tab size:", self._tab_spin)

        self._maxwidth_spin = QSpinBox()
        self._maxwidth_spin.setRange(100, 100000)
        self._maxwidth_spin.valueChanged.connect(self.mark_dirty)
        int_form.addRow("Max text width:", self._maxwidth_spin)

        self._margin_spin = QSpinBox()
        self._margin_spin.setRange(0, 100)
        self._margin_spin.valueChanged.connect(self.mark_dirty)
        int_form.addRow("Left margin:", self._margin_spin)

        self._caret_check = QCheckBox("Show caret")
        self._caret_check.toggled.connect(self.mark_dirty)
        int_form.addRow(self._caret_check)

        self._autocopy_check = QCheckBox("Auto-copy selection")
        self._autocopy_check.toggled.connect(self.mark_dirty)
        int_form.addRow(self._autocopy_check)

        layout.addWidget(int_group)

        # Image viewing group
        img_group = QGroupBox("Image Viewing")
        img_form = QFormLayout(img_group)

        self._stretch_check = QCheckBox("Stretch images")
        self._stretch_check.toggled.connect(self.mark_dirty)
        img_form.addRow(self._stretch_check)

        self._stretch_large_check = QCheckBox("Stretch only large images")
        self._stretch_large_check.toggled.connect(self.mark_dirty)
        img_form.addRow(self._stretch_large_check)

        self._exif_check = QCheckBox("Auto-rotate by EXIF")
        self._exif_check.toggled.connect(self.mark_dirty)
        img_form.addRow(self._exif_check)

        self._transparency_check = QCheckBox("Show transparency")
        self._transparency_check.toggled.connect(self.mark_dirty)
        img_form.addRow(self._transparency_check)

        self._center_check = QCheckBox("Center images")
        self._center_check.toggled.connect(self.mark_dirty)
        img_form.addRow(self._center_check)

        layout.addWidget(img_group)
        layout.addStretch()

    def _browse(self, edit: QLineEdit) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Select program")
        if path:
            edit.setText(path)

    def load_settings(self) -> None:
        from atbcmder.core.config import Config
        cfg = Config()
        self._ext_enabled_check.setChecked(cfg.get("tools", "viewer_enabled", default=False))
        self._ext_path_edit.setText(cfg.get("tools", "viewer", default=""))
        self._ext_params_edit.setText(cfg.get("tools", "viewer_params", default=""))
        self._ext_terminal_check.setChecked(cfg.get("tools", "viewer_run_in_terminal", default=False))

        font_name = cfg.get("viewer", "font_name", default="Menlo")
        from PySide6.QtGui import QFont
        self._font_combo.setCurrentFont(QFont(font_name))
        self._font_size_spin.setValue(cfg.get("viewer", "font_size", default=14))
        self._wrap_check.setChecked(cfg.get("viewer", "wrap_text", default=False))
        self._tab_spin.setValue(cfg.get("viewer", "tab_size", default=8))
        self._maxwidth_spin.setValue(cfg.get("viewer", "max_text_width", default=1024))
        self._margin_spin.setValue(cfg.get("viewer", "left_margin", default=4))
        self._caret_check.setChecked(cfg.get("viewer", "show_caret", default=False))
        self._autocopy_check.setChecked(cfg.get("viewer", "auto_copy", default=True))

        self._stretch_check.setChecked(cfg.get("viewer", "image_stretch", default=False))
        self._stretch_large_check.setChecked(cfg.get("viewer", "image_stretch_only_large", default=True))
        self._exif_check.setChecked(cfg.get("viewer", "image_exif_rotate", default=True))
        self._transparency_check.setChecked(cfg.get("viewer", "image_show_transparency", default=False))
        self._center_check.setChecked(cfg.get("viewer", "image_center", default=True))
        self.mark_clean()

    def save_settings(self) -> None:
        from atbcmder.core.config import Config
        cfg = Config()
        cfg.set("tools", "viewer_enabled", self._ext_enabled_check.isChecked())
        cfg.set("tools", "viewer", self._ext_path_edit.text())
        cfg.set("tools", "viewer_params", self._ext_params_edit.text())
        cfg.set("tools", "viewer_run_in_terminal", self._ext_terminal_check.isChecked())

        cfg.set("viewer", "font_name", self._font_combo.currentFont().family())
        cfg.set("viewer", "font_size", self._font_size_spin.value())
        cfg.set("viewer", "wrap_text", self._wrap_check.isChecked())
        cfg.set("viewer", "tab_size", self._tab_spin.value())
        cfg.set("viewer", "max_text_width", self._maxwidth_spin.value())
        cfg.set("viewer", "left_margin", self._margin_spin.value())
        cfg.set("viewer", "show_caret", self._caret_check.isChecked())
        cfg.set("viewer", "auto_copy", self._autocopy_check.isChecked())

        cfg.set("viewer", "image_stretch", self._stretch_check.isChecked())
        cfg.set("viewer", "image_stretch_only_large", self._stretch_large_check.isChecked())
        cfg.set("viewer", "image_exif_rotate", self._exif_check.isChecked())
        cfg.set("viewer", "image_show_transparency", self._transparency_check.isChecked())
        cfg.set("viewer", "image_center", self._center_check.isChecked())
        cfg.save()
        self.mark_clean()
```

**Step 4: Run test to verify it passes**

```bash
PYTHONPATH=. conda run -n ATBCmder python -m pytest src/atbcmder/tests/test_options_pages.py::TestViewerPage -v
```
Expected: PASS.

**Step 5: Commit**

```bash
git add src/atbcmder/ui/options/page_viewer.py src/atbcmder/tests/test_options_pages.py
git commit -m "feat: add viewer options page (external + internal settings)"
```

---

### Task 4: Editor Options Page

**Files:**
- Create: `src/atbcmder/ui/options/page_editor.py`

**Step 1: Write the failing test**

Add to `src/atbcmder/tests/test_options_pages.py`:

```python
class TestEditorPage:
    def test_creation(self, qtbot):
        from atbcmder.ui.options.page_editor import EditorPage
        page = EditorPage()
        qtbot.addWidget(page)
        assert page.page_title == "Editor"

    def test_load_save(self, qtbot):
        from atbcmder.ui.options.page_editor import EditorPage
        from atbcmder.core.config import Config
        page = EditorPage()
        qtbot.addWidget(page)
        page.load_settings()
        assert page._tab_spin.value() == 8
        page._tab_spin.setValue(4)
        page.save_settings()
        assert Config().get("editor", "tab_width") == 4
        Config().set("editor", "tab_width", 8)

    def test_external_editor(self, qtbot):
        from atbcmder.ui.options.page_editor import EditorPage
        from atbcmder.core.config import Config
        page = EditorPage()
        qtbot.addWidget(page)
        page._ext_enabled_check.setChecked(True)
        page._ext_path_edit.setText("/usr/bin/vim")
        page.save_settings()
        assert Config().get("tools", "editor_enabled") is True
        assert Config().get("tools", "editor") == "/usr/bin/vim"
        Config().set("tools", "editor_enabled", False)
        Config().set("tools", "editor", "")
```

**Step 2: Run test to verify it fails**

```bash
PYTHONPATH=. conda run -n ATBCmder python -m pytest src/atbcmder/tests/test_options_pages.py::TestEditorPage -v
```
Expected: FAIL.

**Step 3: Create the page**

Create `src/atbcmder/ui/options/page_editor.py`:

```python
"""Editor options page — internal editor settings + external editor tool."""
from __future__ import annotations

from PySide6.QtWidgets import (QFormLayout, QCheckBox, QSpinBox, QLineEdit,
                                QVBoxLayout, QGroupBox, QFontComboBox,
                                QPushButton, QFileDialog, QWidget)
from PySide6.QtGui import QFont

from atbcmder.ui.options.base_page import BaseOptionsPage


class EditorPage(BaseOptionsPage):
    """Editor configuration options page."""

    page_title = "Editor"
    page_category = "Tools"

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._build_ui()
        self.load_settings()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)

        # External editor
        ext_group = QGroupBox("External Editor")
        ext_form = QFormLayout(ext_group)

        self._ext_enabled_check = QCheckBox("Use external editor")
        self._ext_enabled_check.toggled.connect(self.mark_dirty)
        ext_form.addRow(self._ext_enabled_check)

        self._ext_path_edit = QLineEdit()
        self._ext_path_edit.textChanged.connect(self.mark_dirty)
        ext_form.addRow("Program path:", self._ext_path_edit)

        self._ext_params_edit = QLineEdit()
        self._ext_params_edit.textChanged.connect(self.mark_dirty)
        ext_form.addRow("Parameters:", self._ext_params_edit)

        self._ext_terminal_check = QCheckBox("Run in terminal")
        self._ext_terminal_check.toggled.connect(self.mark_dirty)
        ext_form.addRow(self._ext_terminal_check)

        layout.addWidget(ext_group)

        # Internal editor
        int_group = QGroupBox("Internal Editor")
        int_form = QFormLayout(int_group)

        self._font_combo = QFontComboBox()
        self._font_combo.currentFontChanged.connect(self.mark_dirty)
        int_form.addRow("Font:", self._font_combo)

        self._font_size_spin = QSpinBox()
        self._font_size_spin.setRange(6, 72)
        self._font_size_spin.valueChanged.connect(self.mark_dirty)
        int_form.addRow("Font size:", self._font_size_spin)

        self._tab_spin = QSpinBox()
        self._tab_spin.setRange(1, 32)
        self._tab_spin.valueChanged.connect(self.mark_dirty)
        int_form.addRow("Tab width:", self._tab_spin)

        self._edge_spin = QSpinBox()
        self._edge_spin.setRange(0, 500)
        self._edge_spin.valueChanged.connect(self.mark_dirty)
        int_form.addRow("Right margin:", self._edge_spin)

        self._indent_spin = QSpinBox()
        self._indent_spin.setRange(0, 20)
        self._indent_spin.valueChanged.connect(self.mark_dirty)
        int_form.addRow("Block indent:", self._indent_spin)

        self._wordwrap_check = QCheckBox("Word wrap")
        self._wordwrap_check.toggled.connect(self.mark_dirty)
        int_form.addRow(self._wordwrap_check)

        self._findcursor_check = QCheckBox("Find word at cursor")
        self._findcursor_check.toggled.connect(self.mark_dirty)
        int_form.addRow(self._findcursor_check)

        self._wait_spin = QSpinBox()
        self._wait_spin.setRange(0, 10000)
        self._wait_spin.setSuffix(" ms")
        self._wait_spin.valueChanged.connect(self.mark_dirty)
        int_form.addRow("Wait time before open:", self._wait_spin)

        layout.addWidget(int_group)
        layout.addStretch()

    def load_settings(self) -> None:
        from atbcmder.core.config import Config
        cfg = Config()

        self._ext_enabled_check.setChecked(cfg.get("tools", "editor_enabled", default=False))
        self._ext_path_edit.setText(cfg.get("tools", "editor", default=""))
        self._ext_params_edit.setText(cfg.get("tools", "editor_params", default=""))
        self._ext_terminal_check.setChecked(cfg.get("tools", "editor_run_in_terminal", default=False))

        self._font_combo.setCurrentFont(QFont(cfg.get("editor", "font_name", default="Menlo")))
        self._font_size_spin.setValue(cfg.get("editor", "font_size", default=14))
        self._tab_spin.setValue(cfg.get("editor", "tab_width", default=8))
        self._edge_spin.setValue(cfg.get("editor", "right_edge", default=80))
        self._indent_spin.setValue(cfg.get("editor", "block_indent", default=2))
        self._wordwrap_check.setChecked(cfg.get("editor", "word_wrap", default=False))
        self._findcursor_check.setChecked(cfg.get("editor", "find_word_at_cursor", default=True))
        self._wait_spin.setValue(cfg.get("editor", "wait_time_ms", default=2000))
        self.mark_clean()

    def save_settings(self) -> None:
        from atbcmder.core.config import Config
        cfg = Config()

        cfg.set("tools", "editor_enabled", self._ext_enabled_check.isChecked())
        cfg.set("tools", "editor", self._ext_path_edit.text())
        cfg.set("tools", "editor_params", self._ext_params_edit.text())
        cfg.set("tools", "editor_run_in_terminal", self._ext_terminal_check.isChecked())

        cfg.set("editor", "font_name", self._font_combo.currentFont().family())
        cfg.set("editor", "font_size", self._font_size_spin.value())
        cfg.set("editor", "tab_width", self._tab_spin.value())
        cfg.set("editor", "right_edge", self._edge_spin.value())
        cfg.set("editor", "block_indent", self._indent_spin.value())
        cfg.set("editor", "word_wrap", self._wordwrap_check.isChecked())
        cfg.set("editor", "find_word_at_cursor", self._findcursor_check.isChecked())
        cfg.set("editor", "wait_time_ms", self._wait_spin.value())
        cfg.save()
        self.mark_clean()
```

**Step 4: Run test → Pass**

**Step 5: Commit**

```bash
git add src/atbcmder/ui/options/page_editor.py src/atbcmder/tests/test_options_pages.py
git commit -m "feat: add editor options page (external + internal settings)"
```

---

### Task 5: Directory Hotlist Options Page

**Files:**
- Create: `src/atbcmder/ui/options/page_hotlist.py`

**Step 1: Write the failing test**

Add to `src/atbcmder/tests/test_options_pages.py`:

```python
class TestHotlistPage:
    def test_creation(self, qtbot):
        from atbcmder.ui.options.page_hotlist import DirectoryHotlistPage
        page = DirectoryHotlistPage()
        qtbot.addWidget(page)
        assert page.page_title == "Directory Hotlist"

    def test_load_save(self, qtbot):
        from atbcmder.ui.options.page_hotlist import DirectoryHotlistPage
        from atbcmder.core.config import Config
        page = DirectoryHotlistPage()
        qtbot.addWidget(page)
        page.load_settings()
        assert page._add_target_check.isChecked() is False
        page._add_target_check.setChecked(True)
        page.save_settings()
        assert Config().get("hotlist", "add_target") is True
        Config().set("hotlist", "add_target", False)
```

**Step 2: Run test → FAIL**

**Step 3: Create the page**

Create `src/atbcmder/ui/options/page_hotlist.py`:

```python
"""Directory hotlist/bookmarks options page."""
from __future__ import annotations

from PySide6.QtWidgets import (QFormLayout, QCheckBox, QComboBox, QLineEdit,
                                QVBoxLayout, QGroupBox, QLabel)

from atbcmder.ui.options.base_page import BaseOptionsPage


class DirectoryHotlistPage(BaseOptionsPage):
    """Directory hotlist configuration options page."""

    page_title = "Directory Hotlist"
    page_category = "General"

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._build_ui()
        self.load_settings()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)

        group = QGroupBox("Directory Hotlist Options")
        form = QFormLayout(group)

        self._add_target_check = QCheckBox("Add target panel to hotlist entries")
        self._add_target_check.toggled.connect(self.mark_dirty)
        form.addRow(self._add_target_check)

        self._full_expand_check = QCheckBox("Fully expand hotlist tree on open")
        self._full_expand_check.toggled.connect(self.mark_dirty)
        form.addRow(self._full_expand_check)

        self._show_path_check = QCheckBox("Show path in hotlist popup")
        self._show_path_check.toggled.connect(self.mark_dirty)
        form.addRow(self._show_path_check)

        self._show_valid_check = QCheckBox("Show only valid environment variables")
        self._show_valid_check.toggled.connect(self.mark_dirty)
        form.addRow(self._show_valid_check)

        self._insert_combo = QComboBox()
        self._insert_combo.addItems(["smart", "top", "bottom"])
        self._insert_combo.currentTextChanged.connect(self.mark_dirty)
        form.addRow("Where to add new entries:", self._insert_combo)

        self._filename_combo = QComboBox()
        self._filename_combo.addItems(["absolute", "relative"])
        self._filename_combo.currentTextChanged.connect(self.mark_dirty)
        form.addRow("Filename style:", self._filename_combo)

        self._relative_edit = QLineEdit()
        self._relative_edit.textChanged.connect(self.mark_dirty)
        form.addRow("Path relative to:", self._relative_edit)

        layout.addWidget(group)
        layout.addStretch()

    def load_settings(self) -> None:
        from atbcmder.core.config import Config
        cfg = Config()
        self._add_target_check.setChecked(cfg.get("hotlist", "add_target", default=False))
        self._full_expand_check.setChecked(cfg.get("hotlist", "full_expand", default=False))
        self._show_path_check.setChecked(cfg.get("hotlist", "show_path_in_popup", default=False))
        self._show_valid_check.setChecked(cfg.get("hotlist", "show_only_valid_env", default=True))
        self._insert_combo.setCurrentText(cfg.get("hotlist", "insert_position", default="smart"))
        self._filename_combo.setCurrentText(cfg.get("hotlist", "filename_style", default="absolute"))
        self._relative_edit.setText(cfg.get("hotlist", "path_relative_to", default="%COMMANDER_PATH%"))
        self.mark_clean()

    def save_settings(self) -> None:
        from atbcmder.core.config import Config
        cfg = Config()
        cfg.set("hotlist", "add_target", self._add_target_check.isChecked())
        cfg.set("hotlist", "full_expand", self._full_expand_check.isChecked())
        cfg.set("hotlist", "show_path_in_popup", self._show_path_check.isChecked())
        cfg.set("hotlist", "show_only_valid_env", self._show_valid_check.isChecked())
        cfg.set("hotlist", "insert_position", self._insert_combo.currentText())
        cfg.set("hotlist", "filename_style", self._filename_combo.currentText())
        cfg.set("hotlist", "path_relative_to", self._relative_edit.text())
        cfg.save()
        self.mark_clean()
```

**Step 4: Run test → Pass**

**Step 5: Commit**

```bash
git add src/atbcmder/ui/options/page_hotlist.py src/atbcmder/tests/test_options_pages.py
git commit -m "feat: add directory hotlist options page"
```

---

### Task 6: Quick Search/Filter Options Page

**Files:**
- Create: `src/atbcmder/ui/options/page_quicksearch.py`

**Step 1: Write the failing test**

Add to `src/atbcmder/tests/test_options_pages.py`:

```python
class TestQuickSearchPage:
    def test_creation(self, qtbot):
        from atbcmder.ui.options.page_quicksearch import QuickSearchPage
        page = QuickSearchPage()
        qtbot.addWidget(page)
        assert page.page_title == "Quick Search/Filter"

    def test_load_save(self, qtbot):
        from atbcmder.ui.options.page_quicksearch import QuickSearchPage
        from atbcmder.core.config import Config
        page = QuickSearchPage()
        qtbot.addWidget(page)
        page.load_settings()
        assert page._case_check.isChecked() is False
        page._case_check.setChecked(True)
        page.save_settings()
        assert Config().get("quick_search", "case_sensitive") is True
        Config().set("quick_search", "case_sensitive", False)
```

**Step 2: Run test → FAIL**

**Step 3: Create the page**

Create `src/atbcmder/ui/options/page_quicksearch.py`:

```python
"""Quick search/filter options page."""
from __future__ import annotations

from PySide6.QtWidgets import (QFormLayout, QCheckBox, QComboBox,
                                QVBoxLayout, QGroupBox, QRadioButton,
                                QButtonGroup, QWidget)

from atbcmder.ui.options.base_page import BaseOptionsPage


class QuickSearchPage(BaseOptionsPage):
    """Quick search and quick filter configuration options page."""

    page_title = "Quick Search/Filter"
    page_category = "General"

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._build_ui()
        self.load_settings()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)

        # Quick Search group
        search_group = QGroupBox("Quick Search")
        search_form = QFormLayout(search_group)

        self._beginning_check = QCheckBox("Match beginning of filename")
        self._beginning_check.toggled.connect(self.mark_dirty)
        search_form.addRow(self._beginning_check)

        self._ending_check = QCheckBox("Match ending of filename")
        self._ending_check.toggled.connect(self.mark_dirty)
        search_form.addRow(self._ending_check)

        self._case_check = QCheckBox("Case sensitive")
        self._case_check.toggled.connect(self.mark_dirty)
        search_form.addRow(self._case_check)

        self._diacritics_check = QCheckBox("Diacritics sensitive")
        self._diacritics_check.toggled.connect(self.mark_dirty)
        search_form.addRow(self._diacritics_check)

        self._items_combo = QComboBox()
        self._items_combo.addItems(["files_and_directories", "files", "directories"])
        self._items_combo.currentTextChanged.connect(self.mark_dirty)
        search_form.addRow("Items to search:", self._items_combo)

        layout.addWidget(search_group)

        # Quick Filter group
        filter_group = QGroupBox("Quick Filter")
        filter_form = QFormLayout(filter_group)

        self._autohide_check = QCheckBox("Auto-hide filter bar when empty")
        self._autohide_check.toggled.connect(self.mark_dirty)
        filter_form.addRow(self._autohide_check)

        self._save_session_check = QCheckBox("Save session modifications")
        self._save_session_check.toggled.connect(self.mark_dirty)
        filter_form.addRow(self._save_session_check)

        layout.addWidget(filter_group)
        layout.addStretch()

    def load_settings(self) -> None:
        from atbcmder.core.config import Config
        cfg = Config()
        self._beginning_check.setChecked(cfg.get("quick_search", "match_beginning", default=True))
        self._ending_check.setChecked(cfg.get("quick_search", "match_ending", default=True))
        self._case_check.setChecked(cfg.get("quick_search", "case_sensitive", default=False))
        self._diacritics_check.setChecked(cfg.get("quick_search", "diacritics", default=True))
        self._items_combo.setCurrentText(cfg.get("quick_search", "items", default="files_and_directories"))
        self._autohide_check.setChecked(cfg.get("quick_filter", "auto_hide", default=True))
        self._save_session_check.setChecked(cfg.get("quick_filter", "save_session", default=False))
        self.mark_clean()

    def save_settings(self) -> None:
        from atbcmder.core.config import Config
        cfg = Config()
        cfg.set("quick_search", "match_beginning", self._beginning_check.isChecked())
        cfg.set("quick_search", "match_ending", self._ending_check.isChecked())
        cfg.set("quick_search", "case_sensitive", self._case_check.isChecked())
        cfg.set("quick_search", "diacritics", self._diacritics_check.isChecked())
        cfg.set("quick_search", "items", self._items_combo.currentText())
        cfg.set("quick_filter", "auto_hide", self._autohide_check.isChecked())
        cfg.set("quick_filter", "save_session", self._save_session_check.isChecked())
        cfg.save()
        self.mark_clean()
```

**Step 4: Run test → Pass**

**Step 5: Commit**

```bash
git add src/atbcmder/ui/options/page_quicksearch.py src/atbcmder/tests/test_options_pages.py
git commit -m "feat: add quick search/filter options page"
```

---

### Task 7: Plugin Management Options Page

**Files:**
- Create: `src/atbcmder/ui/options/page_plugins.py`

**Step 1: Write the failing test**

Add to `src/atbcmder/tests/test_options_pages.py`:

```python
class TestPluginsPage:
    def test_creation(self, qtbot):
        from atbcmder.ui.options.page_plugins import PluginsPage
        page = PluginsPage()
        qtbot.addWidget(page)
        assert page.page_title == "Plugins"

    def test_load_save(self, qtbot):
        from atbcmder.ui.options.page_plugins import PluginsPage
        from atbcmder.core.config import Config
        page = PluginsPage()
        qtbot.addWidget(page)
        page.load_settings()
        assert page._auto_tweak_check.isChecked() is False
        page._auto_tweak_check.setChecked(True)
        page.save_settings()
        assert Config().get("plugins", "auto_tweak") is True
        Config().set("plugins", "auto_tweak", False)
```

**Step 2: Run test → FAIL**

**Step 3: Create the page**

Create `src/atbcmder/ui/options/page_plugins.py`:

```python
"""Plugin management options page — DSX/WCX/WDX/WFX/WLX plugin lists."""
from __future__ import annotations

from PySide6.QtWidgets import (QFormLayout, QCheckBox, QComboBox,
                                QVBoxLayout, QGroupBox, QTabWidget,
                                QTableWidget, QTableWidgetItem,
                                QPushButton, QHBoxLayout, QHeaderView,
                                QLabel)

from atbcmder.ui.options.base_page import BaseOptionsPage


PLUGIN_HEADERS = ["Name", "Path", "Enabled", "Priority"]


class PluginsPage(BaseOptionsPage):
    """Plugin management options page."""

    page_title = "Plugins"
    page_category = "Programs"

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._build_ui()
        self.load_settings()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)

        # General plugin settings
        gen_group = QGroupBox("General Plugin Settings")
        gen_form = QFormLayout(gen_group)

        self._filename_combo = QComboBox()
        self._filename_combo.addItems(["absolute", "relative"])
        self._filename_combo.currentTextChanged.connect(self.mark_dirty)
        gen_form.addRow("Filename style:", self._filename_combo)

        self._relative_edit = QComboBox()
        self._relative_edit.setEditable(True)
        self._relative_edit.addItem("%COMMANDER_PATH%")
        self._relative_edit.currentTextChanged.connect(self.mark_dirty)
        gen_form.addRow("Path relative to:", self._relative_edit)

        self._auto_tweak_check = QCheckBox("Auto-tweak plugins on startup")
        self._auto_tweak_check.toggled.connect(self.mark_dirty)
        gen_form.addRow(self._auto_tweak_check)

        self._wcx_view_combo = QComboBox()
        self._wcx_view_combo.addItems(["by_plugin", "by_archive"])
        self._wcx_view_combo.currentTextChanged.connect(self.mark_dirty)
        gen_form.addRow("WCX config view mode:", self._wcx_view_combo)

        layout.addWidget(gen_group)

        # Plugin lists tabs
        self._tabs = QTabWidget()
        self._tabs.addTab(self._make_plugin_tab("DSX (Search)"), "DSX")
        self._tabs.addTab(self._make_plugin_tab("WCX (Packer)"), "WCX")
        self._tabs.addTab(self._make_plugin_tab("WDX (Content)"), "WDX")
        self._tabs.addTab(self._make_plugin_tab("WFX (Filesystem)"), "WFX")
        self._tabs.addTab(self._make_plugin_tab("WLX (Lister)"), "WLX")
        layout.addWidget(self._tabs)
        layout.addStretch()

    def _make_plugin_tab(self, label: str) -> QWidget:
        """Create a tab widget with a plugin table + add/remove buttons."""
        from PySide6.QtWidgets import QWidget
        container = QWidget()
        vlayout = QVBoxLayout(container)

        table = QTableWidget(0, 4)
        table.setHorizontalHeaderLabels(PLUGIN_HEADERS)
        table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        vlayout.addWidget(table)

        btn_row = QHBoxLayout()
        add_btn = QPushButton("Add...")
        remove_btn = QPushButton("Remove")
        config_btn = QPushButton("Configure...")
        btn_row.addWidget(add_btn)
        btn_row.addWidget(remove_btn)
        btn_row.addStretch()
        btn_row.addWidget(config_btn)
        vlayout.addLayout(btn_row)

        return container

    def load_settings(self) -> None:
        from atbcmder.core.config import Config
        cfg = Config()
        self._filename_combo.setCurrentText(cfg.get("plugins", "filename_style", default="absolute"))
        self._relative_edit.setCurrentText(cfg.get("plugins", "path_relative_to", default="%COMMANDER_PATH%"))
        self._auto_tweak_check.setChecked(cfg.get("plugins", "auto_tweak", default=False))
        self._wcx_view_combo.setCurrentText(cfg.get("plugins", "wcx_config_view_mode", default="by_plugin"))
        self.mark_clean()

    def save_settings(self) -> None:
        from atbcmder.core.config import Config
        cfg = Config()
        cfg.set("plugins", "filename_style", self._filename_combo.currentText())
        cfg.set("plugins", "path_relative_to", self._relative_edit.currentText())
        cfg.set("plugins", "auto_tweak", self._auto_tweak_check.isChecked())
        cfg.set("plugins", "wcx_config_view_mode", self._wcx_view_combo.currentText())
        cfg.save()
        self.mark_clean()
```

**Step 4: Run test → Pass**

**Step 5: Commit**

```bash
git add src/atbcmder/ui/options/page_plugins.py src/atbcmder/tests/test_options_pages.py
git commit -m "feat: add plugin management options page"
```

---

### Task 8: Folder Tabs Management Options Page

**Files:**
- Create: `src/atbcmder/ui/options/page_tabs.py`

**Step 1: Write the failing test**

Add to `src/atbcmder/tests/test_options_pages.py`:

```python
class TestTabsPage:
    def test_creation(self, qtbot):
        from atbcmder.ui.options.page_tabs import TabsPage
        page = TabsPage()
        qtbot.addWidget(page)
        assert page.page_title == "Folder Tabs"

    def test_load_save(self, qtbot):
        from atbcmder.ui.options.page_tabs import TabsPage
        from atbcmder.core.config import Config
        page = TabsPage()
        qtbot.addWidget(page)
        page.load_settings()
        assert page._visible_check.isChecked() is True
        page._visible_check.setChecked(False)
        page.save_settings()
        assert Config().get("tabs", "always_visible") is False
        Config().set("tabs", "always_visible", True)

    def test_limit_spin(self, qtbot):
        from atbcmder.ui.options.page_tabs import TabsPage
        from atbcmder.core.config import Config
        page = TabsPage()
        qtbot.addWidget(page)
        page._limit_spin.setValue(10)
        page.save_settings()
        assert Config().get("tabs", "limit") == 10
        Config().set("tabs", "limit", 32)
```

**Step 2: Run test → FAIL**

**Step 3: Create the page**

Create `src/atbcmder/ui/options/page_tabs.py`:

```python
"""Folder tabs management options page."""
from __future__ import annotations

from PySide6.QtWidgets import (QFormLayout, QCheckBox, QComboBox, QSpinBox,
                                QVBoxLayout, QGroupBox)

from atbcmder.ui.options.base_page import BaseOptionsPage


class TabsPage(BaseOptionsPage):
    """Folder tabs configuration options page."""

    page_title = "Folder Tabs"
    page_category = "General"

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._build_ui()
        self.load_settings()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)

        # Tab behavior group
        behavior_group = QGroupBox("Tab Behavior")
        behavior_form = QFormLayout(behavior_group)

        self._visible_check = QCheckBox("Always show tab bar")
        self._visible_check.toggled.connect(self.mark_dirty)
        behavior_form.addRow(self._visible_check)

        self._confirm_close_check = QCheckBox("Confirm close all tabs")
        self._confirm_close_check.toggled.connect(self.mark_dirty)
        behavior_form.addRow(self._confirm_close_check)

        self._confirm_locked_check = QCheckBox("Confirm close locked tabs")
        self._confirm_locked_check.toggled.connect(self.mark_dirty)
        behavior_form.addRow(self._confirm_locked_check)

        self._activate_on_click_check = QCheckBox("Activate panel on tab click")
        self._activate_on_click_check.toggled.connect(self.mark_dirty)
        behavior_form.addRow(self._activate_on_click_check)

        self._close_on_dblclick_check = QCheckBox("Close tab on double-click")
        self._close_on_dblclick_check.toggled.connect(self.mark_dirty)
        behavior_form.addRow(self._close_on_dblclick_check)

        self._reuse_check = QCheckBox("Reuse existing tab when possible")
        self._reuse_check.toggled.connect(self.mark_dirty)
        behavior_form.addRow(self._reuse_check)

        self._asterisk_check = QCheckBox("Show asterisk (*) for locked tabs")
        self._asterisk_check.toggled.connect(self.mark_dirty)
        behavior_form.addRow(self._asterisk_check)

        layout.addWidget(behavior_group)

        # Tab appearance group
        appear_group = QGroupBox("Tab Appearance")
        appear_form = QFormLayout(appear_group)

        self._limit_spin = QSpinBox()
        self._limit_spin.setRange(1, 100)
        self._limit_spin.valueChanged.connect(self.mark_dirty)
        appear_form.addRow("Max tab name length:", self._limit_spin)

        self._position_combo = QComboBox()
        self._position_combo.addItems(["top", "bottom"])
        self._position_combo.currentTextChanged.connect(self.mark_dirty)
        appear_form.addRow("Tab position:", self._position_combo)

        self._dblclick_combo = QComboBox()
        self._dblclick_combo.addItems(["favorite_tabs", "close_tab", "do_nothing"])
        self._dblclick_combo.currentTextChanged.connect(self.mark_dirty)
        appear_form.addRow("Double-click action:", self._dblclick_combo)

        layout.addWidget(appear_group)
        layout.addStretch()

    def load_settings(self) -> None:
        from atbcmder.core.config import Config
        cfg = Config()
        self._visible_check.setChecked(cfg.get("tabs", "always_visible", default=True))
        self._confirm_close_check.setChecked(cfg.get("tabs", "confirm_close_all", default=True))
        self._confirm_locked_check.setChecked(cfg.get("tabs", "confirm_close_locked", default=True))
        self._activate_on_click_check.setChecked(cfg.get("tabs", "activate_panel_on_click", default=True))
        self._close_on_dblclick_check.setChecked(cfg.get("tabs", "close_on_doubleclick", default=True))
        self._reuse_check.setChecked(cfg.get("tabs", "reuse_tab_when_possible", default=True))
        self._asterisk_check.setChecked(cfg.get("tabs", "show_asterisk_for_locked", default=True))
        self._limit_spin.setValue(cfg.get("tabs", "limit", default=32))
        self._position_combo.setCurrentText(cfg.get("tabs", "position", default="top"))
        self._dblclick_combo.setCurrentText(cfg.get("tabs", "action_on_double_click", default="favorite_tabs"))
        self.mark_clean()

    def save_settings(self) -> None:
        from atbcmder.core.config import Config
        cfg = Config()
        cfg.set("tabs", "always_visible", self._visible_check.isChecked())
        cfg.set("tabs", "confirm_close_all", self._confirm_close_check.isChecked())
        cfg.set("tabs", "confirm_close_locked", self._confirm_locked_check.isChecked())
        cfg.set("tabs", "activate_panel_on_click", self._activate_on_click_check.isChecked())
        cfg.set("tabs", "close_on_doubleclick", self._close_on_dblclick_check.isChecked())
        cfg.set("tabs", "reuse_tab_when_possible", self._reuse_check.isChecked())
        cfg.set("tabs", "show_asterisk_for_locked", self._asterisk_check.isChecked())
        cfg.set("tabs", "limit", self._limit_spin.value())
        cfg.set("tabs", "position", self._position_combo.currentText())
        cfg.set("tabs", "action_on_double_click", self._dblclick_combo.currentText())
        cfg.save()
        self.mark_clean()
```

**Step 4: Run test → Pass**

**Step 5: Commit**

```bash
git add src/atbcmder/ui/options/page_tabs.py src/atbcmder/tests/test_options_pages.py
git commit -m "feat: add folder tabs management options page"
```

---

### Task 9: File View Advanced Options Page

**Files:**
- Create: `src/atbcmder/ui/options/page_fileview.py`

**Step 1: Write the failing test**

Add to `src/atbcmder/tests/test_options_pages.py`:

```python
class TestFileViewPage:
    def test_creation(self, qtbot):
        from atbcmder.ui.options.page_fileview import FileViewPage
        page = FileViewPage()
        qtbot.addWidget(page)
        assert page.page_title == "File Views"

    def test_load_save(self, qtbot):
        from atbcmder.ui.options.page_fileview import FileViewPage
        from atbcmder.core.config import Config
        page = FileViewPage()
        qtbot.addWidget(page)
        page.load_settings()
        assert page._case_check.isChecked() is False
        page._case_check.setChecked(True)
        page.save_settings()
        assert Config().get("view", "sort_case_sensitive") is True
        Config().set("view", "sort_case_sensitive", False)

    def test_date_format(self, qtbot):
        from atbcmder.ui.options.page_fileview import FileViewPage
        from atbcmder.core.config import Config
        page = FileViewPage()
        qtbot.addWidget(page)
        page._datetime_edit.setText("%d/%m/%Y")
        page.save_settings()
        assert Config().get("view", "datetime_format_long") == "%d/%m/%Y"
        Config().set("view", "datetime_format_long", "%Y-%m-%d %H:%M:%S")
```

**Step 2: Run test → FAIL**

**Step 3: Create the page**

Create `src/atbcmder/ui/options/page_fileview.py`:

```python
"""File view advanced options page — sorting, case sensitivity, date format."""
from __future__ import annotations

from PySide6.QtWidgets import (QFormLayout, QCheckBox, QComboBox, QLineEdit,
                                QVBoxLayout, QGroupBox, QLabel)

from atbcmder.ui.options.base_page import BaseOptionsPage


class FileViewPage(BaseOptionsPage):
    """File view configuration options page."""

    page_title = "File Views"
    page_category = "General"

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._build_ui()
        self.load_settings()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)

        # Sorting group
        sort_group = QGroupBox("Sorting")
        sort_form = QFormLayout(sort_group)

        self._case_check = QCheckBox("Case sensitive sorting")
        self._case_check.toggled.connect(self.mark_dirty)
        sort_form.addRow(self._case_check)

        self._natural_check = QCheckBox("Natural (numeric) sorting")
        self._natural_check.toggled.connect(self.mark_dirty)
        sort_form.addRow(self._natural_check)

        self._special_check = QCheckBox("Special sorting")
        self._special_check.toggled.connect(self.mark_dirty)
        sort_form.addRow(self._special_check)

        self._folder_combo = QComboBox()
        self._folder_combo.addItems(["folders_first", "files_first", "mixed"])
        self._folder_combo.currentTextChanged.connect(self.mark_dirty)
        sort_form.addRow("Folder sort mode:", self._folder_combo)

        self._new_combo = QComboBox()
        self._new_combo.addItems(["sorted", "top", "bottom"])
        self._new_combo.currentTextChanged.connect(self.mark_dirty)
        sort_form.addRow("New files position:", self._new_combo)

        self._updated_combo = QComboBox()
        self._updated_combo.addItems(["no_change", "top", "bottom"])
        self._updated_combo.currentTextChanged.connect(self.mark_dirty)
        sort_form.addRow("Updated files position:", self._updated_combo)

        layout.addWidget(sort_group)

        # Date/Time format group
        dt_group = QGroupBox("Date/Time Format")
        dt_form = QFormLayout(dt_group)

        self._datetime_edit = QLineEdit()
        self._datetime_edit.textChanged.connect(self.mark_dirty)
        dt_form.addRow("Long datetime format:", self._datetime_edit)

        self._sync_dt_edit = QLineEdit()
        self._sync_dt_edit.textChanged.connect(self.mark_dirty)
        dt_form.addRow("Sync dirs format:", self._sync_dt_edit)

        hint = QLabel("Format uses Python strftime patterns: %Y=year, %m=month, %d=day, %H=hour, %M=minute, %S=second")
        hint.setWordWrap(True)
        dt_form.addRow(hint)

        layout.addWidget(dt_group)
        layout.addStretch()

    def load_settings(self) -> None:
        from atbcmder.core.config import Config
        cfg = Config()
        self._case_check.setChecked(cfg.get("view", "sort_case_sensitive", default=False))
        self._natural_check.setChecked(cfg.get("view", "sort_natural", default=False))
        self._special_check.setChecked(cfg.get("view", "sort_special", default=False))
        self._folder_combo.setCurrentText(cfg.get("view", "sort_folder_mode", default="folders_first"))
        self._new_combo.setCurrentText(cfg.get("view", "new_files_position", default="sorted"))
        self._updated_combo.setCurrentText(cfg.get("view", "updated_files_position", default="no_change"))
        self._datetime_edit.setText(cfg.get("view", "datetime_format_long", default="%Y-%m-%d %H:%M:%S"))
        self._sync_dt_edit.setText(cfg.get("view", "datetime_format_sync", default="%Y.%m.%d %H:%M:%S"))
        self.mark_clean()

    def save_settings(self) -> None:
        from atbcmder.core.config import Config
        cfg = Config()
        cfg.set("view", "sort_case_sensitive", self._case_check.isChecked())
        cfg.set("view", "sort_natural", self._natural_check.isChecked())
        cfg.set("view", "sort_special", self._special_check.isChecked())
        cfg.set("view", "sort_folder_mode", self._folder_combo.currentText())
        cfg.set("view", "new_files_position", self._new_combo.currentText())
        cfg.set("view", "updated_files_position", self._updated_combo.currentText())
        cfg.set("view", "datetime_format_long", self._datetime_edit.text())
        cfg.set("view", "datetime_format_sync", self._sync_dt_edit.text())
        cfg.save()
        self.mark_clean()
```

**Step 4: Run test → Pass**

**Step 5: Commit**

```bash
git add src/atbcmder/ui/options/page_fileview.py src/atbcmder/tests/test_options_pages.py
git commit -m "feat: add file view advanced options page (sorting + date format)"
```

---

### Task 10: Wire All Pages into OptionsDialog

**Files:**
- Modify: `src/atbcmder/ui/options/options_dialog.py`

**Step 1: Read the current OptionsDialog**

Read `src/atbcmder/ui/options/options_dialog.py` to understand the current page registration mechanism.

**Step 2: Write the failing test for page count**

Add to `src/atbcmder/tests/test_options_pages.py`:

```python
class TestOptionsDialogIntegration:
    def test_all_pages_registered(self, qtbot):
        from atbcmder.ui.options.options_dialog import OptionsDialog
        dlg = OptionsDialog()
        qtbot.addWidget(dlg)
        page_titles = dlg._get_page_titles()
        assert "Language" in page_titles
        assert "Packer" in page_titles
        assert "Viewer" in page_titles
        assert "Editor" in page_titles
        assert "Directory Hotlist" in page_titles
        assert "Quick Search/Filter" in page_titles
        assert "Plugins" in page_titles
        assert "Folder Tabs" in page_titles
        assert "File Views" in page_titles

    def test_page_switching(self, qtbot):
        from atbcmder.ui.options.options_dialog import OptionsDialog
        dlg = OptionsDialog()
        qtbot.addWidget(dlg)
        dlg._switch_to_page("Language")
        assert dlg._stacked.currentWidget().page_title == "Language"
```

**Step 3: Run test → FAIL**

```bash
PYTHONPATH=. conda run -n ATBCmder python -m pytest src/atbcmder/tests/test_options_pages.py::TestOptionsDialogIntegration -v
```

**Step 4: Update OptionsDialog to register all pages**

Modify `src/atbcmder/ui/options/options_dialog.py` — add imports and register all new pages in the constructor. The key change is adding these imports and registration lines:

```python
from atbcmder.ui.options.page_language import LanguagePage
from atbcmder.ui.options.page_packer import PackerPage
from atbcmder.ui.options.page_viewer import ViewerPage
from atbcmder.ui.options.page_editor import EditorPage
from atbcmder.ui.options.page_hotlist import DirectoryHotlistPage
from atbcmder.ui.options.page_quicksearch import QuickSearchPage
from atbcmder.ui.options.page_plugins import PluginsPage
from atbcmder.ui.options.page_tabs import TabsPage
from atbcmder.ui.options.page_fileview import FileViewPage
```

Then add page registration:
```python
self._add_page(LanguagePage())
self._add_page(FileViewPage())
self._add_page(PackerPage())
self._add_page(ViewerPage())
self._add_page(EditorPage())
self._add_page(DirectoryHotlistPage())
self._add_page(QuickSearchPage())
self._add_page(PluginsPage())
self._add_page(TabsPage())
```

Add the `_get_page_titles` and `_switch_to_page` helper methods if they don't exist.

**Step 5: Run test → Pass**

**Step 6: Run full test suite**

```bash
PYTHONPATH=. conda run -n ATBCmder python -m pytest src/atbcmder/tests/test_options_pages.py -v
```
Expected: All PASS.

**Step 7: Commit**

```bash
git add src/atbcmder/ui/options/options_dialog.py src/atbcmder/tests/test_options_pages.py
git commit -m "feat: wire all 9 options pages into OptionsDialog"
```

---

### Task 11: Final Verification + Cleanup

**Step 1: Run the full test suite**

```bash
PYTHONPATH=. conda run -n ATBCmder python -m pytest src/atbcmder/tests/ -q
```
Expected: All tests pass (except the 1 pre-existing `test_tab_panel_focus_navigation` failure).

**Step 2: Run the app and verify Options dialog**

```bash
conda run -n ATBCmder python -m atbcmder.main
```
Menu → View → Preferences → Verify all 9 new pages appear with working controls.

**Step 3: Final commit**

```bash
git add -A
git commit -m "test: verify all options pages load and save correctly"
```

---

## Summary

| Task | Page | New Config Section | Tests |
|------|------|-------------------|-------|
| 0 | Foundation | `language`, `packer`, `viewer`, `editor`, `hotlist`, `quick_search`, `quick_filter`, `plugins`, `tabs` + extended `tools` + extended `view` | 12 |
| 1 | Language | `language.po_file`, `language.help_lang` | 3 |
| 2 | Packer | `packer.*` (11 keys) | 3 |
| 3 | Viewer | `viewer.*` (15 keys) + `tools.viewer_*` | 3 |
| 4 | Editor | `editor.*` (9 keys) + `tools.editor_*` | 3 |
| 5 | Directory Hotlist | `hotlist.*` (7 keys) | 2 |
| 6 | Quick Search/Filter | `quick_search.*` (5 keys) + `quick_filter.*` (2 keys) | 2 |
| 7 | Plugins | `plugins.*` (9 keys) | 2 |
| 8 | Folder Tabs | `tabs.*` (10 keys) | 3 |
| 9 | File Views | `view.sort_*`, `view.datetime_*` (7 keys) | 3 |
| 10 | Integration | (wire into OptionsDialog) | 2 |

**Total: 11 tasks, ~40 tests, ~60 config keys added**

---

## Notes

- The `BaseOptionsPage` provides `load_settings()`, `save_settings()`, `is_dirty()`, `mark_dirty()`, `mark_clean()`, and `reset_defaults()`.
- All pages follow the same pattern: `_build_ui()` creates widgets, `load_settings()` reads config, `save_settings()` writes config.
- Config is saved via `Config().save()` which writes to the XML file at `~/Library/Application Support/atbcmder/atbcmder.xml` (macOS).
- The `PackerPage._make_browse_edit()` method creates a QLineEdit + browse button combo — reuse this pattern for all path fields.
- Date format uses Python `strftime` patterns (not Pascal `FormatSettings` patterns).
- Plugin list tables are placeholder UI (no drag-drop or actual plugin loading yet) — they will be wired when plugin subsystems are fully implemented.

---

<!-- Source: docs/plans/2026-06-24-refactor-tests-mock-config.md -->

# Refactor Tests to Mock Config.get Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Refactor unit tests to mock `Config.get` and prevent the `MainWindow` and `DirectoryLoader` from loading the user's home folder, thereby avoiding thread hangs.

**Architecture:** Use `unittest.mock.patch` to mock `Config.get` using a custom `mock_get` helper that returns `temp_dir` for paths. In `test_navigation_commands.py`, additionally mock `os.path.expanduser` so that the `"~"` path behaves as `temp_dir`.

**Tech Stack:** Python 3.12, PySide6, pytest-qt, unittest.mock

## Global Constraints
- Do not run commands on `master` branch without user consent.
- Maintain documentation integrity.
- All test modifications must be verified through the pytest runner.

---

### Task 1: Refactor `tests/test_navigation_commands.py`

**Files:**
- Modify: `tests/test_navigation_commands.py`

- [ ] **Step 1: Edit test file to include mock patches**

Update `test_navigation_commands.py` to patch `Config.get` and `os.path.expanduser` so that they return the temporary directory for any path requests.

- [ ] **Step 2: Run tests to verify**

Run: `PYTHONPATH=. /opt/homebrew/anaconda3/envs/ATBCmder/bin/python -m pytest tests/test_navigation_commands.py -v`
Expected: PASS

- [ ] **Step 3: Commit changes**

```bash
git add tests/test_navigation_commands.py
git commit -m "test: mock Config.get and os.path.expanduser in navigation commands test"
```

### Task 2: Refactor `tests/test_sorting_commands.py`

**Files:**
- Modify: `tests/test_sorting_commands.py`

- [ ] **Step 1: Edit test file to mock Config.get**

Apply the `Config.get` mock in `tests/test_sorting_commands.py`.

- [ ] **Step 2: Run tests to verify**

Run: `PYTHONPATH=. /opt/homebrew/anaconda3/envs/ATBCmder/bin/python -m pytest tests/test_sorting_commands.py -v`
Expected: PASS

- [ ] **Step 3: Commit changes**

```bash
git add tests/test_sorting_commands.py
git commit -m "test: mock Config.get in sorting commands test"
```

### Task 3: Refactor `tests/test_selection_commands.py`

**Files:**
- Modify: `tests/test_selection_commands.py`

- [ ] **Step 1: Edit test file to mock Config.get**

Apply the `Config.get` mock in `tests/test_selection_commands.py`.

- [ ] **Step 2: Run tests to verify**

Run: `PYTHONPATH=. /opt/homebrew/anaconda3/envs/ATBCmder/bin/python -m pytest tests/test_selection_commands.py -v`
Expected: PASS

- [ ] **Step 3: Commit changes**

```bash
git add tests/test_selection_commands.py
git commit -m "test: mock Config.get in selection commands test"
```

### Task 4: Refactor `tests/test_tab_commands.py`

**Files:**
- Modify: `tests/test_tab_commands.py`

- [ ] **Step 1: Edit test file to mock Config.get**

Apply the `Config.get` mock in `tests/test_tab_commands.py`.

- [ ] **Step 2: Run tests to verify**

Run: `PYTHONPATH=. /opt/homebrew/anaconda3/envs/ATBCmder/bin/python -m pytest tests/test_tab_commands.py -v`
Expected: PASS

- [ ] **Step 3: Commit changes**

```bash
git add tests/test_tab_commands.py
git commit -m "test: mock Config.get in tab commands test"
```

### Task 5: Refactor `tests/test_clipboard_commands.py`

**Files:**
- Modify: `tests/test_clipboard_commands.py`

- [ ] **Step 1: Edit test file to mock Config.get**

Apply the `Config.get` mock in `tests/test_clipboard_commands.py`.

- [ ] **Step 2: Run tests to verify**

Run: `PYTHONPATH=. /opt/homebrew/anaconda3/envs/ATBCmder/bin/python -m pytest tests/test_clipboard_commands.py -v`
Expected: PASS

- [ ] **Step 3: Commit changes**

```bash
git add tests/test_clipboard_commands.py
git commit -m "test: mock Config.get in clipboard commands test"
```

### Task 6: Refactor `tests/test_panel_commands.py`

**Files:**
- Modify: `tests/test_panel_commands.py`

- [ ] **Step 1: Edit test file to mock Config.get**

Apply the `Config.get` mock in `tests/test_panel_commands.py`.

- [ ] **Step 2: Run tests to verify**

Run: `PYTHONPATH=. /opt/homebrew/anaconda3/envs/ATBCmder/bin/python -m pytest tests/test_panel_commands.py -v`
Expected: PASS

- [ ] **Step 3: Commit changes**

```bash
git add tests/test_panel_commands.py
git commit -m "test: mock Config.get in panel commands test"
```

### Task 7: Comprehensive Verification

- [ ] **Step 1: Run all 13 command tests**

Run:
```bash
PYTHONPATH=. /opt/homebrew/anaconda3/envs/ATBCmder/bin/python -m pytest \
  tests/test_navigation_commands.py \
  tests/test_sorting_commands.py \
  tests/test_selection_commands.py \
  tests/test_tab_commands.py \
  tests/test_clipboard_commands.py \
  tests/test_view_commands.py \
  tests/test_panel_commands.py \
  tests/test_system_commands.py \
  tests/test_file_ops_extensions.py \
  tests/test_cmdline_commands.py \
  tests/test_history_commands.py \
  tests/test_layout_commands.py \
  tests/test_misc_commands.py \
  -v
```
Expected: All 13 tests pass without timing out or hanging.


---

