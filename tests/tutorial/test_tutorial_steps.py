"""Tests for tutorial steps and chapters data models."""

import pytest
from atbcmder.ui.tutorial import (
    Chapter,
    TutorialStep,
    get_chapters,
    get_tutorial_steps,
)
from tests._platform import pretend_platform


def test_tutorial_steps_and_chapters():
    chapters = get_chapters()
    assert len(chapters) >= 7

    steps = get_tutorial_steps()
    assert len(steps) >= 15

    step_ids = [s.id for s in steps]
    assert len(step_ids) == len(set(step_ids)), "Step IDs must be unique"

    chapter_ids = {c.id for c in chapters}
    assert len(chapter_ids) == len(chapters), "Chapter IDs must be unique"

    for s in steps:
        assert s.mode in ("observe", "interactive")
        assert s.title
        assert s.description
        assert s.target_name
        assert s.placement in ("top", "bottom", "left", "right", "center", "auto")
        assert s.chapter in chapter_ids, f"Step {s.id} references unknown chapter {s.chapter}"


def test_mode_b_safety():
    # Destructive ops must NOT be interactive
    steps = get_tutorial_steps()
    destructive_targets = ["fkey_F5", "fkey_F6", "fkey_F7", "fkey_F8"]
    for s in steps:
        if any(d in s.target_name for d in destructive_targets):
            assert s.mode == "observe", f"Step {s.id} with target {s.target_name} must be observe mode"


def test_tutorial_step_dataclass_defaults():
    step = TutorialStep(
        id="sample_step",
        chapter="ch1",
        title="Title",
        description="Description",
        target_name="left_panel",
        mode="observe",
    )
    assert step.shortcut_hint is None
    assert step.expected_command is None
    assert step.placement == "auto"


def test_tutorial_step_validation():
    with pytest.raises(ValueError, match="Invalid mode"):
        TutorialStep(
            id="bad_mode",
            chapter="ch1",
            title="Title",
            description="Desc",
            target_name="target",
            mode="invalid_mode",
        )

    with pytest.raises(ValueError, match="Invalid placement"):
        TutorialStep(
            id="bad_placement",
            chapter="ch1",
            title="Title",
            description="Desc",
            target_name="target",
            mode="observe",
            placement="invalid_placement",
        )


def test_macos_and_crossplatform_shortcut_hints():
    """Verify that macOS shortcuts use native symbols and only show the primary shortcut."""
    from unittest.mock import patch

    with patch("sys.platform", "darwin"):
        mac_steps = {s.id: s for s in get_tutorial_steps()}

        # Verify key steps on macOS
        assert mac_steps["view_thumbnails"].shortcut_hint == "⌘⇧F1"
        assert mac_steps["view_flat"].shortcut_hint == "⌘B"
        assert mac_steps["view_columns"].shortcut_hint == "⌘F2"
        assert mac_steps["view_tree"].shortcut_hint == "⌘⇧F8"
        assert mac_steps["tab_switch"].shortcut_hint == "⌃Tab"
        assert mac_steps["tab_new"].shortcut_hint == "⌘T"
        assert mac_steps["tab_close"].shortcut_hint == "⌘W"
        assert mac_steps["tab_lock"].shortcut_hint == "⌘K"
        assert mac_steps["nav_hotlist"].shortcut_hint == "⌘D"
        assert mac_steps["tab_favorite"].shortcut_hint == "⌘⇧D"
        assert mac_steps["nav_parent"].shortcut_hint == "⌘↑"
        assert mac_steps["nav_edit_path"].shortcut_hint == "⌘⇧G"
        assert mac_steps["nav_drive"].shortcut_hint == "⌥F1"
        assert mac_steps["nav_history_prev"].shortcut_hint == "⌘["
        assert mac_steps["nav_history_list"].shortcut_hint == "⌥↓"
        assert mac_steps["nav_quick_search"].shortcut_hint == "⌘S"
        assert mac_steps["file_ops_delete"].shortcut_hint == "F8"
        assert mac_steps["system_status"].shortcut_hint == "⌘⇧M"

        # Verify that ALL shortcuts on macOS are single primary shortcuts (no '/' or dual shortcuts)
        for s in mac_steps.values():
            if s.shortcut_hint:
                assert "/" not in s.shortcut_hint, f"Step {s.id} should only show single primary shortcut, got {s.shortcut_hint}"
                # Must not contain untranslated Windows modifier on macOS
                assert "Ctrl+" not in s.shortcut_hint, f"Step {s.id} contains 'Ctrl+' on macOS: {s.shortcut_hint}"

    with patch("sys.platform", "linux"):
        linux_steps = {s.id: s for s in get_tutorial_steps()}
        assert linux_steps["view_thumbnails"].shortcut_hint == "Ctrl+Shift+F1"
        assert linux_steps["view_flat"].shortcut_hint == "Ctrl+B"
        assert linux_steps["view_columns"].shortcut_hint == "Ctrl+F2"
        assert linux_steps["view_tree"].shortcut_hint == "Ctrl+Shift+F8"
        assert linux_steps["tab_switch"].shortcut_hint == "Ctrl+Tab"
        assert linux_steps["tab_lock"].shortcut_hint == "Ctrl+K"
        assert linux_steps["nav_hotlist"].shortcut_hint == "Ctrl+D"
        assert linux_steps["tab_favorite"].shortcut_hint == "Ctrl+Shift+D"
        assert linux_steps["nav_parent"].shortcut_hint == "Backspace"
        assert linux_steps["nav_edit_path"].shortcut_hint == "Ctrl+Shift+G"
        assert linux_steps["nav_quick_search"].shortcut_hint == "Ctrl+S"
        assert linux_steps["system_status"].shortcut_hint == "Ctrl+Shift+M"


