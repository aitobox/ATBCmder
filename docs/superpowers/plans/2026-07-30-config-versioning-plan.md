# Config Versioning Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a version tag (`app_version`) to the root of all ATBCmder XML configuration files and build a pipeline to automatically migrate configs from older versions.

**Architecture:** We will read the `app_version` directly from the XML root node's attributes in `config.py` prior to passing the tree to the recursive `xml_to_dict` parser. If the parsed version is older than the current application version, we will pipe the dictionary through a new `config_migrations.run_migrations` registry before running the usual `_deep_merge` with `_DEFAULTS`.

**Tech Stack:** Python 3.12, xml.etree.ElementTree, Pytest

## Global Constraints

- Must use `PYTHONPATH=src conda run -n ATBCmder python -m pytest` for testing.
- Follow strict typing (`-> None`, etc.).
- Never use bare `except:`.

---

### Task 1: Create config_migrations module and tests

**Files:**
- Create: `src/atbcmder/core/config_migrations.py`
- Create: `tests/test_config_migrations.py`

**Interfaces:**
- Produces: `run_migrations(config_data: dict, loaded_version: str, current_version: str) -> dict`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_config_migrations.py
import pytest
from atbcmder.core.config_migrations import run_migrations, _parse_version, _MIGRATION_REGISTRY

def test_parse_version():
    assert _parse_version("1.0.0") == (1, 0, 0)
    assert _parse_version("1.2") == (1, 2, 0)
    assert _parse_version("invalid") == (0, 0, 0)

def test_run_migrations(monkeypatch):
    # Mock registry
    def migrate_1_0_0_to_1_1_0(data):
        data["new_key"] = "added"
        return data

    def migrate_1_1_0_to_1_2_0(data):
        data["new_key_2"] = "added_2"
        return data

    monkeypatch.setattr(
        "atbcmder.core.config_migrations._MIGRATION_REGISTRY",
        {
            (1, 1, 0): migrate_1_0_0_to_1_1_0,
            (1, 2, 0): migrate_1_1_0_to_1_2_0,
        }
    )

    # Test full upgrade
    data = {}
    migrated = run_migrations(data, "1.0.0", "1.2.0")
    assert migrated["new_key"] == "added"
    assert migrated["new_key_2"] == "added_2"

    # Test partial upgrade
    data2 = {}
    migrated2 = run_migrations(data2, "1.1.0", "1.2.0")
    assert "new_key" not in migrated2
    assert migrated2["new_key_2"] == "added_2"

    # Test no upgrade needed
    data3 = {}
    migrated3 = run_migrations(data3, "1.2.0", "1.2.0")
    assert not migrated3
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_config_migrations.py -v`
Expected: FAIL with ModuleNotFoundError or ImportError

- [ ] **Step 3: Write minimal implementation**

```python
# src/atbcmder/core/config_migrations.py
"""
Configuration migration registry and runner.
"""
from typing import Any, Callable

# Registry mapping target_version tuple to migration function
_MIGRATION_REGISTRY: dict[tuple[int, ...], Callable[[dict[str, Any]], dict[str, Any]]] = {
    # e.g. (1, 1, 0): migrate_to_1_1_0
}

def _parse_version(version_str: str) -> tuple[int, ...]:
    try:
        parts = [int(x) for x in version_str.replace("v", "").split(".")]
        while len(parts) < 3:
            parts.append(0)
        return tuple(parts[:3])
    except (ValueError, AttributeError):
        return (0, 0, 0)

def run_migrations(config_data: dict[str, Any], loaded_version: str, current_version: str) -> dict[str, Any]:
    """Run all applicable migrations on config_data from loaded_version to current_version."""
    loaded = _parse_version(loaded_version)
    current = _parse_version(current_version)
    
    if loaded >= current:
        return config_data

    # Sort registry by target version
    sorted_migrations = sorted(_MIGRATION_REGISTRY.items(), key=lambda x: x[0])
    
    # Run migrations that are strictly greater than loaded, up to and including current
    for target_version, migration_func in sorted_migrations:
        if loaded < target_version <= current:
            config_data = migration_func(config_data)

    return config_data
```

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_config_migrations.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add tests/test_config_migrations.py src/atbcmder/core/config_migrations.py
git commit -m "feat: add config migrations runner and registry"
```

---

### Task 2: Update XML config to read and write app_version

**Files:**
- Modify: `src/atbcmder/core/config.py`
- Modify: `tests/test_config.py` (if exists, otherwise create minimal)

**Interfaces:**
- Consumes: `config_migrations.run_migrations` and `version_manager.get_current_version`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_config.py
# (Add this to the end of the file, creating it if necessary)
import pytest
import xml.etree.ElementTree as ET
from pathlib import Path
from atbcmder.core.config import Config

