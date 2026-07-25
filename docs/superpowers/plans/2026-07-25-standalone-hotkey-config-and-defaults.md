# Standalone Hotkey Configuration & Default Keybindings Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Decouple hotkey configuration from `atbcmder.xml` into a standalone `atbcmder_hotkeys.xml` file for user overrides, and complement all default hotkeys aligned with the original Pascal Double Commander codebase.

**Architecture:** `CommandRegistry` registers commands along with default shortcuts and hotkey contexts. `HotkeyManager` in `src/atbcmder/core/hotkeys.py` loads these built-in defaults into memory, and overlays user overrides from `atbcmder_hotkeys.xml` located in the user config directory (`resolve_config_directory() / "atbcmder_hotkeys.xml"`). `atbcmder.xml` no longer stores hotkeys.

**Tech Stack:** Python 3.12+, PySide6, `xml.etree.ElementTree`, pytest.

## Global Constraints
- Target python environment: `conda env ATBCmder` (`PYTHONPATH=src pytest ...`).
- All code must include explicit type hints (`-> None`, etc.).
- `atbcmder_hotkeys.xml` is saved in `resolve_config_directory()`.
- Built-in default hotkeys must match `.doublecmd/src/uglobs.pas`.

---

### Task 1: Complement Default Shortcuts in Command Registry

**Files:**
- Modify: `src/atbcmder/core/cmd_registry.py`
- Modify: `src/atbcmder/core/commands/file_commands.py`
- Modify: `src/atbcmder/core/commands/view_commands.py`
- Modify: `src/atbcmder/core/commands/mark_commands.py`
- Modify: `src/atbcmder/core/commands/panel_commands.py`
- Test: `tests/test_cmd_registry.py`

**Interfaces:**
- Consumes: Existing `CommandRegistry.register_stub()` and `CommandInfo`.
- Produces: Updated command metadata with verified `default_shortcuts` and `hotkey_context`.

- [ ] **Step 1: Write failing test for missing default shortcuts**

```python
# Add to tests/test_cmd_registry.py
def test_complemented_default_shortcuts():
    from atbcmder.core.cmd_registry import get_registry
    reg = get_registry()
    
    # Check cm_RenameOnly
    info = reg.get_info("cm_RenameOnly")
    assert info is not None
    assert "F2" in info.default_shortcuts
    assert "Shift+F6" in info.default_shortcuts

    # Check cm_ShowCmdLineHistory
    info = reg.get_info("cm_ShowCmdLineHistory")
    assert info is not None
    assert "Alt+F8" in info.default_shortcuts or "Ctrl+Down" in info.default_shortcuts

    # Check cm_BriefView
    info = reg.get_info("cm_BriefView")
    assert info is not None
    assert "Ctrl+F1" in info.default_shortcuts
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_cmd_registry.py -k test_complemented_default_shortcuts -v`
Expected: FAIL (shortcuts missing or incomplete).

- [ ] **Step 3: Complement default shortcuts in command registration modules**

Update `file_commands.py`, `view_commands.py`, `mark_commands.py`, `panel_commands.py`, and `cmd_registry.py` to register all original Pascal defaults:
- `cm_RenameOnly`: `["F2", "Shift+F6"]`
- `cm_ShowCmdLineHistory`: `["Alt+F8", "Ctrl+Down"]`
- `cm_BriefView`: `["Ctrl+F1"]`
- `cm_ColumnsView`: `["Ctrl+F2"]`
- `cm_ThumbnailsView`: `["Ctrl+Shift+F1"]`
- `cm_FlatView`: `["Ctrl+B"]`
- `cm_FlatViewSel`: `["Ctrl+Shift+B"]`
- `cm_ShowSysFiles`: `["Ctrl+."]`
- `cm_CopyFullNamesToClip`: `["Ctrl+Shift+C"]`
- `cm_CopyNamesToClip`: `["Ctrl+Shift+X"]`
- `cm_CountDirContent`: `["Alt+Shift+Enter"]`
- `cm_ShowTabsList`: `["Ctrl+Shift+A"]`

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_cmd_registry.py -k test_complemented_default_shortcuts -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/core/cmd_registry.py src/atbcmder/core/commands/ tests/test_cmd_registry.py
git commit -m "feat: complement default command shortcuts aligned with Pascal source"
```

---

### Task 2: Implement Standalone `atbcmder_hotkeys.xml` Loading/Saving in HotkeyManager

**Files:**
- Modify: `src/atbcmder/core/hotkeys.py`
- Modify: `src/atbcmder/core/config.py`
- Delete: `src/atbcmder/core/hotkey_manager.py`
- Test: `tests/test_hotkeys.py`

**Interfaces:**
- Consumes: `resolve_config_directory()` from `atbcmder.core.config`.
- Produces: `HotkeyManager.save_user_hotkeys()`, `HotkeyManager.load_user_hotkeys()`, `HotkeyManager.hotkey_config_path()`.

- [ ] **Step 1: Write failing test for standalone hotkeys XML load/save**

```python
# Create/update tests/test_hotkeys.py
import pytest
from pathlib import Path
from atbcmder.core.hotkeys import HotkeyManager
from atbcmder.core.config import resolve_config_directory

