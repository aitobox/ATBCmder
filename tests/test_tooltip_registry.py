import pytest
from atbcmder.ui.tooltip_registry import get_tooltip_data, TooltipData, TOOLTIP_DEFINITIONS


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

