# Favorite Tabs Config Separation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Separate favorite tabs configuration from the main `atbcmder.xml` into a dedicated `atbfavtab.xml` with rich default macOS paths.

**Architecture:** We will create a `FavTabConfig` singleton that mimics the current `Config` but exclusively manages the favorite tabs file. We will update `FavoriteTabsManager` to use this new config class, and update `main.py` to handle first-run setup and data migration from the old main configuration file.

**Tech Stack:** Python 3.12+, PySide6, pytest, XML ElementTree.

## Global Constraints

- No new external dependencies.
- Follow existing patterns for `Config` singleton, testing with `pytest`.
- Ensure macOS native path formatting for defaults.
- Type hints strictly enforced.

---

### Task 1: Create `FavTabConfig` and Defaults

**Files:**
- Create: `src/atbcmder/core/fav_tab_config.py`
- Create: `src/atbcmder/resources/default_favtab.xml`
- Create: `tests/test_fav_tab_config.py`

**Interfaces:**
- Produces: `FavTabConfig` class with methods `load()`, `save()`, `get_sets()`, `set_sets()`, `get_last_loaded()`, `set_last_loaded()`.

- [ ] **Step 1: Write the failing test for `FavTabConfig`**

```python
# tests/test_fav_tab_config.py
import pytest
from pathlib import Path
from atbcmder.core.fav_tab_config import FavTabConfig

def test_fav_tab_config_defaults(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("ATBCMDER_CONFIG_PATH", str(tmp_path))
    FavTabConfig._instance = None  # Reset singleton
    cfg = FavTabConfig()
    assert cfg.get_sets() == []
    assert cfg.get_last_loaded() == ""
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src pytest tests/test_fav_tab_config.py -v`
Expected: FAIL with ModuleNotFoundError.

- [ ] **Step 3: Create `default_favtab.xml`**

```xml
<!-- src/atbcmder/resources/default_favtab.xml -->
<?xml version="1.0" encoding="utf-8"?>
<CONFIG>
  <last_loaded Value="macOS 常用目录"/>
  <sets>
    <Item>
      <name Value="macOS 常用目录"/>
      <left_tabs>
        <Item>
          <path Value="~/Desktop"/>
          <lock_mode Value="normal"/>
        </Item>
        <Item>
          <path Value="~/Downloads"/>
          <lock_mode Value="normal"/>
        </Item>
        <Item>
          <path Value="~/Documents"/>
          <lock_mode Value="normal"/>
        </Item>
        <Item>
          <path Value="~/Pictures"/>
          <lock_mode Value="normal"/>
        </Item>
        <Item>
          <path Value="~/Movies"/>
          <lock_mode Value="normal"/>
        </Item>
      </left_tabs>
      <right_tabs>
        <Item>
          <path Value="/Applications"/>
          <lock_mode Value="normal"/>
        </Item>
        <Item>
          <path Value="~/Music"/>
          <lock_mode Value="normal"/>
        </Item>
        <Item>
          <path Value="~/Library/CloudStorage"/>
          <lock_mode Value="normal"/>
        </Item>
        <Item>
          <path Value="/Volumes"/>
          <lock_mode Value="normal"/>
        </Item>
        <Item>
          <path Value="~"/>
          <lock_mode Value="normal"/>
        </Item>
      </right_tabs>
    </Item>
  </sets>
</CONFIG>
```

- [ ] **Step 4: Implement `FavTabConfig`**

```python
# src/atbcmder/core/fav_tab_config.py
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any
from .config import config_directory, xml_to_dict, dict_to_xml, coerce_types, _deep_copy

class FavTabConfig:
    _instance: "FavTabConfig | None" = None

    def __new__(cls) -> "FavTabConfig":
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._data = {}
            cls._instance._load()
        return cls._instance

    def _get_file_path(self) -> Path:
        return config_directory() / "atbfavtab.xml"

    def _load(self) -> None:
        self._data = {"last_loaded": "", "sets": []}
        path = self._get_file_path()
        if path.exists():
            try:
                tree = ET.parse(path)
                saved = xml_to_dict(tree.getroot())
                if isinstance(saved, dict):
                    coerced = coerce_types(saved, self._data)
                    self._data.update(coerced)
            except Exception:
                pass
            
            # JSON migration logic moved from config.py
            tabs_dir = config_directory() / "tabs"
            if tabs_dir.exists():
                existing_sets = {s.get("name") for s in self._data.get("sets", [])}
                migrated = False
                for json_file in tabs_dir.glob("*.json"):
                    if json_file.stem not in existing_sets:
                        try:
                            import json
                            with open(json_file, "r", encoding="utf-8") as f:
                                data = json.load(f)
                            if "tabs" in data:
                                new_set = {
                                    "name": json_file.stem,
                                    "left_tabs": data["tabs"],
                                    "right_tabs": []
                                }
                                self._data["sets"].append(new_set)
                                migrated = True
                        except Exception:
                            pass
                if migrated:
                    self.save()

    def load(self) -> None:
        self._load()

    def save(self) -> None:
        path = self._get_file_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        # We reuse dict_to_xml from config.py
        from .config import Config
        Config._write_xml(path, self._data, with_meta=False)

    def get_sets(self) -> list[dict]:
        return self._data.get("sets", [])

    def set_sets(self, data: list[dict]) -> None:
        self._data["sets"] = data

    def get_last_loaded(self) -> str:
        return self._data.get("last_loaded", "")

    def set_last_loaded(self, name: str) -> None:
        self._data["last_loaded"] = name
```

