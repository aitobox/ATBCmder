"""Deterministic regression tests for MainWindow resize layout performance optimizations."""
from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from PySide6.QtCore import QSize
from PySide6.QtGui import QAction, QFont, QResizeEvent
from PySide6.QtWidgets import QApplication, QMainWindow, QTabBar, QToolBar, QWidget

from atbcmder.core.config import Config
from atbcmder.core.fs_model import FileSystemModel
from atbcmder.core.session_manager import SessionManager
from atbcmder.core.theme_manager import ThemeManager
from atbcmder.ui.breadcrumb_bar import MacBreadcrumbBar, SegmentButton
from atbcmder.ui.file_panel import FilePanel
from atbcmder.ui.file_table_view import FileTableView
from atbcmder.ui.main_window import MainWindow
from atbcmder.ui.overflow_toolbar import OverflowController
from atbcmder.ui.system_tools.status_bar_widget import StatusBarWidget
from atbcmder.ui.toolbar_layout import ToolbarLayoutController


@pytest.fixture(autouse=True)
def _isolate_config(tmp_path, monkeypatch):
    """Isolate config and session files so tests stay hermetic."""
    import atbcmder.core.config as cfg_mod

    monkeypatch.setattr(cfg_mod, "_CONFIG_DIR", tmp_path)
    monkeypatch.setattr(cfg_mod, "_CONFIG_FILE", tmp_path / "test_config.xml")
    monkeypatch.setattr(SessionManager, "SESSION_FILE", tmp_path / "session.xml")
    Config._instance = None
    yield
    Config._instance = None


def test_file_table_view_resize_reuses_cached_natural_widths(qtbot, tmp_path, monkeypatch):
    """Resizing FileTableView reuses cached natural widths without re-scanning model rows."""
    for i in range(15):
        (tmp_path / f"sample_resize_file_{i:02d}.txt").write_text("data")

    model = FileSystemModel()
    model.navigate_to(str(tmp_path))
    qtbot.waitUntil(lambda: model.rowCount() >= 15, timeout=2000)

    view = FileTableView(model, side="left")
    qtbot.addWidget(view)
    view.resize(700, 320)
    view.show()
    qtbot.waitExposed(view)
    QApplication.processEvents()
    qtbot.waitUntil(lambda: view.viewport().width() > 0, timeout=1000)

    try:
        # Warm the cache at the initial visible width.
        view._auto_fit_columns("average")
        QApplication.processEvents()
        assert view._natural_widths_cache is not None

        compute_calls = 0
        orig_compute = view._compute_natural_widths

        def _counting_compute(*args, **kwargs):
            nonlocal compute_calls
            compute_calls += 1
            return orig_compute(*args, **kwargs)

        tooltip_calls = 0
        orig_tooltip = view._check_and_show_selection_tooltip

        def _counting_tooltip(*args, **kwargs):
            nonlocal tooltip_calls
            tooltip_calls += 1
            return orig_tooltip(*args, **kwargs)

        with monkeypatch.context() as mp:
            mp.setattr(view, "_compute_natural_widths", _counting_compute)
            mp.setattr(view, "_check_and_show_selection_tooltip", _counting_tooltip)

            for width in (640, 560, 480, 600, 760):
                view.resize(width, 320)
                QApplication.processEvents()

            assert compute_calls == 0
            assert tooltip_calls == 0

            # Invalidating via font change or padding config change triggers a fresh measurement.
            new_font = QFont(view.font())
            new_font.setPointSize(max(10, new_font.pointSize() + 2))
            view.setFont(new_font)
            view.resize(520, 320)
            QApplication.processEvents()
            assert compute_calls == 1

            Config().set("view", "auto_fit_padding", 2.0)
            view.resize(580, 320)
            QApplication.processEvents()
            assert compute_calls == 2

            # Model reset also invalidates cached natural widths.
            view._on_model_reset()
            assert compute_calls == 3
    finally:
        model.shutdown()


