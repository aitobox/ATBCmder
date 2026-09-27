"""
Tests for TutorialOverlay widget.

Covers geometry, card positioning (auto/top/bottom/left/right/center),
bounding clamping, target rect changes, clear_target, paint rendering,
and mouse interaction in observe vs interactive modes.
"""

from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRect, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton, QWidget

from atbcmder.ui.tutorial.tutorial_card import TutorialCard
from atbcmder.ui.tutorial.tutorial_overlay import TutorialOverlay
from atbcmder.ui.tutorial.tutorial_steps import TutorialStep


def test_tutorial_overlay_geometry(qtbot):
    """Test initial geometry, parent linkage, and set_target_rect."""
    parent = QWidget()
    parent.resize(800, 600)
    qtbot.addWidget(parent)

    overlay = TutorialOverlay(parent)
    overlay.resize(parent.size())
    assert overlay.size() == parent.size()

    target_rect = QRect(100, 100, 200, 150)
    overlay.set_target_rect(target_rect, mode="interactive", placement="bottom")
    assert overlay.target_rect == target_rect
    assert overlay.mode == "interactive"
    assert overlay.placement == "bottom"


def test_tutorial_overlay_card_ownership(qtbot):
    """Test that overlay creates and owns a TutorialCard instance."""
    parent = QWidget()
    parent.resize(800, 600)
    qtbot.addWidget(parent)

    overlay = TutorialOverlay(parent)
    assert isinstance(overlay.card, TutorialCard)
    assert overlay.card.parent() is overlay


def test_tutorial_overlay_clear_target(qtbot):
    """Test that clear_target resets target_rect and centers card."""
    parent = QWidget()
    parent.resize(800, 600)
    qtbot.addWidget(parent)

    overlay = TutorialOverlay(parent)
    overlay.resize(800, 600)

    target_rect = QRect(50, 50, 200, 100)
    overlay.set_target_rect(target_rect, mode="interactive", placement="bottom")
    assert overlay.target_rect is not None

    overlay.clear_target()
    assert overlay.target_rect is None
    assert overlay.mode == "observe"
    assert overlay.placement == "center"

    # Card should be roughly centered
    card_geom = overlay.card.geometry()
    expected_center_x = (800 - card_geom.width()) // 2
    expected_center_y = (600 - card_geom.height()) // 2
    assert abs(card_geom.x() - expected_center_x) <= 4
    assert abs(card_geom.y() - expected_center_y) <= 4


def test_tutorial_overlay_reposition_card_auto(qtbot):
    """Test automatic card placement and boundary clamping."""
    parent = QWidget()
    parent.resize(800, 600)
    qtbot.addWidget(parent)

    overlay = TutorialOverlay(parent)
    overlay.resize(800, 600)

    # 1. Target at top of window -> card should be placed below target
    top_target = QRect(300, 20, 200, 50)
    overlay.set_target_rect(top_target, mode="observe", placement="auto")
    card_y = overlay.card.y()
    assert card_y > top_target.bottom()

    # 2. Target at bottom of window -> card should be placed above target
    bottom_target = QRect(300, 520, 200, 50)
    overlay.set_target_rect(bottom_target, mode="observe", placement="auto")
    card_bottom = overlay.card.geometry().bottom()
    assert card_bottom < bottom_target.top()

    # Verify clamping inside overlay bounds
    assert overlay.card.x() >= 16
    assert overlay.card.y() >= 16
    assert overlay.card.geometry().right() <= 800 - 16
    assert overlay.card.geometry().bottom() <= 600 - 16