def test_nav_hotlist_step_position_before_favorite_tabs():
    """Verify that nav_hotlist is positioned directly after tab_lock and before tab_favorite."""
    steps = get_tutorial_steps()
    step_ids = [s.id for s in steps]
    lock_idx = step_ids.index("tab_lock")
    hotlist_idx = step_ids.index("nav_hotlist")
    favorite_idx = step_ids.index("tab_favorite")

    assert lock_idx == 9
    assert hotlist_idx == 10, f"nav_hotlist should be 11th item (index 10), got {hotlist_idx}"
    assert favorite_idx == 11, f"tab_favorite should be 12th item (index 11), got {favorite_idx}"
    assert hotlist_idx + 1 == favorite_idx, "nav_hotlist must precede tab_favorite immediately"
    assert steps[hotlist_idx].expected_command == "cm_DirHotList"
    assert steps[hotlist_idx].target_name == "active_panel.btn_hotlist"


def test_nav_edit_path_step_properties():
    """Verify that nav_edit_path follows nav_parent in ch_navigation."""
    steps = get_tutorial_steps()
    step_ids = [s.id for s in steps]
    parent_idx = step_ids.index("nav_parent")
    edit_idx = step_ids.index("nav_edit_path")

    assert edit_idx == parent_idx + 1, "nav_edit_path must directly follow nav_parent"
    step = steps[edit_idx]
    assert step.chapter == "ch_navigation"
    assert step.mode == "interactive"
    assert step.expected_command == "cm_EditPath"
    assert step.target_name == "active_panel.btn_edit_path"
    assert step.placement == "bottom"


def test_nav_quick_search_step_properties():
    """Verify that nav_quick_search is inserted in ch_navigation immediately after nav_history_list."""
    steps = get_tutorial_steps()
    step_ids = [s.id for s in steps]
    history_idx = step_ids.index("nav_history_list")
    quick_idx = step_ids.index("nav_quick_search")

    assert quick_idx == history_idx + 1, "nav_quick_search must directly follow nav_history_list"
    step = steps[quick_idx]
    assert step.chapter == "ch_navigation"
    assert step.mode == "interactive"
    assert step.expected_command == "cm_QuickSearch"
    assert step.target_name == "active_panel"


