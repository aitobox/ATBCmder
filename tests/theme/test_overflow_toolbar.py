"""Responsive toolbar overflow controller and chevron dropdown menu (#274)."""
from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QAction, QFont
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLineEdit, QMainWindow, QMenu, QPushButton, QToolBar, QToolButton, QWidget,
)

from atbcmder.ui.overflow_items import ItemKind, compute_hidden, populate_overflow_menu, OverflowItem
from atbcmder.ui.overflow_toolbar import OverflowController


def _toolbar_window(qtbot, count=8):
    win = QMainWindow()
    qtbot.addWidget(win)
    tb = QToolBar(win)
    tb.setMovable(False)
    win.addToolBar(tb)
    win.setCentralWidget(QWidget())
    actions = [QAction(f"Action {i}", win) for i in range(count)]
    for i, act in enumerate(actions):
        if i == 3:
            tb.addSeparator()
        tb.addAction(act)
    ctrl = OverflowController(tb)
    win.resize(1400, 300)
    win.show()
    qtbot.waitExposed(win)
    qtbot.wait(30)
    return win, tb, actions, ctrl


def _settle(qtbot, win, width):
    win.resize(width, 300)
    qtbot.wait(30)


def _visible_actions(tb, ctrl):
    return [a for a in tb.actions() if a is not ctrl._backend.chevron_action and not a.isSeparator()]


def _native_ext(tb):
    ext = tb.findChild(QToolButton, "qt_toolbar_ext_button")
    return ext is not None and ext.isVisible()


# -- pure fit algorithm ---------------------------------------------------

def test_compute_hidden_everything_fits():
    entries = [(30, ItemKind.ACTION)] * 3
    assert compute_hidden(entries, 100, 2, 20) == set()


def test_compute_hidden_hides_from_the_end_and_keeps_pinned():
    entries = [(30, ItemKind.ACTION), (50, ItemKind.PINNED), (30, ItemKind.ACTION), (30, ItemKind.ACTION)]
    # 100 - chevron 20 - pinned 52 = 28 -> not even the first action (32) fits.
    assert compute_hidden(entries, 100, 2, 20) == {0, 2, 3}
    assert compute_hidden(entries, 140, 2, 20) == {3}


def test_compute_hidden_is_strictly_a_prefix_and_drops_trailing_separator():
    entries = [(30, ItemKind.ACTION), (6, ItemKind.SEPARATOR), (80, ItemKind.ACTION), (5, ItemKind.ACTION)]
    hidden = compute_hidden(entries, 90, 2, 20)
    # The tiny last action would fit, but it must not jump over the hidden wide one.
    assert hidden == {1, 2, 3}


def test_compute_hidden_ignores_absent_items():
    entries = [(0, ItemKind.ACTION), (30, ItemKind.ACTION)]
    assert compute_hidden(entries, 30, 2, 20) == set()


# -- QToolBar backend ------------------------------------------------------

def test_toolbar_progressively_hides_and_restores(qtbot):
    win, tb, actions, ctrl = _toolbar_window(qtbot)
    assert _visible_actions(tb, ctrl) == actions
    assert not ctrl.overflow_button.isVisible()

    _settle(qtbot, win, 420)
    visible = _visible_actions(tb, ctrl)
    assert 0 < len(visible) < len(actions)
    assert visible == actions[:len(visible)]  # hidden right to left
    assert ctrl.overflow_button.isVisible()
    assert tb.actions()[-1] is ctrl._backend.chevron_action
    assert not _native_ext(tb)

    _settle(qtbot, win, 250)
    assert len(_visible_actions(tb, ctrl)) < len(visible)
    assert not _native_ext(tb)

    _settle(qtbot, win, 1400)
    assert _visible_actions(tb, ctrl) == actions
    assert not ctrl.overflow_button.isVisible()
    # Shared actions are never made invisible (menus elsewhere reuse them).
    assert all(a.isVisible() for a in actions)