def test_main_window_resize_does_not_reset_footer_fonts_or_heights(qtbot, tmp_path, monkeypatch):
    """MainWindow.resizeEvent must not call setFont/setMinimumHeight on footer controls."""
    Config().set("ui", "cmdline_visible", False)
    Config().set("panels", "left_path", str(tmp_path))
    Config().set("panels", "right_path", str(tmp_path))
    win = MainWindow()
    qtbot.addWidget(win)
    win.resize(1200, 800)
    win.show()
    qtbot.waitExposed(win)
    for panel in (win.left_panel, win.right_panel):
        model = panel.current_model()
        qtbot.waitUntil(
            lambda m=model: not m.is_loading and (m._loader is None or not m._loader.isRunning()),
            timeout=5000,
        )
    QApplication.processEvents()

    font_calls: list[str] = []
    min_h_calls: list[str] = []
    text_calls: list[str] = []
    prompt_widget_calls: list[str] = []
    prompt_calls = 0

    with monkeypatch.context() as mp:
        def _wrap(widget, attr: str, log: list[str], label: str) -> None:
            orig = getattr(widget, attr)

            def _wrapped(*args, **kwargs):
                log.append(label)
                return orig(*args, **kwargs)

            mp.setattr(widget, attr, _wrapped)

        _wrap(win.cmd_edit, "setFont", font_calls, "cmd_edit")
        _wrap(win.cmd_edit, "setMinimumHeight", min_h_calls, "cmd_edit")
        _wrap(win.cmd_prompt, "setFont", font_calls, "cmd_prompt")
        _wrap(win.cmd_prompt, "setText", prompt_widget_calls, "setText")
        _wrap(win.cmd_prompt, "setFixedWidth", prompt_widget_calls, "setFixedWidth")
        _wrap(win.cmd_prompt, "setToolTip", prompt_widget_calls, "setToolTip")
        for msgid, btn in win._fkey_buttons:
            _wrap(btn, "setFont", font_calls, msgid)
            _wrap(btn, "setMinimumHeight", min_h_calls, msgid)
            _wrap(btn, "setText", text_calls, msgid)

        orig_update_prompt = win._update_cmd_prompt

        def _counting_prompt():
            nonlocal prompt_calls
            prompt_calls += 1
            return orig_update_prompt()

        mp.setattr(win, "_update_cmd_prompt", _counting_prompt)

        # Resize across wide widths where F-key compact state does not change and cmdline is hidden.
        # The widths start above the window's own compact threshold, which depends on the
        # platform's UI font (DejaVu Sans on Linux CI is wider than the macOS system font).
        count = len(win._fkey_buttons)
        full_labels_width = (
            win._fkey_max_label_width * count + 32 + win.fkeys_layout.spacing() * (count - 1)
        )
        base = max(1100, full_labels_width + 8)
        for width in (base + 80, base + 40, base, base + 120):
            win.resize(width, 780)
            QApplication.processEvents()

        assert font_calls == []
        assert min_h_calls == []
        assert text_calls == []
        assert prompt_calls == 0
        assert prompt_widget_calls == []

        # Making the command line visible must immediately update cmd_prompt.
        win.cmd_VisSemanticCommand(True)
        QApplication.processEvents()
        assert prompt_calls >= 1
        assert win.cmd_prompt.text().endswith("$")

        # Resizing to a very narrow width switches F-key labels once, still without setFont.
        win.resize(420, 780)
        QApplication.processEvents()
        assert font_calls == []
        assert min_h_calls == []
        assert len(text_calls) == len(win._fkey_buttons)
        assert all(" " not in btn.text() for _, btn in win._fkey_buttons)

        # Further narrow resizes within the same compact state do not call setText again.
        text_calls.clear()
        win.resize(400, 780)
        QApplication.processEvents()
        assert text_calls == []


def test_breadcrumb_narrow_resize_updates_tail_in_place(qtbot):
    """Narrow MacBreadcrumbBar resizes update tail text/tooltip without recreating SegmentButtons."""
    deep_path = "/private/var/folders/j2/h7kjxd5937jf7bbm5mqpmph40000gn/T/extremely_long_tail_directory_name_for_elision"
    bar = MacBreadcrumbBar(deep_path)
    qtbot.addWidget(bar)
    bar.resize(220, 32)
    bar.show()
    bar._update_layout_for_width(220)
    QApplication.processEvents()

    initial_buttons = list(bar.findChildren(SegmentButton))
    assert len(initial_buttons) == 2
    root_btn, tail_btn = initial_buttons[0], initial_buttons[-1]
    initial_tail_text = tail_btn.text()

    for width in (200, 180, 160, 140, 190):
        bar.resize(width, 32)
        bar._update_layout_for_width(width)
        QApplication.processEvents()
        current_buttons = list(bar.findChildren(SegmentButton))
        assert current_buttons == initial_buttons
        assert current_buttons[0] is root_btn
        assert current_buttons[-1] is tail_btn
        assert "extremely_long_tail_directory_name_for_elision" in tail_btn.toolTip()

    assert tail_btn.text() != initial_tail_text or "…" in tail_btn.text()