def test_tutorial_overlay_explicit_placements(qtbot):
    """Test explicit placement modes: top, bottom, left, right, center."""
    parent = QWidget()
    parent.resize(1000, 800)
    qtbot.addWidget(parent)

    overlay = TutorialOverlay(parent)
    overlay.resize(1000, 800)

    center_target = QRect(400, 300, 200, 150)

    # Test 'bottom'
    overlay.set_target_rect(center_target, mode="observe", placement="bottom")
    assert overlay.card.y() > center_target.bottom()

    # Test 'top'
    overlay.set_target_rect(center_target, mode="observe", placement="top")
    assert overlay.card.geometry().bottom() < center_target.top()

    # Test 'right'
    overlay.set_target_rect(center_target, mode="observe", placement="right")
    assert overlay.card.x() > center_target.right()

    # Test 'left'
    overlay.set_target_rect(center_target, mode="observe", placement="left")
    assert overlay.card.geometry().right() < center_target.left()

    # Test 'center'
    overlay.set_target_rect(center_target, mode="observe", placement="center")
    expected_x = (1000 - overlay.card.width()) // 2
    assert abs(overlay.card.x() - expected_x) <= 4


def test_tutorial_overlay_resize_event(qtbot):
    """Test that resizing the overlay re-positions the card appropriately."""
    parent = QWidget()
    parent.resize(800, 600)
    qtbot.addWidget(parent)

    overlay = TutorialOverlay(parent)
    overlay.resize(800, 600)

    target_rect = QRect(500, 450, 150, 100)
    overlay.set_target_rect(target_rect, mode="observe", placement="bottom")

    # Resize parent and overlay to smaller dimensions
    parent.resize(600, 400)
    overlay.resize(600, 400)

    # Card must still be clamped inside new boundaries
    assert overlay.card.geometry().right() <= 600
    assert overlay.card.geometry().bottom() <= 400


def test_tutorial_overlay_paint_event(qtbot):
    """Test that paintEvent renders without errors for both target and no-target states."""
    parent = QWidget()
    parent.resize(800, 600)
    qtbot.addWidget(parent)

    overlay = TutorialOverlay(parent)
    overlay.resize(800, 600)
    parent.show()

    # Paint with no target
    overlay.clear_target()
    overlay.repaint()

    # Paint with target
    overlay.set_target_rect(QRect(100, 100, 200, 150))
    overlay.repaint()


def test_tutorial_overlay_interactive_mouse_forwarding(qtbot):
    """Test that clicks inside target_rect in interactive mode are forwarded to underlying control."""
    parent = QWidget()
    parent.resize(800, 600)
    btn = QPushButton("Test Button", parent)
    btn.setGeometry(100, 100, 150, 40)
    clicked = []
    btn.clicked.connect(lambda: clicked.append(True))
    qtbot.addWidget(parent)
    parent.show()

    overlay = TutorialOverlay(parent)
    overlay.resize(800, 600)
    overlay.show()

    # Set interactive mode targeting the button
    overlay.set_target_rect(QRect(100, 100, 150, 40), mode="interactive", placement="bottom")

    # Click inside target rect (e.g. at 120, 120)
    QTest.mouseClick(overlay, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(120, 120))
    assert len(clicked) == 1

    # Click outside target rect in interactive mode -> click should be absorbed, button not clicked
    QTest.mouseClick(overlay, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(500, 500))
    assert len(clicked) == 1


def test_tutorial_overlay_observe_mouse_absorbed(qtbot):
    """Test that clicks in observe mode are absorbed and never reach underlying controls."""
    parent = QWidget()
    parent.resize(800, 600)
    btn = QPushButton("Test Button", parent)
    btn.setGeometry(100, 100, 150, 40)
    clicked = []
    btn.clicked.connect(lambda: clicked.append(True))
    qtbot.addWidget(parent)
    parent.show()

    overlay = TutorialOverlay(parent)
    overlay.resize(800, 600)
    overlay.show()

    # Set observe mode targeting the button
    overlay.set_target_rect(QRect(100, 100, 150, 40), mode="observe", placement="bottom")

    # Click inside target rect in observe mode -> should be absorbed, not forwarded
    QTest.mouseClick(overlay, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(120, 120))
    assert len(clicked) == 0