- [ ] **Step 5: Run tests to verify it passes**

Run: `PYTHONPATH=src pytest tests/test_fav_tab_config.py -v`
Expected: PASS

- [ ] **Step 6: Commit**

```bash
git add src/atbcmder/resources/default_favtab.xml src/atbcmder/core/fav_tab_config.py tests/test_fav_tab_config.py
git commit -m "feat: Add FavTabConfig for favorite tabs config separation"
```

---

### Task 2: Refactor consumers to use `FavTabConfig`

**Files:**
- Modify: `src/atbcmder/core/favorite_tabs.py`
- Modify: `src/atbcmder/ui/main_window.py`
- Modify: `tests/test_favorite_tabs.py`

**Interfaces:**
- Consumes: `FavTabConfig`

- [ ] **Step 1: Write failing tests**

Update `tests/test_favorite_tabs.py` to mock `FavTabConfig` instead of `Config`.

```python
# Apply this logic manually to tests/test_favorite_tabs.py
# Use sed or python to replace `Config` setup with `FavTabConfig` setup.
# e.g. instead of cfg.set("favorite_tabs", "sets", data), use fav_cfg.set_sets(data)
```
*(Agent to adapt tests/test_favorite_tabs.py manually replacing Config with FavTabConfig usage during execution)*

- [ ] **Step 2: Update `favorite_tabs.py`**

Modify `src/atbcmder/core/favorite_tabs.py`
Replace `from atbcmder.core.config import Config` with `from atbcmder.core.fav_tab_config import FavTabConfig`.
Replace `self._cfg = Config()` with `self._fav_cfg = FavTabConfig()`.
In `list_sets`, replace `sets_data = self._cfg.get("favorite_tabs", "sets", default=[])` with `sets_data = self._fav_cfg.get_sets()`.
In `_save_sets`, replace `self._cfg.set("favorite_tabs", "sets", data); self._cfg.save()` with `self._fav_cfg.set_sets(data); self._fav_cfg.save()`.

- [ ] **Step 3: Update `main_window.py`**

Modify `src/atbcmder/ui/main_window.py`. Search for `self._cfg.get("favorite_tabs", "last_loaded")` and `self._cfg.set("favorite_tabs", "last_loaded")`.
Import `FavTabConfig`. Replace all those config accesses with `FavTabConfig().get_last_loaded()` and `FavTabConfig().set_last_loaded(...)`. Make sure to call `.save()` on `FavTabConfig` after setting.

- [ ] **Step 4: Run tests to verify they pass**

Run: `PYTHONPATH=src pytest tests/test_favorite_tabs.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/core/favorite_tabs.py src/atbcmder/ui/main_window.py tests/test_favorite_tabs.py
git commit -m "refactor: Migrate FavoriteTabsManager and MainWindow to FavTabConfig"
```

---

### Task 3: Initialization, Migration, and Cleanup

**Files:**
- Modify: `src/atbcmder/main.py`
- Modify: `src/atbcmder/core/config.py`
- Modify: `src/atbcmder/resources/default_config.xml`

- [ ] **Step 1: Write `main.py` initialization and migration**

In `src/atbcmder/main.py`, add `_initialize_favtab_config()` after `_initialize_configuration()`:

```python
def _initialize_favtab_config() -> None:
    from .core.config import config_directory, Config
    from .core.fav_tab_config import FavTabConfig
    import importlib.resources
    import shutil

    favtab_file = config_directory() / "atbfavtab.xml"
    if not favtab_file.exists():
        cfg = Config()
        old_sets = cfg.get("favorite_tabs", "sets", default=[])
        old_last = cfg.get("favorite_tabs", "last_loaded", default="")

        if old_sets:
            # Migration
            fav_cfg = FavTabConfig()
            fav_cfg.set_sets(old_sets)
            fav_cfg.set_last_loaded(old_last)
            fav_cfg.save()
            # Clear old data
            cfg.set("favorite_tabs", "sets", [])
            cfg.set("favorite_tabs", "last_loaded", "")
            cfg.save()
        else:
            # New install
            try:
                ref = importlib.resources.files("atbcmder.resources").joinpath("default_favtab.xml")
                with importlib.resources.as_file(ref) as path:
                    if path.exists():
                        shutil.copy2(path, favtab_file)
            except Exception as e:
                print(f"Failed to copy default favtab config: {e}")
```

Call `_initialize_favtab_config()` in `main()` immediately after `cfg = _initialize_configuration()`.

- [ ] **Step 2: Clean up `config.py`**

In `src/atbcmder/core/config.py`:
- Remove `"favorite_tabs": {"last_loaded": "", "sets": []},` from `_DEFAULTS`.
- Remove the block in `_load` that performs JSON to XML migration (lines ~530-554), as it's now in `FavTabConfig`.

- [ ] **Step 3: Clean up `default_config.xml`**

In `src/atbcmder/resources/default_config.xml`, remove the entire `<Item Key="favorite_tabs">...</Item>` block.

- [ ] **Step 4: Run tests**

Run all tests: `PYTHONPATH=src pytest tests/ -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/main.py src/atbcmder/core/config.py src/atbcmder/resources/default_config.xml
git commit -m "feat: Add auto-migration and cleanup favorite tabs from main config"
```
