import pytest
from atbcmder.ui.tooltip_registry import get_tooltip_data, TooltipData, TOOLTIP_DEFINITIONS
from tests._platform import macos_only


def test_registry_contains_fkeys():
    for fkey in ["fkey_F3", "fkey_F4", "fkey_F5", "fkey_F6", "fkey_F7", "fkey_F8", "fkey_F9", "fkey_F10"]:
        data = get_tooltip_data(fkey)
        assert data is not None, f"Missing definition for {fkey}"
        assert isinstance(data, TooltipData)
        assert len(data.title) > 0
        assert len(data.description) > 0
        assert data.doc_url.startswith("https://cmder.aitobox.com")


def test_registry_contains_toolbar_commands():
    core_cmds = [
        "cm_ChangeDirToParent",
        "cm_ChangeDirToHome",
        "cm_ChangeDirToRoot",
        "cm_BriefView",
        "cm_ColumnsView",
        "cm_ThumbnailsView",
        "cm_Search",
        "cm_MultiRename",
        "cm_PackFiles",
        "cm_ExtractFiles",
        "cm_CompareDirs",
        "cm_Options",
    ]
    for cmd in core_cmds:
        data = get_tooltip_data(cmd)
        assert data is not None, f"Missing definition for {cmd}"
        assert len(data.title) > 0
        assert len(data.description) > 0
        assert data.doc_url.startswith("https://cmder.aitobox.com")


def test_registry_contains_middle_and_breadcrumbs():
    for key in ["mid_equal", "mid_swap", "breadcrumb_seg", "drive_button"]:
        data = get_tooltip_data(key)
        assert data is not None, f"Missing definition for {key}"
        assert len(data.title) > 0
        assert len(data.description) > 0


def test_registry_contains_dialog_controls() -> None:
    dialog_keys = [
        "dlg_search_start",
        "dlg_search_deep",
        "dlg_search_feed",
        "dlg_mrename_start",
        "dlg_archive_start",
        "dlg_sync_compare",
        "dlg_sync_sync",
    ]
    for key in dialog_keys:
        data = get_tooltip_data(key)
        assert data is not None, f"Missing definition for {key}"
        assert len(data.title) > 0
        assert len(data.description) > 0
        assert data.doc_url.startswith("https://cmder.aitobox.com")


def test_get_tooltip_data_missing_key() -> None:
    assert get_tooltip_data("non_existent_key") is None


def test_tooltip_definitions_dict() -> None:
    assert isinstance(TOOLTIP_DEFINITIONS, dict)
    assert len(TOOLTIP_DEFINITIONS) > 0


@macos_only("shortcut glyphs such as ⌘ and ⇧")
def test_registry_contains_new_core_commands():
    new_cmds = [
        ("cm_Exchange", "Exchange Panels", "⌘U"),
        ("cm_Refresh", "Refresh Panel", "F9"),
        ("cm_FlatView", "Flat View", "⌘B"),
        ("cm_SyncDirs", "Synchronize Directories", "⇧F12"),
        ("cm_TargetEqualSource", "Target Equal Source", "⌘←"),
        ("cm_RunTerm", "Open Terminal", "⌘J"),
        ("cm_Copy", "Copy Files", "F5"),
        ("cm_Move", "Move Files", "F6"),
        ("cm_Delete", "Delete Files", "F8"),
        ("cm_Rename", "Rename File", "⇧F6"),
        ("cm_MkDir", "Create Directory", "F7"),
        ("cm_View", "View File", "F3"),
        ("cm_Edit", "Edit File", "F4"),
        ("cm_FileProperties", "File Properties", "⌥↩"),
        ("cm_BriefView", "Brief View", "⌘F1"),
        ("cm_ColumnsView", "Detailed Columns", "⌘F2"),
        ("cm_ThumbnailsView", "Thumbnails View", "⌘⇧F1"),
        ("cm_ChangeDirToHome", "Home Directory", "⌘⇧Home"),
    ]
    for cmd, expected_title, expected_sc in new_cmds:
        data = get_tooltip_data(cmd)
        assert data is not None, f"Missing definition for {cmd}"
        assert data.title == expected_title, f"Unexpected title for {cmd}: {data.title}"
        assert data.shortcut == expected_sc, f"Unexpected shortcut for {cmd}: {data.shortcut}"
        assert len(data.description) > 0
        assert data.doc_url.startswith("https://cmder.aitobox.com")


def test_tooltip_aliases():
    assert get_tooltip_data("cm_FileSearch") == get_tooltip_data("cm_Search")
    assert get_tooltip_data("cm_SetFileProperties") == get_tooltip_data("cm_FileProperties")
    assert get_tooltip_data("cm_RenameOnly") == get_tooltip_data("cm_Rename")


@macos_only("shortcut glyphs such as ⌘ and ⇧")
def test_tooltip_dynamic_fallback():
    from atbcmder.core.cmd_registry import get_registry
    from atbcmder.core.hotkeys import HotkeyManager

    reg = get_registry()
    test_cmd_id = "cm_TestDynamicUnregisteredCmd"
    reg.register_stub(
        test_cmd_id,
        description="Custom Test Command Description",
        category="Test",
        default_shortcuts=["Ctrl+Alt+K"],
        hotkey_context="Main",
    )
    try:
        HotkeyManager._reset_instance()
        data = get_tooltip_data(test_cmd_id)
        assert data is not None, "Dynamic fallback should generate TooltipData"
        assert data.title == "Custom Test Command Description"
        assert data.description == "Custom Test Command Description"
        assert data.shortcut == "⌥⌘K"
    finally:
        reg._commands.pop(test_cmd_id, None)
        reg._shortcut_map.pop("ctrl+alt+k", None)
        HotkeyManager._reset_instance()


@macos_only("shortcut glyphs such as ⌘ and ⇧")
def test_format_badge_shortcut():
    from atbcmder.ui.tooltip_registry import format_badge_shortcut

    assert format_badge_shortcut("") == ""
    assert format_badge_shortcut("⌘U / Ctrl+U") == "⌘U"
    assert format_badge_shortcut("F5") == "F5"
    assert format_badge_shortcut("Ctrl+U") == "⌘U"
    assert format_badge_shortcut("Alt+Enter") == "⌥↩"