def test_tutorial_overlay_card_buttons_functional(qtbot):
    """Test that clicking buttons on TutorialCard works normally and is not forwarded."""
    parent = QWidget()
    parent.resize(800, 600)
    qtbot.addWidget(parent)
    parent.show()

    overlay = TutorialOverlay(parent)
    overlay.resize(800, 600)
    overlay.show()

    step = TutorialStep(
        id="step_test",
        chapter="ch1",
        title="Test Card In Overlay",
        description="Testing card clicks",
        target_name="test_target",
        mode="observe",
    )
    overlay.card.set_step_info(1, 5, step)

    next_signals = []
    overlay.card.next_requested.connect(lambda: next_signals.append(True))

    # Click next_btn on card
    QTest.mouseClick(overlay.card.next_btn, Qt.MouseButton.LeftButton)
    assert len(next_signals) == 1


def test_tutorial_overlay_outside_click_signal_and_reminder(qtbot):
    """Test outside_clicked signal and reminder flash when clicking outside target."""
    parent = QWidget()
    parent.resize(800, 600)
    qtbot.addWidget(parent)
    parent.show()

    overlay = TutorialOverlay(parent)
    overlay.resize(800, 600)
    overlay.show()

    outside_pts = []
    overlay.outside_clicked.connect(lambda pt: outside_pts.append(pt))

    target = QRect(100, 100, 100, 100)
    overlay.set_target_rect(target, mode="interactive")

    # Click outside target (e.g. 400, 400)
    QTest.mouseClick(overlay, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(400, 400))
    assert len(outside_pts) == 1
    assert outside_pts[0] == QPoint(400, 400)
    assert overlay._reminder_active is True

    # Wait for reminder to clear
    qtbot.wait(300)
    assert overlay._reminder_active is False


def test_tutorial_overlay_key_events_ignored(qtbot):
    """Test that non-navigation keys are ignored so parent handles shortcuts."""
    parent = QWidget()
    parent.resize(800, 600)
    qtbot.addWidget(parent)

    overlay = TutorialOverlay(parent)
    overlay.set_target_rect(QRect(100, 100, 100, 100), mode="interactive")
    from PySide6.QtGui import QKeyEvent

    # Tab in interactive mode should pass through to parent
    key_event = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_Tab, Qt.KeyboardModifier.NoModifier)
    overlay.keyPressEvent(key_event)
    assert not key_event.isAccepted()

    release_event = QKeyEvent(QKeyEvent.Type.KeyRelease, Qt.Key.Key_Tab, Qt.KeyboardModifier.NoModifier)
    overlay.keyReleaseEvent(release_event)
    assert not release_event.isAccepted()


def test_tutorial_overlay_escape_exits_tutorial(qtbot):
    """Test that Escape key emits exit_requested from any step."""
    parent = QWidget()
    parent.resize(800, 600)
    qtbot.addWidget(parent)

    overlay = TutorialOverlay(parent)
    exit_signals = []
    overlay.card.exit_requested.connect(lambda: exit_signals.append(True))

    from PySide6.QtGui import QKeyEvent

    esc_press = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier)
    overlay.keyPressEvent(esc_press)
    assert esc_press.isAccepted()
    assert len(exit_signals) == 1

    esc_release = QKeyEvent(QKeyEvent.Type.KeyRelease, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier)
    overlay.keyReleaseEvent(esc_release)
    assert esc_release.isAccepted()


