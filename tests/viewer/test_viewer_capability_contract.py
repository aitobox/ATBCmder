"""BaseViewerPanel capability contract and the UniversalViewerDialog chrome built on it."""
from __future__ import annotations

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QKeyEvent
from PySide6.QtWidgets import QSpinBox, QWidget

from atbcmder.core.theme_manager import ThemeManager
from atbcmder.ui.universal_viewer.base_panel import BaseViewerPanel, ViewerCapabilities
from atbcmder.ui.universal_viewer.dialog import (
    MODE_HEX,
    MODE_PREVIEW,
    MODE_TEXT,
    UniversalViewerDialog,
)
from atbcmder.ui.universal_viewer.footer_bar import CenteredFooterBar
from atbcmder.ui.universal_viewer.status_bar import ViewerStatusBar
from atbcmder.ui.universal_viewer.text_panel import TextPanel


def _press(widget: QWidget, key: Qt.Key, text: str = "",
           mods: Qt.KeyboardModifier = Qt.KeyboardModifier.NoModifier) -> None:
    widget.keyPressEvent(QKeyEvent(QKeyEvent.Type.KeyPress, key, mods, text))


class _CountingPanel(BaseViewerPanel):
    CAPABILITIES = ViewerCapabilities.NATIVE_TOOLBAR | ViewerCapabilities.FULLSCREEN_AUTO_HIDE

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.theme_calls = 0
        self.bind_theme(self._on_theme)
        self.extra = QAction("Extra", self)

    def _on_theme(self, _theme: str = "") -> None:
        self.theme_calls += 1

    def load(self, filepath: str) -> None:
        self._is_loaded = True

    def get_toolbar_actions(self) -> list[QAction]:
        return [self.extra]


# ---------------------------------------------------------------------------
# Contract
# ---------------------------------------------------------------------------

def test_base_panel_defaults_are_safe(qtbot):
    panel = BaseViewerPanel()
    qtbot.addWidget(panel)
    assert panel.CAPABILITIES == ViewerCapabilities.NONE
    assert panel.get_search_widget() is None
    assert panel.get_toolbar_actions() == []
    assert panel.handle_escape() is False
    # Hooks are no-ops rather than AttributeErrors.
    for hook in (panel.find_next, panel.find_prev, panel.zoom_in, panel.zoom_out,
                 panel.reset_zoom, panel.show_search_bar, panel.close_search_bar,
                 panel.reset_search, panel.retranslate_ui):
        hook()


def test_text_panel_declares_search_zoom_and_edit(qtbot):
    panel = TextPanel()
    qtbot.addWidget(panel)
    for cap in (ViewerCapabilities.SEARCH, ViewerCapabilities.SEARCH_OPTIONS,
                ViewerCapabilities.ZOOM, ViewerCapabilities.EDIT_HANDOFF):
        assert panel.supports(cap)
    assert panel.get_search_widget() is panel.search_bar


def test_theme_subscription_is_released_by_cleanup(qtbot):
    panel = _CountingPanel()
    qtbot.addWidget(panel)
    tm = ThemeManager.instance()
    tm.theme_changed.emit("dark")
    assert panel.theme_calls == 1

    panel._is_loaded = True
    panel.cleanup()
    assert not panel.is_loaded
    tm.theme_changed.emit("light")
    assert panel.theme_calls == 1


@pytest.mark.parametrize("module, cls", [
    ("image_panel", "ImagePanel"),
    ("email_panel", "EmailPanel"),
    ("notebook_panel", "NotebookPanel"),
    ("presentation_panel", "PresentationPanel"),
])
def test_formerly_leaking_panels_release_theme_on_cleanup(qtbot, module, cls):
    import importlib
    panel_cls = getattr(importlib.import_module(f"atbcmder.ui.universal_viewer.{module}"), cls)
    panel = panel_cls()
    qtbot.addWidget(panel)
    assert panel._theme_subscription.is_bound
    panel.cleanup()
    assert not panel._theme_subscription.is_bound