def test_system_tools_chapter_and_steps(monkeypatch: pytest.MonkeyPatch):
    """Verify that Chapter 7 (System Tools & Maintenance) and its 4 steps are correctly configured."""
    pretend_platform(monkeypatch, "darwin")  # Clean System and Uninstall App are macOS-only
    chapters = get_chapters()
    ch_ids = [c.id for c in chapters]
    assert "ch_system_tools" in ch_ids
    assert ch_ids.index("ch_system_tools") == 6  # 7th chapter (0-indexed 6)

    steps = get_tutorial_steps()
    step_dict = {s.id: s for s in steps}

    for sid in ("system_status", "disk_analyzer", "recent_changes", "system_cleaner", "app_uninstaller"):
        assert sid in step_dict, f"Missing system tool step: {sid}"
        step = step_dict[sid]
        assert step.chapter == "ch_system_tools"
        assert step.mode == "observe"
        assert step.placement == "bottom"

    # Specific targets
    assert step_dict["system_status"].target_name == "status_bar_widget"
    assert step_dict["disk_analyzer"].target_name == "menu_tools"
    assert step_dict["recent_changes"].target_name == "menu_tools"
    assert step_dict["system_cleaner"].target_name == "menu_tools"
    assert step_dict["app_uninstaller"].target_name == "menu_tools"


def test_view_modes_chapter_and_steps_target_menu_view():
    """Verify that all Chapter 5 (View Modes & Layout) steps target menu_view.

    Regression test: steps 17 to 19 (view_thumbnails, view_flat, view_columns)
    plus steps 20 and 21 (view_tree, view_layout) must all target 'menu_view'
    so that the spotlight highlights the '显示' menu and the callout card
    is consistently positioned directly below it.
    """
    steps = get_tutorial_steps()
    step_dict = {s.id: s for s in steps}

    view_step_ids = [
        "view_thumbnails",
        "view_flat",
        "view_columns",
        "view_tree",
        "view_layout",
    ]

    for sid in view_step_ids:
        assert sid in step_dict, f"Missing view mode step: {sid}"
        step = step_dict[sid]
        assert step.chapter == "ch_views"
        assert step.target_name == "menu_view", (
            f"Step {sid} should target 'menu_view' to position card under '显示' menu, got {step.target_name}"
        )
        assert step.placement == "bottom"
        assert step.mode == "interactive"


def test_tab_management_steps_targets():
    """Verify that tab management steps target active_panel.tab_bar and active_panel.btn_hotlist.

    Regression test:
    - Steps 7, 8, 9 (tab_new, tab_switch, tab_close) must target 'active_panel.tab_bar'
      (the top-left tab header) rather than 'active_panel.tab_widget'.
    - Steps 10, 11 (nav_hotlist, tab_favorite) must target 'active_panel.btn_hotlist'
      so the prompt card displays directly below the favorites button at the same position.
    """
    steps = get_tutorial_steps()
    step_dict = {s.id: s for s in steps}

    tab_bar_steps = ["tab_new", "tab_switch", "tab_close", "tab_lock"]
    for sid in tab_bar_steps:
        assert sid in step_dict, f"Missing tab step: {sid}"
        step = step_dict[sid]
        assert step.chapter == "ch_tabs"
        assert step.target_name == "active_panel.tab_bar", (
            f"Step {sid} should target 'active_panel.tab_bar' to display card below the top-left tab, got {step.target_name}"
        )
        assert step.placement == "bottom"
        assert step.mode == "interactive"

    hotlist_steps = ["nav_hotlist", "tab_favorite"]
    for sid in hotlist_steps:
        assert sid in step_dict, f"Missing hotlist step: {sid}"
        step = step_dict[sid]
        assert step.chapter == "ch_tabs"
        assert step.target_name == "active_panel.btn_hotlist", (
            f"Step {sid} should target 'active_panel.btn_hotlist' to display card below favorites button, got {step.target_name}"
        )
        assert step.placement == "bottom"
        assert step.mode == "interactive"


def test_nav_history_list_step_target():
    """Verify that step 15 (nav_history_list) targets active_panel.btn_history (the clock history icon)."""
    steps = get_tutorial_steps()
    step_dict = {s.id: s for s in steps}

    assert "nav_history_list" in step_dict
    step = step_dict["nav_history_list"]
    assert step.chapter == "ch_navigation"
    assert step.target_name == "active_panel.btn_history"
    assert step.expected_command == "cm_DirHistory"
    assert step.placement == "bottom"
    assert step.mode == "interactive"