def test_toolbar_menu_lists_hidden_actions_in_order_and_triggers(qtbot):
    win, tb, actions, ctrl = _toolbar_window(qtbot)
    actions[6].setCheckable(True)
    actions[6].setChecked(True)
    actions[7].setEnabled(False)
    actions[5].setToolTip("five tip")
    _settle(qtbot, win, 300)
    menu = ctrl.overflow_button.menu()
    menu.aboutToShow.emit()
    entries = [a for a in menu.actions() if not a.isSeparator()]
    hidden = [i.action for i in ctrl.hidden_items() if i.kind is ItemKind.ACTION]
    assert entries == hidden
    assert entries[-3:] == actions[5:]
    assert entries[-2].isChecked() and not entries[-1].isEnabled()
    assert menu.toolTipsVisible()
    fired = []
    actions[5].triggered.connect(lambda: fired.append(True))
    entries[-3].trigger()
    assert fired == [True]
    assert not menu.actions()[0].isSeparator() and not menu.actions()[-1].isSeparator()


def test_toolbar_submenu_preserved(qtbot):
    win, tb, actions, ctrl = _toolbar_window(qtbot)
    sub = QMenu("Sub", win)
    sub.addAction("child")
    actions[7].setMenu(sub)
    _settle(qtbot, win, 300)
    menu = ctrl.overflow_button.menu()
    menu.aboutToShow.emit()
    assert menu.actions()[-1].menu() is sub


def test_toolbar_clear_and_repopulate(qtbot):
    win, tb, actions, ctrl = _toolbar_window(qtbot)
    _settle(qtbot, win, 300)
    assert ctrl.hidden_items()
    tb.clear()
    fresh = [QAction(f"New {i}", win) for i in range(3)]
    for act in fresh:
        tb.addAction(act)
    qtbot.wait(30)
    assert _visible_actions(tb, ctrl) == fresh
    assert tb.actions()[-1] is ctrl._backend.chevron_action
    assert not ctrl.hidden_items()
    assert not any(a in tb.actions() for a in actions)


def test_toolbar_added_action_lands_before_chevron(qtbot):
    win, tb, actions, ctrl = _toolbar_window(qtbot)
    extra = QAction("Extra", win)
    tb.addAction(extra)
    qtbot.wait(30)
    assert tb.actions()[-1] is ctrl._backend.chevron_action
    assert _visible_actions(tb, ctrl)[-1] is extra


def test_toolbar_large_font_hides_more(qtbot):
    win, tb, actions, ctrl = _toolbar_window(qtbot)
    _settle(qtbot, win, 600)
    before = len(_visible_actions(tb, ctrl))
    font = QFont(tb.font())
    font.setPointSize(font.pointSize() * 3)
    tb.setFont(font)
    # The relayout runs from a timer, and Qt shows and hides its own extension button in a
    # later layout pass, so wait for the settled state instead of a fixed 50 ms.
    qtbot.waitUntil(lambda: len(_visible_actions(tb, ctrl)) < before and not _native_ext(tb), timeout=2000)


def test_toolbar_rtl(qtbot):
    win, tb, actions, ctrl = _toolbar_window(qtbot)
    win.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
    _settle(qtbot, win, 300)
    visible = _visible_actions(tb, ctrl)
    assert visible == actions[:len(visible)] and len(visible) < len(actions)
    assert ctrl.overflow_button.text() == "«"
    btn = ctrl.overflow_button
    first = tb.widgetForAction(actions[0])
    assert btn.geometry().center().x() < first.geometry().center().x()


def test_overflow_button_i18n(qtbot):
    win, tb, actions, ctrl = _toolbar_window(qtbot)
    btn = ctrl.overflow_button
    assert btn.objectName() == "ToolbarOverflowButton"
    assert btn.toolTip() and btn.accessibleName()
    assert btn.popupMode() == QToolButton.ToolButtonPopupMode.InstantPopup
    btn.setToolTip("")
    ctrl.retranslate_ui()
    assert btn.toolTip()


# -- row backend -----------------------------------------------------------

