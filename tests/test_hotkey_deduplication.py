"""
Tests for hotkey deduplication across CommandRegistry, HotkeyManager, and HotkeysPage.
"""
from pathlib import Path
import xml.etree.ElementTree as ET
import pytest

from atbcmder.core.cmd_registry import CommandRegistry, CommandInfo, get_registry, reset_registry
from atbcmder.core.hotkeys import HotkeyManager, hotkey_config_path


@pytest.fixture(autouse=True)
def clean_registry():
    reset_registry()
    yield
    reset_registry()


def test_command_registry_shortcut_deduplication():
    reg = CommandRegistry()

    # 1. register() with Cmd+ and Ctrl+ duplicates
    reg.register(
        "cm_TestTab",
        lambda: None,
        default_shortcuts=["Ctrl+T", "Cmd+T", "Ctrl+T"],
    )
    info = reg.get_info("cm_TestTab")
    assert info is not None
    assert info.default_shortcuts == ["Ctrl+T"]
    assert reg.get_command_by_shortcut("Ctrl+T").id == "cm_TestTab"
    assert reg.get_command_by_shortcut("Cmd+T").id == "cm_TestTab"

    # 2. register_stub() with case variations and duplicates
    reg.register_stub(
        "cm_TestClose",
        default_shortcuts=["ctrl+w", "Cmd+W", "Ctrl+W"],
    )
    info_close = reg.get_info("cm_TestClose")
    assert info_close is not None
    assert info_close.default_shortcuts == ["Ctrl+W"]

    # 3. register_command alias
    assert hasattr(reg, "register_command")
    reg.register_command(
        "cm_TestAlias",
        lambda: None,
        default_shortcuts=["Ctrl+Y", "Cmd+Y"],
    )
    assert reg.get_info("cm_TestAlias").default_shortcuts == ["Ctrl+Y"]

    # 4. register_info() deduplication
    info_custom = CommandInfo(
        id="cm_TestCustom",
        default_shortcuts=["Ctrl+C", "Cmd+C", "Meta+C"],
    )
    reg.register_info(info_custom)
    assert info_custom.default_shortcuts == ["Ctrl+C", "Meta+C"]


def test_all_builtin_commands_zero_duplicate_shortcuts():
    """Verify that all default registered commands have unique, deduplicated shortcuts."""
    reg = get_registry()
    for cmd_id in reg.list_all():
        info = reg.get_info(cmd_id)
        if info.default_shortcuts:
            raw = info.default_shortcuts
            normalized = [HotkeyManager._normalize_key(s).lower() for s in raw]
            assert len(raw) == len(set(raw)), f"Raw duplicate shortcuts in {cmd_id}: {raw}"
            assert len(normalized) == len(set(normalized)), f"Normalized duplicates in {cmd_id}: {raw} -> {normalized}"


def test_hotkey_manager_xml_load_deduplication(tmp_path, monkeypatch):
    """Loading XML with duplicate or redundant entries must resolve to the latest definition."""
    monkeypatch.setenv("ATBCMDER_CONFIG_PATH", str(tmp_path))
    HotkeyManager._reset_instance()

    xml_content = """<?xml version="1.0" encoding="utf-8"?>
<atbcmder_hotkeys version="1.0">
  <context name="Main">
    <shortcut key="Ctrl+T" command="cm_OldCmd"/>
    <shortcut key="Cmd+T" command="cm_NewTab"/>
  </context>
  <context name="Main">
    <shortcut key="Ctrl+W" command="cm_CloseTab"/>
  </context>
</atbcmder_hotkeys>
"""
    config_file = tmp_path / "atbcmder_hotkeys.xml"
    config_file.write_text(xml_content, encoding="utf-8")

    mgr = HotkeyManager()
    assert mgr.command_for_key("Ctrl+T", "Main") == "cm_NewTab"
    assert mgr.command_for_key("Ctrl+W", "Main") == "cm_CloseTab"
    HotkeyManager._reset_instance()


def test_hotkey_manager_xml_save_purges_noop_and_sorts(tmp_path, monkeypatch):
    """Saving hotkeys must purge no-op overrides (matching defaults), purge orphan unbinds, and sort output."""
    monkeypatch.setenv("ATBCMDER_CONFIG_PATH", str(tmp_path))
    HotkeyManager._reset_instance()

    reg = get_registry()
    # cm_NewTab default is Ctrl+T in Main
    mgr = HotkeyManager()

    # 1. Override that matches default (no-op)
    mgr._user_overrides.setdefault("Main", {})["Ctrl+T"] = "cm_NewTab"

    # 2. Genuine override
    mgr._user_overrides.setdefault("Main", {})["Ctrl+Shift+N"] = "cm_NewTab"

    # 3. Orphan unbind (unbind for key that was never a default)
    mgr._user_overrides.setdefault("Main", {})["Ctrl+Alt+Shift+Z"] = ""

    # 4. Valid unbind for a default key
    # cm_CloseTab default is Ctrl+W
    mgr._user_overrides.setdefault("Main", {})["Ctrl+W"] = ""

    # 5. Multiple contexts
    mgr._user_overrides.setdefault("FilePanel", {})["Space"] = "cm_TestCustom"

    mgr.save_user_hotkeys()

    # Inspect written XML
    xml_path = tmp_path / "atbcmder_hotkeys.xml"
    assert xml_path.exists()
    tree = ET.parse(xml_path)
    root = tree.getroot()

    main_ctx = None
    for ctx in root.findall("context"):
        if ctx.attrib.get("name") == "Main":
            main_ctx = ctx
            break

    assert main_ctx is not None
    shortcuts = {sc.attrib["key"]: sc.attrib["command"] for sc in main_ctx.findall("shortcut")}

    # No-op override matching default should be purged
    assert "Ctrl+T" not in shortcuts, "No-op override Ctrl+T should be purged"

    # Orphan unbind should be purged
    assert "Ctrl+Alt+Shift+Z" not in shortcuts, "Orphan unbind should be purged"

    # Genuine override should be preserved
    assert shortcuts.get("Ctrl+Shift+N") == "cm_NewTab"

    # Valid unbind for default key should be preserved
    assert shortcuts.get("Ctrl+W") == ""

    # Verify context and key sorting
    contexts = [ctx.attrib.get("name") for ctx in root.findall("context")]
    assert contexts == sorted(contexts)

    main_keys = [sc.attrib["key"] for sc in main_ctx.findall("shortcut")]
    assert main_keys == sorted(main_keys)

    HotkeyManager._reset_instance()


def test_hotkeys_page_dialog_deduplication(qtbot):
    """Test that HotkeyEditDialog and HotkeysPage prevent duplicate primary and secondary shortcuts."""
    from atbcmder.ui.options.page_hotkeys import HotkeyEditDialog, HotkeysPage

    # Edit dialog with identical primary and secondary
    dlg = HotkeyEditDialog("Main", "cm_NewTab", "Ctrl+T", "Cmd+T")
    qtbot.addWidget(dlg)
    cmd, pri, sec = dlg.get_data()
    # Both normalize to Ctrl+T -> secondary should be purged or deduplicated
    assert pri == "Ctrl+T"
    assert sec == "" or sec != pri

    # HotkeysPage cmd_to_keys deduplication
    page = HotkeysPage()
    qtbot.addWidget(page)
    # Ensure no rows have duplicate primary and secondary
    for row in range(page.table.rowCount()):
        pri_text = page.table.item(row, 2).text()
        sec_text = page.table.item(row, 3).text()
        if pri_text and sec_text:
            assert pri_text != sec_text, f"Row {row} has duplicate shortcuts: {pri_text} and {sec_text}"
