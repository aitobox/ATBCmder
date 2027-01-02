"""The same keys do the same thing in every viewer panel, and never while the user types."""
from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import QCoreApplication, QEvent, Qt
from PySide6.QtGui import QKeyEvent, QKeySequence
from PySide6.QtWidgets import QComboBox, QLineEdit, QPlainTextEdit, QSpinBox, QWidget

from atbcmder.core.file_type_registry import EXTENSION_TO_PANEL
from atbcmder.ui.quick_view_panel import QuickViewContainer
from atbcmder.ui.universal_viewer.base_panel import BaseViewerPanel, ViewerCapabilities
from atbcmder.ui.universal_viewer.dialog import UniversalViewerDialog
from atbcmder.ui.universal_viewer.html_zoom import scaled_html
from atbcmder.ui.universal_viewer.panel_factory import panel_class_for_file
from atbcmder.ui.universal_viewer.spreadsheet_panel import SpreadsheetPanel
from tests.viewer._loading import wait_loaded

CTRL = Qt.KeyboardModifier.ControlModifier
NONE = Qt.KeyboardModifier.NoModifier
PANELS = sorted(
    {cls for ext in EXTENSION_TO_PANEL if (cls := panel_class_for_file(f"x{ext}")) is not None},
    key=lambda cls: cls.__name__)


def _press(widget: QWidget, key: Qt.Key, modifiers: Qt.KeyboardModifier = NONE, text: str = "") -> QKeyEvent:
    event = QKeyEvent(QEvent.Type.KeyPress, key, modifiers, text)
    QCoreApplication.sendEvent(widget, event)
    return event


@pytest.mark.parametrize("cls", PANELS, ids=lambda cls: cls.__name__)
def test_declared_features_are_implemented(cls):
    assert issubclass(cls, BaseViewerPanel)
    capabilities = cls.CAPABILITIES
    zooms = [getattr(cls, name) is not getattr(BaseViewerPanel, name) for name in ("zoom_in", "zoom_out", "reset_zoom")]
    assert all(zooms) if ViewerCapabilities.ZOOM in capabilities else not any(zooms)
    if ViewerCapabilities.SEARCH_OPTIONS in capabilities:
        assert ViewerCapabilities.SEARCH in capabilities


@pytest.fixture
def window(qapp, tmp_path: Path):
    for name in ("a.txt", "b.txt"):
        (tmp_path / name).write_text("alpha\nbeta\n")
    viewer = UniversalViewerDialog(
        str(tmp_path / "a.txt"), file_list=[str(tmp_path / "a.txt"), str(tmp_path / "b.txt")])
    viewer.show()
    wait_loaded(viewer)
    yield viewer
    viewer.close()


def test_single_keys_wait_while_the_user_types(window, monkeypatch):
    for field in (QLineEdit(window), QSpinBox(window), QComboBox(window), QPlainTextEdit(window)):
        monkeypatch.setattr(window, "focusWidget", lambda field=field: field)
        for key in (Qt.Key.Key_N, Qt.Key.Key_P, Qt.Key.Key_1, Qt.Key.Key_2, Qt.Key.Key_3):
            _press(window, key)
        assert window.filepath.endswith("a.txt") and not window._current_panel().is_hex_mode
    monkeypatch.setattr(window, "focusWidget", lambda: None)
    _press(window, Qt.Key.Key_2)
    assert window._current_panel().is_hex_mode
    _press(window, Qt.Key.Key_N)
    assert window.filepath.endswith("b.txt")


def test_window_shortcuts_are_unique(window):
    used: dict[str, str] = {}
    for action in {*window.actions(), *window._menu_file.actions(), *window._menu_view.actions(),
                   *window._menu_go.actions()}:
        for keys in action.shortcuts():
            name = keys.toString(QKeySequence.SequenceFormat.PortableText)
            assert name not in used, f"{name}: {used.get(name)} and {action.text()}"
            used[name] = action.text()
    assert {"Ctrl+Shift+C", "Ctrl+Alt+C", "Ctrl+Shift+T", "Ctrl+Shift+I", "Ctrl+Shift+D", "F4"} <= set(used)


def test_quick_view_searches_and_zooms_with_the_viewer_keys(qapp, tmp_path):
    path = tmp_path / "a.txt"
    path.write_text("alpha\nbeta\n")
    view = QuickViewContainer()
    view.show()
    view.load_file(str(path))
    wait_loaded(view)
    panel = view._current_viewer_panel
    size = panel.code_viewer.font().pointSize()
    assert _press(view, Qt.Key.Key_Plus, CTRL).isAccepted()
    assert panel.code_viewer.font().pointSize() > size
    _press(view, Qt.Key.Key_0, CTRL)
    assert panel.code_viewer.font().pointSize() == size
    _press(view, Qt.Key.Key_F, CTRL)
    assert panel.is_search_visible()
    view.cleanup()


def test_table_zoom_scales_rows_columns_and_text_and_resets(qapp, tmp_path):
    path = tmp_path / "t.csv"
    path.write_text("name,value\n" + "".join(f"row {n},{n}\n" for n in range(50)))
    panel = SpreadsheetPanel()
    panel.show()
    panel.load(str(path))
    wait_loaded(panel)

    def measures() -> tuple[float, int, int]:
        table = panel.table_view
        return table.font().pointSizeF(), table.rowHeight(0), table.columnWidth(0)

    before = measures()
    for _step in range(4):
        panel.zoom_in()
    assert all(after > old for after, old in zip(measures(), before, strict=True))
    panel.reset_zoom()
    assert measures()[:2] == before[:2] and abs(measures()[2] - before[2]) <= 4
    panel.cleanup()


def test_scaled_html_leaves_the_text_alone():
    page = '<style>p { font-size: 10px }</style><p style="font-size:8pt">font-size: 10px</p>'
    assert scaled_html(page, 150) == '<style>p { font-size: 15px }</style><p style="font-size:12pt">font-size: 10px</p>'
    assert scaled_html(page, 100) is page