def test_config_versioning_load(tmp_path, monkeypatch):
    # Create an old config XML
    config_file = tmp_path / "atbcmder.xml"
    config_file.write_text('<CONFIG app_version="1.0.0"><Item Key="window"><width Value="100"/></Item></CONFIG>')
    
    monkeypatch.setattr("atbcmder.core.config._CONFIG_FILE", config_file)
    monkeypatch.setattr("atbcmder.core.config._CONFIG_DIR", tmp_path)
    
    # Mock current version to 2.0.0
    import atbcmder.core.version_manager as vm
    monkeypatch.setattr(vm, "get_current_version", lambda: "2.0.0")
    
    # Mock a migration
    import atbcmder.core.config_migrations as migrations
    def dummy_migration(data):
        data["migrated"] = True
        return data
    monkeypatch.setattr(migrations, "_MIGRATION_REGISTRY", {(2, 0, 0): dummy_migration})
    
    config = Config()
    # Ensure instance is recreated for tests
    config._instance = None
    config = Config()
    
    assert config.get("migrated") is True
    # Verify save was triggered, writing the new version
    tree = ET.parse(config_file)
    assert tree.getroot().attrib.get("app_version") == "2.0.0"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_config.py -v -k test_config_versioning_load`
Expected: FAIL (because version logic is not implemented)

- [ ] **Step 3: Write minimal implementation**

Edit `src/atbcmder/core/config.py`:

Modify imports at the top:
```python
from typing import Any
import xml.etree.ElementTree as ET
from xml.dom import minidom
from .version_manager import get_current_version
from .config_migrations import run_migrations, _parse_version
```

Modify `write_xml` signature and implementation:
```python
    @staticmethod
    def write_xml(path: Path, data: dict[str, Any], *, with_meta: bool, app_version: str | None = None) -> None:
        """Serialise *data* to *path* as pretty-printed XML."""
        path.parent.mkdir(parents=True, exist_ok=True)
        root_elem = dict_to_xml(data, "CONFIG")
        if app_version:
            root_elem.set("app_version", app_version)
        xml_str = ET.tostring(root_elem, encoding="utf-8")
        parsed = minidom.parseString(xml_str)
        pretty_xml = parsed.toprettyxml(indent="  ", encoding="utf-8")
        if with_meta:
            from atbcmder import __version__, __app_name__
            meta = (
                f"  <!-- {__app_name__} {__version__} "
                f"exported {datetime.now().isoformat(timespec='seconds')} -->\n"
            ).encode("utf-8")
            first_newline = pretty_xml.index(b"\n") + 1
            pretty_xml = pretty_xml[:first_newline] + meta + pretty_xml[first_newline:]
        with open(path, "wb") as f:
            f.write(pretty_xml)
```

Modify `save` and `export_to`:
```python
    def save(self) -> None:
        """Persist current config to disk in XML format."""
        _CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        self.write_xml(_CONFIG_FILE, self._data, with_meta=False, app_version=get_current_version())

    def export_to(self, path: str | Path) -> None:
        """Export the full configuration to an XML file at *path*.

        A metadata comment recording the app version and export date is
        prepended so the backup is self-identifying. The on-disk config
        file is not touched.
        """
        self.write_xml(Path(path), self._data, with_meta=True, app_version=get_current_version())
```

Modify `_load` and `import_from`:
```python
    def _load(self) -> None:
        """Load config from disk, merging with defaults."""
        self._data = _deep_copy(_DEFAULTS)
        needs_save = False
        if _CONFIG_FILE.exists():
            try:
                tree = ET.parse(_CONFIG_FILE)
                root = tree.getroot()
                loaded_version = root.attrib.get("app_version", "0.0.0")
                current_version = get_current_version()
                
                saved = xml_to_dict(root)
                if isinstance(saved, dict):
                    # Run migrations if older version
                    if _parse_version(loaded_version) < _parse_version(current_version):
                        saved = run_migrations(saved, loaded_version, current_version)
                        needs_save = True

                    coerced = coerce_types(saved, _DEFAULTS)
                    _deep_merge(self._data, coerced)
            except Exception:
                pass

            # Migration: purge legacy hotkeys block from atbcmder.xml
            if "hotkeys" in self._data:
                del self._data["hotkeys"]
                needs_save = True

            # Migration: auto_fit_columns -> auto_fit_mode
            view_data = self._data.get("view", {})
            if "auto_fit_columns" in view_data:
                legacy_val = view_data["auto_fit_columns"]
                if legacy_val is True:
                    view_data["auto_fit_mode"] = "max"
                elif legacy_val is False:
                    view_data["auto_fit_mode"] = "fixed"
                del view_data["auto_fit_columns"]
                needs_save = True
            
            if needs_save:
                self.save()
```

```python
    def import_from(self, path: str | Path) -> None:
        """Replace the current configuration with the contents of *path*.

        The file is parsed, type-coerced against the defaults, and then
        used to replace ``self._data``. The result is immediately
        persisted to the active config file.
        """
        p = Path(path)
        if not p.exists():
            raise FileNotFoundError(f"Config file not found: {p}")
        tree = ET.parse(p)
        root = tree.getroot()
        loaded_version = root.attrib.get("app_version", "0.0.0")
        current_version = get_current_version()
        
        saved = xml_to_dict(root)
        if not isinstance(saved, dict):
            raise ValueError("Config file does not contain a valid config structure")
            
        if _parse_version(loaded_version) < _parse_version(current_version):
            saved = run_migrations(saved, loaded_version, current_version)
            
        coerced = coerce_types(saved, _DEFAULTS)
        self._data = _deep_copy(_DEFAULTS)
        _deep_merge(self._data, coerced)
        self.save()
```

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_config.py -v -k test_config_versioning_load`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add tests/test_config.py src/atbcmder/core/config.py
git commit -m "feat: read and write app_version on XML root node and run migrations"
```