def _row(qtbot):
    host = QWidget()
    qtbot.addWidget(host)
    outer = QHBoxLayout(host)
    outer.setContentsMargins(0, 0, 0, 0)
    row = QWidget(host)
    outer.addWidget(row)
    layout = QHBoxLayout(row)
    edit = QLineEdit(row)
    layout.addWidget(edit)
    buttons = [QPushButton(f"Button {i}", row) for i in range(6)]
    for i, b in enumerate(buttons):
        if i == 3:
            line = QFrame(row)
            line.setFrameShape(QFrame.Shape.VLine)
            layout.addWidget(line)
        layout.addWidget(b)
    ctrl = OverflowController(row)
    host.resize(1400, 60)
    host.show()
    qtbot.waitExposed(host)
    qtbot.wait(30)
    return host, row, edit, buttons, ctrl


def test_row_hides_buttons_but_never_pinned_edit(qtbot):
    host, row, edit, buttons, ctrl = _row(qtbot)
    assert all(b.isVisible() for b in buttons)
    assert not ctrl.overflow_button.isVisible()
    host.resize(300, 60)
    qtbot.wait(30)
    visible = [b for b in buttons if b.isVisible()]
    assert visible == buttons[:len(visible)] and len(visible) < len(buttons)
    assert edit.isVisible() and ctrl.overflow_button.isVisible()
    assert row.width() <= 300
    host.resize(1400, 60)
    qtbot.wait(30)
    assert all(b.isVisible() for b in buttons)
    assert not ctrl.overflow_button.isVisible()


def test_row_menu_proxies_click_buttons_and_mirror_state(qtbot):
    host, row, edit, buttons, ctrl = _row(qtbot)
    buttons[5].setCheckable(True)
    buttons[4].setEnabled(False)
    sub = QMenu(row)
    buttons[3].setMenu(sub)
    host.resize(200, 60)
    qtbot.wait(30)
    menu = ctrl.overflow_button.menu()
    menu.aboutToShow.emit()
    entries = [a for a in menu.actions() if not a.isSeparator()]
    assert [a.text() for a in entries[-3:]] == ["Button 3", "Button 4", "Button 5"]
    assert entries[-3].menu() is sub
    assert not entries[-2].isEnabled()
    clicks = []
    buttons[5].clicked.connect(lambda checked: clicks.append(checked))
    entries[-1].trigger()
    assert clicks == [True] and buttons[5].isChecked()


def test_row_respects_caller_hidden_widgets(qtbot):
    host, row, edit, buttons, ctrl = _row(qtbot)
    buttons[1].hide()
    host.resize(200, 60)
    qtbot.wait(30)
    host.resize(1400, 60)
    qtbot.wait(30)
    assert buttons[1].isHidden()
    assert buttons[0].isVisible() and buttons[5].isVisible()
    menu = ctrl.overflow_button.menu()
    host.resize(200, 60)
    qtbot.wait(30)
    menu.aboutToShow.emit()
    assert "Button 1" not in [a.text() for a in menu.actions()]


def test_row_repopulation_keeps_chevron_last(qtbot):
    host, row, edit, buttons, ctrl = _row(qtbot)
    extra = QPushButton("Extra", row)
    row.layout().addWidget(extra)
    qtbot.wait(30)
    layout = row.layout()
    assert layout.itemAt(layout.count() - 1).widget() is ctrl.overflow_button
    host.resize(200, 60)
    qtbot.wait(30)
    assert not extra.isVisible()


def test_populate_menu_skips_leading_trailing_and_duplicate_separators(qapp):
    menu = QMenu()
    a, b = QAction("a", menu), QAction("b", menu)
    items = [OverflowItem(ItemKind.SEPARATOR), OverflowItem(ItemKind.ACTION, a),
             OverflowItem(ItemKind.SEPARATOR), OverflowItem(ItemKind.SEPARATOR),
             OverflowItem(ItemKind.ACTION, b), OverflowItem(ItemKind.SEPARATOR)]
    populate_overflow_menu(menu, items)
    kinds = ["sep" if x.isSeparator() else x.text() for x in menu.actions()]
    assert kinds == ["a", "sep", "b"]


def test_populate_menu_labels_icon_only_actions(qapp):
    menu = QMenu()
    act = QAction(menu)
    act.setToolTip("Refresh")
    fired = []
    act.triggered.connect(lambda: fired.append(1))
    populate_overflow_menu(menu, [OverflowItem(ItemKind.ACTION, act)])
    entry = menu.actions()[0]
    assert entry.text() == "Refresh"
    entry.trigger()
    assert fired == [1]


