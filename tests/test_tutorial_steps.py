"""Tests for tutorial steps and chapters data models."""

import pytest
from atbcmder.ui.tutorial import (
    Chapter,
    TutorialStep,
    get_chapters,
    get_tutorial_steps,
)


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