def test_theme_subscription_survives_owner_deletion(qtbot):
    panel = _CountingPanel()
    panel.deleteLater()
    qtbot.wait(10)
    from PySide6.QtCore import QCoreApplication, QEvent
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    # Emitting after the panel is gone must not reach a deleted wrapper.
    ThemeManager.instance().theme_changed.emit("dark")


def test_bars_paint_their_stylesheet_background(qtbot):
    status = ViewerStatusBar()
    footer = CenteredFooterBar()
    qtbot.addWidget(status)
    qtbot.addWidget(footer)
    assert status.testAttribute(Qt.WidgetAttribute.WA_StyledBackground)
    assert footer.testAttribute(Qt.WidgetAttribute.WA_StyledBackground)


# ---------------------------------------------------------------------------
# Dialog chrome
# ---------------------------------------------------------------------------

def test_mode_selector_returns_to_rich_preview(tmp_path, qtbot):
    from atbcmder.ui.universal_viewer.markdown_panel import MarkdownPanel
    md = tmp_path / "notes.md"
    md.write_text("# Title\n\nBody\n")
    dlg = UniversalViewerDialog(str(md))
    qtbot.addWidget(dlg)
    dlg.show()
    assert dlg.current_view_mode() == MODE_PREVIEW
    assert dlg._action_preview_mode.isVisible()

    _press(dlg, Qt.Key.Key_2, "2")
    assert isinstance(dlg.stack.currentWidget(), TextPanel)
    assert dlg.current_view_mode() == MODE_HEX
    assert dlg._action_hex_mode.isChecked()

    _press(dlg, Qt.Key.Key_1, "1")
    assert dlg.current_view_mode() == MODE_TEXT

    dlg._action_preview_mode.trigger()
    assert isinstance(dlg.stack.currentWidget(), MarkdownPanel)
    assert dlg.current_view_mode() == MODE_PREVIEW
    assert dlg._action_preview_mode.isChecked()
    assert dlg.stack.count() == 1
    dlg.close()


def test_single_key_shortcuts_yield_to_spin_boxes(tmp_path, qtbot):
    f = tmp_path / "a.txt"
    f.write_text("hello")
    dlg = UniversalViewerDialog(str(f))
    qtbot.addWidget(dlg)
    dlg.show()
    spin = QSpinBox(dlg.stack.currentWidget())
    spin.show()
    spin.setFocus()
    qtbot.waitUntil(lambda: dlg.focusWidget() in (spin, spin.findChild(QWidget)), timeout=1000)
    _press(dlg, Qt.Key.Key_2, "2")
    assert dlg.current_view_mode() == MODE_TEXT
    dlg.close()


def test_panel_actions_are_injected_and_removed(tmp_path, qtbot, monkeypatch):
    f = tmp_path / "a.txt"
    f.write_text("x")
    dlg = UniversalViewerDialog(str(f))
    qtbot.addWidget(dlg)
    panel = _CountingPanel(dlg)
    dlg._mount_panel(panel, previous=dlg.stack.currentWidget())
    assert panel.extra in dlg.toolbar.actions()

    # Separators never sit next to each other or at the bar's edges.
    visible = [a for a in dlg.toolbar.actions() if a.isVisible()]
    assert not visible[0].isSeparator() and not visible[-1].isSeparator()
    assert not any(a.isSeparator() and b.isSeparator() for a, b in zip(visible, visible[1:], strict=False))

    dlg._mount_panel(TextPanel(dlg), previous=panel)
    assert panel.extra not in dlg.toolbar.actions()
    dlg.close()


def test_fullscreen_auto_hide_follows_panel_osd(tmp_path, qtbot):
    f = tmp_path / "a.txt"
    f.write_text("x")
    dlg = UniversalViewerDialog(str(f))
    qtbot.addWidget(dlg)
    panel = _CountingPanel(dlg)
    dlg._mount_panel(panel, previous=dlg.stack.currentWidget())
    dlg.show()

    # Outside fullscreen the bar never hides.
    panel.chrome_visibility_requested.emit(False)
    assert not dlg.toolbar.isHidden()

    dlg.showFullScreen()
    qtbot.waitUntil(dlg.isFullScreen, timeout=2000)
    panel.chrome_visibility_requested.emit(False)
    assert dlg.toolbar.isHidden()
    panel.chrome_visibility_requested.emit(True)
    assert not dlg.toolbar.isHidden()
    dlg.showNormal()
    dlg.close()