def test_overflow_button_styled_in_every_theme():
    from atbcmder.core import theme_manager as tm
    for qss in (tm.CLASSIC_QSS, tm.STYLISH_LIGHT_QSS, tm.STYLISH_DARK_QSS):
        assert "#ToolbarOverflowButton" in qss
        assert "#ToolbarOverflowButton::menu-indicator" in qss


def test_toolbar_widget_tool_button_uses_clicking_proxy(qtbot):
    win, tb, actions, ctrl = _toolbar_window(qtbot)
    target = QAction("Widget target", win)
    fired = []
    target.triggered.connect(lambda: fired.append(1))
    button = QToolButton()
    button.setDefaultAction(target)
    tb.addWidget(button)
    qtbot.wait(30)
    _settle(qtbot, win, 300)
    menu = ctrl.overflow_button.menu()
    menu.aboutToShow.emit()
    last = menu.actions()[-1]
    assert last.text() == "Widget target" and last is not target
    last.trigger()
    assert fired == [1]


def test_toolbar_deleted_hidden_action_is_ignored(qtbot):
    win, tb, actions, ctrl = _toolbar_window(qtbot)
    _settle(qtbot, win, 300)
    import shiboken6
    shiboken6.delete(actions[-1])
    _settle(qtbot, win, 1400)
    assert _visible_actions(tb, ctrl) == actions[:-1]


def test_widgets_recreated_is_emitted_only_when_actions_return(qtbot):
    win, tb, actions, ctrl = _toolbar_window(qtbot)
    emitted = []
    ctrl.widgets_recreated.connect(lambda: emitted.append(True))
    _settle(qtbot, win, 200)
    assert ctrl.hidden_items() and emitted == []  # hiding never recreates buttons
    _settle(qtbot, win, 1400)
    assert ctrl.hidden_items() == [] and emitted
    assert ctrl.chevron_action is ctrl._backend.chevron_action


def test_item_widths_include_hidden_actions(qtbot):
    win, tb, actions, ctrl = _toolbar_window(qtbot)
    full = sum(w for _, w in ctrl.item_widths())
    _settle(qtbot, win, 200)
    assert ctrl.hidden_items()
    assert sum(w for _, w in ctrl.item_widths()) == full


def test_update_right_after_clear_never_reinserts_cleared_actions(qtbot):
    win, tb, actions, ctrl = _toolbar_window(qtbot)
    _settle(qtbot, win, 200)
    hidden = [item.action for item in ctrl.hidden_items()]
    assert hidden
    tb.clear()
    fresh = QAction("Fresh", win)
    tb.addAction(fresh)
    win.resize(1400, 300)  # Resize refits synchronously, before the deferred flush
    ctrl.update()
    assert not set(hidden) & set(tb.actions())
    assert ctrl.chevron_action in tb.actions()
    assert fresh in tb.actions()


def test_row_proxy_labels_prefer_readable_names(qapp):
    menu = QMenu()
    named = QPushButton("")
    named.setAccessibleName("Zoom In")
    named.setToolTip("Zoom In (Ctrl++)")
    glyph = QPushButton("◀")
    glyph.setToolTip("Previous chapter\nShortcut: Left")
    short = QPushButton("A-")
    short.setToolTip("Decrease font size")
    worded = QPushButton("Sidebar")
    worded.setToolTip("Toggle Sidebar")
    items = [OverflowItem(ItemKind.BUTTON, widget=b) for b in (named, glyph, short, worded)]
    populate_overflow_menu(menu, items)
    assert [a.text() for a in menu.actions()] == [
        "Zoom In", "Previous chapter", "Decrease font size", "Sidebar"]


def test_event_filter_survives_a_collected_controller(qtbot):
    """Python may clear the controller while Qt still delivers events to its container."""
    container = QWidget()
    qtbot.addWidget(container)
    QHBoxLayout(container).addWidget(QPushButton("A", container))
    controller = OverflowController(container)
    controller.__dict__.clear()
    assert controller.eventFilter(container, QEvent(QEvent.Type.Resize)) is False
