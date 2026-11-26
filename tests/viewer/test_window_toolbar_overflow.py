"""Viewer, editor and diff viewer toolbars collapse into a rightmost dropdown."""
from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QMessageBox, QToolButton

from atbcmder.ui.diff_viewer import DiffViewerDialog
from atbcmder.ui.editor.window import EditorWindow
from atbcmder.ui.universal_viewer.dialog import UniversalViewerDialog


@pytest.fixture(autouse=True)
def _discard_editor_changes():
    with patch("atbcmder.ui.editor.window.QMessageBox.warning",
               return_value=QMessageBox.StandardButton.Discard):
        yield


def _menu_actions(overflow):
    menu = overflow.overflow_button.menu()
    menu.aboutToShow.emit()
    return [a for a in menu.actions() if not a.isSeparator()]


def _refit(overflow) -> bool:
    """Refit from the current geometry; resize events can lag on a loaded offscreen server."""
    overflow.update()
    return False


def _assert_narrow_then_wide(qtbot, window, toolbar):
    overflow = window._toolbar_overflow
    # Captions make every button wide, so the toolbar overflows even where the window's
    # own minimum width (fonts, styles and panels differ per machine) stays large.
    toolbar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
    window.resize(3000, 600)
    window.show()
    qtbot.waitUntil(lambda: not overflow.overflow_button.isVisible())
    assert overflow.hidden_items() == []
    window.resize(160, 600)
    try:
        qtbot.waitUntil(lambda: _refit(overflow) or overflow.overflow_button.isVisible(), timeout=10000)
    except qtbot.TimeoutError:
        pass
    assert overflow.overflow_button.isVisible(), (
        f"width={window.width()} visible={window.isVisible()} toolbar_visible={toolbar.isVisible()} "
        f"toolbar_width={toolbar.width()} hidden={len(overflow.hidden_items())}")
    assert toolbar.actions()[-1] is overflow.chevron_action
    native = toolbar.findChild(QToolButton, "qt_toolbar_ext_button")
    assert native is None or not native.isVisible()
    hidden = overflow.hidden_items()
    assert hidden and len(_menu_actions(overflow)) == len(
        [item for item in hidden if item.kind.value != "separator"])
    window.resize(3000, 600)
    qtbot.waitUntil(lambda: not overflow.overflow_button.isVisible())
    assert overflow.hidden_items() == []
    return hidden


def test_editor_toolbar_overflow(tmp_path: Path, qtbot) -> None:
    f = tmp_path / "a.txt"
    f.write_text("hello", encoding="utf-8")
    win = EditorWindow(str(f))
    qtbot.addWidget(win)
    hidden = _assert_narrow_then_wide(qtbot, win, win.toolbar)
    # The very same QAction lives in the menu, so state and triggers are preserved.
    assert win._tb_action_zoom_reset in [item.action for item in hidden]


def test_viewer_toolbar_overflow(tmp_path: Path, qtbot) -> None:
    f = tmp_path / "a.txt"
    f.write_text("hello", encoding="utf-8")
    dlg = UniversalViewerDialog(str(f), file_list=[str(f)])
    qtbot.addWidget(dlg)
    hidden = _assert_narrow_then_wide(qtbot, dlg, dlg.toolbar)
    assert dlg._action_fullscreen in [item.action for item in hidden]


def test_diff_viewer_toolbar_overflow_proxies_buttons(tmp_path: Path, qtbot) -> None:
    left, right = tmp_path / "l.txt", tmp_path / "r.txt"
    left.write_text("a\nb\n")
    right.write_text("a\nc\n")
    dlg = DiffViewerDialog(str(left), str(right))
    qtbot.addWidget(dlg)
    overflow = dlg._toolbar_overflow
    dlg.resize(1800, 600)
    dlg.show()
    qtbot.waitUntil(lambda: not overflow.overflow_button.isVisible())
    dlg.resize(200, 600)
    qtbot.waitUntil(lambda: overflow.overflow_button.isVisible())
    hidden_widgets = [item.widget for item in overflow.hidden_items()]
    assert dlg._cb_ws in hidden_widgets
    assert dlg._lbl_hunk not in hidden_widgets  # labels are pinned
    proxy = next(a for a in _menu_actions(overflow) if a.text() == dlg._cb_ws.text())
    assert isinstance(dlg._cb_ws, QCheckBox) and proxy.isCheckable()
    before = dlg._cb_ws.isChecked()
    proxy.trigger()
    assert dlg._cb_ws.isChecked() is not before