def test_toolbar_layout_controller_avoids_duplicate_overflow_updates(qtbot, monkeypatch):
    """ToolbarLayoutController only triggers overflow.update() when compact state changes."""
    win = QMainWindow()
    qtbot.addWidget(win)
    tb = QToolBar(win)
    tb.setMovable(False)
    win.addToolBar(tb)
    win.setCentralWidget(QWidget())

    for i in range(6):
        tb.addAction(QAction(f"Cmd {i}", win))

    status = StatusBarWidget(tb)
    license_btn = QWidget(tb)
    tb.addWidget(status)
    tb.addWidget(license_btn)

    overflow = OverflowController(tb, pinned=[status, license_btn])
    controller = ToolbarLayoutController(tb, status, license_btn, overflow=overflow)

    win.resize(1400, 300)
    win.show()
    qtbot.waitExposed(win)
    qtbot.wait(30)

    overflow_spy = MagicMock(wraps=overflow.update)
    with monkeypatch.context() as mp:
        mp.setattr(overflow, "update", overflow_spy)

        # Repeated updates while remaining in expanded mode must not invoke overflow.update().
        assert status._compact is False
        for width in (1380, 1340, 1300):
            win.resize(width, 300)
            controller.update()
        assert overflow_spy.call_count == 0

        # Crossing into compact mode triggers overflow.update() exactly once.
        win.resize(260, 300)
        controller.update()
        assert status._compact is True
        assert overflow_spy.call_count == 1

        # Staying in compact mode across further resizes does not re-invoke overflow.update().
        for width in (250, 240, 230):
            win.resize(width, 300)
            controller.update()
        assert overflow_spy.call_count == 1


def test_overflow_controller_skips_apply_when_hidden_unchanged_and_coalesces_resizes(qtbot, monkeypatch):
    """OverflowController skips backend.apply when hidden set is unchanged and coalesces Resize bursts."""
    win = QMainWindow()
    qtbot.addWidget(win)
    tb = QToolBar(win)
    tb.setMovable(False)
    win.addToolBar(tb)
    win.setCentralWidget(QWidget())
    for i in range(8):
        tb.addAction(QAction(f"Action {i}", win))
    ctrl = OverflowController(tb)
    win.resize(1400, 300)
    win.show()
    qtbot.waitExposed(win)
    qtbot.wait(30)

    apply_spy = MagicMock(wraps=ctrl._backend.apply)
    with monkeypatch.context() as mp:
        mp.setattr(ctrl._backend, "apply", apply_spy)

        # Calling update() repeatedly at the same width must not call backend.apply().
        ctrl.update()
        ctrl.update()
        assert apply_spy.call_count == 0

        # A rapid burst of Resize events coalesces into a single scheduled update.
        update_spy = MagicMock(wraps=ctrl.update)
        mp.setattr(ctrl, "update", update_spy)
        for w in (1380, 1360, 1340, 1320, 1300):
            ev = QResizeEvent(QSize(w, tb.height()), tb.size())
            ctrl.eventFilter(tb, ev)
        assert update_spy.call_count == 0
        qtbot.wait(30)
        assert update_spy.call_count == 1


def test_file_panel_header_compactness_and_tabbar_avoid_redundant_work(qtbot, tmp_path, monkeypatch):
    """FilePanel._update_header_compactness and ATBTabBar skip redundant calls when state is unchanged."""
    ThemeManager.instance().apply("stylish")
    panel = FilePanel(str(tmp_path))
    qtbot.addWidget(panel)
    panel.resize(700, 500)
    panel.show()
    qtbot.waitExposed(panel)
    qtbot.wait(20)

    try:
        min_w_calls = 0
        max_w_calls = 0
        orig_set_min = panel.drive_combo.setMinimumWidth
        orig_set_max = panel.drive_combo.setMaximumWidth

        def _count_min(w: int) -> None:
            nonlocal min_w_calls
            min_w_calls += 1
            orig_set_min(w)

        def _count_max(w: int) -> None:
            nonlocal max_w_calls
            max_w_calls += 1
            orig_set_max(w)

        close_btn = panel.tab_bar.tabButton(0, QTabBar.ButtonPosition.RightSide)
        assert close_btn is not None
        close_btn_tooltip_calls = 0
        orig_set_tooltip = close_btn.setToolTip

        def _count_tooltip(text: str) -> None:
            nonlocal close_btn_tooltip_calls
            close_btn_tooltip_calls += 1
            orig_set_tooltip(text)

        with monkeypatch.context() as mp:
            mp.setattr(panel.drive_combo, "setMinimumWidth", _count_min)
            mp.setattr(panel.drive_combo, "setMaximumWidth", _count_max)
            mp.setattr(close_btn, "setToolTip", _count_tooltip)

            # Resize within non-compact range (>= 560px): no redundant min/max width resets.
            for width in (680, 640, 600, 570):
                panel.resize(width, 500)
                QApplication.processEvents()

            assert min_w_calls == 0
            assert max_w_calls == 0
            assert close_btn_tooltip_calls == 0

            # Cross into compact range (< 560px): updates once.
            panel.resize(500, 500)
            QApplication.processEvents()
            assert min_w_calls == 1
            assert max_w_calls == 1
            assert panel.drive_combo.minimumWidth() == 80
            assert panel.drive_combo.maximumWidth() == 120

            # Further resizes within compact range do not re-apply min/max width.
            for width in (480, 440, 400):
                panel.resize(width, 500)
                QApplication.processEvents()
            assert min_w_calls == 1
            assert max_w_calls == 1
            assert close_btn_tooltip_calls == 0
    finally:
        for tab in panel.tabs:
            tab.model.shutdown()
