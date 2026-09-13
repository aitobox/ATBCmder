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