def test_tutorial_overlay_observe_keyboard_navigation(qtbot):
    """Test Enter/Space/Right to advance and Left to back in observe mode."""
    parent = QWidget()
    parent.resize(800, 600)
    qtbot.addWidget(parent)

    overlay = TutorialOverlay(parent)
    overlay.set_target_rect(QRect(50, 50, 100, 100), mode="observe")

    next_signals = []
    back_signals = []
    overlay.card.next_requested.connect(lambda: next_signals.append(True))
    overlay.card.back_requested.connect(lambda: back_signals.append(True))

    from PySide6.QtGui import QKeyEvent

    # Right arrow -> next
    right_press = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_Right, Qt.KeyboardModifier.NoModifier)
    overlay.keyPressEvent(right_press)
    assert right_press.isAccepted()
    assert len(next_signals) == 1

    # Enter -> next
    enter_press = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_Return, Qt.KeyboardModifier.NoModifier)
    overlay.keyPressEvent(enter_press)
    assert enter_press.isAccepted()
    assert len(next_signals) == 2

    # Space -> next
    space_press = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_Space, Qt.KeyboardModifier.NoModifier)
    overlay.keyPressEvent(space_press)
    assert space_press.isAccepted()
    assert len(next_signals) == 3

    # Left arrow -> back
    left_press = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_Left, Qt.KeyboardModifier.NoModifier)
    overlay.keyPressEvent(left_press)
    assert left_press.isAccepted()
    assert len(back_signals) == 1


