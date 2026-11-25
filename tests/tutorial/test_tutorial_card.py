"""
Tests for TutorialCard floating callout widget.
"""

from PySide6.QtWidgets import QApplication
from atbcmder.ui.tutorial.tutorial_card import TutorialCard
from atbcmder.ui.tutorial.tutorial_steps import TutorialStep


def test_tutorial_card_ui(qtbot):
    card = TutorialCard()
    qtbot.addWidget(card)

    step = TutorialStep(
        id="test_step",
        chapter="ch1",
        title="Test Title",
        description="Test Description",
        target_name="left_panel",
        mode="interactive",
        shortcut_hint="Tab",
        expected_command="cm_SwitchPanel",
    )

    card.set_step_info(1, 10, step)
    assert "Test Title" in card.title_label.text()
    assert "Test Description" in card.desc_label.text()
    assert "Tab" in card.shortcut_badge.text()
    assert card.shortcut_badge.isVisible()
    assert card.interactive_prompt_label.isVisible()
    assert card.skip_btn.isVisible()
    assert not card.back_btn.isEnabled()
    assert "1" in card.step_badge.text()
    assert "10" in card.step_badge.text()


def test_tutorial_card_signals(qtbot):
    card = TutorialCard()
    qtbot.addWidget(card)

    step = TutorialStep(
        id="test_step_interactive",
        chapter="ch1",
        title="Interactive Step",
        description="Test description",
        target_name="panel",
        mode="interactive",
    )
    card.set_step_info(2, 5, step)

    with qtbot.waitSignal(card.next_requested, timeout=1000):
        card.next_btn.click()

    with qtbot.waitSignal(card.back_requested, timeout=1000):
        card.back_btn.click()

    with qtbot.waitSignal(card.skip_requested, timeout=1000):
        card.skip_btn.click()

    with qtbot.waitSignal(card.exit_requested, timeout=1000):
        card.exit_btn.click()


def test_tutorial_card_observe_mode_and_no_shortcut(qtbot):
    card = TutorialCard()
    qtbot.addWidget(card)

    step = TutorialStep(
        id="test_step_observe",
        chapter="ch2",
        title="Observe Step",
        description="Just watching",
        target_name="fkey_F7",
        mode="observe",
        shortcut_hint=None,
    )
    card.set_step_info(3, 8, step)

    assert not card.interactive_prompt_label.isVisible()
    assert not card.skip_btn.isVisible()
    assert not card.shortcut_badge.isVisible()
    assert card.back_btn.isEnabled()
    assert "3" in card.step_badge.text()
    assert "8" in card.step_badge.text()


def test_tutorial_card_last_step(qtbot):
    card = TutorialCard()
    qtbot.addWidget(card)

    step = TutorialStep(
        id="test_step_last",
        chapter="ch8",
        title="Conclusion",
        description="All done!",
        target_name="window_center",
        mode="observe",
    )
    card.set_step_info(10, 10, step)

    assert card.back_btn.isEnabled()
    assert ("Finish" in card.next_btn.text()) or ("Done" in card.next_btn.text())


def test_tutorial_card_retranslate_and_theme(qtbot):
    card = TutorialCard()
    qtbot.addWidget(card)

    step = TutorialStep(
        id="test_retrans",
        chapter="ch1",
        title="Retranslate Step",
        description="Retranslate description",
        target_name="left_panel",
        mode="interactive",
        shortcut_hint="Ctrl+T",
    )
    card.set_step_info(1, 5, step)
    card.retranslate_ui()

    assert card.exit_btn.text() != ""
    assert card.back_btn.text() != ""
    assert card.next_btn.text() != ""
    assert card.skip_btn.text() != ""
    assert card.step_badge.text() != ""
    assert card.interactive_prompt_label.text() != ""

    # Test theme application does not raise
    card._apply_theme_style()


def test_tutorial_card_single_step_edge_case(qtbot):
    card = TutorialCard()
    qtbot.addWidget(card)

    step = TutorialStep(
        id="only_step",
        chapter="ch1",
        title="Only Step",
        description="Only one step in tutorial",
        target_name="window_center",
        mode="observe",
    )
    card.set_step_info(1, 1, step)

    assert not card.back_btn.isEnabled()
    assert ("Finish" in card.next_btn.text()) or ("Done" in card.next_btn.text())


def test_tutorial_card_empty_shortcut_and_sequential_transition(qtbot):
    card = TutorialCard()
    qtbot.addWidget(card)

    step_interactive = TutorialStep(
        id="step1",
        chapter="ch1",
        title="Step 1",
        description="Desc 1",
        target_name="panel",
        mode="interactive",
        shortcut_hint="Tab",
    )
    card.set_step_info(1, 3, step_interactive)
    assert card.shortcut_badge.isVisible()
    assert card.interactive_prompt_label.isVisible()
    assert card.skip_btn.isVisible()
    assert not card.back_btn.isEnabled()

    step_observe_empty_shortcut = TutorialStep(
        id="step2",
        chapter="ch2",
        title="Step 2",
        description="Desc 2",
        target_name="fkey_F7",
        mode="observe",
        shortcut_hint="",
    )
    card.set_step_info(2, 3, step_observe_empty_shortcut)
    assert not card.shortcut_badge.isVisible()
    assert not card.interactive_prompt_label.isVisible()
    assert not card.skip_btn.isVisible()
    assert card.back_btn.isEnabled()

    step_finish = TutorialStep(
        id="step3",
        chapter="ch3",
        title="Step 3",
        description="Desc 3",
        target_name="panel",
        mode="interactive",
        shortcut_hint="Ctrl+Q",
    )
    card.set_step_info(3, 3, step_finish)
    assert card.shortcut_badge.isVisible()
    assert ("Finish" in card.next_btn.text()) or ("Done" in card.next_btn.text())
    assert card.back_btn.isEnabled()


def test_tutorial_card_close_event_cleanup(qtbot):
    card = TutorialCard()
    qtbot.addWidget(card)

    assert card._unsubscribe_i18n is not None
    assert card._theme_connected is True
    card.close()
    assert card._unsubscribe_i18n is None
    assert card._theme_connected is False


def test_tutorial_card_theme_disconnect_on_close(qtbot):
    from atbcmder.core.theme_manager import ThemeManager

    card = TutorialCard()
    qtbot.addWidget(card)
    tm = ThemeManager.instance()

    # Verify theme styling can trigger before close
    assert card._theme_connected is True
    tm.theme_changed.emit("dark")

    # Close card and verify clean disconnect without error
    card.close()
    assert card._theme_connected is False

    # Emitting theme changed after close should not raise and card remains disconnected
    tm.theme_changed.emit("light")


def test_tutorial_card_dynamic_retranslation(qtbot):
    """Verify that retranslate_ui dynamically updates title and description from step definitions."""
    from atbcmder.ui.tutorial.tutorial_steps import get_tutorial_steps

    steps = get_tutorial_steps()
    step1 = steps[0]

    card = TutorialCard()
    qtbot.addWidget(card)

    card.set_step_info(1, len(steps), step1)
    assert card.title_label.text() == step1.title
    assert card.desc_label.text() == step1.description

    # Modify title in card and invoke retranslate_ui -> should restore to fresh step title
    card.title_label.setText("Temporary Title")
    card.retranslate_ui()
    assert card.title_label.text() == step1.title