def test_window_geometry_persists_between_viewers(tmp_path, qtbot):
    f = tmp_path / "a.txt"
    f.write_text("x")
    first = UniversalViewerDialog(str(f))
    qtbot.addWidget(first)
    first.show()
    first.resize(640, 420)
    first.close()

    second = UniversalViewerDialog(str(f))
    qtbot.addWidget(second)
    assert (second.width(), second.height()) == (640, 420)
    second.close()


def test_window_geometry_restores_maximized_state_without_crash(tmp_path, qtbot):
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtWidgets import QMainWindow
    from atbcmder.core.config import Config
    from atbcmder.ui.universal_viewer.dialog import GEOMETRY_SECTION
    from atbcmder.ui.window_geometry import GEOMETRY_KEY, save_window_geometry

    f = tmp_path / "a.txt"
    f.write_text("x")

    cfg = Config()
    previous = cfg.get(GEOMETRY_SECTION, GEOMETRY_KEY, default="")
    seed = QMainWindow()
    qtbot.addWidget(seed)
    seed.setWindowState(Qt.WindowState.WindowMaximized)
    save_window_geometry(seed, GEOMETRY_SECTION)
    try:
        dlg = UniversalViewerDialog(str(f))
        qtbot.addWidget(dlg)
        assert dlg.isMaximized()
        assert not dlg.isVisible()
        assert dlg.toolbar is not None

        # Defensive guard: WindowStateChange before toolbar exists must not crash.
        del dlg.toolbar
        dlg.changeEvent(QEvent(QEvent.Type.WindowStateChange))
        dlg.close()
    finally:
        cfg.set(GEOMETRY_SECTION, GEOMETRY_KEY, previous)


def test_close_window_action_uses_standard_close_key(tmp_path, qtbot):
    from PySide6.QtGui import QKeySequence
    f = tmp_path / "a.txt"
    f.write_text("x")
    dlg = UniversalViewerDialog(str(f))
    qtbot.addWidget(dlg)
    dlg.show()
    assert dlg._action_close.shortcut() == QKeySequence(QKeySequence.StandardKey.Close)
    assert dlg._action_close in dlg.actions()
    with qtbot.waitSignal(dlg.closed, timeout=1000):
        dlg._action_close.trigger()


def test_menu_bar_exposes_file_view_go(tmp_path, qtbot):
    f = tmp_path / "a.txt"
    f.write_text("x")
    dlg = UniversalViewerDialog(str(f))
    qtbot.addWidget(dlg)
    titles = [a.text() for a in dlg.menuBar().actions()]
    assert len(titles) == 3 and all(titles)
    assert dlg._action_close in dlg._menu_file.actions()
    dlg.close()


def test_escape_closes_search_through_close_path(tmp_path, qtbot):
    f = tmp_path / "a.txt"
    f.write_text("hello hello")
    dlg = UniversalViewerDialog(str(f))
    qtbot.addWidget(dlg)
    dlg.show()
    panel = dlg.stack.currentWidget()
    panel.show_search_bar()
    assert panel.search_bar.isVisible()
    with qtbot.waitSignal(panel.search_bar.closed, timeout=1000):
        dlg._handle_escape()
    assert not panel.search_bar.isVisible()
    assert dlg.isVisible()
    dlg.close()


def test_editor_windows_persist_geometry(tmp_path, qtbot):
    from atbcmder.ui.editor import EditorWindow
    f = tmp_path / "a.txt"
    f.write_text("x")
    first = EditorWindow(str(f))
    qtbot.addWidget(first)
    first.show()
    first.resize(700, 450)
    first.close()

    second = EditorWindow(str(f))
    qtbot.addWidget(second)
    assert (second.width(), second.height()) == (700, 450)
    second.close()