def test_tutorial_overlay_card_click_priority_over_target(qtbot):
    """Test that when target_rect covers the card, clicking the card is NOT forwarded to the target widget."""
    parent = QWidget()
    parent.resize(800, 600)
    btn = QPushButton("Underlying Target", parent)
    btn.setGeometry(0, 0, 800, 600)
    clicked = []
    btn.clicked.connect(lambda: clicked.append(True))
    qtbot.addWidget(parent)
    parent.show()

    overlay = TutorialOverlay(parent)
    overlay.resize(800, 600)
    overlay.show()

    # Target is the ENTIRE parent window, so card is strictly inside target rect
    overlay.set_target_rect(QRect(0, 0, 800, 600), mode="interactive")

    card_center = overlay.card.geometry().center()

    # Click on the card
    press_event = QMouseEvent(
        QEvent.Type.MouseButtonPress,
        QPointF(card_center),
        QPointF(card_center),
        overlay.mapToGlobal(card_center),
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    overlay.mousePressEvent(press_event)

    # Click must NOT have been forwarded to the underlying button
    assert overlay._pressed_in_target is False
    assert len(clicked) == 0


def test_tutorial_overlay_parent_event_filter_resize(qtbot):
    """Test that parent resize events automatically synchronize overlay geometry."""
    parent = QWidget()
    parent.resize(800, 600)
    parent.show()
    qtbot.addWidget(parent)

    overlay = TutorialOverlay(parent)
    overlay.show()
    assert overlay.size() == parent.size()

    parent.resize(1024, 768)
    assert overlay.size() == parent.size()
    assert overlay.width() == 1024
    assert overlay.height() == 768


def test_tutorial_overlay_extreme_target_clamping(qtbot):
    """Test card clamping when target is offscreen or abnormally large."""
    parent = QWidget()
    parent.resize(800, 600)
    qtbot.addWidget(parent)

    overlay = TutorialOverlay(parent)
    overlay.resize(800, 600)

    # 1. Target far off to top-left
    overlay.set_target_rect(QRect(-500, -500, 100, 100), mode="observe", placement="auto")
    assert overlay.card.x() >= 16
    assert overlay.card.y() >= 16

    # 2. Target far off to bottom-right
    overlay.set_target_rect(QRect(1500, 1500, 200, 200), mode="observe", placement="auto")
    assert overlay.card.geometry().right() <= 800 - 16
    assert overlay.card.geometry().bottom() <= 600 - 16

    # 3. Target huge (larger than overlay)
    overlay.set_target_rect(QRect(0, 0, 1200, 1000), mode="observe", placement="auto")
    assert overlay.card.x() >= 16
    assert overlay.card.y() >= 16
    assert overlay.card.geometry().right() <= 800
    assert overlay.card.geometry().bottom() <= 600


def test_tutorial_overlay_mouse_double_click_and_move(qtbot):
    """Test mouse move and double click in interactive mode forwarding."""
    parent = QWidget()
    parent.resize(800, 600)
    btn = QPushButton("Double Click Btn", parent)
    btn.setGeometry(150, 150, 120, 50)
    parent.show()
    qtbot.addWidget(parent)

    overlay = TutorialOverlay(parent)
    overlay.resize(800, 600)
    overlay.show()

    overlay.set_target_rect(QRect(150, 150, 120, 50), mode="interactive")

    # Double click inside target
    QTest.mouseDClick(overlay, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(170, 170))

    # Move inside target
    QTest.mouseMove(overlay, QPoint(170, 170))


def test_tutorial_overlay_drag_release_outside_target_forwarding(qtbot):
    """Verify that if mouse is pressed inside target rect, releasing outside target rect still forwards release event."""
    parent = QWidget()
    parent.resize(800, 600)
    btn = QPushButton("Target Button", parent)
    btn.setGeometry(100, 100, 150, 40)
    qtbot.addWidget(parent)
    parent.show()

    overlay = TutorialOverlay(parent)
    overlay.resize(800, 600)
    overlay.show()

    events_received = []

    class EventFilter(QObject):
        def eventFilter(self, watched, event):
            if event.type() in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease):
                events_received.append(event.type())
            return False

    ef = EventFilter()
    btn.installEventFilter(ef)

    overlay.set_target_rect(QRect(100, 100, 150, 40), mode="interactive")

    # Press inside target (120, 120)
    press_event = QMouseEvent(
        QEvent.Type.MouseButtonPress,
        QPointF(120, 120),
        QPointF(120, 120),
        overlay.mapToGlobal(QPoint(120, 120)),
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    overlay.mousePressEvent(press_event)
    assert overlay._pressed_in_target is True
    assert QEvent.Type.MouseButtonPress in events_received

    # Drag outside target rect to (500, 500) and release
    release_event = QMouseEvent(
        QEvent.Type.MouseButtonRelease,
        QPointF(500, 500),
        QPointF(500, 500),
        overlay.mapToGlobal(QPoint(500, 500)),
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
    )
    overlay.mouseReleaseEvent(release_event)
    assert overlay._pressed_in_target is False
    assert QEvent.Type.MouseButtonRelease in events_received


def test_tutorial_overlay_card_click_no_outside_signal_or_reminder(qtbot):
    """Verify clicking on the card does NOT emit outside_clicked or trigger reminder flash."""
    parent = QWidget()
    parent.resize(800, 600)
    qtbot.addWidget(parent)
    parent.show()

    overlay = TutorialOverlay(parent)
    overlay.resize(800, 600)
    overlay.show()

    target = QRect(100, 100, 100, 100)
    overlay.set_target_rect(target, mode="interactive")

    card_geom = overlay.card.geometry()
    card_center = card_geom.center()

    outside_signals = []
    overlay.outside_clicked.connect(outside_signals.append)

    # Click on the card geometry
    press_event = QMouseEvent(
        QEvent.Type.MouseButtonPress,
        QPointF(card_center),
        QPointF(card_center),
        overlay.mapToGlobal(card_center),
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    overlay.mousePressEvent(press_event)

    assert len(outside_signals) == 0
    assert overlay._reminder_active is False


def test_tutorial_overlay_native_menu_target_interactive_forwarding(qtbot):
    """Test that mouse events are forwarded (not absorbed) when targeting a native menu bar item in interactive mode.

    Regression test: steps like 'Horizontal/Vertical Layout' target menu_view
    which resolves to a native macOS menu bar item (target_rect with negative y).
    Before the fix, the overlay absorbed all clicks, preventing menu interaction.
    """
    parent = QWidget()
    parent.resize(800, 600)
    qtbot.addWidget(parent)

    overlay = TutorialOverlay(parent)
    overlay.resize(parent.size())
    overlay.show()

    # Simulate a native menu bar target: rect above the window (negative y),
    # which is what resolve_target_rect returns for macOS native menu bar items.
    native_menu_rect = QRect(200, -25, 60, 25)
    overlay.set_target_rect(native_menu_rect, mode="interactive", placement="bottom")

    # Verify internal state
    assert overlay._is_native_menu_target is True
    assert overlay.mode == "interactive"

    # Track outside_clicked emissions — should NOT fire for interactive native menu targets
    outside_signals: list[QPoint] = []
    overlay.outside_clicked.connect(outside_signals.append)

    # Click at a point inside the window (y > 0) — this can never match the
    # native menu target_rect (y < 0), but should still be forwarded, not absorbed.
    click_pos = QPointF(QPoint(400, 300))
    press = QMouseEvent(
        QEvent.Type.MouseButtonPress,
        click_pos,
        click_pos,
        overlay.mapToGlobal(click_pos.toPoint()),
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    overlay.mousePressEvent(press)

    # The click should be forwarded, not trigger outside_clicked or reminder
    assert len(outside_signals) == 0, "Native menu interactive mode should forward clicks, not emit outside_clicked"
    assert overlay._reminder_active is False, "Native menu interactive mode should not trigger reminder flash"

    # _pressed_in_target should have been set during forwarding
    # (it's reset on release, but after press it should remain True)
    # Note: _forward_mouse_event doesn't reset it; mouseReleaseEvent does.

    # Now simulate release
    release = QMouseEvent(
        QEvent.Type.MouseButtonRelease,
        click_pos,
        click_pos,
        overlay.mapToGlobal(click_pos.toPoint()),
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
    )
    overlay.mouseReleaseEvent(release)
    assert overlay._pressed_in_target is False

    # Double-click should also forward, not absorb
    dbl = QMouseEvent(
        QEvent.Type.MouseButtonDblClick,
        click_pos,
        click_pos,
        overlay.mapToGlobal(click_pos.toPoint()),
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    overlay.mouseDoubleClickEvent(dbl)
    assert len(outside_signals) == 0, "Double-click on native menu target should also be forwarded"


def test_tutorial_overlay_native_menu_observe_still_absorbs(qtbot):
    """Test that observe mode still absorbs clicks even when target is a native menu bar item.

    This ensures the fix only affects interactive mode and doesn't break observe-mode
    steps like 'Disk Usage Analyzer' which also target menu items but in observe mode.
    """
    parent = QWidget()
    parent.resize(800, 600)
    qtbot.addWidget(parent)

    overlay = TutorialOverlay(parent)
    overlay.resize(parent.size())
    overlay.show()

    # Native menu bar target in OBSERVE mode
    native_menu_rect = QRect(200, -25, 60, 25)
    overlay.set_target_rect(native_menu_rect, mode="observe", placement="bottom")

    assert overlay._is_native_menu_target is True
    assert overlay.mode == "observe"

    outside_signals: list[QPoint] = []
    overlay.outside_clicked.connect(outside_signals.append)

    click_pos = QPointF(QPoint(400, 300))
    press = QMouseEvent(
        QEvent.Type.MouseButtonPress,
        click_pos,
        click_pos,
        overlay.mapToGlobal(click_pos.toPoint()),
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    overlay.mousePressEvent(press)

    # Observe mode: click should be absorbed and outside_clicked emitted + reminder triggered
    assert len(outside_signals) == 1, "Observe mode should still absorb clicks and emit outside_clicked"
    assert overlay._reminder_active is True, "Observe mode should trigger reminder flash"


def test_tutorial_overlay_card_anchor_rect_stable_positioning(qtbot):
    """Test that card_anchor_rect produces consistent card vertical positions.

    Regression test: fkey button steps (F3-F8) had visually jumping card
    positions because each button is at the same y but different card heights
    caused varying top-y calculations. Using card_anchor_rect (the full fkeys
    bar) for positioning ensures all cards have the same vertical reference.
    """
    parent = QWidget()
    parent.resize(1024, 768)
    qtbot.addWidget(parent)

    overlay = TutorialOverlay(parent)
    overlay.resize(parent.size())
    overlay.show()

    # Simulate the full fkeys bar as the card anchor (spans entire bottom)
    fkeys_bar_rect = QRect(0, 740, 1024, 28)

    # Simulate three different fkey buttons at the same y but different x
    btn_f5 = QRect(190, 740, 80, 28)
    btn_f7 = QRect(360, 740, 80, 28)
    btn_f3 = QRect(20, 740, 80, 28)

    card_positions = []

    for btn_rect in [btn_f5, btn_f7, btn_f3]:
        overlay.set_target_rect(
            btn_rect,
            mode="observe",
            placement="top",
            card_anchor_rect=fkeys_bar_rect,
        )
        # Force different card heights by adjusting card content
        overlay.card.adjustSize()
        card_positions.append(overlay.card.y())

    # All card y positions should be identical because they share the same
    # card_anchor_rect (the fkeys bar), even though individual button rects differ.
    assert card_positions[0] == card_positions[1] == card_positions[2], (
        f"Card y-positions should be identical with shared anchor rect, "
        f"got {card_positions}"
    )


def test_tutorial_overlay_card_anchor_rect_vs_no_anchor(qtbot):
    """Test that card_anchor_rect changes card position vs. using target_rect alone.

    When card_anchor_rect is set to a wider/taller rect than the target,
    the card positioning should reference the anchor, not the target.
    """
    parent = QWidget()
    parent.resize(1024, 768)
    qtbot.addWidget(parent)

    overlay = TutorialOverlay(parent)
    overlay.resize(parent.size())
    overlay.show()

    # Small target button near left edge
    small_target = QRect(20, 740, 80, 28)

    # Without anchor rect
    overlay.set_target_rect(small_target, mode="observe", placement="top")
    x_without = overlay.card.x()

    # With anchor rect spanning full width
    full_row_anchor = QRect(0, 740, 1024, 28)
    overlay.set_target_rect(
        small_target,
        mode="observe",
        placement="top",
        card_anchor_rect=full_row_anchor,
    )
    x_with = overlay.card.x()

    # With anchor, card should be horizontally centered relative to the full
    # row (center x = 512), not the small button (center x = 60).
    # So x_with should be notably different from x_without.
    assert x_with != x_without, (
        f"Card x with anchor ({x_with}) should differ from without ({x_without})"
    )


def test_tutorial_overlay_clear_target_resets_anchor(qtbot):
    """Test that clear_target resets _card_anchor_rect."""
    parent = QWidget()
    parent.resize(800, 600)
    qtbot.addWidget(parent)

    overlay = TutorialOverlay(parent)
    overlay.resize(parent.size())

    # Set with anchor
    overlay.set_target_rect(
        QRect(100, 500, 80, 28),
        mode="observe",
        placement="top",
        card_anchor_rect=QRect(0, 500, 800, 28),
    )
    assert overlay._card_anchor_rect is not None

    # Clear target should reset anchor
    overlay.clear_target()
    assert overlay._card_anchor_rect is None
    assert overlay.target_rect is None


def test_native_menu_highlight_cocoa_mouse_transparency(qtbot):
    """Test that NativeMenuHighlight sets ignoresMouseEvents on macOS.

    Regression test: On macOS, top-level QWidgets (like NativeMenuHighlight)
    sit on top of the system menu bar item. Without [NSWindow setIgnoresMouseEvents:YES],
    the highlight window absorbs mouse clicks and prevents users from clicking
    the menu bar item ('显示').
    """
    import sys
    from atbcmder.ui.tutorial.tutorial_overlay import NativeMenuHighlight

    h = NativeMenuHighlight()
    qtbot.addWidget(h)
    h.setGeometry(100, 0, 80, 26)
    h.show()

    from PySide6.QtGui import QGuiApplication
    app = QGuiApplication.instance()
    if sys.platform == "darwin" and app is not None and app.platformName() == "cocoa":
        try:
            import objc
            wid = int(h.winId())
            if wid > 4096:
                ns_view = objc.objc_object(c_void_p=wid)
                ns_win = ns_view.window()
                assert ns_win is not None
                assert ns_win.ignoresMouseEvents() is True, (
                    "NativeMenuHighlight's NSWindow must ignore mouse events to allow clicking the system menu bar"
                )
        except ImportError:
            pass

