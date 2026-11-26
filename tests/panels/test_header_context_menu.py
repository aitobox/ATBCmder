"""Tests for FileTableView column header right-click context menu (#269)."""
from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import QMenu, QWidget

from atbcmder.core.fs_model import FileSystemModel
from atbcmder.core.i18n import change_language, current_language
from atbcmder.ui.file_table_view import FileTableView


class _FakeWindow(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.cmd_Options = MagicMock()


@pytest.fixture
def restore_lang():
    orig = current_language()
    yield
    change_language(orig)


def test_header_has_custom_context_menu_policy(qtbot):
    model = FileSystemModel()
    view = FileTableView(model)
    qtbot.addWidget(view)

    header = view.horizontalHeader()
    assert header.contextMenuPolicy() == Qt.ContextMenuPolicy.CustomContextMenu


def test_header_context_menu_opens_file_views_and_preserves_sort(qtbot, tmp_path):
    win = _FakeWindow()
    win.resize(640, 320)
    qtbot.addWidget(win)
    model = FileSystemModel()
    model.navigate_to(str(tmp_path))
    view = FileTableView(model, parent=win)
    view.resize(640, 320)
    win.show()

    view.sortByColumn(2, Qt.SortOrder.DescendingOrder)
    header = view.horizontalHeader()
    initial_col = header.sortIndicatorSection()
    initial_order = header.sortIndicatorOrder()

    emitted: list[bool] = []
    view.configure_columns_requested.connect(lambda: emitted.append(True))

    captured_texts: list[str] = []

    class _FakeMenu(QMenu):
        def exec(self, *_args, **_kwargs):
            actions = self.actions()
            assert len(actions) == 1
            captured_texts.append(actions[0].text())
            actions[0].trigger()
            return actions[0]

    with patch("atbcmder.ui.file_table_view.QMenu", _FakeMenu):
        header.customContextMenuRequested.emit(QPoint(20, 10))

    assert captured_texts == ["Configure Columns..."]
    assert emitted == [True]
    win.cmd_Options.assert_called_once_with("File Views")
    assert header.sortIndicatorSection() == initial_col
    assert header.sortIndicatorOrder() == initial_order
    model.shutdown()


def test_header_context_menu_works_in_brief_view(qtbot):
    win = _FakeWindow()
    qtbot.addWidget(win)
    model = FileSystemModel()
    view = FileTableView(model, parent=win)
    view.set_brief_view(True)

    class _FakeMenu(QMenu):
        def exec(self, *_args, **_kwargs):
            actions = self.actions()
            assert len(actions) == 1
            actions[0].trigger()
            return actions[0]

    with patch("atbcmder.ui.file_table_view.QMenu", _FakeMenu):
        view.horizontalHeader().customContextMenuRequested.emit(QPoint(10, 5))

    win.cmd_Options.assert_called_once_with("File Views")


def test_header_context_menu_localized_zh_cn(qtbot, restore_lang):
    change_language("zh_CN")
    model = FileSystemModel()
    view = FileTableView(model)
    qtbot.addWidget(view)

    captured_texts: list[str] = []

    class _FakeMenu(QMenu):
        def exec(self, *_args, **_kwargs):
            captured_texts.extend(act.text() for act in self.actions())
            return None

    with patch("atbcmder.ui.file_table_view.QMenu", _FakeMenu):
        view.horizontalHeader().customContextMenuRequested.emit(QPoint(15, 8))

    assert captured_texts == ["配置列..."]