def test_standalone_hotkeys_xml(tmp_path, monkeypatch):
    monkeypatch.setenv("ATBCMDER_CONFIG_PATH", str(tmp_path))
    HotkeyManager._reset_instance()
    mgr = HotkeyManager()

    hotkey_file = tmp_path / "atbcmder_hotkeys.xml"
    assert not hotkey_file.exists()

    # Bind custom shortcut
    mgr.bind("Main", "Ctrl+Alt+K", "cm_NewTab")
    mgr.save_user_hotkeys()

    assert hotkey_file.exists()

    # Reset and reload
    HotkeyManager._reset_instance()
    new_mgr = HotkeyManager()
    assert new_mgr.command_for_key("Ctrl+Alt+K", "Main") == "cm_NewTab"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_hotkeys.py -k test_standalone_hotkeys_xml -v`
Expected: FAIL (methods `save_user_hotkeys` / file `atbcmder_hotkeys.xml` not implemented).

- [ ] **Step 3: Refactor `HotkeyManager` in `src/atbcmder/core/hotkeys.py`**

1. Define `hotkey_config_path()`:
```python
def hotkey_config_path() -> Path:
    return resolve_config_directory() / "atbcmder_hotkeys.xml"
```

2. Implement `load_user_hotkeys()` using `xml.etree.ElementTree`:
```python
def load_user_hotkeys(self) -> None:
    path = hotkey_config_path()
    if not path.exists():
        return
    try:
        tree = ET.parse(path)
        root = tree.getroot()
        for ctx_node in root.findall("context"):
            ctx_name = ctx_node.attrib.get("name", "Main")
            if ctx_name not in self._bindings:
                self._bindings[ctx_name] = {}
            for sc_node in ctx_node.findall("shortcut"):
                key = self._normalize_key(sc_node.attrib.get("key", ""))
                cmd = sc_node.attrib.get("command", "")
                if not key:
                    continue
                if cmd == "":
                    self._bindings[ctx_name].pop(key, None)
                    self._user_overrides.setdefault(ctx_name, {})[key] = ""
                else:
                    self._bindings[ctx_name][key] = cmd
                    self._user_overrides.setdefault(ctx_name, {})[key] = cmd
    except Exception as e:
        print(f"Error loading {path}: {e}")
```

3. Implement `save_user_hotkeys()`:
```python
def save_user_hotkeys(self) -> None:
    path = hotkey_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    root = ET.Element("atbcmder_hotkeys", version="1.0")
    for ctx, bindings in self._user_overrides.items():
        ctx_elem = ET.SubElement(root, "context", name=ctx)
        for key, cmd in bindings.items():
            ET.SubElement(ctx_elem, "shortcut", key=key, command=cmd)
    
    xml_str = minidom.parseString(ET.tostring(root)).toprettyxml(indent="  ")
    path.write_text(xml_str, encoding="utf-8")
```

4. Remove `hotkeys` key from default dict in `src/atbcmder/core/config.py` and delete `src/atbcmder/core/hotkey_manager.py`.

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_hotkeys.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git rm src/atbcmder/core/hotkey_manager.py
git add src/atbcmder/core/hotkeys.py src/atbcmder/core/config.py tests/test_hotkeys.py
git commit -m "feat: decouple hotkey configuration into standalone atbcmder_hotkeys.xml"
```

---

### Task 3: Update Options UI Hotkeys Page to Save to `atbcmder_hotkeys.xml`

**Files:**
- Modify: `src/atbcmder/ui/options/page_hotkeys.py`
- Test: `tests/test_options_dialog.py` (if applicable)

**Interfaces:**
- Consumes: `HotkeyManager.save_user_hotkeys()`, `HotkeyManager.bind()`, `HotkeyManager.unbind()`.

- [ ] **Step 1: Update `page_hotkeys.py` apply logic**

Modify `save_settings()` / `apply()` in `src/atbcmder/ui/options/page_hotkeys.py` so that saving hotkey changes calls `HotkeyManager().save_user_hotkeys()` instead of directly writing to `Config()._data["hotkeys"]`.

- [ ] **Step 2: Test HotkeysPage UI options saving**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/`
Expected: ALL test files pass.

- [ ] **Step 3: Commit**

```bash
git add src/atbcmder/ui/options/page_hotkeys.py
git commit -m "refactor: update Hotkeys options page to save via HotkeyManager"
```

---

### Task 4: Full Verification and Cleanup

**Files:**
- Modify: `tests/test_hotkeys.py`

- [ ] **Step 1: Run complete test suite**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/`
Expected: All tests pass.

- [ ] **Step 2: Commit any final test adjustments**

```bash
git add tests/
git commit -m "test: add comprehensive test suite for standalone hotkey configuration"
```
